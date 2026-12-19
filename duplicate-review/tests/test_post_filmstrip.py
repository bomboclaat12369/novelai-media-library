import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_organizer import fixture
from engine import sha256, stat_key
from likely_sets import proposal_key
from organizer_finish_shoot import SourceIndex
from organizer_likely_sets import DISMISSED, load_page
from post_filmstrip import propose, upload_hint
from set_matching import WEIGHTS
import tracking


def add_filmstrip(bulk, org, count=108):
    """Several distinct runs in one ordered post for the disposable browser fixture."""
    folder = Path(bulk.current['config']['roots'][0]) / 'Ordered post'
    folder.mkdir()
    catalog = bulk.current['source_catalog']
    ids = []
    post = 'forum:smg:88661'
    with bulk.db() as db:
        for n in range(count):
            k = n // 6
            color = ['#336570', '#934832', '#556c39', '#7d6694'][k%4]
            path = folder / f'frame-{n+1}.jpg'
            frame = Image.new('RGB', (180, 240), color)
            draw = ImageDraw.Draw(frame)
            draw.rounded_rectangle((18, 20+n%6*4, 160, 186), 18, fill='#bdaf98')
            draw.text((45, 201), f'Shoot {k+1}   /   {n+1}', fill='white')
            frame.save(path)
            h = sha256(path)
            ids.append(h)
            entry = dict(kind='forum', key=post, position=[n+1], label='Weekend archive', path=str(path))
            catalog[h] = dict(id=h, path=str(path), stamp=stat_key(path), sha=h, origins=[entry],
                              sources={post:entry}, copies=[], reference=False, existing_sets=[])
            v = np.zeros((3, 768), np.float32)
            v[:, k] = 1
            db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)', (h, org.recipe, v.tobytes()))
    bulk.persist()
    org.bound = None
    org.bind()
    return ids


