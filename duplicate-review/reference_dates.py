"""Read-only chronology for a single Workbench photo inventory, including discards."""
import re
from pathlib import Path

import download_posts
import tracking


def collect(catalog, discarded, paths, readable):
    runtime = tracking.runtime()
    records = runtime['Copies']()
    review, bulk, intake = paths
    with runtime['readonly'](review) as db:
        runtime['_review_edges'](db, intake.parent.name, records)
    with runtime['readonly'](bulk) as db:
        if 'confirmed_origins' in runtime['_tables'](db):
            for a, b in db.execute('SELECT target,keeper FROM confirmed_origins'):
                records.link(a, b, 'confirmed-origin')
    if intake.is_file():
        with runtime['readonly'](intake) as db:
            tables = runtime['_tables'](db)
            runtime['_download_edges'](db, records)
            # A confirmed keeper may be the only version left in the inventory.
            if {'occurrences', 'media', 'source_details'} <= tables:
                for sha, post, day, url in db.execute("""
                        SELECT DISTINCT m.digest,o.post_id,o.post_date,s.entry_url
                        FROM occurrences o JOIN media m USING(media_key)
                        JOIN source_details s USING(post_url,link_position,child_position,media_key)
                        WHERE m.status IN ('complete','located') AND m.digest IS NOT NULL"""):
                    kind = download_posts.post_identity(url,post,day)[0]
                    records.add_origin(sha, dict(kind=kind, post_id=post, post_date=day))
    rows = []
    for ident, item in catalog.items():
        if item.get('media_type', 'image') != 'image':
            continue
        sha = item['sha']
        origins = item.get('origins') or list(item.get('sources', {}).values())
        for origin in origins:
            post = str(origin.get('post_id') or '')
            if not post and origin.get('kind') == 'forum':
                # Older inventories have only the post key and dated folder label.
                match = re.fullmatch(r'(?:forum:\S+:|post:)(\d+)', str(origin.get('key', '')))
                if match:
                    origin = dict(origin, post_id=match[1])
            records.add_origin(sha, origin)
            name = origin.get('original_name') or origin.get('original_path')
            if name:
                records.names[sha].add(name)
        name = item.get('download_name') or Path(item['path']).name
        if Path(name).stem != sha:
            records.names[sha].add(name)
        row = dict(id=ident, name=name, discarded=ident in discarded,
                   unresolved=bool(item.get('quarantine_only')))
        try:
            path, _ = readable(item)
            stat = path.stat()
            records.add_date(sha, runtime['photo_header_date'](path,stat.st_size,stat.st_mtime_ns,sha))
        except (OSError, ValueError, RuntimeError):
            row['missing'] = True
        rows.append(row)
    results = records.decisions({catalog[row['id']]['sha'] for row in rows}, {})
    for row in rows:
        row['date'] = results[catalog[row['id']]['sha']].get('display')
    return rows


def inventory(org, body):
    job, scope = body.get('job'), body.get('scope')
    with org.lock, org.bulk.lock:
        org.check_selection_scope(job, scope)
        catalog = dict(org.catalog)
        discarded = set(org.discarded)
        bound = org.bound
        paths = (org.engine.database, org.bulk.path,
                 download_posts.database(org.engine.state_dir, org.bulk.current))
    # Don't hold organizer locks while reading file headers.
    rows = collect(catalog, discarded, paths, org.readable_source)
    with org.lock, org.bulk.lock:
        org.check_selection_scope(job, scope)
        if bound != org.bound or discarded != org.discarded or catalog.keys() != org.catalog.keys():
            raise ValueError('Inventory changed. Reopen Reference dates.')
    return dict(rows=rows, job=job, scope=scope)
