"""Owner-checked Instagram profile intake using the collection's existing gallery-dl installation."""
import argparse
from contextlib import closing
from datetime import date
import hashlib
import json
from itertools import groupby
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from threading import Thread
import uuid
from urllib.parse import urlsplit

from download_post import INCOMPLETE_VIDEO, SEPARATE_AUDIO, staged_media, stop_on_storage_error, stream_parts, validate_media
from download_failures import failure_fields, instagram_diagnostic
from download_queue import DownloadQueue, PreparedVideo, single_worker
import tracking


def account(url):
    if not isinstance(url,str):
        return None
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc.lower() not in ('instagram.com','www.instagram.com'):
        return None
    match = re.fullmatch(r'/([A-Za-z0-9_.]{1,30})/?',parts.path)
    if not match or match[1].lower() in ('p','reel','reels','accounts','explore','stories','direct','tv'):
        return None
    return match[1].lower()


def profile(user):
    return 'https://www.instagram.com/'+user+'/'


def row_from(line,user,feed):
    fields = line.rstrip('\r\n').split('|')
    alternate=fields.pop() if len(fields)==10 else ''
    total=fields.pop() if len(fields)==9 else ''
    if not re.fullmatch(r'[1-9]\d{0,8}',total):
        total=alternate
    if len(fields)!=8 or fields[0]!='WB':
        raise ValueError('Instagram returned incomplete source metadata.')
    _,owner,post,media,num,when,ext,cursor = fields
    if owner.casefold()!=user:
        raise ValueError('The returned Instagram owner differs from the requested account.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,32}',post) or not re.fullmatch(r'\d{5,25}',media) or not re.fullmatch(r'[1-9]\d{0,4}',num):
        raise ValueError('Instagram did not establish a post, media ID and position.')
    date.fromisoformat(when)
    if not re.fullmatch(r'[a-z0-9]{1,8}',ext):
        raise ValueError('Unknown Instagram filename extension.')
    if cursor in ('None','null',''):
        cursor = None
    elif not re.fullmatch(r'[a-zA-Z0-9_./+=:-]{1,1500}',cursor):
        raise ValueError('Instagram returned an unrecognized continuation.')
    # /p/ also identifies reels and is stable when both feeds list the same item.
    return dict(user=user,post=post,media=media,num=int(num),date=when,ext=ext,cursor=cursor,
                url='https://www.instagram.com/p/'+post+'/',key='instagram'+media,feed=feed,
                profile_total=int(total) if feed=='posts' and re.fullmatch(r'[1-9]\d{0,8}',total) else None)


def arguments(install):
    return [str(install/'gallery-dl-instagram.exe'),'--no-input','--config-ignore',
            '--config-json',str(install/'Instagram-Posts-Reels-By-Post.json'),
            '--cookies',str(install/'cookies-instagram.txt'),'--retries','0','--http-timeout','20',
            '--sleep-request','4','-o','extractor.cookies-update=false','-o','cache.file=:memory:']


