"""Old is a media decision, never inherited from Set membership."""
import json
import os
import sqlite3
from contextlib import closing
from unittest.mock import patch
import unittest

import test_runtime_stability as fixtures


class OldPhotosTests(unittest.TestCase):
    setUp = fixtures.RuntimeStabilityTests.setUp
    tearDown = fixtures.RuntimeStabilityTests.tearDown
    import_image = fixtures.RuntimeStabilityTests.import_image
    post = fixtures.RuntimeStabilityTests.post

    def edit(self, ids, value, **options):
        return self.post('/api/images/edit-selection',dict(
            dict(character_id=self.character['id'], revision=self.store.revision, partial=True,
                 ids=ids, field='reference_old', value=value), **options))

    def test_snapshot_move_addition_undo_and_restore(self):
        self.store._queue_image_thumbnail=lambda *args: None
        a,b,c=[self.import_image(i)['id'] for i in range(3)]
        s=self.store
        owner=self.character['id']
        group=s.create_set(owner,'Mixed',[a,b])
        status,patch_data=self.edit(group['media_ids'],True)
        self.assertEqual(status,200)
        self.assertEqual({m['id'] for m in patch_data['media'] if m['reference_old']},{a,b})
        self.assertEqual(group['media_ids'],[a,b])
        self.assertEqual(self.edit([b],True)[1]['changed'],0)
        s.undo_last(s.data['undo_history'][-1]['id'])
        self.assertFalse(any(m.get('reference_old') for m in s.data['media']))
        self.edit([a,b],True)
        s.update_set(group['id'],add_media_ids=[c])
        s.create_set(owner,'Another',[a])
        self.assertEqual(self.edit([b],False)[0],200)
        def marked(items):
            return {m['id'] for m in items if m.get('reference_old')}
        self.assertEqual(marked(s.public_library()['media']),{a})
        self.assertEqual(marked(json.loads(s.db_path.read_bytes())['media']),{a})
        self.assertEqual(marked(fixtures.RUNTIME['LibraryStore'](s.root).data['media']),{a})
        cp=s.create_checkpoint({'label':'Test Old'})
        self.edit([a],False)
        s.checkpoint_restore(s.checkpoint_preview(cp))
        self.assertEqual(marked(s.data['media']),{a})
        with closing(sqlite3.connect(s.tracking.path)) as db:
            rows=fixtures.RUNTIME['TrackingJournal'].rows(db)
        self.assertTrue(any('reference_old' in str(r) for r in rows))

    def test_wrong_owner_video_stale_and_interrupted_are_atomic(self):
        self.store._queue_image_thumbnail=lambda *args: None
        a=self.import_image(0)['id']
        video=self.store.import_bytes(b'video','a.mp4',self.character['id'],[],{},'video/mp4')[0]['id']
        for ids,value,extra in [([a,video],True,{}),([a],1,{}),([a],True,dict(revision='stale')),
                                ([a],True,dict(character_id='other'))]:
            self.assertEqual(self.edit(ids,value,**extra)[0],400)
        before=self.store.db_path.read_bytes()
        with patch.object(os,'replace',side_effect=OSError('IO failure')), self.assertRaises(OSError):
            self.store.edit_images(dict(character_id=self.character['id'],revision=self.store.revision,
                                        ids=[a],field='reference_old',value=True))
        self.assertEqual(self.store.db_path.read_bytes(),before)
        self.assertFalse(self.store.media_item(a).get('reference_old'))
