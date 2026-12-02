"""List source metadata and compare provider IDs with one collection's download history."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

import download_instagram as instagram
import tracking
from imagepond_pacing import ImagePondPacing
from download_post import FORUM_POST, FORUM_THREAD, run_post
from download_queue import DownloadQueue, confirmation_label, confirmed_state, file_stamp, reviewed_move, single_worker, verified_file
from download_thread import fetch_page, thread_url


def source_url(url):
    user = instagram.account(url)
    if user:
        return instagram.profile(user)
    if isinstance(url,str) and (FORUM_POST.fullmatch(url) or FORUM_THREAD.fullmatch(url)):
        return url.rstrip('/')+'/'
    raise ValueError('Choose a forum post, forum thread or Instagram profile to preview.')


def list_source(url, install, stopped, pacing=None):
    user = instagram.account(url)
    if user:
        for feed in ('posts','reels'):
            if stopped():return
            with closing(instagram.discover(install,user,feed,None,False)) as rows:
                for row in rows:
                    if stopped():return
                    yield {'post':row['url'],'key':row['key'],'date':row['date'],'position':row['num'],
                           'name':f"{row['media']}_{row['num']}.{row['ext']}"}
        return
    cookies = install/'cookies.txt'
    single = FORUM_POST.fullmatch(url)
    page, seen = 1,set()
    while page and not stopped():
        current_page=page
        ids,page = ([single[1]],None) if single else fetch_page(url,page,cookies)
        for slot,post in enumerate(ids,1):
            if stopped():return
            if post in seen:continue
            seen.add(post)
            link = f'https://forums.socialmediagirls.com/posts/{post}/'
            yield {'post':link,'page':current_page,'slot':slot}
            listing = {}
            rows = run_post(None,link,{},cookies,None,list_only=True,should_pause=stopped,pacing=pacing,forum_listing=listing)
            for row in rows:
                if row.get('status')=='paused':return
                yield dict(row,post=link)
            if listing and not stopped() and not any(r.get('source')==link and r.get('error') for r in rows):
                yield {'post':link,'forum_images':[r for r in rows if 'provider_page' in r]}
            if not stopped() and rows and all('key' in row for row in rows):
                yield {'post':link,'complete_names':True}
            if any(r.get('source')==link and r.get('error') in ('AuthenticationError','AuthorizationError','HttpError','HttpRetry') for r in rows):
                raise ValueError('Forum access stopped. Check the forum session before trying again.')


def readonly(path):
    return closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True))


class Evidence:
    def __init__(self, directory, states, located, match_reasons=None):
        self.directory = directory
        self.archive = states
        self.match_reasons = match_reasons or {}
        self.paths = defaultdict(set)
        for key,path in located:self.paths[key].add(path)
        self.media = {}
        self.objects = {}
        self.sites = {}
        self.confirmations = {}
        self.excluded = set()
        database = directory/'downloads.sqlite3'
        if database.is_file():
            with readonly(database) as db:
                db.execute('BEGIN')
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
                if 'recovery_exclusions' in tables:
                    self.excluded = {key for key, in db.execute('SELECT media_key FROM recovery_exclusions WHERE excluded=1')}
                if 'media' in tables:
                    self.media = {k:(s,d,n) for k,s,d,n in db.execute('SELECT media_key,status,digest,size FROM media')}
                if 'archive_confirmations' in tables:
                    self.confirmations = {r[0]:r[1:] for r in db.execute('SELECT media_key,path,digest,size,stamp,quarantined,evidence FROM archive_confirmations')}
                if 'objects' in tables:self.objects = dict(db.execute('SELECT digest,filename FROM objects'))
                if 'object_sites' in tables:self.sites = {d:(p,s) for d,p,s in db.execute('SELECT * FROM object_sites')}
                if 'archive_locations' in tables:
                    for key,path in db.execute('SELECT media_key,path FROM archive_locations'):
                        if key not in states:self.paths[key].add(path)

    def classify(self,key):
        status,digest,size = self.media.get(key,(None,None,None))
        if status=='complete':
            name = self.objects.get(digest,digest)
            if not re.fullmatch(r'[0-9a-f]{64}',digest or '') or not re.fullmatch(digest+r'(\.[a-z0-9]{1,8})?',name or ''):
                return 'review','Invalid storage receipt'
            external,stamp = self.sites.get(digest,(None,None))
            path = Path(external) if external else self.directory/'files'/name
            try:
                if path.is_file() and path.resolve()==path and (file_stamp(path)==stamp or verified_file(path,digest,size)):
                    return 'known','Saved copy available'
            except OSError:
                pass
            if reviewed_move(self.directory,path,digest):
                return 'known','Prior duplicate decision'
            return 'review','Saved copy changed or missing'
        if key in self.excluded:
            return 'known','Excluded from recovery'
        # Match the downloader's precedence. A held stream, for example,
        # remains held even when the same ID appears in a historical archive.
        overridable=(None,'queued','failed','archive_review','quarantined','located','recovery','check_file')
        state = self.archive.get(key,status) if status in overridable else status
        if key in self.confirmations and status in overridable:
            receipt = self.confirmations[key]
            state = confirmed_state(self.directory,receipt[:-1])
            if state=='located':
                return 'known',confirmation_label(receipt[-1])
            if state=='recovery':
                return 'review','Previously confirmed file needs locating'
        if state=='located':
            for p in self.paths.get(key,()):
                try:
                    path=Path(p)
                    if path.is_file() and path.resolve()==path and path.stat().st_size:
                        return 'known',self.match_reasons.get(key,'Local copy located by archive ID')
                except OSError:
                    continue
            return 'review','Archived copy needs locating'
        if state=='quarantined':return 'known','Prior quarantine decision'
        if state is None:return 'new','No matching archive or intake ID'
        if state=='recovery' and (digest or status in ('quarantined','located')):
            return 'review','Check the previously recorded copy'
        reasons={'recovery':'Review for recovery','archive_review':'Unresolved archive ID','check_file':'Archived file needs inspection',
                 'failed':'Previous transfer failed','queued':'Previously queued','review_streams':'Check video streams'}
        return 'review',reasons.get(state,'Existing record needs review')


def initialize(db,token,url):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS run(token TEXT,source TEXT,started TEXT,phase TEXT,note TEXT);
        CREATE TABLE IF NOT EXISTS posts(url TEXT PRIMARY KEY,page INTEGER,slot INTEGER);
        CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,category TEXT,reason TEXT,name TEXT,post TEXT,day TEXT,position TEXT);
        CREATE INDEX IF NOT EXISTS preview_category ON assets(category);
        CREATE TABLE IF NOT EXISTS occurrences(id TEXT,post TEXT,position TEXT,PRIMARY KEY(id,post,position));
        CREATE TABLE IF NOT EXISTS listing_names(post TEXT,name TEXT,id TEXT,position TEXT,PRIMARY KEY(post,name,id,position));
        CREATE TABLE IF NOT EXISTS historical_names(post TEXT,name TEXT,id TEXT,position TEXT,PRIMARY KEY(post,name,id,position));
        CREATE TABLE IF NOT EXISTS issues(post TEXT,source TEXT,reason TEXT,PRIMARY KEY(post,source,reason));
    """)
    with db:
        for table in ('run','posts','assets','occurrences','issues','listing_names'):db.execute('DELETE FROM '+table)
        db.execute("INSERT INTO run VALUES(?,?,?,'running','')",(token,url,datetime.now(timezone.utc).isoformat()))


