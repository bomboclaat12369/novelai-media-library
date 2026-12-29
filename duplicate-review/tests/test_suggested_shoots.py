import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_organizer import fixture
from organizer_finish_shoot import SourceIndex
from organizer_likely_sets import load_page
from set_matching import WEIGHTS
from suggested_shoots import RECOVERY, needs_review, recover, suggestions


def partial_outfit(bulk,org,ids):
    """Two compatible six-photo posts, one weaker view in the second."""
    with bulk.db() as db:
        for i in ids[12:]:
            raw = np.zeros((3,768),np.float32)
            raw[:,1] = 1.
            if i == ids[-1]:
                raw[:,1] = .78
                raw[:,2] = .626
            db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)',(i,org.recipe,raw.tobytes()))
    org.bound = None
    org.bind()


class ShootTests(unittest.TestCase):
    def test_same_post_detail_pair_stays_manual_and_keeps_competitors(self):
        from test_auto_sets import descriptor
        from suggested_shoots import POST_VIEWS
        import post_filmstrip
        index = SourceIndex(self.items,self.posts)
        vectors = {str(i):descriptor(100+i) for i in range(12)}
        def view(i, *values):
            return descriptor(*[{100:v,100+i:(1-v*v)**.5} for v in values])
        vectors['1'] = view(1,.91,.65,.71)
        vectors['2'] = view(2,.68,.95,.86)  # same room, weaker outfit
        families = {i:{i} for i in vectors}
        def find(mixed=(), dismissed=(), reserved=()):
            rows = recover(self.items,vectors,index,families,set(mixed),set(dismissed),set(reserved))
            return [r for r in rows if r['rule_version']==POST_VIEWS]
        pair, = find()
        self.assertEqual(pair['members'],['0','1'])
        self.assertTrue(pair['check_individually'])
        self.assertFalse(post_filmstrip.batches([pair]))
        self.assertFalse(find(mixed=['forum:mix']))
        self.assertFalse(find(dismissed=[pair['key']]))
        self.assertFalse(find(reserved=['1']))
        index.orders['forum:mix'] = ['0','1']
        self.assertFalse(find())
        index.orders['forum:mix'] = list(vectors)
        vectors['3'] = view(3,.91,.65,.71)
        self.assertFalse(find())  # competing views cannot create a clear pair

    def test_extra_comparisons_guard_type_and_color_but_allow_layer_changes(self):
        from unittest.mock import patch
        from suggested_shoots import compatible_profiles
        from test_auto_sets import descriptor
        first,second = dict(members=list('01')),dict(members=list('23'))
        def fits(kind,color,extended=True):
            v = {i:descriptor({0:.06,16:.06,100:1}) for i in '01'}
            v.update({i:descriptor({kind:.06,color:.06,100:1}) for i in '23'})
            return compatible_profiles(first,second,v,extended=extended)
        with patch('suggested_shoots.clothing.detail_axes',return_value=np.eye(48,768)), \
             patch('suggested_shoots.clothing.classify',return_value=[dict(state='present')]*2) as states:
            self.assertFalse(fits(1,17))
            self.assertTrue(fits(1,17,False))
            self.assertTrue(fits(1,16))
            self.assertTrue(fits(0,17))
            states.side_effect = [[dict(state='present')]*2,[dict(state='limited')]*2]
            self.assertTrue(fits(1,17))

    def test_group_color_check_needs_repeated_visible_evidence_on_both_sides(self):
        from unittest.mock import patch
        from suggested_shoots import group_outfit_checks
        from test_auto_sets import descriptor
        left,right = dict(members=list('01')),dict(members=list('234'))
        vectors = {i:descriptor(19 if i in '01' else 23) for i in '01234'}
        def check():
            return group_outfit_checks(left,[left,right],{'2'},vectors)
        with patch('suggested_shoots.clothing.detail_axes',return_value=np.eye(48,768)), \
             patch('suggested_shoots.clothing.classify',side_effect=lambda x:[dict(state='uncertain')]*len(x)):
            self.assertEqual(check(),{'2'})
            self.assertEqual(group_outfit_checks(right,[left,right],{'0'},vectors),{'0'})
            with patch('suggested_shoots.clothing.classify',return_value=[dict(state='limited')]):
                self.assertFalse(check())
            right['check_individually'] = True
            self.assertFalse(check())
            right['check_individually'] = False
            vectors['4'] = descriptor(19)
            self.assertFalse(check())
            vectors.update({i:descriptor(20) for i in '234'})  # Adjacent red and pink
            self.assertFalse(check())
            del vectors['4']
            self.assertFalse(check())

    def test_compilation_pair_needs_both_reverse_matches_for_bulk_selection(self):
        from unittest.mock import Mock
        from organizer_likely_sets import mutual_fragments
        from suggested_shoots import MAX_SHOOT, POST_PARTNERS
        row = dict(key='a',members=list('01'),posts={'0':'p','1':'p'},rule_version=POST_PARTNERS)
        other = dict(key='b',members=list('23'),posts={'2':'p','3':'p'},rule_version=POST_PARTNERS)
        org = Mock(catalog=self.items,vector_by_id=self.vectors)
        def offer(count,visible):
            org.posts = {'p':dict(ids=list(range(count)))}
            org.related.return_value = dict(images=[dict(id=i) for i in visible])
            fragments = [dict(number=2,ids=other['members'])]
            mutual_fragments(org,[row,other],row,fragments,set(),set(),False)
            return fragments
        self.assertTrue(offer(MAX_SHOOT,'0'))
        self.assertFalse(offer(MAX_SHOOT+1,'0'))
        self.assertTrue(offer(MAX_SHOOT+1,'01'))

    def test_partner_bulk_check_requires_reverse_support_and_compatible_profiles(self):
        import post_pairs
        from unittest.mock import Mock, patch
        from organizer_likely_sets import mutual_fragments
        row = dict(key='group',members=list('0123'))
        other = dict(key='pair',members=list('45'),rule_version=post_pairs.POST_PARTNERS)
        org = Mock(catalog=self.items,vector_by_id=self.vectors)
        def offer(visible,checks=()):
            org.related.return_value = dict(images=[dict(id=i) for i in visible],outfit_checks=checks)
            fragments = [dict(number=2,ids=other['members'])]
            mutual_fragments(org,[row,other],row,fragments,set(),set(),False)
            return fragments
        self.assertFalse(offer('0'))
        self.assertFalse(offer('01',['0']))
        self.assertEqual(len(offer('01')),1)
        other['outfit_parent']='split'
        with patch('suggested_shoots.clothing.detail_axes',return_value=np.eye(48,768)):
            self.vectors['4']=self.vectors['5']=np.roll(self.vectors['0'],17)
            self.assertFalse(offer('0123'))

    def test_post_partners_require_two_clear_first_choices_after_larger_groups(self):
        from test_auto_sets import descriptor
        from likely_sets import proposal_key
        import post_pairs, post_filmstrip
        index = SourceIndex(self.items,self.posts)
        vectors = {i:descriptor(int(i)) for i in '01234'}
        vectors['1'] = descriptor({0:.9,1:.436})
        families = {i:{i} for i in vectors}
        def run(reserved=(),dismissed=()):
            return recover(self.items,vectors,index,families,set(),set(dismissed),set(reserved))
        pair, = run()
        self.assertEqual(pair['members'],['0','1'])
        self.assertEqual(pair['rule_version'],post_pairs.POST_PARTNERS)
        self.assertIn(pair['rule_version'],post_pairs.PAIR_RULES)
        self.assertEqual(pair['positions'],{'0':1,'1':2})
        self.assertTrue(post_filmstrip.batches([pair]))
        self.assertFalse(run(dismissed=[pair['key']]))
        self.assertFalse(run(reserved=['1']))
        self.items['1']['copies'] = [{'sha':'0'}]
        self.assertFalse(run())
        self.items['1']['copies'] = []
        post = 'forum:mix'
        original = index.orders[post]
        index.orders[post] = original[:2]
        self.assertFalse(run())  # leave receipt checks to the two-photo post rule
        index.orders[post] = original+['other']*120
        index.positions[post]['1'] = 108
        self.assertFalse(run())  # a matching room across a compilation is insufficient
        index.positions[post]['1'] = 1
        nearby, = run()
        self.assertEqual(nearby['key'],pair['key'])
        self.assertEqual(nearby['positions'],pair['positions'])
        self.assertLess(nearby['strength'],pair['strength'])  # no compact-post bonus
        index.orders[post] = original
        vectors['2'] = descriptor({0:.89,2:.456})
        self.assertFalse(any(r['rule_version']==post_pairs.POST_PARTNERS for r in run()))
        vectors['2'] = vectors['1']
        larger, = run()
        self.assertEqual(len(larger['members']),3)
        self.assertFalse(run(dismissed=[proposal_key(self.items,['0','1','2'],None)]))

    def test_subtle_colors_need_independent_partner_support(self):
        from bulk import clothing
        from video_outfits import NEIGHBORS
        details = np.zeros((4,48))
        details[:2,16] = details[2:,18] = .071
        details[:2,0] = details[2:,1] = .04
        states = [{'state':'uncertain'}]*4
        def split(views):
            return clothing.distinct_outfits(details,states,NEIGHBORS,views=views)
        self.assertIsNone(split(np.ones((4,1))))
        views = np.repeat(np.eye(2),2,axis=0)
        self.assertEqual(split(views).tolist(),[True,True,False,False])
        views[1] = views[3]
        self.assertIsNone(split(views))

    def test_repeated_color_warning_is_neutral_on_layers_and_nearby_hues(self):
        from bulk import clothing
        from video_outfits import NEIGHBORS
        rows = np.zeros((3,48))
        rows[:2,16+8] = .08
        rows[2,16+8] = -.02
        states = [{'state':'uncertain'} for _ in rows]
        def warning():
            return clothing.repeated_contrast(rows,states,NEIGHBORS)
        rows[2,16+9] = .08  # teal alongside blue
        self.assertFalse(warning())
        rows[2,16+9] = 0
        rows[2,16+7] = .08
        self.assertTrue(warning())
        states[2]['state'] = 'limited'
        self.assertFalse(warning())
        states[2]['state'] = 'uncertain'
        rows[0,16+7] = .04  # both colors in the same garment
        self.assertFalse(warning())

    def test_repeated_outfit_profiles_preserve_order_and_dismissals(self):
        from unittest.mock import patch
        from suggested_shoots import separate_outfits
        from organizer_likely_sets import related_fragments
        from likely_sets import proposal_key
        ids = list('012345')
        source = dict(key='parent',members=ids,rule_version='test',check_individually=False,
                      posts=dict.fromkeys(ids,'post'),positions=dict(zip(ids,range(6))))
        # Interleaved posts with two repeated colors. No single view passes
        # the positive clothing gate, but their types and colors agree in runs.
        vectors = {}
        axes = np.zeros((48,768),np.float32)
        axes[16+3,0] = axes[16+2,1] = .10
        axes[8,0] = axes[13,1] = .04
        for i in ids:
            vectors[i] = np.eye(1,768,int(i)%2,dtype=np.float32)[0]*np.sqrt(WEIGHTS[0])
        states = [{'state':'uncertain'} for i in ids]
        with patch('suggested_shoots.clothing.classify',return_value=states), \
             patch('suggested_shoots.clothing.detail_axes',return_value=axes):
            def split(dismissed=set()):
                return separate_outfits([source],self.items,vectors,dismissed)
            x,y = split()
            self.assertEqual(x['members'],list('024'))
            self.assertEqual(y['members'],list('135'))
            self.assertEqual(x['key'],proposal_key(self.items,x['members'],None))
            self.assertEqual(set(x['positions']),set(x['members']))
            self.assertEqual(set(y['posts']),set(y['members']))
            self.assertEqual(split({x['key']}),[y])
            self.assertFalse(related_fragments([x,y],x,y['members']))
            states[0]['state']='limited'
            self.assertEqual(split(),[source])
            states[0]['state']='uncertain'
            axes[16+2,1]=0
            axes[16+4,1]=.1
            self.assertEqual(split(),[source])  # red and pink
            axes[16+4,1]=0
            axes[16+3,1]=.1
            self.assertEqual(split(),[source])  # type change alone

    def test_contrasting_color_in_a_shared_post_preserves_the_seed_and_removed_layers(self):
        from unittest.mock import patch
        from test_auto_sets import descriptor
        from likely_sets import proposal_key
        from suggested_shoots import outfit_warning
        index = SourceIndex(self.items,self.posts)
        ids = ['0','1','2']
        families = {i:{i} for i in ids}
        vectors = {i:descriptor(0) for i in ids}
        def run(dismissed=set()):
            return recover(self.items,vectors,index,families,set(),dismissed,set())
        def colors(members,valid):
            return ['green' if i=='2' else 'orange' for i in members]
        with patch('suggested_shoots.outfit_colors',side_effect=colors):
            self.assertEqual([r['members'] for r in run()],[ids[:2]])
            self.assertFalse(run({proposal_key(self.items,ids,None)}))
            self.assertFalse(run({proposal_key(self.items,ids[:2],None)}))
        with patch('suggested_shoots.outfit_colors',return_value=['orange','orange',None]):
            self.assertEqual(run()[0]['members'],ids)
        with patch('suggested_shoots.clothing.clear_colors',return_value=['orange','green']):
            self.assertTrue(outfit_warning(ids[:2],vectors))

    def test_deeper_groups_require_bidirectional_support_and_every_photo_available(self):
        from unittest.mock import Mock
        from organizer_likely_sets import comparison_groups
        from likely_sets import proposal_key
        first = dict(key='a',members=['0','1','2','3'])
        second = dict(key='b',members=['4','5','6','7'])
        org = Mock(catalog=self.items,vector_by_id=self.vectors)
        window = {f'other{i}':.92 for i in range(31)}
        window.update(dict.fromkeys(second['members'],.85))
        window['7'] = .70
        reverse = dict.fromkeys(first['members'],.85)
        org.related.side_effect = lambda *a,group_window,**kw:group_window.update(reverse)
        def run(**kwargs):
            options = dict(existing=set(),available=set(self.items),mixed=set(),dismissed=set(),unassigned_only=True)
            return comparison_groups(org,[first,second],first,window,**(options|kwargs))
        self.assertEqual(run()[0]['strong'],['4','5','6'])
        self.assertNotIn('join_key',run()[0])
        self.assertFalse(run(existing={2}))
        self.assertFalse(run(available=set(self.items)-{'7'}))
        self.assertFalse(run(mixed={'forum:mix'}))
        self.assertFalse(run(dismissed={proposal_key(self.items,first['members']+second['members'],None)}))
        reverse.pop('3')
        self.assertFalse(run())
        reverse.update({'3':.70,'2':.70})
        self.assertFalse(run())
        reverse['2'] = .85
        self.assertEqual(run()[0]['reverse_count'],3)
        window['6'] = .70
        self.assertFalse(run())
        window['4'] = .91
        self.assertTrue(run()[0]['individual'])
        self.assertFalse(run(available=set(self.items)-{'6'}))
        window['5'] = .79
        self.assertFalse(run())
        window['5'] = .81
        reverse['2'] = .70
        self.assertFalse(run())
        reverse['0'] = .91
        self.assertTrue(run()[0]['individual'])
        from unittest.mock import patch
        with patch('suggested_shoots.clothing.classify',side_effect=lambda a:[dict(state='limited')]*len(a)):
            self.assertFalse(run())
        window['6'] = .85
        second['check_individually'] = True
        self.assertFalse(run())

    def test_large_group_is_review_only_even_if_all_matches_are_strong(self):
        from unittest.mock import Mock
        from organizer_likely_sets import comparison_groups, related_fragments
        first = dict(key='a',members=['0','1'])
        second = dict(key='b',members=[str(n) for n in range(2,34)])
        rows = [first,second]
        org = Mock(catalog=self.items,vector_by_id=dict.fromkeys(self.items,self.vectors['0']))
        org.related.side_effect = lambda *a,group_window,**kw:group_window.update(dict.fromkeys(first['members'],.86))
        def run():
            window = dict.fromkeys(second['members'],.86)
            return comparison_groups(org,rows,first,window,set(),set(self.items),set(),set(),False)
        self.assertFalse(related_fragments(rows,first,second['members']))
        part, = run()
        self.assertEqual(part['strong'],second['members'])
        self.assertNotIn('join_key',part)
        second['members'].append('34')
        self.assertFalse(run())

    def test_show_all_keeps_outfit_checks_and_manual_decision_evidence(self):
        import json
        from unittest.mock import patch
        from likely_shoots import PHOTO_REVIEW_RULE
        for source,detector in [('photo','likely_shoots.outfit_checks'),('group','suggested_shoots.group_outfit_checks')]:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                _,bulk,org,ids = fixture(directory)
                partial_outfit(bulk,org,ids)
                job = bulk.current['id']
                page = load_page(org,dict(job=job,breadth='shoots'))
                keys = dict(job=job,session=page['session'],key=page['key'])
                members = [p['id'] for p in page['photos']]
                warned,weak = ids[12],ids[-1]
                def related(**extra):
                    return load_page(org,dict(keys,related=True,ids=members,focused=True)|extra)
                def photos(result):
                    return {p['id']:p for p in result['images']}
                original = photos(related(focused=False))
                with patch(detector,return_value={warned}):
                    first = photos(related())
                    self.assertTrue(first[warned]['check_outfit'])
                    self.assertNotIn(weak,first)
                    for filtered in (False,True):
                        expanded = related(focused=False,unassigned_only=filtered)
                        self.assertNotIn('comparisons',expanded)
                        self.assertFalse(expanded.get('fragments'))
                        views = photos(expanded)
                        self.assertEqual(list(views),list(original))
                        self.assertEqual([i for i,p in views.items() if p.get('check_outfit')],[warned])
                        self.assertFalse(views[weak]['unavailable_reason'])
                    chosen = members+[warned,weak]
                    org.mutate('approve_likely',dict(keys,revision=org.state().get('revision',0),
                               target='',name='Manual review',ids=chosen))
                with org.db() as db:
                    event=json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.approved_likely_group' ORDER BY seq DESC LIMIT 1").fetchone()[0])
                self.assertEqual(set(event['selected']),set(chosen))
                self.assertEqual(event['source_hashes'][warned],org.catalog[warned]['sha'])
                evidence = event['visual_suggestions_selected']
                self.assertFalse(evidence[weak].get('check_outfit'))
                self.assertEqual(evidence[warned],dict(source=views[warned]['source_key'],reason=views[warned]['reason'],
                    context=expanded['context'],suggestion_mode='photoshoot',ranking_rule=PHOTO_REVIEW_RULE,
                    focused=False,check_outfit=True,outfit_check_source=source))

    def test_partial_comparison_includes_weaker_view_only_for_manual_selection(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            _,bulk,org,ids = fixture(directory)
            partial_outfit(bulk,org,ids)
            job = bulk.current['id']
            page = load_page(org,dict(job=job,breadth='shoots'))
            keys = dict(job=job,session=page['session'],key=page['key'])
            members = [p['id'] for p in page['photos']]
            def related(**extra):
                return load_page(org,dict(keys,related=True,ids=members,focused=True)|extra)
            self.assertNotIn('comparisons',related(focused=False))
            self.assertNotIn('comparisons',related(ids=members[:-1]))
            self.assertNotIn('comparisons',related(suggestion_reference=members[0]))
            from unittest.mock import patch
            with patch('suggested_shoots.group_outfit_checks',return_value={ids[12]}) as check:
                cautious = related()
                self.assertTrue(next(p for p in cautious['images'] if p['id']==ids[12])['check_outfit'])
                self.assertNotIn('comparisons',cautious)
                related(ids=members[:-1])
                related(focused=False,ids=members[:-1])
                related(focused=False,suggestion_reference=members[0])
                related(focused=False,suggestion_mode='outfit')
                check.assert_called_once()
            with patch('likely_shoots.outfit_checks',return_value={ids[12]}):
                cautious = related()
                self.assertTrue(next(p for p in cautious['images'] if p['id']==ids[12])['check_outfit'])
                self.assertNotIn('comparisons',cautious)
            result = related()
            part = result['comparisons'][0]
            self.assertEqual(len(part['photos']),6)
            self.assertEqual(set(part['strong']),set(ids[12:-1]))
            self.assertNotIn(ids[-1],[p['id'] for p in result['images']])
            self.assertFalse(result['fragments'])
            def save(**kw):
                return org.mutate('approve_likely',dict(keys,revision=org.state().get('revision',0),
                           target='',name='Review',ids=members+part['ids'],**kw))
            with self.assertRaises(ValueError):
                save(join_key=part['key'])
            save()
            with org.db() as db:
                event=json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.approved_likely_group' ORDER BY seq DESC LIMIT 1").fetchone()[0])
            self.assertFalse(event['visual_suggestions_selected'][ids[-1]]['strong_member'])
            self.assertNotIn('joined_group',event)

    def test_mutual_match_requires_every_member_and_respects_boundaries(self):
        from unittest.mock import Mock
        from likely_sets import proposal_key
        from organizer_likely_sets import mutual_fragments
        org = Mock(catalog=self.items,vector_by_id=self.vectors)
        first = dict(key='one',members=['0','1','2'])
        other = dict(key='two',members=['3','4','5'])
        def offer(mixed=set(),dismissed=set()):
            parts = [dict(number=2,ids=other['members'])]
            mutual_fragments(org,[first,other],first,parts,mixed,dismissed,False)
            return parts[0].get('join_key')
        org.related.return_value = dict(fragment_candidates=['1','2'])
        self.assertIsNone(offer())
        org.related.return_value = dict(fragment_candidates=first['members'])
        self.assertEqual(offer(),'two')
        self.assertIsNone(offer({'forum:mix'}))
        dismissed = {proposal_key(self.items,first['members']+other['members'],None)}
        self.assertIsNone(offer(dismissed=dismissed))
        first['parent_group'] = 'remainder'
        self.assertIsNone(offer())

    def test_linked_views_are_individual_and_require_both_directions(self):
        from unittest.mock import Mock, patch
        from organizer_likely_sets import linked_groups
        first = dict(key='a', members=list('0123'))
        second = dict(key='b', members=list('4567'))
        org = Mock(catalog=self.items,vector_by_id=self.vectors)
        window = {'4':.91, '5':.81}
        reverse = {'0':.85, '1':.81}
        def rank(*args, group_window, group_pool, **kw):
            group_window.update(reverse)
            group_pool.update(first['members'])
        org.related.side_effect = rank
        def run(**kw):
            options = dict(pool=set(second['members']),existing=set(),available=set(self.items),
                           mixed=set(),dismissed=set(),unassigned_only=True)
            return linked_groups(org,[first,second],first,window,**(options|kw))
        part, = run()
        self.assertEqual(part['linked'],list('45'))
        self.assertTrue(part['individual'])
        self.assertFalse(part['strong'])
        self.assertNotIn('join_key',part)
        self.assertFalse(run(pool=set('456')))
        self.assertFalse(run(available=set(self.items)-{'6'}))
        self.assertFalse(run(mixed={'forum:mix'}))
        self.assertFalse(run(existing={2}))
        with patch('suggested_shoots.outfit_warning',return_value=True):
            self.assertFalse(run())
        window['4']=.85
        self.assertFalse(run())
        reverse['0']=.91
        self.assertTrue(run())
        reverse.pop('1')
        self.assertFalse(run())
        first['outfit_parent']=second['outfit_parent']='split'
        self.assertFalse(run(browsing={'5'}))

    def test_separate_pending_groups_is_exact_symmetric_and_undoable(self):
        from test_likely_sets import split_source_posts
        from organizer_likely_sets import SEPARATE_GROUPS
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            engine,bulk,org,ids=fixture(directory)
            split_source_posts(bulk,ids)
            org.bound=None
            job=bulk.current['id']
            original=load_page(org,dict(job=job,breadth='shoots',offset=1))
            request=dict(job=job,session=original['session'],key=original['key'])
            members=[p['id'] for p in original['photos']]
            before=org.sets()
            result=load_page(org,dict(request,related=True,ids=members,focused=True))
            part=result['fragments'][0]
            other=part['ids']
            pair=dict(request,other_key=part['key'],revision=org.state().get('revision',0))
            with self.assertRaises(ValueError):
                org.mutate('separate_likely',dict(pair,other_key=original['key']))
            import tracking
            with patch.object(tracking.journal(),'event',side_effect=RuntimeError('journal failed')):
                with self.assertRaises(RuntimeError):
                    org.mutate('separate_likely',pair)
            org.mutate('separate_likely',pair)
            with self.assertRaises(ValueError):
                org.mutate('separate_likely',pair)
            self.assertEqual(org.state()['undo']['context'],SEPARATE_GROUPS)
            with self.assertRaises(ValueError):
                org.mutate('approve_likely',dict(request,revision=org.state()['revision'],ids=members+other,
                           join_key=part['key'],target='',name='Stale join'))
            def check(key,seed,hidden):
                page=load_page(org,dict(job=job,breadth='shoots',focus_group=key))
                self.assertEqual(page['key'],key)
                self.assertEqual(page['total'],original['total'])
                self.assertFalse({p['id'] for post in page['additions'] for p in post['photos']}.intersection(hidden))
                query=dict(job=job,session=page['session'],key=key,related=True,ids=seed)
                focused=load_page(org,dict(query,focused=True))
                self.assertFalse({p['id'] for p in focused['images']}.intersection(hidden))
                wide=load_page(org,dict(query,focused=False))
                self.assertFalse(any(set(g['ids']).intersection(hidden) for g in wide.get('browse_groups',[])))
                self.assertTrue({p['id'] for p in wide['images']}.intersection(hidden))
            check(original['key'],members,other)
            check(part['key'],other,members)
            self.assertEqual(org.sets(),before)
            org.mutate('undo',dict(job=job,revision=org.state()['revision']))
            page=load_page(org,dict(job=job,breadth='shoots',focus_group=original['key']))
            again=load_page(org,dict(request,session=page['session'],related=True,ids=members,focused=True))
            self.assertEqual(again['fragments'][0]['join_key'],part['key'])
            self.assertEqual(org.sets(),before)

    def test_linked_group_offers_no_join_and_saves_only_explicit_picks(self):
        import json
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            _,bulk,org,ids=fixture(directory)
            partial_outfit(bulk,org,ids)
            job=bulk.current['id']
            page=load_page(org,dict(job=job,breadth='shoots'))
            members=[p['id'] for p in page['photos']]
            keys=dict(job=job,session=page['session'],key=page['key'])
            # Isolate the fallback from the regular 5-of-6 comparison.
            with patch('organizer_likely_sets.comparison_groups',return_value=[]):
                result=load_page(org,dict(keys,related=True,ids=members,focused=True))
            part,=result['comparisons']
            self.assertTrue(part['linked'])
            self.assertNotIn(ids[-1],part['linked'])
            self.assertIn(ids[-1],part['ids'])
            before=org.sets()
            save=dict(keys,revision=org.state().get('revision',0),target='',name='Cross post',keep_remaining=True)
            with self.assertRaises(ValueError):
                org.mutate('approve_likely',dict(save,ids=members+part['ids'],join_key=part['key']))
            chosen=members+[ids[-1]]
            org.mutate('approve_likely',dict(save,ids=chosen))
            self.assertEqual(org.sets()[org.state()['undo']['id']]['members'],chosen)
            with org.db() as db:
                event=json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.approved_likely_group'").fetchone()[0])
            self.assertEqual(event['visual_suggestions_selected'][ids[-1]]['comparison_rule'],'linked-views-v1')
            org.mutate('undo',dict(job=job,revision=org.state()['revision']))
            self.assertEqual(org.sets(),before)

    def test_approve_both_requires_offer_and_saves_one_undoable_decision(self):
        import json
        from test_likely_sets import split_source_posts
        with tempfile.TemporaryDirectory() as directory:
            _,bulk,org,ids = fixture(directory)
            split_source_posts(bulk,ids)
            org.bound = None
            job = bulk.current['id']
            page = load_page(org,dict(job=job,breadth='shoots',offset=1))
            keys = dict(job=job,session=page['session'],key=page['key'])
            members = [p['id'] for p in page['photos']]
            def act(**extra):
                return org.mutate('approve_likely',dict(keys,revision=org.state().get('revision',0),
                                  target='',name='Joint review',keep_remaining=True,**extra))
            before = org.sets()
            with self.assertRaises(ValueError):
                act(join_key='never offered',ids=members)
            result = load_page(org,dict(keys,related=True,ids=members,focused=True))
            pair = result['fragments'][0]
            combined = members + pair['ids']
            with self.assertRaises(ValueError):
                act(join_key=pair['join_key'],ids=combined[:-1])
            self.assertEqual(org.sets(),before)
            act(join_key=pair['join_key'],ids=combined)
            self.assertEqual(org.sets()[org.state()['undo']['id']]['members'],combined)
            with org.db() as db:
                event=json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.approved_likely_group' ORDER BY seq DESC LIMIT 1").fetchone()[0])
            self.assertEqual(event['joined_group'],pair['join_key'])
            self.assertTrue(all(event['visual_suggestions_selected'][i]['mutual_group'] for i in pair['ids']))
            pending = org.likely_reviews[page['session']].rows
            self.assertFalse(any(set(row['members']) & set(combined) for row in pending))
            org.mutate('undo',dict(job=job,revision=org.state()['revision']))
            self.assertEqual(org.sets(),before)

    def test_cross_post_review_save_undo_and_dismiss(self):
        with tempfile.TemporaryDirectory() as directory:
            _,bulk,org,ids = fixture(directory)
            for ident in ids[6:12]:
                item = bulk.current['source_catalog'][ident]
                source = dict(item['origins'][0],key='post:'+ident)
                item.update(origins=[source], sources={source['key']:source})
            bulk.persist()
            org.bound = None
            job = bulk.current['id']
            def load():
                return load_page(org,dict(job=job,breadth='shoots',include_queue=True))
            def act(action, page, **extra):
                return org.mutate(action,dict(job=job,revision=org.state().get('revision',0),
                                  session=page['session'],key=page['key'],**extra))
            before = org.sets()
            first = load()
            page = load_page(org,dict(job=job,session=first['session'],offset=first['total']-1))
            self.assertIn('Similar outfit details',page['source_reason'])
            members = [i['id'] for i in page['photos']]
            self.assertEqual(set(members),set(ids[6:12]))
            self.assertEqual(before,org.sets())
            result = act('approve_likely',page,ids=members,target='',name='Combined')
            self.assertEqual(org.sets()[result['state']['undo']['id']]['members'],members)
            act('undo',page)
            self.assertEqual(before,org.sets())
            act('dismiss_likely',dict(load(),key=page['key']))
            self.assertNotIn(page['key'],[r['key'] for r in load()['queue']])

    def test_large_post_keeps_outfits_separate_and_respects_exclusions(self):
        from test_auto_sets import descriptor
        from likely_sets import proposal_key
        post = 'forum:mix'
        index = SourceIndex(self.items,self.posts)
        index.orders[post].extend(['missing']*100)
        ids = [str(i) for i in range(12)]
        families = {i:{i} for i in ids}
        families['6'].add('0')
        self.items['7']['existing_sets'] = ['placed']
        self.items['8']['media_type'] = 'video'
        self.items['9']['quarantine_only'] = True
        vectors = {i:descriptor(int(i)%2,0,0) for i in ids}
        vectors['10'][0] = np.nan
        def run(mixed=set(),dismissed=set()):
            return recover(self.items,vectors,index,families,mixed,dismissed,{'11'})
        rows = run()
        self.assertEqual([r['members'] for r in rows],[['0','2','4'],['1','3','5']])
        self.assertEqual(run(), rows)
        self.assertFalse(run({post}))
        self.assertEqual(run(dismissed={proposal_key(self.items,['0','4'],None)}),rows[1:])
        self.assertEqual(run(dismissed={rows[0]['key']}),rows[1:])

    def test_batch_does_not_mix_pairs_and_recovered_groups(self):
        import post_pairs, post_filmstrip
        rows = [dict(members=list(g),rule_version=rule,check_individually=False)
                for g,rule in [('ab',post_pairs.PAIR),('cde',RECOVERY)]]
        batches = post_filmstrip.batches(rows)
        self.assertEqual([[r['number'] for r in b] for b in batches.values()],[[1],[2]])

    def test_same_setting_outfit_change_requires_review_but_removed_layer_does_not(self):
        from unittest.mock import patch
        from suggested_shoots import outfit_warning
        from test_auto_sets import descriptor
        vectors={'a':descriptor(0),'b':descriptor(0),'c':descriptor(1,0,0)}
        present={'state':'present'}
        for state,expected in [('present',True),('limited',False),('uncertain',False)]:
            with patch('suggested_shoots.clothing.classify',return_value=[present,present,{'state':state}]):
                self.assertEqual(outfit_warning('abc',vectors),expected)

    def test_only_complete_visible_groups_get_a_shortcut(self):
        from organizer_likely_sets import related_fragments
        current=dict(members=['a','b'])
        rows=[current,dict(members=['c','d']),dict(members=['e','f'],check_individually=True),
              dict(members=['g','h'],parent_group='prior'),dict(members=['j','k'])]
        self.assertEqual(related_fragments(rows,current,list('abcdefghj')),[dict(number=2,ids=['c','d'])])
        self.assertFalse(related_fragments(rows,current,['c','e','f']))

    def setUp(self):
        self.items = {}
        self.vectors = {}
        self.posts = {}
        for i in range(36):
            key = str(i)
            post = 'forum:mix' if i < 12 else 'folder'
            info = dict(key=post, kind='forum' if i < 12 else 'folder', path=key+'.jpg', position=[i+1])
            self.posts.setdefault(post, {'ids': [], 'kind': info['kind']})['ids'].append(key)
            self.items[key] = dict(path=info['path'], sha=key, origins=[info], sources={post:info})
            x = np.zeros((3, 768), np.float32)
            x[:, i//6] = np.sqrt(WEIGHTS)
            self.vectors[key] = x.ravel()

    def groups(self, mixed=(), dismissed=(), excluded=()):
        return suggestions(self.items, self.vectors, set(self.items)-set(excluded),
                           set(mixed), set(dismissed), SourceIndex(self.items, self.posts))

    def test_mixed_upload_and_missing_sources(self):
        rows = self.groups()
        self.assertEqual(len(rows), 6)
        for row in rows:
            self.assertEqual(len({int(i)//6 for i in row['members']}), 1)
        self.assertEqual(len(self.groups(mixed=['forum:mix'])), 4)
        self.assertEqual(len(self.groups(dismissed=[rows[0]['key']])), 5)
        self.assertEqual(self.groups(), rows)

    def test_holds_and_aliases(self):
        self.items['0']['existing_sets'] = ['saved']
        self.items['1']['quarantine_only'] = True
        self.items['2']['media_type'] = 'video'
        self.items['7']['copies'] = [dict(sha='6')]
        self.vectors['13'][0] = np.nan
        rows = self.groups(excluded=['8'])
        ids = [i for row in rows for i in row['members']]
        self.assertFalse(set(ids) & {'0','1','2','8','13'})
        self.assertEqual(len(set(ids)&{'6','7'}), 1)
        self.assertEqual(len(set(ids)),len(ids))

    def test_split_post_review(self):
        ids = ['0', '1', '2']
        self.assertFalse(needs_review(ids, dict(zip(ids, (1, 2, 4))), self.vectors))
        self.assertTrue(needs_review(ids, dict(zip(ids, (1, 2, 5))), self.vectors))
        # A setting switch can hide behind intermediate photos with similar backgrounds.
        for i in range(6):
            angle = i * np.pi / 10
            self.vectors[str(i)].reshape(3, -1)[2, :2] = np.sqrt(WEIGHTS[2]) * np.array(
                [np.cos(angle), np.sin(angle)])
        rows = self.groups()
        flagged = [row for row in rows if row['check_individually']]
        self.assertEqual(flagged, [rows[-1]])
        self.assertEqual(set(flagged[0]['members']), set(map(str, range(6))))
        self.assertFalse(any(row['check_individually'] for row in self.groups(excluded=map(str, range(6, 12)))))

    def test_disposable_organizer(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,bulk,org,ids = fixture(directory)
            job = bulk.current['id']
            def load():
                return load_page(org,dict(job=job,breadth='shoots',include_queue=True))
            def act(action, **options):
                return org.mutate(action,dict(job=job,revision=org.state().get('revision',0),**options))
            before = org.sets()
            page = load()
            self.assertFalse(page['check_individually'])
            self.assertGreater(page['total'],0)
            self.assertEqual(before,org.sets())
            members=[i['id'] for i in page['photos']]
            self.assertFalse(set(members)&set(ids[:2]))
            params=dict(session=page['session'],key=page['key'])
            result=act('approve_likely',**params,ids=members[:2],name='Selected photos',
                       target='',separate=True,keep_remaining=True)
            self.assertEqual(org.sets()[result['state']['undo']['id']]['members'],members[:2])
            self.assertEqual({i['id'] for i in load()['photos']},set(members[2:]))
            with self.assertRaises(ValueError):
                act('approve_likely',**params,ids=members,target='',name='Replayed')
            act('undo')
            self.assertEqual(org.sets(),before)
            page=load()
            act('dismiss_likely',session=page['session'],key=page['key'])
            self.assertNotIn(page['key'],[r['key'] for r in load()['queue']])
            self.assertEqual(org.sets(),before)

    def test_folders_without_source_posts(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,bulk,org,ids=fixture(directory)
            for row in bulk.current['source_catalog'].values():
                for origin in row['sources'].values():
                    origin['kind']='folder'
            bulk.persist()
            org.bound=None
            job=bulk.current['id']
            page=load_page(org,dict(job=job,breadth='shoots',include_queue=True))
            self.assertTrue(page['total'])
            self.assertEqual(page['source_posts'],[])
            self.assertIn('Visual match only',page['source_reason'])
            members=[i['id'] for i in page['photos']]
            result=org.mutate('approve_likely',dict(job=job,revision=org.state().get('revision',0),
                session=page['session'],key=page['key'],ids=members,target='',name='Offline review'))
            self.assertEqual(org.sets()[result['state']['undo']['id']]['members'],members)
