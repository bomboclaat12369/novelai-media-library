from contextlib import closing
import importlib.util
import json
import os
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
from download_queue import DownloadQueue, PreparedVideo
from download_post import run_post


def tiny_png(color):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes((0,color,0,0)))) + chunk(b"IEND", b""))


class QueueTests(unittest.TestCase):
    @unittest.skipUnless(os.name=="nt","Windows extended paths")
    def test_gallery_long_path_silent_video_stays_in_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            q = DownloadQueue(tmp)
            q.observe("v",post_url="p",post_id="1",post_date=None,position=1,child="[]",source_url="p")
            def transfer(scratch):
                video = scratch / "media.mp4"
                video.write_bytes(b"silent")
                return Path("\\\\?\\" + str(video))
            self.assertEqual(q.receive("v",transfer,lambda p:PreparedVideo(p,".mp4","No audio")),"review_streams")

    def test_only_reuse_staged_bytes_after_documented_save_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            q = DownloadQueue(tmp)
            q.observe("v",post_url="p",post_id="1",post_date=None,position=1,child="[]",source_url="p")
            def transfer(scratch):
                video = scratch / "media.mp4"
                video.write_bytes(b"silent")
                return video
            with self.assertRaisesRegex(ValueError,"staging folder"):
                q.receive("v",transfer,lambda p:PreparedVideo(Path(tmp)/"missing.mp4",".mp4","No audio"))
            with closing(q.connect()) as db:
                self.assertIsNone(q.retained_validated_video(db,"v"))
            q.record_attempt("p",[{"key":"v","stage":"Validating media","status":"failed"}])
            with closing(q.connect()) as db:
                self.assertIsNone(q.retained_validated_video(db,"v"))
            q.record_attempt("p",[{"key":"v","stage":"Saving media","status":"failed"}])
            def validate(path):
                self.assertEqual(path.read_bytes(),b"silent")
                return PreparedVideo(path,".mp4","No audio")
            self.assertEqual(q.receive("v",lambda _:self.fail("Downloaded retained video"),validate),"review_streams")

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
    def test_imagepond_original_links_retain_historical_key_and_reject_thumbnails(self):
        from gallery_dl import extractor
        from gallery_dl.extractor.common import Message
        from download_post import imagepond_original_key
        post = "https://forums.socialmediagirls.com/posts/123/"
        cdn = "https://media.imagepond.net/media/"
        targets = [cdn+"1000346816.jpg", cdn+"images/fixture.JPEG", cdn+"thumbnails/fixture.jpg",
                   cdn+"images/fixture.jpg?variant=small", "https://example.invalid/photo.jpg"]
        find = extractor.find
        def fixture(url):
            ext = find(url)
            if url == post:
                ext.items = lambda: iter((Message.Queue,target,{"post":{"id":"123"},"num":n})
                                         for n,target in enumerate(targets,1))
            return ext
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=fixture):
            cookies = Path(tmp)/"cookies.txt"
            cookies.write_text("# Netscape HTTP Cookie File\\n")
            listing = run_post(None,post,{},cookies,None,list_links=True)
            self.assertEqual([r["image_key"] for r in listing],[imagepond_original_key(t) for t in targets])
            media = run_post(None,post,{},cookies,None,list_only=True)
            self.assertEqual([(r.get("key"),r["position"]) for r in media],[
                ("directlinkmedia.imagepond.net/media/1000346816.jpg",1),
                ("directlinkmedia.imagepond.net/media/images/fixture.jpeg",2),(None,3),(None,4),(None,5)])
            self.assertTrue(all(r["status"]=="unsupported" for r in media[2:]))

    def test_imagepond_player_uses_original_mp4_and_preserves_archive_decisions(self):
        from types import SimpleNamespace
        from gallery_dl import extractor
        post = "https://forums.socialmediagirls.com/posts/123/"
        page = "https://www.imagepond.net/videos/old_player"
        link = dict(direct=False,position=8,target=page,source=page,meta={"post":{"id":"123","date":"2026-01-02"},"num":8})
        player = '<title>Original clip.mp4</title><video poster="https://media.imagepond.net/thumb.jpg"></video>'
        media = '<noscript><video src="https://media.imagepond.net/media/clip.mp4"></video></noscript>'
        find = extractor.find
        pages = []
        def fixture(url):
            host = find(url)
            if url == page:
                def request(target):
                    pages.append(target)
                    return SimpleNamespace(url=target,text=player+media)
                host.request = request
            return host
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=fixture):
            queue = DownloadQueue(Path(tmp)/"queue")
            key = "imagepondvideos/old_player"
            rows = run_post(queue,post,{key:"quarantined"},Path(tmp)/"cookies",None,saved_link=link)
            self.assertEqual([(r["key"],r["status"]) for r in rows],[(key,"quarantined")])
            with closing(queue.connect()) as db:
                self.assertEqual(db.execute("SELECT post_id,link_position,child_position,source_url,original_name "
                    "FROM occurrences JOIN source_details USING(post_url,link_position,child_position,media_key)").fetchone(),
                    ("123",8,"[1]",page,"Original clip.mp4"))
            media = '<video src="https://wrong.example/other.mp4"></video>'
            failed = run_post(queue,post,{},Path(tmp)/"cookies",None,saved_link=link)
            self.assertEqual(failed[0]["status"],"failed")
            self.assertIn("one original MP4",failed[0]["error"])
            self.assertEqual(pages,[page,page])

    def test_wrapped_provider_files_and_linked_albums_keep_post_positions(self):
        from base64 import urlsafe_b64encode
        from types import SimpleNamespace
        from gallery_dl import extractor
        from gallery_dl.extractor.common import Message
        post = "https://forums.socialmediagirls.com/posts/123/"
        turbo = "https://turbo.cr/embed/clip"
        wrapper = "/goto/link-confirmation?url="+urlsafe_b64encode(turbo.encode()).decode().rstrip("=")
        targets = [wrapper,"https://gofile.io/d/folder","https://www.erome.com/a/album","https://cyberdrop.cr/f/file",
                   "https://www.erome.com/some-user","/goto/link-confirmation?url=bad!"]
        find = extractor.find
        def fixture(url):
            host = find(url)
            if url == post:
                host.items = lambda: iter((Message.Queue,t,{"num":i,"post":{"id":"123"}}) for i,t in enumerate(targets,1))
            elif url == turbo:
                host.request = lambda *a,**kw: SimpleNamespace(text='<p id="fileSizeBytes">22</p>')
                host.request_json = lambda *a,**kw: {"url":"https://example.invalid/clip.mp4","filename":"clip.mp4"}
            elif url in targets[1:4]:
                host._init = lambda:None
                host.items = lambda: iter((Message.Url,"https://example.invalid/file."+ext,
                    {"id":"file","filename":"file","extension":ext,"album_id":"album","num":i})
                    for i,ext in enumerate(("jpg","zip"),1))
            return host
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=fixture):
            cookies = Path(tmp)/"cookies"
            listed = run_post(None,post,{},cookies,None,list_links=True)
            self.assertEqual((listed[0]["target"],listed[0]["forum_link"]),(turbo,wrapper))
            rows = run_post(None,post,{},cookies,None,list_only=True)
            self.assertEqual([(r["position"],r["key"]) for r in rows if r.get("key")],
                             [(1,"turbo_clip"),(2,"gofilefile"),(3,"eromealbum_1"),(4,"cyberdropalbum_file")])
            self.assertEqual([r["position"] for r in rows if r.get("status")=="unsupported"],[2,3,4,5,6])

    def test_archived_permanent_redirect_skips_destination_but_temporary_redirect_follows_it(self):
        from io import BytesIO
        from requests import Response
        from requests.adapters import BaseAdapter
        from gallery_dl import extractor
        host = "https://www.imagepond.net"
        destination = host+"/i/chv_123"
        post = "https://forums.socialmediagirls.com/posts/123/"
        thread = "https://forums.socialmediagirls.com/threads/fixture.1/"
        calls = []
        class FixtureAdapter(BaseAdapter):
            def send(self,request,**kwargs):
                calls.append(request.url)
                response = Response()
                response.url, response.request = request.url,request
                if request.url == destination:
                    response.status_code = 200
                    response._content = (b'<meta property="og:type" content="image">'
                                         b'<meta property="og:image" content="https://media.imagepond.net/media/a.jpg">')
                else:
                    response.status_code = 301 if "permanent." in request.url else 302
                    response.headers["Location"] = "/i/chv_123"
                    response._content = b""
                response.raw = BytesIO(response._content)
                return response
            def close(self): pass
        find = extractor.find
        def fixture(url):
            ext = find(url)
            if url.startswith(host):
                ext.initialize()
                ext.session.mount(host+"/",FixtureAdapter())
            return ext
        key = "imagepondchv_123"
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=fixture):
            q = DownloadQueue(tmp)
            for pos,kind in enumerate(("permanent","temporary"),1):
                alias = host+"/image/"+kind+".old"
                link = dict(direct=False,position=pos,source=alias,target=alias,meta={"post":{"id":"123"},"num":pos})
                before = len(calls)
                result = run_post(q,post,{key:"archive_review"},Path(tmp)/"cookies",None,thread=thread,saved_link=link)
                self.assertEqual([(r["status"],r.get("key")) for r in result],[("archive_review",key)])
                self.assertEqual(calls[before:],[alias] if pos==1 else [alias,destination])
                self.assertEqual(result[0].get("redirect_url"),destination if pos==1 else None)

    def test_archived_album_files_keep_nested_paths_without_opening_file_pages(self):
        from gallery_dl import extractor
        from gallery_dl.extractor.common import Message
        post = "https://forums.socialmediagirls.com/posts/123/"
        root = "https://forums.socialmediagirls.com/threads/fixture.1/"
        domain = "https://www.imagepond.net"
        album, nested = domain+"/a/album",domain+"/a/nested"
        a,b = domain+"/i/first",domain+"/i/second"
        find = extractor.find
        visits = []
        def fixture(url):
            ext = find(url)
            if url in (album,nested):
                def items():
                    visits.append(url)
                    for child in ((a,nested,a) if url==album else (b,)):
                        yield Message.Queue,child,{}
                ext.items = items
            elif url in (a,b):
                ext.items = lambda:self.fail("Opened an already archived album file")
            return ext
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=fixture):
            queue = DownloadQueue(tmp)
            link = dict(position=4,direct=False,target=album,source=album,meta={"post":{"id":"123","date":"2026-01-02"},"num":4})
            archived = {"imagepondfirst":"quarantined","imagepondsecond":"archive_review"}
            for _ in range(2):
                rows=run_post(queue,post,archived,Path(tmp)/"cookies",None,thread=root,saved_link=link)
                self.assertEqual([(r["status"],r["child"]) for r in rows],
                                 [("quarantined",[1,1]),("archive_review",[2,1,1]),("quarantined",[3,1])])
            self.assertEqual(visits,[album,nested]*2)
            with closing(queue.connect()) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM album_archive_matches WHERE thread=?",(root,)).fetchone(),(3,))
                self.assertEqual(db.execute("SELECT child_position,source_url FROM occurrences WHERE post_id='123' "
                    "AND link_position=4 ORDER BY child_position").fetchall(),[("[1, 1]",a),("[2, 1, 1]",b),("[3, 1]",a)])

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

    def test_thread_saves_later_post_during_imagepond_wait_and_keeps_gallery_order(self):
        from gallery_dl import extractor
        from gallery_dl.extractor.common import Message
        from download_thread import ThreadIndex, thread_status
        from imagepond_pacing import ImagePondPacing
        root = "https://forums.socialmediagirls.com/threads/example.123/"
        base = "https://forums.socialmediagirls.com/posts/"
        pond = "https://www.imagepond.net/image/sunset"
        album = "https://pixeldrain.com/l/fixture"
        now = [1000]
        requests = []
        snapshots = []
        def sleep(seconds):
            now[0] += seconds
        class Media(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self):
                requests.append((self.path,now[0]))
                body = tiny_png(len(self.path))
                self.send_response(200)
                self.send_header("Content-Type","image/png")
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        server = ThreadingHTTPServer(("127.0.0.1",0),Media)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        target = f"http://127.0.0.1:{server.server_port}/"
        find = extractor.find
        listed = []
        def fixture(url):
            ext = find(url)
            if url.startswith(base):
                post = url.split("/")[-2]
                def listing():
                    listed.append(post)
                    if post == "11":
                        yield Message.Queue,pond,{"post":{"id":post},"num":3}
                    else:
                        yield Message.Queue,album,{"post":{"id":post},"num":8}
                        yield Message.Url,target+"direct",{"post":{"id":post},"num":12,"id":7,
                            "type":"inline","filename":"direct","extension":"png"}
                ext.items = listing
            elif url == pond:
                def slow():
                    from requests import Response
                    attempts = []
                    adapter = ext.session.get_adapter(pond)
                    original_send = adapter.send
                    def reply(req, **kwargs):
                        if req.url != pond:
                            return original_send(req, **kwargs)
                        response = Response()
                        attempts.append(now[0])
                        response.url = req.url
                        response.status_code = 429 if len(attempts) == 1 else 200
                        response.headers["Retry-After"] = "60"
                        response._content = b""
                        return response
                    with patch.object(adapter, "send", side_effect=reply), patch.object(ext, "wait"):
                        self.assertEqual(ext.request(pond).status_code, 200)
                    self.assertEqual(attempts, [1000, 1060])
                    yield Message.Url,target+"pond",{"id":"sunset","filename":"sunset","extension":"png"}
                ext.items = slow
            elif url == album:
                ext.items = lambda: iter((Message.Url,target+key,{"id":key,"filename":key,"extension":"png"})
                                         for key in ("one","two"))
            return ext
        with tempfile.TemporaryDirectory() as tmp, patch.object(extractor,"find",side_effect=fixture):
            q = DownloadQueue(Path(tmp)/"queue")
            gate = ImagePondPacing(q.directory,clock=lambda:now[0],sleep=sleep)
            cookies = Path(tmp)/"cookies"
            cookies.write_text("# Netscape HTTP Cookie File\n")
            def process(post, link=None):
                result = run_post(q,base+post+"/",{},cookies,None,thread=root,pacing=gate,
                                  list_links=link is None,saved_link=link)
                if link:
                    with closing(q.connect()) as db:
                        snapshots.append(thread_status(db)[0]["images"])
                return result
            index = ThreadIndex(q,root)
            self.assertEqual(index.download("test",lambda u,p:(["11"],2) if p==1 else (["12"],None),
                                           process,lambda:False,transfer=process,pacing=gate),"finished")
            self.assertEqual(listed,["11","12"])
            self.assertEqual(requests,[("/one",1000),("/two",1000),("/direct",1000),("/pond",1060)])
            self.assertTrue(any(s["remaining"]==2 and s["saved"]==2 for s in snapshots),snapshots)
            with closing(q.connect()) as db:
                final=thread_status(db)[0]
                self.assertEqual((final["images"]["found"],final["images"]["saved"],final["images"]["remaining"]),(4,4,0))
                self.assertEqual(db.execute("select post_id,link_position,child_position from occurrences "
                    "order by post_id,link_position,child_position").fetchall(),
                    [("11",3,"[1]"),("12",8,"[1]"),("12",8,"[2]"),("12",12,"[]")])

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
