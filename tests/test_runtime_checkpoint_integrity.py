"""Exercise checkpoint verification and rollback in a temporary companion only."""
import hashlib
import io
import threading
import io
import json
import os
import zipfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_runtime_stability as fixtures

Store = fixtures.RUNTIME['LibraryStore']


class CheckpointIntegrityTests(unittest.TestCase):
    setUp = fixtures.RuntimeStabilityTests.setUp
    tearDown = fixtures.RuntimeStabilityTests.tearDown

    def image(self, index=0):
        with patch.object(self.store, '_queue_image_thumbnail'):
            return fixtures.RuntimeStabilityTests.import_image(self, index)

    def test_coordinated_receipt_survives_restart_but_never_authorizes_later_edits(self):
        item = self.image()
        # Do not first reopen the new import. Its implicit defaults once
        # invalidated the recovery receipt on a restart with no user changes.
        cp = self.store.create_checkpoint({})
        op = 'a' * 32
        def status():
            preview = self.store.checkpoint_preview({'id':cp['id'], 'probe_operation':op})
            self.assertEqual(preview['restore_protocol'], 1)
            return preview['restore_status']
        self.assertEqual(status(), 'absent')
        for bad in ('', None, 'not a uuid', 1):
            with self.assertRaisesRegex(ValueError, 'operation'):
                self.store.checkpoint_preview({'id':cp['id'], 'probe_operation':bad})
        self.store._thumbnail_revisions['old'] = item['id']
        result = self.store.checkpoint_restore(dict(self.store.checkpoint_preview(cp), restore_operation=op))
        self.assertEqual(result['restore_operation'], op)
        self.assertFalse(self.store._thumbnail_revisions)
        self.assertEqual(status(), 'applied')
        self.store = Store(self.store.root)
        self.assertEqual(status(), 'applied')
        with self.assertRaisesRegex(ValueError, 'already applied'):
            self.store.checkpoint_restore(dict(self.store.checkpoint_preview(cp), restore_operation=op))
        self.store.set_favorite(item['id'], True)
        self.assertEqual(status(), 'superseded')
        self.store = Store(self.store.root)
        self.assertEqual(status(), 'superseded')
        self.assertTrue(self.store.media_item(item['id'])['favorite'])

    def test_battle_change_supersedes_coordinated_receipt(self):
        self.store.battles._save({'version': 1, 'boards': {}})
        cp = self.store.create_checkpoint({})
        op = 'b' * 32
        self.store.checkpoint_restore(dict(self.store.checkpoint_preview(cp), restore_operation=op))
        query = {'id':cp['id'], 'probe_operation':op}
        self.assertEqual(self.store.checkpoint_preview(query)['restore_status'], 'applied')
        self.store.battles.path.unlink()
        self.assertEqual(self.store.checkpoint_preview(query)['restore_status'], 'superseded')

    @unittest.skipUnless(fixtures.RUNTIME['Image'], 'installed companion image decoder required')
    def test_replacement_worker_cannot_overwrite_or_remove_a_restored_thumbnail(self):
        def png(color):
            out = io.BytesIO()
            fixtures.RUNTIME['Image'].new('RGB', (32,32), color).save(out, format='PNG')
            return out.getvalue()
        s = self.store
        item = s.import_bytes(png('red'),'red.png',s.data['characters'][0]['id'],[],{'kind':'local'},'image/png')[0]
        s._thumbnail_queue.join()
        old = s.root / s.media_item(item['id'])['thumb_rel']
        expected = old.read_bytes()
        cp = s.create_checkpoint({'include_media':True})
        entered, resume = threading.Event(), threading.Event()
        make = s._make_thumbnail
        def delayed(*args):
            entered.set()
            if not resume.wait(10):
                raise TimeoutError('thumbnail fixture timed out')
            return make(*args)
        with patch.object(s,'_make_thumbnail',side_effect=delayed):
            try:
                s.replace_media_bytes(png('blue'),'blue.png',item['id'],'image/png')
                self.assertTrue(entered.wait(5))
                plan = s.checkpoint_preview(cp)
                s.checkpoint_restore(dict(plan,restore_operation='d'*32))
                self.assertEqual(old.read_bytes(),expected)
            finally:
                resume.set()
                s._thumbnail_queue.join()
        self.assertEqual(s.media_path(item['id'],thumb=True)[0].read_bytes(), expected)
        self.assertEqual(s.checkpoint_preview(dict(cp,probe_operation='d'*32))['restore_status'],'applied')
        s.create_checkpoint({'include_media':True})

    def test_coordinated_restore_requires_a_viable_rollback_but_can_recover_its_own_missing_file(self):
        first = self.image(1)
        cp = self.store.create_checkpoint({'include_media':True})
        second = self.image(2)
        target = self.store.root / second['stored_rel']
        saved = target.read_bytes()
        target.unlink()
        before = self.store.db_path.read_bytes()
        op = 'c' * 32
        plan = dict(self.store.checkpoint_preview(cp), restore_operation=op)
        with self.assertRaisesRegex(ValueError, 'roll back'):
            self.store.checkpoint_restore(plan)
        self.assertEqual(self.store.db_path.read_bytes(), before)
        self.assertEqual(self.store.checkpoint_preview(dict(cp,probe_operation=op))['restore_status'], 'absent')
        target.write_bytes(saved)
        first_path = self.store.root / first['stored_rel']
        first_path.unlink()
        self.store.checkpoint_restore(plan)
        self.assertEqual(hashlib.sha256(first_path.read_bytes()).hexdigest(),first['sha256'])

    def test_failed_battle_install_followed_by_incremental_edits(self):
        a, b = self.image(1)['id'], self.image(2)['id']
        self.store = Store(self.store.root)
        self.store.battles._save({'version': 1, 'boards': {}})
        cp = self.store.create_checkpoint({})
        self.store.set_favorite(a, True)
        plan = self.store.checkpoint_preview(cp)
        before = self.store.db_path.read_bytes()
        prior_battles = self.store.battles.path.read_bytes()
        replace = os.replace

        def interrupt(src, dst):
            if Path(dst) == self.store.battles.path:
                raise OSError('synthetic battle failure')
            replace(src, dst)

        with patch.object(os, 'replace', side_effect=interrupt):
            with self.assertRaisesRegex(OSError, 'synthetic battle failure'):
                self.store.checkpoint_restore(plan)
        self.assertEqual(self.store.db_path.read_bytes(), before)
        self.assertEqual(self.store.battles.path.read_bytes(), prior_battles)
        self.assertTrue(self.store.media_item(a)['favorite'])
        self.assertFalse((self.store.root / '.restore-pending').exists())
        self.store.set_favorite(b, True)
        self.store.set_needs_replacement(b, True)
        opened = Store(self.store.root)
        self.assertTrue(opened.media_item(a)['favorite'])
        self.assertTrue(opened.media_item(b)['favorite'])
        self.assertTrue(opened.media_item(b)['needs_replacement'])
        self.assertEqual(self.store.public_library()['media'], opened.public_library()['media'])

    def test_stale_original_blocks_full_backup_and_metadata_restore_even_with_same_stamp(self):
        item = self.image()
        path = self.store.root / item['stored_rel']
        meta = self.store.create_checkpoint({})
        good_plan = self.store.checkpoint_preview(meta)
        old = path.stat()
        original = path.read_bytes()
        path.write_bytes(b'X'*len(original))
        os.utime(path, ns=(old.st_atime_ns,old.st_mtime_ns))
        before = self.store.db_path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'changed|differs'):
            self.store.create_checkpoint({'include_media':True})
        self.assertEqual(len(self.store.checkpoint_list()['checkpoints']), 1)
        self.assertFalse(list(self.store.backup_dir.glob('checkpoint-*.tmp')))
        issue = self.store.checkpoint_preview(meta)
        self.assertIn(item['stored_rel'], issue['changed_media'])
        with self.assertRaisesRegex(ValueError, 'changed|differs'):
            self.store.checkpoint_restore(good_plan)
        self.assertEqual(self.store.db_path.read_bytes(),before)
        self.assertEqual(path.read_bytes(),b'X'*len(original))

    def test_full_image_archive_must_agree_with_library_digest(self):
        item = self.image()
        cp = self.store.create_checkpoint({'include_media':True})
        archive = Path(cp['path'])
        with zipfile.ZipFile(archive) as source:
            data = {name:source.read(name) for name in source.namelist()}
        # A legacy snapshot could archive changed bytes and give those bytes
        # a valid checksum, but still point to a different photo in library.json.
        name = item['stored_rel']
        data[name] = b'another photo'
        manifest = json.loads(data['checkpoint.json'])
        manifest['files'][name] = hashlib.sha256(data[name]).hexdigest()
        data['checkpoint.json'] = json.dumps(manifest)
        with zipfile.ZipFile(archive,'w') as dest:
            for member,value in data.items():
                dest.writestr(member,value)
        with self.assertRaisesRegex(ValueError,'digest|differs'):
            self.store.checkpoint_preview(cp)

    def test_full_conflict_is_visible_before_any_restore_write(self):
        first, second = self.image(1), self.image(2)
        cp = self.store.create_checkpoint({'include_media': True})
        path = self.store.root / first['stored_rel']
        path.unlink()
        other = self.store.root / second['stored_rel']
        other.write_bytes(b'changed')
        plan = self.store.checkpoint_preview(cp)
        self.assertEqual(plan['missing_media'], [])
        self.assertEqual(plan['changed_media'], [second['stored_rel']])
        with patch.object(self.store, 'create_checkpoint', side_effect=AssertionError('late preflight')):
            with self.assertRaisesRegex(ValueError, 'differs'):
                self.store.checkpoint_restore(plan)
        self.assertFalse(path.exists())
        self.assertEqual(other.read_bytes(), b'changed')

    def test_archive_verified_even_with_local_copy_and_no_bulk_media_reads(self):
        item = self.image()
        rel = item['stored_rel']
        original = self.store.root / rel
        read = Path.read_bytes
        def limited(path):
            if path == original or path.suffix == '.zip':
                raise AssertionError('unbounded media read')
            return read(path)
        with patch.object(Path, 'read_bytes', limited):
            cp = self.store.create_checkpoint({'include_media': True})
            plan = self.store.checkpoint_preview(cp)
        path = Path(cp['path'])
        self.assertEqual(plan['archive_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
        with zipfile.ZipFile(path) as source:
            data = {n:source.read(n) for n in source.namelist()}
        for damaged in (None, b'changed'):
            with self.subTest(damaged=damaged):
                with zipfile.ZipFile(path, 'w') as target:
                    for name, value in data.items():
                        if name != rel:
                            target.writestr(name, value)
                    if damaged is not None:
                        target.writestr(rel, damaged)
                with self.assertRaisesRegex(ValueError, 'archive|verification'):
                    self.store.checkpoint_preview(cp)

    def test_missing_retained_original_after_clearing_undo_and_changed_delete(self):
        item = self.image()
        path = self.store.root / item['stored_rel']
        raw = path.read_bytes()
        self.store.delete_media(item['id'])
        token = self.store.undo_history()['entries'][0]['id']
        cp = self.store.create_checkpoint({'include_media': True})
        self.store.clear_undo_history(token)
        self.assertFalse(path.exists())
        self.store.checkpoint_restore(self.store.checkpoint_preview(cp))
        self.assertEqual(path.read_bytes(), raw)
        path.write_bytes(b'other')
        self.assertEqual(self.store.checkpoint_preview(cp)['changed_media'], [item['stored_rel']])
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.store.undo_last(token)
        self.assertIsNone(self.store.media_item(item['id']))
        path.write_bytes(raw)
        with patch.object(self.store, '_queue_image_thumbnail'):
            self.store.undo_last(token)
        self.assertEqual(self.store.media_item(item['id'])['sha256'], item['sha256'])

    def test_manual_replacement_undo_and_mutable_thumbnail(self):
        s = self.store
        item = self.image()
        old = s.root / item['stored_rel']
        thumb = s.thumb_dir / 'preview.webp'
        thumb.write_bytes(b'first')
        item['thumb_rel'] = thumb.relative_to(s.root).as_posix()
        s.save()
        before = s.create_checkpoint({'include_media': True})
        metadata = s.create_checkpoint({})
        with patch.object(s, '_queue_image_thumbnail'):
            new = s.replace_media_bytes(b'new', 'other.png', item['id'], 'image/png')
            new['thumb_rel'] = thumb.relative_to(s.root).as_posix()
            thumb.write_bytes(b'second')
            s.save()
            after = s.create_checkpoint({'include_media': True})
            s.checkpoint_restore(s.checkpoint_preview(metadata))
            self.assertIsNone(s.media_item(item['id'])['thumb_rel'])
            s.checkpoint_restore(s.checkpoint_preview(before))
            self.assertEqual(thumb.read_bytes(), b'second')
            self.assertEqual(s.media_path(item['id'], thumb=True)[0].read_bytes(), b'first')
            old.unlink()
            s.checkpoint_restore(s.checkpoint_preview(after))
            s.undo_last(s.undo_history()['entries'][0]['id'])
        self.assertEqual(s.media_path(item['id'])[0].read_bytes(), b'fixture-0')

    @unittest.skipUnless(fixtures.RUNTIME['Image'], 'Pillow unavailable')
    def test_duplicate_replacement_and_promoted_retained_file(self):
        s = self.store
        item = self.image()
        library = s.duplicate_catalog()['library_id']
        op = 'a' * 32
        raw = io.BytesIO()
        fixtures.RUNTIME['Image'].new('RGB', (5, 3), 'blue').save(raw, format='PNG')
        with patch.object(s, '_queue_image_thumbnail'):
            s.duplicate_replace(raw.getvalue(), 'new.png', item['id'], item['sha256'], op, library)
            retained = s.data['duplicate_replacements'][op]['before']['stored_rel']
            cp = s.create_checkpoint({'include_media': True})
            self.assertIn(retained, cp['manifest']['files'])
            (s.root / retained).unlink()
            s.checkpoint_restore(s.checkpoint_preview(cp))
            s.duplicate_undo(op, library)
        self.assertEqual(s.media_item(item['id'])['stored_rel'], retained)
        self.assertFalse(s.checkpoint_preview(s.create_checkpoint({}))['missing_media'])
        restored = s.create_checkpoint({'include_media': True})
        (s.root / retained).unlink()
        s.checkpoint_restore(s.checkpoint_preview(restored))
        self.assertEqual(s.media_path(item['id'])[0].read_bytes(), b'fixture-0')

    def test_removed_duplicate_and_legacy_checkpoint(self):
        s = self.store
        a, b = self.image(1), self.image(2)
        library = s.duplicate_catalog()['library_id']
        op = 'b' * 32
        s.duplicate_cleanup(op, library, [dict(target=a['id'], target_sha=a['sha256'],
                                               keeper=b['id'], keeper_sha=b['sha256'])])
        cp = s.create_checkpoint({'include_media': True})
        archive = Path(cp['path'])
        original = archive.read_bytes()
        with zipfile.ZipFile(archive) as z:
            members = {name:z.read(name) for name in z.namelist()}
        manifest = json.loads(members.pop('checkpoint.json'))
        manifest.pop('retained_media')
        manifest['files'].pop(a['stored_rel'])
        members.pop(a['stored_rel'])
        with zipfile.ZipFile(archive, 'w') as z:
            for name, data in members.items():
                z.writestr(name, data)
            z.writestr('checkpoint.json', json.dumps(manifest))
        s.checkpoint_restore(s.checkpoint_preview(cp))
        (s.root / a['stored_rel']).unlink()
        self.assertEqual(s.checkpoint_preview(cp)['missing_media'], [a['stored_rel']])
        archive.write_bytes(original)
        s.checkpoint_restore(s.checkpoint_preview(cp))
        s.duplicate_cleanup_undo(op, library)
        self.assertEqual(s.media_path(a['id'])[0].read_bytes(), b'fixture-1')

    def test_metadata_keeps_selected_video_frames_and_manual_thumbnail(self):
        s = self.store
        video, _ = s.import_bytes(b'video', 'clip.mp4', self.character['id'], [], {'kind':'local'}, 'video/mp4')
        mid = video['id']
        frames = []
        for i in (1, 2):
            result = {'image':bytes([i]), 'seconds':i}
            with patch.dict(Store.video_workflow.__globals__, video_frame_data=lambda *a, **kw:result):
                frame = s.video_workflow(mid, 'frame', {'seconds':i})['video_match_frame']
            frames.append(s.root / frame['stored_rel'])
        s.set_video_thumbnail_bytes(mid, b'cut A', 'image/jpeg', 1)
        original = s.root / video['stored_rel']
        original.unlink()
        cp = s.create_checkpoint({})
        self.assertIn(video['stored_rel'], s.checkpoint_preview(cp)['missing_media'])
        original.write_bytes(b'video')
        for frame in frames:
            frame.unlink()
        s.set_video_thumbnail_bytes(mid, b'cut B', 'image/jpeg', 2)
        s.checkpoint_restore(s.checkpoint_preview(cp))
        self.assertEqual(s.media_path(mid, thumb=True)[0].read_bytes(), b'cut A')
        self.assertEqual(s.media_item(mid)['video_thumb_seconds'], 1)
        self.assertEqual(frames[1].read_bytes(), bytes([2]))
        s.undo_last(s.undo_history()['entries'][0]['id'])
        self.assertEqual(frames[0].read_bytes(), bytes([1]))
        frames[0].write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            s.create_checkpoint({})
        frames[0].unlink()
        incomplete = s.create_checkpoint({})
        self.assertIn(frames[0].relative_to(s.root).as_posix(), s.checkpoint_preview(incomplete)['missing_media'])

    def test_failed_install_preserves_external_arrival_and_rolls_back_new_files(self):
        s = self.store
        a, b = self.image(1), self.image(2)
        self.store = s = Store(s.root)
        cp = s.create_checkpoint({'include_media': True})
        paths = [s.root / m['stored_rel'] for m in (a,b)]
        for target in paths:
            target.unlink()
        plan = s.checkpoint_preview(cp)
        original = s.db_path.read_bytes()
        op = 'rename' if os.name == 'nt' else 'link'
        install = getattr(os, op)
        def interrupt(src, dst, *args, **kwargs):
            if Path(dst) == paths[1]:
                self.assertTrue(paths[0].is_file())
                paths[1].write_bytes(b'arrived')
            return install(src, dst, *args, **kwargs)
        with patch.object(os, op, side_effect=interrupt):
            with self.assertRaises(FileExistsError):
                s.checkpoint_restore(plan)
        self.assertEqual(paths[1].read_bytes(), b'arrived')
        self.assertFalse(paths[0].exists())
        self.assertFalse((s.root / '.restore-pending').exists())
        self.assertEqual(s.db_path.read_bytes(), original)

    def test_restart_rolls_back_only_uncommitted_media(self):
        item = self.image()
        self.store = s = Store(self.store.root)
        cp = s.create_checkpoint({'include_media': True})
        s.set_favorite(item['id'], True)
        target = s.root / item['stored_rel']
        target.unlink()
        plan = s.checkpoint_preview(cp)
        # A process exit bypasses the handler for ordinary I/O failures.
        with patch.object(s, '_write_atomic', side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                s.checkpoint_restore(plan)
        self.assertTrue(target.is_file())
        self.store = s = Store(s.root)
        self.assertFalse(target.exists())
        self.assertTrue(s.media_item(item['id'])['favorite'])
        plan = s.checkpoint_preview(cp)
        with patch('shutil.rmtree', side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                s.checkpoint_restore(plan)
        self.store = s = Store(s.root)
        self.assertEqual(target.read_bytes(), b'fixture-0')
        self.assertFalse(s.media_item(item['id'])['favorite'])
        self.assertFalse((s.root / '.restore-pending').exists())

    def test_arbitrary_retained_path_is_not_a_promoted_duplicate(self):
        item = self.image()
        item['stored_rel'] = 'replacement-originals/' + 'a'*32 + '.png'
        with self.assertRaisesRegex(ValueError, 'retained original'):
            self.store.create_checkpoint({'include_media':True})
        self.assertFalse(self.store.checkpoint_list()['checkpoints'])

    def test_set_discard_keeps_undo_thumbnail_and_hash_after_pruning(self):
        s = self.store
        item = self.image()
        thumb = s.thumb_dir / 'swatch.webp'
        thumb.write_bytes(b'thumb')
        item['thumb_rel'] = thumb.relative_to(s.root).as_posix()
        group = s.create_set(self.character['id'], 'Swatches', [item['id']])
        s.set_categories(item['id'], [], in_all=False)
        request = dict(action='delete', source=group['id'], delete_photos=True)
        s.set_operation(dict(request, token=s.set_operation(request)['token']))
        cp = s.create_checkpoint({'include_media':True})
        thumb.unlink()
        s.checkpoint_restore(s.checkpoint_preview(cp))
        s.undo_last(s.undo_history()['entries'][0]['id'])
        self.assertEqual(s.media_path(item['id'], thumb=True)[0].read_bytes(), b'thumb')
        s.set_operation(dict(request, token=s.set_operation(request)['token']))
        s.clear_undo_history(s.undo_history()['entries'][0]['id'])
        meta = s.create_checkpoint({})
        (s.root / item['stored_rel']).write_bytes(b'wrong')
        self.assertEqual(s.checkpoint_preview(meta)['changed_media'], [item['stored_rel']])
