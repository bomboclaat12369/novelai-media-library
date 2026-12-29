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
import zlib
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import tracking
import video_outfits
from bulk import clothing
from engine import linked, sha256, stat_key

SAMPLE_RECIPE = 'video-set-visible-v3'
RECIPE = 'video-set-outfit-v5'
MIN_SCORE = .62
MAX_SAMPLES = 24


def decode(tool, path, *args):
    proc = subprocess.run([tool, '-hide_banner', '-nostdin', *args], capture_output=True,
                          timeout=45, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return proc.stdout, proc.stderr.decode(errors='replace')


def stepped_frame_key(stamp, frame):
    # A path can be replaced while a decoded still is on screen.
    key = hashlib.sha256(f"{stamp}:{frame['seconds']}:".encode())
    key.update(frame['image'])
    return key.hexdigest()


def check_stepped_frame(body, stamp, frame):
    if 'step_key' in body and body['step_key'] != stepped_frame_key(stamp,frame):
        raise ValueError('The paused picture changed. Reopen the video and select the frame again.')


def duration(tool, path, *, timeline=None):
    _, log = decode(tool, path, '-i', str(path))
    m = re.search(r'Duration:\s*(\d+):(\d+):([\d.]+)', log)
    if not m:
        raise ValueError('Could not read the video duration.')
    if timeline is not None:
        # Automatic JPEG timestamps were normalized by -start_at_zero. The
        # manual decoder and MP4 player keep the original presentation clock.
        start = re.search(r'\bstart:\s*([-+0-9.eE]+)',log[m.end():].partition('\n')[0])
        timeline['origin'] = float(start[1]) if start and math.isfinite(float(start[1])) else None
        from organizer import runtime_helpers
        timeline['track'] = runtime_helpers()['video_stream_override'](log)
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


def sample(tool, path, at, track='0:V:0'):
    # showinfo records the actual decoded PTS, including variable-rate sources.
    data, log = decode(tool, path, '-copyts', '-start_at_zero', '-ss', str(at), '-i', str(path),
                       '-map', track, '-an', '-sn', '-frames:v', '1', '-vf',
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


def focused_scores(frames, matrix, index, focused=None):
    videos = np.stack([v for _,v in frames])
    if index is None:
        queries, gallery = videos, matrix
    else:
        mean, gallery = index[:2]
        queries = center(videos,mean)

    def unit(x):
        return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-8)

    photos = unit(gallery[:,:768])
    outfit = unit(queries[:,:768]) @ photos.T
    context = unit(queries[:,768:1536]) @ unit(gallery[:,768:1536]).T
    detail = outfit
    if focused is not None:
        # The stored full-frame features are weighted before centering.
        crop = np.stack(focused)*np.sqrt(np.float32(.45))
        if index is not None:
            crop -= mean[:768]
        detail = unit(crop) @ photos.T
    if matrix.shape[1] != 2304:
        return outfit,detail,.67*outfit+.28*detail+.05*context
    # A crop can lose the distinguishing part of an outfit. Compare the
    # same full view's garment, color and pattern against each photo too.
    profiles = index[2] if index is not None and len(index)>2 else clothing.view_details(matrix)
    cues = clothing.detail_support(clothing.view_details(videos), profiles)
    outer = unit(queries[:,1536:]) @ unit(gallery[:,1536:]).T
    # A change of camera or room is common in clips. Let consistent scenery
    # support clothing evidence, never make a match from scenery alone.
    scene = np.clip(.2*(np.maximum(outer,context)-.45),0,.10)
    agreement = .8*outfit + .2*detail
    scores = agreement + np.minimum(cues+scene, np.maximum(agreement,0))
    return outfit,detail,scores


def clip_score(best):
    # The same outfit can turn or briefly leave the shot. Each timestamp
    # may match a different photograph, always within the same Set.
    return .5*best.max(axis=0) + .5*best.mean(axis=0)


def rank(groups, ids, matrix, frames, index=None, post_ids=(), remaining=None, *, focused=None, colors=()):
    """Prioritize clothing across the clip and rescue brief outfit changes."""
    outfit,detail,scores = focused_scores(frames,matrix,index,focused)
    lookup = {key: n for n, key in enumerate(ids)}
    rows = []
    for group in groups:
        cols = [lookup[i] for i in group['members'] if i in lookup]
        if not cols:
            continue
        block = scores[:,cols]
        clothes = outfit[:,cols]
        best = block.max(axis=1)
        peak = int(best.argmax())
        same_post = [i for i in group['members'] if i in post_ids and i in lookup]
        visual = best[peak] >= (.12 if index is not None else MIN_SCORE)
        score = clip_score(best)
        bonus,clue = video_outfits.color_adjustment(group,colors)
        row = dict(target=group['id'], name=group['name'], score=round(float(score)+bonus,4),
                   color_clue=clue,
                   under_review=bool(group.get('under_review')), visual=bool(visual),
                   source_photos=same_post[:3], library_id=group.get('library_id'))
        rows.append((row,cols,float(clothes.mean(axis=0).max()),clothes.max(axis=1),best,detail[:,cols].max(axis=1)))
    if not rows:
        return []
    rows.sort(key=lambda r:-r[0]['score'])
    # Independent lists, no common top-N cut afterwards. A brief outfit
    # change can win a frame even if it loses every whole-clip comparison.
    lead = set(range(min(12,len(rows))))
    outfit_leads = set(sorted(range(len(rows)),key=lambda k:-rows[k][2])[:20])
    color_hits = {k for k,r in enumerate(rows) if 'match' in r[0]['color_clue']}
    color_hits = set(sorted(color_hits)[:8])
    moments = set()
    for column in (3,4,5):
        peaks = np.stack([row[column] for row in rows])
        winners = np.argsort(-peaks,axis=0,kind='stable')[:3]
        for n in range(len(frames)):
            for k in winners[:,n]:
                if peaks[k,n] > .035:
                    moments.add(k)

    selected = []
    for k,(row,cols,_,strength,best,closeup) in enumerate(rows):
        suggested = bool(row['source_photos'] or k in moments or k in color_hits or
                         ((k in lead or k in outfit_leads) and strength.max()>.035))
        if not suggested and remaining is None:
            continue
        block = scores[:,cols]
        peak = int(best.argmax())
        order = list(np.argsort(-best,kind='stable'))
        evidence = []
        for n in order:
            seconds = frames[n][0]
            if (best[n] < max(.06,best[peak]-.18) and evidence) or any(abs(seconds-e['seconds']) < .5 for e in evidence):
                continue
            hits = [ids[cols[j]] for j in np.argsort(-block[n])[:3] if block[n,j] >= best[n]-.16]
            evidence.append(dict(seconds=seconds, photos=hits, similarity=round(float(best[n]),4)))
            if len(evidence)==4:
                break
        row['evidence'] = evidence
        sustained = k in lead and k in outfit_leads and len(best)>1 and best.mean()>=.7*best[peak]
        row['reason'] = ('Shared post' if row['source_photos'] else
                         'Outfit across the clip' if sustained else
                         'Outfit at this moment' if k in moments else
                         'Possible outfit' if k in outfit_leads else 'Visual similarity')
        if not suggested:
            remaining.append(row)
        else:
            selected.append(row)
    # Keep a source clue and the best outfit-only candidate on the first page.
    best_outfit = max(rows,key=lambda r:r[2])[0]
    for priority in (best_outfit,next((r for r in selected if r['source_photos']),None)):
        if priority in selected[4:]:
            selected.remove(priority)
            selected.insert(3,priority)
    return selected


def compare(groups, ids, matrix, frames, index, post_ids=(), *, manual=False, focused=None, colors=()):
    remaining = []
    choices = rank(groups, ids, matrix, frames, index, post_ids, remaining,focused=focused,colors=colors)
    if manual:
        for group in choices+remaining:
            group['manual'] = True
    # Only send the wider list for the video being inspected.
    more = zlib.compress(json.dumps(remaining,separators=(',',':')).encode(),1) if remaining else None
    return choices, more


def alternatives(result, manual):
    packed = result.get('manual_more' if manual else 'more')
    return json.loads(zlib.decompress(packed)) if packed else []


def expand(org, body):
    with org.lock:
        scan = current(org,body)
        result = scan['results'].get(body.get('id'))
        if not result or body.get('token')!=scan['token']:
            raise ValueError('Reopen video matching.')
        return {'choices':alternatives(result,body.get('manual') is True)}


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
    return hashlib.sha256(json.dumps([SAMPLE_RECIPE, recipe, str(path), stamp]).encode()).hexdigest()


def visible_samples(candidates, limit):
    # Keep strong brief appearances even when most of the clip is unusable.
    # Vary the selected times so a single static shot cannot fill every slot.
    best = max((row[0] for row in candidates), default=0.)
    # Even weak evidence beats a blank frame. For uncertain clips preserve
    # broad temporal coverage instead of insisting on detected color or pose.
    minimum = best * (.57 if best >= .26 else .15)
    pool = [row for row in candidates if row[0] >= minimum]
    chosen = []
    spacing = (candidates[-1][1]-candidates[0][1])/max(1,limit-1) if candidates else 0.
    while pool and len(chosen) < limit:
        def priority(row):
            distance = min((abs(row[1]-old[1]) for old in chosen), default=spacing)
            return row[0] + .17*min(1.,distance/max(.001,spacing))
        top = max(range(len(pool)),key=lambda n:priority(pool[n]))
        chosen.append(pool.pop(top))
    return sorted(chosen, key=lambda row:row[1])


def scan_clip(org, db, tool, path, stamp, encode, detector, crop_feature, *, timeline=None):
    mode = '-pose' if detector.worker else '-center'
    base = cache_key(path, stamp, org.recipe+mode)
    if timeline is None:
        timeline = {}
    # Existing single-track samples need only a one-time metadata probe.
    # Keep first-track rows intact when a different track is the default.
    row = db.execute('SELECT origin,track FROM time_origins WHERE clip=?',(base,)).fetchone()
    if row:
        timeline.update(origin=row[0],track=row[1])
    else:
        timeline['duration'] = duration(tool,path,timeline=timeline)
        if stat_key(path)!=stamp:
            raise ValueError('Video changed during analysis.')
        with db:
            db.execute('INSERT INTO time_origins VALUES (?,?,?)',(base,timeline.get('origin',0.),timeline.get('track')))
    track = timeline.get('track')
    key = base if track is None else f'{base}-track-{track}'
    frames = []
    saved = db.execute('SELECT seconds, vector FROM samples WHERE clip=? ORDER BY seconds', (key,)).fetchall()
    if saved:
        return key, [(t, np.frombuffer(v, dtype=np.float32)) for t,v in saved], True
    seen = set()
    samples = []
    anchors = timestamps(timeline.get('duration') or duration(tool, path))
    # Screen intermediate moments before spending full model inference on them.
    candidates = []
    for at in np.linspace(anchors[0], anchors[-1], 2*len(anchors)-1):
        check(org)
        try:
            seconds, image = sample(tool, path, at) if track is None else sample(tool, path, at, f'0:{track}')
        except ValueError:
            continue
        if seconds in seen:
            continue
        seen.add(seconds)
        colors, crop, quality = detector.analyze(image, inspect_frame=True)
        candidates.append((quality, seconds, image, colors, crop))
    clothing = []
    for _, seconds, image, colors, crop in visible_samples(candidates, len(anchors)):
        check(org)
        detail = crop_feature(crop)
        clothing.append((key+mode+'-v1', seconds, json.dumps(colors), detail.tobytes()))
        _, vector = encode(io.BytesIO(image))
        samples.append((key, seconds, vector.tobytes(), image))
        frames.append((seconds, vector))
    if not frames:
        raise ValueError('No readable frames in this video.')
    if stat_key(path) != stamp:
        raise ValueError('Video changed during analysis.')
    with db:
        db.executemany('INSERT OR REPLACE INTO samples VALUES (?,?,?,?)', samples)
        db.executemany('INSERT OR REPLACE INTO clothing VALUES (?,?,?,?)', clothing)
    return key, frames, False


def available_singles(org, groups, library_only):
    placed = {i for g in groups.values() for i in g['members']}
    placement = org.library_placement or {}
    blocked = set(placement.get('held_hashes',())) | set(placement.get('set_ids_by_sha',{}))
    queued = {r['id'] for r in org.individual_imports()
              if r.get('options',{}).get('destination') in ('review','purgatory')}
    main = placement.get('main') or {}
    return [i for i,r in org.catalog.items() if i not in placed and i not in queued
            and i not in org.discarded and not r.get('existing_sets') and not r.get('quarantine_only')
            and r.get('media_type','image')=='image' and not org.hashes(i).intersection(blocked)
            and (not library_only or main.get(r['sha']))]


def photo_index(ids, known):
    if not ids:
        return None
    matrix = np.stack([known[i] for i in ids])
    mean = matrix.mean(axis=0)
    return matrix, (mean,center(matrix,mean),clothing.view_details(matrix)) if len(ids)>=12 else None


def individual_choices(ids, data, frames, focused, post_ids, manual, details=None, colors=()):
    if not ids:
        return []
    outfit, detail, scores = focused_scores(frames,*data,focused)
    clues = {}
    signals = [outfit,detail]
    if details:
        crops, hues = details
        mean = crops.mean(axis=0) if len(ids)>=12 else 0.
        def unit(x):
            return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-8)
        close = unit(np.stack(focused)-mean) @ unit(crops-mean).T
        scores = .7*scores+.3*close
        signals.append(close)
        for j,palette in enumerate(hues):
            bonus,clue = video_outfits.color_adjustment({'name':'','colors':palette},colors)
            scores[:,j] += bonus*.7
            clues[j]=clue
    scores_overall = clip_score(scores)
    keep = set(np.argsort(-scores_overall)[:24])
    for signal in [*signals,scores]:
        keep.update(np.argsort(-signal,axis=1)[:,:2].ravel())
    keep.update(j for j,i in enumerate(ids) if i in post_ids)
    choices = []
    for j in sorted(keep,key=lambda j:(-float(scores_overall[j]),j)):
        ident = ids[j]
        if scores[:,j].max()<=.035 and ident not in post_ids:
            continue
        evidence=[]
        for n in np.argsort(-scores[:,j]):
            t=frames[n][0]
            if all(abs(t-e['seconds'])>=.5 for e in evidence):
                evidence.append(dict(seconds=t,photos=[ident],similarity=round(float(scores[n,j]),4)))
            if len(evidence)==4:
                break
        choices.append(dict(target='photo:'+ident,photo=ident,manual=manual,name='Individual photo',
                            evidence=evidence,source_photos=[ident] if ident in post_ids else [],
                            reason='Shared post' if ident in post_ids else 'Outfit similarity',
                            color_clue=clues.get(j,''),visual=True,under_review=False))
    return choices


