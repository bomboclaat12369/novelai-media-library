"""Keep all, Keep both, and Different image across changes in the review graph."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_engine import artwork
from engine import Engine, sha256
import tracking


class DismissalTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.state = self.root/'state'
        self.engine = Engine(self.state)
        self.a,self.b,self.c,self.d = [self.root/folder/(name+'.png') for folder,name in
                                     [('1','a'), ('1','b'), ('2','c'), ('3','d')]]
        for folder in ('1','2','3'):
            (self.root/folder).mkdir()

    def scan(self, *folders):
        self.engine.start([str(self.root/f) for f in folders], [], 'balanced', workers=1)
        self.engine.thread.join(20)
        self.assertEqual(self.engine.status['phase'],'Scan complete')
        self.assertFalse(self.engine.view()['errors'])
        return self.engine.groups()['groups']

    def dismiss(self):
        group, = self.engine.groups()['groups']
        self.engine.dismiss_group(group['id'], self.engine.revision)

    def test_keep_all_survives_cold_reopen_scope_subset_and_new_path(self):
        for path in (self.a,self.b,self.c):
            artwork().save(path)
        group, = self.scan('1','2')
        self.assertEqual(group['count'],3)
        self.assertEqual(self.engine.view()['count'],2)
        self.assertEqual(self.engine.preview_exact('folder')['count'],1)
        self.dismiss()
        self.engine = Engine(self.state)
        for folders in ((),('1','2'),('1',)):
            if folders:
                self.assertEqual(self.scan(*folders),[])
            for pixels in (False,True):
                for scope in ('folder','all'):
                    plan = self.engine.preview_exact(scope,include_pixels=pixels)
                    self.assertEqual((plan['count'],plan['skipped_groups']),(0,1))
        with self.engine.db() as db:
            self.assertTrue(any(event['kind']=='decision.review_member' for event in tracking.journal().rows(db)))
        shutil.copyfile(self.a,self.d)
        group, = self.scan('1','2','3')
        self.assertEqual(group['count'],2)
        self.assertIn(str(self.d),[r['path'] for r in self.engine.groups(group['id'])['files']])
        self.engine.reset_dismissed()
        self.assertEqual(self.scan('1','2','3')[0]['count'],4)

    def test_mixed_group_covers_only_identical_leaves_and_actual_visual_edges(self):
        for i,p in enumerate((self.a,self.b,self.c)):
            artwork().save(p,compress_level=i)
        artwork().resize((470,614)).save(self.d.with_suffix('.jpg'),quality=84)
        group, = self.scan('1','2','3')
        self.assertEqual(group['count'],4)
        self.dismiss()
        self.assertEqual(self.scan('1'),[])
        self.assertEqual(self.engine.preview_exact(include_pixels=True)['count'],0)
        self.assertEqual(self.scan('1','3')[0]['count'],2)
        # Same pixels at the same location but a different file.
        artwork().save(self.a,compress_level=8)
        self.assertEqual(self.scan('1')[0]['count'],2)

    def test_independent_keep_both_and_legacy_keys_do_not_imply_keep_all(self):
        for p in (self.a,self.b,self.c):
            artwork().save(p)
        self.scan('1','2')
        for pair in self.engine.view()['pairs']:
            self.engine.review(pair['id'],'keep')
        for legacy in (False,True):
            if legacy:
                with self.engine.db() as db:
                    db.execute('DELETE FROM dismissed_members')
                self.engine = Engine(self.state)
                self.assertEqual(self.scan('1','2'),[])
            self.assertEqual(self.engine.preview_exact('all')['count'],0)
            # They are offered as a new pair for review, with neither
            # previously retained endpoint selected for automatic removal.
            self.assertEqual(self.engine.preview_exact('folder')['count'],0)
            self.assertEqual(self.scan('1','2'),[])
            self.assertEqual(self.scan('1')[0]['count'],2)

    def test_different_images_cannot_join_via_fresh_match(self):
        original = artwork()
        original.save(self.a)
        other = original.copy()
        from PIL import ImageDraw
        ImageDraw.Draw(other).ellipse((240,240,460,460),fill=(250,195,95))
        other.save(self.b)
        group, = self.scan('1')
        rows = {r['path']:r for r in self.engine.groups(group['id'])['files']}
        a,b = rows[str(self.a)],rows[str(self.b)]
        self.engine.split_group(group['id'],[b['id']],self.engine.revision)
        self.engine = Engine(self.state)
        original.resize((470,614)).save(self.c.with_suffix('.jpg'),quality=84)
        group, = self.scan('1','2')
        self.assertEqual(self.engine.view()['count'],2)
        files = self.engine.groups(group['id'])['files']
        self.assertEqual({Path(r['path']).stem for r in files},{'a','c'})
        with patch.object(self.engine,'start_exact') as dispatch:
            with self.assertRaisesRegex(ValueError,'same review group'):
                self.engine.move_selection([dict(target=b['id'],keeper=a['id'])],self.engine.revision)
            dispatch.assert_not_called()
        self.dismiss()
        self.assertEqual(self.engine.groups()['groups'][0]['count'],2)
        with self.engine.db() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM separations').fetchone()[0],1)

    def test_overlapping_keep_actions_have_no_transitive_effect(self):
        for p in (self.a,self.b,self.c,self.d):
            artwork().save(p)
        self.scan('1','2')
        self.dismiss()
        artwork().save(self.a,compress_level=7)
        self.scan('1','2','3')
        with self.engine.db() as db:
            files = {r['path']:dict(r) for r in db.execute('SELECT * FROM files')}
            self.engine._dismiss_pairs(db,[files[str(p)] for p in (self.b,self.c,self.d)])
        # Restore the original A bytes in the synthetic fixture. The second
        # decision included B and C, but never A.
        artwork().save(self.a)
        self.engine = Engine(self.state)
        group, = self.scan('1','2','3')
        self.assertEqual({r['path'] for r in self.engine.groups(group['id'])['files']},{str(self.a),str(self.d)})
        self.assertEqual(self.engine.view()['count'],1)

    def test_pending_bridge_survives_two_references_and_paths_without_restart(self):
        from PIL import ImageDraw
        original = artwork()
        original.save(self.a)
        other = original.copy()
        ImageDraw.Draw(other).ellipse((240,240,460,460),fill=(250,195,95))
        other.save(self.b)
        group, = self.scan('1')
        records = self.engine.groups(group['id'])['files']
        different = next(r for r in records if r['path']==str(self.b))
        self.engine.split_group(group['id'],[different['id']],self.engine.revision)
        self.engine = Engine(self.state)
        original.resize((470,614)).save(self.c.with_suffix('.jpg'),quality=84)
        # Two reference-only matches stay hidden under the usual folder rules.
        self.engine.start([str(self.d.parent)],[str(self.a.parent),str(self.c.parent)],'balanced')
        self.engine.thread.join(20)
        self.assertFalse(self.engine.groups()['groups'])
        with self.engine.db() as db:
            db.execute('UPDATE files SET reference=0 WHERE path=?',(str(self.b),))
        self.engine.invalidate_groups()
        group, = self.engine.groups()['groups']
        rows = self.engine.groups(group['id'])['files']
        self.assertEqual({Path(r['path']).stem for r in rows},{'b','c'})
        self.assertEqual([Path(r['path']).stem for r in rows if r['protected']],['c'])
        # A direct pixel proof must never be split merely to expose a weaker bridge.
        with self.engine.db() as db:
            db.execute("UPDATE files SET pixel=(SELECT pixel FROM files WHERE path=?) WHERE path=?",
                       (str(self.a),str(self.c.with_suffix('.jpg'))))
        self.engine.invalidate_groups()
        self.assertEqual(self.engine.groups()['groups'],[])
        # An unprotected incoming bridge first exposes the stronger A-C.
        group, = self.scan('1','2')
        rows = self.engine.groups(group['id'])['files']
        self.assertEqual({Path(r['path']).stem for r in rows},{'a','c'})
        with self.engine.db() as db:
            self.engine._dismiss_pairs(db,rows)
        self.assertFalse(self.engine.finish_download_pair(group['id'],rows))
        group, = self.engine.groups()['groups']
        rows = self.engine.groups(group['id'])['files']
        self.assertEqual({Path(r['path']).stem for r in rows},{'b','c'})
        self.assertEqual(self.engine.view()['count'],1)

    def test_failed_dismiss_rolls_back_and_unresolved_old_keys_fail_closed(self):
        for path in (self.a,self.b,self.c):
            artwork().save(path)
        group, = self.scan('1','2')
        with patch.object(self.engine,'_keep_edges',side_effect=ValueError('fixture')):
            with self.assertRaisesRegex(ValueError,'fixture'):
                self.dismiss()
        with self.engine.db() as db:
            self.assertFalse(db.execute('SELECT 1 FROM dismissed_members').fetchone())
            db.execute('INSERT INTO ignored VALUES (?)',('e'*64,))
            db.executemany('INSERT INTO files(path,sha,reference,size) VALUES (?,?,0,1)',
                           ((str(self.root/'1'/f'copy-{i}.png'),sha256(self.a)) for i in range(256)))
        self.assertEqual(self.engine.view()['count'],2)
        plan = self.engine.preview_exact()
        self.assertEqual((plan['count'],plan['unresolved_groups']),(0,1))
        self.assertEqual(len(self.engine.groups(group['id'])['files']),3)

    def test_fresh_higher_priority_copy_never_targets_an_earlier_survivor(self):
        for path in (self.a,self.c,self.d):
            artwork().save(path)
        self.scan('1','2')
        self.dismiss()
        for legacy in (False,True):
            if legacy:
                with self.engine.db() as db:
                    db.execute('DELETE FROM dismissed_members')
            self.engine = Engine(self.state)
            group, = self.scan('1','3')
            self.assertEqual(group['count'],2)
            self.assertEqual(self.engine.view()['count'],1)
            for pixels in (False,True):
                move, = self.engine.preview_exact(include_pixels=pixels)['moves']
                self.assertEqual((move['move'],move['keep']),(str(self.d),str(self.a)))
            old = dict(target=move['keeper'],keeper=move['target'],proof='bytes')
            with patch.object(self.engine,'start_exact') as start:
                with self.assertRaisesRegex(ValueError,'earlier'):
                    self.engine.move_selection([old],self.engine.revision)
                start.assert_not_called()
        self.engine.reset_dismissed()
        self.assertEqual(self.engine.preview_exact()['moves'][0]['move'],str(self.a))

    def test_manual_and_stale_batch_recheck_before_file_work(self):
        for p in (self.a,self.b,self.c):
            artwork().save(p)
        self.scan('1','2')
        group = self.engine.groups()['groups'][0]
        files = {r['path']:r for r in self.engine.groups(group['id'])['files']}
        a,b = files[str(self.a)],files[str(self.b)]
        plan = self.engine.preview_exact('folder')
        approved = self.engine.exact_plan['moves']
        self.dismiss()
        with patch.object(self.engine,'start_exact') as dispatch:
            with self.assertRaisesRegex(ValueError,'kept'):
                self.engine.move_selection([dict(target=b['id'],keeper=a['id'],proof='bytes')], self.engine.revision)
            dispatch.assert_not_called()
        with self.assertRaisesRegex(ValueError,'[Pp]review'):
            self.engine.start_exact(plan['token'])
        with patch.object(self.engine,'validate',side_effect=AssertionError('unexpected file work')) as validate:
            self.engine._run_exact(approved, 'disposable')
            validate.assert_not_called()
        self.assertIn('kept',str(self.engine.view()['errors']))
        self.assertEqual(sha256(self.a),sha256(self.b))


if __name__=='__main__':
    unittest.main()
