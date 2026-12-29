import json
import os
import subprocess

from faster_whisper import WhisperModel

from recap_common import BASE_DIR

SOURCE_MP4 = BASE_DIR / "source.mp4"
AUDIO_WAV = BASE_DIR / "audio.wav"

# audio.wav မရှိရင် source.mp4 ထဲကနေ ffmpeg နဲ့ ထုတ်ယူမယ်
if not AUDIO_WAV.exists():
    if not SOURCE_MP4.exists():
        raise FileNotFoundError(f"Neither {AUDIO_WAV.name} nor {SOURCE_MP4.name} found")
    print(f"Extracting {AUDIO_WAV.name} from {SOURCE_MP4.name} ...")
    # Renamed only when complete, so a stopped run cannot leave half an audio.wav behind
    partial_wav = BASE_DIR / "audio.partial.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(SOURCE_MP4), "-vn", "-ac", "1", "-ar", "16000", str(partial_wav)],
        check=True,
    )
    os.replace(partial_wav, AUDIO_WAV)

# CPU သုံးရင် compute_type="int8" က Windows မှာ ပိုမြန်ပြီး ပေါ့ပါးတယ်
model = WhisperModel("small", device="cpu", compute_type="int8")

segments, info = model.transcribe(str(AUDIO_WAV), word_timestamps=True)

data = {
    "language": info.language,
    "source_duration": round(info.duration, 2),
    "segments": [],
}

shown = -1
for seg in segments:
    percent = min(100, int(seg.end / info.duration * 100)) if info.duration else 0
    if percent > shown:
        shown = percent
        print(f"[PROGRESS] {percent}%", flush=True)
    data["segments"].append({
        "start": round(seg.start, 2),
        "end": round(seg.end, 2),
        "text": seg.text.strip(),
        "words": [
            {
                "word": w.word.strip(),
                "start": round(w.start, 2),
                "end": round(w.end, 2),
            }
            for w in (seg.words or [])
        ],
    })

with open(BASE_DIR / "transcript.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

print(f"Done! Language: {info.language}, segments: {len(data['segments'])}")