def outfit_details(db, key, frames, encoder, detector, org, picked=None):
    votes,features=[],[]
    for t,_ in frames:
        check(org)
        tag = key+('-pose' if detector.worker else '-center')+'-v1'
        row = db.execute('SELECT colors,vector FROM clothing WHERE clip=? AND seconds=?',(tag,t)).fetchone()
        if row:
            colors,detail = json.loads(row[0]),np.frombuffer(row[1],dtype=np.float32)
        else:
            jpeg = picked if picked is not None else db.execute(
                'SELECT image FROM samples WHERE clip=? AND seconds=?',(key,t)).fetchone()[0]
            colors,crop = detector.analyze(jpeg)
            detail = encoder(crop)
            with db:
                db.execute('INSERT OR REPLACE INTO clothing VALUES (?,?,?,?)',(tag,t,json.dumps(colors),detail.tobytes()))
        votes.append(colors)
        features.append(detail)
    return features,video_outfits.summarize(votes)


def comparison_key(org, groups, items, singles, known, missing, mode):
    """Match only the same ordered, verified gallery and scoring inputs."""
    digest = hashlib.sha256()
    def include(value):
        digest.update(json.dumps(value, separators=(',',':')).encode())
    include((RECIPE, org.recipe, mode, missing, singles))
    for group in groups:
        include([group.get(k) for k in ('id','library_id','name','colors','under_review','members')])
    for ident, item in items.items():
        check(org)
        include((ident,item['sha'],item['path'],item['stamp'],item.get('receipt'),sorted(post_keys(item)),ident in known))
        if ident in known:
            digest.update(known[ident].tobytes())
    return digest.digest()


