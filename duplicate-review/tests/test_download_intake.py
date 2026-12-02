import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from download_intake import ArchiveInventory, reconcile_archive, archive_preview, read_archive
from unittest.mock import patch
import download_source_preview as preview
from contextlib import closing


class HistoricalArchiveTests(unittest.TestCase):
    def test_imgbb_unique_case_sensitive_file_id_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root/'history.db'
            ids = ('Unique7','Held7','Copies7','Number7','Owner7','Clash7','Blank7','Case7','Wrong7')
            keys = ['imgbbowner '+value for value in ids] + ['imgbbother Owner7','goonboxClash7']
            with closing(sqlite3.connect(archive)) as db, db:
                db.execute('CREATE TABLE archive(entry TEXT PRIMARY KEY)')
                db.executemany('INSERT INTO archive VALUES (?)', [(k,) for k in keys])
            from bulk.sources import QUARANTINE
            def add(folder, name, data=b'image'):
                path = root/folder/'Post 19'/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(data)
            for token in ('Unique7','Copies7','Number7','Owner7','Clash7','case7'):
                add('photos',f'Title ({token}).jpg')
            add('photos','Title (Blank7).jpg',b'')
            add('photos','Title (Wrong7).mp4')
            add('photos','Title (Number7).1.jpg')
            add('other','Other (Copies7).jpg')
            add(Path(QUARANTINE)/'move-id','Title (Held7).jpg')
            rows = {r['key']:r for r in archive_preview([root],[archive])['rows']}
            self.assertEqual([rows[k]['status'] for k in keys],
                ['located','quarantined','ambiguous','ambiguous','ambiguous','ambiguous','ambiguous',
                 'unmapped','unmapped','ambiguous','ambiguous'])
            copy = rows[keys[0]]['copies'][0]
            self.assertEqual((copy['post'],copy['position'],copy['evidence']),('19',None,'Matched by ImgBB image ID in filename'))

    def test_reuse_inventory_for_new_listing_and_detect_changed_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            post = root/'images'/'Post 10'
            post.mkdir(parents=True)
            archive = root/'history.db'
            report = root/'report.sqlite3'
            with closing(sqlite3.connect(archive)) as db, db:
                db.execute('CREATE TABLE archive(entry TEXT PRIMARY KEY)')
                db.execute("INSERT INTO archive VALUES ('pixhost314')")
            photo = post/'IMG_0314.jpg'
            photo.write_bytes(b'original')
            inventory = ArchiveInventory([post.parent],[archive])
            self.assertEqual(reconcile_archive(inventory,report)['counts']['unmapped'],1)
            url = 'https://forums.socialmediagirls.com/posts/10/'
            with closing(sqlite3.connect(report)) as db, db:
                preview.initialize(db,'one',url)
                preview.record(db,dict(post=url,key='pixhost314',name=photo.name,position=1),preview.Evidence(root,{},[]))
                preview.record(db,dict(post=url,complete_names=True),None)
            expected = archive_preview([post.parent],[archive],report)
            with patch('download_intake.read_archive',side_effect=AssertionError), patch('download_intake.os.walk',side_effect=AssertionError):
                self.assertIs(inventory.current(),inventory)
                self.assertEqual(reconcile_archive(inventory,report),expected)
            self.assertEqual(expected['counts']['ambiguous'],1)
            photo.rename(post/'renamed.jpg')
            refreshed = inventory.current()
            self.assertEqual(reconcile_archive(refreshed,report)['counts']['unmapped'],1)
            with closing(sqlite3.connect(archive)) as db, db:
                db.execute("INSERT INTO archive VALUES ('pixhost315')")
            self.assertEqual(refreshed.current().keys,{'pixhost314','pixhost315'})
            Path(str(archive)+'-wal').write_bytes(b'pending')
            with self.assertRaisesRegex(ValueError,'active download'):
                refreshed.current()

    def test_distinctive_host_filenames_and_scoped_source_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            post = root / "Mikayla-Images-By-Post-ImagePond" / "Post 10"
            post.mkdir(parents=True)
            archive = root / "history.db"
            report = root / "report.sqlite3"
            keys = ["imagepond6pola1fzlgy", "imagepondholiday", "imagepond9g7gc4argpt",
                    "imagepond9g7gc4argpt-p2", "pixhost314", "pixhost315", "pixhost316",
                    "pixhost317", "pixhost318", "pixhost319", "pixhost320"]
            with closing(sqlite3.connect(archive)) as db, db:
                db.execute("CREATE TABLE archive(entry TEXT PRIMARY KEY)")
                db.executemany("INSERT INTO archive VALUES (?)", [(k,) for k in keys])
            accepted = "6pOla1fzLGY_0HCUg6dh.jpg"
            photos = [accepted, "Holiday_Q2BxX1af.jpg", "9G7Gc4ARgpT_T3fQ4cdX.jpg",
                      "85200a44a015e1c98834aba1.jpg", "IMG_0315.jpg", "15dca44fe017c2a82e.jpg",
                      "a873561b3a3924f873e.jpg", "a873561b3a3924f873e.1.jpg",
                      "0123456789abcdefdead.jpg", "0123456789abcdefdeadbeef.jpg"]
            for name in photos:
                (post / name).write_bytes(b"photo")
            post_url = "https://forums.socialmediagirls.com/posts/10/"
            evidence = preview.Evidence(root, {}, [])
            with closing(sqlite3.connect(report)) as db, db:
                preview.initialize(db, "one", post_url)
                for key, name in zip(keys[4:], [photos[3], photos[4], photos[5], photos[5], photos[6], photos[8], photos[9]]):
                    url = post_url if key not in ("pixhost319", "pixhost320") else post_url.replace("10/",key[-3:]+"/")
                    preview.record(db, dict(key=key, post=url, name=name, position=4), evidence)
                preview.record(db, dict(post=post_url, complete_names=True), evidence)
                preview.record(db, dict(post=post_url.replace("10/","319/"), complete_names=True), evidence)
                db.commit()
                preview.initialize(db, "two", post_url)
            rows = {r["key"]:r for r in archive_preview([root],[archive],report)["rows"]}
            self.assertEqual([rows[k]["status"] for k in keys], ["located","ambiguous","ambiguous","unmapped",
                "located","ambiguous","ambiguous","ambiguous","ambiguous","unmapped","unmapped"])
            self.assertEqual(rows["pixhost314"]["copies"][0]["evidence"],"Source post and filename")
            self.assertEqual(rows["imagepondholiday"]["copies"],[])
            self.assertTrue(rows["imagepondholiday"]["candidates"])
            twin = post.parent / "Post 22" / accepted
            twin.parent.mkdir()
            twin.write_bytes(b"other")
            same_length = archive_preview([root], [archive])
            self.assertEqual(next(r["status"] for r in same_length["rows"] if r["key"] == keys[0]), "ambiguous")
            (post / accepted.replace("0HCUg6dh","1HCUg6dh")).write_bytes(b"other upload")
            again = {r["key"]:r for r in archive_preview([root],[archive],report)["rows"]}
            self.assertEqual(again["imagepond6pola1fzlgy"]["status"],"ambiguous")

    def test_read_only_multi_post_and_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "history.sqlite3"
            keys = ["goonboxShared", "goonboxRemoved", "goonboxGone", "goonboxEmpty",
                    "instagram12345678901", "imagepondUnmapped", "goonboxBoth", "pixeldrainBoth", "socialmediagirlsforum19/i12_header"]
            with sqlite3.connect(archive) as db:
                db.execute("CREATE TABLE archive(entry TEXT PRIMARY KEY)")
                db.executemany("INSERT INTO archive VALUES (?)", [(k,) for k in keys])
            db.close()
            def add(name, contents=b"historical"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(contents)
            add("2025-04-03 - Post 19/sun (Shared).jpg")
            add("2025-04-03 - Post 19/19_04_12_header.png")
            add("2025-04-04 - Post 31/crop (Shared).jpg")
            add("Instagram-Test/2025-04-03 - Post abcDEF123/12345678901_2.mp4")
            add("_Duplicate_Review_Quarantine/id/Post 19/q (Removed).jpg")
            add("Post 19/empty (Empty).jpg", b"")
            add("Post 19/poster (Both).jpg")
            add("Post 19/pending.fdash-audio.mp4")
            before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}
            report = archive_preview([root, root / "Post 19"], [archive, archive])
            self.assertEqual(report["counts"], dict(located=3, quarantined=1, unlocated=1, unmapped=1, check_file=1, ambiguous=2))
            by_key = {r["key"]: r for r in report["rows"]}
            self.assertEqual({r["post"] for r in by_key["goonboxShared"]["copies"]}, {"19", "31"})
            self.assertEqual(by_key["instagram12345678901"]["copies"][0]["position"], 2)
            self.assertEqual(by_key[keys[-1]]["copies"][0]["position"], 4)
            self.assertEqual(report["partial_streams"], 1)
            self.assertEqual(before, {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()})
            Path(str(archive) + "-wal").write_bytes(b"active")
            with self.assertRaisesRegex(ValueError, "active download"):
                read_archive(archive)
