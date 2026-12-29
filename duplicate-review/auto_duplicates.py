"""Screen new photos with the normal Workbench matcher, isolated from the open review."""
from contextlib import closing
import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path

from engine import Dismissals, review_roots, review_member, Engine, EXTENSIONS, QUARANTINE, canonical, delete_exact, inside, linked, restore_exact, stat_key
from download_queue import verified_file
import tracking
import discard_matches
import reference_swap

review_lock=threading.RLock()


def install(db):
    reference_swap.install(db)
    legacy=not db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_pairs'").fetchone()
    db.execute("""CREATE TABLE IF NOT EXISTS auto_pairs(
        id TEXT PRIMARY KEY,a TEXT,b TEXT,evidence TEXT,decision TEXT,chosen TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS discard_upgrades(original TEXT PRIMARY KEY,preferred TEXT UNIQUE,evidence TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS auto_keeps(digest TEXT PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS auto_actions(
        seq INTEGER PRIMARY KEY,action TEXT UNIQUE,created REAL,label TEXT,state TEXT,payload TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS auto_quarantine(digest TEXT PRIMARY KEY,action TEXT,filename TEXT)")
    tracking.journal().install(db,{
        'source_replacements':(['original'],['original','preferred','evidence'],'download.source_replacement.v1'),
        'discard_upgrades':(['original'],['original','preferred','evidence'],'download.discard_upgrade.v1'),
        'auto_actions':(['action'],['action','created','label','state','payload'],'download.duplicate_action.v1'),
        'auto_keeps':(['digest'],['digest'],'download.keep.v1'),
        'auto_quarantine':(['digest'],['digest','action','filename'],'download.quarantine.v1'),
        'auto_pairs':(['id'],['id','a','b','evidence','decision','chosen'],
                                                  'download.auto_pair.v1')})
    db.execute("CREATE TABLE IF NOT EXISTS auto_screen_cache(id INTEGER PRIMARY KEY,version TEXT)")
    if not db.execute("SELECT 1 FROM auto_review WHERE decision='pending'").fetchone():
        db.execute("INSERT OR IGNORE INTO auto_screen_cache VALUES(1,?)",(SAVED_CHECK_VERSION,))
    if legacy:
        db.execute("""UPDATE auto_review SET decision='checking' WHERE decision='pending'
            AND digest IN (SELECT digest FROM objects WHERE lower(substr(filename,65)) IN ("""+
            ','.join('?' for _ in EXTENSIONS)+'))',tuple(EXTENSIONS))


def inputs(queue,current,*,saved=None):
    root=queue.directory/'files'
    files={}
    targets={}
    catalog=dict(current.get('source_catalog',{}))
    with closing(queue.connect()) as db:
        reference_swap.project(db,catalog)
    for item in catalog.values():
        if item.get('quarantine_only') or item.get('media_type','image')!='image':
            continue
        for record in (item,*item.get('copies',[])):
            path=Path(record['path'])
            if record.get('quarantine') or path.suffix.lower() not in EXTENSIONS or not path.is_file():
                continue
            if path.resolve()==path and not linked(path):
                files[path]=(path,True,path.parent)
    with closing(queue.connect()) as db:
        for digest,name,decision in db.execute("""SELECT DISTINCT m.digest,o.filename,r.decision FROM media m
                JOIN objects o USING(digest) LEFT JOIN auto_review r USING(digest)
                WHERE m.status='complete' AND (r.decision IS NULL OR r.decision NOT IN ('skipped','quarantined'))"""):
            p=root/name
            if p.suffix.lower() not in EXTENSIONS:
                continue
            if p.name!=digest+p.suffix or p.parent!=root or not p.is_file() or (resolved:=p.resolve())!=p or linked(p):
                if decision=='checking':
                    raise ValueError('A pending photo is missing. Check the intake folder.')
                continue
            # Windows Path equality ignores case. Retain the checked spelling
            # so the later exact path comparison can still reject a moved file.
            p=resolved
            incoming=decision=='checking' if saved is None else digest in saved
            if incoming:
                targets[p]=digest
            files[p]=(p,not incoming,p.parent)
    return list(files.values()),targets


def seed(scanner,main):
    if not main or not main.database.is_file():
        return
    # Read existing fingerprints on cache misses instead of copying gigabytes of
    # analysis. Keep all new analysis and scan results out of the active review.
    scanner.feature_source=main
    with scanner.db() as db:
        db.execute('ATTACH DATABASE ? AS prior',(str(main.database),))
        for table in ('ignored','dismissed_members','separations','group_links'):
            db.execute('DELETE FROM '+table)
            db.execute('INSERT INTO '+table+' SELECT * FROM prior.'+table)


def scan(queue,current,main,progress,paused):
    with closing(queue.connect()) as db:
        if not db.execute("SELECT 1 FROM auto_review WHERE decision='checking'").fetchone():
            return
    with review_lock, closing(queue.connect()) as db:
        recover(db,queue.directory,main)
    progress('Preparing duplicate check')
    files,targets=inputs(queue,current)
    if not targets:
        raise ValueError('No pending photos were readable. Check the intake folder.')
    if paused():
        return
    matches=compare(queue,current,main,progress,paused,files,targets)
    if matches is None or paused():
        return
    plans=discard_matches.plan(queue,current,main,matches,paused)
    if paused():
        return
    with review_lock:
        publish(queue,targets,matches,current,main,plans)


def compare(queue,current,main,progress,paused,files,targets):
    config=current.get('config',{})
    owner=config.get('character_id','')
    scanner=Engine(queue.directory/'auto-comparison')
    if main:
        scanner.library=main.library
        scanner.source_move=main.source_move
    if owner and config.get('library_instance') and scanner.library.request('/api/tracking/status')['instance']!=config['library_instance']:
        raise ValueError('Reconnect this collection’s Media Library to check duplicates.')
    library_id=scanner.library.catalog()['library_id'] if owner else ''
    seed(scanner,main)
    scanner.start([str(queue.directory/'files')],[],'broad',owner,library_id,download_files=files)
    last=None
    while scanner.thread.is_alive():
        if paused():
            scanner.cancel.set()
        s=scanner.status.copy()
        label=s['phase']+(f" · {s['done']:,} / {s['total']:,}" if s.get('total') else '')
        if label!=last:
            progress(label)
            last=label
        scanner.thread.join(1)
    if paused():
        return
    if scanner.status['phase']!='Scan complete':
        raise ValueError('Duplicate check incomplete. Check the collection files and Library connection, then retry.')
    with scanner.db() as db:
        records={r['id']:dict(r) for r in db.execute('SELECT id,path,sha,w,h,size,stamp,library,reference,pixel FROM files')}
        if {Path(r['path']):r['sha'] for r in records.values() if not r['reference']}!=targets:
            raise ValueError('A downloaded photo changed during comparison. Check the intake folder.')
        matches=[(records[a],records[b],kind,score) for a,b,kind,score in db.execute(
            'SELECT a,b,kind,score FROM pairs WHERE decision IS NULL')]
    return matches


# Bump when matching coverage changes. Only successful rechecks advance this cache.
SAVED_CHECK_VERSION='protected-downloads-v2'


def saved_targets(organizer,current,queue):
    """Choose only unassigned downloads to hold. Everything else remains a reference."""
    from download_posts import database
    if (organizer.bulk.current is not current or organizer.job['running'] or current.get('running')
            or database(organizer.engine.state_dir,current)!=queue.database):
        raise ValueError('Reopen this collection when idle to recheck saved photos.')
    organizer.bind(check_downloads=True)
    state=organizer.state()
    protected=set(organizer.discarded) | set(organizer.pinned_ids(state)) | set(state.get('selection',()))
    protected.update(i for g in organizer.sets().values() for i in g['members'])
    protected.update(row['id'] for row in organizer.individual_imports())
    parked=set().union(*organizer.parked.values())
    with closing(queue.connect()) as db:
        pending={sha for sha, in db.execute("""SELECT digest FROM auto_review WHERE decision='pending'
            EXCEPT SELECT digest FROM auto_keeps""")}
    return {r['sha'] for i,r in organizer.catalog.items()
            if r['sha'] in pending and i not in protected and not r.get('quarantine_only')
            and not r.get('reference') and r.get('media_type','image')=='image'
            and Path(r['path']).parent==queue.directory/'files' and not organizer.hashes(i)&parked}


@tracking.journal().action('automatic')
def recheck_saved(queue,current,organizer,progress,paused,*,force=False):
    with closing(queue.connect()) as db:
        if not force and db.execute('SELECT 1 FROM auto_screen_cache WHERE version=?',(SAVED_CHECK_VERSION,)).fetchone():
            return
        if db.execute("SELECT 1 FROM auto_review WHERE decision='checking'").fetchone():
            raise ValueError('Finish checking new downloads before rechecking saved photos.')
    if paused():
        return
    progress('Checking saved photos across batches')
    with organizer.lock,organizer.bulk.lock:
        eligible=saved_targets(organizer,current,queue)
    files,targets=inputs(queue,current,saved=eligible)
    if set(targets.values())!=eligible:
        raise ValueError('Some saved photos are unavailable. Check the collection and retry.')
    matches=[]
    if targets:
        matches=compare(queue,current,organizer.engine,lambda s:progress('Saved photos · '+s),paused,files,targets)
    if matches is None or paused():
        return
    # Set membership or a decision may change during a long scan. Never hold a
    # newly protected photo or reopen an earlier decision.
    with organizer.lock,organizer.bulk.lock,review_lock:
        still_eligible=eligible & saved_targets(organizer,current,queue)
        with closing(queue.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if paused():
                return
            decisions=dict(db.execute('SELECT digest,decision FROM auto_review'))
            known={tuple(sorted(pair)) for pair in db.execute('SELECT a,b FROM auto_pairs')}
            library_hashes={r['sha'] for a,b,_,_ in matches for r in (a,b) if r['library']}
            still_eligible.difference_update(library_hashes)
            hold=set()
            protect=set()
            for a,b,kind,score in matches:
                pair=tuple(sorted((a['sha'],b['sha'])))
                if pair in known or pair[0]==pair[1] or not still_eligible.intersection(pair):
                    continue
                if any(decisions.get(h) in ('duplicate','checking','skipped','quarantined') for h in pair):
                    continue
                if a['sha'] not in still_eligible:
                    a,b=b,a
                for r in (a,b):
                    if stat_key(Path(r['path']))!=r['stamp']:
                        raise ValueError('A saved photo changed. Recheck saved photos.')
                    if decisions.get(r['sha'])=='pending':
                        (hold if r['sha'] in still_eligible else protect).add(r['sha'])
                save_pair(db,a,b,'Review only · '+kind.removeprefix('Review only · '),score)
                known.add(pair)
            db.executemany("UPDATE auto_review SET decision='grouped' WHERE digest=? AND decision='pending'",((s,) for s in protect))
            db.executemany("UPDATE auto_review SET decision='duplicate' WHERE digest=? AND decision='pending'",((s,) for s in hold))
            db.execute('INSERT OR REPLACE INTO auto_screen_cache VALUES(1,?)',(SAVED_CHECK_VERSION,))


def publish(queue,targets,matches,current=None,main=None,plans=()):
    with closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        decisions=dict(db.execute('SELECT digest,decision FROM auto_review'))
        if any(decisions.get(d)!='checking' for d in targets.values()):
            raise ValueError('The review list changed. Retry the duplicate check.')
        exact={a['sha']:(a if a['reference'] else b) for a,b,_,_ in matches
               if a['sha']==b['sha'] and a['reference']!=b['reference']}
        for digest,record in exact.items():
            keeper=Path(record['path'])
            if not verified_file(keeper,digest,record['size']):
                raise ValueError('The surviving exact copy changed. Recheck duplicates.')
            db.execute('INSERT OR REPLACE INTO object_sites VALUES(?,?,?)',(digest,str(keeper),stat_key(keeper)))
            db.execute("UPDATE auto_review SET decision='accepted' WHERE digest=?",(digest,))
        for a,b,kind,score in matches:
            if a['reference']:
                a,b=b,a
            if a['reference'] or a['sha']==b['sha'] or (a['sha'] in exact and (b['reference'] or b['sha'] in exact)):
                continue
            a,b=exact.get(a['sha'],a),exact.get(b['sha'],b)
            # An earlier batch is already available to normal Groups and may be
            # assigned to a Set. A new match must not withdraw that reference.
            if b['reference'] and decisions.get(b['sha'])=='pending':
                db.execute("UPDATE auto_review SET decision='grouped' WHERE digest=?",(b['sha'],))
            save_pair(db,a,b,kind,score)
        db.executemany("UPDATE auto_review SET decision='pending' WHERE digest=? AND decision='checking'",
                       ((d,) for d in targets.values()))
        release(db)
        if plans:
            try:
                discard_matches.apply(queue,current,main,db,plans,
                    lambda body:apply_action(queue,db,current,main,body))
                release(db)
            except Exception:
                db.rollback()
                recover(db,queue.directory,main)
                raise
    # Persist the keeper and every post before removing a redundant intake file.
    for path,digest in targets.items():
        if digest in exact and path.parent==queue.directory/'files' and path.stem==digest:
            delete_exact(path,Path(exact[digest]['path']),digest)


def save_pair(db,a,b,kind,score):
    key=hashlib.sha256('|'.join(sorted((a['sha'],b['sha']))).encode()).hexdigest()
    evidence=dict(kind=kind,score=score,files=[])
    for r in (a,b):
        f={k:r[k] for k in ('sha','path','stamp','w','h','size')}
        f['library_id']=json.loads(r['library'])['id'] if r['library'] else None
        f['pixel']=r.get('pixel')
        evidence['files'].append(f)
    if db.execute("SELECT 1 FROM auto_pairs WHERE id=? AND decision='discard_upgrade'",(key,)).fetchone():
        key=hashlib.sha256(('repost:'+key).encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO auto_pairs VALUES(?,?,?,?,NULL,NULL)",
               (key,a['sha'],b['sha'],json.dumps(evidence)))
    db.execute("UPDATE auto_pairs SET evidence=?,a=?,b=? WHERE id=? AND decision IS NULL AND evidence!=?",
               (json.dumps(evidence),a['sha'],b['sha'],key,json.dumps(evidence)))


def release(db):
    db.execute("""UPDATE auto_review SET decision=CASE WHEN digest IN (
        SELECT a FROM auto_pairs WHERE decision IS NULL UNION SELECT b FROM auto_pairs WHERE decision IS NULL
        ) THEN 'duplicate' ELSE 'pending' END WHERE decision IN ('duplicate','pending')""")


def info(db,key):
    row=db.execute('SELECT evidence FROM auto_pairs WHERE id=? AND decision IS NULL',(key,)).fetchone()
    if not row:
        raise ValueError('Refresh duplicate review. This pair has changed.')
    return json.loads(row[0])


def resolve_library_copies(db,current,engine,body):
    """A group may have been represented by the folder copy of a Library file.

    Upgrade pending evidence in place. The pair key, source occurrence and all
    finished decisions stay intact. Never infer a Library target from a visual
    match, a shared filename or an unconfirmed Set association.
    """
    cfg=current.get('config',{})
    owner=cfg.get('character_id')
    if not owner or not current.get('source_catalog'):
        return
    if body.get('view')=='groups' or body.get('plan') or not body.get('choice'):
        rows=db.execute("SELECT id,evidence FROM auto_pairs WHERE decision IS NULL").fetchall()
    elif body.get('choice') in ('only','replace'):
        keys=body.get('pairs',[body.get('pair')])
        if not isinstance(keys,list) or not all(isinstance(k,str) for k in keys):
            return
        rows=[row for k in keys for row in db.execute(
            'SELECT id,evidence FROM auto_pairs WHERE id=? AND decision IS NULL',(k,))]
    else:
        return
    pending={}
    for key,raw in rows:
        pair=json.loads(raw)
        if not any(f.get('library_id') for f in pair['files']):
            pending[key]=(raw,pair)
    if not pending:
        return
    incoming={d for d, in db.execute("SELECT digest FROM auto_review WHERE decision IN ('checking','pending','duplicate')")}
    wanted={(f['sha'],f['path']) for _,pair in pending.values() for f in pair['files'] if f['sha'] not in incoming}
    if not wanted:
        return
    digests={sha for sha,_ in wanted}
    possible={}
    for item in current['source_catalog'].values():
        if item['sha'] not in digests or not item.get('reference') or item.get('quarantine_only'):
            continue
        ids=[k.split(':',1)[1] for k in item.get('sources',{}) if k.startswith('library:')]
        for c in (item,*item.get('copies',())):
            if c.get('quarantine') or c['sha']!=item['sha']:
                continue
            if (c['sha'],c['path']) in wanted:
                possible.setdefault((c['sha'],c['path']),[]).extend((mid,item) for mid in ids)
    candidates=[]
    for key,(raw,pair) in pending.items():
        for f in pair['files']:
            hits=possible.get((f['sha'],f['path']),())
            if len(hits)==1:
                candidates.append((key,raw,pair,f,*hits[0]))
    if not candidates:
        return
    try:
        if cfg.get('library_instance') and engine.library.request('/api/tracking/status')['instance']!=cfg['library_instance']:
            return
        catalog=engine.library.catalog(owner)
    except (OSError,ValueError):
        return  # Leave the protected reference intact until the companion reconnects.
    live={(r['id'],r['sha']):r for r in catalog['files']}
    for key,raw,pair,f,mid,item in candidates:
        hit=live.get((mid,f['sha']))
        if not hit or hit.get('character_id',owner)!=owner:
            continue
        path=Path(hit['path'])
        try:
            if (path!=Path(item['path']) or not inside(path,canonical(catalog['root']))
                    or path.resolve()!=path or linked(path) or stat_key(path)!=item.get('stamp')
                    or path.stat().st_size!=f['size']):
                continue
        except OSError:
            continue
        # The normal replacement path verifies the live Library ID and hashes
        # both files again at the moment of the click.
        f.update(source_caption=Path(f['path']).parent.name,library_id=mid,
                 path=str(path),stamp=item['stamp'])
        db.execute("UPDATE auto_pairs SET evidence=? WHERE id=? AND decision IS NULL AND evidence=?",
                   (json.dumps(pair),key,raw))
    db.commit()
    return catalog


def checked_path(directory,current,engine,f,catalog=None):
    p=Path(f['path'])
    if p.parent==directory/'files':
        allowed=p.stem==f['sha']
    elif f['library_id']:
        cfg=current['config']
        catalog=catalog or engine.library.catalog(cfg['character_id'])
        allowed=inside(p,canonical(catalog['root'])) and any(
            r['id']==f['library_id'] and r['sha']==f['sha'] and canonical(r['path'])==p for r in catalog['files'])
    else:
        allowed=any(r['path']==str(p) and r['sha']==f['sha'] for item in current.get('source_catalog',{}).values()
                    for r in (item,*item.get('copies',[])) if not r.get('quarantine') and not item.get('quarantine_only'))
        if not allowed and (directory/'downloads.sqlite3').is_file():
            from download_posts import reader
            with reader(directory/'downloads.sqlite3') as db:
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name='source_replacements'").fetchone():
                    row=db.execute("SELECT evidence FROM source_replacements WHERE preferred=?",(f['sha'],)).fetchone()
                    allowed=row and json.loads(row[0])['new']['path']==str(p) and any(
                        p.is_relative_to(Path(r)) for r in current.get('config',{}).get('roots',[]))
    if not allowed or not p.is_file() or linked(p) or p.resolve()!=p or stat_key(p)!=f['stamp']:
        raise ValueError('A comparison photo changed. Recheck duplicates.')
    return p


def constraints(db,engine,records):
    # A closed pair remains a boundary even if a third transfer still
    # matches both sides. Read intake decisions again on every action.
    blocked = {}
    def block(a,b):
        if a in records or b in records:
            blocked.setdefault(a,set()).add(b)
            blocked.setdefault(b,set()).add(a)
    for a,b in db.execute("SELECT a,b FROM auto_pairs WHERE decision IN ('both','different')"):
        block(a,b)
    if engine is None:
        return {},blocked
    with engine.db() as review:
        for a,b in review.execute('SELECT a,b FROM separations'):
            block(a,b)
        choices = Dismissals(review,engine.source_move).members
        for path,sha in review.execute('SELECT path,sha FROM keeps'):
            if sha in records and records[sha]['path']==path:
                choices.setdefault(review_member(records[sha],engine.source_move),set())
    return choices,blocked


def retained(engine,rows,choices,blocked):
    return {sha for sha,row in rows.items()
            if sha in blocked or (choices and review_member(row,engine.source_move) in choices)}


def check_survivors(db,engine,records,targets):
    choices,blocked = constraints(db,engine,records)
    if not targets.isdisjoint(retained(engine,records,choices,blocked)):
        raise ValueError('An earlier review protects a selected original. Refresh and keep the protected copy.')


def groups(db,directory,engine=None):
    """Group only pending edges. A shared file is not proof that all versions match."""
    origins={}
    for sha,name,post,day,num in db.execute("""SELECT m.digest,s.original_name,o.post_id,o.post_date,o.link_position
            FROM media m JOIN occurrences o USING(media_key)
            LEFT JOIN source_details s USING(post_url,link_position,child_position,media_key)
            WHERE m.digest IS NOT NULL ORDER BY o.rowid"""):
        origins.setdefault(sha,(name,post,day,num))
    incoming={r[0] for r in db.execute("SELECT digest FROM auto_review WHERE decision='duplicate'")}
    marked={d for d, in db.execute('SELECT digest FROM auto_keeps')}
    records={}
    originals={}
    neighbors={}
    edges={}
    for key,raw in db.execute('SELECT id,evidence FROM auto_pairs WHERE decision IS NULL ORDER BY rowid'):
        pair=json.loads(raw)
        a,b=pair['files']
        edges[key]=dict(id=key,a=a['sha'],b=b['sha'],kind=pair['kind'])
        for f in (a,b):
            sha=f['sha']
            originals.setdefault(sha,f)
            if sha in records:
                continue
            p=Path(f['path'])
            local=p.parent==directory/'files'
            original,post,day,num=origins.get(sha,(None,)*4)
            label='Media Library' if f['library_id'] else 'Download' if local else 'Workbench'
            caption=' · '.join(filter(None,[day,'Post '+post if post else '',f'#{num}' if num else '']))
            title=original if local and original else p.name
            records[sha]=dict(sha=sha,w=f['w'],h=f['h'],size=f['size'],pair=key,
                path=(caption or label)+'/'+title,source=label,date=day,caption=caption or f.get('source_caption') or (label if local else p.parent.name),
                reference=sha not in incoming,protected=sha not in incoming,keep=sha not in incoming or sha in marked,
                pixel=f.get('pixel'),id=len(records)+1,library_info={'name':title} if f['library_id'] else None)
    if not edges:
        return dict(groups=[],count=0,**summary(db))
    choices,blocked = constraints(db,engine,originals)
    for sha in retained(engine,originals,choices,blocked):
        records[sha]['keep'] = True
        records[sha]['protected'] = True
        records[sha]['retained'] = True
    roots,_ = review_roots(originals,edges.values(),choices,blocked,engine.source_move if engine else None)
    # Defer competing edges until the accepted side is reviewed. Retain
    # their pending state and pair count, including across refresh and Undo.
    for key,edge in edges.items():
        a,b=edge['a'],edge['b']
        if roots[a]==roots[b]:
            neighbors.setdefault(a,[]).append(key)
            neighbors.setdefault(b,[]).append(key)
    visited=set()
    result=[]
    for sha in neighbors:
        if sha in visited:
            continue
        todo=[sha]
        files=[]
        links={}
        while todo:
            d=todo.pop()
            if d in visited:
                continue
            visited.add(d)
            row=records[d]
            row['pair']=neighbors[d][0]
            files.append(row)
            for key in neighbors[d]:
                edge=links[key]=edges[key]
                todo.append(edge['b'] if d==edge['a'] else edge['a'])
        files.sort(key=lambda f:(not f['reference'],-f['w']*f['h']))
        result.append(dict(id=next(iter(links)),count=len(files),duplicates=len(files)-1,
            kind=next(iter(links.values()))['kind'] if len(links)==1 else 'Possible visual matches',
            name=Path(files[0]['path']).name,folder=files[0]['caption'],files=files,edges=list(links.values())))
    return dict(groups=result,count=len(edges),**summary(db))


def verify_files(queue,current,engine,files):
    catalog=None
    for f in files:
        if f['library_id'] and catalog is None:
            catalog=engine.library.catalog(current['config']['character_id'])
        if not verified_file(checked_path(queue.directory,current,engine,f,catalog),f['sha'],f['size']):
            raise ValueError('A comparison photo changed. Recheck duplicates.')


def summary(db):
    row=db.execute("SELECT action FROM auto_actions WHERE state='done' ORDER BY seq DESC LIMIT 1").fetchone()
    return dict(undo=row[0] if row else None,moved=db.execute("SELECT count(*) FROM auto_quarantine").fetchone()[0])


def paths(directory,action,digest,name):
    root=directory/'files'
    src=root/name
    dst=root/QUARANTINE/action/name
    if (src.parent!=root or src.stem!=digest or Path(name).name!=name or src.suffix.lower() not in EXTENSIONS
            or uuid.UUID(hex=action).hex!=action or src.resolve()!=src or dst.resolve()!=dst
            or any(linked(p) for p in (root,root/QUARANTINE,dst.parent,src,dst) if p.exists())):
        raise ValueError('Invalid intake or Quarantine path.')
    return src,dst


def relocate(directory,action,files,restore=False,recover=False):
    # Preflight the entire batch. Never replace a file created since the review.
    planned=[]
    for digest,name in files.items():
        src,dst=paths(directory,action,digest,name)
        if restore:
            src,dst=dst,src
        if recover and not src.exists() and dst.is_file() and verified_file(dst,digest,dst.stat().st_size):
            continue
        if (dst.exists() or dst.is_symlink() or not src.is_file()
                or not verified_file(src,digest,src.stat().st_size)):
            raise ValueError('A duplicate changed or its destination is occupied. Nothing was overwritten.')
        planned.append((src,dst))
    for src,dst in planned:
        dst.parent.mkdir(parents=True,exist_ok=True)
        if os.name=='nt':
            src.rename(dst)
        else:
            os.link(src,dst)
            src.unlink()


def restamp(db,directory,files):
    for sha,name in files.items():
        path=directory/'files'/name
        stamp=stat_key(path)
        db.execute('UPDATE object_sites SET stamp=? WHERE digest=? AND external_path IS NULL',(stamp,sha))
        for key,raw in db.execute('SELECT id,evidence FROM auto_pairs WHERE a=? OR b=?',(sha,sha)).fetchall():
            pair=json.loads(raw)
            for f in pair['files']:
                if f['sha']==sha and f['path']==str(path):
                    f['stamp']=stamp
            db.execute('UPDATE auto_pairs SET evidence=? WHERE id=?',(json.dumps(pair),key))


def library_result(engine,operation,rep):
    result=engine.library.operation(operation,rep['library'])
    if result['state']!='missing' and (result.get('media_id')!=rep['id'] or result.get('new_sha')!=rep['new']
                                       or result.get('old_sha')!=rep['old']):
        raise ValueError('This Library operation no longer matches the review.')
    return result


def restore_library(db,directory,engine,operation,rep):
    # An interrupted replacement or Undo can resume from either side of the Library commit.
    result=library_result(engine,operation,rep)
    if result['state']=='missing':
        return
    src=directory/'files'/rep['name']
    if src.parent!=directory/'files' or src.stem!=rep['new'] or src.resolve()!=src:
        raise ValueError('The download restore path changed.')
    if result['state']=='applied':
        if not src.exists():
            restore_exact(src,Path(result['path']),rep['new'])
        if not verified_file(src,rep['new'],rep['size']):
            raise ValueError('The original download path is occupied. Nothing was overwritten.')
        result=engine.library.undo(operation,rep['library'])
    old=Path(result['path'])
    if result['state']!='undone' or not verified_file(old,rep['old'],old.stat().st_size):
        raise ValueError('Could not verify the restored Library original.')
    db.execute('UPDATE object_sites SET external_path=NULL WHERE digest=?',(rep['new'],))
    restamp(db,directory,{rep['new']:rep['name']})
    for key,raw in db.execute('SELECT id,evidence FROM auto_pairs WHERE a=? OR b=?',(rep['old'],rep['old'])).fetchall():
        evidence=json.loads(raw)
        for f in evidence['files']:
            if f['library_id']==rep['id'] and f['sha']==rep['old']:
                f.update(path=str(old),stamp=stat_key(old))
        db.execute('UPDATE auto_pairs SET evidence=? WHERE id=?',(json.dumps(evidence),key))


def replace_reference(queue,db,current,engine,keys,records,movable,sha,target):
    """Keep only this is an explicit version choice, including protected originals."""
    pairs={k:info(db,k) for k in keys}
    source=records[sha]
    key=next((k for k,p in pairs.items() if {f['sha'] for f in p['files']}=={sha,target['sha']}),None)
    if not key:
        raise ValueError('Split unrelated photos before replacing a protected reference.')
    extras=movable-{sha}
    if not extras and target['library_id']:
        return replace_library(queue,db,current,engine,dict(pair=key,sha=sha))
    check_survivors(db,engine,records,set(records)-{sha})
    verify_files(queue,current,engine,records.values())
    for d in movable:
        row=db.execute("""SELECT o.filename FROM objects o JOIN object_sites s USING(digest)
                          WHERE o.digest=? AND s.external_path IS NULL""",(d,)).fetchone()
        if row!=(Path(records[d]['path']).name,):
            raise ValueError('The download is no longer in this intake.')
    if target['library_id']:
        return replace_library(queue,db,current,engine,dict(pair=key,sha=sha),pairs=pairs,extras=extras)
    op=uuid.uuid4().hex
    rep=reference_swap.prepare(queue,current,source,target,op)
    payload=replacement_payload(key,sha,pairs,extras)
    payload['source_swap']=rep
    begin_replacement(db,op,payload)
    reference_swap.apply(db,op,rep)
    finish_replacement(db,queue.directory,op,payload)


def replacement_payload(key,sha,pairs,extras):
    decisions={}
    files={}
    for k,p in pairs.items():
        for f in p['files']:
            if f['sha'] in extras:
                files[f['sha']]=Path(f['path']).name
        decisions[k]=['replace',sha] if k==key else ['quarantined',sha if any(f['sha']==sha for f in p['files']) else None]
    return dict(focus=key,pairs=decisions,marks={},files=files,after={sha:'accepted',**{d:'quarantined' for d in extras}})


def begin_replacement(db,op,payload):
    db.execute("INSERT INTO auto_actions(action,created,label,state,payload) VALUES(?,?,'replace','moving',?)",
               (op,time.time(),json.dumps(payload)))
    db.commit()
    db.execute('BEGIN IMMEDIATE')


def finish_replacement(db,directory,op,payload):
    files=payload['files']
    if files:
        relocate(directory,op,files)
        db.executemany('INSERT INTO auto_quarantine VALUES(?,?,?)',((d,op,n) for d,n in files.items()))
    db.executemany('UPDATE auto_pairs SET decision=?,chosen=? WHERE id=?',
                   ((choice,keeper,k) for k,(choice,keeper) in payload['pairs'].items()))
    db.executemany('UPDATE auto_review SET decision=? WHERE digest=?',((v,d) for d,v in payload['after'].items()))
    db.execute("UPDATE auto_actions SET state='done',payload=? WHERE action=?",(json.dumps(payload),op))
    release(db)


def replace_library(queue,db,current,engine,body,*,pairs=None,extras=()):
    key=body.get('pair')
    pair=info(db,key)
    source,target=sorted(pair['files'],key=lambda f:bool(f['library_id']))
    sha=source['sha']
    if (not target['library_id'] or source['library_id'] or sha!=body.get('sha')
            or Path(source['path']).parent!=queue.directory/'files' or source['size']>256*1024*1024
            or db.execute('SELECT decision FROM auto_review WHERE digest=?',(sha,)).fetchone()!=('duplicate',)):
        raise ValueError('Select an incoming photo and its matching Library image.')
    if not pairs and db.execute('SELECT 1 FROM auto_pairs WHERE decision IS NULL AND id!=? AND (a IN (?,?) OR b IN (?,?))',
                  (key,sha,target['sha'],sha,target['sha'])).fetchone():
        raise ValueError('Resolve or split the other matches for this pair before replacing the Library original.')
    check_survivors(db,engine,{f['sha']:f for f in pair['files']},{target['sha'],*extras})
    instance=current['config'].get('library_instance')
    if instance and engine.library.request('/api/tracking/status')['instance']!=instance:
        raise ValueError('Reconnect the Media Library linked to this collection before replacing the photo.')
    verify_files(queue,current,engine,pair['files'])
    catalog=engine.library.catalog(current['config']['character_id'])
    source_path=Path(source['path'])
    rep=dict(library=catalog['library_id'],id=target['library_id'],old=target['sha'],new=sha,
             name=source_path.name,size=source['size'])
    operation=uuid.uuid4().hex
    payload=replacement_payload(key,sha,pairs or {key:pair},extras)
    payload['replacement']=rep
    begin_replacement(db,operation,payload)
    data=source_path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=sha:
        raise ValueError('The incoming photo changed.')
    from download_queue import intake_name
    result=engine.library.replace(data,name=intake_name(engine.state_dir,source_path,sha),media_id=rep['id'],
                                   expected_sha=rep['old'],operation=operation,library_id=rep['library'])
    keeper=Path(result['path'])
    if (result.get('state')!='applied' or result.get('new_sha')!=sha or result.get('media_id')!=rep['id']
            or not inside(keeper,canonical(catalog['root']))):
        raise ValueError('Could not verify the Library replacement.')
    db.execute('UPDATE object_sites SET external_path=?,stamp=? WHERE digest=?',(str(keeper),stat_key(keeper),sha))
    finish_replacement(db,queue.directory,operation,payload)
    delete_exact(source_path,keeper,sha)


def recover(db,directory,engine):
    for action,state,raw in db.execute("SELECT action,state,payload FROM auto_actions WHERE state IN ('moving','restoring')").fetchall():
        data=json.loads(raw)
        files=data['files']
        if 'source_swap' in data or 'replacement' in data:
            if 'source_swap' in data:
                reference_swap.restore(db,data['source_swap'])
            else:
                restore_library(db,directory,engine,action,data['replacement'])
            if state=='restoring':
                relocate(directory,action,files,restore=True,recover=True)
                restamp(db,directory,files)
                db.execute('DELETE FROM auto_quarantine WHERE action=?',(action,))
                db.executemany("UPDATE auto_pairs SET decision=NULL,chosen=NULL WHERE id=?",((k,) for k in data['pairs']))
                db.executemany("UPDATE auto_review SET decision='duplicate' WHERE digest=?",((d,) for d in data['after']))
                db.execute("UPDATE auto_actions SET state='undone' WHERE action=?",(action,))
                release(db)
                continue
        relocate(directory,action,files,restore=state=='moving',recover=True)
        if state=='moving':
            restamp(db,directory,files)
        db.execute('UPDATE auto_actions SET state=? WHERE action=?',('cancelled' if state=='moving' else 'done',action))
    db.commit()


def change_marks(db,marks):
    for sha,keep in marks.items():
        if keep:
            db.execute('INSERT OR IGNORE INTO auto_keeps VALUES(?)',(sha,))
        else:
            db.execute('DELETE FROM auto_keeps WHERE digest=?',(sha,))


def undo_action(db,directory,engine,action):
    if not action or summary(db)['undo']!=action:
        raise ValueError('Undo history changed. Refresh duplicate review.')
    data=json.loads(db.execute('SELECT payload FROM auto_actions WHERE action=?',(action,)).fetchone()[0])
    for sha,decision in data['after'].items():
        if db.execute('SELECT decision FROM auto_review WHERE digest=?',(sha,)).fetchone()!=(decision,):
            raise ValueError('A photo has since been reviewed or imported. Its newer decision was preserved.')
    for key,values in data['pairs'].items():
        if db.execute('SELECT decision,chosen FROM auto_pairs WHERE id=?',(key,)).fetchone()!=tuple(values):
            raise ValueError('A comparison has changed. Refresh duplicate review.')
    files=data['files']
    if 'source_swap' in data:
        reference_swap.restore(db,data['source_swap'],preflight=True)
    if 'replacement' in data:
        src=directory/'files'/data['replacement']['name']
        if src.exists() or src.is_symlink():
            raise ValueError('Original path occupied. Nothing was overwritten.')
    for digest,name in files.items():
        src,dst=paths(directory,action,digest,name)
        if src.exists() or src.is_symlink() or not dst.is_file() or not verified_file(dst,digest,dst.stat().st_size):
            raise ValueError('Original path occupied or Quarantine copy changed. Nothing was overwritten.')
    if files or 'replacement' in data or 'source_swap' in data:
        db.execute("UPDATE auto_actions SET state='restoring' WHERE action=?",(action,))
        db.commit()
        db.execute('BEGIN IMMEDIATE')
    if 'source_swap' in data:
        reference_swap.restore(db,data['source_swap'])
    if 'replacement' in data:
        restore_library(db,directory,engine,action,data['replacement'])
    if files:
        relocate(directory,action,files,restore=True)
        restamp(db,directory,files)
        db.execute('DELETE FROM auto_quarantine WHERE action=?',(action,))
    for sha,decision in data['after'].items():
        if not db.execute("UPDATE auto_review SET decision='duplicate' WHERE digest=? AND decision=?",(sha,decision)).rowcount:
            raise ValueError('A newer review decision was preserved.')
    db.executemany("UPDATE auto_pairs SET decision=?,chosen=NULL WHERE id=?",
                   ((data.get('previous',{}).get(k),k) for k in data['pairs']))
    discard_matches.relink_restored(db,data['pairs'])
    change_marks(db,data['marks'])
    db.execute("UPDATE auto_actions SET state='undone' WHERE action=?",(action,))
    release(db)
    return data['focus']


def apply_action(queue,db,current,engine,body):
    choice=body['choice']
    if 'expected' in body and body['expected']!=summary(db)['undo']:
        raise ValueError('Review changed. Refresh before continuing.')
    if choice=='undo':
        return undo_action(db,queue.directory,engine,body.get('expected'))
    if choice=='replace':
        return replace_library(queue,db,current,engine,body)
    if choice=='reset':
        # Only reopen untouched intake suggestions. Never reverse an import or a file move.
        previous={}
        for key,decision,raw in db.execute("""SELECT p.id,p.decision,p.evidence FROM auto_pairs p
                LEFT JOIN auto_review x ON x.digest=p.a LEFT JOIN auto_review y ON y.digest=p.b
                WHERE p.decision IN ('both','different') AND p.chosen IS NULL
                AND (x.decision IN ('duplicate','pending') OR y.decision IN ('duplicate','pending'))
                AND coalesce(x.decision,'pending') IN ('duplicate','pending')
                AND coalesce(y.decision,'pending') IN ('duplicate','pending')"""):
            try:
                verify_files(queue,current,engine,json.loads(raw)['files'])
            except (OSError,ValueError):
                continue
            previous[key]=decision
        marks={d:True for d, in db.execute("SELECT digest FROM auto_keeps JOIN auto_review USING(digest) WHERE decision IN ('pending','duplicate')")}
        if not previous and not marks:
            raise ValueError('No eligible Keep or Different image decisions to reset.')
        db.executemany('UPDATE auto_pairs SET decision=NULL WHERE id=?',((k,) for k in previous))
        db.executemany('DELETE FROM auto_keeps WHERE digest=?',((d,) for d in marks))
        release(db)
        payload=dict(focus=next(iter(previous),None),pairs={k:[None,None] for k in previous},marks=marks,
                     files={},after={},previous=previous)
        db.execute("INSERT INTO auto_actions(action,created,label,state,payload) VALUES(?,?,'reset','done',?)",
                   (uuid.uuid4().hex,time.time(),json.dumps(payload)))
        return payload['focus']
    keys=body.get('pairs',[body.get('pair')])
    if not isinstance(keys,list) or not keys or not all(isinstance(k,str) for k in keys):
        raise ValueError('Select the comparisons to resolve.')
    pairs={key:info(db,key) for key in keys}
    records={f['sha']:f for pair in pairs.values() for f in pair['files']}
    incoming={sha for sha, in db.execute("SELECT digest FROM auto_review WHERE decision='duplicate'")}
    movable={sha for sha,f in records.items() if sha in incoming and not f.get('library_id')
             and Path(f['path']).parent==queue.directory/'files' and Path(f['path']).stem==sha}
    marks={d for d, in db.execute('SELECT digest FROM auto_keeps')}
    decisions={}
    set_marks={}
    targets=set()
    preferences={}
    if choice in ('different','both'):
        decisions={k:(choice,None) for k in pairs}
    elif choice in ('first','second') and len(pairs)==1:
        a,b=(f['sha'] for f in pairs[keys[0]]['files'])
        keeper,other=(a,b) if choice=='first' else (b,a)
        decisions[keys[0]]=(choice,keeper)
        if other in movable:
            targets.add(other)
    elif choice=='mark':
        sha=body.get('sha')
        if sha not in movable or not isinstance(body.get('keep'),bool):
            raise ValueError('Reference and imported files are protected.')
        set_marks[sha]=body['keep']
    elif choice in ('finish','quarantine','only','move'):
        if choice!='move':
            # A stale or partial group must never authorize an expanded batch.
            group=next((g for g in groups(db,queue.directory,engine)['groups'] if g['id']==keys[0]),None)
            if not group or set(pairs)!={e['id'] for e in group['edges']}:
                raise ValueError('The group changed. Refresh before continuing.')
            if choice=='quarantine':
                targets=movable
            elif choice=='only':
                keeper=body.get('sha')
                if keeper not in records:
                    raise ValueError('Choose a keeper.')
                protected=set(records)-movable
                if keeper in movable and protected:
                    if len(protected)!=1:
                        raise ValueError('Multiple protected originals. Use Different image to isolate the one to replace.')
                    return replace_reference(queue,db,current,engine,keys,records,movable,keeper,records[next(iter(protected))])
                targets=movable-{keeper}
                preferences={d:keeper for d in records if d!=keeper}
            else:
                choices,blocked = constraints(db,engine,records)
                targets=movable-marks-retained(engine,records,choices,blocked)
                keepers=set(records)-targets
                if not keepers:
                    raise ValueError('Mark at least one photo Keep.')
                if len(keepers)==1:
                    preferences={d:next(iter(keepers)) for d in targets}
            decisions={k:('both',None) for k in pairs}
        else:
            preferences=body.get('selection')
            if not isinstance(preferences,dict) or not preferences:
                raise ValueError('Select incoming copies to move.')
            targets=set(preferences)
            if not targets<=movable-marks or not set(preferences.values())<=set(records)-targets:
                raise ValueError('A keeper or protected file cannot be moved.')
            for target,keeper in preferences.items():
                if not any({f['sha'] for f in p['files']}=={target,keeper} for p in pairs.values()):
                    raise ValueError('Select a directly matching keeper.')
        for k,p in pairs.items():
            a,b=(f['sha'] for f in p['files'])
            if preferences.get(a)==b or preferences.get(b)==a:
                decisions[k]=('first',a) if preferences.get(b)==a else ('second',b)
            elif a in targets or b in targets:
                decisions[k]=('quarantined',None)
    else:
        raise ValueError('Choose how to review these copies.')
    if targets:
        check_survivors(db,engine,records,targets)
    verify_files(queue,current,engine,records.values())
    files={d:Path(records[d]['path']).name for d in targets}
    for d in targets:
        for key, in db.execute('SELECT id FROM auto_pairs WHERE (a=? OR b=?) AND decision IS NULL',(d,d)):
            decisions.setdefault(key,('quarantined',None))
        set_marks[d]=False
    if targets:
        for d,name in files.items():
            if db.execute("""SELECT o.filename FROM objects o JOIN object_sites s USING(digest)
                           WHERE o.digest=? AND s.external_path IS NULL""",(d,)).fetchone()!=(name,):
                raise ValueError('This file is outside the active intake.')
    action=uuid.uuid4().hex
    payload=dict(focus=keys[0],pairs=decisions,marks={d:d in marks for d in set_marks},files=files)
    db.execute("INSERT INTO auto_actions(action,created,label,state,payload) VALUES(?,?,?,?,?)",
               (action,time.time(),choice,'moving',json.dumps(payload)))
    if files:
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        relocate(queue.directory,action,files)
        db.executemany('INSERT INTO auto_quarantine VALUES(?,?,?)',((d,action,n) for d,n in files.items()))
        db.executemany("UPDATE auto_review SET decision='quarantined' WHERE digest=?",((d,) for d in files))
    for key,(decision,chosen) in decisions.items():
        db.execute('UPDATE auto_pairs SET decision=?,chosen=? WHERE id=?',(decision,chosen,key))
    change_marks(db,set_marks)
    release(db)
    payload['after']={sha:state for sha,state in db.execute("SELECT digest,decision FROM auto_review WHERE decision!='duplicate'")
                      if sha in incoming}
    db.execute("UPDATE auto_actions SET state='done',payload=? WHERE action=?",(json.dumps(payload),action))
    return None


def plan_moves(queue,db,body,engine):
    scope=body.get('scope','all')
    visual=body.get('plan')=='visual'
    scanner=Engine(queue.directory/'auto-comparison')
    result=[]
    upgrades=[]
    with scanner.db() as cache:
        pixels=dict(cache.execute('SELECT sha,pixel FROM files WHERE pixel IS NOT NULL'))
    for g in groups(db,queue.directory,engine)['groups']:
        records={f['sha']:dict(f) for f in g['files']}
        links={}
        for edge in g['edges']:
            links[frozenset((edge['a'],edge['b']))]=edge['id']
            for f in info(db,edge['id'])['files']:
                records[f['sha']].update(path=f['path'],stamp=f['stamp'],pixel=f.get('pixel') or pixels.get(f['sha']))
        files=list(records.values())
        if visual:
            separated={tuple(sorted((a,b))) for a in records for b in records if a!=b and frozenset((a,b)) not in links}
            separated.update(tuple(sorted((edge['a'],edge['b']))) for edge in g['edges']
                             if edge['kind'].startswith('Review only'))
            offers=[]
            moves=scanner._verified_group(files,set(),separated,scope,offers)
            for u in offers:
                source,library=u['source']['sha'],u['current']['sha']
                upgrades.append(dict(source=source,current=library,pair=links[frozenset((source,library))]))
        else:
            moves=[]
            kept=[]
            for r in sorted(files,key=lambda r:(r['reference'],r['keep'],r['date'] or ''),reverse=True):
                match=next((k for k in kept if (scope!='folder' or Path(k['path']).parent==Path(r['path']).parent)
                    and frozenset((r['sha'],k['sha'])) in links and
                    (k['sha']==r['sha'] or (body.get('plan')=='pixels' and k['pixel'] and k['pixel']==r['pixel']))),None)
                if match and not r['keep']:
                    moves.append(dict(target=r,keeper=match))
                else:
                    kept.append(r)
        result.extend(dict(target=m['target']['sha'],keeper=m['keeper']['sha']) for m in moves)
    return dict(moves=result,upgrades=upgrades)


@tracking.journal().action('manual')
def review(queue,current,engine,body):
    with review_lock, closing(queue.connect()) as db, db:
        recover(db,queue.directory,engine)
        resolved=None
        if body.get('view') not in ('count','history'):
            resolved=resolve_library_copies(db,current,engine,body)
        focus=None
        if body.get('plan'):
            return plan_moves(queue,db,body,engine)
        if body.get('view')=='history':
            return [dict(created=t,state=state,label=label,files=list(json.loads(raw)['files'].values()))
                    for t,state,label,raw in db.execute('SELECT created,state,label,payload FROM auto_actions ORDER BY seq DESC LIMIT 200')]
        if body.get('choice'):
            db.execute('BEGIN IMMEDIATE')
            try:
                focus=apply_action(queue,db,current,engine,body)
            except Exception:
                db.rollback()
                recover(db,queue.directory,engine)
                raise
        if body.get('view')=='groups':
            result=dict(groups(db,queue.directory,engine),focus=focus)
            library_files=[r for g in result['groups'] for r in g['files'] if r['library_info']]
            if library_files and current.get('config',{}).get('character_id'):
                try:
                    catalog=resolved or engine.library.catalog(current['config']['character_id'])
                    indexed={(m['id'],m['sha']):m for m in catalog['files']}
                    for r in library_files:
                        f=next(f for f in info(db,r['pair'])['files'] if f['sha']==r['sha'])
                        meta=indexed.get((f['library_id'],r['sha']))
                        if meta:
                            r['library_info']={k:meta[k] for k in ('name','character_name','favorite','featured',
                                'categories','in_review','in_purgatory','in_all','sets') if k in meta}
                except (OSError,ValueError):
                    # Review can still show independent groups. Actions revalidate their own originals.
                    pass
            return result
        if body.get('view')=='result':
            return dict(summary(db),count=db.execute('SELECT count(*) FROM auto_pairs WHERE decision IS NULL').fetchone()[0],focus=focus)
        count=db.execute('SELECT count(*) FROM auto_pairs WHERE decision IS NULL').fetchone()[0]
        if body.get('view')=='count':
            return dict(count=count)
        if not count:
            return dict(count=0)
        offset=int(body.get('offset',0))%count
        key=db.execute('SELECT id FROM auto_pairs WHERE decision IS NULL ORDER BY rowid LIMIT 1 OFFSET ?',(offset,)).fetchone()[0]
        pair=info(db,key)
        for f in pair['files']:
            f['source']='Media Library' if f['library_id'] else 'Workbench'
            if Path(f['path']).parent==queue.directory/'files':
                f['source']='Download'
            row=db.execute("""SELECT post_id,post_date,link_position FROM occurrences JOIN media USING(media_key)
                              WHERE digest=? ORDER BY occurrences.rowid LIMIT 1""",(f['sha'],)).fetchone()
            if row:
                f.update(post=row[0],date=row[1],position=row[2])
            del f['path'],f['stamp']
        return dict(count=count,id=key,offset=offset,**pair)
