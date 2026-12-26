"""Checkpoint a forum thread one page at a time in its collection's intake database."""
from contextlib import closing
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin

from download_post import FORUM_THREAD, IMAGEPOND_PLAYER, forum_link_target, imagepond_original_key, linked_media_category, public_source
from imagepond_pacing import imagepond
import tracking
from thread_images import ThreadWork, image_counts


def thread_url(url):
    if not isinstance(url, str) or not FORUM_THREAD.fullmatch(url):
        raise ValueError("Paste the forum thread link to index its posts.")
    return url.rstrip("/") + "/"


def auto_forum_modes(db):
    """Current automatic ownership survives removing a source or starting a different batch."""
    tables={name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    modes={}
    if 'auto_forum_modes' in tables:
        modes.update(db.execute("SELECT url,mode FROM auto_forum_modes"))
    elif 'auto_review' in tables:
        # Earlier versions did not keep per-thread modes. A download receipt alone
        # establishes ownership but cannot prove permission to process videos.
        modes.update((url,None) for url, in db.execute("SELECT DISTINCT url FROM auto_review")
                     if url and FORUM_THREAD.fullmatch(url))
    if 'auto_status' in tables:
        last=db.execute("SELECT payload FROM auto_status WHERE id=1").fetchone()
        batch=json.loads(last[0]) if last else {}
        if batch.get('mode') in ('photos','both'):
            for row in batch.get('rows',[]):
                if row.get('kind')=='SocialMediaGirls' and not modes.get(row['url']):
                    modes[row['url']]=batch['mode']
    if 'auto_deferred' in tables:
        for url, in db.execute("SELECT DISTINCT url FROM auto_deferred"):
            modes[url]=modes.get(url) or 'photos'
    if 'auto_sources' in tables:
        for url, in db.execute("SELECT url FROM auto_sources"):
            if FORUM_THREAD.fullmatch(url):
                modes.setdefault(url,None)
    return modes


class PagePosts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.posts = {}
        self.links = set()
        self.pages = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article" and (post := re.fullmatch(r"post-(\d+)", attrs.get("data-content") or "")):
            self.posts[post[1]] = None
        if tag == "a" and "pageNav-jump--next" in (attrs.get("class") or "").split():
            self.links.add(attrs.get("href") or "")
        if tag=='a' and (attrs.get('href') or '').rstrip('/').split('/')[-1].startswith('page-'):
            self.pages.add(attrs['href'])


def page_posts(root, page, destination, html, with_total=False):
    root = thread_url(root)
    allowed = {root + "page-" + str(page)}
    if page == 1:
        allowed.add(root.rstrip("/"))
    if destination.rstrip("/") not in allowed:
        raise ValueError("The forum redirected away from the requested page. Its checkpoint is still open.")
    parser = PagePosts()
    parser.feed(html)
    parser.close()
    if not parser.posts:
        raise ValueError("No forum posts were found. Check the session before resuming.")
    expected = root + "page-" + str(page + 1)
    if any(urljoin(destination, link).rstrip("/") != expected for link in parser.links):
        raise ValueError("The next-page link did not point to the next page of this thread.")
    result=list(parser.posts), page + 1 if parser.links else None
    if not with_total:
        return result
    pages=[int(m[1]) for href in parser.pages if (m:=re.fullmatch(
        re.escape(root)+r'page-([1-9]\d{0,6})/?',urljoin(destination,href)))]
    last=max(pages,default=page)
    total=page if not parser.links else last if last>page+1 else None
    return (*result,total)


def fetch_page(root, page, cookies, with_total=False):
    from gallery_dl import config, extractor
    config.set(("cache",), "file", ":memory:")
    config.set(("extractor", "socialmediagirlsforum"), "cookies", str(cookies))
    config.set(("extractor",), "cookies-update", False)
    config.set(("extractor",), "timeout", 20)
    config.set(("extractor",), "retries", 1)
    url = thread_url(root) + "page-" + str(page)
    source = extractor.find(url)
    source.initialize()
    with source.request_page(url) as response:
        response.raise_for_status()
        return page_posts(root, page, response.url, response.text,with_total)


class ThreadIndex:
    def __init__(self, queue, url):
        self.queue = queue
        self.url = thread_url(url)
        with closing(queue.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS download_threads(
                    url TEXT PRIMARY KEY, next_page INTEGER, last_page INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS thread_page_counts(url TEXT PRIMARY KEY,first_page INTEGER,total INTEGER);
                CREATE TABLE IF NOT EXISTS thread_posts(
                    url TEXT NOT NULL, post TEXT NOT NULL, page INTEGER NOT NULL, slot INTEGER NOT NULL,
                    PRIMARY KEY(url,post));
                CREATE INDEX IF NOT EXISTS thread_post_order ON thread_posts(url,page,slot);
                CREATE TABLE IF NOT EXISTS thread_results(
                    url TEXT NOT NULL, post TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(url,post));
                CREATE TABLE IF NOT EXISTS thread_link_progress(
                    url TEXT PRIMARY KEY, token TEXT NOT NULL, post TEXT NOT NULL, position INTEGER NOT NULL, links_left INTEGER);
                CREATE TABLE IF NOT EXISTS thread_links(
                    url TEXT NOT NULL, post TEXT NOT NULL, position INTEGER NOT NULL, pond INTEGER NOT NULL,
                    image_key TEXT, source TEXT NOT NULL, message TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(url,post,position));
                CREATE INDEX IF NOT EXISTS thread_link_post_state ON thread_links(url,post,state);
                CREATE INDEX IF NOT EXISTS thread_link_queue ON thread_links(url,pond,state);
                CREATE TABLE IF NOT EXISTS thread_runs(url TEXT PRIMARY KEY, token TEXT, phase TEXT);
            """)
            tracking.journal().install(db,{
                "thread_links": (["url","post","position"], ["url","post","position","source","image_key"], "download.thread_link"),
                "thread_posts": (["url","post"], ["url","post","page","slot"], "download.thread_post"),
                "thread_results": (["url","post"], ["url","post","result"], "download.thread_result"),
            })
            db.execute("INSERT OR IGNORE INTO download_threads(url,next_page) VALUES(?,1)", (self.url,))

    def advance(self, fetch):
        with closing(self.queue.connect()) as db:
            page, = db.execute("SELECT next_page FROM download_threads WHERE url=?", (self.url,)).fetchone()
        if page is None:
            return False
        posts, following, *reported = fetch(self.url, page)
        if not posts or following not in (None, page + 1):
            raise ValueError("Incomplete thread page.")
        with closing(self.queue.connect()) as db, db:
            # The post list and its continuation commit together, including on process interruption.
            updated = db.execute("UPDATE download_threads SET last_page=?,next_page=? WHERE url=? AND next_page=?",
                                 (page, following, self.url, page))
            if updated.rowcount:
                db.execute("""INSERT INTO thread_page_counts VALUES(?,?,?)
                    ON CONFLICT(url) DO UPDATE SET total=CASE WHEN excluded.total IS NULL
                    AND total>? THEN total ELSE excluded.total END""",
                    (self.url,page,reported[0] if reported else None,page))
                db.executemany("INSERT OR IGNORE INTO thread_posts VALUES(?,?,?,?)",
                               ((self.url, post, page, i) for i,post in enumerate(posts, 1)))
        return following is not None

    def use_source_preview(self, db):
        """Only an explicit download can consume a completed listing for this thread."""
        report = self.queue.directory/'source-preview'/'report.sqlite3'
        if not report.is_file():return
        import sqlite3
        with closing(sqlite3.connect(report.as_uri()+'?mode=ro',uri=True)) as preview:
            preview.execute('BEGIN')
            if not preview.execute("SELECT 1 FROM sqlite_schema WHERE name='run'").fetchone():return
            run=preview.execute("SELECT token FROM run WHERE phase='finished' AND source=?",(self.url,)).fetchone()
            if not run:return
            db.execute('CREATE TABLE IF NOT EXISTS applied_source_previews(token TEXT PRIMARY KEY)')
            if not db.execute('INSERT OR IGNORE INTO applied_source_previews VALUES(?)',run).rowcount:return
            posts={}
            for url,page,slot in preview.execute('SELECT url,page,slot FROM posts'):
                match=re.fullmatch(r'https://forums\.socialmediagirls\.com/posts/(\d+)/',url)
                if not match or not page or not slot:raise ValueError('Invalid forum post in the source preview.')
                posts[url]=match[1]
                db.execute('INSERT OR IGNORE INTO thread_posts VALUES(?,?,?,?)',(self.url,match[1],page,slot))
            known={(p,k,'.'.join(map(str,[pos,*json.loads(child)]))) for p,k,pos,child in db.execute("""
                SELECT o.post_url,o.media_key,o.link_position,o.child_position FROM occurrences o
                JOIN thread_posts t ON t.post=o.post_id WHERE t.url=?""",(self.url,))}
            changed={posts[p] for p,k,pos in preview.execute('SELECT post,id,position FROM occurrences') if (p,k,pos) not in known}
            db.executemany("UPDATE thread_results SET result='retry' WHERE url=? AND post=?",((self.url,p) for p in changed))
            # The last listed page may have grown since the preview.
            last=preview.execute('SELECT MAX(page) FROM posts').fetchone()[0]
            if last:
                db.execute('UPDATE download_threads SET next_page=? WHERE url=?',(last,self.url))

    def revisit_supported_links(self, db):
        # Keep old outcomes as evidence. Reopen only links for which the installed reader changed.
        rows = db.execute("""SELECT post,position,message,state,image_key FROM thread_links WHERE url=?
            AND state IN ('unsupported','failed') AND json_extract(message,'$.linked_reader') IS NULL""",
                          (self.url,)).fetchall()
        for post,position,raw,state,image_key in rows:
            link = json.loads(raw)
            original = link["target"]
            target = forum_link_target(original)
            key = imagepond_original_key(target)
            cdn = state == "unsupported" and key and not image_key
            if not (cdn or IMAGEPOND_PLAYER.fullmatch(target) or linked_media_category(target)):
                continue
            link.update(target=target,source=public_source(target),linked_reader=1)
            if key:
                link["image_key"] = key
            if target != original:
                link["forum_link"] = original
            db.execute("""UPDATE thread_links SET pond=?,source=?,message=?,image_key=?,state='queued'
                WHERE url=? AND post=? AND position=?""",
                       (int(imagepond(target)),link["source"],json.dumps(link),link.get("image_key"),self.url,post,position))
            db.execute("""UPDATE thread_results SET result=CASE WHEN result='failed' THEN 'retry_failed' ELSE 'listed' END
                WHERE url=? AND post=? AND result IN ('checked','failed')""",(self.url,post))

    def checking_link(self, token, post, position, links_left=None):
        with closing(self.queue.connect()) as db, db:
            db.execute("""INSERT OR REPLACE INTO thread_link_progress(url,token,post,position,links_left)
                SELECT url,token,?,?,? FROM thread_runs WHERE url=? AND token=? AND phase='running'""",
                (post,position,links_left,self.url,token))

    def download(self, token, fetch, process, paused, *, transfer=None, pacing=None, resolve_local=None, retry_failed=False):
        """Resume discovered links and posts. Retry old failures once per completed run."""
        with closing(self.queue.connect()) as db, db:
            self.use_source_preview(db)
            self.revisit_supported_links(db)
            for post,pos,key in db.execute("""SELECT DISTINCT l.post,l.position,m.media_key FROM thread_links l
                JOIN occurrences o ON o.post_id=l.post AND o.link_position=l.position
                JOIN media m ON m.media_key=o.media_key WHERE l.url=? AND l.state='failed'
                AND m.status='failed' AND m.error='ValueError'""",(self.url,)).fetchall():
                if self.queue.retained_validated_video(db,key):
                    db.execute("UPDATE thread_links SET state='queued' WHERE url=? AND post=? AND position=?",(self.url,post,pos))
                    db.execute("UPDATE thread_results SET result='retry_failed' WHERE url=? AND post=? AND result='failed'",(self.url,post))
            phase,prior_token = db.execute("SELECT phase,token FROM thread_runs WHERE url=?", (self.url,)).fetchone() or (None,None)
            finished = phase=='finished'
            if finished or getattr(self.queue,'full_scan',False):
                db.execute('DELETE FROM thread_page_counts WHERE url=?',(self.url,))
            if not getattr(self.queue,'photos_only',False) and db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_deferred'").fetchone():
                db.execute("UPDATE thread_results SET result='retry' WHERE url=? AND post IN (SELECT post FROM auto_deferred WHERE url=?)",(self.url,self.url))
                db.execute("DELETE FROM auto_deferred WHERE url=?",(self.url,))
            if getattr(self.queue,'full_scan',False):
                db.execute("UPDATE download_threads SET next_page=1 WHERE url=?",(self.url,))
                db.execute("UPDATE thread_results SET result='retry_failed' WHERE url=? AND result IN ('checked','failed')",(self.url,))
            elif finished or retry_failed:
                # Mark old failures once per explicit retry, even if its worker pauses halfway.
                automatic=bool(getattr(self.queue,'auto_source',None))
                resuming_retry=retry_failed and prior_token==token
                failures=0
                if not automatic or (retry_failed and not resuming_retry):
                    failures=db.execute("UPDATE thread_results SET result='retry_failed' WHERE url=? AND result='failed'",(self.url,)).rowcount
                if finished and not failures and not resuming_retry:
                    db.execute("""UPDATE download_threads SET next_page=MAX(1,last_page-?)
                        WHERE url=? AND next_page IS NULL""",(int(automatic),self.url))
            db.execute("UPDATE thread_runs SET phase='interrupted' WHERE phase='running'")
            db.execute("UPDATE thread_links SET state='queued' WHERE url=? AND state='active'",(self.url,))
            db.execute("DELETE FROM thread_link_progress WHERE url=?", (self.url,))
            db.execute("INSERT OR REPLACE INTO thread_runs VALUES(?,?,'running')", (self.url, token))
        phase = "interrupted"
        try:
            phase = ThreadWork(self, fetch, process, transfer, paused, pacing, resolve_local).run()
            return phase
        finally:
            with closing(self.queue.connect()) as db, db:
                db.execute("UPDATE thread_links SET state='queued' WHERE url=? AND state='active'",(self.url,))
                db.execute("UPDATE thread_runs SET phase=? WHERE url=? AND token=?",(phase,self.url,token))


def thread_status(db):
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='thread_runs'").fetchone():
        return []
    threads = [dict(zip(("url","page","next_page","token","phase","posts","checked","failed"), row)) for row in
            db.execute("""SELECT t.url,t.last_page,t.next_page,r.token,r.phase,
                (SELECT count(*) FROM thread_posts p WHERE p.url=t.url),
                (SELECT count(*) FROM thread_results f WHERE f.url=t.url AND f.result='checked'),
                (SELECT count(*) FROM thread_results f WHERE f.url=t.url AND f.result='failed')
                FROM download_threads t JOIN thread_runs r ON t.url=r.url ORDER BY r.rowid DESC""")]
    has_cursor = db.execute("SELECT 1 FROM sqlite_schema WHERE name='thread_link_progress'").fetchone()
    has_links = bool(db.execute("SELECT 1 FROM sqlite_schema WHERE name='thread_links'").fetchone())
    album_matches = db.execute("SELECT 1 FROM sqlite_schema WHERE name='album_archive_matches'").fetchone()
    page_counts={url:(start,total) for url,start,total in db.execute("SELECT * FROM thread_page_counts")} if db.execute(
        "SELECT 1 FROM sqlite_schema WHERE name='thread_page_counts'").fetchone() else {}
    for run in threads:
        run['from_page'],run['page_total']=page_counts.get(run['url'],(None,None))
        if album_matches:
            run["album_local_matches"], = db.execute("SELECT count(*) FROM album_archive_matches WHERE thread=?",(run["url"],)).fetchone()
        run["images"] = image_counts(db,run["url"],has_links)
        if has_links:
            run["local_matches"], = db.execute("SELECT COUNT(*) FROM thread_links WHERE url=? AND state='matched_local'",
                                               (run["url"],)).fetchone()
        if run["phase"] != "running":
            continue
        post = db.execute("""SELECT p.post FROM thread_posts p LEFT JOIN thread_results r
            ON p.url=r.url AND p.post=r.post WHERE p.url=? AND (r.result IS NULL OR r.result IN ('retry','retry_failed'))
            ORDER BY p.page,p.slot LIMIT 1""",(run["url"],)).fetchone()
        active = has_links and db.execute("""SELECT post,position FROM thread_links
            WHERE url=? AND state='active' ORDER BY pond, rowid LIMIT 1""",(run["url"],)).fetchone()
        if not active and not post:
            continue
        post_id = active[0] if active else post[0]
        cursor = has_cursor and db.execute("""SELECT position,links_left FROM thread_link_progress
            WHERE url=? AND token=? AND post=?""",(run["url"],run["token"],post_id)).fetchone()
        left = (db.execute("""SELECT COUNT(*) FROM thread_links WHERE url=? AND post=?
            AND state IN ('queued','active')""",(run["url"],post_id)).fetchone()[0] if active
                else cursor[1] if cursor else None)
        records, = db.execute("SELECT COUNT(*) FROM occurrences WHERE post_url=?",
                              (f"https://forums.socialmediagirls.com/posts/{post_id}/",)).fetchone()
        run["current_post"] = {"id":post_id, "position":active[1] if active else cursor[0] if cursor else None,
                               "links_left":left, "records":records}
    return threads


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument("url", type=thread_url)
    parser.add_argument("page", type=int)
    parser.add_argument("--cookies", type=Path, required=True)
    args = parser.parse_args()
    posts, following = fetch_page(args.url, args.page, args.cookies)
    print(json.dumps([posts, following]))
