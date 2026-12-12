import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from likely_shoots import ShootFinder, eligible_additions
from organizer_finish_shoot import SourceIndex
from organizer_likely_sets import load_page
from set_matching import WEIGHTS
from test_likely_sets import add_post_extra, split_source_posts
from test_organizer import fixture


def add_completion_photos(bulk, ids):
    catalog = bulk.current['source_catalog']
    post = 'post:3'
    for n, ident in enumerate(ids[12:15]):
        origin = catalog[ident]['sources'][post]
        origin['original_path'] = f'76394705_{n+1:02d}.jpg'
        catalog[ident]['origins'] = [dict(origin)]
    source = {post:dict(catalog[ids[12]]['sources'][post])}
    source[post].pop('original_path')
    extras = [add_post_extra(bulk, f'76394705_{n+4:02d}', source, (30, 110+n*15, 63))
              for n in range(3)]
    other = {'key':'forum:repost','kind':'forum','label':'Studio repost'}
    for n, ident in enumerate((ids[12], ids[13])):
        origin = dict(other, path=f'repost_{n*2+1}.jpg')
        catalog[ident]['sources'][other['key']] = origin
        catalog[ident]['origins'].append(origin)
    gap = add_post_extra(bulk, 'repost_2', {other['key']:other}, (47, 97, 70))
    return extras, gap


