"""Duo catalog, recovery and duplicate-pull edge cases."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import uuid

from game import engine, migrations
from game.catalog import public_catalog, read_library
from game.store import merge_catalog
from tests.test_game_evolutions import pack_seed, playing, write_fixture


class Duos(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'library'
        self.data = write_fixture(self.root)
        self.group = self.data['sets'][0]
        self.pair = {'version': 1, 'media_ids': ['a-photo-1', 'a-photo-0']}
        self.key = 'duo:' + self.group['id']

    def read(self):
        (self.root / 'library.json').write_text(json.dumps(self.data), encoding='utf-8')
        return read_library(self.root)

    def test_multiple_recipes_share_neither_faces_nor_battle_competitors(self):
        group = self.data['sets'][1]
        sides = group['media_ids']
        first = {'version': 1, 'media_ids': sides[:2]}
        second = {'version': 1, 'media_ids': sides[2:]}
        key = '0123456789abcdef' * 2
        card = 'duo-pair:b-set:' + key
        primary = 'duo:b-set'
        group['after_hours_duos'] = {key: second}
        self.assertIn(card, self.read()['cards'])
        self.assertNotIn(primary, self.read()['cards'])
        group['after_hours_duo'] = first
        group['after_hours_duos'].update({key.upper(): first, 'short': second, '1'*32: None,
                                         '2'*32: {'version': 1, 'media_ids': [sides[0], sides[2]]},
                                         'f'*32: dict(second)})
        ratings = {}
        for ids, rating in ((sides[:2], 1300), (sides[2:], 1650)):
            battle_id = 'duo:' + uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(sorted(ids))).hex
            ratings[battle_id] = dict(rating=rating, played=8, rd=90, opponents={'x':1,'y':1,'z':1})
        (self.root/'battles.json').write_text(json.dumps({'boards':{'b:images':{'ratings':ratings}}}))
        catalog = self.read()
        self.assertEqual({k for k,c in catalog['cards'].items() if c['source']=='duo'}, {primary, card})
        self.assertEqual([catalog['cards'][k]['presentation']['rating'] for k in (primary,card)], [1300,1650])
        self.assertEqual(sorted(row['rating'] for row in catalog['people']['b']['duo_rating_rows']),[1300,1650])
        group['after_hours_duos'] = dict(reversed(group['after_hours_duos'].items()))
        self.assertEqual(self.read(), catalog)
        group['after_hours_duos'][key]['media_ids'] = list(reversed(sides[2:]))
        live = self.read()
        self.assertEqual([f['media_id'] for f in live['cards'][card]['forms']], list(reversed(sides[2:])))
        held = merge_catalog(catalog, live, {card:{'duo_side':'back'}})
        self.assertEqual(held['cards'][card], catalog['cards'][card])
        # Only this pair's originals and status govern its availability.
        (self.root / (sides[2]+'.png')).unlink()
        self.assertNotIn(card, self.read()['cards'])
        self.assertIn(primary, self.read()['cards'])

    def test_refresh_pull_flip_and_restore_each_duo_independently(self):
        group = self.data['sets'][1]
        front, back, extra_front, extra_back = group['media_ids']
        group['after_hours_duo'] = {'version':1,'media_ids':[front,back]}
        primary, key = 'duo:b-set', 'a'*32
        extra = 'duo-pair:b-set:' + key
        original = self.read()
        group['after_hours_duos'] = {key:{'version':1,'media_ids':[extra_front,extra_back]}}
        expanded = self.read()
        # Pick a reproducible two-pack career. Exercise the actual shop for both pulls.
        for seed in range(500):
            state = engine.new_game(original, ['a','b'], seed)
            state = engine.command(state,original,'pack',{'pack':'spotlight','target':'b'})
            if primary not in state['owned']:
                continue
            state = engine.command(state,original,'reveal',{'all':True})
            state = engine.command(state,original,'reveal_done')
            if extra in engine.command(state,expanded,'pack',{'pack':'spotlight','target':'b'})['owned']:
                break
        else:
            self.fail('Could not find a two-pack fixture seed')
        del group['after_hours_duos']
        self.read()
        with playing(self.root, self.root.parent/'career.sqlite3') as player:
            player.action('new', selected=['a','b'], seed=seed)
            def pull():
                player.action('pack', pack='spotlight', target='b')
                player.action('reveal', all=True)
                player.action('reveal_done')
            pull()
            player.action('duo_side', card=primary, side='back')
            player.action('equip', owner='b', card=primary)
            before = player.get('export')
            group['after_hours_duos'] = {key:{'version':1,'media_ids':[extra_front,extra_back]}}
            self.read()
            player.get('refresh',{'revision':player.revision})
            self.assertEqual(player.get('state')['state'],before['save']['state'])
            self.assertEqual(player.request('image/'+extra+'?side=back')[0],403)
            pull()
            self.assertEqual(player.get('state')['state']['owned'][extra].get('duo_side','front'),'front')
            player.action('duo_side', card=extra, side='back')
            player.action('duo_side', card=primary, side='front')
            snapshot = player.get('export')
            player.restore(snapshot)
            saved = player.get('state')['state']
            self.assertEqual(saved['owned'],snapshot['save']['state']['owned'])
            self.assertEqual(saved['people']['b']['card'],primary)
            for ident, photo in ((primary,front),(extra,extra_back)):
                self.assertEqual(player.request('image/'+ident+'?original=1'),(200,(self.root/(photo+'.png')).read_bytes()))

    def test_overall_uses_one_live_battle_competitor_for_either_side(self):
        self.group['after_hours_duo'] = self.pair
        sides = self.pair['media_ids']
        pair_id = 'duo:' + uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(sorted(sides))).hex
        def score(rating):
            return dict(rating=rating, played=8, rd=90, opponents={'x':1,'y':1,'z':1})
        ratings = {sides[0]:score(1730), sides[1]:score(1400)}
        for n in range(5):
            ident = 'peer-' + str(n)
            self.data['media'].append(dict(self.data['media'][0], id=ident, in_all=True))
            ratings[ident] = score(1100 + 60*n)
        battles = self.root / 'battles.json'
        def save_board():
            battles.write_text(json.dumps({'boards':{'a:images':{'ratings':ratings}}}))
            return battles.read_bytes()
        seed_board = save_board()
        initial = self.read()
        self.assertEqual(initial['cards'][self.key]['presentation']['rating'],1730)
        self.assertEqual(battles.read_bytes(),seed_board)
        ratings[pair_id] = score(1300)
        live_board = save_board()
        self.group['after_hours_duo']['media_ids'] = list(reversed(sides))
        live = self.read()
        self.assertEqual(live['cards'][self.key]['presentation']['rating'],1300)
        self.assertEqual(sorted(r['rating'] for r in live['people']['a']['duo_rating_rows']),[1100,1160,1220,1280,1300,1340])
        self.assertEqual(battles.read_bytes(),live_board)
        self.assertNotIn('images',public_catalog(live)['cards'][self.key]['presentation'])
        owned = {self.key:{'duo_side':'front'}}
        self.assertEqual(merge_catalog(initial,live,owned)['cards'][self.key]['presentation']['rating'],1300)
        self.group['after_hours_duo']['media_ids'] = ['a-photo-1','a-photo-2']
        self.assertNotIn('presentation',merge_catalog(live,self.read(),owned)['cards'][self.key])

    def test_eligibility_and_frozen_career_rarity(self):
        prior = self.read()
        prior['cards']['a-photo-0']['rarity'] = 4
        self.group['after_hours_duo'] = self.pair
        fresh = self.read()
        card = fresh['cards'][self.key]
        self.assertEqual([f['media_id'] for f in card['forms']], self.pair['media_ids'])
        self.assertEqual(card['rarity'], 0)
        merged = merge_catalog(prior, fresh, {})
        self.assertEqual(merged['cards'][self.key]['rarity'], 4)
        self.assertIn('evolution:a-set', merged['cards'])
        self.assertNotIn('a-photo-1', merged['cards'])
        self.assertNotIn('forms', public_catalog(merged)['cards'][self.key])

        self.group['after_hours_duo'] = {**self.pair, 'media_ids': ['a-photo-2', 'a-photo-1']}
        set_only = merge_catalog(prior, self.read(), {})
        self.assertEqual(set_only['cards'][self.key]['rarity'], 0)
        for recipe in ({**self.pair, 'version': 2}, {**self.pair, 'version': True},
                       {**self.pair, 'media_ids': ['a-photo-1'] * 2},
                       {**self.pair, 'media_ids': ['a-photo-1', 'b-photo-0']}):
            self.group['after_hours_duo'] = recipe
            self.assertNotIn(self.key, self.read()['cards'])
        self.group['after_hours_duo'] = self.pair
        self.group['media_ids'].remove('a-photo-1')
        withdrawn = self.read()
        self.assertNotIn(self.key, withdrawn['cards'])
        owned = {self.key: {'duo_side': 'back'}}
        held = merge_catalog(merged, withdrawn, owned)['cards'][self.key]
        self.assertFalse(held['available'])
        self.assertTrue(all(set(f) == {'key'} for f in held['forms']))
        self.group['media_ids'].append('a-photo-1')
        self.assertTrue(merge_catalog(merged, self.read(), owned)['cards'][self.key]['available'])
        (self.root / 'a-photo-1.png').unlink()
        self.assertNotIn(self.key, self.read()['cards'])

    def test_duplicate_slots_and_invalid_recovery(self):
        self.group['after_hours_duo'] = self.pair
        cat = self.read()
        state = engine.new_game(cat, ['a', 'b'], pack_seed(cat, cat['cards'][self.key]))
        self.assertNotIn(self.key, state['owned'])
        state = engine.command(state, cat, 'pack', {'pack': 'spotlight', 'target': 'a'})
        slots = [i for i, row in enumerate(state['pending_pack']['results']) if row['id'] == self.key]
        flip = {'card': self.key, 'side': 'back', 'index': slots[0]}
        with self.assertRaises(engine.RuleError):
            engine.command(state, cat, 'duo_side', flip)
        state = engine.command(state, cat, 'reveal', {'all': True})
        before = state['owned'][self.key]
        state = engine.command(state, cat, 'duo_side', flip)
        self.assertEqual(state['owned'][self.key], {**before, 'duo_side': 'back'})
        self.assertEqual(state['pending_pack']['results'][slots[1]].get('duo_side', 'front'), 'front')
        with self.assertRaises(engine.RuleError):
            engine.command(state, cat, 'duo_side', {'card': 'a-photo-0', 'side': 'back'})
        state['owned'][self.key]['duo_side'] = 'bogus'
        with self.assertRaises(engine.RuleError):
            migrations.validate(state, cat)
        exported = copy.deepcopy(cat)
        exported['cards'][self.key]['forms'][0].update(original='untrusted', image='untrusted')
        recovered = merge_catalog(exported, cat, {self.key: {}})
        self.assertEqual(recovered['cards'][self.key]['forms'], cat['cards'][self.key]['forms'])


if __name__ == '__main__':
    unittest.main()
