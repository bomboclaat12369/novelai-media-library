"""Disposable mixed post and cross-post candidates for the browser test."""
import copy
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from test_organizer import fixture
from app import make_server
from engine import sha256, stat_key
from library_bridge import LibraryClient


LARGE = 'post:shoot-browser'
LARGE_LABEL = 'Disposable large post'
FOLLOW = 'post:shoot-browser-follow-up'
FOLLOW_LABEL = 'Disposable follow-up post'
COPY = 'post:shoot-browser-copy'


def add_photo(bulk, path, position, source, label, original):
    colors = (40, 118, 170) if source == LARGE else (165, 120, 64)
    image = Image.new('RGB', (32, 48), colors)
    ImageDraw.Draw(image).text((1, 16), str(position), fill='white')
    image.putpixel((0, 0), (position % 251, position // 251, colors[0]))
    image.save(path, format='PNG')
    digest = sha256(path)
    origin = {'key': source, 'kind': 'forum', 'label': label, 'path': str(path.with_name(original))}
    bulk.current['source_catalog'][digest] = {
        'id': digest, 'sha': digest, 'path': str(path), 'stamp': stat_key(path),
        'origins': [origin], 'sources': {source: origin}, 'copies': [], 'reference': False,
    }
    return digest


def large_post(root, bulk, count=3072):
    folder = root / 'images' / 'Original post'
    folder.mkdir()
    ids = []
    for position in range(1, count + 1):
        original = f'Photo {position:04d}.png'
        # The gallery defaults to similarity order and starts with the first
        # keeper filename. Its recorded original name is much deeper in the post.
        keeper = {1498: 'Alternate keeper 1.png', 1499: 'Alternate keeper 2.png',
                  1500: 'A focus.png'}.get(position, original)
        digest = add_photo(bulk, folder / keeper, position, LARGE, LARGE_LABEL, original)
        ids.append(digest)
        if position == 1500:
            item = bulk.current['source_catalog'][digest]
            copy_origin = dict(item['sources'][LARGE], key=COPY, label='Another recorded post',
                               path=str(folder / 'Alternate post name.png'))
            item['origins'].append(copy_origin)
            item['sources'][COPY] = copy_origin
    return ids


def groups_snapshot(organizer):
    return {
        group['name']: {'id': group['id'], 'members': group['members'],
                        'held': group.get('under_review', False)}
        for group in organizer.sets().values()
    }


with tempfile.TemporaryDirectory() as folder, patch.object(
    LibraryClient, 'request', side_effect=ValueError('Offline test library.')
):
    root = Path(folder)
    engine, bulk, organizer, small_ids = fixture(root)
    ids = large_post(root, bulk)
    follow = root / 'images' / 'Follow-up post'
    follow.mkdir()
    candidates = [
        add_photo(bulk, follow / filename, position, FOLLOW, FOLLOW_LABEL, filename)
        for position, filename in enumerate(('Match.png', 'Decoy.png'), 1)
    ]
    vectors = np.zeros((3, 768), np.float32)
    vectors[:, 27] = 1
    with bulk.db() as db:
        db.executemany('INSERT OR REPLACE INTO vectors VALUES (?,?,?)', (
            (ident, organizer.recipe, vectors.tobytes())
            for ident in [ids[1499], small_ids[12], *candidates]
        ))
    bulk.persist()
    organizer.bound = None
    organizer.bind()
    for name, members, held in (
        ('Range Destination', [small_ids[12], ids[1541]], False),
        ('Held shoot', [ids[1531], small_ids[16]], True),
    ):
        organizer.mutate('save', {'job': 'fixture-job', 'revision': organizer.state()['revision'],
                                  'name': name, 'ids': members, 'hold_for_review': held})
    organizer.mutate('post_evidence', {'job': 'fixture-job', 'revision': organizer.state()['revision'],
                                      'id': LARGE, 'ignored': True})
    server = make_server(engine)
    server.organizer.bind()
    initial_catalog = copy.deepcopy(server.organizer.catalog)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        print(json.dumps({
            'url': f'http://127.0.0.1:{server.server_port}/organizer',
            'ids': {position: ids[position - 1] for position in range(1497, 1611)},
            'other': small_ids[6], 'member': small_ids[12], 'candidates': candidates,
            'initial': groups_snapshot(server.organizer), 'largeLabel': LARGE_LABEL,
            'followLabel': FOLLOW_LABEL, 'largePost': LARGE, 'copyPost': COPY,
        }), flush=True)
        for line in sys.stdin:
            if line.strip() != 'snapshot':
                break
            current = server.organizer
            result = {
                'selection': current.state().get('selection', []),
                'sets': groups_snapshot(current),
                'sourceRecordsIntact': current.catalog == initial_catalog,
                'orderIntact': current.ordered(current.posts[LARGE]['ids'], 'original', LARGE) == ids,
                'filesIntact': all(Path(row['path']).is_file() and sha256(Path(row['path'])) == row['sha']
                                   for row in initial_catalog.values()),
            }
            print(json.dumps(result), flush=True)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
