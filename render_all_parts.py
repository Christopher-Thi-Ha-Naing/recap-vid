import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hook_utils import get_hook, hook_seconds, shows_title, write_hook_title_ass
from recap_common import SPEED, get_duration

FPS = 30
PARALLEL_CLIPS = 3
SUB_FONT = "Myanmar Text"   # Padauk / Noto Sans Myanmar ရှိရင် ပြောင်းနိုင်တယ်


def escape_ffmpeg_subtitle_path(srt_path: Path) -> str:
    p = srt_path.resolve().as_posix()
    return p.replace(":", r"\:")


def plan_clips(
    timeline: list[dict], voice_dur: float, window: tuple[float, float]
) -> tuple[list[dict], float]:
    """One clip per spoken segment, lasting exactly as long as its audio plus the gap after it.

    Each clip starts at the segment's own scene when possible. Clips only move forward and
    never reuse footage: a clip starts late enough to clear the previous one and early enough
    to leave footage for the rest. Returns (clips, playback speed); the speed only drops
    below SPEED when the window is shorter than the audio needs.
    """
    win_start, win_end = window
    speed = min(SPEED, (win_end - win_start) / voice_dur)
    ends = [seg["start"] for seg in timeline[1:]] + [voice_dur]

    clips: list[dict] = []
    cursor = win_start
    slot_start = 0.0
    for seg, slot_end in zip(timeline, ends):
        latest = win_end - (voice_dur - slot_start) * speed
        start = max(cursor, min(seg["source_start"], latest))
        source_dur = (slot_end - slot_start) * speed
        # Frames are counted from the running total, so rounding never adds up
        frames = round(slot_end * FPS) - round(slot_start * FPS)
        clips.append({"start": start, "source_dur": source_dur, "frames": frames})
        cursor = start + source_dur
        slot_start = slot_end
    return clips, speed


def is_current(final_out: Path, *inputs: Path) -> bool:
    """True if the rendered part is newer than the voice and subtitles it was made from."""
    return final_out.exists() and all(
        final_out.stat().st_mtime >= p.stat().st_mtime for p in inputs
    )


def render_episode(
    ep: dict,
    source_mp4: Path,
    source_dur: float,
    bgm_path: Path,
    work_dir: Path,
    out_dir: Path,
) -> None:
    idx = f"{int(ep['part_index']):02d}"
    final_out = out_dir / f"part_{idx}.mp4"
    voice_wav = Path(f"voice_{idx}.wav")
    timeline_path = Path(f"voice_{idx}.json")
    my_srt = Path(f"voice_{idx}.srt")
    for needed in (voice_wav, timeline_path, my_srt):
        if not needed.exists():
            raise FileNotFoundError(f"{needed} not found - run make_voice_and_srt.py first")

    if is_current(final_out, voice_wav, timeline_path, my_srt) and os.environ.get("FORCE_RENDER") != "1":
        print(f"[SKIP] {final_out} is up to date")
        return

    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))["segments"]
    voice_dur = get_duration(voice_wav)
    window = (ep["source_window"]["start"], min(ep["source_window"]["end"], source_dur))
    clips, speed = plan_clips(timeline, voice_dur, window)

    # The background is blurred at quarter size: same look, about twice as fast
    vf = (
        f"[0:v]setpts=(PTS-STARTPTS)/{speed:.6f},fps={FPS},split[a][b];"
        "[a]scale=270:480:force_original_aspect_ratio=increase,"
        "crop=270:480,boxblur=5:5,scale=1080:1920[bg];"
        "[b]scale=1080:-2:force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,"
        "tpad=stop_mode=clone:stop_duration=1,format=yuv420p[v]"
    )

    def cut_clip(number: int, clip: dict) -> Path:
        clip_out = work_dir / f"clip_{idx}_{number:03d}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{clip['start']:.3f}",
                "-t", f"{clip['source_dur'] + 0.1:.3f}",
                "-i", str(source_mp4),
                "-filter_complex", vf,
                "-map", "[v]",
                "-an",
                "-frames:v", str(clip["frames"]),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                str(clip_out),
            ],
            check=True,
        )
        return clip_out

    clips = [c for c in clips if c["frames"] > 0]
    with ThreadPoolExecutor(PARALLEL_CLIPS) as pool:  # map() keeps the clips in order
        clip_paths = list(pool.map(cut_clip, range(1, len(clips) + 1), clips))

    list_file = work_dir / f"concat_{idx}.txt"
    list_file.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
        encoding="utf-8",
    )

    concat_video = work_dir / f"concat_{idx}.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0",
            "-i", str(list_file),
            "-c:v", "copy",
            str(concat_video),
        ],
        check=True,
    )

    sub_escaped = escape_ffmpeg_subtitle_path(my_srt)
    sub_filter = (
        f"subtitles='{sub_escaped}':force_style="
        f"'PlayResX=1080,PlayResY=1920,"
        f"FontName={SUB_FONT},FontSize=52,Bold=0,"
        "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
        "BackColour=&H80000000,BorderStyle=3,Outline=2,Shadow=0,"
        "Alignment=2,MarginV=240'"
    )

    # Hook ကို ဗီဒီယိုအစမှာ စာလုံးကြီး title အဖြစ် ပြမယ် (--hook title / both)
    hook = get_hook(ep)
    if hook and shows_title():
        hook_ass = write_hook_title_ass(
            hook, work_dir / f"hook_{idx}.ass", min(hook_seconds(), voice_dur)
        )
        sub_filter += f",subtitles='{escape_ffmpeg_subtitle_path(hook_ass)}'"
        print(f"[HOOK] Part {idx}: title for {min(hook_seconds(), voice_dur):.1f}s")

    partial_out = work_dir / f"part_{idx}.mp4"
    if bgm_path.exists():
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(concat_video),
            "-i", str(voice_wav),
            "-stream_loop", "-1", "-i", str(bgm_path),
            "-filter_complex",
            f"[0:v]{sub_filter}[vout];"
            f"[1:a]volume=1.0[voice];"
            f"[2:a]volume=0.12[bgm];"
            f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{voice_dur:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            str(partial_out),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(concat_video),
            "-i", str(voice_wav),
            "-vf", sub_filter,
            "-map", "0:v:0", "-map", "1:a:0",
            "-t", f"{voice_dur:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            str(partial_out),
        ]

    subprocess.run(cmd, check=True)
    os.replace(partial_out, final_out)
    print(f"Rendered -> {final_out}")


def main() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("ffmpeg / ffprobe not found in PATH")

    source_mp4 = Path("source.mp4")
    source_dur = get_duration(source_mp4)
    bgm_path = Path("bgm.mp3")
    work_dir = Path("work")
    out_dir = Path("out")
    work_dir.mkdir(exist_ok=True)
    out_dir.mkdir(exist_ok=True)

    episodes = json.loads(Path("episodes_reviewed.json").read_text(encoding="utf-8-sig"))
    for ep in episodes:  # ပြီးသား part တွေကို render_episode ထဲမှာ skip လုပ်တယ်
        render_episode(ep, source_mp4, source_dur, bgm_path, work_dir, out_dir)


if __name__ == "__main__":
    main()
