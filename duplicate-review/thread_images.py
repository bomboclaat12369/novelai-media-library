"""Thread-scoped photo counts and resumable source links in original post order."""
from collections import Counter
from contextlib import closing
import json

from imagepond_pacing import WaitStopped, imagepond

PHOTO_EXTENSIONS = frozenset(("jpg","jpeg","jpe","jfif","png","apng","gif","webp","avif","tif","tiff","bmp","heic","heif"))
POST_BASE = "https://forums.socialmediagirls.com/posts/"


def photo_filename(name):
    return bool(name and '.' in name and name.rpartition(".")[2].lower() in PHOTO_EXTENSIONS)


def image_counts(db, url, with_links):
    # Count distinct source images. Reposts keep their separate occurrences.
    counts = {}
    known_slots = set()
    untyped = {}
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    exclusions = "LEFT JOIN recovery_exclusions e USING(media_key)" if "recovery_exclusions" in tables else ""
    status_sql = ("CASE WHEN e.excluded=1 AND m.status!='complete' THEN 'excluded' ELSE m.status END"
                  if exclusions else "m.status")
    records = db.execute(f"""
        SELECT p.post,s.link_position,s.media_key,s.original_name,o.filename,{status_sql}
        FROM thread_posts p JOIN source_details s ON s.post_url=?||p.post||'/'
        JOIN media m USING(media_key) LEFT JOIN objects o USING(digest) {exclusions}
        WHERE p.url=?""",(POST_BASE,url)) if "source_details" in tables else ()
    for post, pos, key, name, verified, status in records:
        known_slots.add((post,pos))
        if photo_filename(verified or name):
            counts[key] = status
        elif not (verified or name):
            untyped[(post,pos)] = (key,status)
    pending_sources = 0
    if with_links:
        for post,pos,key,state in db.execute(
                "SELECT post,position,image_key,state FROM thread_links WHERE url=?",(url,)):
            pending = state in ("queued","active")
            if pending and not key:
                pending_sources += 1
            if key and (post,pos) in untyped:
                media_key,status = untyped[(post,pos)]
                counts[media_key] = status
            elif key and (post,pos) not in known_slots:
                previous = counts.get(key)
                if previous is None or previous == "failed" and pending:
                    counts[key] = "queued" if pending else state
            elif key in counts and counts[key] == "failed" and pending:
                counts[key] = "queued"
    totals = Counter(counts.values())
    saved = totals["complete"] + totals["located"]
    skipped = totals["quarantined"] + totals["excluded"] + totals["protected"]
    return dict(found=len(counts), remaining=totals["queued"], saved=saved, skipped=skipped,
                attention=len(counts)-saved-skipped-totals["queued"], pending_sources=pending_sources)


def retry_link_state(completed,new):
    if completed:
        old,state = completed
        if all(old.get(k)==new.get(k) for k in ("target","position","direct","meta")):
            return state
    return "queued"


