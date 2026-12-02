import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from imagepond_pacing import ImagePondPacing, WaitStopped


class PacingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = 250_000

    def gate(self, collection):
        return ImagePondPacing(self.root / collection, clock=lambda: self.now, sleep=self.sleep)

    def sleep(self, seconds):
        self.now += seconds

    def test_extractor_and_cdn_checks_share_retry_after_across_collections(self):
        def session(gate, code, header):
            def send(request, **kwargs):
                return SimpleNamespace(status_code=code,url=request.url,headers={'Retry-After':header})
            result = SimpleNamespace(send=send)
            gate.bind(result)
            return result
        first = self.gate('first')
        second = self.gate('second')
        limited = session(first, 429, '90')
        limited.send(SimpleNamespace(url='https://www.imagepond.net/i/a'))
        ok = session(second, 200, '')
        for host in ('pixhost.to','imagepond.net.example.org'):
            ok.send(SimpleNamespace(url='https://'+host+'/image'))
        self.assertEqual(first.remaining(),90)
        ok.send(SimpleNamespace(url='https://media.imagepond.net/media/images/a.jpg'))
        self.assertEqual(self.now,250090)
        self.assertEqual(first.remaining(),60)
        first.limited(formatdate(self.now+120,usegmt=True))
        second.limited('3')
        self.assertEqual(second.remaining(),120)
        first.wait()
        self.assertEqual(self.now,250210)
        self.assertEqual(second.remaining(),60)

    def test_concurrent_workers_take_only_one_slot_and_pause_without_consuming_it(self):
        first = self.gate('one')
        first.limited('invalid')
        with self.assertRaises(WaitStopped):
            first.wait(lambda:self.now >= 250002)
        self.assertEqual(first.remaining(),58)
        self.now += 58
        with ThreadPoolExecutor(max_workers=4) as pool:
            waits=list(pool.map(lambda n:self.gate(str(n)).claim(),range(4)))
        self.assertEqual(sorted(waits),[0,60,60,60])

    def test_busy_archive_thumbnail_returns_immediately_without_network(self):
        from archive_post_review import thumbnail, PreviewCooldown
        from download_pilot import DownloadPilot
        pilot = DownloadPilot(self.root)
        directory = pilot.directory('first')
        directory.mkdir(parents=True)
        ImagePondPacing(directory).limited('120')
        url = 'https://media.imagepond.net/media/images/a.jpg'
        view = SimpleNamespace(directory=directory,sources={'1':{'key':{'url':url}}})
        with patch('archive_post_review.build_opener') as opener, self.assertRaises(PreviewCooldown):
            thumbnail(view,'1','key',0,'source')
        opener.assert_not_called()
        self.assertGreaterEqual(pilot.status('second')['imagepond_wait'],119)
