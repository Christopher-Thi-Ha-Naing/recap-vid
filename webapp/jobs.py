"""Runs run_pipeline.py for one project at a time."""
import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path

from webapp.projects import CODE_DIR, Project

STEPS = {
    "transcribe.py": "transcribe", "plan_episodes.py": "plan", "review_episodes.py": "review",
    "make_voice_and_srt.py": "voices", "make_my_srt.py": "srt", "render_all_parts.py": "render",
}


class Busy(Exception):
    pass


class JobManager:
    def __init__(self, pipeline: Path = CODE_DIR / "run_pipeline.py"):
        self.pipeline = pipeline
        self.lock = threading.Lock()
        self.process: subprocess.Popen | None = None
        self.project_id: str | None = None
        self.cancelled = False
        self.watcher: threading.Thread | None = None

    def start(self, project: Project, phase: str, replan: bool = False) -> None:
        """phase "script" stops after review, so hooks can be edited; "video" does the rest."""
        with self.lock:
            if self.process:
                raise Busy
            meta = project.load()
            options = meta["options"]
            command = [
                sys.executable, str(self.pipeline), "--no-ask-hook",
                "--hook", options["hook"], "--hook-seconds", str(options["hook_seconds"]),
                "--episode-seconds", str(options["episode_seconds"]),
                "--source-seconds", str(options["source_seconds"]),
            ]
            if phase == "script":
                command += ["--until-step", "review"]
                if replan:
                    command += ["--force-plan"]
            else:
                command += ["--from-step", "voices"]
                if meta["hooks_changed"]:
                    command += ["--force-render"]
            env = {
                **os.environ, "RECAP_PROJECT_DIR": str(project.path),
                "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
            }
            # Its own process group, so Ctrl+C reaches the server first and cancel stops ffmpeg too
            group = (
                {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                if os.name == "nt" else {"start_new_session": True}
            )
            with open(project.log_path, "wb") as log:
                process = subprocess.Popen(
                    command, cwd=project.path, env=env, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, **group,
                )
            self.process, self.project_id, self.cancelled = process, project.id, False
            project.update(state="running", phase=phase)
            self.watcher = threading.Thread(
                target=self._watch, args=(process, project, phase), daemon=True
            )
            self.watcher.start()

    def _watch(self, process: subprocess.Popen, project: Project, phase: str) -> None:
        code = process.wait()
        with self.lock:
            if self.cancelled:
                project.update(state="cancelled")
            elif code:
                project.update(state="failed")
            elif phase == "script":
                project.update(state="review")
            else:
                project.update(state="done", hooks_changed=False)
            self.process = self.project_id = None

    def cancel(self, project_id: str | None = None) -> bool:
        with self.lock:
            process = self.process
            if not process or (project_id and project_id != self.project_id):
                return False
            self.cancelled = True
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
            else:
                os.killpg(process.pid, signal.SIGKILL)
            watcher = self.watcher
        watcher.join(timeout=15)
        return True


def progress(log: str) -> dict:
    """The step the pipeline is in, from its own output."""
    step, percent = None, None
    for line in log.splitlines():
        run = re.match(r"=== \[RUN\] .*?(\w+\.py)\b", line)
        if run and run.group(1) in STEPS:
            step, percent = STEPS[run.group(1)], None
        elif match := re.match(r"\[PROGRESS\] (\d+)%", line):
            percent = int(match.group(1))
    return {"step": step, "percent": percent}
