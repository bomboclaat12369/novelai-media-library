from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import download_stream_review as review
import download_instagram as ig
import download_pilot as pilot
import download_recovery as recovery
from download_post import validate_media, staged_media
from download_queue import DownloadQueue, WorkerBusy, download_session, single_worker


def make_stream(path, audio=False):
    source = ['sine=frequency=500:duration=0.4','-c:a','aac'] if audio else ['color=c=black:s=64x64:d=0.4','-c:v','libx264']
    subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',*source,str(path)],check=True,timeout=30)
    return path


def sound_clip(path, color='black'):
    subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',f'color=c={color}:s=64x64:d=0.4',
                    '-f','lavfi','-i','sine=frequency=500:duration=0.4','-c:v','libx264','-c:a','aac',str(path)],
                   check=True,timeout=30)
    return path


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg is required for stream tests')
class VideoReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.q=DownloadQueue(self.temp.name)

    def observe(self,key):
        self.q.observe(key,post_url='post',post_id='1',post_date=None,position=1,child='[]',source_url='post',
                       original_name=key+'.mp4')

    def instagram(self,media=11111):
        row=ig.row_from(f'WB|example|Post_A|{media}|1|2026-12-01|mp4|','example','posts')
        ig.install_tables(self.q)
        ig.register(self.q,row,{})
        return row

    def test_interrupted_post_is_not_a_silent_video_or_a_success(self):
        for media,kind in enumerate(('silent','embedded','split'),11111):
            row=self.instagram(media)
            def interrupted(_,stage,rows):
                name=f"{media}_1"
                if kind=='embedded':
                    sound_clip(stage/(name+'.mp4'))
                elif kind=='split':
                    make_stream(stage/(name+'.fdash-123v.mp4'))
                    make_stream(stage/(name+'.fdash-456a.m4a'),audio=True)
                else:
                    make_stream(stage/(name+'.mp4'))
                raise subprocess.CalledProcessError(1,['gallery-dl-instagram.exe'],stderr=b'HTTP 403 cookie=hidden')
            outcome,=ig.save_post(self.q,None,[row],interrupted)
            self.assertEqual(outcome['status'],'review_streams')
            held=review.listing(self.q)['items'][-1]
            self.assertTrue(held['playable'])
            self.assertFalse(held['eligible'])
            self.assertEqual(outcome['http_status'],403)
            self.assertNotIn('hidden',json.dumps(outcome))
            with self.assertRaises(ValueError):
                review.accept(self.q,[held])
            ig.save_post(self.q,None,[row],lambda *_:self.fail('unexpected second transfer'))

    def test_alternate_or_partial_components_require_review(self):
        for i,ending in enumerate(('.fdash_456a.m4a','_fdash-456a.mp4','-fdash_456a.m4a','.fdash-456a.m4a.part')):
            row=self.instagram(12001+i)
            def transfer(_,stage,rows):
                base=f"{row['media']}_1"
                make_stream(stage/(base+'.mp4'))
                (stage/(base+ending)).write_bytes(b'unfinished')
                return True
            ig.save_post(self.q,None,[row],transfer)
            held=review.listing(self.q)['items'][-1]
            self.assertFalse(held['eligible'])
            self.assertTrue(held['playable'])
            self.assertEqual([p.read_bytes() for p in self.q.directory.rglob('*'+ending) if p.is_file() and
                              p.name.startswith(row['media']+'_1')],[b'unfinished'])

    def test_nearby_position_source_and_prior_partial_do_not_supply_audio(self):
        row=self.instagram()
        old=self.q.directory/'ig-post-Post_A'
        old.mkdir()
        stale=make_stream(old/'11111_1.fdash-456a.m4a',audio=True)
        def transfer(_,stage,rows):
            make_stream(stage/'11111_1.mp4')
            make_stream(stage/'11111_10.fdash-456a.m4a',audio=True)
            return True
        ig.save_post(self.q,None,[row],transfer)
        self.assertEqual(self.q.stored(row['key']),'review_streams')
        self.assertTrue(review.listing(self.q)['items'][0]['eligible'])
        self.assertTrue(stale.is_file())

    def incomplete(self, *, embedded=False, ambiguous=False):
        row=self.instagram()
        def interrupted(_,stage,rows):
            if ambiguous:
                make_stream(stage/'11111_1.fdash_456a.m4a',audio=True)
            (sound_clip if embedded else make_stream)(stage/'11111_1.mp4')
            return ambiguous
        ig.save_post(self.q,None,[row],interrupted)
        item,=review.listing(self.q)['items']
        self.assertTrue(item['retryable'] and not item['eligible'])
        with closing(self.q.connect()) as db:
            held=review.held_path(self.q.directory,db,row['key'],item['digest'])
        return item,held

    def test_explicit_retry_verifies_only_identical_media_and_requires_acceptance(self):
        item,path=self.incomplete(embedded=True)
        original=path.read_bytes()
        plan=review.retry_plan(self.q,item)
        def transfer(_,stage,rows):
            self.assertEqual([(r['user'],r['post'],r['media'],r['num']) for r in rows],
                             [('example','Post_A','11111',1)])
            shutil.copyfile(path,stage/'11111_1.mp4')
            return True
        self.assertTrue(recovery.execute(self.q,None,plan,transfer=transfer))
        self.q=DownloadQueue(self.temp.name)
        fresh,=review.listing(self.q)['items']
        self.assertTrue(fresh['eligible'] and fresh['verifiedRetry'] and fresh['hasAudio'])
        self.assertFalse(fresh['retryable'])
        self.assertFalse(list(self.q.directory.glob('video-check-*')))
        with self.assertRaises(ValueError):
            recovery.execute(self.q,None,plan,transfer=lambda *_:self.fail('double retry'))
        for stale in (item,dict(fresh,hasAudio=False),dict(fresh,verifiedRetry=False)):
            with self.assertRaises(ValueError):
                review.accept(self.q,[stale])
        self.assertEqual(self.q.stored(item['key']),'review_streams')
        review.accept(self.q,[fresh])
        self.assertEqual(self.q.stored(item['key']),'complete')
        self.assertEqual(original,path.read_bytes())
        with self.assertRaises(ValueError):
            review.retry_plan(self.q,item)

    def test_ambiguous_streams_never_join_and_still_need_manual_review_after_retry(self):
        item,path=self.incomplete(ambiguous=True)
        original=path.read_bytes()
        def transfer(_,stage,rows):
            shutil.copyfile(path,stage/'11111_1.mp4')
            return True
        self.assertTrue(recovery.execute(self.q,None,review.retry_plan(self.q,item),transfer=transfer))
        fresh,=review.listing(self.q)['items']
        self.assertTrue(fresh['eligible'] and fresh['verifiedRetry'])
        self.assertFalse(fresh['hasAudio'])
        self.assertTrue(list(self.q.directory.rglob('11111_1.fdash_456a.m4a')))
        self.assertEqual(original,path.read_bytes())
        with self.assertRaises(ValueError):
            review.accept(self.q,[item])
        review.accept(self.q,[fresh])
        self.assertEqual(self.q.stored(item['key']),'complete')

    def test_retry_preserves_failed_different_and_partial_copies(self):
        item,path=self.incomplete()
        original=path.read_bytes()
        def different(_,stage,rows):
            sound_clip(stage/'11111_1.mp4','red')
            return True
        def partial(_,stage,rows):
            shutil.copyfile(path,stage/'11111_1.mp4')
            (stage/'11111_1.fdash-456a.m4a.part').write_bytes(b'incomplete')
            return True
        def failure(_,stage,rows):
            shutil.copyfile(path,stage/'11111_1.mp4')
            raise subprocess.CalledProcessError(1,['gallery-dl-instagram.exe'],stderr=b'HTTP 403 cookie=hidden')
        for transfer in (different,partial,failure):
            plan=review.retry_plan(self.q,item)
            self.assertFalse(recovery.execute(self.q,None,plan,transfer=transfer))
            fresh,=review.listing(self.q)['items']
            self.assertTrue(fresh['retryable'] and not fresh['eligible'])
            self.assertNotEqual(fresh['retryToken'],item['retryToken'])
            self.assertEqual(original,path.read_bytes())
            with self.assertRaises(ValueError):
                recovery.execute(self.q,None,plan,transfer=lambda *_:self.fail('stale retry'))
            item=fresh
        self.assertEqual(len(list(self.q.directory.glob('video-check-*/11111_1.mp4'))),3)
        with closing(self.q.connect()) as db:
            attempts=db.execute('SELECT outcomes FROM attempts ORDER BY id').fetchall()
            self.assertEqual(len(attempts),7)
            self.assertNotIn('hidden',str(attempts))
            self.assertEqual(json.loads(attempts[-1][0])[0]['http_status'],403)

    def test_stale_owner_ambiguous_receipt_or_prior_decision_blocks_before_transfer(self):
        item,path=self.incomplete()
        plan=review.retry_plan(self.q,item)
        with closing(self.q.connect()) as db:
            for sql,args in (
                ("UPDATE ig_items SET user='another'",()),
                ("UPDATE source_details SET entry_url='https://www.instagram.com/another/'",()),
                ("UPDATE occurrences SET link_position=2",()),
                ("INSERT INTO ig_items SELECT 'other',post,media,num,day,ext FROM ig_items",()),
                ("INSERT INTO media SELECT 'alias',status,digest,size,error FROM media",()),
                ("INSERT INTO attempts(post_url,outcomes) SELECT post_url,outcomes FROM attempts",()),
                ("INSERT INTO recovery_exclusions VALUES(?,NULL,NULL,1)",(item['key'],)),
                ("INSERT INTO archive_locations VALUES(?,?,?)",(item['key'],str(path),item['digest'])),
                ("INSERT INTO keeper_index VALUES(?,?)",(item['digest'],str(path))),
            ):
                with self.subTest(sql=sql):
                    db.execute(sql,args)
                    self.assertIsNone(review._source(db,self.q.directory,item['key'],item['digest']))
                    db.rollback()
            db.execute('CREATE TABLE auto_review(digest TEXT,media_key TEXT,url TEXT,decision TEXT)')
            db.execute("INSERT INTO auto_review VALUES(?,?,?,'skipped')",(item['digest'],item['key'],plan['source']))
            db.commit()
            with self.assertRaises(ValueError):
                recovery.execute(self.q,None,plan,transfer=lambda *_:self.fail('skipped video'))
            db.execute("UPDATE auto_review SET decision='pending'")
            db.commit()
        self.assertTrue(review.listing(self.q)['items'][0]['retryable'])
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            recovery.execute(self.q,None,plan,transfer=lambda *_:self.fail('changed file'))

    def test_change_while_retrying_rejects_late_success(self):
        item,path=self.incomplete()
        def transfer(_,stage,rows):
            shutil.copyfile(path,stage/'11111_1.mp4')
            with closing(self.q.connect()) as db,db:
                db.execute("UPDATE ig_items SET user='changed'")
            return True
        with self.assertRaises(ValueError):
            recovery.execute(self.q,None,review.retry_plan(self.q,item),transfer=transfer)
        fresh,=review.listing(self.q)['items']
        self.assertFalse(fresh['retryable'] or fresh['eligible'])
        self.assertEqual(self.q.stored(item['key']),'review_streams')

    def test_pilot_uses_existing_selected_worker_and_locks_without_resetting_keepers(self):
        root=Path(self.temp.name)
        downloads=pilot.DownloadPilot(root)
        self.q=DownloadQueue(downloads.directory('current'))
        self.q.index_keepers([('unrelated','saved')])
        item,path=self.incomplete()
        plan=review.retry_plan(self.q,item)
        for name in ('gallery-dl-instagram.exe','Instagram-Posts-Reels-By-Post.json','cookies-instagram.txt'):
            (root/name).touch()
        args=('job',[],'current',plan['source'],[])
        with self.assertRaisesRegex(ValueError,'catalog'):
            downloads.start(*args,recovery=plan,no_archive=True,catalog={'known':{'sha':item['digest']}})
        calls=[]
        def transfer(_,stage,rows):
            calls.append([r['key'] for r in rows])
            shutil.copyfile(path,stage/'11111_1.mp4')
            return True
        run=subprocess.run
        def child(command,**kwargs):
            if command[0] in ('ffmpeg','ffprobe'):
                return run(command,**kwargs)
            self.assertEqual(Path(command[2]).name,'download_recovery.py')
            self.assertEqual(json.loads(kwargs['input']),plan)
            with self.assertRaises(WorkerBusy),download_session(self.q.directory):
                self.fail('session was not locked')
            with single_worker(self.q.directory):
                ok=recovery.execute(self.q,root,plan,transfer=transfer)
            return subprocess.CompletedProcess(command,0 if ok else 1)
        def execute(collection,session,work):
            with session:
                state=downloads.status(collection)
                self.assertTrue(state['running'])
                self.assertIn('Verifying one saved video',state['message'])
                downloads.message[collection]=work()
                downloads.active=None
        with patch.object(pilot,'installation',return_value=root),patch.object(downloads,'launch',execute),\
                patch.object(pilot.subprocess,'run',child):
            state=downloads.start(*args,recovery=plan,no_archive=True)
        self.assertFalse(state['running'])
        self.assertIn('confirmed',state['message'])
        self.assertEqual([[item['key']]],calls)
        with closing(self.q.connect()) as db:
            self.assertEqual(db.execute('SELECT * FROM keeper_index').fetchall(),[('unrelated','saved')])
        with download_session(self.q.directory):
            self.assertTrue(review.listing(self.q)['items'][0]['verifiedRetry'])

    def test_auto_scan_respects_saved_hold_and_does_not_retry_on_rescan(self):
        import auto_download as auto
        downloads=pilot.DownloadPilot(self.temp.name)
        self.q=DownloadQueue(downloads.directory('current'))
        source=ig.profile('example')
        auto.save(self.q,source,[])
        calls=[]
        def listing(install,user,feed,cursor,limited):
            yield ig.row_from('WB|example|Post_A|11111|1|2026-12-01|mp4|',user,feed)
        def interrupted(_,stage,rows):
            calls.append([row['key'] for row in rows])
            make_stream(stage/'11111_1.mp4')
            return False
        def execute(collection,session,work):
            with session:
                work()
                downloads.active=downloads.token=None
        with patch.object(auto,'installation',return_value=Path(self.temp.name)),patch.object(ig,'discover',listing),\
                patch.object(ig,'transfer_post',interrupted),patch.object(downloads,'launch',execute):
            for first in (True,False):
                auto.start(downloads,{'source_catalog':{}},'current',dict(url=source,mode='both',full_scan=True))
                status=downloads.status('current')
                self.assertEqual(status['held_videos'],1)
                row,=status['auto']['batch']['rows']
                self.assertEqual((row['silent'],row['failed'],row['known']),(int(first),0,int(not first)))
                item,=review.listing(self.q)['items']
                self.assertTrue(item['retryable'] and not item['eligible'])
        self.assertEqual(calls,[['instagram11111']])
        auto.save(self.q,source,[],remove=True)
        with self.assertRaises(ValueError):
            review.retry_plan(self.q,item)

    def test_lone_video_component_and_final_with_partial_are_not_complete(self):
        for i,name in enumerate(('12345_1.fdash-777v.mp4','12346_1.mp4')):
            row=self.instagram(12345+i)
            def transfer(_,stage,rows):
                if i:
                    sound_clip(stage/name)
                    (stage/(name+'.part')).write_bytes(b'part')
                else:
                    make_stream(stage/name)
                return True
            ig.save_post(self.q,None,[row],transfer)
            item=review.listing(self.q)['items'][-1]
            self.assertEqual(item['key'],row['key'])
            self.assertTrue(item['retryable'] and not item['eligible'])
            self.assertEqual(self.q.stored(row['key']),'review_streams')

    def test_silent_batch_retry_and_changed_file(self):
        for key in ('first','second'):
            self.observe(key)
            self.assertEqual('review_streams',self.q.receive(key,lambda s:make_stream(s/'clip.mp4'),validate_media))
        self.q=DownloadQueue(self.temp.name)
        first,second=review.listing(self.q)['items']
        self.assertFalse(first['retryable'])
        with self.assertRaises(ValueError):
            review.retry_plan(self.q,first)
        self.assertTrue(first['eligible'] and second['playable'])
        self.assertEqual(self.q.receive('first',lambda s:self.fail('redownload'),validate_media),'review_streams')
        with self.assertRaises(ValueError):
            review.accept(self.q,[first,dict(second,digest='0'*64)])
        self.assertEqual(self.q.stored('first'),'review_streams')
        review.accept(self.q,[first])
        review.accept(self.q,[first])
        self.assertEqual([r['key'] for r in review.listing(self.q)['items']],['second'])
        with closing(self.q.connect()) as db:
            path=review.held_path(self.q.directory,db,'second',second['digest'])
            path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            review.accept(self.q,[second])
        self.assertFalse(review.listing(self.q)['items'][0]['eligible'])

    def test_split_dash_and_multiple_audio_candidates(self):
        def parts(s, ambiguous=False):
            video=make_stream(s/'clip.fdash-123v.mp4')
            audio=make_stream(s/'clip.fdash-456a.m4a',audio=True)
            if ambiguous:
                shutil.copyfile(audio,s/'clip.fdash-987a.m4a')
            self.assertEqual(staged_media(s/'clip.mp4'),video)
            return video
        self.observe('ok')
        self.assertEqual(self.q.receive('ok',parts,validate_media),'complete')
        merged,=list((self.q.directory/'files').glob('*.mp4'))
        self.assertEqual(validate_media(merged),'.mp4')
        self.observe('ambiguous')
        self.assertEqual(self.q.receive('ambiguous',lambda s:parts(s,True),validate_media),'review_streams')
        item,=review.listing(self.q)['items']
        self.assertTrue(item['playable'])
        self.assertFalse(item['eligible'])
        with self.assertRaises(ValueError):
            review.accept(self.q,[item])

    def test_old_hold_preserves_original_and_matches_only_its_key(self):
        self.observe('old')
        with closing(self.q.connect()) as db,db:
            db.execute("UPDATE media SET status='review_streams',error='ReviewStreams' WHERE media_key='old'")
        tag=hashlib.sha256(b'old').hexdigest()[:16]
        scratch=self.q.directory/('incoming-'+tag+'-old')
        scratch.mkdir()
        original=make_stream(scratch/'media.mp4')
        item,=review.listing(self.q)['items']
        self.assertTrue(item['eligible'])
        review.accept(self.q,[item])
        self.assertTrue(original.is_file())