def completed_rows(org, scan, prior, candidates):
    kept = {}
    if not scan.get('gallery') or scan['gallery'] != prior.get('gallery'):
        return kept
    try:
        if stat_key(org.engine.state_dir/'video-samples.sqlite3') != prior.get('sample_stamp'):
            return kept
    except OSError:
        return kept
    for ident, path in candidates.items():
        check(org)
        row = prior['results'].get(ident)
        if (not row or row.get('error') or row.get('manual_error') or prior['clips'][ident] != path
                or scan['sources'][ident] != prior['sources'][ident]):
            continue
        try:
            if linked(path) or stat_key(path) != row['stamp']:
                continue
        except OSError:
            continue
        kept[ident] = row
    return kept


def receipt_gaps(org, groups):
    """Only fully applied drafts with missing hashes and no inventory Set definition."""
    job = org.bulk.current
    cfg = job.get('config',{})
    if (job.get('organizer_scope') != org.scope or not cfg.get('character_id')
            or not cfg.get('library_instance')):
        return {}
    targets = {g['id']:g['library_id'] for g in groups if g.get('library_id')
               and g['library_id'] not in job.get('library_sets',{})}
    if not targets:
        return {}
    saved = org.sets(include_discarded=True)
    result = {}
    for key,sid in targets.items():
        group = saved.get(key,{})
        if (group.get('library_id') != sid or not group.get('saved') or not group.get('applied_at')
                or sid in org.retired_discards
                or any(group.get(k) for k in ('applied_partial','in_purgatory','library_review_id',
                                              'under_review','purgatory_edited','auto_pending'))):
            continue
        if any(isinstance(i,str) and i not in org.catalog and re.fullmatch('[a-f0-9]{64}',i)
               for i in group['members']):
            result[key] = group
    return result


