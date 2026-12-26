import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np

import suggested_shoots as shoots
import post_filmstrip
from test_auto_sets import descriptor


class CrossPostViews(unittest.TestCase):
    def setUp(self):
        self.items = {i:dict(sha=i,sources={i:dict(kind='forum')}) for i in 'abc'}
        self.index = SimpleNamespace(orders={i:[i] for i in self.items},positions={i:{i:0} for i in self.items},uploads={})
        self.vectors = {'a':descriptor(20), 'b':descriptor({20:.83,21:.56}), 'c':descriptor(22)}
        self.states = 'present'
        def classify(views):
            return [dict(state=self.states) for v in views]
        for method,kwargs in [('classify',dict(side_effect=classify)),('detail_axes',dict(return_value=np.zeros((48,768))))]:
            p=patch.object(shoots.clothing,method,**kwargs)
            p.start()
            self.addCleanup(p.stop)

    def run_recovery(self,*,reserved=(),dismissed=(),mixed=()):
        return shoots.recover(self.items,self.vectors,self.index,{i:{i} for i in self.items},
                              set(mixed),set(dismissed),set(reserved))

    def test_unchecked_pair_cannot_be_batched(self):
        row,=self.run_recovery()
        self.assertEqual(row['members'],['a','b'])
        self.assertEqual(row['rule_version'],shoots.CROSS_POST_VIEWS)
        self.assertEqual(row['positions'],{'a':1,'b':1})
        self.assertEqual(row['posts'],{'a':'a','b':'b'})
        self.assertTrue(row['check_individually'])
        self.assertFalse(post_filmstrip.batches([row]))
        self.assertFalse(self.run_recovery(dismissed=[row['key']]))
        self.assertFalse(self.run_recovery(reserved=['b']))
        self.assertFalse(self.run_recovery(mixed=['a']))
        for prop,value in [('existing_sets',['x']),('quarantine_only',True),('copies',[{'sha':'a'}]),('media_type','video'),('sources',{})]:
            with self.subTest(feature=prop),patch.dict(self.items['b'],{prop:value}):
                self.assertFalse(self.run_recovery())

    def test_color_and_closest_whole_view_are_insufficient(self):
        for state in ('limited','uncertain'):
            self.states=state
            self.assertFalse(self.run_recovery())
        self.states='present'
        with patch.object(shoots,'outfit_warning',return_value=True):
            self.assertFalse(self.run_recovery())
        self.vectors['c']=descriptor(20,22,22)
        self.assertFalse(self.run_recovery())
        self.vectors['c']=descriptor({20:.825,22:.565})
        self.assertFalse(self.run_recovery())
        self.vectors['b']=descriptor(24,20,20)
        self.vectors['c']=descriptor(22)
        self.assertFalse(self.run_recovery())