class ThreadWork:
    def __init__(self, index, fetch, discover, transfer, paused, pacing, resolve_local=None):
        self.index, self.url = index, index.url
        self.fetch, self.discover, self.transfer = fetch, discover, transfer
        self.paused, self.pacing = paused, pacing
        self.stop = None
        self.error = None
        self.resolve_local = resolve_local

    def db(self):
        return closing(self.index.queue.connect())

    def discover_next(self):
        with self.db() as db:
            row = db.execute("""SELECT p.post,r.result FROM thread_posts p LEFT JOIN thread_results r
                ON r.url=p.url AND r.post=p.post WHERE p.url=? AND (r.result IS NULL OR r.result IN ('retry','retry_failed'))
                ORDER BY p.page,p.slot LIMIT 1""",(self.url,)).fetchone()
            following, = db.execute("SELECT next_page FROM download_threads WHERE url=?",(self.url,)).fetchone()
        if not row:
            if following is None:
                return False
            self.index.advance(self.fetch)
            return True
        post, previous = row
        outcomes = self.discover(post)
        if any(r["status"]=="paused" for r in outcomes):
            self.stop = "paused"
            return False
        if any(r.get("error") in ("AuthenticationError","AuthorizationError","HttpError","HttpRetry")
               and r.get("source")==f"{POST_BASE}{post}/" for r in outcomes):
            self.stop = "source_error"
            return False
        failed = any(r["status"]=="failed" for r in outcomes)
        tasks = [r for r in outcomes if r["status"]=="listed"]
        with self.db() as db, db:
            # Only replace a previous listing once we have read the whole post.
            completed = {}
            if previous == "retry_failed":
                completed = {pos:(json.loads(message),state) for pos,message,state in db.execute(
                    "SELECT position,message,state FROM thread_links WHERE url=? AND post=? AND state IN ('done','matched_local')",(self.url,post))}
            if not failed:
                db.execute("DELETE FROM thread_links WHERE url=? AND post=?",(self.url,post))
            if tasks:
                db.executemany("""INSERT OR REPLACE INTO thread_links(url,post,position,pond,image_key,source,message,state)
                    VALUES(?,?,?,?,?,?,?,?)""",
                    ((self.url,post,t["position"],int(imagepond(t["target"])),t["image_key"],
                      t["source"],json.dumps(t),retry_link_state(completed.get(t["position"]),t))
                     for t in tasks))
            result = "failed" if failed else "checked"
            if tasks:
                result = "listed_partial" if failed else "listed"
            db.execute("INSERT OR REPLACE INTO thread_results VALUES(?,?,?)",(self.url,post,result))
            if tasks:
                self.finish_post(db,post)
        if tasks and self.resolve_local:
            self.sweep_local(post)
        return True

    def finish_post(self,db,post):
        db.execute("""UPDATE thread_results SET result=CASE WHEN result='listed_partial' OR EXISTS (
                SELECT 1 FROM thread_links WHERE url=:url AND post=:post AND state='failed')
            THEN 'failed' ELSE 'checked' END WHERE url=:url AND post=:post
            AND result IN ('listed','listed_partial') AND NOT EXISTS (
                SELECT 1 FROM thread_links WHERE url=:url AND post=:post AND state IN ('queued','active'))""",
                   {"url":self.url,"post":post})

    def reuse(self,db,post,link):
        outcome = self.resolve_local(db,post,link)
        if not outcome:
            return False
        db.execute("INSERT INTO attempts(post_url,outcomes) VALUES(?,?)",
                   (POST_BASE+post+"/",json.dumps([outcome])))
        db.execute("UPDATE thread_links SET state='matched_local' WHERE url=? AND post=? AND position=?",
                   (self.url,post,link["position"]))
        return True

    def sweep_local(self,post=None):
        # Resolve cheap matches throughout the backlog even while the first remote link is cooling down.
        after = 0
        clause = " AND l.post=:post" if post else ""
        while not self.paused():
            with self.db() as db, db:
                rows = db.execute("""SELECT l.rowid,l.post,l.message FROM thread_links l
                    JOIN thread_results r USING(url,post) WHERE l.url=:url AND l.rowid>:after
                    AND l.state='queued' AND r.result IN ('listed','listed_partial')""" + clause +
                    " ORDER BY l.rowid LIMIT 48",{"url":self.url,"post":post,"after":after}).fetchall()
                if not rows:
                    return
                touched = set()
                for after,owner,message in rows:
                    if self.paused():
                        break
                    if self.reuse(db,owner,json.loads(message)):
                        touched.add(owner)
                for owner in touched:
                    self.finish_post(db,owner)

    def run_link(self, pond):
        with self.db() as db, db:
            task = db.execute("""SELECT l.post,l.position,l.message FROM thread_links l
                JOIN thread_results r USING(url,post) WHERE l.url=? AND l.pond=? AND l.state='queued'
                AND r.result IN ('listed','listed_partial') ORDER BY l.rowid LIMIT 1""",(self.url,int(pond))).fetchone()
            if not task:
                return False
            post,pos,message = task
            link = json.loads(message)
            if self.resolve_local and self.reuse(db,post,link):
                self.finish_post(db,post)
                return True
            where = (self.url,post,pos)
            db.execute("UPDATE thread_links SET state='active' WHERE url=? AND post=? AND position=?",where)
        outcomes = self.transfer(post,link)
        if any(r["status"]=="paused" for r in outcomes):
            self.stop = self.stop or "paused"
            return False
        failed = any(r["status"]=="failed" for r in outcomes)
        unsupported = any(r["status"]=="unsupported" for r in outcomes)
        with self.db() as db, db:
            db.execute("UPDATE thread_links SET state=? WHERE url=? AND post=? AND position=?",
                       ("failed" if failed else "unsupported" if unsupported else "done",*where))
            self.finish_post(db,post)
        return True

    def other_work(self):
        if self.stop or self.paused():
            return False
        return self.run_link(False) or (not self.stop and self.discover_next())

    def run(self):
        if self.pacing:
            self.pacing.while_waiting = self.during_wait
        try:
            if self.resolve_local:
                self.sweep_local()
            while not self.stop and not self.paused():
                if self.transfer and not self.pacing.remaining() and self.run_link(True):
                    continue
                if self.other_work():
                    continue
                if self.stop or self.paused():
                    break
                if not self.transfer or not self.run_link(True):
                    return self.stop or "finished"
            return self.stop or "paused"
        finally:
            if self.pacing:
                self.pacing.while_waiting = None
            if self.error is not None:
                raise self.error

    def during_wait(self):
        # Stay single-writer. A nested redirect can also encounter ImagePond.
        # Let that request use the same clock without recursively dispatching work.
        self.pacing.while_waiting = None
        try:
            worked = self.other_work()
            if self.stop or self.paused():
                raise WaitStopped()
            return worked
        except WaitStopped:
            raise
        except Exception as error:
            self.error = error
            self.stop = "interrupted"
            raise WaitStopped() from error
        finally:
            self.pacing.while_waiting = self.during_wait
