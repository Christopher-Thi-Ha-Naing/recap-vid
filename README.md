# Recap Video Pipeline

Turns one long video into a series of short vertical (1080x1920) recap videos with
Burmese narration, character voices, subtitles and a hook title.

## How it works

| Step | Script | Result |
|---|---|---|
| transcribe | `transcribe.py` | `transcript.json` (faster-whisper, on the CPU) |
| plan | `plan_episodes.py` | `episodes.json` (Gemini) |
| review | `review_episodes.py` | `episodes_reviewed.json` (Gemini) |
| voices | `make_voice_and_srt.py` | `voice_XX.wav`, `.json`, `.srt` (edge-tts) |
| srt | `make_my_srt.py` | `voice_XX.srt` |
| render | `render_all_parts.py` | `out/part_XX.mp4` (ffmpeg) |

## Setup (Windows)

You need Python 3.13, a Gemini API key, and `ffmpeg` and `ffprobe` in PATH.
Subtitles use the "Myanmar Text" font.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and put in your key. Git ignores `.env`; never commit it.

## Use

Save your video as `source.mp4` in this folder. Optionally add `bgm.mp3` for background music.

```powershell
.\.venv\Scripts\python.exe run_pipeline.py
```

| Situation | Command |
|---|---|
| Continue after a stop or error | `run_pipeline.py` |
| New `source.mp4` | `run_pipeline.py --force-transcribe` |
| Same video, new plan | `run_pipeline.py --force-plan` |
| All options | `run_pipeline.py --help` |

- A new transcript or plan moves the previous results to `out/old_<timestamp>/`.
- If `audio.wav` is left over from a failed run, delete it before starting a new video.
- When continuing, leave out the `--force-...` options and keep the others you used.

## Use from your phone

```powershell
.\.venv\Scripts\python.exe -m webapp
```

It prints an address and an access code. Open the address on a phone on the same Wi-Fi.
If Windows Firewall asks, allow **private networks** only.

- Add a video from the phone, or put it in `inbox/` on the PC and choose it in the app.
- "Write scripts" stops so you can edit the hooks; "Make videos" does the rest.
- The button at the top right switches between English and Burmese.
- Every video has its own folder in `projects/`. One project runs at a time.
- Keep the PC awake and the window open. Closing it stops the run; you can continue later.
- For a new access code, stop the app, delete `.web_code` and start again.
- The connection is plain HTTP: use it on your own network, and never open the port to the internet.

## Test

```powershell
.\.venv\Scripts\python.exe -m unittest test_pipeline test_webapp -v
```

The tests work offline and use no API quota. They need `ffmpeg`.

## Privacy and rights

Transcript text is sent to Google Gemini, and narration text to Microsoft's online
text-to-speech service. Only use videos you have the right to use.
