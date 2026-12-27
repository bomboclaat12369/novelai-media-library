"""Project verified intake receipts into the current organizer inventory."""
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tracking

from download_queue import file_stamp, intake_directory, reviewed_move, verified_file
from functools import lru_cache
from engine import EXTENSIONS, linked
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
            raise ValueError('Reconnect this collectionâ€™s Media Library before comparing downloads.')
        library_id = library.catalog()['library_id'] if owner else ''
        organizer.engine.start([str(intake)], [str(p) for p in roots if not intake.is_relative_to(p)],
                               'balanced',owner,library_id,download_files=list(files.values()))
        return {'photos':count}


def library_slot(item):
    memberships = [s for s in item.get('sources', {}) if s.startswith('library:')]
    if memberships:
        return memberships[0] if len(memberships) == 1 else None
    if item.get('reference') and not item.get('quarantine_only'):
        match = re.match(r'([a-f0-9]{32})_', Path(item['path']).name)
        if match:
            return 'library:' + match[1]


@lru_cache(maxsize=4096)
def verified_slot(path, stamp, digest):
    return (verified_file(path, digest, path.stat().st_size) and file_stamp(path) == stamp)


def verified_original(engine, path, record):
    stamp=file_stamp(path)
    if linked(path) or (stamp!=record['stamp'] and not engine.recovered_original(record)):
        return False
    return verified_slot(path,stamp,record['sha'])


def library_relinks(catalog, files, owner):
    """Only recover missing paths from the connected character's live inventory."""
    rows = {'library:'+r['id']:r for r in files if r.get('id') and r.get('character_id',owner)==owner}
    links = {}
    for item in catalog.values():
        mid = library_slot(item)
        row = rows.get(mid)
        if not row or not row.get('path') or not row.get('sha'):
            continue
        old, new = Path(item['path']), Path(row['path'])
        if new == old and row['sha'] == item['sha']:
            continue
        try:
            if old != new and old.exists():
                continue
            if new.parent != old.parent or not new.name.startswith(mid[8:]+'_'):
                continue
            links[mid] = dict(path=str(new),sha=row['sha'],stamp=file_stamp(new))
        except OSError:
            continue
    return links


def current_library_paths(catalog, engine, directory, live=None):
    """Use verified replacement/Undo receipts without breaking draft member IDs."""
    latest = {}
    first = {}
    with engine.db() as db:
        for raw, in db.execute("SELECT payload FROM replacements WHERE state IN ('complete','undone') ORDER BY created"):
            op = json.loads(raw)
            if not op.get('current_file'):
                continue
            mid = 'library:'+op['meta']['id']
            first.setdefault(mid,op['target']['sha'])
            latest[mid] = op
    path=directory/'downloads.sqlite3'
    if path.is_file():
        with reader(path) as db:
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_actions'").fetchone():
                for raw, in db.execute("SELECT payload FROM auto_actions WHERE label='replace' AND state='done' ORDER BY seq"):
                    rep=json.loads(raw).get('replacement')
                    if not rep:
                        continue
                    site=db.execute('SELECT external_path,stamp FROM object_sites WHERE digest=?',(rep['new'],)).fetchone()
                    if not site or not site[0]:
                        continue
                    mid='library:'+rep['id']
                    first.setdefault(mid,rep['old'])
                    latest[mid]=dict(current_file=dict(path=site[0],stamp=site[1],sha=rep['new']))
    if not latest and not live:
        return
    for ident,item in list(catalog.items()):
        mid = library_slot(item)
        rec = (live or {}).get(mid) or latest.get(mid,{}).get('current_file')
        if not rec:
            continue
        stable = first.get(mid,ident)
        if (stable != ident and stable in catalog) or (rec['sha'] != ident and rec['sha'] in catalog):
            continue
        if mid not in (live or {}) and item['sha'] not in (stable,rec['sha']):
            continue
        path = Path(rec['path'])
        if mid not in item.get('sources',{}) and (
                path.parent != Path(item['path']).parent or not path.name.startswith(mid[8:]+'_')):
            continue
        try:
            if path.suffix.lower() not in EXTENSIONS or not verified_original(engine,path,rec):
                continue
        except (OSError,ValueError):
            continue
        retired = {stable,item['sha'],*item.get('retired_hashes',())} - {rec['sha']}
        copies = [c for c in item.get('copies',()) if c['sha'] not in retired]
        updated = dict(item, **rec, id=stable, retired_hashes=sorted(retired), copies=copies)
        updated.pop('analysis_sha',None)
        if stable != ident:
            del catalog[ident]
        catalog[stable] = updated


