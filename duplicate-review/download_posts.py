"""Project verified intake receipts into the current organizer inventory."""
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from download_queue import file_stamp, intake_directory, reviewed_move, verified_file
from engine import EXTENSIONS
from download_instagram import account


def database(state, current):
    collection = str(current.get('collection_id') or current.get('id', ''))
    return intake_directory(state, collection) / 'downloads.sqlite3'


def reader(path):
    return closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=10))


def revision(path):
    if not path.is_file():
        return 0
    with reader(path) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='tracking_events'").fetchone():
            return 0
        return db.execute('SELECT COALESCE(MAX(seq),0) FROM tracking_events').fetchone()[0]


def compare_downloads(organizer, body):
    with organizer.engine.lock, organizer.lock, organizer.bulk.lock:
        organizer.bind(check_downloads=True)
        organizer.check_collection_idle(body)
        current = organizer.bulk.current
        config = current['config']
        intake = database(organizer.engine.state_dir,current).parent / 'files'
        roots = [Path(p).resolve() for p in config['roots']]
        protected = {i for g in organizer.sets().values() for i in g['members']}
        protected.update(r['id'] for r in organizer.individual_imports())
        protected.update(organizer.state().get('selection', []))
        protected.update(organizer.pinned_ids(organizer.state()))
        files = {}
        for ident,item in organizer.catalog.items():
            if ident in organizer.discarded or item.get('quarantine_only') or item.get('media_type','image') != 'image':
                continue
            path = Path(item['path'])
            if item.get('reference') or not path.is_absolute() or path.resolve() != path:
                continue
            if item.get('intake_photo') and path.parent == intake:
                root, reference = intake, ident in protected
            else:
                root = next((p for p in roots if path.is_relative_to(p)),None)
                if root is None:
                    continue
                reference = True
            try:
                if file_stamp(path) == item['stamp']:
                    files[path] = (path, reference, root)
            except OSError:
                continue
        count = sum(not r[1] for r in files.values())
        if not count:
            raise ValueError('No new, unassigned downloaded photos are available to compare.')
        owner = config.get('character_id','')
        library = organizer.engine.library
        if owner and config.get('library_instance') and library.request('/api/tracking/status')['instance'] != config['library_instance']:
            raise ValueError('Reconnect this collection’s Media Library before comparing downloads.')
        library_id = library.catalog()['library_id'] if owner else ''
        organizer.engine.start([str(intake)], [str(p) for p in roots if not intake.is_relative_to(p)],
                               'balanced',owner,library_id,download_files=list(files.values()))
        return {'photos':count}


def current_library_paths(catalog, engine, directory):
    """Use verified replacement/Undo receipts without breaking draft member IDs."""
    if not directory.is_dir():
        return
    latest = {}
    first = {}
    with engine.db() as db:
        for raw, in db.execute("SELECT payload FROM replacements WHERE state IN ('complete','undone') ORDER BY created"):
            op = json.loads(raw)
            if not op.get('current_file') or Path(op['source']['path']).parent != directory/'files':
                continue
            mid = 'library:'+op['meta']['id']
            first.setdefault(mid,op['target']['sha'])
            latest[mid] = op
    if not latest:
        return
    for ident,item in list(catalog.items()):
        memberships = [s for s in item['sources'] if s.startswith('library:')]
        if len(memberships) != 1 or memberships[0] not in latest:
            continue
        mid = memberships[0]
        rec = latest[mid]['current_file']
        stable = first[mid]
        if (stable != ident and stable in catalog) or item['sha'] not in (stable,rec['sha']):
            continue
        try:
            if file_stamp(Path(rec['path'])) != rec['stamp']:
                continue
        except OSError:
            continue
        if stable != ident:
            del catalog[ident]
        catalog[stable] = dict(item, **rec, id=stable)


