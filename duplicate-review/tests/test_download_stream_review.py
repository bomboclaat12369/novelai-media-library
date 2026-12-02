from contextlib import closing
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import download_stream_review as review
from download_post import validate_media, staged_media
from download_queue import DownloadQueue


def make_stream(path, audio=False):
    source = ['sine=frequency=500:duration=0.4','-c:a','aac'] if audio else ['color=c=black:s=64x64:d=0.4','-c:v','libx264']
    subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',*source,str(path)],check=True,timeout=30)
    return path


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg is required for stream tests')
class VideoReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.q=DownloadQueue(self.temp.name)

    def observe(self,key):
        self.q.observe(key,post_url='post',post_id='1',post_date=None,position=1,child='[]',source_url='post',
                       original_name=key+'.mp4')

    def test_silent_batch_retry_and_changed_file(self):
        for key in ('first','second'):
            self.observe(key)
            self.assertEqual('review_streams',self.q.receive(key,lambda s:make_stream(s/'clip.mp4'),validate_media))
        self.q=DownloadQueue(self.temp.name)
        first,second=review.listing(self.q)['items']
        self.assertTrue(first['eligible'] and second['playable'])
        self.assertEqual(self.q.receive('first',lambda s:self.fail('redownload'),validate_media),'review_streams')
        with self.assertRaises(ValueError):
            review.accept(self.q,[first,dict(second,digest='0'*64)])
        self.assertEqual(self.q.stored('first'),'review_streams')
        review.accept(self.q,[first])
        review.accept(self.q,[first])
        self.assertEqual([r['key'] for r in review.listing(self.q)['items']],['second'])
        with closing(self.q.connect()) as db:
            path=review.held_path(self.q.directory,db,'second',second['digest'])
            path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            review.accept(self.q,[second])
        self.assertFalse(review.listing(self.q)['items'][0]['eligible'])

    def test_split_dash_and_multiple_audio_candidates(self):
        def parts(s, ambiguous=False):
            video=make_stream(s/'clip.fdash-123v.mp4')
            audio=make_stream(s/'clip.fdash-456a.m4a',audio=True)
            if ambiguous:
                shutil.copyfile(audio,s/'clip.fdash-987a.m4a')
            self.assertEqual(staged_media(s/'clip.mp4'),video)
            return video
        self.observe('ok')
        self.assertEqual(self.q.receive('ok',parts,validate_media),'complete')
        merged,=list((self.q.directory/'files').glob('*.mp4'))
        self.assertEqual(validate_media(merged),'.mp4')
        self.observe('ambiguous')
        self.assertEqual(self.q.receive('ambiguous',lambda s:parts(s,True),validate_media),'review_streams')
        item,=review.listing(self.q)['items']
        self.assertTrue(item['playable'])
        self.assertFalse(item['eligible'])
        with self.assertRaises(ValueError):
            review.accept(self.q,[item])

    def test_old_hold_preserves_original_and_matches_only_its_key(self):
        self.observe('old')
        with closing(self.q.connect()) as db,db:
            db.execute("UPDATE media SET status='review_streams',error='ReviewStreams' WHERE media_key='old'")
        tag=hashlib.sha256(b'old').hexdigest()[:16]
        scratch=self.q.directory/('incoming-'+tag+'-old')
        scratch.mkdir()
        original=make_stream(scratch/'media.mp4')
        item,=review.listing(self.q)['items']
        self.assertTrue(item['eligible'])
        review.accept(self.q,[item])
        self.assertTrue(original.is_file())
