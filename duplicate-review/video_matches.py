"""Local video samples ranked against the active collection's photo Sets."""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import tracking
from engine import linked, sha256, stat_key

RECIPE = 'video-set-v2'
MIN_SCORE = .62
MAX_SAMPLES = 24


def decode(tool, path, *args):
    proc = subprocess.run([tool, '-hide_banner', '-nostdin', *args], capture_output=True,
                          timeout=45, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return proc.stdout, proc.stderr.decode(errors='replace')


def duration(tool, path):
    _, log = decode(tool, path, '-i', str(path))
    m = re.search(r'Duration:\s*(\d+):(\d+):([\d.]+)', log)
    if not m:
        raise ValueError('Could not read the video duration.')
    seconds = int(m[1])*3600 + int(m[2])*60 + float(m[3])
    if not 0 < seconds <= 7*86400:
        raise ValueError('Unsupported duration.')
    return seconds


def timestamps(seconds):
    # Sample throughout the clip, with early and late coverage even on long videos.
    count = min(MAX_SAMPLES, max(5, math.ceil(seconds/8)), max(1, math.ceil(seconds*2)))
    if count == 1:
        return [0.]
    trim = min(.5, seconds*.06)
    return np.linspace(trim, seconds-trim, count).tolist()


def sample(tool, path, at):
    # showinfo records the actual decoded PTS, including variable-rate sources.
    data, log = decode(tool, path, '-copyts', '-start_at_zero', '-ss', str(at), '-i', str(path),
                       '-map', '0:V:0', '-an', '-sn', '-frames:v', '1', '-vf',
                       "scale='min(640,iw)':'min(640,ih)':force_original_aspect_ratio=decrease,showinfo",
                       '-q:v', '3', '-f', 'image2pipe', '-c:v', 'mjpeg', 'pipe:1')
    m = re.search(r'\bpts_time:\s*([0-9.eE+-]+)', log)
    if not m or not data.startswith(b'\xff\xd8') or not math.isfinite(float(m[1])):
        raise ValueError('Could not decode this frame.')
    return max(0., float(m[1])), data


def weighted(raw):
    v = raw.reshape(3, 768)
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms <= 0).any():
        raise ValueError('Invalid visual analysis.')
    return (v / norms * np.sqrt(np.array([.45, .35, .20], np.float32))[:, None]).ravel()


def photos(org, group):
    if group.get('in_purgatory') or group.get('library_review_id'):
        return []
    return [i for i in group['members'] if i in org.catalog and i not in org.discarded
            and not org.catalog[i].get('quarantine_only')
            and org.catalog[i].get('media_type', 'image') == 'image']


def post_keys(item):
    keys = {key for key,src in item.get('sources',{}).items() if src.get('kind') in ('forum','instagram')}
    # Carousel exports often retain the shortcode but lose the source directory.
    for path in [item.get('path',''), item.get('name',''), item.get('download_name','')]:
        stem = re.sub(r'^[0-9a-f]{32}_', '', Path(path or '').stem)
        m = re.fullmatch(r'([A-Za-z0-9_-]{11})_\d{1,3}', stem)
        if m and not m[1].isdigit():
            keys.add('carousel:'+m[1])
    return keys


def center(matrix, mean):
    # Subtract features shared across this character's photos (e.g. a recurring
    # studio wall). Keep the three model outputs normalized independently.
    x = (matrix-mean).reshape(len(matrix),3,768)
    norms = np.linalg.norm(x,axis=2,keepdims=True)
    return ((x/np.maximum(norms,1e-8))*np.sqrt(np.array([.7,.2,.1],np.float32))[None,:,None]).reshape(len(matrix),-1)