def project_kept_versions(catalog, engine):
    """Follow recorded visual moves only when the survivor is in this collection."""
    with engine.db() as db:
        moves={(src,sha):(dest,digest) for src,sha,dest,digest in db.execute(
            "SELECT src,sha,keeper_path,keeper_sha FROM moves WHERE state='moved' "
            "AND keeper_path IS NOT NULL AND keeper_sha IS NOT NULL ORDER BY created,rowid")}
    if not moves:
        return {}
    slots={(r['path'],r['sha']):i for i,r in catalog.items() if not r.get('quarantine_only')}
    aliases={}
    for key,ident in slots.items():
        if key not in moves or Path(key[0]).exists():
            continue
        seen=set()
        dest=key
        while dest in moves and dest not in seen:
            seen.add(dest)
            dest=moves[dest]
        sid=slots.get(dest)
        if not sid or dest in seen or sid==ident or dest[1]==key[1]:
            continue
        path=Path(dest[0])
        kept=catalog[sid]
        try:
            if not verified_original(engine,path,kept):
                continue
        except (OSError,ValueError):
            continue
        old=catalog.pop(ident)
        origins=list(kept.get('origins',()))
        for origin in old.get('origins',()):
            record=dict(origin,matched_version_sha=origin.get('matched_version_sha',old['sha']))
            if record not in origins:
                origins.append(record)
        retired={old['sha'],*old.get('retired_hashes',()),*kept.get('retired_hashes',())}
        memberships=list(dict.fromkeys([*kept.get('existing_sets',()),*old.get('existing_sets',())]))
        catalog[sid]=dict(kept,origins=origins,existing_sets=memberships,retired_hashes=sorted(retired),
                          sources={**old.get('sources',{}),**kept.get('sources',{})})
        aliases[ident]=sid
    return aliases


def attach(catalog, database, legacy_stamps, *, only_versions=None):
    if not database.is_file():
        return
    with reader(database) as db:
        tables = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if not {'occurrences','media','objects','source_details'} <= tables:
            return
        db.execute('BEGIN')
        by_sha = {}
        by_path = {}
        if 'source_replacements' in tables:
            from reference_swap import project as project_sources
            by_sha.update(project_sources(db,catalog))
        if 'discard_upgrades' in tables:
            from discard_matches import project
            by_sha.update(project(db,catalog,database.parent))
        for ident, item in catalog.items():
            for c in item.get('copies', []):
                by_sha.setdefault(c['sha'], ident)
                if not c['quarantine']:
                    by_path[c['path']] = (c['sha'], ident)
            for prior in item.get('retired_hashes',()):
                by_sha.setdefault(prior,ident)
            by_sha[item['sha']] = ident
            if not item.get('quarantine_only'):
                by_path[item['path']] = (item['sha'], ident)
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
        withheld, batches = set(), {}
        if 'auto_review' in tables:
            screened = 'auto_pairs' in tables
            numbers = dict(db.execute('SELECT digest,number FROM auto_batches')) if 'auto_batches' in tables else {}
            for sha,decision in db.execute('SELECT digest,decision FROM auto_review'):
                if decision in ('pending','grouped') and screened:
                    # Read-only projection also works before the first post-upgrade download.
                    batches[sha] = numbers.get(sha,1)
                elif decision != 'accepted':
                    withheld.add(sha)
        for key,status,digest,size,filename,post,url,date,pos,child,source,name,entry in rows:
            receipt_digest = digest
            if (digest in withheld if only_versions is None else digest not in only_versions):
                continue
            user = account(entry)
            if user:
                if not re.fullmatch(r'[A-Za-z0-9_-]{5,32}',str(post)) or url!='https://www.instagram.com/p/'+str(post)+'/':
                    continue
            elif (entry or '').startswith('https://picazor.com/'):
                if not re.fullmatch('[a-fA-F0-9]{24}',str(post)):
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
                            if only_versions is not None and move and not move[1]:
                                # Read the retained version's original evidence under its own digest.
                                move=(move[0],move[0],digest)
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
            if digest in batches and only_versions is None:
                item['auto_batch'] = batches[digest]
            kind,sid,label = post_identity(entry,post,date)
            origin = {'kind':kind,'key':sid,'label':label,
                'post_id':str(post),'post_date':date,'post_url':url,'source_url':source,'entry_url':entry,
                'media_key':key,'position':[pos,*json.loads(child)],'original_name':name,
                'path':item['path'],'quarantine':False}
            # A reviewed move may have resolved a different keeper. Its digest
            # must never stand in for the bytes observed at this occurrence.
            if item.get('media_type') == 'video' and status == 'complete':
                origin['receipt_sha256'] = receipt_digest
            if digest in item.get('retired_hashes',()):
                origin['matched_version_sha']=digest
            if digest in item.get('retired_hashes',()) and any(
                    o.get('media_key')==key and o.get('post_url')==url and o.get('position')==origin['position']
                    for o in item['origins']):
                continue
            if origin not in item['origins']:
                item['origins'].append(origin)
            item['sources'].setdefault(sid, origin)


