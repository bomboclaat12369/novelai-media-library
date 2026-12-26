"""Read native detail from one live duplicate pair. Never open a client-supplied path."""
import base64
from contextlib import closing, contextmanager, ExitStack
import hashlib
import io
import json
from pathlib import Path
import sqlite3

from PIL import Image, ImageOps

import auto_duplicates
from bulk.history_matching import RECIPE
from download_posts import database
from engine import EXTENSIONS, QUARANTINE, linked, pair_key, sha256, stat_key
from same_photo import is_still


TILE = 360
REGIONS = {'center', 'top-left', 'top-right', 'bottom-left', 'bottom-right'}
FIELDS = {'review': {'group','revision'}, 'move': {'token','revision'},
          'upgrade': {'token','revision','group'}, 'auto': {'job','pair','expected'}, 'history': {'job'}}
STALE = 'This comparison is no longer available. Refresh the duplicate review.'
CHANGED = 'An original changed, moved or is unavailable. Refresh the duplicate review.'
INDIRECT = 'Choose two photos with a direct pending match.'


class Unavailable(ValueError):
    pass


def require(condition, message=STALE):
    if not condition:
        raise Unavailable(message)


def regular(path):
    require(path.is_absolute() and path.resolve(strict=True)==path and not linked(path) and path.is_file(),CHANGED)


@contextmanager
def readonly(path):
    # Ordinary read-only SQLite can still create -wal and -shm files.
    # Never bypass newer uncheckpointed rows with an immutable reader.
    def stamp():
        regular(path)
        for suffix in ('-wal','-journal'):
            extra = Path(str(path)+suffix)
            require(not extra.exists() or not extra.stat().st_size,'Review is busy. Try comparing again when it finishes.')
        return stat_key(path)
    before = stamp()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        yield db
    require(stamp()==before)


def checked(row):
    path = Path(row['path'])
    require(path.suffix.lower() in EXTENSIONS,CHANGED)
    regular(path)
    require(stat_key(path)==row['stamp'] and ('size' not in row or path.stat().st_size==row['size']),CHANGED)
    return path


def tile(row, role, region):
    # Decode the bytes that passed the digest check, never a second open by filename.
    path = checked(row)
    maximum = 64 * 1024 * 1024
    require(path.stat().st_size <= maximum, 'Use Open original for images over 64 MiB.')
    with path.open('rb') as stream:
        data = stream.read(maximum+1)
    require(len(data)<=maximum and hashlib.sha256(data).hexdigest()==row['sha'],CHANGED)
    with Image.open(io.BytesIO(data)) as im:
        require(is_still(im),'Only still images can be compared.')
        require(im.width*im.height<=48_000_000,'Use Open original for photos over 48 megapixels.')
        ImageOps.exif_transpose(im,in_place=True)
        width,height = im.size
        require(width==row.get('w',width) and height==row.get('h',height),CHANGED)
        w,h = min(width,TILE),min(height,TILE)
        x = (width-w)//2 if region=='center' else width-w if region.endswith('right') else 0
        y = (height-h)//2 if region=='center' else height-h if region.startswith('bottom') else 0
        patch = im.crop((x,y,x+w,y+h)).convert('RGBA')
    # Fresh RGB buffer drops paths, profiles and EXIF from the output.
    rgb = Image.new('RGB', (w,h), 'white')
    rgb.paste(patch, mask=patch.getchannel('A'))
    buf = io.BytesIO()
    rgb.save(buf,format='PNG')
    result = dict(width=width,height=height,role=role,x=x,y=y,w=w,h=h,
                  png=base64.b64encode(buf.getvalue()).decode('ascii'))
    if role=='library' and row.get('_current_status'):
        result['replacement_status'] = row['_current_status']
    return result


def check_library(engine, row, owner, media, *, instance=None, metadata=None, config=None):
    require(owner and owner!='*' and media)
    if metadata is None:
        require(instance and engine.library.request('/api/tracking/status')['instance']==instance)
    catalog = engine.library.catalog(owner)
    root = Path(catalog['root'])
    if metadata is not None:
        require(metadata['library_id']==config['library_id']==catalog['library_id']
                and config['library_character'] in (owner,'*') and root==Path(config['library_root'])==Path(row['root'])
                and (not metadata.get('stable_library_id') or metadata['stable_library_id']==catalog.get('stable_library_id')))
    hits = [f for f in catalog['files'] if f['id']==media]
    require(len(hits)==1 and hits[0]['character_id']==owner and hits[0]['sha']==row['sha']
            and Path(hits[0]['path'])==Path(row['path']) and root in Path(row['path']).parents)
    status = hits[0].get('replacement_status')
    row['_current_status'] = status if status in ('manual','automatic','cleared','unflagged') else None


