"""Split the whole transcript into consecutive windows and write one episode per window.

  1. build_windows  cut the transcript into ~5 minute windows (every line is in exactly one)
  2. map            Gemini takes notes on each window
  3. reduce         the notes become one story guide (names, terms, synopsis)
  4. write          Gemini writes each episode from its own window + the story guide
"""
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field

from gemini_retry import generate_json
from recap_common import (
    BASE_DIR, CODE_DIR, DIALOGUE, MAX_DIALOGUE_SHARE, NARRATOR, SPEED,
    char_budget, compact_len, episode_seconds, episode_source_seconds, get_duration,
)

DEFAULT_PLAN_MODEL = "gemini-3.8-flash"
# Notes are simple work. A lighter model keeps the main model's daily free quota for scripts.
DEFAULT_NOTES_MODEL = "gemini-3.5-flash-lite"
CACHE_DIR = BASE_DIR / "work" / "gemini_cache"
PARALLEL_CALLS = 3
WRITE_ATTEMPTS = 3
LENGTH_TOLERANCE = 0.10
MIN_DIALOGUE_SHARE = 0.10
MIN_USABLE_LENGTH = 0.60
SEGMENT_CHARS = 85  # one spoken line, about 4 seconds

CJK = re.compile(r"[\u3400-\u9fff]")


class Beat(BaseModel):
    start: float = Field(..., description="Start second, copied from the transcript")
    end: float = Field(..., description="End second, copied from the transcript")
    event: str = Field(..., description="What happens, in English, one or two sentences")
    is_key_scene: bool = Field(..., description="True only for a conflict, twist or turning point")


class Character(BaseModel):
    source_name: str = Field(..., description="Name as written in the transcript")
    burmese_name: str = Field(..., description="Short name in Burmese script")
    gender: Literal["male", "female", "unknown"]
    description: str = Field(..., description="Who this is, in English, one sentence")


class Term(BaseModel):
    source: str
    burmese: str


class WindowNotes(BaseModel):
    summary: str = Field(..., description="Summary of this part in English, 3-5 sentences")
    beats: list[Beat]
    characters: list[Character]


class StoryGuide(BaseModel):
    synopsis: str = Field(..., description="Whole story in English, under 200 words")
    characters: list[Character]
    terms: list[Term] = Field(..., description="Recurring items, skills and places")


class ScriptSegment(BaseModel):
    role: Literal["narrator", "dialogue"]
    speaker: str | None = Field(None, description="burmese_name of the character; null for narrator")
    text: str = Field(..., description="Spoken line in natural Burmese")
    source_start: float = Field(..., description="Second where the matching scene starts")
    source_end: float = Field(..., description="Second where the matching scene ends")


class EpisodeScript(BaseModel):
    title: str = Field(..., description="Short Burmese title")
    hook: str = Field(..., description="Catchy Burmese on-screen hook, one short sentence")
    segments: list[ScriptSegment]
    on_screen_text: list[str] = Field(..., description="Short overlay captions in Burmese")


# --- windows ----------------------------------------------------------------

def build_windows(segments: list[dict], target: float) -> list[dict]:
    """Cut the transcript into equal-ish consecutive windows, preferring long pauses.

    Windows touch each other and together hold every transcript line exactly once.
    """
    segments = sorted((s for s in segments if s["text"].strip()), key=lambda s: s["start"])
    if not segments:
        raise ValueError("transcript.json has no speech segments")
    story_end = max(s["end"] for s in segments)
    count = min(max(1, round(story_end / target)), len(segments))
    size = story_end / count

    cuts = [0]
    for k in range(1, count):
        def score(i: int) -> float:
            pause = min(segments[i]["start"] - segments[i - 1]["end"], 5.0)
            return pause - abs(segments[i]["start"] - k * size) / (size * 0.05)

        # leave at least one line for this window and for each window still to come
        cuts.append(max(range(cuts[-1] + 1, len(segments) - (count - k) + 1), key=score))
    cuts.append(len(segments))

    return [
        {
            "start": 0.0 if k == 0 else segments[cuts[k]]["start"],
            "end": story_end if k == count - 1 else segments[cuts[k + 1]]["start"],
            "segments": segments[cuts[k]:cuts[k + 1]],
        }
        for k in range(count)
    ]


def window_text(window: dict) -> str:
    return "\n".join(f"[{s['start']}-{s['end']}] {s['text']}" for s in window["segments"])


# --- prompts ----------------------------------------------------------------

def notes_prompt(window: dict, number: int, total: int) -> str:
    return f"""
You are taking notes on part {number} of {total} of a story video, from its speech transcript.
The transcript is automatic, so expect wrong characters; use context.
List every story event in time order, from the first line to the last. Do not skip the end.
Leave out anything that is not story: requests to like or follow, links, adverts.
Mark at most a third of the beats as key scenes.

TRANSCRIPT ([start-end] text, times in seconds):
{window_text(window)}
"""