def rank(groups, ids, matrix, frames, index=None, post_ids=()):
    """Find consistent shoot matches and preserve isolated strong moments."""
    videos = np.stack([v for _,v in frames])
    if index is None:
        scores = videos @ matrix.T
    else:
        mean, centered = index
        scores = center(videos,mean) @ centered.T
    lookup = {key: n for n, key in enumerate(ids)}
    rows = []
    for group in groups:
        cols = [lookup[i] for i in group['members'] if i in lookup]
        if not cols:
            continue
        block = scores[:,cols]
        best = block.max(axis=1)
        peak = int(best.argmax())
        same_post = [i for i in group['members'] if i in post_ids and i in lookup]
        visual = best[peak] >= (.12 if index is not None else MIN_SCORE)
        if not same_post and not visual:
            continue
        order = sorted(range(len(frames)), key=lambda n: -float(best[n]))
        evidence = []
        for n in order:
            seconds = frames[n][0]
            if (best[n] < max(.06,best[peak]-.18) and evidence) or any(abs(seconds-e['seconds']) < .5 for e in evidence):
                continue
            hits = [ids[cols[k]] for k in np.argsort(-block[n])[:3] if block[n,k] >= best[n]-.16]
            evidence.append(dict(seconds=seconds, photos=hits, similarity=round(float(best[n]), 4)))
            if len(evidence) == 4:
                break
        score = .90*block.mean(axis=0).max() + .10*best[peak]
        rows.append(dict(target=group['id'], name=group['name'], score=round(float(score), 4),
                         evidence=evidence, under_review=bool(group.get('under_review')),
                         visual=bool(visual), source_photos=same_post[:3], library_id=group.get('library_id')))
    rows.sort(key=lambda r: (not r['visual'], -r['score']))
    # Keep the top visual matches even when a mixed post suggests another Set.
    selected = rows[:3]
    if rows:
        peak = max(rows,key=lambda r:r['evidence'][0]['similarity'])
        if peak not in selected and peak['evidence'][0]['similarity'] >= .25:
            selected.append(peak)
    for row in rows:
        if row['source_photos'] and row not in selected:
            selected.append(row)
            break
    return selected


def new_encoder(org, base, model_root):
    class Encoder(base):
        def update(self, ident, **fields):
            if 'phase' in fields:
                with org.lock:
                    org.job['phase'] = fields['phase']

        def _check_cancel(self, ident):
            check(org)

    enc = Encoder(SimpleNamespace(root=model_root, _hash_file=sha256))
    enc._prepare('video')
    enc._prepare_scene('video')
    return enc


def check(org):
    if org.cancel.is_set():
        raise InterruptedError('Video scan paused. Completed analysis is saved.')


def embedding(encoder, source):
    raw = np.concatenate((encoder._encode(source), encoder._encode_scene(source).reshape(-1))).astype(np.float32)
    return raw, weighted(raw)


def cache_key(path, stamp, recipe):
    return hashlib.sha256(json.dumps([RECIPE, recipe, str(path), stamp]).encode()).hexdigest()


def scan_clip(org, db, tool, path, stamp, encode):
    key = cache_key(path, stamp, org.recipe)
    frames = []
    saved = db.execute('SELECT seconds, vector FROM samples WHERE clip=? ORDER BY seconds', (key,)).fetchall()
    if saved:
        return key, [(t, np.frombuffer(v, dtype=np.float32)) for t,v in saved], True
    seen = set()
    samples = []
    for at in timestamps(duration(tool, path)):
        check(org)
        try:
            seconds, image = sample(tool, path, at)
        except ValueError:
            continue
        if seconds in seen:
            continue
        seen.add(seconds)
        _, vector = encode(io.BytesIO(image))
        samples.append((key, seconds, vector.tobytes(), image))
        frames.append((seconds, vector))
    if not frames:
        raise ValueError('No readable frames in this video.')
    if stat_key(path) != stamp:
        raise ValueError('Video changed during analysis.')
    with db:
        db.executemany('INSERT OR REPLACE INTO samples VALUES (?,?,?,?)', samples)
    return key, frames, False


