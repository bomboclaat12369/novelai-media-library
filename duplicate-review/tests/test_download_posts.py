import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bulk.sources import original_sequence
from download_posts import compare_downloads, database
from download_queue import DownloadQueue
from engine import sha256
from organizer import Organizer
from test_engine import artwork
from test_organizer import fixture


def receive(queue,key,post,pos,name,data):
    url = f'https://forums.socialmediagirls.com/posts/{post}/'
    queue.observe(key,post_url=url,post_id=str(post),post_date='2026-12-01',position=pos,
                  child='[2]',source_url=url,original_name=name)
    def transfer(scratch):
        path = scratch / name
        path.write_bytes(data)
        return path
    queue.receive(key,transfer,lambda path:path.suffix)


class DownloadPostsTests(unittest.TestCase):
    def test_collection_posts_exact_reuse_and_review_batch(self):
        with tempfile.TemporaryDirectory() as root:
            engine,bulk,org,ids = fixture(root)
            db = database(engine.state_dir,bulk.current)
            queue = DownloadQueue(db.parent)
            original = Path(org.catalog[ids[3]]['path'])
            queue.index_keepers([(ids[3],str(original))])
            receive(queue,'shared',101,6,'shared.jpg',original.read_bytes())
            receive(queue,'shared',202,2,'another.jpg',original.read_bytes())
            self.assertFalse((db.parent/'files').exists())
            self.assertEqual(queue.stored('shared'),'complete')
            incoming = io.BytesIO()
            artwork().save(incoming,'JPEG',quality=90)
            receive(queue,'full',101,4,'z.jpg',incoming.getvalue())
            incoming = io.BytesIO()
            artwork().resize((320,420)).save(incoming,'JPEG',quality=88)
            receive(queue,'resize',202,9,'a.jpg',incoming.getvalue())
            incoming = io.BytesIO()
            artwork(91).save(incoming,'PNG')
            receive(queue,'different',101,3,'unique.png',incoming.getvalue())
            self.assertEqual(len(list((db.parent/'files').iterdir())),3)
            org = Organizer(engine,bulk)
            org.bind()
            sid = 'forum:smg:101'
            ordered = original_sequence(org.catalog,sid,org.post_ids(sid))
            self.assertEqual([org.original_name(i,sid) for i in ordered],['unique.png','z.jpg','shared.jpg'])
            self.assertEqual(org.original_path(ids[3]),original)
            self.assertIn(ids[3],org.posts['forum:smg:202']['ids'])
            self.assertFalse(any(o.get('media_key') for o in bulk.current['source_catalog'][ids[3]]['origins']))
            body = {'job':bulk.current['id'],'scope':org.scope}
            self.assertEqual(compare_downloads(org,body)['photos'],3)
            engine.thread.join(60)
            self.assertEqual(engine.status['phase'],'Scan complete')
            pairs = engine.view()['pairs']
            names = {org.catalog[i].get('download_name'):i for i in org.catalog}
            paired = [{p['left']['sha'],p['right']['sha']} for p in pairs]
            self.assertIn({names['z.jpg'],names['a.jpg']},paired)
            self.assertTrue(all(names['unique.png'] not in pair for pair in paired))
            self.assertTrue(all(not (p['left']['reference'] and p['right']['reference']) for p in pairs))
            self.assertEqual(sha256(original),ids[3])
