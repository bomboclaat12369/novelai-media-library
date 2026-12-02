import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from archive_post_images import PostImages
from archive_post_review import ArchivePostReview, apply_decisions
from download_intake import archive_preview
from download_queue import CHECKSUM_EVIDENCE, DownloadQueue, file_stamp
from download_source_preview import Evidence


class PostReviewTests(unittest.TestCase):
    def test_saved_checksum_match_reopens_locally_and_detects_changed_bytes(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/'intake'
            photo=root/'Post 20'/'frame.jpg'
            photo.parent.mkdir()
            photo.write_bytes(b'original bytes')
            digest=hashlib.sha256(photo.read_bytes()).hexdigest()
            key='pixhost12345'
            queue=DownloadQueue(directory)
            with closing(queue.connect()) as db, db:
                db.execute('INSERT INTO archive_confirmations VALUES(?,?,?,?,?,?,?,?,?)',
                           (key,'20',str(photo),digest,photo.stat().st_size,file_stamp(photo),0,'4.1',CHECKSUM_EVIDENCE))
            report={'rows':[dict(key=key,status='ambiguous')],'counts':{'ambiguous':1,'located':0}}
            apply_decisions(directory,[root],report)
            self.assertEqual(report['rows'][0]['copies'][0]['evidence'],CHECKSUM_EVIDENCE)
            self.assertEqual(Evidence(directory,{},[]).classify(key),('known',CHECKSUM_EVIDENCE))
            photo.write_bytes(b'changed')
            self.assertEqual(Evidence(directory,{},[]).classify(key)[0],'review')

    def test_batch_restart_and_changed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'images'
            directory = Path(tmp)/'state'
            archive = Path(tmp)/'archive.sqlite3'
            keys = ['imagepondholiday','imagepondparty','imagepondpicnic']
            with closing(sqlite3.connect(archive)) as db,db:
                db.execute('CREATE TABLE archive(entry TEXT PRIMARY KEY)')
                db.executemany('INSERT INTO archive VALUES(?)',[(k,) for k in keys])
            for title in ('Holiday','Party','Picnic'):
                folder = root if title!='Party' else root/'_Duplicate_Review_Quarantine'/'receipt'
                post = folder/'ImagePond'/'Post 20'
                post.mkdir(parents=True,exist_ok=True)
                (post/(title+'_Ab321cdQ.jpg')).write_bytes(title.encode())
            def scan():
                report = archive_preview([root],[archive])
                apply_decisions(directory,[root],report)
                return report
            view = ArchivePostReview('test',[root],directory,scan())
            view.sources['20']={}
            view.open('20')
            choices = [dict(key=k,index=0) for k in keys[:2]]
            livefile = Path(view.posts['20'][keys[0]]['copies'][0]['path'])
            livefile.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'changed'):
                view.confirm('20',choices[::-1],'collection')
            self.assertFalse((directory/'downloads.sqlite3').exists())
            view = ArchivePostReview('test',[root],directory,scan())
            view.sources['20']={}
            view.open('20')
            view.confirm('20',choices,'collection')
            states = {r['key']:r['status'] for r in scan()['rows']}
            self.assertEqual([states[k] for k in keys],['located','quarantined','ambiguous'])
            q = DownloadQueue(directory)
            for key in keys[:2]:
                q.observe(key,post_url='post',post_id='20',post_date=None,position=2,child='[]',source_url='post')
            self.assertEqual(q.stored(keys[0]),'located')
            self.assertEqual(q.stored(keys[1]),'quarantined')
            self.assertEqual(Evidence(directory,{},[]).classify(keys[0])[0],'known')
            livefile.unlink()
            self.assertEqual(q.stored(keys[0]),'recovery')
            self.assertEqual(Evidence(directory,{},[]).classify(keys[0])[0],'review')
            with closing(q.connect()) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM archive_confirmations').fetchone()[0],2)
                self.assertTrue(db.execute("SELECT 1 FROM tracking_events WHERE kind='download.archive_confirmation'").fetchone())

    def test_references_belong_to_their_source(self):
        p = PostImages()
        thumb = 'https://t83.pixhost.cc/thumbs/15/123_example.jpg'
        p.feed('<img data-src="'+thumb+'"><img src="'+thumb+'"><a href="https://www.imagepond.net/i/test"><img src="https://media.imagepond.net/media/images/real.jpg"></a>')
        self.assertEqual([(k,v['kind'],v['order']) for k,v in p.items.items()],
                         [('pixhost123','thumbnail',1),('imagepondtest','source',2)])
