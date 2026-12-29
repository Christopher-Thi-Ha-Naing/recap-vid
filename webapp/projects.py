"""One folder per video in projects/, each with its own project.json."""
import json
import os
import re
import secrets
import shutil
import threading
from datetime import datetime
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
PROJECTS_DIR = CODE_DIR / "projects"
INBOX_DIR = CODE_DIR / "inbox"
VIDEO_TYPES = {".mp4", ".mkv", ".mov", ".webm", ".m4v"}
DEFAULT_OPTIONS = {
    "hook": "title", "hook_seconds": 3.0, "episode_seconds": 90.0, "source_seconds": 300.0,
}

_lock = threading.RLock()


def write_json(path: Path, data) -> None:
    """Replace the file in one move, so a reader never sees half of it."""
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(partial, path)


class Project:
    def __init__(self, project_id: str):
        if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4}", project_id):
            raise KeyError(project_id)
        self.id = project_id
        self.path = PROJECTS_DIR / project_id
        self.meta_path = self.path / "project.json"
        self.log_path = self.path / "run.log"
        self.source_path = self.path / "source.mp4"
        self.reviewed_path = self.path / "episodes_reviewed.json"
        if not self.meta_path.exists():
            raise KeyError(project_id)

    @classmethod
    def create(cls, name: str) -> "Project":
        project_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        path = PROJECTS_DIR / project_id
        path.mkdir(parents=True)
        write_json(path / "project.json", {
            "name": name, "state": "empty", "phase": "script",
            "hooks_changed": False, "options": DEFAULT_OPTIONS,
        })
        return cls(project_id)

    @classmethod
    def all(cls) -> list["Project"]:
        found = []
        for meta in sorted(PROJECTS_DIR.glob("*/project.json"), reverse=True):
            try:
                found.append(cls(meta.parent.name))
            except KeyError:
                continue
        return found

    def load(self) -> dict:
        with _lock:
            return json.loads(self.meta_path.read_text(encoding="utf-8"))

    def update(self, **changes) -> dict:
        with _lock:
            meta = {**self.load(), **changes}
            write_json(self.meta_path, meta)
            return meta

    def log(self) -> str:
        if not self.log_path.exists():
            return ""
        return self.log_path.read_text(encoding="utf-8", errors="replace")

    def episodes(self) -> list[dict]:
        try:
            return json.loads(self.reviewed_path.read_text(encoding="utf-8-sig"))
        except (FileNotFoundError, ValueError):  # not made yet, or being written right now
            return []

    def set_hooks(self, hooks: dict[int, str]) -> None:
        episodes = self.episodes()
        changed = False
        for ep in episodes:
            new = hooks.get(int(ep["part_index"]))
            if new is not None and new != (ep.get("hook") or ""):
                ep["hook"] = new
                changed = True
        if changed:
            write_json(self.reviewed_path, episodes)
            self.update(hooks_changed=True)

    def part_path(self, number: int) -> Path:
        return self.path / "out" / f"part_{number:02d}.mp4"

    def parts(self) -> list[int]:
        return sorted(
            int(m.group(1)) for p in (self.path / "out").glob("part_*.mp4")
            if (m := re.fullmatch(r"part_(\d+)\.mp4", p.name))
        )

    def delete(self) -> None:
        shutil.rmtree(self.path)
