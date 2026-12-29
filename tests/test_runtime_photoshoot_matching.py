"""Mode, retrieval, coverage and cache regressions without downloading models."""
import base64
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
import test_runtime_outfit_matching as outfit


@unittest.skipUnless(importlib.util.find_spec('numpy'), 'Optional matching dependencies required')
class PhotoshootTests(unittest.TestCase):
    prepare = outfit.OutfitTests.prepare
    encode = outfit.OutfitTests.encode
    tearDown = outfit.OutfitTests.tearDown
    run_search = outfit.OutfitTests.run_search
    add_ungrouped = outfit.OutfitTests.add_ungrouped

    def setUp(self):
        outfit.OutfitTests.setUp(self)
        self.scene_calls = 0
        self.m._prepare_scene = lambda ident: None
        self.m._encode_scene = self.scene_encode

    def scene_encode(self, source, angle=0):
        self.scene_calls += 1
        data = source.read() if hasattr(source, 'read') else Path(source).read_bytes()
        value = self.np.zeros((2, 768), dtype=self.np.float32)
        value[:, 1 if data == b'second' else 0] = 1
        return value

    def test_same_scene_with_changed_outfit_and_separate_persistent_caches(self):
        before = self.store.db_path.read_bytes()
        query = {'image_base64': base64.b64encode(b'changed outfit in first scene').decode()}
        self.assertEqual(self.run_search(**query)['results'][0]['set_id'], self.second['id'])
        photo = self.run_search(**query, matching_mode='photoshoot')
        self.assertEqual(photo['matching_mode'], 'photoshoot')
        self.assertEqual(photo['results'][0]['set_id'], self.group['id'])
        self.assertAlmostEqual(photo['results'][0]['score'], .9, places=5)
        self.assertEqual((photo['new_images'], photo['cached_images']), (2, 0))
        calls = (self.calls, self.scene_calls)
        self.m.vector_cache.clear(); self.m.scene_vector_cache.clear()
        warm = self.run_search(**query, matching_mode='photoshoot')
        self.assertEqual((self.calls, self.scene_calls), calls)
        self.assertEqual((warm['new_images'], warm['cached_images']), (0, 2))
        self.assertEqual(self.run_search(**query)['results'][0]['set_id'], self.second['id'])
        self.assertEqual(before, self.store.db_path.read_bytes())
        (self.store.root / self.a['stored_rel']).write_bytes(b'updated scene')
        changed = self.run_search(**query, matching_mode='photoshoot')
        self.assertEqual(changed['new_images'], 1)
        self.assertEqual(self.scene_calls, calls[1] + 1)
        self.m.SCENE_RECIPE += ':changed-recipe'
        self.assertEqual(self.run_search(**query, matching_mode='photoshoot')['new_images'], 2)

    def test_person_defaults_saved_preference_and_invalid_modes(self):
        mikayla = self.store.add_character('Mikayla')
        before = self.store.db_path.read_bytes()
        self.assertEqual(self.store.matching_preferences(mikayla['id'])['mode'], 'photoshoot')
        self.assertEqual(self.store.matching_preferences(self.owner['id'])['mode'], 'outfit')
        self.assertEqual(before, self.store.db_path.read_bytes())
        self.store.matching_preferences(self.owner['id'], 'photoshoot')
        self.assertEqual(self.run_search(media_id=self.a['id'])['matching_mode'], 'photoshoot')
        reopened = type(self.store)(self.store.root)
        self.assertEqual(reopened.matching_preferences(self.owner['id'])['mode'], 'photoshoot')
        self.assertEqual(self.store.matching_preferences(self.other['id'])['mode'], 'outfit')
        with self.assertRaises(ValueError):
            self.m.start({'character_id': self.owner['id'], 'media_id': self.a['id'], 'matching_mode': 'invalid'})
        with patch.object(self.store, 'save', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.matching_preferences(self.owner['id'], 'outfit')
        self.assertEqual(self.store.matching_preferences(self.owner['id'])['mode'], 'photoshoot')

    def test_all_members_individuals_scan_and_reverse_scan_remain_manual(self):
        self.add_ungrouped()
        # The best matching member is not the cover/first member.
        self.store.update_set(self.second['id'], add_media_ids=[self.a['id']])
        before = self.store.db_path.read_bytes()
        body = {'matching_mode': 'photoshoot', 'media_id': self.main['id']}
        result = self.run_search(**body, example_media_ids=[self.review['id']])
        self.assertIn(self.a['id'], next(r for r in result['results'] if r['set_id'] == self.second['id'])['matches'])
        self.assertEqual({r['media_id'] for r in result['individual_results']}, {self.purgatory['id']})
        for target in (None, self.second['id']):
            job = self.m.start({'character_id': self.owner['id'], 'matching_mode': 'photoshoot', **({'target_set_id': target} if target else {})}, scan=True)
            self.m.thread.join(10); result = self.m.status(job['id'])
            self.assertNotIn('error', result)
            self.assertEqual({r['media_id'] for r in result['scan_results']}, {self.main['id'], self.review['id'], self.purgatory['id']})
            if target:
                self.assertTrue(all([s['set_id'] for s in r['results']] == [target] for r in result['scan_results']))
        self.assertEqual(before, self.store.db_path.read_bytes())
        self.m.assign_scan({'job_id': result['id'], 'media_id': self.purgatory['id'], 'set_id': self.second['id']})
        self.assertFalse(self.purgatory['in_purgatory'])
        self.assertIn(self.purgatory['id'], self.second['media_ids'])

    def outside_scans(self):
        self.add_ungrouped()
        # Four more scene matches put the unique Outfit leader sixth.
        for i in range(4):
            item=self.store.import_bytes(bytes([65+i]),str(i)+'.jpg',self.owner['id'],[],{},'image/jpeg')[0]
            self.store.create_set(self.owner['id'],'Extra '+str(i),[item['id']],preserve_placement=True)
        def encode(path,angle=0):
            raw=Path(path).read_bytes()
            value=self.np.zeros(768,self.np.float32)
            value[1 if raw==b'second' or raw.startswith(b'ungrouped') else 0]=1
            return value
        self.m._encode=encode
        def scene(path,angle=0):
            raw=Path(path).read_bytes()
            score=0 if raw==b'second' else .5 if len(raw)==1 else 1
            value=self.np.zeros((2,768),self.np.float32)
            value[:,0],value[:,1]=score,(1-score**2)**.5
            return value
        self.m._encode_scene=scene
        def scan(body):
            job=self.m.start(body,scan=True)
            self.m.thread.join(10)
            self.assertNotIn('error',self.m.status(job['id']))
            return self.m.resume_scan(body)
        origin=dict(character_id=self.owner['id'],matching_mode='photoshoot',scan_instance=self.m.scan_instance,scan_number=1)
        first=scan(origin)
        return scan,origin,first

    def test_rescan_focus_only_for_same_available_photo(self):
        scan,origin,first=self.outside_scans()
        mid=self.main['id']
        fresh=dict(origin,scan_number=2,recheck_number=1,recheck_photo=mid)
        held=self.review['id']
        self.m.assign_scan(dict(job_id=first['id'],media_id=held,set_id=self.group['id']),under_review=True)
        for change in (dict(recheck_photo=held),dict(recheck_photo=self.purgatory['id']),
                       dict(character_id=self.other['id']),dict(matching_mode='outfit'),
                       dict(target_set_id=self.group['id']),dict(recheck_number=9)):
            with self.assertRaises(ValueError):
                self.m.start(dict(fresh,**change),scan=True)
        self.assertEqual(len(self.m.jobs),1)
        result=scan(fresh)
        self.assertNotEqual(first['id'],result['id'])
        self.assertIn(mid,[r['media_id'] for r in result['scan_results']])
        with patch.object(self.store,'_hash_file',return_value='changed'):
            with self.assertRaisesRegex(ValueError,'changed'):
                self.m.resume_scan(fresh)
        self.m.assign_scan(dict(job_id=first['id'],media_id=mid,set_id=self.group['id']))
        with self.assertRaisesRegex(ValueError,'no longer available'):
            self.m.start(dict(fresh,scan_number=3),scan=True)

    def test_photo_check_requires_live_full_scans_and_preserves_origin(self):
        scan,origin,first=self.outside_scans()
        photo=self.main['id']
        self.assertEqual(next(r for r in first['scan_results'] if r['media_id']==photo)['outfit_choice'],'outside')
        check=dict(origin,matching_mode='outfit',scan_number=2,photoshoot_number=1,compare_photo=photo)
        for change in [dict(character_id=self.other['id']),dict(target_set_id=self.group['id']),dict(photoshoot_number=3),
                       dict(compare_photo=self.foreign['id']),dict(compare_photo=self.purgatory['id']),dict(matching_mode='photoshoot')]:
            with self.assertRaises(ValueError):
                self.m.start(dict(check,**change),scan=True)
        self.assertEqual(len(self.m.jobs),1)
        second=scan(check)
        self.assertEqual(next(r for r in second['scan_results'] if r['media_id']==photo)['results'][0]['set_id'],self.second['id'])
        # A jump only selects the regular Outfit row. A different scan, photo,
        # or suggestion outside this job cannot borrow the comparison.
        confirm=dict(check,job_id=second['id'],media_id=photo,set_id=self.second['id'])
        offered={r['set_id'] for r in next(r for r in second['scan_results'] if r['media_id']==photo)['results']}
        outside=next(s['id'] for s in self.store.data['sets'] if s['character_id']==self.owner['id'] and s['id'] not in offered)
        for change in [dict(scan_number=1),dict(photoshoot_number=2),dict(scan_instance='old'),
                       dict(media_id=self.review['id']),dict(set_id=outside)]:
            with self.assertRaises(ValueError):
                self.m.assign_scan(dict(confirm,**change))
        self.assertNotIn(photo,self.second['media_ids'])
        for n in range(3,9):
            scan(dict(origin,scan_number=n))
        with self.assertRaisesRegex(ValueError,'would close'):
            self.m.start(dict(check,scan_number=9),scan=True)
        self.assertEqual(self.m.resume_scan(origin)['id'],first['id'])
        self.assertEqual(self.m.resume_scan(check)['id'],second['id'])
        (self.store.root/self.b['stored_rel']).write_bytes(b'changed example')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.m.resume_scan(check)
        self.store.hold_set_additions(self.group['id'],[photo])
        with self.assertRaisesRegex(ValueError,'Library changed'):
            self.m.resume_scan(check)
        with self.assertRaisesRegex(ValueError,'Outfit review changed'):
            self.m.assign_scan(confirm,under_review=True)
        self.assertEqual(len(self.m.jobs),8)

    def test_scan_reports_only_unique_outfit_disagreement_from_cached_views(self):
        self.add_ungrouped()
        def scan():
            job=self.m.start(dict(character_id=self.owner['id'],matching_mode='photoshoot'),scan=True)
            self.m.thread.join(10)
            result=self.m.status(job['id'])
            self.assertFalse(result['running'])
            self.assertNotIn('error',result)
            return result
        def choices(result):
            return [row.get('outfit_choice') for row in result['scan_results']]
        first=scan()
        self.assertEqual(choices(first),[2,2,2])
        self.assertTrue(all(row['results'][0]['set_id']==self.group['id'] for row in first['scan_results']))
        calls=self.calls,self.scene_calls
        self.assertEqual(scan()['scan_results'],first['scan_results'])
        self.assertEqual((self.calls,self.scene_calls),calls)
        self.second['in_purgatory']=True
        self.store.save()
        self.assertFalse(any(choices(self.m.status(first['id']))))
        self.assertFalse(any(choices(scan())))
        self.second['in_purgatory']=False
        self.group['media_ids'].append(self.b['id'])
        self.assertFalse(any(choices(scan())))
        self.group['media_ids'].remove(self.b['id'])
        self.assertEqual(choices(scan()),[2,2,2])
        (self.store.root/self.review['stored_rel']).unlink()
        partial=scan()
        self.assertTrue(partial['issues'])
        self.assertFalse(any(choices(partial)))

    def test_scan_does_not_break_outfit_tie_by_name(self):
        self.add_ungrouped()
        def rotated(source,angle=0):
            if angle==90 and Path(source).read_bytes().startswith(b'ungrouped'):
                return self.encode(self.store.root/self.a['stored_rel'])
            return self.encode(source,angle)
        self.m._encode=rotated
        job=self.m.start(dict(character_id=self.owner['id'],matching_mode='photoshoot'),scan=True)
        self.m.thread.join(10)
        result=self.m.status(job['id'])
        self.assertEqual(len(result['scan_results']),3)
        self.assertFalse(any('outfit_choice' in row for row in result['scan_results']))

    def test_scene_failures_are_visible_not_silent_outfit_fallback(self):
        with patch.object(self.m, '_prepare_scene', side_effect=ValueError('Scene model unavailable')):
            job = self.m.start({'character_id': self.owner['id'], 'media_id': self.a['id'], 'matching_mode': 'photoshoot'})
            self.m.thread.join(10); result = self.m.status(job['id'])
            self.assertIn('Scene model unavailable', result['error'])
            self.assertEqual(result['results'], [])
        original = self.m._encode_scene
        def broken(source, angle=0):
            if not hasattr(source, 'read') and Path(source).read_bytes() == b'second':
                raise ValueError('Unreadable scene')
            return original(source, angle)
        self.m._encode_scene = broken
        result = self.run_search(media_id=self.a['id'], matching_mode='photoshoot')
        self.assertEqual(result['unsearchable_sets'], 1)
        self.assertEqual(result['issues'][0]['media_id'], self.b['id'])
        self.assertEqual(result['indexed_images'], 1)

    def test_sideways_scene_uses_coherent_cached_views(self):
        def sideways(source, angle=0):
            data = source.read() if hasattr(source, 'read') else Path(source).read_bytes()
            if data == b'sideways':
                self.scene_calls += 1
                vector = self.np.zeros((2, 768), dtype=self.np.float32)
                vector[:, 0 if angle == 90 else 2] = 1
                return vector
            return self.scene_encode(source, angle)
        self.m._encode_scene = sideways
        query = {'image_base64': base64.b64encode(b'sideways').decode(), 'matching_mode': 'photoshoot'}
        result = self.run_search(**query)
        self.assertEqual(result['results'][0]['set_id'], self.group['id'])
        calls = self.scene_calls
        self.run_search(**query)
        self.assertEqual(self.scene_calls, calls)


if __name__ == '__main__':
    unittest.main()
