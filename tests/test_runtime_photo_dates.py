"""Date provenance and eligibility, using disposable images and duplicate decisions."""
import io
import unittest
from PIL import Image
import test_runtime_stability as fixtures

runtime = fixtures.RUNTIME


class PhotoDateTests(unittest.TestCase):
    setUp = fixtures.RuntimeStabilityTests.setUp
    tearDown = fixtures.RuntimeStabilityTests.tearDown

    def test_original_date_review_and_no_inheritance_from_set(self):
        self.store._queue_image_thumbnail = lambda *args: None
        owner = self.character['id']
        ids = []
        for n in range(3):
            buf = io.BytesIO()
            tags = Image.Exif()
            tags[36867 if n == 0 else 306] = '2022:11:04 13:11:15'
            Image.new('RGB', (30+n, 50)).save(buf, 'JPEG', exif=tags)
            item, _ = self.store.import_bytes(buf.getvalue(), f'image{n}.jpg', owner, [], {}, 'image/jpeg')
            ids.append(item['id'])
        self.store.create_set(owner, 'Test', ids, preserve_placement=True)
        self.store.media_item(ids[2])['source'] = dict(kind='twitter', post_id='7', post_date='2024-09-20')
        revision = self.store.revision
        photos = self.store.photo_dates(owner)['photos']
        self.assertEqual(photos[ids[0]]['day'], '2022-11-04')
        self.assertTrue(photos[ids[0]]['estimate'])
        self.assertNotIn(ids[1], photos)
        self.assertEqual(photos[ids[2]]['source'], 'X')
        self.assertEqual(self.store.revision, revision)
        with self.assertRaises(ValueError):
            self.store.photo_dates('missing')

    def test_confirmed_copy_has_oldest_post_until_separated(self):
        a,b,c = [k*64 for k in 'abc']
        graph = runtime['Copies']()
        graph.record(dict(sha=a, source=dict(kind='forum', post_id='52', label='2022-11-04 - Post 52')))
        graph.record(dict(sha=b, source=dict(kind='instagram', post_id='post', post_date='2024-06-10')))
        graph.record(dict(sha=c, original_name='IMG_20211104.png'))
        graph.link(a,b,'keeper')
        rule = {'from':'2023-01-01'}
        results = graph.decisions([a,b,c], rule)
        self.assertEqual(results[b]['status'], 'date-old')
        self.assertTrue(results[b]['display']['copy'])
        self.assertEqual(results[c]['status'], 'estimated-old')
        graph.link(a,b,'different')
        self.assertEqual(graph.decisions([b],rule)[b]['status'], 'eligible')

    def test_id_is_an_estimate_and_a_recorded_date_wins(self):
        graph = runtime['Copies']()
        h = 'b'*64
        origin = dict(kind='instagram', post_id='C0000000000')
        graph.record(dict(sha=h, source=origin))
        self.assertTrue(graph.decisions([h],{})[h]['display']['estimate'])
        graph.record(dict(sha=h, source=dict(origin,post_date='2025-04-11')))
        self.assertEqual(graph.decisions([h],{})[h]['display']['day'], '2025-04-11')
        self.assertTrue(runtime['photo_origin'](dict(kind='x',post_id='1500000000000000000'))[2])
        for label in ('2024-02-31 - Post 42','2024-02-01 - Post 45','2100-10-04 - Post 42'):
            self.assertIsNone(runtime['photo_origin'](dict(kind='forum',post_id='42',label=label)))
        for name,source in (('C0000000000_1.jpg','Possible Instagram ID'),
                            ('1500000000000000000_2_abcdefghijklmn0.png','Possible X ID')):
            inferred = runtime['photo_filename'](name,{})
            self.assertEqual(inferred[1:], (source,True))
            graph.record(dict(sha=h, original_name=name))
            self.assertEqual(graph.decisions([h],{})[h]['display']['day'], '2025-04-11')
        for name in ('C0000000000.jpg','1500000000000000000.jpg','img0001.jpg','20231001-20241001.png','20220230.jpg'):
            self.assertIsNone(runtime['photo_filename'](name,{}))

    def test_category_does_not_exclude_photos(self):
        graph = runtime['Copies']()
        h = 'd'*64
        item = dict(id='item',sha256=h,character_id='owner',categories=['category'])
        data = dict(media=[item],characters=[dict(id='owner',categories=[dict(id='category',name='Old')])])
        graph.library('owner',data)
        self.assertEqual(graph.decisions([h],{})[h]['status'],'eligible')
        item['reference_old'] = True
        graph.library('owner',data)
        self.assertEqual(graph.decisions([h],{})[h]['status'],'manual-old')
