"""Disposable 3,000-photo gallery for the Finish this shoot browser test."""
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from PIL import Image, ImageDraw

from test_organizer import fixture
from app import make_server
from engine import sha256, stat_key
from library_bridge import LibraryClient


def large_post(root, bulk, count=3000):
    folder = root / 'images' / 'Original post'
    folder.mkdir()
    ids = {}
    for position in range(1, count + 1):
        path = folder / f'Photo {position:04d}.jpg'
        image = Image.new('RGB', (32, 48), (position % 256, position // 256, 129))
        ImageDraw.Draw(image).text((1, 16), str(position), fill='white')
        image.save(path)
        digest = sha256(path)
        ids[position] = digest
        origin = {'key': 'post:shoot-browser', 'kind': 'forum', 'label': 'Disposable large post', 'path': str(path)}
        origins = [origin]
        if position == 1500:
            origins.append(dict(origin, key='post:shoot-browser-copy', label='Another recorded post'))
        bulk.current['source_catalog'][digest] = {
            'id': digest, 'sha': digest, 'path': str(path), 'stamp': stat_key(path), 'origins': origins,
            'sources': {item['key']: item for item in origins}, 'copies': [], 'reference': False,
        }
    bulk.persist()
    return ids


with tempfile.TemporaryDirectory() as folder, patch.object(
    LibraryClient, 'request', side_effect=ValueError('Offline test library.')
):
    root = Path(folder)
    engine, bulk, organizer, small_ids = fixture(root)
    ids = large_post(root, bulk)
    organizer.bound = None
    organizer.bind()
    organizer.mutate('save', {'job': 'fixture-job', 'revision': 0, 'name': 'Range Destination',
                              'ids': [small_ids[12]]})
    server = make_server(engine)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        print(json.dumps({'url': f'http://127.0.0.1:{server.server_port}/organizer',
                          'ids': {position: ids[position] for position in range(1497, 1611)},
                          'other': small_ids[6], 'member': small_ids[12],
                          'folder': str(root)}), flush=True)
        sys.stdin.readline()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
