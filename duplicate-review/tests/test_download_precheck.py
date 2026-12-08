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
        self.assertEqual([r['id'] for r in auto.review(self.q,dict(tab='skipped'))['rows']],[small])
        self.assertEqual(small,self.photo(104,86,(320,420)))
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

    def test_old_pending_and_existing_collection(self):
        digest=self.photo(201,85,(320,420))
        p=self.root/'reference.jpg'
        artwork(42).save(p,quality=95)
        sha=hashlib.sha256(p.read_bytes()).hexdigest()
        self.current['source_catalog'][sha]=dict(path=str(p),sha=sha)
        with closing(self.q.connect()) as db,db:
            db.execute('DROP TABLE auto_pairs')
            db.execute("UPDATE auto_review SET decision='pending'")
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
