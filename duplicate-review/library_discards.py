"""Consume checked Set deletions once per Library. Restore remains a local decision."""
import hashlib
import json
import re
import time
from functools import lru_cache
from pathlib import Path

from engine import linked, sha256, stat_key


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS library_discards(
        store TEXT,owner TEXT,event TEXT,hash TEXT,data TEXT,
        PRIMARY KEY(store,owner,event,hash))""")


def batch_key(store, owner, event):
    return 'library-set:' + hashlib.sha256(json.dumps([store,owner,event]).encode()).hexdigest()


def receive(db, scope, owner, catalog):
    """Reconcile one complete, identity-checked catalog inside the organizer transaction."""
    store = catalog['stable_library_id']
    feed = catalog['workbench_discards']
    if not store or not owner or not isinstance(feed,dict):
        raise ValueError('Incomplete Library discard information.')
    existing = {(e,h) for e,h in db.execute(
        'SELECT event,hash FROM library_discards WHERE store=? AND owner=?',(store,owner))}
    live = {m.get('sha') for m in catalog['files']}
    wanted = {}
    for event,group in feed.items():
        if group['owner'] != owner:
            raise ValueError('Discard belongs to another collection.')
        for photo in group['photos']:
            digest = photo['sha256']
            if re.fullmatch('[a-f0-9]{64}',digest) and digest not in live:
                wanted[event,digest] = (group,photo)
    added = removed = 0
    for event,digest in existing - wanted.keys():
        # Undo may only retract the exact disposition created by this event.
        removed += db.execute('DELETE FROM discarded WHERE hash=? AND batch=?',
                              (digest,batch_key(store,owner,event))).rowcount
        db.execute('DELETE FROM library_discards WHERE store=? AND owner=? AND event=? AND hash=?',
                   (store,owner,event,digest))
    for (event,digest),(group,photo) in wanted.items():
        if (event,digest) in existing:
            continue
        metadata = json.dumps(dict(created=time.time(),ids=[digest],scope=scope,source=group['source'],
                                   library_photo=photo['id'],deleted_at=group['at'],event=event))
        db.execute('INSERT INTO library_discards VALUES (?,?,?,?,?)',(store,owner,event,digest,metadata))
        added += db.execute('INSERT OR IGNORE INTO discarded VALUES (?,?,?)',
                            (digest,batch_key(store,owner,event),metadata)).rowcount
    return added,removed


@lru_cache(maxsize=8192)
def verified(path, stamp, digest):
    return sha256(path)==digest and stat_key(path)==stamp


def readable(item):
    try:
        path=Path(item['path'])
        return (not item.get('quarantine_only') and not linked(path) and path.is_file()
                and stat_key(path)==item['stamp'])
    except (OSError,ValueError):
        return False


def sync(org,owner,catalog):
    if 'workbench_discards' not in catalog or not catalog.get('stable_library_id'):
        return
    with org.db() as db:
        if (not catalog['workbench_discards'] and not org.retired_discards and
                not db.execute('SELECT 1 FROM library_discards WHERE store=? AND owner=? LIMIT 1',
                               (catalog['stable_library_id'],owner)).fetchone()):
            return
        db.execute('BEGIN IMMEDIATE')
        receive(db,org.scope,owner,catalog)
    # Retained Library originals cover Library-only images and missing sources.
    # Preserve a real post and its order when replacing a missing read path.
    for ident,prior in org.discard_fallbacks.items():
        if prior is None:
            org.catalog.pop(ident,None)
        else:
            org.catalog[ident]=prior
    org.discard_fallbacks={}
    feed=catalog['workbench_discards']
    org.retired_discards={group['source']:{m['sha256'] for m in group['photos']} for group in feed.values()}
    if feed:
        media=Path(catalog['root'])/'media'
        by_sha={row.get('sha'):key for key,row in org.catalog.items()}
        for group in feed.values():
            for photo in group['photos']:
                digest=photo['sha256']
                ident=by_sha.get(digest,digest)
                prior=org.catalog.get(ident)
                if prior and (prior['sha']!=digest or (not prior.get('reference') and readable(prior)) or prior.get('quarantine_only')):
                    continue
                try:
                    path=Path(catalog['root'])/photo['stored_rel']
                    if (not path.is_relative_to(media) or path.resolve()!=path or linked(path)
                            or not path.is_file() or not verified(path,stat_key(path),digest)):
                        continue
                except (OSError,ValueError):
                    continue
                source=dict(key='library-discard:'+photo['id'],kind='library',label='Recovered from Library',
                            path=str(path),quarantine=False)
                item=dict(prior or dict(id=ident,sha=digest,sources={source['key']:source},
                                       origins=[source],copies=[]))
                item.update(path=str(path),stamp=stat_key(path),reference=False,discard_recovery=True)
                org.discard_fallbacks[ident]=prior
                org.catalog[ident]=item
    org.load_dispositions()
