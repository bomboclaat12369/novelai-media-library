"""Disposable receipt, grouping, review and rollback checks."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import outfit_evidence
import post_pairs
from organizer_likely_sets import load_page
from test_organizer import fixture
from test_post_filmstrip import add_filmstrip


def sample(bulk,org,ids):
    big=add_filmstrip(bulk,org)
    # Interleaved album plus two distinct full posts sharing a setting.
    with bulk.db() as db:
        for n,i in enumerate(big):
            v=np.zeros((3,768),np.float32)
            v[:,30+n%54]=1
            db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)',(i,org.recipe,v.tobytes()))
    for n,i in enumerate(ids[6:12]):
        item=bulk.current['source_catalog'][i]
        p='instagram:sample:'+str(n//2)
        source=dict(key=p,kind='instagram',path=item['path'],label='Pair '+str(n//2+1),position=[n%2+1])
        item.update(origins=[source],sources={p:source})
    bulk.persist()
    org.bound=None
    org.bind()
    return big


def swatch(n):
    return {'upper':{'area':.11,'palette':[float(i==n) for i in range(3)]},
            'lower':{'area':.1,'palette':[.9,.1,0]}}


class Pairs(unittest.TestCase):
    def test_post_partners_review_save_and_undo(self):
        with tempfile.TemporaryDirectory() as d:
            engine,bulk,org,ids=fixture(d)
            try:
                with bulk.db() as db:
                    for n,i in enumerate(ids):
                        raw = np.zeros((3,768),np.float32)
                        raw[:,6 if n==7 else n] = 1.
                        db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)',(i,org.recipe,raw.tobytes()))
                org.bound=None
                before=org.sets()
                job=bulk.current['id']
                page=load_page(org,dict(job=job,breadth='pairs',include_queue=True))
                self.assertEqual(page['shoot_counts']['pairs'],1)
                self.assertTrue(page['post_label'].startswith('Visual pairs within posts'))
                row,=page['runs']
                self.assertCountEqual(row['ids'],ids[6:8])
                queue=load_page(org,dict(job=job,breadth='shoots',include_queue=True))['queue']
                entry,=[r for r in queue if r['post_pair']]
                self.assertEqual([n for label,n in entry['locations']],[1,2])
                self.assertEqual(org.sets(),before)
                req=dict(job=job,scope=org.scope,session=page['session'],revision=0,
                         request_id=uuid.uuid4().hex,post=page['queue'][0]['key'],drafts=[dict(ids=row['ids'])])
                saved=org.mutate('save_filmstrip',req)
                self.assertEqual(len(org.sets()),len(before)+1)
                with org.db() as db:
                    event=json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.save_filmstrip'").fetchone()[0])
                    evidence=event['suggested'][0]['evidence']
                    self.assertEqual(evidence['rule_version'],post_pairs.POST_PARTNERS)
                    self.assertGreater(evidence['neighbor_margin'],0)
                org.mutate('undo',dict(job=job,scope=org.scope,revision=saved['save_receipt']['revision']))
                self.assertEqual(org.sets(),before)
            finally:org.finish_shoots.close()

    def test_isolated_pair_requires_clear_lead_and_compatible_clothes(self):
        from organizer_finish_shoot import SourceIndex
        from test_auto_sets import descriptor
        items={i:dict(sha=i,sources={},origins=[]) for i in 'abc'}
        families={i:{i} for i in items}
        axis={0:.87,1:float(np.sqrt(1-.87**2))}
        vectors={'a':descriptor(0),'b':descriptor(axis),'c':descriptor(2)}
        def pairs():
            return list(post_pairs.separate_sources(items,vectors,SourceIndex(items,{}),families,set(),set(),set()))
        self.assertEqual(pairs()[0]['members'],['a','b'])
        vectors['c']=descriptor({0:.84,2:.54})
        self.assertFalse(pairs())
        vectors['c']=descriptor(2)
        vectors['b']=descriptor({0:.75,1:.66},0,0)
        self.assertFalse(pairs())

    def test_independent_pair_does_not_steal_a_reserved_or_ambiguous_photo(self):
        from organizer_finish_shoot import SourceIndex
        from test_auto_sets import descriptor
        items={i:dict(sha=i,sources={},origins=[]) for i in 'abcd'}
        families={i:{i} for i in items}
        vectors={i:descriptor(k) for k,i in enumerate('abcd')}
        vectors['b']=vectors['a']
        def results(reserved=(),dismissed=()):
            return post_pairs.find(items,vectors,SourceIndex(items,{}),families,set(),dismissed,set(),reserved)[1]
        row,=results()
        self.assertEqual((row['members'], row['rule_version']),(['a','b'],post_pairs.INDEPENDENT))
        self.assertFalse(results(dismissed={row['key']}))
        self.assertFalse(results(reserved={'a'}))
        vectors['c']=vectors['a']
        self.assertFalse(results())
        vectors['c']=descriptor(2)
        families['a'].add('b')
        self.assertFalse(results())

    def test_receipt_requires_both_files_and_no_unavailable_extra(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'downloads.sqlite3'
            items={i:dict(sources={'p':dict(post_url='u')},sha=i) for i in 'ab'}
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""CREATE TABLE media(media_key,status,digest);
                    CREATE TABLE occurrences(post_url,media_key);
                    INSERT INTO occurrences VALUES ('u',1),('u',2);
                    INSERT INTO media VALUES (1,'complete','a'),(2,'complete','b');""")
                def test():return post_pairs.complete_receipts(path,items,{'p':['a','b']})
                self.assertEqual(test(),{'p'})
                db.execute("INSERT INTO occurrences VALUES ('u',3)")
                for status in (None,'failed','complete'):
                    if status:
                        db.execute("DELETE FROM media WHERE media_key=3")
                        db.execute("INSERT INTO media VALUES (3,?,'c')",(status,))
                    db.commit()
                    self.assertFalse(test())

    def test_region_disagreement_and_unknown(self):
        red,blue=swatch(0),swatch(1)
        self.assertTrue(outfit_evidence.contrast([red,red],[blue,blue],'upper'))
        self.assertFalse(outfit_evidence.contrast([red,red],[blue,blue],'lower'))
        for other in ([blue,{}],[blue,red],[red,red],[]):
            self.assertFalse(outfit_evidence.contrast([red,red],other,'upper'))
        for signals,available,comparable in [({},False,False),({'a':red,'b':red,'c':blue,'d':{}},True,False),
                                           ({'a':red,'b':red,'c':blue,'d':blue},True,True)]:
            with patch.object(outfit_evidence,'analyze',return_value=signals):
                result=outfit_evidence.run_local({'one':['a','b'],'two':['c','d']},{})
                self.assertEqual((result['available'],result['comparable']),(available,comparable))

    def test_review(self):
        with tempfile.TemporaryDirectory() as d:
            engine,bulk,org,ids=fixture(d)
            try:
                big=sample(bulk,org,ids)
                before=org.sets()
                def load(mode,**kw):
                    return load_page(org,dict(job=bulk.current['id'],breadth=mode,include_queue=True,**kw))
                isolated=load('pairs')
                self.assertEqual(isolated['shoot_counts']['pairs'],57)
                self.assertEqual(sum(r['groups'] for r in isolated['queue']),57)
                self.assertTrue(all(r['name'].startswith(('Two-photo posts','Visual pairs')) for r in isolated['queue']))
                batch=load('batch')
                key=next(r['key'] for r in batch['queue'] if r['name'].startswith('Two-photo posts'))
                pairs=load('batch',session=batch['session'],filmstrip_post=key)
                self.assertEqual(len(pairs['runs']),3)
                row=pairs['runs'][0]
                offer=load('shoots',focus_group=row['key'])
                self.assertTrue(offer['pair'])
                self.assertEqual(row['ids'],[r['id'] for r in offer['photos']])
                post='forum:smg:88661'
                runs=load('batch',session=batch['session'],filmstrip_post=post)
                self.assertTrue(runs['post_label'].startswith('Visual pairs'))
                self.assertEqual(len(runs['runs']),20)
                self.assertTrue(all(r['positions'][1]-r['positions'][0]==54 for r in runs['runs']))
                self.assertEqual(load('filmstrip',filmstrip_post=post)['order_check']['near'],0)
                def known(paths):
                    return {i:swatch(0 if i in ids[6:8] else 1) for i in paths}
                with patch.object(outfit_evidence,'analyze',side_effect=known) as worker:
                    first=load('closest')
                    pages=[load('closest',session=first['session'],offset=n) for n in range(first['total'])]
                    flagged=next(r for r in pages if r.get('outfit_check',{}).get('conflicts'))
                    self.assertTrue(flagged['check_individually'])
                    self.assertEqual(worker.call_count,1)
                self.assertEqual(before,org.sets())
                req=dict(job=bulk.current['id'],scope=org.scope,session=batch['session'],revision=0,
                         request_id=uuid.uuid4().hex,post=key,drafts=[dict(ids=row['ids'])])
                with self.assertRaises(ValueError):
                    org.mutate('save_filmstrip',dict(req,drafts=[dict(ids=row['ids'][:1]+[big[1]])]))
                with patch.object(post_pairs,'complete_receipts',return_value=set()):
                    with self.assertRaisesRegex(ValueError,'source post changed'):
                        org.mutate('save_filmstrip',req)
                saved=org.mutate('save_filmstrip',req)
                self.assertEqual(saved,org.mutate('save_filmstrip',req))
                self.assertEqual(len(org.sets()),len(before)+1)
                with org.db() as db:
                    event=json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.save_filmstrip'").fetchone()[0])
                    self.assertEqual(event['suggested'][0]['evidence']['rule_version'],post_pairs.PAIR)
                org.mutate('undo',dict(job=req['job'],scope=org.scope,revision=saved['save_receipt']['revision']))
                self.assertEqual(org.sets(),before)
            finally:org.finish_shoots.close()
