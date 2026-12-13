import unittest
import test_runtime_stability as fixtures


class LibraryActionsTests(unittest.TestCase):
    setUp = fixtures.RuntimeStabilityTests.setUp
    tearDown = fixtures.RuntimeStabilityTests.tearDown
    import_image = fixtures.RuntimeStabilityTests.import_image
    post = fixtures.RuntimeStabilityTests.post

    def group(self, name, *photos):
        ids = [m['id'] for m in photos]
        return self.store.create_set(self.character['id'], name, ids, ids[0], cover_source='manual')

    def undo(self):
        self.store.undo_last(self.store.data['undo_history'][-1]['id'])

    def reviewed(self, group):
        self.store.mark_reviewed(dict(id=group['id'], members=list(group['media_ids']), reviewed=True))

    def test_review_additions_and_batched_review_are_atomic(self):
        a,b,c,d,e,f = map(self.import_image,range(6))
        one = self.group('One',a,b)
        two = self.group('Two',c,d)
        self.reviewed(one)
        for photo in (e,f):
            self.store.update_set(one['id'], add_media_ids=[photo['id']])
        self.assertEqual(one['review_new_ids'],[e['id'],f['id']])
        self.store = type(self.store)(self.store.root)
        self.assertFalse(self.store.set_item(one['id'])['reviewed'])
        self.assertEqual(self.store.set_item(one['id'])['review_new_ids'],[e['id'],f['id']])
        groups=[dict(id=g['id'],members=g['media_ids']) for g in (one,two)]
        body=dict(groups=groups,character_id=self.character['id'],reviewed=True,partial=True)
        with self.assertRaises(ValueError):
            self.store.mark_reviewed(dict(body,groups=[groups[0],dict(groups[1],members=[])]))
        self.assertFalse(self.store.set_item(one['id'])['reviewed'])
        before=self.store.public_library_bytes()
        self.assertIs(before,self.store.public_library_bytes())
        patch=self.store.mark_reviewed(body)
        self.assertEqual(patch['revision'],self.store.revision)
        self.assertTrue(all(g['reviewed'] and 'review_new_ids' not in g for g in patch['sets']))
        self.assertNotEqual(before,self.store.public_library_bytes())

    def test_review_survives_reorder_but_new_photo_reopens_set(self):
        a, b, c = map(self.import_image, range(3))
        g = self.group('First', a, b)
        self.reviewed(g)
        self.store.update_set(g['id'], media_ids=[b['id'], a['id']])
        self.assertTrue(g['reviewed'])
        old = list(g['media_ids'])
        self.store.update_set(g['id'], add_media_ids=[c['id']])
        self.assertFalse(g['reviewed'])
        with self.assertRaises(ValueError):
            self.store.mark_reviewed(dict(id=g['id'], members=old, reviewed=True))

    def test_keep_all_files_and_placement(self):
        a, b = map(self.import_image, range(2))
        g = self.group('First', a, b)
        self.store.set_categories(a['id'], [], in_all=True)
        op = dict(action='delete', source=g['id'])
        preview = self.store.set_operation(op)
        self.assertEqual(preview['eligible'], [b['id']])
        self.assertTrue(self.store.set_item(g['id']))
        self.store.set_operation(dict(op, token=preview['token']))
        self.assertTrue(self.store.media_item(a['id'])['in_all'])
        self.assertFalse(self.store.media_item(b['id'])['in_all'])
        self.assertFalse(self.store.set_item(g['id']))
        self.undo()
        self.assertEqual(self.store.set_item(g['id'])['media_ids'], g['media_ids'])

    def test_delete_protects_main_and_held_and_undo_survives_restart(self):
        a, b, c = map(self.import_image, range(3))
        g = self.group('First', a, b, c)
        c['in_review'] = True
        self.store.save()
        op = dict(action='delete', source=g['id'], delete_photos=True)
        old = self.store.set_operation(op)
        self.store.set_categories(a['id'], [], in_all=True)
        with self.assertRaises(ValueError):
            self.store.set_operation(dict(op, token=old['token']))
        preview = self.store.set_operation(op)
        self.assertEqual(preview['eligible'], [b['id']])
        self.store.set_operation(dict(op, token=preview['token']))
        self.assertTrue(self.store.media_item(a['id']))
        self.assertTrue(self.store.media_item(c['id']))
        self.assertFalse(self.store.media_item(b['id']))
        self.assertTrue((self.store.root / b['stored_rel']).is_file())
        self.assertGreater(self.store.storage_overview()['sizes']['retained'], 0)
        reopened = fixtures.RUNTIME['LibraryStore'](self.store.root)
        reopened.undo_last(reopened.data['undo_history'][-1]['id'])
        self.assertEqual(reopened.media_item(b['id'])['sha256'], b['sha256'])
        self.assertEqual(reopened.set_item(g['id'])['media_ids'], g['media_ids'])

    def test_merge_and_undo(self):
        a, b, c = map(self.import_image, range(3))
        keep, other = self.group('First', a), self.group('Second', b, c)
        self.reviewed(keep)
        self.store.update_set(other['id'], notes='extra', favorite=True)
        op = dict(action='merge', source=other['id'], target=keep['id'])
        preview = self.store.set_operation(op)
        self.assertEqual(preview['members'], 3)
        self.store.set_operation(dict(op, token=preview['token']))
        self.assertEqual(keep['media_ids'], [a['id'], b['id'], c['id']])
        self.assertIn('Second', keep['aliases'])
        self.assertTrue(keep['favorite'])
        self.assertEqual(keep['notes'], 'extra')
        self.assertEqual(keep['cover_media_id'], a['id'])
        self.assertFalse(keep['reviewed'])
        self.assertFalse(self.store.set_item(other['id']))
        self.undo()
        self.assertTrue(self.store.set_item(keep['id'])['reviewed'])
        self.assertEqual(self.store.set_item(keep['id'])['media_ids'], [a['id']])
        self.assertEqual(self.store.set_item(other['id'])['media_ids'], [b['id'], c['id']])
        other = self.store.set_item(other['id'])
        other['after_hours_duo'] = {'front': b['id'], 'back': c['id']}
        with self.assertRaises(ValueError):
            self.store.set_operation(op)

    def test_unrelated_background_thumbnails_do_not_cancel_bulk_edits(self):
        a,b,c = map(self.import_image,range(3))
        self.store._thumbnail_queue.join()
        op = dict(character_id=self.character['id'],ids=[a['id']],revision=self.store.revision,
                  field='favorite',value=True,partial=True)
        for item in (b,c):
            item['width'] = 1280
            self.store.save(media_ids=[item['id']],thumbnail_id=item['id'])
        with self.assertRaises(ValueError):
            self.store.edit_images(dict(op,ids=[b['id']]))
        patch = self.store.edit_images(op)
        self.assertEqual(patch['previous_revision'],op['revision'])
        self.assertEqual({m['id'] for m in patch['media']},{a['id'],b['id'],c['id']})
        self.assertEqual(patch['changed'],1)
        with self.assertRaises(ValueError):
            self.store.edit_images(op)
        reopened = type(self.store)(self.store.root)
        self.assertTrue(reopened.media_item(a['id'])['favorite'])
        self.assertEqual(reopened.media_item(b['id'])['width'],1280)

    def test_bulk_changes_are_atomic_and_undoable(self):
        a, b = map(self.import_image, range(2))
        self.group('First', a, b)
        owner = self.character['id']
        cat = self.store.add_category(owner, 'Summer')['id']
        for field, key in [('favorite', 'favorite'), ('needs_replacement', 'needs_replacement'),
                           ('main', 'in_all'), ('category', 'categories')]:
            op = dict(character_id=owner, ids=[a['id'], b['id']], revision=self.store.revision,
                      field=field, category=cat, value=True)
            prior = [m.get(key) for m in (a, b)]
            with self.assertRaises(ValueError):
                self.store.edit_images(dict(op, ids=[a['id'], 'absent']))
            self.assertEqual(prior, [m.get(key) for m in (a, b)])
            self.assertEqual(self.store.edit_images(op)['changed'], 2)
            for m in (a, b):
                self.assertEqual(m[key], [cat] if field == 'category' else True)
            with self.assertRaises(ValueError):
                self.store.edit_images(op)
            self.undo()
            self.assertEqual(prior, [m.get(key) for m in (a, b)])
        self.assertGreater(self.store.storage_overview()['sizes']['originals'], 0)
