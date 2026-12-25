"""Persistent intake of discovered items for one collection, independent of download order."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import tracking


@dataclass(frozen=True)
class PreparedVideo:
    path: Path
    extension: str
    review: str | None = None
    components: tuple = ()


def intake_directory(state, collection):
    return Path(state) / "download-intake" / hashlib.sha256(collection.encode()).hexdigest()


def file_stamp(path):
    st = path.stat()
    return f'{st.st_size}:{st.st_mtime_ns}:{st.st_ctime_ns}:{st.st_ino}'


def verified_file(path, digest, size):
    try:
        if not path.is_absolute() or path.resolve() != path or path.is_symlink():
            return False
        with path.open('rb') as handle:
            return (os.fstat(handle.fileno()).st_size == size
                    and hashlib.file_digest(handle, 'sha256').hexdigest() == digest)
    except (ValueError, OSError):
        return False


def reviewed_move(directory, source, digest):
    # The duplicate checker owns manual move/Undo state. A missing intake file
    # on its own is never evidence of a deliberate discard.
    intake=source.parent==directory/'files' and source.stem==digest
    if (directory/'downloads.sqlite3').is_file():
        with closing(sqlite3.connect((directory/'downloads.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='source_replacements'").fetchone():
                row=db.execute('SELECT evidence FROM source_replacements WHERE original=?',(digest,)).fetchone()
                if row:
                    rep=json.loads(row[0])
                    if intake or source==Path(rep['old']['path']):
                        if verified_file(Path(rep['backup']),digest,rep['old']['size']):
                            return (rep['backup'],rep['new']['path'],rep['new']['sha'])
                        return None
            if intake and db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_quarantine'").fetchone():
                row=db.execute('SELECT action FROM auto_quarantine WHERE digest=? AND filename=?',(digest,source.name)).fetchone()
                if row:
                    from engine import QUARANTINE
                    return (str(source.parent/QUARANTINE/row[0]/source.name),None,None)
    if directory.parent.name != 'download-intake':
        return None
    review = directory.parent.parent / 'review.sqlite3'
    if not review.is_file():
        return None
    with closing(sqlite3.connect(review.as_uri()+'?mode=ro',uri=True)) as db:
        return db.execute("SELECT dst,keeper_path,keeper_sha FROM moves WHERE src=? AND sha=? AND state='moved' "
                          "ORDER BY created DESC,rowid DESC LIMIT 1", (str(source),digest)).fetchone()


CHECKSUM_EVIDENCE = 'Original source and local file matched by SHA-256'


def confirmation_label(evidence):
    if evidence in (CHECKSUM_EVIDENCE,'Matched by post and filename','Matched by post and filename (.jpeg and .jpg)'):
        return evidence
    return 'Confirmed in post review'


def confirmed_state(directory, record):
    name,digest,size,stamp,held = record
    if held:
        return 'quarantined'
    path = Path(name)
    try:
        if path.is_file() and path.resolve() == path and (file_stamp(path)==stamp or verified_file(path,digest,size)):
            return 'located'
    except OSError:
        pass
    return 'quarantined' if reviewed_move(directory,path,digest) else 'recovery'


class WorkerBusy(ValueError):
    exit_code = 75


@contextmanager
def single_worker(directory, name="active.lock"):
    """The OS drops this lock if Workbench or its extractor exits unexpectedly."""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    with (root / name).open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise WorkerBusy("A source pilot is already running for this collection.") from error
        yield lock


@contextmanager
def download_session(directory, token=None):
    """Own the entire run, including gaps between independently locked extractors."""
    with single_worker(directory, "session.lock") as lock:
        # A previous version or an orphaned extractor may hold only active.lock.
        with single_worker(directory):
            # Windows locks byte zero. Leave the owner readable starting at byte one.
            lock.truncate(1)
            lock.seek(1)
            lock.write((token or "busy").encode("ascii"))
            lock.flush()
        yield


def live_download(directory, candidates):
    """Return (busy, pausable token). Stale lock files alone are never evidence."""
    path = directory / "session.lock"
    if not path.is_file() and not (directory / "active.lock").is_file():
        return False, None
    try:
        # Keep this probe until the legacy probe ends so a new session cannot
        # start between them and find its first extractor blocked by a reader.
        with single_worker(directory, "session.lock"):
            if not candidates:
                return False, None
            try:
                with single_worker(directory):
                    return False, None
            except WorkerBusy:
                # A legacy worker has no owner record. Never choose between runs.
                token = next(iter(candidates)) if len(candidates) == 1 else None
    except WorkerBusy:
        with path.open("rb", buffering=0) as owner:
            owner.seek(1)
            token = owner.read(33).decode("ascii", errors="replace")
    if token in candidates and isinstance(token, str) and re.fullmatch("[a-f0-9]{32}", token):
        return True, token
    return True, None


def intake_name(state, path, digest):
    directory = path.parent.parent
    if path.parent.name != 'files' or directory.parent != state/'download-intake':
        return path.name
    database = directory/'downloads.sqlite3'
    if not database.is_file():
        return path.name
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as db:
        row = db.execute("""SELECT s.original_name FROM source_details s JOIN media m USING(media_key)
                            WHERE m.digest=? AND s.original_name IS NOT NULL ORDER BY s.rowid LIMIT 1""",
                         (digest,)).fetchone()
    if row and row[0] and Path(row[0]).name == row[0] and Path(row[0]).suffix.lower() == path.suffix.lower():
        return row[0]
    return path.name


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
                CREATE INDEX IF NOT EXISTS occurrence_source ON occurrences(source_url,media_key);
                CREATE TABLE IF NOT EXISTS album_archive_matches(
                    thread TEXT,post TEXT,position INTEGER,child TEXT,media_key TEXT,source_url TEXT,
                    PRIMARY KEY(thread,post,position,child,media_key));
                CREATE TABLE IF NOT EXISTS attempts(
                    id INTEGER PRIMARY KEY, post_url TEXT NOT NULL, happened TEXT DEFAULT CURRENT_TIMESTAMP,
                    outcomes TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS objects(digest TEXT PRIMARY KEY, filename TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS keeper_index(digest TEXT, path TEXT, PRIMARY KEY(digest,path));
                CREATE TABLE IF NOT EXISTS object_sites(digest TEXT PRIMARY KEY, external_path TEXT, stamp TEXT);
                CREATE TABLE IF NOT EXISTS archive_locations(media_key TEXT, path TEXT, digest TEXT, PRIMARY KEY(media_key,path));
                CREATE TABLE IF NOT EXISTS archive_confirmations(media_key TEXT PRIMARY KEY,post TEXT,path TEXT,digest TEXT,
                    size INTEGER,stamp TEXT,quarantined INTEGER,position TEXT,evidence TEXT);
                CREATE TABLE IF NOT EXISTS recovery_exclusions(media_key TEXT PRIMARY KEY,name TEXT,post TEXT,excluded INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS legacy_silent(path TEXT PRIMARY KEY,digest TEXT NOT NULL,stamp TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_details(
                    post_url TEXT, link_position INTEGER, child_position TEXT, media_key TEXT,
                    original_name TEXT, entry_url TEXT,
                    PRIMARY KEY(post_url,link_position,child_position,media_key));
            """)
            slot = ["post_url","link_position","child_position","media_key"]
            tracking.journal().install(db, {
                "media": (["media_key"], ["media_key","status","digest","size","error"], "download.media"),
                "occurrences": (slot, slot + ["post_id","post_date","source_url"], "download.occurrence"),
                "album_archive_matches": (["thread","post","position","child","media_key"],
                    ["thread","post","position","child","media_key","source_url"], "download.album_archive_match"),
                "source_details": (slot, slot + ["original_name","entry_url"], "download.source"),
                "attempts": (["id"], ["id","post_url","happened","outcomes"], "download.attempt"),
                "object_sites": (["digest"], ["digest","external_path","stamp"], "download.storage"),
                "archive_locations": (["media_key","path"], ["media_key","path","digest"], "download.archive_location"),
                "archive_confirmations": (["media_key"],["media_key","post","path","digest","size","stamp","quarantined","position","evidence"],"download.archive_confirmation"),
                "recovery_exclusions": (["media_key"],["media_key","name","post","excluded"],"download.recovery_exclusion"),
                "legacy_silent": (["path"],["path","digest","stamp"],"download.legacy_accept_silent"),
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
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO attempts(post_url,outcomes) VALUES(?,?)", (url, json.dumps(outcomes)))

    def index_keepers(self, rows):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM keeper_index")
            db.executemany("INSERT OR IGNORE INTO keeper_index VALUES (?,?)", rows)

    def observe(self, key, *, post_url, post_id, post_date, position, child, source_url, initial="queued",
                original_name=None, entry_url=None):
        with closing(self.connect()) as db, db:
            self.observe_in(db,key,post_url=post_url,post_id=post_id,post_date=post_date,position=position,
                            child=child,source_url=source_url,initial=initial,original_name=original_name,entry_url=entry_url)

    @staticmethod
    def observe_in(db, key, *, post_url, post_id, post_date, position, child, source_url, initial="queued",
                original_name=None, entry_url=None):
        db.execute("INSERT OR IGNORE INTO media(media_key,status) VALUES(?,?)",
                   (key, initial))
        if initial != "queued":
            db.execute("UPDATE media SET status=? WHERE media_key=? AND status IN ('queued','failed','archive_review','quarantined','located','recovery','check_file')",
                       (initial, key))
        db.execute("INSERT OR IGNORE INTO occurrences VALUES(?,?,?,?,?,?,?)",
                   (post_url, post_id, post_date, position, child, source_url, key))
        slot = (post_url,position,child,key)
        if post_date:
            db.execute("""UPDATE occurrences SET post_date=? WHERE post_url=? AND link_position=?
                AND child_position=? AND media_key=? AND post_date IS NULL""",(post_date,*slot))
        if child == "[]" and source_url != post_url:
            db.execute("""UPDATE occurrences SET source_url=? WHERE post_url=? AND link_position=? AND child_position=?
                AND media_key=? AND source_url=post_url""",(source_url,*slot))
        db.execute("INSERT OR IGNORE INTO source_details VALUES(?,?,?,?,?,?)",(*slot,original_name,entry_url or post_url))
        if original_name:
            db.execute("""UPDATE source_details SET original_name=? WHERE post_url=? AND link_position=? AND child_position=?
                AND media_key=? AND original_name IS NULL""",(original_name,*slot))

    def stored(self, key):
        with closing(self.connect()) as db, db:
            return self.stored_in(db,key)

    def stored_in(self, db, key):
        row = db.execute("SELECT status,digest,size FROM media WHERE media_key=?", (key,)).fetchone()
        if not row:
            raise ValueError("Discover the media before downloading it.")
        status, digest, size = row
        if status == "complete":
            recorded = db.execute("SELECT filename FROM objects WHERE digest=?", (digest,)).fetchone()
            path = self.directory / "files" / (recorded[0] if recorded else digest)
            site = db.execute("SELECT external_path FROM object_sites WHERE digest=?", (digest,)).fetchone()
            if site and site[0]:
                path = Path(site[0])
            if verified_file(path, digest, size):
                return status
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='discard_upgrades'").fetchone():
                replacement = db.execute('''WITH RECURSIVE newer(d) AS (
                    SELECT preferred FROM discard_upgrades WHERE original=?
                    UNION SELECT preferred FROM discard_upgrades JOIN newer ON original=d)
                    SELECT d,filename,size FROM newer JOIN objects ON objects.digest=d
                    JOIN media ON media.digest=d WHERE media.status='complete' ''',(digest,))
                if any(Path(name).name==name and verified_file(self.directory/'files'/name,d,size)
                       for d,name,size in replacement):
                    return 'quarantined'
            if reviewed_move(self.directory, path, digest):
                return 'quarantined'
            db.execute("UPDATE media SET status='recovery',error='Stored copy changed or missing' WHERE media_key=?", (key,))
            return "recovery"
        if db.execute("SELECT 1 FROM recovery_exclusions WHERE media_key=? AND excluded=1",(key,)).fetchone():
            return 'excluded'
        if status in ('queued','failed','archive_review','quarantined','located','recovery','check_file'):
            confirmed = db.execute("SELECT path,digest,size,stamp,quarantined FROM archive_confirmations WHERE media_key=?",(key,)).fetchone()
            if confirmed:
                status = confirmed_state(self.directory,confirmed)
                db.execute("UPDATE media SET status=? WHERE media_key=? AND status!=?",(status,key,status))
        return status

    def recovery_allowed(self,key):
        """A fresh archive miss cannot override a saved copy or a duplicate decision."""
        with closing(self.connect()) as db:
            if db.execute("SELECT 1 FROM recovery_exclusions WHERE media_key=? AND excluded=1",(key,)).fetchone():
                return False
            row = db.execute("SELECT status,digest FROM media WHERE media_key=?",(key,)).fetchone()
            if row and (row[0] not in ('queued','failed','recovery','archive_review') or row[1]):
                return False
            confirmation = db.execute("SELECT 1 FROM archive_confirmations WHERE media_key=?",(key,)).fetchone()
            if confirmation:
                return False
            for name,digest in db.execute('SELECT path,digest FROM archive_locations WHERE media_key=?',(key,)):
                path=Path(name)
                if path.exists() or reviewed_move(self.directory,path,digest):
                    return False
        return True

    def retained_validated_video(self, db, key):
        if db.execute("SELECT status,error FROM media WHERE media_key=?", (key,)).fetchone() != ("failed","ValueError"):
            return None
        tag = hashlib.sha256(key.encode()).hexdigest()[:16]
        folders = list(self.directory.glob(f"incoming-{tag}-*"))
        if len(folders) != 1 or folders[0].resolve() != folders[0] or not folders[0].is_dir():
            return None
        files = list(folders[0].iterdir())
        if len(files) != 1:
            return None
        candidate = files[0]
        if (candidate.resolve() != candidate or not candidate.is_file() or candidate.stem != "media"
                or candidate.suffix.lower() not in (".mp4",".webm",".mov",".mkv",".avi",".wmv",".ts")):
            return None
        last = db.execute("""SELECT json_extract(j.value,'$.stage'),json_extract(j.value,'$.status')
            FROM attempts a, json_each(a.outcomes) j WHERE a.post_url IN
            (SELECT post_url FROM occurrences WHERE media_key=?) AND json_extract(j.value,'$.key')=?
            ORDER BY a.id DESC LIMIT 1""", (key,key)).fetchone()
        return candidate if last == ("Saving media","failed") else None

    def receive(self, key, transfer, validate, *, legacy_hold=False, recover=False):
        """One worker per collection. Only a validated, immutable byte sequence can complete an item."""
        status = self.stored(key)
        if legacy_hold:
            with closing(self.connect()) as db:
                if db.execute("SELECT status,digest FROM media WHERE media_key=?",(key,)).fetchone()!=('review_streams',None):
                    return status
        elif recover:
            if status!='recovery' or not self.recovery_allowed(key):
                return status
        elif status not in ("queued", "failed"):
            return status
        retained = None
        if status == "failed" and not recover and not legacy_hold:
            with closing(self.connect()) as db:
                retained = self.retained_validated_video(db,key)
        # Partial transfers stay separate. Only a known save-stage failure may reuse completed bytes.
        tag = hashlib.sha256(key.encode()).hexdigest()[:16]
        scratch = Path(tempfile.mkdtemp(dir=self.directory, prefix=f"incoming-{tag}-"))
        try:
            if retained is None:
                path = Path(transfer(scratch))
            else:
                path = scratch / retained.name
                try:
                    os.link(retained,path)
                except OSError:
                    shutil.copyfile(retained,path)
            if not path.is_file() or path.is_symlink() or not path.parent.samefile(scratch):
                raise ValueError("Transfer produced no staged media file.")
            if not path.stat().st_size:
                raise ValueError("Transfer produced an empty file.")
            prepared = validate(path)
            review = None
            if isinstance(prepared, PreparedVideo):
                path, extension, review = prepared.path, prepared.extension, prepared.review
                if not path.is_file() or path.is_symlink() or path.resolve() != path or not path.parent.samefile(scratch):
                    raise ValueError("Prepared video left its staging folder.")
            else:
                extension = prepared or path.suffix.lower()
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", extension):
                raise ValueError("Unrecognized media extension.")
            with path.open("rb") as file:
                size = os.fstat(file.fileno()).st_size
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            with closing(self.connect()) as db, db:
                db.execute("INSERT OR IGNORE INTO objects VALUES(?,?)", (digest, digest+extension))
                filename, = db.execute("SELECT filename FROM objects WHERE digest=?", (digest,)).fetchone()
            target = self.directory / "files" / filename
            external = None
            if not target.exists():
                if reviewed_move(self.directory,target,digest):
                    # The same bytes can arrive under another provider ID. Keep
                    # its occurrence and follow the original review (including Undo).
                    with closing(self.connect()) as db, db:
                        db.execute("UPDATE media SET status='complete',digest=?,size=?,error=NULL WHERE media_key=?",
                                   (digest,size,key))
                    path.unlink()
                    return 'quarantined'
                with closing(self.connect()) as db:
                    candidates = db.execute("""SELECT external_path FROM object_sites WHERE digest=? AND external_path IS NOT NULL
                                            UNION ALL SELECT path FROM keeper_index WHERE digest=?""", (digest,digest))
                    external = next((Path(p) for p, in candidates if verified_file(Path(p), digest, size)), None)
            # Atomic no-clobber install. A restart after linking but before commit reuses the bytes.
            if external is None:
                target.parent.mkdir(exist_ok=True)
                try:
                    if os.name == "nt":
                        path.rename(target)
                    else:
                        os.link(path, target)
                except FileExistsError:
                    if not verified_file(target, digest, size):
                        raise ValueError("Existing stored file failed its checksum.")
                if path.exists():
                    path.unlink()
            with closing(self.connect()) as db, db:
                db.execute("INSERT OR REPLACE INTO object_sites VALUES(?,?,?)",
                           (digest, str(external) if external else None, file_stamp(external or target)))
                status = 'review_streams' if review else 'complete'
                if getattr(self,'auto_source',None) and not external and db.execute(
                        "SELECT 1 FROM discard_upgrades WHERE original=?",(digest,)).fetchone():
                    db.execute("INSERT OR IGNORE INTO auto_review VALUES(?,?,?,'checking',CURRENT_TIMESTAMP)",
                               (digest,key,self.auto_source))
                    db.execute("UPDATE auto_review SET decision='checking' WHERE digest=?",(digest,))
                elif getattr(self,'auto_source',None) and not external and not db.execute(
                        "SELECT 1 FROM media WHERE digest=? AND status IN ('complete','review_streams') LIMIT 1",(digest,)).fetchone():
                    decision='pending' if extension in ('.mp4','.webm','.mov','.mkv','.m4v','.avi','.wmv','.ts') else 'checking'
                    db.execute("INSERT OR IGNORE INTO auto_review VALUES(?,?,?,?,CURRENT_TIMESTAMP)",
                               (digest,key,self.auto_source,decision))
                if getattr(self,'auto_source',None) and not external:
                    # Allocate on first new file, atomically with its intake receipt.
                    # All sources and resumed workers use the same run token.
                    token=getattr(self,'auto_token',None) or 'legacy'
                    db.execute("""INSERT OR IGNORE INTO auto_batches
                        SELECT digest,?,coalesce((SELECT number FROM auto_batches WHERE token=? LIMIT 1),
                                                  (SELECT coalesce(max(number),0)+1 FROM auto_batches))
                        FROM auto_review WHERE digest=?""",(token,token,digest))
                db.execute("UPDATE media SET status=?,digest=?,size=?,error=? WHERE media_key=?",
                           (status, digest, size, review, key))
                if retained is not None:
                    tracking.journal().observe(db,'download.validated_staging_reuse',key,
                        {'path':str(retained),'sha256':digest,'bytes':size})
                if isinstance(prepared,PreparedVideo) and prepared.components:
                    tracking.journal().observe(db,'download.stream_components',key,
                        {'output_sha256':digest,'components':prepared.components})
        except Exception as exc:
            if not legacy_hold:
                with closing(self.connect()) as db, db:
                    db.execute("UPDATE media SET status=?,error=? WHERE media_key=?",
                               ('recovery' if recover else getattr(exc, "queue_status", "failed"), type(exc).__name__, key))
            raise
        else:
            if path.exists():
                path.unlink()
        finally:
            if not any(scratch.iterdir()):
                scratch.rmdir()
        return status
