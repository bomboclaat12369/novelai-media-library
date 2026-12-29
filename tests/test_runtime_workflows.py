"""Recovery, organizer transfer, video-frame and ranking concurrency regressions."""
import copy,hashlib,json,random,shutil,subprocess,threading,unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import test_runtime_stability as fixtures

class WorkflowTests(unittest.TestCase):
    setUp=fixtures.RuntimeStabilityTests.setUp
    tearDown=fixtures.RuntimeStabilityTests.tearDown
    import_image=fixtures.RuntimeStabilityTests.import_image
    post=fixtures.RuntimeStabilityTests.post

    def draft(self,existing=False):
        path=self.store.root/'external'/'photo.png';path.parent.mkdir();path.write_bytes(b'new unique source')
        catalog={'new':{'id':'new','path':str(path),'sha':hashlib.sha256(path.read_bytes()).hexdigest(),'origins':[]}}
        members=['new']
        if existing:
            item=self.import_image(1);catalog['old']={'id':'old','path':str(self.store.root/item['stored_rel']),'sha':item['sha256']};members.append('old')
            self.store.create_set(self.character['id'],'Old set',[item['id']])
        draft={'format':'folder-organizer-2','scope':'fixture','config':{'roots':[str(path.parent)]},'source_catalog':catalog,
            'sets':[{'id':'draft','name':'New set','members':members,'colors':['Blue'],'categories':[],'saved':True,'favorite':True}]}
        return {'character_id':self.character['id'],'draft':draft}

    def test_failed_set_write_restores_memory_and_later_save(self):
        item=self.import_image(1);group=self.store.create_set(self.character['id'],'Original',[item['id']]);before=copy.deepcopy(self.store.data)
        with patch.object(self.store,'_write_atomic',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):self.store.update_set(group['id'],name='Must not stick',media_ids=[])
        self.assertEqual(self.store.data,before)
        self.store.save();reopened=type(self.store)(self.store.root)
        self.assertEqual(reopened.set_item(group['id'])['name'],'Original')
        self.assertEqual(reopened.set_item(group['id'])['media_ids'],[item['id']])
        self.assertEqual(self.store.diagnostics()['recent_errors'][-1]['operation'],'metadata_save')

    def test_transfer_import_resume_moves_and_repeated_apply(self):
        draft=self.draft(True);plan=self.store.organizer_preview(draft)
        self.assertEqual(len(plan['imports']),1);self.assertEqual(len(plan['conflicts']),1)
        body={'token':plan['token'],'id':'new'}
        first=self.store.organizer_import(body);second=self.store.organizer_import(body)
        self.assertEqual(first['id'],second['id']);self.assertTrue(second['reused'])
        self.assertFalse(self.store.media_item(first['id'])['in_all'])
        result=self.store.organizer_apply({'token':plan['token'],'conflicts':'move'})
        self.assertEqual(self.store.organizer_apply({'token':plan['token'],'conflicts':'move'}),result)
        new=self.store.set_item(result['mapping']['draft']);self.assertEqual(len(new['media_ids']),2)
        old=next(g for g in self.store.data['sets'] if g['name']=='Old Set');self.assertEqual(old['media_ids'],[])
        again=self.store.organizer_preview(draft);self.assertEqual(again['imports'],[])
        self.store.organizer_apply({'token':again['token'],'conflicts':'move'})
        self.assertEqual(len(self.store.data['media']),2);self.assertEqual(len(self.store.data['sets']),2)

    def test_set_transfer_recency_uses_saved_edits_and_preserves_later_library_changes(self):
        owner = self.character['id']
        originals = [self.import_image(i) for i in range(3)]
        write_clock = self.store.organizer_apply.__wrapped__.__globals__
        with patch.dict(write_clock, set_change_iso=lambda:'2026-01-02T00:00:00.000010Z'):
            old = self.store.create_set(owner, 'Source', [originals[0]['id']])
            middle = self.store.create_set(owner, 'Library', [])
        with patch.dict(write_clock, set_change_iso=lambda:'2026-01-02T00:00:00.000250Z'):
            self.store.update_set(middle['id'],notes='A direct Library edit')
        base = datetime(2026,1,2,tzinfo=timezone.utc).timestamp()
        catalog = {str(i):{'id':str(i),'path':str(self.store.root / m['stored_rel']), 'sha':m['sha256']}
                   for i,m in enumerate(originals)}
        groups = [{'id':'newer','name':'Zulu Newer','members':['0','1'],'updated':base+.000371,'saved':True},
                  {'id':'older','name':'Alpha Older','members':['2'],'created':base+.000150,'saved':True}]
        draft = {'character_id':owner,'draft':{'format':'folder-organizer-2','scope':'recency','sets':groups,'source_catalog':catalog}}
        plan = self.store.organizer_preview(draft)
        self.assertEqual(plan['issues'],[])
        result = self.store.organizer_apply({'token':plan['token']})
        newer, older = (self.store.set_item(result['mapping'][k]) for k in ('newer','older'))
        self.assertEqual([g['updated_at'] for g in (newer,old,middle,older)], [
            '2026-01-02T00:00:00.000371Z', '2026-01-02T00:00:00.000371Z',
            '2026-01-02T00:00:00.000250Z', '2026-01-02T00:00:00.000150Z'])
        self.assertEqual(old['media_ids'],[])
        self.assertEqual(newer['media_ids'],[m['id'] for m in originals[:2]])
        self.assertEqual(self.store.duplicate_catalog(owner)['set_dates'][newer['id']]['updated_at'],newer['updated_at'])
        with patch.dict(write_clock, set_change_iso=lambda:'2026-01-02T00:00:00.000600Z'):
            self.store.update_set(newer['id'], name='Changed in Library', remove_media_ids=[originals[1]['id']])
        groups[0].update(library_id=newer['id'],applied_at=base+1)
        groups[1].update(library_id=older['id'],applied_at=base+1)
        before = copy.deepcopy(self.store.data['sets'])
        retry = self.store.organizer_preview(draft)
        self.assertEqual(retry['issues'],[])
        self.assertEqual(retry['sets'][0]['name'],'Changed in Library')
        self.assertEqual([g['action'] for g in retry['sets']],['unchanged','unchanged'])
        retry_receipt=self.store.organizer_apply({'token':retry['token']})
        self.assertEqual((retry_receipt['sets'],retry_receipt['unchanged_sets']),(0,2))
        self.assertEqual(self.store.data['sets'],before)
        self.store.update_set(newer['id'],name='Changed in Library')
        self.assertEqual(newer['updated_at'],'2026-01-02T00:00:00.000600Z')
        with patch.dict(write_clock, set_change_iso=lambda:'2026-01-02T00:00:00.000800Z'):
            self.store.delete_media(originals[0]['id'])
        self.assertEqual(self.store.set_item(newer['id'])['updated_at'],'2026-01-02T00:00:00.000800Z')
        self.assertEqual(self.store.set_item(newer['id'])['media_ids'],[])

    def test_legacy_set_recency_recovers_original_draft_order_from_journal(self):
        owner = self.character['id']
        store = self.store
        stamp = '2026-01-01T00:00:40Z'
        repeat = '2026-01-01T00:01:00Z'
        base = datetime(2026,1,1,tzinfo=timezone.utc).timestamp()
        log = fixtures.RUNTIME['TrackingJournal']
        drafts = {'newer':base+2.3,'older':base+1.2,'direct':base+3.4,'ambiguous':base+4.5,
                  'native-before-repeat':base+5.1,'donor-before-repeat':base+6.2}
        for name,updated in drafts.items():
            change={'before':None,'after':{'id':name,'scope':'legacy','name':name,'updated':updated,'members':[]}}
            store.tracking.ingest([store._tracking_event('organizer.set',log.encode(['legacy',name]),{'change':change})])
        # Reproduce the old companion's whole-second writes and journal entries.
        @log.action('manual')
        def organizer_apply(retry=False):
            if retry:
                for item in store.data['sets']:
                    item['updated_at'] = repeat
            else:
                links = store.data.setdefault('organizer_links',{}).setdefault('legacy:'+owner,{})
                for name in drafts:
                    links[name] = name
                    store.data['sets'].append(dict(id=name,name=name,character_id=owner,kind='set',media_ids=[],
                                                   colors=[],created_at=stamp,updated_at=stamp,cover_source='auto'))
                links['another-draft'] = 'ambiguous'
            store.save()
        organizer_apply()
        native_date = '2026-01-01T00:00:45Z'
        loss_date = '2026-01-01T00:00:50Z'
        native = store.set_item('native-before-repeat')
        donor = store.set_item('donor-before-repeat')
        with patch.dict(store.update_set.__wrapped__.__globals__,set_change_iso=lambda:native_date):
            store.update_set(native['id'],notes='Direct edit before an unchanged repeat')
        old = copy.deepcopy(donor)
        old['media_ids']=['lost']
        donor['updated_at']=loss_date
        loss = {'operation':'organizer_apply','change':log.delta(old,donor)}
        store.tracking.ingest([store._tracking_event('library.sets',donor['id'],loss)])
        store._saved_data['sets'] = copy.deepcopy(store.data['sets'])
        organizer_apply(retry=True)
        store.update_set('direct', notes='Later Library edit')
        snapshot = copy.deepcopy(store.data['sets'])
        reopened = type(store)(store.root)
        visible = {g['id']:g for g in reopened.public_library()['sets']}
        self.assertEqual(visible['newer']['recent_updated_at'],'2026-01-01T00:00:02.300000Z')
        self.assertEqual(visible['older']['recent_updated_at'],'2026-01-01T00:00:01.200000Z')
        self.assertNotIn('recent_updated_at',visible['direct'])
        self.assertNotIn('recent_updated_at',visible['ambiguous'])
        self.assertEqual(visible[native['id']]['recent_updated_at'],native_date)
        self.assertEqual(visible[donor['id']]['recent_updated_at'],loss_date)
        self.assertEqual(reopened.data['sets'],snapshot)
        checkpoint = reopened.create_checkpoint({'label':'Before later edits'})
        reopened.update_set('newer',notes='After checkpoint')
        preview = reopened.checkpoint_preview({'id':checkpoint['id']})
        reopened.checkpoint_restore({'id':checkpoint['id'],'token':preview['token']})
        self.assertEqual(reopened.public_library()['sets'],list(visible.values()))
        self.assertEqual(type(store)(store.root).public_library()['sets'],list(visible.values()))

    def test_opening_battles_preserves_pending_import_preview(self):
        draft = self.draft(True)
        token = self.store.organizer_preview(draft)['token']
        owner = self.character['id']
        self.assertNotIn('collection', self.store.character(owner))
        self.store.collection_request('state', {'character_id': owner})
        earned = copy.deepcopy(self.store.character(owner)['collection'])
        self.store.organizer_import({'token': token, 'id': 'new'})
        result = self.store.organizer_apply({'token': token})
        self.assertEqual(result['sets'], 1)
        self.assertEqual(self.store.character(owner)['collection'], earned)

    def test_video_reference_conflict_before_copy_and_optional_skip(self):
        owner=self.character['id']
        row,_=self.store.import_bytes(b'fixture-video','clip.mp4',owner,[],{},'video/mp4')
        request=self.draft()
        draft=request['draft']
        draft['sets'][0]['members'].append('v')
        record=dict(id='v',path=r'C:\private\clip.mp4',sha=row['sha256'],media_type='video',frame_seconds=.2)
        draft['source_catalog']['v']=record

        # No bare timestamps. A known mismatch must not stage another file.
        plan=self.store.organizer_preview(request)
        self.assertTrue(plan['issues'])
        self.assertIn('Workbench',plan['issues'][0])
        record['analysis_sha']=hashlib.sha256(b'expected').hexdigest()
        prior=self.store.organizer_preview(request)
        self.assertEqual(prior['issues'],[])
        with patch.dict(self.store.video_workflow.__globals__,video_frame_data=lambda *a,**kw:dict(seconds=.5,image=b'other')):
            current=self.store.video_workflow(row['id'],'frame',{'seconds':.5})['video_match_frame']
        with patch.object(self.store,'_hash_file',side_effect=AssertionError('read original')), \
             patch.object(self.store,'create_checkpoint',side_effect=AssertionError('created checkpoint')):
            plan=self.store.organizer_preview(request)
            problem,=plan['frame_issues']
            self.assertEqual((problem['id'],problem['set_id'],problem['can_skip']),('v','draft',False))
            self.assertEqual(plan['issues'],[problem['message']])
            self.assertIn('clip.mp4',problem['message'])
            self.assertIn('0.500000',problem['message'])
            self.assertIn('0.200000',problem['message'])
            self.assertNotIn('private',problem['message'])
            with self.assertRaisesRegex(ValueError,'clip.mp4'):
                self.store.organizer_import({'token':plan['token'],'id':'new'})
            self.assertEqual(len(self.store.data['media']),1)
            self.assertFalse(self.store.data['sets'])

        # A new selection after a valid preview must still stop Apply.
        self.store.organizer_import({'token':prior['token'],'id':'new'})
        with patch.object(self.store,'create_checkpoint',side_effect=AssertionError('created checkpoint')):
            with self.assertRaisesRegex(ValueError,'clip.mp4'):
                self.store.organizer_apply({'token':prior['token']})
        self.assertFalse(self.store.data['sets'])
        original=self.store.create_set(owner,'First set',[row['id']])
        plan=self.store.organizer_preview(request)
        self.assertTrue(plan['frame_issues'][0]['can_skip'])
        self.assertEqual(plan['issues'],[])
        self.assertIn(plan['frame_issues'][0]['message'],plan['review_warnings'])
        with self.assertRaisesRegex(ValueError,'clip.mp4'):
            self.store.organizer_apply({'token':plan['token'],'conflicts':'move'})
        receipt=self.store.organizer_apply({'token':plan['token'],'conflicts':'skip'})
        self.assertEqual(receipt['skipped'],['v'])
        self.assertEqual(len(self.store.set_item(receipt['mapping']['draft'])['media_ids']),1)
        self.assertEqual(self.store.set_item(original['id'])['media_ids'],[row['id']])
        self.assertEqual(self.store.media_item(row['id'])['video_match_frame'],current)

    def test_rebuild_exact_missing_frame_without_changing_history(self):
        video,_=self.store.import_bytes(b'generated video','clip.mp4',self.character['id'],[],{},'video/mp4')
        mid=video['id']
        def action(op,**kw):
            body={'character_id':video['character_id'],'video_sha256':video['sha256'],'action':op,**kw}
            return self.store.video_workflow(mid,'reference',body)
        def decode(path,seconds,*a,**kwargs):
            return dict(seconds=seconds,image=b'fixture'+str(seconds).encode())
        def key(ref):
            return {k:ref[k] for k in ('sha256','seconds')}
        with patch.dict(self.store.video_workflow.__globals__,video_frame_data=decode):
            first,second=[self.store.video_workflow(mid,'frame',{'seconds':x})['video_match_frame'] for x in (.2,.5)]
            file=self.store.root/second['stored_rel']
            jpeg=file.read_bytes()
            original=self.store.root/video['stored_rel']
            history=copy.deepcopy(self.store.data)
            (self.store.root/first['stored_rel']).unlink()
            file.unlink()
            snapshot=self.store.create_checkpoint({})
            listing=next(e for e in self.store.checkpoint_list()['checkpoints'] if e['id']==snapshot['id'])
            self.assertEqual(listing['missing_file_count'],2)
            self.assertEqual(action('inspect')['missing'],dict(role='current',**key(second)))
            self.assertFalse(file.exists())
            request=dict(expected=key(second),choice=key(second))
            for changes in ({'expected':None},{'choice':key(first)},{'character_id':'other'},{'video_sha256':'0'*64}):
                with self.assertRaises(ValueError):action('rebuild',**{**request,**changes})
            original.write_bytes(b'other')
            with self.assertRaises(ValueError):action('rebuild',**request)
            original.write_bytes(b'generated video')
            with patch.dict(self.store.video_workflow.__globals__,video_frame_data=lambda *a,**k:dict(seconds=.5,image=b'changed')):
                with self.assertRaises(ValueError):action('rebuild',**request)
            self.assertFalse(file.exists())
            file.write_bytes(b'another file')
            with self.assertRaises(ValueError):action('rebuild',**request)
            self.assertEqual(file.read_bytes(),b'another file')
            file.unlink()
            self.assertEqual(action('rebuild',seconds=2,**request),{'rebuilt':True})
            self.assertEqual(file.read_bytes(),jpeg)
            with self.assertRaises(ValueError):action('rebuild',**request)
            self.assertEqual(action('inspect')['missing'],dict(role='previous',**key(first)))
            action('rebuild',expected=key(second),choice=key(first))
            result=action('inspect')
            self.assertEqual((key(result['current']),key(result['previous'])),(key(second),key(first)))
            self.assertNotIn('missing',result)
            self.assertEqual(self.store.data,history)
            self.assertEqual(self.store.checkpoint_preview({'id':snapshot['id']})['missing_media'],[])

            # A missing older picture still blocks checkpoint recovery. Rebuild
            # those exact bytes without rolling back either visible choice.
            third=self.store.video_workflow(mid,'frame',{'seconds':.9})['video_match_frame']
            (self.store.root/first['stored_rel']).unlink()
            history=copy.deepcopy(self.store.data)
            state=action('inspect')
            self.assertEqual(state['missing'],dict(role='history',**key(first)))
            self.assertEqual(key(state['previous']),key(second))
            action('rebuild',expected=key(third),choice=key(first))
            self.assertNotIn('missing',action('inspect'))
            self.assertEqual(key(action('inspect')['previous']),key(second))
            self.assertEqual(self.store.data,history)
            self.assertFalse(self.store.create_checkpoint({})['manifest'].get('missing_files'))

    def test_transfer_skip_and_stale_preview(self):
        draft=self.draft(True);plan=self.store.organizer_preview(draft)
        self.store.organizer_import({'token':plan['token'],'id':'new'})
        self.store.update_set(self.store.data['sets'][0]['id'],name='Changed after preview')
        with self.assertRaisesRegex(ValueError,'membership changed'):self.store.organizer_apply({'token':plan['token']})
        plan=self.store.organizer_preview(draft);result=self.store.organizer_apply({'token':plan['token'],'conflicts':'skip'})
        self.assertEqual(len(self.store.set_item(result['mapping']['draft'])['media_ids']),1)
        self.assertEqual(len(self.store.data['sets'][0]['media_ids']),1)

    def test_changed_source_rejected_and_apply_failure_atomic(self):
        draft=self.draft();plan=self.store.organizer_preview(draft)
        path=Path(draft['draft']['source_catalog']['new']['path']);path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'changed'):self.store.organizer_import({'token':plan['token'],'id':'new'})
        path.write_bytes(b'new unique source');plan=self.store.organizer_preview(draft);self.store.organizer_import({'token':plan['token'],'id':'new'})
        before=copy.deepcopy(self.store.data)
        with patch.object(self.store,'_write_atomic',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):self.store.organizer_apply({'token':plan['token']})
        self.assertEqual(self.store.data,before)
        self.store.organizer_apply({'token':plan['token']});self.assertEqual(len(self.store.data['sets']),1)

    def test_checkpoint_restores_battles_and_metadata_with_rollback(self):
        item=self.import_image(1);self.store.battles._save({'version':1,'rating_model':self.store.battles.MODEL,'boards':{}})
        cp=self.store.create_checkpoint({});self.store.set_favorite(item['id'],True)
        plan=self.store.checkpoint_preview({'id':cp['id']});self.assertEqual(plan['missing_media'],[])
        self.store.set_crop(item['id'],.1,.1)
        with self.assertRaisesRegex(ValueError,'State changed'):self.store.checkpoint_restore({'id':cp['id'],'token':plan['token']})
        plan=self.store.checkpoint_preview({'id':cp['id']});result=self.store.checkpoint_restore({'id':cp['id'],'token':plan['token']})
        self.assertFalse(self.store.media_item(item['id'])['favorite']);self.assertEqual(self.store.media_item(item['id'])['crop_top'],0)
        self.assertTrue((self.store.backup_dir/('checkpoint-'+result['rollback']+'.zip')).exists())

    def test_checkpoint_with_originals_recovers_missing_file(self):
        item=self.import_image(2);cp=self.store.create_checkpoint({'include_media':True});path=self.store.root/item['stored_rel'];content=path.read_bytes();path.unlink()
        plan=self.store.checkpoint_preview({'id':cp['id']});self.assertEqual(plan['missing_media'],[])
        self.store.checkpoint_restore({'id':cp['id'],'token':plan['token']});self.assertEqual(path.read_bytes(),content)

    def test_restart_rolls_back_interrupted_restore(self):
        item=self.import_image(3);before=self.store.db_path.read_bytes();journal=self.store.root/'.restore-pending';journal.mkdir();(journal/'library.json').write_bytes(before);(journal/'ready').write_text('1')
        self.store.set_favorite(item['id'],True)
        reopened=type(self.store)(self.store.root);self.assertFalse(reopened.media_item(item['id'])['favorite']);self.assertFalse(journal.exists())

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg fixture unavailable')
    def test_video_reference_preview_restore_and_conflicts(self):
        path=self.store.root/'fixture.mp4'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=128x96:rate=10:duration=1','-c:v','libx264',str(path)],check=True)
        clip,_=self.store.import_bytes(path.read_bytes(),'clip.mp4',self.character['id'],[],{},'video/mp4')
        mid=clip['id']
        def ref(action,**params):
            args=dict(video_sha256=clip['sha256'],character_id=clip['character_id'],action=action)
            return self.store.video_workflow(mid,'reference',{**args,**params})
        def key(frame):
            return {k:frame[k] for k in ('seconds','sha256')}
        self.assertEqual(ref('inspect'),dict(current=None,previous=None))
        with self.assertRaises(ValueError):ref('inspect',character_id='wrong')
        first=self.store.video_workflow(mid,'frame',{'seconds':.2})['video_match_frame']
        history=copy.deepcopy(self.store.data['undo_history'])
        preview=ref('preview',expected=key(first),seconds=.6)
        save=dict(expected=key(first),choice=key(preview),seconds=.6)
        with self.assertRaises(ValueError):ref('save',**{**save,'seconds':.4})
        self.assertEqual(self.store.data['undo_history'],history)
        second=ref('save',**save)['video_match_frame']
        with self.assertRaises(ValueError):ref('save',**save)
        loop={'start':.1,'end':.8}
        self.store.video_workflow(mid,'loop',dict(loop=loop))
        self.store.set_favorite(mid,True)
        restore=dict(expected=key(second),choice=key(first))
        self.assertEqual(key(ref('inspect')['previous']),key(first))
        picture=self.store.root/first['stored_rel']
        jpeg=picture.read_bytes()
        picture.write_bytes(b'wrong')
        self.assertIsNone(ref('inspect')['previous'])
        with self.assertRaises(ValueError):ref('restore',**restore)
        picture.write_bytes(jpeg)
        source=self.store.root/clip['stored_rel']
        source.write_bytes(bytes(path.stat().st_size))
        with self.assertRaises(ValueError):ref('restore',**restore)
        source.write_bytes(path.read_bytes())
        restored=ref('restore',**restore)
        self.assertTrue(restored['favorite'])
        self.assertEqual(restored['video_loop'],loop)
        self.assertEqual(restored['video_match_frame'],first)
        self.store.undo_last(self.store.data['undo_history'][-1]['id'])
        self.assertEqual(key(ref('inspect')['current']),key(second))
        self.store.clear_undo_history(self.store.data['undo_history'][-1]['id'])
        self.assertIsNone(ref('inspect')['previous'])
        with self.assertRaises(ValueError):ref('restore',**restore)
        with self.assertRaises(ValueError):ref('release',expected=key(second))
        with self.assertRaises(ValueError):ref('release',expected=key(first),confirmed=True)
        self.assertEqual(key(ref('inspect')['current']),key(second))
        self.assertIsNone(ref('release',expected=key(second),confirmed=True)['video_match_frame'])
        self.assertEqual(key(ref('inspect')['previous']),key(second))
        self.assertEqual(ref('restore',expected=None,choice=key(second))['video_match_frame'],second)
        self.assertEqual(source.read_bytes(),path.read_bytes())
        self.assertEqual(picture.read_bytes(),jpeg)

    def test_loop_validation_persistence_and_undo(self):
        video,_=self.store.import_bytes(b'video','clip.mp4',self.character['id'],[],{},'video/mp4')
        for loop in ({'start':4,'end':3},{'start':-1,'end':4},{'start':1,'end':float('nan')}):
            with self.assertRaises(ValueError):self.store.video_workflow(video['id'],'loop',{'loop':loop})
        saved=self.store.video_workflow(video['id'],'loop',{'loop':{'start':3,'end':4}})
        self.assertEqual(saved['video_loop'],{'start':3,'end':4})
        self.assertEqual(type(self.store)(self.store.root).media_item(video['id'])['video_loop'],saved['video_loop'])
        self.assertEqual(self.store.undo_history()['entries'][0]['label'],'Change video loop')

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg fixture unavailable')
    def test_video_tracks_follow_the_first_default_and_ignore_covers(self):
        import io
        from PIL import Image

        choose=fixtures.RUNTIME['video_stream_override']
        tracks='  Stream #0:1: Video: h264\n  Stream #0:3(eng): Video: h264'
        self.assertIsNone(choose(tracks))
        self.assertIsNone(choose(tracks+' (default) (attached pic)'))
        self.assertEqual(choose(tracks+' (default)'),3)
        for default,color,seconds in [(0,'red',.4),(1,'blue',.5)]:
            with self.subTest(default=default):
                path=self.store.root/f'tracks-{default}.mp4'
                subprocess.run(['ffmpeg','-hide_banner','-loglevel','error',
                    '-f','lavfi','-i','color=red:size=64x48:rate=5:duration=2',
                    '-f','lavfi','-i','color=blue:size=128x96:rate=10:duration=2',
                    '-map','0:v','-map','1:v','-c:v','libx264',
                    '-disposition:v:0','default' if default==0 else '0',
                    '-disposition:v:1','default' if default==1 else '0',str(path)],check=True)
                frame=fixtures.RUNTIME['video_frame_data'](path,.59,self.store.root/'.video-tools',capture=True)
                self.assertAlmostEqual(frame['seconds'],seconds)
                with Image.open(io.BytesIO(frame['image'])) as image:
                    red,_,blue=image.convert('RGB').getpixel((10,10))
                    self.assertEqual('red' if red>blue else 'blue',color)

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg fixture unavailable')
    def test_late_frame_on_offset_timeline_matches_saved_pixels(self):
        import io
        from PIL import Image

        # One white frame at player time 11.35, far from the only keyframe.
        path=self.store.root/'offset.mp4'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i',
                        'color=black:size=64x48:rate=10:duration=14','-vf',
                        "drawbox=color=white:t=fill:enable='eq(n,101)'",
                        '-c:v','libx264','-g','300','-sc_threshold','0','-output_ts_offset','1.25',str(path)],
                       check=True)
        capture=fixtures.RUNTIME['video_frame_data']
        for direction in (0,-1,1):
            with self.subTest(direction=direction):
                frame=capture(path,11.39,self.store.root/'.video-tools',direction,capture=True)
                self.assertAlmostEqual(frame['seconds'],11.35+direction/10,places=4)
                with Image.open(io.BytesIO(frame['image'])) as image:
                    lo,hi=image.convert('L').getextrema()
                    if direction==0:
                        self.assertGreater(lo,220)
                    else:
                        self.assertLess(hi,35)

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg fixture unavailable')
    def test_real_video_frame_timestamps_and_source_attachment(self):
        path=self.store.root/'fixture.mp4'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc=size=128x96:rate=10:duration=1','-c:v','libx264','-pix_fmt','yuv420p',str(path)],check=True)
        video,_=self.store.import_bytes(path.read_bytes(),'clip.mp4',self.character['id'],[],{},'video/mp4')
        step=self.store.video_workflow(video['id'],'step',{'seconds':.3,'direction':1});self.assertAlmostEqual(step['seconds'],.4)
        prev=self.store.video_workflow(video['id'],'step',{'seconds':.3,'direction':-1});self.assertAlmostEqual(prev['seconds'],.2)
        frame=self.store.video_workflow(video['id'],'frame',{'seconds':.35})['video_match_frame'];self.assertAlmostEqual(frame['seconds'],.3)
        self.assertEqual(frame['video_sha256'],video['sha256']);self.assertEqual(len(self.store.data['media']),1)
        self.assertTrue((self.store.root/frame['stored_rel']).is_file())
        draft={'format':'folder-organizer-2','scope':'video-test','source_catalog':{'v':{'id':'v','sha':video['sha256'],'path':str(path),'frame_seconds':.2}},
               'sets':[{'id':'clip-set','name':'Clip set','members':['v'],'saved':True}]}
        def preview():
            return self.store.organizer_preview({'character_id':self.character['id'],'draft':draft})
        def refused():
            plan=preview()
            with self.assertRaisesRegex(ValueError,'(?i)reference|frame'):
                self.store.organizer_apply({'token':plan['token']})
            self.assertFalse(self.store.data.get('sets'))
        # Neither a bare timestamp nor a verified but different reference may replace the selection.
        selected=copy.deepcopy(frame)
        undo_id=self.store.data['undo_history'][-1]['id']
        refused()
        self.assertEqual(self.store.media_item(video['id'])['video_match_frame'],selected)
        evidence=fixtures.RUNTIME['video_frame_data'](path,.2,self.store.root/'.video-tools',capture=True)
        expected=hashlib.sha256(evidence['image']).hexdigest()
        record=draft['source_catalog']['v']
        record.update(media_type='video',analysis_sha=expected)
        refused()
        # Identical saved reference bytes cannot stand in for a damaged original.
        original=self.store.root/video['stored_rel']
        content=original.read_bytes()
        record.update(frame_seconds=selected['seconds'],analysis_sha=selected['sha256'])
        original.unlink()
        refused()
        original.write_bytes(bytes(len(content)))
        refused()
        original.write_bytes(content)
        # A change between verification and commit must also be caught.
        hash_file=self.store._hash_file
        def change_after_hash(file):
            value=hash_file(file)
            if file==original:original.write_bytes(content+b'x')
            return value
        with patch.object(self.store,'_hash_file',side_effect=change_after_hash):
            refused()
        original.write_bytes(content)
        record.update(frame_seconds=.2,analysis_sha=expected)
        self.assertEqual(self.store.media_item(video['id'])['video_match_frame'],selected)
        self.store.undo_last(undo_id)
        record['analysis_sha']='0'*64
        refused()
        self.assertFalse(self.store.media_item(video['id']).get('video_match_frame'))
        record['analysis_sha']=expected
        plan=preview()
        self.assertEqual(plan['imports'],[])
        self.store.organizer_apply({'token':plan['token']})
        frame=self.store.media_item(video['id'])['video_match_frame'];self.assertAlmostEqual(frame['seconds'],.2)
        self.assertEqual(frame['sha256'],expected)
        cp=self.store.create_checkpoint({})
        target=self.store.root/frame['stored_rel'];data=target.read_bytes();target.unlink()
        self.assertEqual(data,evidence['image'])
        plan=self.store.checkpoint_preview({'id':cp['id']})
        self.store.checkpoint_restore({'id':cp['id'],'token':plan['token']})
        self.assertEqual(target.read_bytes(),data)

    def test_vote_releases_library_lock_and_rejects_stale_snapshot(self):
        for i in range(4):self.import_image(i)
        battle=self.store.battles;state=battle.request('start',{'character_id':self.character['id'],'kind':'images'})
        entered=threading.Event();finish=threading.Event();errors=[];original=battle._fit_history
        def slow(board):entered.set();self.assertTrue(finish.wait(5));return original(board)
        def vote():
            try:battle.request('vote',{'character_id':self.character['id'],'kind':'images','revision':state['revision'],'pair_id':state['session']['pair']['id'],'outcome':'left'})
            except Exception as e:errors.append(e)
        with patch.object(battle,'_fit_history',side_effect=slow):
            worker=threading.Thread(target=vote);worker.start();self.assertTrue(entered.wait(3))
            acquired=self.store.lock.acquire(timeout=1);self.assertTrue(acquired,'Vote blocked library metadata')
            if acquired:
                try:self.store.set_favorite(self.store.data['media'][0]['id'],True)
                finally:self.store.lock.release()
            finish.set();worker.join(5);self.assertFalse(worker.is_alive())
        self.assertEqual(len(errors),1);self.assertIn('not saved',str(errors[0]));self.assertEqual(battle.request('state',{'character_id':self.character['id'],'kind':'images'})['votes'],0)

if __name__=='__main__':unittest.main()
