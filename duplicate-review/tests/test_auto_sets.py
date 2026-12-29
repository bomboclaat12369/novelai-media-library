import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import numpy as np
from test_organizer import fixture,add_review_candidate
from organizer import Organizer
from organizer_likely_sets import load_page
from set_matching import match_sets, WEIGHTS
import tracking


def descriptor(*directions):
    unit = np.zeros((3,768),np.float32)
    if len(directions)==1:
        directions = directions*3
    for row, direction in enumerate(directions):
        if isinstance(direction, int):
            unit[row,direction] = 1
        else:
            for axis,weight in direction.items():
                unit[row,axis] = weight
        unit[row] *= np.sqrt(WEIGHTS[row])/np.linalg.norm(unit[row])
    return unit.ravel()


def inventory(axes, sources):
    items = {}
    for ident,source in sources.items():
        items[ident] = {'sha':ident,'sources':{source:{'kind':'forum'}}}
    return items, {i:descriptor(axis) for i,axis in axes.items()}


class MatcherTests(unittest.TestCase):
    def test_single_photo_reranks_same_room_without_expanding_retrieval(self):
        from likely_shoots import single_view_adjustments
        def view(i,*values):
            return descriptor(*[{100:v,100+i:(1-v*v)**.5} for v in values])
        matrix=np.stack([descriptor(100),view(1,.91,.65,.71),view(2,.68,.95,.86),
                         *[descriptor(i) for i in range(103,112)]])
        ids=list(range(len(matrix)))
        visual=dict(enumerate((matrix @ matrix[0]).tolist()))
        self.assertGreater(visual[2],visual[1])
        changed=single_view_adjustments(matrix,ids,0,visual)
        self.assertEqual(set(changed),{0,1,2})
        self.assertGreater(visual[1]+changed[1],visual[2]+changed[2])
        self.assertFalse(single_view_adjustments(matrix,ids,50,visual))

    def test_type_supports_a_color_change_only_with_repeated_evidence(self):
        from bulk import clothing
        from video_outfits import NEIGHBORS
        refs = np.zeros((2,48))
        refs[:,16+3] = .038
        refs[:,10] = .03
        views = np.zeros((4,48))
        views[:,16+8] = .038
        views[0,0] = .03
        views[1,10] = .03
        views[2,16+8] = .1
        views[3,16+4] = .1
        self.assertEqual(clothing.check_outfit(refs,views,NEIGHBORS).tolist(),[True,False,False,False])
        refs[1] = views[0]
        self.assertFalse(clothing.check_outfit(refs,views,NEIGHBORS).any())

    def test_mixed_hues_and_missing_clothing_are_not_positive_color_evidence(self):
        from bulk import clothing
        details=np.zeros((5,48))
        details[:,16+5]=.08
        details[1,16+7]=.15
        details[2,16+7]=.07
        states=[{'state':s} for s in ('present','present','present','limited','uncertain')]
        self.assertEqual(clothing.clear_colors(details,states),['orange','green',None,None,None])

    def test_clear_color_change_overrides_close_framing_and_post_order(self):
        from likely_shoots import review_similarities
        vectors={i:descriptor(0) for i in 'abcd'}
        with patch('likely_shoots.clothing.classify',side_effect=[
                [{'state':'present'}]*2,[{'state':'present'}]*3+[{'state':'limited'}]]), \
             patch('likely_shoots.clothing.clear_colors',side_effect=[
                ['orange','orange'],['orange','orange','green',None]]):
            _,scores=review_similarities(np.stack(list(vectors.values())),list(vectors),vectors,'ab')
        self.assertTrue(scores['c'][3])
        self.assertFalse(scores['d'][3])

    def test_detail_similarity_breaks_equal_visual_scores_without_hiding_results(self):
        from likely_shoots import review_similarities
        from bulk import clothing
        axes = clothing.detail_axes()
        self.assertEqual(axes.shape,(48,768))
        self.assertTrue(np.isfinite(axes).all())
        refs = {i:descriptor(0) for i in 'ab'}
        vectors = dict(refs,c=descriptor({0:4,1:1},0,0),d=descriptor({0:4,2:1},0,0))
        with patch('likely_shoots.clothing.detail_axes',return_value=np.eye(768,dtype=np.float32)[[2]]):
            visual,rank = review_similarities(np.stack(list(vectors.values())),list(vectors),vectors,'ab')
        self.assertEqual(visual['c'],visual['d'])
        self.assertGreater(rank['c'][0],rank['d'][0])
        self.assertLessEqual(rank['c'][0]-rank['d'][0],2.501)

    def test_garment_change_and_partial_evidence_in_one_series(self):
        from types import SimpleNamespace
        from likely_shoots import FOCUSED_SCORE, review_score, review_similarities, source_anchors
        items={i:{'sources':{'post':{}}} for i in 'abcd'}
        index=SimpleNamespace(positions={'post':dict(zip(items,range(4)))},
                              uploads={('post',i):'same' for i in items})
        anchors=source_anchors(index,items,'ab')
        # Both candidates share exactly the same room and post. Only c
        # has positive clothing evidence that conflicts with both anchors.
        vectors={i:descriptor(0) for i in 'ab'}
        vectors.update({i:descriptor({0:.65,1:.76},0,0) for i in 'cd'})
        present={'state':'present'}
        with patch('likely_shoots.clothing.classify',side_effect=[[present,present],[present,{'state':'limited'}]]):
            _,features=review_similarities(np.stack(list(vectors.values())),list(vectors),vectors,'ab')
        def rank(i):
            return review_score(features[i],{'post'},i,index,anchors)
        self.assertLess(rank('c'),FOCUSED_SCORE)
        self.assertGreaterEqual(rank('d'),FOCUSED_SCORE)

    def test_new_and_cross_post_addition_require_independent_evidence(self):
        axes = {'a':0,'b':0,'c':0,'d':1,'e':1,'f':1}
        axes.update({str(n):n for n in range(2,11)})
        sources = {i:'forum:'+('started' if i in 'ab' else 'another' if i=='c' else 'shoot' if i in 'def' else i) for i in axes}
        items,vectors = inventory(axes,sources)
        groups = {'X':{'members':['a','b']}}
        def plan():
            return match_sets(items,vectors,groups,set(),set())
        self.assertEqual(set(plan()['add']['X']),{'c'})
        self.assertEqual(plan()['add']['X']['c']['posts'],[])
        self.assertEqual([set(c['members']) for c in plan()['new']],[set('def')])
        groups['X']['auto_members'] = ['a']
        self.assertFalse(plan()['add'])
        groups['X'].pop('auto_members')
        items['b']['copies'] = [{'sha':'a'}]
        self.assertFalse(plan()['add'])
        items['b']['copies'] = []
        groups['Y'] = {'members':['2','3']}
        vectors['2'] = vectors['a']
        self.assertFalse(plan()['add'])

    def test_long_post_ten_neighbors_and_a_cut_at_the_real_boundary(self):
        ids = ['photo-%03d'%n for n in range(320)]
        axes = {i:n+5 for n,i in enumerate(ids)}
        core = ids[56:66]
        for i in core:axes[i]=0
        items,vectors = inventory(axes,{i:'forum:long' for i in ids})
        def plan(groups=None,excluded=(),mixed=()):
            return match_sets(items,vectors,groups or {},set(excluded),set(mixed),{'forum:long':ids})
        drafts = plan()['new']
        self.assertEqual([set(g['members']) for g in drafts],[set(core)])
        self.assertEqual(drafts[0]['original_order'],{'forum:long':[57,66]})
        self.assertFalse(plan(mixed=['forum:long'])['new'])
        self.assertFalse(plan({'X':{'members':core[:2]},'Y':{'members':[core[-1]]}})['add'])
        self.assertFalse(plan({'X':{'members':core[:2]}})['add'])
        self.assertFalse(plan({'X':{'members':core[:3]}})['add'])
        items[core[0]]['sources']['forum:other-post']={'kind':'forum'}
        self.assertFalse(plan({'X':{'members':core[:3]}})['new'])
        vectors[core[-1]] = descriptor(0,0,77)
        self.assertEqual(set(plan()['new'][0]['members']),set(core[:-1]))
        del vectors[core[4]]
        self.assertNotIn(core[4],{i for g in plan()['new'] for i in g['members']})

    def test_held_ambiguous_and_unseen_photos_never_auto_group(self):
        ids = list('abcdefghijklm')
        items,vectors = inventory({i:(0 if i in 'abc' else n+1) for n,i in enumerate(ids)},
                                  {i:'forum:one' if i in 'abc' else 'forum:'+i for i in ids})
        def plan(excluded=()):
            return match_sets(items,vectors,{},set(excluded),set())['new']
        self.assertEqual(len(plan()),1)
        self.assertFalse(plan('b'))
        vectors['e'] = vectors['a']
        self.assertFalse(plan())  # A look-alike in an unassigned post competes too.
        vectors['e'] = descriptor(5)
        vectors['b'] = np.zeros(2304,dtype=np.float32)
        self.assertFalse(plan())


class OrganizerAutoSetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.engine,self.bulk,self.org,self.ids = fixture(self.temp.name)

    def act(self,action,**params):
        return self.org.mutate(action,{'job':'fixture-job','revision':self.org.state()['revision'],**params})

    def test_focused_shoot_page_expands_without_expanding_group_shortcuts(self):
        org=self.org
        org.bind()
        keys=[str(i) for i in range(97)]
        org.catalog={k:dict(sources={}) for k in keys}
        org.vector_ids=keys
        org.vector_by_id={k:descriptor(0) for k in keys}
        org.matrix=np.stack(list(org.vector_by_id.values()))
        body=dict(ids=keys[:2],focused=True)
        with patch.object(org,'bind'), patch.object(org,'sets',return_value={}), \
             patch.object(org,'image',side_effect=lambda i:dict(id=i)):
            first=org.related(body,review=True,shoots=True)
            second=org.related(dict(body,offset=90),review=True,shoots=True)
            normal=org.related(body,review=True)
            self.assertEqual(len(first['images']),90)
            self.assertEqual(len(second['images']),5)
            self.assertEqual(len(normal['images']),30)
            self.assertEqual(first['fragment_candidates'],normal['fragment_candidates'])
            self.assertEqual({p['id'] for p in first['images']+second['images']},set(keys[2:]))
            # A warning must follow its photo across the two page sizes.
            warned=second['images'][1]['id']
            with patch('likely_shoots.outfit_checks',return_value={warned}):
                early=org.related(dict(body,focused=False),review=True,shoots=True)
                late=org.related(dict(body,focused=False,offset=90),review=True,shoots=True)
            self.assertEqual(early['outfit_checks'],[])
            self.assertEqual(late['outfit_checks'],[warned])
            self.assertEqual(late['images'],second['images'])
            self.assertNotIn('fragment_candidates',late)

    def test_focus_prefers_shoot_support_but_retains_the_broad_list(self):
        # Same source, different outfit. A different post has the same shoot.
        ids=self.ids
        vectors={i:descriptor(6) for i in ids}
        for i in [*ids[6:8],ids[12]]:vectors[i]=descriptor(0)
        vectors[ids[8]]=descriptor(1,0,0)
        vectors[ids[9]]=descriptor(0,0,1)
        self.org.vector_by_id=vectors
        self.org.vector_ids=ids
        self.org.matrix=np.stack(list(vectors.values()))
        body=dict(ids=ids[6:8])
        full=self.org.related(body,review=True)
        focused=self.org.related(dict(body,focused=True),review=True)
        self.assertEqual([i['id'] for i in focused['images']],[ids[12]])
        self.assertEqual(focused['available_total'],full['total'])
        self.assertTrue(set(ids[8:10])<={i['id'] for i in full['images']})
        self.assertIn(ids[9],{i['id'] for i in self.org.related(dict(body,suggestion_mode='outfit'),review=True)['images']})

    def test_matched_suggestions_are_manual_scoped_and_undoable(self):
        self.act('auto_sets')
        ident=self.ids[4]
        add_review_candidate(self.bulk,self.org,ident)
        body=dict(job='fixture-job',scope=self.org.scope,suggestions=True)
        page=self.org.review_matches(body)
        target=page['target']
        other=next(r['id'] for r in page['sets'] if r['id']!=target)
        self.assertEqual(page['sets'][0]['cover'],page['photos'][0]['id'])
        before=self.org.sets()
        page=self.org.review_matches(dict(body,target=target))
        request=dict(session=page['session'],key=page['session'],target=target,ids=[ident])
        with self.assertRaisesRegex(ValueError,'Only suggested'):
            self.act('approve_likely',**request)
        result=load_page(self.org,dict(body,**request,related=True)|{'ids':[]})
        self.assertIn(ident,[p['id'] for p in result['images'] if not p['unavailable_reason']])
        evidence=self.org.likely_reviews[page['session']].visual[page['session']][ident]
        self.assertNotIn(target,[g['id'] for g in result['sets']])
        self.assertEqual(evidence['seed_hashes'],{i:self.org.catalog[i]['sha'] for i in before[target]['members']})
        with self.assertRaisesRegex(ValueError,'current matched Set'):
            self.act('approve_likely',**dict(request,target=other))
        self.assertEqual(self.org.sets(),before)
        with self.assertRaisesRegex(ValueError,'current automatic matches'):
            self.act('approve_likely',**request,keep_matches=[ident])
        self.assertEqual(self.org.sets(),before)
        saved=self.act('approve_likely',**request)
        self.assertTrue(saved['state']['undo']['match_review'])
        self.assertIn(ident,self.org.sets()[target]['members'])
        self.assertFalse(self.org.sets()[target].get('auto_reviewed'))
        with self.assertRaises(ValueError):
            self.act('approve_likely',**request)
        self.act('undo')
        self.assertEqual(self.org.sets(),before)

    def test_decline_untouched_draft_only(self):
        self.act('auto_sets')
        before=self.org.sets()
        page=self.org.review_matches(dict(job='fixture-job'))
        self.assertTrue(page['can_decline'])
        target=page['target']
        ids=before[target]['members']
        decline=dict(target=target,match_review=True,decline_draft=True)
        with self.assertRaises(ValueError):
            self.act('remove',ids=ids[:-1],**decline)
        self.act('remove',ids=ids,**decline)
        self.assertNotIn(target,self.org.sets())
        self.assertTrue(set(ids)<=set(self.org.page('unmatched','unmatched')['ids']))
        self.act('undo')
        self.assertEqual(self.org.sets(),before)
        self.act('confirm_matches',target=target,ids=ids[:1])
        with self.assertRaises(ValueError):
            self.act('remove',ids=ids,**decline)

    def test_draft_selection_history_noop_reopen_and_batch_undo(self):
        before = self.org.sets()
        self.org.page('post','post:1',order='original')
        self.act('draft',ids=[self.ids[3]],new_name='My next shoot')
        result = self.act('auto_sets')['auto_result']
        self.assertEqual((result['created_sets'],result['new_members'],result['remaining']),(2,12,4))
        self.assertEqual(self.org.state()['view']['id'],'post:1')
        self.assertEqual(self.org.state()['selection'],[self.ids[3]])
        self.assertEqual(self.org.state()['new_name'],'My next shoot')
        self.assertEqual(set(self.org.page('unmatched','unmatched')['ids']),set(self.ids[2:6]))
        self.assertEqual(self.act('auto_sets')['auto_result']['matched'],0)
        self.org = Organizer(self.engine,self.bulk)
        self.org.bind()
        exported = self.org.export()
        self.assertEqual(len([g for g in exported['sets'] if g.get('auto_members')]),2)
        events = [e for e in exported['tracking']['events'] if e['kind']=='decision.automatic_set_match']
        self.assertEqual(len(events),1)
        self.assertTrue(events[0]['payload']['source_hashes'])
        self.act('undo')
        self.assertEqual(self.org.sets(),before)
        with self.org.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tracking_events WHERE kind='decision.undo_automatic_set_match'").fetchone()[0],1)

    def test_batch_holds_new_drafts_and_whole_set_confirmation_survives_restart(self):
        result=self.act('auto_sets',hold_for_review=True)
        held=[g for g in result['sets'] if g.get('under_review')]
        self.assertEqual(len(held),2)
        g=held[0];sid=g['id']
        self.assertFalse(g.get('auto_reviewed'))
        self.act('set_review',target=sid,under_review=True,match_review=True)
        self.org=Organizer(self.engine,self.bulk);self.org.bind()
        group=self.org.sets()[sid]
        self.assertEqual(set(group['auto_reviewed']),set(g['auto_members']))
        self.assertEqual(self.act('auto_sets')['auto_result']['matched'],0)
        self.assertEqual(self.org.page('unmatched','unmatched')['total'],4)
        row=next(r for r in self.org.review_matches({'job':'fixture-job','target':sid})['sets'] if r['id']==sid)
        self.assertTrue(row['under_review'])
        self.assertEqual(row['reviewed'],row['members'])
        self.act('set_review',target=sid,under_review=False)
        self.assertEqual(self.org.sets()[sid]['auto_members'],g['auto_members'])
        self.act('undo')
        self.assertEqual(self.org.sets()[sid],group)

    def test_pending_library_additions_are_removable_and_removed_photos_stay_manual(self):
        # Leave just one unassigned near the two confirmed Library exemplars.
        for n in range(3,6):self.org.vector_by_id[self.ids[n]]=descriptor(n)
        result = self.act('auto_sets')
        self.assertEqual(result['auto_result']['added_members'],1)
        target='library:existing'
        self.assertIn(self.ids[2],self.org.sets()[target]['auto_pending'])
        with self.assertRaisesRegex(ValueError,'preserved'):
            self.act('remove',target=target,ids=[self.ids[0]])
        self.act('remove',target=target,ids=[self.ids[2]])
        self.assertEqual(self.act('auto_sets')['auto_result']['added_members'],0)
        self.assertIn(self.ids[2],self.org.page('unmatched','unmatched')['ids'])
        self.act('undo')
        self.assertIn(self.ids[2],self.org.sets()[target]['auto_pending'])

    def test_import_cannot_move_auto_match_out_of_a_later_manual_library_set(self):
        self.act('auto_sets')
        ident=self.ids[7]
        def companion(route,body=None):
            if route=='/api/library':return {'characters':[{'id':'owner'}]}
            if route=='/api/organizer/preview':return {'token':'preview','sets':[],'conflicts':[{'id':ident}]}
            raise AssertionError(route)
        with patch.object(self.engine.library,'request',side_effect=companion):
            preview=self.org.transfer('preview',{'job':'fixture-job','character_id':'owner'})
            self.assertEqual(preview['protected_auto_conflicts'],1)
            with self.assertRaisesRegex(ValueError,'Skip conflicts'):
                self.org.transfer('apply',{'job':'fixture-job','token':'preview','conflicts':'move'})

    def test_stale_collection_revision_and_concurrent_scan(self):
        with self.assertRaises(ValueError):self.org.mutate('auto_sets',{'job':'elsewhere','revision':0})
        with self.assertRaises(ValueError):self.org.index(match_request={'job':'fixture-job','revision':98})
        with self.assertRaises(ValueError):self.org.mutate('auto_sets',{'job':'fixture-job','revision':98})
        self.org.job['running']=True
        with self.assertRaises(ValueError):self.act('auto_sets')
        self.assertEqual(len(self.org.sets()),1)

    def test_two_windows_and_failed_journal_write_leave_one_consistent_batch(self):
        with patch.object(tracking.journal(),'event',side_effect=RuntimeError('simulated journal failure')):
            with self.assertRaisesRegex(RuntimeError,'journal failure'):
                self.act('auto_sets')
        self.assertEqual(len(self.org.sets()),1)
        self.assertEqual(self.org.state()['revision'],0)
        other = Organizer(self.engine,self.bulk)
        other.bind()
        def match(org):
            try:return org.mutate('auto_sets',{'job':'fixture-job','revision':0})['auto_result']['created_sets']
            except ValueError as error:
                self.assertIn('another window',str(error))
                return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(match,[self.org,other])),[0,2])
        self.assertEqual(len(self.org.sets()),3)

    def test_review_reopens_old_matches_and_preserves_the_manual_selection(self):
        with self.org.db() as db:
            group={'id':'old','name':'Old draft','members':self.ids[4:8],
                   'auto_members':self.ids[5:8],'auto_pending':self.ids[5:8]}
            db.execute('INSERT INTO sets VALUES (?,?,?)',(self.org.scope,'old',json.dumps(group)))
            tracking.journal().event(db,'decision.automatic_set_match',self.org.scope,
                {'sets':[{'id':'old','kind':'new','members':self.ids[5:8]}]})
        self.act('draft',ids=[self.ids[3]],new_name='Unfinished')
        body={'job':'fixture-job','period':'latest','target':'old'}
        page=self.org.review_matches(body)
        self.assertEqual((page['total'],page['sets'][0]['name']),(3,'Old draft'))
        self.assertEqual([r['id'] for r in page['examples']],[self.ids[4]])
        self.act('confirm_matches',target='old',ids=[self.ids[5]])
        self.assertTrue(self.org.review_matches(body)['photos'][0]['reviewed'])
        self.act('remove',target='old',ids=[self.ids[6]],match_review=True)
        self.assertEqual(self.org.state()['selection'],[self.ids[3]])
        self.assertEqual(self.org.state()['new_name'],'Unfinished')
        self.assertIn(self.ids[6],self.org.page('unmatched','unmatched')['ids'])
        self.assertEqual(self.org.review_matches(body)['total'],2)
        self.act('undo')
        self.assertEqual(self.org.review_matches(body)['total'],3)
        self.assertEqual(self.org.state()['selection'],[self.ids[3]])
        with self.assertRaises(ValueError):
            self.act('remove',target='old',ids=[self.ids[4]],match_review=True)
        with self.assertRaises(ValueError):self.org.review_matches({'job':'another'})

    def test_preparation_cannot_commit_after_cancellation_or_another_edit(self):
        body={'job':'fixture-job','revision':0}
        first=self.org.prepare_matches(body)
        self.org.match_preparation.thread.join(10)
        other=self.org.prepare_matches(body)
        self.assertEqual(other['token'],first['token'])
        stopped=self.org.match_progress(first['token'],cancel=True)
        self.assertFalse(stopped['running'])
        self.assertEqual(stopped['phase'],'Matching stopped')
        self.assertTrue(stopped['error'])
        self.assertEqual(self.org.match_progress(other['token']),stopped)
        with self.assertRaises(ValueError):self.act('auto_sets',match_token=first['token'])
        self.assertEqual(len(self.org.sets()),1)
        second=self.org.prepare_matches(body)
        self.assertNotEqual(first['token'],second['token'])
        self.org.match_preparation.thread.join(10)
        self.act('draft',ids=[self.ids[8]])
        with self.assertRaisesRegex(ValueError,'selection changed'):self.act('auto_sets',match_token=second['token'])
        self.assertEqual(len(self.org.sets()),1)
        self.act('draft',ids=[])
        third=self.org.prepare_matches(body)
        self.org.match_preparation.thread.join(10)
        self.org.load_vectors()
        with self.assertRaises(ValueError):self.act('auto_sets',match_token=third['token'])
        self.assertEqual(len(self.org.sets()),1)
