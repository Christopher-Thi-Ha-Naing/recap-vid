"""Web API and page for running the pipeline from a phone.

Everything except the page itself and the login needs the access code. The Gemini key is
used by the pipeline scripts only; it is never sent to the browser.
"""
import hashlib
import hmac
import os
import secrets
import shutil
import subprocess
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from webapp import projects
from webapp.jobs import Busy, JobManager, progress
from webapp.projects import CODE_DIR, VIDEO_TYPES, Project

STATIC = Path(__file__).resolve().parent / "static"
CODE_PATH = CODE_DIR / ".web_code"
COOKIE = "recap_session"
CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes such as 0/o, 1/l
FREE_SPACE_KEPT = 2 * 1024**3
LOG_LINES = 60

jobs = JobManager()
failed_logins: list[float] = []
receiving: set[str] = set()  # projects whose video is being uploaded or copied
receiving_lock = threading.Lock()


def access_code() -> str:
    """Made once and kept in .web_code (ignored by Git). Delete the file to get a new one."""
    if not CODE_PATH.exists():
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(10))
        CODE_PATH.write_text(code, encoding="utf-8")
    return CODE_PATH.read_text(encoding="utf-8").strip()


def session_value() -> str:
    return hmac.new(access_code().encode(), b"recap-session", hashlib.sha256).hexdigest()


def signed_in(request: Request) -> None:
    cookie = request.cookies.get(COOKIE, "")
    if not hmac.compare_digest(cookie.encode(), session_value().encode()):
        raise HTTPException(401, "Please enter the access code")


def get_project(project_id: str) -> Project:
    try:
        return Project(project_id)
    except KeyError:
        raise HTTPException(404, "Project not found") from None


@asynccontextmanager
async def lifespan(_: FastAPI):
    projects.PROJECTS_DIR.mkdir(exist_ok=True)
    projects.INBOX_DIR.mkdir(exist_ok=True)
    for project in Project.all():  # left over from a server that was closed mid-run
        if project.load()["state"] == "running":
            project.update(state="cancelled")
    yield
    await run_in_threadpool(jobs.cancel)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# --- page and login ---------------------------------------------------------

@app.get("/")
def page():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/static/{name}")
def static_file(name: Literal["app.js", "i18n.js", "theme.js", "style.css", "manifest.json", "icon.svg"]):
    return FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"})


class Login(BaseModel):
    code: str = Field(max_length=100)


@app.post("/api/login")
def login(body: Login, response: Response):
    now = time.monotonic()
    failed_logins[:] = [t for t in failed_logins if now - t < 300]
    if len(failed_logins) >= 10:
        raise HTTPException(429, "Too many wrong codes. Wait 5 minutes.")
    if not hmac.compare_digest(body.code.strip().lower().encode(), access_code().encode()):
        failed_logins.append(now)
        raise HTTPException(401, "Wrong code")
    response.set_cookie(
        COOKIE, session_value(), max_age=90 * 86400, httponly=True, samesite="strict"
    )
    return {"ok": True}


@app.post("/api/logout", dependencies=[Depends(signed_in)])
def logout(response: Response):
    response.delete_cookie(COOKIE, httponly=True, samesite="strict")
    return {"ok": True}


# --- projects ---------------------------------------------------------------

def tail(log: str) -> str:
    text = "\n".join(log.splitlines()[-LOG_LINES:])
    env = dotenv_values(CODE_DIR / ".env", encoding="utf-8-sig")
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        for value in (env.get(name), os.environ.get(name)):
            if value:
                text = text.replace(value, "[hidden]")
    return text


def describe(project: Project, details: bool = False) -> dict:
    meta = project.load()
    info = {
        "id": project.id, "name": meta["name"], "state": meta["state"],
        "phase": meta["phase"], "parts": project.parts(),
    }
    if details:
        log = project.log()
        info |= {
            "options": meta["options"],
            "hooks_changed": meta["hooks_changed"],
            "episodes": [
                {"part": int(ep["part_index"]), "title": ep.get("title") or "", "hook": ep.get("hook") or ""}
                for ep in project.episodes()
            ],
            "progress": progress(log),
            "log": tail(log),
        }
    return info


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@app.get("/api/projects", dependencies=[Depends(signed_in)])
def list_projects():
    return [describe(p) for p in Project.all()]


@app.post("/api/projects", dependencies=[Depends(signed_in)])
def create_project(body: NewProject):
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(422, "Give the project a name")
    return describe(Project.create(name), details=True)


@app.get("/api/projects/{project_id}", dependencies=[Depends(signed_in)])
def read_project(project_id: str):
    return describe(get_project(project_id), details=True)


def must_be_idle(project: Project) -> None:
    if project.load()["state"] == "running" or project.id in receiving:
        raise HTTPException(409, "This project is busy")


@app.delete("/api/projects/{project_id}", dependencies=[Depends(signed_in)])
def delete_project(project_id: str):
    project = get_project(project_id)
    must_be_idle(project)
    try:
        project.delete()
    except OSError:
        raise HTTPException(409, "A file is still in use. Close the video and try again.") from None
    return {"ok": True}


# --- source video -----------------------------------------------------------

