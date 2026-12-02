from contextlib import closing
import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_organizer import fixture
from bulk.workbench import Workbench
from checkpoints import Checkpoints
from engine import Engine, pair_key
from organizer import Organizer, runtime_helpers
from source_relocation import SourceMove

spec=importlib.util.spec_from_file_location('move_sources',Path(__file__).resolve().parents[2]/'tools/relocate-workbench-sources.py')
operator=importlib.util.module_from_spec(spec)
spec.loader.exec_module(operator)


class SourceMoveTests(unittest.TestCase):
    def test_reopen_and_restore_pre_move_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            engine,bulk,org,ids=fixture(tmp)
            move=SourceMove(root/'images',root/'managed/images')
            records=[org.catalog[i] for i in ids[:2]]
            key=pair_key(*records)
            with engine.db() as db:
                db.execute('INSERT INTO ignored VALUES (?)',(key,))
            org.mutate('save',{'job':org.bound[0],'revision':org.state()['revision'],'name':'Kept shoot','ids':ids[4:6]})
            expected_sets=org.sets()
            expected_scope=org.scope
            store=runtime_helpers()['LibraryStore'](root/'library')
            def request(path,body=None):
                if path=='/api/health':
                    return {'library_root':str(store.root)}
                return {'/api/checkpoints/create':store.create_checkpoint,'/api/checkpoints/preview':store.checkpoint_preview,
                        '/api/checkpoints/restore':store.checkpoint_restore}[path](body)
            engine.library.request=request
            before=Checkpoints(engine,bulk,org).create({})
            backup=operator.cutover(engine.state_dir,move)
            self.assertTrue((backup/'receipt.json').is_file())
            engine=Engine(engine.state_dir)
            engine.library.request=request
            bulk=Workbench(engine)
            org=Organizer(engine,bulk)
            org.bind()
            self.assertEqual(org.scope,expected_scope)
            self.assertEqual(org.sets(),expected_sets)
            self.assertEqual(pair_key(org.catalog[ids[0]],org.catalog[ids[1]],engine.source_move),key)
            with engine.db() as db:
                self.assertTrue(db.execute('SELECT 1 FROM ignored WHERE key=?',(key,)).fetchone())
            checkpoints=Checkpoints(engine,bulk,org)
            plan=checkpoints.preview(before)
            self.assertEqual(plan['missing_files']+plan['changed_files'],[])
            checkpoints.restore({'id':before['id'],'token':plan['token']})
            self.assertEqual(org.sets(),expected_sets)
            self.assertTrue(org.original_path(ids[4]).is_relative_to(move.new))
            self.assertTrue(org.preview(ids[4],240))
            self.assertFalse(move.old.exists())

    def test_failure_restores_databases_and_original_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            engine,bulk,org,ids=fixture(tmp)
            move=SourceMove(root/'images',root/'managed/images')
            original=operator.inventory(move.old)
            rebind=operator.rebind
            def fail_after_inventory(db,mapping,aliases):
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name='files'").fetchone():
                    raise ValueError('injected failure')
                return rebind(db,mapping,aliases)
            with patch.object(operator,'rebind',side_effect=fail_after_inventory),self.assertRaisesRegex(ValueError,'injected'):
                operator.cutover(engine.state_dir,move)
            self.assertEqual(operator.inventory(move.old),original)
            self.assertFalse(move.new.exists())
            engine=Engine(engine.state_dir)
            self.assertIsNone(engine.source_move)
            reopened=Organizer(engine,Workbench(engine))
            reopened.bind()
            self.assertEqual(reopened.original_path(ids[4]),org.original_path(ids[4]))

    def test_collision_aborts_and_similar_prefix_stays_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            old,new=base/'SMG',base/'managed'
            old.mkdir()
            new.mkdir()
            with self.assertRaises(ValueError):
                operator.check_paths(old,new)
            move=SourceMove(old,new)
            self.assertEqual(move.current(str(base/'SMG-other'/'file.jpg')),str(base/'SMG-other'/'file.jpg'))
            self.assertEqual(move.original(move.current(str(old/'A'))),str(old/'A'))
