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
- `webapp/`: the web app, see below
- `plan_episodes.py`: transcript windows -> notes -> story guide -> episode scripts

## Rules that must stay true
- Every transcript line belongs to exactly one episode window.
- The review step may change text only: not roles, speakers, order or scene times.
- `voice_XX.json` is the measured timeline. Subtitles and clips come from it, never from estimates.
- Clips only move forward and never repeat footage.
- Read and write text as UTF-8; the content is Burmese.
- `work/gemini_cache` lets an interrupted run continue without repeating Gemini calls.

## Web app: server
- Start: `python -m webapp` (`--local-only` when testing on this PC). Data is in `projects/<id>/`, ignored by Git.
- `projects.py`: project folders and `project.json`. `jobs.py`: runs the pipeline, one job at a time. `server.py`: login and API.
- `RECAP_PROJECT_DIR` tells the pipeline which folder to use. Data paths use `BASE_DIR`; code and `.env` use `CODE_DIR`.
- The app runs `run_pipeline.py` twice: `--until-step review`, then `--from-step voices` after the hooks are edited.
- Project states: empty, ready, running, review, done, failed, cancelled. A new one needs a label in `STATES` and a hint in `NEXT` in `app.js`.
- Progress is read from the pipeline's `=== [RUN]` and `[PROGRESS]` lines; keep their format.
- Every `/api/` route except login must depend on `signed_in`; a test checks this.
- It is for a home network only: plain HTTP with one access code.

## Web app: frontend (`webapp/static/`)
- Plain HTML, CSS and JavaScript: no framework, build step or outside scripts and fonts.
- One page with four views (`login`, `about`, `home`, `project`). `route()` picks one from the URL hash; `draw()` shows a project.
  `login` and `about` share the introduction (`#welcome` and the `#about` section).
- Header, footer and the `ask()` dialog are shared by all views. Use `ask()`, not `confirm()`.
- Colours are variables in `style.css`, one set per theme. `theme.js` sets `data-theme` on `<html>`; do not use `prefers-color-scheme` in the CSS.
- While a job runs, `refresh()` polls every 3 seconds. It must not restart a playing video or
  overwrite a hook being typed (`drawnParts`, `drawnHooks`).
- Put text in with `textContent`, never `innerHTML`: names and hooks are user or AI text.
- English and Burmese: use `data-t` in HTML (`data-t-label` for a picture button) and `label()` or `t()` in JavaScript, and add the Burmese to
  `i18n.js`. This includes error messages in `server.py`. A test checks that none is missing.
- A new static file must be added to the list in `static_file()` in `server.py`.
- Design for a phone first: 360 px wide, large buttons, light and dark mode, and both languages (Burmese is longer).

## Before you change things
- One run at a time per folder. Before running the pipeline or editing its scripts, check that no run is active.
