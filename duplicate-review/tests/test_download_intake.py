import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from download_intake import archive_preview, read_archive


class HistoricalArchiveTests(unittest.TestCase):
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
