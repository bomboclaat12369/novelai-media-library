"""Coordinated, verified snapshots of companion metadata and Workbench databases.

Original files are optional. Restore refuses missing originals or changed paths;
its journal rolls back both applications after interrupted/failed installation.
"""
import hashlib,json,re,shutil,sqlite3,uuid
from contextlib import closing
from pathlib import Path
from engine import linked,restore_exact,sha256,stat_key
import tracking
from source_relocation_db import rebind, collection_aliases


def safe_path(path):
    # Reject redirects even when the final file or its immediate parent is absent.
    return (path.is_absolute() and '..' not in path.parts and path.resolve()==path
            and not path.is_symlink() and not (path.exists() and linked(path)))


def inventory_sources(directory):
    """Read primary files and recorded copies, never arbitrary provenance paths."""
    with closing(sqlite3.connect((directory/'bulk-preparation.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        # One current inventory per folder group, plus section aggregates. An
        # older run can point at a deliberately retired or replaced original.
        seen=set()
        for ident,scope,section in db.execute("""
                SELECT id,coalesce(json_extract(data,'$.organizer_scope'),json_extract(data,'$.config.roots'),id),
                       json_extract(data,'$.section_id')
                FROM jobs WHERE json_type(data,'$.source_catalog')='object'
                AND json_extract(data,'$.source_catalog')!='{}' ORDER BY updated DESC,rowid DESC"""):
            key=(scope,section or '')
            if key in seen:continue
            seen.add(key)
            for name,digest,copies in db.execute("""
                    SELECT json_extract(s.value,'$.path'),json_extract(s.value,'$.sha'),json_extract(s.value,'$.copies')
                    FROM jobs j,json_each(j.data,'$.source_catalog') s WHERE j.id=?""",(ident,)):
                yield name,digest
                for row in json.loads(copies or '[]'):
                    yield row.get('path'),row.get('sha')
    with closing(sqlite3.connect((directory/'organizer.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='video_references'").fetchone():
            yield from db.execute("SELECT json_extract(data,'$.path'),sha FROM video_references")


def verified_copy(source,target,digest):
    # The duplicate engine already provides exclusive, checksum-verified
    # publication. Never truncate an original if it appeared after preview.
    if not safe_path(target):raise ValueError('Original restore path changed.')
    target.parent.mkdir(parents=True,exist_ok=True)
    restore_exact(target,source,digest)


def checkpoint_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[0-9a-f]{8}',value):
        raise ValueError('Choose a saved checkpoint.')
    return value


class Checkpoints:
    names=('review.sqlite3','bulk-preparation.sqlite3','organizer.sqlite3')
    def __init__(self,engine,bulk,organizer):
        self.engine=engine;self.bulk=bulk;self.organizer=organizer
        self.root=engine.state_dir/'checkpoints';self.root.mkdir(exist_ok=True)
        self.journal=engine.state_dir/'checkpoint-restore-pending.json'

    def ready(self,*,creating=False):
        # The organizer lock holds vector writes between images throughout a snapshot.
        analyzing=self.organizer.job['running'] and not (creating and self.organizer.background_analysis())
        if self.engine.status['running'] or analyzing or (self.bulk.current or {}).get('running'):
            raise ValueError('Pause scans and analysis before creating or restoring a checkpoint.')

    def snapshot_databases(self,directory):
        hashes={}
        for name in self.names:
            source=self.engine.state_dir/name
            if not source.is_file():raise ValueError('Project database missing: '+name)
            target=directory/name
            with closing(sqlite3.connect(source)) as src,closing(sqlite3.connect(target)) as dst:
                src.backup(dst)
            hashes[name]=sha256(target)
        return hashes

    def snapshot_sources(self,directory,include_media):
        current={r['path']:r.get('sha') for r in self.organizer.catalog.values()}
        required=set(current)
        moved=set()
        with closing(sqlite3.connect((directory/'review.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
            for name,digest in db.execute('SELECT path,sha FROM files WHERE moved=0'):
                current.setdefault(name,digest)
            for src,dst,digest,keeper,keeper_sha in db.execute(
                    "SELECT src,dst,sha,keeper_path,keeper_sha FROM moves WHERE state='moved'"):
                moved.add((src,digest))
                if dst:current.setdefault(dst,digest)
                if keeper and keeper_sha:current.setdefault(keeper,keeper_sha)
        current={name:digest for name,digest in current.items() if (name,digest) not in moved}
        # Automatic pre-import snapshots stay metadata-only. Full backups also
        # include inactive collections, discarded items and linked copies.
        extra={}
        if include_media:
            for name,digest in inventory_sources(directory):
                if name and digest and name not in current and (name,digest) not in moved:
                    extra.setdefault(name,set()).add(digest)
        files={}
        excluded=[]
        for name in sorted(current.keys()|extra.keys()):
            path=Path(name)
            if not safe_path(path) or not path.is_file():
                if include_media and name in required:
                    raise ValueError('Original missing or linked. Check Missing files before a full checkpoint: '+name)
                excluded.append(name)
                continue
            st=path.stat()
            record={'size':st.st_size,'mtime_ns':st.st_mtime_ns}
            if include_media:
                digest=sha256(path)
                if (current.get(name) and current[name]!=digest) or (name in extra and digest not in extra[name]):
                    if name in required:
                        raise ValueError('Original changed since inventory. Check the file before a full checkpoint: '+name)
                    excluded.append(name)
                    continue
                target=directory/'originals'/digest
                if not target.exists():verified_copy(path,target,digest)
                record['sha256']=digest
            elif current.get(name):
                record['inventory_sha256']=current[name]
            files[name]=record
        return files,excluded

    def create(self,body):
        with self.engine.lock,self.organizer.lock,self.bulk.lock:
            self.ready(creating=True);self.organizer.bind()
            companion=self.engine.library.request('/api/checkpoints/create',{'label':body.get('label','Complete project checkpoint'),'include_media':bool(body.get('include_media'))})
            ident=checkpoint_id(companion['id'])
            path=Path(companion['path'])
            if (not safe_path(path) or path.name!='checkpoint-'+ident+'.zip' or
                    companion['manifest'].get('include_media')!=bool(body.get('include_media'))):
                raise ValueError('The Library returned an incompatible checkpoint.')
            directory=self.root/ident;directory.mkdir(exist_ok=False)
            try:
                hashes=self.snapshot_databases(directory)
                library=directory/'library-checkpoint.zip';shutil.copyfile(path,library);hashes[library.name]=sha256(library)
                files,excluded=self.snapshot_sources(directory,bool(body.get('include_media')))
                # Selected frames are application data, so always include them.
                frame_hashes={}
                for frame in (self.engine.state_dir/'video-frames').glob('*.jpg'):
                    if not safe_path(frame):raise ValueError('Unsafe video frame path.')
                    digest=sha256(frame)
                    if frame.stem!=digest:raise ValueError('Saved video frame changed.')
                    verified_copy(frame,directory/'video-frames'/frame.name,digest)
                    frame_hashes[frame.name]=digest
                manifest={'schema':1,'id':ident,'at':companion['manifest']['at'],'label':companion['manifest']['label'],
                    'include_media':bool(body.get('include_media')),'library_root':str(Path(companion['path']).parents[1]),'hashes':hashes,'files':files,'frame_hashes':frame_hashes,
                    'source_exclusions':excluded}
                # A Library checkpoint can omit a missing matching frame or
                # manual thumbnail. Keep the count without copying the paths.
                absent=len(companion['manifest'].get('missing_files',[]))
                if absent:manifest['missing_file_count']=absent
                (directory/'checkpoint.json').write_text(json.dumps(manifest),encoding='utf-8')
                return {'id':ident,'path':str(directory),'include_media':manifest['include_media'],'source_exclusions':len(excluded),
                        'missing_file_count':absent}
            except Exception:
                shutil.rmtree(directory,ignore_errors=True);raise

    def read(self,ident):
        directory=self.root/checkpoint_id(ident)
        if not safe_path(directory/'checkpoint.json'):raise ValueError('Unsafe project checkpoint path.')
        manifest=json.loads((directory/'checkpoint.json').read_text('utf-8'))
        if manifest.get('schema')!=1 or manifest.get('id')!=ident:raise ValueError('Invalid project checkpoint.')
        if set(manifest['hashes'])!={*self.names,'library-checkpoint.zip'}:
            raise ValueError('Project checkpoint is incomplete.')
        for name,digest in manifest['hashes'].items():
            if not safe_path(directory/name) or sha256(directory/name)!=digest:raise ValueError('Checkpoint verification failed.')
        for record in manifest['files'].values():
            if manifest['include_media']!=('sha256' in record):
                raise ValueError('Inconsistent original file list.')
            for key in ('sha256','inventory_sha256'):
                if key in record and not re.fullmatch('[a-f0-9]{64}',str(record[key])):
                    raise ValueError('Invalid checkpoint original checksum.')
        for name,digest in manifest.get('frame_hashes',{}).items():
            frame=directory/'video-frames'/name
            if (Path(name).name!=name or not safe_path(frame) or sha256(frame)!=digest
                    or name!=digest+'.jpg'):raise ValueError('Video frame checkpoint verification failed.')
        return directory,manifest

    def list(self):
        self.recover()
        entries=[]
        for path in sorted(self.root.glob('*/checkpoint.json'),reverse=True):
            try:
                m=json.loads(path.read_text('utf-8'))
                row={k:m.get(k) for k in ('id','at','label','include_media')}
                if m.get('missing_file_count'):row['missing_file_count']=m['missing_file_count']
                entries.append(row)
            except (OSError,ValueError):continue
        return {'checkpoints':entries}

    def fingerprint(self):
        hashes={}
        for name in self.names:
            with closing(sqlite3.connect(self.engine.state_dir/name)) as db:
                # Data version alone is connection-local; the deterministic dump
                # catches changes made through any connection/window.
                digest=hashlib.sha256()
                for line in db.iterdump():digest.update(line.encode())
                hashes[name]=digest.hexdigest()
        return hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()

    def companion_preview(self,directory,m,probe=None):
        health=self.engine.library.request('/api/health')
        root=Path(health['library_root']).resolve()
        saved=Path(m['library_root'])
        move=self.engine.source_move
        history=move.roots.get('library',()) if move else ()
        if saved in history:
            saved=history[-1]
        if root!=saved.resolve():raise ValueError('This checkpoint belongs to a different library folder.')
        installed=root/'backups'/('checkpoint-'+m['id']+'.zip')
        digest=m['hashes']['library-checkpoint.zip']
        if not installed.exists():verified_copy(directory/'library-checkpoint.zip',installed,digest)
        if not safe_path(installed) or sha256(installed)!=digest:
            raise ValueError('The Library checkpoint differs from the Workbench copy. Neither copy was replaced.')
        body={'id':m['id']}
        if probe:body['probe_operation']=probe
        plan=self.engine.library.request('/api/checkpoints/preview',body)
        if plan['id']!=m['id'] or plan.get('archive_sha256',digest)!=digest or plan['include_media']!=m['include_media']:
            raise ValueError('The Library preview does not match this project checkpoint.')
        return plan

    def destination(self,name):
        return Path(self.engine.source_move.current(name) if self.engine.source_move else name)

    def preview(self,body,*,stamps=None):
        with self.engine.lock,self.organizer.lock,self.bulk.lock:
            self.ready();directory,m=self.read(body.get('id'))
            companion=self.companion_preview(directory,m)
            missing=[];changed=[]
            excluded=set(m.get('source_exclusions',[]))
            # Earlier full checkpoints only recorded the active inventory. A
            # missing inactive source has no recoverable bytes in those archives.
            if m['include_media'] and 'source_exclusions' not in m:
                for name,digest in inventory_sources(directory):
                    if name and name not in m['files']:
                        path=self.destination(name)
                        if not safe_path(path) or not path.is_file() or sha256(path)!=digest:
                            excluded.add(name)
            for name,record in m['files'].items():
                p=self.destination(name)
                if not safe_path(p) or (p.exists() and not p.is_file()):changed.append(name);continue
                if not p.exists():
                    source=directory/'originals'/record.get('sha256','')
                    if not source.is_file():missing.append(name)
                    elif not safe_path(source) or sha256(source)!=record['sha256']:changed.append(name)
                    continue
                stamp=stat_key(p)
                if record.get('sha256') or record.get('inventory_sha256'):
                    if sha256(p)!=(record.get('sha256') or record['inventory_sha256']):changed.append(name)
                elif p.stat().st_size!=record['size'] or p.stat().st_mtime_ns!=record['mtime_ns']:changed.append(name)
                if stamps is not None:stamps[name]=stamp
            for name,digest in m.get('frame_hashes',{}).items():
                frame=self.engine.state_dir/'video-frames'/name
                if not safe_path(frame) or (frame.exists() and (not frame.is_file() or sha256(frame)!=digest)):
                    changed.append(str(frame))
            token=hashlib.sha256((self.fingerprint()+companion['token']+sha256(directory/'checkpoint.json')).encode()).hexdigest()
            return {'id':m['id'],'token':token,'companion':companion,'missing_files':missing,'changed_files':changed,
                'source_exclusions':len(excluded),'databases':list(self.names),'originals_included':m['include_media']}

    def install_databases(self,directory):
        aliases=collection_aliases(directory,self.engine.source_move)
        for name in self.names:
            if not (directory/name).exists() and not (directory/'checkpoint.json').exists():continue
            uri=(directory/name).as_uri()+'?mode=ro'
            with closing(sqlite3.connect(uri,uri=True)) as src,closing(sqlite3.connect(self.engine.state_dir/name)) as dst,dst:
                log=tracking.journal();log.schema(dst)
                history=log.rows(dst)
                identities=dst.execute('SELECT kind,alias,identity FROM tracking_identities').fetchall()
                dst.commit();src.backup(dst)
                if name=='review.sqlite3':
                    self.engine.ensure_review_schema(dst)
                # Older checkpoints predate the individual import queue. Restore
                # an empty queue, then attach its normal durable journal triggers.
                if name=='organizer.sqlite3':
                    import library_discards
                    library_discards.ensure_schema(dst)
                    dst.execute('CREATE TABLE IF NOT EXISTS individual_imports(scope TEXT,sha TEXT,data TEXT,PRIMARY KEY(scope,sha))')
                # Restoring application state does not erase later evidence.
                log.install(dst,dict(zip(self.names,(tracking.ENGINE,tracking.BULK,tracking.ORGANIZER)))[name])
                for e in history:log.event(dst,e['kind'],e['entity'],e['payload'],e['id'],e['at'],e['store'])
                dst.executemany('INSERT OR IGNORE INTO tracking_identities VALUES (?,?,?)',identities)
                rebind(dst,self.engine.source_move,aliases)
                log.event(dst,'checkpoint.restore',directory.name,{'actor':'manual','checkpoint':directory.name})
        from bulk.workbench import Workbench
        fresh=Workbench(self.engine);self.bulk.current=fresh.current;self.bulk._collections_cache=None;self.bulk._tracking_cache=None
        self.engine._recovered_checks={}
        self.engine.groups_cache=None;self.engine.verified_plan=None;self.engine.exact_plan=None;self.engine.revision+=1
        self.organizer.bound=None;self.organizer.bind()

    def write_journal(self,record):
        temp=self.journal.with_suffix('.tmp')
        temp.write_text(json.dumps(record),encoding='utf-8')
        temp.replace(self.journal)

    def recover(self):
        if not self.journal.exists():return
        with self.engine.lock,self.organizer.lock,self.bulk.lock:
            if not self.journal.exists():return
            journal=json.loads(self.journal.read_text('utf-8'))
            if not journal.get('operation'):
                raise ValueError('An older restore has no Library confirmation. Keep both checkpoints for manual recovery.')
            directory,m=self.read(journal['rollback'])
            def probe(operation):
                plan=self.companion_preview(directory,m,operation)
                if plan.get('restore_protocol')!=1 or plan.get('restore_status') not in ('applied','absent'):
                    raise ValueError('Library changes or an unconfirmed restore prevent automatic rollback. Keep both checkpoints for review.')
                return plan
            # A lost reply may follow either commit. Never replay a rollback over
            # newer Library edits or replace a project after a refused request.
            undone=journal.get('undo_operation')
            if not undone or probe(undone)['restore_status']=='absent':
                plan=probe(journal['operation'])
                if plan['restore_status']=='absent':
                    if journal.get('installing') or undone:
                        raise ValueError('The Library restore record is missing. Keep both checkpoints for review.')
                    self.journal.unlink()
                    return
                if not undone:
                    journal['undo_operation']=uuid.uuid4().hex
                    self.write_journal(journal)
                self.restore_companion(plan,journal['undo_operation'])
            if journal.get('installing'):self.install_databases(directory)
            self.journal.unlink()

    def restore_companion(self,plan,operation):
        result=self.engine.library.request('/api/checkpoints/restore',{
            'id':plan['id'],'token':plan['token'],'restore_operation':operation})
        if result.get('restored')!=plan['id'] or result.get('restore_operation')!=operation:
            raise ValueError('The Library did not confirm this restore.')

    def restore(self,body):
        with self.engine.lock,self.organizer.lock,self.bulk.lock:
            self.recover();stamps={};plan=self.preview(body,stamps=stamps)
            if plan['token']!=body.get('token'):raise ValueError('Project changed. Preview restore again.')
            if (plan['missing_files'] or plan['changed_files'] or plan['companion']['missing_media']
                    or plan['companion'].get('changed_media')):
                raise ValueError('Restore the missing/changed originals before restoring this checkpoint.')
            if plan['companion'].get('restore_protocol')!=1:
                raise ValueError('Update and restart the Library companion before restoring this project.')
            directory,m=self.read(body['id']);rollback=self.create({'label':'Before complete project restore'})
            # Only add missing verified originals. Until both apps are ready no
            # application state has changed, so a copy failure needs no DB replay.
            recovered=[]
            for name,record in m['files'].items():
                target=self.destination(name)
                if name in stamps:
                    if not safe_path(target) or stat_key(target)!=stamps[name]:
                        raise ValueError('Original changed. Preview restore again.')
                    # A restored inventory can predate a timestamp change, even
                    # on the original machine. Require the exact rehashed pair.
                    digest=record.get('sha256') or record.get('inventory_sha256')
                    if digest:recovered.append((str(target),digest))
                    continue
                if not record.get('sha256'):raise ValueError('An original disappeared. Preview restore again.')
                verified_copy(directory/'originals'/record['sha256'],target,record['sha256'])
                recovered.append((str(target),record['sha256']))
            for name,digest in m.get('frame_hashes',{}).items():
                target=self.engine.state_dir/'video-frames'/name
                if not target.exists():verified_copy(directory/'video-frames'/name,target,digest)
            journal={'rollback':rollback['id'],'target':body['id'],'operation':uuid.uuid4().hex}
            self.write_journal(journal)
            try:
                self.restore_companion(plan['companion'],journal['operation'])
                journal['installing']=True
                self.write_journal(journal)
                self.install_databases(directory)
                if recovered:
                    self.engine.authorize_original_recoveries(recovered)
                    self.organizer.bound=None;self.organizer.bind()
                self.journal.unlink()
            except Exception:
                self.recover();raise
            return {'restored':body['id'],'rollback':rollback['id']}
