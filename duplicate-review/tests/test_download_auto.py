from contextlib import closing
from pathlib import Path
import sys, sqlite3, subprocess, tempfile, time, unittest
from unittest.mock import patch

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

    def run_batch(self,url='all',mode='photos'):
        auto.start(self.pilot,{'source_catalog':{}},'test',dict(url=url,mode=mode))
        for _ in range(250):
            if not self.pilot.active:
                break
            time.sleep(.02)
        state=self.pilot.status('test')['auto']
        self.assertFalse(state['batch']['running'])
        self.assertNotIn('error',state['batch'])
        return state

    def test_first_repeat_archive_and_held_review(self):
        auto.save(self.q,self.url,[str(self.archive)])
        auto.save(self.q,self.profile,[])
        self.assertFalse(auto.status(self.pilot.directory('other')))
        calls=[]
        def listing(install,url):
            for n,ext in enumerate(('jpg','jpg','jpg','mp4'),1):
                yield feeds.x_row(f'WB|Test_User|123456|0|{n}|2026-01-01|{ext}|https://pbs.twimg.com/a','test_user')
        def transfer(row,folder):
            calls.append(row['key'])
            path=folder/'a.jpg'
            path.write_bytes(b'same photo')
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
        self.assertFalse(catalog)
        r=auto.review(self.q,{})['rows'][0]
        digest=r['id']
        with closing(self.q.connect()) as db:
            self.assertEqual(auto.preview_path(self.q.directory,db,digest).read_bytes(),b'same photo')
        auto.review(self.q,dict(ids=[digest],decision='skipped'))
        self.assertFalse(auto.review(self.q,{})['rows'])
        auto.review(self.q,dict(ids=[digest],decision='pending',tab='skipped'))
        auto.review(self.q,dict(ids=[digest],decision='accepted'))
        attach(catalog,self.q.database,{})
        self.assertEqual(list(catalog),[digest])
        self.assertIn('twitter:123456',catalog[digest]['sources'])
        self.assertEqual(len(catalog[digest]['origins']),3)
        auto.save(self.q,self.url,[],True)
        self.assertEqual(self.q.stored('twitter123456_0_2'),'complete')

    def test_one_bad_source_does_not_stop_another(self):
        auto.save(self.q,self.url,[str(self.archive)])
        auto.save(self.q,self.profile,[])
        self.archive.rename(self.archive.with_suffix('.old'))
        def listing(install,user,feed,cursor,limited):
            yield ig.row_from('WB|example|abcdef|11111|1|2026-01-01|jpg|',user,feed)
        def transfer(install,path,rows):
            (path/'11111_1.jpg').write_bytes(b'new')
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
                (path/f"{r['media']}_{r['num']}.jpg").write_bytes(r['media'].encode())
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
