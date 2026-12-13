import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_organizer import fixture
from test_download_posts import receive
from download_posts import database
from download_queue import DownloadQueue
from organizer import runtime_helpers
from video_review import VideoReview


def clips(folder):
    high=folder/'first.mp4'
    low=folder/'short.mp4'
    other=folder/'different.mp4'
    def make(*args):
        subprocess.run(['ffmpeg','-nostdin','-v','error',*args,'-pix_fmt','yuv420p',
                        '-c:v','libx264','-threads','1','-preset','veryfast',str(output)],check=True,timeout=25)
    output=high
    make('-f','lavfi','-i','testsrc2=size=320x240:duration=10:rate=20')
    output=low
    make('-ss','1','-i',str(high),'-vf','scale=160:120','-crf','28')
    output=other
    make('-f','lavfi','-i','testsrc=size=320x240:duration=10:rate=20')
    return high,low,other


@unittest.skipUnless(shutil.which('ffmpeg'),'needs ffmpeg')
class VideoReviewTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.engine,self.bulk,self.org,_=fixture(folder.name)
        self.path=Path(folder.name)/'images'/'Post 1'
        self.high,self.low,self.other=clips(self.path)
        self.review=VideoReview(self.org,runtime_helpers)
        self.body=dict(job=self.org.bound[0],scope=self.org.scope)

    def scan(self):
        self.review.listing(self.body)
        self.review.start(self.body)
        end=time.monotonic()+40
        while self.review.running and time.monotonic()<end:
            time.sleep(.05)
        self.assertFalse(self.review.running)
        self.assertFalse(self.review.progress.get('error'),self.review.progress)
        return self.review.status(self.body)['pairs']

    def test_alignment_quality_download_exact_quarantine_and_undo(self):
        queue=DownloadQueue(database(self.engine.state_dir,self.bulk.current).parent)
        receive(queue,'video',501,1,'repost.mp4',self.high.read_bytes())
        pairs=self.scan()
        self.assertEqual(len(pairs),3,pairs)
        exact=next(p for p in pairs if p['exact'])
        targets=[self.review.clips[i] for i in exact['ids']]
        download=next(c for c in targets if c['kind']=='Downloads')
        self.assertIn('501',download['posts'][0]['label'])
        for pair in pairs:
            if not pair['exact']:
                self.assertEqual(abs(pair['offset']),1)
                self.assertEqual(self.review.clips[pair['ids'][pair['recommend']]]['quality']['width'],320)
        path=Path(download['path'])
        decision=dict(self.body,pair=exact['key'],reject=download['id'],decision='quarantine')
        with self.assertRaises(ValueError):
            self.review.decide(decision)
        self.assertTrue(path.is_file())
        result=self.review.decide(dict(decision,approved=True))
        self.assertFalse(path.exists())
        self.assertTrue(self.high.is_file())
        self.assertEqual(len(result['pairs']),1)
        with self.engine.db() as db:
            self.assertTrue(Path(db.execute('SELECT dst FROM moves WHERE id=?',(result['undo'],)).fetchone()[0]).is_file())
        self.review=VideoReview(self.org,runtime_helpers)
        self.assertEqual(self.review.listing(self.body)['undo'],result['undo'])
        self.review.decide(dict(self.body,undo=result['undo']))
        self.assertEqual(path.read_bytes(),self.high.read_bytes())

    def test_protected_keeper_changed_files_and_keep_both(self):
        # Simulate a pre-Videos checkpoint restored in this session.
        with self.engine.db() as db:
            db.execute('DROP TABLE video_choices')
            db.execute('DROP TABLE video_analysis')
        protected={'library:clip':dict(path=self.high,name=self.high.name,digest='',assigned=True)}
        with patch('video_matches.library_videos',return_value=protected):
            pair,=self.scan()
            high=next(i for i in pair['ids'] if self.review.clips[i]['path']==str(self.high))
            with self.assertRaisesRegex(ValueError,'protected'):
                self.review.decide(dict(self.body,pair=pair['key'],decision='quarantine',approved=True,reject=high))
            self.review.decide(dict(self.body,pair=pair['key'],decision='both'))
            self.assertFalse(self.scan())
        self.assertTrue(self.high.is_file() and self.low.is_file())
        with self.assertRaises(ValueError):
            self.review.file(dict(self.body,id=high,job='stale'))
        self.high.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.review.file(dict(self.body,id=high))
