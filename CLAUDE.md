# Recap video pipeline

One long `source.mp4` -> short 9:16 Burmese recap videos in `out/part_XX.mp4`.
See README.md for the steps, setup and commands.

## Commands
- Python: always `.\.venv\Scripts\python.exe` (Windows, PowerShell)
- Tests: `.\.venv\Scripts\python.exe -m unittest test_pipeline -v` (offline, seconds). Run after every code change.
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
- `plan_episodes.py`: transcript windows -> notes -> story guide -> episode scripts

## Rules that must stay true
- Every transcript line belongs to exactly one episode window.
- The review step may change text only: not roles, speakers, order or scene times.
- `voice_XX.json` is the measured timeline. Subtitles and clips come from it, never from estimates.
- Clips only move forward and never repeat footage.
- Read and write text as UTF-8; the content is Burmese.
- `work/gemini_cache` lets an interrupted run continue without repeating Gemini calls.

## Current limits
- All paths are fixed to this folder: one video and one run at a time.
- Before running the pipeline or editing its scripts, check that no run is active.

## Next: mobile web app
Planned: a FastAPI server on the PC that runs the pipeline, plus a mobile web page to upload
a video, follow progress, edit hooks, and preview or download parts. Not built yet.
It needs a folder per project, one job at a time, and hook editing without terminal input.
