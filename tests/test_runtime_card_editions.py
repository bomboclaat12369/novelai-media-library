"""Edition choices are scoped presentation metadata; they never change battle state."""
import copy
import unittest
import test_runtime_stability as fixtures

class CardEditions(unittest.TestCase):
    setUp=fixtures.RuntimeStabilityTests.setUp
    tearDown=fixtures.RuntimeStabilityTests.tearDown
    import_image=fixtures.RuntimeStabilityTests.import_image
    def collection(self, action='state', **kw):
        return self.store.collection_request(action, {'character_id':self.character['id'], **kw})
    def board(self, kind='images'):
        return self.store.battles.request('summary', {'character_id':self.character['id'], 'kind':kind})
    def test_jersey_is_personal_and_opt_in(self):
        photo=self.import_image(0)
        key='demaiter-jersey'
        def select(choice, **changes):
            return self.collection('edition',revision=self.collection()['collection']['revision'],
                                   entry_id=photo['id'],choice=choice,**changes)
        with self.assertRaises(ValueError):
            select(key,add_traits=[key])
        self.character['name']='Mikayla'
        original=self.board()['entries'][0]
        self.assertIn(key,original['available_editions'])
        self.assertNotIn(key,original['automatic_editions'])
        self.assertNotEqual(key,original['edition_id'])
        select(key,add_traits=[key])
        self.assertEqual(self.board()['entries'][0]['edition_id'],key)
        select('auto',remove_traits=[key])
        self.assertEqual(self.board()['entries'][0]['edition_id'],original['edition_id'])
    def test_manual_editions_persist_without_changing_ratings_or_originals(self):
        a,b=[self.import_image(i) for i in range(2)]
        group=self.store.create_set(self.character['id'],'Shoot',[a['id'],b['id']],preserve_placement=True)
        data=self.collection();battle=copy.deepcopy(self.store.battles._load());media=copy.deepcopy(self.store.data['media'])
        for edition in ('number-one','former-one')+fixtures.RUNTIME['MANUAL_CARD_EDITIONS']:
            data=self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],choice=edition,add_traits=[edition],rating_style='number',captain_corner='right')
            row=next(r for r in self.board()['entries'] if r['id']==a['id'])
            self.assertEqual(row['edition_id'],edition)
            self.assertEqual(row['edition_settings']['captain_corner'],'right')
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=group['id'],kind='sets',choice='christmas',add_traits=['christmas'])
        self.assertEqual(self.board('sets')['entries'][0]['edition_id'],'christmas')
        self.assertEqual(self.store.battles._load(),battle);self.assertEqual(self.store.data['media'],media)
        self.store.save();loaded=type(self.store)(self.store.root)
        rows=loaded.battles.request('summary',{'character_id':self.character['id']})['entries']
        self.assertEqual(next(r for r in rows if r['id']==a['id'])['edition_id'],'ass-chrome')
        for choice in ('naked','video-premiere'):
            with self.assertRaises(ValueError):self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],choice=choice)
        with self.assertRaises(ValueError):self.collection('edition',revision='stale',entry_id=a['id'],choice='cosplay')
        other=self.store.add_character('Other');b['character_id']=other['id']
        with self.assertRaises(ValueError):self.collection('edition',revision=data['collection']['revision'],entry_id=b['id'],choice='cosplay')
    def test_bulk_editions_are_atomic_and_preserve_individual_settings(self):
        a,b,c=[self.import_image(i) for i in range(3)]
        data=self.collection()
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],choice='cosplay',add_traits=['cosplay'],rating_style='number',captain_corner='right',show_captain=False)
        data=self.collection('frame',revision=data['collection']['revision'],key='image:'+a['id'],media_id=a['id'],frame={'x':9,'y':12,'zoom':1.3,'fit':'fill'})
        frames=copy.deepcopy(data['collection']['frames']);battle=copy.deepcopy(self.store.battles._load())
        data=self.collection('edition',revision=data['collection']['revision'],entry_ids=[a['id'],b['id']],choice='number-one',add_traits=['number-one'])
        rows={r['id']:r for r in self.board()['entries']}
        for item in (a,b):self.assertEqual(rows[item['id']]['edition_id'],'number-one')
        self.assertIsNone(rows[c['id']]['edition_id'])
        self.assertEqual(rows[a['id']]['edition_settings']['rating_style'],'side')
        self.assertEqual(rows[a['id']]['edition_settings']['captain_corner'],'right')
        self.assertFalse(rows[a['id']]['edition_settings']['show_captain'])
        self.assertEqual(data['collection']['frames'],frames)
        self.assertEqual(self.store.battles._load(),battle)
        before=copy.deepcopy(data['collection']['editions'])
        for ids in ([a['id'],'missing'],[],[None]):
            with self.assertRaises(ValueError):self.collection('edition',revision=data['collection']['revision'],entry_ids=ids,choice='former-one')
            self.assertEqual(self.collection()['collection']['editions'],before)
        with self.assertRaises(ValueError):self.collection('edition',revision='stale',entry_ids=[a['id'],b['id']],choice='none')
        other=self.store.add_character('Other');c['character_id']=other['id']
        with self.assertRaises(ValueError):self.collection('edition',revision=data['collection']['revision'],entry_ids=[a['id'],c['id']],choice='none')
        self.assertEqual(self.collection()['collection']['editions'],before)

    def test_single_owned_trait_auto_selection_and_legacy_overall(self):
        a=self.import_image(0);data=self.collection()
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],add_traits=['cosplay'])
        self.assertEqual(self.board()['entries'][0]['edition_id'],'cosplay')
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],add_traits=['christmas'])
        self.assertIsNone(self.board()['entries'][0]['edition_id'])
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],remove_traits=['cosplay'])
        self.assertEqual(self.board()['entries'][0]['edition_id'],'christmas')
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],choice='none')
        self.assertIsNone(self.board()['entries'][0]['edition_id'])
        # An old saved number-only card now renders OVR without rewriting its records.
        self.character['collection']['editions'][a['id']].update(choice='auto',rating_style='number')
        before=copy.deepcopy(self.character['collection'])
        row=self.board()['entries'][0]
        self.assertEqual(row['edition_id'],'christmas')
        self.assertEqual(row['edition_settings']['rating_style'],'side')
        self.assertEqual(before,self.character['collection'])

    def test_fill_and_contain_do_not_change_source(self):
        a=self.import_image(0);data=self.collection();original=copy.deepcopy(a)
        for fit in ('fill','contain'):
            data=self.collection('frame',revision=data['collection']['revision'],key='image:'+a['id'],media_id=a['id'],frame={'x':85,'y':-63,'zoom':1.2,'fit':fit})
            self.assertEqual(data['collection']['frames']['image:'+a['id']]['fit'],fit)
        data=self.collection('frame',revision=data['collection']['revision'],key='image:'+a['id'],media_id=a['id'],frame={'x':0,'y':0,'zoom':1})
        self.assertEqual(data['collection']['frames']['image:'+a['id']]['fit'],'contain')
        self.assertEqual(a,original)
        with self.assertRaises(ValueError):self.collection('frame',revision=data['collection']['revision'],key='image:'+a['id'],media_id=a['id'],frame={'x':0,'y':0,'zoom':1,'fit':'stretch'})
    def test_framing_reference_round_trips_without_touching_media_or_traits(self):
        a=self.import_image(0);data=self.collection();original=copy.deepcopy(a)
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=a['id'],choice='cosplay',add_traits=['cosplay','christmas'])
        traits=copy.deepcopy(data['collection']['editions']);battle=copy.deepcopy(self.store.battles._load())
        reference={'left':.114,'top':.127,'width':.772,'height':.665}
        frame={'x':12,'y':-6,'zoom':1.4,'fit':'fill','reference':reference}
        data=self.collection('frame',revision=data['collection']['revision'],key='image:'+a['id'],media_id=a['id'],frame=frame)
        self.assertEqual(data['collection']['frames']['image:'+a['id']],frame)
        self.store.save();loaded=type(self.store)(self.store.root)
        saved=loaded.collection_request('state',{'character_id':self.character['id']})
        self.assertEqual(saved['collection']['frames']['image:'+a['id']],frame)
        self.assertEqual(data['collection']['editions'],traits);self.assertEqual(a,original);self.assertEqual(self.store.battles._load(),battle)
        for invalid in ({'left':0},dict(reference,width=float('nan')),dict(reference,width=2),dict(reference,left=-.1)):
            with self.assertRaises(ValueError):self.collection('frame',revision=data['collection']['revision'],key='image:'+a['id'],media_id=a['id'],frame=dict(frame,reference=invalid))
        data=self.collection('frame',revision=data['collection']['revision'],key='image:'+a['id'],media_id=a['id'],frame={'x':0,'y':0,'zoom':1,'fit':'contain','reference':None})
        self.assertNotIn('reference',data['collection']['frames']['image:'+a['id']])
    def test_automatic_leader_former_and_opt_out(self):
        ids=[self.import_image(i)['id'] for i in range(12)];battle=self.store.battles
        board={'revision':'seed','ratings':{mid:{'rating':1400-i,'rd':80.,'played':20,'opponents':{other:1 for other in ids if other!=mid},'wins':10,'losses':10,'ties':0} for i,mid in enumerate(ids)},'history':[],'recent':[],'undo':[],'votes':0,'session':None}
        battle._save({'version':1,'rating_model':battle.MODEL,'boards':{self.character['id']+':images':board}})
        state=battle.request('cards',{'character_id':self.character['id']})
        self.assertEqual(next(r for r in state['entries'] if r['id']==ids[0])['edition_id'],'number-one')
        data=self.collection();data=self.collection('edition',revision=data['collection']['revision'],entry_id=ids[0],choice='none')
        self.assertIsNone(next(r for r in self.board()['entries'] if r['id']==ids[0])['edition_id'])
        data=self.collection('edition',revision=data['collection']['revision'],entry_id=ids[0],choice='auto')
        saved=battle._load();saved['boards'][self.character['id']+':images']['ratings'][ids[1]]['rating']=1500;battle._save(saved)
        rows=self.board()['entries'];self.assertEqual(next(r for r in rows if r['id']==ids[0])['edition_id'],'former-one')
        self.assertEqual(next(r for r in rows if r['id']==ids[1])['edition_id'],'number-one')

if __name__=='__main__':unittest.main()