def discover(install,user,feed,cursor,limited):
    args = arguments(install)+['-o','extractor.instagram.include='+feed]
    if cursor:
        args.extend(['-o','extractor.instagram.cursor='+cursor])
    if limited:
        args.extend(['--range','1','--post-range','1'])
    args.extend(['--print','WB|{username}|{post_shortcode}|{media_id}|{num}|{post_date:%Y-%m-%d}|{extension}|{_extr._cursor}|{user[count_media]}|{user[media_count]}',profile(user)])
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',
                          env=dict(os.environ,PYTHONUNBUFFERED='1')) as process:
        # Drain stderr concurrently so a long listing cannot block on a full pipe.
        # Only keep a fixed diagnostic, never the provider's raw text.
        issue={}
        def read_errors():
            for line in process.stderr:
                diagnostic=instagram_diagnostic(line)
                if diagnostic.get('detail') and not issue.get('stop_source'):
                    issue.update(diagnostic)
        reader=Thread(target=read_errors,daemon=True)
        reader.start()
        try:
            for line in process.stdout:
                if line.strip():
                    yield row_from(line,user,feed)
            if process.wait():
                reader.join()
                raise ValueError(issue.get('detail','Instagram listing stopped. Check the session or try again later.'))
        finally:
            if process.poll() is None:
                if os.name == 'nt':
                    # The packaged extractor launches a second process that inherits both pipes.
                    # End the listing tree while its launcher still identifies its children.
                    taskkill = Path(os.environ['SystemRoot'])/'System32'/'taskkill.exe'
                    subprocess.run([str(taskkill), '/PID', str(process.pid), '/T', '/F'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                if process.poll() is None:
                    process.terminate()
            process.wait()
            reader.join()


def transfer_post(install,stage,rows):
    ids = [(int(r['media']),r['num']) for r in rows]
    first = rows[0]
    # Every component is validated before it reaches gallery-dl's filter.
    expression = (f"username.lower() == {first['user']!r} and post_shortcode == {first['post']!r} "
                  f"and (int(media_id), int(num)) in {tuple(ids)!r}")
    args = arguments(install)+['-D',str(stage),'-f','{media_id}_{num}.{extension}','--filter',expression,first['url']]
    done = subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=900)
    done.check_returncode()
    return True


def install_tables(q):
    with closing(q.connect()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS ig_feeds(user TEXT, feed TEXT, cursor TEXT, done INTEGER DEFAULT 0,
                PRIMARY KEY(user,feed));
            CREATE TABLE IF NOT EXISTS ig_items(user TEXT, post TEXT, media TEXT, num INTEGER, day TEXT, ext TEXT,
                PRIMARY KEY(user,post,media,num));
            CREATE TABLE IF NOT EXISTS ig_runs(user TEXT PRIMARY KEY,token TEXT,phase TEXT);
        """)
        tracking.journal().install(db,{'ig_items':(['user','post','media','num'],
            ['user','post','media','num','day','ext'],'download.instagram_item')})


def register(q,row,archive):
    q.observe(row['key'],post_url=row['url'],post_id=row['post'],post_date=row['date'],position=row['num'],
              child='[]',source_url=row['url'],entry_url=profile(row['user']),
              original_name=f"{row['media']}_{row['num']}.{row['ext']}",initial=archive.get(row['key'],'queued'))
    with closing(q.connect()) as db, db:
        db.execute('INSERT OR IGNORE INTO ig_items VALUES(?,?,?,?,?,?)',
                   tuple(row[k] for k in ('user','post','media','num','date','ext')))


VIDEO_EXTENSIONS = ('mp4','m4v','webm','mov','mkv','avi','ts','wmv')


def video_receipt(row,digest,reason):
    identity=[row[k] for k in ('user','post','media','num','date','ext','url','key')]
    return hashlib.sha256(json.dumps(['ig-video-1',identity,digest,reason]).encode()).hexdigest()


def save_post(q,install,rows,transfer,*,recover=False,continue_on_error=False):
    if not rows:
        return
    outcomes = []
    pending = []
    for row in rows:
        state = q.stored(row['key'])
        eligible = (state=='recovery' and q.recovery_allowed(row['key'])) if recover else state in ('queued','failed')
        if eligible:
            pending.append(row)
        else:
            outcomes.append({'key':row['key'],'position':row['num'],'status':'reused' if state=='complete' else state})
    if pending:
        prefix='ig-post-'+rows[0]['post']
        if any(row['ext'] in VIDEO_EXTENSIONS for row in pending):
            # Never pair components left behind by a different attempt.
            stage = Path(tempfile.mkdtemp(dir=q.directory,prefix=prefix+'-'))
        else:
            stage = q.directory/prefix
            stage.mkdir(exist_ok=True)
        if stage.resolve()!=stage:
            raise ValueError('Instagram staging folder is linked.')
        transfer_failure = {}
        try:
            succeeded = transfer(install,stage,pending)
        except (OSError,subprocess.SubprocessError) as error:
            stop_on_storage_error(error)
            if isinstance(error,(FileNotFoundError,PermissionError)):
                raise
            succeeded = False
            transfer_failure = dict(error=type(error).__name__,**failure_fields(error))
        for row in pending:
            name = f"{row['media']}_{row['num']}.{row['ext']}"
            video = row['ext'] in VIDEO_EXTENSIONS
            def staged(scratch):
                path = staged_media(stage/name)
                if not path.is_file() or path.resolve()!=path:
                    raise ValueError('Instagram did not return this verified media item.')
                for part in stream_parts(path) if video else ():
                    if part.resolve()!=part or not part.is_file():
                        raise ValueError('Instagram returned a linked stream file.')
                    part.rename(scratch/part.name)
                return path.rename(scratch/path.name)
            diagnostic = {}
            def validate(path):
                result=validate_media(path,transfer_failed=True) if video and not succeeded else validate_media(path)
                if video and isinstance(result,str) and result.lstrip('.') not in VIDEO_EXTENSIONS:
                    raise ValueError('The returned file is not a video.')
                if isinstance(result,PreparedVideo) and result.review in (INCOMPLETE_VIDEO,SEPARATE_AUDIO):
                    diagnostic['video_review']=result.review
                    if not succeeded:
                        diagnostic.update(transfer_failure or {'error':'TransferIncomplete'})
                    evidence=tuple({'path':str(p),'bytes':p.stat().st_size} for p in stream_parts(path))
                    return PreparedVideo(result.path,result.extension,result.review,evidence)
                return result
            try:
                result = q.receive(row['key'],staged,validate,recover=recover)
                if result=='review_streams' and diagnostic.get('video_review'):
                    with closing(q.connect()) as db:
                        digest,=db.execute('SELECT digest FROM media WHERE media_key=?',(row['key'],)).fetchone()
                    diagnostic['video_receipt']=video_receipt(row,digest,diagnostic['video_review'])
            except Exception as error:
                stop_on_storage_error(error)
                result = getattr(error,'queue_status','failed')
                diagnostic = dict(error=type(error).__name__,**failure_fields(error))
                if str(error)=='Instagram did not return this verified media item.' and transfer_failure:
                    diagnostic=transfer_failure
            outcomes.append({'key':row['key'],'position':row['num'],'status':result,'name':name,
                             'host':'instagram.com','stage':'Instagram transfer or validation',**diagnostic})
        if not any(stage.iterdir()):
            stage.rmdir()
        # Retain individually validated items even if the extractor failed on a sibling.
        if not continue_on_error and not succeeded and all(o['status']=='failed' for o in outcomes):
            q.record_attempt(rows[0]['url'],outcomes)
            raise ValueError('Instagram transfer stopped. Check the session before resuming.')
    q.record_attempt(rows[0]['url'],outcomes)
    return outcomes


def run(q,install,user,archive,token=None,listing=discover,transfer=transfer_post):
    install_tables(q)
    marker = q.directory/('pause-'+token) if token else None
    phase = 'source_error'
    seen = False
    if token:
        with closing(q.connect()) as db, db:
            last = db.execute('SELECT phase FROM ig_runs WHERE user=?',(user,)).fetchone()
            failed = db.execute("""SELECT 1 FROM ig_items i JOIN media m ON m.media_key='instagram'||i.media
                                  WHERE i.user=? AND m.status='failed' LIMIT 1""",(user,)).fetchone()
            if last == ('finished',) and not failed:
                # A fresh user-initiated sync looks for new posts, including pinned/reordered posts.
                db.execute('UPDATE ig_feeds SET cursor=NULL,done=0 WHERE user=?',(user,))
            db.execute("INSERT OR REPLACE INTO ig_runs VALUES(?,?,'running')",(user,token))
    try:
        if token:
            # Retry previously indexed transfers without rediscovering a finished feed.
            with closing(q.connect()) as db:
                retry = db.execute("""SELECT i.post,i.media,i.num,i.day,i.ext FROM ig_items i
                    JOIN media m ON m.media_key='instagram'||i.media WHERE i.user=? AND m.status IN ('queued','failed')
                    ORDER BY i.post,i.num""",(user,)).fetchall()
            for post,group in groupby(retry,key=lambda r:r[0]):
                if marker.exists():
                    phase='paused'
                    return phase
                rows=[row_from(f'WB|{user}|{p}|{m}|{n}|{day}|{ext}|',user,'posts') for p,m,n,day,ext in group]
                for row in rows:
                    register(q,row,archive)
                save_post(q,install,rows,transfer)
        for feed in ('posts','reels'):
            if marker and marker.exists():
                phase='paused'
                return phase
            with closing(q.connect()) as db:
                saved = db.execute('SELECT cursor,done FROM ig_feeds WHERE user=? AND feed=?',(user,feed)).fetchone() if token else None
            if saved and saved[1]:
                continue
            rows = []
            cursor = saved[0] if saved else None
            with closing(listing(install,user,feed,cursor,not token)) as items:
                for row in items:
                    seen = True
                    if marker and marker.exists():
                        phase='paused'
                        return phase
                    if rows and row['post']!=rows[0]['post']:
                        save_post(q,install,rows,transfer)
                        rows=[]
                    register(q,row,archive)
                    # This cursor identifies the current page. Only advance after
                    # the previous rows are durable. Restart may replay this page.
                    if token and row['cursor'] and row['cursor']!=cursor:
                        cursor=row['cursor']
                        with closing(q.connect()) as db, db:
                            db.execute('INSERT OR REPLACE INTO ig_feeds VALUES(?,?,?,0)',(user,feed,cursor))
                    rows.append(row)
            if marker and marker.exists():
                phase='paused'
                return phase
            save_post(q,install,rows,transfer)
            if token:
                with closing(q.connect()) as db, db:
                    db.execute('INSERT OR REPLACE INTO ig_feeds VALUES(?,?,NULL,1)',(user,feed))
        if not seen:
            with closing(q.connect()) as db, db:
                known = db.execute('SELECT 1 FROM ig_items WHERE user=? LIMIT 1',(user,)).fetchone()
                if token and not known:
                    db.execute('DELETE FROM ig_feeds WHERE user=?',(user,))
            if not token or not known:
                raise ValueError('Instagram returned no accessible posts or reels.')
        phase='finished'
        return phase
    finally:
        if token:
            with closing(q.connect()) as db, db:
                db.execute('UPDATE ig_runs SET phase=? WHERE user=? AND token=?',(phase,user,token))
            marker.unlink(missing_ok=True)


def statuses(db):
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='ig_runs'").fetchone():
        return []
    return [dict(url=profile(user),token=token,phase=phase,instagram=True,posts=posts,failed=failed,checked=checked)
            for user,token,phase,posts,failed,checked in db.execute("""SELECT r.user,r.token,r.phase,count(i.media),
            count(CASE WHEN m.status='failed' THEN 1 END),count(CASE WHEN m.status NOT IN ('queued','failed') THEN 1 END)
            FROM ig_runs r LEFT JOIN ig_items i USING(user) LEFT JOIN media m ON m.media_key='instagram'||i.media
            GROUP BY r.user ORDER BY r.rowid DESC""")]


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--state',type=Path,required=True)
    parser.add_argument('--collection',required=True)
    parser.add_argument('--install',type=Path,required=True)
    parser.add_argument('--token',type=lambda s:uuid.UUID(s).hex)
    parser.add_argument('profile')
    args=parser.parse_args()
    user=account(args.profile)
    if not user:
        parser.error('Choose an Instagram profile.')
    with single_worker(args.state):
        queue=DownloadQueue(args.state,args.collection)
        try:
            run(queue,args.install,user,json.load(sys.stdin),args.token)
        except ValueError as error:
            allowed = ('The returned Instagram owner','Instagram returned','Instagram listing stopped',
                       'Instagram transfer stopped','Instagram did not establish')
            detail = str(error) if str(error).startswith(allowed) else 'The Instagram source could not be verified.'
            queue.record_attempt(profile(user),[{'status':'failed','error':detail}])
            sys.exit(1)