def eligible_pair_key(db, engine, rows, *, original=None):
    key = pair_key(*(original or rows),engine.source_move)
    hashes = tuple(sorted(r['sha'] for r in rows))
    require(not db.execute('SELECT 1 FROM ignored WHERE key=?',(key,)).fetchone()
            and not db.execute('SELECT 1 FROM separations WHERE a=? AND b=?',hashes).fetchone())
    return key


def scan_pair(engine,db,body):
    mode = body['mode']
    ids = (body['left'],body['right'])
    require(all(type(i) is int for i in ids) and type(body['revision']) is int
            and body['revision']==engine.revision and engine.groups_cache)
    cache = engine.groups_cache
    group = cache['membership'][ids[0]]
    require(cache['membership'][ids[1]]==group and type(body.get('group',group)) is int
            and group==body.get('group',group))
    members = next(g['files'] for g in cache['groups'] if g['id']==group)
    config = json.loads(db.execute("SELECT value FROM settings WHERE key='config'").fetchone()[0])
    require(config.get('scan_kind')=='folders')
    rows = []
    for i in ids:
        record = db.execute('SELECT * FROM files WHERE id=? AND moved=0',(i,)).fetchone()
        prior = next(r for r in members if r['id']==i)
        require(record and all(prior[k]==record[k] for k in ('path','stamp','sha','root','reference','library','w','h','size')))
        rows.append(dict(record))
    key = eligible_pair_key(db,engine,rows)
    pair = db.execute('SELECT a,b,decision,kind FROM pairs WHERE key=?',(key,)).fetchone()
    if pair:
        require(pair['decision'] is None and {pair['a'],pair['b']}==set(ids))
    if mode=='review':
        require(pair,INDIRECT)
    else:
        # A visual preview may independently verify two non-adjacent group members.
        plan = engine.verified_plan
        require(plan and plan['revision']==engine.revision and body['token']==plan['token']
                and (not pair or not pair['kind'].startswith('Review only')))
        upgrade = mode=='upgrade'
        matches = ([(u['source'],u['current']) for u in plan['upgrades'] if u['group']==group]
                   if upgrade else [(m['keeper'],m['target']) for m in plan['moves'] if m['proof']=='same_photo'])
        require(any((a['id'],b['id'])==ids and (a['sha'],b['sha'])==tuple(r['sha'] for r in rows)
                    for a,b in matches))
        require((not rows[0]['reference'] and rows[1]['library']) if upgrade else not rows[1]['reference'])
    roles = []
    for row in rows:
        path,root = Path(row['path']),Path(row['root'])
        require(root in path.parents and QUARANTINE not in path.parts)
        if row['library']:
            meta = json.loads(row['library'])
            require(row['reference'])
            check_library(engine,row,meta['character_id'],meta['id'],metadata=meta,config=config)
            roles.append('library')
        else:
            require(str(root) in config['reference' if row['reference'] else 'incoming']
                    and not (config.get('library_root') and Path(config['library_root']) in path.parents))
            roles.append('reference' if row['reference'] else 'workbench')
    require('workbench' in roles)
    return rows,roles


def current_job(bulk,body,db):
    job = bulk.current
    require(job and body['job'] and job['id']==body['job'] and not job['running'])
    active = db.execute("SELECT data FROM jobs WHERE id=(SELECT value FROM preferences WHERE key='active_job')").fetchone()
    saved = json.loads(active[0])
    require(saved['id']==job['id'] and not saved['running'] and job.get('collection_id')
            and saved.get('collection_id')==job['collection_id']
            and all(saved['config'].get(k)==job['config'].get(k) for k in ('roots','character_id','library_instance')))
    return job


@contextmanager
def download_pair(engine,job,body):
    ids = (body['left'],body['right'])
    file = database(engine.state_dir,job)
    with readonly(file) as db:
        owner = db.execute("SELECT entity,value FROM tracking_heads WHERE kind='download.collection'").fetchall()
        require(len(owner)==1 and owner[0][0]==json.loads(owner[0][1])['collection']==job['collection_id'])
        status = db.execute("SELECT payload FROM auto_status WHERE id=1").fetchone()
        require(not status or not json.loads(status[0]).get('running'))
        require(body['expected']==auto_duplicates.summary(db)['undo']
                and not db.execute("SELECT 1 FROM auto_actions WHERE state IN ('moving','restoring')").fetchone())
        key = body['pair']
        saved = db.execute('SELECT a,b FROM auto_pairs WHERE id=? AND decision IS NULL',(key,)).fetchone()
        require(saved and set(saved)==set(ids),INDIRECT)
        pair = auto_duplicates.info(db,key)
        require([r['sha'] for r in pair['files']]==list(saved))
        rows = sorted(pair['files'],key=lambda r:ids.index(r['sha']))
        roles = []
        incoming = False
        for row in rows:
            path,sha = Path(row['path']),row['sha']
            require(QUARANTINE not in path.parts and not db.execute('SELECT 1 FROM auto_quarantine WHERE digest=?',(sha,)).fetchone())
            if row['library_id']:
                cfg = job['config']
                check_library(engine,row,cfg['character_id'],row['library_id'],instance=cfg.get('library_instance'))
                role = 'library'
            elif path.parent==file.parent/'files':
                site = db.execute("""SELECT o.filename,s.stamp,r.decision FROM objects o JOIN object_sites s USING(digest)
                       JOIN auto_review r USING(digest) JOIN media m ON m.media_key=r.media_key AND m.digest=o.digest
                       WHERE o.digest=? AND s.external_path IS NULL AND m.status='complete'""",(sha,)).fetchone()
                require(site and site['filename']==path.name==sha+path.suffix and site['stamp']==row['stamp']
                        and site['decision'] in ('duplicate','grouped','pending','accepted'))
                incoming |= site['decision']=='duplicate'
                role = 'download'
            else:
                require(any(Path(r) in path.parents for r in job['config']['roots']))
                require(any(c['path']==str(path) and c['sha']==sha for r in job['source_catalog'].values()
                            if not r.get('quarantine_only') for c in (r,*r.get('copies',()))
                            if not c.get('quarantine')))
                role = 'workbench'
            roles.append(role)
        require(incoming)
        yield rows,roles