def begin_receiving(project: Project, size: int) -> None:
    if shutil.disk_usage(project.path).free - size < FREE_SPACE_KEPT:
        raise HTTPException(507, "Not enough free disk space on the PC")
    with receiving_lock:
        if project.id in receiving:
            raise HTTPException(409, "This project is already receiving a video")
        if project.load()["state"] != "empty":
            raise HTTPException(409, "This project already has a video. Make a new project.")
        receiving.add(project.id)


def accept_video(project: Project, partial: Path) -> None:
    """Keep the file only if ffprobe finds both picture and sound in it."""
    try:
        kinds = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(partial)],
            capture_output=True, text=True, timeout=60,
        ).stdout.split()
    except subprocess.TimeoutExpired:
        kinds = []
    if not {"video", "audio"} <= {k.strip(",") for k in kinds}:
        raise HTTPException(422, "This file is not a video with sound")
    os.replace(partial, project.source_path)
    project.update(state="ready")


@app.put("/api/projects/{project_id}/source", dependencies=[Depends(signed_in)])
async def upload_source(project_id: str, request: Request):
    project = get_project(project_id)
    size = request.headers.get("content-length", "")
    if not size.isdigit() or int(size) == 0:
        raise HTTPException(411, "The video is empty")
    begin_receiving(project, int(size))
    partial = project.path / "upload.partial"
    try:
        with open(partial, "wb") as out:
            async for chunk in request.stream():
                await run_in_threadpool(out.write, chunk)
        await run_in_threadpool(accept_video, project, partial)
    except ClientDisconnect:
        raise HTTPException(400, "The upload was interrupted") from None
    finally:
        partial.unlink(missing_ok=True)
        receiving.discard(project.id)
    return describe(project, details=True)


def inbox_files() -> dict[str, Path]:
    return {
        p.name: p for p in sorted(projects.INBOX_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in VIDEO_TYPES
    }


@app.get("/api/inbox", dependencies=[Depends(signed_in)])
def list_inbox():
    return [{"name": name, "size": path.stat().st_size} for name, path in inbox_files().items()]


class InboxChoice(BaseModel):
    name: str


@app.post("/api/projects/{project_id}/source-from-pc", dependencies=[Depends(signed_in)])
def use_inbox_file(project_id: str, body: InboxChoice):
    project = get_project(project_id)
    source = inbox_files().get(body.name)
    if not source:
        raise HTTPException(404, "That video is no longer in the inbox folder")
    begin_receiving(project, source.stat().st_size)
    partial = project.path / "upload.partial"
    try:
        shutil.copyfile(source, partial)
        accept_video(project, partial)
    finally:
        partial.unlink(missing_ok=True)
        receiving.discard(project.id)
    return describe(project, details=True)


# --- running ----------------------------------------------------------------

class Options(BaseModel):
    hook: Literal["title", "voice", "both", "none"]
    hook_seconds: float = Field(ge=0.5, le=15)
    episode_seconds: float = Field(ge=20, le=600)
    source_seconds: float = Field(ge=30, le=20000)


class RunRequest(BaseModel):
    phase: Literal["script", "video"]
    replan: bool = False
    options: Options | None = None


@app.post("/api/projects/{project_id}/run", dependencies=[Depends(signed_in)])
def run(project_id: str, body: RunRequest):
    project = get_project(project_id)
    must_be_idle(project)
    if not project.source_path.exists():
        raise HTTPException(409, "Add a video first")
    if body.phase == "video" and not project.episodes():
        raise HTTPException(409, "Write the scripts first")
    if jobs.process:
        raise HTTPException(409, "Another project is running. Wait for it to finish.")
    if body.options:
        project.update(options=body.options.model_dump())
    try:
        jobs.start(project, body.phase, body.replan)
    except Busy:
        raise HTTPException(409, "Another project is running. Wait for it to finish.") from None
    return describe(project, details=True)


@app.post("/api/projects/{project_id}/cancel", dependencies=[Depends(signed_in)])
def cancel(project_id: str):
    project = get_project(project_id)
    if not jobs.cancel(project.id):
        raise HTTPException(409, "This project is not running")
    return describe(project, details=True)


class Hooks(BaseModel):
    hooks: dict[int, str]


@app.put("/api/projects/{project_id}/hooks", dependencies=[Depends(signed_in)])
def save_hooks(project_id: str, body: Hooks):
    project = get_project(project_id)
    must_be_idle(project)
    if any(len(text) > 300 for text in body.hooks.values()):
        raise HTTPException(422, "A hook can have at most 300 characters")
    project.set_hooks({part: " ".join(text.split()) for part, text in body.hooks.items()})
    return describe(project, details=True)


@app.get("/api/projects/{project_id}/parts/{number}", dependencies=[Depends(signed_in)])
def part(project_id: str, number: int, download: bool = False):
    project = get_project(project_id)
    if number not in project.parts():
        raise HTTPException(404, "This part is not ready")
    return FileResponse(
        project.part_path(number), media_type="video/mp4",
        filename=f"{project.load()['name']} - part {number:02d}.mp4",
        content_disposition_type="attachment" if download else "inline",
    )
