import copy
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

import numpy as np

from test_organizer import fixture
from organizer import Organizer
from organizer_finish_shoot import load, SessionExpired
from organizer_auto_sets import MatchPreparation


def post_item(catalog, ident, post, name):
    origin = {'kind': 'forum', 'key': post, 'label': post, 'path': 'recorded/' + name}
    catalog[ident]['origins'].append(origin)
    catalog[ident]['sources'][post] = origin


class FinishShootTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.engine, self.bulk, self.org, self.ids = fixture(root.name)
        self.engine.library.request = self.offline
        self.addCleanup(lambda: self.org.finish_shoots.close())

    @staticmethod
    def offline(*args, **kwargs):
        raise ValueError('disposable offline library')

    def ctx(self, **body):
        return dict(job=self.org.bound[0], scope=self.org.scope, revision=self.org.state()['revision'], **body)

    def act(self, action, **body):
        return self.org.mutate(action, self.ctx(**body))

    def session(self, target='', focus='', **body):
        return load(self.org, self.ctx(target=target, focus_id=focus, **body))

    def await_review(self, review, **body):
        for _ in range(200):
            result = load(self.org, self.ctx(session=review['session'], **body))
            if result['status'] == 'ready':
                return result
            time.sleep(.025)
        self.fail('Background shoot review timed out.')

    def save(self, name, *members):
        result = self.act('save', name=name, ids=list(members), request_id=uuid.uuid4().hex)
        return result['save_receipt']['id']

    def decide(self, review, action, *members, **extra):
        payload = self.ctx(session=review['session'], action=action, ids=list(members),
                           request_id=uuid.uuid4().hex, **extra)
        return self.org.mutate('finish-shoot-action', payload)['save_receipt'], payload

    def read_post(self, review, **extra):
        return load(self.org, self.ctx(session=review['session'], **extra))

    def test_assigned_collection_can_save_local_shoot_offline(self):
        self.bulk.current['config'].update(character_id='saved-girl',library_instance='saved-library')
        focus,addition=self.ids[2:4]
        review=self.session(focus=focus,source_post='post:1')
        self.assertTrue(next(row['eligible'] for row in review['anchor']['rows'] if row['id']==addition))
        receipt,_=self.decide(review,'add',addition,name='Offline local shoot')
        saved=self.org.sets()[receipt['id']]
        self.assertEqual(saved['members'],[focus,addition])
        self.assertIsNone(saved['library_id'])

    def test_original_order_huge_mixed_post_without_analysis_and_explicit_range(self):
        catalog = self.bulk.current['source_catalog']
        post = 'forum:smg:603571'
        for n in range(3000):
            ident = 'survivor-%04d' % n
            catalog[ident] = {'id': ident, 'sha': ident, 'path': self.org.catalog[self.ids[6]]['path'],
                              'origins': [], 'sources': {}, 'copies': [], 'existing_sets': []}
            post_item(catalog, ident, post, '111111_{}.jpg'.format(n))
        self.org.bound = None
        self.org.bind()
        original = copy.deepcopy(self.bulk.current)
        self.act('draft', ids=[self.ids[13]], new_name='Unrelated basket')
        self.act('post', id=post, status='pending')
        focus = 'survivor-1350'
        result = self.session(focus=focus, source_post=post)
        self.assertEqual(result['anchor']['focus_position'], 1351)
        self.assertEqual(result['starting_ids'], [focus])
        self.assertEqual(result['anchor']['total'], 3000)
        self.assertTrue(result['anchor']['mixed'])
        self.assertIsNone(result['anchor']['suggested_range'])
        self.assertEqual(result['anchor']['before']['position'], 1338)
        self.assertEqual(result['anchor']['after']['position'], 1363)
        self.assertEqual(self.read_post(result, source_post=post, anchor_offset=2968)['anchor']['rows'][0]['position'], 2969)
        seen = self.read_post(result, source_post=post, range_start=1325, range_end=1395)
        chosen = [i for i in seen['range']['ids'] if i != 'survivor-1354']
        receipt, payload = self.decide(result, 'add', *chosen, name='New shoot', hold_for_review=True)
        self.assertEqual(receipt['saved'], 70)
        self.assertEqual(self.org.sets()[receipt['id']]['members'], list(dict.fromkeys([focus]+chosen)))
        self.assertTrue(self.org.sets()[receipt['id']]['under_review'])
        self.assertEqual(self.org.state()['selection'], [self.ids[13]])
        self.assertEqual(self.org.state()['new_name'], 'Unrelated basket')
        self.assertEqual(self.org.mutate('finish-shoot-action', payload), {'save_receipt': receipt})
        self.assertEqual(self.bulk.current, original)
        self.act('undo')
        self.assertNotIn(receipt['id'], self.org.sets())
        self.assertEqual(self.org.state()['selection'], [self.ids[13]])

    def test_cross_post_find_strips_use_independent_views_and_scoped_source(self):
        i = self.ids
        catalog = self.bulk.current['source_catalog']
        post_a, post_b = 'forum:main', 'forum:corroborated'
        for key, post, name in [
            (i[2],post_a,'234567_1.jpg'), (i[3],post_a,'234567_3.jpg'),
            (i[2],post_b,'234567_1.jpg'), (i[4],post_b,'234567_2.jpg'),
            (i[3],post_b,'234567_3.jpg'), (i[5],post_b,'987654_4.jpg'),
            (i[12],'forum:unrelated-prefix','234567_2.jpg')]:
            post_item(catalog, key, post, name)
        self.org.bound = None
        self.org.bind()
        self.org.vector_by_id[i[6]] = self.org.vector_by_id[i[2]]
        self.org.vector_by_id[i[7]] = self.org.vector_by_id[i[2]]
        self.org.vector_by_id[i[8]] = self.org.vector_by_id[i[2]]
        self.org.matrix = np.stack([self.org.vector_by_id[k] for k in self.org.vector_ids])
        target = self.save('Target shoot', i[2], i[3])
        competing = self.save('Another shoot', i[8])
        started = self.session(target=target, focus=i[2], source_post=post_a)
        result = self.await_review(started, source_post=post_a)
        rows = {row['id']:row for strip in result['strips'] for row in strip['rows']}
        self.assertTrue({i[6], i[7]} <= rows.keys())
        self.assertNotIn(i[12], rows)
        self.assertNotIn(i[8], rows)
        self.assertTrue(any(g['id'] == competing for g in rows[i[6]]['competitors']))
        self.assertTrue(any(s['post']['id'] == 'post:2' and s['after']['id'] == i[8] for s in result['strips']))
        self.assertEqual({p['id'] for p in result['anchor_posts']}, {'post:1', post_a, post_b})
        self.assertEqual({r['id'] for r in result['references']}, {i[2], i[3]})
        receipt, _ = self.decide(result, 'add', i[6])
        self.assertEqual(receipt['id'], target)
        self.assertEqual(self.org.sets()[competing]['members'], [i[8]])

    def test_mixed_archive_witnesses_shared_photos_without_supplying_adjacency(self):
        first, last, ordinary_gap, mixed_gap = self.ids[2], self.ids[6], self.ids[12], self.ids[15]
        catalog = self.bulk.current['source_catalog']
        mixed, other = 'forum:smg:603571', 'forum:ordinary:post'
        for post, gap in ((mixed, mixed_gap), (other, ordinary_gap)):
            post_item(catalog, first, post, 'a.jpg')
            post_item(catalog, gap, post, 'between.jpg')
            post_item(catalog, last, post, 'c.jpg')
        self.org.bound = None
        self.org.bind()
        with self.bulk.db() as db:
            db.execute('DELETE FROM vectors')
        self.org.load_vectors()
        target = self.save('Recognized shoot', first, last)
        review = self.await_review(self.session(target=target, focus=first, source_post=mixed), source_post=mixed)
        self.assertEqual(review['analyzed'], 0)
        self.assertTrue(review['anchor']['mixed'])
        self.assertTrue(any(r['id'] == mixed_gap for r in review['anchor']['rows']))
        other_strip = next(s for s in review['strips'] if s['post']['id'] == other)
        self.assertEqual([r['id'] for r in other_strip['rows']], [ordinary_gap])
        self.assertEqual(other_strip['rows'][0]['reason'], 'Between two verified shared reference photos')
        self.assertEqual((other_strip['before']['id'], other_strip['after']['id']), (first, last))
        self.assertFalse(any(r['id'] == mixed_gap for s in review['strips'] for r in s['rows']))

    def test_destination_decisions_survive_renamed_target_and_replacement_keeper(self):
        i = self.ids
        target = self.save('First destination', i[2], i[3])
        other = self.save('Second destination', i[5])
        start = self.session(target=target, focus=i[2])
        self.decide(start,'different',i[4])
        self.act('set_details', target=target, name='Renamed destination')
        old = self.bulk.current['source_catalog'].pop(i[4])
        new = 'c'*64
        self.bulk.current['source_catalog'][new] = dict(old, id=new, sha=new, copies=[{'sha':i[4]}])
        self.bulk.current['id'] = 'new-inventory'
        self.org.finish_shoots.close()
        self.org = Organizer(self.engine, self.bulk)
        self.org.bind()
        result = self.session(target=target, focus=i[2])
        self.assertFalse(next(row for row in result['anchor']['rows'] if row['id'] == new)['eligible'])
        different = self.await_review(result, view='different')
        self.assertEqual([r['id'] for strip in different['strips'] for r in strip['rows']], [new])
        allowed = self.session(target=other, focus=i[5])
        self.assertTrue(next(row for row in allowed['anchor']['rows'] if row['id'] == new)['eligible'])
        self.decide(different,'reconsider',new)
        renewed = self.session(target=target, focus=i[2])
        self.assertTrue(next(row for row in renewed['anchor']['rows'] if row['id'] == new)['eligible'])
        self.decide(renewed,'hold',new)
        self.act('undo')
        self.assertTrue(next(row for row in self.session(target=target, focus=i[2])['anchor']['rows'] if row['id'] == new)['eligible'])
        exported = self.org.export()
        events = [event['payload'] for event in exported['tracking']['events'] if event['kind']=='decision.finish_shoot']
        self.assertEqual([e['action'] for e in events], ['different','reconsider','hold'])
        self.assertIn(i[4], events[-1]['source_hashes'][new])

    def test_unseen_stale_and_live_changed_placements_cannot_be_saved(self):
        i = self.ids
        result = self.session(focus=i[2])
        with self.assertRaisesRegex(ValueError, 'shown as eligible'):
            self.decide(result,'add',i[12],name='Draft')
        with patch.object(self.org, 'refresh_library_placement', side_effect=lambda *args, **kw: setattr(
                self.org, 'library_placement', {'set_ids_by_sha': {i[3]: {'different'}}})):
            with self.assertRaisesRegex(ValueError, 'now assigned'):
                self.decide(result,'add',i[3],name='Draft')
            with self.assertRaises(SessionExpired):
                self.read_post(result)
            reopened = self.session(focus=i[2])
            self.assertFalse(next(row for row in reopened['anchor']['rows'] if row['id'] == i[3])['eligible'])
        self.org.library_placement = None
        self.org.load_vectors()
        with self.assertRaises(SessionExpired):
            self.read_post(reopened)

    def test_approved_library_copy_placement_applies_to_ranges_and_is_rechecked_before_add(self):
        focus, blocked, changing = self.ids[2:5]
        target_sha, other_sha = 'a'*64, 'b'*64
        projection = {'key': (self.org.scope, 'owner', 'instance'), 'owner': 'owner', 'instance': 'instance',
                      'library_id': 'store', 'digests_by_id': {'target': target_sha, 'other': other_sha},
                      'set_ids_by_sha': {target_sha: {'preserved'}}, 'set_names': {'preserved': 'Keep this Set'}}
        state = self.org.state()
        state['duplicate_choices'] = {digest: {'action': 'keep', 'source_sha': digest, 'target': reference,
            'target_sha': resolved, 'library_id': 'store', 'library_instance': 'instance'}
            for digest, reference, resolved in ((blocked, 'target', target_sha), (changing, 'other', other_sha))}
        with self.org.db() as db:
            self.org.put_state(db, state)
        with patch.object(self.org, 'refresh_library_placement', side_effect=lambda *args, **kw: setattr(
                self.org, 'library_placement', copy.deepcopy(projection))):
            started = self.session(focus=focus, source_post='post:1')
            row = next(row for row in started['anchor']['rows'] if row['id'] == blocked)
            self.assertFalse(row['eligible'])
            self.assertEqual(row['competitors'][0]['name'], 'Keep this Set')
            selected = self.read_post(started, source_post='post:1', range_start=1,
                                      range_end=started['anchor']['total'])['range']['ids']
            self.assertNotIn(blocked, selected)
            self.assertIn(changing, selected)
            projection['set_ids_by_sha'][other_sha] = {'late membership'}
            with self.assertRaisesRegex(ValueError, 'copy is now assigned'):
                self.decide(started, 'add', changing, name='Would move the keeper')
            projection['digests_by_id']['other'] = 'e'*64
            refreshed = self.session(focus=focus, source_post='post:1')
            changed = next(row for row in refreshed['anchor']['rows'] if row['id'] == changing)
            self.assertFalse(changed['eligible'])
            self.assertIn('decision needs to be checked', changed['reason'])
            self.assertEqual(self.org.state()['duplicate_choices'], state['duplicate_choices'])

    def test_assigned_focus_can_be_seen_but_does_not_join_new_draft(self):
        focus, next_photo = self.ids[:2]
        chosen = self.ids[4]
        review = self.session(focus=focus, source_post='post:1')
        self.assertEqual(review['starting_ids'], [])
        self.assertFalse(next(row for row in review['anchor']['rows'] if row['id'] == next_photo)['eligible'])
        receipt, _ = self.decide(review, 'add', chosen, name='Neighbors only')
        self.assertEqual(self.org.sets()[receipt['id']]['members'], [chosen])
        self.assertEqual(self.org.sets()['library:existing']['members'], [focus, next_photo])

    def test_finish_decisions_filter_automatic_additions_only_for_that_destination(self):
        i = self.ids
        first = self.save('Definitely different', i[2], i[3])
        second = self.save('Possible match', i[8], i[9])
        self.decide(self.session(target=first, focus=i[2]), 'different', i[4])
        with self.org.db() as db:
            prep = MatchPreparation(self.org, self.org.state(db), db)
        self.assertNotIn(i[4], prep.excluded)
        hit = {'anchors': [i[8], i[9]], 'posts': []}
        raw = {'new': [], 'add': {first: {i[4]: hit}, second: {i[4]: hit}}}
        with patch('organizer_auto_sets.match_sets', return_value=raw), patch('organizer_auto_sets.source_matches', return_value=[]):
            prep.collect()
        self.assertEqual(prep.plan['add'], {second: {i[4]: hit}})
        for ident in (i[4], i[8], i[9]):
            self.org.vector_by_id[ident] = np.roll(self.org.vector_by_id[i[12]], 8)
        with self.org.db() as db:
            prep = MatchPreparation(self.org, self.org.state(db), db)
        with patch('organizer_auto_sets.source_matches', return_value=[]):
            prep.collect()
        self.assertEqual(set(prep.plan['add'].get(second, {})), {i[4]})
        self.assertNotIn(i[4], prep.plan['add'].get(first, {}))

    def test_extending_draft_preserves_members_hidden_by_previous_discard(self):
        i = self.ids
        target = self.save('Existing shoot', i[2], i[3])
        self.act('discard', ids=[i[3]])
        review = self.session(target=target, focus=i[2])
        self.decide(review,'add',i[4])
        self.assertEqual(self.org.sets()[target]['members'], [i[2],i[4]])
        self.assertEqual(self.org.sets(include_discarded=True)[target]['members'], [i[2],i[3],i[4]])
        self.act('restore_discard', ids=[i[3]])
        self.assertEqual(self.org.sets()[target]['members'], [i[2],i[3],i[4]])

    def test_upload_range_contains_93_original_positions_and_excludes_members(self):
        catalog = self.bulk.current['source_catalog']
        post = 'forum:unmixed:upload-test'
        for n in range(100):
            ident = 'upload-photo-%03d' % n
            catalog[ident] = {'id': ident, 'sha': ident, 'path': self.org.catalog[self.ids[6]]['path'],
                              'origins': [], 'sources': {}, 'copies': [], 'existing_sets': []}
            prefix = '222222' if n < 93 else '333333'
            post_item(catalog, ident, post, f'{prefix}_{n}.jpg')
        self.org.bind()
        self.save('Already filed', 'upload-photo-005')
        review = self.session(focus='upload-photo-065', source_post=post)
        suggested = review['anchor']['suggested_range']
        self.assertEqual((suggested['start'], suggested['end'], suggested['total'], suggested['count']), (1,93,93,92))
        selection = self.read_post(review, source_post=post, range_start=1, range_end=93)['range']
        self.assertEqual(len(selection['ids']), 92)
        self.assertNotIn('upload-photo-005', selection['ids'])

    def test_background_inbox_uses_same_cached_ranking_with_explicit_coverage(self):
        i = self.ids
        self.save('First known shoot', i[3], i[4]); self.save('Second known shoot', i[8], i[9])
        opened = self.session(queue_only=True)
        ready = self.await_review(opened, queue_only=True)
        self.assertIsNone(ready['target'])
        self.assertFalse(ready['strips'])
        self.assertTrue(all(isinstance(group['candidate_count'], int) for group in ready['queue']))
        self.assertTrue(any(group['candidate_count'] > 0 for group in ready['queue']))

    def test_switching_target_only_retains_explicit_previously_visible_selections(self):
        i = self.ids
        first = self.save('First Set', i[2], i[3])
        second = self.save('Second Set', i[8], i[9])
        self.decide(self.session(target=second, focus=i[2]), 'hold', i[5])
        opened = self.session(target=first, focus=i[2])
        changed = self.session(target=second, focus=i[2], previous_session=opened['session'],
                               recheck_ids=[i[4],i[5],i[13]])
        self.assertEqual(changed['rechecked_ids'], [i[4]])
        receipt, _ = self.decide(changed, 'add', i[4])
        self.assertEqual(receipt['id'], second)
        self.assertEqual(self.org.sets()[second]['members'], [i[8],i[9],i[4]])


if __name__ == '__main__':
    unittest.main()