def start(org, body, helpers):
    with org.lock, org.bulk.lock:
        org.bind()
        org.check_collection_idle(body)
        if body.get('scope') != org.scope:
            raise ValueError('Reopen videos for the current collection.')
        requested = body.get('ids')
        if not isinstance(requested, list) or not requested or len(requested) > 10000:
            raise ValueError('Choose at least one video.')
        if any(not isinstance(i, str) or i not in org.video_files for i in requested):
            raise ValueError('Refresh the video list.')
        clips = {i: org.video_files[i] for i in requested}
        at = body.get('at')
        if at is not None:
            if len(clips)!=1 or not isinstance(at,(int,float)) or not math.isfinite(at) or not 0<=at<=7*86400:
                raise ValueError('Choose one video and a valid timestamp.')
        from bulk.sources import source_of
        sources = {}
        for i,path in clips.items():
            item = org.intake_videos.get(str(path)) or getattr(org,'library_videos',{}).get(i)
            if not item:
                src = source_of(str(path),move=org.engine.source_move)
                item = {'sources':{src['key']:src}}
            sources[i] = post_keys(dict(item,path=str(path)))
        groups = [dict(g, members=photos(org,g)) for g in org.sets().values()]
        items = {i: org.catalog[i] for g in groups for i in g['members']}
        if not items:
            raise ValueError('This collection needs a Set with at least one available photo.')
        known = {i: org.vector_by_id[i] for i in items if i in org.vector_by_id}
        model_root = Path(org.bulk.current.get('model_root') or org.engine.state_dir/'bulk-models')
        scan = dict(token=uuid.uuid4().hex, scope=org.scope, job=org.bound[0], results={}, clips=clips,
                    phase='Preparing Set photos', running=True, total=len(clips), reused=0,
                    photos=len(items), missing=0, samples=0)
        # A hand-picked comparison must not throw away a completed batch.
        prior = getattr(org,'video_scan',None)
        if len(clips)==1 and prior and prior['scope']==org.scope and prior['job']==org.bound[0]:
            for key,row in prior['results'].items():
                if key not in clips and prior['clips'][key]==org.video_files.get(key):
                    scan['results'][key] = row
                    scan['samples'] += row.get('sampled',0)
            scan['clips'] = {i:org.video_files[i] for i in [*scan['results'],*clips]}
            scan['total'] = len(scan['clips'])
        scan['at'] = at
        org.video_scan = scan
        org.cancel.clear()
        org.job = dict(phase=scan['phase'], running=True, done=0, total=len(clips), issues=[], eta_seconds=None)
        org.thread = threading.Thread(target=run, args=(org,scan,helpers,model_root,groups,items,known,sources), daemon=True)
        org.thread.start()
        return status(org,body)


