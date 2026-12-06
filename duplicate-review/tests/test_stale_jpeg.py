import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from test_organizer import fixture
from engine import load_image, pixel_digest, sha256
import same_photo


class StaleJpegTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / 'photo.jpg'
        self.a = Image.new('RGB', (320, 480), 'red')
        self.b = Image.new('RGB', (320, 480), 'blue')
        stream = io.BytesIO()
        self.a.save(stream, 'MPO', save_all=True, append_images=[self.b])
        self.pair = stream.getvalue()
        self.single = self.pair[:self.pair.index(b'\xff\xd8', 2)]
        self.path.write_bytes(self.single)

    def test_only_the_complete_single_photo_is_accepted(self):
        with Image.open(self.path) as image:
            self.assertEqual(image.n_frames, 2)
        self.assertEqual(load_image(self.path)[1:], (320, 480))
        self.assertTrue(pixel_digest(self.path))
        same_photo.prepare(self.path)
        self.assertEqual(self.path.read_bytes(), self.single)
        for data in (self.pair, self.single[:-2]):
            self.path.write_bytes(data)
            self.assert_skipped()
        self.a.save(self.path, 'GIF', save_all=True, append_images=[self.b])
        self.assert_skipped()

    def assert_skipped(self):
        for read in (load_image, pixel_digest, same_photo.prepare):
            with self.assertRaisesRegex(ValueError, 'multi-page'):
                read(self.path)

    def test_saved_inventory_recovers_verified_members_only(self):
        engine, bulk, org, ids = fixture(self.root)
        bulk.current['config'].update(character_id='alice', library_instance='one')
        bulk.current['library_sets']['cat'] = {'id':'cat', 'name':'Cat'}
        digest = sha256(self.path)
        row = dict(id='photo', path=str(self.path), sha=digest, character_id='alice', set_ids=['cat'])
        def members(*rows, instance='one'):
            org.summary(placement=('alice', instance, {'files':list(rows)}))
            return org.sets()['library:cat']['members']
        self.assertEqual(members(row, instance='other'), [])
        self.assertEqual(members(dict(row, character_id='other')), [])
        self.assertEqual(members(dict(row, sha='a'*64)), [])
        self.assertEqual(members(row), [digest])
        self.assertEqual(members(row), [digest])
        self.assertTrue(org.catalog[digest]['reference'])
        self.assertNotIn(digest, bulk.current['source_catalog'])
        self.assertEqual(members(), [])
        self.path.write_bytes(self.pair)
        self.assertEqual(members(row), [])

    def test_recovered_reference_obeys_prior_discard_and_live_removal(self):
        engine, bulk, org, ids = fixture(self.root)
        bulk.current['config'].update(character_id='alice', library_instance='one')
        digest = sha256(self.path)
        with org.db() as db:
            db.execute("INSERT INTO discarded VALUES (?,?,?)", (digest, 'prior', '{}'))
        org.load_dispositions()
        row = dict(id='photo', path=str(self.path), sha=digest, character_id='alice', set_ids=['existing'])
        summary = org.summary(placement=('alice','one',{'files':[row]}))
        group = next(g for g in summary['sets'] if g.get('library_id')=='existing')
        self.assertEqual((group['count'], group['discarded_count']), (2, 1))
        self.assertNotIn(digest, group['members'])
        self.assertNotIn('discarded_count', org.sets()['library:existing'])
        cleared = org.summary(placement=('alice','one',{'files':[]}))
        self.assertEqual(cleared['discarded_count'], 0)
        self.assertNotIn(digest, org.discarded)
