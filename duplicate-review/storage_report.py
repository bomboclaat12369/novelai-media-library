"""On-demand suite inventory and the last completed storage report."""
from pathlib import Path
import json
import os
import threading
import time

from download_queue import intake_directory
from storage_scan import AREAS, UNKNOWN, atomic_json, scan


def inventory(state, collections, sections, extra, library_fallback=None):
    state=Path(state)
    local=Path(os.environ.get('LOCALAPPDATA',state.parent))
    suite=local/'NovelAI Media Suite'
    roots=[]
    warnings=[]
    catalog={}

    def add(path,area,note,owner=None,optional=False):
        if not path:return
        p=Path(path)
        if not p.is_absolute() or p==Path(p.anchor):
            warnings.append('Invalid scope: '+str(path))
            return
        if optional and not p.exists():return
        row=dict(path=str(p),area=area,note=note,owner=owner)
        if row not in roots:roots.append(row)

    def read(path,default):
        try:return json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError) as e:
            warnings.append(str(path)+' · '+str(e));return default

    settings_file=suite/'settings.json'
    settings=read(settings_file,{}) if settings_file.exists() else {}
    library=settings.get('LibraryFolder')
    if not library and library_fallback:
        try:library=library_fallback()
        except (ValueError,OSError) as e:warnings.append(str(e))
    if library:
        root=Path(library)
        if root.name.casefold()=='library.json':root=root.parent
        add(root,'Library','Configured Media Library')
        for name in ('backups', 'media', 'thumbnails', 'replacement-originals', 'cropped'):
            add(root/name, 'Library', 'Library '+name, optional=True)
        data=read(root/'library.json',{})
        names={c['id']:c['name'] for c in data.get('characters',[]) if c.get('id') and c.get('name')}
        if 'media' not in data:warnings.append('Library membership could not be verified.')
        for section in ('media','rapid_queue'):
            for row in data.get(section,[]):
                owner=names.get(row.get('character_id'),UNKNOWN)
                for key in ('stored_rel','thumb_rel','cropped_rel','display_rel'):
                    rel=row.get(key)
                    if not rel or Path(rel).is_absolute() or '..' in Path(rel).parts:continue
                    p=root/rel
                    active=key=='stored_rel' and section=='media'
                    kind={'image':'images','video':'videos'}.get(row.get('media_type')) if active else None
                    member='Catalog images' if active else 'Other images in Library folder'
                    if active or p not in catalog:catalog[p]=(owner,kind,member)
    else:warnings.append('No Library root was available. Library coverage is incomplete.')
    add(state,'Workbench data','Workbench databases, models, backups, updates and caches')
    for name, note in (('checkpoints', 'Project recovery checkpoints'), ('source-move-backups', 'Source migration backups'),
                       ('organizer-thumbnails', 'Organizer previews'), ('updates', 'Installed Workbench updates'),
                       ('review.sqlite3', 'Duplicate review database'), ('bulk-preparation.sqlite3', 'Bulk import database')):
        add(state/name, 'Workbench data', note, optional=True)
    add(state/'download-intake','Workbench downloads','Auto-download files and intake metadata',optional=True)
    for sec in sections:
        if sec.get('collection_id'):
            add(intake_directory(state,sec['collection_id']),'Workbench downloads','Collection intake',sec['name'],True)
    for row in collections:
        owner=row.get('name') if row.get('character_id') else None
        for p in row.get('roots',[]):add(p,'Source folders','Registered Workbench source',owner)
    for path in (suite,local/'Programs'/'Media Suite',local/'Programs'/'MediaSuite-queued',
                 local/'NovelAI Media Library',local/'NovelAIMediaGamePrototype',local/'MediaWorkbenchGallery'):
        add(path,'Suite applications and data','Suite installation or application data',optional=True)
    for key in ('CompanionFolder','WorkbenchFolder','GameFolder'):
        if settings.get(key):add(settings[key],'Suite applications and data',key)
    roaming = os.environ.get('APPDATA')
    if roaming:
        add(Path(roaming)/'gallery-dl','Suite applications and data','Downloader configuration',optional=True)
    relocation=state/'source-relocation.json'
    if relocation.exists():
        record=read(relocation,{})
        moved=record.get('to')
        if record.get('schema')==2 and record.get('roots',{}).get('sources'):
            moved=record['roots']['sources'][-1]
        add(moved,'Source folders','Migrated source collection')
    for row in extra:
        add(row['path'],row['area'],row.get('note') or 'Additional scan location',row.get('owner') or None)
    main=suite/'main-workspace.txt'
    if main.is_file():
        try:add(main.read_text(encoding='utf-8-sig').strip(),'Development copies','Suite development workspace')
        except OSError as e:warnings.append(str(e))
    for r in roots[:]:
        git=Path(r['path'])/'.git'/'worktrees'
        if r['area']=='Development copies' and git.is_dir():
            for entry in git.glob('*/gitdir'):
                try:
                    checkout=Path(entry.read_text(encoding='utf-8').strip()).parent
                    if checkout.is_dir():add(checkout,'Development copies','Registered Git worktree')
                except OSError as e:warnings.append(str(e))
    return roots,catalog,warnings


class StorageReport:
    def __init__(self,engine,bulk):
        self.engine=engine
        self.bulk=bulk
        self.path=engine.state_dir/'storage-report.json'
        self.config=engine.state_dir/'storage-roots.json'
        self.lock=threading.RLock()
        self.progress={'running':False}
        self.result=None
        self.extra=[]
        self.error=''
        for path,key in ((self.path,'result'),(self.config,'extra')):
            if path.is_file():
                try:setattr(self,key,json.loads(path.read_text(encoding='utf8')))
                except (OSError,ValueError) as e:self.error=str(e)

    def status(self,full=False):
        with self.lock:
            out=dict(self.progress,error=self.error,finished=(self.result or {}).get('finished'))
            if out['running']:out['elapsed_seconds']=int(time.monotonic()-self.started)
            if full:out.update(report=self.result,extra=self.extra)
            return out

    def configure(self,body):
        with self.lock:
            if self.progress['running']:raise ValueError('Wait for the scan to finish.')
            path=Path(str(body.get('path',''))).expanduser()
            if not path.is_absolute() or path==Path(path.anchor):raise ValueError('Choose a specific folder or file.')
            area=body.get('area')
            if area not in AREAS:raise ValueError('Choose a storage category.')
            rows=[r for r in self.extra if Path(r['path'])!=path]
            if not body.get('remove'):
                if not path.exists():raise ValueError('That location does not exist.')
                rows.append(dict(path=str(path),area=area,owner=str(body.get('owner','')).strip()[:120],
                                 note='Additional scan location'))
            atomic_json(self.config,rows)
            self.extra=rows
            return self.status(True)

    def start(self):
        with self.lock:
            if self.progress['running']:return self.status()
            self.started=time.monotonic()
            self.progress=dict(running=True,files=0,folder='Discovering Suite folders')
            self.error=''
            threading.Thread(target=self.run,daemon=True).start()
            return self.status()

    def run(self):
        def progress(n,folder):
            with self.lock:self.progress.update(files=n,folder=folder)
        try:
            inputs=inventory(self.engine.state_dir,self.bulk.collections(),self.bulk.sections.rows(),
                             self.extra,lambda:self.engine.library.catalog()['root'])
            result=scan(*inputs,progress)
            with self.lock:self.progress.update(folder='Saving the report')
            atomic_json(self.path,result)
            with self.lock:self.result=result
        except Exception as e:
            with self.lock:self.error=str(e)
        finally:
            with self.lock:self.progress={'running':False}