def post_identity(entry, post, day):
    user = account(entry)
    prefix = f'{day} · ' if day else ''
    if user:
        return 'instagram', f'instagram:{user}:{post}', f'{prefix}{user} / {post}'
    for domain, kind, key, title in (
            ('https://x.com/', 'twitter', 'twitter', 'X'),
            ('https://www.famousboard.com/', 'forum', 'forum:famousboard', 'FamousBoard'),
            ('https://www.twpornstars.com/', 'gallery', 'twpornstars', 'TWPornstars'),
            ('https://picazor.com/', 'picazor', 'picazor', 'Picazor')):
        if (entry or '').startswith(domain):
            return kind, f'{key}:{post}', f'{prefix}{title} / {post}'
    return 'forum', 'forum:smg:'+str(post), f'{prefix}Post {post}'


def ordered_sources(database, posts):
    """Build browse groups from receipts; the original posts remain the grouping evidence."""
    sources = {}
    if not database.is_file():
        return sources
    with reader(database) as db:
        tables = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if 'source_details' not in tables:
            return sources
        orders = {url: {post: i for i, post in enumerate(json.loads(raw))}
                  for url,raw in db.execute('SELECT url,posts FROM auto_source_order')} if 'auto_source_order' in tables else {}
        if 'auto_checkpoints' in tables:
            for url,raw in db.execute('SELECT url,marker FROM auto_checkpoints ORDER BY updated DESC'):
                if url in orders:
                    continue
                marker=json.loads(raw)
                for feed in ('posts','media','picazor','gallery'):
                    if isinstance(marker.get(feed),dict) and marker[feed]:
                        orders[url]={post:i for i,post in enumerate(marker[feed])}
                        break
        rows = db.execute("""SELECT s.entry_url,o.post_id,o.post_date FROM occurrences o JOIN source_details s
            USING(post_url,link_position,child_position,media_key) ORDER BY o.rowid""")
        for entry, post, day in rows:
            kind, sid, _ = post_identity(entry, post, day)
            if sid not in posts or not entry:
                continue
            source = {'gallery':'twpornstars'}.get(kind,kind)
            title = {'picazor':'Picazor','twpornstars':'TWPornStars','instagram':'Instagram',
                     'twitter':'X','forum':'Forum'}[source]
            profile = entry
            if source=='forum' and '/posts/' in entry:
                profile = entry.split('/posts/',1)[0]
            name = profile.rstrip('/').rsplit('/',1)[-1]
            group = sources.setdefault(profile,dict(id=profile,source=source,label=f'{title} · {name}',posts={}))
            group['posts'].setdefault(sid,(post,day))
    for group in sources.values():
        ranks=orders.get(group['id'],{})
        def position(sid):
            post,day=group['posts'][sid]
            if post in ranks:
                return (0,ranks[post])
            if group['source']=='twitter' and post.isdecimal():
                return (1,-int(post))
            if group['source']=='instagram' and day:
                return (1,-int(day.replace('-',''))) if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',day) else (2,0)
            if group['source']=='forum' and post.isdecimal():
                return (1,int(post))
            return (2,0)  # Stable sort retains the original listing receipts.
        group['posts']=sorted(group['posts'],key=position)
    return sources


