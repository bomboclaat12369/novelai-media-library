from contextlib import closing
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from download_queue import DownloadQueue
from download_thread import ThreadIndex, page_posts, thread_status

URL = "https://forums.socialmediagirls.com/threads/example.123/"


class ThreadCheckpointTests(unittest.TestCase):
    def test_auto_tail_and_manual_full_scan(self):
        pages,posts=[],[]
        def fetch(url,page):
            pages.append(page)
            return [str(100+page)],page+1 if page<5 else None
        with tempfile.TemporaryDirectory() as root:
            q=DownloadQueue(root)
            q.auto_source=URL
            def run():
                ThreadIndex(q,URL).download('test',fetch,lambda post:posts.append(post) or [],lambda:False)
            run()
            pages.clear()
            posts.clear()
            run()
            self.assertEqual(pages,[4,5])
            self.assertFalse(posts)
            q.full_scan=True
            pages.clear()
            run()
            self.assertEqual(pages,[1,2,3,4,5])
            self.assertEqual(len(posts),5)

    def test_pause_resume_and_retry_only_unsuccessful_posts(self):
        fetched, processed = [], []
        def read(root, page):
            fetched.append(page)
            return (["11","12","13"],2) if page == 1 else (["13","14"],None)
        def process(post):
            processed.append(post)
            if post == "12" and processed.count(post) == 1:
                return [{"status":"paused"}]
            if post == "13" and processed.count(post) == 1:
                return [{"status":"failed"}]
            return [{"status":"complete"}]
        with tempfile.TemporaryDirectory() as root:
            def run():
                return ThreadIndex(DownloadQueue(root), URL).download("fixture",read,process,lambda:False)
            self.assertEqual(run(), "paused")
            self.assertEqual(processed, ["11","12"])
            self.assertEqual(run(), "finished")
            self.assertEqual(fetched,[1,2])
            self.assertEqual(processed, ["11","12","12","13","14"])
            self.assertEqual(run(), "finished")
            self.assertEqual(processed[-2:], ["14","13"])
            self.assertEqual(fetched,[1,2])

    def test_live_link_and_media_count_while_post_remains_queued(self):
        with tempfile.TemporaryDirectory() as root:
            q = DownloadQueue(root)
            index = ThreadIndex(q,URL)
            def snapshot():
                with closing(q.connect()) as db:
                    return thread_status(db)[0]
            def process(post):
                self.assertEqual(snapshot()["current_post"], {"id":post,"position":None,"links_left":None,"records":0})
                index.checking_link("test",post,7,2)
                index.checking_link("old-token",post,42)
                q.observe("fixture", post_url=f"https://forums.socialmediagirls.com/posts/{post}/",
                          post_id=post, post_date=None, position=7, child="[]", source_url=URL)
                info = snapshot()
                self.assertEqual(info["checked"],0 if post=="11" else 1)
                self.assertEqual(info["current_post"], {"id":post,"position":7,"links_left":2,"records":1})
                return [{"status":"complete"}]
            index.download("test",lambda u,p:(["11","12"],None),process,lambda:False)
            self.assertNotIn("current_post",snapshot())

    def test_paused_link_resumes_without_reopening_post_or_repeating_saved_images(self):
        from imagepond_pacing import ImagePondPacing
        from thread_images import POST_BASE
        with tempfile.TemporaryDirectory() as root:
            q = DownloadQueue(Path(root)/"intake")
            gate = ImagePondPacing(q.directory)
            discovered, transferred = [], []
            interrupted = False
            def discover(post):
                discovered.append(post)
                files = ["shared.png","slow.png","clip.mp4"] if post=="11" else ["shared.png"]
                return [dict(status="listed",target="https://example.invalid/"+name,
                             source="https://example.invalid/"+name,position=i,
                             image_key=name if name.endswith(".png") else None)
                        for i,name in enumerate(files,1)]
            def transfer(post, task):
                nonlocal interrupted
                key = task["target"].split("/")[-1]
                transferred.append((post,key))
                if key == "slow.png" and not interrupted:
                    interrupted = True
                    return [{"status":"paused"}]
                q.observe(key,post_url=POST_BASE+post+"/",post_id=post,post_date=None,
                          position=task["position"],child="[]",source_url=task["source"],
                          original_name=key,initial="located")
                return [{"status":"located"}]
            def run(token):
                return ThreadIndex(q,URL).download(token,lambda u,p:(["11","12"],None),discover,
                                                   lambda:False,transfer=transfer,pacing=gate)
            self.assertEqual(run("one"),"paused")
            with closing(q.connect()) as db:
                self.assertEqual(thread_status(db)[0]["images"]["remaining"],1)
            self.assertEqual(run("two"),"finished")
            self.assertEqual(discovered,["11","12"])
            self.assertEqual(transferred.count(("11","shared.png")),1)
            self.assertEqual(transferred.count(("11","slow.png")),2)
            with closing(q.connect()) as db:
                self.assertEqual(thread_status(db)[0]["images"],
                    dict(found=2,remaining=0,saved=2,skipped=0,attention=0,pending_sources=0))
                self.assertEqual(db.execute("SELECT count(*) FROM occurrences WHERE media_key='shared.png'").fetchone(),(2,))

    def test_resume_revisits_only_formerly_unsupported_original_cdn_photo(self):
        from download_post import imagepond_original_key, local_file_link
        from imagepond_pacing import ImagePondPacing
        source = "https://media.imagepond.net/media/images/recovered.jpg"
        thumbnail = source.replace("/images/","/thumbnails/")
        with tempfile.TemporaryDirectory() as root:
            queue = DownloadQueue(root)
            index = ThreadIndex(queue, URL)
            gate = ImagePondPacing(queue.directory)
            def discover(post):
                return [dict(status="listed",target=url,source=url,direct=False,position=pos,image_key=None,
                             meta={"post":{"id":post,"date":"2026-01-02"}})
                        for pos,url in enumerate((source,thumbnail),1)]
            def run(resolver, transfer):
                return index.download("test",lambda url,page:(["11"],None),discover,lambda:False,
                                      transfer=transfer,pacing=gate,resolve_local=resolver)
            self.assertEqual(run(None,lambda post,link:[{"status":"unsupported"}]),"finished")
            key = imagepond_original_key(source)
            resolve = lambda db,post,link:local_file_link(queue,db,post,link,{key:"archive_review"},URL)
            def unexpected(post,link):
                self.fail("Already archived file or thumbnail was transferred")
            self.assertEqual(run(resolve,unexpected),"finished")
            with closing(queue.connect()) as db:
                self.assertEqual(db.execute("SELECT position,state FROM thread_links ORDER BY position").fetchall(),
                                 [(1,"matched_local"),(2,"unsupported")])
                self.assertEqual(db.execute("SELECT post_id,link_position,media_key FROM occurrences").fetchall(),
                                 [("11",1,key)])

    def test_previous_unsupported_forum_wrapper_reopens_without_replaying_its_neighbors(self):
        from base64 import urlsafe_b64encode
        from imagepond_pacing import ImagePondPacing
        target = "https://turbo.cr/v/oldclip"
        wrapped = "/goto/link-confirmation?url=" + urlsafe_b64encode(target.encode()).decode()
        with tempfile.TemporaryDirectory() as root:
            queue = DownloadQueue(root)
            index = ThreadIndex(queue,URL)
            gate = ImagePondPacing(queue.directory)
            calls = []
            def discover(post):
                return [dict(status="listed",target=u,source=u.split("?")[0],direct=False,position=i,
                             image_key=None,meta={"post":{"id":post}}) for i,u in enumerate((wrapped,"https://unused.invalid/"),1)]
            def transfer(post,link):
                calls.append((post,link["position"],link["target"]))
                return [{"status":"complete" if link["target"]==target else "unsupported"}]
            for epoch in range(3):
                self.assertEqual(index.download(str(epoch),lambda u,p:(["11"],None),discover,lambda:False,
                                               transfer=transfer,pacing=gate),"finished")
            self.assertEqual(calls,[("11",1,wrapped),("11",2,"https://unused.invalid/"),("11",1,target)])
            with closing(queue.connect()) as db:
                self.assertEqual(db.execute("SELECT json_extract(message,'$.forum_link') FROM thread_links "
                    "WHERE position=1").fetchone(),(wrapped,))

    def test_inline_forum_files_resolve_during_cooldown_with_original_positions(self):
        from download_post import local_file_link
        from imagepond_pacing import ImagePondPacing
        from thread_images import POST_BASE
        with tempfile.TemporaryDirectory() as root:
            q = DownloadQueue(Path(root)/"intake")
            gate = ImagePondPacing(q.directory)
            gate.limited("120")
            post = "11"
            post_url = POST_BASE+post+"/"
            keys = ["socialmediagirlsforum11/a","socialmediagirlsforum11/b"]
            q.observe(keys[0],post_url=post_url,post_id=post,post_date="2026-01-02",
                      position=1,child="[]",source_url=post_url,initial="located")
            def discover(_):
                return [dict(status="listed",direct=True,position=i,
                             target=f"https://media.imagepond.net/media/file.{ext}?token=ephemeral",
                             source=f"https://media.imagepond.net/media/file.{ext}",
                             **({"image_key":key} if i==1 else {"media_key":key,"image_key":None}),
                             meta={"post":{"id":post,"date":"2026-01-02"},"filename":"file","extension":ext})
                        for i,(key,ext) in enumerate(zip(keys,("jpg","mp4")),1)]
            def resolve(db,owner,link):
                return local_file_link(q,db,owner,link,dict(zip(keys,("located","recovery"))),URL)
            index = ThreadIndex(q,URL)
            phase = index.download("run",lambda u,p:([post],None),discover,lambda:False,
                                   transfer=lambda *a:self.fail("Contacted the host"),pacing=gate,resolve_local=resolve)
            self.assertEqual(phase,"finished")
            with closing(q.connect()) as db:
                rows = db.execute("SELECT link_position,child_position,source_url,post_date FROM occurrences ORDER BY link_position").fetchall()
                self.assertEqual(rows,[(1,"[]","https://media.imagepond.net/media/file.jpg","2026-01-02"),
                                       (2,"[]","https://media.imagepond.net/media/file.mp4","2026-01-02")])
                self.assertEqual(thread_status(db)[0]["local_matches"],2)

    def test_archive_choice_survives_restart_and_is_scoped_to_source_and_collection(self):
        from download_pilot import DownloadPilot
        with tempfile.TemporaryDirectory() as root:
            pilot = DownloadPilot(root)
            for collection in ("first","second"):
                queue = DownloadQueue(pilot.directory(collection))
                for source in (URL,URL.replace("123","456")):
                    index=ThreadIndex(queue,source)
                    index.download("fixture",lambda u,p:(["11"],None),lambda p:[{"status":"paused"}],lambda:False)
            with closing(DownloadQueue(pilot.directory("first")).connect()) as db, db:
                pilot.save_resume_archives(db, URL, ["combined.sqlite3"])
                pilot.save_resume_archives(db, URL.replace("123","456"), [])
            reopened=DownloadPilot(root)
            self.assertEqual({r["url"]:r["resume_archives"] for r in reopened.status("first")["threads"]},
                             {URL:["combined.sqlite3"], URL.replace("123","456"):[]})
            self.assertTrue(all("resume_archives" not in r for r in reopened.status("second")["threads"]))

    def test_archived_links_skip_host_preserve_order_and_retry_only_failed_album(self):
        from download_post import local_file_link
        from imagepond_pacing import ImagePondPacing
        from thread_images import POST_BASE
        with tempfile.TemporaryDirectory() as root:
            q = DownloadQueue(Path(root)/"intake")
            gate = ImagePondPacing(q.directory)
            gate.limited('120')
            old = "https://www.imagepond.net/image/old.name"
            q.observe("imagepondcanonical",post_url=POST_BASE+"8/",post_id="8",post_date=None,position=2,
                      child="[1]",source_url=old,original_name="old.jpg",initial="archive_review")
            archives = {"imagepondexact":"recovery","imagepondcanonical":"archive_review","pixhost123":"quarantined"}
            sources = [("https://www.imagepond.net/i/exact","imagepondexact"),(old,None),
                       ("https://pixhost.to/show/22/123_photo.jpg","pixhost123"),
                       ("https://www.imagepond.net/a/exact",None)]
            def discover(post):
                return [dict(status="listed",position=i,target=s,source=s,direct=False,image_key=k,
                             meta={"post":{"id":post,"date":"2026-01-02"}}) for i,(s,k) in enumerate(sources,1)]
            def resolve(db,post,link):
                return local_file_link(q,db,post,link,archives,URL)
            calls=[]
            def transfer(post,link):
                calls.append(link["target"])
                with closing(q.connect()) as db:
                    stats=thread_status(db)[0]
                    self.assertEqual(stats["local_matches"],3)
                    self.assertEqual(stats["images"]["attention"],2)
                    self.assertEqual(stats["images"]["skipped"],1)
                    self.assertEqual(stats["images"]["saved"],0)
                return [{"status":"failed" if len(calls)==1 else "complete"}]
            index=ThreadIndex(q,URL)
            def run():
                return index.download("run",lambda u,p:(["11"],None),discover,lambda:False,
                                      transfer=transfer,pacing=gate,resolve_local=resolve)
            self.assertEqual(run(),"finished")
            self.assertEqual(run(),"finished")
            self.assertEqual(calls,[sources[-1][0]]*2)
            with closing(q.connect()) as db:
                records=db.execute("""SELECT link_position,media_key,child_position,post_date
                    FROM occurrences WHERE post_id='11' ORDER BY link_position""").fetchall()
                self.assertEqual(records,[(1,"imagepondexact","[1]","2026-01-02"),
                    (2,"imagepondcanonical","[1]","2026-01-02"),(3,"pixhost123","[1]","2026-01-02")])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM attempts WHERE outcomes LIKE '%local_match%'").fetchone(),(3,))

    def test_conflicting_alias_does_not_skip_source(self):
        from download_post import local_file_link
        with tempfile.TemporaryDirectory() as root:
            q=DownloadQueue(root)
            source="https://www.imagepond.net/i/first"
            q.observe("imagepondsecond",post_url="p",post_id="1",post_date=None,position=1,child="[1]",
                      source_url=source,initial="archive_review")
            with closing(q.connect()) as db:
                self.assertIsNone(local_file_link(q,db,"2",{"direct":False,"target":source},
                                                  {"imagepondfirst":"located","imagepondsecond":"located"},URL))

    def test_interrupted_storage_does_not_mark_post_checked(self):
        with tempfile.TemporaryDirectory() as root:
            queue = DownloadQueue(root)
            index = ThreadIndex(queue, URL)
            def fail(post):
                raise OSError("Disk full")
            with self.assertRaises(OSError):
                index.download("test",lambda u,p:(["123"],None),fail,lambda:False)
            with closing(queue.connect()) as db:
                self.assertEqual(db.execute("SELECT phase FROM thread_runs").fetchone()[0],"interrupted")
                self.assertEqual(db.execute("SELECT count(*) FROM thread_results").fetchone()[0],0)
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
