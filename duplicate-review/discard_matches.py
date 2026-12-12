"""Follow Workbench discard decisions in an intake, preserving source identity."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import same_photo
from engine import QUARANTINE, linked, stat_key
from download_queue import verified_file
from source_navigation import photo_hashes


def area(f):
    return f['w']*f['h']


def valid(f):
    path = Path(f['path'])
    return (verified_file(path, f['sha'], f['size']) and not linked(path)
            and stat_key(path) == f['stamp'])


def proven(lo,hi):
    return bool(lo.get('pixel') and lo['pixel']==hi.get('pixel')) or same_photo.verify(
        same_photo.prepare(Path(lo['path'])),same_photo.prepare(Path(hi['path'])))


def plan(queue, current, main, matches, paused):
    if not main or not matches:
        return []
    path = main.state_dir/'organizer.sqlite3'
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        discarded = {d for d, in db.execute('SELECT hash FROM discarded')}
    if not discarded:
        return []
    from download_posts import attach
    catalog = dict(current.get('source_catalog', {}))
    attach(catalog, queue.database, {})
    originals = {i['sha']: i for i in catalog.values() if not i.get('quarantine_only')
                 and photo_hashes(i) & discarded and i.get('media_type','image')=='image'}
    exact = {a['sha'] for a,b,_,_ in matches if a['sha']==b['sha']}
    choices = {}
    for a,b,kind,_ in matches:
        if (kind or '').startswith('Review only'):
            continue
        if paused():
            return []
        if a['reference']:
            a,b = b,a
        item = originals.get(b['sha'])
        if (not item or not item.get('id') or a['reference'] or not b['reference'] or a['sha'] in exact
                or b['library'] or item['path'] != b['path']):
            continue
        lo,hi = sorted((a,b), key=area)
        try:
            if not proven(lo,hi):
                continue
        except (OSError, ValueError):
            continue
        choices.setdefault(a['sha'],[]).append((a,b,item))
    # The scanner compares one representative per pixel family. If another
    # download shares its pixels, verify that one against the discard too.
    additional=[]
    for left,right,kind,score in matches:
        if left['reference'] or right['reference'] or not left.get('pixel') or left['pixel']!=right.get('pixel'):
            continue
        for rep,other in ((left,right),(right,left)):
            if other['sha'] in choices or other['sha'] in exact or len(choices.get(rep['sha'],[]))!=1:
                continue
            _,original,item=choices[rep['sha']][0]
            lo,hi=sorted((other,original),key=area)
            if proven(lo,hi):
                choices[other['sha']]=[(other,original,item)]
                additional.append((other,original,'Verified visual copy',None))
    matches.extend(additional)
    # Never infer an identity through a chain of loose similarity edges.
    return [v[0] for v in choices.values() if len(v)==1]


def eligible(directory, current, item, old):
    p = Path(old['path'])
    if (item.get('reference') or item.get('existing_sets') or QUARANTINE in p.parts
            or any(k.startswith('library:') for k in item.get('sources',{}))
            or any(c.get('reference') and not c.get('quarantine') for c in item.get('copies',[]))):
        return False
    if p.parent == directory/'files':
        return p.stem == old['sha']
    return any(p.is_relative_to(Path(r)) and Path(r).resolve()==Path(r)
               for r in current.get('config',{}).get('roots',[]))


def apply(queue, current, main, db, plans, move):
    """Consume only unresolved direct pairs. Keep the old file until commit."""
    if not plans:
        return
    with closing(sqlite3.connect(main.state_dir/'organizer.sqlite3',timeout=10)) as org, org:
        org.execute('BEGIN IMMEDIATE')
        discarded = {d for d, in org.execute('SELECT hash FROM discarded')}
        upgrades = {}
        smaller = {}
        keys = []
        for new,old,item in plans:
            d,h = new['sha'],old['sha']
            if not photo_hashes(item) & discarded:
                continue
            row = db.execute("""SELECT id FROM auto_pairs WHERE a=? AND b=? AND decision IS NULL
                AND EXISTS(SELECT 1 FROM auto_review WHERE digest=? AND decision='duplicate')
                AND NOT EXISTS(SELECT 1 FROM auto_keeps WHERE digest=?)""",(d,h,d,d)).fetchone()
            if not row:
                continue
            if area(new)<=area(old):
                smaller[d]=h
                keys.append(row[0])
            elif eligible(queue.directory,current,item,old) and (h not in upgrades or area(new)>area(upgrades[h][0])):
                upgrades[h]=(new,old,item,row[0])
        # When several sizes arrive together the winner must directly explain
        # each additional upgrade. Shared resemblance to the old file is insufficient.
        for new,old,item in plans:
            winner=upgrades.get(old['sha'])
            d=new['sha']
            if not winner or d==winner[0]['sha'] or area(new)<=area(old):
                continue
            best=winner[0]
            pair=db.execute('''SELECT id FROM auto_pairs WHERE decision IS NULL AND
                ((a=? AND b=?) OR (a=? AND b=?)) AND NOT EXISTS(SELECT 1 FROM auto_keeps WHERE digest=?)''',
                (d,best['sha'],best['sha'],d,d)).fetchone()
            if pair and proven(new,best):
                smaller[d]=best['sha']
                keys.append(pair[0])
        if smaller:
            move(dict(choice='move',pairs=keys,selection=smaller))
        for h,(new,old,item,key) in upgrades.items():
            d = new['sha']
            if not valid(new) or not valid(old):
                raise ValueError('A discarded photo or download changed. Refresh duplicate review.')
            if db.execute('SELECT 1 FROM discard_upgrades WHERE original=?',(h,)).fetchone():
                continue
            if db.execute('SELECT 1 FROM auto_pairs WHERE (a=? OR b=?) AND decision IS NULL AND id!=?',(h,h,key)).fetchone():
                # Another active comparison still needs these bytes.
                continue
            with main.db() as review:
                if review.execute("SELECT 1 FROM moves WHERE keeper_path=? AND state='moved' AND dst=''",(old['path'],)).fetchone():
                    continue
            evidence=dict(item=item,old=old,new=new,recipe=same_photo.VERSION)
            db.execute('INSERT INTO discard_upgrades VALUES(?,?,?)',(h,d,json.dumps(evidence)))
            db.execute("UPDATE auto_pairs SET decision='discard_upgrade' WHERE id=?",(key,))
            db.execute("UPDATE auto_review SET decision='accepted' WHERE digest=?",(d,))
            # The new reference may still have unresolved comparisons with other incoming photos.
            db.execute("""UPDATE auto_pairs SET decision='discard_reference' WHERE decision IS NULL
                        AND (a=? OR b=?) AND NOT EXISTS (SELECT 1 FROM auto_review r
                        WHERE r.digest IN (auto_pairs.a,auto_pairs.b) AND r.digest!=?
                        AND r.decision IN ('duplicate','pending','checking'))""",(d,d,d))
            db.commit()
            # Verify both again after persisting evidence. A failure leaves an extra,
            # never a missing survivor or an unrecorded replacement.
            if valid(old) and valid(new) and stat_key(Path(old['path']))==old['stamp']:
                Path(old['path']).unlink()
            db.execute('BEGIN IMMEDIATE')



def relink_restored(db, keys):
    """Undo can reopen a comparison long after its discarded reference changed."""
    if not db.execute('SELECT 1 FROM discard_upgrades LIMIT 1').fetchone():
        return
    for key in keys:
        row=db.execute('SELECT evidence FROM auto_pairs WHERE id=? AND decision IS NULL',(key,)).fetchone()
        if not row:
            continue
        evidence=json.loads(row[0])
        changed=False
        for f in evidence['files']:
            seen=set()
            while f['sha'] not in seen:
                seen.add(f['sha'])
                upgrade=db.execute('SELECT evidence FROM discard_upgrades WHERE original=?',(f['sha'],)).fetchone()
                if not upgrade:
                    break
                preferred=json.loads(upgrade[0])['new']
                f.update({k:preferred[k] for k in ('sha','path','stamp','w','h','size','pixel')})
                changed=True
        if changed:
            a,b=(f['sha'] for f in evidence['files'])
            if a==b or db.execute('''SELECT 1 FROM auto_pairs WHERE id!=? AND decision IS NULL
                    AND ((a=? AND b=?) OR (a=? AND b=?))''',(key,a,b,b,a)).fetchone():
                db.execute("UPDATE auto_pairs SET decision='discard_reference' WHERE id=?",(key,))
            else:
                evidence.update(kind='Possible visual match',score=0)
                db.execute('UPDATE auto_pairs SET a=?,b=?,evidence=? WHERE id=?',(a,b,json.dumps(evidence),key))

def project(db, catalog, directory):
    """Rebuild preferred versions from receipts, including after a source rescan."""
    aliases = {}
    rows = list(db.execute('SELECT original,preferred,evidence FROM discard_upgrades ORDER BY rowid'))
    final = {old:new for old,new,_ in rows}
    for old,new,raw in reversed(rows):
        final[old] = final.get(new,new)
    for old,new,raw in rows:
        data=json.loads(raw)
        item=data['item']
        ident=item['id']
        if new != final[old]:
            continue
        rec=data['new']
        path=Path(rec['path'])
        if path.parent!=directory/'files' or path.stem!=new or not path.is_file() or path.resolve()!=path:
            continue
        if stat_key(path)!=rec['stamp'] and not valid(rec):
            continue
        retired={h for h,d in final.items() if d==new}
        current=catalog.get(ident,item)
        if current['sha'] not in retired|{new}:
            continue
        # Re-read downloaded occurrences below, including later reposts. Keep
        # folder evidence even when a fresh inventory no longer sees the file.
        sources={}
        origins=[]
        copies=[]
        for source in (item,current,catalog.get(new,{})):
            for o in source.get('origins',[]):
                if o.get('media_key'):
                    o=dict(o, original_path=o.get('original_path',o.get('path')),path=str(path),
                           matched_version_sha=o.get('matched_version_sha',source.get('sha')))
                if o not in origins:
                    origins.append(o)
                    sources[o['key']]=o
            for copy in source.get('copies',[]):
                if copy['sha'] not in retired and copy not in copies:
                    copies.append(copy)
        live=catalog.pop(new,None)
        preferred=dict(item,sha=new,path=str(path),stamp=stat_key(path),intake_photo=True)
        if live and live.get('reference') and live['sha']==new:
            preferred.update(live,id=ident)
        preferred.pop('analysis_sha',None)
        catalog[ident]=dict(preferred,
                            origins=origins,sources=sources,copies=copies,retired_hashes=sorted(retired))
        aliases.update({h:ident for h in retired})
    return aliases
