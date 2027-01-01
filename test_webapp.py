"""Web app checks with a fake pipeline (no Gemini, no edge-tts). Run: python -m unittest test_webapp -v"""
import json
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from webapp import jobs, projects, server

FAKE_PIPELINE = '''
import json, os, sys, time
from pathlib import Path
here = Path(os.environ["RECAP_PROJECT_DIR"])
(here / "args.json").write_text(json.dumps(sys.argv[1:]))
if (here / "wait").exists():
    print("=== [RUN] python C:/x/transcribe.py ===")
    print("[PROGRESS] 40%")
    time.sleep(60)
if (here / "fail").exists():
    sys.exit("key is test-secret-key")
if "--until-step" in sys.argv:
    (here / "episodes_reviewed.json").write_text(json.dumps(
        [{"part_index": n, "title": "t", "hook": f"hook {n}", "segments": [1]} for n in (1, 2)]))
else:
    (here / "out").mkdir(exist_ok=True)
    (here / "out" / "part_01.mp4").write_bytes(b"0123456789")
'''


class WebApp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        fake = root / "fake.py"
        fake.write_text(FAKE_PIPELINE, encoding="utf-8")
        (root / ".env").write_text("GEMINI_API_KEY=test-secret-key", encoding="utf-8-sig")
        changes = [
            (projects, "PROJECTS_DIR", root / "projects"), (projects, "INBOX_DIR", root / "inbox"),
            (server, "CODE_PATH", root / ".web_code"), (server, "CODE_DIR", root),
            (server, "jobs", jobs.JobManager(fake)), (server, "FREE_SPACE_KEPT", 0),
        ]
        for module, name, value in changes:
            self.addCleanup(setattr, module, name, getattr(module, name))
            setattr(module, name, value)
        server.failed_logins.clear()
        client = TestClient(server.app)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        self.client, self.root = client, root

    def sign_in(self):
        self.assertEqual(self.client.post("/api/login", json={"code": server.access_code()}).status_code, 200)

    def project(self) -> str:
        """A project with a video; the source is not real because the pipeline is fake."""
        self.sign_in()
        project_id = self.client.post("/api/projects", json={"name": "ရုပ်ရှင်"}).json()["id"]
        project = projects.Project(project_id)
        project.source_path.write_bytes(b"x")
        project.update(state="ready")
        return project_id

    def wait(self, project_id: str, state: str) -> dict:
        for _ in range(100):
            info = self.client.get(f"/api/projects/{project_id}").json()
            if info["state"] != "running":
                break
            time.sleep(0.1)
        self.assertEqual(info["state"], state)
        return info

    def args(self, project_id: str) -> list[str]:
        return json.loads((projects.PROJECTS_DIR / project_id / "args.json").read_text())

    def test_every_api_route_needs_the_code(self):
        checked = 0
        for route in server.app.routes:
            if not route.path.startswith("/api/") or route.path == "/api/login":
                continue
            path = route.path.replace("{project_id}", "20260101-000000-abcd").replace("{number}", "1")
            for method in route.methods - {"HEAD"}:
                self.assertEqual(self.client.request(method, path).status_code, 401, f"{method} {path}")
                checked += 1
        self.assertGreaterEqual(checked, 11)

    def test_sign_out(self):
        self.sign_in()
        self.assertEqual(self.client.get("/api/projects").status_code, 200)
        self.assertEqual(self.client.post("/api/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/projects").status_code, 401)

    def test_every_static_file_is_served(self):
        for path in server.STATIC.iterdir():
            url = "/" if path.name == "index.html" else f"/static/{path.name}"
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_wrong_codes_are_limited(self):
        for _ in range(10):
            self.assertEqual(self.client.post("/api/login", json={"code": "nope"}).status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"code": server.access_code()}).status_code, 429)

    def test_private_files_are_not_served(self):
        self.sign_in()
        for path in ("/.env", "/.web_code", "/static/.env", "/static/..%2f..%2f.env", "/api/projects/..%2f..",
                     "/server.py", "/openapi.json"):
            self.assertIn(self.client.get(path).status_code, (404, 422), path)

    def test_whole_flow(self):
        project_id = self.project()
        base = f"/api/projects/{project_id}"
        options = {"hook": "both", "hook_seconds": 4, "episode_seconds": 60, "source_seconds": 600}
        self.assertEqual(self.client.post(base + "/run", json={"phase": "video"}).status_code, 409)
        self.assertEqual(
            self.client.post(base + "/run", json={"phase": "script", "options": options}).status_code, 200)
        info = self.wait(project_id, "review")
        self.assertEqual([e["hook"] for e in info["episodes"]], ["hook 1", "hook 2"])
        args = self.args(project_id)
        self.assertEqual(args[args.index("--hook") + 1], "both")
        self.assertEqual(args[args.index("--source-seconds") + 1], "600.0")
        self.assertNotIn("--force-plan", args)

        self.client.put(base + "/hooks", json={"hooks": {"1": "အသစ်\nhook", "2": ""}})
        self.client.post(base + "/run", json={"phase": "video"})
        info = self.wait(project_id, "done")
        self.assertEqual([e["hook"] for e in info["episodes"]], ["အသစ် hook", ""])
        self.assertIn("--force-render", self.args(project_id))
        self.assertEqual(info["parts"], [1])

        ranged = self.client.get(base + "/parts/1", headers={"Range": "bytes=2-4"})
        self.assertEqual((ranged.status_code, ranged.content), (206, b"234"))
        self.assertIn("attachment", self.client.get(base + "/parts/1?download=true").headers["content-disposition"])

        self.client.post(base + "/run", json={"phase": "video"})
        self.wait(project_id, "done")
        self.assertNotIn("--force-render", self.args(project_id))

        self.assertEqual(self.client.delete(base).status_code, 200)
        self.assertFalse((projects.PROJECTS_DIR / project_id).exists())

    def test_one_run_at_a_time_and_cancel(self):
        first, second = self.project(), self.project()
        (projects.PROJECTS_DIR / first / "wait").touch()
        self.client.post(f"/api/projects/{first}/run", json={"phase": "script"})
        for _ in range(50):
            info = self.client.get(f"/api/projects/{first}").json()
            if info["progress"]["percent"]:
                break
            time.sleep(0.1)
        self.assertEqual(info["progress"], {"step": "transcribe", "percent": 40})
        self.assertEqual(self.client.post(f"/api/projects/{second}/run", json={"phase": "script"}).status_code, 409)
        self.assertEqual(self.client.delete(f"/api/projects/{first}").status_code, 409)
        process = server.jobs.process
        self.assertEqual(self.client.post(f"/api/projects/{first}/cancel").json()["state"], "cancelled")
        self.assertIsNotNone(process.poll())
        self.client.post(f"/api/projects/{second}/run", json={"phase": "script"})
        self.wait(second, "review")

    def test_failure_is_shown_without_the_key(self):
        project_id = self.project()
        (projects.PROJECTS_DIR / project_id / "fail").touch()
        self.client.post(f"/api/projects/{project_id}/run", json={"phase": "script"})
        self.assertIn("key is [hidden]", self.wait(project_id, "failed")["log"])

    def test_only_real_videos_are_accepted(self):
        self.sign_in()
        video = self.root / "inbox" / "a.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=160x90", "-f", "lavfi",
                        "-i", "sine=d=1", "-shortest", str(video)], check=True)
        base = "/api/projects/" + self.client.post("/api/projects", json={"name": "a"}).json()["id"]
        self.assertEqual(self.client.put(base + "/source", content=b"not a video").status_code, 422)
        self.assertEqual(self.client.put(base + "/source", content=video.read_bytes()).json()["state"], "ready")
        self.assertEqual(self.client.put(base + "/source", content=video.read_bytes()).status_code, 409)

        self.assertEqual([f["name"] for f in self.client.get("/api/inbox").json()], ["a.mp4"])
        base = "/api/projects/" + self.client.post("/api/projects", json={"name": "b"}).json()["id"]
        self.assertEqual(
            self.client.post(base + "/source-from-pc", json={"name": "../fake.py"}).status_code, 404)
        self.assertEqual(
            self.client.post(base + "/source-from-pc", json={"name": "a.mp4"}).json()["state"], "ready")
        self.assertTrue(video.exists())


