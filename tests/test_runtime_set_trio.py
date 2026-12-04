import copy
import gc
import unittest
from unittest.mock import patch

import test_runtime_stability as fixtures


class TrioTests(unittest.TestCase):
    import_image = fixtures.RuntimeStabilityTests.import_image
    post = fixtures.RuntimeStabilityTests.post

    def setUp(self):
        fixtures.RuntimeStabilityTests.setUp(self)
        self.store._queue_image_thumbnail = lambda *args: None
        self.ids = [self.import_image(i)['id'] for i in range(5)]
        self.group = self.store.create_set(self.character['id'], 'Table', self.ids)
        self.slot = '1'*32
        self.url = '/api/sets/'+self.group['id']+'/trio/'+self.slot
        self.recipe = dict(version=1, name='Card', card_number='013', media_ids=self.ids[:3],
                           crops={k:dict(x=.25,y=.7,zoom=1.5) for k in self.ids[:3]})

    def tearDown(self):
        gc.collect()
        fixtures.RuntimeStabilityTests.tearDown(self)

    def write(self, recipe, expected=None):
        return self.post(self.url, {'expected':expected,'trio':recipe})[0]

    def test_order_crops_stale_write_checkpoint_and_reservations(self):
        self.assertEqual(self.write(self.recipe), 200)
        check = self.store.create_checkpoint({})
        swap = copy.deepcopy(self.recipe)
        swap['media_ids'].reverse()
        self.assertEqual(self.write(swap,self.recipe),200)
        self.assertEqual(self.write(None,self.recipe),400)
        self.assertEqual(self.write(swap,self.recipe),200)
        other = self.store.create_set(self.character['id'],'Overlap',self.ids)
        with self.assertRaisesRegex(ValueError,'already belongs'):
            self.store.set_duo(other['id'],{'expected':None,'duo':dict(version=1,media_ids=self.ids[:2])})
        with self.assertRaisesRegex(ValueError,'already belongs'):
            self.store.set_trio(other['id'],'2'*32,{'expected':None,'trio':self.recipe})
        with patch.object(self.store,'_write_atomic',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.set_trio(self.group['id'],self.slot,{'expected':swap,'trio':None})
        self.assertEqual(self.write(None,swap),200)
        plan=self.store.checkpoint_preview({'id':check['id']})
        self.store.checkpoint_restore({'id':check['id'],'token':plan['token']})
        restored=type(self.store)(self.store.root).set_item(self.group['id'])
        self.assertEqual(restored['after_hours_trios'][self.slot],self.recipe)

    def test_invalid_recipes_and_unavailable_sources(self):
        for field,value in [('media_ids',self.ids[:2]),('media_ids',[self.ids[0]]*3),('version',True),
                            ('name','  '),('card_number',''),('crops',{}),('crops',dict.fromkeys(self.ids[:3],dict(x=True,y=0,zoom=1)))]:
            with self.subTest(field=field):
                self.assertEqual(self.write({**self.recipe,field:value}),400)
        for key in ('in_review','in_purgatory','flagged_for_removal'):
            item=self.store.media_item(self.ids[0])
            item[key]=True
            self.assertEqual(self.write(self.recipe),400)
            item[key]=False
        self.store.set_duo(self.group['id'],{'expected':None,'duo':dict(version=1,media_ids=self.ids[1:3])})
        self.assertEqual(self.write(self.recipe),400)

