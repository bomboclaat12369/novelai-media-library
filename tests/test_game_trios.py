"""A Trio is one pack card with three protected, immediately earned faces."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import uuid

from game import evolution
from game.catalog import read_library
from tests.test_game_evolutions import playing, pack_seed, write_fixture


class Trios(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'library'
        self.data = write_fixture(self.root)
        self.group = self.data['sets'][0]
        self.ids = list(reversed(self.group['media_ids']))
        self.key = 'a315' * 8
        self.ident = 'trio:a-set:' + self.key
        self.recipe = {'version':1,'name':'Evening Deal','card_number':'TR-017','media_ids':self.ids,
                       'crops':{mid:{'x':i/4,'y':1-i/4,'zoom':1+i} for i,mid in enumerate(self.ids)}}

    def catalog(self, recipe):
        self.group['after_hours_trios'] = {self.key:recipe}
        (self.root/'library.json').write_text(json.dumps(self.data), encoding='utf8')
        return read_library(self.root)

    def test_validity_and_one_battle_rating(self):
        for edit in ({'version':True},{'version':2},{'name':' '},{'card_number':'x'*21},{'crops':{}},
                     {'media_ids':self.ids[:2]},{'media_ids':['b-photo-0',*self.ids[1:]]}):
            self.assertNotIn(self.ident,self.catalog({**self.recipe,**edit})['cards'])
        bad = copy.deepcopy(self.recipe)
        bad['crops'][self.ids[0]]['zoom'] = 5
        self.assertNotIn(self.ident,self.catalog(bad)['cards'])
        group_id = 'trio:'+uuid.uuid5(uuid.NAMESPACE_URL,json.dumps(sorted(self.ids))).hex
        score = {'rating':1600,'played':8,'rd':90,'opponents':{'x':1,'y':1,'z':1}}
        (self.root/'battles.json').write_text(json.dumps({'boards':{'a:images':{'ratings':{group_id:score}}}}))
        cat = self.catalog(self.recipe)
        card = cat['cards'][self.ident]
        self.assertEqual((card['name'],card['card_number'],card['presentation']['rating']),('Evening Deal','TR-017',1600))
        self.assertEqual([r['rating'] for r in cat['people']['a']['duo_rating_rows']],[1600])
        self.assertEqual([f['media_id'] for f in card['forms']],self.ids)
        self.assertEqual([f['crop'] for f in card['forms']],[self.recipe['crops'][mid] for mid in self.ids])
        self.assertEqual(card['rarity'],cat['cards']['a-photo-0']['rarity'])
        self.group['after_hours_duo'] = {'version':1,'media_ids':self.ids[:2]}
        self.assertNotIn(self.ident,self.catalog(self.recipe)['cards'])

    def test_pack_album_and_restored_faces(self):
        cat = self.catalog(self.recipe)
        with playing(self.root,self.root.parent/'career.sqlite3') as p:
            p.action('new',selected=['a','b'],seed=pack_seed(cat,cat['cards'][self.ident]))
            def art(side):
                return p.request('image/'+self.ident+'?original=1&side='+side)
            self.assertEqual(art('third')[0],403)
            state = p.action('pack',pack='spotlight',target='a')['state']
            slots = [i for i,row in enumerate(state['pending_pack']['results']) if row['id']==self.ident]
            self.assertNotIn(self.ident,p.get('state')['derived']['trios'])
            self.assertEqual(art('first')[0],403)
            self.assertEqual(p.request('action',{'action':'photo_favorite','body':{'card':self.ident,
                'photo':self.ids[1],'favorite':True},'revision':p.revision,'id':str(uuid.uuid4())})[0],400)
            state=p.action('reveal',index=slots[1])['state']
            opened=state['pending_pack']['results'][slots[1]]
            self.assertTrue(opened['new'])
            self.assertFalse(state['pending_pack']['results'][slots[0]]['new'])
            self.assertEqual(set(opened['new_photos']),set(self.ids)-{'a-photo-0'})
            p.action('photo_favorite',card=self.ident,photo=self.ids[1],favorite=True)
            p.action('photo_favorite',card=self.ident,photo='a-photo-0',favorite=True)
            p.action('photo_favorite',card='a-photo-0',photo='a-photo-0',favorite=False)
            p.action('reveal',all=True)
            for side, mid in zip(evolution.CARD_SIDES['trio'],self.ids):
                state=p.action('trio_side',card=self.ident,side=side,index=slots[0])['state']
                self.assertEqual(art(side),(200,(self.root/(mid+'.png')).read_bytes()))
            self.assertEqual(state['pending_pack']['results'][slots[1]].get('trio_side','first'),'first')
            self.assertNotIn(self.ident,p.get('state')['derived']['evolutions'])
            p.restore(p.get('export'))
            self.assertEqual(p.get('state')['state']['owned'][self.ident]['trio_side'],'third')
            self.assertEqual(p.get('state')['state']['favorite_photos'],{self.ids[1]:self.ident})
            state=p.action('reveal_done')['state']
            self.assertIn(self.ident,state['last_pack_discoveries'])
            self.assertIn(self.ids[1],state['last_pack_photos'])
            self.assertEqual(art('fourth')[0],404)
