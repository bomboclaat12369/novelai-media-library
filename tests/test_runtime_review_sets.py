"""Confirmed Library shoots stay independent until a one-step promotion."""
import copy
import hashlib
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

import test_runtime_stability as fixtures


class ReviewSetTests(unittest.TestCase):
    setUp = fixtures.RuntimeStabilityTests.setUp
    tearDown = fixtures.RuntimeStabilityTests.tearDown
    import_image = fixtures.RuntimeStabilityTests.import_image
    post = fixtures.RuntimeStabilityTests.post

    def test_hold_reload_edit_and_promote_same_group(self):
        owner = self.character['id']
        staged = [self.import_image(i) for i in range(3)]
        ids = [image['id'] for image in staged]
        staged[0].update(in_review=True, in_all=False)
        staged[1].update(in_purgatory=True, in_all=False)
        self.store.save()
        before = copy.deepcopy(self.store.data['media'])
        battles = copy.deepcopy(self.store.battles.data)
        category = self.store.add_set_category(owner, 'Winter')
        status, held = self.post('/api/review-sets', dict(character_id=owner, name='winter shoot',
            media_ids=ids, colors=['Blue'], categories=[category['id']], notes='Original sequence',
            cover_media_id=ids[1], cover_source='manual', review_id='a' * 32))
        self.assertEqual(status, 200, held)
        ident = held['id']
        self.assertEqual(ident, 'a' * 32)
        self.assertEqual(self.store.data['media'], before)
        self.assertNotIn('review_sets', self.store.public_library())
        self.assertFalse(self.store.public_library()['sets'])
        files = self.store.duplicate_catalog(owner)['files']
        self.assertTrue(all(f['set_under_review'] and not f['sets'] for f in files))
        self.store._thumbnail_queue.join()
        reopened = fixtures.RUNTIME['LibraryStore'](self.store.root)
        self.assertEqual(reopened.review_sets(owner)['sets'], [held])
        edited = self.store.edit_review_set(ident, dict(media_ids=ids[::-1], name='final shoot', review_revision=held['review_revision']))
        route = f'/api/review-sets/{ident}/promote'
        self.assertEqual(self.post(route, dict(review_revision=held['review_revision']))[0], 400)
        self.assertFalse(self.store.public_library()['sets'])
        status, saved = self.post(route, dict(review_revision=edited['review_revision']))
        self.assertEqual(status, 200, saved)
        for key in ('id', 'name', 'media_ids', 'cover_source', 'cover_media_id', 'notes', 'colors', 'categories', 'confirmed_at', 'created_at'):
            self.assertEqual(saved[key], edited[key], key)
        self.assertEqual(self.post(route, dict(review_revision=edited['review_revision'])), (200, saved))
        self.assertEqual(self.store.review_sets(owner)['sets'], [])
        self.assertFalse(any(f['set_under_review'] for f in self.store.duplicate_catalog(owner)['files']))
        self.assertTrue(self.store.media_item(ids[0])['in_review'])
        self.assertTrue(self.store.media_item(ids[1])['in_purgatory'])
        self.assertEqual(self.store.battles.data, battles)
        with closing(sqlite3.connect(self.store.tracking.path)) as db:
            changes = [r for r in fixtures.RUNTIME['TrackingJournal'].rows(db) if r['entity'] == ident]
        self.assertTrue({'library.sets', 'library.review_sets'} <= {r['kind'] for r in changes})

    def test_hold_additions_merge_with_current_members_and_refuse_a_changed_assignment(self):
        owner = self.character['id']
        ids = [self.import_image(i)['id'] for i in range(5)]
        group = self.store.create_set(owner, 'Original', ids[:2])
        held = self.store.hold_set_additions(group['id'], ids[2:4])
        self.store.update_set(group['id'], name='Edited manually', media_ids=[ids[1], ids[4]])
        other = self.store.create_set(owner, 'Another Set', [ids[3]])
        with self.assertRaisesRegex(ValueError, 'already belongs'):
            self.store.promote_review_set(held['id'], held['review_revision'])
        held = self.store.edit_review_set(held['id'], dict(review_revision=held['review_revision'], media_ids=[ids[2]]))
        promoted = self.store.promote_review_set(held['id'], held['review_revision'])
        self.assertEqual(promoted['name'], 'Edited Manually')
        self.assertEqual(promoted['media_ids'], [ids[1], ids[4], ids[2]])
        self.assertEqual(self.store.set_item(other['id'])['media_ids'], [ids[3]])

    def test_rapid_approval_or_failed_promotion_is_atomic(self):
        owner = self.character['id']
        path = self.store.root / 'pending.png'
        path.write_bytes(b'queued')
        item = self.store._register_file(path, 'pending.png', owner, [], {}, 'image/png', pending=True)[0]
        request = dict(character_id=owner, action='new_review_set', media_ids=[item['id']], name='Queue shoot')
        disk = self.store.db_path.read_bytes()
        with patch.object(self.store, '_write_atomic', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.resolve_rapid(request)
        self.assertEqual(self.store.db_path.read_bytes(), disk)
        self.assertTrue(self.store.rapid_item(item['id']))
        held = self.store.resolve_rapid(request)['set']
        self.assertFalse(self.store.rapid_item(item['id']))
        self.assertFalse(self.store.set_item(held['id']))
        with patch.object(self.store, '_write_atomic', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.promote_review_set(held['id'], held['review_revision'])
        self.assertEqual(self.store.review_set_item(held['id']), held)
        self.assertFalse(self.store.set_item(held['id']))

    def test_manual_group_and_import_retry_preserve_placement(self):
        owner = self.character['id']
        first = self.import_image(1)
        _, held = self.post('/api/review-sets/manual-group', dict(character_id=owner, name='Search', media_ids=[first['id']]))
        ident = held['id']
        args = (b'new photo', 'new.png', owner, [], {}, 'image/png')
        item, duplicate, _ = self.store.import_bytes_profiled(*args, review_set_id=ident)
        self.assertFalse(duplicate)
        self.assertFalse(item['in_all'])
        self.assertTrue(self.store.import_bytes_profiled(*args, review_set_id=ident)[1])
        self.assertEqual(self.store.review_set_item(ident)['media_ids'], [first['id'], item['id']])
        self.assertEqual(self.post('/api/sets/manual-group', dict(character_id=owner, name='Stale', media_ids=[item['id']]))[0], 400)
        self.assertFalse(self.store.public_library()['sets'])

    def organizer_draft(self, names, existing=None):
        source = self.store.root / 'workbench'
        source.mkdir(exist_ok=True)
        catalog = {}
        for name in names:
            path = source / (name + '.png')
            path.write_bytes(name.encode())
            catalog[name] = {'id': name, 'path': str(path), 'sha': hashlib.sha256(name.encode()).hexdigest()}
        if existing:
            catalog['existing'] = {'id': 'existing', 'path': str(self.store.root / existing['stored_rel']),
                                   'sha': existing['sha256']}
        return {'character_id': self.character['id'], 'draft': dict(
            format='folder-organizer-2', scope='test-workbench', review_set_transfer=1,
            source_catalog=catalog, sets=[])}

    def transfer_organizer(self, request, preview=None):
        preview = preview or self.store.organizer_preview(request)
        self.assertEqual(preview['issues'], [])
        for row in preview['imports']:
            self.store.organizer_import({'token': preview['token'], 'id': row['id']})
        return self.store.organizer_apply({'token': preview['token']})

    def test_post_order_import_and_automatic_recovery_from_saved_receipts(self):
        # The highest-coverage post overlaps the second. Names deliberately
        # disagree with download positions and the picks span both posts.
        picks = ['unknown-b', 'e', 'b', 'd', 'a', 'unknown-a', 'c']
        request = self.organizer_draft(picks)
        draft = request['draft']
        catalog = draft['source_catalog']
        for pid, names in [('12', 'cba'), ('13', 'ed'), ('13', 'b')]:
            for n, name in enumerate(names, 1):
                catalog[name].setdefault('origins', []).append(dict(
                    key='forum:smg:' + pid, kind='forum', path=catalog[name]['path'],
                    position=[n + (5 if names == 'b' else 0)]))
        # Four distinct members make post 12 win regardless of click order.
        catalog['d']['origins'].append(dict(key='forum:smg:12', kind='forum', path=catalog['d']['path'], position=[2, 1]))
        group = dict(id='shoot', saved=True, name='Shoot', members=picks)
        draft['sets'] = [group]
        self.transfer_organizer(request)
        target = self.store.data['sets'][0]
        by_name = {m['original_name'].split('.')[0]: m['id'] for m in self.store.data['media']}
        expected = [by_name[k] for k in ['c', 'b', 'd', 'a', 'e', 'unknown-b', 'unknown-a']]
        self.assertEqual(target['media_ids'], expected)
        sid = target['id']
        before = target['updated_at']
        # Simulate an older imported Set and older Library media with no inline origins.
        target.pop('organizer_member_order')
        target['media_ids'] = [by_name[k] for k in picks]
        for item in self.store.data['media']:
            item['source'] = {}
        self.store.save()
        self.store._thumbnail_queue.join()
        self.store = type(self.store)(self.store.root)
        repaired = self.store.set_item(sid)
        self.assertEqual((repaired['media_ids'], repaired['updated_at']), (expected, before))
        self.assertEqual(repaired['organizer_member_order'], 'post-v1')
        self.assertFalse(self.store._recover_organizer_order())

    def test_held_post_order_and_explicit_library_order(self):
        request = self.organizer_draft(['slide_10', 'slide_2', 'slide_1'])
        draft = request['draft']
        for record in draft['source_catalog'].values():
            record['origins'] = [dict(key='instagram:user:carousel', kind='instagram', path=record['path'])]
        draft['sets'] = [dict(id='held', saved=True, under_review=True, name='Carousel',
                              members=list(draft['source_catalog']), cover_source='manual', cover_media_id='slide_10')]
        response = self.transfer_organizer(request)
        held = self.store.review_set_item(response['review_mapping']['held'])
        names = [self.store.media_item(mid)['original_name'] for mid in held['media_ids']]
        self.assertEqual(names, ['slide_1.png', 'slide_2.png', 'slide_10.png'])
        self.assertEqual(held['cover_media_id'], held['media_ids'][-1])
        held.pop('organizer_member_order')
        held['media_ids'].reverse()
        held['manual_order'] = True
        self.assertFalse(self.store._recover_organizer_order())
        self.assertEqual(held['cover_media_id'], held['media_ids'][0])

    def test_organizer_transfers_review_shoots_with_regular_and_main_imports(self):
        owner = self.character['id']
        self.store.create_set(owner, 'Winter Shoot', [])
        self.store.create_set(owner, 'Winter Shoot 3', [])
        request = self.organizer_draft(['snow-one', 'snow-two', 'regular'])
        draft = request['draft']
        draft['sets'] = [
            dict(id='held', saved=True, name='winter SHOOT', under_review=True, members=['snow-two', 'snow-one'],
                 colors=['blue'], aliases=['First snowfall'], notes='Preserve the sequence', cover_media_id='snow-one',
                 cover_source='manual', categories=['winter'], favorite=True),
            dict(id='regular', saved=True, name='Regular', members=['regular'])]
        draft['category_catalog'] = {'categories': [{'id': 'winter', 'name': 'Winter'}]}
        draft['individuals'] = [{'id': 'snow-one', 'options': {'destination': 'main'}}]
        preview = self.store.organizer_preview(request)
        self.assertEqual(preview['review_set_transfer'], 1)
        self.assertEqual([(r['name'], r['under_review'], r['action']) for r in preview['sets']],
                         [('Winter SHOOT 4', True, 'create'), ('Regular', False, 'create')])
        applied = self.transfer_organizer(request, preview)
        self.assertEqual((applied['sets'], applied['review_sets']), (1, 1))
        sid = applied['review_mapping']['held']
        held = self.store.review_set_item(sid)
        self.assertIsNone(self.store.set_item(sid))
        self.assertEqual(held['name'], 'Winter SHOOT 4')
        self.assertEqual((held['aliases'], held['notes'], held['colors'], held['favorite']),
                         (['First snowfall'], 'Preserve the sequence', ['Blue'], True))
        self.assertEqual(held['categories'], [self.store.character(owner)['set_categories'][0]['id']])
        first, second = (self.store.media_item(mid) for mid in held['media_ids'])
        self.assertEqual((first['original_name'], second['original_name']), ('snow-two.png', 'snow-one.png'))
        self.assertEqual(held['cover_media_id'], second['id'])
        self.assertFalse(first['in_all'])
        self.assertTrue(second['in_all'])
        self.assertTrue(all('organizer_pending' not in item['source'] for item in (first, second)))
        self.assertEqual(self.store.organizer_apply({'token': preview['token']}), applied)
        draft['individuals'] = []
        self.store._thumbnail_queue.join()
        self.store = type(self.store)(self.store.root)
        current = self.store.review_set_item(sid)
        retained = current['media_ids'][1:]
        self.store.edit_review_set(sid, {'review_revision':current['review_revision'], 'name':'Library review edit',
                                        'media_ids':retained})
        retried = self.store.organizer_preview(request)
        self.assertEqual(retried['review_mapping'], {'held': sid})
        self.assertEqual(retried['review_dispositions'], {'held':'held'})
        self.assertEqual(retried['sets'][0]['name'], 'Library Review Edit')
        self.assertEqual(retried['sets'][0]['count'], 1)
        self.assertFalse(retried['imports'])
        current = self.store.review_set_item(sid)
        self.store.promote_review_set(sid, current['review_revision'])
        retried = self.store.organizer_preview(request)
        self.assertEqual(retried['review_dispositions'], {'held':'promoted'})
        self.assertEqual(self.transfer_organizer(request, retried)['review_sets'], 0)
        self.assertIsNone(self.store.review_set_item(sid))
        self.assertEqual(self.store.set_item(sid)['name'], 'Library Review Edit')
        wb = draft['sets'][0]
        wb.update(under_review=False, library_review_id=sid, review_decision_at=2, review_applied_at=1,
                  review_library_disposition='promoted')
        linked = self.transfer_organizer(request)
        self.assertEqual(linked['mapping']['held'], sid)
        self.assertEqual(self.store.set_item(sid)['name'], 'Library Review Edit')
        wb.update(library_id=sid, applied_at=3, name='Regular Workbench edit', updated=4)
        self.assertEqual(self.transfer_organizer(request)['mapping']['held'], sid)
        self.assertEqual(self.store.set_item(sid)['name'], 'Regular Workbench Edit')

    def test_organizer_reconciles_only_verified_workbench_created_sets(self):
        owner = self.character['id']
        extra = self.import_image(1)
        independent = self.store.create_set(owner, 'Independent', [])
        unavailable = self.store.create_set(owner, 'Unavailable', [])
        request = self.organizer_draft(['whole-one', 'whole-two', 'unsent-addition', 'new-local'])
        draft = request['draft']
        draft.pop('review_set_transfer')
        whole = dict(id='whole', saved=True, name='Old Workbench name', members=['whole-one', 'whole-two'])
        target = dict(id='library:'+independent['id'], name='Independent', saved=True, members=[],
                      library_id=independent['id'])
        stale = dict(id='library:'+unavailable['id'], name='Unavailable', saved=True, members=[],
                     library_id=unavailable['id'])
        draft['sets'] = [whole, target, stale]
        original = self.transfer_organizer(request)
        sid = original['mapping']['whole']
        part_one, part_two = self.store.set_item(sid)['media_ids']
        self.store.update_set(sid, name='Library decision', media_ids=[part_two, extra['id']],
                              aliases=['Library alias'], notes='Library notes', possible_duo=True)
        baseline = copy.deepcopy(self.store.set_item(sid))
        self.store.delete_media(part_one)
        whole.update(under_review=True, library_id=sid)
        whole['members'].append('unsent-addition')
        target.update(under_review=True)
        stale.update(under_review=True)
        self.store.delete_set(unavailable['id'])
        draft['sets'].append(dict(id='new', saved=True, name='New local', members=['new-local'], under_review=True))
        draft.update(review_set_transfer=1, review_set_reconcile_only=True)
        self.store._thumbnail_queue.join()
        self.store = type(self.store)(self.store.root)
        placement = copy.deepcopy(self.store.data['media'])
        plan = self.store.organizer_preview(request)
        self.assertEqual(plan['issues'], [])
        self.assertEqual(len(plan['review_warnings']), 2)
        self.assertIn('Independent', plan['review_warnings'][0])
        self.assertIn('Unavailable', plan['review_warnings'][1])
        self.assertFalse(plan['imports'])
        self.assertEqual(plan['sets'], [dict(id='whole', name='Library Decision', count=2,
                                              action='reconcile', under_review=True)])
        result = self.transfer_organizer(request, plan)
        self.assertEqual(result['review_mapping'], {'whole':sid})
        self.assertEqual(result['reconciled_sets'], 1)
        self.assertEqual(result['media_ids'], [])
        latest=self.store.organizer_latest(owner)
        self.assertEqual(latest['receipt_id'], original['receipt_id'])
        self.assertEqual(latest['media_ids'], [part_two])
        self.assertEqual(latest['missing_count'], 1)
        self.assertEqual(self.store.data['media'], placement)
        self.assertIsNone(self.store.set_item(sid))
        held = self.store.review_set_item(sid)
        for key, value in baseline.items():
            self.assertEqual(held[key], value, key)
        self.assertEqual(held['media_ids'], [part_two, extra['id']])
        self.assertEqual([s['id'] for s in self.store.data['sets']], [independent['id']])
        result = self.transfer_organizer(request)
        self.assertEqual(result['reconciled_sets'], 0)
        self.assertEqual(self.store.data['organizer_review_links']['test-workbench:'+owner]['whole']['members'],
                         ['whole-one', 'whole-two'])
        draft['sets'] = [whole]
        draft.pop('review_set_reconcile_only')
        plan = self.store.organizer_preview(request)
        self.assertEqual([row['id'] for row in plan['imports']], ['unsent-addition'])
        applied = self.transfer_organizer(request, plan)
        self.assertEqual(applied['review_mapping'], {'whole':sid})
        held = self.store.review_set_item(sid)
        self.assertEqual(held['media_ids'][:2], [part_two, extra['id']])
        self.assertEqual(self.store.media_item(held['media_ids'][2])['original_name'], 'unsent-addition.png')
        plan = self.store.organizer_preview(request)
        self.assertFalse(plan['imports'])
        self.assertEqual(plan['sets'][0]['action'], 'unchanged')
        self.assertEqual(plan['sets'][0]['count'], 3)
        self.assertEqual(self.transfer_organizer(request, plan)['review_sets'], 0)
        promoted = self.store.promote_review_set(sid, held['review_revision'])
        self.assertEqual(promoted['name'], 'Library Decision')
        self.assertEqual(promoted['media_ids'], held['media_ids'])

    def test_organizer_status_only_respects_native_promotion_until_a_new_hold(self):
        request = self.organizer_draft(['first', 'second', 'third'])
        draft = request['draft']
        group = dict(id='held', saved=True, name='Second Decision', under_review=True, members=['first', 'second'],
                     review_decision_at=10)
        draft['sets'] = [group]
        sid = self.transfer_organizer(request)['review_mapping']['held']
        held = self.store.review_set_item(sid)
        regular = self.store.promote_review_set(sid, held['review_revision'])
        draft['review_set_reconcile_only'] = True
        self.assertEqual(self.store.organizer_preview(request)['sets'], [])
        group['review_decision_at'] = 20
        group['members'].append('third')
        plan = self.store.organizer_preview(request)
        self.assertEqual([(row['action'], row['count']) for row in plan['sets']], [('reconcile', 2)])
        self.assertFalse(plan['imports'])
        self.assertEqual(self.transfer_organizer(request, plan)['reconciled_sets'], 1)
        held = self.store.review_set_item(sid)
        self.assertEqual(held['media_ids'], regular['media_ids'])
        self.assertEqual(self.store.organizer_preview(request)['sets'], [])
        draft.pop('review_set_reconcile_only')
        followup = self.store.organizer_preview(request)
        self.assertEqual([row['id'] for row in followup['imports']], ['third'])

    def test_organizer_explicit_library_target_holds_only_additions(self):
        existing = self.import_image(1)
        regular = self.store.create_set(self.character['id'], 'Independent', [existing['id']], notes='Library notes')
        baseline = copy.deepcopy(regular)
        request = self.organizer_draft(['addition', 'last-minute'], existing)
        draft = request['draft']
        draft['sets'] = [dict(id='library:'+regular['id'], saved=True, name='Workbench name', notes='Draft notes',
                              library_id=regular['id'], under_review=True, members=['existing','addition'])]
        out = self.transfer_organizer(request)
        sid = out['review_mapping'][draft['sets'][0]['id']]
        held = self.store.review_set_item(sid)
        self.assertEqual(sid, regular['id'])
        self.assertEqual(held['target_set_id'], regular['id'])
        self.assertEqual(held['notes'], 'Draft notes')
        self.assertEqual(len(held['media_ids']), 1)
        held_members = list(held['media_ids'])
        self.assertEqual(self.store.set_item(sid), baseline)
        self.assertNotIn(existing['id'], held['media_ids'])
        self.assertEqual(self.transfer_organizer(request)['review_sets'], 0)
        group = draft['sets'][0]
        group.update(under_review=False, review_decision_at=10, library_review_id=sid)
        group['members'].append('last-minute')
        promotion = self.store.organizer_preview(request)
        self.assertEqual(promotion['sets'][0]['action'], 'promote')
        self.assertEqual(promotion['imports'], [{'id':'last-minute', 'name':'last-minute.png'}])
        result = self.transfer_organizer(request)
        self.assertEqual(result['mapping'][group['id']], sid)
        members = self.store.set_item(sid)['media_ids']
        self.assertEqual(members[:2], [existing['id'], *held_members])
        self.assertEqual(self.store.media_item(members[2])['original_name'], 'last-minute.png')
        self.assertNotIn('organizer_pending', self.store.media_item(members[2])['source'])
        self.assertEqual(self.store.set_item(sid)['notes'], 'Library notes')

    def test_organizer_noop_explicit_target_does_not_count_or_create_review_set(self):
        existing = self.import_image(1)
        regular = self.store.create_set(self.character['id'], 'Independent', [existing['id']])
        request = self.organizer_draft([], existing)
        group = dict(id='library:'+regular['id'], saved=True, name='Independent', library_id=regular['id'],
                     under_review=True, members=['existing'])
        request['draft']['sets'] = [group]
        preview = self.store.organizer_preview(request)
        self.assertEqual(preview['sets'][0]['action'], 'unchanged')
        self.assertIn('no additions to review', preview['review_warnings'][0])
        result = self.transfer_organizer(request, preview)
        self.assertEqual(result['review_sets'], 0)
        self.assertEqual(result['review_dispositions'], {group['id']:'unchanged_target'})
        self.assertIsNone(self.store.review_set_item(regular['id']))

    def test_organizer_protects_existing_membership_and_atomic_retry(self):
        existing = self.import_image(1)
        regular = self.store.create_set(self.character['id'], 'Protected', [existing['id']])
        request = self.organizer_draft(['new-held'], existing)
        group = dict(id='held', saved=True, name='New shoot', under_review=True, members=['existing', 'new-held'])
        request['draft']['sets'] = [group]
        blocked = self.store.organizer_preview(request)
        self.assertIn('Protected', blocked['issues'][0])
        with self.assertRaisesRegex(ValueError, 'Resolve'):
            self.store.organizer_apply({'token':blocked['token'], 'conflicts':'move'})
        group['members'] = ['new-held']
        plan = self.store.organizer_preview(request)
        copied = self.store.organizer_import({'token':plan['token'], 'id':'new-held'})
        self.store._thumbnail_queue.join()
        baseline = copy.deepcopy(self.store.data)
        with patch.object(self.store, '_write_atomic', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.organizer_apply({'token':plan['token']})
        self.assertEqual(self.store.data, baseline)
        self.assertFalse(self.store.data.get('organizer_review_links'))
        self.store = type(self.store)(self.store.root)
        plan = self.store.organizer_preview(request)
        self.assertFalse(plan['imports'])
        result = self.transfer_organizer(request, plan)
        held = self.store.review_set_item(result['review_mapping']['held'])
        self.assertEqual(held['media_ids'], [copied['id']])
        self.assertEqual(self.store.set_item(regular['id'])['media_ids'], [existing['id']])
