"""Run a bounded source test outside the organizer's UI thread."""
from collections import Counter
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import sqlite3
import shutil
import subprocess
import sys
import threading
import uuid

from download_post import FORUM_POST, FORUM_THREAD
from download_queue import DownloadQueue, download_session, intake_directory, live_download
from download_thread import auto_forum_modes, thread_status, thread_url
from imagepond_pacing import ImagePondPacing
from source_relocation import SourceMove, installation
import download_instagram as instagram
from download_failures import explain


class DownloadPilot:
    def __init__(self, state):
        self.state = Path(state)
        self.lock = threading.Lock()
        self.active = None
        self.token = None
        self.preview = None
        self.message = {}

    @staticmethod
    def report_evidence(report):
        states = {"located":"located", "quarantined":"quarantined", "unlocated":"recovery",
                  "unmapped":"archive_review", "ambiguous":"archive_review", "check_file":"check_file"}
        located = [(r["key"], c["path"]) for r in report["rows"] if r["status"] == "located"
                   for c in r["copies"] if not c["quarantined"]]
        return {r["key"]: states[r["status"]] for r in report["rows"]}, located

    def remember(self, job, roots, archives, report):
        states, located = self.report_evidence(report)
        with self.lock:
            self.preview = (job, roots, tuple(archives), states, located)

    def directory(self, collection):
        return intake_directory(self.state, collection)

    @staticmethod
    def save_resume_archives(db, url, archives):
        db.execute("""CREATE TABLE IF NOT EXISTS download_resume_archives(
            url TEXT PRIMARY KEY, archives TEXT NOT NULL)""")
        db.execute("INSERT OR REPLACE INTO download_resume_archives VALUES(?,?)",(url,json.dumps(archives)))

    def archive_evidence(self, job, roots, archives, no_archive):
        if no_archive is True and archives == []:
            return {}, []
        if not isinstance(archives,list) or not self.preview or self.preview[:3] != (job, roots, tuple(archives)):
            raise ValueError('Preview this collection’s archives first, or select that it has no download archive.')
        return self.preview[3:]

    def source_report(self, action, job, roots, collection, body):
        import download_source_preview as preview
        directory=self.directory(collection)
        if action=='start':
            with self.lock:
                states,located=self.archive_evidence(job,roots,body.get('archives'),body.get('no_archive'))
            return preview.start(directory,body.get('url'),states,located,installation(SourceMove.read(self.state)),collection)
        report_dir=directory/'source-preview'
        result=preview.read_report(report_dir,body.get('category','new'),body.get('offset',0))
        if action=='stop' and result and result['phase']=='running' and result['token']==body.get('token'):
            (report_dir/('stop-'+uuid.UUID(result['token']).hex)).touch()
        return result

    def launch(self, collection, session, work):
        def finish(message):
            with self.lock:
                session.close()
                self.active = self.token = None
                self.message[collection] = message

        def run():
            message = "The download stopped before completion."
            try:
                message = work() or ""
            finally:
                finish(message)

        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception:
            finish("The download could not start.")
            raise

    def status(self, collection, *, request_pause=False):
        import auto_download
        with self.lock:
            running = self.active == collection
            token = self.token if running else None
            message = self.message.get(collection, "")
        database = self.directory(collection) / "downloads.sqlite3"
        attempts = []
        threads = []
        intake_counts = {}
        held_videos = excluded_count = 0
        if database.is_file():
            with closing(sqlite3.connect(database.as_uri()+"?mode=ro", uri=True)) as db:
                db.execute("BEGIN")
                if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='media'").fetchone():
                    intake_counts = dict(db.execute("SELECT status,count(*) FROM media GROUP BY status"))
                    held_videos = intake_counts.get("review_streams", 0)
                if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='recovery_exclusions'").fetchone():
                    excluded_count, = db.execute("SELECT COUNT(*) FROM recovery_exclusions WHERE excluded=1").fetchone()
                threads = thread_status(db) + instagram.statuses(db)
                modes = auto_forum_modes(db)
                for thread in threads:
                    if thread['url'] in modes:
                        thread['auto_mode'] = modes[thread['url']]
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name='download_resume_archives'").fetchone():
                    saved = dict(db.execute("SELECT url,archives FROM download_resume_archives"))
                    for thread in threads:
                        if thread["url"] in saved:
                            thread["resume_archives"] = json.loads(saved[thread["url"]])
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name='attempts'").fetchone():
                    for url, stamp, raw in db.execute("SELECT post_url,happened,outcomes FROM attempts ORDER BY id DESC LIMIT 5"):
                        rows = json.loads(raw)
                        for row in rows[:50]:
                            if row.get('status') in ('failed','unsupported'):
                                row['reason']=explain(row)[1]
                        attempts.append({"post":url, "when":stamp, "outcomes":rows[:50], "count":len(rows),
                                         "counts":dict(Counter(r["status"] for r in rows))})
        auto = auto_download.status(database.parent)
        batch = auto.get('batch')
        if not running:
            candidates = {t["token"] for t in threads if t["phase"] == "running"}
            if batch and batch['running']:
                candidates.add(batch['token'])
            running, token = live_download(database.parent, candidates)
        if request_pause and token:
            (database.parent / ("pause-" + uuid.UUID(token).hex)).touch()
        for thread in threads:
            saved_token = thread.pop("token")
            if thread["phase"] == "running" and saved_token != token:
                thread["phase"] = "interrupted"
            if token and saved_token == token and (database.parent / ("pause-"+token)).exists():
                thread["phase"] = "pausing"
        location = database.parent / "files"
        if batch and batch['running'] and batch['token'] != token:
            batch.update(running=False,paused=True,error='Interrupted. Resume to continue from the last saved position.')
        if batch and token and batch.get('token')==token:
            batch['pausing']=(database.parent/('pause-'+token)).exists()
            for src in batch['rows']:
                if src['phase']!='Checking':
                    continue
                thread=next((t for t in threads if t['url']==src['url'] and t['phase'] in ('running','pausing')),None)
                if thread and thread.get('from_page'):
                    src.update(page=thread['page'],page_total=thread.get('page_total'),
                               from_page=thread['from_page'],checked=thread['images']['found'])
                auto_download.progress.timing(src)
        return {"auto":auto,"running":running, "can_pause":bool(token), "threads":threads, "message":message, "attempts":attempts,"held_videos":held_videos,"intake_counts":intake_counts,
                "imagepond_wait":ImagePondPacing(database.parent).remaining(),
                "excluded_count":excluded_count,"intake_folder":str(location) if location.is_dir() else None}

    def pause(self, collection):
        return self.status(collection, request_pause=True)

    def start(self, job, roots, collection, url, archives, *, whole_thread=False, no_archive=False, catalog=None, recovery=None):
        ig_user = instagram.account(url)
        retry = recovery and recovery.get('type')=='video-retry'
        if retry:
            if not ig_user or whole_thread or url!=recovery['source'] or len(recovery['items'])!=1:
                raise ValueError('Choose one saved Instagram video to verify.')
            held = recovery['items'][0]['digest']
            if any(item.get('sha')==held or any(c.get('sha')==held for c in item.get('copies',[]))
                   for item in (catalog or {}).values()):
                raise ValueError('This video already has a catalog record. Refresh the list.')
        if ig_user:
            url = instagram.profile(ig_user)
        elif whole_thread:
            url = thread_url(url)
        if not ig_user and (not isinstance(url, str) or not (FORUM_POST.fullmatch(url) or FORUM_THREAD.fullmatch(url))):
            raise ValueError("Paste an https://forums.socialmediagirls.com post or thread link.")
        with self.lock, ExitStack() as pending:
            if self.active:
                raise ValueError("A source pilot is already running.")
            token = uuid.uuid4().hex if whole_thread else None
            pending.enter_context(download_session(self.directory(collection), token))
            if whole_thread and not ig_user:
                # Another window may have enrolled this thread since the manual button was shown.
                database = self.directory(collection) / "downloads.sqlite3"
                if database.is_file():
                    with closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as db:
                        if url in auto_forum_modes(db):
                            raise ValueError("This thread uses Auto-download. Restore its source if needed, then resume or retry there.")
            install = installation(SourceMove.read(self.state))
            python = install / ".gallery-dl-patched" / "Scripts" / "python.exe"
            cookies = install / "cookies.txt"
            if ig_user and not all((install/name).is_file() for name in ('gallery-dl-instagram.exe','Instagram-Posts-Reels-By-Post.json','cookies-instagram.txt')):
                raise ValueError(f'Instagram needs its extractor, configuration and session in {install}.')
            if ig_user and not all(shutil.which(tool) for tool in ('ffmpeg','ffprobe')):
                raise ValueError('Install FFmpeg and ffprobe before downloading Instagram media.')
            if not ig_user and (not python.is_file() or not cookies.is_file()):
                raise ValueError(f'The pilot needs the gallery-dl installation and forum session in {install}.')
            states, located = ({}, []) if retry else self.archive_evidence(job,roots,archives,no_archive)
            self.active = collection
            self.token = token
            self.message[collection] = "Downloading thread…" if whole_thread else "Checking one post and up to three media items…"
            if ig_user:
                self.message[collection] = "Downloading Instagram posts and reels…" if whole_thread else "Testing one post item and one reel…"
            if recovery:
                self.message[collection] = "Verifying one saved video…" if retry else f"Recovering {len(recovery['items'])} selected files…"
            session = pending.pop_all()
        def work():
            message = "The source pilot stopped before completion."
            try:
                queue = DownloadQueue(self.directory(collection), collection)
                keepers = {}
                for item in (() if retry else (catalog or {}).values()):
                    if item.get("quarantine_only"):
                        continue
                    keepers[item["path"]] = item["sha"]
                    keepers.update({c["path"]:c["sha"] for c in item.get("copies", []) if not c["quarantine"]})
                if not retry:
                    queue.index_keepers((digest, path) for path, digest in keepers.items())
                with closing(queue.connect()) as db, db:
                    if whole_thread:
                        self.save_resume_archives(db,url,archives)
                    db.executemany("INSERT OR REPLACE INTO archive_locations VALUES(?,?,?)",
                                   ((key, path, keepers[path]) for key, path in located if path in keepers))
                args = [str(python), "-B", str(Path(__file__).with_name("download_post.py")), "--state",
                        str(self.directory(collection)), "--collection", collection, "--cookies", str(cookies), "--preview-stdin", "--limit", "3", url]
                if whole_thread:
                    args.extend(["--thread-token",token])
                if ig_user:
                    args = [sys.executable,"-B",str(Path(__file__).with_name("download_instagram.py")),
                            "--state",str(self.directory(collection)),"--collection",collection,"--install",str(install),url]
                    if token:
                        args.extend(["--token",token])
                if recovery:
                    args=[sys.executable if ig_user else str(python),'-B',str(Path(__file__).with_name('download_recovery.py')),
                          str(queue.directory),collection,str(install)]
                result = subprocess.run(args, input=json.dumps(recovery or states), text=True, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, timeout=None if whole_thread or ig_user or recovery else 300,
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                message = "Source pilot finished." if result.returncode == 0 else "Source pilot stopped. Check the forum session and FFmpeg installation."
                if whole_thread:
                    message = "" if result.returncode == 0 else "Download stopped. Check the forum session, available disk space and FFmpeg before resuming."
                if ig_user:
                    message = "Instagram check finished. See the item outcomes below." if result.returncode == 0 else "Instagram stopped. Check the target owner, Instagram session, available disk space and FFmpeg before retrying."
                if recovery:
                    message = "Selected recovery finished." if result.returncode==0 else "Some selected files still need review. Check the source results and recent attempts."
                if retry:
                    message = ("The source confirmed the saved video. Review it before accepting." if result.returncode==0
                               else "The source could not confirm this exact video. The original remains held for review.")
            except (OSError, subprocess.TimeoutExpired):
                message = "The source pilot could not finish. Completed files remain in the intake."
            return message
        self.launch(collection, session, work)
        return self.status(collection)
