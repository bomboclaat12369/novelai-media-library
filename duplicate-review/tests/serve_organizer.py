import copy,json,os,subprocess,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_organizer import fixture,add_instagram
from app import make_server
with tempfile.TemporaryDirectory() as temp:
    if '--unsourced' in sys.argv:
        from test_unsourced_additions import sample
        engine,bulk,org,ids=sample(temp)
    else:
        engine,bulk,org,ids=fixture(temp)
    # Keep the fixture independent of a Library running on the developer's machine.
    def offline(*args,**kwargs):raise ValueError('Offline test library.')
    engine.library.request=offline
    if '--unsourced' not in sys.argv:
        add_instagram(bulk,ids)
    if '--reference-dates' in sys.argv:
        from test_reference_dates import dates_fixture
        dates_fixture(org,bulk,ids)
    selection_info={}
    if '--partial-outfit' in sys.argv:
        from test_suggested_shoots import partial_outfit
        partial_outfit(bulk,org,ids)
        if '--review-warning' in sys.argv:
            import likely_shoots
            # Fix just the classifier result. The real ranker, pages and decisions run normally.
            warned=sorted(ids[12:17])[2]
            likely_shoots.outfit_checks=lambda refs,cues,details,outfits,candidates:{warned}.intersection(candidates)
    if '--matched-suggestions' in sys.argv:
        from test_organizer import add_review_candidate
        add_review_candidate(bulk,org,ids[4])
    if '--fresh-matching' in sys.argv or '--local-draft' in sys.argv:
        bulk.current['library_sets']={}
        for item in bulk.current['source_catalog'].values():
            item['existing_sets']=[]
        bulk.persist()
        org.bound=None
        org.bind()
        if '--local-draft' in sys.argv:
            # Undated local Set for testing Workbench metadata edits without a Library server.
            draft=dict(id='draft-existing', name='Existing Shoot', members=ids[:2], colors=[])
            with org.db() as db:
                db.execute('INSERT INTO sets VALUES (?,?,?)',(org.scope,draft['id'],json.dumps(draft)))
    if '--pair-review' in sys.argv:
        import outfit_evidence
        from test_post_pairs import sample,swatch
        sample(bulk,org,ids)
        outfit_evidence.analyze=lambda paths:{i:swatch(0 if i in ids[6:8] else 1) for i in paths}
    if '--filmstrip' in sys.argv:
        from test_post_filmstrip import add_filmstrip
        selection_info['filmstrip']=add_filmstrip(bulk,org)
    if '--selection-review' in sys.argv:
        from shutil import copy2
        from engine import sha256,stat_key
        from test_organizer_evidence import add_large_post
        add_large_post(bulk,ids,count=65)
        # Start with two conflicting Set memberships and a genuinely cold selection page.
        org.mutate('save',{'job':'fixture-job','revision':0,'name':'Other shoot','ids':[ids[6]]})
        original=bulk.current
        bulk.current=copy.deepcopy(original)
        other=Path(temp)/'another-collection';other.mkdir()
        source=bulk.current['source_catalog'][ids[2]]
        source['path']=str(copy2(source['path'],other/'another-copy.jpg'))
        bulk.current['id']='other-job'
        bulk.current['config']['roots']=[str(other)]
        bulk.current.pop('collection_id',None);bulk.current.pop('organizer_scope',None)
        bulk.persist()
        bulk.activate(original['id'])
        clip=Path(temp)/'clip.mp4';clip.write_bytes(b'Disposable test clip')
        digest=sha256(clip);video='video:'+digest
        frame=bulk.current['source_catalog'][ids[4]]['path']
        origin={'key':'post:clip','kind':'folder','label':'Disposable clip','path':str(clip)}
        row={'id':video,'sha':digest,'path':str(clip),'stamp':stat_key(clip),'media_type':'video',
             'analysis_sha':sha256(Path(frame)),'matching_frame_path':frame,'frame_seconds':5,
             'sources':{origin['key']:origin},'origins':[origin],'copies':[],'existing_sets':[]}
        with org.db() as db:
            db.execute('INSERT INTO video_references VALUES (?,?,?)',(org.scope,digest,json.dumps(row)))
        def verify_desktop_open(command):
            opened=command if isinstance(command,str) else command[-1]
            if Path(opened)!=clip:raise AssertionError('Opened a different file than the disposable clip.')
        if os.name=='nt':os.startfile=verify_desktop_open
        else:subprocess.Popen=verify_desktop_open
        selection_info={'video':video}
    if '--split-sets' in sys.argv:
        from test_split_sets import seed_legacy
        seed_legacy(org,ids)
    if '--likely-sets' in sys.argv:
        from test_likely_sets import split_source_posts
        split_source_posts(bulk,ids)
        if '--likely-additions' in sys.argv:
            from test_likely_shoots import add_completion_photos
            extras,gap=add_completion_photos(bulk,ids)
            photo=bulk.current['source_catalog'][extras[1]]
            source='forum:pending-repost'
            origin=dict(key=source,kind='forum',label='Pending photo repost',path=photo['path'])
            photo['sources'][source]=origin
            photo['origins'].append(origin)
            bulk.persist()
            selection_info.update(extras=extras,gap=gap)
        if '--likely-post-details' in sys.argv:
            from test_likely_sets import add_post_extra, add_review_gallery
            add_post_extra(bulk)
            add_review_gallery(engine, bulk)
    if "--large" in sys.argv or "--focus" in sys.argv or "--resume" in sys.argv:
        from test_organizer_evidence import add_large_post
        add_large_post(bulk,ids)
        if "--focus" in sys.argv:
            catalog=bulk.current['source_catalog'];item=catalog.pop('dump-image-0900')
            item['id']='a-dump-anchor'
            source=dict(item['sources']['post:dump'],path='original/zzzz.jpg')
            item['sources']={'post:dump':source};item['origins']=[source]
            catalog[item['id']]=item;bulk.persist()
    if "--resume" in sys.argv:
        for n in range(100):
            item=bulk.current['source_catalog'][f'dump-image-{n:04d}']
            source={'key':f'post:extra-{n}','kind':'forum','label':f'Extra post {n}','path':item['path']}
            item['sources'][source['key']]=source;item['origins'].append(source)
        bulk.persist()
    if "--collections" in sys.argv:
        bulk.current['config']['roots']=[r'C:\SMG\Mikayla'];bulk.persist();org.bound=None;org.bind()
        org.mutate('save',{'job':bulk.current['id'],'revision':0,'name':'Mikayla Shoot','ids':[ids[2]]})
        if "--resume" in sys.argv:
            org.mutate('save',{'job':'fixture-job','revision':1,'name':'Sidebar Shoot','ids':[f'dump-image-{n:04d}' for n in range(90)]})
        mikayla=copy.deepcopy(bulk.current)
        bulk.current=copy.deepcopy(mikayla);bulk.current['id']='alice-job';bulk.current['config']['roots']=[r'C:\SMG\Alice'];bulk.persist()
        org.bound=None;org.bind()
        org.mutate('save',{'job':'alice-job','revision':0,'name':'Alice Shoot','ids':[ids[3]]})
        bulk.activate('fixture-job')
    info=selection_info
    if '--download-preview' in sys.argv:
        import sqlite3
        archive = Path(temp) / 'test archive.sqlite3'
        db = sqlite3.connect(archive)
        db.execute('CREATE TABLE archive(entry TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO archive VALUES(?)',[('goonboxMissing',),('goonboxLocal',),('imagepondUnmapped',),('imagepondholiday',)])
        db.commit();db.close()
        root = Path(temp) / 'images'
        (root / 'Post 1' / 'scene (Local).jpg').write_bytes(b'sample')
        held = root / 'ImagePond' / 'Post 1'
        held.mkdir(parents=True)
        from test_engine import artwork
        artwork(9).save(held / 'Holiday_aBcd345Z.jpg')
        with sqlite3.connect(archive) as extra:
            extra.execute("INSERT INTO archive VALUES ('imagepondscene')")
            extra.execute("INSERT INTO archive VALUES ('imagepondwave')")
            extra.executemany("INSERT INTO archive VALUES (?)",[('pixhost314',),('pixhost315',),('goonboxMissing2',)])
        extra.close()
        artwork(10).save(held / 'Scene_hG69Ef3a.jpg')
        other=held.parent/'Post 2'
        other.mkdir()
        artwork(11).save(other/'Wave_ceU92XaG.jpg')
        linked = root/'Post 2640710'
        linked.mkdir()
        for n in (314,315):
            artwork(n-300).save(linked/f'IMG_{n:04}.jpg')
        browser_post = root/'Post 2640712'
        browser_post.mkdir()
        artwork(13).save(browser_post/'Beach_8Za2tHfR.jpg')
        with sqlite3.connect(archive) as extra:
            extra.execute("INSERT INTO archive VALUES ('imagepondbeach')")
        extra.close()
        import archive_post_review
        open_review = archive_post_review.ArchivePostReview.open
        def offline_review(view,post):
            view.sources[post] = {}
            return open_review(view,post)
        archive_post_review.ArchivePostReview.open = offline_review
        bulk.current['config']['roots'] = [str(root)]
        bulk.persist()
        info = {'archive':str(archive)}
        from download_posts import database
        from download_queue import DownloadQueue
        from test_download_posts import receive
        import io
        from test_engine import artwork
        sample = io.BytesIO()
        artwork(33).save(sample,'JPEG')
        receive(DownloadQueue(database(engine.state_dir,bulk.current).parent),'browser',404,2,'stage.jpg',sample.getvalue())
        history=DownloadQueue(database(engine.state_dir,bulk.current).parent)
        history.record_attempt('https://forums.socialmediagirls.com/posts/300/',[
            dict(status='failed',error='AttributeError',position=1,source='https://goonbox.cr/img/example'),
            dict(status='failed',error='Media host: HTTP 404',position=2,key='fixture-missing')])
        import shutil
        if shutil.which('ffmpeg') and shutil.which('ffprobe'):
            from test_download_stream_review import make_stream
            from download_post import validate_media
            make_stream(root/'old recording.mp4')
            q=DownloadQueue(database(engine.state_dir,bulk.current).parent)
            q.observe('silent',post_url='https://forums.socialmediagirls.com/posts/404/',post_id='404',
                      post_date=None,position=3,child='[]',source_url='post',original_name='Silent clip.mp4')
            q.receive('silent',lambda scratch:make_stream(scratch/'silent.mp4'),validate_media)
            info['held_video']=True
            if '--retry-video' in sys.argv:
                import download_instagram as ig
                from test_download_stream_review import sound_clip
                sample_clip=sound_clip(Path(temp)/'original.mp4')
                row=ig.row_from('WB|example|Post_A|11111|1|2026-12-01|mp4|','example','posts')
                ig.install_tables(q)
                ig.register(q,row,{})
                def fake_transfer(_,stage,rows):
                    if [r['media'] for r in rows]!=[row['media']]:
                        raise ValueError('Expected one requested item.')
                    shutil.copyfile(sample_clip,stage/'11111_1.mp4')
                    return True
                def interrupted(*args):
                    fake_transfer(*args)
                    return False
                ig.save_post(q,None,[row],interrupted)
        import download_source_preview as source_preview
        intake=database(engine.state_dir,bulk.current).parent
        folder=intake/'source-preview'
        folder.mkdir()
        evidence=source_preview.Evidence(intake,{'old':'quarantined'},[])
        with sqlite3.connect(folder/'report.sqlite3') as report_db:
            source_preview.initialize(report_db,'fixture','https://www.instagram.com/fixture/')
            for n in range(42):
                source_preview.record(report_db,{'post':'https://www.instagram.com/p/test/','key':f'fixture{n}',
                    'name':f'New image {n}','position':n+1},evidence)
            source_preview.record(report_db,{'post':'https://www.instagram.com/p/test/','key':'old','name':'Known image','position':43},evidence)
            report_db.execute("UPDATE run SET phase='finished'")
        report_db.close()
        real_start = source_preview.start
        def start_preview(directory,url,states,located,install,collection=None):
            recovery_url='https://forums.socialmediagirls.com/posts/2640711/'
            image_url='https://forums.socialmediagirls.com/posts/2640712/'
            if url not in ('https://forums.socialmediagirls.com/posts/2640710/',recovery_url,image_url):
                return real_start(directory,url,states,located,install,collection)
            evidence = source_preview.Evidence(directory,states,located)
            with sqlite3.connect(folder/'report.sqlite3') as listing:
                source_preview.initialize(listing,'linked-preview-'+url.split('/')[-2],url)
                pairs=[('goonboxMissing','Lost one.png'),('goonboxMissing2','Lost two.png')] if url==recovery_url else [
                    (f'pixhost{n}',f'IMG_{n:04}.jpg') for n in (314,315)]
                if url==image_url:
                    name='Beach_8Za2tHfR.jpeg'
                    row=dict(key='imagepondbeach',position=2,child=[1],name=name,date='2026-01-02',
                             provider_page='https://imagepond.net/i/beach',embedded_original='https://media.imagepond.net/media/images/'+name)
                    source_preview.record(listing,dict(row,post=url),evidence)
                    source_preview.save_forum_listing(source_preview.DownloadQueue(directory,collection),url,[row])
                    pairs=[]
                for pos,(key,name) in enumerate(pairs,1):
                    source_preview.record(listing,dict(post=url,key=key,name=name,position=pos),evidence)
                source_preview.record(listing,dict(post=url,complete_names=True),evidence)
                listing.execute("UPDATE run SET phase='finished'")
            listing.close()
            return source_preview.read_report(folder)
        source_preview.start = start_preview
        from download_pilot import DownloadPilot
        import download_recovery
        real_download=DownloadPilot.start
        def fixture_download(pilot,job,roots,collection,url,archives,**options):
            recovery=options.get('recovery')
            if '--retry-video' in sys.argv:
                if (not recovery or recovery['type']!='video-retry' or archives or not options.get('no_archive')
                        or url!=ig.profile('example') or pilot.directory(collection)!=q.directory):
                    raise ValueError('Unexpected retry request.')
                verified=download_recovery.execute(q,None,recovery,transfer=fake_transfer)
                return dict(pilot.status(collection),message='Verified saved copy.' if verified else 'Verification failed.')
            if not recovery:
                return real_download(pilot,job,roots,collection,url,archives,**options)
            def forum(q,post,states,cookies,limit,*,thread,recovery_keys):
                outcomes=[]
                for key in recovery_keys:
                    q.observe(key,post_url=post,post_id='2640711',post_date=None,position=1,child='[]',
                              source_url=post,initial=states[key])
                    def transfer(s):
                        path=s/'recovered.png'
                        artwork(89).save(path)
                        return path
                    status=q.receive(key,transfer,lambda path:'.png',recover=True)
                    outcomes.append(dict(key=key,status=status))
                q.record_attempt(post,outcomes)
                return outcomes
            download_recovery.execute(DownloadQueue(pilot.directory(collection)),Path(temp),recovery,forum=forum)
            return pilot.status(collection)
        DownloadPilot.start=fixture_download
        if '--auto-download' in sys.argv:
            import auto_download
            if '--separate-downloader' in sys.argv:
                # A reopened server only has the collection files and OS locks.
                start_auto=auto_download.start
                def separate_start(pilot,current,collection,body):
                    owner=pilot if body.get('resume') else DownloadPilot(pilot.state)
                    return start_auto(owner,current,collection,body)
                auto_download.start=separate_start
            def listing(src,*args):
                if src['url'].endswith('/groupdemo'):
                    for i in range(5):
                        post=str(829010+i)
                        yield dict(url=src['url']+'/status/'+post,post=post,date='2026-01-03',
                                   key=f'twitter{post}_0_1',num=1,name=post+'.jpg',ext='jpg',
                                   seed=235 if i<3 else 532,quality=74+i*5)
                    return
                if src['url'].endswith('/pausedemo'):
                    import time
                    resuming=bool(args[-1].get('last_post'))
                    for i in range(25):
                        yield dict(post=str(i),key=f'twitter{i}_0_1',ext='mp4',feed='media',profile_total=25)
                        if i==9 and not resuming:
                            for _ in range(200):
                                if args[4]():
                                    return
                                time.sleep(.1)
                    return
                if src['kind']=='FamousBoard':
                    yield dict(url=src['url']+'#post99999',post='99999',date='2026-01-03',
                               key='imagetwistabcdef123456',num=1,name='other.jpg',ext='jpg')
                    return
                if src['kind']=='Instagram':
                    yield auto_download.ig.row_from('WB|example|Post_1|987654321|1|2026-01-01|mp4|','example','posts')
                    return
                yield dict(url=src['url']+'/status/123456',post='123456',date='2026-01-01',
                           key='twitter123456_0_1',num=1,name='test.jpg',ext='jpg')
                if '--auto-repost' in sys.argv:
                    yield dict(url=src['url']+'/status/123457',post='123457',date='2026-01-01',
                               key='twitter123457_0_1',num=1,name='reposted.jpg',ext='jpg')
            def transfer(row,path,install):
                artwork(row.get('seed',126)).save(path/'test.jpg','JPEG',quality=row.get('quality',90 if row['post']=='99999' else 75))
                return path/'test.jpg'
            auto_download.listing=listing
            auto_download.feeds.transfer=transfer
            auto_download.validate_media=lambda path:'.jpg'
    if '--source-post' in sys.argv:
        from test_source_navigation import browser_inventory
        info=browser_inventory(bulk,org,ids)
    if '--video-viewer' in sys.argv:
        from test_video_review import clips
        from test_download_posts import receive
        from download_posts import database
        from download_queue import DownloadQueue
        high,low,other=clips(Path(temp)/'images'/'Post 1')
        receive(DownloadQueue(database(engine.state_dir,bulk.current).parent),'clip',501,1,'repost.mp4',high.read_bytes())
        def stub_library(route,*args,**kwargs):
            if route=='/api/library':return {'characters':[{'id':'owner','name':'Fixture'}]}
            if route=='/api/tracking/status':return {'instance':'disposable'}
            raise ValueError('Offline test library.')
        engine.library.request=stub_library
    if '--background-analysis' in sys.argv:
        import numpy as np
        engine.library.request=offline
        with bulk.db() as db:db.execute('DELETE FROM vectors')
    server=make_server(engine)
    if '--auto-download' in sys.argv and '--fresh-matching' in sys.argv:
        import numpy as np
        class IntakeEncoder:
            def __init__(self,store):pass
            def _prepare(self,ident):pass
            def _prepare_scene(self,ident):pass
            def _encode(self,path):return np.ones(768,np.float32)
            def _encode_scene(self,path):return np.ones((2,768),np.float32)
        server.organizer.model()
        server.organizer.encoder_type=IntakeEncoder
    if '--background-analysis' in sys.argv:
        class ControlledEncoder:
            def __init__(self,store):pass
            def _prepare(self,ident):pass
            def _prepare_scene(self,ident):pass
            def _encode(self,path):
                server.organizer.cancel.wait(45)
                return np.ones(768,np.float32)
            def _encode_scene(self,path):return np.ones((2,768),np.float32)
        server.organizer.model()
        server.organizer.encoder_type=ControlledEncoder
    print(json.dumps({'url':f'http://127.0.0.1:{server.server_port}/organizer','ids':ids,**info}),flush=True)
    if any(flag in sys.argv for flag in ('--source-post','--selection-review','--download-preview','--partial-outfit')):
        import threading
        worker=threading.Thread(target=server.serve_forever)
        worker.start()
        try:sys.stdin.readline()
        finally:
            server.shutdown();worker.join();server.server_close()
            if engine.thread:engine.thread.join()
        if '--review-warning' in sys.argv:
            with org.db() as db:
                payload=db.execute("SELECT payload FROM tracking_events WHERE kind='decision.approved_likely_group' ORDER BY seq DESC LIMIT 1").fetchone()
            if payload:
                event=json.loads(payload[0])
                print(json.dumps(event['visual_suggestions_selected'][warned]),flush=True)
    else:server.serve_forever()
