from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_organizer import fixture
from organizer import Organizer,runtime_helpers
from engine import sha256


class LibraryDiscardTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.engine,self.bulk,self.org,self.ids=fixture(root.name)
        store=self.store=runtime_helpers()['LibraryStore'](Path(root.name)/'Library')
        # Finish any outstanding imports before removing the temporary Library.
        def stop_previews():
            if store._thumbnail_worker:
                store._thumbnail_queue.put(None)
                store._thumbnail_worker.join(timeout=10)
                self.assertFalse(store._thumbnail_worker.is_alive())
        self.addCleanup(stop_previews)
        owner=self.owner=store.add_character('Fixture')['id']
        instance=store.tracking.diagnostics()['instance']
        self.bulk.current['config'].update(character_id=owner,library_instance=instance)
        self.engine.library.catalog=store.duplicate_catalog
        self.engine.library.request=lambda *args:dict(instance=instance)
        self.photos=[]
        for ident in self.ids[:3]:
            path=Path(self.org.catalog[ident]['path'])
            self.photos.append(store.import_bytes(path.read_bytes(),path.name,owner,[],{'kind':'local'},'image/jpeg')[0])
        self.group=store.create_set(owner,'Example',[m['id'] for m in self.photos])
        self.op=dict(action='delete',source=self.group['id'],delete_photos=True)

    def delete(self):
        preview=self.store.set_operation(self.op)
        self.assertEqual(len(preview['eligible']),3)
        self.store.set_operation(dict(self.op,token=preview['token']))

    def test_receipts_undo_and_prior_decisions(self):
        org=self.org
        org.mutate('discard',dict(job='fixture-job',revision=0,ids=self.ids[:1]))
        self.delete()
        self.assertEqual(org.summary()['discarded_count'],3)
        self.assertEqual(set(org.page('discarded','discarded')['ids']),set(self.ids[:3]))
        org.mutate('restore_discard',dict(job='fixture-job',revision=1,ids=self.ids[1:2]))
        org=Organizer(self.engine,self.bulk)
        self.assertEqual(org.summary()['discarded_count'],2)
        self.store.undo_last(self.store.data['undo_history'][-1]['id'])
        self.assertEqual(org.summary()['discarded_count'],1)
        self.assertEqual(org.discarded,{self.ids[0]})

    def test_review_only_change_does_not_resurrect_the_retired_set(self):
        org=self.org
        draft=dict(id='held',name='Example',members=self.ids[:3],library_id=self.group['id'],
                   under_review=True,updated=2,applied_at=1)
        def save():
            with org.db() as db:
                db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(org.scope,'held',json.dumps(draft)))
        save()
        self.delete()
        org.summary()
        self.assertNotIn('held',org.sets())
        draft['members'].append(self.ids[3])
        save()
        self.assertEqual(org.sets()['held']['members'],[self.ids[3]])
        self.store.undo_last(self.store.data['undo_history'][-1]['id'])
        org.summary()
        self.assertEqual(org.sets()['held']['members'],self.ids[:4])

    def test_legacy_recovery_and_expired_undo(self):
        self.delete()
        store=self.store
        store.data.pop('workbench_discards')
        store.save()
        store=type(store)(store.root)
        store.clear_undo_history(store.data['undo_history'][-1]['id'])
        store=type(store)(store.root)
        self.engine.library.catalog=store.duplicate_catalog
        self.assertFalse(store.public_library()['media'])
        self.assertNotIn('workbench_discards',store.public_library())
        self.assertEqual(len(store._discard_media(store.data)),3)
        # Missing original, Library-only photo, stale protected Library reference.
        Path(self.org.catalog[self.ids[0]]['path']).unlink()
        del self.org.catalog[self.ids[1]]
        self.org.catalog[self.ids[2]]['reference']=True
        self.assertEqual(self.org.summary()['discarded_count'],3)
        for i in self.ids[:3]:
            self.assertEqual(sha256(self.org.original_path(i)),i)
            self.assertFalse(self.org.image(i)['reference'])
        self.org.mutate('restore_discard',dict(job='fixture-job',revision=0,ids=self.ids[:3]))
        self.assertEqual(self.org.summary()['discarded_count'],0)
        self.assertTrue(set(self.ids[:3])<=set(self.org.page('all_images','all_images')['ids']))
        self.assertTrue(all(self.org.original_path(i).is_file() for i in self.ids[:3]))

    def test_wrong_instance_or_changed_file(self):
        p=self.store.root/self.photos[0]['stored_rel']
        raw=p.read_bytes()
        p.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'verified'):
            self.delete()
        self.assertTrue(self.store.set_item(self.group['id']))
        p.write_bytes(raw)
        self.delete()
        self.bulk.current['config']['library_instance']='another-library'
        self.assertEqual(self.org.summary()['discarded_count'],0)

    def test_media_checkpoint_preserves_retained_files_and_decision(self):
        self.delete()
        store=self.store
        store.clear_undo_history(store.data['undo_history'][-1]['id'])
        snap=store.create_checkpoint(dict(include_media=True))
        self.assertEqual(self.org.summary()['discarded_count'],3)
        missing=store.root/self.photos[0]['stored_rel']
        missing.unlink()
        preview=store.checkpoint_preview(dict(id=snap['id']))
        self.assertEqual(preview['missing_media'],[])
        store.checkpoint_restore(dict(id=snap['id'],token=preview['token']))
        self.assertEqual(sha256(missing),self.photos[0]['sha256'])
        self.assertEqual(self.org.summary()['discarded_count'],3)
