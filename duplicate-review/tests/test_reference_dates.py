"""Chronology includes non-visible Workbench photos without changing their disposition."""
import tempfile
import unittest
from pathlib import Path
from test_organizer import fixture
from reference_dates import inventory


def dates_fixture(org, bulk, ids):
    cat = bulk.current['source_catalog']
    for i, ident in enumerate(ids):
        origin = dict(kind='forum', key=f'forum:test:{i}', post_id=str(i),
                      label=f'202{2+i//6}-11-04 - Post {i}', path=cat[ident]['path'])
        cat[ident]['origins'] = [origin] if i != 17 else []
        cat[ident]['sources'] = {origin['key']:origin} if i != 17 else {}
    cat[ids[16]]['download_name'] = 'IMG_20230207.jpg'
    cat[ids[16]]['origins'] = []
    cat[ids[16]]['sources'] = {}
    bulk.persist()
    org.bound = None
    org.bind()
    org.mutate('discard', dict(job=bulk.current['id'], revision=org.revision, ids=[ids[2],ids[7]]))


class ReferenceDatesTests(unittest.TestCase):
    def test_includes_discarded_unknown_estimates_and_missing_images_only(self):
        with tempfile.TemporaryDirectory() as temp:
            _, bulk, org, ids = fixture(temp)
            dates_fixture(org, bulk, ids)
            org.catalog[ids[11]]['media_type'] = 'video'
            org.catalog[ids[12]]['path'] = str(Path(temp)/'unavailable.jpg')
            before = set(org.discarded), org.revision, org.state()
            args = dict(job=bulk.current['id'],scope=org.scope)
            result = inventory(org,args)
            rows = {r['id']:r for r in result['rows']}
            self.assertEqual(len(rows), len(org.catalog)-1)
            self.assertNotIn(ids[11],rows)
            self.assertTrue(rows[ids[12]]['missing'])
            self.assertTrue(rows[ids[2]]['discarded'])
            self.assertTrue(rows[ids[7]]['discarded'])
            self.assertEqual(rows[ids[2]]['date']['day'],'2022-11-04')
            self.assertFalse(rows[ids[3]]['discarded'])
            self.assertIsNone(rows[ids[17]]['date'])
            self.assertTrue(rows[ids[16]]['date']['estimate'])
            self.assertEqual(before,(org.discarded,org.revision,org.state()))
            self.assertNotIn('path',rows[ids[2]])
            self.assertTrue(org.preview(ids[2],360,args['job'],args['scope']))
            with self.assertRaises(ValueError):
                inventory(org,dict(args,scope='other'))

    def test_saved_origin_propagates_without_copying_a_set_date(self):
        with tempfile.TemporaryDirectory() as temp:
            _, bulk, org, ids = fixture(temp)
            dates_fixture(org, bulk, ids)
            args = dict(job=bulk.current['id'],scope=org.scope)
            with bulk.db() as db:
                db.execute('INSERT INTO confirmed_origins(target,keeper) VALUES (?,?)',
                           (org.catalog[ids[2]]['sha'],org.catalog[ids[17]]['sha']))
            rows = {r['id']:r for r in inventory(org,args)['rows']}
            self.assertEqual(rows[ids[17]]['date']['day'],'2022-11-04')
            self.assertTrue(rows[ids[17]]['date']['copy'])
            self.assertFalse(rows[ids[17]]['discarded'])
