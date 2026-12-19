"""Suggested shoots may offer a few unchecked visual matches without a source post."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from test_organizer import fixture
from organizer_likely_sets import load_page


def sample(directory):
    engine, bulk, org, ids = fixture(directory)

    def offline(*args, **kwargs):
        raise ValueError('Offline test library.')

    engine.library.request = offline
    catalog = bulk.current['source_catalog']
    # One ordinary post hit, four strong matches without a post and one weak match.
    with bulk.db() as db:
        for n, score in enumerate((.94, .93, .91, .90, .89, .81)):
            ident = ids[12+n]
            if n != 4:
                catalog[ident].update(sources={}, origins=[])
            if n == 0:
                source = dict(key='library:only', kind='library', path=catalog[ident]['path'])
                catalog[ident].update(sources={source['key']:source}, origins=[source])
            v = np.zeros((3,768), np.float32)
            v[:,1] = score
            v[:,3+n] = np.sqrt(1-score**2)
            db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)', (ident,org.recipe,v.tobytes()))
    bulk.persist()
    org.bound = None
    org.bind()
    return engine, bulk, org, ids


class UnsourcedAdditions(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        _, bulk, self.org, self.ids = sample(root.name)
        self.addCleanup(self.org.finish_shoots.close)
        self.job = bulk.current['id']

    def page(self):
        result = load_page(self.org, dict(job=self.job, breadth='shoots'))
        for i in range(result['total']):
            if self.ids[6] in {photo['id'] for photo in result['photos']}:
                return result
            result = load_page(self.org, dict(job=self.job, session=result['session'], offset=i+1))
        self.fail('Missing proposed shoot')

    def act(self, page, selected, action='approve_likely'):
        return self.org.mutate(action, dict(job=self.job, revision=self.org.state().get('revision',0),
                               session=page['session'], key=page['key'], ids=selected, target='',
                               name='Additional photos', keep_remaining=True))

    def test_separate_lane_and_two_witnesses(self):
        page = self.page()
        self.assertEqual([p['post'] for p in page['additions']], ['post:3', None])
        extra = page['additions'][-1]['photos']
        self.assertEqual([p['id'] for p in extra], self.ids[12:15])
        self.assertTrue(all(p['source_position'] is None for p in extra))
        self.assertEqual([p['id'] for p in page['additions'][0]['photos']], [self.ids[16]])
        self.assertNotIn(None, [p['id'] for p in page['source_posts']])
        before = self.org.sets()
        selected = [p['id'] for p in page['photos']] + [self.ids[12]]
        self.act(page, selected)
        group = next(g for g in self.org.sets().values() if g['name'] == 'Additional Photos')
        self.assertEqual(set(group['members']), set(selected))
        with self.org.db() as db:
            evidence = json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.approved_likely_group'").fetchone()[0])
        record = evidence['addition_evidence'][self.ids[12]]
        self.assertIsNone(record['post'])
        self.assertEqual(len(set(record['references'])), 2)
        self.assertGreaterEqual(min(record['scores']), .83)
        self.org.mutate('undo', dict(job=self.job, revision=self.org.state()['revision']))
        self.assertEqual(self.org.sets(), before)

    def test_unshown_source_free_photos_cannot_be_injected(self):
        page = self.page()
        for i in [15, 17]:
            with self.assertRaisesRegex(ValueError, 'matching posts'):
                self.act(page, [self.ids[6], self.ids[i]])
            with self.assertRaisesRegex(ValueError, 'matching posts'):
                self.act(page, [self.ids[i]], 'discard_likely')

    def test_new_hold_and_basket_after_preview_block_both_actions(self):
        self.org.refresh_library_placement = lambda *a, **kw: None
        self.org.library_placement = dict(held_hashes=set())
        page = self.page()
        self.org.library_placement['held_hashes'].add(self.ids[12])
        self.org.mutate('draft', dict(job=self.job, ids=[self.ids[13]]))
        for i in [12,13]:
            with self.assertRaises(ValueError):
                self.act(page, [self.ids[6], self.ids[i]])
            with self.assertRaises(ValueError):
                self.act(page, [self.ids[i]], 'discard_likely')
        self.assertFalse(set(self.ids[12:14]) & self.org.discarded)

    def test_explicit_discard_only_affects_the_one_checked_photo(self):
        page = self.page()
        self.act(page, [self.ids[12]], 'discard_likely')
        self.assertIn(self.ids[12], self.org.discarded)
        self.assertNotIn(self.ids[13], self.org.discarded)
        self.org.mutate('undo', dict(job=self.job, revision=self.org.state()['revision']))
        self.assertNotIn(self.ids[12], self.org.discarded)

    def test_ignored_posts_do_not_become_unsourced(self):
        self.org.mutate('post_evidence', dict(job=self.job, revision=self.org.state().get('revision',0),
                                              id='post:3', ignored=True))
        page = self.page()
        self.assertNotIn(self.ids[16], {p['id'] for block in page['additions'] for p in block['photos']})
        self.assertEqual([p['post'] for p in page['additions']], [None])
