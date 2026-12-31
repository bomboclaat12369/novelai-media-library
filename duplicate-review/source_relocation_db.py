"""Rebind operational paths inside the caller's transaction. History is append-only."""
import json
import os
import sqlite3
from contextlib import closing

import tracking
from character_collections import scope


PATH_COLUMNS = {
    'cache': ('path',), 'files': ('path','root'), 'moves': ('src','dst','keeper_path'),
    'errors': ('path',), 'features': ('path',), 'keeps': ('path',), 'recovered_originals': ('path',),
    'hashes': ('path',), 'keeper_index': ('path',), 'archive_locations': ('path',),
    'archive_confirmations': ('path',), 'object_sites': ('external_path',),
    'legacy_silent': ('path',), 'legacy_video_cache': ('path',),
    'exact_cleanup': ('original','removed','survivor'),
}
JSON_COLUMNS = {
    'jobs': 'data', 'origin_cursor': 'scope', 'settings': 'value', 'preferences': 'value',
    'replacements': 'payload', 'library_cleanups': 'payload', 'individual_imports': 'data',
    'discarded': 'data', 'video_references': 'data', 'legacy_video_scans': 'scope',
    'legacy_video_cache': 'scope', 'files':'library', 'exact_cleanup':'previous',
    'auto_sources':'archives', 'download_resume_archives':'archives',
    'auto_actions':'payload', 'auto_pairs':'evidence', 'source_replacements':'evidence',
    'download_version_choices':'evidence',
}
PATH_FIELDS = {'path','src','dst','keeper_path','original_path','quarantine_path','external_path',
               'root','roots','collection_roots','incoming','reference','references','quarantine','model_root',
               'library_root','matching_frame_path','backup','archives'}


def translated_json(value, move, path_field=False):
    if isinstance(value, list):
        return [translated_json(item, move, path_field) for item in value]
    if isinstance(value, dict):
        result = {}
        for key,item in value.items():
            # Replacement records contain a serialized files.library object.
            if key=='library' and isinstance(item,str) and item.startswith('{'):
                original=json.loads(item)
                updated=translated_json(original,move)
                if original!=updated:
                    item=json.dumps(updated)
            result[key]=translated_json(item,move,key in PATH_FIELDS)
        if 'stamp' in value and result.get('path')!=value.get('path'):
            result['stamp']=move.translated_stamp(value.get('path'),value['stamp'])
        return result
    return move.current(value) if path_field else value


def collection_aliases(state, move):
    """Rebind old records even when a job predates the saved collection_id."""
    if not move:
        return {}
    path = state/'bulk-preparation.sqlite3'
    if not path.exists():
        return {}
    aliases = {}
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        for raw, in db.execute("SELECT json_extract(data,'$.config.roots') FROM jobs"):
            roots = json.loads(raw or '[]')
            old = [move.original(r) for r in roots]
            new = [move.current(r) for r in roots]
            for previous in (old,roots):
                if previous != new:
                    aliases[tracking.collection_alias({'config':{'roots':previous}})] = tracking.collection_alias({'config':{'roots':new}})
    return aliases


def rebind(db, move, aliases=None):
    if not move:
        return {}
    tracking.configure(db)
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    db.create_function('moved_source_path', 1, move.current, deterministic=True)
    db.create_function('moved_file_stamp', 2, move.translated_stamp, deterministic=True)
    counts = {}
    for table,columns in PATH_COLUMNS.items():
        if table not in tables:
            continue
        existing = {c[1] for c in db.execute(f'PRAGMA table_info({table})')}
        columns = [c for c in columns if c in existing]
        if columns:
            changes = ','.join(f'{c}=moved_source_path({c})' for c in columns)
            if 'path' in columns and 'stamp' in existing and move.stamp_index:
                changes+=',stamp=moved_file_stamp(path,stamp)'
            condition = ' OR '.join(f'{c}!=moved_source_path({c})' for c in columns)
            counts[table] = db.execute(f'UPDATE {table} SET {changes} WHERE {condition}').rowcount
    # Decoding handles nested escapes and Unicode in path-bearing columns.
    # Keep only one inventory in memory at once. Never rewrite journal events.
    for table,column in JSON_COLUMNS.items():
        if table not in tables or column not in {c[1] for c in db.execute(f'PRAGMA table_info({table})')}:
            continue
        # Page by immutable rowid. A single historical inventory can be very large.
        last = -1
        while True:
            row = db.execute(f"SELECT rowid,{column} FROM {table} WHERE rowid>? AND typeof({column})='text' ORDER BY rowid LIMIT 1",
                             (last,)).fetchone()
            if row is None:
                break
            last, raw = row
            try:
                obj = json.loads(raw)
            except ValueError:
                new = move.current(raw)
            else:
                changed = translated_json(obj, move, column=='archives' or table in ('origin_cursor','legacy_video_cache','legacy_video_scans','settings','preferences'))
                if table.startswith('legacy_video_'):
                    changed = sorted(os.path.normcase(p) for p in changed)
                if obj == changed:
                    continue
                if table == 'jobs' and obj.get('config',{}).get('roots') != changed.get('config',{}).get('roots'):
                    changed.setdefault('organizer_scope', scope(obj))
                    before, after = tracking.collection_alias(obj), tracking.collection_alias(changed)
                    if 'tracking_identities' in tables:
                        row = db.execute("SELECT identity FROM tracking_identities WHERE kind='collection' AND alias=?", (before,)).fetchone()
                        if row and tracking.journal().identity(db,'collection',after,row[0]) != row[0]:
                            raise ValueError('Destination collection already has a different identity.')
                new = json.dumps(changed)
            if new != raw:
                db.execute(f'UPDATE {table} SET {column}=? WHERE rowid=?',(new,last))
                counts[table] = counts.get(table,0)+1
    if 'tracking_identities' in tables:
        for before,after in (aliases or {}).items():
            row = db.execute("SELECT identity FROM tracking_identities WHERE kind='collection' AND alias=?",(before,)).fetchone()
            if row and tracking.journal().identity(db,'collection',after,row[0]) != row[0]:
                raise ValueError('Destination collection already has a different identity.')
        for alias,ident in db.execute("SELECT alias,identity FROM tracking_identities WHERE kind='folder'").fetchall():
            new = move.current(alias)
            if new != alias and tracking.journal().identity(db,'folder',new,ident) != ident:
                raise ValueError('Destination folder already has a different identity.')
        if any(counts.values()):
            tracking.journal().event(db,'source.relocation',str(move.old),
                                     {'from':str(move.old),'to':str(move.new),'rows':counts,
                                      'roots':{k:list(map(str,v)) for k,v in move.roots.items()}})
    return counts