def guide_prompt(notes: list[WindowNotes]) -> str:
    parts = "\n\n".join(
        f"PART {i}\n{n.summary}\nCharacters: "
        + json.dumps([c.model_dump() for c in n.characters], ensure_ascii=False)
        for i, n in enumerate(notes, start=1)
    )
    return f"""
These are notes on consecutive parts of one story. Merge them into a single story guide for
Burmese scriptwriters. The same character can appear under different spellings: list each
character once, with one burmese_name that every episode will use.

{parts}
"""


def script_prompt(
    window: dict, index: int, notes: list[WindowNotes], guide: StoryGuide, budget: int
) -> str:
    total = len(notes)
    lines = max(4, round(budget / SEGMENT_CHARS))
    high = max(1, int(lines * MAX_DIALOGUE_SHARE))
    low = min(high, max(1, round(lines * 0.15)))
    before = notes[index - 1].summary if index else "(this is the first episode)"
    if index + 1 < total:
        ending = "Finish on this part's last event, as a cliffhanger. Do not reveal later parts."
    else:
        ending = "This is the last episode: finish by telling how the video's story ends."
    beats = json.dumps([b.model_dump() for b in notes[index].beats], ensure_ascii=False)
    return f"""
You write voiceover scripts for vertical (9:16) Burmese story recaps.
Write episode {index + 1} of {total}. It retells only seconds {window['start']:.0f} to {window['end']:.0f}.

LENGTH: the text of all segments together must be about {budget} Burmese characters, not
counting spaces (never under {round(budget * 0.93)} or over {round(budget * 1.07)}). That is about
{lines} segments of 60 to 110 characters each. Shorter scripts are rejected.

SEGMENTS, in spoken order:
- role "narrator": one background commentator who tells the story. This is most of the script,
  and always the first segment.
- role "dialogue": a character speaking in first person, short and emotional, only at a
  conflict, twist or other key scene. Use {low} to {high} dialogue segments in total. Base them on
  what is said or thought in the transcript. Set speaker to a burmese_name from the guide.
- The narrator must not repeat what a dialogue line already said.
- source_start / source_end: the seconds of the scene being told. They must move forward
  through the whole range, and the last segments must cover the end of it.

STYLE: natural spoken Burmese, no generic intro such as "ဒီနေ့မှာတော့...". End sentences with ။.
Write names and game terms in Burmese script; no Chinese characters, emoji or stage directions.
Leave out requests to like or follow, links and adverts.
{ending}

STORY GUIDE:
{guide.model_dump_json()}

PREVIOUS PART: {before}

EVENTS OF THIS PART:
{beats}

TRANSCRIPT OF THIS PART:
{window_text(window)}
"""


# --- script checks ----------------------------------------------------------

def normalize_segments(script: EpisodeScript, window: dict, guide: StoryGuide) -> list[dict]:
    """Keep the spoken order; clamp scene times to the window and make them move forward."""
    genders = {c.burmese_name.strip(): c.gender for c in guide.characters}
    out: list[dict] = []
    cursor = window["start"]
    for seg in script.segments:
        text = " ".join(seg.text.split())
        if not text:
            continue
        start = min(max(seg.source_start, cursor), window["end"])
        end = min(max(seg.source_end, start), window["end"])
        cursor = start
        speaker = (seg.speaker or "").strip() if seg.role == DIALOGUE else ""
        out.append({
            "role": seg.role,
            "speaker": speaker or None,
            "speaker_gender": genders.get(speaker, "unknown") if seg.role == DIALOGUE else None,
            "text": text,
            "source_start": round(start, 2),
            "source_end": round(end, 2),
        })
    return out


def check_segments(segments: list[dict], window: dict, budget: int) -> tuple[float, list[str]]:
    """Return (penalty, problems). No problems means the script can be used as it is."""
    if not segments:
        return 100.0, ["The script is empty."]
    penalty = 0.0
    problems: list[str] = []

    length = sum(compact_len(s["text"]) for s in segments)
    off = length / budget - 1
    if abs(off) > LENGTH_TOLERANCE:
        penalty += abs(off) * 5
        verb = "Add" if off < 0 else "Remove"
        problems.append(
            f"The text has {length} characters without spaces but needs about {budget}. "
            f"{verb} about {abs(budget - length)} characters."
        )

    share = sum(s["role"] == DIALOGUE for s in segments) / len(segments)
    if share > MAX_DIALOGUE_SHARE:
        penalty += 1 + share
        problems.append(f"{share:.0%} of segments are dialogue; the maximum is {MAX_DIALOGUE_SHARE:.0%}.")
    elif share < MIN_DIALOGUE_SHARE:
        penalty += 0.3
        problems.append(f"Only {share:.0%} of segments are dialogue; aim for 15-25%.")
    if segments[0]["role"] != NARRATOR:
        penalty += 0.2
        problems.append("The first segment must be the narrator.")
    if any(s["role"] == DIALOGUE and not s["speaker"] for s in segments):
        penalty += 0.3
        problems.append("Every dialogue segment needs a speaker.")

    reached = (segments[-1]["source_end"] - window["start"]) / (window["end"] - window["start"])
    if reached < 0.85:
        penalty += 1 - reached
        problems.append(f"The script stops {reached:.0%} into this part; cover it to the end.")

    if any(CJK.search(s["text"]) for s in segments):
        penalty += 0.5
        problems.append("Some text contains Chinese characters; write it in Burmese script.")
    return penalty, problems


