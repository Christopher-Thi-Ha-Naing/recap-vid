# Recap video pipeline

One long `source.mp4` -> short 9:16 Burmese recap videos in `out/part_XX.mp4`.
See README.md for the steps, setup and commands.

## Commands
- Python: always `.\.venv\Scripts\python.exe` (Windows, PowerShell)
- Tests: `.\.venv\Scripts\python.exe -m unittest test_pipeline test_webapp -v` (offline, seconds). Run after every code change.
- Pipeline: `run_pipeline.py`. It uses Gemini quota, takes a long time and can move or
  replace results, so ask before running it.

## Secrets
- Never print, log, copy or commit the contents of `.env`. Only `.env.example` is tracked.
- The API key stays on the PC/server. Never send it to a browser or mobile client.
- Before a commit, check `git status` for secrets, media and generated files. Do not `git add -f` ignored files.

## Code map
- `run_pipeline.py`: runs each step as a subprocess, skips current ones, archives old results, cleans up
- `recap_common.py`: length budget, voices, timeline, SRT; its docstring lists settings
- `hook_utils.py`: hook title / spoken hook settings
- `gemini_retry.py`: Gemini calls, retries, daily-limit stop
- `webapp/`: FastAPI server and phone page. `projects.py` (folders), `jobs.py` (one run at a time), `server.py` (API), `static/` (page)
- `plan_episodes.py`: transcript windows -> notes -> story guide -> episode scripts

## Rules that must stay true
- Every transcript line belongs to exactly one episode window.
- The review step may change text only: not roles, speakers, order or scene times.
- `voice_XX.json` is the measured timeline. Subtitles and clips come from it, never from estimates.
- Clips only move forward and never repeat footage.
- Read and write text as UTF-8; the content is Burmese.
- `work/gemini_cache` lets an interrupted run continue without repeating Gemini calls.

## Web app
- `RECAP_PROJECT_DIR` tells the pipeline which folder to use. Data paths use `BASE_DIR`; code and `.env` use `CODE_DIR`.
- The app runs `run_pipeline.py` twice: `--until-step review`, then `--from-step voices` after the hooks are edited.
- Every `/api/` route except login must depend on `signed_in`; a test checks this.
- The page must put text in with `textContent`, never `innerHTML`.
- The page is in English and Burmese: show text with `label()` or `t()` and add the Burmese to `static/i18n.js`. A test checks this.
- It is for a home network only: plain HTTP with one access code.

## Before you change things
- One run at a time per folder. Before running the pipeline or editing its scripts, check that no run is active.
