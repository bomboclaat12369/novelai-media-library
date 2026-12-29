"""Full Workbench restore must return readable, verified originals and saved decisions."""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import test_workflow_recovery as recovery
from bulk.workbench import Workbench
from engine import Engine, sha256, stat_key
from organizer import Organizer


class CheckpointIntegrityTests(unittest.TestCase):
    setUp=recovery.CoordinatedCheckpointTests.setUp
    tearDown=recovery.CoordinatedCheckpointTests.tearDown
    request=recovery.CoordinatedCheckpointTests.request

    def test_partial_library_checkpoint_reports_absent_files(self):
        store=self.store
        video,_=store.import_bytes(b'fixture clip','clip.mp4',store.data['characters'][0]['id'],[],{},'video/mp4')
        decode=lambda *a,**kw:dict(seconds=.5,image=b'fixture frame')
        with patch.dict(store.video_workflow.__globals__,video_frame_data=decode):
            ref=store.video_workflow(video['id'],'frame',{'seconds':.5})['video_match_frame']
        file=store.root/ref['stored_rel']
        saved=self.manager.create({})
        self.assertEqual(saved['missing_file_count'],0)
        file.unlink()
        partial=self.manager.create({})
        self.assertEqual(partial['missing_file_count'],1)
        rows={v['id']:v for v in self.manager.list()['checkpoints']}
        self.assertNotIn('missing_file_count',rows[saved['id']])
        self.assertEqual(rows[partial['id']]['missing_file_count'],1)
        self.assertIn(ref['stored_rel'],self.manager.preview(partial)['companion']['missing_media'])
        file.write_bytes(b'fixture frame')
        self.assertEqual(self.manager.preview(partial)['companion']['missing_media'],[])

    def source(self,index=3):
        return Path(self.org.catalog[self.ids[index]]['path'])

    def save_other_collection(self):
        path=Path(self.temp.name)/'other'/'photo.png'
        path.parent.mkdir()
        path.write_bytes(b'other source')
        digest=sha256(path)
        item=dict(id=digest,path=str(path),sha=digest,stamp=stat_key(path),origins=[],sources={},copies=[])
        self.bulk.current=dict(id='other',running=False,config={'roots':[str(path.parent)]},
                               items={},proposals=[],source_catalog={digest:item})
        self.bulk.persist()
        self.org.bind()
        return path

    def test_inactive_discard_quarantine_and_copy_survive_reopen(self):
        old_scope=self.org.scope
        # Match the scanner's resolved spelling. Windows TEMP may differ in case.
        original=self.source().resolve()
        item=self.bulk.current['source_catalog'][self.ids[3]]
        item['path']=str(original)
        copy=original.with_name('copy.jpg')
        copy.write_bytes(original.read_bytes())
        item['copies'].append(dict(path=str(copy),sha=self.ids[3]))
        self.bulk.persist()
        self.org.mutate('discard',dict(job=self.org.bound[0],revision=self.org.state()['revision'],ids=[self.ids[3]]))
        quarantine=next(Path(item['path']) for item in self.org.catalog.values() if item.get('quarantine_only'))
        active=self.save_other_collection()
        sources={path:sha256(path) for path in (original,copy,quarantine,active)}
        saved=self.manager.create({'include_media':True})
        self.assertEqual(saved['source_exclusions'],0)
        for path in sources:path.rename(path.with_suffix('.aside'))
        self.manager.restore(self.manager.preview(saved))
        for path,digest in sources.items():self.assertEqual(sha256(path),digest)
        self.bulk.activate('fixture-job')
        engine=Engine(self.engine.state_dir)
        org=Organizer(engine,Workbench(engine))
        org.bind()
        self.assertEqual(org.scope,old_scope)
        self.assertIn(self.ids[3],org.discarded)
        self.assertEqual(org.catalog[self.ids[3]]['path'],str(original))
        self.assertEqual(org.original_path(self.ids[3]),original)
        self.assertTrue(org.preview(self.ids[3],240))
        self.assertEqual(engine.validate(org.catalog[self.ids[3]]),original)
        original.write_bytes(b'not the verified original')
        with self.assertRaises(ValueError):org.original_path(self.ids[3])
        with self.assertRaises(ValueError):engine.validate(org.catalog[self.ids[3]])

    def test_missing_before_capture_distinguishes_active_and_inactive(self):
        path=self.source()
        path.rename(path.with_suffix('.aside'))
        with self.assertRaisesRegex(ValueError,'missing'):self.manager.create({'include_media':True})
        self.assertFalse(self.manager.list()['checkpoints'])
        self.save_other_collection()
        saved=self.manager.create({'include_media':True})
        self.assertEqual(saved['source_exclusions'],1)
        plan=self.manager.preview(saved)
        self.assertEqual(plan['source_exclusions'],1)
        self.assertFalse(plan['missing_files']+plan['changed_files'])

    def test_same_size_and_time_replacement_fails_both_checks(self):
        path=self.source()
        saved=self.manager.create({})
        before=self.manager.preview(saved)
        stamp=path.stat()
        path.write_bytes(b'x'*stamp.st_size)
        os.utime(path,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
        self.assertIn(str(path),self.manager.preview(saved)['changed_files'])
        with self.assertRaisesRegex(ValueError,'missing/changed'):self.manager.restore(before)
        with self.assertRaisesRegex(ValueError,'changed since inventory'):self.manager.create({'include_media':True})
        self.assertFalse(self.manager.journal.exists())

    def test_occupied_target_and_damaged_archive_never_overwrite(self):
        path=self.source()
        saved=self.manager.create({'include_media':True})
        digest=sha256(path)
        path.rename(path.with_suffix('.aside'))
        plan=self.manager.preview(saved)
        create=self.manager.create
        def occupied(body):
            result=create(body)
            path.write_bytes(b'occupied')
            return result
        with patch.object(self.manager,'create',side_effect=occupied):
            with self.assertRaises(FileExistsError):self.manager.restore(plan)
        self.assertEqual(path.read_bytes(),b'occupied')
        path.rename(path.with_suffix('.occupied'))
        (self.manager.root/saved['id']/'originals'/digest).write_bytes(b'damaged')
        self.assertIn(str(path),self.manager.preview(saved)['changed_files'])
        with self.assertRaises(ValueError):self.manager.restore(plan)
        self.assertFalse(path.exists())
        self.assertFalse(self.manager.journal.exists())

    def test_retry_after_install_failure_rechecks_already_copied_original(self):
        saved=self.manager.create({'include_media':True})
        path=self.source()
        path.rename(path.with_suffix('.aside'))
        plan=self.manager.preview(saved)
        with patch.object(self.engine,'authorize_original_recoveries',side_effect=OSError('interrupted')):
            with self.assertRaisesRegex(OSError,'interrupted'):self.manager.restore(plan)
        self.assertFalse(self.manager.journal.exists())
        self.assertEqual(sha256(path),self.ids[3])
        self.manager.restore(self.manager.preview(saved))
        self.assertEqual(self.org.original_path(self.ids[3]),path)

    def test_mismatched_library_copy_and_missing_database_block_preview(self):
        saved=self.manager.create({})
        directory=self.manager.root/saved['id']
        installed=self.store.backup_dir/('checkpoint-'+saved['id']+'.zip')
        installed.write_bytes(b'other')
        with self.assertRaisesRegex(ValueError,'differs'):self.manager.preview(saved)
        self.assertEqual(installed.read_bytes(),b'other')
        installed.rename(installed.with_suffix('.aside'))
        self.manager.preview(saved)
        self.assertEqual(sha256(installed),sha256(directory/'library-checkpoint.zip'))
        file=directory/'checkpoint.json'
        manifest=json.loads(file.read_text('utf-8'))
        del manifest['hashes']['organizer.sqlite3']
        file.write_text(json.dumps(manifest),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'incomplete'):self.manager.preview(saved)

    def test_companion_changed_media_stops_before_rollback_checkpoint(self):
        saved=self.manager.create({})
        def changed(path,body=None):
            result=self.request(path,body)
            if path=='/api/checkpoints/preview':result['changed_media']=['changed.png']
            return result
        self.engine.library.request=changed
        with self.assertRaisesRegex(ValueError,'missing/changed'):self.manager.restore(self.manager.preview(saved))
        self.assertEqual(len(self.manager.list()['checkpoints']),1)

    def test_moved_copy_stays_quarantined_and_keeper_alias_survives(self):
        source,keeper=self.source(2),self.source(3)
        destination=Path(self.temp.name)/'quarantine'/'moved.jpg'
        source.rename(destination)
        with self.engine.db() as db:
            db.execute("INSERT INTO moves(id,src,dst,sha,state,created,keeper_sha,keeper_path) VALUES(?,?,?,?,?,?,?,?)",
                       ('move',str(source),str(destination),self.ids[2],'moved',1,self.ids[3],str(keeper)))
        self.org.bound=None
        self.org.bind()
        self.assertEqual(self.org.keeper_aliases[self.ids[2]],self.ids[3])
        saved=self.manager.create({'include_media':True})
        for path in keeper,destination:path.rename(path.with_suffix('.aside'))
        self.manager.restore(self.manager.preview(saved))
        self.assertFalse(source.exists())
        self.assertEqual(sha256(destination),self.ids[2])
        self.assertEqual(self.org.keeper_aliases[self.ids[2]],self.ids[3])
        self.assertEqual(self.org.original_path(self.ids[3]),keeper)

    def test_selected_frame_is_verified_and_never_overwrites(self):
        folder=self.engine.state_dir/'video-frames'
        folder.mkdir()
        digest=self.ids[3]
        frame=folder/(digest+'.jpg')
        frame.write_bytes(self.source().read_bytes())
        saved=self.manager.create({})
        frame.write_bytes(b'changed')
        self.assertIn(str(frame),self.manager.preview(saved)['changed_files'])
        frame.rename(frame.with_suffix('.held'))
        self.manager.restore(self.manager.preview(saved))
        self.assertEqual(sha256(frame),digest)

    def test_legacy_full_checkpoint_reports_unavailable_earlier_inventory(self):
        path=self.source()
        self.save_other_collection()
        saved=self.manager.create({'include_media':True})
        file=self.manager.root/saved['id']/'checkpoint.json'
        manifest=json.loads(file.read_text('utf-8'))
        del manifest['source_exclusions']
        del manifest['files'][str(path)]
        file.write_text(json.dumps(manifest),encoding='utf-8')
        self.assertEqual(self.manager.preview(saved)['source_exclusions'],0)
        path.rename(path.with_suffix('.held'))
        self.assertEqual(self.manager.preview(saved)['source_exclusions'],1)

    def test_library_replacement_reopens_by_verified_current_slot(self):
        from download_posts import current_library_paths
        digest=self.ids[4]
        item=self.org.catalog[digest]
        path=Path(item['path'])
        old=self.ids[3]
        ident='a'*32
        library_record=dict(sha=digest,path=str(path),stamp=item['stamp'])
        saved=self.manager.create({'include_media':True})
        path.rename(path.with_suffix('.held'))
        self.manager.restore(self.manager.preview(saved))
        def slot():
            key='library:'+ident
            catalog={old:dict(id=old,sha=old,sources={key:{}},copies=[])}
            current_library_paths(catalog,self.engine,self.engine.state_dir,{key:library_record})
            return catalog[old]['sha']
        self.assertEqual(slot(),digest)
        path.write_bytes(b'changed after recovery')
        self.assertEqual(slot(),old)

    def test_no_success_reply_for_unconfirmed_companion_restore(self):
        saved=self.manager.create({})
        self.store.add_character('Later')
        def interrupted(path,body=None):
            result=self.request(path,body)
            if path=='/api/checkpoints/restore' and body['id']==saved['id']:return {}
            return result
        self.engine.library.request=interrupted
        with self.assertRaisesRegex(ValueError,'did not confirm'):self.manager.restore(self.manager.preview(saved))
        self.assertEqual(len(self.store.data['characters']),2)
        self.assertFalse(self.manager.journal.exists())

    def test_older_review_restore_upgrades_before_next_operation_and_rollback(self):
        # Open a separate empty pre-membership store and feed just its review
        # database through the same installer used in restore and recovery.
        other = self.engine.state_dir/'older-review'
        with patch.object(Engine,'ensure_review_schema',return_value=None):
            earlier = Engine(other)
        with earlier.db() as db:
            db.execute('INSERT INTO ignored VALUES (?)',('legacy-key',))
        latest = self.manager.create({})
        self.manager.install_databases(other)
        self.assertEqual(self.engine.groups()['groups'],[])
        self.assertEqual(self.engine.preview_exact('folder')['count'],0)
        with self.engine.db() as db:
            self.assertEqual(db.execute('SELECT key FROM ignored').fetchone()[0],'legacy-key')
            self.assertEqual(db.execute('SELECT count(*) FROM dismissed_members').fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND tbl_name='dismissed_members'").fetchone()[0],3)
        self.manager.install_databases(self.manager.root/latest['id'])
        with self.engine.db() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM ignored WHERE key=?',('legacy-key',)).fetchone())
            self.assertEqual(db.execute('SELECT count(*) FROM dismissed_members').fetchone()[0],0)

    def test_legacy_and_current_full_snapshots_allow_only_exact_rehashed_sources(self):
        path=self.source()
        stamp=path.stat()
        os.utime(path,ns=(stamp.st_atime_ns,stamp.st_mtime_ns-2_000_000_000))
        saved=self.manager.create({'include_media':True})
        self.manager.restore(self.manager.preview(saved))
        self.assertEqual(self.org.original_path(self.ids[3]),path)
        file=self.manager.root/saved['id']/'checkpoint.json'
        manifest=json.loads(file.read_text('utf-8'))
        del manifest['source_exclusions']
        file.write_text(json.dumps(manifest),encoding='utf-8')
        self.manager.restore(self.manager.preview(saved))
        self.assertEqual(self.org.original_path(self.ids[3]),path)
        path.write_bytes(b'substituted')
        with self.assertRaises(ValueError):self.org.original_path(self.ids[3])

    def test_stale_library_refusal_never_replaces_intervening_edit(self):
        saved=self.manager.create({})
        self.store.add_character('Later')
        calls=[]
        def stale(path,body=None):
            if path=='/api/checkpoints/restore':
                calls.append(body['id'])
                if body['id']==saved['id']:self.store.add_character('During restore')
            return self.request(path,body)
        self.engine.library.request=stale
        with self.assertRaisesRegex(ValueError,'State changed'):self.manager.restore(self.manager.preview(saved))
        self.assertEqual(calls,[saved['id']])
        self.assertEqual(len(type(self.store)(self.store.root).data['characters']),3)
        self.assertFalse(self.manager.journal.exists())

    def test_lost_commit_and_rollback_replies_recover_once_on_restart(self):
        saved=self.manager.create({})
        owner=self.store.add_character('Later')['id']
        with patch.object(self.store,'_queue_image_thumbnail'):
            photo=self.store.import_bytes(self.source().read_bytes(),'new.jpg',owner,[],{},'image/jpeg')[0]
        calls=[]
        def lost(path,body=None):
            result=self.request(path,body)
            if path=='/api/checkpoints/restore':
                calls.append(body['restore_operation'])
                raise OSError('reply lost')
            return result
        self.engine.library.request=lost
        with self.assertRaisesRegex(OSError,'reply lost'):self.manager.restore(self.manager.preview(saved))
        self.assertTrue(self.manager.journal.exists())
        self.assertEqual(len(set(calls)),2)
        self.store=type(self.store)(self.store.root)
        self.manager.recover()
        self.assertEqual(len(calls),2)
        self.assertEqual(len(self.store.data['characters']),2)
        self.assertEqual(self.store.media_item(photo['id'])['sha256'],photo['sha256'])
        self.assertFalse(self.manager.journal.exists())

    def test_missing_current_library_original_blocks_before_install(self):
        saved=self.manager.create({'include_media':True})
        owner=self.store.data['characters'][0]['id']
        with patch.object(self.store,'_queue_image_thumbnail'):
            photo=self.store.import_bytes(self.source().read_bytes(),'new.jpg',owner,[],{},'image/jpeg')[0]
        file=self.store.root/photo['stored_rel']
        file.rename(file.with_suffix('.aside'))
        with patch.object(self.manager,'install_databases') as install:
            with self.assertRaisesRegex(ValueError,'roll back'):self.manager.restore(self.manager.preview(saved))
            install.assert_not_called()
        self.assertIsNotNone(self.store.media_item(photo['id']))
        self.assertFalse(self.manager.journal.exists())

    def test_lost_reply_followed_by_an_edit_requires_review(self):
        saved=self.manager.create({})
        self.store.add_character('Later')
        def interrupted(path,body=None):
            result=self.request(path,body)
            if path=='/api/checkpoints/restore':
                self.store.add_character('Newest')
                raise OSError('reply lost')
            return result
        self.engine.library.request=interrupted
        with self.assertRaisesRegex(ValueError,'prevent automatic rollback'):self.manager.restore(self.manager.preview(saved))
        self.store=type(self.store)(self.store.root)
        with self.assertRaisesRegex(ValueError,'prevent automatic rollback'):self.manager.recover()
        self.assertEqual(self.store.data['characters'][-1]['name'],'Newest')
        self.assertTrue(self.manager.journal.exists())

    def test_old_companion_allows_preview_but_requires_update_before_restore(self):
        saved=self.manager.create({})
        def legacy(path,body=None):
            result=self.request(path,body)
            result.pop('restore_protocol',None)
            return result
        self.engine.library.request=legacy
        plan=self.manager.preview(saved)
        with self.assertRaisesRegex(ValueError,'Update and restart'):self.manager.restore(plan)
        self.assertFalse(self.manager.journal.exists())
        self.assertEqual(len(self.manager.list()['checkpoints']),1)
