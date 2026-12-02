from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from download_legacy_videos import LegacyVideos
from download_queue import DownloadQueue


class LegacyVideoTests(unittest.TestCase):
    def test_scan_cache_approval_and_collection_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'old'
            root.mkdir()
            q=DownloadQueue(Path(tmp)/'intake')
            roots=(root,root)
            manager=LegacyVideos()
            scope=manager.scope(roots)
            key=q.directory,scope
            manager.progress[key]={}
            silent=root/'old.mp4'
            silent.write_bytes(b'known silent test')
            (root/'audio.mp4').write_bytes(b'has audio')
            (root/'broken.mp4').touch()
            ignored=root/'_Duplicate_Review_Quarantine'
            ignored.mkdir()
            (ignored/'excluded.mp4').touch()
            (root/'piece.fdash-123v.mp4').touch()
            self.assertFalse(manager.listing(q.directory,roots)['scanned'])
            def tracks(p):
                return {'old':'silent','audio':'audio','broken':'error'}[p.stem]
            with patch('download_legacy_videos.track_state',side_effect=tracks) as probe:
                manager.inspect(q.directory,roots,scope,key)
                self.assertEqual(probe.call_count,3)
                data=manager.listing(q.directory,roots)
                self.assertEqual((data['files'],data['total']),(3,2))
                item=next(row for row in data['items'] if row['eligible'])
                self.assertEqual(item['name'],'old.mp4')
                with closing(q.connect()) as db:
                    with self.assertRaises(ValueError):
                        manager.file(db,(ignored,),item['key'],item['stamp'])
                (root/'old.fdash-123a.m4a').touch()
                with self.assertRaisesRegex(ValueError,'separate stream'):
                    manager.accept(q.directory,roots,[item])
                (root/'old.fdash-123a.m4a').unlink()
                stamp=silent.stat().st_mtime_ns
                manager.accept(q.directory,roots,[item])
                self.assertEqual(silent.stat().st_mtime_ns,stamp)
                self.assertEqual(manager.listing(q.directory,roots)['total'],1)
                manager.inspect(q.directory,roots,scope,key)
                self.assertEqual(probe.call_count,4,'only unreadable files are retried')
                silent.write_bytes(b'different clip')
                with self.assertRaisesRegex(ValueError,'changed'):
                    manager.accept(q.directory,roots,[item])
                manager.inspect(q.directory,roots,scope,key)
                self.assertEqual(manager.listing(q.directory,roots)['total'],2)
                with closing(q.connect()) as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM media').fetchone(),(0,))
