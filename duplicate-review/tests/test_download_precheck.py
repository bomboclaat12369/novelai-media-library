import hashlib
import io
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import auto_download as auto
import auto_duplicates as dup
from download_posts import attach,attach_versions
from download_queue import DownloadQueue
from engine import Engine
from test_download_posts import receive
from test_engine import artwork


class AutoScreen(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root=Path(root.name)
        self.main=Engine(self.root/'main')
        self.q=DownloadQueue(self.root/'intake')
        self.q.auto_source='https://forums.socialmediagirls.com/threads/fixture.123/'
        auto.setup(self.q)
        self.current=dict(source_catalog={})

    def photo(self,post,quality=95,size=None,seed=42):
        data=io.BytesIO()
        img=artwork(seed)
        if size:
            img=img.resize(size)
        img.save(data,'JPEG',quality=quality)
        receive(self.q,'photo'+str(post),post,4,'photo.jpg',data.getvalue())
        return hashlib.sha256(data.getvalue()).hexdigest()

    def scan(self):
        dup.scan(self.q,self.current,self.main,lambda s:None,lambda:False)

    def pair(self,**body):
        return dup.review(self.q,self.current,self.main,body)

    def discard(self,sha):
        import sqlite3
        with closing(sqlite3.connect(self.main.state_dir/'organizer.sqlite3')) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS discarded(hash TEXT PRIMARY KEY,batch TEXT,data TEXT)")
            db.execute("INSERT INTO discarded VALUES(?,'batch','{}')",(sha,))

    def png(self,post,small=False):
        data=io.BytesIO()
        img=artwork()
        if small:
            img=img.resize((320,420))
        img.save(data,'PNG')
        receive(self.q,'photo'+str(post),post,4,'photo.png',data.getvalue())
        return hashlib.sha256(data.getvalue()).hexdigest()

    def saved_discard(self,small=False):
        h=self.png(1001,small)
        self.scan()
        auto.review(self.q,dict(decision='accepted',ids=[h]))
        self.discard(h)
        return h

    def test_discard_keeps_original_on_tie_or_lower_and_undo(self):
        h=self.saved_discard()
        self.assertEqual(self.png(1002),h)
        data=io.BytesIO()
        artwork().save(data,'JPEG',quality=100,subsampling=0)
        receive(self.q,'photo1003',1003,4,'photo.jpg',data.getvalue())
        tie=hashlib.sha256(data.getvalue()).hexdigest()
        smaller=self.photo(1004,98,(320,420),1)
        self.scan()
        self.assertEqual(self.pair()['count'],0)
        self.assertEqual(auto.review(self.q,{})['rows'],[])
        self.assertTrue((self.q.directory/'files'/(h+'.png')).is_file())
        for post in (1003,1004):
            self.assertEqual(self.q.stored('photo'+str(post)),'quarantined')
        catalog={}
        attach(catalog,self.q.database,{})
        attach_versions(catalog,self.main,self.q.directory)
        self.assertEqual({o['post_id'] for o in catalog[h]['origins']},{'1001','1002','1003','1004'})
        result=self.pair(view='groups')
        self.pair(choice='undo',expected=result['undo'])
        for d in (tie,smaller):
            self.assertTrue((self.q.directory/'files'/(d+'.jpg')).exists())

    def test_discard_upgrade_survives_rescan_and_old_post_check(self):
        from source_navigation import photo_hashes
        old=self.saved_discard(True)
        new=self.png(1002)
        self.scan()
        self.assertFalse((self.q.directory/'files'/(old+'.png')).exists())
        self.assertEqual(self.q.stored('photo1001'),'quarantined')
        self.assertEqual(self.pair()['count'],0)
        self.assertFalse(auto.review(self.q,{})['rows'])
        catalog={}
        attach(catalog,self.q.database,{})
        self.assertEqual(set(catalog),{old})
        self.assertEqual(photo_hashes(catalog[old]),{old,new})
        self.assertEqual(catalog[old]['sha'],new)
        self.assertEqual({o['post_id'] for o in catalog[old]['origins']},{'1001','1002'})
        self.assertEqual(self.png(1003,True),old)
        self.scan()
        self.assertEqual(self.q.stored('photo1003'),'quarantined')
        self.assertEqual(self.pair()['count'],0)

    def test_discard_folder_upgrade_retains_original_location(self):
        folder=self.root/'source'
        folder.mkdir()
        p=folder/'old.jpg'
        artwork().resize((320,420)).save(p,quality=98)
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        self.discard(h)
        source=dict(key='forum:smg:777',kind='forum',path=str(p),post_id='777')
        self.current=dict(config=dict(roots=[str(folder)]),source_catalog={
            h:dict(id=h,path=str(p),sha=h,copies=[],sources={source['key']:source},origins=[source])})
        new=self.png(1002)
        self.scan()
        self.assertFalse(p.exists())
        catalog={}
        attach(catalog,self.q.database,{})
        self.assertEqual(catalog[h]['sha'],new)
        self.assertIn(source,catalog[h]['origins'])
        self.assertTrue(Path(catalog[h]['path']).is_file())

    def test_real_discard_is_restorable_from_new_inventory(self):
        from test_organizer import fixture
        from download_posts import database
        from organizer import Organizer
        self.main,bulk,org,ids=fixture(self.root/'org')
        self.current=bulk.current
        self.q=DownloadQueue(database(self.main.state_dir,self.current).parent)
        self.q.auto_source='https://forums.socialmediagirls.com/threads/fixture.123/'
        auto.setup(self.q)
        old=self.png(1001,True)
        self.scan()
        auto.review(self.q,dict(decision='accepted',ids=[old]))
        org.bind(check_downloads=True)
        org.mutate('discard',dict(job='fixture-job',revision=org.revision,ids=[old]))
        new=self.png(1002)
        self.scan()
        reopened=Organizer(self.main,bulk)
        reopened.bind()
        self.assertIn(old,reopened.discarded)
        self.assertEqual(reopened.catalog[old]['sha'],new)
        self.assertEqual(reopened.original_path(old).stem,new)
        self.assertEqual({o['post_id'] for o in reopened.catalog[old]['origins']},{'1001','1002'})
        reopened.mutate('restore_discard',dict(job='fixture-job',revision=reopened.state()['revision'],ids=[old]))
        self.assertNotIn(old,reopened.discarded)
        self.assertEqual(reopened.original_path(old).stem,new)

    def test_multiple_upgrades_only_remove_directly_verified_copies(self):
        old=self.saved_discard(True)
        from PIL import PngImagePlugin
        winner=self.png(1002)
        data=io.BytesIO()
        metadata=PngImagePlugin.PngInfo()
        metadata.add_text('comment','another copy')
        artwork().save(data,'PNG',pnginfo=metadata)
        receive(self.q,'photo1003',1003,4,'photo.png',data.getvalue())
        self.scan()
        with closing(self.q.connect()) as db:
            new,=db.execute('SELECT preferred FROM discard_upgrades WHERE original=?',(old,)).fetchone()
            self.assertEqual(db.execute('SELECT count(*) FROM auto_quarantine').fetchone()[0],1)
        self.assertIn(new,{winner,hashlib.sha256(data.getvalue()).hexdigest()})
        self.assertEqual(self.pair()['count'],0)
        self.assertFalse((self.q.directory/'files'/(old+'.png')).exists())

        summary=self.pair(view='groups')
        undone=self.pair(choice='undo',expected=summary['undo'],view='groups')
        self.assertEqual(len(undone['groups']),1)
        self.assertEqual(len(undone['groups'][0]['files']),2)
        self.assertNotIn(old,{f['sha'] for f in undone['groups'][0]['files']})

    def test_discard_protected_source_is_never_deleted(self):
        p=self.root/'protected.png'
        artwork().resize((320,420)).save(p)
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        self.discard(h)
        self.current=dict(config=dict(roots=[str(self.root)]),source_catalog={
            h:dict(id=h,path=str(p),sha=h,copies=[],sources={},origins=[],reference=True)})
        self.png(1002)
        self.scan()
        self.assertTrue(p.exists())
        self.assertEqual(self.pair()['count'],1)

    def test_discard_never_auto_resolves_loose_match(self):
        h=self.saved_discard()
        self.photo(1002,65,(320,420),1)
        self.scan()
        self.assertEqual(self.pair()['count'],1)
        self.assertTrue((self.q.directory/'files'/(h+'.png')).exists())

    @unittest.skipUnless(sys.platform=='win32','Windows path casing')
    def test_download_directory_case_matches_verifier(self):
        root=self.q.directory
        other=root.with_name(root.name.swapcase())
        if not other.is_dir() or not other.samefile(root):
            self.skipTest('Case-sensitive folder')
        self.photo(101)
        self.photo(102,86,(320,420))
        self.q.directory=other
        files,_=dup.inputs(self.q,self.current)
        self.assertEqual(len(files),2)
        self.assertTrue(all(str(p)==str(p.resolve()) for p,_,_ in files))
        self.scan()
        self.assertEqual(len(self.pair(plan='visual')['moves']),1)

    def test_review_only_never_enters_visual_batch(self):
        import json
        self.photo(101)
        self.photo(102,86,(320,420))
        self.scan()
        self.assertEqual(len(self.pair(plan='visual')['moves']),1)
        with closing(self.q.connect()) as db,db:
            key,raw=db.execute('SELECT id,evidence FROM auto_pairs').fetchone()
            evidence=dict(json.loads(raw),kind='Review only · matching image under corner overlays')
            db.execute('UPDATE auto_pairs SET evidence=? WHERE id=?',(json.dumps(evidence),key))
        self.assertEqual(self.pair()['count'],1)
        self.assertEqual(self.pair(plan='visual')['moves'],[])

    def test_exact_and_visual_gate_preserves_reposts(self):
        first=self.photo(101)
        self.assertEqual(first,self.photo(102))
        small=self.photo(103,86,(320,420))
        self.assertFalse(auto.review(self.q,{})['rows'])
        self.scan()
        self.assertFalse(auto.review(self.q,{})['rows'])
        pair=self.pair()
        self.assertEqual(pair['count'],1)
        self.assertEqual({f['sha'] for f in pair['files']},{first,small})
        with self.assertRaises(ValueError):
            auto.review(self.q,dict(decision='accepted',ids=[small]))
        choice='first' if pair['files'][0]['sha']==first else 'second'
        self.assertEqual(self.pair(pair=pair['id'],choice=choice)['count'],0)
        self.assertEqual([r['id'] for r in auto.review(self.q,{})['rows']],[first])
        self.assertFalse(auto.review(self.q,dict(tab='skipped'))['rows'])
        self.assertEqual(self.q.stored('photo103'),'quarantined')
        self.assertFalse((self.q.directory/'files'/(small+'.jpg')).exists())
        self.assertEqual(small,self.photo(104,86,(320,420)))
        self.assertEqual(self.q.stored('photo104'),'quarantined')
        auto.review(self.q,dict(decision='accepted',ids=[first]))
        catalog={}
        attach(catalog,self.q.database,{})
        attach_versions(catalog,self.main,self.q.directory)
        self.assertEqual(list(catalog),[first])
        origins=catalog[first]['origins']
        self.assertEqual({o['post_id'] for o in origins},{'101','102','103','104'})
        self.assertTrue(all(o['position']==[4,2] and o['post_date']=='2026-12-01' and o['post_url'].endswith(o['post_id']+'/') for o in origins))
        self.assertEqual(len(origins),4)
        self.assertFalse(self.main.status['running'])
        with self.main.db() as db:
            self.assertFalse(db.execute('SELECT 1 FROM files').fetchone())

    def test_third_pending_match_cannot_authorize_a_saved_split_or_keep(self):
        from unittest.mock import patch
        for choice in ('both','different'):
            with self.subTest(choice=choice):
                if choice=='both':
                    a,b,c = [self.photo(n,q) for n,q in ((731,95),(732,90),(733,80))]
                    self.scan()
                group, = self.pair(view='groups')['groups']
                previous = next(e for e in group['edges'] if {e['a'],e['b']}=={a,b})
                surviving = [e['id'] for e in group['edges'] if e!=previous]
                saved = self.pair(view='result',choice=choice,pair=previous['id'])
                view = self.pair(view='groups')
                self.assertEqual(view['count'],2)
                now, = view['groups']
                self.assertEqual({r['sha'] for r in now['files'] if r['keep']}, {a,b}&{r['sha'] for r in now['files']})
                self.assertEqual(len(now['files']),2)
                self.assertEqual(len(now['edges']),1)
                self.assertIn(c,{r['sha'] for r in now['files']})
                with patch.object(dup,'relocate',side_effect=AssertionError('unexpected file action')) as move:
                    with self.assertRaisesRegex(ValueError,'changed'):
                        self.pair(choice='only',sha=a,pairs=surviving,view='count')
                    with self.assertRaisesRegex(ValueError,'protects'):
                        self.pair(choice='move',selection={a:c,b:c},pairs=surviving,view='count')
                    move.assert_not_called()
                with closing(self.q.connect()) as db:
                    self.assertEqual(db.execute('SELECT decision FROM auto_pairs WHERE id=?',(previous['id'],)).fetchone(),(choice,))
                    self.assertFalse(db.execute("SELECT 1 FROM auto_actions WHERE state='moving'").fetchone())
                self.assertEqual(self.pair(choice='undo',expected=saved['undo'],view='groups')['count'],3)
                # Explicit undo authorizes this fixture's three-way comparison again.

    def test_grouped_review_splits_only_selected_links_and_protects_regular_queue(self):
        hashes={self.photo(701),self.photo(702,90),self.photo(703,80)}
        self.scan()
        initial=self.pair(view='groups')
        self.assertEqual(len(initial['groups']),1)
        group=initial['groups'][0]
        self.assertEqual({f['sha'] for f in group['files']},hashes)
        self.assertEqual((group['count'],len(group['edges'])),(3,3))
        self.assertTrue(all('Post 70' in f['caption'] for f in group['files']))
        self.assertNotIn(str(self.root),str(group))
        chosen=group['files'][0]['sha']
        split=[e['id'] for e in group['edges'] if chosen in (e['a'],e['b'])]
        with self.assertRaises(ValueError):
            self.pair(pairs=split+['stale'],choice='different',view='count')
        self.assertEqual(self.pair(view='groups')['count'],3)
        self.assertEqual(self.pair(pairs=split,choice='different',view='count'),{'count':1})
        self.assertEqual([r['id'] for r in auto.review(self.q,{})['rows']],[chosen])
        last=self.pair(view='groups')['groups'][0]
        self.assertEqual(last['count'],2)
        self.assertEqual(self.pair(pairs=[last['id']],choice='both',view='count'),{'count':0})
        self.assertEqual({r['id'] for r in auto.review(self.q,{})['rows']},hashes)
        with self.main.db() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM files').fetchone()[0],0)

    def test_batch_undo_reopens_comparisons_after_restart_without_overwriting(self):
        hashes={self.photo(401),self.photo(402,84),self.photo(403,90,seed=14),self.photo(404,84,seed=14)}
        self.scan()
        groups=self.pair(view='groups')['groups']
        self.assertEqual(len(groups),2)
        selection={g['files'][1]['sha']:g['files'][0]['sha'] for g in groups}
        result=self.pair(choice='move',pairs=[g['id'] for g in groups],selection=selection,view='result')
        self.assertEqual((result['count'],result['moved']),(0,2))
        self.q=DownloadQueue(self.q.directory)
        auto.setup(self.q)
        self.assertTrue(auto.status(self.q.directory)['undo'])
        original=self.q.directory/'files'/(next(iter(selection))+'.jpg')
        original.write_bytes(b'newer file')
        with self.assertRaisesRegex(ValueError,'occupied'):
            self.pair(choice='undo',expected=result['undo'])
        self.assertEqual(original.read_bytes(),b'newer file')
        original.unlink()
        restored=self.pair(choice='undo',expected=result['undo'],view='groups')
        self.assertEqual(restored['count'],2)
        self.assertIsNone(restored['undo'])
        for digest in hashes:
            self.assertEqual(hashlib.sha256((self.q.directory/'files'/(digest+'.jpg')).read_bytes()).hexdigest(),digest)
        with closing(self.q.connect()) as db:
            self.assertFalse(db.execute('SELECT 1 FROM auto_pairs WHERE chosen IS NOT NULL').fetchone())
        with self.assertRaises(ValueError):
            self.pair(choice='undo',expected=result['undo'])

    def test_keep_split_quarantine_and_undo_with_repost(self):
        hashes={self.photo(901),self.photo(902,88),self.photo(903,86)}
        self.scan()
        g=self.pair(view='groups')['groups'][0]
        marked=self.pair(choice='mark',sha=g['files'][0]['sha'],pair=g['id'],keep=True,view='result')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.pair(choice='quarantine',pairs=[g['id']],view='result')
        result=self.pair(choice='quarantine',pairs=[e['id'] for e in g['edges']],view='result')
        self.assertEqual(result['moved'],3)
        self.assertIn(self.photo(904,88),hashes)
        self.assertEqual(self.q.stored('photo904'),'quarantined')
        undo=self.pair(choice='undo',expected=result['undo'],view='groups')
        self.assertEqual(undo['undo'],marked['undo'])
        self.assertEqual(undo['count'],3)
        self.assertEqual(sum(f['keep'] for f in undo['groups'][0]['files']),1)
        self.assertEqual(self.q.stored('photo904'),'complete')
        self.pair(choice='undo',expected=marked['undo'])
        one=self.pair(choice='first',pair=g['id'],view='result')
        self.assertEqual(one['moved'],1)
        self.assertEqual(self.pair(choice='undo',expected=one['undo'],view='groups')['count'],3)
        split=self.pair(choice='different',pairs=[e['id'] for e in g['edges']],view='result')
        auto.review(self.q,dict(ids=[next(iter(hashes))],decision='accepted'))
        with self.assertRaisesRegex(ValueError,'preserved'):
            self.pair(choice='undo',expected=split['undo'])

    def test_failure_during_second_move_rolls_back_first(self):
        from unittest.mock import patch
        self.photo(601)
        self.photo(602,88)
        self.scan()
        g=self.pair(view='groups')['groups'][0]
        relocate=dup.relocate
        def fail(directory,action,files,**kw):
            if not kw:
                relocate(directory,action,dict(list(files.items())[:1]))
                raise OSError('interrupted')
            return relocate(directory,action,files,**kw)
        with patch.object(dup,'relocate',fail),self.assertRaisesRegex(OSError,'interrupted'):
            self.pair(choice='quarantine',pairs=[g['id']])
        self.assertIsNone(self.pair(view='groups')['undo'])
        self.assertEqual(self.q.stored('photo601'),'complete')
        self.assertEqual(self.q.stored('photo602'),'complete')
        self.pair(choice='both',pair=g['id'])

    def test_same_pixels_different_bytes_are_quarantined(self):
        from PIL import PngImagePlugin
        for i in (1,2):
            data=io.BytesIO()
            meta=PngImagePlugin.PngInfo()
            meta.add_text('comment',str(i))
            artwork(70).save(data,'PNG',pnginfo=meta)
            receive(self.q,'image'+str(i),600+i,1,'photo.png',data.getvalue())
        self.scan()
        self.assertFalse(self.pair(plan='bytes')['moves'])
        self.assertFalse(self.pair(plan='visual')['moves'])
        move,=self.pair(plan='pixels')['moves']
        g=self.pair(view='groups')['groups'][0]
        result=self.pair(choice='move',selection={move['target']:move['keeper']},pairs=[g['id']],view='result')
        self.assertEqual(result['moved'],1)
        self.assertEqual(len(list((self.q.directory/'files'/dup.QUARANTINE).rglob('*.png'))),1)
        self.assertEqual(self.pair(choice='undo',expected=result['undo'])['count'],1)

    def test_reset_and_undo_preserve_review_history(self):
        self.photo(801)
        self.photo(802,87)
        self.scan()
        group=self.pair(view='groups')['groups'][0]
        decision=self.pair(choice='different',pair=group['id'],view='result')
        reset=self.pair(choice='reset',expected=decision['undo'],view='groups')
        self.assertEqual(reset['count'],1)
        undo=self.pair(choice='undo',expected=reset['undo'],view='groups')
        self.assertEqual(undo['count'],0)
        self.assertEqual(undo['undo'],decision['undo'])
        self.assertEqual(self.pair(choice='undo',expected=undo['undo'])['count'],1)

    def protected_pair(self,another=False):
        folder=self.root/'collection'
        folder.mkdir()
        p=folder/'reference.jpg'
        artwork(42).resize((320,420)).save(p,quality=86)
        old=hashlib.sha256(p.read_bytes()).hexdigest()
        origin=dict(key='forum:smg:962632',kind='forum',path=str(p),post_id='962632')
        self.current=dict(config=dict(roots=[str(folder)]),source_catalog={
            old:dict(id=old,path=str(p),sha=old,copies=[],origins=[origin],sources={origin['key']:origin})})
        new=self.photo(501)
        if another:
            self.photo(502,85)
        self.scan()
        return p,old,new

    def only(self,d):
        group,=self.pair(view='groups')['groups']
        return self.pair(choice='only',sha=d,pairs=[e['id'] for e in group['edges']],view='groups')

    def test_only_promotes_download_with_source_history_and_undo(self):
        p,old,new=self.protected_pair()
        src=self.q.directory/'files'/(new+'.jpg')
        result=self.only(new)
        self.assertEqual(result['count'],0)
        self.assertFalse(src.exists())
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),new)
        self.assertEqual(self.q.stored('photo501'),'complete')
        self.assertEqual(self.photo(508,86,(320,420)),old)
        self.assertEqual(self.q.stored('photo508'),'quarantined')
        self.assertFalse(auto.review(self.q,{})['rows'])
        for catalog in ({},dict(self.current['source_catalog'])):
            attach(catalog,self.q.database,{})
            attach_versions(catalog,self.main,self.q.directory)
            self.assertEqual(set(catalog),{old})
            self.assertEqual(catalog[old]['sha'],new)
            self.assertEqual({o['post_id'] for o in catalog[old]['origins']},{'962632','501','508'})
        self.q=DownloadQueue(self.q.directory)
        auto.setup(self.q)
        src.write_bytes(b'not ours')
        with self.assertRaises(ValueError):
            self.pair(choice='undo',expected=result['undo'])
        self.assertEqual(src.read_bytes(),b'not ours')
        src.unlink()
        self.assertEqual(self.pair(choice='undo',expected=result['undo'])['count'],1)
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),old)
        self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(),new)
        self.assertEqual(self.q.stored('photo508'),'complete')
        result=self.only(old)
        self.assertEqual(result['count'],0)
        self.assertEqual(self.q.stored('photo501'),'quarantined')
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),old)

    def test_only_upgrades_different_extension_without_overwriting(self):
        p,old,new=self.protected_pair()
        self.only(old)
        data=io.BytesIO()
        artwork(42).save(data,'PNG')
        receive(self.q,'photo510',510,4,'photo.png',data.getvalue())
        better=hashlib.sha256(data.getvalue()).hexdigest()
        self.scan()
        destination=p.with_suffix('.png')
        destination.write_bytes(b'other')
        with self.assertRaisesRegex(ValueError,'occupied'):
            self.only(better)
        self.assertEqual(destination.read_bytes(),b'other')
        self.assertTrue(p.exists())
        destination.unlink()
        result=self.only(better)
        self.assertEqual(hashlib.sha256(destination.read_bytes()).hexdigest(),better)
        self.assertFalse(p.exists())
        self.pair(choice='undo',expected=result['undo'])
        self.assertTrue(p.exists())
        self.assertFalse(destination.exists())

    def test_only_rolls_back_failure_after_file_swap(self):
        from unittest.mock import patch
        p,old,new=self.protected_pair()
        with patch.object(dup,'finish_replacement',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                self.only(new)
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),old)
        self.assertTrue((self.q.directory/'files'/(new+'.jpg')).is_file())
        self.assertEqual(self.pair()['count'],1)
        self.assertEqual(self.only(new)['count'],0)

    def test_only_quarantines_remaining_incoming_as_one_undo(self):
        p,old,new=self.protected_pair(True)
        result=self.only(new)
        self.assertEqual(result['count'],0)
        self.assertEqual(result['moved'],2)
        self.assertEqual(self.q.stored('photo502'),'quarantined')
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),new)
        self.pair(choice='undo',expected=result['undo'])
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),old)
        self.assertEqual(self.q.stored('photo502'),'complete')
        self.assertEqual(len(self.pair(view='groups')['groups'][0]['files']),3)

    def test_only_promotes_previous_intake_and_restores_both(self):
        old=self.photo(503,85,(320,420))
        self.scan()
        auto.review(self.q,dict(decision='accepted',ids=[old]))
        new=self.photo(504)
        self.scan()
        result=self.only(new)
        catalog={}
        attach(catalog,self.q.database,{})
        self.assertEqual(set(catalog),{old})
        self.assertEqual(catalog[old]['sha'],new)
        self.assertEqual(self.q.stored('photo503'),'quarantined')
        self.assertEqual(self.q.stored('photo504'),'complete')
        self.assertEqual(self.pair(choice='undo',expected=result['undo'])['count'],1)
        self.assertEqual(self.q.stored('photo503'),'complete')

    def test_numbered_batches_across_resume_and_prior_reference(self):
        def visible():
            cat={}
            attach(cat,self.q.database,{})
            return {i:r['auto_batch'] for i,r in cat.items()}
        self.q.auto_token='one'
        first=self.photo(701)
        self.assertEqual(visible(),{})
        self.scan()
        self.assertEqual(visible(),{first:1})
        self.q=DownloadQueue(self.q.directory)
        self.q.auto_source='https://x.com/example'
        self.q.auto_token='one'
        second=self.photo(702,seed=945)
        self.scan()
        self.assertEqual(visible(),{first:1,second:1})
        self.q.auto_token='empty'
        self.assertEqual(first,self.photo(703))
        self.q.auto_token='two'
        third=self.photo(704,seed=822)
        smaller=self.photo(705,85,(320,420))
        self.scan()
        self.assertEqual(visible(),{first:1,second:1,third:2})
        pair=self.pair()
        self.assertEqual(pair['count'],1)
        self.assertTrue(next(f for f in self.pair(view='groups')['groups'][0]['files'] if f['sha']==first)['reference'])
        result=self.pair(pair=pair['id'],choice='different',view='groups')
        self.assertEqual(visible()[smaller],2)
        self.pair(choice='undo',expected=result['undo'])
        self.assertEqual(visible(),{first:1,second:1,third:2})

    def test_legacy_inbox_visible_before_setup_then_next_run(self):
        digest=self.photo(706)
        self.scan()
        with closing(self.q.connect()) as db,db:
            db.execute('DROP TABLE auto_batches')
        cat={}
        attach(cat,self.q.database,{})
        self.assertEqual(cat[digest]['auto_batch'],1)
        auto.setup(self.q)
        self.q.auto_token='next'
        new=self.photo(707,seed=97)
        self.scan()
        cat={}
        attach(cat,self.q.database,{})
        self.assertEqual({i:r['auto_batch'] for i,r in cat.items()},{digest:1,new:2})

    def test_old_pending_and_existing_collection(self):
        digest=self.photo(201,85,(320,420))
        p=self.root/'reference.jpg'
        artwork(42).save(p,quality=95)
        sha=hashlib.sha256(p.read_bytes()).hexdigest()
        self.current['source_catalog'][sha]=dict(path=str(p),sha=sha)
        with closing(self.q.connect()) as db,db:
            db.execute('DROP TABLE auto_pairs')
            db.execute("UPDATE auto_review SET decision='pending'")
        cat={}
        attach(cat,self.q.database,{})
        self.assertEqual(cat,{})
        auto.setup(self.q)
        self.assertFalse(auto.review(self.q,{})['rows'])
        self.scan()
        pair=self.pair()
        self.assertEqual(pair['count'],1)
        self.assertEqual(pair['files'][1]['sha'],sha)
        self.pair(pair=pair['id'],choice='different')
        self.assertEqual(auto.review(self.q,{})['rows'][0]['id'],digest)
        self.assertTrue(p.is_file())

    def test_library_and_exact_match(self):
        first=self.photo(501)
        small=self.photo(502,80,(320,420),seed=23)
        library=self.root/'library'
        library.mkdir()
        files=[]
        for name,seed in [('same',42),('variant',23)]:
            path=library/(name+'.jpg')
            artwork(seed).save(path,quality=95)
            files.append(dict(id=name,path=str(path),sha=hashlib.sha256(path.read_bytes()).hexdigest()))
        self.assertEqual(first,files[0]['sha'])
        class Stub:
            def catalog(self,owner=''):
                return dict(root=str(library),library_id='lib',files=files if owner else [])
        self.main.library=Stub()
        self.current['config']=dict(character_id='person')
        self.scan()
        self.assertEqual(auto.status(self.q.directory)['counts'],{'accepted':1,'duplicate':1})
        self.assertFalse((self.q.directory/'files'/(first+'.jpg')).exists())
        self.assertEqual(self.q.stored('photo501'),'complete')
        self.assertEqual(self.photo(503),first)
        self.assertFalse((self.q.directory/'files'/(first+'.jpg')).exists())
        self.assertEqual(self.q.stored('photo503'),'complete')
        self.assertEqual(hashlib.sha256((library/'same.jpg').read_bytes()).hexdigest(),first)
        pair=self.pair()
        self.assertEqual(pair['files'][1]['source'],'Media Library')
        self.pair(pair=pair['id'],choice='first')
        self.assertEqual([r['id'] for r in auto.review(self.q,{})['rows']],[small])
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),files[1]['sha'])

    def test_unreadable_image_never_released(self):
        receive(self.q,'bad',301,1,'bad.jpg',b'broken')
        with self.assertRaises(ValueError):
            self.scan()
        self.assertFalse(auto.review(self.q,{})['rows'])
        self.assertEqual(auto.status(self.q.directory)['counts'],{'checking':1})
