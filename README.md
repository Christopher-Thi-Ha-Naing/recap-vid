# Recap Video Pipeline

Turns one long video into a series of short vertical (1080x1920) recap videos with
Burmese narration, character voices, subtitles and a hook title.

Run it from the command line, or from your phone with the web app (English and Burmese).

![The web app's front page on a PC](docs/front-page.png)

![The web app on a phone: projects, hook titles, a run in progress, and Burmese in dark mode](docs/phone.png)

The screenshots use demo projects.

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

## Web app (phone or PC)

```powershell
.\.venv\Scripts\python.exe -m webapp
```

It prints an address and an access code. Open the address on a phone on the same Wi-Fi.
If Windows Firewall asks, allow **private networks** only.

| Option | Use |
|---|---|
| `--local-only` | Open it on this PC only, not on phones |
| `--port 8080` | Use another port (default: 8000) |

### Making videos

1. **Create a project.** Every video has its own folder in `projects/`.
2. **Add the video:** upload it from the phone, or put it in `inbox/` on the PC and choose it.
3. **Write scripts:** transcribes the video and writes the parts with Gemini, then stops.
4. **Edit the hook titles** and, if you like, the settings.
5. **Make videos:** records the voices and renders the parts. This does not use Gemini.
6. **Watch or download** each part.

The buttons at the top right switch between light and dark mode, and between English and Burmese.
**How it works** explains the steps, and **Sign out** asks for the access code again on that device.

### Good to know

- One project runs at a time. **Stop** keeps finished work, and **Continue** carries on from there.
- Keep the PC awake and the app window open. Closing it stops the run.
- If Gemini's daily limit is reached, continue after it resets. Saved answers are reused.
- For background music, put `bgm.mp3` in the project's folder in `projects/`.
- For a new access code, stop the app, delete `.web_code` and start again.
- The connection is plain HTTP: use it on your own network, and never open the port to the internet.
- If something fails, open **Details** on the project page to see the log.

### Frontend files

Plain HTML, CSS and JavaScript in `webapp/static/`, with no build step. Edit a file and
reload the page.

| File | What it is |
|---|---|
| `index.html` | All the screens, with the header and footer |
| `style.css` | The look, with the colours of both themes at the top |
| `theme.js` | Light and dark mode, and remembering the choice |
| `app.js` | What the screens do, and the calls to the server |
| `i18n.js` | The Burmese text and the language button |
| `manifest.json`, `icon.svg` | Name and icon for the home screen |

## Test

```powershell
.\.venv\Scripts\python.exe -m unittest test_pipeline test_webapp -v
```

The tests work offline and use no API quota. They need `ffmpeg`.

## Privacy and rights

Transcript text is sent to Google Gemini, and narration text to Microsoft's online
text-to-speech service. Only use videos you have the right to use.