def include_folder_sources(groups, posts):
    """Older folder imports have source identity but may have no download receipt."""
    covered={sid for group in groups.values() for sid in group['posts']}
    for sid,post in posts.items():
        if sid in covered:
            continue
        kind=post['kind']
        parts=sid.split(':',2)
        if kind=='instagram' and len(parts)==3:
            name=parts[1]
            key=f'https://www.instagram.com/{name}/'
            label=f'Instagram · {name}'
        elif kind=='forum' and len(parts)==3:
            name=parts[1]
            key='forum:'+name
            label='SocialMediaGirls' if name=='smg' else f'Forum · {name}'
        else:
            key='inventory:'+kind
            label='Local folders' if kind=='folder' else kind.title()
        group=groups.setdefault(key,dict(id=key,source=kind,label=label,posts=[]))
        group['posts'].append(sid)


def held_post_counts(database, posts):
    """Pending duplicate decisions remain outside the actionable Organizer catalog."""
    if not database.is_file():
        return {}
    with reader(database) as db:
        tables = {row[0] for row in db.execute('SELECT name FROM sqlite_schema')}
        if not {'occurrences','media','source_details','auto_review','objects'} <= tables:
            return {}
        batch = 'COALESCE(b.number,1)' if 'auto_batches' in tables else '1'
        batches = 'LEFT JOIN auto_batches b ON b.digest=m.digest' if 'auto_batches' in tables else ''
        rows = db.execute(f"""SELECT s.entry_url,o.post_id,o.post_date,{batch} AS batch_number,
                                   m.digest,MIN(o.link_position)
                            FROM auto_review a JOIN media m ON m.digest=a.digest
                            JOIN occurrences o ON o.media_key=m.media_key
                            JOIN source_details s ON (s.post_url,s.link_position,s.child_position,s.media_key)
                              =(o.post_url,o.link_position,o.child_position,o.media_key)
                            JOIN objects obj ON obj.digest=m.digest {batches}
                            WHERE a.decision='duplicate' AND m.status='complete'
                            AND lower(substr(obj.filename,66)) IN ('jpg','jpeg','png','webp','gif','avif','bmp','tiff','tif')
                            GROUP BY s.entry_url,o.post_id,o.post_date,batch_number,m.digest ORDER BY MIN(o.link_position),m.digest""")
        result = {}
        for entry, post, day, number, digest, position in rows:
            kind, sid, label = post_identity(entry,post,day)
            posts.setdefault(sid,dict(id=sid,label=label,kind=kind,ids=[]))
            result.setdefault(sid,{}).setdefault(number,{})[digest] = position
        return result


def batch_post_members(posts, catalog):
    """Give each kept photo one review location while retaining all source posts."""
    candidates = []
    for post_id, post in posts.items():
        photos = [catalog[i] for i in post['ids'] if not catalog[i].get('quarantine_only')]
        incoming = [p for p in photos if p.get('auto_batch')]
        if not incoming:
            continue
        real_post = post['kind'] in ('instagram', 'forum', 'twitter', 'gallery')
        size = len({p['sha'] for p in photos})
        direct = sum(not p['sources'][post_id].get('matched_version_sha') for p in incoming)
        candidates.append(((not real_post, -size, -direct, post_id), photos, incoming))

    batch_members = {}
    mixed_members = {}
    claimed = set()
    mixed_claimed = set()

    def assign(members, seen, post_id, number, photo):
        key = (number, photo['sha'])
        if key not in seen:
            seen.add(key)
            members.setdefault(post_id, {}).setdefault(number, set()).add(photo['id'])

    for priority, photos, incoming in sorted(candidates, key=lambda candidate: candidate[0]):
        post_id = priority[-1]
        for photo in incoming:
            assign(batch_members, claimed, post_id, photo['auto_batch'], photo)
        for number in {photo['auto_batch'] for photo in incoming}:
            for photo in photos:
                assign(mixed_members, mixed_claimed, post_id, number, photo)
    return batch_members, mixed_members



