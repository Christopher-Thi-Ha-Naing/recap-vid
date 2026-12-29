import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
# Where source.mp4 and all results are; the web app gives every video its own folder
BASE_DIR = Path(os.environ.get("RECAP_PROJECT_DIR") or CODE_DIR).resolve()
HOOK_SETTINGS_PATH = BASE_DIR / ".hook_settings.json"
HOOK_MODES = ("title", "voice", "both", "none")


def apply_hook_settings(args: argparse.Namespace, reviewed_path: Path) -> dict:
    """Pass --hook settings to the step scripts, and redo steps the change affects.

    The settings the current videos were made with are kept in .hook_settings.json.
    Videos made before this file existed had no hook at all ("none").
    """
    os.environ["HOOK_MODE"] = args.hook
    os.environ["HOOK_SECONDS"] = str(args.hook_seconds)
    new = {"hook": args.hook, "hook_seconds": args.hook_seconds}

    if HOOK_SETTINGS_PATH.exists():
        old = json.loads(HOOK_SETTINGS_PATH.read_text(encoding="utf-8"))
    elif all_renders_exist(reviewed_path):
        old = {"hook": "none", "hook_seconds": args.hook_seconds}
    else:
        return new  # nothing rendered yet: nothing to redo

    def spoken(cfg: dict) -> bool:
        return cfg.get("hook") in ("voice", "both")

    def title(cfg: dict) -> tuple:
        shown = cfg.get("hook") in ("title", "both")
        return (shown, cfg.get("hook_seconds") if shown else None)

    if spoken(old) != spoken(new):
        print(f"[HOOK] spoken hook changed ({old['hook']} -> {new['hook']}): redoing voices, srt, render")
        args.force_voices = args.force_srt = args.force_render = True
    elif title(old) != title(new):
        print(f"[HOOK] title changed ({old['hook']} -> {new['hook']}): re-rendering")
        args.force_render = True
    return new


