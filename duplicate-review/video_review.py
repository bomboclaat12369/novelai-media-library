"""Collection video browsing and explicit, reversible pair decisions."""
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path

import numpy as np

import download_posts
import tracking
import video_matches
from bulk.sources import natural, source_of
from download_queue import single_worker
from engine import QUARANTINE, inside, linked, sha256, stat_key

EXTENSIONS = {'.mp4', '.m4v', '.mov', '.mkv', '.webm', '.wmv', '.avi', '.ts'}
RULE = 'aligned-video-v1'


def regular(path):
    return path.is_absolute() and path.is_file() and not linked(path) and path.resolve() == path


def downloads(database):
    if not database.is_file():
        return
    with download_posts.reader(database) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if not {'objects','media','occurrences','source_details'} <= tables:
            return
        batches = dict(db.execute('SELECT digest,number FROM auto_batches')) if 'auto_batches' in tables else {}
        for digest, filename, status, name, post, url, entry in db.execute("""
                SELECT m.digest,b.filename,m.status,s.original_name,o.post_id,o.post_url,s.entry_url
                FROM media m JOIN objects b ON b.digest=m.digest JOIN occurrences o USING(media_key)
                LEFT JOIN source_details s USING(post_url,link_position,child_position,media_key)
                WHERE m.status IN ('complete','review_streams') ORDER BY o.rowid"""):
            if not re.fullmatch(r'[0-9a-f]{64}', digest or '') or not filename:
                continue
            ext = Path(filename).suffix.lower()
            if ext not in EXTENSIONS or filename != digest + ext:
                continue
            path = database.parent / 'files' / filename
            if not regular(path):
                continue
            _, key, label = download_posts.post_identity(entry,post,None)
            yield path, name or filename, digest, status, batches.get(digest), dict(
                key=key,label=label, post_id=str(post or ''), post_url=url or entry or '')


def collect(org):
    current = org.bulk.current
    roots = [Path(p).absolute() for p in current['config']['roots']]
    config = org.engine.config()
    refs = [Path(p).resolve() for p in config.get('reference', [])]
    for settings in (config,current['config']):
        if settings.get('library_root'):
            refs.append(Path(settings['library_root']).resolve())
    assigned = {i for g in org.sets(include_discarded=True).values() for i in g['members']}
    records = {Path(r['path']): r for r in org.catalog.values() if r.get('media_type') == 'video'}
    clips = {}

    def add(path, name, kind, root, origins, digest='', protected='', batch=None):
        if path.suffix.lower() not in EXTENSIONS or not regular(path) or QUARANTINE.casefold() in (p.casefold() for p in path.parts):
            return
        ident = hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()
        record = records.get(path, {})
        if record.get('id') in assigned or record.get('reference') or record.get('existing_sets'):
            protected = 'Saved Set or Library reference'
        elif record.get('matching_frame_path'):
            protected = 'Saved video reference'
        if any(inside(path, ref) for ref in refs):
            protected = 'Reference folder'
        clip = clips.setdefault(ident,dict(id=ident, path=str(path), root=str(root), stamp=stat_key(path),
            name=name, kind=kind, size=path.stat().st_size, posts=[], protected='', expected=digest, batch=batch))
        if protected:
            clip['protected'] = protected
        for origin in origins:
            key = origin.get('key') if origin.get('key') in org.posts else ''
            url = origin.get('post_url') or ''
            info = dict(key=key, label=origin.get('label') or path.parent.name,
                        url=url if re.match(r'^https?://[^\s/]+/', url, re.I) else '')
            if info not in clip['posts']:
                clip['posts'].append(info)

    database = download_posts.database(org.engine.state_dir, current)
    for path,name,digest,status,batch,origin in downloads(database):
        add(path,name,'Downloads',path.parent,[origin],digest,
            'Awaiting audio review' if status=='review_streams' else '',batch)
    for root in roots:
        if not root.is_dir() or root.resolve()!=root or linked(root):
            continue
        for directory, subdirs, files in os.walk(root):
            folder = Path(directory)
            subdirs[:] = [s for s in subdirs if s.casefold()!=QUARANTINE.casefold() and not linked(folder/s)]
            for name in files:
                path = folder/name
                if path.suffix.lower() in EXTENSIONS:
                    add(path,name,'Folders',root,[source_of(str(path),move=org.engine.source_move)])
    notice = ''
    try:
        library = video_matches.library_videos(org)
    except (ValueError, OSError, KeyError, TypeError):
        notice = 'Could not check the linked Library. Folder and download videos are available.'
        library = {}
    for item in library.values():
        path = item['path']
        add(path,item['name'],'Library',path.parent,item.get('origins') or records.get(path,{}).get('origins',[]),
            item['digest'],'Library original')
    return clips, notice


