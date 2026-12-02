from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from archive_post_images import PostImages
from download_intake import archive_preview
from download_queue import DownloadQueue
from download_source_preview import save_forum_listing


class ForumFilenameTests(unittest.TestCase):
    def test_misplaced_image_and_shared_filenames(self):
        parser = PostImages()
        def embed(key,name):
            parser.feed(f'<a href="https://imagepond.net/i/{key}"><img src="https://media.imagepond.net/media/images/{name}"></a>')
        embed('coast','Portrait_12345678.jpg')
        embed('coast','Coast_87654321.jpeg')
        self.assertEqual(parser.original('imagepondcoast')[0],'Coast_87654321.jpeg')
        embed('another','Coast_87654321.jpg')
        self.assertEqual(parser.original('imagepondcoast'),(None,None))

    def test_conflicts_extension_validation_and_replaced_post(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            root=base/'collection'
            post=root/'Post 19'
            post.mkdir(parents=True)
            queue=DownloadQueue(base/'intake','fixture')
            archive=base/'archive.sqlite3'
            key='imagepondcoast'
            with closing(sqlite3.connect(archive)) as db, db:
                db.execute('CREATE TABLE archive(entry TEXT PRIMARY KEY)')
                db.execute('INSERT INTO archive VALUES(?)',(key,))
            name='Coast_87654321.jpeg'
            url='https://forums.socialmediagirls.com/posts/19/'
            source=dict(key=key,position=3,name=name,embedded_original='https://media.imagepond.net/media/images/'+name)
            listing=queue.directory/'source-preview/report.sqlite3'
            def status():
                return archive_preview([root],[archive],listing)['rows'][0]['status']
            save_forum_listing(queue,url,[source])
            path=post/'Coast_87654321.jpg'
            path.write_bytes(b'wrong type')
            self.assertEqual(status(),'ambiguous')
            path.write_bytes(b'\xff\xd8\xfffixture')
            self.assertEqual(status(),'located')
            alternative=post/name
            alternative.write_bytes(path.read_bytes())
            self.assertEqual(status(),'ambiguous')
            alternative.unlink()
            numbered=post/'Coast_87654321.1.jpeg'
            numbered.write_bytes(path.read_bytes())
            self.assertEqual(status(),'ambiguous')
            numbered.unlink()
            save_forum_listing(queue,url,[])
            self.assertEqual(status(),'unmapped')