def load_episodes(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return data if isinstance(data, list) else []


def project_python() -> str:
    """Use the project's .venv Python (where the libraries are installed) if it exists,
    so `python run_pipeline.py` works even when started with the system Python."""
    for candidate in (CODE_DIR / ".venv" / "Scripts" / "python.exe", CODE_DIR / ".venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run_step(script_name: str, args: list[str] | None = None) -> None:
    script_path = CODE_DIR / script_name
    if not script_path.exists():
        raise FileNotFoundError(f"Missing script: {script_path}")

    cmd = [project_python(), str(script_path)]
    if args:
        cmd.extend(args)

    print(f"\n=== [RUN] {' '.join(cmd)} ===")
    subprocess.run(cmd, cwd=str(BASE_DIR), check=True)


def is_older(path: Path, *sources: Path) -> bool:
    """True if `path` is missing or was made before one of `sources`."""
    if not path.exists():
        return True
    return any(s.exists() and path.stat().st_mtime < s.stat().st_mtime for s in sources)


def plan_is_current(draft_path: Path) -> bool:
    """False for a missing plan, or one from before episodes had `segments`."""
    episodes = load_episodes(draft_path)
    return bool(episodes) and all(ep.get("segments") for ep in episodes)


def all_srts_exist(reviewed_path: Path) -> bool:
    episodes = load_episodes(reviewed_path)
    if not episodes:
        return False
    return not any(
        is_older(BASE_DIR / f"voice_{idx}.srt", BASE_DIR / f"voice_{idx}.wav")
        for idx in (f"{int(ep['part_index']):02d}" for ep in episodes)
    )


def all_renders_exist(reviewed_path: Path) -> bool:
    """True if every part is rendered and newer than the voice and subtitles it uses."""
    episodes = load_episodes(reviewed_path)
    if not episodes:
        return False
    return not any(
        is_older(
            BASE_DIR / "out" / f"part_{idx}.mp4",
            *(BASE_DIR / f"voice_{idx}.{ext}" for ext in ("wav", "json", "srt")),
        )
        for idx in (f"{int(ep['part_index']):02d}" for ep in episodes)
    )


def archive_previous_outputs() -> None:
    """Move the previous video's results into out/old_<timestamp>/ before a new transcribe or plan.

    Without this, old part_XX.mp4 / voice_XX.* / episodes*.json would make the
    plan, voice and render steps skip the new video.
    """
    out_dir = BASE_DIR / "out"
    candidates = (
        sorted(out_dir.glob("part_*.mp4"))
        + sorted(BASE_DIR.glob("voice_*.*"))
        + [p for p in (BASE_DIR / "episodes.json", BASE_DIR / "episodes_reviewed.json") if p.exists()]
    )
    if HOOK_SETTINGS_PATH.exists():
        HOOK_SETTINGS_PATH.unlink()
    if not candidates:
        return

    archive_dir = out_dir / f"old_{datetime.now():%Y%m%d_%H%M%S}"
    archive_dir.mkdir(parents=True, exist_ok=True)
    for path in candidates:
        shutil.move(str(path), str(archive_dir / path.name))
        print(f"[ARCHIVE] {path.name} -> {archive_dir.relative_to(BASE_DIR)}/")

    work_dir = BASE_DIR / "work"
    if work_dir.exists():
        shutil.rmtree(work_dir)
        print("[ARCHIVE] removed old work/")


def cleanup_temp_files() -> None:
    """Delete intermediate files once all final videos exist."""
    removed = 0
    work_dir = BASE_DIR / "work"
    if work_dir.exists():
        shutil.rmtree(work_dir)
        print("[CLEAN] removed work/")
        removed += 1
    for mp3 in BASE_DIR.glob("voice_*.mp3"):
        mp3.unlink()
        print(f"[CLEAN] removed {mp3.name}")
        removed += 1
    audio_wav = BASE_DIR / "audio.wav"  # transcribe.py re-extracts it from source.mp4
    if audio_wav.exists():
        audio_wav.unlink()
        print("[CLEAN] removed audio.wav")
        removed += 1
    pycache = CODE_DIR / "__pycache__"
    if pycache.exists():
        shutil.rmtree(pycache)
        removed += 1
    if not removed:
        print("[CLEAN] nothing to remove")


def ask_hook_titles(args: argparse.Namespace, reviewed_path: Path) -> None:
    """Pause and let the user keep, rewrite or remove each episode's hook."""
    episodes = load_episodes(reviewed_path)
    if not episodes:
        return
    if not sys.stdin.isatty():
        print("[HOOK] not an interactive terminal: keeping Gemini's hooks (use --no-ask-hook to hide this)")
        return

    print("\n" + "=" * 60)
    print("HOOK TITLES  -  Enter = keep,  type new text = replace,  - = no hook")
    print("=" * 60)
    changed = False
    for ep in episodes:
        idx = int(ep["part_index"])
        current = (ep.get("hook") or "").strip()
        print(f"\nPart {idx:02d}")
        print(f"  current : {current or '(none)'}")
        try:
            answer = input("  new hook: ").strip()
        except EOFError:
            print("\n[HOOK] no input: keeping the rest as they are")
            break
        if not answer:
            continue
        new = "" if answer == "-" else answer
        if new != current:
            ep["hook"] = new
            changed = True
            print(f"  -> {'(no hook)' if not new else new}")

    if not changed:
        print("\n[HOOK] no changes")
        return

    reviewed_path.write_text(json.dumps(episodes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[HOOK] saved to {reviewed_path.name}")
    args.force_render = True
    if args.hook in ("voice", "both"):
        args.force_voices = args.force_srt = True


def main() -> None:
    # Burmese text must print even when output goes to a pipe or log file
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(
        description="Auto-check and run full recap pipeline: transcribe -> plan -> review -> voices -> srt -> render"
    )
    parser.add_argument(
        "--from-step",
        choices=["transcribe", "plan", "review", "voices", "srt", "render"],
        default="transcribe",
        help="Start from a specific step (default: transcribe)",
    )
    parser.add_argument(
        "--until-step",
        choices=["transcribe", "plan", "review", "voices", "srt", "render"],
        default="render",
        help="Stop after a specific step (default: render)",
    )
    parser.add_argument("--force-transcribe", action="store_true")
    parser.add_argument("--force-plan", action="store_true")
    parser.add_argument("--force-review", action="store_true")
    parser.add_argument("--force-voices", action="store_true")
    parser.add_argument("--force-srt", action="store_true")
    parser.add_argument("--force-render", action="store_true")
    parser.add_argument(
        "--hook",
        choices=HOOK_MODES,
        default="title",
        help="How to use each episode's hook: title = big text at the start (default), "
        "voice = read aloud first, both = title + voice, none = don't use it",
    )
    parser.add_argument(
        "--hook-seconds",
        type=float,
        default=3.0,
        help="How long the hook title stays on screen, in seconds (default: 3)",
    )
    parser.add_argument(
        "--no-ask-hook",
        action="store_true",
        help="Don't pause to ask for hook titles; use Gemini's hooks as they are",
    )
    parser.add_argument(
        "--no-cleanup",
        action="store_true",
        help="Keep temporary files (work/, voice_XX.mp3) after rendering",
    )
    parser.add_argument(
        "--episode-seconds",
        type=float,
        help="Spoken length to aim for per episode (default: 90). "
        "Add --force-plan to change an existing plan",
    )
    parser.add_argument(
        "--source-seconds",
        type=float,
        help="Seconds of source video each episode retells (default: 300); smaller = more "
        "episodes. Add --force-plan to change an existing plan",
    )
    args = parser.parse_args()
    os.environ["PYTHONUTF8"] = "1"  # the step scripts print Burmese too
    if args.episode_seconds:
        os.environ["EPISODE_SECONDS"] = str(args.episode_seconds)
    if args.source_seconds:
        os.environ["EPISODE_SOURCE_SECONDS"] = str(args.source_seconds)

    order = ["transcribe", "plan", "review", "voices", "srt", "render"]
    start_idx = order.index(args.from_step)
    stop_idx = order.index(args.until_step) + 1
    if stop_idx <= start_idx:
        parser.error("--until-step must not come before --from-step")

    transcript_path = BASE_DIR / "transcript.json"
    draft_path = BASE_DIR / "episodes.json"
    reviewed_path = BASE_DIR / "episodes_reviewed.json"

    hook_settings = apply_hook_settings(args, reviewed_path)
    print(f"[HOOK] mode={args.hook}, title seconds={args.hook_seconds}")

    hooks_asked = False
    for step in order[start_idx:stop_idx]:
        # Pause once, after review and before voices/srt/render, to edit the hooks
        if (
            step in ("voices", "srt", "render")
            and not hooks_asked
            and args.hook != "none"
            and not args.no_ask_hook
            and (args.force_render or not all_renders_exist(reviewed_path))
        ):
            hooks_asked = True
            ask_hook_titles(args, reviewed_path)

        if step == "transcribe":
            if transcript_path.exists() and not args.force_transcribe:
                print("[SKIP] transcribe.py (transcript.json exists)")
                continue
            archive_previous_outputs()
            run_step("transcribe.py")

        elif step == "plan":
            if plan_is_current(draft_path) and not args.force_plan:
                print("[SKIP] plan_episodes.py (episodes.json exists)")
                continue
            if not transcript_path.exists():
                raise FileNotFoundError("Missing transcript.json for plan_episodes.py")
            archive_previous_outputs()  # parts of the old plan must not mix with the new one
            if args.force_plan:
                os.environ["FORCE_GEMINI"] = "1"
            run_step("plan_episodes.py")

        elif step == "review":
            if args.force_review:
                if not draft_path.exists():
                    raise FileNotFoundError("Missing episodes.json for --force-review")
                os.environ["FORCE_GEMINI"] = "1"
                run_step("review_episodes.py")
                continue

            if not is_older(reviewed_path, draft_path):
                print("[SKIP] review_episodes.py (episodes_reviewed.json is up to date)")
                continue

            if not draft_path.exists():
                raise FileNotFoundError(
                    "Missing episodes.json and episodes_reviewed.json for review step"
                )
            run_step("review_episodes.py")

        elif step == "voices":
            # The script itself skips every part whose text and voices did not change
            if args.force_voices:
                os.environ["FORCE_VOICES"] = "1"
            run_step("make_voice_and_srt.py")

        elif step == "srt":
            if all_srts_exist(reviewed_path) and not args.force_srt:
                print("[SKIP] make_my_srt.py (all voice_XX.srt are up to date)")
                continue
            run_step("make_my_srt.py")

        elif step == "render":
            if all_renders_exist(reviewed_path) and not args.force_render:
                print("[SKIP] render_all_parts.py (all out/part_XX.mp4 are up to date)")
                continue
            if args.force_render:
                os.environ["FORCE_RENDER"] = "1"
            run_step("render_all_parts.py")
            if all_renders_exist(reviewed_path):
                HOOK_SETTINGS_PATH.write_text(json.dumps(hook_settings), encoding="utf-8")

    if args.until_step != "render":
        print(f"\n[DONE] Stopped after {args.until_step}.")
        return

    if args.no_cleanup:
        print("[CLEAN] skipped (--no-cleanup)")
    elif all_renders_exist(reviewed_path):
        cleanup_temp_files()
    else:
        print("[CLEAN] skipped: not all out/part_XX.mp4 exist yet")

    print("\n[DONE] Full pipeline auto-check complete.")


if __name__ == "__main__":
    main()
