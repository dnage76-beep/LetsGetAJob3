"""Serve onboarding and read local setup status without exposing profile data."""

import functools
import json
import re
import shutil
import sqlite3
import subprocess
import webbrowser
from contextlib import closing
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from onboarding import PREFERENCES, legacy_workspace, workspace_path


ASSETS = Path(__file__).with_name("guide")
REVIEW_LINE = re.compile(r"^\s*(?:[-+]\s+)?review\s*:\s*(.*)$", re.IGNORECASE)
PREFERENCE_FIELDS = {
    line.removeprefix("- ").partition(":")[0].casefold()
    for line in PREFERENCES.splitlines() if line.startswith("- ")
} | {
    "roles", "type of work", "work arrangement", "earliest start date",
}


def claude_status():
    claude = shutil.which("claude")
    if not claude:
        return "missing"
    try:
        result = subprocess.run([claude, "auth", "status", "--json"],
                                capture_output=True, text=True, timeout=4)
        signed_in = json.loads(result.stdout).get("loggedIn")
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return "unknown"
    if signed_in is True:
        return "ready"
    return "sign-in" if signed_in is False else "unknown"


def read_local_text(path):
    if path.is_symlink() or not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return ""


def profile_reviewed(profile):
    markers = []
    for line in profile.splitlines():
        match = REVIEW_LINE.fullmatch(line.replace("**", "").replace("__", "").replace("`", ""))
        if match:
            markers.append(match[1].strip().casefold())
    return markers == ["confirmed"]


def preferences_answered(preferences):
    for line in preferences.splitlines():
        field, _, value = line.replace("**", "").partition(":")
        label = field.strip().lstrip("-*+ ").casefold()
        if label in PREFERENCE_FIELDS and value.strip():
            return True
    return False


def setup_status(desktop, database):
    folder = workspace_path(desktop)
    profile = read_local_text(folder / "Profile.md") if not folder.is_symlink() else ""
    preferences = read_local_text(folder / "Job Preferences.md") if profile else ""
    resumes = folder / "Resumes"
    try:
        resume_saved = bool(profile and not resumes.is_symlink()
                            and any(p.is_file() and not p.is_symlink()
                                    for p in resumes.iterdir() if not p.name.startswith(".")))
    except OSError:
        resume_saved = False
    counts = None
    if database.is_file():
        try:
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                counts = dict(db.execute("SELECT state, COUNT(*) FROM applications GROUP BY state"))
        except sqlite3.Error:
            pass
    return {
        "claude": claude_status(),
        "workspace": bool(profile and preferences),
        "legacy_workspace": legacy_workspace(desktop) is not None,
        "resume": resume_saved,
        "preferences": preferences_answered(preferences),
        "profile_confirmed": profile_reviewed(profile),
        "applications": counts,
    }


class GuideHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, database, **kwargs):
        self.database = database
        super().__init__(*args, directory=str(ASSETS), **kwargs)

    def parse_request(self):
        if not super().parse_request():
            return False
        port = self.server.server_port
        if self.headers.get("Host", "").lower() in {
            "127.0.0.1", "localhost", f"127.0.0.1:{port}", f"localhost:{port}",
        }:
            return True
        self.send_error(421, "Open the guide using its localhost address")
        return False

    def guess_type(self, path):
        if path.endswith(".txt"):
            return "text/plain; charset=utf-8"
        return super().guess_type(path)

    def do_GET(self):
        if self.path != "/api/status":
            return super().do_GET()
        data = json.dumps(setup_status(Path.home() / "Desktop", self.database)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def serve(port, open_browser, database):
    handler = functools.partial(GuideHandler, database=database.expanduser().resolve())
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Open {url} in your browser. Press Ctrl-C here to stop the guide.", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
