import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bulk.sources import original_sequence
from download_posts import compare_downloads, database
from download_queue import DownloadQueue
from engine import sha256
from organizer import Organizer
from test_engine import artwork
from test_organizer import fixture


def receive(queue,key,post,pos,name,data):
    url = f'https://forums.socialmediagirls.com/posts/{post}/'
    queue.observe(key,post_url=url,post_id=str(post),post_date='2026-12-01',position=pos,
                  child='[2]',source_url=url,original_name=name)
    def transfer(scratch):
        path = scratch / name
        path.write_bytes(data)
        return path
    queue.receive(key,transfer,lambda path:path.suffix)


class DownloadPostsTests(unittest.TestCase):
    def test_saved_set_reference_and_cropped_download_across_batches(self):
        import auto_download,auto_duplicates,hashlib
        from contextlib import closing
        from PIL import ImageDraw
        with tempfile.TemporaryDirectory() as root:
            engine,bulk,org,ids=fixture(root)
            queue=DownloadQueue(database(engine.state_dir,bulk.current).parent)
            auto_download.setup(queue)
            queue.auto_source='https://forums.socialmediagirls.com/threads/fixture.123/'
            original=artwork(51)
            crop=original.crop((84,0,556,840))
            ImageDraw.Draw(crop).rounded_rectangle((12,88,170,135),radius=10,fill='white')
            def add(photo,num):
                data=io.BytesIO()
                photo.save(data,'JPEG',quality=92)
                queue.auto_token=str(num)
                receive(queue,str(num),num,1,str(num)+'.jpg',data.getvalue())
                return hashlib.sha256(data.getvalue()).hexdigest()
            full=add(original,701)
            auto_duplicates.scan(queue,bulk.current,engine,lambda _:None,lambda:False)
            state=org.summary()
            org.mutate('save',dict(job=state['job'],revision=state['state']['revision'],
                                   name='Blue Bikini',ids=[full,ids[6]]))
            incoming=add(crop,702)
            auto_duplicates.scan(queue,bulk.current,engine,lambda _:None,lambda:False)
            def check_pair():
                result=auto_duplicates.review(queue,bulk.current,engine,{'view':'groups'})
                self.assertEqual(result['count'],1)
                group=result['groups'][0]
                self.assertEqual({f['sha']:f['protected'] for f in group['files']},{full:True,incoming:False})
                org.summary()
                self.assertNotIn(incoming,org.catalog)
                self.assertIn(full,next(g for g in org.sets().values() if g['name']=='Blue Bikini')['members'])
                return group['id']
            key=check_pair()
            # Simulate a pre-upgrade miss with both batches already in Groups.
            with closing(queue.connect()) as db,db:
                db.execute('DELETE FROM auto_pairs')
                db.execute("UPDATE auto_review SET decision='pending'")
                db.execute("DELETE FROM auto_screen_cache")
            def recheck(force=False,paused=False):
                messages=[]
                auto_duplicates.recheck_saved(queue,bulk.current,org,messages.append,lambda:paused,force=force)
                return messages
            self.assertFalse(recheck(paused=True))
            self.assertTrue(recheck())
            self.assertEqual(check_pair(),key)
            self.assertFalse(recheck())
            self.assertEqual(auto_duplicates.review(queue,bulk.current,engine,{'plan':'visual'})['moves'],[])
            auto_duplicates.review(queue,bulk.current,engine,dict(pair=key,choice='different'))
            self.assertTrue(recheck(force=True))
            self.assertEqual(auto_duplicates.review(queue,bulk.current,engine,{'view':'groups'})['count'],0)
            org.summary()
            for digest in (full,incoming):
                self.assertEqual(sha256(org.original_path(digest)),digest)

    def test_auto_batches_use_normal_post_order_matching_and_saved_sets(self):
        import auto_download,auto_duplicates,organizer_auto_sets
        with tempfile.TemporaryDirectory() as root:
            engine,bulk,org,ids=fixture(root)
            queue=DownloadQueue(database(engine.state_dir,bulk.current).parent)
            auto_download.setup(queue)
            queue.auto_source='https://forums.socialmediagirls.com/threads/fixture.123/'
            sid='forum:smg:808'
            before=org.summary()
            for token,pos in [('first',8),('second',2)]:
                queue.auto_token=token
                data=io.BytesIO()
                artwork(50+pos).save(data,'PNG')
                receive(queue,token,808,pos,token+'.png',data.getvalue())
                auto_duplicates.scan(queue,bulk.current,engine,lambda _:None,lambda:False)
            # Repost of the first photo in a smaller post. It retains a source
            # page even when the batch lists its photo only under the fuller post.
            queue.observe('first',post_id='809',post_url='https://forums.socialmediagirls.com/posts/809/',
                          position=1,post_date='2026-12-02',child='[]',source_url='https://example.com/first')
            state=org.summary()
            post,=[p for p in state['posts'] if p['id']==sid]
            self.assertEqual(post['batches'],[1,2])
            self.assertEqual(post['count'],2)
            self.assertEqual(post['mixed_batch_counts'][2]['count'],2)
            combined=org.page('post',sid,order='original',batch=2,include_existing=True,remember=False)
            self.assertEqual([org.original_name(i,sid) for i in combined['ids']],['second.png','first.png'])
            self.assertEqual(post['batch_counts'][1]['count'],1)
            self.assertNotIn('batches',next(p for p in state['posts'] if p['id']=='forum:smg:809'))
            for number,name in ((1,'first.png'),(2,'second.png')):
                narrowed=org.page('post',sid,batch=number,remember=False)
                self.assertEqual([org.original_name(i,sid) for i in narrowed['ids']],[name])
            self.assertEqual(org.page('post','forum:smg:809',remember=False)['total'],1)
            self.assertEqual(org.page('post','forum:smg:809',batch=1,remember=False)['total'],0)
            self.assertEqual(state['match_stills'],before['match_stills']+2)
            page=org.page('post',sid,order='original',remember=False)
            photos=[p['id'] for p in page['images']]
            self.assertEqual([org.original_name(i,sid) for i in photos],['second.png','first.png'])
            self.assertTrue(set(photos)<=set(organizer_auto_sets.remaining(org)))
            org.mutate('save',dict(job=state['job'],revision=state['state']['revision'],name='Batch Set',ids=photos))
            restored=Organizer(engine,bulk)
            result=restored.summary()
            self.assertEqual(next(p['remaining'] for p in result['posts'] if p['id']==sid),0)
            self.assertEqual(set(next(g['members'] for g in restored.sets().values() if g['name']=='Batch Set')),set(photos))

    def test_gallery_pages_across_batches_keep_receipt_order_and_post_links(self):
        import auto_download, auto_duplicates
        profile='https://www.twpornstars.com/test'
        with tempfile.TemporaryDirectory() as root:
            engine,bulk,org,_=fixture(root)
            queue=DownloadQueue(database(engine.state_dir,bulk.current).parent)
            auto_download.setup(queue)
            queue.auto_source=profile
            digests=[]
            for number,post in enumerate(('97','20','81')):
                queue.auto_token='batch'+str(number)
                url='https://www.twpornstars.com/p/'+post
                queue.observe(post,post_url=url,post_id=post,post_date=None,position=1,
                              child='[]',source_url=url,original_name=post+'.png',entry_url=profile)
                def transfer(scratch):
                    p=scratch/(post+'.png')
                    artwork(100+number).save(p,'PNG')
                    digests.append(sha256(p))
                    return p
                queue.receive(post,transfer,lambda p:p.suffix)
                auto_duplicates.scan(queue,bulk.current,engine,lambda _:None,lambda:False)
            summary=org.summary()
            gallery,=[g for g in summary['source_galleries'] if g['id']==profile]
            self.assertEqual((gallery['count'],gallery['auto_count']),(3,3))
            self.assertEqual(gallery['batch_counts'][2]['count'],1)
            self.assertEqual(org.page('source_gallery',profile,batch=2,order='original',remember=False)['ids'],[digests[1]])
            for batch in (0,-1):
                page=org.page('source_gallery',profile,order='original',batch=batch,remember=False)
                self.assertEqual(page['ids'],digests)
            self.assertEqual(org.page('post','twpornstars:20',remember=False)['ids'],[digests[1]])
            self.assertEqual(gallery['post_ids'],['twpornstars:97','twpornstars:20','twpornstars:81'])

    def test_collection_posts_exact_reuse_and_review_batch(self):
        with tempfile.TemporaryDirectory() as root:
            engine,bulk,org,ids = fixture(root)
            db = database(engine.state_dir,bulk.current)
            queue = DownloadQueue(db.parent)
            original = Path(org.catalog[ids[3]]['path'])
            queue.index_keepers([(ids[3],str(original))])
            receive(queue,'shared',101,6,'shared.jpg',original.read_bytes())
            receive(queue,'shared',202,2,'another.jpg',original.read_bytes())
            self.assertFalse((db.parent/'files').exists())
            self.assertEqual(queue.stored('shared'),'complete')
            incoming = io.BytesIO()
            artwork().save(incoming,'JPEG',quality=90)
            receive(queue,'full',101,4,'z.jpg',incoming.getvalue())
            incoming = io.BytesIO()
            artwork().resize((320,420)).save(incoming,'JPEG',quality=88)
            receive(queue,'resize',202,9,'a.jpg',incoming.getvalue())
            incoming = io.BytesIO()
            artwork(91).save(incoming,'PNG')
            receive(queue,'different',101,3,'unique.png',incoming.getvalue())
            self.assertEqual(len(list((db.parent/'files').iterdir())),3)
            org = Organizer(engine,bulk)
            org.bind()
            sid = 'forum:smg:101'
            ordered = original_sequence(org.catalog,sid,org.post_ids(sid))
            self.assertEqual([org.original_name(i,sid) for i in ordered],['unique.png','z.jpg','shared.jpg'])
            self.assertEqual(org.original_path(ids[3]),original)
            self.assertIn(ids[3],org.posts['forum:smg:202']['ids'])
            self.assertFalse(any(o.get('media_key') for o in bulk.current['source_catalog'][ids[3]]['origins']))
            body = {'job':bulk.current['id'],'scope':org.scope}
            self.assertEqual(compare_downloads(org,body)['photos'],3)
            engine.thread.join(60)
            self.assertEqual(engine.status['phase'],'Scan complete')
            pairs = engine.view()['pairs']
            names = {org.catalog[i].get('download_name'):i for i in org.catalog}
            paired = [{p['left']['sha'],p['right']['sha']} for p in pairs]
            self.assertIn({names['z.jpg'],names['a.jpg']},paired)
            self.assertTrue(all(names['unique.png'] not in pair for pair in paired))
            self.assertTrue(all(not (p['left']['reference'] and p['right']['reference']) for p in pairs))
            self.assertEqual(sha256(original),ids[3])

            # Confirm only the two shown versions; the choice survives a restart
            # with the original occurrences and both underlying files intact.
            from download_posts import confirm_version
            bulk.current['config']['character_id'] = 'owner'
            group = next(g for g in engine.groups()['groups'] if
                         any(r['sha']==names['z.jpg'] for r in engine.groups(g['id'])['files']))
            files = {r['sha']:r for r in engine.groups(group['id'])['files']}
            chosen, other = files[names['a.jpg']], files[names['z.jpg']]
            choice = dict(group=group['id'],revision=engine.revision,preferred=chosen['id'],other=other['id'])
            self.assertTrue(engine.view()['download_review'])
            self.assertIn('import queue',confirm_version(org,choice)['message'])
            with self.assertRaises(ValueError):
                confirm_version(org,choice)
            reopened = Organizer(engine,bulk)
            reopened.bind()
            self.assertEqual([r['key'] for r in reopened.individual_imports()],[chosen['sha']])
            origins = reopened.catalog[chosen['sha']]['origins']
            self.assertTrue(any(o.get('matched_version_sha')==other['sha'] and o['post_id']=='101' and o['position']==[4,2] for o in origins))
            self.assertTrue(any(o.get('post_id')=='202' and o['position']==[9,2] for o in origins))
            for record in (chosen,other):
                self.assertEqual(sha256(Path(record['path'])),record['sha'])
            with engine.db() as saved:
                self.assertEqual(saved.execute('SELECT COUNT(*) FROM download_version_choices').fetchone()[0],1)
                self.assertEqual(saved.execute('SELECT COUNT(*) FROM moves').fetchone()[0],0)

    def test_consecutive_choices_reuse_inventory_until_receipts_or_files_change(self):
        from unittest.mock import patch
        from download_posts import confirm_version
        with tempfile.TemporaryDirectory() as root:
            engine, bulk, org, _ = fixture(root)
            queue = DownloadQueue(database(engine.state_dir,bulk.current).parent)
            for seed in range(4):
                for quality in (76,94):
                    data = io.BytesIO()
                    artwork(250+seed).save(data,'JPEG',quality=quality)
                    receive(queue,f'{seed}-{quality}',100+seed,quality,'version.jpg',data.getvalue())
            compare_downloads(org,{'job':bulk.current['id']})
            engine.thread.join(30)
            bulk.current['config']['character_id'] = 'owner'

            def next_pair():
                group = engine.groups()['groups'][0]
                a,b = engine.group_members(group['id'])['files']
                return dict(group=group['id'], revision=engine.revision, preferred=a['id'], other=b['id'])

            with patch.object(org,'bind',wraps=org.bind) as bind:
                first = next_pair()
                cached = engine.groups_cache
                self.assertEqual(confirm_version(org,first)['removed_group'],first['group'])
                self.assertIs(cached,engine.groups_cache)
                second = next_pair()
                confirm_version(org, second)
                self.assertEqual(bind.call_count,1)
                self.assertEqual(len(engine.groups()['groups']),2)
                # A new occurrence for an existing download invalidates the original evidence.
                queue.observe('2-76',post_url='https://forums.socialmediagirls.com/posts/999/',
                              post_id='999',post_date='2026-12-03',position=1,child='[]',
                              source_url='https://forums.socialmediagirls.com/posts/999/',original_name='extra.jpg')
                third = next_pair()
                confirm_version(org, third)
                self.assertEqual(bind.call_count,2)
                fourth = next_pair()
                changed = Path(engine.record(fourth['preferred'])['path'])
                changed.write_bytes(changed.read_bytes()+b'changed')
                with self.assertRaisesRegex(ValueError,'changed'):
                    confirm_version(org,fourth)
                self.assertEqual(len(engine.groups()['groups']),1)
                self.assertEqual(len(org.individual_imports()),3)
