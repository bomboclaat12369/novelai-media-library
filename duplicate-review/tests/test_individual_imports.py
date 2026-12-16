import copy,json,tempfile,threading,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from test_organizer import fixture
from organizer import Organizer,runtime_helpers
from library_bridge import LibraryClient
from app import make_server

class IndividualQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.engine,self.bulk,self.org,self.ids=fixture(self.temp.name)
        self.bulk.current['config']['character_id']='nikki';self.bulk.persist();self.org.bind()
    def tearDown(self):self.temp.cleanup()
    def call(self,action,**body):return self.org.mutate(action,{'job':self.bulk.current['id'],'revision':self.org.state().get('revision',0),**body})
    def queue(self,ids=None,**options):return self.call('queue_individuals',ids=ids or [self.ids[3]],options={'destination':'main',**options},character_id='nikki')

    def test_individual_queue_is_not_set_membership_and_persists_with_undo(self):
        before=self.org.sets();self.queue();self.assertEqual(self.org.sets(),before)
        reopened=Organizer(self.engine,self.bulk);self.assertEqual(reopened.summary()['individuals'][0]['id'],self.ids[3])
        self.assertEqual(reopened.page('imports','imports')['ids'],[self.ids[3]])
        self.call('remove_individuals',ids=[self.ids[3]]);self.assertFalse(self.org.summary()['individuals'])
        self.call('undo');self.assertEqual(self.org.summary()['individuals'][0]['id'],self.ids[3])
        self.call('undo');self.assertFalse(self.org.summary()['individuals'])

    def test_queue_follows_verified_keeper_and_records_history(self):
        self.queue(favorite=True);original=self.ids[3]
        record=self.bulk.current['source_catalog'].pop(original);record=copy.deepcopy(record);record.update(id='b'*64,sha='b'*64);record['copies'].append({'sha':original});self.bulk.current['source_catalog'][record['id']]=record
        self.org.bound=None;result=self.org.summary()['individuals'];self.assertEqual(result[0]['id'],'b'*64);self.assertTrue(result[0]['options']['favorite'])
        export=self.org.export();self.assertTrue(export['individuals'])
        with self.org.db() as db:
            self.assertTrue(any(r['kind']=='organizer.individual_import' for r in runtime_helpers()['TrackingJournal'].rows(db)))

    def test_unavailable_entry_explicit_removal_and_restore(self):
        self.queue();self.call('discard',ids=[self.ids[3]])
        row=self.org.summary()['individuals'][0];self.assertIsNone(row['id'])
        self.call('remove_individuals',ids=[],keys=[row['key']]);self.assertFalse(self.org.summary()['individuals'])
        self.call('undo');self.assertIsNone(self.org.summary()['individuals'][0]['id'])
        self.call('restore_discard',ids=[self.ids[3]]);self.assertEqual(self.org.page('imports','imports')['ids'],[self.ids[3]])

    def test_girl_isolation_and_stale_revision(self):
        self.queue();self.bulk.current['id']='other';self.bulk.current['config']['roots']=['other'];self.bulk.current['config']['character_id']='alice';self.org.bound=None
        self.assertEqual(self.org.summary()['individuals'],[])
        with self.assertRaisesRegex(ValueError,'another girl'):self.queue()
        with self.assertRaisesRegex(ValueError,'another window'):self.org.mutate('queue_individuals',{'job':'other','revision':999,'ids':[self.ids[3]],'options':{}})

    def test_all_images_and_original_resolution_are_read_only(self):
        before=self.org.sets();page=self.org.page('all_images','all_images');self.assertEqual(len(page['ids']),18)
        path=self.org.original_path(self.ids[3]);self.assertEqual(path.read_bytes(),Path(self.org.catalog[self.ids[3]]['path']).read_bytes());self.assertEqual(self.org.sets(),before)
        path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'changed'):self.org.original_path(self.ids[3])

    def test_pre_queue_checkpoint_restores_empty_queue_and_retains_history(self):
        import sqlite3
        from checkpoints import Checkpoints
        directory=Path(self.temp.name)/'old-snapshot';directory.mkdir()
        with closing(sqlite3.connect(self.org.path)) as src,closing(sqlite3.connect(directory/'organizer.sqlite3')) as dst,dst:
            src.backup(dst);dst.execute('DROP TABLE individual_imports')
        self.queue();Checkpoints(self.engine,self.bulk,self.org).install_databases(directory)
        self.assertFalse(self.org.summary()['individuals']);self.queue();self.assertEqual(len(self.org.summary()['individuals']),1)