def record(db,row,evidence):
    post = row['post']
    forum = FORUM_POST.fullmatch(post)
    db.execute('INSERT OR IGNORE INTO posts VALUES(?,?,?)',(post,row.get('page'),row.get('slot')))
    if row.get('complete_names') and forum:
        db.execute('INSERT OR IGNORE INTO historical_names SELECT * FROM listing_names WHERE post=?',(forum[1],))
        db.execute('DELETE FROM listing_names WHERE post=?',(forum[1],))
    if 'key' in row:
        key=row['key']
        pos='.'.join(map(str,[row['position'],*row.get('child',[])]))
        if forum and row.get('name') and 'provider_page' not in row:
            db.execute('INSERT OR IGNORE INTO listing_names VALUES(?,?,?,?)',(forum[1],row['name'],key,pos))
        if not db.execute('SELECT 1 FROM assets WHERE id=?',(key,)).fetchone():
            category, reason=evidence.classify(key)
            db.execute('INSERT INTO assets VALUES(?,?,?,?,?,?,?)',(key,category,reason,row.get('name'),post,row.get('date'),pos))
        db.execute('INSERT OR IGNORE INTO occurrences VALUES(?,?,?)',(key,post,pos))
    elif row.get('status'):
        db.execute('INSERT OR IGNORE INTO issues VALUES(?,?,?)',(post,row.get('source',post),row.get('error') or row['status']))