def fingerprint(tool, path):
    # Keep a steady time base across re-encodes. Bound memory even for long videos.
    seconds = video_matches.duration(tool, path)
    step = max(.5, math.ceil(seconds/900)/2)
    args = ['-i',str(path),'-map','0:V:0','-an','-sn','-vf',f'fps=1/{step},scale=32:24:flags=area',
            '-frames:v','1800','-pix_fmt','gray','-f','rawvideo','pipe:1']
    raw, log = video_matches.decode(tool, path, *args)
    stream = next((s for s in log.splitlines() if 'Video:' in s and 'attached pic' not in s), '')
    dims = re.search(r'\b(\d{2,5})x(\d{2,5})\b', stream)
    fps = re.search(r'([\d.]+) fps',stream)
    if not dims or not raw or len(raw)%768:
        raise ValueError('Unable to decode video samples.')
    frames = np.frombuffer(raw, np.uint8).reshape(-1,24,32).astype(np.float32)
    small = frames.reshape(-1,12,2,16,2).mean(axis=(2,4))
    sharp = float(np.median(np.abs(np.diff(frames,axis=2)).mean(axis=(1,2))))
    if len(frames)*step < seconds*.9:
        raise ValueError('Incomplete video samples.')
    return dict(seconds=seconds,step=step,width=int(dims[1]),height=int(dims[2]),fps=float(fps[1]) if fps else 0,
                audio='Audio:' in log,detail=round(sharp,2),kbps=round(path.stat().st_size*8/seconds/1000)),small.astype(np.uint8)


def alignment(a, b, step_a, step_b):
    """Compare the sequence along plausible time offsets, with a minimum shared duration."""
    interval = max(step_a,step_b)
    n,m = int(len(a)*step_a/interval),int(len(b)*step_b/interval)
    shortest = min(n,m)
    if shortest<4:
        return None
    margin = min(math.ceil(30/interval), max(3,abs(n-m),round(shortest*.2)))
    offsets = np.arange(-margin,margin+1)
    start = np.maximum(0,-offsets)
    length = np.minimum(n-start,m-start-offsets)
    ok = length>=max(4,shortest*.8)
    if not ok.any():
        return None
    offsets,start,length = offsets[ok],start[ok],length[ok]
    sample = np.linspace(0,1,min(shortest,24))
    ia = start[:,None]+np.rint((length[:,None]-1)*sample).astype(int)
    ib = ia+offsets[:,None]
    ia = np.rint(ia*interval/step_a).astype(int)
    ib = np.rint(ib*interval/step_b).astype(int)
    x,y = a[ia].astype(np.float32),b[ib].astype(np.float32)
    delta = np.abs(x-y).mean(axis=(2,3))
    # Reject blank frames and unrelated static slates even if their average color matches.
    textured = np.minimum(x.std(axis=(2,3)),y.std(axis=(2,3)))>6
    agreement = ((delta<17)&textured).mean(axis=1)
    scores = agreement - np.minimum(delta,50).mean(axis=1)/100
    best = int(np.argmax(scores))
    if agreement[best]<.78 or scores[best]<.68 or x[best].std(axis=0).mean()<2:
        return None
    return dict(offset=float(offsets[best])*interval,agreement=round(float(agreement[best])*100),
                samples=len(sample), compared_seconds=float(length[best])*interval)


