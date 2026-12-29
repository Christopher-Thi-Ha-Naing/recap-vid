"""Polish the Burmese of each episode, a few episodes per Gemini call.

The reviewer only returns text. Roles, speakers, order and scene times stay as planned,
and a rewrite that drops lines or changes the length too much is not used.
"""
import json
import os
from pathlib import Path

from google import genai
from pydantic import BaseModel

from plan_episodes import CJK, ask
from recap_common import compact_len

DEFAULT_REVIEW_MODEL = "gemini-3.8-flash"
EPISODES_PER_CALL = 4
MIN_RATIO = 0.93
MAX_RATIO = 1.07

SYSTEM_PROMPT = """
You are a strict editor for Burmese vertical recap videos (9:16), read aloud by edge-tts.
Below are episodes as numbered lines, in spoken order. Return every episode with the same
part_index, its title, and every line with the same id, with the text corrected.

Rules:
1. Keep Burmese natural and easy to read in short subtitles; put spaces between phrases.
2. Remove awkward English filler or broken punctuation that hurts TTS. No Chinese characters.
3. Lines with role "dialogue" are spoken by that character in first person: keep them so.
4. Return every id of every episode exactly once. Do not merge, split, drop or add lines.
5. Length (STRICT): keep each line about as long as it is now. Episodes are timed to their
   length, so do not summarise and do not pad.
""".strip()


class ReviewedLine(BaseModel):
    id: int
    text: str


class ReviewedEpisode(BaseModel):
    part_index: int
    title: str
    lines: list[ReviewedLine]


class ReviewedBatch(BaseModel):
    episodes: list[ReviewedEpisode]


def load_env_file(env_path: Path | None = None) -> None:
    target = env_path or (Path(__file__).resolve().parent / ".env")
    if not target.exists():
        return
    for raw_line in target.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().lstrip("\ufeff")
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ[key] = val


def apply_review(ep: dict, reviewed: ReviewedEpisode) -> tuple[dict, str]:
    """Return (episode, reason the review was rejected or "")."""
    segments = ep["segments"]
    texts = {line.id: " ".join(line.text.split()) for line in reviewed.lines}
    if len(reviewed.lines) != len(segments) or set(texts) != set(range(1, len(segments) + 1)):
        return ep, "lines were dropped or added"
    if not all(texts.values()):
        return ep, "some lines are empty"
    if any(CJK.search(t) for t in texts.values()):
        return ep, "text contains Chinese characters"
    before = sum(compact_len(s["text"]) for s in segments)
    ratio = sum(compact_len(t) for t in texts.values()) / before
    if not MIN_RATIO <= ratio <= MAX_RATIO:
        return ep, f"length changed to {ratio:.0%}"
    new_segments = [{**s, "text": texts[i]} for i, s in enumerate(segments, start=1)]
    return {**ep, "title": reviewed.title.strip() or ep["title"], "segments": new_segments}, ""


def review_batch(client, model: str, batch: list[dict]) -> list[dict]:
    draft = json.dumps([
        {
            "part_index": ep["part_index"],
            "title": ep["title"],
            "lines": [
                {"id": i, "role": s["role"], "speaker": s["speaker"], "text": s["text"]}
                for i, s in enumerate(ep["segments"], start=1)
            ],
        }
        for ep in batch
    ], ensure_ascii=False)
    answer = ask(client, model, f"{SYSTEM_PROMPT}\n\nEPISODES:\n{draft}", ReviewedBatch, 0.2)
    by_part = {r.part_index: r for r in answer.episodes}

    results = []
    for ep in batch:
        reviewed = by_part.get(ep["part_index"])
        result, rejected = apply_review(ep, reviewed) if reviewed else (ep, "part is missing")
        if rejected:
            print(f"[WARN] Part {ep['part_index']:02d}: review not used ({rejected}); keeping the draft")
        results.append(result)
    return results


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    load_env_file(base_dir / ".env")

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY or GOOGLE_API_KEY not found in environment or .env")

    review_model = os.environ.get("GEMINI_REVIEW_MODEL") or DEFAULT_REVIEW_MODEL

    src_path = base_dir / "episodes.json"
    if not src_path.exists():
        raise FileNotFoundError("episodes.json not found")

    episodes = json.loads(src_path.read_text(encoding="utf-8-sig"))
    if not isinstance(episodes, list) or not episodes:
        raise ValueError("episodes.json must contain a non-empty JSON array")
    if not all(ep.get("segments") for ep in episodes):
        raise ValueError("episodes.json has no `segments`. Run: python run_pipeline.py --force-plan")

    client = genai.Client(api_key=api_key)
    reviewed: list[dict] = []
    for i in range(0, len(episodes), EPISODES_PER_CALL):
        reviewed += review_batch(client, review_model, episodes[i:i + EPISODES_PER_CALL])

    out_path = base_dir / "episodes_reviewed.json"
    out_path.write_text(
        json.dumps(reviewed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Reviewed {len(reviewed)} episodes ({review_model}) -> {out_path}")


if __name__ == "__main__":
    main()
