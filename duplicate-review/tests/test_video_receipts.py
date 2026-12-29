"""Local generated photos and a simulated, owner-scoped Companion."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from PIL import Image
import test_video_matches
from engine import sha256
import video_matches as vm


class ReceiptPhotos(unittest.TestCase):
    def setUp(self):
        f = test_video_matches.VideoMatches()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        org = self.org = f.org
        self.job = f.bulk.current
        self.job['config'].update(character_id='a',library_instance='one')
        self.job['organizer_scope'] = org.scope
        self.root = f.root/'lib'
        (self.root/'media').mkdir(parents=True)
        self.library = dict(revision=2,sets=[],media=[])
        self.catalog = dict(root=str(self.root),revision=2,library_id='db',stable_library_id='s',
                            files=[],set_dates={},coverage_version=2)
        self.rapid = []
        self.api = {'/api/health':dict(library_root=str(self.root)),
                    '/api/tracking/status':dict(instance='one'),'/api/library':self.library}
        def request(url,*args,**kw):
            if url.startswith('/api/rapid-review?'):
                return dict(items=self.rapid)
            if url.startswith('/api/review-sets?'):
                return dict(sets=[])
            return self.api[url]
        self.client = f.engine.library
        self.enterContext(patch.object(self.client,'request',side_effect=request))
        self.enterContext(patch.object(self.client,'catalog',side_effect=lambda owner,**kw:self.catalog))
        self.path = self.root/'media'/'clip.mp4'
        self.path.write_bytes(b'example video')
        self.library['media'].append(dict(id='clip',character_id='a',sha256=sha256(self.path),
                                          media_type='video',stored_rel='media/clip.mp4'))
        f.key = 'library:clip'
        self.body = dict(f.body,ids=[f.key],library_only=True,include_transferred=True)
        self.group = dict(id='draft',name='Test shoot',library_id='published',applied_at=12,
                          applied_partial=False,members=['f'*64,'e'*64],removed_members=[])
        self.live = dict(id='published',name='Test shoot',character_id='a',media_ids=[])
        self.library['sets'].append(self.live)
        self.photo,self.row = self.add(1)
        self.digest = self.photo['sha256']
        self.save()
        org.video_queue()
        self.assertIn(f.key,org.video_files)

    def add(self,n):
        mid = 'p'+str(n)
        path = self.root/'media'/(mid+'.jpg')
        Image.new('RGB',(160,240),(255,n*4,0)).save(path,quality=97,subsampling=0)
        digest = sha256(path)
        self.assertNotIn(digest,self.group['members'])
        self.group['members'].append(digest)
        self.live['media_ids'].append(mid)
        item = dict(id=mid,character_id='a',sha256=digest,media_type='image',stored_rel='media/'+path.name)
        self.library['media'].append(item)
        row = dict(id=mid,character_id='a',sha=digest,path=str(path),set_ids=[self.live['id']],sets=[self.live['name']])
        self.catalog['files'].append(row)
        with self.f.bulk.db() as db:
            raw = self.org.vector_by_id[self.f.ids[0]].tobytes()
            db.execute('INSERT INTO vectors VALUES (?,?,?)',(digest,self.org.recipe,raw))
        return item,row

    def save(self):
        with self.org.db() as db:
            db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(self.org.scope,self.group['id'],json.dumps(self.group)))

    def eligible(self):
        org = self.org
        org.refresh_library_placement(force=True,include_rapid=True,include_set_names=True)
        return vm.receipt_photos(org,vm.receipt_gaps(org,list(org.sets().values())))

    def test_identity_and_exclusions(self):
        self.assertEqual(list(self.eligible()),[self.digest])
        for obj,field,value in [
                (self.job,'organizer_scope','other'),(self.job['config'],'character_id','other'),
                (self.job['config'],'library_instance','two'),(self.library,'revision',3),
                (self.row,'character_id','other'),(self.row,'id','other'),(self.row,'sha','0'*64),
                (self.row,'set_ids',['other']),(self.row,'in_review',True),(self.row,'in_purgatory',True),
                (self.row,'set_under_review',True),(self.row,'flagged_for_removal',True),
                (self.live,'media_ids',['other']),(self.live,'id','other'),(self.live,'in_purgatory',True),
                (self.live,'kind','other'),(self.live,'character_id','other'),
                (self.photo,'sha256','0'*64),(self.photo,'stored_rel','../file.jpg'),
                (self.photo,'media_type','video'),(self.photo,'character_id','other'),
                (self.job,'library_sets',{'published':{'id':'published','name':'Other'}}),
                (self.org.keeper_aliases,self.digest,self.f.ids[0])]:
            with self.subTest(field=field),patch.dict(obj,{field:value}):
                self.assertFalse(self.eligible())
        for key,value in [('applied_at',None),('applied_partial',True),('under_review',True),
                          ('removed_members',[self.digest]),('library_id',None),('members',[])]:
            with self.subTest(key=key),patch.dict(self.group,{key:value}):
                self.save()
                self.assertFalse(self.eligible())
        self.save()
        self.rapid.append(dict(character_id='a',sha256=self.digest))
        self.assertFalse(self.eligible())
        self.rapid.clear()
        with self.org.db() as db:
            db.execute('INSERT INTO discarded VALUES (?,?,?)',(self.digest,'demo','{}'))
        self.assertFalse(self.eligible())

    def test_default_and_mixed_sources_skip_receipt_lookup(self):
        for i,sha in enumerate(self.f.ids[:2]):
            self.catalog['files'].append(dict(id='saved'+str(i),character_id='a',sha=sha,
                                               set_ids=['existing'],sets=['Existing']))
        with patch.object(vm,'receipt_photos',return_value={}) as verify:
            for changes in (dict(include_transferred=False),dict(include_transferred='true'),
                            dict(library_only=False,include_transferred=True)):
                body=dict(self.body,**changes)
                vm.start(self.org,body,self.f.helpers)
                self.org.cancel.set()
                self.org.thread.join(8)
                self.assertFalse(self.org.job['running'])
                self.assertFalse(vm.status(self.org,body)['include_transferred'])
                self.assertFalse(self.org.video_scan['references'])
            verify.assert_not_called()

    def test_store_and_decisions_fail_closed(self):
        org=self.org
        self.assertTrue(self.eligible())
        for key,value in [('stable_library_id','other'),('library_id','other'),('revision',3)]:
            with patch.dict(self.catalog,{key:value}):
                self.assertFalse(vm.receipt_photos(org,vm.receipt_gaps(org,list(org.sets().values()))))
        with patch.dict(org.library_placement,rapid_verified=False):
            self.assertFalse(vm.receipt_photos(org,vm.receipt_gaps(org,list(org.sets().values()))))
        with patch.dict(org.parked,{'p':{self.digest}}):
            self.assertFalse(self.eligible())
        self.catalog['files'].append(dict(self.row,id='ambiguous'))
        self.assertFalse(self.eligible())
        self.catalog['files'].pop()
        with org.db() as db:
            db.execute('INSERT INTO rejected VALUES (?,?,?)',(org.scope,'hold',self.digest))
        self.assertFalse(self.eligible())

    def test_current_store_serializers(self):
        from organizer import runtime_helpers
        store = runtime_helpers()['LibraryStore'](self.root/'toy')
        store._queue_image_thumbnail = lambda *args:None
        owner = store.add_character('Test owner')['id']
        instance = store.tracking.diagnostics()['instance']
        item = store.import_bytes(Path(self.row['path']).read_bytes(),'demo.jpg',owner,[],{},'image/jpeg')[0]
        target = store.create_set(owner,'Test shoot',[item['id']],preserve_placement=True)
        store.save()
        self.job['config'].update(character_id=owner,library_instance=instance)
        self.group.update(library_id=target['id'])
        self.save()
        self.api['/api/tracking/status']['instance']=instance
        self.api['/api/library']=store.public_library()
        self.api['/api/health']['library_root']=str(store.root)
        self.client.catalog.side_effect=lambda who,**kw:store.duplicate_catalog(who,**kw)
        self.assertEqual(list(self.eligible()),[self.digest])
        store.set_removal_flag(item['id'],True)
        self.api['/api/library']=store.public_library()
        self.assertFalse(self.eligible())

    def test_cold_then_warm_without_inventory_edits(self):
        org = self.org
        with self.f.bulk.db() as db:
            db.execute('DELETE FROM vectors WHERE sha=?',(self.digest,))
        with patch.object(vm,'add_references',wraps=vm.add_references) as add:
            self.scan()
            self.assertNotIn(self.digest,org.catalog)
            self.assertNotIn(self.digest,org.vector_by_id)
            self.scan(warm=True)
            self.assertEqual(add.call_count,2)

    def scan(self, expected=1, warm=False):
        org,f = self.org,self.f
        vector=org.vector_by_id[f.ids[0]]
        with patch.object(vm,'duration',return_value=12), patch.object(vm,'sample',side_effect=lambda tool,p,t:(t,f.frame)), \
                patch.object(vm,'new_encoder') as encoder,patch.object(vm,'embedding',return_value=(vector,vm.weighted(vector))) as encoded:
            encoder.return_value._encode.return_value=org.vector_by_id[f.ids[0]][:768]
            vm.start(org,self.body,f.helpers)
            org.thread.join(12)
            self.assertFalse(org.job['running'])
            if warm:
                encoded.assert_not_called()
        status = vm.status(org,self.body)
        self.assertEqual(status['photos'],expected,status['phase'])
        self.assertEqual(status['phase'],'Video scan complete')
        choice = status['rows'][0]['choices'][0]
        self.assertEqual(choice['target'],'draft')
        return dict(self.body,id=f.key,token=status['token'],seconds=choice['evidence'][0]['seconds'],
                    revision=org.state()['revision'],target='draft')

    def test_receipt_preview_approval_recheck_and_undo(self):
        org = self.org
        previous = org.state()
        request = self.scan()
        self.assertEqual(previous,org.state())
        self.assertNotIn(self.digest,org.catalog)
        self.assertEqual(self.group['members'],org.sets(include_discarded=True)['draft']['members'])
        self.assertEqual(vm.preview(org,dict(request,reference=self.digest))[:2],b'\xff\xd8')
        with self.assertRaises(ValueError):
            vm.preview(org,dict(request,reference='f'*64))
        with patch.dict(self.live,media_ids=[]),self.assertRaisesRegex(ValueError,'Library Set changed'):
            vm.prepare_approval(org,request,self.f.helpers)
        self.assertEqual(previous,org.state())
        vm.prepare_approval(org,request,self.f.helpers)
        video='video:'+sha256(self.path)
        self.assertEqual(org.sets(include_discarded=True)['draft']['members'],self.group['members']+[video])
        org.mutate('undo',dict(job=request['job'],revision=org.state()['revision']))
        self.assertEqual(org.sets(include_discarded=True)['draft']['members'],self.group['members'])

    def test_wrong_bytes_are_excluded_despite_a_cached_vector(self):
        self.add(2)
        self.save()
        Path(self.row['path']).write_bytes(b'wrong')
        self.scan()
        self.assertNotIn(self.digest,self.org.video_scan['references'])

    def test_missing_view_beside_inventory_member_and_live_removal(self):
        member = self.f.ids[0]
        self.group['members'].insert(0,member)
        self.save()
        self.live['media_ids'].append('present')
        self.catalog['files'].append(dict(id='present',sha=member,character_id='a',
                                          set_ids=['published'],sets=[self.group['name']]))
        request = self.scan(expected=2)
        scan = self.org.video_scan
        self.assertEqual(list(scan['references']),[self.digest])
        self.assertEqual(set(vm.evidence(self.org,request)[2]['photos']),{self.digest,member})
        with patch.dict(self.row,set_ids=[]), self.assertRaisesRegex(ValueError,'Library Set changed'):
            vm.prepare_approval(self.org,request,self.f.helpers)
        vm.prepare_approval(self.org,request,self.f.helpers)
        self.assertEqual(self.org.sets(include_discarded=True)['draft']['members'][:-1],self.group['members'])
        self.assertNotIn(self.digest,self.org.catalog)
