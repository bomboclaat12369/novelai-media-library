"""Disposable Workbench and Library with synthetic feed, media, stream status and vectors."""
import json
from pathlib import Path
import sys

import numpy as np

from test_individual_imports import IndividualHTTPTests
from test_engine import artwork
from download_queue import PreparedVideo
from engine import sha256, stat_key
import auto_download

posts = {}


def listing(source, *args):
    # Strict matching needs two independent comparison posts outside each draft.
    for post in range(101, 104):
        for position in range(1, 5 if post==101 else 4):
            yield dict(url=source['url']+'#post'+str(post), post=str(post), date='2026-01-03',
                       key=f'imagetwistabcdef{post}{position}', num=position, name=f'{post}_{position}.jpg', ext='jpg')
    yield dict(url=source['url']+'#post104', post='104', date='2026-01-03',
               key='imagetwistabcdef1041', num=1, name='held.mp4', ext='mp4')


def transfer(row, folder, install):
    path = folder / row['name']
    if row['ext']=='mp4':
        path.write_bytes(b'test hold')
        return path
    post = int(row['post'])
    # One lower quality copy in the first post.
    artwork(post*10+row['num']%3).save(path, 'JPEG', quality=74 if row['num']==4 else 94)
    posts[sha256(path)] = post
    return path


class Encoder:
    def __init__(self, store): pass
    def _prepare(self, ident): pass
    def _prepare_scene(self, ident): pass
    def _encode(self, path):
        vector = np.zeros(768, np.float32)
        vector[posts[sha256(path)]] = 1
        return vector
    def _encode_scene(self, path): return np.stack([self._encode(path)]*2)


def seed_paged_draft(org, folder):
    catalog = org.bulk.current['source_catalog']
    for n in range(1, 26):
        path = folder / f'item-{n:02d}.jpg'
        artwork(n).save(path)
        key = sha256(path)
        source = dict(key='post:page', kind='forum', label='Paged draft', path=str(path))
        catalog[key] = dict(id=key, sha=key, path=str(path), stamp=stat_key(path),
                            origins=[source], sources={source['key']:source}, copies=[], existing_sets=[])
    org.bulk.persist()
    org.bound = None
    org.bind()
    ids = list(catalog)
    draft = dict(id='paged', name='Paged draft', members=ids, auto_members=ids, auto_pending=ids)
    with org.db() as db:
        db.execute('INSERT INTO sets VALUES (?,?,?)',(org.scope,'paged',json.dumps(draft)))


auto_download.listing = listing
auto_download.feeds.transfer = transfer
auto_download.validate_media = lambda path: PreparedVideo(path, '.mp4', 'No audio') if path.suffix=='.mp4' else '.jpg'
auto_download.installation = lambda state: None
fixture = IndividualHTTPTests()
fixture.setUp()
try:
    org = fixture.server.organizer
    empty = Path(fixture.temp.name) / 'fresh'
    empty.mkdir()
    org.bulk.current['config']['roots'] = [str(empty)]
    org.bulk.current.update(source_catalog={}, library_sets={}, inventory={})
    org.bulk.persist()
    org.bound = None
    org.bind()
    org.model()
    org.encoder_type = Encoder
    if '--paged-draft' in sys.argv:
        seed_paged_draft(org, empty)
    print(json.dumps({'url': f'http://127.0.0.1:{fixture.server.server_port}/organizer'}), flush=True)
    for line in sys.stdin:
        if line.strip() != 'verify':
            break
        library = fixture.store.data
        by_id = {m['id']:m['sha256'] for m in library['media']}
        print(json.dumps(dict(sets=[[by_id[i] for i in s['media_ids']] for s in library['sets']],
                              media=list(by_id.values()),
                              main=[m['id'] for m in library['media'] if m['in_all']])), flush=True)
finally:
    fixture.tearDown()
