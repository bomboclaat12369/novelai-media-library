"""Real HTTP integration; skipped when companion source is unavailable."""
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import Engine,sha256
from library_bridge import LibraryClient
from test_engine import artwork

SOURCE=Path(os.environ.get('NAI_RUNTIME_SOURCE',Path(__file__).resolve().parents[2]/'runtime-src/companion-runtime.pyw'))
RUNTIME=runpy.run_path(str(SOURCE)) if SOURCE.exists() else None

@unittest.skipUnless(RUNTIME,'Companion source required for integration tests')
class LibraryWorkflowTests(unittest.TestCase):
    def setUp(self,old_quality=70):
        self.old_quality=old_quality
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.source=self.base/'downloads';self.source.mkdir()
        self.store=RUNTIME['LibraryStore'](self.base/'library');self.store._queue_image_thumbnail=lambda *a:None
        self.owner=self.store.add_character('Nikki');im=artwork();old=io.BytesIO();im.resize((320,420)).save(old,'JPEG',quality=self.old_quality)
        self.item=self.store.import_bytes(old.getvalue(),'old.jpg',self.owner['id'],[],{},'image/jpeg')[0]
        self.item.update(favorite=True,in_all=False);self.group=self.store.create_set(self.owner['id'],'Blue Dress',[self.item['id']]);self.store.save()
        self.oldsha=self.item['sha256'];self.new=self.source/'better.png';im.save(self.new)
        deleted=self.store.import_bytes(b'leftover','deleted.png',self.owner['id'],[],{},'image/png')[0];self.store.delete_media(deleted['id'])
        self.server=ThreadingHTTPServer(('127.0.0.1',0),RUNTIME['MediaHandler']);self.server.store=self.store
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True);self.worker.start()
        self.client=LibraryClient(self.server.server_port);self.engine=Engine(self.base/'state');self.engine.library=self.client
        self.catalog=self.client.catalog(self.owner['id']);self.scan()
    def tearDown(self):
        if self.engine.thread:self.engine.thread.join(20)
        self.server.shutdown();self.server.server_close();self.worker.join();self.temp.cleanup()
    def scan(self):
        self.engine.start([str(self.source)],[],'balanced',self.owner['id'],self.catalog['library_id']);self.engine.thread.join(20)
        self.assertEqual(self.engine.status['phase'],'Scan complete')
    def choices(self):
        group=self.engine.groups()['groups'][0];files=self.engine.groups(group['id'])['files']
        return group['id'],next(r for r in files if not r['reference']),next(r for r in files if r['library'])
    def replace(self):
        group,source,target=self.choices();return self.engine.replace_library(group,source['id'],target['id'],self.engine.revision)
    def test_missing_library_folder_reference_uses_verified_current_slot(self):
        from download_posts import library_relinks,current_library_paths
        mid=self.item['id']
        path=self.base/(mid+'_new.jpg')
        self.new.rename(path)
        row=dict(id=mid,path=str(path),sha=sha256(path),character_id=self.owner['id'])
        old=self.oldsha
        item=dict(id=old,sha=old,path=str(self.base/(mid+'_old.jpg')),reference=True,
                  sources={'folder':{}},existing_sets=['blue'],origins=[{'post_id':'123'}],
                  analysis_sha=old,copies=[dict(sha=old)])
        catalog={old:item}
        self.assertFalse(library_relinks(catalog,[row],'other'))
        for digest in ('0'*64,row['sha']):
            links=library_relinks(catalog,[dict(row,sha=digest)],self.owner['id'])
            current_library_paths(catalog,self.engine,self.base/'absent',links)
            if digest!=row['sha']:self.assertEqual(catalog[old],item)
        current=catalog[old]
        self.assertEqual((current['id'],current['sha'],current['path']),(old,row['sha'],str(path)))
        self.assertEqual(current['existing_sets'],['blue'])
        self.assertEqual(current['origins'],item['origins'])
        self.assertEqual(current['retired_hashes'],[old])
        self.assertEqual(current['copies'],[])
        self.assertNotIn('analysis_sha',current)

    def test_existing_workbench_copy_routes_to_exact_library_item(self):
        from contextlib import closing
        from engine import stat_key
        from download_queue import DownloadQueue
        from download_posts import current_library_paths,attach,attach_versions
        from test_download_posts import receive
        import auto_download,auto_duplicates,json
        queue=DownloadQueue(self.engine.state_dir/'download-intake'/'linked')
        queue.auto_source='https://x.com/fixture'
        auto_download.setup(queue)
        library=next(r for r in self.catalog['files'] if r['id']==self.item['id'])
        original=Path(library['path'])
        copy=self.base/'Post 894151'/'source.jpg'
        copy.parent.mkdir()
        copy.write_bytes(original.read_bytes())
        mid='library:'+self.item['id']
        origin=dict(key='forum:smg:894151',kind='forum',post_id='894151',path=str(copy))
        item=dict(id=self.oldsha,sha=self.oldsha,path=str(original),stamp=stat_key(original),reference=True,
                  existing_sets=[self.group['id']],origins=[origin],sources={mid:{'kind':'library'},origin['key']:origin},
                  copies=[dict(path=str(copy),sha=self.oldsha,quarantine=False,reference=False)])
        current=dict(config=dict(character_id=self.owner['id'],roots=[str(copy.parent)]),source_catalog={self.oldsha:item})
        receive(queue,'incoming',123,1,'better.png',self.new.read_bytes())
        auto_duplicates.scan(queue,current,self.engine,lambda _:None,lambda:False)
        # Reproduce a 2.0.117 pair where a folder copy won the scanner's tie.
        with closing(queue.connect()) as db,db:
            key,raw=db.execute('SELECT id,evidence FROM auto_pairs WHERE decision IS NULL').fetchone()
            pair=json.loads(raw)
            target=next(f for f in pair['files'] if f['sha']==self.oldsha)
            target.update(library_id=None,path=str(copy),stamp=stat_key(copy))
            db.execute('UPDATE auto_pairs SET evidence=? WHERE id=?',(json.dumps(pair),key))
        def review(**body):
            return auto_duplicates.review(queue,current,self.engine,dict(view='groups',**body))
        item['sources']['library:ambiguous']={}
        self.assertFalse(review()['groups'][0]['files'][0]['library_info'])
        del item['sources']['library:ambiguous']
        item['copies'][0]['sha']='different-hash'
        self.assertFalse(review()['groups'][0]['files'][0]['library_info'])
        item['copies'][0]['sha']=self.oldsha
        group,=review()['groups']
        protected=next(r for r in group['files'] if r['reference'])
        self.assertEqual(protected['source'],'Media Library')
        self.assertEqual(protected['caption'],'Post 894151')
        self.assertEqual(protected['library_info']['sets'],['Blue Dress'])
        digest=sha256(self.new)
        result=review(choice='only',pairs=[key],sha=digest)
        self.assertEqual(result['count'],0)
        self.assertEqual(self.item['sha256'],digest)
        self.assertTrue(self.item['favorite'])
        self.assertEqual(self.group['media_ids'],[self.item['id']])
        self.assertEqual(sha256(copy),self.oldsha)
        catalog=dict(current['source_catalog'])
        current_library_paths(catalog,self.engine,queue.directory)
        attach(catalog,queue.database,{})
        attach_versions(catalog,self.engine,queue.directory)
        self.assertEqual(catalog[self.oldsha]['sha'],digest)
        self.assertEqual({o['post_id'] for o in catalog[self.oldsha]['origins']},{'894151','123'})
        reopened=review(choice='undo',expected=result['undo'])
        self.assertEqual(reopened['count'],1)
        self.assertEqual(self.item['sha256'],self.oldsha)
        self.assertEqual(sha256(queue.directory/'files'/(digest+'.png')),digest)
        self.assertEqual(sha256(copy),self.oldsha)

    def test_auto_download_replace_and_restore(self):
        import auto_download, auto_duplicates
        from download_queue import DownloadQueue
        from test_download_posts import receive
        queue=DownloadQueue(self.engine.state_dir/'download-intake'/'auto')
        queue.auto_source='https://x.com/fixture'
        auto_download.setup(queue)
        receive(queue,'incoming',123,1,'better.png',self.new.read_bytes())
        current=dict(config=dict(character_id=self.owner['id']))
        auto_duplicates.scan(queue,current,self.engine,lambda _:None,lambda:False)
        def review(**body):
            return auto_duplicates.review(queue,current,self.engine,dict(view='groups',**body))
        group,=review()['groups']
        self.assertEqual(next(r['library_info']['sets'] for r in group['files'] if r['reference']),['Blue Dress'])
        digest=sha256(self.new)
        original=queue.directory/'files'/(digest+'.png')
        plan=review(plan='visual')
        self.assertEqual(plan['moves'],[])
        if self.old_quality==70:
            self.assertEqual(plan['upgrades'],[])  # manual match only
        else:
            self.assertEqual(plan['upgrades'],[dict(source=digest,current=self.oldsha,pair=group['id'])])
        self.assertEqual(self.item['sha256'],self.oldsha)
        self.assertTrue(original.exists())
        result=review(choice='replace',pair=group['id'],sha=digest)
        self.assertEqual(result['count'],0)
        self.assertEqual(self.item['sha256'],digest)
        self.assertTrue(self.item['favorite'])
        self.assertEqual(self.group['media_ids'],[self.item['id']])
        self.assertFalse(original.exists())
        self.assertEqual(queue.stored('incoming'),'complete')
        restored=review(choice='undo',expected=result['undo'])
        self.assertEqual(restored['count'],1)
        self.assertEqual(self.item['sha256'],self.oldsha)
        self.assertEqual(sha256(original),digest)
        selected=review(choice='only',pairs=[group['id']],sha=digest)
        self.assertEqual(self.item['sha256'],digest)
        self.assertEqual(self.group['media_ids'],[self.item['id']])
        self.assertTrue(self.item['favorite'])
        from download_posts import current_library_paths,attach
        cached={self.oldsha:dict(id=self.oldsha,sha=self.oldsha,origins=[],copies=[],
                                 sources={'library:'+self.item['id']:{}},path='old')}
        current_library_paths(cached,self.engine,queue.directory)
        attach(cached,queue.database,{})
        self.assertEqual(cached[self.oldsha]['sha'],digest)
        self.assertEqual(cached[self.oldsha]['origins'][0]['post_id'],'123')
        review(choice='undo',expected=selected['undo'])
        self.assertEqual(self.item['sha256'],self.oldsha)
        review(choice='both',pair=group['id'])

    def check_verified_upgrade(self):
        group,source,current=self.choices()
        for preview in (True,False):
            self.engine.start_verified(self.engine.revision,preview=preview)
            self.engine.thread.join(15)
            plan=self.engine.verified_preview()
            self.assertEqual(plan['automatic'],not preview)
            self.assertEqual(plan['moves'],[])
            upgrade,=plan['upgrades']
            self.assertEqual((upgrade['source']['id'],upgrade['current']['id']),(source['id'],current['id']))
            with self.assertRaises(ValueError):
                self.engine.apply_verified_preview(plan['token'],[source['id']])
            self.assertTrue(self.new.exists())
            self.assertEqual(self.item['sha256'],self.oldsha)
        self.engine.replace_library(upgrade['group'],source['id'],current['id'],plan['revision'])
        self.assertEqual(self.item['sha256'],source['sha'])
        self.assertEqual(self.group['media_ids'],[self.item['id']])
        self.engine.undo()
        self.assertEqual(self.item['sha256'],self.oldsha)
        self.assertTrue(self.new.exists())

    def test_compare_replace_quarantine_undo_through_http(self):
        self.assertEqual(self.engine.view()['stats']['total'],2)
        group,source,target=self.choices();self.assertEqual(json.loads(target['library'])['sets'],['Blue Dress'])
        self.replace();self.assertFalse(self.new.exists());self.assertEqual(self.item['sha256'],source['sha'])
        self.assertTrue(self.item['favorite']);self.assertFalse(self.item['in_all']);self.assertEqual(self.group['media_ids'],[self.item['id']])
        self.engine.undo();self.assertTrue(self.new.exists());self.assertEqual(self.item['sha256'],self.oldsha)
        self.assertEqual(self.engine.view()['stats']['moved'],0)
    def test_download_version_choice_preserves_intake_and_existing_card(self):
        self.check_download_replacement(confirm_match=True)

    def test_download_batch_replaces_same_card_with_manual_frame_and_vote(self):
        self.check_download_replacement(confirm_match=False)

    def check_download_replacement(self, confirm_match):
        from bulk.workbench import Workbench
        from organizer import Organizer
        from engine import stat_key
        from download_posts import database, compare_downloads
        from download_queue import DownloadQueue
        from test_download_posts import receive
        cid = self.owner['id']
        mid = self.item['id']
        self.item['in_all'] = True
        alternate = io.BytesIO()
        artwork(93).save(alternate,'PNG')
        self.store.import_bytes(alternate.getvalue(),'other.png',cid,[],{},'image/png')
        self.store.save()
        board = {'character_id':cid,'kind':'images'}
        state = self.store.battles.request('start',board)
        self.store.battles.request('vote',dict(board,revision=state['revision'],pair_id=state['session']['pair']['id'],outcome='left'))
        def ratings():
            return {r['id']:(r['rating'],r['played']) for r in self.store.battles.request('summary',board)['entries']}
        before = ratings()
        self.assertGreater(before[mid][1],0)
        def collection(action='state',**params):
            return self.store.collection_request(action,dict(character_id=cid,**params))['collection']
        key = 'image:'+mid
        frame = collection('frame',revision=collection()['revision'],key=key,media_id=mid,
                           frame={'x':9,'y':12,'fit':'contain','zoom':1.3})['frames'][key]
        photo = next(r for r in self.catalog['files'] if r['id']==mid)
        origin = {'key':'library:'+mid,'kind':'library','label':'Media Library','path':photo['path'],'quarantine':False}
        bulk = Workbench(self.engine)
        bulk.current = {'id':'batch','config':{'roots':[],'character_id':cid},'items':{},'source_catalog':{
            self.oldsha:{'id':self.oldsha,'sha':self.oldsha,'path':photo['path'],'stamp':stat_key(Path(photo['path'])),
                'sources':{origin['key']:origin},'origins':[origin],'copies':[],'reference':True}},
            'library_sets':{},'proposals':[]}
        organizer = Organizer(self.engine,bulk)
        queue = DownloadQueue(database(self.engine.state_dir,bulk.current).parent)
        receive(queue,'hires',102,1,'better.png',self.new.read_bytes())
        organizer.bind()
        compare_downloads(organizer,{'job':'batch','scope':organizer.scope})
        self.engine.thread.join(30)
        self.assertEqual(self.engine.status['phase'],'Scan complete')
        if confirm_match:
            from download_posts import confirm_version
            group, source, target = self.choices()
            result = confirm_version(organizer, dict(group=group, revision=self.engine.revision,
                                     preferred=source['id'],other=target['id']))
            self.assertIn('Both versions',result['message'])
            self.assertTrue(Path(source['path']).is_file())
            with self.engine.db() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM download_version_choices').fetchone()[0],1)
        else:
            self.replace()
        organizer.bind(check_downloads=True)
        self.assertEqual(organizer.post_ids('forum:smg:102'),[self.oldsha])
        self.assertEqual(sha256(organizer.original_path(self.oldsha)),sha256(self.new))
        self.assertEqual(self.group['media_ids'],[mid])
        self.assertEqual(self.item['original_name'],'better.png')
        self.assertEqual(collection()['frames'][key],frame)
        self.assertEqual(ratings(),before)
        self.assertEqual(queue.stored('hires'),'complete' if confirm_match else 'quarantined')
        receive(queue,'another-host-id',103,4,'different-name.png',self.new.read_bytes())
        self.assertEqual(queue.stored('another-host-id'),'complete' if confirm_match else 'quarantined')
        self.assertEqual((queue.directory/'files'/(sha256(self.new)+'.png')).exists(), confirm_match)
        organizer.bind(check_downloads=True)
        self.assertEqual(organizer.post_ids('forum:smg:103'),[self.oldsha])
        self.engine.undo()
        organizer.bind(check_downloads=True)
        self.assertEqual(sha256(organizer.original_path(self.oldsha)),self.oldsha)
        self.assertEqual(queue.stored('hires'),'complete')
        self.assertEqual(queue.stored('another-host-id'),'complete')
        self.assertEqual(ratings(),before)
        self.assertEqual(collection()['frames'][key],frame)
    def test_lost_response_retry_after_restart_is_idempotent(self):
        actual=self.client.replace
        def lost(*args,**kwargs):actual(*args,**kwargs);raise OSError('response lost')
        with patch.object(self.client,'replace',side_effect=lost):
            with self.assertRaisesRegex(OSError,'response lost'):self.replace()
        self.assertTrue(self.new.exists());self.assertEqual(len(self.store.data['duplicate_replacements']),1)
        self.engine=Engine(self.base/'state');self.engine.library=self.client
        self.engine.resume_replacements();self.assertFalse(self.new.exists());self.assertEqual(len(self.store.data['duplicate_replacements']),1)
        self.engine.undo();self.assertTrue(self.new.exists());self.assertEqual(self.item['sha256'],self.oldsha)
    def test_quarantine_failure_recovery_and_occupied_undo(self):
        with patch.object(self.engine,'_move_records',side_effect=OSError('locked download')):
            with self.assertRaisesRegex(OSError,'locked'):self.replace()
        self.assertTrue(self.new.exists());self.assertEqual(self.item['sha256'],sha256(self.new))
        self.engine.resume_replacements();self.assertFalse(self.new.exists())
        self.new.write_bytes(b'new download occupies path')
        with self.assertRaisesRegex(ValueError,'occupied'):self.engine.undo()
        self.assertNotEqual(self.item['sha256'],self.oldsha)
        self.new.unlink();self.engine.resume_replacements();self.assertTrue(self.new.exists());self.assertEqual(self.item['sha256'],self.oldsha)
    def test_deleted_reference_blocks_actions(self):
        self.store.delete_media(self.item['id'])
        with self.assertRaisesRegex(ValueError,'no longer in the library'):self.replace()
        self.assertTrue(self.new.exists());self.assertEqual(self.engine.view()['stats']['moved'],0)