class Languages(unittest.TestCase):
    def test_every_text_has_burmese(self):
        read = lambda name: (server.STATIC / name).read_text(encoding="utf-8")
        table = read("i18n.js").split("const BURMESE = {")[1].split("\n};")[0]
        pairs = [json.loads(f"[{k}, {v}]") for k, v in re.findall(r'^  ("(?:[^"\\\\]|\\\\.)*"): (".*"),$', table, re.M)]
        burmese = dict(pairs)
        self.assertEqual(len(burmese), len(pairs), "a text is listed twice")

        html = re.findall(r"<\w+[^>]* data-t>([^<]+)<", read("index.html"))
        used = {" ".join(text.split()) for text in html}
        used |= set(re.findall(r'data-t-placeholder="([^"]+)"', read("index.html")))
        used |= set(re.findall(r'data-t-label="([^"]+)"', read("index.html")))
        source = Path(server.__file__).read_text(encoding="utf-8")
        used |= set(re.findall(r'HTTPException\(\d+, "([^"]+)"\)', source))
        script = [json.loads(s) for s in re.findall(r'"(?:[^"\\\\\n]|\\\\.)*"', read("app.js"))]
        used |= {s for s in script if re.match(r"[A-Z][a-z]+", s) and s not in ("Content-Type", "Recap Studio")}

        self.assertGreater(len(used), 70)
        self.assertEqual(used - set(burmese), set(), "no Burmese for these")
        self.assertEqual(set(burmese) - used, set(), "not used any more")
        for english, text in burmese.items():
            self.assertEqual(re.findall(r"\{\w+\}", english), re.findall(r"\{\w+\}", text))


if __name__ == "__main__":
    unittest.main()