def run(org, scan, helpers, model_root, groups, items, known, sources):
    def update(phase, **fields):
        with org.lock:
            scan.update(phase=phase, **fields)
            org.job.update(phase=phase, done=len(scan['results']))

    encoder = None
    def encode(source):
        nonlocal encoder
        if encoder is None:
            encoder = new_encoder(org, org.model(), model_root)
        return embedding(encoder,source)

    todo = []
    try:
        tool = helpers()['local_video_tool'](org.engine.state_dir/'video-tools')
        todo = [i for i in items if i not in known]
        for index, ident in enumerate(todo):
            check(org)
            update(f'Analyzing Set photos · {index+1} of {len(todo)}')
            item = items[ident]
            try:
                path = Path(item['path'])
                if linked(path) or stat_key(path) != item['stamp']:
                    update(scan['phase'], missing=scan['missing']+1)
                    continue
                raw, vector = encode(path)
                if stat_key(path) != item['stamp']:
                    raise ValueError('Photo changed.')
                with org.bulk.db() as db:
                    db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)',(item['sha'],org.recipe,raw.tobytes()))
                known[ident] = vector
            except InterruptedError:
                raise
            except (OSError,ValueError) as exc:
                if encoder is None and not isinstance(exc,FileNotFoundError):
                    raise
                update(scan['phase'], missing=scan['missing']+1)
        if not known:
            raise ValueError('No Set photos could be analyzed. Check the saved inventory.')
        ids = list(known)
        matrix = np.stack(list(known.values()))
        mean = matrix.mean(axis=0)
        index_data = (mean,center(matrix,mean)) if len(ids)>=12 else None
        by_post = {}
        for i in ids:
            for post in post_keys(items[i]):
                by_post.setdefault(post,set()).add(i)
        with closing(sqlite3.connect(org.engine.state_dir/'video-samples.sqlite3')) as db:
            db.execute('CREATE TABLE IF NOT EXISTS samples(clip TEXT,seconds REAL,vector BLOB,image BLOB,PRIMARY KEY(clip,seconds))')
            for index, (ident,path) in enumerate(scan['clips'].items()):
                if ident in scan['results']:
                    continue
                check(org)
                update('Comparing your frame' if scan['at'] is not None else f'Checking video {index+1} of {scan["total"]}')
                try:
                    if linked(path) or not path.is_file():
                        raise ValueError('Missing or linked video.')
                    stamp = stat_key(path)
                    key, frames, reused = scan_clip(org,db,tool,path,stamp,encode)
                    post_ids = {i for post in sources[ident] for i in by_post.get(post,()) if len(by_post.get(post,()))<=40}
                    choices = rank(groups,ids,matrix,frames,index_data,post_ids)
                    result = dict(id=ident, stamp=stamp, key=key, choices=choices, sampled=len(frames))
                    if scan['at'] is not None:
                        check(org)
                        try:
                            picked = helpers()['video_frame_data'](path,scan['at'],org.engine.state_dir/'video-tools',capture=True)
                            t = picked['seconds']
                            vector = next((v for s,v in frames if s==t),None)
                            if vector is None:
                                _,vector = encode(io.BytesIO(picked['image']))
                            if stat_key(path)!=stamp:
                                raise ValueError('The video changed. Scan again.')
                            extra = rank(groups,ids,matrix,[(t,vector)],index_data)
                            for group in extra:
                                group['manual'] = True
                            result.update(picked=t,choices=extra+choices,manual_key=key+'-manual')
                            with db:
                                db.execute('DELETE FROM samples WHERE clip=?',(result['manual_key'],))
                                db.execute('INSERT INTO samples VALUES (?,?,?,?)',(result['manual_key'],t,vector.tobytes(),picked['image']))
                        except InterruptedError:
                            raise
                        except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
                            result['manual_error'] = str(exc)
                except InterruptedError:
                    raise
                except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
                    result = dict(id=ident, choices=[], error=str(exc))
                    reused = False
                with org.lock:
                    scan['results'][ident] = result
                    scan['reused'] += int(reused)
                    scan['samples'] += result.get('sampled',0)
        update('Video scan complete')
    except InterruptedError:
        update('Paused · scan again to reuse completed analysis')
    except Exception as exc:
        update('Scan stopped · '+str(exc))
    finally:
        with org.lock, org.bulk.lock:
            scan['running'] = org.job['running'] = False
            org.job['done'] = len(scan['results'])
            if todo:
                org.load_vectors()


def current(org, body):
    scan = getattr(org,'video_scan',None)
    if (not scan or scan['scope'] != org.scope or scan['job'] != org.bound[0]
            or body.get('job') != scan['job'] or body.get('scope') != scan['scope']
            or body.get('token',scan['token']) != scan['token']):
        raise ValueError('Video results changed. Reopen video matching.')
    return scan


def status(org,body):
    with org.lock:
        if not body.get('token') and (not getattr(org,'video_scan',None) or org.video_scan['scope']!=org.scope or org.video_scan['job']!=org.bound[0]):
            return {}
        scan = current(org,body)
        start_at = max(0,int(body.get('offset',0)))
        rows = list(scan['results'].values())
        return {k:scan[k] for k in ('token','total','running','phase','reused','photos','missing','samples')} | {
            'done':len(rows),'rows':[{k:v for k,v in r.items() if k not in ('stamp','key','manual_key')} for r in rows[start_at:start_at+100]]}


