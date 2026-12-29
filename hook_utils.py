"""Shared settings for how each episode's `hook` is used.

run_pipeline.py sets these env vars from its --hook / --hook-seconds options:
  HOOK_MODE     title (default) | voice | both | none
  HOOK_SECONDS  how long the big title stays on screen (default 3)
"""
import os
from pathlib import Path

HOOK_MODES = ("title", "voice", "both", "none")
DEFAULT_HOOK_MODE = "title"
DEFAULT_HOOK_SECONDS = 3.0

TITLE_FONT = "Myanmar Text"


def hook_mode() -> str:
    mode = (os.environ.get("HOOK_MODE") or DEFAULT_HOOK_MODE).strip().lower()
    return mode if mode in HOOK_MODES else DEFAULT_HOOK_MODE


def hook_seconds() -> float:
    try:
        return max(0.5, float(os.environ.get("HOOK_SECONDS") or DEFAULT_HOOK_SECONDS))
    except ValueError:
        return DEFAULT_HOOK_SECONDS


def get_hook(ep: dict) -> str:
    return (ep.get("hook") or "").strip()


def spoken_segments(ep: dict) -> list[dict]:
    """Segments to read aloud, in order, with the hook first in voice/both mode."""
    segments = ep.get("segments")
    if not segments:
        raise ValueError(
            f"Part {ep.get('part_index')} has no `segments` (made by an older version). "
            "Run: python run_pipeline.py --force-plan"
        )
    hook = get_hook(ep)
    if hook and hook_mode() in ("voice", "both"):
        first = segments[0]
        opening = {
            "role": "narrator", "speaker": None, "speaker_gender": None, "text": hook,
            "source_start": first["source_start"], "source_end": first["source_end"],
        }
        return [opening, *segments]
    return segments


def shows_title() -> bool:
    return hook_mode() in ("title", "both")


def _ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def write_hook_title_ass(hook: str, ass_path: Path, seconds: float) -> Path:
    """Big yellow title at the top of a 1080x1920 frame, with a short fade in/out."""
    text = (
        hook.replace("\\", "/").replace("{", "(").replace("}", ")")
        .replace("\r", "").replace("\n", r"\N")
    )
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,{TITLE_FONT},84,&H0000FFFF,&H0000FFFF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,6,3,8,70,70,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,{_ass_time(0)},{_ass_time(seconds)},Hook,,0,0,0,,{{\\fad(200,300)}}{text}
"""
    ass_path.write_text(ass, encoding="utf-8")
    return ass_path
