"""Local wardrobe data, recovery and stale editor checks."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import runpy

runtime = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'runtime-src' / 'companion-runtime.pyw'))


class OutfitReviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = store = runtime['LibraryStore'](Path(folder.name))
        self.owner = store.add_character('Example')['id']
        store._queue_image_thumbnail = lambda *a: None
        self.media = [store.import_bytes(bytes([i]), str(i)+'.png', self.owner, [], {}, 'image/png')[0] for i in range(4)]
        self.group = store.create_set(self.owner, 'Keep name', [m['id'] for m in self.media[:2]])
        self.other = store.create_set(self.owner, 'Other', [m['id'] for m in self.media[2:]])

    def report(self):
        s = self.store
        store = hashlib.sha256(s.data['_tracking_store'].encode()).hexdigest()
        items = []
        for i, group in enumerate([self.group, self.other]):
            views = []
            for mid in group['media_ids']:
                source = dict(store=store, owner=self.owner, sid=group['id'], mid=mid, sha=s.media_item(mid)['sha256'])
                views.append(dict(source=source, role='alternate' if views else 'primary', state='eligible',
                                  observations={'shape':'continuous'}))
            items.append(dict(code='sample'+str(i), state='review', primary=views[0]['source'],
                              type='dress', colors={'main':'black'}, views=views))
        return dict(schema=1, checkedOn=runtime['date'].today().isoformat(), policy='c'*64, items=items,
                    automatic=False, writingEligible=False, snapshot=s._hash_file(s.db_path))

    def request(self):
        review = self.store.wardrobe_drafts(self.report())
        request = dict(token=review['token'], index=0, view=0, decision='approve',
                       standard=review['items'][0]['standard'])
        self.store.wardrobe_preview(request)
        return request

    def test_search_only_indexes_current_saved_outfit_terms(self):
        store = self.store
        body = self.request()
        self.assertEqual(store.wardrobe_search()['items'], [])
        store.decide_outfit(dict(body, standard='Velvet ribbon.'))
        index = store.wardrobe_search()
        item, = index['items']
        self.assertEqual(index['revision'], store.revision)
        self.assertEqual((item['owner'], item['sid']), (self.owner, self.group['id']))
        self.assertTrue({'black', 'dress', 'velvet'}.issubset(item['words']))
        store.undo_last(store.undo_history()['entries'][0]['id'])
        self.assertEqual(store.wardrobe_search()['items'], [])

        saved = store.wardrobe(dict(owner=self.owner, sid=self.group['id'], title='Event',
            colors=['Green'], kind='Coat', detail='Collar', quick='Wool', notes='PrivateMarker'))['item']
        store.wardrobe(dict(saved, kind='Jacket', colors=['Blue']))
        snapshot = store.db_path.read_bytes()
        record = store.data['_wardrobe'][saved['id']]
        record['tags'] = ['Rainwear']
        index = store.wardrobe_search()
        self.assertEqual(index['items'][0]['words'], ['blue','collar','event','jacket','rainwear','wool'])
        self.assertEqual(store.db_path.read_bytes(), snapshot)
        self.assertNotIn('_wardrobe', store.public_library())
        record['owner'] = 'different'
        self.assertEqual(store.wardrobe_search()['items'], [])
        record['owner'] = self.owner
        record['sid'] = 'removed'
        self.assertEqual(store.wardrobe_search()['items'], [])
        record['sid'] = self.other['id']
        next(s for s in store.data['sets'] if s['id']==self.other['id'])['in_purgatory'] = True
        self.assertEqual(store.wardrobe_search()['items'], [])

    def test_holds_and_skip_never_write_or_read_alternate(self):
        report = self.report()
        original = self.store.db_path.read_bytes()
        report['items'][0]['views'][1]['state'] = 'held'
        report['items'][1]['state'] = 'hold'
        review = self.store.wardrobe_drafts(report)
        draft, = review['items']
        self.assertEqual(len(draft['sources']), 1)
        self.assertEqual(review['omitted'], 1)
        request = dict(token=review['token'], index=0, view=1, standard='x')
        with self.assertRaises(ValueError):
            self.store.wardrobe_preview(request)
        with self.assertRaises(ValueError):
            self.store.decide_outfit(dict(request, decision='approve'))
        self.store.decide_outfit(dict(request, decision='skip'))
        with self.assertRaises(ValueError):
            self.store.wardrobe_preview(dict(request, view=0))
        self.assertEqual(self.store.db_path.read_bytes(), original)

    def test_stale_foreign_duplicate_and_conflicting_references(self):
        for key in ['store', 'sid', 'owner', 'mid', 'sha']:
            with self.subTest(key):
                r = self.report()
                r['items'][0]['views'][1]['source'][key] = 'other'
                with self.assertRaises(ValueError):
                    self.store.wardrobe_drafts(r)
        for key, value in [('checkedOn','2000-01-01'), ('snapshot','x'), ('automatic',True), ('writingEligible',True)]:
            with self.assertRaises(ValueError):
                self.store.wardrobe_drafts(dict(self.report(), **{key:value}))
        r = self.report()
        r['items'] *= 2
        with self.assertRaises(ValueError):
            self.store.wardrobe_drafts(r)
        request = self.request()
        path = self.store.media_path(self.media[1]['id'])[0]
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.store.wardrobe_preview(dict(request, view=1))
        with self.assertRaises(ValueError):
            self.store.decide_outfit(request)
        self.assertNotIn('_wardrobe', self.store.data)

    def test_new_outfit_journal_reopen_recovery_and_undo(self):
        store = self.store
        request = self.request()
        expected = 'Example wears a black dress.'
        self.assertEqual(request['standard'], expected)
        edited = 'Example wears a short black dress.'
        saved = store.decide_outfit(dict(request, standard=edited))['item']
        with self.assertRaises(ValueError):
            store.decide_outfit(request)
        self.assertEqual(saved['title'], self.group['name'])
        self.assertEqual(saved['outfit_review']['suggested'], expected)
        self.assertEqual(saved['standard'], edited)
        self.assertEqual([p['mid'] for p in saved['photos']], self.group['media_ids'])
        self.assertNotIn('_wardrobe', store.public_library())
        self.assertNotIn('undo_history', store.public_library())
        self.assertIn(b'library._wardrobe', store.tracking.export())
        self.assertIn(b'decide_outfit', store.tracking.export())
        store = runtime['LibraryStore'](store.root)
        self.assertEqual(store.wardrobe({}, opening=True)['items'], [saved])
        snapshot = store.create_checkpoint({'include_media':True})
        store.undo_last(store.undo_history()['entries'][0]['id'])
        self.assertEqual(store.wardrobe({}, opening=True)['items'], [])
        self.assertIn(b'_undo_outfit', store.tracking.export())
        store.checkpoint_restore(store.checkpoint_preview({'id':snapshot['id']}))
        self.assertEqual(store.wardrobe({}, opening=True)['items'], [saved])

    def test_manual_content_survives_and_new_edits_block_both_actions(self):
        store = self.store
        original = store.wardrobe(dict(sid=self.group['id'], owner=self.owner, title='Custom', kind='Gown',
                                       quick='Short', detail='Long', notes='Manual note', favorite=True,
                                       colors=['Gray'], status='used'))['item']
        pending = self.request()
        row = store.decide_outfit(pending)['item']
        for key in original.keys()-{'standard','version'}:
            self.assertEqual(row[key], original[key], key)
        store.undo_last(store.undo_history()['entries'][0]['id'])
        restored, = store.wardrobe({}, opening=True)['items']
        self.assertEqual({**restored,'version':1}, original)
        pending = self.request()
        new = store.wardrobe(dict(restored, quick='Newer edit'))['item']
        with self.assertRaises(ValueError):
            store.decide_outfit(pending)
        approved = store.decide_outfit(self.request())['item']
        self.assertEqual(approved['quick'], new['quick'])
        stale = store.undo_history()['entries'][0]['id']
        manual = store.wardrobe(dict(approved, standard='Newest text'))['item']
        with self.assertRaises(ValueError):
            store.undo_last(stale)
        self.assertEqual(store.wardrobe({}, opening=True)['items'], [manual])
        self.assertEqual(self.store.wardrobe_drafts(self.report())['omitted'], 1)

    def test_manual_update_does_not_strand_unrelated_undo(self):
        s = self.store
        pending = self.request()
        s.decide_outfit(pending)
        previous = s.undo_history()['entries'][0]['id']
        second = dict(pending, index=1)
        s.wardrobe_preview(second)
        approved = s.decide_outfit(second)['item']
        stale = s.undo_history()['entries'][0]['id']
        edited = s.wardrobe(dict(approved, standard='Handwritten update'))['item']
        reopened = runtime['LibraryStore'](s.root)
        with self.assertRaises(ValueError):
            reopened.undo_last(stale)
        self.assertEqual(reopened.undo_history()['entries'][0]['id'], previous)
        reopened.undo_last(previous)
        self.assertEqual(reopened.wardrobe({}, opening=True)['items'], [edited])

    def test_source_exclusions_during_review(self):
        store = self.store
        request = self.request()
        photo = store.media_item(self.media[1]['id'])
        for key in ['reference_old','needs_replacement','flagged_for_removal','in_review','in_purgatory']:
            with self.subTest(key):
                before = photo.get(key)
                photo[key] = True
                with self.assertRaises(ValueError):
                    store.wardrobe_preview(dict(request, view=1))
                with self.assertRaises(ValueError):
                    store.decide_outfit(request)
                photo[key] = before
        photo.setdefault('source', {})['organizer_pending'] = True
        with self.assertRaises(ValueError):
            store.decide_outfit(request)
        del photo['source']['organizer_pending']
        store.set_item(self.group['id'])['media_ids'].remove(photo['id'])
        with self.assertRaises(ValueError):
            store.decide_outfit(request)
        self.assertNotIn('_wardrobe', store.data)

    def test_corrected_labels_only_affect_new_outfits_and_queue_advances(self):
        store = self.store
        request = self.request()
        with self.assertRaises(ValueError):
            store.decide_outfit(dict(request, standard='   '))
        saved = store.decide_outfit(dict(request, kind='Gown', colors=['Blue'],
                                           standard='Example wears a blue gown.'))['item']
        self.assertEqual((saved['kind'], saved['colors']), ('Gown', ['Blue']))
        self.assertEqual(saved['outfit_review']['kind'], 'Dress')
        self.assertEqual(saved['outfit_review']['colors'], ['Black'])
        store.wardrobe_preview(dict(request, index=1))
        store.decide_outfit(dict(request, index=1, decision='skip'))
        self.assertEqual(len(store.undo_history()['entries']), 1)
        self.assertEqual(store.wardrobe({}, opening=True)['items'], [saved])

    def test_abstentions_are_not_replaced_with_guesses(self):
        report = self.report()
        first, other = report['items']
        first['views'][1]['observations'] = {'skip':'not enough evidence'}
        first.update(type=None, colors={'main':None}, details=['Separate upper and lower fabric.'])
        other['views'][0]['observations'] = {'skip':'no signal'}
        draft, = self.store.wardrobe_drafts(report)['items']
        self.assertEqual(len(draft['sources']), 1)
        self.assertEqual(draft['kind'], 'Outfit')
        self.assertEqual(draft['colors'], [])
        self.assertNotIn('dress', draft['standard'])

    def test_save_failure_rolls_back_and_outbox_replays(self):
        from unittest.mock import patch
        store = self.store
        request = self.request()
        with patch.object(store, '_write_atomic', side_effect=OSError('full')):
            with self.assertRaises(OSError):
                store.decide_outfit(request)
        self.assertNotIn('_wardrobe', store.data)
        self.assertFalse(store.undo_history()['entries'])
        with patch.object(store.tracking, 'ingest', side_effect=OSError('busy')):
            saved = store.decide_outfit(request)['item']
        reopened = runtime['LibraryStore'](store.root)
        self.assertEqual(reopened.wardrobe({}, opening=True)['items'], [saved])
        self.assertIn(b'decide_outfit', reopened.tracking.export())


class WardrobeTests(unittest.TestCase):
    def test_private_import_edit_and_full_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            store = runtime['LibraryStore'](Path(temp))
            owner = store.add_character('Example')['id']
            folder = store.root / 'media' / '.wardrobe'
            folder.mkdir(parents=True)
            image = b'opaque fixture'
            digest = hashlib.sha256(image).hexdigest()
            source = folder / (digest + '.png')
            source.write_bytes(image)
            row = dict(id='a'*32, owner=owner, photos=[dict(asset=digest, label='Model')],
                       title='Example', kind='Top', standard='Original')
            pack = folder / 'catalog.json'
            meta = dict(schema=1, store='other library', items=[row])
            pack.write_text(json.dumps(meta))
            with self.assertRaises(ValueError):
                store.wardrobe({}, opening=True)
            self.assertNotIn('_wardrobe', store.data)
            meta['store'] = hashlib.sha256(store.data['_tracking_store'].encode()).hexdigest()
            pack.write_text(json.dumps(meta))
            saved, = store.wardrobe({}, opening=True)['items']
            self.assertNotIn('_wardrobe', store.public_library())
            result = store.wardrobe(dict(saved, notes='Scene 2', favorite=True, standard='Edited'))
            self.assertEqual(result['item']['original']['standard'], 'Original')
            with self.assertRaises(ValueError):
                store.wardrobe(saved)
            fresh, = store.wardrobe({}, opening=True)['items']
            self.assertTrue(fresh['favorite'])
            self.assertEqual(fresh['notes'], 'Scene 2')
            self.assertEqual(fresh['standard'], 'Edited')
            backup = store.create_checkpoint({'include_media':True})
            self.assertIn('media/.wardrobe/' + source.name, backup['manifest']['files'])
            store.wardrobe(dict(fresh, notes='Changed'))
            source.unlink()
            preview = store.checkpoint_preview({'id':backup['id']})
            store.checkpoint_restore(preview)
            self.assertEqual(store.wardrobe_asset(digest).read_bytes(), image)
            self.assertEqual(store.wardrobe({}, opening=True)['items'][0]['notes'], 'Scene 2')
