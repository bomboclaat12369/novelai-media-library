from contextlib import closing
from pathlib import Path
import sys, sqlite3, subprocess, tempfile, time, unittest
from unittest.mock import patch
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import auto_download as auto
import auto_gallery
import auto_sources as feeds
import download_instagram as ig
from download_pilot import DownloadPilot
from download_queue import DownloadQueue
from download_posts import attach
from download_thread import ThreadIndex


class AutoDownloads(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.pilot=DownloadPilot(root.name)
        self.q=DownloadQueue(self.pilot.directory('test'))
        self.url='https://x.com/test_user'
        self.profile='https://www.instagram.com/example/'
        self.smg='https://forums.socialmediagirls.com/threads/example.123/'
        self.archive=Path(root.name)/'old.sqlite3'
        with closing(sqlite3.connect(self.archive)) as db, db:
            db.execute('CREATE TABLE archive(entry TEXT PRIMARY KEY)')
            db.execute("INSERT INTO archive VALUES('twitter123456_0_1')")

    def run_batch(self,url='all',mode='photos',full=False):
        auto.start(self.pilot,{'source_catalog':{}},'test',dict(url=url,mode=mode,full_scan=full))
        for _ in range(250):
            if not self.pilot.active:
                break
            time.sleep(.02)
        state=self.pilot.status('test')['auto']
        self.assertFalse(state['batch']['running'])
        self.assertNotIn('error',state['batch'])
        return state

    def test_cyberdrop_pagination_intake_and_repeat(self):
        import auto_cyberdrop
        url = auto_gallery.ROOT + '/example'
        auto.save(self.q, url, [])
        pages = {
            1: [auto_gallery.tile('/p/11','https://pbs.twimg.com/media/first.jpg:small'),
                auto_gallery.tile('/p/12','https://pbs.twimg.com/ext_tw_video_thumb/99/a.jpg:small')],
            2: [auto_gallery.tile('/p/13','https://pbs.twimg.com/media/first.jpg:small'),
                auto_gallery.tile('/p/14','https://pbs.twimg.com/media/second.jpg:small')],
        }
        fetched = []
        def native(state, operation, target, folder, *, number=1, **kwargs):
            if operation == 'list':
                return dict(rows=pages[number],more=number==1)
            self.assertEqual(operation, 'photo')
            fetched.append(target)
            Image.new('RGB',(12,14),'red' if target.endswith('/11') else 'blue').save(folder/'result.jpg')
            return {'downloaded':True}
        with patch.object(auto_cyberdrop,'runtime',return_value=Path(__file__)), patch.object(auto_cyberdrop,'run_native',native):
            row = self.run_batch(url)['batch']['rows'][0]
            self.assertEqual((row['phase'], row['filtered'], row['checked']), ('Finished',1,3))
            self.run_batch(url,full=True)
        self.assertEqual(fetched,[auto_gallery.ROOT+'/p/11',auto_gallery.ROOT+'/p/14'])
        with closing(self.q.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM occurrences WHERE media_key='twphoto:first'").fetchone()[0],2)

    def test_cyberdrop_partial_listing_remains_retryable(self):
        import auto_cyberdrop
        url = auto_gallery.ROOT + '/example'
        auto.save(self.q, url, [])
        def repeated(*args, **kwargs):
            return dict(rows=[auto_gallery.tile('/p/12','https://pbs.twimg.com/ext_tw_video_thumb/99/a.jpg:small')],more=True)
        with patch.object(auto_cyberdrop,'runtime',return_value=Path(__file__)), patch.object(auto_cyberdrop,'run_native',repeated):
            row = self.run_batch(url)['batch']['rows'][0]
        self.assertEqual(row['phase'],'Stopped')
        self.assertIn('repeated',row['detail'])
        with closing(self.q.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM auto_checkpoints').fetchone()[0],0)

    def test_picazor_downloads_new_photos_and_keeps_the_gallery_origin(self):
        import auto_picazor
        profile='https://picazor.com/en/test_user'
        self.assertEqual(feeds.source('https://www.picazor.com/en/test_user/'),('Picazor',profile))
        auto.save(self.q,profile,[])
        ids=['a'*24,'b'*24]
        def entries(install,url):
            for ident,ext in zip(ids,('jpg','mp4')):
                link='https://picazor.com/uploads/'+ident+'.'+ext
                yield dict(post=ident,key='picazor'+ident,url=link,cdn=link,num=1,
                           date=None,name=ident+'.'+ext,ext=ext,feed='picazor',profile_total=2)
        def transfer(row,folder,install):
            path=folder/'photo.jpg'
            Image.new('RGB',(100,80),'green').save(path)
            return path
        with patch.object(auto_picazor,'entries',entries),patch.object(feeds,'transfer',side_effect=transfer) as fetch:
            first=self.run_batch(profile)
            self.assertEqual(first['batch']['rows'][0]['filtered'],1)
            self.assertEqual(first['sources'][0]['photo_count'],1)
            self.assertEqual(fetch.call_count,1)
            self.run_batch(profile)
            self.assertEqual(fetch.call_count,1)
        with closing(self.q.connect()) as db:
            self.assertEqual(db.execute('SELECT post_id,entry_url,original_name FROM occurrences JOIN source_details USING(post_url,media_key,link_position,child_position)').fetchone(),(ids[0],profile,ids[0]+'.jpg'))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM objects').fetchone()[0],1)

    def test_first_repeat_archive_and_groups(self):
        auto.save(self.q,self.url,[str(self.archive)])
        auto.save(self.q,self.profile,[])
        self.assertFalse(auto.status(self.pilot.directory('other')))
        calls=[]
        def listing(install,url):
            for n,ext in enumerate(('jpg','jpg','jpg','mp4'),1):
                yield feeds.x_row(f'WB|Test_User|123456|0|{n}|2026-01-01|{ext}|https://pbs.twimg.com/a','test_user')
        def transfer(row,folder,install):
            calls.append(row['key'])
            path=folder/'a.jpg'
            Image.new('RGB',(180,240),'blue').save(path)
            return path
        with patch.object(feeds,'x_feed',listing),patch.object(feeds,'transfer',transfer),patch.object(auto,'validate_media',lambda p:'.jpg'):
            first=self.run_batch(self.url)
            self.assertEqual(first['counts'],{'pending':1},first)
            self.assertEqual(len(first['batch']['rows']),1)
            self.assertEqual(calls,['twitter123456_0_2','twitter123456_0_3'])
            self.run_batch(self.url)
            self.assertEqual(len(calls),2)
            self.run_batch(self.url,'both')
            self.assertEqual(calls[-1],'twitter123456_0_4')
        self.assertEqual(self.q.stored('twitter123456_0_1'),'archive_review')
        catalog={}
        attach(catalog,self.q.database,{})
        self.assertEqual(len(catalog),1)
        r=auto.review(self.q,{})['rows'][0]
        digest=r['id']
        self.assertEqual(catalog[digest]['auto_batch'],1)
        self.assertIn('twitter:123456',catalog[digest]['sources'])
        with closing(self.q.connect()) as db:
            self.assertTrue(auto.preview_path(self.q.directory,db,digest).is_file())
        auto.review(self.q,dict(ids=[digest],decision='skipped'))
        self.assertFalse(auto.review(self.q,{})['rows'])
        hidden={}
        attach(hidden,self.q.database,{})
        self.assertFalse(hidden)
        auto.review(self.q,dict(ids=[digest],decision='pending',tab='skipped'))
        attach(hidden,self.q.database,{})
        self.assertEqual(hidden[digest]['auto_batch'],1)
        auto.review(self.q,dict(ids=[digest],decision='accepted'))
        attach(catalog,self.q.database,{})
        self.assertEqual(list(catalog),[digest])
        self.assertIn('twitter:123456',catalog[digest]['sources'])
        self.assertEqual(len(catalog[digest]['origins']),3)
        # Several occurrences on one source contribute just one file. The same
        # digest also shows up on a different saved source, with a different URL.
        self.assertEqual([s['shared_files'] for s in auto.status(self.q.directory)['sources']],[0,0])
        self.q.observe('twitter123456_0_2',post_url=self.profile+'p/example/',post_id='123457',
                       post_date='2026-01-02',position=1,child='',source_url='example',
                       entry_url=self.profile,original_name='same.jpg')
        rows=auto.status(self.q.directory)['sources']
        self.assertEqual([(s['photo_count'],s['shared_files']) for s in rows],[(1,1),(1,1)])
        auto.save(self.q,self.url,[],True)
        self.assertNotIn('shared_files',auto.status(self.q.directory)['sources'][0])
        self.assertEqual(self.q.stored('twitter123456_0_2'),'complete')

    def test_one_bad_source_does_not_stop_another(self):
        auto.save(self.q,self.url,[str(self.archive)])
        auto.save(self.q,self.profile,[])
        self.archive.rename(self.archive.with_suffix('.old'))
        def listing(install,user,feed,cursor,limited):
            yield ig.row_from('WB|example|abcdef|11111|1|2026-01-01|jpg|',user,feed)
        def transfer(install,path,rows):
            Image.new('RGB',(180,240),'red').save(path/'11111_1.jpg')
            return True
        with patch.object(ig,'discover',listing),patch.object(ig,'transfer_post',transfer),patch.object(ig,'validate_media',lambda p:'.jpg'):
            state=self.run_batch()
            self.assertEqual([r['phase'] for r in state['batch']['rows']],['Stopped','Finished'],state)
            self.assertEqual(state['counts']['pending'],1)
            self.assertEqual(self.run_batch()['batch']['rows'][1]['saved'],0)

    def test_invalid_source_subset_rejected(self):
        auto.save(self.q,self.profile,[])
        for urls in ([],self.profile,[self.profile,self.url],[None]):
            with self.assertRaisesRegex(ValueError,'saved source'):
                auto.start(self.pilot,{},'test',dict(urls=urls,mode='photos'))
        self.assertFalse(self.pilot.active)

    def instagram_run(self,errors):
        auto.save(self.q,self.profile,[])
        calls=[]
        def listing(install,user,feed,cursor,limited):
            for i in range(4):
                post='first' if i<3 else 'second'
                yield ig.row_from(f'WB|example|{post}|{11111+i}|{i%3+1}|2026-01-01|jpg|',user,feed)
        def transfer(install,path,rows):
            calls.append([r['media'] for r in rows])
            if rows[0]['post']=='first' and errors:
                raise subprocess.CalledProcessError(4,['gallery-dl-instagram.exe'],stderr=errors.pop(0))
            for r in rows:
                Image.new('RGB',(160,200),((int(r['media'])-11110)*30,80,110)).save(path/f"{r['media']}_{r['num']}.jpg")
            return True
        with patch.object(ig,'discover',listing),patch.object(ig,'transfer_post',transfer),patch.object(ig,'validate_media',lambda p:'.jpg'):
            state=self.run_batch()
        with closing(self.q.connect()) as db:
            history=''.join(r[0] for r in db.execute('SELECT outcomes FROM attempts'))
        self.assertNotIn('SECRET',history+str(state))
        return state['batch']['rows'][0],calls,history

    def test_failed_carousel_retried_after_other_posts(self):
        row,calls,history=self.instagram_run([b'timeout https://private/SECRET'])
        self.assertEqual(calls,[['11111','11112','11113'],['11114'],['11111','11112','11113']])
        self.assertIn('timed out',history)
        self.assertEqual((row['checked'],row['saved'],row['failed'],row['phase']),(4,4,0,'Finished'))
        self.assertNotIn('issue',row)

    def test_retry_limit(self):
        row,calls,_=self.instagram_run([b'unknown SECRET']*3)
        self.assertEqual(len(calls),3)
        self.assertEqual((row['checked'],row['saved'],row['failed'],row['phase']),(4,1,3,'Needs attention'))

    def test_denied_post_not_retried(self):
        row,calls,_=self.instagram_run([b'HTTP 403 SECRET'])
        self.assertEqual(len(calls),2)
        self.assertIn('denied access',row['issue'])
        self.assertEqual((row['failed'],row['saved']),(3,1))

    def test_listing_error_safe_and_actionable(self):
        with patch.object(ig.subprocess,'Popen') as popen:
            proc=popen.return_value.__enter__.return_value
            proc.stdout=iter([])
            proc.stderr=iter(['login_required SECRET','unknown SECRET'])
            proc.wait.return_value=4
            with self.assertRaisesRegex(ValueError,'sign-in') as error:
                list(ig.discover(Path('.'),'example','posts',None,False))
            self.assertNotIn('SECRET',str(error.exception))

    def test_rate_limit_stops_instagram(self):
        row,calls,_=self.instagram_run([b'HTTP 429 SECRET'])
        self.assertEqual(len(calls),1)
        self.assertIn('rate limit',row['detail'])
        self.assertEqual(row['phase'],'Stopped')

    def test_pause_stops_next_source(self):
        auto.save(self.q,self.url,[])
        auto.save(self.q,self.profile,[])
        def pause(*args):
            self.pilot.pause('test')
            yield {}
        with patch.object(feeds,'x_feed',pause):
            state=self.run_batch()
        self.assertTrue(state['batch']['paused'])
        self.assertEqual([s['phase'] for s in state['batch']['rows']],['Paused','Waiting'])

    def test_quick_overlap_requires_distinct_complete_posts(self):
        def rows(posts):
            for p in posts:
                for i in range(20 if p==0 else 1):
                    yield dict(post=str(p),key=f'{p}-{i}')
        before={}
        def check(posts,feed='media'):
            return list(auto.recent(rows(posts),feed,before,{}, {},lambda:False))
        list(auto.recent(rows(range(80)),'media',{},before,{},lambda:False))
        result=check([0,81,1,2,3,4,82,*range(5,80)])
        self.assertEqual(len([r for r in result if r['post']=='0']),20)
        self.assertEqual(result[-1]['post'],'16')
        self.assertTrue({'81','82'}<={r['post'] for r in result})
        self.assertEqual(len(check(range(80),'reels')),99)
        self.assertEqual(len(check(range(111,171))),60)

    def test_upgrade_needs_proof_of_a_completed_listing(self):
        auto.save(self.q,self.url,[])
        for i in range(16):
            post=str(123456+i)
            link=self.url+'/status/'+post
            self.q.observe('twitter'+post+'_0_1',post_url=link,post_id=post,position=1,child='[]',
                           source_url=link,entry_url=self.url,initial='archive_review',post_date='2026-01-01')
        row=dict(kind='X',url=self.url,checked=16,filtered=0,failed=0,phase='Finished')
        for paused,expected in [(True,False),(False,True)]:
            auto.persist(self.q,dict(mode='photos',rows=[row],paused=paused,running=False))
            with closing(self.q.connect()) as db,db:
                db.execute('DROP TABLE auto_checkpoints')
            auto.setup(self.q)
            with closing(self.q.connect()) as db:
                self.assertEqual(bool(auto.previous_scan(db,self.url,'photos',False)),expected)
                self.assertFalse(auto.previous_scan(db,self.url,'both',False))

    def test_quick_runs_and_media_scope(self):
        auto.save(self.q,self.url,[])
        def feed(*args):
            for n in range(35):
                yield feeds.x_row(f'WB|Test_User|{123456+n}|0|1|2026-01-01|mp4|https://pbs.twimg.com/a','test_user')
        with patch.object(feeds,'x_feed',feed):
            def check(full=False):
                return self.run_batch(full=full)['batch']['rows'][0]['checked']
            self.assertEqual(check(),35)
            self.assertEqual(check(),12)
            with closing(self.q.connect()) as db:
                self.assertFalse(auto.previous_scan(db,self.url,'both',False))
            self.assertEqual(check(True),35)
            self.assertEqual(check(),12)
            def incomplete(*args):
                yield from list(feed())[:4]
                raise ValueError('lost connection')
            with patch.object(feeds,'x_feed',incomplete):
                self.assertEqual(self.run_batch()['batch']['rows'][0]['phase'],'Stopped')
            self.assertEqual(check(),12)

    def test_forum_rechecks_last_two_pages_and_falls_back_if_shifted(self):
        from types import SimpleNamespace
        src=dict(url='https://www.famousboard.com/threads/123-Example',kind='FamousBoard',other_links=0)
        calls=[]
        def fetch(url,n):
            calls.append(n)
            return SimpleNamespace(rows=[],posts=[str(n)],next=n<6,unsupported=0)
        def run(old):
            mark={}
            with patch.object(feeds,'board_page',fetch):
                list(auto.listing(src,None,lambda:None,'photos',None,lambda:False,old,mark))
            return mark
        saved=run({})
        self.assertEqual(calls,[1,2,3,4,5,6])
        calls.clear()
        run(saved)
        self.assertEqual(calls,[5,6])
        calls.clear()
        run(dict(saved,boundary=['deleted']))
        self.assertEqual(calls,[5,1,2,3,4,5,6])

    def test_readers(self):
        for bad in ('https://x.com.attacker.test/u','https://www.instagram.com/p/abc','https://www.twpornstars.com/p/1','file:///a'):
            with self.assertRaises(ValueError):feeds.source(bad)
        self.assertEqual(feeds.source(self.smg+'page-9')[1],self.smg)
        url=feeds.source('https://www.famousboard.com/threads/123-Example/page4')[1]
        self.assertEqual(url,'https://www.famousboard.com/threads/123-Example')
        b=feeds.Board(url)
        b.feed('<a rel="next"></a><li id="post_42"><span class="date">December 3rd, 2026,&nbsp;</span>'
               '<div id="post_message_42"><blockquote class="postcontent restore">'
               '<a href="https://imagetwist.com/abcdef123456/one.jpg"></a><blockquote><a href="https://imagetwist.com/abcdef123457/"></a></blockquote></blockquote></div>')
        self.assertTrue(b.next)
        self.assertEqual([(r['key'],r['date']) for r in b.rows],[('imagetwistabcdef123456','2026-12-03')])
        self.assertIsNone(feeds.x_row('WB|other|123456|0|1|2026-01-01|jpg|anything','user'))
        self.assertIsNone(auto_gallery.tile('/p/123','https://example.com/media/a.jpg'))
        self.assertEqual(auto_gallery.tile('/p/123','https://pbs.twimg.com/amplify_video_thumb/123/img/a.jpg:small')['ext'],'mp4')
        self.assertTrue(auto_gallery.tile('/p/123','https://pbs.twimg.com/media/test.jpg:small')['cdn'].endswith('name=orig'))

    def test_gallery_challenge_and_plain_http_error_are_distinguished(self):
        from unittest.mock import Mock, patch
        page=Mock()
        page.url=auto_gallery.ROOT+'/example'
        response=Mock(url=page.url,status=403,headers={},frame=page.main_frame)
        page.goto.side_effect=lambda *args,**kwargs:page.on.call_args.args[1](response)
        page.is_closed.return_value=False
        page.locator.return_value.count.return_value=0
        page.title.return_value='Just a moment...'
        note=Mock()
        with patch.object(auto_gallery.time,'monotonic',side_effect=[0,1,181]):
            with self.assertRaisesRegex(ValueError,'verification did not complete'):
                auto_gallery.read_page(page,page.url,'img',lambda:False,note)
        self.assertIn('Verification required',note.call_args.args[0])
        page.title.return_value='Forbidden'
        page.get_by_text.return_value.count.return_value=0
        with self.assertRaisesRegex(ValueError,'HTTP 403'):
            auto_gallery.read_page(page,page.url,'img',lambda:False,note)

    def test_gallery_uses_new_document_status_after_manual_verification(self):
        from unittest.mock import Mock
        page=Mock()
        page.url=auto_gallery.ROOT+'/example'
        def enter(status,headers):
            response=Mock(status=status,headers=headers,url=page.url,frame=page.main_frame)
            page.on.call_args.args[1](response)
        page.goto.side_effect=lambda *args,**kwargs:enter(403,{'cf-mitigated':'challenge'})
        page.wait_for_timeout.side_effect=lambda ms:enter(200,{})
        page.is_closed.return_value=False
        page.title.return_value='Profile'
        page.get_by_text.return_value.count.return_value=0
        page.locator.return_value.count.side_effect=[0,0,1]
        note=Mock()
        self.assertTrue(auto_gallery.read_page(page,page.url,'img',lambda:False,note))
        self.assertIn('Verification required',note.call_args_list[0].args[0])
        self.assertIn('gallery to load',note.call_args_list[1].args[0])
        page.remove_listener.assert_called_once_with(*page.on.call_args.args)

    def test_gallery_autoplay_cannot_substitute_another_video(self):
        url=auto_gallery.ROOT+'/p/42'
        poster='/amplify_video_thumb/345/img/test.jpg:small'
        video='https://video.twimg.com/amplify_video/345/vid/one.mp4'
        self.assertEqual(auto_gallery.checked_mp4(url,url,poster,video),video)
        with self.assertRaises(ValueError):
            auto_gallery.checked_mp4(url,url+'9',poster,video)
        with self.assertRaises(ValueError):
            auto_gallery.checked_mp4(url,url,poster,video.replace('345','346'))
        self.assertIsNone(auto_gallery.checked_mp4(url,url,poster,'https://example.org/video.mp4'))

    def test_forum_new_pages_before_old_failures(self):
        auto.setup(self.q)
        self.q.auto_source=self.smg
        pages=[]
        def fetch(url,page):
            pages.append(page)
            return (['1'] if len(pages)==1 else ['1','2']),None
        posts=[]
        def process(p):
            posts.append(p)
            return [dict(status='failed' if p=='1' else 'complete')]
        for _ in range(2):
            ThreadIndex(self.q,self.smg).download('x',fetch,process,lambda:False)
        self.assertEqual(pages,[1,1])
        self.assertEqual(posts,['1','2'])
