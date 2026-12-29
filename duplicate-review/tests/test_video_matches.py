import io, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image
from test_organizer import fixture
import video_matches as vm
import video_outfits as outfits
from engine import sha256
from organizer import Organizer


class RankingTests(unittest.TestCase):
    def test_brief_change_outranks_steady_weak_lookalikes(self):
        # The first outfit fills most of the clip. A brief change has one
        # perfect match and six competitors share only the first outfit.
        ids=list('abcdefgh')
        matrix=np.eye(8,dtype=np.float32)
        matrix[1:7,0]=.4
        groups=[dict(id=i,name=i,members=[i]) for i in ids]
        frames=[(t,matrix[0]) for t in range(12)]+[(20,matrix[-1])]
        choices=vm.rank(groups,ids,matrix,frames)
        self.assertEqual([r['target'] for r in choices[:2]],['a','h'])
        self.assertEqual(choices[1]['evidence'][0]['seconds'],20)
        self.assertEqual(choices[1]['reason'],'Outfit at this moment')

    def test_same_color_different_garments_and_scene_only(self):
        from test_auto_sets import descriptor
        # Same hue, equally close images. The second matches garment type.
        frame=descriptor({1:.12,16:.08,100:1},200,200)
        dress=descriptor({1:.12,16:.08,101:(2*.12**2)**.5,100:1},201,201)
        other=descriptor({2:.12,16:.08,100:1},201,201)
        room=descriptor(103,200,200)
        ids=['other','dress','room']
        groups=[dict(id=i,name=i,colors=['Green'],members=[i]) for i in ids]
        with patch('bulk.clothing.detail_axes',return_value=np.eye(48,768,dtype=np.float32)):
            choices=vm.rank(groups,ids,np.stack([other,dress,room]),[(4,frame)],colors=[('green',1.)])
            self.assertEqual(choices[0]['target'],'dress')
            self.assertFalse(next(r['visual'] for r in choices if r['target']=='room'))

    def test_pose_change_can_use_a_different_photo_in_the_same_set(self):
        matrix=np.eye(3,dtype=np.float32)
        matrix[2,:2]=.83
        groups=[dict(id='pair',name='pair',members=['a','b']),dict(id='other',name='other',members=['c'])]
        result=vm.rank(groups,list('abc'),matrix,[(0,matrix[0]),(2,matrix[1])])
        self.assertEqual(result[0]['target'],'pair')
        self.assertEqual([e['photos'] for e in result[0]['evidence']],[['a'],['b']])