@unittest.skipUnless(RUNTIME,'Companion source required for integration tests')
class VerifiedUpgrades(unittest.TestCase):
    def setUp(self):
        LibraryWorkflowTests.setUp(self,old_quality=98)
    tearDown=LibraryWorkflowTests.tearDown
    scan=LibraryWorkflowTests.scan
    choices=LibraryWorkflowTests.choices
    def test_mixed_preview_keeps_upgrade_separate_from_lower_resolution_moves(self):
        small=self.source/'small.png'
        artwork().resize((320,420)).save(small)
        self.scan()
        self.engine.start_verified(self.engine.revision,preview=True)
        self.engine.thread.join(15)
        plan=self.engine.verified_preview()
        candidate,=plan['upgrades']
        move,=plan['moves']
        self.assertEqual(candidate['source']['id'],move['keeper']['id'])
        self.assertEqual(Path(move['target']['path']),small)
        self.engine.apply_verified_preview(plan['token'],[move['target']['id']])
        self.engine.thread.join(15)
        self.assertFalse(small.exists())
        self.assertTrue(self.new.exists())
        self.assertEqual(self.item['sha256'],self.oldsha)
        self.engine.undo()
        self.engine.thread.join(15)
        self.assertTrue(small.exists())

    test_regular_upgrade=LibraryWorkflowTests.check_verified_upgrade
    test_auto_upgrade=LibraryWorkflowTests.test_auto_download_replace_and_restore

if __name__=='__main__':unittest.main()
