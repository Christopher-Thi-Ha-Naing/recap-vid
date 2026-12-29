"""Shared pieces of the recap pipeline: length budget, voices, spoken timeline, SRT.

Settings (environment variables, all optional):
  EPISODE_SECONDS         spoken length to aim for per episode (default 90)
  EPISODE_SOURCE_SECONDS  how much source video one episode retells (default 300)
  RECAP_PROJECT_DIR       folder with source.mp4 and all results (default: this folder)
  TTS_VOICE / TTS_RATE    narrator voice and rate (default my-MM-ThihaNeural, +30%)
An optional voices.json in the project folder overrides voices, see load_voice_config().
"""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
BASE_DIR = Path(os.environ.get("RECAP_PROJECT_DIR") or CODE_DIR).resolve()

NARRATOR = "narrator"
DIALOGUE = "dialogue"
MAX_DIALOGUE_SHARE = 0.25

# How much faster than real time the source footage is shown
SPEED = 1.5

# Silence inserted between spoken segments (edge-tts's own padding is trimmed off first)
SPEAKER_SWITCH_GAP = 0.32
SAME_SPEAKER_GAP = 0.15

# Burmese characters (without spaces) my-MM-ThihaNeural speaks per second at rate +0%, pauses included
BASE_CHARS_PER_SECOND = 15.7

VOICE_DEFAULTS = {
    # rate_delta is added to the narrator's rate, in percentage points
    "male": [
        {"voice": "my-MM-ThihaNeural", "pitch": "-18Hz", "rate_delta": -8},
        {"voice": "my-MM-ThihaNeural", "pitch": "+18Hz", "rate_delta": 2},
        {"voice": "my-MM-ThihaNeural", "pitch": "-30Hz", "rate_delta": -14},
    ],
    "female": [
        {"voice": "my-MM-NilarNeural", "pitch": "+0Hz", "rate_delta": 0},
        {"voice": "my-MM-NilarNeural", "pitch": "+20Hz", "rate_delta": 3},
        {"voice": "my-MM-NilarNeural", "pitch": "-15Hz", "rate_delta": -6},
    ],
    "speakers": {},
}


def _env_float(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name) or default)
    except ValueError:
        return default
    return value if value > 0 else default


def episode_seconds() -> float:
    return _env_float("EPISODE_SECONDS", 90.0)


def episode_source_seconds() -> float:
    return _env_float("EPISODE_SOURCE_SECONDS", 300.0)


def narrator_voice() -> str:
    return os.environ.get("TTS_VOICE") or "my-MM-ThihaNeural"


def narrator_rate() -> int:
    match = re.fullmatch(r"\s*([+-]?\d+)\s*%?\s*", os.environ.get("TTS_RATE") or "+30%")
    if not match:
        raise ValueError(f"TTS_RATE must look like +30%, got {os.environ.get('TTS_RATE')!r}")
    return int(match.group(1))


def compact_len(text: str) -> int:
    return len("".join(text.split()))


def char_budget(seconds: float) -> int:
    """How many Burmese characters (spaces not counted) fill `seconds` of speech."""
    return round(seconds * BASE_CHARS_PER_SECOND * (1 + narrator_rate() / 100))


def get_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    )
    return float(out.strip())


# --- voices -----------------------------------------------------------------

def load_voice_config(path: Path | None = None) -> dict:
    """VOICE_DEFAULTS, overridden by voices.json if present. Example:

    {"speakers": {"ကျားကြီး": {"voice": "my-MM-ThihaNeural", "pitch": "-35Hz", "rate_delta": -15}}}

    "male" / "female" replace the pools used for speakers that are not listed by name.
    """
    path = path or BASE_DIR / "voices.json"
    config = dict(VOICE_DEFAULTS)
    if path.exists():
        config.update(json.loads(path.read_text(encoding="utf-8-sig")))
    return config


def assign_voices(episodes: list[dict], config: dict | None = None) -> dict[str, dict]:
    """Give each dialogue speaker one voice, the same in every episode."""
    config = config or load_voice_config()
    voices: dict[str, dict] = {}
    used = {"male": 0, "female": 0}
    for ep in episodes:
        for seg in ep.get("segments", []):
            speaker = seg.get("speaker") or ""
            if seg["role"] != DIALOGUE or speaker in voices:
                continue
            if speaker in config["speakers"]:
                voices[speaker] = config["speakers"][speaker]
                continue
            pool = "female" if seg.get("speaker_gender") == "female" else "male"
            voices[speaker] = config[pool][used[pool] % len(config[pool])]
            used[pool] += 1
    return voices


def tts_settings(seg: dict, voices: dict[str, dict]) -> dict[str, str]:
    """edge_tts.Communicate arguments for one segment."""
    if seg["role"] == NARRATOR:
        return {"voice": narrator_voice(), "rate": f"{narrator_rate():+d}%", "pitch": "+0Hz"}
    spec = voices[seg.get("speaker") or ""]
    return {
        "voice": spec["voice"],
        "rate": f"{narrator_rate() + int(spec.get('rate_delta', 0)):+d}%",
        "pitch": spec.get("pitch", "+0Hz"),
    }


def voice_signature(segments: list[dict], settings: list[dict]) -> str:
    """Changes whenever the spoken text, order, voices, gaps or source scenes change."""
    payload = json.dumps(
        [segments, settings, SPEAKER_SWITCH_GAP, SAME_SPEAKER_GAP],
        ensure_ascii=False, sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# --- timeline and subtitles -------------------------------------------------

def _same_turn(a: dict, b: dict) -> bool:
    return (a["role"], a.get("speaker")) == (b["role"], b.get("speaker"))


def build_timeline(segments: list[dict], durations: list[float]) -> list[dict]:
    """Place measured segments one after another, with a gap between neighbours."""
    if len(segments) != len(durations):
        raise ValueError("one duration per segment is required")
    timeline: list[dict] = []
    cursor = 0.0
    for i, (seg, dur) in enumerate(zip(segments, durations)):
        gap = 0.0
        if i + 1 < len(segments):
            gap = SAME_SPEAKER_GAP if _same_turn(seg, segments[i + 1]) else SPEAKER_SWITCH_GAP
        timeline.append({**seg, "start": cursor, "end": cursor + dur, "gap_after": gap})
        cursor += dur + gap
    return timeline


def split_cues(text: str, max_chars: int = 60) -> list[str]:
    """Split at sentence ends, then at spaces, so a Burmese syllable is never cut."""
    cues: list[str] = []
    for sentence in re.split(r"(?<=[။!?！？])\s*|\n+", text.strip()):
        line = ""
        for word in sentence.split():
            if line and compact_len(line) + compact_len(word) > max_chars:
                cues.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        if line:
            cues.append(line)
    return cues


def fmt_srt_time(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def timeline_to_srt(timeline: list[dict]) -> str:
    """Cues start and end with the measured audio of their own segment."""
    entries: list[str] = []
    for seg in timeline:
        cues = split_cues(seg["text"])
        total = sum(compact_len(c) for c in cues)
        span = seg["end"] - seg["start"]
        done = 0
        for i, cue in enumerate(cues):
            start = seg["start"] + span * done / total
            done += compact_len(cue)
            end = seg["start"] + span * done / total
            if i == 0 and seg["role"] == DIALOGUE and seg.get("speaker"):
                cue = f"{seg['speaker']}: {cue}"
            entries.append(
                f"{len(entries) + 1}\n{fmt_srt_time(start)} --> {fmt_srt_time(end)}\n{cue}\n"
            )
    return "\n".join(entries)
