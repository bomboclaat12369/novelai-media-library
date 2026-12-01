"""Persistent intake of discovered items for one collection, independent of download order."""
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import tracking


@contextmanager
def single_worker(directory):
    """The OS drops this lock if Workbench or its extractor exits unexpectedly."""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    with (root / "active.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("A source pilot is already running for this collection.") from error
        yield


class DownloadQueue:
    def __init__(self, directory, collection=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.database = self.directory / "downloads.sqlite3"
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS media(
                    media_key TEXT PRIMARY KEY, status TEXT NOT NULL,
                    digest TEXT, size INTEGER, error TEXT);
                CREATE TABLE IF NOT EXISTS occurrences(
                    post_url TEXT, post_id TEXT, post_date TEXT, link_position INTEGER,
                    child_position TEXT, source_url TEXT, media_key TEXT REFERENCES media(media_key),
                    PRIMARY KEY(post_url,link_position,child_position,media_key));
                CREATE TABLE IF NOT EXISTS attempts(
                    id INTEGER PRIMARY KEY, post_url TEXT NOT NULL, happened TEXT DEFAULT CURRENT_TIMESTAMP,
                    outcomes TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS objects(digest TEXT PRIMARY KEY, filename TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_details(
                    post_url TEXT, link_position INTEGER, child_position TEXT, media_key TEXT,
                    original_name TEXT, entry_url TEXT,
                    PRIMARY KEY(post_url,link_position,child_position,media_key));
            """)
            slot = ["post_url","link_position","child_position","media_key"]
            tracking.journal().install(db, {
                "media": (["media_key"], ["media_key","status","digest","size","error"], "download.media"),
                "occurrences": (slot, slot + ["post_id","post_date","source_url"], "download.occurrence"),
                "source_details": (slot, slot + ["original_name","entry_url"], "download.source"),
                "attempts": (["id"], ["id","post_url","happened","outcomes"], "download.attempt"),
            })
            if collection:
                tracking.journal().observe(db, "download.collection", collection,
                                           {"collection":collection, "recipe":"gallery-dl-single-post-v1"})

    def connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        tracking.configure(db)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    @contextmanager
    def history_db(path):
        with closing(sqlite3.connect(path,timeout=30)) as db, db:
            tracking.configure(db)
            yield db

    def record_attempt(self, url, outcomes):
        import json
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO attempts(post_url,outcomes) VALUES(?,?)", (url, json.dumps(outcomes)))

    def observe(self, key, *, post_url, post_id, post_date, position, child, source_url, initial="queued",
                original_name=None, entry_url=None):
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO media(media_key,status) VALUES(?,?)",
                       (key, initial))
            if initial != "queued":
                db.execute("UPDATE media SET status=? WHERE media_key=? AND status IN ('queued','failed','archive_review','quarantined','located','recovery')",
                           (initial, key))
            db.execute("INSERT OR IGNORE INTO occurrences VALUES(?,?,?,?,?,?,?)",
                       (post_url, post_id, post_date, position, child, source_url, key))
            db.execute("INSERT OR IGNORE INTO source_details VALUES(?,?,?,?,?,?)",
                       (post_url, position, child, key, original_name, entry_url or post_url))

    def stored(self, key):
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT status,digest,size FROM media WHERE media_key=?", (key,)).fetchone()
            if not row:
                raise ValueError("Discover the media before downloading it.")
            status, digest, size = row
            if status == "complete":
                recorded = db.execute("SELECT filename FROM objects WHERE digest=?", (digest,)).fetchone()
                path = self.directory / "files" / (recorded[0] if recorded else digest)
                try:
                    with path.open("rb") as file:
                        if os.fstat(file.fileno()).st_size == size and hashlib.file_digest(file, "sha256").hexdigest() == digest:
                            return status
                except FileNotFoundError:
                    pass
                db.execute("UPDATE media SET status='recovery',error='Stored copy changed or missing' WHERE media_key=?", (key,))
                return "recovery"
            return status

    def receive(self, key, transfer, validate):
        """One worker per collection. Only a validated, immutable byte sequence can complete an item."""
        status = self.stored(key)
        if status not in ("queued", "failed"):
            return status
        # Failed transfers retain partial streams for inspection; the next attempt uses a clean directory.
        tag = hashlib.sha256(key.encode()).hexdigest()[:16]
        scratch = Path(tempfile.mkdtemp(dir=self.directory, prefix=f"incoming-{tag}-"))
        try:
            path = Path(transfer(Path(scratch)))
            if not path.is_file() or path.is_symlink() or not path.parent.samefile(scratch):
                raise ValueError("Transfer produced no staged media file.")
            if not path.stat().st_size:
                raise ValueError("Transfer produced an empty file.")
            extension = validate(path) or path.suffix.lower()
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", extension):
                raise ValueError("Unrecognized media extension.")
            with path.open("rb") as file:
                size = os.fstat(file.fileno()).st_size
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            with closing(self.connect()) as db, db:
                db.execute("INSERT OR IGNORE INTO objects VALUES(?,?)", (digest, digest+extension))
                filename, = db.execute("SELECT filename FROM objects WHERE digest=?", (digest,)).fetchone()
            target = self.directory / "files" / filename
            target.parent.mkdir(exist_ok=True)
            # Atomic no-clobber install. A restart after linking but before commit reuses the bytes.
            try:
                if os.name == "nt":
                    path.rename(target)
                else:
                    os.link(path, target)
            except FileExistsError:
                with target.open("rb") as file:
                    if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                        raise ValueError("Existing stored file failed its checksum.")
            with closing(self.connect()) as db, db:
                db.execute("UPDATE media SET status='complete',digest=?,size=?,error=NULL WHERE media_key=?",
                           (digest, size, key))
        except Exception as exc:
            with closing(self.connect()) as db, db:
                db.execute("UPDATE media SET status=?,error=? WHERE media_key=?",
                           (getattr(exc, "queue_status", "failed"), type(exc).__name__, key))
            raise
        else:
            if path.exists():
                path.unlink()
        finally:
            if not any(scratch.iterdir()):
                scratch.rmdir()
        return "complete"