def receipt_photos(org, gaps):
    """Read-only scan references. A saved member alone cannot establish live membership."""
    if not gaps:
        return {}
    job = org.bulk.current
    cfg = job['config']
    owner, instance = cfg['character_id'], cfg['library_instance']
    placement = org.library_placement or {}
    if (placement.get('key') != (org.scope,owner,instance) or placement.get('instance') != instance
            or not placement.get('rapid_verified') or not placement.get('stable_library_id')):
        return {}
    excluded = set(placement['held_hashes']) | set(org.catalog) | set(org.keeper_aliases)
    for ident in org.catalog:
        excluded.update(org.hashes(ident))
    for saved in org.sets(include_discarded=True).values():
        if saved.get('under_review') or saved.get('in_purgatory') or saved.get('library_review_id'):
            excluded.update(saved['members'])
    for hashes in org.parked.values():
        excluded.update(hashes)
    with org.db() as db:
        last = org._transfer_record(db)
        if last and (last.get('owner') != owner or last.get('instance') != instance):
            return {}
        excluded.update(r[0] for r in db.execute('SELECT hash FROM discarded'))
        excluded.update(r[0] for r in db.execute('SELECT id FROM rejected WHERE scope=?',(org.scope,)))
        for digest,raw in db.execute('SELECT sha,data FROM individual_imports WHERE scope=?',(org.scope,)):
            if json.loads(raw).get('options',{}).get('destination') in ('review','purgatory'):
                excluded.add(digest)
    wanted = {}
    for key,g in gaps.items():
        removed = set(g.get('removed_members',()))
        for digest in g['members']:
            if not isinstance(digest,str) or digest in removed or digest in excluded:
                continue
            if (re.fullmatch('[a-f0-9]{64}',digest) and 'auto-hold:'+digest not in excluded
                    and g['library_id'] in placement['set_ids_by_sha'].get(digest,())):
                wanted.setdefault(digest,[]).append(key)
    if not wanted:
        return {}
    client = org.engine.library
    catalog = client.catalog(owner)
    store = catalog['stable_library_id']
    revision = catalog['revision']
    if (revision is None or revision != placement.get('catalog_revision') or store != placement['stable_library_id']
            or catalog['library_id'] != placement['library_id']):
        return {}
    library = client.request('/api/library')
    if (library['revision'] != revision or client.request('/api/tracking/status')['instance'] != instance
            or Path(client.request('/api/health')['library_root']).resolve()!=Path(catalog['root'])):
        return {}
    groups = {g['id']:g for g in library['sets'] if g.get('character_id')==owner and g.get('kind','set')=='set'
              and not g.get('in_purgatory') and not g.get('under_review')}
    media = {r['id']:r for r in library['media'] if r.get('character_id')==owner
             and r.get('media_type')=='image' and r.get('sha256') in wanted}
    media_root = Path(catalog['root'])/'media'
    refs, seen = {}, set()
    for row in catalog['files']:
        digest = row.get('sha')
        if digest not in wanted:
            continue
        if digest in seen:
            refs.pop(digest,None)
            continue
        seen.add(digest)
        mid = row.get('id')
        photo = media.get(mid)
        if (not mid or not photo or not row.get('path') or row.get('character_id')!=owner or photo.get('sha256')!=digest
                or placement['digests_by_id'].get(mid)!=digest or not photo.get('stored_rel')
                or any(r.get(flag) for r in (photo,row) for flag in
                       ('in_review','in_purgatory','set_under_review','flagged_for_removal'))):
            continue
        targets = []
        for key in wanted[digest]:
            sid = gaps[key]['library_id']
            if sid in row.get('set_ids',()) and mid in groups.get(sid,{}).get('media_ids',()):
                targets.append((key,sid))
        if not targets:
            continue
        path = Path(catalog['root'])/photo['stored_rel']
        try:
            if (not path.is_relative_to(media_root) or path!=Path(row['path']) or path.resolve()!=path
                    or linked(path) or not path.is_file()):
                continue
            refs[digest] = dict(id=digest,sha=digest,path=str(path),stamp=stat_key(path),
                                receipt=(owner,instance,store,mid,sorted(targets)))
        except OSError:
            continue
    return {i:refs[i] for i in wanted if i in refs}