def compare(left,right):
    if left['sha']==right['sha']:
        return dict(exact=True,offset=0,agreement=100,reason='Identical files')
    a,b = left.get('quality'),right.get('quality')
    if not a or not b or abs(a['seconds']-b['seconds'])>max(2,min(30,.2*max(a['seconds'],b['seconds']))):
        return
    if abs(math.log(a['width']*b['height']/(a['height']*b['width'])))>.1:
        return
    match = alignment(left['frames'],right['frames'],a['step'],b['step'])
    if not match:
        return
    def quality(q):
        return (q['width']*q['height'])**.5 * max(q['detail'],1)**.4 * max(min(q['fps'],60),1)**.15 * max(q['kbps'],1)**.1
    first,second = quality(a),quality(b)
    match.update(exact=False, reason='Similar quality')
    if a['audio']!=b['audio']:
        match.update(recommend=0 if a['audio'] else 1,reason='Includes audio')
    elif max(first,second)>min(first,second)*1.04:
        match.update(recommend=int(second>first),reason='Higher estimated picture quality')
    elif abs(a['seconds']-b['seconds'])>.5:
        match.update(recommend=int(b['seconds']>a['seconds']),reason='Longer version')
    return match


def pair_key(left,right):
    keys = sorted((r['id'],r['sha']) for r in (left,right))
    return hashlib.sha256(json.dumps(keys).encode()).hexdigest()


def public(clip):
    return {key:clip[key] for key in ('id','name','kind','size','posts','protected','batch','quality') if key in clip}


