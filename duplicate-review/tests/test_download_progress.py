"""Check real batch state through pause/restart, without external network access."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import threading
import sys, tempfile, time, unittest
from unittest.mock import patch
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import auto_download as auto
import auto_progress as progress
import auto_sources as feeds
import download_instagram as ig
from download_pilot import DownloadPilot
from download_queue import DownloadQueue, WorkerBusy, download_session, single_worker
from download_thread import ThreadIndex,page_posts,thread_status


class ProgressTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root=root.name
        self.pilot=DownloadPilot(self.root)
        self.q=DownloadQueue(self.pilot.directory('test'))
        self.x='https://x.com/test_user'
        self.ig='https://www.instagram.com/example/'

    def run_sync(self,**body):
        auto.start(self.pilot,{'source_catalog':{}},'test',body)
        for i in range(600):
            if not self.pilot.active:
                break
            time.sleep(.02)
        result=self.pilot.status('test')['auto']['batch']
        self.assertFalse(result['running'])
        self.assertNotIn('error',result)
        return result

    def wait_for_stop(self):
        for _ in range(500):
            if not self.pilot.active:
                return
            time.sleep(.02)
        self.fail("Download did not release the collection.")

    def test_second_window_tracks_and_pauses_live_auto_without_resetting_progress(self):
        auto.save(self.q,self.ig,[])
        entered,release=threading.Event(),threading.Event()
        def sync(queue,install,src,archives,mode,update,paused,token):
            src.update(phase='Checking',checked=23,saved=21)
            update()
            with closing(queue.connect()) as db,db:
                db.execute('INSERT INTO auto_positions VALUES(?,?,?)',(token,self.ig,'{}'))
            entered.set()
            release.wait(30)
        other=DownloadPilot(self.root)
        with patch.object(auto,'sync',sync):
            try:
                auto.start(self.pilot,{},'test',dict(url='all',mode='both'))
                self.assertTrue(entered.wait(10))
                state=other.status('test')
                batch=state['auto']['batch']
                self.assertTrue(state['running'] and state['can_pause'] and batch['running'])
                self.assertFalse(state['threads'])
                self.assertEqual(batch['rows'][0]['checked'],23)
                self.assertNotIn('error',batch)
                # Verify the OS lock and readable owner across real processes too.
                code=("import json,sys;from download_pilot import DownloadPilot;"
                      "s=DownloadPilot(sys.argv[1]).status('test');"
                      "print(json.dumps([s['running'],s['can_pause'],s['auto']['batch']['running']]))")
                result=subprocess.check_output([sys.executable,'-B','-c',code,self.root],
                                               cwd=Path(auto.__file__).parent,timeout=15)
                self.assertEqual(json.loads(result),[True,True,True])
                paused=other.pause('test')
                self.assertTrue(paused['auto']['batch']['pausing'])
                for body in (dict(url='all',mode='photos'),dict(resume=batch['token'])):
                    with self.assertRaisesRegex(ValueError,'already running'):
                        auto.start(other,{},'test',body)
                with self.assertRaisesRegex(ValueError,'already running'):
                    auto.save(self.q,self.ig,[],remove=True)
                self.assertTrue((self.q.directory/('pause-'+batch['token'])).exists())
                self.assertEqual(auto.status(self.q.directory)['batch'],batch | {'pausing':False}
                                 if False else {k:v for k,v in batch.items() if k!='pausing'})
                with closing(self.q.connect()) as db:
                    self.assertEqual(db.execute('SELECT token FROM auto_positions').fetchall(),[(batch['token'],)])
            finally:
                release.set()
                self.wait_for_stop()
        self.assertTrue(other.status('test')['auto']['batch']['paused'])
        self.assertFalse(other.status('test')['running'])

    def test_between_extractors_screening_and_final_persist_still_own_the_run(self):
        import auto_duplicates
        other=DownloadPilot(self.root)
        checks=[]
        def check(stage):
            observed=other.status('test')
            checks.append((stage,observed['running'],observed['auto']['batch']['running']))
        def forum(queue,install,src,*args):
            check('between')
            src['phase']='Finished'
        def screen(*args):
            check('screen')
        persist=auto.persist
        def update(queue,batch):
            if not batch['running']:
                check('finish')
            persist(queue,batch)
        auto.save(self.q,'https://forums.socialmediagirls.com/threads/example.123/',[])
        with patch.object(auto,'forum',forum),patch.object(auto_duplicates,'scan',screen),patch.object(auto,'persist',update):
            self.run_sync(url='all',mode='photos')
        self.assertEqual(checks,[(stage,True,True) for stage in ('between','screen','finish')])
        self.assertFalse(other.status('test')['running'])

    def test_orphaned_session_stale_token_and_legacy_worker(self):
        auto.save(self.q,self.ig,[])
        token='a'*32
        auto.persist(self.q,dict(running=True,mode='both',token=token,rows=[]))
        with download_session(self.q.directory,'b'*32):
            state=self.pilot.pause('test')
            self.assertTrue(state['running'])
            self.assertFalse(state['can_pause'])
            self.assertFalse(list(self.q.directory.glob('pause-*')))
        with single_worker(self.q.directory):
            self.assertTrue(self.pilot.status('test')['auto']['batch']['running'])
            with self.assertRaisesRegex(ValueError,'already running'):
                auto.start(self.pilot,{},'test',dict(resume=token))
        stale=self.pilot.status('test')
        self.assertFalse(stale['running'])
        self.assertTrue(stale['auto']['batch']['paused'])
        self.assertIn('Interrupted',stale['auto']['batch']['error'])
        self.assertFalse(self.run_sync(resume=token)['paused'])

    def test_interrupted_position_survives_stale_checks_and_worker_contention(self):
        auto.save(self.q,self.ig,[])
        token='c'*32
        auto.persist(self.q,dict(running=True,mode='both',token=token,rows=[]))
        with closing(self.q.connect()) as db,db:
            db.execute('INSERT INTO auto_positions VALUES(?,?,?)',(token,self.ig,'{}'))
        for body in (dict(check_only=True),dict(url='all'),dict(url='all',replace='a'*32)):
            with self.assertRaisesRegex(ValueError,'saved download'):
                auto.start(self.pilot,{},'test',dict(mode='photos',**body))
        with patch.object(auto,'single_worker',side_effect=WorkerBusy()):
            auto.start(self.pilot,{},'test',dict(resume=token))
            self.wait_for_stop()
        state=self.pilot.status('test')['auto']['batch']
        self.assertTrue(state['paused'])
        self.assertIn('Resume',state['error'])
        self.assertEqual(state['token'],token)
        with closing(self.q.connect()) as db:
            self.assertEqual(db.execute('SELECT token FROM auto_positions').fetchall(),[(token,)])
        with patch.object(auto,'sync'):
            fresh=self.run_sync(url='all',mode='photos',replace=token)
        self.assertNotEqual(fresh['token'],token)
        with closing(self.q.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM auto_positions').fetchone(),(0,))

    def test_worker_start_failure_releases_both_locks(self):
        with patch.object(threading.Thread,'start',side_effect=RuntimeError('thread unavailable')):
            with self.assertRaisesRegex(RuntimeError,'thread unavailable'):
                auto.start(self.pilot,{},'test',dict(mode='photos',check_only=True))
        self.assertFalse(self.pilot.active)
        state=self.pilot.status('test')
        self.assertFalse(state['running'])
        self.run_sync(resume=state['auto']['batch']['token'])

    def test_instagram_resume_after_reopen_and_no_replay_of_finished_source(self):
        auto.save(self.q,self.x,[])
        auto.save(self.q,self.ig,[])
        calls=[]
        def x(*args):
            calls.append('X')
            yield feeds.x_row('WB|test_user|12345|0|1|2026-01-01|mp4|private|None|82','test_user')
        def listing(install,user,feed,cursor,limited):
            calls.append(cursor)
            for i in range(2 if cursor else 0,6):
                for j in (1,2):
                    page='privateCursor' if i>=2 else 'None'
                    yield ig.row_from(f'WB|example|post_{i}|{10000+10*i+j}|{j}|2026-01-01|mp4|{page}|0|35',user,feed)
                if i==3 and not cursor:
                    self.pilot.pause('test')
                    return
        with patch.object(feeds,'x_feed',x),patch.object(ig,'discover',listing):
            result=self.run_sync(mode='photos',url='all')
            self.assertTrue(result['paused'])
            self.assertNotIn('privateCursor',json.dumps(result))
            first,second=result['rows']
            self.assertEqual(first['estimate'],82)
            self.assertEqual(second['estimate'],35)
            self.assertEqual(second['phase'],'Paused')
            self.pilot=DownloadPilot(self.root)
            state=self.run_sync(resume=result['token'])
        self.assertEqual(calls,['X',None,'privateCursor'])
        self.assertEqual([r['phase'] for r in state['rows']],['Finished','Finished'],state)
        self.assertEqual((state['rows'][1]['posts'],state['rows'][1]['checked']),(6,12))
        self.assertEqual(state['mode'],'photos')
        with self.assertRaises(ValueError):
            self.run_sync(resume=result['token'])

    def test_pause_in_carousel_reuses_completed_download_and_keeps_post_order(self):
        auto.save(self.q,self.ig,[])
        visits=[]
        transfers=[]
        def source(install,user,feed,cursor,limited):
            visits.append(cursor)
            for i in range(4):
                name='first' if not i else 'second'
                yield ig.row_from(f'WB|example|{name}|{12345+i}|{i or 1}|2026-01-01|jpg||2',user,feed)
                if i==1 and len(visits)==1:
                    self.pilot.pause('test')
                    return
        def download(install,path,rows):
            for row in rows:
                transfers.append(row['media'])
                Image.new('RGB',(180,240),'red').save(path/f"{row['media']}_{row['num']}.jpg")
            return True
        with patch.object(ig,'discover',source),patch.object(ig,'transfer_post',download),patch.object(ig,'validate_media',lambda p:'.jpg'):
            paused=self.run_sync(mode='photos',url='all',full_scan=True)
            self.assertTrue(paused['paused'])
            self.assertEqual(transfers,['12345'])
            self.pilot=DownloadPilot(self.root)
            result=self.run_sync(resume=paused['token'])
        self.assertEqual(transfers,['12345','12346','12347','12348'])
        row=result['rows'][0]
        self.assertEqual((row['phase'],row['checked'],row['posts'],row['photos']),('Finished',4,2,4))
        with closing(self.q.connect()) as db:
            self.assertEqual(db.execute('SELECT post_id,link_position FROM occurrences ORDER BY post_id,link_position').fetchall(),
                             [('first',1),('second',1),('second',2),('second',3)])
            self.assertEqual(db.execute('SELECT count(*) FROM auto_positions').fetchone()[0],0)
            self.assertEqual(len(auto.previous_scan(db,self.ig,'photos',False)['posts']['second']),3)

    def test_board_restart_overlaps_one_page_and_counts_distinct_files(self):
        url='https://www.famousboard.com/threads/123-Example'
        auto.save(self.q,url,[])
        requests=[]
        def board(root,page):
            requests.append(page)
            parsed=feeds.Board(root)
            parsed.total_pages=5
            parsed.unsupported=1
            parsed.next=page<5
            parsed.posts=[str(page)]
            parsed.rows=[dict(post=str(page),key=str(page),ext='mp4')]
            if requests==[1,2,3,4]:
                self.pilot.pause('test')
            return parsed
        with patch.object(feeds,'board_page',board):
            result=self.run_sync(mode='photos',url='all')
            self.assertTrue(result['paused'])
            self.pilot=DownloadPilot(self.root)
            row=self.run_sync(resume=result['token'])['rows'][0]
        self.assertEqual(requests,[1,2,3,4,2,3,4,5])
        self.assertEqual(row['other_links'],5)
        self.assertEqual((row['phase'],row['checked'],row['page_total'],row['filtered']),('Finished',5,5,5))

    def test_expired_cursor_replays_safely(self):
        calls=[]
        def source(cursor):
            calls.append(cursor)
            if cursor:return
            yield {'post':'new'}
        src={}
        rows=list(progress.social_rows(source,'media',dict(feed='media',cursor='expired',anchor='old'),src,lambda:None))
        self.assertEqual(rows,[{'post':'new'}])
        self.assertEqual(calls,['expired',None])
        self.assertIn('restart_note',src)

    def test_page_counts(self):
        board=feeds.Board('https://www.famousboard.com/threads/123-Example')
        board.feed('<span>Page 1 of 23</span>')
        self.assertEqual(board.total_pages,23)
        url='https://forums.socialmediagirls.com/threads/example.123/'
        html=f'<article data-content="post-11"></article><a class="pageNav-jump--next" href="{url}page-2"></a><a href="{url}page-89">89</a><a href="/threads/other.999/page-200"></a>'
        index=ThreadIndex(self.q,url)
        self.assertTrue(index.advance(lambda root,n:page_posts(root,n,root,html,True)))
        with closing(self.q.connect()) as db,db:
            db.execute("insert into thread_runs values(?,?,'running')",(url,'fixture'))
            self.assertEqual(thread_status(db)[0]['page_total'],89)

    def test_quick_scope_and_eta(self):
        src=dict(kind='Instagram',phase='Checking',since=200,posts=6)
        progress.observe(src,dict(post='abcde',feed='posts',profile_total=1003),{'profile_total':1000},{},{})
        self.assertEqual(src['estimate'],15)
        progress.timing(src,now=205)
        self.assertNotIn('eta',src)
        progress.timing(src,now=220)
        self.assertEqual(src['eta'],30)
        src['posts']=16
        progress.timing(src,now=222)
        self.assertNotIn('eta',src)
        progress.observe(src,dict(post='other',feed='reels'),{},{},{})
        self.assertNotIn('estimate',src)
