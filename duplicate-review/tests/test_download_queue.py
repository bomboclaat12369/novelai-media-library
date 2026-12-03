from contextlib import closing
import importlib.util
import json
import sqlite3
import struct
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from download_queue import DownloadQueue
from download_post import run_post


def tiny_png(color):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes((0,color,0,0)))) + chunk(b"IEND", b""))


class QueueTests(unittest.TestCase):
    def test_restart_and_missing_copy_keeps_recovery_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            q = DownloadQueue(tmp)
            q.observe("x", post_url="p", post_id="1", post_date=None, position=1, child="[]", source_url="p")
            def fail(scratch):
                (scratch / "partial").write_bytes(b"abc")
                raise InterruptedError()
            with self.assertRaises(InterruptedError):
                q.receive("x", fail, lambda path: None)
            self.assertEqual(DownloadQueue(tmp).stored("x"), "failed")
            def receive(scratch):
                dest = scratch / "test.png"
                dest.write_bytes(tiny_png(128))
                return dest
            self.assertEqual(q.receive("x", receive, lambda path: None), "complete")
            path, = (Path(tmp) / "files").iterdir()
            path.unlink()
            self.assertEqual(q.receive("x", fail, lambda path: None), "recovery")


@unittest.skipUnless(importlib.util.find_spec("gallery_dl"), "Run with the historical gallery-dl interpreter for provider coverage")
class ProviderTests(unittest.TestCase):
    def test_goonbox_optional_metadata_warning_preserves_original(self):
        from gallery_dl import extractor
        from gallery_dl.extractor.common import Message
        post='https://forums.socialmediagirls.com/posts/123/'
        link='https://goonbox.cr/img/fixture'
        find=extractor.find
        def fixture(url):
            ext=find(url)
            if url==post:
                ext.items=lambda:iter([(Message.Queue,link,{'post':{'id':'123'},'num':2})])
            else:
                ext.request_json=lambda *a,**kw:dict(image=dict(encoded_id='abc',original_url='https://example.invalid/photo.jpg',
                                                               original_filename='photo.jpg'),album_nav={})
            return ext
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,'find',side_effect=fixture):
            cookie=Path(tmp)/'cookies.txt'
            cookie.write_text('# Netscape HTTP Cookie File\n')
            rows=run_post(None,post,{},cookie,None,list_only=True)
            self.assertEqual([(r['key'],r['name'],r['position']) for r in rows],[('goonboxabc','photo.jpg',2)])

    def test_count_only_remaining_deferred_links_after_checking_other_hosts(self):
        from gallery_dl import extractor
        from gallery_dl.extractor.common import Message
        post = "https://forums.socialmediagirls.com/posts/123/"
        gallery = "https://pixeldrain.com/l/fixture"
        find = extractor.find
        urls = ["https://imagepond.net/first", gallery, "https://imagepond.net/last"]
        def fixture(url):
            if url == post:
                ext = find(post)
                ext.items = lambda: iter((Message.Queue,link,{"post":{"id":"123"},"num":i})
                                         for i,link in enumerate(urls,1))
            else:
                ext = find(gallery)
                ext.items = lambda: iter(())
            return ext
        links = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=fixture):
            cookie = Path(tmp)/"cookies.txt"
            cookie.write_text("# Netscape HTTP Cookie File\n")
            run_post(None,post,{},cookie,None,list_only=True,pacing=Mock(),
                     on_link=lambda post, pos, left: links.append((pos,left)))
        self.assertEqual(links,[(2,None),(1,2),(3,1)])

    def test_two_posts_shared_gallery_restart_and_exact_duplicate(self):
        from gallery_dl import extractor
        from gallery_dl.extractor.common import Message
        counts = {}
        broken = True
        class Media(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                counts[self.path] = counts.get(self.path, 0) + 1
                if self.path == "/b" and broken:
                    self.send_error(404)
                    return
                payload = tiny_png(17 if self.path == "/b" else 0)
                self.send_response(200)
                self.send_header("Content-Type","image/png")
                self.send_header("Content-Length",str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        server = ThreadingHTTPServer(("127.0.0.1",0), Media)
        worker = threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            base = "https://forums.socialmediagirls.com/posts/"
            a, b = base+"101/", base+"102/"
            gallery = "https://pixeldrain.com/l/fixture"
            find = extractor.find
            def source(url):
                ext = find(url)
                if url in (a,b):
                    post = {"id":"101" if url==a else "102", "date":"2026-12-01"}
                    ext.items = lambda: iter([(Message.Queue, gallery, {"post":post,"num":2 if url==a else 7})])
                else:
                    ext.items = lambda: iter((Message.Url, f"http://127.0.0.1:{server.server_port}/{key}",
                        {"id":key,"filename":key,"extension":"png","num":i}) for i,key in enumerate(("a","b","c"),1))
                return ext
            with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=source):
                cookie = Path(tmp) / "cookies.txt"
                cookie.write_text("# Netscape HTTP Cookie File\n")
                q = DownloadQueue(tmp)
                preview = run_post(None,a,{},cookie,None,list_only=True)
                self.assertEqual([r['key'] for r in preview],['pixeldraina','pixeldrainb','pixeldrainc'])
                self.assertEqual(counts,{},'Preview requested media bytes')
                with tempfile.TemporaryDirectory() as isolated:
                    recovery=DownloadQueue(isolated)
                    selected={'pixeldrainb','pixeldrainc'}
                    states={k:'recovery' for k in selected}
                    recovery.observe('pixeldrainc',post_url=a,post_id='101',post_date=None,position=2,
                                     child='[3]',source_url=a,initial='quarantined')
                    picked=run_post(recovery,a,states,cookie,None,recovery_keys=selected)
                    self.assertEqual([r['status'] for r in picked],['failed','protected'])
                    self.assertEqual(recovery.stored('pixeldrainb'),'recovery')
                    broken=False
                    picked=run_post(recovery,a,states,cookie,None,recovery_keys=selected)
                    self.assertEqual([r['status'] for r in picked],['complete','protected'])
                    self.assertEqual(counts,{'/b':2})
                    self.assertEqual(recovery.stored('pixeldrainc'),'quarantined')
                    counts.clear()
                    broken=True
                with closing(sqlite3.connect(q.database)) as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM occurrences').fetchone()[0],0)
                links = []
                one = run_post(q,a,{},cookie,on_link=lambda post, pos, left: links.append((post,pos,left)))
                self.assertEqual(links,[("101",2,None)])
                self.assertEqual([r["status"] for r in one], ["complete","failed","complete"], one)
                broken = False
                two = run_post(DownloadQueue(tmp),b,{},cookie)
                self.assertEqual([r["status"] for r in two], ["reused","complete","reused"], two)
                self.assertEqual(counts, {"/a":1,"/b":2,"/c":1})
                self.assertEqual(len(list((Path(tmp)/"files").iterdir())),2)
                with closing(sqlite3.connect(q.database)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM occurrences").fetchone()[0],6)
                    rows=db.execute("SELECT link_position,child_position FROM occurrences WHERE media_key='pixeldrainc' ORDER BY link_position")
                    self.assertEqual([(p,json.loads(c)) for p,c in rows],[(2,[3]),(7,[3])])
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
