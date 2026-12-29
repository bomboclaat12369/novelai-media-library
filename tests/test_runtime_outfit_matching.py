"""Focused cache, scope and metadata-safety checks; no model/network required."""
import base64
import copy
import importlib.util
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import test_runtime_stability as fixtures

@unittest.skipUnless(importlib.util.find_spec('numpy'), 'Optional matching dependencies required')
class OutfitTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        self.np=np
        self.temp=tempfile.TemporaryDirectory();self.store=fixtures.RUNTIME['LibraryStore'](Path(self.temp.name))
        self.owner=self.store.add_character('Nikki');self.other=self.store.add_character('Other')
        self.a=self.store.import_bytes(b'first', 'a.jpg', self.owner['id'], [], {}, 'image/jpeg')[0]
        self.b=self.store.import_bytes(b'second', 'b.jpg', self.owner['id'], [], {}, 'image/jpeg')[0]
        self.group=self.store.create_set(self.owner['id'],'Blue',[self.a['id']],preserve_placement=True)
        self.second=self.store.create_set(self.owner['id'],'White',[self.b['id']],preserve_placement=True)
        self.store.create_set(self.other['id'],'Other character',[])
        self.m=self.store.outfit_matcher;self.calls=0
        self.m._prepare=self.prepare;self.m._encode=self.encode
    def prepare(self,ident):
        self.m.cache.mkdir(exist_ok=True);self.m.np=self.np
    def encode(self,source,angle=0):
        self.calls+=1
        b=source.read() if hasattr(source,'read') else Path(source).read_bytes()
        v=self.np.zeros(768,dtype=self.np.float32);v[0 if b==b'first' else 1]=1
        return v
    def tearDown(self):
        if self.m.thread:self.m.thread.join(10)
        if self.store._thumbnail_worker:
            self.store._thumbnail_queue.put(None);self.store._thumbnail_worker.join(5)
        self.temp.cleanup()
    def run_search(self,**query):
        job=self.m.start({'character_id':self.owner['id'],**query});self.m.thread.join(10)
        result=self.m.status(job['id']);self.assertFalse(result['running']);self.assertNotIn('error',result);return result
    def test_reverse_set_search_and_multiple_examples(self):
        self.add_ungrouped()
        job=self.m.start({'character_id':self.owner['id'],'target_set_id':self.second['id']},scan=True)
        self.m.thread.join(10);result=self.m.status(job['id'])
        self.assertNotIn('error',result)
        self.assertEqual(len(result['scan_results']),3)
        self.assertTrue(all([r['set_id'] for r in row['results']]==[self.second['id']] for row in result['scan_results']))
        combined=self.run_search(media_id=self.a['id'],example_media_ids=[self.b['id']])
        self.assertEqual(len(combined['results']),2)
        self.assertTrue(all(0<=row['score']<=1 for row in combined['results']))
        with self.assertRaisesRegex(ValueError,'five examples'):
            self.m.start({'character_id':self.owner['id'],'media_id':self.a['id'],'example_media_ids':[self.b['id']]*5})

    def test_target_scan_higher_score_is_context_only(self):
        self.add_ungrouped()
        def encode(source,angle=0):
            raw=Path(source).read_bytes()
            score={b'first':1., b'second':.95, b'ungrouped review':.982, b'ungrouped purgatory':.95}.get(raw,.95)
            v=self.np.zeros(768,self.np.float32)
            v[0],v[1]=score,(1-score**2)**.5
            return v
        self.m._encode=encode
        def run():
            job=self.m.start(dict(character_id=self.owner['id'],target_set_id=self.group['id']),scan=True)
            self.m.thread.join(10)
            result=self.m.status(job['id'])
            self.assertFalse(result['running'])
            self.assertNotIn('error',result)
            for row in result['scan_results']:
                self.assertTrue(row['stronger'])
                self.assertEqual([r['set_id'] for r in row['results']],[self.group['id']])
                self.assertNotIn(self.second['id'],str(row))
            return result
        def hints(result):
            return {r['media_id'] for r in result['scan_results'] if r.get('higher_elsewhere')}
        with patch.object(self.m, '_rank_sets', wraps=self.m._rank_sets) as rank:
            first=run()
        self.assertEqual(rank.call_count,3)
        for call in rank.call_args_list:
            self.assertEqual(set(call.args[1]),{self.a['id']})
        self.assertEqual(hints(first),{self.main['id'],self.purgatory['id']})
        self.assertEqual(run()['new_images'],0)
        with self.assertRaisesRegex(ValueError,'no longer available'):
            self.m.assign_scan(dict(job_id=first['id'],media_id=self.main['id'],set_id=self.second['id']))
        self.second['in_purgatory']=True
        self.store.save()
        self.assertFalse(hints(self.m.status(first['id'])))
        self.assertFalse(hints(run()))
        self.second['in_purgatory']=False
        self.group['media_ids'].append(self.b['id'])
        self.assertFalse(hints(run()))
        self.group['media_ids'].remove(self.b['id'])
        (self.store.root/self.review['stored_rel']).unlink()
        partial=run()
        self.assertTrue(partial['issues'])
        self.assertFalse(hints(partial))

    def test_scan_return_exact_scope_revision_and_eviction(self):
        self.add_ungrouped()
        prefs=self.store.matching_preferences(self.owner['id'])
        body=dict(character_id=self.owner['id'], matching_mode=prefs['mode'],
                  target_set_id=self.group['id'], scan_instance=prefs['scan_return_v1'], scan_number=7)
        start=self.m.start(body, scan=True)
        self.m.thread.join(10)
        calls=self.calls
        self.assertEqual(self.m.resume_scan(body),self.m.status(start['id']))
        self.assertEqual(calls,self.calls)
        for edit in [dict(character_id=self.other['id']),dict(target_set_id=''),
                     dict(target_set_id=self.second['id']),dict(matching_mode='photoshoot'),
                     dict(scan_number=8),dict(scan_instance='stale')]:
            with self.assertRaises(ValueError):
                self.m.resume_scan(dict(body,**edit))
        with self.assertRaises(ValueError):
            self.m.start(body,scan=True)
        with self.assertRaises(ValueError):
            type(self.store)(self.store.root).outfit_matcher.resume_scan(body)
        for n in range(8):
            self.m.start(dict(body,scan_number=n+10),scan=True)
            self.m.thread.join(10)
        self.assertEqual((len(self.m.jobs),len(self.m.scan_returns)),(8,8))
        with self.assertRaises(ValueError):
            self.m.resume_scan(body)
        newest=dict(body,scan_number=17)
        self.assertTrue(self.m.resume_scan(newest)['scan_results'])
        self.store.update_set(self.group['id'],name='New title')
        with self.assertRaises(ValueError):
            self.m.resume_scan(newest)

    def test_scan_return_after_own_addition_and_undo_only(self):
        self.add_ungrouped()
        body=dict(character_id=self.owner['id'],matching_mode='outfit',
                  scan_instance=self.m.scan_instance,scan_number=8)
        job=self.m.start(body,scan=True)
        self.m.thread.join(10)
        assignment=dict(job_id=job['id'],media_id=self.main['id'],set_id=self.group['id'])
        for held in (False,True):
            saved=self.m.assign_scan(assignment,under_review=held)
            current=self.m.resume_scan(body)
            self.assertEqual(current['assigned_ids'],[self.main['id']])
            self.assertEqual(current['last_addition'],saved['last_addition'])
            self.store.undo_last(current['last_addition']['id'])
            self.assertFalse(self.m.resume_scan(body)['assigned_ids'])
        self.store.set_favorite(self.review['id'],True)
        self.m.assign_scan(assignment)
        with self.assertRaises(ValueError):
            self.m.resume_scan(body)

    def test_saved_and_draft_cache_no_library_changes(self):
        before=self.store.db_path.read_bytes()
        result=self.run_search(media_id=self.a['id']);self.assertEqual(result['results'][0]['set_id'],self.group['id'])
        self.assertEqual(len(result['results']),2);calls=self.calls
        warm=self.run_search(media_id=self.a['id']);self.assertEqual(self.calls,calls)
        self.assertEqual(warm['cached_images'],2);self.assertEqual(warm['new_images'],0)
        self.m.vector_cache.clear()
        self.run_search(media_id=self.a['id']);self.assertEqual(self.calls,calls)
        self.run_search(image_base64=base64.b64encode(b'first').decode());self.assertEqual(self.calls,calls+3)
        self.assertEqual(before,self.store.db_path.read_bytes())
        self.assertEqual((self.store.root/self.a['stored_rel']).read_bytes(),b'first')
        (self.store.root/self.a['stored_rel']).write_bytes(b'changed image')
        self.run_search(media_id=self.a['id']);self.assertEqual(self.calls,calls+6)
        with self.assertRaisesRegex(ValueError,'this character'):
            self.m.start({'character_id':self.other['id'],'media_id':self.a['id']})
    def test_membership_refresh_missing_original_and_stale_search(self):
        self.run_search(media_id=self.a['id'])
        self.store.update_set(self.group['id'],name='Renamed')
        (self.store.root/self.b['stored_rel']).unlink()
        result=self.run_search(media_id=self.a['id'])
        self.assertEqual(result['results'][0]['name'],'Renamed');self.assertEqual(len(result['issues']),1)
        self.assertEqual(result['unsearchable_sets'],1)
        original=self.m._prepare
        def changing(ident):original(ident);self.store.update_set(self.group['id'],name='Later')
        self.m._prepare=changing
        job=self.m.start({'character_id':self.owner['id'],'media_id':self.a['id']});self.m.thread.join(10)
        self.assertIn('Set images changed',self.m.status(job['id'])['error'])

    def test_sideways_query_uses_cached_orientation(self):
        original=self.m._encode
        def rotated(source,angle=0):
            data=source.read() if hasattr(source,'read') else Path(source).read_bytes()
            if data==b'sideways':
                self.calls+=1
                v=self.np.zeros(768,dtype=self.np.float32);v[0 if angle==90 else 2]=1
                return v
            return original(source,angle)
        self.m._encode=rotated
        body={'image_base64':base64.b64encode(b'sideways').decode()}
        result=self.run_search(**body)
        self.assertEqual(result['results'][0]['set_id'],self.group['id'])
        self.assertEqual(result['results'][0]['score'],1)
        calls=self.calls
        self.run_search(**body);self.assertEqual(self.calls,calls)

    def scan(self):
        job=self.m.start({'character_id':self.owner['id']},scan=True);self.m.thread.join(10)
        result=self.m.status(job['id']);self.assertFalse(result['running']);self.assertNotIn('error',result);return result

    def add_ungrouped(self):
        self.main=self.store.import_bytes(b'ungrouped main','main.jpg',self.owner['id'],[],{},'image/jpeg')[0]
        self.review=self.store.import_bytes(b'ungrouped review','review.jpg',self.owner['id'],[],{},'image/jpeg')[0];self.review['in_review']=True
        self.purgatory=self.store.import_bytes(b'ungrouped purgatory','purgatory.jpg',self.owner['id'],[],{},'image/jpeg')[0];self.purgatory['in_purgatory']=True
        self.foreign=self.store.import_bytes(b'other owner','foreign.jpg',self.other['id'],[],{},'image/jpeg')[0]
        self.video=self.store.import_bytes(b'video','test.mp4',self.owner['id'],[],{},'video/mp4')[0]
        self.store.save()

    def test_individual_scope_and_explicit_creation(self):
        self.add_ungrouped();before=self.store.db_path.read_bytes()
        result=self.run_search(media_id=self.main['id'])
        self.assertEqual({r['media_id'] for r in result['individual_results']},{self.review['id'],self.purgatory['id']})
        self.assertEqual(before,self.store.db_path.read_bytes())
        item=self.m.create_from_matches({'job_id':result['id'],'media_ids':[self.purgatory['id']],'query_media_id':self.main['id'],'name':'Matching outfit'})
        self.assertEqual(set(item['media_ids']),{self.purgatory['id'],self.main['id']})
        self.assertFalse(self.purgatory['in_purgatory']);self.assertFalse(self.purgatory['in_all'])
        self.assertEqual(self.group['media_ids'],[self.a['id']])
        with self.assertRaisesRegex(ValueError,'already belongs'):
            self.m.create_from_matches({'job_id':result['id'],'media_ids':[self.purgatory['id']],'name':'Again'})

    def test_held_scan_and_individual_suggestions_keep_review_and_regular_sets_separate(self):
        self.add_ungrouped()
        scan = self.scan()
        search = self.run_search(media_id=self.main['id'])
        assignment = {'job_id':scan['id'], 'media_id':self.purgatory['id'], 'set_id':self.second['id']}
        held = self.m.assign_scan(assignment, under_review=True)
        self.assertTrue(held['under_review'])
        self.assertEqual(self.second['media_ids'], [self.b['id']])
        self.assertTrue(self.purgatory['in_purgatory'])
        with self.assertRaises(ValueError):
            self.m.assign_scan(assignment)
        group = self.m.create_from_matches({'job_id':search['id'], 'media_ids':[self.review['id']],
            'query_media_id':self.main['id'], 'name':'New shoot'}, under_review=True)
        self.assertEqual(set(group['media_ids']), {self.main['id'], self.review['id']})
        self.assertTrue(self.review['in_review'])
        self.assertNotIn(group['id'], [s['id'] for s in self.store.public_library()['sets']])
        self.assertFalse(self.scan()['scan_results'])

    def test_scan_examples_vary_only_for_a_close_burst_with_another_supported_view(self):
        group = dict(id='g',name='Example',media_ids=list('abcde'))
        scores = dict(zip('abcde',(.99,.98,.97,.91,.65)))
        vectors = dict(zip('abcde',self.np.eye(5)))
        display = lambda: self.m._rank_sets([group],scores,vectors)[0]['matches']
        self.assertEqual(display(), list('abc'))  # Score gap alone is insufficient.
        vectors['b'] = vectors['c'] = vectors['a']
        self.assertEqual(display(), list('abd'))
        self.assertEqual(self.m._rank_sets([group],scores)[0]['matches'], list('abc'))
        for fourth in (.97,.66):  # Tied alternative, or a distant tail.
            scores['d'] = fourth
            self.assertEqual(display(), self.m._rank_sets([group],scores)[0]['matches'])
        scores['d'] = .91
        group['media_ids'].pop()
        self.assertEqual(display(), list('abc'))

    def test_scan_validates_displayed_fourth_view_and_preserves_top_five_and_cache(self):
        self.store._queue_image_thumbnail = lambda *args: None
        def add(key):
            return self.store.import_bytes(key,key.decode()+'.jpg',self.owner['id'],[],{},'image/jpeg')[0]
        items = [add(key) for key in (b'one',b'two',b'three',b'four',b'five')]
        group = self.store.create_set(self.owner['id'],'Burst',[m['id'] for m in items])
        for i in range(4):
            self.store.create_set(self.owner['id'],str(i),[add(str(i).encode())['id']])
        query = add(b'query')
        levels = dict(zip((b'one',b'two',b'three',b'four',b'five',b'query'),(.99,.98,.97,.91,.65,1.)))
        def encode(path,angle=0):
            self.calls+=1
            x=levels.get(Path(path).read_bytes(),0.)
            v=self.np.zeros(768,dtype=self.np.float32)
            v[0]=x;v[1]=(1-x*x)**.5
            return v
        self.m._encode=encode
        scan=self.scan(); row=scan['scan_results'][0]
        results=row['results']
        self.assertEqual(len(results),5)
        self.assertEqual(results[0]['matches'],[items[i]['id'] for i in (0,1,3)])
        self.assertEqual(results[0]['image_count'],5)
        calls=self.calls
        self.assertEqual(self.scan()['scan_results'],[row])
        self.assertEqual(self.calls,calls)
        search=self.run_search(media_id=query['id'])
        self.assertEqual(len(search['results']),7)
        self.assertEqual([(g['set_id'],g['score']) for g in results],
                         [(g['set_id'],g['score']) for g in search['results'][:5]])
        self.assertEqual(search['results'][0]['matches'],[m['id'] for m in items[:3]])
        (self.store.root/items[3]['stored_rel']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.m.assign_scan(dict(job_id=scan['id'],media_id=query['id'],set_id=group['id']))
        self.assertNotIn(query['id'],group['media_ids'])

    def test_scan_scope_cache_manual_assignment_and_stale_guard(self):
        self.add_ungrouped();before=self.store.db_path.read_bytes();result=self.scan()
        self.assertEqual({r['media_id'] for r in result['scan_results']},{self.main['id'],self.review['id'],self.purgatory['id']})
        self.assertEqual(before,self.store.db_path.read_bytes());calls=self.calls
        self.scan();self.assertEqual(self.calls,calls)
        self.m.assign_scan({'job_id':result['id'],'media_id':self.purgatory['id'],'set_id':self.second['id']})
        self.assertIn(self.purgatory['id'],self.second['media_ids']);self.assertFalse(self.purgatory['in_purgatory'])
        self.assertEqual(self.m.status(result['id'])['assigned_ids'],[self.purgatory['id']])
        with self.assertRaisesRegex(ValueError,'already belongs'):
            self.m.assign_scan({'job_id':result['id'],'media_id':self.purgatory['id'],'set_id':self.group['id']})
        self.store.update_set(self.group['id'],add_media_ids=[self.main['id']])
        with self.assertRaisesRegex(ValueError,'already belongs'):
            self.m.assign_scan({'job_id':result['id'],'media_id':self.main['id'],'set_id':self.second['id']})
        (self.store.root/self.review['stored_rel']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.m.assign_scan({'job_id':result['id'],'media_id':self.review['id'],'set_id':self.second['id']})

    def test_scan_undo_exact_placement_reviewed_and_reopen(self):
        self.add_ungrouped()
        self.group['reviewed'] = True
        self.store.save()
        original = copy.deepcopy(self.group)
        scan = self.scan()
        catalog = lambda: self.store.duplicate_catalog(self.owner['id'], placement_only=True)['files']
        initial = catalog()
        for media in (self.main, self.review, self.purgatory):
            mid = media['id']
            before = self.store._scan_placement(media)
            assignment = dict(job_id=scan['id'], media_id=mid, set_id=self.group['id'])
            saved = self.m.assign_scan(assignment)
            self.assertEqual(saved['review_new_ids'], [mid])
            self.assertFalse(saved['reviewed'])
            self.assertEqual(next(r['set_ids'] for r in catalog() if r['id']==mid), [self.group['id']])
            self.assertNotIn('last_addition', self.group)
            last = saved['last_addition']
            self.assertEqual(self.m.status(scan['id'])['last_addition'], last)
            self.store.undo_last(last['id'])
            self.assertEqual(self.group, original)
            self.assertEqual(self.store._scan_placement(media), before)
            self.assertEqual(catalog(), initial)
            self.assertEqual(self.m.status(scan['id'])['assigned_ids'], [])
            self.assertNotIn('last_addition', self.m.status(scan['id']))
        last = self.m.assign_scan(assignment)['last_addition']
        reopened = fixtures.RUNTIME['LibraryStore'](self.store.root)
        reopened.undo_last(last['id'])
        self.assertEqual(reopened.set_item(assignment['set_id']), original)
        self.assertTrue(reopened.media_item(mid)['in_purgatory'])

    def test_held_scan_undo_preserves_previous_hold_and_rejects_stale_actions(self):
        self.add_ungrouped()
        self.store.save()
        sid = self.second['id']
        scan = self.scan()
        def add(media):
            return self.m.assign_scan(dict(job_id=scan['id'],media_id=media['id'],set_id=sid), under_review=True)
        a = add(self.main)
        def marked():
            files = self.store.duplicate_catalog(self.owner['id'], placement_only=True)['files']
            return [f['id'] for f in files if f['set_under_review']]
        self.assertEqual(marked(), [self.main['id']])
        previous = copy.deepcopy(self.store.review_set_item(sid))
        with self.assertRaises(ValueError):
            add(self.main)
        b = add(self.review)
        with self.assertRaisesRegex(ValueError, 'History changed'):
            self.store.undo_last(a['last_addition']['id'])
        self.store.undo_last(b['last_addition']['id'])
        self.assertEqual(self.store.review_set_item(sid), previous)
        self.assertTrue(self.review['in_review'])
        self.store.undo_last(a['last_addition']['id'])
        self.assertIsNone(self.store.review_set_item(sid))
        self.assertEqual(marked(), [])
        self.assertEqual(self.second['media_ids'], [self.b['id']])
        self.assertEqual(self.m.status(scan['id'])['assigned_ids'], [])

    def test_correction_replies_match_full_library_and_keep_holds_private(self):
        self.add_ungrouped()
        self.store.save()
        scan = self.scan()
        snapshot = self.store.public_library()
        self.assertEqual(scan['scan_revision'], snapshot['revision'])
        def apply(result):
            delta = result['patch']
            self.assertEqual(delta['previous_revision'], snapshot['revision'])
            snapshot['revision'] = delta['revision']
            for key in ('media', 'sets'):
                updates = {m['id']:m for m in delta[key]}
                self.assertLessEqual(len(updates), 1)
                snapshot[key] = [updates.get(m['id'],m) for m in snapshot[key]]
            current = self.store.public_library()
            for key in ('media','sets','revision'):
                self.assertEqual(snapshot[key],current[key])
        def add(media,sid,held=False):
            result = self.m.assign_scan(dict(job_id=scan['id'],media_id=media['id'],set_id=sid),held)
            apply(result)
            if held:
                self.assertEqual(result['patch']['sets'], [])
                self.assertEqual(result['patch']['media'], [])
            return result['last_addition']
        first = add(self.review, self.group['id'])
        second = add(self.purgatory, self.second['id'], True)
        undone = self.store.undo_last(second['id'])
        apply(undone)
        self.assertEqual(undone['last_addition'], first)
        apply(self.store.undo_last(first['id']))
        add(self.review, self.second['id'])
        self.assertEqual(self.m.status(scan['id'])['assigned_ids'], [self.review['id']])

    def test_scan_undo_blocks_later_changes_and_atomic_failure(self):
        self.add_ungrouped()
        self.store.save()
        sid = self.second['id']
        scan = self.scan()
        assignment = dict(job_id=scan['id'], media_id=self.main['id'], set_id=sid)
        with patch.object(self.store, '_write_atomic', side_effect=OSError('no write')):
            with self.assertRaises(OSError):
                self.m.assign_scan(assignment)
        self.assertEqual(self.m.status(scan['id'])['assigned_ids'], [])
        self.assertEqual(self.store.undo_history()['entries'], [])
        last = self.m.assign_scan(assignment)['last_addition']
        with patch.object(self.store, '_write_atomic', side_effect=OSError('no write')):
            with self.assertRaises(OSError):
                self.store.undo_last(last['id'])
        self.assertEqual(self.m.status(scan['id'])['last_addition'], last)
        photo = self.store.root / self.main['stored_rel']
        with patch.object(self.m, '_stamp', return_value=(1,2,3)):
            with self.assertRaisesRegex(ValueError,'changed'):
                self.store.undo_last(last['id'])
        self.store.update_set(sid, name='Later edit')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.store.undo_last(last['id'])
        self.assertIn(self.main['id'], self.store.set_item(sid)['media_ids'])
        self.assertEqual(photo.read_bytes(), b'ungrouped main')

    def test_repeat_scan_rechecks_cache_and_reindexes_one_changed_original(self):
        self.add_ungrouped()
        first = self.scan()
        count = self.calls
        original = self.m._checked_image
        with patch.object(self.m, '_checked_image', wraps=original) as check:
            again = self.scan()
        self.assertEqual(first['scan_results'], again['scan_results'])
        self.assertEqual(check.call_count, 2 * again['indexed_images'])
        self.assertEqual(self.calls, count)
        (self.store.root/self.main['stored_rel']).write_bytes(b'first')
        changed = self.scan()
        self.assertEqual(changed['new_images'], 1)
        self.assertEqual(self.calls - count, 3)
        row = next(r for r in changed['scan_results'] if r['media_id']==self.main['id'])
        self.assertEqual(row['results'][0]['set_id'], self.group['id'])
        def swap(*args, **kwargs):
            value = lookup(*args, **kwargs)
            if args[1]['id']==self.main['id']:
                (self.store.root/self.main['stored_rel']).write_bytes(b'changed during lookup')
            return value
        lookup = self.m._vector
        with patch.object(self.m, '_vector', side_effect=swap):
            race = self.scan()
        self.assertEqual([i['media_id'] for i in race['issues']], [self.main['id']])
        self.assertNotIn(self.main['id'], [r['media_id'] for r in race['scan_results']])

    def test_draft_creation_and_crop_anchor(self):
        self.add_ungrouped();count=len(self.store.data['media'])
        result=self.run_search(image_base64=base64.b64encode(b'unsaved query').decode())
        item=self.m.create_from_matches({'job_id':result['id'],'media_ids':[self.review['id']],'name':'For queued image'})
        self.assertEqual(item['media_ids'],[self.review['id']]);self.assertEqual(len(self.store.data['media']),count)
        result=self.run_search(image_base64=base64.b64encode(b'crop').decode(),source_media_id=self.main['id'])
        self.assertNotIn(self.main['id'],[r['media_id'] for r in result['individual_results']])
        item=self.m.create_from_matches({'job_id':result['id'],'query_media_id':self.main['id'],'media_ids':[self.purgatory['id']],'name':'Cropped search'})
        self.assertEqual(set(item['media_ids']),{self.main['id'],self.purgatory['id']})

    def test_weak_leads_and_stop_do_not_assign(self):
        self.assertFalse(self.m._stronger_lead([{'score':.85},{'score':.70}]))
        self.assertFalse(self.m._stronger_lead([{'score':.95},{'score':.94}]))
        self.assertTrue(self.m._stronger_lead([{'score':.95},{'score':.85}]))
        self.add_ungrouped();before=self.store.db_path.read_bytes();ready=threading.Event();release=threading.Event();prepare=self.m._prepare
        def wait(ident):prepare(ident);ready.set();release.wait(5)
        self.m._prepare=wait
        job=self.m.start({'character_id':self.owner['id']},scan=True);self.assertTrue(ready.wait(5))
        self.m.cancel(job['id']);release.set();self.m.thread.join(5)
        result=self.m.status(job['id']);self.assertTrue(result['cancelled']);self.assertEqual(result['scan_results'],[])
        self.assertEqual(before,self.store.db_path.read_bytes())
        with self.assertRaisesRegex(ValueError,'complete search'):
            self.m.assign_scan({'job_id':job['id'],'media_id':self.main['id'],'set_id':self.second['id']})