def version_families(records):
    """A later explicit choice becomes the preferred version of the linked photos."""
    families = {}
    for record in records:
        selected = record['preferred']
        members = set()
        for item in record['files']:
            digest = item['sha']
            members.update(families.get(digest, (None, {digest}))[1])
        for digest in members:
            families[digest] = selected, members
    return families


def version_records(db, directory):
    return [json.loads(row[0]) for row in db.execute(
        'SELECT evidence FROM download_version_choices WHERE collection=? ORDER BY rowid', (directory.name,))]


def attach_versions(catalog, engine, directory):
    with engine.db() as db:
        records = version_records(db, directory)
    # Rebuild from the original occurrences so later reposts of a skipped version
    # follow the confirmed photo too. Never expose a held download as a new item.
    path=directory/'downloads.sqlite3'
    if path.is_file():
        with reader(path) as db:
            choices=db.execute("""SELECT a,b,chosen FROM auto_pairs WHERE chosen IS NOT NULL
                                  ORDER BY rowid""").fetchall() if db.execute(
                "SELECT 1 FROM sqlite_schema WHERE name='auto_pairs'").fetchone() else []
        if choices:
            projection=dict(catalog)
            attach(projection,path,{},only_versions={sha for a,b,_ in choices for sha in (a,b)})
            origins={item['sha']:item.get('origins',[]) for item in projection.values()}
            records=[dict(preferred=chosen,files=[dict(sha=sha,origins=origins.get(sha,[])) for sha in (a,b)])
                     for a,b,chosen in choices]+records
    if not records:
        return
    families = version_families(records)
    by_sha = {item['sha']: ident for ident, item in catalog.items() if not item.get('quarantine_only')}
    grouped = defaultdict(list)
    for record in records:
        for version in record['files']:
            preferred = families[version['sha']][0]
            if version['sha'] != preferred:
                grouped[preferred].append(version)
    for ident,item in catalog.items():
        for retired in item.get('retired_hashes',()):
            by_sha.setdefault(retired,ident)
    for preferred, versions in grouped.items():
        if preferred not in by_sha:
            continue
        ident = by_sha[preferred]
        item = catalog[ident]
        origins, sources = list(item['origins']), dict(item['sources'])
        seen = {json.dumps(o, sort_keys=True) for o in origins}
        for version in versions:
            for source in version['origins']:
                origin = dict(source, matched_version_sha=version['sha'])
                key = json.dumps(origin, sort_keys=True)
                if key in seen or not origin.get('key') or origin.get('kind') == 'library':
                    continue
                seen.add(key)
                origins.append(origin)
                sources.setdefault(origin['key'], origin)
        catalog[ident] = dict(item, origins=origins, sources=sources)


def record_version(db, choice):
    db.execute('INSERT OR REPLACE INTO download_version_choices VALUES (?,?,?)',
               (choice['pair'], choice['collection'], json.dumps(choice)))
    for item in choice['files']:
        db.execute('INSERT OR IGNORE INTO keeps VALUES (?,?)', (item['path'], item['sha']))
    db.execute('INSERT OR IGNORE INTO ignored VALUES (?)', (choice['pair'],))
    db.execute("UPDATE pairs SET decision='same_photo' WHERE key=?", (choice['pair'],))


@tracking.journal().action("manual")
def confirm_version(organizer, body):
    engine = organizer.engine
    with engine.lock, organizer.lock, organizer.bulk.lock:
        return _confirm_version(organizer, body)