def history_pair(engine,db,work,job,body):
    require(job.get('inventory_complete') and job.get('history_match_recipe')==RECIPE)
    ids = (body['left'],body['right'])
    rows = [job['source_catalog'][key] for key in ids]
    require(all(r['id']==i for r,i in zip(rows,ids)))
    target,keeper = sorted(rows,key=lambda r:not r.get('quarantine_only'))
    require(target.get('quarantine_only') and not keeper.get('quarantine_only') and not keeper.get('reference'))
    require(any(m['id']==keeper['id'] for m in job['history_matches'].get(target['sha'],())),INDIRECT)
    status = work.execute('SELECT status FROM origin_review WHERE sha=?',(target['sha'],)).fetchone()
    require(not status or status[0]=='pending')
    origins = target['origins']
    require(len(origins)==1 and origins[0]['quarantine'] and origins[0]['quarantine_path']==target['path'])
    source = Path(origins[0]['original_path'])
    path = Path(target['path'])
    roots = [Path(r) for r in job['config']['roots']]
    require(any(r in Path(keeper['path']).parents for r in roots) and QUARANTINE not in Path(keeper['path']).parts)
    move = db.execute("SELECT id,keeper_sha,keeper_path FROM moves WHERE sha=? AND src=? AND dst=? AND state='moved'",
                      (target['sha'],str(source),str(path))).fetchall()
    require(len(move)==1 and any(r in source.parents and r in path.parents
                                 and path==r/QUARANTINE/move[0]['id']/source.relative_to(r) for r in roots))
    require(not source.exists() and not source.is_symlink() and QUARANTINE not in source.parts)
    if move[0]['keeper_sha'] or move[0]['keeper_path']:
        require(move[0]['keeper_sha']==keeper['sha'] and move[0]['keeper_path']==keeper['path'])
    eligible_pair_key(db,engine,rows,original=[dict(target,path=str(source)),keeper])
    eligible_pair_key(db,engine,rows)
    return rows,['quarantine' if r is target else 'workbench' for r in rows]


def compare(engine,bulk,body):
    """Resolve both halves again on each request. No image cache or cursor writes."""
    try:
        mode,region = body['mode'],body['region']
        require(set(body)==FIELDS[mode]|{'left','right','mode','region'} and region in REGIONS
                and body['left']!=body['right'])
        # Hold the read guards across both decodes. A concurrent queue or
        # journal change invalidates the entire response, including the first tile.
        with engine.lock,bulk.lock,ExitStack() as guards:
            require(not engine.status['running'])
            if mode in ('auto','history'):
                work = guards.enter_context(readonly(bulk.path))
                job = current_job(bulk,body,work)
                db = guards.enter_context(readonly(engine.database))
                if mode=='auto':
                    rows,roles = guards.enter_context(download_pair(engine,job,body))
                    # The download scanner copies exclusions when it runs.
                    # Respect a newer manual separation before showing either crop.
                    eligible_pair_key(db,engine,rows)
                else:
                    rows,roles = history_pair(engine,db,work,job,body)
            else:
                db = guards.enter_context(readonly(engine.database))
                rows,roles = scan_pair(engine,db,body)
            require(rows[0]['path']!=rows[1]['path'])
            left,right = (tile(r,role,region) for r,role in zip(rows,roles))
            for r in rows:
                require(sha256(checked(r))==r['sha'],CHANGED)
            return dict(region=region,left=left,right=right)
    except Unavailable:
        raise
    except Exception:
        # Never echo database paths, Library responses, or image decoder diagnostics.
        raise Unavailable(STALE) from None
