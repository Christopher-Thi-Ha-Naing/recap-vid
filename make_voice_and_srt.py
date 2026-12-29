"""Speak every segment, join them, and record where each one really is in voice_XX.wav.

Writes voice_XX.wav, voice_XX.srt and voice_XX.json (the timeline the srt and render steps use).
"""
import asyncio
import json
import os
import subprocess
from pathlib import Path

import edge_tts

from hook_utils import spoken_segments
from recap_common import (
    BASE_DIR, DIALOGUE, assign_voices, build_timeline, get_duration, timeline_to_srt,
    tts_settings, voice_signature,
)

TTS_ATTEMPTS = 4
PARALLEL_TTS = 4

# edge-tts adds ~0.2s of silence before and ~0.6s after every clip
_TRIM = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03"
TRIM_FILTER = f"{_TRIM},areverse,{_TRIM},areverse"
WAV_ARGS = ["-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le"]


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


async def synth_all(segments: list[dict], settings: list[dict], paths: list[Path]) -> None:
    limit = asyncio.Semaphore(PARALLEL_TTS)

    async def one(seg: dict, setting: dict, path: Path) -> None:
        async with limit:
            for attempt in range(1, TTS_ATTEMPTS + 1):
                try:
                    await edge_tts.Communicate(seg["text"], **setting).save(str(path))
                    return
                except Exception as e:  # edge-tts drops connections now and then
                    if attempt == TTS_ATTEMPTS:
                        raise
                    print(f"[RETRY] edge-tts {path.name}: {type(e).__name__}")
                    await asyncio.sleep(2 * attempt)

    await asyncio.gather(*(one(*job) for job in zip(segments, settings, paths)))


def join_segments(wavs: list[Path], segments: list[dict], out_wav: Path, work_dir: Path) -> list[dict]:
    """Concatenate the wavs with gaps between them; return the measured timeline."""
    timeline = build_timeline(segments, [get_duration(w) for w in wavs])
    entries: list[Path] = []
    for wav, seg in zip(wavs, timeline):
        entries.append(wav)
        if seg["gap_after"]:
            gap = work_dir / f"gap_{round(seg['gap_after'] * 1000)}.wav"
            if not gap.exists():
                ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                       "-t", f"{seg['gap_after']:.3f}", *WAV_ARGS, str(gap))
            entries.append(gap)

    list_file = work_dir / "concat.txt"
    list_file.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in entries), encoding="utf-8"
    )
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_wav))

    drift = get_duration(out_wav) - timeline[-1]["end"]
    if abs(drift) > 0.05:
        raise RuntimeError(f"{out_wav.name} is {drift:+.3f}s off its timeline")
    return timeline


def make_voice(ep: dict, voices: dict[str, dict]) -> dict:
    idx = f"{int(ep['part_index']):02d}"
    wav_path = BASE_DIR / f"voice_{idx}.wav"
    json_path = BASE_DIR / f"voice_{idx}.json"
    srt_path = BASE_DIR / f"voice_{idx}.srt"

    segments = spoken_segments(ep)
    settings = [tts_settings(s, voices) for s in segments]
    signature = voice_signature(segments, settings)
    if wav_path.exists() and json_path.exists() and os.environ.get("FORCE_VOICES") != "1":
        saved = json.loads(json_path.read_text(encoding="utf-8"))
        if saved["signature"] == signature:
            print(f"[SKIP] Part {idx}: voice is up to date")
            return saved

    json_path.unlink(missing_ok=True)  # a half-made voice must not look finished
    work_dir = BASE_DIR / "work" / f"tts_{idx}"
    work_dir.mkdir(parents=True, exist_ok=True)
    mp3s = [work_dir / f"seg_{i:03d}.mp3" for i in range(len(segments))]
    asyncio.run(synth_all(segments, settings, mp3s))
    wavs = [p.with_suffix(".wav") for p in mp3s]
    for mp3, wav in zip(mp3s, wavs):
        ffmpeg("-i", str(mp3), "-af", TRIM_FILTER, *WAV_ARGS, str(wav))

    timeline = join_segments(wavs, segments, wav_path, work_dir)
    result = {"signature": signature, "duration": get_duration(wav_path), "segments": timeline}
    srt_path.write_text(timeline_to_srt(timeline), encoding="utf-8")
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    spoken = sum(s["role"] == DIALOGUE for s in segments)
    print(f"Done Part {idx}: {result['duration']:.2f}s, {len(segments)} segments ({spoken} dialogue)")
    target = ep.get("target_seconds")
    if target and abs(result["duration"] / target - 1) > 0.2:
        print(f"[WARN] Part {idx}: {result['duration']:.0f}s, but the target is {target:.0f}s")
    return result


def main() -> None:
    reviewed_path = BASE_DIR / "episodes_reviewed.json"
    if not reviewed_path.exists():
        raise FileNotFoundError("episodes_reviewed.json not found")
    episodes = json.loads(reviewed_path.read_text(encoding="utf-8-sig"))
    if not isinstance(episodes, list) or not episodes:
        raise ValueError("episodes_reviewed.json must contain a non-empty list")

    voices = assign_voices(episodes)
    for speaker, spec in voices.items():
        print(f"[VOICE] {speaker or '(no name)'}: {spec['voice']} {spec.get('pitch', '+0Hz')}")
    for ep in episodes:
        make_voice(ep, voices)


if __name__ == "__main__":
    main()
