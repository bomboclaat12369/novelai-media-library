"""Checkpoint a forum thread one page at a time in its collection's intake database."""
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import urljoin

from download_post import FORUM_THREAD
import tracking


def thread_url(url):
    if not isinstance(url, str) or not FORUM_THREAD.fullmatch(url):
        raise ValueError("Paste the forum thread link to index its posts.")
    return url.rstrip("/") + "/"


class PagePosts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.posts = {}
        self.links = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article" and (post := re.fullmatch(r"post-(\d+)", attrs.get("data-content") or "")):
            self.posts[post[1]] = None
        if tag == "a" and "pageNav-jump--next" in (attrs.get("class") or "").split():
            self.links.add(attrs.get("href") or "")


def page_posts(root, page, destination, html):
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
    return list(parser.posts), page + 1 if parser.links else None


def fetch_page(root, page, cookies):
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
        return page_posts(root, page, response.url, response.text)


class ThreadIndex:
    def __init__(self, queue, url):
        self.queue = queue
        self.url = thread_url(url)
        with closing(queue.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS download_threads(
                    url TEXT PRIMARY KEY, next_page INTEGER, last_page INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS thread_posts(
                    url TEXT NOT NULL, post TEXT NOT NULL, page INTEGER NOT NULL, slot INTEGER NOT NULL,
                    PRIMARY KEY(url,post));
            """)
            tracking.journal().install(db,{
                "thread_posts": (["url","post"], ["url","post","page","slot"], "download.thread_post"),
            })
            db.execute("INSERT OR IGNORE INTO download_threads(url,next_page) VALUES(?,1)", (self.url,))

    def advance(self, fetch):
        with closing(self.queue.connect()) as db:
            page, = db.execute("SELECT next_page FROM download_threads WHERE url=?", (self.url,)).fetchone()
        if page is None:
            return False
        posts, following = fetch(self.url, page)
        if not posts or following not in (None, page + 1):
            raise ValueError("Incomplete thread page.")
        with closing(self.queue.connect()) as db, db:
            # The post list and its continuation commit together, including on process interruption.
            updated = db.execute("UPDATE download_threads SET last_page=?,next_page=? WHERE url=? AND next_page=?",
                                 (page, following, self.url, page))
            if updated.rowcount:
                db.executemany("INSERT OR IGNORE INTO thread_posts VALUES(?,?,?,?)",
                               ((self.url, post, page, i) for i,post in enumerate(posts, 1)))
        return following is not None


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