class PostFilmstrip(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.engine, self.bulk, self.org, self.ids = fixture(root.name)
        self.args = dict(job=self.bulk.current['id'], revision=0, scope=self.org.scope)
        self.before = self.org.sets()

    def load(self, **fields):
        return load_page(self.org, dict(self.args, breadth='filmstrip', include_queue=True, **fields))

    def request(self, page, *drafts):
        return dict(self.args, request_id=uuid.uuid4().hex, session=page['session'],
                    post=page['post'], drafts=list(drafts))

    def test_first_large_post_and_save_edited_batch(self):
        ids = add_filmstrip(self.bulk, self.org)
        page = self.load()
        self.assertEqual(page['queue'][0]['count'], 108)
        self.assertEqual([r['ids'] for r in page['runs']], [ids[n:n+6] for n in range(0,108,6)])
        self.assertEqual(self.org.sets(), self.before)
        req = self.request(page, dict(name='Weekend', ids=ids[:4]), dict(name='Weekend', ids=ids[5:12]))
        response = self.org.mutate('save_filmstrip', req)
        self.assertEqual(self.org.mutate('save_filmstrip', req), response)
        receipt = response['save_receipt']
        self.assertEqual(receipt['saved'], 11)
        self.assertEqual(len(self.org.sets()), len(self.before)+2)
        self.assertEqual(len({s['name'] for s in receipt['sets']}), 2)
        for g, request in zip(receipt['sets'],req['drafts']):
            self.assertEqual(self.org.sets()[g['id']]['members'], request['ids'])
        self.assertNotIn(ids[4], {i for g in self.org.sets().values() for i in g['members']})
        with self.org.db() as db:
            saved, = db.execute("SELECT payload FROM tracking_events WHERE kind='decision.save_filmstrip'").fetchall()
            event=json.loads(saved[0])
            self.assertEqual(event['post'],page['post'])
            self.assertEqual(event['suggested'][0]['ids'], ids[:6])
            self.assertEqual(set(event['source_hashes']),set(ids[:12]))
        with self.assertRaisesRegex(ValueError, 'already been used'):
            self.org.mutate('save_filmstrip', dict(req, drafts=req['drafts'][:1]))
        self.org.mutate('undo', dict(self.args, revision=receipt['revision']))
        self.assertEqual(self.org.sets(), self.before)
        with self.assertRaises(ValueError):
            self.org.mutate('save_filmstrip', dict(req, revision=2, request_id=uuid.uuid4().hex))

    def test_transaction_rolls_back_without_receipt(self):
        page = self.load()
        ids = page['runs'][0]['ids']
        req = self.request(page, dict(ids=ids[:3]),dict(ids=ids[3:]))
        with patch.object(tracking.journal(), 'event', side_effect=RuntimeError('journal unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'journal unavailable'):
                self.org.mutate('save_filmstrip', req)
        self.assertEqual(self.org.sets(),self.before)
        self.assertEqual(self.org.state().get('revision',0),0)
        self.assertNotIn(req['request_id'], self.org.state().get('save_receipts',{}))
        result=self.org.mutate('save_filmstrip',dict(req,hold_for_review=True))['save_receipt']
        self.assertTrue(all(self.org.sets()[r['id']]['under_review'] for r in result['sets']))

    def test_batches_require_complete_suggestions_and_protect_transferred_sets(self):
        page=load_page(self.org,dict(self.args,breadth='batch',include_queue=True))
        self.assertTrue(page['batch'])
        first,second=page['runs'][:2]
        normal=self.load()
        self.assertFalse(normal['batch'])
        detail=load_page(self.org,dict(self.args,breadth='shoots',focus_group=second['key']))
        self.assertEqual(detail['key'],second['key'])
        self.assertEqual(second['ids'],[r['id'] for r in detail['photos']])
        for bad in [first['ids'][:-1],first['ids']+second['ids'][:1],first['ids'][::-1]]:
            with self.assertRaises(ValueError):
                self.org.mutate('save_filmstrip',self.request(page,dict(ids=bad)))
        request=self.request(page,dict(ids=first['ids']),dict(ids=second['ids']))
        result=self.org.mutate('save_filmstrip',request)['save_receipt']
        self.assertEqual(len(result['sets']),2)
        transferred=result['sets'][1]['id']
        with self.org.db() as db:
            event=json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.save_filmstrip'").fetchone()[0])
            self.assertEqual(event['sets'][1]['proposal'],second['key'])
            self.assertIsNone(event['post'])
            row=self.org.sets()[transferred]
            row['review_applied_at']=1234
            db.execute('UPDATE sets SET data=? WHERE scope=? AND id=?',(json.dumps(row),self.org.scope,transferred))
        with self.assertRaisesRegex(ValueError,'reached the Library'):
            self.org.mutate('undo',dict(self.args,revision=result['revision']))
        self.assertEqual(len(self.org.sets()),len(self.before)+2)

    def test_uncertain_groups_remain_in_detailed_review(self):
        import suggested_shoots
        actual=suggested_shoots.suggestions
        def flagged(*args):
            groups=actual(*args)
            groups[0]['check_individually']=True
            return groups
        with patch.object(suggested_shoots,'suggestions',side_effect=flagged):
            detail=load_page(self.org,dict(self.args,breadth='shoots',include_queue=True))
            bulk=load_page(self.org,dict(self.args,breadth='batch',include_queue=True))
            self.assertEqual({r['key'] for r in bulk['runs']},{r['key'] for r in detail['queue'][1:]})
            with self.assertRaises(ValueError):
                self.org.mutate('save_filmstrip',self.request(bulk,dict(ids=[r['id'] for r in detail['photos']])))

    def test_excluded_and_unavailable_break_the_run(self):
        ids=self.ids
        self.org.mutate('draft',dict(self.args,ids=[ids[8]]))
        page=self.load(filmstrip_post='post:2')
        self.assertEqual([row['ids'] for row in page['runs']],[ids[6:8],ids[9:12]])
        for bad in [[ids[6],ids[9]],[ids[6],ids[6]],[ids[7],ids[6]],ids[8:10],ids[12:14],[],ids[6:7]]:
            with self.assertRaises(ValueError):
                self.org.mutate('save_filmstrip',self.request(page,dict(ids=bad)))
        with self.assertRaises(ValueError):
            self.org.mutate('save_filmstrip',self.request(page,dict(ids=ids[9:11]),dict(ids=ids[10:12])))
        self.assertEqual(self.org.sets(),self.before)

    def test_dismissed_group_and_missing_original(self):
        page=self.load()
        ids=page['runs'][0]['ids']
        key=proposal_key(self.org.catalog,ids,None)
        with self.org.db() as db:
            db.execute('INSERT INTO rejected VALUES (?,?,?)',(self.org.scope,DISMISSED,key))
        self.assertNotIn(page['post'],[q['key'] for q in self.load()['queue']])
        with self.assertRaisesRegex(ValueError,'dismissed'):
            self.org.mutate('save_filmstrip',self.request(page,dict(ids=ids)))
        Path(self.org.catalog[ids[-1]]['path']).write_bytes(b'changed original')
        with self.assertRaisesRegex(ValueError,'Check photo'):
            self.org.mutate('save_filmstrip',self.request(page,dict(ids=ids[:2]),dict(ids=ids[2:])))
        self.assertEqual(self.org.sets(),self.before)

    def test_split_hints_need_independent_filename_evidence(self):
        post='forum:smg:123456'
        items={};vectors={}
        for n in range(84):
            prefix=('123456','121212','222222')[n//28]
            path=f'{prefix}_{n}.jpg'
            origin=dict(kind='forum',key=post,position=[n],path=path)
            items[n]=dict(sha=str(n),path=path,sources={post:origin},origins=[origin])
            v=np.zeros((3,768),np.float32)
            v[:,0]=np.sqrt(WEIGHTS)
            vectors[n]=v.ravel()
        idx=SourceIndex(items,{post:dict(kind='forum',ids=list(items))})
        self.assertIsNone(upload_hint(idx,post,1))
        self.assertEqual(upload_hint(idx,post,30),'121212')
        def runs():
            return propose(items,vectors,set(items),set(),set(),idx)[post]
        self.assertEqual([r['start'] for r in runs()],[1,57])
        items[60]['copies']=[{'sha':'1'}]
        self.assertNotIn(60,{i for r in runs() for i in r['ids']})
        self.assertFalse(propose(items,vectors,set(items),{post},set(),idx))


if __name__=='__main__':
    unittest.main()