class IndividualHTTPTests(unittest.TestCase):
    def test_reference_old_transfer_subset_and_individual(self):
        state=self.request('state')
        job=state['job']
        owner=self.owner['id']
        a,b,c,d=self.ids[2:6]
        state=self.request('save',dict(job=job,revision=state['state']['revision'],name='Mixed',ids=[a,b]))
        self.request('queue_individuals',dict(job=job,revision=state['state']['revision'],
            ids=[c],options={'destination':'main','reference_old':True},character_id=owner))
        plan=self.request('transfer-preview',dict(job=job))
        self.assertEqual(plan['reference_flags'],1)
        self.assertEqual(set(plan['sets'][0]['reference_photos']),{a,b})
        self.assertTrue(plan['individuals'][0]['options']['reference_old'])
        scope=dict(job=job,token=plan['token'])
        for row in plan['imports']:
            self.request('transfer-import',dict(scope,id=row['id']))
        with self.assertRaises(HTTPError):
            self.request('transfer-apply',dict(scope,old_photos=[d]))
        self.assertFalse(any(m.get('reference_old') for m in self.store.data['media']))
        receipt=self.request('transfer-apply',dict(scope,old_photos=[b]))
        self.assertEqual(receipt['marked_old'],2)
        self.assertEqual(receipt,self.request('transfer-apply',dict(scope,old_photos=[b])))
        self.assertEqual({m['sha256'] for m in self.store.data['media'] if m.get('reference_old')},
                         {self.server.organizer.catalog[i]['sha'] for i in (b,c)})

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.engine,bulk,org,self.ids=fixture(self.temp.name)
        runtime=runtime_helpers();self.store=runtime['LibraryStore'](Path(self.temp.name)/'library');self.owner=self.store.add_character('Nikki')
        handler=type('Handler',(runtime['MediaHandler'],),{'store':self.store})
        self.library_server=ThreadingHTTPServer(('127.0.0.1',0),handler);self.library_thread=threading.Thread(target=self.library_server.serve_forever,daemon=True);self.library_thread.start()
        self.engine.library=LibraryClient(self.library_server.server_port);bulk.current['config']['character_id']=self.owner['id'];bulk.persist()
        self.server=make_server(self.engine,token='test-solo');self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.library_server.shutdown();self.library_server.server_close();self.library_thread.join()
        if self.store._thumbnail_worker:
            self.store._thumbnail_queue.join()
            self.store._thumbnail_queue.put(None)
            self.store._thumbnail_worker.join(timeout=5)
        self.temp.cleanup()
    def request(self,route,body=None,raw=False):
        request=Request('http://127.0.0.1:'+str(self.server.server_port)+'/api/organizer/'+route,data=json.dumps(body).encode() if body is not None else None,headers={'X-Review-Token':'test-solo','Content-Type':'application/json'})
        with urlopen(request) as response:return response.read() if raw else json.load(response)

    def test_solo_main_over_real_http_and_checkpoint_receipt(self):
        state=self.request('state');job=state['job'];catalog=self.request('import-catalog',{'job':job});self.assertEqual(catalog['name'],'Nikki')
        created=self.request('import-category-create',{'job':job,'character_id':self.owner['id'],'name':'New category'});self.assertIn(created['id'],[c['id'] for c in self.store.character(self.owner['id'])['categories']])
        state=self.request('queue_individuals',{'job':job,'revision':state['state']['revision'],'ids':self.ids[2:5],'options':{'destination':'main','favorite':True},'character_id':self.owner['id'],'library_instance':catalog['library_instance']})
        before=self.request('original?id='+self.ids[2],raw=True);self.assertEqual(before,Path(self.server.organizer.catalog[self.ids[2]]['path']).read_bytes())
        plan=self.request('transfer-preview',{'job':job,'include_sets':False});self.assertEqual(len(plan['individuals']),3)
        for row in plan['imports']:self.request('transfer-import',{'job':job,'token':plan['token'],'id':row['id']})
        result=self.request('transfer-apply',{'job':job,'token':plan['token']});self.assertEqual(result['sets'],0);self.assertEqual(len(self.store.data['media']),3)
        self.assertTrue(all(m['in_all'] and m['favorite'] for m in self.store.data['media']));self.assertFalse(self.request('state')['individuals'])
        self.assertTrue(self.server.organizer.individual_imports(include_applied=True)[0]['applied_at']);self.assertTrue(result['checkpoint'])
        self.assertTrue(all(Path(self.server.organizer.catalog[i]['path']).is_file() for i in self.ids[2:5]))

    def test_main_shortcut_and_combined_import_keep_independent_review_choices(self):
        org=self.server.organizer
        state=self.request('state')
        job,scope=state['job'],state['scope']

        def change(route,**fields):
            nonlocal state
            state=self.request(route,{'job':job,'scope':scope,'revision':state['state']['revision'],**fields})
            return state

        owner=self.owner['id']
        catalog=self.request('import-catalog',{'job':job})
        category=self.request('import-category-create',{'job':job,'character_id':owner,'name':'Portraits'})
        focus,held,discarded,queued,next_photo,reviewed,set_only=self.ids[2:9]
        change('save',name='Ready shoot',ids=[focus,set_only])
        ready=next(g for g in state['sets'] if g['name']=='Ready Shoot')
        change('save',name='Held shoot',ids=[held],hold_for_review=True)
        held_set=next(g for g in state['sets'] if g.get('under_review'))['id']
        change('discard',ids=[discarded])
        change('queue_individuals',ids=[queued],options={'destination':'main','favorite':True},character_id=owner)
        self.request('draft',{'job':job,'scope':scope,'revision':state['state']['revision'],
            'ids':[reviewed,focus],'target':ready['id'],'new_name':'Keep this draft'})
        preset=change('set_main_preset',character_id=owner,library_instance=catalog['library_instance'],categories=[category['id']])
        self.assertEqual(preset['state']['main_preset']['category_names'],['Portraits'])
        reopened=Organizer(self.engine,org.bulk)
        self.assertEqual(reopened.summary()['state']['main_preset'],preset['state']['main_preset'])
        originals={i:Path(org.catalog[i]['path']).read_bytes() for i in (focus,held,discarded,queued,set_only)}
        expected_selection=[reviewed,focus]

        queued_result=change('queue_main_preset',ids=[focus,held,discarded,queued],following=[held,discarded,queued,next_photo])
        self.assertEqual(queued_result['main_preset_result'],{'queued':1,'skipped':3,'next_id':next_photo})
        self.assertEqual(queued_result['state']['selection'],expected_selection)
        self.assertEqual(queued_result['state']['target'],ready['id'])
        self.assertEqual(queued_result['state']['new_name'],'Keep this draft')
        self.assertEqual(change('undo')['state']['selection'],expected_selection)
        self.assertEqual([r['id'] for r in state['individuals']],[queued])
        change('queue_main_preset',ids=[focus])
        revision=state['state']['revision']
        self.assertEqual(change('queue_main_preset',ids=[focus])['main_preset_result']['queued'],0)
        self.assertEqual(state['state']['revision'],revision)

        plan=self.request('transfer-preview',{'job':job,'include_sets':True,'include_individuals':True})
        self.assertEqual({g['id']:g['under_review'] for g in plan['sets']},{ready['id']:False,held_set:True})
        self.assertEqual({p['id'] for p in plan['individuals']},{focus,queued})
        self.assertEqual({p['id'] for p in plan['imports']},{focus,set_only,queued,held})
        for p in plan['imports']:
            self.request('transfer-import',{'job':job,'token':plan['token'],'id':p['id']})
        result=self.request('transfer-apply',{'job':job,'token':plan['token']})
        self.assertEqual(result['sets'],1)
        self.assertEqual(result['review_sets'],1)
        media={row['sha256']:row for row in self.store.data['media']}
        self.assertTrue(media[focus]['in_all'])
        self.assertIn(category['id'],media[focus]['categories'])
        self.assertTrue(media[queued]['favorite'])
        self.assertEqual(self.store.set_item(result['mapping'][ready['id']])['media_ids'],[media[focus]['id'],media[set_only]['id']])
        self.assertEqual(self.store.review_set_item(result['review_mapping'][held_set])['media_ids'],[media[held]['id']])
        refreshed=self.request('state')
        self.assertEqual(refreshed['state']['selection'],expected_selection)
        self.assertTrue(any(g.get('under_review') for g in refreshed['sets']))
        self.assertFalse(refreshed['individuals'])
        self.assertEqual({i:Path(org.catalog[i]['path']).read_bytes() for i in originals},originals)
        plan=self.request('transfer-preview',{'job':job,'include_sets':True,'include_individuals':True})
        self.assertEqual({(g['id'],g['action']) for g in plan['sets']},{(ready['id'],'unchanged'),(held_set,'unchanged')})
        self.assertFalse(plan['imports'])

    def test_main_shortcut_validates_current_categories_before_queueing_any_photo(self):
        state=self.request('state')
        job,scope=state['job'],state['scope']
        owner=self.owner['id']
        category=self.store.add_category(owner,'Portraits')
        keep=self.store.add_category(owner,'Keep this')
        destination=self.request('import-catalog',{'job':job})

        def change(route,**fields):
            nonlocal state
            state=self.request(route,{'job':job,'scope':scope,'revision':state['state']['revision'],**fields})
            return state

        settings=dict(character_id=owner,library_instance=destination['library_instance'])
        change('set_main_preset',**settings,categories=[category['id']])
        with patch.object(self.engine.library,'request',wraps=self.engine.library.request) as request:
            change('queue_main_preset',ids=self.ids[2:3])
            self.assertFalse(any(call.args[0]=='/api/library' for call in request.call_args_list))
        change('remove_individuals',ids=self.ids[2:3])

        renamed=self.store.rename_category(category['id'],'Close-ups')
        change('queue_main_preset',ids=self.ids[2:3])
        self.assertEqual(state['individuals'][0]['options']['categories'],[renamed['id']])
        self.assertEqual(state['state']['main_preset']['category_names'],['Close-ups'])
        change('queue_individuals',**settings,ids=self.ids[2:3],options={'categories':[keep['id']], 'favorite':True})

        self.store.delete_category(renamed['id'])
        before=state
        change('queue_main_preset',ids=self.ids[3:6])
        self.assertEqual(state['main_preset_result']['queued'],0)
        self.assertIn('Close-ups',state['main_preset_result']['repair'])
        self.assertEqual(state['state']['revision'],before['state']['revision'])
        self.assertEqual(state['individuals'],before['individuals'])
        change('set_main_preset',**settings,categories=[keep['id']])
        change('queue_main_preset',ids=self.ids[3:6])
        self.assertEqual(state['main_preset_result']['queued'],3)
        plan=self.request('transfer-preview',{'job':job})
        self.assertEqual(len(plan['individuals']),4)
        self.assertFalse(plan['issues'])

    def test_finish_shoot_rechecks_rapid_review_for_its_own_character(self):
        org=self.server.organizer
        scope=self.request('state')
        ctx=dict(job=scope['job'],scope=scope['scope'],revision=scope['state']['revision'])
        focus,other_owner_image,own_image=self.ids[2:5]
        owner=self.owner['id']
        other=self.store.add_character('Another girl')['id']

        def stage(ident,character):
            original=Path(org.catalog[ident]['path'])
            copy_path=Path(self.temp.name)/'rapid-input.jpg'
            copy_path.write_bytes(original.read_bytes())
            self.store._register_file(copy_path,original.name,character,[],{},'image/jpeg',pending=True)
            return original

        stage(other_owner_image,other)
        review=self.request('finish-shoot',dict(ctx,focus_id=focus,source_post='post:1'))
        anchor=lambda result: {r['id']:r['eligible'] for r in result['anchor']['rows']}
        self.assertTrue(anchor(review)[other_owner_image])
        self.assertTrue(anchor(review)[own_image])
        original=stage(own_image,owner)
        failed=dict(ctx,session=review['session'],action='add',ids=[other_owner_image,own_image],
                    name='Independent decisions',request_id='3'*32)
        with self.assertRaises(HTTPError) as error:
            self.request('finish-shoot-action',failed)
        with closing(error.exception) as response:
            self.assertIn('now assigned or held',json.load(response)['error'])
        self.assertFalse(any(g['saved'] for g in self.request('state')['sets']))
        renewed=self.request('finish-shoot',dict(ctx,focus_id=focus,source_post='post:1'))
        self.assertTrue(anchor(renewed)[other_owner_image])
        self.assertFalse(anchor(renewed)[own_image])
        with patch.object(self.engine.library,'request',side_effect=ValueError('Disposable test companion offline.')):
            offline=self.request('finish-shoot',dict(ctx,focus_id=focus,source_post='post:1'))
            self.assertTrue(anchor(offline)[other_owner_image])
            self.assertFalse(anchor(offline)[own_image])
        resumed=self.request('finish-shoot',dict(ctx,focus_id=focus,source_post='post:1'))
        allowed=dict(failed,session=resumed['session'],ids=[other_owner_image],request_id='4'*32)
        receipt=self.request('finish-shoot-action',allowed)['save_receipt']
        self.assertNotIn(own_image,org.sets()[receipt['id']]['members'])

        settings=self.request('import-catalog',{'job':ctx['job']})
        ctx['revision']=receipt['revision']
        updated=self.request('set_main_preset',dict(ctx,character_id=owner,
            library_instance=settings['library_instance'],categories=[]))
        ctx['revision']=updated['state']['revision']
        queued=self.request('queue_main_preset',dict(ctx,ids=[own_image,other_owner_image]))
        self.assertEqual(queued['main_preset_result']['queued'],1)
        self.assertEqual([r['id'] for r in queued['individuals']],[other_owner_image])
        self.assertTrue(original.is_file())
        self.assertEqual({r['character_id'] for r in self.store.data['rapid_queue']},{owner,other})

    def test_likely_group_numbering_survives_import_with_live_library_and_review_names(self):
        from test_likely_sets import split_source_posts
        org = self.server.organizer
        split_source_posts(org.bulk, self.ids)
        org.bound = None
        owner = self.owner['id']
        base = self.store.create_set(owner, 'Silver', [])
        self.store.create_set(owner, 'Silver 5', [])
        other = self.store.add_character('Another')
        self.store.create_set(other['id'], 'Silver 99', [])
        self.store.save()
        state = self.request('state')
        job = state['job']
        page = self.request('likely-groups', {'job':job})
        for offset in range(page['total']):
            page = self.request('likely-groups', {'job':job, 'session':page['session'], 'offset':offset})
            if not page['destination']:
                break
        self.assertFalse(page['destination'])
        held = self.store.create_set(owner, 'Silver 7', [], under_review=True)
        self.store.save()
        photos = [p['id'] for p in page['photos']]
        saved = self.request('approve_likely', {'job':job, 'revision':state['state']['revision'],
            'session':page['session'], 'key':page['key'], 'ids':photos, 'target':'',
            'name':'Temporary', 'set_details':{'name':' silver '}})
        self.assertEqual(saved['likely_result']['saved_name'], 'Silver 8')
        draft = next(s for s in saved['sets'] if s['name']=='Silver 8')
        self.assertIsNone(draft['library_id'])
        for _ in range(2):
            plan = self.request('transfer-preview', {'job':job})
            self.assertEqual(plan['issues'], [])
            self.assertEqual([(s['id'],s['name']) for s in plan['sets']], [(draft['id'],'Silver 8')])
        for row in plan['imports']:
            self.request('transfer-import', {'job':job, 'token':plan['token'], 'id':row['id']})
        applied = self.request('transfer-apply', {'job':job, 'token':plan['token']})
        self.assertEqual(applied['sets'], 1)
        imported = next(g for g in self.store.data['sets'] if g['name']=='Silver 8')
        self.assertEqual({self.store.media_item(i)['sha256'] for i in imported['media_ids']}, set(photos))
        self.assertEqual(self.store.set_item(base['id'])['media_ids'], [])
        self.assertEqual(self.store.review_set_item(held['id'])['media_ids'], [])

    def test_saved_drafts_with_name_collisions_import_separately_and_retry(self):
        org = self.server.organizer
        job = self.request('state')['job']
        owner = self.owner['id']
        existing = self.store.create_set(owner, 'Night Shoot', [])
        self.store.create_set(owner, 'Night Shoot 2', [])
        linked = self.store.create_set(owner, 'Original Name', [])
        self.store.create_set(owner, 'Night Shoot 4', [], under_review=True)
        drafts = [
            ('a', 'Night Shoot', None), ('b', 'night shoot', None),
            ('c', 'Night Shoot 5', None), ('d', 'Night Shoot', linked['id']),
            ('e', 'Pink Dress', None), ('f', 'pink dress', None),
            ('g', 'Night Shoot', existing['id'])]
        # Rows saved by older Workbench versions are already in the organizer database.
        with org.db() as db:
            for index, (ident, name, target) in enumerate(drafts):
                group = dict(id=ident, name=name, library_id=target, members=[self.ids[index+2]])
                db.execute('INSERT INTO sets VALUES (?,?,?)', (org.scope, ident, json.dumps(group)))
            held = dict(id='held', name='Held shoot', under_review=True, members=[self.ids[10]])
            db.execute('INSERT INTO sets VALUES (?,?,?)', (org.scope, 'held', json.dumps(held)))
        expected = dict(a='Night Shoot 6', b='Night Shoot 7', c='Night Shoot 5', d='Night Shoot 8',
                        e='Pink Dress', f='Pink Dress 1', g='Night Shoot', held='Held Shoot')

        def preview():
            plan = self.request('transfer-preview', {'job': job})
            self.assertEqual(plan['issues'], [])
            self.assertEqual({g['id']: g['name'] for g in plan['sets']}, expected)
            self.assertEqual({g['id'] for g in plan['sets'] if g['under_review']}, {'held'})
            return plan

        first = preview()
        self.assertEqual({g['id'] for g in first['sets'] if g['action']=='update'}, {'d', 'g'})
        # Reopen after an interrupted copy. Keep an old export to simulate a lost Apply reply.
        self.request('transfer-import', dict(job=job, token=first['token'], id=first['imports'][0]['id']))
        original = org.export(include_tracking=False)
        original['scope'] = org.scope
        original['review_set_transfer'] = 1
        plan = preview()
        for row in plan['imports']:
            self.request('transfer-import', dict(job=job, token=plan['token'], id=row['id']))
        result = self.request('transfer-apply', dict(job=job, token=plan['token']))
        mapping = result['mapping']
        self.assertEqual(len(set(mapping.values())), len(drafts))
        self.assertEqual((mapping['g'], mapping['d']), (existing['id'], linked['id']))
        self.assertEqual(org.sets()['held']['members'], held['members'])
        self.assertNotIn('held', mapping)
        held_id = result['review_mapping']['held']
        self.assertEqual(self.store.review_set_item(held_id)['name'], expected['held'])
        self.assertEqual(org.sets()['held']['library_review_id'], held_id)
        for index, (ident, _, _) in enumerate(drafts):
            saved = self.store.set_item(mapping[ident])
            self.assertEqual(org.sets()[ident]['name'], expected[ident])
            self.assertEqual(saved['name'], expected[ident])
            self.assertEqual([self.store.media_item(mid)['sha256'] for mid in saved['media_ids']], [self.ids[index+2]])
        self.assertEqual(preview()['imports'], [])
        self.store._thumbnail_queue.join()
        reopened = type(self.store)(self.store.root)
        retry = reopened.organizer_preview(dict(character_id=owner, draft=original))
        self.assertEqual(retry['issues'], [])
        self.assertEqual({g['id']: g['name'] for g in retry['sets']}, expected)
        retried = reopened.organizer_apply({'token': retry['token']})
        self.assertEqual(retried['mapping'], mapping)
        self.assertEqual(retried['review_mapping'], {'held':held_id})
        self.assertEqual(retried['review_sets'], 0)

    def test_set_review_transfers_and_promotes_the_same_draft_and_library_set(self):
        org=self.server.organizer;job=self.request('state')['job']
        def decide(action,**fields):
            return self.request(action,dict(job=job,revision=org.state()['revision'],**fields))
        photos=self.ids[6:10]
        result=decide('save',ids=photos[:3],name='Window shoot',favorite=True,colors=['blue'],hold_for_review=True)
        group=next(g for g in result['sets'] if g['name']=='Window Shoot')
        gid=group['id']
        decide('save',ids=photos[3:],target=gid)
        self.assertTrue(org.sets()[gid]['under_review'])
        self.assertEqual(org.sets()[gid]['members'],photos)
        self.assertEqual(org.manual_search({'source':'inventory','placement':'under_review','kind':'sets','job':job})['rows'][0]['id'],gid)
        self.assertFalse({gid}.intersection(g['id'] for g in org.manual_search({'source':'inventory','placement':'main','kind':'sets','job':job})['rows']))
        decide('queue_individuals',ids=photos[:1],options={'destination':'main'},character_id=self.owner['id'])
        plan=self.request('transfer-preview',{'job':job})
        self.assertEqual([(g['id'],g['action'],g['under_review']) for g in plan['sets']],[(gid,'create',True)])
        self.assertEqual({r['id'] for r in plan['imports']},set(photos))
        exported=org.export()
        direct=self.store.organizer_preview({'character_id':self.owner['id'],'draft':exported})
        self.assertFalse(direct['sets'])
        for r in plan['imports']:self.request('transfer-import',{'job':job,'token':plan['token'],'id':r['id']})
        result=self.request('transfer-apply',{'job':job,'token':plan['token']})
        review_id=result['review_mapping'][gid]
        held=self.store.review_set_item(review_id)
        self.assertEqual([self.store.media_item(mid)['sha256'] for mid in held['media_ids']],photos)
        self.assertTrue(self.store._in_main(self.store.media_item(held['media_ids'][0])))
        self.assertTrue(org.sets()[gid]['under_review'])
        self.assertEqual(org.sets()[gid]['library_review_id'],review_id)
        self.assertFalse(self.store.data['sets'])
        repeated=self.request('transfer-preview',{'job':job})
        self.assertEqual([(g['id'],g['action']) for g in repeated['sets']],[(gid,'unchanged')])
        self.assertFalse(repeated['imports'])
        decide('set_review',target=gid,under_review=False)
        with self.assertRaisesRegex(ValueError,'Preview again'):
            org.transfer('apply',{'job':job,'token':plan['token']})
        eligible=self.request('transfer-preview',{'job':job})
        self.assertEqual([s['name'] for s in eligible['sets']],['Window Shoot'])
        decide('undo')
        with self.assertRaisesRegex(ValueError,'Preview again'):
            org.transfer('import',{'job':job,'token':eligible['token'],'id':photos[1]})
        decide('set_review',target=gid,under_review=False)
        final=self.request('transfer-preview',{'job':job})
        for r in final['imports']:self.request('transfer-import',{'job':job,'token':final['token'],'id':r['id']})
        receipt=self.request('transfer-apply',{'job':job,'token':final['token']})
        saved=self.store.set_item(receipt['mapping'][gid])
        self.assertEqual(saved['id'],review_id)
        self.assertIsNone(self.store.review_set_item(review_id))
        self.assertTrue(saved['favorite'])
        self.assertEqual(len(saved['media_ids']),4)
        self.assertEqual(org.sets()[gid]['members'],photos)
        self.assertEqual(org.sets()[gid]['colors'],group['colors'])
        with self.assertRaisesRegex(ValueError,'reached the Library'):org.mutate('undo',{'job':job,'revision':org.state()['revision']})
        self.assertIn('decision.set_review_status',{e['kind'] for e in org.export()['tracking']['events']})

    def test_skipped_draft_does_not_replay_an_unrelated_acknowledged_set(self):
        org=self.server.organizer
        job=self.request('state')['job']
        owner=self.owner['id']
        conflict, separate=self.ids[6:8]
        path=Path(org.catalog[conflict]['path'])
        existing,_=self.store.import_bytes(path.read_bytes(),path.name,owner,[],{},'image/png')
        original=self.store.create_set(owner,'Existing assignment',[existing['id']])
        for name, member in [('Partial Draft',conflict),('Completed Draft',separate)]:
            org.mutate('save',dict(job=job,revision=org.state()['revision'],ids=[member],name=name))
        first=self.request('transfer-preview',dict(job=job))
        self.assertEqual([row['id'] for row in first['conflicts']],[conflict])
        for row in first['imports']:
            self.request('transfer-import',dict(job=job,token=first['token'],id=row['id']))
        receipt=self.request('transfer-apply',dict(job=job,token=first['token'],conflicts='skip'))
        partial=next(g for g in org.sets().values() if g['name']=='Partial Draft')
        complete=next(g for g in org.sets().values() if g['name']=='Completed Draft')
        self.assertTrue(partial['applied_partial'])
        self.assertFalse(complete['applied_partial'])
        completed_id=receipt['mapping'][complete['id']]
        later=copy.deepcopy(self.store.update_set(completed_id,name='Changed in Library',favorite=True,media_ids=[]))
        repeat=self.request('transfer-preview',dict(job=job))
        self.assertEqual([row['id'] for row in repeat['conflicts']],[conflict])
        self.assertEqual({g['id']:g['action'] for g in repeat['sets']},{partial['id']:'update',complete['id']:'unchanged'})
        again=self.request('transfer-apply',dict(job=job,token=repeat['token'],conflicts='skip'))
        self.assertEqual((again['sets'],again['unchanged_sets']),(1,1))
        self.assertEqual(self.store.set_item(completed_id),later)
        self.assertEqual(self.store.set_item(original['id'])['media_ids'],[existing['id']])

    def test_holding_a_move_preserves_previously_imported_memberships(self):
        org=self.server.organizer;job=self.request('state')['job']
        def act(action,**fields):
            return org.mutate(action,dict(job=job,revision=org.state()['revision'],**fields))
        def transfer(**scope):
            plan=org.transfer('preview',{'job':job,**scope})
            for row in plan['imports']:org.transfer('import',{'job':job,'token':plan['token'],'id':row['id']})
            return org.transfer('apply',{'job':job,'token':plan['token']})
        photos=self.ids[6:9]
        act('save',ids=photos,name='Original shoot')
        original=next(iter(transfer()['mapping'].values()))
        previous=list(self.store.set_item(original)['media_ids'])
        move=dict(ids=photos[:1],name='Possible second shoot',hold_for_review=True)
        decision=act('save',**move)
        self.assertTrue(decision['confirmation_required'])
        result=act('save',**move,membership_confirmation=decision['membership_confirmation'])
        gid=next(g['id'] for g in result['sets'] if g.get('under_review'))
        act('queue_individuals',ids=photos[:1],options={'destination':'main'},character_id=self.owner['id'])
        blocked=org.transfer('preview',{'job':job})
        self.assertTrue(any('Original Shoot' in issue for issue in blocked['issues']))
        with self.assertRaisesRegex(ValueError,'preview issues'):
            org.transfer('apply',{'job':job,'token':blocked['token']})
        transfer(include_sets=False)
        self.assertEqual(self.store.set_item(original)['media_ids'],previous)
        self.assertEqual(len(self.store.data['sets']),1)
        self.assertFalse(self.store.data.get('review_sets'))
        act('set_review',target=gid,under_review=False)
        second=transfer()['mapping'][gid]
        self.assertEqual(self.store.set_item(second)['media_ids'],previous[:1])
        self.assertEqual(self.store.set_item(original)['media_ids'],previous[1:])

    def test_status_only_repairs_a_legacy_import_without_copying_other_drafts(self):
        org=self.server.organizer
        job=self.request('state')['job']
        owner=self.owner['id']
        photos=self.ids[2:5]

        def act(action,**fields):
            return org.mutate(action,dict(job=job,revision=org.state()['revision'],**fields))

        first=act('save',ids=photos[:1],name='Already imported')
        gid=next(g['id'] for g in first['sets'] if g['saved'])
        preview=self.request('transfer-preview',dict(job=job))
        self.request('transfer-import',dict(job=job,token=preview['token'],id=photos[0]))
        receipt=self.request('transfer-apply',dict(job=job,token=preview['token']))
        sid=receipt['mapping'][gid]
        remote=copy.deepcopy(self.store.update_set(sid,name='Library rename',favorite=True))
        original=Path(org.catalog[photos[0]]['path'])
        original_bytes=original.read_bytes()
        act('set_review',target=gid,under_review=True)
        act('save',ids=photos[1:2],name='Unrelated held draft',hold_for_review=True)
        act('queue_individuals',ids=photos[2:],options={'destination':'main'},character_id=owner)

        options=dict(job=job,review_set_reconcile_only=True)
        repair=self.request('transfer-preview',options)
        self.assertEqual(repair['issues'],[])
        self.assertEqual([(g['id'],g['action'],g['under_review']) for g in repair['sets']],[(gid,'reconcile',True)])
        self.assertEqual(repair['sets'][0]['name'],remote['name'])
        self.assertFalse(repair['imports'])
        self.assertFalse(repair['individuals'])
        self.assertIsNotNone(self.store.set_item(sid))
        result=self.request('transfer-apply',dict(job=job,token=repair['token']))
        self.assertEqual((result['sets'],result['reconciled_sets'],result['review_mapping']),(0,1,{gid:sid}))
        held=self.store.review_set_item(sid)
        self.assertEqual({key:held[key] for key in remote},remote)
        self.assertIsNone(self.store.set_item(sid))
        self.assertEqual(len(self.store.data['media']),1)
        self.assertEqual(original.read_bytes(),original_bytes)
        self.assertEqual([r['id'] for r in self.request('state')['individuals']],photos[2:])
        self.assertTrue(org.sets()[gid]['under_review'])
        self.assertEqual(org.sets()[gid]['library_review_id'],sid)
        retried=self.request('transfer-preview',options)
        self.assertFalse(retried['imports'])
        self.assertFalse(any(g['action']=='reconcile' for g in retried['sets']))
        with self.assertRaisesRegex(ValueError,'No matching Library Set'):
            org.transfer('apply',dict(job=job,token=retried['token']))

    def test_lost_review_transfer_response_records_existing_receipt_on_preview(self):
        org=self.server.organizer
        job=self.request('state')['job']
        saved=org.mutate('save',dict(job=job,revision=org.state()['revision'],ids=self.ids[2:4],
                                    name='Keep these together',hold_for_review=True))
        gid=next(g['id'] for g in saved['sets'] if g.get('under_review'))
        plan=org.transfer('preview',dict(job=job))
        for row in plan['imports']:
            org.transfer('import',dict(job=job,token=plan['token'],id=row['id']))
        committed=self.store.organizer_apply({'token':plan['token']})
        sid=committed['review_mapping'][gid]
        self.assertNotIn('library_review_id',org.sets()[gid])
        retry=org.transfer('preview',dict(job=job))
        self.assertEqual([(g['id'],g['action']) for g in retry['sets']],[(gid,'unchanged')])
        self.assertFalse(retry['imports'])
        self.assertEqual(org.sets()[gid]['library_review_id'],sid)
        self.assertTrue(org.sets()[gid]['under_review'])
        self.assertEqual([g['id'] for g in self.store.data['review_sets']],[sid])

    def test_library_held_files_are_protected_in_workbench_matching(self):
        from organizer_auto_sets import matching_inputs
        org=self.server.organizer;org.summary();photos=self.ids[6:9]
        mids=[]
        for ident in photos:
            path=Path(org.catalog[ident]['path'])
            media,_=self.store.import_bytes(path.read_bytes(),path.name,self.owner['id'],[],{},'image/jpeg')
            mids.append(media['id'])
        held=self.engine.library.request('/api/review-sets',{'character_id':self.owner['id'],'name':'Native review','media_ids':mids})
        self.assertNotIn(held['id'],[g['id'] for g in self.engine.library.request('/api/library')['sets']])
        org.refresh_library_placement(force=True)
        with org.db() as db:
            groups,excluded,_=matching_inputs(org,org.state(),db)
        self.assertTrue(set(photos)<=excluded)
        self.assertNotIn(held['id'],{g.get('library_id') for g in groups.values()})
        self.engine.library.request('/api/review-sets/'+held['id']+'/promote',{'review_revision':held['review_revision']})
        org.refresh_library_placement(force=True)
        with org.db() as db:
            _,excluded,_=matching_inputs(org,org.state(),db)
        self.assertTrue(set(photos)<=excluded)
        self.assertEqual(org.library_placement['set_ids_by_sha'][org.catalog[photos[0]]['sha']],{held['id']})

    def test_missing_runtime_capability_blocks_before_copy(self):
        org=self.server.organizer;state=org.summary();org.mutate('queue_individuals',{'job':state['job'],'revision':state['state']['revision'],'ids':[self.ids[3]],'options':{},'character_id':self.owner['id']})
        real=self.engine.library.request
        def older(path,body=None,**kw):
            if path=='/api/organizer/preview':return {'token':'old','sets':[],'imports':[],'issues':[],'conflicts':[],'existing_count':0}
            return real(path,body,**kw)
        with patch.object(self.engine.library,'request',side_effect=older):
            with self.assertRaisesRegex(ValueError,'Update the Media Library companion'):org.transfer('preview',{'job':state['job'],'include_sets':False})
        self.assertFalse(self.store.data['media']);self.assertTrue(org.summary()['individuals'])

    def test_old_companion_cannot_silently_skip_a_saved_held_set(self):
        org=self.server.organizer
        job=self.request('state')['job']
        org.mutate('save',dict(job=job,revision=org.state()['revision'],ids=self.ids[3:4],
                                name='Older held draft',hold_for_review=True))
        observed=[]
        real=self.engine.library.request

        def older(path,body=None,**kwargs):
            observed.append(path)
            if path=='/api/organizer/preview':
                return {'token':'old','sets':[],'imports':[],'issues':[],'conflicts':[],'individuals':[]}
            return real(path,body,**kwargs)

        with patch.object(self.engine.library,'request',side_effect=older):
            with self.assertRaisesRegex(ValueError,'Update and restart.*Sets under review'):
                org.transfer('preview',{'job':job})
            with self.assertRaisesRegex(ValueError,'Preview again'):
                org.transfer('apply',{'job':job,'token':'old'})
        self.assertNotIn('/api/organizer/apply',observed)
        self.assertFalse(self.store.data['media'])

    def test_preview_excludes_large_undo_history_but_keeps_selected_provenance(self):
        org=self.server.organizer;state=org.summary();job=state['job']
        org.mutate('queue_individuals',{'job':job,'revision':state['state']['revision'],'ids':[self.ids[3]],'options':{},'character_id':self.owner['id']})
        saved=org.state();saved['undo']={'old_inventory':'x'*(25*1024*1024)}
        sent=[];request=self.engine.library.request
        def capture(path,body=None,**kwargs):
            if path=='/api/organizer/preview':sent.append(copy.deepcopy(body))
            return request(path,body,**kwargs)
        with patch.object(org,'state',return_value=saved),patch.object(self.engine.library,'request',side_effect=capture):
            plan=self.request('transfer-preview',{'job':job,'include_sets':False})
        self.assertEqual(len(plan['imports']),1)
        self.assertLess(len(json.dumps(sent[0])),20000)
        self.assertEqual(sent[0]['draft']['state'],{'duplicate_choices':{}})
        self.assertEqual(sent[0]['draft']['source_catalog'][self.ids[3]]['origins'],org.catalog[self.ids[3]]['origins'])
        self.assertEqual(len(saved['undo']['old_inventory']),25*1024*1024)
        self.assertFalse(self.store.data['media'])
