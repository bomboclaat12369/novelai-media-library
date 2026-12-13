"""Exercise Set choices and ranking identity using real Library records."""
import copy
import unittest
from unittest.mock import patch
import uuid

import test_runtime_stability as fixtures


class ShortlistTests(unittest.TestCase):
    import_image = fixtures.RuntimeStabilityTests.import_image
    tearDown = fixtures.RuntimeStabilityTests.tearDown
    post = fixtures.RuntimeStabilityTests.post

    def setUp(self):
        fixtures.RuntimeStabilityTests.setUp(self)
        self.owner = self.character['id']
        self.ids = [self.import_image(i)['id'] for i in range(6)]
        self.a, self.b, self.c, self.d, self.e, self.f = self.ids
        self.group = self.store.create_set(self.owner, 'Studio', self.ids[:4], preserve_placement=True)

    def battle(self, action='cards', state=None, **extra):
        return self.store.battles.request(action, dict(character_id=self.owner, kind='images',
            revision=state and state['revision'], **extra))

    def shortlist(self, *ids):
        for mid in ids:
            self.store.set_categories(mid, [], in_all=False)
        return self.store.save_shortlist(dict(set_id=self.group['id'], character_id=self.owner,
            expected={}, members=self.ids[:4], changes={mid:True for mid in ids}))

    @staticmethod
    def row(state, mid):
        return next(r for r in state['entries'] if r['id'] == mid)

    def switch(self, state, old, new):
        row = self.row(state, old)
        return dict(character_id=self.owner, set_id=self.group['id'], from_id=old, to_id=new,
                    operation_id=uuid.uuid4().hex, slot_id=row['slot_id'],
                    revision=state['revision'], switch_revision=row['switch_revision'])

    def test_switch_past_ratings_undo_restart_switch_back_and_checkpoint(self):
        a, b, c = self.a, self.b, self.c
        profile = self.store.profile_request('state', dict(character_id=self.owner))['profile']
        self.assertEqual(profile['favorite_position'], '')
        profile['favorite_position'] = 'Free text / 2'
        self.store.profile_request('save',dict(character_id=self.owner, profile=profile))
        self.store.set_favorite(a,True)
        self.store.set_featured(a,True)
        category = self.store.add_category(self.owner,'Studio')['id']
        self.store.set_categories(a,[category],in_all=True)
        other = self.store.create_set(self.owner, 'Also', [self.f], preserve_placement=True)
        other['media_ids'].extend([a,c])  # Older catalogs can have overlapping memberships.
        self.character['collection'] = {'frames':{'image:'+a:{'x':.1},'image:'+b:{'x':.9}},
                                        'title_overrides':{a:{'former_number_one':'grant'}}}
        self.store.save()
        state = self.battle()
        for mid, outcome in [(a,'left'),(b,'right')]:
            state = self.battle('challenge',state,entry_id=mid,opponent_id=c)
            state = self.battle('vote',state,pair_id=state['session']['pair']['id'],outcome=outcome)
        self.shortlist(b, self.d)
        state = self.battle('challenge',state,entry_id=a,opponent_id=c)
        before = self.row(state,a)
        self.store.set_favorite(self.f,True)  # unrelated writes during comparison
        originals = {i:copy.deepcopy(self.store.media_item(i)) for i in self.ids}
        board = copy.deepcopy(self.store.battles._load())
        change = self.switch(state,a,b)
        self.assertEqual(self.post('/api/battles/switch-main',change)[0],200)
        self.assertEqual(self.post('/api/battles/switch-main',change)[0],200)
        self.assertEqual(board, self.store.battles._load())
        with self.assertRaises(ValueError):
            self.battle('vote',state,pair_id=state['session']['pair']['id'],outcome='left')
        self.store = type(self.store)(self.store.root)
        current = self.battle('state')
        now = self.row(current,b)
        for key in ('rating','position','played','rd','slot_id','favorite','categories','title_overrides'):
            self.assertEqual(before[key],now[key],key)
        self.assertEqual(now['images'],[b])
        self.assertTrue(self.store.media_item(b)['featured'])
        self.assertFalse(self.store.media_item(a)['in_all'])
        self.assertEqual(self.store.set_item(other['id'])['media_ids'],[self.f,a,c])
        self.assertEqual(self.store.set_item(self.group['id'])['main_shortlist'][a],'switched')
        self.assertEqual(self.store.character(self.owner)['collection']['frames']['image:'+b]['x'],.9)
        self.assertEqual(self.battle('history',entry_id=b)['entry']['id'],b)
        self.assertEqual(current['session']['pair']['left'],b)
        self.assertNotEqual(current['session']['pair']['id'],state['session']['pair']['id'])
        for i in self.ids:
            for key in ('sha256','stored_rel','source','crop_top'):
                self.assertEqual(self.store.media_item(i).get(key),originals[i].get(key))
        cp = self.store.create_checkpoint({'include_media':True})
        voted = self.battle('vote', current, pair_id=current['session']['pair']['id'],outcome='left')
        raw = self.store.battles._load()['boards'][self.owner+':images']
        self.assertEqual(raw['history'][-1]['photo_ids'][0],[b])
        undone = self.battle('undo',voted)
        self.assertAlmostEqual(self.row(undone,b)['rating'],before['rating'])
        voted = self.battle('vote',undone,pair_id=undone['session']['pair']['id'],outcome='right')
        self.store.switch_main_photo(self.switch(voted,b,a))
        restored = self.battle()
        self.assertEqual(self.row(restored,a)['rating'],self.row(voted,b)['rating'])
        self.assertEqual(restored['votes'], voted['votes'])
        self.store.set_categories(b,[],in_all=True)
        self.assertEqual(self.row(self.battle(),b)['played'],1)
        self.store.checkpoint_restore(self.store.checkpoint_preview({'id':cp['id']}))
        self.assertEqual(self.row(self.battle(),b)['slot_id'],a)
        self.assertEqual(self.store.character(self.owner)['profile']['favorite_position'],'Free text / 2')
        self.assertEqual(self.store.set_item(self.group['id'])['main_shortlist'][a],'switched')

    def test_reserved_trio_and_set_local_markers(self):
        a,b,c,d = self.ids[:4]
        group = self.store.create_set(self.owner, 'Other', [self.f], preserve_placement=True)
        group['media_ids'].extend([a,b])
        self.shortlist(b,d)
        self.assertNotIn('main_shortlist',group)
        self.store.set_trio(self.group['id'],'a'*32,dict(expected=None,trio=dict(version=1,
            name='Other faces',media_ids=[b,c,d],crops={i:dict(x=.5,y=.5,zoom=1) for i in (b,c,d)})))
        state = self.battle()
        row = self.row(state,a)
        self.assertEqual([s['id'] for s in row['alternatives']], [self.group['id']])
        with self.assertRaisesRegex(ValueError,'Duo or Trio'):
            self.store.switch_main_photo(self.switch(state,a,b))
        self.assertEqual(self.store.set_item(self.group['id'])['after_hours_trios']['a'*32]['media_ids'],[b,c,d])

    def test_tied_slots_stale_changes_and_failed_write(self):
        self.shortlist(self.b)
        state = self.battle()
        self.assertEqual(self.row(state,self.a)['rating'], self.row(state,self.c)['rating'])
        body = self.switch(state,self.a,self.b)
        for bad in [dict(switch_revision='stale'),dict(slot_id=self.c),dict(to_id=self.d),dict(from_id=self.c),dict(set_id='missing')]:
            with self.assertRaises(ValueError):
                self.store.switch_main_photo({**body,**bad})
        with patch.object(self.store,'_write_atomic',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                self.store.switch_main_photo(body)
        self.assertTrue(self.store.media_item(self.a)['in_all'])
        self.assertFalse(self.store.media_item(self.b)['in_all'])
        self.store.switch_main_photo(body)
        self.assertEqual(self.row(self.battle(),self.c)['slot_id'],self.c)
        self.assertEqual(self.row(self.battle(),self.b)['slot_id'],self.a)

    def test_evolution_and_later_composite_use_current_photos(self):
        a,b,c,d = self.ids[:4]
        self.shortlist(b,d)
        category = self.store.add_category(self.owner,'Outside')['id']
        self.store.set_categories(b,[category])
        self.assertFalse(self.store.media_item(b)['in_all'])
        recipe = dict(version=1,status='ready',media_ids=[c,a,b])
        self.store.set_evolution(self.group['id'],dict(expected=None,evolution=recipe))
        state = self.battle('challenge',self.battle(),entry_id=a,opponent_id=c)
        state = self.battle('vote',state,pair_id=state['session']['pair']['id'],outcome='left')
        self.store.switch_main_photo(self.switch(state,a,b))
        self.assertEqual(self.store.set_item(self.group['id'])['after_hours_evolution'],recipe)
        focused = self.battle('place',self.battle(),entry_id=b)
        self.assertEqual(focused['session']['target_id'],b)
        self.store.set_duo(self.group['id'],dict(expected=None,duo=dict(version=1,media_ids=[b,d])))
        grouped = self.battle()
        duo, = [row for row in grouped['entries'] if row.get('duo_side')]
        self.assertEqual(duo['rating'],self.row(state,a)['rating'])
        self.assertEqual(self.battle('history',entry_id=b)['entry']['id'],duo['id'])

    def test_reserved_faces_and_stale_membership(self):
        self.shortlist(self.b,self.d)
        state = self.battle()
        stale = self.switch(state,self.a,self.b)
        self.store.set_duo(self.group['id'],dict(expected=None,duo=dict(version=1,media_ids=[self.b,self.d])))
        with self.assertRaises(ValueError):
            self.store.switch_main_photo(stale)
        current = self.battle()
        self.assertTrue(self.row(current,self.a)['alternatives'][0]['photos'][0]['reserved'])
        with self.assertRaisesRegex(ValueError,'Duo or Trio'):
            self.store.switch_main_photo(self.switch(current,self.a,self.b))
        with self.assertRaises(ValueError):
            self.store.save_shortlist(dict(set_id=self.group['id'],character_id=self.owner,
                members=self.ids[:4], expected={}, changes={self.b:False}))