class VideoReview:
    def __init__(self, org, helpers):
        self.org = org
        self.helpers = helpers
        self.lock = threading.RLock()
        self.clips = {}
        self.job = self.scope = None
        self.running = False
        self.pairs = {}
        self.cancel = threading.Event()
        self.progress = {}
        self.ensure_tables()

    def ensure_tables(self):
        with self.org.engine.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS video_analysis(sha TEXT,rule TEXT,quality TEXT,frames BLOB,PRIMARY KEY(sha,rule))')
            db.execute('''CREATE TABLE IF NOT EXISTS video_choices(
                scope TEXT,pair TEXT,move TEXT,evidence TEXT,PRIMARY KEY(scope,pair))''')

    def active(self, body):
        self.org.check_selection_scope(body.get('job'),body.get('scope'))
        if self.job!=body.get('job') or self.scope!=body.get('scope'):
            raise ValueError('Reopen Videos for this collection.')

    def listing(self, body):
        org = self.org
        with org.lock,org.bulk.lock,self.lock:
            org.bind()
            org.check_selection_scope(body.get('job'),body.get('scope'))
            # A checkpoint from before Videos can replace the database while the app is running.
            self.ensure_tables()
            if self.running and self.job!=body['job']:
                raise ValueError('A duplicate scan is still running in another collection.')
            if not self.running:
                clips,notice = collect(org)
                if self.job!=body['job'] or self.scope!=body['scope'] or {i:r['stamp'] for i,r in clips.items()}!={i:r['stamp'] for i,r in self.clips.items()}:
                    self.pairs.clear()
                    self.progress = {}
                else:
                    for ident,clip in clips.items():
                        for field in ('sha','quality'):
                            if field in self.clips[ident]:
                                clip[field]=self.clips[ident][field]
                self.job,self.scope,self.clips,self.notice=body['job'],body['scope'],clips,notice
            rows=sorted(self.clips.values(),key=lambda r:(-(r['batch'] or 0),natural(r['name'])))
            return dict(videos=[public(r) for r in rows],notice=self.notice,**self.status(body))

    def file(self, params):
        with self.lock:
            self.active(params)
            clip=self.clips.get(params.get('id'))
            if not clip:
                raise ValueError('Refresh the video list.')
            path=Path(clip['path'])
            if not regular(path) or stat_key(path)!=clip['stamp']:
                raise ValueError('The video changed. Refresh the list.')
            return path

    def start(self, body):
        with self.lock:
            self.active(body)
            if not self.running:
                self.cancel.clear()
                self.running=True
                self.pairs.clear()
                self.progress=dict(done=0,total=len(self.clips),failed=0)
                threading.Thread(target=self.scan,daemon=True).start()
            return self.status(body)

    def analyze(self, db, clip, tool):
        path=Path(clip['path'])
        if not regular(path) or stat_key(path)!=clip['stamp']:
            raise ValueError('Video changed.')
        digest=sha256(path,self.cancel)
        if clip['expected'] and digest!=clip['expected']:
            raise ValueError('Video content changed.')
        if stat_key(path)!=clip['stamp']:
            raise ValueError('Video changed during hashing.')
        clip['sha']=digest
        row=db.execute('SELECT quality,frames FROM video_analysis WHERE sha=? AND rule=?',(digest,RULE)).fetchone()
        if row:
            quality,frames=json.loads(row[0]),np.frombuffer(row[1],np.uint8).reshape(-1,12,16)
        else:
            if not tool:
                raise ValueError('Video decoder is unavailable.')
            quality,frames=fingerprint(tool,path)
            if stat_key(path)!=clip['stamp']:
                raise ValueError('Video changed during analysis.')
            db.execute('INSERT OR REPLACE INTO video_analysis VALUES(?,?,?,?)',
                       (digest,RULE,json.dumps(quality),frames.tobytes()))
            db.commit()
        clip.update(quality=quality,frames=frames)

    def scan(self):
        try:
            with self.org.engine.db() as db:
                decided={r[0] for r in db.execute("""SELECT c.pair FROM video_choices c LEFT JOIN moves m ON c.move=m.id
                    WHERE c.scope=? AND (c.move IS NULL OR m.state='moved')""",(self.scope,))}
                try:
                    tool=self.helpers()['local_video_tool'](self.org.engine.state_dir/'video-tools')
                except (OSError,RuntimeError,ValueError,subprocess.SubprocessError):
                    tool=None
                    self.progress['error']='Video decoding unavailable. Checking exact files and cached comparisons only.'
                previous=[]
                for clip in self.clips.values():
                    if self.cancel.is_set():
                        break
                    clip.pop('sha',None)
                    clip.pop('quality',None)
                    try:
                        self.analyze(db,clip,tool)
                    except (OSError,ValueError,subprocess.SubprocessError):
                        self.progress['failed']+=1
                    if clip.get('sha'):
                        for other in previous:
                            if self.cancel.is_set():
                                break
                            match=compare(other,clip)
                            if match:
                                key=pair_key(other,clip)
                                if key not in decided:
                                    with self.lock:
                                        self.pairs[key]=dict(key=key,ids=[other['id'],clip['id']],**match)
                        previous.append(clip)
                    self.progress['done']+=1
        except InterruptedError:
            self.progress['error']='Scan stopped.'
        except Exception as error:
            self.progress['error']=str(error)
        finally:
            with self.lock:
                for clip in self.clips.values():
                    clip.pop('frames',None)
                self.running=False

    def status(self, body):
        with self.lock,self.org.engine.db() as db:
            self.active(body)
            if body.get('cancel') is True:
                self.cancel.set()
            last=db.execute("""SELECT m.id,m.src FROM moves m JOIN video_choices c ON c.move=m.id
                WHERE c.scope=? AND m.state='moved' ORDER BY m.created DESC LIMIT 1""",(self.scope,)).fetchone()
            return dict(running=self.running,progress=dict(self.progress),pairs=list(self.pairs.values()),
                        undo=last['id'] if last else '',undo_name=Path(last['src']).name if last else '')

    def decide(self, body):
        org=self.org
        with org.engine.lock,org.lock,org.bulk.lock,self.lock:
            self.active(body)
            org.check_collection_idle(body)
            if self.running:
                raise ValueError('Finish or stop the scan before deciding.')
            directory=download_posts.database(org.engine.state_dir,org.bulk.current).parent
            with single_worker(directory),org.engine.db() as db:
                if body.get('undo'):
                    move=db.execute("""SELECT m.* FROM video_choices c JOIN moves m ON c.move=m.id
                        WHERE c.scope=? AND m.id=? AND m.state='moved'""",(self.scope,body['undo'])).fetchone()
                    if not move:
                        raise ValueError('This move is no longer available.')
                    org.engine._restore(db,move)
                    tracking.journal().event(db,'decision.video_undo',move['id'],{'scope':self.scope})
                else:
                    self.apply_pair(db,body)
            return self.listing(body)

    def apply_pair(self,db,body):
        pair=self.pairs.get(body.get('pair'))
        if not pair or body.get('decision') not in ('both','quarantine'):
            raise ValueError('Choose a current video pair and a decision.')
        current,_=collect(self.org)
        a,b=(self.clips[i] for i in pair['ids'])
        for clip in (a,b):
            fresh=current.get(clip['id'])
            if not fresh or fresh['stamp']!=clip['stamp'] or sha256(Path(fresh['path']))!=clip['sha']:
                raise ValueError('A video changed. Refresh and scan again.')
        move=None
        if body['decision']=='quarantine':
            if body.get('reject') not in pair['ids'] or body.get('approved') is not True:
                raise ValueError('Confirm the one video to quarantine.')
            rejected,keeper=(a,b) if body['reject']==a['id'] else (b,a)
            fresh=current[rejected['id']]
            if fresh['protected'] or rejected['protected'] or fresh['kind']=='Library':
                raise ValueError('This video is protected.')
            source,root=Path(fresh['path']),Path(fresh['root'])
            if not inside(source,root) or root.resolve()!=root or linked(root):
                raise ValueError('Source folder changed.')
            quarantine=root/QUARANTINE
            if quarantine.exists() and (linked(quarantine) or quarantine.resolve()!=quarantine):
                raise ValueError('The quarantine folder must be local.')
            move=uuid.uuid4().hex
            destination=quarantine/move/source.relative_to(root)
            destination.parent.mkdir(parents=True,exist_ok=False)
            db.execute("""INSERT INTO moves(id,src,dst,sha,state,created,keeper_sha,keeper_path)
                          VALUES(?,?,?,?,'pending',?,?,?)""",
                       (move,str(source),str(destination),rejected['sha'],time.time(),keeper['sha'],keeper['path']))
        evidence=dict(scope=self.scope,rule=RULE,decision=body['decision'],move=move,
                      reject=body.get('reject') if move else None,alignment=pair,
                      videos=[{k:v for k,v in c.items() if k!='frames'} for c in (a,b)])
        db.execute('INSERT OR REPLACE INTO video_choices VALUES(?,?,?,?)',
                   (self.scope,pair['key'],move,json.dumps(evidence)))
        tracking.journal().event(db,'decision.video_pair',pair['key'],evidence)
        if move:
            db.commit()
            try:
                if stat_key(source)!=rejected['stamp'] or stat_key(Path(keeper['path']))!=keeper['stamp']:
                    raise ValueError('The video changed. Refresh the list.')
                source.rename(destination)
            except Exception:
                db.execute("UPDATE moves SET state='failed' WHERE id=?",(move,))
                db.commit()
                raise
            db.execute("UPDATE moves SET state='moved' WHERE id=?",(move,))
            self.pairs={k:v for k,v in self.pairs.items() if rejected['id'] not in v['ids']}
            del self.clips[rejected['id']]
        else:
            del self.pairs[pair['key']]
