"""Optional audio inspection of existing collection files. Only the intake database is written."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading

from bulk.sources import QUARANTINE
from download_intake import STREAM_PART, is_link
from download_post import stream_parts
from download_queue import DownloadQueue, file_stamp, single_worker

VIDEOS = {'.mp4','.m4v','.mov','.mkv','.webm','.avi','.wmv','.ts'}
REASONS = {'silent':'No audio track or matching DASH audio file was found.',
           'parts':'A separate DASH file needs inspection.','error':'Workbench could not verify the streams in this file.'}


def track_state(path):
    try:
        result = subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-format_whitelist',
            'mov,matroska,webm,avi,asf,mpegts','-show_entries','stream=codec_type:stream_disposition=attached_pic',
            '-of','json',str(path)],capture_output=True,timeout=30)
        if result.returncode:
            return 'error'
        streams=json.loads(result.stdout)['streams']
        if not any(s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic') for s in streams):
            return 'error'
        return 'audio' if any(s['codec_type']=='audio' for s in streams) else 'silent'
    except (OSError,ValueError,KeyError,subprocess.TimeoutExpired):
        return 'error'


def eligible_path(path,roots):
    return (path.suffix.lower() in VIDEOS and not STREAM_PART.search(path.name) and
            not any(p.casefold()==QUARANTINE.casefold() for p in path.parts) and
            any(path.is_relative_to(root) for root in roots) and path.is_file() and path.resolve()==path and not is_link(path))


class LegacyVideos:
    def __init__(self):
        self.lock=threading.Lock()
        self.progress={}

    @staticmethod
    def scope(roots):
        return json.dumps(sorted(set(os.path.normcase(str(r)) for r in roots)))

    def scan(self,directory,roots):
        if not shutil.which('ffprobe'):
            raise ValueError('Install ffprobe before checking existing videos.')
        scope=self.scope(roots)
        key=directory,scope
        with self.lock:
            if self.progress.get(key,{}).get('running'):
                return
            self.progress[key]={'running':True,'checked':0}
        def work():
            try:
                with single_worker(directory/'legacy-video-scan'):
                    self.inspect(directory,roots,scope,key)
            except (ValueError,OSError,sqlite3.Error) as error:
                with self.lock:
                    self.progress[key]['message']=str(error)
            finally:
                with self.lock:
                    self.progress[key]['running']=False
        threading.Thread(target=work,daemon=True).start()

    def inspect(self,directory,roots,scope,key):
        skipped=0
        def inaccessible(_):
            nonlocal skipped
            skipped+=1
        q=DownloadQueue(directory)
        with closing(q.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS legacy_video_cache(scope TEXT,id TEXT,path TEXT,stamp TEXT,state TEXT,
                    PRIMARY KEY(scope,id));
                CREATE TABLE IF NOT EXISTS legacy_video_scans(scope TEXT PRIMARY KEY,checked INTEGER,skipped INTEGER);
            """)
            cache={p:(s,t) for p,s,t in db.execute('SELECT path,stamp,state FROM legacy_video_cache WHERE scope=?',(scope,))}
        rows={}
        intake_root=directory.parent if directory.parent.name=='download-intake' else directory
        for root in roots:
            if root.is_relative_to(intake_root):
                continue
            if not root.is_dir() or root.resolve()!=root or is_link(root):
                skipped+=1
                continue
            for base,dirs,names in os.walk(root,onerror=inaccessible):
                dirs[:]=[d for d in dirs if d.casefold()!=QUARANTINE.casefold() and
                         not Path(base,d).is_relative_to(intake_root) and not is_link(Path(base,d))]
                for name in names:
                    path=Path(base,name)
                    if path in rows or not eligible_path(path,roots):
                        continue
                    try:
                        stamp=file_stamp(path)
                        old_stamp,state=cache.get(str(path),(None,None))
                        if old_stamp!=stamp or state=='error':
                            state=track_state(path)
                        if state in ('silent','parts'):
                            state='parts' if stream_parts(path) else 'silent'
                        if file_stamp(path)!=stamp:
                            skipped+=1
                            continue
                    except OSError:
                        skipped+=1
                        continue
                    ident=hashlib.sha256(os.fsencode(os.path.normcase(str(path)))).hexdigest()
                    rows[path]=(scope,ident,str(path),stamp,state)
                    with self.lock:
                        self.progress[key]['checked']=len(rows)
        with closing(q.connect()) as db,db:
            db.execute('DELETE FROM legacy_video_cache WHERE scope=?',(scope,))
            db.executemany('INSERT INTO legacy_video_cache VALUES(?,?,?,?,?)',rows.values())
            db.execute('INSERT OR REPLACE INTO legacy_video_scans VALUES(?,?,?)',(scope,len(rows),skipped))

    def listing(self,directory,roots,offset=0):
        scope=self.scope(roots)
        with self.lock:
            progress=dict(self.progress.get((directory,scope),{}))
        result=dict(items=[],offset=0,total=0,scanned=False,**progress)
        path=directory/'downloads.sqlite3'
        if not path.is_file():
            return result
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='legacy_video_scans'").fetchone():
                return result
            counts=db.execute('SELECT checked,skipped FROM legacy_video_scans WHERE scope=?',(scope,)).fetchone()
            if not counts:
                return result
            query=""" FROM legacy_video_cache c LEFT JOIN legacy_silent a USING(path) WHERE c.scope=? AND
                     c.state!='audio' AND (c.state!='silent' OR a.stamp IS NULL OR a.stamp!=c.stamp)"""
            total,=db.execute('SELECT COUNT(*)'+query,(scope,)).fetchone()
            offset=min(max(0,int(offset)),max(0,(total-1)//24*24))
            result.update(total=total,offset=offset,scanned=True,files=counts[0],skipped=counts[1])
            for ident,name,stamp,state in db.execute('SELECT c.id,c.path,c.stamp,c.state'+query+' ORDER BY c.path LIMIT 24 OFFSET ?',(scope,offset)):
                path=Path(name)
                try:
                    available=eligible_path(path,roots) and file_stamp(path)==stamp
                except OSError:
                    available=False
                result['items'].append(dict(key=ident,name=path.name,post=str(path.parent),stamp=stamp,
                    playable=available and state!='error',eligible=available and state=='silent',
                    reason=REASONS[state] if available else 'This file changed or moved. Scan again.'))
        return result

    def file(self,db,roots,key,stamp,accept=False):
        row=db.execute('SELECT path,stamp,state FROM legacy_video_cache WHERE scope=? AND id=?',(self.scope(roots),key)).fetchone()
        if not row or row[1]!=stamp or row[2]=='error':
            raise ValueError('The saved video scan changed. Scan the collection again.')
        path=Path(row[0])
        if not eligible_path(path,roots) or file_stamp(path)!=stamp:
            raise ValueError('The video moved or changed. Scan the collection again.')
        if accept and (row[2]!='silent' or stream_parts(path)):
            raise ValueError('A separate stream needs inspection. Scan the collection again.')
        return path

    def accept(self,directory,roots,selections):
        if not isinstance(selections,list) or not 1<=len(selections)<=24:
            raise ValueError('Select videos from the current page.')
        q=DownloadQueue(directory)
        receipts=[]
        with closing(q.connect()) as db,db:
            for item in selections:
                path=self.file(db,roots,item['key'],item['stamp'],accept=True)
                with path.open('rb') as stream:
                    digest=hashlib.file_digest(stream,'sha256').hexdigest()
                receipts.append((str(path),digest,item['stamp']))
            db.execute('BEGIN IMMEDIATE')
            for item in selections:
                self.file(db,roots,item['key'],item['stamp'],accept=True)
            db.executemany('INSERT OR REPLACE INTO legacy_silent VALUES(?,?,?)',receipts)