def attach(catalog, database, legacy_stamps):
    if not database.is_file():
        return
    by_sha = {}
    by_path = {}
    for ident, item in catalog.items():
        for c in item.get('copies', []):
            by_sha.setdefault(c['sha'], ident)
            if not c['quarantine']:
                by_path[c['path']] = (c['sha'], ident)
        by_sha[item['sha']] = ident
        if not item.get('quarantine_only'):
            by_path[item['path']] = (item['sha'], ident)
    with reader(database) as db:
        tables = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if not {'occurrences','media','objects','source_details'} <= tables:
            return
        db.execute('BEGIN')
        sites = {d:(p,s) for d,p,s in db.execute('SELECT * FROM object_sites')} if 'object_sites' in tables else {}
        archives = defaultdict(set)
        if 'archive_locations' in tables:
            for key,path,digest in db.execute('SELECT * FROM archive_locations'):
                hit = by_path.get(path)
                if hit and hit[0] == digest:
                    archives[key].add((hit[1],path,digest))
        rows = db.execute("""SELECT o.media_key,m.status,m.digest,m.size,b.filename,o.post_id,o.post_url,
            o.post_date,o.link_position,o.child_position,o.source_url,s.original_name,s.entry_url
            FROM occurrences o JOIN media m USING(media_key) LEFT JOIN objects b ON b.digest=m.digest
            LEFT JOIN source_details s USING(post_url,link_position,child_position,media_key)
            WHERE m.status IN ('complete','located') ORDER BY o.rowid""")
        touched = set()
        for key,status,digest,size,filename,post,url,date,pos,child,source,name,entry in rows:
            user = account(entry)
            if user:
                if not re.fullmatch(r'[A-Za-z0-9_-]{5,32}',str(post)) or url!='https://www.instagram.com/p/'+str(post)+'/':
                    continue
            elif not str(post).isdigit():
                continue
            if status == 'located':
                ids = {i for i,_,_ in archives[key]}
                if len(ids) != 1:
                    continue
                for ident,name_on_disk,expected in archives[key]:
                    candidate = Path(name_on_disk)
                    try:
                        stamp = file_stamp(candidate)
                        if legacy_stamps.get((candidate,expected)) != stamp:
                            if not verified_file(candidate,expected,candidate.stat().st_size):
                                continue
                            legacy_stamps[candidate,expected] = stamp
                        break
                    except OSError:
                        continue
                else:
                    continue
            else:
                if not re.fullmatch('[a-f0-9]{64}', digest or ''):
                    continue
                filename = filename or digest
                if not re.fullmatch(digest + r'(\.[a-z0-9]{1,8})?', filename):
                    continue
                extension = Path(filename).suffix
                video = extension in {'.mp4','.webm','.mov','.mkv','.m4v','.avi'}
                if extension and not video and extension not in EXTENSIONS:
                    continue
                ident = by_sha.get(digest)
                if ident is None:
                    path = database.parent / 'files' / filename
                    external, saved = sites.get(digest, (None,None))
                    if external:  # External keepers must belong to the current inventory.
                        continue
                    try:
                        if not path.is_file():
                            move = reviewed_move(database.parent, path, digest)
                            if not move or not move[1] or not move[2]:
                                continue
                            keeper = Path(move[1])
                            stamp = file_stamp(keeper)
                            if legacy_stamps.get((keeper,move[2])) != stamp:
                                if not verified_file(keeper,move[2],keeper.stat().st_size):
                                    continue
                                legacy_stamps[keeper,move[2]] = stamp
                            digest, path, saved = move[2], keeper, stamp
                            ident = by_sha.get(digest)
                        stamp = file_stamp(path)
                        if path.resolve() != path:
                            continue
                        if stamp != saved and legacy_stamps.get(path) != stamp:
                            if not verified_file(path,digest,size):
                                continue
                            if not path.suffix:
                                from PIL import Image
                                with Image.open(path) as image:
                                    image.verify()
                            legacy_stamps[path] = stamp
                    except (OSError,ValueError):
                        continue
                    if ident is None:
                        ident = by_sha[digest] = ('video:'+digest if video else digest)
                        catalog[ident] = {'id':ident,'path':str(path),'stamp':stamp,'sha':digest,
                            'reference':False,'existing_sets':[],'origins':[],'sources':{},'copies':[],
                            'intake_photo':not video,'media_type':'video' if video else 'image','download_name':name}
            item = catalog[ident]
            if item.get('quarantine_only'):
                continue
            if ident not in touched:
                item = catalog[ident] = dict(item, origins=list(item['origins']), sources=dict(item['sources']))
                touched.add(ident)
            sid = 'instagram:'+user+':'+str(post) if user else 'forum:smg:'+str(post)
            label = ((str(date)+' · ') if date else '')+user+' / '+str(post) if user else ((str(date)+' - ') if date else '')+'Post '+str(post)
            origin = {'kind':'instagram' if user else 'forum','key':sid,'label':label,
                'post_id':str(post),'post_date':date,'post_url':url,'source_url':source,'entry_url':entry,
                'media_key':key,'position':[pos,*json.loads(child)],'original_name':name,
                'path':item['path'],'quarantine':False}
            item['origins'].append(origin)
            item['sources'].setdefault(sid, origin)
