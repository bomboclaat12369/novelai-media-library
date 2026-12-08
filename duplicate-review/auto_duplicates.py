"""Screen new photos with the normal Workbench matcher, isolated from the open review."""
from contextlib import closing
import hashlib
import json
from pathlib import Path

from engine import Engine, EXTENSIONS, canonical, inside, linked, stat_key
from download_queue import verified_file
import tracking


def install(db):
    legacy=not db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_pairs'").fetchone()
    db.execute("""CREATE TABLE IF NOT EXISTS auto_pairs(
        id TEXT PRIMARY KEY,a TEXT,b TEXT,evidence TEXT,decision TEXT,chosen TEXT)""")
    tracking.journal().install(db,{'auto_pairs':(['id'],['id','a','b','evidence','decision','chosen'],
                                                  'download.auto_pair.v1')})
    if legacy:
        db.execute("""UPDATE auto_review SET decision='checking' WHERE decision='pending'
            AND digest IN (SELECT digest FROM objects WHERE lower(substr(filename,65)) IN ("""+
            ','.join('?' for _ in EXTENSIONS)+'))',tuple(EXTENSIONS))


def inputs(queue,current):
    root=queue.directory/'files'
    files={}
    targets={}
    for item in current.get('source_catalog',{}).values():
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
                WHERE m.status='complete' AND (r.decision IS NULL OR r.decision!='skipped')"""):
            p=root/name
            if p.suffix.lower() not in EXTENSIONS:
                continue
            if p.name!=digest+p.suffix or p.parent!=root or not p.is_file() or p.resolve()!=p or linked(p):
                if decision=='checking':
                    raise ValueError('A pending photo is missing. Check the intake folder.')
                continue
            incoming=decision=='checking'
            if incoming:
                targets[p]=digest
            files[p]=(p,not incoming,root)
    return list(files.values()),targets


def seed(scanner,main):
    if not main or not main.database.is_file():
        return
    # Read existing fingerprints on cache misses instead of copying gigabytes of
    # analysis. Keep all new analysis and scan results out of the active review.
    scanner.feature_source=main
    with scanner.db() as db:
        db.execute('ATTACH DATABASE ? AS prior',(str(main.database),))
        for table in ('ignored','separations','group_links'):
            db.execute('DELETE FROM '+table)
            db.execute('INSERT INTO '+table+' SELECT * FROM prior.'+table)


def scan(queue,current,main,progress,paused):
    with closing(queue.connect()) as db:
        if not db.execute("SELECT 1 FROM auto_review WHERE decision='checking'").fetchone():
            return
    progress('Preparing duplicate check')
    files,targets=inputs(queue,current)
    if not targets:
        raise ValueError('No pending photos were readable. Check the intake folder.')
    if paused():
        return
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
    scanner.start([str(queue.directory/'files')],[],'balanced',owner,library_id,download_files=files)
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
        records={r['id']:dict(r) for r in db.execute('SELECT id,path,sha,w,h,size,stamp,library,reference FROM files')}
        if {Path(r['path']):r['sha'] for r in records.values() if not r['reference']}!=targets:
            raise ValueError('A downloaded photo changed during comparison. Check the intake folder.')
        matches=[(records[a],records[b],kind,score) for a,b,kind,score in db.execute(
            'SELECT a,b,kind,score FROM pairs WHERE decision IS NULL')]
    publish(queue,targets,matches)


def publish(queue,targets,matches):
    with closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        decisions=dict(db.execute('SELECT digest,decision FROM auto_review'))
        if any(decisions.get(d)!='checking' for d in targets.values()):
            raise ValueError('The review list changed. Retry the duplicate check.')
        exact={a['sha'] for a,b,_,_ in matches if a['sha']==b['sha'] and a['reference']!=b['reference']}
        for digest in exact:
            db.execute("UPDATE auto_review SET decision='accepted' WHERE digest=?",(digest,))
        for a,b,kind,score in matches:
            if a['reference']:
                a,b=b,a
            if a['reference'] or a['sha']==b['sha'] or (a['sha'] in exact and b['reference']):
                continue
            key=hashlib.sha256('|'.join(sorted((a['sha'],b['sha']))).encode()).hexdigest()
            evidence=dict(kind=kind,score=score,files=[])
            for r in (a,b):
                f={k:r[k] for k in ('sha','path','stamp','w','h','size')}
                f['library_id']=json.loads(r['library'])['id'] if r['library'] else None
                evidence['files'].append(f)
            db.execute("""INSERT INTO auto_pairs VALUES(?,?,?,?,NULL,NULL)
                ON CONFLICT(id) DO UPDATE SET evidence=excluded.evidence,a=excluded.a,b=excluded.b
                WHERE auto_pairs.decision IS NULL""",(key,a['sha'],b['sha'],json.dumps(evidence)))
        db.executemany("UPDATE auto_review SET decision='pending' WHERE digest=? AND decision='checking'",
                       ((d,) for d in targets.values()))
        release(db)


def release(db):
    db.execute("""UPDATE auto_review SET decision=CASE WHEN digest IN (
        SELECT a FROM auto_pairs WHERE decision IS NULL UNION SELECT b FROM auto_pairs WHERE decision IS NULL
        ) THEN 'duplicate' ELSE 'pending' END WHERE decision IN ('duplicate','pending')""")


def info(db,key):
    row=db.execute('SELECT evidence FROM auto_pairs WHERE id=? AND decision IS NULL',(key,)).fetchone()
    if not row:
        raise ValueError('Refresh duplicate review. This pair has changed.')
    return json.loads(row[0])


def checked_path(directory,current,engine,f):
    p=Path(f['path'])
    if p.parent==directory/'files':
        allowed=p.stem==f['sha']
    elif f['library_id']:
        cfg=current['config']
        catalog=engine.library.catalog(cfg['character_id'])
        allowed=inside(p,canonical(catalog['root'])) and any(
            r['id']==f['library_id'] and r['sha']==f['sha'] and canonical(r['path'])==p for r in catalog['files'])
    else:
        allowed=any(r['path']==str(p) and r['sha']==f['sha'] for item in current.get('source_catalog',{}).values()
                    for r in (item,*item.get('copies',[])) if not r.get('quarantine') and not item.get('quarantine_only'))
    if not allowed or not p.is_file() or linked(p) or p.resolve()!=p or stat_key(p)!=f['stamp']:
        raise ValueError('A comparison photo changed. Recheck duplicates.')
    return p


def groups(db,directory):
    """Group only pending edges. A shared file is not proof that all versions match."""
    origins={}
    for sha,name,post,day,num in db.execute("""SELECT m.digest,s.original_name,o.post_id,o.post_date,o.link_position
            FROM media m JOIN occurrences o USING(media_key)
            LEFT JOIN source_details s USING(post_url,link_position,child_position,media_key)
            WHERE m.digest IS NOT NULL ORDER BY o.rowid"""):
        origins.setdefault(sha,(name,post,day,num))
    incoming={r[0] for r in db.execute("SELECT digest FROM auto_review WHERE decision='duplicate'")}
    records={}
    neighbors={}
    edges={}
    for key,raw in db.execute('SELECT id,evidence FROM auto_pairs WHERE decision IS NULL ORDER BY rowid'):
        pair=json.loads(raw)
        a,b=pair['files']
        edges[key]=dict(id=key,a=a['sha'],b=b['sha'],kind=pair['kind'])
        for f in (a,b):
            sha=f['sha']
            neighbors.setdefault(sha,[]).append(key)
            if sha in records:
                continue
            p=Path(f['path'])
            local=p.parent==directory/'files'
            original,post,day,num=origins.get(sha,(None,)*4)
            label='Media Library' if f['library_id'] else 'Download' if local else 'Workbench'
            caption=' · '.join(filter(None,[day,'Post '+post if post else '',f'#{num}' if num else '']))
            title=original if local and original else p.name
            records[sha]=dict(sha=sha,w=f['w'],h=f['h'],size=f['size'],pair=key,
                path=(caption or label)+'/'+title,source=label,date=day,caption=caption or (label if local else p.parent.name),
                reference=sha not in incoming,protected=sha not in incoming)
    visited=set()
    result=[]
    for sha in records:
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
            files.append(records[d])
            for key in neighbors[d]:
                edge=links[key]=edges[key]
                todo.append(edge['b'] if d==edge['a'] else edge['a'])
        files.sort(key=lambda f:(not f['reference'],-f['w']*f['h']))
        for i,f in enumerate(files,1):
            f['id']=i
        result.append(dict(id=next(iter(links)),count=len(files),duplicates=len(files)-1,
            kind=next(iter(links.values()))['kind'] if len(links)==1 else 'Possible visual matches',
            name=Path(files[0]['path']).name,folder=files[0]['caption'],files=files,edges=list(links.values())))
    return dict(groups=result,count=len(edges))


def verify_files(queue,current,engine,files):
    for f in files:
        if not verified_file(checked_path(queue.directory,current,engine,f),f['sha'],f['size']):
            raise ValueError('A comparison photo changed. Recheck duplicates.')


def dismiss_links(queue,db,current,engine,keys,choice):
    if choice not in ('different','both') or not isinstance(keys,list) or not keys or not all(isinstance(k,str) for k in keys):
        raise ValueError('Select the comparisons to resolve.')
    pairs={key:info(db,key) for key in keys}
    verify_files(queue,current,engine,{f['sha']:f for pair in pairs.values() for f in pair['files']}.values())
    db.execute('BEGIN IMMEDIATE')
    for key,pair in pairs.items():
        if info(db,key)!=pair:
            raise ValueError('Refresh duplicate review.')
        db.execute('UPDATE auto_pairs SET decision=? WHERE id=?',(choice,key))
    release(db)


@tracking.journal().action('manual')
def review(queue,current,engine,body):
    with closing(queue.connect()) as db, db:
        choice=body.get('choice')
        if 'pairs' in body:
            dismiss_links(queue,db,current,engine,body['pairs'],choice)
        elif choice:
            key=body.get('pair')
            pair=info(db,key)
            files=pair['files']
            if choice not in ('different','first','second','both'):
                raise ValueError('Choose how to review this pair.')
            verify_files(queue,current,engine,files)
            selected=None
            if choice in ('first','second'):
                selected=files[1 if choice=='second' else 0]['sha']
            db.execute('BEGIN IMMEDIATE')
            if info(db,key)!=pair:
                raise ValueError('Refresh duplicate review.')
            db.execute('UPDATE auto_pairs SET decision=?,chosen=? WHERE id=?',(choice,selected,key))
            if selected:
                other=next(f['sha'] for f in files if f['sha']!=selected)
                if db.execute("UPDATE auto_review SET decision='skipped' WHERE digest=? AND decision='duplicate'",(other,)).rowcount:
                    db.execute("UPDATE auto_pairs SET decision='skipped' WHERE (a=? OR b=?) AND decision IS NULL",(other,other))
            release(db)
        if body.get('view')=='groups':
            return groups(db,queue.directory)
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
