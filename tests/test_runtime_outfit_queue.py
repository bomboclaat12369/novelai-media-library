"""Local outfit requests, source validation and protected Wardrobe access."""
import hashlib
import io
import json
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

runtime = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'runtime-src/companion-runtime.pyw'))


class OutfitQueueTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = runtime['LibraryStore'](Path(folder.name))
        self.store._queue_image_thumbnail = lambda *args: None
        self.owner = self.store.add_character('Example')['id']
        self.hashes = {}
        self.a, self.b, self.c, self.loose = [self.photo(self.owner, i) for i in range(4)]
        self.sid = self.store.create_set(self.owner, 'Event', [self.a, self.b, self.c])['id']

    def photo(self, owner, color):
        raw = b'P6\n1 1\n255\n' + bytes([color, 0, 0])
        item, _ = self.store.import_bytes(raw, f'{color}.ppm', owner, [], {}, 'image/x-portable-pixmap')
        self.store.set_needs_replacement(item['id'], False)  # Tiny swatches trigger the size warning.
        self.hashes[item['id']] = hashlib.sha256(raw).hexdigest()
        return item['id']

    def request(self, *ids, sid=None, expected=0):
        return dict(action='queue', character_id=self.owner, set_id=sid, expected=expected,
                    media_ids=list(ids), hashes={mid: self.hashes[mid] for mid in ids})

    def rows(self, owner=None):
        result = self.store.outfit_queue(dict(action='list', character_id=owner or self.owner))
        self.assertEqual(result['previous_revision'], result['revision'])
        self.assertEqual(result['revision'], self.store.revision)
        return result['items']

    def rejected(self, body, errors=ValueError):
        before = self.store.db_path.read_bytes()
        revision = self.store.revision
        with self.assertRaises(errors):
            self.store.outfit_queue(body)
        self.assertEqual(self.store.db_path.read_bytes(), before)
        self.assertEqual(self.store.revision, revision)

    def past_document(self):
        digest = hashlib.sha256(self.store.data['_tracking_store'].encode()).hexdigest()
        return dict(schema='outfit-marks-1', store=digest, items=[
            dict(character_id=self.owner, media_id=mid, sha256=self.hashes[mid], kind=kind)
            for mid, kind in [(self.c, 'completed'), (self.loose, 'study')]])

    def past_file(self):
        path = self.store._wardrobe_file('past-outfits.json')
        path.parent.mkdir(exist_ok=True)
        return path

    def past(self):
        return self.store.outfit_queue(dict(action='list', character_id=self.owner))['past_outfits']

    def test_block_history_across_sources_and_versions(self):
        def history(owner=self.owner):
            return self.store.outfit_queue(dict(action='list', character_id=owner))['block_history']

        other = self.store.add_character('Second')['id']
        queued, = self.store.outfit_queue(self.request(self.b, self.a, sid=self.sid))['items']
        blocked = self.record_status(queued, 'blocked')
        self.store.outfit_queue(dict(self.request(self.c, sid=self.sid, expected=blocked['version']),
                                    instructions='Add a jacket'))
        before = self.store.db_path.read_bytes(), self.store.revision, self.store.tracking.export()
        doc = self.past_document()
        photo = dict(media_id=self.a, sha256=self.hashes[self.a])
        raw = b'\x89PNG\r\n\x1a\nfixture'
        digest = hashlib.sha256(raw).hexdigest()
        entry = dict(character_id=self.owner, title='Older study', stage='input', refs=[photo, dict(asset=digest)])
        doc.update(schema='outfit-blocks-1', items=[entry])
        path = self.past_file().with_name('blocked-outfits.json')
        path.write_text(json.dumps(doc), encoding='utf-8')
        asset = path.with_name('block-' + digest + '.png')
        asset.write_bytes(raw)
        old, live = history()
        self.assertEqual(old, entry)
        self.assertEqual([ref['media_id'] for ref in live['refs']], [self.b, self.a])
        self.assertEqual(live['version'], blocked['version'])
        self.assertEqual(history(other), [])
        self.assertEqual(self.store.blocked_outfit_preview(self.owner, digest), raw)
        with self.assertRaises(ValueError):
            self.store.blocked_outfit_preview(other, digest)
        asset.write_bytes(raw + b'!')
        with self.assertRaises(ValueError):
            self.store.blocked_outfit_preview(self.owner, digest)
        asset.write_bytes(raw)
        for bad in [dict(doc, store='0'*64), dict(doc, items=[dict(entry, refs=[dict(asset='../escape')])])]:
            path.write_text(json.dumps(bad), encoding='utf-8')
            self.assertEqual(history(), [live])
            with self.assertRaises(ValueError):
                self.store.blocked_outfit_preview(self.owner, digest)
        self.assertEqual(before, (self.store.db_path.read_bytes(), self.store.revision, self.store.tracking.export()))
        path.write_text(json.dumps(doc), encoding='utf-8')
        self.store.set_needs_replacement(self.a, True)
        self.assertIsNone(history()[0]['refs'][0])
        self.assertIsNone(history()[1]['refs'][1])

    def test_past_outfits_separate_owner_bound_read_only_and_reopen(self):
        other = self.store.add_character('Second')['id']
        mid = self.photo(other, 7)
        doc = self.past_document()
        second = dict(character_id=other, media_id=mid, sha256=self.hashes[mid], kind='study')
        doc['items'].append(second)
        before = self.store.db_path.read_bytes(), self.store.revision, self.store.tracking.export()
        self.assertEqual(self.past(), [])
        path = self.past_file()
        path.write_text(json.dumps(doc), encoding='utf-8')
        with patch.object(self.store, '_hash_file', side_effect=AssertionError('original hash')), \
             patch.object(self.store, 'media_path', side_effect=AssertionError('original read')):
            self.assertEqual(self.past(), doc['items'][:2])
            self.assertEqual(self.store.outfit_queue(dict(action='list', character_id=other))['past_outfits'], [second])
        self.assertEqual(self.rows(), [])
        self.assertNotIn('past_outfits', self.store.public_library())
        self.assertEqual(before, (self.store.db_path.read_bytes(), self.store.revision, self.store.tracking.export()))
        self.store = runtime['LibraryStore'](self.store.root)
        self.assertEqual(self.past(), doc['items'][:2])
        queued = self.store.outfit_queue(self.request(self.b, sid=self.sid))
        self.assertEqual(queued['past_outfits'], doc['items'][:2])
        row, = queued['items']
        self.assertEqual(row['media_ids'], [self.b])
        self.assertEqual([event['status'] for event in row['history']], ['queued'])
        result = self.store.outfit_queue(dict(action='cancel', character_id=self.owner, id=row['id'], expected=1))
        self.assertEqual(result['past_outfits'], doc['items'][:2])
        self.assertEqual(json.loads(path.read_bytes()), doc)

    def test_past_outfits_recheck_membership_digest_and_holds(self):
        doc = self.past_document()
        first, solo = doc['items']
        path = self.past_file()
        path.write_text(json.dumps(doc), encoding='utf-8')
        self.store.update_set(self.sid, add_media_ids=[self.loose])
        self.assertEqual(self.past(), [first, solo])
        self.store.update_set(self.sid, in_purgatory=True)
        self.assertEqual(self.past(), [])
        self.store.update_set(self.sid, in_purgatory=False)
        self.store.set_purgatory(self.loose, True)
        self.assertEqual(self.past(), [first])
        self.store.set_purgatory(self.loose, False)
        self.store.set_needs_replacement(self.c, True)
        self.assertEqual(self.past(), [solo])
        self.store.set_needs_replacement(self.c, False)
        self.store.update_set(self.sid, remove_media_ids=[self.loose])
        self.store.create_set(self.owner, 'Pending', [self.loose], under_review=True)
        self.assertEqual(self.past(), [first])
        self.store.media_item(self.c)['sha256'] = 'a'*64
        self.assertEqual(self.past(), [])

    def test_invalid_optional_file_never_changes_or_blocks_jobs(self):
        path = self.past_file()
        doc = self.past_document()
        first = doc['items'][0]
        row, = self.store.outfit_queue(self.request(self.a, sid=self.sid))['items']
        for bad in (dict(doc, store='0'*64), dict(doc, extra='unknown'),dict(doc, schema='other'),
                    dict(doc, items=[first, None]), dict(doc, items=[first]*4001),
                    dict(doc, items=[first, dict(first, kind='approved')]),
                    dict(doc, items=[first, dict(first, path='other')])):
            path.write_text(json.dumps(bad), encoding='utf-8')
            self.assertEqual(self.past(), [])
        for raw in (b'{', b'\xff', b'['*2000, b' '*1048577):
            path.write_bytes(raw)
            self.assertEqual(self.past(), [])
        alternate = path.with_name('other.json')
        alternate.write_text(json.dumps(doc), encoding='utf-8')
        got = self.store.outfit_queue(dict(action='list', character_id=self.owner, path=str(alternate)))
        self.assertEqual(got['past_outfits'], [])
        self.assertEqual(got['items'], [row])
        path.write_bytes(alternate.read_bytes())
        # Sandbox volumes may forbid creating links. Exercise both Windows metadata gates.
        real_stat = Path.lstat
        for links, attrs in [(2, 0), (1, 0x400)]:
            def attributes(p):
                st = real_stat(p)
                return SimpleNamespace(st_mode=st.st_mode, st_nlink=links, st_file_attributes=attrs,
                                       st_size=st.st_size) if p == path else st
            with patch.object(Path, 'lstat', attributes):
                self.assertEqual(self.past(), [])
        self.assertEqual(self.rows(), [row])

    def test_exact_ordered_subset_and_loose_photo_survive_reopen(self):
        self.assertEqual(self.rows(), [])
        revision = self.store.revision
        request = self.request(self.c, self.a, sid=self.sid)
        result = self.store.outfit_queue(request)
        self.assertEqual(result['previous_revision'], revision)
        self.assertNotEqual(result['revision'], revision)
        self.assertEqual(result['revision'], self.store.revision)
        item, = result['items']
        for key in ('character_id', 'set_id', 'media_ids', 'hashes'):
            self.assertEqual(item[key], request[key])
        self.assertEqual(item['status'], 'queued')
        self.assertIs(item['stale'], False)
        self.assertTrue(item['updated_at'])
        self.assertGreater(item['version'], 0)
        self.assertNotIn('_outfit_queue', self.store.public_library())
        self.assertIn(b'library._outfit_queue', self.store.tracking.export())
        self.store.outfit_queue(self.request(self.loose))
        self.store = runtime['LibraryStore'](self.store.root)
        items = self.rows()
        self.assertEqual(len(items), 2)
        self.assertIn(item, items)
        solo, = [row for row in items if row['set_id'] is None]
        self.assertEqual(solo['media_ids'], [self.loose])
        self.assertNotEqual(solo['id'], item['id'])

    def test_notes_are_versioned_private_and_follow_exact_request(self):
        request = self.request(self.c, self.a, sid=self.sid)
        first, = self.store.outfit_queue(request)['items']
        self.assertEqual(first['instructions'], '')
        old_receipt = self.stage_status(first, 'working')
        note = "Don't include the hat\n金色 🧥"
        changed = dict(request, expected=1, instructions=note.replace('\n', '\r\n'))
        result = self.store.outfit_queue(changed)
        self.assertEqual(result['instructions_limit'], 1000)
        item, = result['items']
        self.assertEqual((item['id'], item['version'], item['instructions']), (first['id'], 2, note))
        self.assertEqual(item['media_ids'], [self.c, self.a])
        self.assertNotIn('instructions', item['history'][-1])
        self.rejected(changed)
        self.rejected(old_receipt)
        for repeat in (request, changed):
            self.assertEqual(self.store.outfit_queue(dict(repeat, expected=2))['items'], [item])
        self.store = runtime['LibraryStore'](self.store.root)
        self.assertEqual(self.rows(), [item])
        self.assertNotIn("Don't include", json.dumps(self.store.public_library()))
        self.assertEqual(self.rows(self.store.add_character('Other')['id']), [])
        for status in ('working', 'review', 'completed'):
            item = self.record_status(item, status)
            self.assertEqual(item['instructions'], note)
            self.rejected(dict(request, expected=item['version'], instructions='oops'))

    def test_solo_note_limits_and_explicit_clear(self):
        request = self.request(self.loose)
        for bad in (None, 3, [], '🧥'*1001, '\x00', '\ud800'):
            self.rejected(dict(request, instructions=bad))
        item, = self.store.outfit_queue(dict(request, instructions='🧥'*1000))['items']
        self.assertEqual(item['instructions'], '🧥'*1000)
        revision = self.record_status(item, 'revision')
        self.store.outfit_queue(dict(request, expected=revision['version'], instructions=''))
        self.store = runtime['LibraryStore'](self.store.root)
        current, = self.rows()
        self.assertEqual((current['instructions'], current['version'], current['status']), ('', 3, 'queued'))

    def test_revision_cannot_edit_while_sibling_is_under_review(self):
        request = dict(self.request(self.loose), instructions='No hat')
        item, = self.store.outfit_queue(request)['items']
        blocked = self.record_status(item, 'blocked')
        review = self.record_status(blocked, 'review', 'A')
        latest, = self.store.outfit_queue(self.stage_status(review, 'revision', 'B'))['items']
        self.assertEqual(latest['status'], 'review')
        self.rejected(dict(request, expected=latest['version'], instructions='Changed'))

    def test_repeat_edit_cancel_and_requeue_keep_one_history(self):
        request = self.request(self.a, sid=self.sid)
        first, = self.store.outfit_queue(request)['items']
        self.rejected(request)
        repeated = self.store.outfit_queue(dict(request, expected=first['version']))
        self.assertEqual(repeated['items'], [first])
        self.assertEqual(repeated['revision'], repeated['previous_revision'])
        edit = self.request(self.b, self.c, sid=self.sid, expected=first['version'])
        changed, = self.store.outfit_queue(edit)['items']
        self.assertEqual(changed['id'], first['id'])
        self.assertEqual(changed['media_ids'], [self.b, self.c])
        self.assertGreater(changed['version'], first['version'])
        self.rejected(dict(request, expected=first['version']))
        cancel = dict(action='cancel', character_id=self.owner, id=first['id'], expected=first['version'])
        self.rejected(cancel)
        cancelled, = self.store.outfit_queue(dict(cancel, expected=changed['version']))['items']
        self.assertEqual(cancelled['status'], 'cancelled')
        self.rejected(dict(cancel, expected=cancelled['version']))
        again, = self.store.outfit_queue(dict(request, expected=cancelled['version']))['items']
        self.assertEqual((again['id'], again['status']), (first['id'], 'queued'))
        self.store = runtime['LibraryStore'](self.store.root)
        saved, = self.rows()
        self.assertEqual(saved, again)
        history = [(event['status'], event['media_ids']) for event in saved['history']]
        self.assertEqual(history, [('queued', [self.a]), ('queued', [self.b, self.c]),
                                   ('cancelled', [self.b, self.c]), ('queued', [self.a])])
        self.assertTrue(all(event['at'] for event in saved['history']))

    def test_only_queued_requests_can_be_cancelled_and_revision_can_be_edited(self):
        entry, = self.store.outfit_queue(self.request(self.a, sid=self.sid))['items']
        event, = self.store.data['_outfit_queue'].values()
        edit = self.request(self.b, sid=self.sid, expected=entry['version'])
        cancel = dict(action='cancel', character_id=self.owner, id=entry['id'], expected=entry['version'])
        for status in ('working', 'blocked', 'review', 'completed', 'revision'):
            with self.subTest(status=status):
                event['status'] = status
                self.rejected(cancel)
                if status != 'revision':
                    self.rejected(edit)
        revised, = self.store.outfit_queue(edit)['items']
        self.assertEqual((revised['id'], revised['media_ids']), (entry['id'], [self.b]))

    def test_owner_isolation_applies_to_sources_listing_and_cancellation(self):
        other = self.store.add_character('Other')['id']
        foreign = self.photo(other, 5)
        self.rejected(self.request(foreign))
        self.rejected(dict(self.request(self.a, sid=self.sid), character_id=other))
        item, = self.store.outfit_queue(self.request(self.loose))['items']
        self.assertEqual(self.rows(other), [])
        self.rejected(dict(action='cancel', character_id=other, id=item['id'], expected=item['version']))
        result = self.store.outfit_queue(dict(self.request(foreign), character_id=other))
        self.assertEqual([row['media_ids'] for row in result['items']], [[foreign]])
        self.assertEqual(self.rows(), [item])

    def test_bad_membership_hashes_and_actions_leave_queue_empty(self):
        valid = self.request(self.a, sid=self.sid)
        for body in (self.request(self.a), self.request(sid=self.sid), self.request(self.a, self.a, sid=self.sid),
                     self.request(self.a, self.loose, sid=self.sid), self.request(self.loose, self.a),
                     dict(valid, hashes={}), dict(valid, hashes={self.a: 'x'}),
                     dict(valid, hashes={self.a: self.hashes[self.b]}), dict(valid, hashes=self.hashes),
                     dict(valid, expected=False), dict(valid, action='generate')):
            with self.subTest(body=body):
                self.rejected(body)
        self.assertEqual(self.rows(), [])

    def test_missing_or_replaced_original_rejects_the_whole_selection(self):
        request = self.request(self.a, self.b, sid=self.sid)
        path, _ = self.store.media_path(self.b)
        path.write_bytes(self.store.media_path(self.c)[0].read_bytes())
        self.rejected(request)
        path.unlink()
        self.rejected(request, (ValueError, OSError))
        self.assertEqual(self.rows(), [])

    def test_solo_photo_joining_a_set_keeps_the_old_request_visibly_stale(self):
        solo, = self.store.outfit_queue(self.request(self.loose))['items']
        self.store.update_set(self.sid, add_media_ids=[self.loose])
        stale, = self.rows()
        self.assertEqual((stale['id'], stale['status'], stale['set_id']), (solo['id'], 'queued', None))
        self.assertIs(stale['stale'], True)
        self.rejected(self.request(self.loose, expected=solo['version']))
        cancelled, = self.store.outfit_queue(dict(action='cancel', character_id=self.owner,
                                                  id=solo['id'], expected=solo['version']))['items']
        self.assertEqual(cancelled['status'], 'cancelled')

    def test_held_photo_or_set_stops_new_work_and_marks_existing_choice_stale(self):
        request = self.request(self.a, sid=self.sid)
        self.store.set_purgatory(self.a, True)
        self.rejected(request)
        self.store.set_purgatory(self.a, False)
        self.store.outfit_queue(request)
        self.store.update_set(self.sid, in_purgatory=True)
        item, = self.rows()
        self.assertIs(item['stale'], True)
        self.rejected(self.request(self.b, sid=self.sid, expected=item['version']))

    def test_review_membership_prevents_standalone_requests(self):
        self.store.create_set(self.owner, 'Unconfirmed', [self.loose], under_review=True)
        self.assertTrue(self.store.media_item(self.loose)['in_all'])
        self.rejected(self.request(self.loose))

    def test_failed_write_rolls_back_and_interrupted_tracking_replays_once(self):
        request = self.request(self.b, sid=self.sid)
        with patch.object(self.store, '_write_atomic', side_effect=OSError('temporary failure')):
            self.rejected(request, OSError)
        self.assertEqual(self.rows(), [])
        with patch.object(self.store.tracking, 'ingest', side_effect=OSError('ledger busy')):
            saved = self.store.outfit_queue(request)['items']
        pending = self.store.data['_tracking_pending']
        event, = [e for e in pending if e['kind'] == 'library._outfit_queue']
        for _ in range(2):
            self.store = runtime['LibraryStore'](self.store.root)
            self.assertEqual(self.rows(), saved)
            self.assertEqual(self.store.tracking.export().count(event['id'].encode()), 1)

    def test_restore_keeps_exact_snapshot_and_later_decision_evidence(self):
        first = self.store.outfit_queue(self.request(self.b, self.a, sid=self.sid))['items']
        cp = self.store.create_checkpoint({})
        self.store.outfit_queue(self.request(self.c, sid=self.sid, expected=first[0]['version']))
        change, = [e for e in self.store.data['_tracking_pending'] if e['kind'] == 'library._outfit_queue']
        self.store.checkpoint_restore(self.store.checkpoint_preview(cp))
        self.store = runtime['LibraryStore'](self.store.root)
        self.assertEqual(self.rows(), first)
        self.assertIn(change['id'].encode(), self.store.tracking.export())

    def test_post_requires_local_origin_and_wardrobe_header(self):
        handler = object.__new__(runtime['MediaHandler'])
        handler.server = SimpleNamespace(store=self.store, server_port=8765)
        handler.path = '/api/wardrobe/queue'
        raw = json.dumps(self.request(self.loose)).encode()
        local = dict(Host='127.0.0.1:8765', Origin='http://127.0.0.1:8765')
        protected = {**local, 'X-Library-Wardrobe': '1'}
        for headers, expected in ((local, 403), (dict(protected, Origin='https://novelai.net'), 403),
                                  ({**protected, 'Sec-Fetch-Site': 'cross-site'}, 403), (protected, 200)):
            with self.subTest(headers=headers):
                handler.headers = {**headers, 'Content-Length': str(len(raw))}
                handler.rfile = io.BytesIO(raw)
                responses = []
                handler._send_json = lambda status, value: responses.append((status, value))
                handler.do_POST()
                (status, body), = responses
                self.assertEqual(status, expected, body)
                self.assertEqual(self.rows(), [] if expected == 403 else body['items'])
        self.assertEqual(self.rows()[0]['media_ids'], [self.loose])

    def stage_status(self, source, status, variant='original', **changes):
        store = hashlib.sha256(self.store.data['_tracking_store'].encode()).hexdigest()
        report = {key: source[key] for key in ('character_id', 'set_id', 'media_ids', 'hashes')}
        report.update(schema=1, store=store, id=source.get('id'), expected=source.get('version', 0),
                      status=status, variant=variant, attempt=hashlib.sha256(variant.encode()).hexdigest(),
                      evidence=hashlib.sha256(f'{variant}-{status}'.encode()).hexdigest(),
                      output='a'*64 if status in ('review', 'completed') else None,
                      approval='b'*64 if status == 'completed' else None,
                      completion='c'*64 if status == 'completed' else None)
        report.update(changes)
        path = self.store._wardrobe_file('outfit-status.json')
        path.parent.mkdir(exist_ok=True)
        raw = json.dumps(report, indent=2).encode()
        path.write_bytes(raw)
        return dict(action='record', character_id=self.owner, digest=hashlib.sha256(raw).hexdigest())

    def record_status(self, source, status, variant='original'):
        body = self.stage_status(source, status, variant)
        item, = self.store.outfit_queue(body)['items']
        if 'id' in source:
            self.assertEqual(item['id'], source['id'])
        self.assertEqual(item['version'], source.get('version', 0) + 1)
        self.assertEqual(item['status'], status)
        self.assertEqual(item['media_ids'], source['media_ids'])
        return item

    def test_record_working_review_and_completion_requires_output_and_both_receipts(self):
        queued, = self.store.outfit_queue(self.request(self.b, self.a, sid=self.sid))['items']
        working = self.record_status(queued, 'working')
        self.rejected(self.stage_status(working, 'review', output=None))
        review = self.record_status(working, 'review')
        for missing in ('output', 'approval', 'completion'):
            with self.subTest(missing=missing):
                self.rejected(self.stage_status(review, 'completed', **{missing: None}))
        self.rejected(self.stage_status(review, 'completed', output='d'*64))
        completed = self.record_status(review, 'completed')
        self.store = runtime['LibraryStore'](self.store.root)
        self.assertEqual(self.rows(), [completed])
        self.assertEqual([row['status'] for row in completed['history']],
                         ['queued', 'working', 'review', 'completed'])

    def test_record_is_bound_to_file_store_job_order_and_version(self):
        queued, = self.store.outfit_queue(self.request(self.b, self.a, sid=self.sid))['items']
        body = self.stage_status(queued, 'working')
        self.rejected(dict(body, digest='d'*64))
        self.rejected(dict(action='blocked', character_id=self.owner, id=queued['id'], expected=queued['version']))
        for changes in (dict(id='f'*32), dict(store='d'*64), dict(media_ids=[self.a, self.b]),
                        dict(expected=0), dict(attempt='bad'), dict(evidence=None)):
            with self.subTest(changes=changes):
                self.rejected(self.stage_status(queued, 'working', **changes))
        self.assertEqual(self.rows(), [queued])
        working = self.record_status(queued, 'working')
        self.rejected(self.stage_status(queued, 'review'))
        self.assertEqual(self.rows(), [working])
        body = self.stage_status(working, 'review')
        self.store.media_path(self.a)[0].write_bytes(self.store.media_path(self.c)[0].read_bytes())
        self.rejected(body)

    def test_historical_review_needs_current_sources_and_cannot_replace_an_existing_row(self):
        source = self.request(self.c, self.a, sid=self.sid)
        self.rejected(self.stage_status(source, 'review', 'A'))
        self.rejected(self.stage_status(source, 'review', hashes={self.c: self.hashes[self.b],
                                                                  self.a: self.hashes[self.a]}))
        self.rejected(self.stage_status(source, 'review', expected=1))
        self.assertEqual(self.rows(), [])
        review = self.record_status(source, 'review')
        self.assertTrue(review['id'])
        self.rejected(self.stage_status(source, 'review'))
        self.rejected(self.stage_status(self.request(self.b, sid=self.sid), 'review'))
        self.assertEqual(self.rows(), [review])

    def test_blocked_set_requeues_only_a_changed_design_and_preserves_history(self):
        request = dict(self.request(self.c, self.a, sid=self.sid), instructions='Keep the hat')
        first, = self.store.outfit_queue(request)['items']
        working = self.record_status(first, 'working')
        blocked = self.record_status(working, 'blocked')
        before = json.loads(json.dumps(self.store.data['_outfit_queue']))
        edit = dict(request, expected=blocked['version'])
        for note in ('', '  \n', 'Keep the hat', ' KEEP   THE HAT  ', 'x'*1001):
            self.rejected(dict(edit, instructions=note))
        self.rejected(self.request(self.a, sid=self.sid, expected=blocked['version']))
        revised = dict(edit, instructions='Replace the hat with a scarf')
        item, = self.store.outfit_queue(revised)['items']
        self.assertTrue(blocked['change_required'])
        self.assertEqual((item['id'], item['version'], item['status']), (first['id'], 4, 'queued'))
        self.assertEqual(item['history'][:-1], blocked['history'])
        self.assertEqual(item['media_ids'], first['media_ids'])
        self.assertEqual(item['instructions'], revised['instructions'])
        self.rejected(revised)
        self.rejected(self.stage_status(item, 'working'))
        for note in ('', request['instructions']):
            self.rejected(dict(edit, expected=4, instructions=note))
        self.store = runtime['LibraryStore'](self.store.root)
        self.assertEqual(self.rows(), [item])
        self.assertTrue(all(self.store.data['_outfit_queue'][k] == v for k, v in before.items()))
        self.assertNotIn(revised['instructions'], json.dumps(self.store.public_library()))
        working = self.record_status(item, 'working', 'change')
        self.rejected(dict(revised, expected=working['version'], instructions='Add a jacket'))
        review = self.record_status(working, 'review', 'change')
        self.assertEqual(review['instructions'], revised['instructions'])
        self.assertEqual(review['history'][2]['status'], 'blocked')

    def test_blocked_solo_requires_new_instructions_even_after_cancel_or_second_block(self):
        request = self.request(self.loose)
        item, = self.store.outfit_queue(request)['items']
        blocked = self.record_status(item, 'blocked')
        request.update(instructions='Add sleeves', expected=blocked['version'])
        queued, = self.store.outfit_queue(request)['items']
        cancelled, = self.store.outfit_queue(dict(action='cancel', character_id=self.owner,
                                                   id=item['id'], expected=queued['version']))['items']
        self.rejected(self.request(self.loose, expected=cancelled['version']))
        queued, = self.store.outfit_queue(dict(request, expected=cancelled['version']))['items']
        blocked = self.record_status(queued, 'blocked', 'change')
        self.rejected(dict(request, expected=blocked['version']))
        changed = dict(request, instructions='Wear a coat', expected=blocked['version'])
        with patch.object(self.store, '_hash_file', return_value='f'*64):
            self.rejected(changed)
        current, = self.store.outfit_queue(changed)['items']
        self.assertEqual(current['status'], 'queued')
        self.assertEqual([e['status'] for e in current['history']].count('blocked'), 2)

    def test_blocked_change_does_not_unlock_sibling_under_review(self):
        queued, = self.store.outfit_queue(self.request(self.loose))['items']
        blocked = self.record_status(queued, 'blocked')
        review = self.record_status(blocked, 'review', 'A')
        latest, = self.store.outfit_queue(self.stage_status(review, 'blocked', 'change'))['items']
        self.assertEqual(latest['status'], 'review')
        self.rejected(dict(self.request(self.loose, expected=latest['version']), instructions='Add sleeves'))

    def test_blocked_original_is_retained_when_studio_reports_variant_a(self):
        queued, = self.store.outfit_queue(self.request(self.loose))['items']
        self.rejected(self.stage_status(queued, 'review', 'A'))
        blocked = self.record_status(queued, 'blocked')
        self.rejected(self.request(self.loose, expected=blocked['version']))
        review = self.record_status(blocked, 'review', 'A')
        self.assertEqual([row['status'] for row in review['history']], ['queued', 'blocked', 'review'])
        self.assertEqual([row['variant'] for row in review['history'][-2:]], ['original', 'A'])
        other = self.store.outfit_queue(self.stage_status(review, 'blocked', 'B'))['items'][0]
        self.assertEqual(other['status'], 'review')
        self.assertEqual(other['history'][-1]['status'], 'blocked')
        self.assertEqual(other['history'][-1]['variant'], 'B')
        self.rejected(dict(self.request(self.loose, expected=other['version']), instructions='Add sleeves'))
        self.rejected(self.stage_status(other, 'review', 'B'))
        self.record_status(other, 'completed', 'A')
