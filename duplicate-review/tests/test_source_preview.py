from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import download_source_preview as preview
from download_queue import DownloadQueue
from download_thread import ThreadIndex


class SourcePreviewTests(unittest.TestCase):
    def test_reconciliation_skips_superseded_listing_and_scopes_matches_by_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root/'source-preview'
            folder.mkdir()
            url = 'https://forums.socialmediagirls.com/posts/9/'
            evidence = preview.Evidence(root,{},[])
            with closing(sqlite3.connect(folder/'report.sqlite3')) as db, db:
                preview.initialize(db,'current',url)
                preview.record(db,dict(post=url,key='pixhost9',name='IMG_0009.jpg',position=1),evidence)
                db.execute("UPDATE run SET phase='finished'")
            evidence = preview.Evidence(root,{'pixhost9':'archive_review'},[])
            groups = {'8':{'pixhost9'},'9':{'unrelated'}}
            self.assertIsNone(preview.sync_archive_results(root,'old',evidence,groups))
            self.assertEqual(preview.read_report(folder)['counts']['new'],1)
            self.assertEqual(preview.sync_archive_results(root,'current',evidence,groups),[])
            self.assertEqual(preview.read_report(folder)['counts']['review'],1)

    def test_preview_counts_unique_ids_across_feeds_and_preserves_intake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            queue=DownloadQueue(root)
            available=root/'archive.jpg'
            available.write_bytes(b'existing')
            queue.observe('native',post_url='a',post_id='1',post_date=None,position=1,child='[]',source_url='a')
            def transfer(scratch):
                p=scratch/'old.jpg'
                p.write_bytes(b'already transferred')
                return p
            queue.receive('native',transfer,lambda path:'.jpg')
            queue.observe('silent',post_url='b',post_id='2',post_date=None,position=1,child='[]',source_url='b',initial='review_streams')
            with closing(queue.connect()) as db:
                before=db.execute('SELECT MAX(seq) FROM tracking_events').fetchone()
            evidence=preview.Evidence(root,{'old':'located','gone':'located','dup':'quarantined','unknown':'archive_review','silent':'quarantined'},
                [('old',str(available)),('gone',str(root/'missing'))])
            self.assertEqual(evidence.classify('silent'),('review','Check video streams'))
            directory=root/'source-preview'
            directory.mkdir()
            with sqlite3.connect(directory/'report.sqlite3') as db:
                preview.initialize(db,'fixture','https://www.instagram.com/demo/')
                for key in ['one','one','old','gone','dup','unknown','native']:
                    preview.record(db,{'key':key,'post':'https://www.instagram.com/p/a/','position':1},evidence)
                preview.record(db,{'key':'one','post':'https://www.instagram.com/p/b/','position':2},evidence)
                preview.record(db,{'post':'https://www.instagram.com/p/b/','status':'unsupported'},evidence)
                db.execute("UPDATE run SET phase='partial'")
            db.close()
            report=preview.read_report(directory)
            self.assertEqual(report['counts'],{'new':1,'known':3,'review':2,'issues':1})
            self.assertEqual(report['rows'][0]['appearances'],2)
            self.assertEqual(report['posts'],2)
            next((root/'files').iterdir()).unlink()
            self.assertEqual(evidence.classify('native')[0],'review')
            with closing(queue.connect()) as db:
                self.assertEqual(before,db.execute('SELECT MAX(seq) FROM tracking_events').fetchone())
                self.assertEqual(db.execute("SELECT status FROM media WHERE media_key='native'").fetchone()[0],'complete')

    def test_instagram_listing_never_calls_transfer(self):
        url='https://www.instagram.com/example/?hl=en'
        def feed(install,user,kind,cursor,limited):
            yield {'post':'Post123','url':'https://www.instagram.com/p/Post123/','media':'123456',
                   'num':2,'key':'instagram123456','ext':'jpg','date':'2026-11-29'}
        with patch.object(preview.instagram,'discover',side_effect=feed) as discover, patch.object(preview.instagram,'transfer_post') as transfer:
            rows=list(preview.list_source(preview.source_url(url),None,lambda:False))
        self.assertEqual([r['position'] for r in rows],[2,2])
        self.assertEqual([c.args[2] for c in discover.call_args_list],['posts','reels'])
        transfer.assert_not_called()

    def test_download_after_preview_rechecks_changed_posts_and_keeps_other_checkpoints(self):
        thread='https://forums.socialmediagirls.com/threads/example.123/'
        with tempfile.TemporaryDirectory() as tmp:
            q=DownloadQueue(tmp)
            index=ThreadIndex(q,thread)
            run=lambda fetch,process:index.download('example',fetch,process,lambda:False)
            run(lambda u,p:(['11','12'],None),lambda p:[])
            p11='https://forums.socialmediagirls.com/posts/11/'
            p12='https://forums.socialmediagirls.com/posts/12/'
            p13='https://forums.socialmediagirls.com/posts/13/'
            q.observe('old',post_url=p12,post_id='12',post_date=None,position=3,child='[]',source_url=p12)
            evidence=preview.Evidence(q.directory,{},[])
            directory=q.directory/'source-preview'
            directory.mkdir()
            with closing(sqlite3.connect(directory/'report.sqlite3')) as db, db:
                preview.initialize(db,'first',thread)
                for page,post,key,pos in [(1,p11,'new',2),(1,p12,'old',3),(2,p13,'new',4)]:
                    preview.record(db,dict(post=post,page=page,slot=pos,key=key,position=pos),evidence)
                db.execute("UPDATE run SET phase='finished'")
            seen=[];pages=[]
            def fetch(url,page):
                pages.append(page)
                return ['13'],None
            run(fetch,lambda p:seen.append(p) or [])
            self.assertEqual(seen,['11','13'])
            self.assertEqual(pages,[2])
            run(fetch,lambda p:self.fail('Replayed a consumed preview'))