class VideoMatches(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.engine,self.bulk,self.org,self.ids = fixture(self.root)
        self.path = self.root/'images'/'test.mp4'
        self.path.write_bytes(b'example video')
        self.key = self.org.video_queue()['videos'][0]['id']
        self.body = dict(job=self.org.bound[0],scope=self.org.scope,ids=[self.key])
        buf=io.BytesIO()
        Image.new('RGB',(160,240),'red').save(buf,'JPEG')
        self.frame=buf.getvalue()
        self.helpers=lambda:dict(local_video_tool=lambda root:'ffmpeg',
            video_frame_data=lambda path,t,root,direction=0,capture=False:dict(seconds=t,image=self.frame))

    def scan(self, cached=False, origin=0.):
        org=self.org
        def measure(tool,path,*,timeline):
            timeline['origin']=origin
            return 12
        with patch.object(vm,'duration',side_effect=measure) as duration, \
                patch.object(vm,'sample',side_effect=lambda tool,p,t:(t,self.frame)), \
                patch.object(vm,'new_encoder') as encoder, \
                patch.object(vm,'embedding',return_value=(None,org.vector_by_id[self.ids[0]])):
            encoder.return_value._encode.return_value=org.vector_by_id[self.ids[0]][:768]
            result=vm.start(org,self.body,self.helpers)
            org.thread.join(8)
            self.assertFalse(org.job['running'])
            if cached:duration.assert_not_called()
        result=vm.status(org,self.body)
        self.assertEqual(result['phase'],'Video scan complete',str(result))
        choice=result['rows'][0]['choices'][0]
        self.assertEqual(choice['target'],'library:existing')
        return dict(self.body,token=result['token'],id=self.key,target=choice['target'],
                    seconds=choice['evidence'][0]['seconds'],revision=org.state().get('revision',0))

    def test_paused_batch_validates_completed_clips_and_gallery(self):
        for n in range(3):
            (self.path.parent/f'clip{n}.mp4').write_bytes(bytes([n]))
        org = self.org
        keys = [r['id'] for r in org.video_queue()['videos']]
        self.body['ids'] = keys
        original = vm.compare

        def stop_after_three(*args, **kwargs):
            matches = original(*args, **kwargs)
            if len(org.video_scan['results']) == 2:
                org.cancel.set()
            return matches

        def pause():
            with patch.object(vm, 'compare', side_effect=stop_after_three):
                vm.start(org,self.body,self.helpers)
                org.thread.join(8)
            status = vm.status(org,self.body)
            self.assertTrue(status['paused'])
            self.assertEqual(status['done'],3)
            return status

        previous = org.state()
        self.scan()
        paused = pause()
        org.video_files[keys[1]].write_bytes(b'changed')
        self.scan(cached=False)
        current = vm.status(org,self.body)
        self.assertEqual((current['resumed'],current['done'],current['total']),(2,4,4))
        self.assertEqual(current['rows'][0],paused['rows'][0])
        with self.assertRaises(ValueError):
            vm.status(org,dict(self.body,token=paused['token']))
        self.assertEqual(previous,org.state())
        pause()
        self.bulk.current['library_sets']['existing']['name'] = 'Renamed'
        self.scan(cached=True)
        self.assertEqual(vm.status(org,self.body)['resumed'],0)
        self.assertEqual(vm.status(org,self.body)['rows'][0]['choices'][0]['name'],'Renamed')
        pause()
        (org.engine.state_dir/'video-samples.sqlite3').touch()
        self.scan()
        self.assertEqual(vm.status(org,self.body)['resumed'],0)
        org.video_files[keys[0]].write_bytes(b'new content')
        self.body['ids'] = [keys[-1]]
        self.scan()
        self.assertNotIn(keys[0],org.video_scan['results'])
        self.assertEqual(vm.status(org,self.body)['done'],3)

    def test_clothing_visibility_selects_clear_intermediate_frame_and_reuses_result(self):
        from PIL import ImageDraw
        clear = Image.new("RGB", (160,240), "#bfbfbe")
        draw = ImageDraw.Draw(clear)
        draw.rectangle((52,74,107,162), fill="#da1630")
        for x in range(53,105,6):
            draw.line((x,75,x,161),fill="#76122b",width=2)
        buf = io.BytesIO()
        clear.save(buf,'JPEG')
        outfit = buf.getvalue()
        black = io.BytesIO()
        Image.new("RGB",(160,240)).save(black,'JPEG')
        # Only visible between the old fixed samples at 0.5 and 3.25.
        def sample(tool, path, at):
            return float(at), outfit if 1.6<at<2.2 else black.getvalue()
        with patch.object(vm,'duration',return_value=12), patch.object(vm,'sample',side_effect=sample), \
                patch.object(vm,'new_encoder') as enc, \
                patch.object(vm,'embedding',return_value=(None,self.org.vector_by_id[self.ids[0]])) as embed:
            enc.return_value._encode.return_value=self.org.vector_by_id[self.ids[0]][:768]
            vm.start(self.org,self.body,self.helpers)
            self.org.thread.join(8)
            result=vm.status(self.org,self.body)
            self.assertEqual(result['phase'],'Video scan complete')
            self.assertEqual(embed.call_count,1)
            self.assertAlmostEqual(result['rows'][0]['choices'][0]['evidence'][0]['seconds'],1.875)
        self.scan(cached=True)

    def test_visibility_keeps_brief_outfits_and_short_clips(self):
        rows=[(.89,1),(.1,2),(.78,3),(.03,4),(.91,5)]
        self.assertEqual(vm.visible_samples(rows,4),[rows[0],rows[2],rows[4]])
        self.assertEqual(vm.visible_samples([(0.,0.)],5),[(0.,0.)])
        self.assertEqual(vm.visible_samples([],5),[])
        self.assertEqual(vm.visible_samples([(0.,0.),(.12,1.),(0.,2.)],5),[(.12,1.)])

    def test_conservative_colors_in_suggestions(self):
        from PIL import ImageDraw
        image=Image.new('RGB',(140,200),'green')
        draw=ImageDraw.Draw(image)
        draw.rectangle((32,35,112,162),fill='#e1c4ac')
        draw.rectangle((50,65,94,115),fill='#ed0923')
        self.assertEqual(outfits.clear_hue(image),'red')
        draw.rectangle((50,65,94,115),fill='#02bc46')
        self.assertEqual(outfits.clear_hue(image),None)  # indistinguishable from the background
        self.assertTrue(outfits.clash('red','green'))
        for a,b in [('red','pink'),('black','blue'),('blue','teal'),('green',None)]:
            self.assertFalse(outfits.clash(a,b))
        self.assertIsNone(outfits.reference_hue({'name':'Red and green'}, {}, []))
        self.assertEqual(outfits.reference_hue({'name':'Red Bikini'}, {}, []),'red')
        self.assertEqual(outfits.reference_hue({'name':'Swimsuit','colors':['Green']}, {}, []),'green')
        ids=self.ids
        body=dict(job=self.body['job'],ids=[ids[0]],suggestion_mode='outfit')
        before=self.org.related(body)['images']
        bad=before[0]['id']
        with patch.object(outfits,'photo_hue',side_effect=lambda item:'green' if item['id']==bad else 'red'):
            after=self.org.related(body)['images']
        self.assertEqual({r['id'] for r in before},{r['id'] for r in after})
        self.assertNotEqual(after[0]['id'],bad)
        self.assertIn('Different color',next(r['reason'] for r in after if r['id']==bad))

    def test_multiple_timestamps_and_competing_sets(self):
        self.assertLessEqual(len(vm.timestamps(1800)),24)
        self.assertEqual(vm.timestamps(.2),[0])
        ids=['p1','p2','p3']
        m=np.eye(3,dtype=np.float32)
        groups=[dict(id=i,name=i,members=[i]) for i in ids]
        ranked=vm.rank(groups,ids,m,[(1,m[0]),(20,m[1]),(50,m[1])])
        self.assertEqual([x['target'] for x in ranked],['p2','p1'])
        self.assertEqual([e['seconds'] for e in ranked[0]['evidence']],[20,50])
        self.assertEqual(vm.rank(groups,ids,m,[(0,np.zeros(3))]),[])

    def test_cache_preview_approval_reload_and_undo(self):
        first=self.scan()
        self.assertEqual(vm.preview(self.org,first),self.frame)
        self.assertFalse(self.org.video_queue()['videos'][0]['assigned'])
        request=self.scan(True)
        with self.assertRaises(ValueError):vm.preview(self.org,first)
        old=self.path.read_bytes()
        vm.prepare_approval(self.org,request,self.helpers)
        self.assertTrue(self.org.video_queue()['videos'][0]['assigned'])
        self.assertEqual(self.path.read_bytes(),old)
        new=Organizer(self.engine,self.bulk)
        s=new.summary()
        video='video:'+sha256(self.path)
        self.assertIn(video,new.sets()['library:existing']['members'])
        self.assertEqual(new.catalog[video]['frame_seconds'],request['seconds'])
        new.mutate('undo',dict(job=request['job'],revision=s['state']['revision']))
        self.assertNotIn(video,new.catalog)
        self.assertFalse(new.video_queue()['videos'][0]['assigned'])
        with new.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tracking_events WHERE kind LIKE 'decision.%video_set_match'").fetchone()[0],2)

    def test_changed_or_unoffered_evidence_cannot_save(self):
        request=self.scan()
        for bad in [dict(seconds=799),dict(target='bad'),dict(token='other'),dict(scope='other'),dict(revision=13)]:
            with self.assertRaises(ValueError):vm.prepare_approval(self.org,dict(request,**bad),self.helpers)
        self.path.write_bytes(b'changed')
        with self.assertRaises(ValueError):vm.prepare_approval(self.org,request,self.helpers)
        self.assertFalse(self.org.video_queue()['videos'][0]['assigned'])

    def test_comparing_manual_time_keeps_automatic_evidence(self):
        first=self.scan()
        self.body['at']=4.1
        request=self.scan(True)
        self.assertEqual(request['seconds'],4.1)
        self.assertEqual(vm.preview(self.org,dict(request,manual=True)),self.frame)
        self.assertEqual(vm.preview(self.org,dict(request,seconds=first['seconds'])),self.frame)
        self.assertNotIn('video:'+sha256(self.path),self.org.catalog)
        vm.prepare_approval(self.org,dict(request,manual=True),self.helpers)
        self.assertEqual(self.org.catalog['video:'+sha256(self.path)]['frame_seconds'],4.1)

    def test_rechecking_same_clock_rebuilds_features_if_the_decoder_changed(self):
        from contextlib import closing
        import sqlite3
        self.scan()
        key=self.org.video_scan['results'][self.key]['key']
        old=np.zeros(768,np.float32)
        previous=key+'-manual-center-v1'
        with closing(sqlite3.connect(self.org.engine.state_dir/'video-samples.sqlite3')) as db,db:
            db.execute('INSERT INTO clothing VALUES (?,?,?,?)',(previous,2.,'{}',old.tobytes()))
        def at_time():
            with patch.object(vm,'new_encoder') as net, \
                    patch.object(vm,'embedding',return_value=(None,self.org.vector_by_id[self.ids[0]])):
                net.return_value._encode.return_value=self.org.vector_by_id[self.ids[0]][:768]
                vm.start(self.org,dict(self.body,at=2.),self.helpers)
                self.org.thread.join(8)
                row=vm.status(self.org,self.body)['rows'][0]
                self.assertEqual(row['picked'],2.)
                return net.return_value._encode.call_count
        self.assertEqual(at_time(),1)
        self.assertEqual(at_time(),0)
        with closing(sqlite3.connect(self.org.engine.state_dir/'video-samples.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT vector FROM clothing WHERE clip=?',(previous,)).fetchone()[0],old.tobytes())

    def test_relative_sample_time_does_not_shift_manual_or_saved_references(self):
        import sqlite3
        from contextlib import closing
        from hashlib import sha256
        header='Duration: 00:00:12.00, start: 1.250000, bitrate: 100 kb/s'
        org=self.org
        calls=[]
        def grab(path,at,tools,capture=False):
            calls.append(at)
            return dict(seconds=at,image=self.frame)
        def compare(**extra):
            with patch.object(vm,'decode',return_value=(b'',header)) as probe, \
                    patch.object(vm,'sample',side_effect=lambda tool,p,t:(t,self.frame)) as sampled, \
                    patch.object(vm,'new_encoder') as net, \
                    patch.object(vm,'embedding',return_value=(None,org.vector_by_id[self.ids[0]])):
                net.return_value._encode.return_value=org.vector_by_id[self.ids[0]][:768]
                vm.start(org,dict(self.body,**extra),self.helpers)
                org.thread.join(8)
                result=vm.status(org,self.body)
                self.assertEqual(result['phase'],'Video scan complete')
                row=result['rows'][0]
                self.assertEqual(row['origin'],1.25)
                return row,result['token'],probe.call_count,sampled.call_count
        row,_,cold,n=compare()
        self.assertTrue(n)
        self.assertEqual(cold,1)
        older=org.engine.state_dir/'video-samples.sqlite3'
        with closing(sqlite3.connect(older)) as db, db:
            db.execute('DROP TABLE time_origins')
        migrated,_,count,probes=compare()
        self.assertEqual((count,probes),(1,0))
        manual,token,count,probes=compare(at=4.)
        self.assertEqual((count,probes),(0,0))
        self.assertEqual(migrated['choices'],row['choices'])
        self.assertEqual(manual['picked'],4.)
        pick=next(g for g in manual['choices'] if not g.get('manual'))
        key=pick['evidence'][0]['seconds']
        request=dict(self.body,token=token,id=self.key,seconds=key,target=pick['target'],revision=org.state()['revision'])
        helpers=lambda:dict(self.helpers(),video_frame_data=grab)
        self.assertTrue(vm.preview(org,request))
        copy=dict(digest=sha256(self.path.read_bytes()).hexdigest(),assigned=False,seconds=2.,
                  reference={'sha256':'e'*64,'video_sha256':sha256(self.path.read_bytes()).hexdigest()})
        with patch.object(vm,'library_videos',return_value={'library:other':copy}):
            with self.assertRaisesRegex(ValueError,'could not be verified'):
                vm.prepare_approval(org,request,helpers)
        self.assertFalse(org.video_queue()['videos'][0]['assigned'])
        result=org.video_scan['results'][self.key]
        result['origin']=None
        with self.assertRaisesRegex(ValueError,'Match this frame'):
            vm.prepare_approval(org,request,helpers)
        result['origin']=1.25
        vm.prepare_approval(org,request,helpers)
        self.assertEqual(calls,[2.,key+1.25])
        self.assertEqual(org.catalog['video:'+copy['digest']]['frame_seconds'],key+1.25)

    def test_old_first_track_cache_is_preserved_but_not_used_for_another_default(self):
        from contextlib import closing
        import sqlite3
        first=self.scan()
        old=self.org.video_scan['results'][self.key]['key']
        cache=self.org.engine.state_dir/'video-samples.sqlite3'
        with closing(sqlite3.connect(cache)) as db,db:
            db.execute('DROP TABLE time_origins')
        header=('Duration: 00:00:12.00, start: 0.000000\n'
                '  Stream #0:0: Video: h264\n  Stream #0:4: Video: h264 (default)\n')
        alt=io.BytesIO()
        Image.new('RGB',(160,240),'blue').save(alt,'JPEG')
        with patch.object(vm,'decode',return_value=(b'',header)), \
                patch.object(vm,'sample',side_effect=lambda tool,p,t,track:(t,alt.getvalue())) as sample, \
                patch.object(vm,'new_encoder') as net, \
                patch.object(vm,'embedding',return_value=(None,self.org.vector_by_id[self.ids[0]])):
            net.return_value._encode.return_value=self.org.vector_by_id[self.ids[0]][:768]
            vm.start(self.org,self.body,self.helpers)
            self.org.thread.join(8)
            self.assertEqual(vm.status(self.org,self.body)['phase'],'Video scan complete')
            self.assertEqual({c.args[3] for c in sample.call_args_list},{'0:4'})
        warm=self.scan(cached=True)
        self.assertEqual(vm.preview(self.org,warm),alt.getvalue())
        with closing(sqlite3.connect(cache)) as db:
            self.assertEqual(db.execute('SELECT image FROM samples WHERE clip=? AND seconds=?',
                                        (old,first['seconds'])).fetchone()[0],self.frame)

    def test_unknown_origin_requires_explicit_frame(self):
        request=self.scan(origin=None)
        with self.assertRaisesRegex(ValueError,'Match this frame'):
            vm.prepare_approval(self.org,request,self.helpers)
        self.assertFalse(self.org.video_queue()['videos'][0]['assigned'])
        self.body['at']=4.1
        request=self.scan(cached=True)
        vm.prepare_approval(self.org,dict(request,manual=True),self.helpers)
        self.assertEqual(self.org.catalog['video:'+sha256(self.path)]['frame_seconds'],4.1)

    def test_step_preview_is_transient_and_refuses_changed_video(self):
        import base64
        from organizer import runtime_helpers
        request=dict(self.body,id=self.key,seconds=3.1,direction=-1,preview=True)
        def decode(path,t,root,direction=0,capture=False):
            self.assertEqual(direction,-1)
            self.assertTrue(capture)
            return dict(seconds=3.,image=self.frame)
        with patch.dict(runtime_helpers(),video_frame_data=decode):
            result=self.org.video_action('step',request)
        self.assertEqual(result['seconds'],3.)
        self.assertEqual(base64.b64decode(result['preview_jpeg'],validate=True),self.frame)
        self.assertNotIn('image',result)
        # Another file under the same name must not acquire the previous still.
        self.path.write_bytes(b'replacement under the same path')
        with patch.dict(runtime_helpers(),self.helpers()):
            with self.assertRaisesRegex(ValueError,'paused picture changed'):
                self.org.video_action('frame',dict(request,seconds=result['seconds'],step_key=result['step_key']))
        def changed(*args,**kwargs):
            self.path.write_bytes(b'changed while decoding')
            return decode(*args,**kwargs)
        with patch.dict(runtime_helpers(),video_frame_data=changed):
            with self.assertRaisesRegex(ValueError,'changed'):
                self.org.video_action('step',request)
        with self.org.db() as db:
            self.assertFalse(db.execute('SELECT 1 FROM video_references').fetchone())

    def test_manual_frame_preserved_and_hold(self):
        from organizer import runtime_helpers
        with patch.dict(runtime_helpers(),self.helpers()):
            saved=self.org.video_action('frame',dict(self.body,id=self.key,seconds=3.1))
        self.org.video_queue()
        request=self.scan()
        vm.prepare_approval(self.org,dict(request,hold_for_review=True),self.helpers)
        self.assertTrue(self.org.sets()['library:existing']['under_review'])
        self.assertEqual(self.org.catalog[saved['id']]['frame_seconds'],3.1)

    def test_centered_visual_matches_keep_post_only_clue_separate(self):
        ids = [str(i) for i in range(12)]
        groups = [dict(id=i,name=i,members=[i]) for i in ids]
        matrix = np.tile(np.eye(12,768,dtype=np.float32),(1,3))
        mean = matrix.mean(axis=0)
        index = (mean,vm.center(matrix,mean))
        result = vm.rank(groups,ids,matrix,[(3,matrix[1])],index,{'4'})
        self.assertEqual([(r['target'],r['visual']) for r in result],[('1',True),('4',False)])
        self.assertEqual(result[1]['source_photos'],['4'])
        self.assertEqual(vm.post_keys({'name':'ABCde12_x-9_12.mp4'}),{'carousel:ABCde12_x-9'})
        self.assertFalse(vm.post_keys({'name':'12345678900_3.mp4'}))

    def test_source_copy_cannot_reassign_an_existing_library_video(self):
        request=self.scan()
        copy=dict(digest=sha256(self.path),assigned=True,seconds=1.5)
        with patch.object(vm,'library_videos',return_value={'library:other':copy}):
            with self.assertRaisesRegex(ValueError,'already belongs'):
                vm.prepare_approval(self.org,request,self.helpers)
            copy['assigned']=False
            vm.prepare_approval(self.org,request,self.helpers)
            self.assertEqual(self.org.catalog['video:'+copy['digest']]['frame_seconds'],1.5)

    def test_outfit_beats_pose_and_color_survives_background(self):
        # Change pose and scene on the same outfit. Identical context alone loses.
        x=np.zeros((3,3,768),np.float32)
        x[0,:,0]=1
        x[1,0,0]=1
        x[1,1:,1]=1
        x[2,0,2]=1
        x[2,1:,0]=1
        vectors=np.stack([vm.weighted(v) for v in x])
        groups=[dict(id='wrong',name='Pink',members=['a']),dict(id='right',name='Other',colors=['Green'],members=['b'])]
        ranked=vm.rank(groups,['a','b'],vectors[[2,1]],[(1,vectors[0])])
        self.assertEqual(ranked[0]['target'],'right')
        image=Image.new('RGB',(100,140),'green')
        image.paste('deeppink',(29,40,72,108))
        votes=outfits.color_votes(image,outfits.region(image,[]))
        self.assertIn('pink',votes)
        self.assertNotIn('green',votes)
        ranked=vm.rank(groups,['a','b'],vectors[[0,0]],[(1,vectors[0])],colors=[('green',1.)])
        self.assertEqual([r['target'] for r in ranked],['right','wrong'])
        self.assertEqual(ranked[1]['color_clue'],'Different color')

    def test_brief_scene_rescued_and_all_sets_accessible(self):
        ids=[str(n) for n in range(48)]
        groups=[dict(id=i,name=i,members=[i]) for i in ids]
        matrix=np.eye(48,dtype=np.float32)
        frames=[(n,matrix[0]) for n in range(12)]+[(18,matrix[-1])]
        choices,more=vm.compare(groups,ids,matrix,frames,None)
        self.assertEqual(choices[1]['evidence'][0]['seconds'],18)
        self.assertEqual({r['target'] for r in choices+vm.alternatives(dict(more=more),False)},set(ids))

    def test_create_with_checked_individuals_and_undo(self):
        request=self.scan()
        result=vm.status(self.org,self.body)['rows'][0]
        singles=[g for g in result['choices'] if g.get('photo')]
        picked=[g['photo'] for g in singles[:2]]
        self.assertEqual(len(picked),2)
        self.assertFalse(set(picked).intersection(self.ids[:2]))
        body=dict(request,target=singles[0]['target'],seconds=singles[0]['evidence'][0]['seconds'],
                  photos=picked,name='Green outfit',hold_for_review=True)
        with self.assertRaises(ValueError):
            vm.prepare_approval(self.org,dict(body,photos=picked+[self.ids[0]]),self.helpers)
        vm.prepare_approval(self.org,body,self.helpers)
        group=self.org.sets()[self.org.state()['undo']['id']]
        self.assertEqual(group['name'],'Green Outfit')
        self.assertTrue(group['under_review'])
        self.assertEqual(group['members'],picked+['video:'+sha256(self.path)])
        self.org.mutate('undo',dict(job=request['job'],revision=self.org.state()['revision']))
        self.assertNotIn(group['id'],self.org.sets())
        self.assertNotIn('video:'+sha256(self.path),self.org.catalog)

    def test_library_only_rejects_workbench_source(self):
        with self.assertRaisesRegex(ValueError,'Library video list'):
            vm.start(self.org,dict(self.body,library_only=True),self.helpers)

    def test_reviewed_different_keeper_does_not_inherit_video_receipt(self):
        from test_download_posts import DownloadQueue, database, receive
        queue=DownloadQueue(database(self.engine.state_dir,self.bulk.current).parent)
        receive(queue,'original',101,1,'original.mp4',b'different version')
        original,=(queue.directory/'files').glob('*.mp4')
        moved=self.root/'reviewed.mp4'
        original.rename(moved)
        keeper=sha256(self.path)
        with patch('download_posts.reviewed_move',return_value=(str(moved),str(self.path),keeper)):
            self.org.video_queue()
        incoming=self.org.intake_videos[str(self.path)]
        self.assertEqual(incoming['origins'][0]['receipt_sha256'],sha256(moved))
        record=self.org.video_record(self.path,incoming['stamp'],keeper,dict(seconds=1,image=self.frame))
        self.assertTrue(record['origins'])
        self.assertFalse(any(o.get('media_key') for o in record['origins']))

    def test_video_from_linked_library_only(self):
        self.check_linked_library(download=False)

    def test_approved_library_video_carries_exact_download_receipts_and_refreshes(self):
        self.check_linked_library(download=True)

    def check_linked_library(self,download):
        import json
        from test_download_posts import DownloadQueue, database, receive
        root=self.root/'library'
        (root/'media').mkdir(parents=True)
        path=root/'media'/'imported.mp4'
        path.write_bytes(b'library video')
        self.bulk.current['config'].update(character_id='alice',library_instance='one')
        if download:
            queue=DownloadQueue(database(self.engine.state_dir,self.bulk.current).parent)
            receive(queue,'same',101,1,'same.mp4',path.read_bytes())
        record=dict(id='v',character_id='alice',sha256=sha256(path),media_type='video',stored_rel='media/imported.mp4')
        table={'/api/health':dict(library_root=str(root)),'/api/tracking/status':dict(instance='one'),
               '/api/library':dict(media=[record,dict(record,id='other',character_id='other'),
               dict(record,id='bad',stored_rel='../images/test.mp4')],sets=[])}
        with patch.object(self.engine.library,'request',side_effect=lambda url,*a:table[url]):
            rows=self.org.video_queue()['videos']
            self.assertEqual([r['id'] for r in rows if r.get('library')],['library:v'])
            self.key='library:v'
            self.body['ids']=[self.key]
            request=self.scan()
            vm.prepare_approval(self.org,request,self.helpers)
            self.assertTrue(self.org.catalog['video:'+sha256(path)]['reference'])
            if download:
                with self.org.db() as db:
                    saved,=db.execute('SELECT data FROM video_references WHERE scope=? AND sha=?',(self.org.scope,sha256(path))).fetchone()
                before=json.loads(saved)
                self.assertEqual(before['origins'][0]['kind'],'library')
                self.assertEqual([o.get('media_key') for o in before['origins']],[None,'same'])
                receive(queue,'repost',103,2,'other.mp4',path.read_bytes())
                self.org.video_queue()
                updated=self.org.catalog[before['id']]
                self.assertEqual(updated['path'],str(path))
                self.assertEqual([o.get('media_key') for o in updated['origins']],[None,'same','repost'])
            table['/api/tracking/status']['instance']='other'
            sources=self.org.video_queue()['videos']
            self.assertEqual(len(sources),2 if download else 1)
            self.assertFalse(any(r.get('library') for r in sources))
