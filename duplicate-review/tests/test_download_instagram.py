from contextlib import closing
from pathlib import Path
import os
import sys
import time
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import download_instagram as ig
from download_posts import database
from download_queue import DownloadQueue
from test_organizer import fixture
from test_engine import artwork


class InstagramDownloads(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt', 'Windows packaged gallery-dl launcher')
    def test_early_close_releases_listing_child_pipes(self):
        child = "print('WB|user|Post_A|11111|1|2026-12-01|jpg|',flush=True);import time;time.sleep(12)"
        launcher = f"import subprocess,sys;sys.exit(subprocess.call([sys.executable,'-c',{child!r}]))"
        with patch.object(ig,'arguments',return_value=[sys.executable,'-c',launcher]):
            feed = ig.discover(Path('.'),'user','posts',None,False)
            self.assertEqual(next(feed)['post'],'Post_A')
            started = time.monotonic()
            feed.close()
            self.assertLess(time.monotonic()-started,8)

    def test_profile_owner_and_metadata(self):
        self.assertEqual(ig.account('https://www.instagram.com/Test_User/?hl=en'),'test_user')
        for url in ('https://instagram.com.evil.invalid/person/','https://instagram.com/p/abc/','https://instagram.com/accounts/'):
            self.assertIsNone(ig.account(url))
        for line in ('WB|wrong|abcdef|12345|1|2026-12-01|jpg|',
                     'WB|user|abcdef|12345|0|2026-12-01|jpg|',
                     'WB|user|abcdef|12345|2|2026-12-01|../jpg|'):
            with self.assertRaises(ValueError):
                ig.row_from(line,'user','posts')

    def test_checkpoint_replay_posts_reels_and_archive_review(self):
        with tempfile.TemporaryDirectory() as root:
            engine,bulk,org,_ = fixture(root)
            q = DownloadQueue(database(engine.state_dir,bulk.current).parent)
            discovered=[]
            transferred=[]
            token='a'*32
            indexes={'posts':[('Post_A',11111,1,''),('Post_A',11112,2,''),('Post_B',11113,1,'next_2')],
                     'reels':[('Post_B',11113,1,''),('Reel_C',11114,1,'')]}
            pause=True
            def listing(install,user,feed,cursor,limited):
                discovered.append((feed,cursor))
                for p,m,n,pos in indexes[feed]:
                    if cursor and pos!=cursor:
                        continue
                    ext='mp4' if p=='Reel_C' else 'png'
                    yield ig.row_from(f'WB|{user}|{p}|{m}|{n}|2026-12-01|{ext}|{pos}',user,feed)
                    if pause and p=='Post_B':
                        (q.directory/('pause-'+token)).touch()
            def transfer(install,stage,rows):
                transferred.append([r['media'] for r in rows])
                for r in rows:
                    name=f"{r['media']}_{r['num']}.{r['ext']}"
                    if r['ext']=='mp4':
                        (stage/name).write_bytes(b'disposable video fixture')
                    else:
                        artwork(int(r['media'])).save(stage/name)
                return True
            archive={'instagram11112':'recovery'}
            with patch.object(ig,'validate_media',lambda path:path.suffix):
                self.assertEqual(ig.run(q,None,'test_user',archive,token,listing,transfer),'paused')
                self.assertEqual(q.stored('instagram11112'),'recovery')
                pause=False
                self.assertEqual(ig.run(q,None,'test_user',archive,'b'*32,listing,transfer),'finished')
                self.assertEqual(transferred,[['11111'],['11113'],['11114']])
                self.assertEqual(discovered.count(('posts',None)),1)
                self.assertIn(('posts','next_2'),discovered)
                self.assertEqual(ig.run(q,None,'test_user',archive,'c'*32,listing,transfer),'finished')
                self.assertEqual(len(transferred),3)
            org.bind(check_downloads=True)
            self.assertEqual(len(org.post_ids('instagram:test_user:Post_A')),1)
            with closing(q.connect()) as db:
                status,=ig.statuses(db)
                self.assertEqual((status['posts'],status['failed'],status['checked']),(4,0,4))
                self.assertEqual(db.execute("SELECT count(*) FROM occurrences WHERE media_key='instagram11113'").fetchone()[0],1)
            video=next(v for v in org.video_queue()['videos'] if v['name']=='11114_1.mp4')
            self.assertIn('test_user / Reel_C',video['source'])