def evidence(org, body):
    scan = current(org, body)
    ident = body.get('id')
    result = scan['results'].get(ident)
    path = scan['clips'].get(ident)
    if (not result or not path or path != org.video_files.get(ident) or linked(path)
            or stat_key(path) != result.get('stamp')):
        raise ValueError('Video changed. Scan it again.')
    manual = body.get('manual') in (True,'1')
    choice = next((g for g in result['choices'] if g['target']==body.get('target') and bool(g.get('manual'))==manual),None)
    sample = next((e for e in choice['evidence'] if e['seconds']==float(body.get('seconds',-1))),None) if choice else None
    if not sample or body.get('token') != scan['token']:
        raise ValueError('Choose a suggested timestamp.')
    return result, choice, sample, path


def preview(org,body):
    with org.lock:
        result, choice, frame, _ = evidence(org,body)
        key = result['manual_key'] if choice.get('manual') else result['key']
    with closing(sqlite3.connect(org.engine.state_dir/'video-samples.sqlite3')) as db:
        row = db.execute('SELECT image FROM samples WHERE clip=? AND seconds=?',(key,frame['seconds'])).fetchone()
    if not row:
        raise ValueError('Scan the video again to rebuild its preview.')
    return row[0]


def library_videos(org):
    """Only the linked girl's live video originals. Never take paths from a client."""
    config = (org.bulk.current or {}).get('config',{})
    owner, instance = config.get('character_id'), config.get('library_instance')
    if not owner or not instance:
        return {}
    client = org.engine.library
    if client.request('/api/tracking/status')['instance'] != instance:
        raise ValueError('The connected Library changed.')
    root = Path(client.request('/api/health')['library_root']).resolve()
    library = client.request('/api/library')
    assigned = {i for g in library.get('sets',[]) for i in g.get('media_ids',[])}
    out = {}
    for item in library.get('media',[]):
        if item.get('character_id') != owner or item.get('media_type') != 'video':
            continue
        if item.get('in_purgatory') or item.get('in_review') or not item.get('stored_rel'):
            continue
        path = root/item['stored_rel']
        if not path.resolve().is_relative_to(root/'media') or not path.is_file() or linked(path):
            continue
        out['library:'+item['id']] = dict(path=path, digest=item['sha256'],
            name=item.get('original_name') or path.name, assigned=item['id'] in assigned,
            seconds=(item.get('video_match_frame') or {}).get('seconds'))
    return out


def add_library(org, rows, assigned, references):
    org.library_videos = {}
    try:
        org.library_videos = library_videos(org)
    except (OSError, ValueError, KeyError, TypeError):
        return 'Could not check Library videos. Source videos are still available.'
    known = {}
    for row in rows:
        path = str(org.video_files[row['id']])
        record = references.get(path) or org.intake_videos.get(path)
        try:
            if record and record.get('sha') and record.get('stamp') == stat_key(Path(path)):
                known[record['sha']] = row
        except OSError:
            continue
    for key, entry in org.library_videos.items():
        path = entry['path']
        if entry['digest'] in known:
            row = known[entry['digest']]
            row['assigned'] |= entry['assigned']
            continue
        if path in org.video_files.values():
            continue
        org.video_files[key] = path
        record = references.get(str(path),{})
        rows.append(dict(id=key, name=entry['name'], source='Media Library', library=True,
                         assigned=entry['assigned'] or 'video:'+entry['digest'] in assigned,
                         frame_seconds=record.get('frame_seconds',entry['seconds'])))
    return ''


