from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import download_recovery as recovery
import download_source_preview as preview
from download_queue import DownloadQueue
from download_intake import ArchiveInventory, reconcile_archive
from test_engine import artwork


class RecoveryTests(unittest.TestCase):
    def test_owner_checked_instagram_recovery_and_persistent_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            local=root/'images'
            local.mkdir()
            q=DownloadQueue(root/'intake')
            archive=root/'archive.sqlite3'
            keys=['instagram12345','instagram12346']
            with closing(sqlite3.connect(archive)) as db,db:
                db.execute('CREATE TABLE archive(entry TEXT PRIMARY KEY)')
                db.executemany('INSERT INTO archive VALUES(?)',[(key,) for key in keys])
            inv=ArchiveInventory([local],[archive])
            view=SimpleNamespace(inventory=inv,directory=q.directory,report=reconcile_archive(inv,None))
            folder=q.directory/'source-preview'
            folder.mkdir()
            post='https://www.instagram.com/p/Test_A/'
            url='https://www.instagram.com/test_user/'
            states=dict.fromkeys(keys,'recovery')
            evidence=preview.Evidence(q.directory,states,[])
            with closing(sqlite3.connect(folder/'report.sqlite3')) as db,db:
                preview.initialize(db,'token',url)
                for n,key in enumerate(keys,1):
                    preview.record(db,dict(post=post,key=key,position=n,name=f'{key[9:]}_{n}.png',date='2026-12-01'),evidence)
                db.execute("UPDATE run SET phase='finished'")
            with self.assertRaises(ValueError):
                recovery.plan(view,'stale',keys)
            skip=recovery.plan(view,'token',[keys[0]])
            recovery.exclude(q,skip)
            self.assertEqual(recovery.exclusions(DownloadQueue(q.directory))['items'][0]['key'],keys[0])
            q.observe(keys[0],post_url=post,post_id='Test_A',post_date=None,position=1,child='[]',source_url=post)
            self.assertEqual(q.receive(keys[0],lambda s:self.fail('excluded ID was fetched'),None),'excluded')
            self.assertEqual(preview.Evidence(q.directory,{},[]).classify(keys[0]),('known','Excluded from recovery'))
            with self.assertRaises(ValueError):
                recovery.plan(view,'token',[keys[0]])
            selected=recovery.plan(view,'token',[keys[1]])
            def transfer(install,stage,rows):
                self.assertEqual([(r['user'],r['media'],r['num']) for r in rows],[('test_user','12346',2)])
                artwork(12).save(stage/'12346_2.png')
                return True
            with patch.object(recovery.instagram,'validate_media',lambda path:path.suffix):
                self.assertTrue(recovery.execute(q,root,selected,transfer=transfer))
            self.assertEqual(q.stored(keys[1]),'complete')
            self.assertTrue(recovery.execute(q,root,selected,transfer=lambda *a:self.fail('fetched twice')))
            recovery.restore(q,keys[0])
            self.assertEqual(preview.read_report(folder,category='recovery')['recovery_count'],1)
            self.assertEqual(recovery.exclusions(q)['total'],0)
            (local/'returned (abc).jpg').write_bytes(b'local change')
            with self.assertRaisesRegex(ValueError,'changed'):
                recovery.plan(view,'token',[keys[0]])
