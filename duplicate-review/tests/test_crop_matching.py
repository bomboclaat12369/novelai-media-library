import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import ImageOps, ImageEnhance
from engine import Engine
from test_engine import artwork

class CropTests(unittest.TestCase):
    def test_high_contrast_corner_on_muted_frame_requires_manual_review(self):
        from PIL import ImageDraw
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ref, inc = root/'ref', root/'incoming'
            ref.mkdir()
            inc.mkdir()
            frame = ImageEnhance.Contrast(artwork(21)).enhance(.38)

            def save(path, color, ink, title, quality, changed=False):
                image = frame.copy()
                draw = ImageDraw.Draw(image)
                draw.rectangle((506, 5, 635, 70), fill=color)
                draw.text((511, 13), title, fill=ink, font_size=15)
                if changed:
                    draw.ellipse((290, 300, 315, 315), fill='#4d5868')
                image.save(path, quality=quality)

            save(ref/'source.jpg', '#163050', 'white', 'First source', 92)
            save(inc/'copy.jpg', '#fee9ce', 'black', 'Second tag', 70)
            engine = Engine(root/'state')

            def scan(mode, incoming=inc):
                engine.start([str(incoming)], [str(ref)], mode, workers=1)
                engine.thread.join(30)
                self.assertEqual(engine.status['phase'], 'Scan complete')
                return engine.groups()['groups']

            self.assertFalse(scan('strict'))
            group, = scan('balanced')
            with engine.db() as db:
                self.assertTrue(db.execute('SELECT kind FROM pairs').fetchone()[0].startswith('Review only'))
            self.assertEqual(engine.preview_exact(include_pixels=True)['count'], 0)
            engine.start_verified(engine.revision, preview=True)
            engine.thread.join(30)
            self.assertTrue(engine.status['phase'].startswith('No verified'))
            engine.dismiss_group(group['id'], engine.revision)
            self.assertFalse(scan('balanced'))
            other = root/'other'
            other.mkdir()
            save(other/'different.jpg', '#fee9ce', 'black', 'Second tag', 70, changed=True)
            self.assertFalse(scan('broad', other))

    def test_changing_top_right_source_mark_in_balanced_scan(self):
        from PIL import ImageDraw
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ref, inc = root/'ref', root/'incoming'
            ref.mkdir()
            inc.mkdir()
            def save(path, title, color, seed, quality):
                image = artwork(seed)
                draw = ImageDraw.Draw(image)
                draw.rectangle((548, 4, 635, 34), fill=color)
                draw.text((552, 10), title, fill='white')
                image.save(path, quality=quality)
            save(ref/'first.jpg','Source A','navy',1,95)
            save(inc/'second.jpg','Other logo','darkred',1,78)
            save(inc/'different.jpg','Other logo','darkred',765,78)
            engine=Engine(root/'state')
            engine.start([str(inc)],[str(ref)],'balanced')
            engine.thread.join(30)
            self.assertEqual(engine.status['phase'],'Scan complete')
            group,=engine.groups()['groups']
            self.assertEqual({Path(f['path']).name for f in engine.groups(group['id'])['files']},
                             {'first.jpg','second.jpg'})
            self.assertEqual(engine.preview_exact(include_pixels=True)['count'],0)

    def test_crops_mirrors_rotation_brightness_and_negative(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); inc=root/'incoming';ref=root/'reference';inc.mkdir();ref.mkdir()
            image=artwork();image.save(ref/'original.png')
            cropped=image.crop((60,100,600,800))
            cropped.save(inc/'crop.jpg',quality=78)
            ImageOps.mirror(cropped).save(inc/'mirror.jpg')
            cropped.rotate(90,expand=True).save(inc/'rotate.jpg')
            ImageEnhance.Brightness(cropped).enhance(1.15).save(inc/'bright.jpg')
            artwork(765).save(inc/'different.jpg')
            e=Engine(root/'state');e.start([str(inc)],[str(ref)],'broad');e.thread.join(30)
            self.assertEqual(e.status['phase'],'Scan complete',e.status)
            groups=e.groups()['groups'];self.assertEqual(len(groups),1)
            files=e.groups(groups[0]['id'])['files']
            self.assertEqual({Path(r['path']).name for r in files},{'original.png','crop.jpg','mirror.jpg','rotate.jpg','bright.jpg'})
            self.assertEqual(e.preview_exact(include_pixels=True)['count'],0)
            with patch('crop_match.describe',side_effect=AssertionError('cache missed')):
                e.start([str(inc)],[str(ref)],'broad');e.thread.join(30)
            self.assertEqual(e.status['errors'],0)
    def test_corner_overlays_are_review_only(self):
        from PIL import ImageDraw
        import crop_match as cm
        def features(im):
            return cm.unpack(cm.describe(im))
        original=artwork()
        marked=original.copy()
        draw=ImageDraw.Draw(marked)
        for x in (0,530):
            for y in (0,780):
                draw.rectangle((x,y,x+110,y+60),fill='white')
        a,b=features(original),features(marked)
        self.assertIsNone(cm.verify(a,b,'strict'))
        self.assertIn('Review only · matching image under corner overlays',cm.verify(a,b,'balanced'))
        self.assertIsNone(cm.verify(features(artwork(765)),b,'broad'))

    def test_decode_failure_is_visible_incomplete_scan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inc=root/'incoming';inc.mkdir();(inc/'bad.jpg').write_bytes(b'broken')
            e=Engine(root/'state');e.start([str(inc)],[],'broad');e.thread.join(10)
            self.assertIn('incomplete',e.status['phase'])
            self.assertEqual(e.view()['coverage']['discovered'],1)
            self.assertEqual(e.view()['coverage']['scanned'],0)
    def test_feature_failure_does_not_remove_exact_matching(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inc=root/'incoming';inc.mkdir();artwork().save(inc/'a.png');(inc/'b.png').write_bytes((inc/'a.png').read_bytes())
            e=Engine(root/'state')
            with patch('crop_match.describe',side_effect=RuntimeError('feature failure')):
                e.start([str(inc)],[],'broad');e.thread.join(10)
            self.assertIn('incomplete',e.status['phase'])
            self.assertEqual(e.view()['stats']['total'],2)
            self.assertEqual(e.preview_exact(include_pixels=True)['count'],1)

if __name__=='__main__':unittest.main()