def _confirm_version(organizer, body):
    import time
    from engine import pair_key
    from organizer import runtime_helpers
    engine = organizer.engine
    current = organizer.bulk.current or {}
    directory = database(engine.state_dir, current).parent
    if not engine.download_review() or engine.config()['incoming'] != [str(directory/'files')]:
        raise ValueError('Reopen the collection used for this downloaded-copy review.')
    if organizer.job['running'] or current.get('running'):
        raise ValueError('Wait for the collection scan to finish.')
    group = engine._group_for_change(body['group'], body['revision'])
    by_id = {row['id']: row for row in group}
    selected, other = by_id.get(body['preferred']), by_id.get(body['other'])
    if not selected or not other or selected['id'] == other['id']:
        raise ValueError('Choose two different files from this group.')
    scan_owner = engine.config().get('library_character')
    active_owner = current.get('config', {}).get('character_id')
    if scan_owner and scan_owner != active_owner:
        raise ValueError('The collection owner changed. Start a new downloaded-copy review.')
    # These decisions add linked origins, never original occurrences. A second
    # click can reuse the original inventory while normal Organizer reads still
    # rebuild their projected posts. Any outside revision expires this index.
    source = current.get('source_catalog', {})
    batch = (directory, current.get('id'), id(source), len(source), revision(directory/'downloads.sqlite3'))
    cached = organizer.download_review_index
    if cached and cached[:4] == (batch, engine.revision, organizer.revision, id(organizer.catalog)):
        by_sha = cached[4]
    else:
        organizer.bind(check_downloads=True)
        by_sha = {item['sha']:item for item in organizer.catalog.values() if not item.get('quarantine_only')}
    evidence = []
    for row in (selected, other):
        engine.validate(row)
        item = by_sha.get(row['sha'])
        if item and item['id'] in organizer.discarded:
            raise ValueError('This photo was discarded. Review its disposition first.')
        if not item and not row.get('library_info'):
            raise ValueError('This file is no longer in the collection inventory.')
        evidence.append(dict(path=row['path'],sha=row['sha'],origins=[
            o for o in (item or {}).get('origins',[]) if not o.get('matched_version_sha')],
            library_id=(row.get('library_info') or {}).get('id')))
    choice = dict(collection=directory.name, pair=pair_key(selected, other, engine.source_move),
                  preferred=selected['sha'], files=evidence)
    replacing = other.get('library_info') and not selected.get('library_info') and selected['sha'] != other['sha']
    if replacing:
        result = engine.replace_library(body['group'], selected['id'], other['id'], body['revision'], version_choice=choice)
    else:
        with engine.db() as db:
            db.execute('ATTACH DATABASE ? AS organizer', (str(organizer.path),))
            # Look up only earlier preferences linked to this pair. The queue
            # may also contain unrelated manual choices and applied imports.
            db.execute("""WITH RECURSIVE family(sha) AS (
                VALUES (?), (?)
                UNION SELECT json_extract(v.evidence,'$.files[1].sha') FROM family f
                    JOIN download_version_choices v ON v.collection=? AND json_extract(v.evidence,'$.files[0].sha')=f.sha
                UNION SELECT json_extract(v.evidence,'$.files[0].sha') FROM family f
                    JOIN download_version_choices v ON v.collection=? AND json_extract(v.evidence,'$.files[1].sha')=f.sha
                ) DELETE FROM organizer.individual_imports WHERE scope=? AND sha IN (SELECT sha FROM family)
                  AND sha!=? AND json_extract(data,'$.download_version_choice')=1 AND NOT coalesce(json_extract(data,'$.applied_at'),0)""",
                (selected['sha'],other['sha'],directory.name,directory.name,organizer.scope,selected['sha']))
            config = current.get('config', {})
            owner = config.get('character_id')
            if selected.get('library_info') or other.get('library_info'):
                message = 'The chosen version is already in Library.'
            elif owner:
                item = by_sha[selected['sha']]
                queued = dict(hashes=sorted(organizer.hashes(item['id'])), name=item.get('download_name') or Path(item['path']).name,
                              character_id=owner, library_instance=config.get('library_instance'),
                              options=runtime_helpers()['LibraryStore'].organizer_options({'destination':'main'}),
                              created=time.time(), download_version_choice=True)
                db.execute('INSERT OR IGNORE INTO organizer.individual_imports VALUES (?,?,?)',
                           (organizer.scope, selected['sha'], json.dumps(queued)))
                message = 'Your choice is saved in the Library import queue.'
            else:
                message = 'Library preference saved. Assign this collection to a girl before importing.'
            record_version(db, choice)
        removed = engine.finish_download_pair(body['group'], group)
        result = {'message':'Same photo confirmed. Both files stay. ' + message, 'revision':engine.revision}
        if removed:
            result['removed_group'] = body['group']
    organizer.bound = None
    organizer.revision += 1
    organizer.download_review_index = ((batch, engine.revision, organizer.revision, id(organizer.catalog), by_sha)
                                       if not replacing else None)
    return result