def prepare_approval(org, body, helpers):
    with org.lock, org.bulk.lock:
        org.bind()
        org.check_collection_idle(body)
        result, choice, frame, path = evidence(org,body)
        stamp = result['stamp']
        library = getattr(org,'library_videos',{}).get(body['id'])
        saved = next((r for r in org.catalog.values() if r.get('media_type')=='video' and r['path']==str(path)),None)
    digest = sha256(path)
    connected = library_videos(org)
    if library and (connected.get(body['id']) != library or library['digest'] != digest):
        raise ValueError('Library video changed. Refresh the queue.')
    copies = [v for v in connected.values() if v['digest']==digest]
    if any(v['assigned'] for v in copies):
        raise ValueError('This Library video changed or already belongs to a Set.')
    # A hand-selected reference survives approval. Evidence keeps the match time separately.
    if saved and saved['sha']==digest:
        record = saved
    else:
        seconds = next((v['seconds'] for v in copies if v['seconds'] is not None),frame['seconds'])
        capture = helpers()['video_frame_data'](path,seconds,org.engine.state_dir/'video-tools',capture=True)
        record = org.video_record(path,stamp,digest,capture)
        if library:
            src = dict(key=body['id'], label='Media Library', kind='library', path=str(path), quarantine=False)
            record.update(reference=True, sources={src['key']:src}, origins=[src])
    with org.lock, org.bulk.lock:
        org.check_collection_idle(body)
        evidence(org,body)
        return org.mutate('approve-video',body,video_record=record)


def approve(org,db,state,body,record):
    if not record:
        raise ValueError('Review the suggested video first.')
    _, choice, frame, path = evidence(org,body)
    groups = org.sets(include_discarded=True)
    target = choice['target']
    group = groups.get(target)
    if (not group or group['name'] != choice['name'] or group.get('library_id')!=choice['library_id']
            or not set(frame['photos']).issubset(photos(org,group))):
        raise ValueError('The matching Set changed. Run the scan again.')
    for ident in frame['photos']:
        photo = org.catalog[ident]
        if stat_key(Path(photo['path'])) != photo['stamp']:
            raise ValueError('A matching photo changed. Refresh the inventory.')
    ident = record['id']
    if ident in org.discarded or db.execute('SELECT 1 FROM discarded WHERE hash=?',(record['sha'],)).fetchone():
        raise ValueError('This video has been discarded.')
    if any(ident in g['members'] for g in groups.values()):
        raise ValueError('This video is already assigned. No membership was changed.')
    prior = db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(org.scope,target)).fetchone()
    existing = db.execute('SELECT data FROM video_references WHERE scope=? AND sha=?',(org.scope,record['sha'])).fetchone()
    if existing and json.loads(existing[0])['analysis_sha'] != record['analysis_sha']:
        raise ValueError('A saved video frame changed. Refresh the queue.')
    state['undo'] = dict(action='set',id=target,previous=prior[0] if prior else None,
                         selection=state.get('selection',[]),video_match=record['sha'],
                         video_previous=existing[0] if existing else None)
    db.execute('INSERT OR REPLACE INTO video_references VALUES (?,?,?)',(org.scope,record['sha'],json.dumps(record)))
    group['members'].append(ident)
    group['removed_members']=[i for i in group.get('removed_members',[]) if i!=ident]
    group['updated']=time.time()
    if body.get('hold_for_review') is True:
        org.set_review_status(db,group,True,'approve-video')
        state['undo']['set_review']=True
    db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(org.scope,target,json.dumps(group)))
    tracking.journal().event(db,'decision.video_set_match',org.scope,dict(
        video_sha=record['sha'], target=target, library_id=group.get('library_id'), recipe=RECIPE,
        model=org.recipe, reference_seconds=record['frame_seconds'], evidence=frame,manual_timestamp=bool(choice.get('manual')),
        source_photos=choice['source_photos'], matched_hashes=[org.catalog[i]['sha'] for i in frame['photos']]))


def undo(org,db,action):
    digest = action['video_match']
    if action['video_previous']:
        db.execute('INSERT OR REPLACE INTO video_references VALUES (?,?,?)',(org.scope,digest,action['video_previous']))
    else:
        db.execute('DELETE FROM video_references WHERE scope=? AND sha=?',(org.scope,digest))
    tracking.journal().event(db,'decision.undo_video_set_match',org.scope,dict(video_sha=digest,target=action['id']))
