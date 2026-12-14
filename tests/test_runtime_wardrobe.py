"""Local wardrobe data, recovery and stale editor checks."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import runpy

runtime = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'runtime-src' / 'companion-runtime.pyw'))


class WardrobeTests(unittest.TestCase):
    def test_private_import_edit_and_full_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            store = runtime['LibraryStore'](Path(temp))
            owner = store.add_character('Example')['id']
            folder = store.root / 'media' / '.wardrobe'
            folder.mkdir(parents=True)
            image = b'opaque fixture'
            digest = hashlib.sha256(image).hexdigest()
            source = folder / (digest + '.png')
            source.write_bytes(image)
            row = dict(id='a'*32, owner=owner, photos=[dict(asset=digest, label='Model')],
                       title='Example', kind='Top', standard='Original')
            pack = folder / 'catalog.json'
            meta = dict(schema=1, store='other library', items=[row])
            pack.write_text(json.dumps(meta))
            with self.assertRaises(ValueError):
                store.wardrobe({}, opening=True)
            self.assertNotIn('_wardrobe', store.data)
            meta['store'] = hashlib.sha256(store.data['_tracking_store'].encode()).hexdigest()
            pack.write_text(json.dumps(meta))
            saved, = store.wardrobe({}, opening=True)['items']
            self.assertNotIn('_wardrobe', store.public_library())
            result = store.wardrobe(dict(saved, notes='Scene 2', favorite=True, standard='Edited'))
            self.assertEqual(result['item']['original']['standard'], 'Original')
            with self.assertRaises(ValueError):
                store.wardrobe(saved)
            fresh, = store.wardrobe({}, opening=True)['items']
            self.assertTrue(fresh['favorite'])
            self.assertEqual(fresh['notes'], 'Scene 2')
            self.assertEqual(fresh['standard'], 'Edited')
            backup = store.create_checkpoint({'include_media':True})
            self.assertIn('media/.wardrobe/' + source.name, backup['manifest']['files'])
            store.wardrobe(dict(fresh, notes='Changed'))
            source.unlink()
            preview = store.checkpoint_preview({'id':backup['id']})
            store.checkpoint_restore(preview)
            self.assertEqual(store.wardrobe_asset(digest).read_bytes(), image)
            self.assertEqual(store.wardrobe({}, opening=True)['items'][0]['notes'], 'Scene 2')
