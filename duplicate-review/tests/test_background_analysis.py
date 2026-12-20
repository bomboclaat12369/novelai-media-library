import copy
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_organizer import fixture
from checkpoints import Checkpoints
import video_matches


class BackgroundAnalysisTests(unittest.TestCase):
    def test_work_and_return_while_indexing(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            first=bulk.current
            first['config']['roots']=['Genesis']
            first['source_catalog']={i:first['source_catalog'][i] for i in ids[:3]}
            bulk.persist()
            # Different IDs, different scope, and no overlap in image hashes.
            second=copy.deepcopy(first)
            second.update(id='other',config={'roots':['Alice']},
                          source_catalog={i:org.catalog[i] for i in ids[6:12]})
            bulk.current=second
            bulk.persist()
            bulk.activate(first['id'])
            with bulk.db() as db:
                db.executemany('DELETE FROM vectors WHERE sha=?',[(i,) for i in ids[:3]])
            org.bound=None
            start=org.summary()
            self.assertEqual(start['indexed'],0)
            entered=threading.Event()
            resume=threading.Event()
            paths=[]
            class Encoder:
                def __init__(self,store):pass
                def _prepare(self,ident):pass
                def _prepare_scene(self,ident):pass
                def _encode(self,path):
                    entered.set()
                    if not resume.wait(10):raise ValueError('Timed out waiting for switch')
                    paths.append(path)
                    return np.ones(768,np.float32)
                def _encode_scene(self,path):return np.ones((2,768),np.float32)
            org.encoder_type=Encoder
            job=org.index()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(job['owner_name'],'Genesis')
                self.assertEqual(job['owner_scope'],start['scope'])
                with self.assertRaises(ValueError):
                    org.switch_collection(dict(job='stale',id='other'))
                view=org.switch_collection(dict(job=first['id'],id='other'))
                self.assertTrue(org.background_analysis())
                self.assertEqual(view['indexed'],6)
                self.assertEqual(view['progress']['analysis_id'],job['analysis_id'])
                self.assertEqual(set(org.catalog),set(ids[6:12]))
                with self.assertRaisesRegex(ValueError,'Genesis'):org.index()
                with self.assertRaises(ValueError):org.pause_analysis(dict(analysis_id='old'))
                with self.assertRaises(ValueError):video_matches.start(org,dict(job='other'),{})
                with self.assertRaises(ValueError):org.index(request=dict(job=first['id'],scope=start['scope']))
                checkpoints=Checkpoints(engine,bulk,org)
                checkpoints.ready(creating=True)
                with self.assertRaises(ValueError):checkpoints.ready()
                org.mutate('save',dict(job='other',revision=0,name='Alice group',ids=ids[6:8]))
                self.assertEqual(next(g['members'] for g in org.sets().values() if g.get('saved')),ids[6:8])
                org.switch_collection(dict(job='other',id=first['id']))
                self.assertFalse(org.background_analysis())
                self.assertTrue(org.job['running'])
                self.assertFalse(any(g.get('saved') for g in org.sets().values()))
                org.switch_collection(dict(job=first['id'],id='other'))
            finally:
                resume.set()
                org.thread.join(10)
            self.assertFalse(org.job['running'])
            self.assertEqual(org.job['issues'],[])
            self.assertEqual(paths,[Path(first['source_catalog'][i]['path']) for i in ids[:3]])
            self.assertEqual(set(org.vector_by_id),set(ids[6:12]))
            self.assertEqual(org.switch_collection(dict(job='other',id=first['id']))['indexed'],3)
            self.assertEqual(set(org.vector_by_id),set(ids[:3]))
            self.assertNotIn('analysis_id',org.job)
            org.job['running']=True  # A non-visual job still owns the current view.
            with self.assertRaises(ValueError):org.switch_collection(dict(job=first['id'],id='other'))