def verified_reference(item, *, fresh=False):
    from library_discards import verified
    path = Path(item['path'])
    if path.resolve()!=path or linked(path) or stat_key(path)!=item['stamp']:
        return False
    if fresh:
        return sha256(path)==item['sha'] and stat_key(path)==item['stamp']
    return verified(path,item['stamp'],item['sha'])


def add_references(org, scan, groups, items, known):
    refs = receipt_photos(org,scan.pop('gaps'))
    by_id = {g['id']:g for g in groups}
    with org.bulk.db() as db:
        for n,(digest,item) in enumerate(refs.items(),1):
            check(org)
            with org.lock:
                scan['phase'] = org.job['phase'] = f'Checking Library photos · {n} of {len(refs)}'
            try:
                if not verified_reference(item):
                    continue
            except OSError:
                continue
            items[digest] = item
            scan['references'][digest] = item
            scan['missing'] -= 1
            for key,_ in item['receipt'][-1]:
                by_id[key]['members'].append(digest)
            cached = db.execute('SELECT data FROM vectors WHERE sha=? AND recipe=?',(digest,org.recipe)).fetchone()
            if cached and cached[0] and len(cached[0])==2304*4:
                try:
                    known[digest] = weighted(np.frombuffer(cached[0],dtype=np.float32))
                except ValueError:
                    pass
    scan['photos'] = len(items)


def start(org, body, helpers):
    with org.lock, org.bulk.lock:
        org.bind()
        org.check_collection_idle(body)
        if org.job['running']:
            raise ValueError('Pause visual analysis before starting video matching.')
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
        prior = getattr(org,'video_scan',None)
        if not (prior and prior['library_only']==(body.get('library_only') is True)
                and prior.get('include_transferred')==(body.get('library_only') is True and body.get('include_transferred') is True)
                and prior['scope']==org.scope and prior['job']==org.bound[0]):
            prior = None
        # A manual frame should retain other current results without rescanning those clips.
        carry = {}
        if len(clips)==1 and prior:
            carry = {k:p for k,p in prior['clips'].items() if k not in clips
                     and k in prior['results'] and p==org.video_files.get(k)}
        for i,path in {**carry,**clips}.items():
            item = org.intake_videos.get(str(path)) or getattr(org,'library_videos',{}).get(i)
            if not item:
                src = source_of(str(path),move=org.engine.source_move)
                item = {'sources':{src['key']:src}}
            sources[i] = post_keys(dict(item,path=str(path)))
        library_only = body.get('library_only') is True
        if library_only and not all(i in getattr(org,'library_videos',{}) for i in clips):
            raise ValueError('Refresh the Library video list.')
        org.refresh_library_placement(force=True,include_rapid=True,include_set_names=True)
        placement = org.library_placement or {}
        if library_only and placement.get('main') is None:
            raise ValueError('Reconnect Media Library to check this collection.')
        all_groups = org.sets()
        live = placement.get('set_ids_by_sha',{})
        groups = [dict(g, members=[i for i in photos(org,g) if not library_only or
                       g.get('library_id') in live.get(org.catalog[i]['sha'],())])
                  for g in all_groups.values() if not g.get('in_purgatory') and not g.get('library_review_id')
                  and (not library_only or g.get('library_id'))]
        singles = available_singles(org,all_groups,library_only)
        items = {i: org.catalog[i] for g in groups for i in g['members']}
        items.update({i:org.catalog[i] for i in singles})
        extended = library_only and body.get('include_transferred') is True
        gaps = receipt_gaps(org,groups) if extended else {}
        if not items and not gaps:
            raise ValueError('No eligible photos. Refresh this collection’s inventory first.')
        known = {i: org.vector_by_id[i] for i in items if i in org.vector_by_id}
        model_root = Path(org.bulk.current.get('model_root') or org.engine.state_dir/'bulk-models')
        outside = 0
        if library_only:
            eligible = {sha for sha,main in placement['main'].items() if main or sha in live}
            eligible.difference_update(placement.get('held_hashes',()))
            outside = len(eligible-{r['sha'] for r in org.catalog.values()})
        scan = dict(gaps=gaps, references={}, include_transferred=extended,
                    token=uuid.uuid4().hex, scope=org.scope, job=org.bound[0], results={}, clips=clips,
                    phase='Preparing Set photos', running=True, total=len(clips), reused=0,
                    photos=len(items), missing=outside, samples=0, library_only=library_only)
        scan.update(paused=False, resumed=0, sources=sources)
        scan['at'] = at
        if at is not None and 'step_key' in body:
            scan['step_key'] = body['step_key']
        org.video_scan = scan
        org.cancel.clear()
        org.job = dict(phase=scan['phase'], running=True, done=0, total=len(clips), issues=[], eta_seconds=None)
        org.thread = threading.Thread(target=run, args=(org,scan,helpers,model_root,groups,items,known,sources,singles,prior,carry), daemon=True)
        org.thread.start()
        return status(org,body)