# --- Gemini calls -----------------------------------------------------------

def ask(client, model: str, prompt: str, schema, temperature: float):
    """generate_json, remembered in work/ so a crashed run continues where it stopped."""
    key = hashlib.sha256(f"{model}\n{schema.__name__}\n{prompt}".encode("utf-8")).hexdigest()[:24]
    cached = CACHE_DIR / f"{key}.json"
    if cached.exists() and os.environ.get("FORCE_GEMINI") != "1":
        return schema.model_validate_json(cached.read_text(encoding="utf-8"))
    result = generate_json(client, model, prompt, schema, temperature)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached.write_text(result.model_dump_json(), encoding="utf-8")
    return result


def write_episode(
    client, model: str, window: dict, index: int, notes: list[WindowNotes], guide: StoryGuide
) -> dict:
    # a very short source has less footage than 90 seconds of speech would need
    seconds = min(episode_seconds(), max(15.0, (window["end"] - window["start"]) / SPEED))
    budget = char_budget(seconds)
    base_prompt = prompt = script_prompt(window, index, notes, guide, budget)

    best: tuple[float, EpisodeScript, list[dict], list[str]] | None = None
    for _ in range(WRITE_ATTEMPTS):
        script = ask(client, model, prompt, EpisodeScript, 0.6)
        segments = normalize_segments(script, window, guide)
        penalty, problems = check_segments(segments, window, budget)
        if best is None or penalty < best[0]:
            best = (penalty, script, segments, problems)
        if not problems:
            break
        prompt = (
            f"{base_prompt}\nYOUR PREVIOUS DRAFT:\n{script.model_dump_json()}\n\n"
            "Rewrite the full script and fix these problems:\n- " + "\n- ".join(problems)
        )

    _, script, segments, problems = best
    length = sum(compact_len(s["text"]) for s in segments)
    if length < budget * MIN_USABLE_LENGTH:
        raise RuntimeError(
            f"Part {index + 1}: best script has {length} characters but needs about {budget}"
        )
    for problem in problems:
        print(f"[WARN] Part {index + 1:02d}: {problem}")

    spoken = sum(s["role"] == DIALOGUE for s in segments)
    print(
        f"Part {index + 1:02d}: source {window['start']:.0f}-{window['end']:.0f}s, "
        f"{length}/{budget} characters, {len(segments)} segments ({spoken} dialogue)"
    )
    return {
        "part_index": index + 1,
        "title": script.title,
        "hook": script.hook,
        "source_window": {"start": window["start"], "end": window["end"]},
        "target_seconds": round(seconds, 1),
        "segments": segments,
        "on_screen_text": script.on_screen_text,
    }


def plan(client, model: str, notes_model: str, transcript: dict) -> list[dict]:
    windows = build_windows(transcript["segments"], episode_source_seconds())
    total = len(windows)
    print(f"Transcript 0-{windows[-1]['end']:.0f}s -> {total} episodes")

    source_dur = transcript.get("source_duration")
    if source_dur and source_dur - windows[-1]["end"] > 30:
        print(
            f"[NOTE] No speech after {windows[-1]['end']:.0f}s of {source_dur:.0f}s "
            "(usually an outro); the last episode ends where the speech ends."
        )

    with ThreadPoolExecutor(PARALLEL_CALLS) as pool:
        notes = list(pool.map(
            lambda k: ask(client, notes_model, notes_prompt(windows[k], k + 1, total), WindowNotes, 0.2),
            range(total),
        ))
        guide = ask(client, notes_model, guide_prompt(notes), StoryGuide, 0.2)
        return list(pool.map(
            lambda k: write_episode(client, model, windows[k], k, notes, guide), range(total)
        ))


def main() -> None:
    load_dotenv(CODE_DIR / ".env")
    transcript = json.loads((BASE_DIR / "transcript.json").read_text(encoding="utf-8"))
    source_mp4 = BASE_DIR / "source.mp4"
    if "source_duration" not in transcript and source_mp4.exists():
        transcript["source_duration"] = get_duration(source_mp4)
    model = os.environ.get("GEMINI_PLAN_MODEL") or DEFAULT_PLAN_MODEL
    notes_model = os.environ.get("GEMINI_NOTES_MODEL") or DEFAULT_NOTES_MODEL
    episodes = plan(genai.Client(), model, notes_model, transcript)
    (BASE_DIR / "episodes.json").write_text(
        json.dumps(episodes, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved {len(episodes)} episode plans ({model}) -> episodes.json")


if __name__ == "__main__":
    main()
