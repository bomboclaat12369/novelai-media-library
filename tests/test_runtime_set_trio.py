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
        self.recipe = dict(version=1, name='Card', media_ids=self.ids[:3],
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

    def test_legacy_number_is_ignored_without_rewriting_saved_card(self):
        legacy = {**self.recipe, 'card_number':'123'}
        self.group['after_hours_trios'] = {self.slot:copy.deepcopy(legacy)}
        self.store.save()
        def competitor():
            rows = self.store.battles.request('summary',{'character_id':self.character['id']})['entries']
            return next(row for row in rows if row.get('recipe_id') == self.slot)
        row = competitor()
        self.assertNotIn('position',row)
        self.assertNotIn('card_number',row)
        self.assertEqual(self.group['after_hours_trios'][self.slot],legacy)
        self.assertEqual(self.write(self.recipe,legacy),200)
        self.assertEqual(self.group['after_hours_trios'][self.slot],legacy)
        self.assertEqual(competitor()['id'],row['id'])

    def test_invalid_recipes_and_unavailable_sources(self):
        for field,value in [('media_ids',self.ids[:2]),('media_ids',[self.ids[0]]*3),('version',True),
                            ('name','  '),('crops',{}),('crops',dict.fromkeys(self.ids[:3],dict(x=True,y=0,zoom=1)))]:
            with self.subTest(field=field):
                self.assertEqual(self.write({**self.recipe,field:value}),400)
        for key in ('in_review','in_purgatory','flagged_for_removal'):
            item=self.store.media_item(self.ids[0])
            item[key]=True
            self.assertEqual(self.write(self.recipe),400)
            item[key]=False
        self.store.set_duo(self.group['id'],{'expected':None,'duo':dict(version=1,media_ids=self.ids[1:3])})
        self.assertEqual(self.write(self.recipe),400)


    def test_membership_move_undo_and_history_preserve_the_saved_recipe(self):
        import json
        store=self.store
        first,second,third,fourth,fifth=self.ids
        duo={'version':1,'media_ids':[fourth,fifth]}
        store.set_duo(self.group['id'],{'expected':None,'duo':duo})
        evolution={'version':1,'status':'ready','media_ids':[first,second,third]}
        store.set_evolution(self.group['id'],{'expected':None,'evolution':evolution})
        self.assertEqual(self.write(self.recipe),200)
        self.assertEqual(self.group['after_hours_duo'],duo)
        self.assertEqual(self.group['after_hours_evolution'],evolution)
        events=[json.loads(line) for line in store.tracking.export().splitlines() if line]
        changes=[e['payload'] for e in events if e['kind']=='library.sets' and e['entity']==self.group['id']]
        self.assertTrue(any(p['actor']=='manual' and p['change'].get('changes',{}).get(
            'after_hours_trios',{}).get('after')=={self.slot:self.recipe} for p in changes))
        store.delete_media(second)
        store.undo_last(store.data['undo_history'][-1]['id'])
        self.assertEqual(self.write(self.recipe,self.recipe),200)
        catalog={mid:{'id':mid,'sha':store.media_item(mid)['sha256'],
                      'path':str(store.root/store.media_item(mid)['stored_rel'])} for mid in self.ids}
        draft={'format':'folder-organizer-2','scope':'test','config':{'roots':[str(store.root)]},
               'source_catalog':catalog,'sets':[{'id':'dest','name':'Moved photo','saved':True,'members':[second]}]}
        plan=store.organizer_preview({'character_id':self.character['id'],'draft':draft})
        store.organizer_apply({'token':plan['token'],'conflicts':'move'})
        group=store.set_item(self.group['id'])
        self.assertNotIn(second,group['media_ids'])
        self.assertEqual(group['after_hours_trios'][self.slot],self.recipe)
        self.assertEqual(self.write(self.recipe,self.recipe),400)