def run(org, scan, helpers, model_root, groups, items, known, sources, singles, prior, carry):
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

    def crop_feature(source):
        nonlocal encoder
        if encoder is None:
            encoder = new_encoder(org,org.model(),model_root)
        return encoder._encode(source)

    detector = None
    todo = []
    try:
        tool = helpers()['local_video_tool'](org.engine.state_dir/'video-tools')
        if scan['gaps']:
            update('Checking current Library membership')
            add_references(org,scan,groups,items,known)
        # Cached vectors alone do not mean a photo is still available to inspect.
        for n,ident in enumerate(list(known)):
            check(org)
            if n % 64 == 0:
                update(f'Checking saved photos · {n+1} of {len(known)}')
            item = items[ident]
            path = Path(item['path'])
            try:
                if not linked(path) and stat_key(path)==item['stamp']:
                    continue
            except OSError:
                pass
            del known[ident]
        todo = [i for i in items if i not in known]
        for index, ident in enumerate(todo):
            check(org)
            update(f'Analyzing photos · {index+1} of {len(todo)}')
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
            raise ValueError('No photos could be analyzed. Refresh the saved inventory.')
        singles = [i for i in singles if i in known]
        single_index = photo_index(singles,known)
        ids = list(dict.fromkeys(i for g in groups for i in g['members'] if i in known))
        checked = sum(any(i in known for i in group['members']) for group in groups)
        matrix,index_data = photo_index(ids,known) or (None,None)
        by_post = {}
        for i in known:
            for post in post_keys(items[i]):
                by_post.setdefault(post,set()).add(i)
        detector = video_outfits.Clothing(helpers())
        # Resume only an interrupted automatic batch. A completed batch or
        # an explicit single-video request can always be run afresh.
        mode = '-pose' if detector.worker else '-center'
        if not todo:
            scan['gallery'] = comparison_key(org,groups,items,singles,known,scan['missing'],mode)
        resume = prior and prior.get('paused') and len(scan['clips'])>1 and prior['at'] is None
        if resume or carry:
            kept = completed_rows(org, scan, prior, scan['clips'] if resume else carry)
            with org.lock:
                scan['results'].update(kept)
                if carry:
                    scan['clips'] = {**{k:carry[k] for k in kept}, **scan['clips']}
                scan['total'] = len(scan['clips'])
                scan['samples'] = sum(r['sampled'] for r in kept.values())
                scan['resumed'] = len(kept)
                scan['reused'] = len(kept)
                org.job.update(done=len(kept),total=scan['total'])
        prior = None
        with closing(sqlite3.connect(org.engine.state_dir/'video-samples.sqlite3')) as db:
            db.execute('CREATE TABLE IF NOT EXISTS clothing(clip TEXT,seconds REAL,colors TEXT,vector BLOB,PRIMARY KEY(clip,seconds))')
            db.execute('CREATE TABLE IF NOT EXISTS samples(clip TEXT,seconds REAL,vector BLOB,image BLOB,PRIMARY KEY(clip,seconds))')
            db.execute('CREATE TABLE IF NOT EXISTS time_origins(clip TEXT PRIMARY KEY,origin REAL,track INTEGER)')
            details = None
            if singles and scan['library_only'] and len(scan['results'])<scan['total']:
                crops,hues=[],[]
                for j,i in enumerate(singles):
                    check(org)
                    update(f'Checking individual outfits · {j+1} of {len(singles)}')
                    try:
                        vectors,votes=outfit_details(db,'photo-'+org.recipe+items[i]['sha'],[(0,None)],
                                                   crop_feature,detector,org,picked=Path(items[i]['path']))
                        crops.append(vectors[0])
                        hues.append([color for color,strength in votes if strength>=.55])
                    except InterruptedError:
                        raise
                    except (ValueError,OSError):
                        crops.append(known[i][:768]/np.sqrt(np.float32(.45)))
                        hues.append([])
                details=(np.stack(crops),hues)
            for ident,path in scan['clips'].items():
                if ident in scan['results']:
                    continue
                check(org)
                update('Comparing your frame' if scan['at'] is not None else f'Checking video {len(scan["results"])+1} of {scan["total"]}')
                try:
                    if linked(path) or not path.is_file():
                        raise ValueError('Missing or linked video.')
                    stamp = stat_key(path)
                    timeline = {}
                    key, frames, reused = scan_clip(org,db,tool,path,stamp,encode,detector,crop_feature,timeline=timeline)
                    origin = timeline.get('origin',0.)
                    post_ids = {i for post in sources[ident] for i in by_post.get(post,()) if len(by_post.get(post,()))<=40}
                    focused,colors = outfit_details(db,key,frames,crop_feature,detector,org)
                    check(org)
                    choices, more = compare(groups,ids,matrix,frames,index_data,post_ids,focused=focused,colors=colors) if ids else ([],None)
                    choices.extend(individual_choices(singles,single_index,frames,focused,post_ids,False,details,colors))
                    result = dict(id=ident, stamp=stamp, key=key, choices=choices, sampled=len(frames), origin=origin,
                                  singles=len(singles),colors=colors,
                                  checked=checked, skipped=len(groups)-checked, missing=scan['missing'], more=more)
                    if scan['at'] is not None:
                        check(org)
                        try:
                            picked = helpers()['video_frame_data'](path,scan['at'],org.engine.state_dir/'video-tools',capture=True)
                            check_stepped_frame(scan,stamp,picked)
                            t = picked['seconds']
                            vector = next((v for s,v in frames if origin is not None and abs(s+origin-t)<=1e-6),None)
                            if vector is None:
                                _,vector = encode(io.BytesIO(picked['image']))
                            if stat_key(path)!=stamp:
                                raise ValueError('The video changed. Scan again.')
                            one=[(t,vector)]
                            # Older decoders could return another JPEG at this timestamp.
                            # Only reuse a manual crop when the actual captured bytes match.
                            crop_key=key+'-manual-'+hashlib.sha256(picked['image']).hexdigest()
                            detail,palette = outfit_details(db,crop_key,one,crop_feature,detector,org,picked['image'])
                            extra,result['manual_more'] = compare(groups,ids,matrix,one,index_data,manual=True,focused=detail,colors=palette) if ids else ([],None)
                            extra.extend(individual_choices(singles,single_index,one,detail,(),True,details,palette))
                            result['manual_colors']=palette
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
        update('Paused · scan again to continue',paused=scan['at'] is None and len(scan['clips'])>1)
    except Exception as exc:
        update('Scan stopped · '+str(exc))
    finally:
        if detector:
            detector.close()
        try:
            scan['sample_stamp'] = stat_key(org.engine.state_dir/'video-samples.sqlite3')
        except OSError:
            pass
        with org.lock, org.bulk.lock:
            scan['running'] = org.job['running'] = False
            org.job['done'] = len(scan['results'])
            if any(i not in scan['references'] for i in todo):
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
        return {k:scan[k] for k in ('token','total','running','phase','reused','photos','missing','samples','library_only','paused','resumed')} | {
            'include_transferred':scan['include_transferred'],'reference_ids':list(scan['references']),
            'done':len(rows),'rows':[{k:v for k,v in r.items() if k not in ('stamp','key','manual_key','more','manual_more')} for r in rows[start_at:start_at+16]]}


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
    if not choice:
        choice = next((g for g in alternatives(result,manual) if g['target']==body.get('target')),None)
    sample = next((e for e in choice['evidence'] if e['seconds']==float(body.get('seconds',-1))),None) if choice else None
    if not sample or body.get('token') != scan['token']:
        raise ValueError('Choose a suggested timestamp.')
    return result, choice, sample, path