class LikelyShootTests(unittest.TestCase):
    def test_outfit_limits_competing_sets_without_promoting_dismissed_matches(self):
        with tempfile.TemporaryDirectory() as folder:
            _, _, org, ids = fixture(folder)
            finder = ShootFinder(org.catalog, org.vector_by_id, org.matrix, org.vector_ids,
                                 SourceIndex(org.catalog, org.posts), set(), {ids[5]})
            groups = {i:dict(saved=True, members=[ids[n]]) for n,i in enumerate('abc')}
            rows = finder.started_sets(groups, set(), set(), {}, outfit=True)
            self.assertEqual([row['target'] for row in rows], ['a','b'])
            rows = finder.started_sets(groups, set(), set(), {'a':{ids[5]}}, outfit=True)
            self.assertEqual([row['target'] for row in rows], ['b'])

    def test_library_set_across_sources_and_outfit_only_proposals(self):
        with tempfile.TemporaryDirectory() as folder:
            _, bulk, org, ids = fixture(folder)
            for i, kind in enumerate(['folder','folder','twitter','gallery','picazor','folder','library']):
                item = bulk.current['source_catalog'][ids[i]]
                key = kind + str(i)
                source = dict(key=key, kind=kind, label=key, path=item['path'])
                item.update(sources={key:source}, origins=[source])
            org.bound = None
            org.bind()
            job = bulk.current['id']
            # A loose Library photo has the same outfit but a different scene.
            v = org.vector_by_id[ids[6]].copy()
            v[:768] = org.vector_by_id[ids[0]][:768]
            org.vector_by_id[ids[6]] = org.matrix[org.vector_ids.index(ids[6])] = v
            original = org.sets()
            normal = load_page(org, dict(job=job, breadth='started'))
            self.assertEqual(normal['destination'], 'library:existing')
            self.assertEqual({p['id'] for p in normal['photos']}, set(ids[2:6]))
            body = dict(job=job, breadth='started', suggestion_mode='outfit')
            page = load_page(org, body)
            self.assertEqual({p['id'] for p in page['photos']}, set(ids[2:7]))
            self.assertTrue(page['visual_only'])
            self.assertTrue(all(p['reason']=='Similar outfit' for p in page['photos']))
            self.assertEqual(org.sets(), original)
            self.assertIn(ids[6], {p['id'] for p in org.related(dict(body, ids=ids[:2]))['images']})
            self.assertNotIn(ids[6], {p['id'] for p in org.related(dict(ids=ids[:2]))['images']})
            org.mutate('approve_likely', dict(job=job, session=page['session'], key=page['key'],
                       target=page['destination'], revision=org.state()['revision'], ids=[ids[6]], keep_remaining=True))
            self.assertEqual(org.sets()['library:existing']['members'], [*ids[:2],ids[6]])
            org.mutate('undo',dict(job=job, revision=org.state()['revision']))
            self.assertEqual(org.sets(), original)

    def test_saved_set_additions_keep_the_destination_across_partial_approval_and_undo(self):
        with tempfile.TemporaryDirectory() as folder:
            _, bulk, org, ids = fixture(folder)
            split_source_posts(bulk, ids)
            extras, gap = add_completion_photos(bulk, ids)
            org.bound=None
            org.bind()
            job=bulk.current['id']
            org.mutate('save',dict(job=job,revision=0,name='Studio Run',ids=ids[12:15]))
            target=next(g['id'] for g in org.sets().values() if g['name']=='Studio Run')
            page=load_page(org,dict(job=job,breadth='started',include_queue=True))
            self.assertEqual([row['name'] for row in page['queue']],['Studio Run','Existing shoot'])
            self.assertEqual(page['queue'][0]['key'],page['key'])
            self.assertEqual(page['destination'],target)
            offered={p['id']:p for p in page['photos']}
            self.assertTrue(set(extras+[gap]).issubset(offered))
            self.assertEqual(offered[gap]['reason'],'Between two group photos')
            check=dict(job=job,session=page['session'],key=page['key'],target=target)
            opened=load_page(org,dict(check,source_post='forum:repost',post_context=True,focus_id=gap,hide_assigned=True))
            self.assertEqual([p['id'] for p in opened['photos']],[gap])
            self.assertEqual(opened['photos'][0]['source_position'],2)
            self.assertEqual(opened['hidden_assigned'],2)
            before=org.sets()
            result=org.mutate('approve_likely',dict(check,revision=org.state()['revision'],ids=[gap],keep_remaining=True))
            self.assertEqual(org.sets()[target]['members'],ids[12:15]+[gap])
            remaining=load_page(org,dict(job=job,session=page['session'],offset=result['likely_result']['offset']))
            self.assertEqual(remaining['destination'],target)
            self.assertNotIn(gap,[p['id'] for p in remaining['photos']])
            self.assertNotIn(gap,[p['id'] for p in load_page(org,dict(job=job,breadth='started'))['photos']])
            org.mutate('undo',dict(job=job,revision=org.state()['revision']))
            self.assertEqual(org.sets(),before)

    def test_finished_additions_are_per_photo_and_set_and_undoable(self):
        with tempfile.TemporaryDirectory() as folder:
            _, bulk, org, ids = fixture(folder)
            split_source_posts(bulk, ids)
            extras, gap = add_completion_photos(bulk, ids)
            org.bound = None
            org.bind()
            job = bulk.current['id']

            def mutate(action, **fields):
                return org.mutate(action, dict(fields, job=job, revision=org.state()['revision']))

            def review():
                return load_page(org, dict(job=job, breadth='started', include_queue=True))

            mutate('save', name='Studio Run', ids=ids[12:15])
            original = review()
            target = original['destination']
            fields = dict(target=target, session=original['session'], key=original['key'],
                          finish_additions=True, keep_remaining=True)
            mutate('approve_likely', ids=[gap], **fields)
            self.assertEqual(org.sets()[target]['members'], ids[12:15] + [gap])
            self.assertEqual([r['name'] for r in review()['queue']], ['Existing shoot'])
            mutate('undo')
            restored = review()
            self.assertEqual({p['id'] for p in restored['photos']}, {p['id'] for p in original['photos']})
            fields.update(session=restored['session'], key=restored['key'])
            mutate('dismiss_likely', ids=[], **fields)
            self.assertEqual(org.sets()[target]['members'], ids[12:15])
            self.assertEqual([r['name'] for r in review()['queue']], ['Existing shoot'])

            # A newly discovered candidate can reopen this Set. Old suggestions
            # from the same upload are still available to another saved Set.
            source = {'post:3':dict(bulk.current['source_catalog'][ids[12]]['sources']['post:3'])}
            source['post:3'].pop('original_path')
            fresh = add_post_extra(bulk, '76394705_17', source, (31, 28, 98))
            org.bound = None
            org.bind()
            updated = review()
            self.assertEqual([p['id'] for p in updated['photos']], [fresh])
            mutate('save', name='Second Run', ids=extras[:2])
            updated = review()
            for offset in range(updated['total']):
                row = load_page(org, dict(job=job, session=updated['session'], offset=offset))
                offered = {p['id'] for p in row['photos']}
                if row['destination'] == target:
                    self.assertEqual(offered, {fresh})
                elif row['destination'] == 'library:existing':
                    self.assertEqual(offered, set(ids[2:6]))
                else:
                    self.assertIn(extras[2], offered)
            self.assertEqual({entry['name'] for entry in updated['queue']}, {'Studio Run', 'Second Run', 'Existing shoot'})

    def test_saved_held_shoot_keeps_its_review_status_when_approving_an_addition(self):
        with tempfile.TemporaryDirectory() as folder:
            _,bulk,org,ids=fixture(folder)
            split_source_posts(bulk,ids)
            _,gap=add_completion_photos(bulk,ids)
            org.bound=None
            org.bind()
            job=bulk.current['id']
            org.mutate('save',dict(job=job,revision=0,name='Review Run',ids=ids[12:15],hold_for_review=True))
            row=load_page(org,dict(job=job,breadth='started'))
            org.mutate('approve_likely',dict(job=job,revision=org.state()['revision'],session=row['session'],
                       key=row['key'],target=row['destination'],ids=[gap],keep_remaining=True))
            group=org.sets()[row['destination']]
            self.assertTrue(group['under_review'])
            self.assertEqual(group['members'],ids[12:15]+[gap])

    def test_additions_respect_saved_copy_choices_and_queued_individuals(self):
        ids = ('member', 'keeper', 'elsewhere', 'intentional', 'queued', 'alias', 'unrelated')
        catalog = {i:{'sha':i} for i in ids}
        catalog['alias']['copies'] = [{'sha':'queued'}]
        catalog['unrelated']['sha'] = 'free'
        placement = {'owner':'girl','library_id':'lib','instance':'local','digests_by_id':{'lib-photo':'keeper'},
                     'set_ids_by_sha':{'keeper':{'other'},'free':set()}}
        choice = {'library_id':'lib','library_instance':'local','action':'keep','target':'lib-photo','target_sha':'keeper'}
        state = {'duplicate_choices':{'elsewhere':dict(choice,source_sha='elsewhere'),
                                      'intentional':dict(choice,action='separate',source_sha='intentional')}}
        organizer = SimpleNamespace(catalog=catalog,library_placement=placement,
                                    individual_imports=lambda:[{'id':'queued'}])
        free = eligible_additions(organizer,state,set(ids),{'group':{'members':['member']}})
        self.assertEqual(free,{'intentional','unrelated'})

    def test_source_additions_checked_once_across_posts_and_undo(self):
        with tempfile.TemporaryDirectory() as folder:
            engine, bulk, org, ids = fixture(folder)
            split_source_posts(bulk, ids)
            extras, gap = add_completion_photos(bulk, ids)
            org.bound = None
            org.bind()
            body = {'job':bulk.current['id']}
            page = load_page(org, body)
            for offset in range(page['total']):
                page = load_page(org, dict(body,session=page['session'],offset=offset))
                if ids[12] in {p['id'] for p in page['photos']}:
                    break
            offered = {p['id']:p for source in page['additions'] for p in source['photos']}
            self.assertTrue(all(offered[i]['reason'].startswith('Same upload as #') for i in extras))
            self.assertEqual(offered[gap]['reason'], 'Between two group photos')
            signed = dict(body,session=page['session'],key=page['key'])
            post = load_page(org,dict(signed,source_post='forum:repost',post_context=True,focus_id=gap))
            self.assertEqual(post['focus_id'],gap)
            selected = [p['id'] for p in page['photos']] + [extras[0],gap]
            before = org.sets()
            org.mutate('approve_likely',dict(signed,revision=org.state().get('revision',0),ids=selected,
                                             target='',name='Studio shoot',keep_remaining=True))
            group = next(g for g in org.sets().values() if g['name']=='Studio Shoot')
            self.assertEqual(set(group['members']),set(selected))
            with org.db() as db:
                event = json.loads(db.execute("SELECT payload FROM tracking_events WHERE kind='decision.approved_likely_group'").fetchone()[0])
            self.assertEqual(event['addition_evidence'][gap]['post'],'forum:repost')
            self.assertEqual(event['addition_evidence'][extras[0]]['upload_id'],'76394705')
            self.assertEqual(set(event['manual_post_additions']),{extras[0],gap})
            org.mutate('undo',dict(body,revision=org.state()['revision']))
            self.assertEqual(org.sets(),before)

    def test_single_post_stretch_inside_large_mixed_archive(self):
        # Positions around a coherent run belong to other shoots. No global visual scan needed.
        items, vectors = {}, {}
        post = 'archive'
        vector = np.zeros((3,768),np.float32)
        vector[:,0] = np.sqrt(WEIGHTS)
        members = [str(n) for n in range(1500,1540)]
        for n in range(3000):
            ident = str(n)
            origin = dict(key=post,kind='forum',path=f'{n:04d}.jpg')
            items[ident] = dict(id=ident,sha=ident,path=origin['path'],sources={post:origin},origins=[origin])
            if ident in members:
                vectors[ident] = vector.ravel()
        source = SourceIndex(items,{post:{'kind':'forum','ids':list(items)}})
        finder = ShootFinder(items,vectors,[],[],source,set(),set(items))
        rows = finder.missed_groups([],{},set(),set(),{})
        self.assertEqual([r['members'] for r in rows],[members])
        self.assertEqual(finder.missed_groups([],{},set(),{rows[0]['key']},{}),[])
        self.assertEqual(finder.missed_groups(rows,{},set(),set(),{}),[])
        finder.free.difference_update(members[:2])
        groups = {'saved':{'members':members[:2]}}
        partial = finder.missed_groups([],groups,set(),set(),{'saved':{members[5]}},partial=True)
        self.assertEqual(partial[0]['target'],'saved')
        self.assertEqual(set(partial[0]['members']), set(members[2:])-{members[5]})
        ignored = ShootFinder(items,vectors,[],[],source,{post},set(items))
        self.assertEqual(ignored.missed_groups([],{},set(),set(),{}),[])
