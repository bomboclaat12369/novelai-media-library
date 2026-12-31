from contextlib import closing
import importlib.util
import http.client
import sys
import threading
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_organizer import fixture
from bulk.workbench import Workbench
from checkpoints import Checkpoints
from engine import Engine, pair_key, sha256, stat_key
from organizer import Organizer, runtime_helpers
from source_relocation import SourceMove, locations
from source_relocation_db import rebind, collection_aliases

spec=importlib.util.spec_from_file_location('move_sources',Path(__file__).resolve().parents[2]/'tools/relocate-workbench-sources.py')
operator=importlib.util.module_from_spec(spec)
spec.loader.exec_module(operator)


class SourceMoveTests(unittest.TestCase):
    def test_two_moves_checkpoint_and_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            engine,bulk,org,ids=fixture(base)
            old=base/'images'
            middle=base/'second'
            current=base/'latest'
            state=engine.state_dir
            newstate=base/'data'
            library=base/'library'
            newlib=base/'new-library'
            store=runtime_helpers()['LibraryStore'](library)
            def request(path,body=None):
                if path=='/api/health':
                    return {'library_root':str(store.root)}
                return {'/api/checkpoints/create':store.create_checkpoint,
                        '/api/checkpoints/preview':store.checkpoint_preview,
                        '/api/checkpoints/restore':store.checkpoint_restore}[path](body)
            engine.library.request=request
            key=pair_key(org.catalog[ids[0]],org.catalog[ids[1]])
            org.mutate('save',{'job':org.bound[0],'revision':org.state()['revision'],'name':'Retain','ids':ids[4:6]})
            sets=org.sets()
            first=Checkpoints(engine,bulk,org).create({})
            operator.cutover(state,SourceMove(old,middle))
            engine=Engine(state)
            engine.library.request=request
            bulk=Workbench(engine)
            org=Organizer(engine,bulk)
            org.bind()
            second=Checkpoints(engine,bulk,org).create({})
            keeper=org.original_path(ids[0])
            missing=middle/'restore.jpg'
            with engine.db() as db:
                db.execute("INSERT INTO moves(id,src,dst,sha,state,created,keeper_sha,keeper_path) VALUES (?,?,?,?,'moved',1,?,?)",
                           ('m',str(middle/'other.jpg'),'',ids[0],ids[0],str(keeper)))
                db.execute("INSERT INTO exact_cleanup(id,original,removed,survivor) VALUES (?,?,?,?)",
                           ('m',str(missing),str(middle/'other.jpg'),str(keeper)))
            shutil.copytree(middle,current)
            shutil.copytree(state,newstate)
            library.rename(newlib)
            store=runtime_helpers()['LibraryStore'](newlib)
            newkeeper=current/keeper.relative_to(middle)
            stamps=newstate/'relocation-stamps.json'
            stamps.write_text(json.dumps({str(keeper):[stat_key(keeper),stat_key(newkeeper)]}))
            middle.rename(base/'rollback')
            data={'schema':2,'control':str(state),'stamps_sha256':sha256(stamps),
                  'roots':{'sources':list(map(str,(old,middle,current))),
                           'library':[str(library),str(newlib)],'state':[str(state),str(newstate)]}}
            marker=newstate/'source-relocation.json'
            marker.write_text(json.dumps(data))
            (state/'source-relocation.json').write_text(json.dumps({
                'schema':2,'data_root':str(newstate),'profile_sha256':sha256(marker)}))
            self.assertEqual(locations(state),(state,newstate))
            self.assertEqual(locations(newstate),(state,newstate))
            move=SourceMove.read(newstate)
            self.assertEqual(move.current(str(old/'x')),str(current/'x'))
            self.assertEqual(move.original(str(newkeeper)),str(old/keeper.relative_to(middle)))
            self.assertEqual(move.translated_stamp(str(keeper),'different'),'different')
            aliases=collection_aliases(newstate,move)
            for db_path in operator.db_paths(newstate):
                with closing(sqlite3.connect(db_path)) as db,db:
                    rebind(db,move,aliases)
                    self.assertFalse(any(rebind(db,move,aliases).values()))
            engine=Engine(newstate)
            engine.undo()
            self.assertEqual(sha256(current/missing.name),ids[0])
            self.assertFalse(middle.exists())
            self.check_launcher(state,newstate)
            engine=Engine(newstate)
            engine.library.request=request
            bulk=Workbench(engine)
            org=Organizer(engine,bulk)
            org.bind()
            checkpoints=Checkpoints(engine,bulk,org)
            for saved in (first,second):
                plan=checkpoints.preview(saved)
                self.assertEqual(plan['missing_files']+plan['changed_files'],[])
                checkpoints.restore({'id':saved['id'],'token':plan['token']})
                self.assertEqual(org.sets(),sets)
                self.assertEqual(org.original_path(ids[0]),newkeeper)
                self.assertEqual(pair_key(org.catalog[ids[0]],org.catalog[ids[1]],engine.source_move),key)
                self.assertTrue(org.preview(ids[0],240))
            self.assertFalse(middle.exists())
            self.assertFalse(old.exists())
            stamps.write_text('{}')
            with self.assertRaises(ValueError):
                SourceMove.read(newstate).translated_stamp(str(keeper),'different')
            marker.write_bytes(marker.read_bytes()+b' ')
            with self.assertRaises(ValueError):
                locations(state)
            newstate.rename(base/'offline')
            with self.assertRaises(ValueError):
                locations(state)
            self.assertFalse(newstate.exists())

    def check_launcher(self,state,newstate):
        import app
        with patch.object(sys,'argv',['app.py','--state-dir',str(state),'--no-browser']), \
                patch('updater.Updater.start'), patch.object(app,'make_server',wraps=app.make_server) as make, \
                patch.object(app.WorkbenchHTTPServer,'serve_forever',autospec=True) as serve:
            def visit(server):
                self.assertEqual(server.updater.root,state/'updates')
                self.assertEqual(make.call_args.args[0].database,newstate/'review.sqlite3')
                self.assertIn(str(server.server_port),(state/'running-url.txt').read_text())
                server.timeout=5
                thread=threading.Thread(target=server.handle_request)
                thread.start()
                with closing(http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)) as client:
                    client.request('GET','/organizer')
                    response=client.getresponse()
                    self.assertEqual(response.status,200)
                    self.assertNotIn(b'__TOKEN__',response.read())
                thread.join(5)
                self.assertFalse(thread.is_alive())
            serve.side_effect=visit
            app.main()
            serve.assert_called_once()

    def test_rebind_saved_forms_and_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            current=root/'current'
            old=root/'earlier'
            current.mkdir()
            keeper=current/'holding.jpg'
            keeper.write_bytes(b'moved object')
            marker=root/'source-relocation.json'
            marker.write_text(json.dumps({'schema':2,'roots':{'sources':[str(old),str(current)]}}))
            engine=Engine(root)
            with engine.db() as db:
                db.execute("INSERT INTO moves(id,src,dst,sha,state,created) VALUES (?,?,?,?,'moved',1)",
                           ('q',str(old/'restored.jpg'),str(old/keeper.name),sha256(keeper)))
                db.execute('CREATE TABLE auto_sources(url TEXT PRIMARY KEY,archives TEXT)')
                db.execute('INSERT INTO auto_sources VALUES (?,?)',('example',json.dumps([str(old/'x')])))
                db.execute("INSERT INTO settings(key,value) VALUES ('config',?)",
                           (json.dumps({'library_root':str(old),'label':str(old)}),))
                rebind(db,engine.source_move)
                self.assertEqual(json.loads(db.execute("SELECT archives FROM auto_sources").fetchone()[0]),[str(current/'x')])
                cfg=json.loads(db.execute("SELECT value FROM settings WHERE key='config'").fetchone()[0])
                self.assertEqual(cfg,{'library_root':str(current),'label':str(old)})
            occupied=current/'restored.jpg'
            occupied.write_bytes(b'newer file')
            with self.assertRaisesRegex(ValueError,'occupied'):
                engine.undo()
            self.assertEqual(occupied.read_bytes(),b'newer file')
            occupied.unlink()
            Engine(root).undo()
            self.assertEqual(occupied.read_bytes(),b'moved object')
            self.assertFalse(old.exists())

    def test_overlapping_history_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            for chain in ((root,root/'child'),(root,root),(root,root/'..'/'elsewhere')):
                (root/'source-relocation.json').write_text(json.dumps(
                    {'schema':2,'roots':{'sources':list(map(str,chain))}}))
                with self.assertRaises(ValueError):
                    SourceMove.read(root)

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
