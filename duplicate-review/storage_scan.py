"""Measure allocated file streams without reading media contents or following directory links."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import tempfile
import time

AREAS = ('Library', 'Quarantine', 'Workbench downloads', 'Source folders', 'Workbench data',
         'Suite applications and data', 'Development copies', 'Installers and archives')
PRIORITY = {name: len(AREAS)-i for i,name in enumerate(AREAS)}
PICTURES = set('.jpg .jpeg .jfif .png .webp .gif .avif .heic .heif .bmp .tif .tiff .ico .svg .jxl .dng .cr2 .nef .arw'.split())
CLIPS = set('.mp4 .m4v .mov .mkv .avi .webm .wmv .flv .mpg .mpeg .mts .m2ts .3gp .ogv'.split())
UNKNOWN = 'Unassigned'
QDIR = '_duplicate_review_quarantine'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def atomic_json(path, data):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False)
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class WindowsSize:
    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w
        api=c.WinDLL('kernel32',use_last_error=True)
        self.open=api.CreateFileW
        self.open.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
        self.open.restype=w.HANDLE
        self.info=api.GetFileInformationByHandleEx
        self.info.argtypes=[w.HANDLE,c.c_int,w.LPVOID,w.DWORD]
        self.info.restype=w.BOOL
        self.close=api.CloseHandle
        self.close.argtypes=[w.HANDLE]
        self.std=c.create_string_buffer(24)
        self.identity=c.create_string_buffer(24)
        self.streams=c.create_string_buffer(2048)
        self.c=c

    def __call__(self,path):
        c=self.c
        name=os.path.abspath(path)
        if not name.startswith('\\\\?\\'):
            name=('\\\\?\\UNC\\'+name[2:]) if name.startswith('\\\\') else '\\\\?\\'+name
        h=self.open(name,128,7,None,3,0x00200000,None)
        if h==c.c_void_p(-1).value:
            raise c.WinError(c.get_last_error())
        try:
            if not self.info(h,1,self.std,len(self.std)):
                raise c.WinError(c.get_last_error())
            alloc,length,links=struct.unpack_from('<qqI',self.std)
            identity=None
            if links>1:
                if not self.info(h,18,self.identity,len(self.identity)):
                    raise c.WinError(c.get_last_error())
                identity=self.identity.raw
            while not self.info(h,7,self.streams,len(self.streams)):
                error=c.get_last_error()
                if error in (38,):  # No streams on an empty file.
                    return alloc,length,identity
                if error not in (122,234) or len(self.streams)>=16*1024*1024:
                    raise c.WinError(error)
                self.streams=c.create_string_buffer(2*len(self.streams))
            offset=total=0
            while True:
                step,_,_,size=struct.unpack_from('<IIqq',self.streams,offset)
                total+=size
                if not step:
                    return total,length,identity
                offset+=step
        finally:
            self.close(h)


def posix_size(path):
    s=os.stat(path,follow_symlinks=False)
    return s.st_blocks*512,s.st_size,(s.st_dev,s.st_ino) if s.st_nlink>1 else None


def scan(roots, catalog, warnings, progress, size=None):
    started=now()
    size=size or (WindowsSize() if os.name=='nt' else posix_size)
    rules=defaultdict(list)
    for r in roots:
        rules[Path(r['path'])].append(r)
    areas,owners,folders,library,drives=({}, {}, {}, {}, {})
    totals=Counter()
    links={}
    skipped=Counter()
    examples=[]
    files=0
    tick=time.monotonic()
    def issue(path,e):
        skipped[type(e).__name__]+=1
        if len(examples)<30: examples.append(str(path)+' · '+str(e))
    def put(table,key,kind,allocated,logical):
        row=table.setdefault(key,Counter())
        row[kind]+=allocated
        row[kind+'_count']+=1
        row['bytes']+=allocated
        row['logical']+=logical
        row['count']+=1
    def record(item):
        area,folder,owner,kind,member,drive,allocated,logical=item
        for table,key in ((areas,area),(folders,folder),(owners,owner),(drives,drive)):
            put(table,key,kind,allocated,logical)
        if kind=='images':put(library,member,kind,allocated,logical)
        totals['bytes']+=allocated
        totals['logical']+=logical
        totals[kind]+=allocated
        totals[kind+'_count']+=1
    def walk_file(path,area,folder,owner,in_library,drive):
        nonlocal tick,files
        ext=path.suffix.lower()
        kind='images' if ext in PICTURES else 'videos' if ext in CLIPS else 'other'
        if ext == '.ts':
            # MPEG transport streams and TypeScript source share this extension.
            with path.open('rb') as stream:
                header = stream.read(565)
            if len(header) == 565 and all(header[i] == 0x47 for i in (0, 188, 376, 564)):
                kind = 'videos'
        meta=catalog.get(path)
        member='Outside Library folder'
        if meta:
            owner=meta[0]
            kind=meta[1] or kind
            member=meta[2]
        elif in_library:
            member='Other images in Library folder'
        allocated,logical,ident=size(path)
        item=(area,folder,owner,kind,member,drive,allocated,logical)
        if ident is None:record(item)
        elif ident not in links:links[ident]=item
        else:
            old=links[ident]
            # Deterministic ownership of physical bytes across hard-linked locations.
            def rank(v):return (v[4]=='Catalog images',PRIORITY[v[0]],v[2]!=UNKNOWN,v[1],v[2])
            chosen = list(max((old,item),key=rank))
            named = {v[2] for v in (old,item) if v[2] != UNKNOWN}
            if named:
                chosen[2] = next(iter(named)) if len(named) == 1 else 'Shared'
            links[ident] = tuple(chosen)
            totals['hardlink_aliases']+=1
        files+=1
        if time.monotonic()-tick>=0.5:
            progress(files,folder);tick=time.monotonic()
    roots_seen=set()
    for root in sorted(rules,key=lambda p:(len(p.parts),str(p))):
        if any(p in rules for p in root.parents):continue
        stack=[(root,'',str(root),UNKNOWN,False)]
        while stack:
            path,area,folder,owner,in_library=stack.pop()
            try:
                s=path.lstat()
                if stat.S_ISLNK(s.st_mode) or getattr(s,'st_reparse_tag',0) & 0x20000000:
                    skipped['Unfollowed link or junction']+=1
                    if len(examples)<30:examples.append(str(path)+' · link or junction')
                    continue
                if path in rules:
                    roots_seen.add(path)
                    choices=rules[path]
                    rule=max(choices,key=lambda v:PRIORITY[v['area']])
                    if not area or PRIORITY[rule['area']]>=PRIORITY[area]:
                        area,folder=rule['area'],str(path)
                    names={v['owner'] for v in choices if v.get('owner')}
                    if names:owner=next(iter(names)) if len(names)==1 else 'Shared'
                    in_library=in_library or any(v['area']=='Library' for v in choices)
                if path.name.casefold()==QDIR:
                    area,folder='Quarantine',str(path)
                if stat.S_ISDIR(s.st_mode):
                    with os.scandir(path) as entries:
                        for entry in entries:
                            stack.append((Path(entry.path),area,folder,owner,in_library))
                elif stat.S_ISREG(s.st_mode):
                    walk_file(path,area,folder,owner,in_library,path.anchor)
            except OSError as e:
                issue(path,e)
    for item in links.values():record(item)
    for path in rules.keys()-roots_seen:
        if not any(str(path) in e for e in examples):warnings.append('Folder or file not reached: '+str(path))
    for drive,row in drives.items():
        try:
            usage=shutil.disk_usage(drive)
            row.update(capacity=usage.total,used=usage.used,free=usage.free)
        except OSError as e:issue(drive,e)
    return dict(started=started,finished=now(),totals=totals,areas=areas,owners=owners,
                folders=folders,membership=library,drives=drives,roots=roots,warnings=warnings,
                skipped=skipped,examples=examples)