def preview(org,body):
    with org.lock:
        result, choice, frame, _ = evidence(org,body)
        if 'reference' in body:
            import io
            from engine import load_image
            digest = body['reference']
            ref = org.video_scan['references'].get(digest)
            if (not ref or digest not in frame['photos'] or not verified_reference(ref)):
                raise ValueError('Library reference changed. Scan again.')
            image,_,_ = load_image(Path(ref['path']),min(1500,max(240,int(body.get('size',360)))))
            data = io.BytesIO()
            image.save(data,format='JPEG',quality=90)
            return data.getvalue()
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
            origins=(item.get('source') or {}).get('origins',[]),
            name=item.get('original_name') or path.name, assigned=item['id'] in assigned,
            seconds=(item.get('video_match_frame') or {}).get('seconds'),
            reference=item.get('video_match_frame'))
    return out


def add_library(org, rows, assigned, references):
    org.library_videos = {}
    try:
        org.library_videos = library_videos(org)
    except (OSError, ValueError, KeyError, TypeError):
        return 'Could not check Library videos. Source videos are still available.'
    # Library originals must stay selectable even when a download has the same hash.
    known = {entry['digest'] for entry in org.library_videos.values()}
    rows[:] = [row for row in rows if
               (references.get(str(org.video_files[row['id']])) or
                org.intake_videos.get(str(org.video_files[row['id']]),{})).get('sha') not in known]
    for key, entry in org.library_videos.items():
        path = entry['path']
        if path in org.video_files.values():
            rows[:] = [row for row in rows if org.video_files[row['id']]!=path]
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
        prior = next((v for v in copies if v['seconds'] is not None),None)
        origin = 0. if choice.get('manual') else result.get('origin')
        if not prior and (origin is None or origin+frame['seconds']<0):
            raise ValueError('Play the clip, pause on a frame and choose Match this frame.')
        seconds = prior['seconds'] if prior else round(origin+frame['seconds'],6)
        capture = helpers()['video_frame_data'](path,seconds,org.engine.state_dir/'video-tools',capture=True)
        if prior:
            existing = prior.get('reference')
            if seconds!=capture['seconds'] or (existing and (existing.get('video_sha256')!=digest
                    or hashlib.sha256(capture['image']).hexdigest()!=existing.get('sha256'))):
                raise ValueError('This saved Library frame could not be verified. Review the reference before adding this video.')
        elif abs(capture['seconds']-seconds)>.00001:
            raise ValueError('Could not verify the comparison time. Pause the video and choose Match this frame.')
        record = org.video_record(path,stamp,digest,capture,library_key=body['id'] if library else None)
    with org.lock, org.bulk.lock:
        org.check_collection_idle(body)
        evidence(org,body)
        if choice.get('photo'):
            org.refresh_library_placement(force=True,include_rapid=True,include_set_names=True)
            if org.bulk.current.get('config',{}).get('library_instance') and (org.library_placement or {}).get('main') is None:
                raise ValueError('Reconnect the Library to verify the photos before saving.')
        return org.mutate('approve-video',body,video_record=record)


