"""Run a bounded source test outside the organizer's UI thread."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import threading

from download_post import FORUM_POST, FORUM_THREAD


class DownloadPilot:
    def __init__(self, state):
        self.root = Path(state) / "download-intake"
        self.lock = threading.Lock()
        self.active = None
        self.preview = None
        self.message = {}

    def remember(self, job, roots, archives, report):
        states = {"located":"located", "quarantined":"quarantined", "unlocated":"recovery",
                  "unmapped":"archive_review", "ambiguous":"archive_review", "check_file":"recovery"}
        with self.lock:
            self.preview = (job, roots, tuple(archives), {r["key"]: states[r["status"]] for r in report["rows"]})

    def directory(self, collection):
        return self.root / hashlib.sha256(collection.encode()).hexdigest()

    def status(self, collection):
        with self.lock:
            running = self.active == collection
            message = self.message.get(collection, "")
        database = self.directory(collection) / "downloads.sqlite3"
        attempts = []
        if database.is_file():
            with closing(sqlite3.connect(database.as_uri()+"?mode=ro", uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name='attempts'").fetchone():
                    for url, stamp, raw in db.execute("SELECT post_url,happened,outcomes FROM attempts ORDER BY id DESC LIMIT 5"):
                        rows = json.loads(raw)
                        attempts.append({"post":url, "when":stamp, "outcomes":rows, "counts":dict(Counter(r["status"] for r in rows))})
        location = database.parent / "files"
        return {"running":running, "message":message, "attempts":attempts,
                "intake_folder":str(location) if location.is_dir() else None}

    def start(self, job, roots, collection, url, archives):
        if not isinstance(url, str) or not (FORUM_POST.fullmatch(url) or FORUM_THREAD.fullmatch(url)):
            raise ValueError("Paste an https://forums.socialmediagirls.com post or thread link.")
        install = Path.home() / "Desktop" / "SMG"
        python = install / ".gallery-dl-patched" / "Scripts" / "python.exe"
        cookies = install / "cookies.txt"
        if not python.is_file() or not cookies.is_file():
            raise ValueError("The pilot needs the existing Desktop/SMG gallery-dl installation and forum session.")
        with self.lock:
            if self.active:
                raise ValueError("A source pilot is already running.")
            if not self.preview or self.preview[:3] != (job, roots, tuple(archives)):
                raise ValueError("Preview this collection’s archives before starting a source pilot.")
            states = self.preview[3]
            self.active = collection
            self.message[collection] = "Checking one post and up to three media items…"
        def work():
            message = "The source pilot stopped before completion."
            try:
                args = [str(python), "-B", str(Path(__file__).with_name("download_post.py")), "--state",
                        str(self.directory(collection)), "--collection", collection, "--cookies", str(cookies), "--preview-stdin", "--limit", "3", url]
                result = subprocess.run(args, input=json.dumps(states), text=True, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, timeout=300,
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                message = "Source pilot finished." if result.returncode == 0 else "Source pilot stopped. Check the forum session and FFmpeg installation."
            except (OSError, subprocess.TimeoutExpired):
                message = "The source pilot could not finish. Completed files remain in the intake."
            finally:
                with self.lock:
                    self.active = None
                    self.message[collection] = message
        threading.Thread(target=work, daemon=True).start()
        return self.status(collection)