def sync_archive_results(directory, token, evidence, review_posts, selected=None):
    """Refresh this listing's counts and find posts with reviewable source IDs."""
    scoped = set()
    with closing(sqlite3.connect(directory/'source-preview'/'report.sqlite3')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        run = db.execute('SELECT token FROM run').fetchone()
        if not run or run[0] != token:
            return None
        keys = selected if selected is not None else (
            key for key,category in db.execute('SELECT id,category FROM assets')
            if category != 'new' or key in evidence.archive or key in evidence.confirmations or key in evidence.excluded)
        for key in keys:
            category, reason = evidence.classify(key)
            db.execute('UPDATE assets SET category=?,reason=? WHERE id=? AND (category!=? OR reason!=?)',
                       (category,reason,key,category,reason))
        for key,url in db.execute('SELECT DISTINCT id,post FROM occurrences'):
            match = FORUM_POST.fullmatch(url)
            if match and key in review_posts.get(match[1], ()):
                scoped.add(match[1])
    return sorted(scoped,key=int)


def read_report(directory, category='new', offset=0):
    path=directory/'report.sqlite3'
    if not path.is_file():return None
    if category not in ('new','known','review','issues','recovery'):raise ValueError('Choose a preview category.')
    offset=max(0,int(offset))
    with readonly(path) as db:
        db.row_factory=sqlite3.Row
        db.execute('BEGIN')
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='run'").fetchone():return None
        run=db.execute('SELECT * FROM run').fetchone()
        if not run:return None
        result=dict(run)
        counts=dict(db.execute('SELECT category,count(*) FROM assets GROUP BY category'))
        counts['issues']=db.execute('SELECT count(*) FROM issues').fetchone()[0]
        result['recovery_count']=db.execute("SELECT count(*) FROM assets WHERE category='review' AND reason='Review for recovery'").fetchone()[0]
        if category=='issues':
            rows=db.execute('SELECT * FROM issues ORDER BY rowid LIMIT 40 OFFSET ?',(offset,))
        elif category=='recovery':
            rows=db.execute("""SELECT * FROM assets WHERE category='review' AND reason='Review for recovery'
                ORDER BY rowid LIMIT 40 OFFSET ?""",(offset,))
        else:
            rows=db.execute("""SELECT a.*,(SELECT count(*) FROM occurrences o WHERE o.id=a.id) AS appearances
                FROM assets a WHERE category=? ORDER BY a.rowid LIMIT 40 OFFSET ?""",(category,offset))
        result.update(counts=counts,posts=db.execute('SELECT count(*) FROM posts').fetchone()[0],
                      rows=[dict(r) for r in rows],category=category,offset=offset)
    if result['phase']=='running':
        result['stopping']=(directory/('stop-'+result['token'])).is_file()
        try:
            with single_worker(directory):
                result['phase']='interrupted'
        except ValueError:
            pass
    return result


def save_forum_listing(queue, post_url, images):
    post = FORUM_POST.fullmatch(post_url)[1]
    with closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if images or db.execute("SELECT 1 FROM tracking_heads WHERE kind='download.forum_images' AND entity=?",(post,)).fetchone():
            tracking.journal().observe(db,'download.forum_images',post,{'recipe':'imagepond-post-filenames-v1','images':images})


def start(directory,url,states,located,install,collection=None):
    url=source_url(url)
    user=instagram.account(url)
    python=Path(sys.executable) if user else install/'.gallery-dl-patched'/'Scripts'/'python.exe'
    files=('gallery-dl-instagram.exe','Instagram-Posts-Reels-By-Post.json','cookies-instagram.txt') if user else ('cookies.txt',)
    if not python.is_file() or not all((install/name).is_file() for name in files):
        raise ValueError(f'This source needs its gallery-dl installation and session in {install}.')
    report_dir=directory/'source-preview'
    lock=single_worker(report_dir)
    try:lock.__enter__()
    except ValueError as error:raise ValueError('A source preview is already running for this collection.') from error
    token=uuid.uuid4().hex
    stop=report_dir/('stop-'+token)
    path=report_dir/'report.sqlite3'
    def worker():
        phase,note='partial','The source listing stopped before completion.'
        try:
            evidence=Evidence(directory,states,located)
            intake=None
            args=[str(python),'-B','-u',__file__,url,str(install),str(stop)]
            with closing(sqlite3.connect(path)) as db, subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,text=True,encoding='utf-8',
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
                last=time.monotonic()
                try:
                    for line in child.stdout:
                        row=json.loads(line)
                        if 'error_message' in row:
                            note=row['error_message']
                            continue
                        if 'forum_images' in row:
                            if intake is None:
                                intake=DownloadQueue(directory,collection)
                            save_forum_listing(intake,row['post'],row['forum_images'])
                        else:
                            record(db,row,evidence)
                        if time.monotonic()-last>=.5:
                            db.commit()
                            last=time.monotonic()
                    db.commit()
                    if stop.exists():
                        phase,note='stopped','Partial results kept.'
                    elif child.wait()==0:
                        if db.execute('SELECT 1 FROM issues LIMIT 1').fetchone():
                            note='Some links could not be listed.'
                        elif not db.execute('SELECT 1 FROM posts LIMIT 1').fetchone():
                            note='The source returned no posts. Check the account and session.'
                        else:
                            phase,note='finished',''
                finally:
                    if child.poll() is None:child.terminate()
        except (OSError,sqlite3.Error,ValueError):
            note='The preview stopped. Check the source session and available disk space.'
        finally:
            try:
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute('UPDATE run SET phase=?,note=? WHERE token=?',(phase,note,token))
                stop.unlink(missing_ok=True)
            finally:
                lock.__exit__(None,None,None)
    try:
        with closing(sqlite3.connect(path)) as db:
            initialize(db,token,url)
        threading.Thread(target=worker,daemon=True).start()
    except BaseException:
        lock.__exit__(None,None,None)
        raise
    return read_report(report_dir)


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        stop = Path(sys.argv[3])
        for item in list_source(source_url(sys.argv[1]),Path(sys.argv[2]),stop.exists,ImagePondPacing(stop.parent.parent)):
            print(json.dumps(item),flush=True)
    except Exception as error:
        # Never expose extractor diagnostics containing cookies or signed media URLs.
        safe=('The returned Instagram owner','Instagram listing stopped','Forum access stopped',
              'The forum redirected','No forum posts','The next-page link')
        message=str(error) if type(error) is ValueError and str(error).startswith(safe) else 'Source listing failed. Check the session or try again later.'
        print(json.dumps({'error_message':message}),flush=True)
        sys.exit(1)