def approve(org,db,state,body,record):
    if not record:
        raise ValueError('Review the suggested video first.')
    result, choice, frame, path = evidence(org,body)
    groups = org.sets(include_discarded=True)
    target = choice['target']
    group = groups.get(target)
    picked = frame['photos']
    if choice.get('photo'):
        import organizer_likely_sets as names
        from organizer import title_case_label,set_name_colors
        picked = body.get('photos')
        offered = {g['photo'] for g in result['choices'] if g.get('photo')}
        if (not isinstance(picked,list) or not all(isinstance(i,str) for i in picked)
                or choice['photo'] not in picked or len(set(picked))!=len(picked)
                or not set(picked)<=offered):
            raise ValueError('Check the individual photos for this new Set.')
        if not set(picked)<=set(available_singles(org,groups,org.video_scan['library_only'])):
            raise ValueError('A selected photo is no longer available. Scan this video again.')
        reserved=names.occupied_names(org,groups)
        name=title_case_label(str(body.get('name') or '').strip()[:250]) or names.new_name(reserved)
        if name.casefold() in reserved:
            name=names.numbered_name(name,reserved)
        target=uuid.uuid4().hex
        group=dict(id=target,name=name,members=list(picked),colors=set_name_colors(name),favorite=False,
                   categories=[],library_id=None,created=time.time())
    elif (not group or group['name'] != choice['name'] or group.get('library_id')!=choice['library_id']):
        raise ValueError('The matching Set changed. Run the scan again.')
    refs = org.video_scan['references']
    if not choice.get('photo'):
        if any(i in refs for i in picked):
            org.refresh_library_placement(force=True,include_rapid=True,include_set_names=True)
            live = receipt_photos(org,receipt_gaps(org,[group]))
            members = set(photos(org,group))
            placement = org.library_placement or {}
            for i in picked:
                # A transferred Set may have both inventory and verified Library photos.
                if i not in refs:
                    item = org.catalog.get(i)
                    if (i not in members or item['sha'] in placement.get('held_hashes',())
                            or group['library_id'] not in placement.get('set_ids_by_sha',{}).get(item['sha'],())):
                        raise ValueError('The Library Set changed. Scan this video again.')
                elif (i not in live or target not in {key for key,_ in live[i]['receipt'][-1]}
                        or live[i] != refs[i] or not verified_reference(live[i],fresh=True)):
                    raise ValueError('The Library Set changed. Scan this video again.')
        elif not set(picked).issubset(photos(org,group)):
            raise ValueError('The matching Set changed. Run the scan again.')
    matched = []
    for ident in picked:
        photo = refs.get(ident) or org.catalog[ident]
        matched.append(photo['sha'])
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
        source_photos=choice['source_photos'], matched_hashes=matched))


def undo(org,db,action):
    digest = action['video_match']
    if action['video_previous']:
        db.execute('INSERT OR REPLACE INTO video_references VALUES (?,?,?)',(org.scope,digest,action['video_previous']))
    else:
        db.execute('DELETE FROM video_references WHERE scope=? AND sha=?',(org.scope,digest))
    tracking.journal().event(db,'decision.undo_video_set_match',org.scope,dict(video_sha=digest,target=action['id']))
