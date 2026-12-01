from contextlib import closing
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from download_queue import DownloadQueue
from download_thread import ThreadIndex, page_posts

URL = "https://forums.socialmediagirls.com/threads/example.123/"


class ThreadCheckpointTests(unittest.TestCase):
    def test_reopen_at_next_page_and_retry_incomplete_page(self):
        calls = []
        def read(root, page):
            calls.append(page)
            if calls == [1, 2]:
                raise TimeoutError()
            return (["11", "12"], 2) if page == 1 else (["12","13"], None)
        with tempfile.TemporaryDirectory() as root:
            def reopen():
                return ThreadIndex(DownloadQueue(root), URL)
            self.assertTrue(reopen().advance(read))
            with self.assertRaises(TimeoutError):
                reopen().advance(read)
            self.assertFalse(reopen().advance(read))
            self.assertFalse(reopen().advance(read))
            self.assertEqual(calls, [1,2,2])
            with closing(reopen().queue.connect()) as db:
                self.assertEqual(db.execute("SELECT post,page,slot FROM thread_posts ORDER BY page,slot").fetchall(),
                                 [("11",1,1),("12",1,2),("13",2,2)])

    def test_lost_session_and_wrong_thread_do_not_look_like_last_page(self):
        first = '<article data-content="post-8"></article><div data-content="post-99"></div>'
        link = '<a class="pageNav-jump pageNav-jump--next" href="/threads/example.123/page-2"></a>'
        self.assertEqual(page_posts(URL,1,URL,first+link), (["8"], 2))
        self.assertEqual(page_posts(URL,2,URL+"page-2",first), (["8"],None))
        for target, html in [(URL,'Sign in'),(URL+'page-3',first),(URL,first+link.replace('example.123','other.456'))]:
            with self.assertRaises(ValueError):
                page_posts(URL,1,target,html)
