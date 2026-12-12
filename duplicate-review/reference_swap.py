"""Reversible promotion of an incoming photo into a Workbench source slot."""
import json
from pathlib import Path

from engine import QUARANTINE, EXTENSIONS, delete_exact, linked, restore_exact, stat_key
from download_queue import verified_file


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS source_replacements(
        original TEXT PRIMARY KEY, preferred TEXT UNIQUE, evidence TEXT)""")


def project(db, catalog):
    """Keep the saved item ID, Set assignments and original post links on rescan."""
    aliases={}
    rows=list(db.execute('SELECT original,preferred,evidence FROM source_replacements ORDER BY rowid'))
    replaced={old for old,_,_ in rows}
    for old,new,raw in rows:
        rep=json.loads(raw)
        ident=rep['item']['id']
        item=catalog.get(ident,rep['item'])
        if item['sha'] not in (old,new):
            continue
        saved=rep['item']
        preferred=rep['new']
        path=Path(preferred['path'])
        # A subsequent promotion may occupy the same slot. Project intermediate
        # identities as well so all prior hashes follow the current image.
        if new not in replaced:
            if not path.is_file() or path.resolve()!=path or linked(path):
                continue
            if stat_key(path)!=preferred['stamp'] and not valid(path,preferred):
                continue
        fresh=catalog.pop(new,{})
        sources={}
        origins=[]
        copies=[]
        prior={old,*saved.get('retired_hashes',()),*item.get('retired_hashes',())}
        for version in (saved,item,fresh):
            sources.update(version.get('sources',{}))
            for origin in version.get('origins',[]):
                if origin.get('media_key') and version['sha'] in prior:
                    origin=dict(origin,matched_version_sha=origin.get('matched_version_sha',version['sha']))
                if origin not in origins:
                    origins.append(origin)
            for c in version.get('copies',[]):
                if c['sha'] not in prior and c not in copies:
                    copies.append(c)
        base=dict(saved,**item)
        if fresh.get('reference'):
            base.update(fresh)
        else:
            base.update(path=str(path),stamp=preferred['stamp'])
        base.pop('analysis_sha',None)
        catalog[ident]=dict(base,id=ident,sha=new,sources=sources,origins=origins,
                            copies=copies,retired_hashes=sorted(prior))
        aliases.update({d:ident for d in prior})
    return aliases


def valid(path, record):
    return verified_file(path,record['sha'],record['size']) and not linked(path)


def prepare(queue,current,source,target,operation):
    from download_posts import attach
    catalog=dict(current.get('source_catalog',{}))
    attach(catalog,queue.database,{})
    item=next((r for r in catalog.values() if r['sha']==target['sha'] and r['path']==target['path']),None)
    if not item and any(r.get('reference') and any(
            c.get('path')==target['path'] and c.get('sha')==target['sha'] for c in r.get('copies',()))
            for r in catalog.values()):
        raise ValueError('This copy has no unique, verified Library original. Check the Library connection and item before replacing it.')
    if (not item or not item.get('id') or item.get('quarantine_only') or item.get('reference')
            or item.get('existing_sets') or any(k.startswith('library:') for k in item.get('sources',{}))):
        raise ValueError('This reference is linked to a Library item or changed. Refresh the collection before replacing it.')
    original=Path(target['path'])
    incoming=Path(source['path'])
    files=queue.directory/'files'
    if (incoming.parent!=files or incoming.stem!=source['sha'] or incoming.suffix.lower() not in EXTENSIONS
            or original.suffix.lower() not in EXTENSIONS or QUARANTINE in original.parts):
        raise ValueError('Choose a source photo and an incoming download.')
    if original.parent==files and original.stem==target['sha']:
        # Content-addressed filenames must never contain different bytes.
        destination=incoming
    elif any(original.is_relative_to(Path(r)) and Path(r).resolve()==Path(r)
             for r in current.get('config',{}).get('roots',[])):
        destination=original
        if original.suffix.lower().replace('.jpeg','.jpg')!=incoming.suffix.lower().replace('.jpeg','.jpg'):
            destination=original.with_suffix(incoming.suffix)
    else:
        raise ValueError('Only photos in this Workbench collection can be replaced.')
    backup=files/QUARANTINE/operation/(target['sha']+original.suffix)
    for p in (backup,destination):
        if p.resolve()!=p or p.is_symlink() or (p not in (original,incoming) and p.exists()):
            raise ValueError('The replacement path is occupied or linked. No files were changed.')
    return dict(item=item,old=target,new=dict(source,path=str(destination)),
                incoming=str(incoming),backup=str(backup))


def apply(db,op,rep):
    old,new=rep['old'],rep['new']
    backup=Path(rep['backup'])
    original,dest,src=Path(old['path']),Path(new['path']),Path(rep['incoming'])
    backup.parent.mkdir(parents=True,exist_ok=False)
    if backup.resolve()!=backup or not valid(src,new):
        raise ValueError('The incoming photo or Quarantine directory changed.')
    restore_exact(backup,original,old['sha'])
    delete_exact(original,backup,old['sha'])
    if dest!=src:
        restore_exact(dest,src,new['sha'])
        delete_exact(src,dest,new['sha'])
    new['stamp']=stat_key(dest)
    db.execute('INSERT INTO source_replacements VALUES(?,?,?)',(old['sha'],new['sha'],json.dumps(rep)))
    db.execute('INSERT INTO auto_quarantine VALUES(?,?,?)',(old['sha'],op,backup.name))
    db.execute('UPDATE object_sites SET external_path=?,stamp=? WHERE digest=?',
               (None if dest==src else str(dest),new['stamp'],new['sha']))


def restore(db,rep,*,preflight=False):
    old,new=rep['old'],rep['new']
    backup=Path(rep['backup'])
    original,dest,src=Path(old['path']),Path(new['path']),Path(rep['incoming'])
    for p in (original,dest,src,backup):
        if p.resolve()!=p or p.is_symlink():
            raise ValueError('A replacement path is now linked. Nothing was overwritten.')
    old_here=valid(original,old)
    new_here=valid(dest,new)
    if (not old_here and not valid(backup,old)) or (not new_here and not valid(src,new)):
        raise ValueError('A replacement photo has changed. Both versions are required for Undo.')
    if ((original.exists() and not old_here and not (original==dest and new_here))
            or (src.exists() and not valid(src,new)) or (backup.exists() and not valid(backup,old))
            or (dest.exists() and not new_here and not (dest==original and old_here))):
        raise ValueError('A photo path is occupied. Nothing was overwritten.')
    if preflight:
        return
    if not src.exists():
        restore_exact(src,dest,new['sha'])
    if dest!=src and new_here:
        delete_exact(dest,src,new['sha'])
    if not old_here:
        restore_exact(original,backup,old['sha'])
    if backup.exists():
        delete_exact(backup,original,old['sha'])
    db.execute('DELETE FROM source_replacements WHERE original=?',(old['sha'],))
    db.execute('DELETE FROM auto_quarantine WHERE digest=?',(old['sha'],))
    db.execute('UPDATE object_sites SET external_path=NULL,stamp=? WHERE digest=?',(stat_key(src),new['sha']))
    # A different provider may have reposted the quarantined original since
    # the swap. Point that receipt back to the restored source as well.
    if db.execute('SELECT 1 FROM objects WHERE digest=?',(old['sha'],)).fetchone():
        db.execute('INSERT OR REPLACE INTO object_sites VALUES (?,?,?)',
                   (old['sha'],None if original.parent==src.parent else str(original),stat_key(original)))
    for f,p in ((old,original),(new,src)):
        for key,raw in db.execute('SELECT id,evidence FROM auto_pairs WHERE a=? OR b=?',(f['sha'],f['sha'])).fetchall():
            pair=json.loads(raw)
            for r in pair['files']:
                if r['sha']==f['sha'] and r['path']==str(p):
                    r['stamp']=stat_key(p)
            db.execute('UPDATE auto_pairs SET evidence=? WHERE id=?',(json.dumps(pair),key))
