"""User-started, per-collection sync. First and subsequent passes use the same ID gate."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import uuid
from urllib.error import HTTPError

import auto_sources as feeds
import download_instagram as ig
from download_intake import read_archive
from download_post import validate_media, stop_on_storage_error
from download_queue import DownloadQueue, single_worker, file_stamp, verified_file
from source_relocation import SourceMove, installation
import tracking


def setup(queue):
    with closing(queue.connect()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS auto_sources(url TEXT PRIMARY KEY, archives TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS auto_review(digest TEXT PRIMARY KEY, media_key TEXT, url TEXT, decision TEXT, added TEXT);
            CREATE TABLE IF NOT EXISTS auto_status(id INTEGER PRIMARY KEY, payload TEXT);
            CREATE TABLE IF NOT EXISTS auto_deferred(url TEXT,post TEXT,PRIMARY KEY(url,post));
        """)
        tracking.journal().install(db,{
            'auto_sources':(['url'],['url','archives'],'download.auto_source'),
            'auto_review':(['digest'],['digest','media_key','url','decision','added'],'download.auto_review')})


def save(queue,url,archives,remove=False):
    _,url=feeds.source(url)
    if not remove:
        if not isinstance(archives,list) or len(archives)>500 or not all(isinstance(p,str) for p in archives):
            raise ValueError('Choose the historical archives for this source.')
        archives=list(dict.fromkeys(str(Path(p).resolve(strict=True)) for p in archives))
        for path in archives:
            read_archive(path)
    setup(queue)
    with closing(queue.connect()) as db, db:
        previous=db.execute('SELECT archives FROM auto_sources WHERE url=?',(url,)).fetchone()
        if previous and not remove and not archives and json.loads(previous[0]):
            raise ValueError('This source already has download history. Edit its archives or remove the source first.')
        if remove:
            db.execute('DELETE FROM auto_sources WHERE url=?',(url,))
        else:
            db.execute('INSERT OR REPLACE INTO auto_sources VALUES(?,?)',(url,json.dumps(archives)))


def status(directory):
    path=directory/'downloads.sqlite3'
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_sources'").fetchone():
            return {}
        sources=[dict(url=url,kind=feeds.source(url)[0],archives=json.loads(raw))
                 for url,raw in db.execute('SELECT * FROM auto_sources ORDER BY rowid')]
        last=db.execute('SELECT payload FROM auto_status WHERE id=1').fetchone()
        counts=dict(db.execute("""SELECT decision,count(*) FROM auto_review r JOIN media m USING(media_key)
                                  WHERE m.status='complete' AND m.digest=r.digest GROUP BY decision"""))
        return dict(sources=sources,counts=counts,batch=json.loads(last[0]) if last else None)


def preview_path(directory,db,digest):
    row=db.execute("""SELECT b.filename,s.stamp,m.size FROM auto_review r JOIN objects b USING(digest)
        JOIN object_sites s USING(digest) JOIN media m ON m.media_key=r.media_key AND m.digest=r.digest
        WHERE r.digest=? AND m.status='complete' AND s.external_path IS NULL""",(digest,)).fetchone()
    if not row or not re.fullmatch(r'[a-f0-9]{64}',digest) or not re.fullmatch(digest+r'\.[a-z0-9]{1,8}',row[0]):
        raise ValueError('Refresh Auto-download review.')
    path=directory/'files'/row[0]
    if path.resolve()!=path or (file_stamp(path)!=row[1] and not verified_file(path,digest,row[2])):
        raise ValueError('The downloaded file changed. Refresh Auto-download review.')
    return path


def review(queue,body):
    setup(queue)
    decision=body.get('decision')
    tab=body.get('tab','pending')
    offset=max(0,int(body.get('offset',0)))
    if tab not in ('pending','skipped'):
        raise ValueError('Choose a review list.')
    with closing(queue.connect()) as db, db:
        if decision:
            ids=body.get('ids')
            if decision not in ('accepted','skipped','pending') or not isinstance(ids,list) or not 1<=len(ids)<=48:
                raise ValueError('Select up to 48 downloads.')
            for digest in ids:
                if decision=='accepted':
                    preview_path(queue.directory,db,digest)
                if not db.execute('UPDATE auto_review SET decision=? WHERE digest=? AND decision=?',
                                  (decision,digest,tab)).rowcount:
                    raise ValueError('This list changed. Refresh Auto-download review.')
        rows=[]
        for digest,url,filename,post,day,num in db.execute("""SELECT r.digest,r.url,b.filename,o.post_id,o.post_date,o.link_position
            FROM auto_review r JOIN objects b USING(digest) JOIN media m ON m.media_key=r.media_key AND m.digest=r.digest
            JOIN occurrences o ON o.rowid=(SELECT min(rowid) FROM occurrences WHERE media_key=r.media_key)
            WHERE r.decision=? AND m.status='complete' ORDER BY r.rowid LIMIT 49 OFFSET ?""",(tab,offset)):
            rows.append(dict(id=digest,kind=feeds.source(url)[0],post=post,date=day,position=num,
                             video=filename.rsplit('.',1)[-1] in feeds.VIDEOS|{'wmv','ts'}))
        return dict(rows=rows[:48],more=len(rows)>48)


def persist(queue,batch):
    with closing(queue.connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO auto_status VALUES(1,?)',(json.dumps(batch),))


def listing(src,install,update,mode,directory,paused):
    url=src['url']
    if src['kind']=='Instagram':
        for feed in (('posts',) if mode=='photos' else ('posts','reels')):
            src['detail']='Waiting for Instagram to list '+feed
            update()
            yield from ig.discover(install,ig.account(url),feed,None,False)
    elif src['kind']=='X':
        yield from feeds.x_feed(install,url)
    elif src['kind']=='TWPornstars':
        from auto_gallery import gallery
        def note(message):
            if src['detail']!=message:
                src['detail']=message
                update()
        yield from gallery(directory,url,mode,paused,note)
    else:
        page=1
        while True:
            src['detail']=f'Reading page {page}'
            update()
            parsed=feeds.board_page(url,page)
            src['other_links']+=parsed.unsupported
            yield from parsed.rows
            if not parsed.next:
                break
            page+=1
            if page>10000:
                raise ValueError('Thread page limit reached.')


def sync(queue,install,src,archives,mode,update,paused):
    url=src['url']
    queue.auto_source=url
    archive=set()
    for path in archives:
        archive.update(read_archive(path))
    src.update(phase='Checking',detail='Reading posts',archive_ids=len(archive))
    update()
    social=src['kind']=='Instagram'
    if social:
        ig.install_tables(queue)
    seen=set()
    pending=[]
    retries=[]
    issues={}
    def flush(retrying=False):
        if not pending or paused():
            return
        listing_detail=src['detail']
        src['detail']=('Retrying post ' if retrying else 'Downloading post ')+pending[0]['post']
        update()
        if social:
            outcomes=ig.save_post(queue,install,pending,ig.transfer_post,continue_on_error=True)
            if retrying:
                src['failed']-=len(pending)
                for item in pending:
                    issues.pop(item['key'],None)
            failed={o['key']:o for o in outcomes if o['status']=='failed'}
            if failed and not retrying:
                retry=[r for r in pending if r['key'] in failed and not failed[r['key']].get('no_retry')]
                if retry:
                    retries.append(retry)
            if failed:
                from download_failures import explain
                for key,item in failed.items():
                    issues[key]=explain(item)[1]+' · '+pending[0]['post']
            if issues:
                src['issue']=next(reversed(issues.values()))
        else:
            outcomes=[]
            for row in pending:
                if paused():
                    break
                result=dict(key=row['key'],position=row['num'])
                try:
                    result['status']=queue.receive(row['key'],lambda folder:feeds.transfer(row,folder),validate_media)
                except Exception as exc:
                    stop_on_storage_error(exc)
                    reason=f'HTTP {exc.code}' if isinstance(exc,HTTPError) else type(exc).__name__
                    result.update(status='failed',error=reason)
                    src['issue']=reason+' · post '+row['post']
                outcomes.append(result)
            queue.record_attempt(pending[0]['url'],outcomes)
        with closing(queue.connect()) as db:
            for result in outcomes:
                if result['status']=='failed':
                    src['failed']+=1
                elif result['status']=='review_streams':
                    src['silent']+=1
                elif db.execute('SELECT 1 FROM auto_review WHERE media_key=?',(result['key'],)).fetchone():
                    src['saved']+=1
                else:
                    src['known']+=1
        pending.clear()
        if social:
            for item in outcomes:
                if item.get('stop_source'):
                    raise ValueError(item['detail'])
            if not src['failed']:
                src.pop('issue',None)
        src['detail']=listing_detail
        update()
    with closing(listing(src,install,update,mode,queue.directory,paused)) as rows:
        for row in rows:
            if paused():
                return
            if social:
                src['detail']='Checking Instagram '+row.get('feed','posts')
            if pending and (pending[0]['post']!=row['post'] or len(pending)>=12):
                flush()
            if paused():
                return
            key=row['key']
            if key in seen and src['kind']!='FamousBoard':
                continue
            repeated=key in seen
            seen.add(key)
            src['checked']+=int(not repeated)
            if mode=='photos' and row['ext'] not in feeds.PHOTOS:
                src['filtered']+=1
            else:
                with closing(queue.connect()) as db, db:
                    old=db.execute('SELECT status FROM media WHERE media_key=?',(key,)).fetchone()
                    initial='archive_review' if key in archive and (not old or old[0] in ('queued','failed')) else 'queued'
                    queue.observe_in(db,key,post_url=row['url'],post_id=row['post'],post_date=row['date'],
                        position=row['num'],child='[]',source_url=row.get('link',row['url']),initial=initial,
                        original_name=row.get('name') or f"{row['media']}_{row['num']}.{row['ext']}",entry_url=url)
                    if social:
                        db.execute('INSERT OR IGNORE INTO ig_items VALUES(?,?,?,?,?,?)',
                            tuple(row[k] for k in ('user','post','media','num','date','ext')))
                    state=queue.stored_in(db,key)
                if repeated:
                    continue
                if state in ('queued','failed'):
                    pending.append(row)
                    if not social:
                        flush()
                else:
                    src['known']+=1
            if src['checked']%10==0:
                update()
    flush()
    # One extra pass over failed items only. Preserve the original attempt in the journal.
    for retry in retries:
        if paused():
            return
        pending.extend(retry)
        flush(retrying=True)
    if not seen and src['kind']!='FamousBoard':
        raise ValueError('No verified posts returned. Check the saved session.')
    src.update(phase='Finished' if not src['failed'] else 'Needs attention',
               detail=src['detail'] if src['kind'] in ('FamousBoard','TWPornstars') else '')


def forum(queue,install,src,archives,mode,update,token,collection,current):
    from download_pilot import DownloadPilot
    from download_intake import archive_preview
    from download_thread import thread_status
    from archive_post_review import apply_decisions
    src.update(phase='Checking',detail='Checking archive and thread')
    update()
    states={}
    if archives:
        roots=current['config']['roots']
        report=archive_preview(roots,archives,queue.directory/'source-preview'/'report.sqlite3')
        if report['issues']:
            raise ValueError('Check folder and archive access before continuing.')
        apply_decisions(queue.directory,tuple(Path(r).absolute() for r in roots),report)
        states,located=DownloadPilot.report_evidence(report)
        with closing(queue.connect()) as db, db:
            db.executemany("INSERT OR REPLACE INTO archive_locations SELECT ?,path,digest FROM keeper_index WHERE path=?",located)
    with closing(queue.connect()) as db, db:
        DownloadPilot.save_resume_archives(db,src['url'],archives)
        before=db.execute('SELECT count(*) FROM auto_review WHERE url=?',(src['url'],)).fetchone()[0]
    args=[str(install/'.gallery-dl-patched'/'Scripts'/'python.exe'),'-B',str(Path(__file__).with_name('download_post.py')),
          '--state',str(queue.directory),'--collection',collection,'--cookies',str(install/'cookies.txt'),
          '--preview-stdin','--auto-mode',mode,'--thread-token',token,src['url']]
    result=subprocess.run(args,input=json.dumps(states),text=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    with closing(queue.connect()) as db:
        src['saved']=db.execute('SELECT count(*) FROM auto_review WHERE url=?',(src['url'],)).fetchone()[0]-before
        for row in thread_status(db):
            if row['url']==src['url']:
                src.update(checked=row['images']['found'],detail=f"Page {row['page']} · {row['posts']} posts",
                           failed=row['images']['attention'])
    if result.returncode:
        raise ValueError('Forum stopped. Check the session and download failure report.')
    src.update(phase='Finished' if not src['failed'] else 'Needs attention')


def start(pilot,current,collection,body):
    directory=pilot.directory(collection)
    mode=body.get('mode')
    if mode not in ('photos','both'):
        raise ValueError('Choose photos or photos and videos.')
    install=installation(SourceMove.read(pilot.state))
    with pilot.lock:
        if pilot.active:
            raise ValueError('A download is already running.')
        sources=status(directory).get('sources',[])
        if 'urls' in body:
            urls=body['urls']
            if (not isinstance(urls,list) or not urls or not all(isinstance(u,str) for u in urls)
                    or not set(urls).issubset({s['url'] for s in sources})):
                raise ValueError('Choose at least one saved source from this collection.')
            selected=[s for s in sources if s['url'] in urls]
        else:
            selected=[s for s in sources if body.get('url') in ('all',s['url'])]
        if not selected:
            raise ValueError('Save a source first.')
        queue=DownloadQueue(directory,collection)
        setup(queue)
        token=uuid.uuid4().hex
        marker=directory/('pause-'+token)
        batch=dict(mode=mode,token=token,running=True,rows=[
            dict(url=s['url'],kind=s['kind'],phase='Waiting',detail='',saved=0,checked=0,known=0,filtered=0,
                 failed=0,silent=0,other_links=0) for s in selected])
        def update():
            persist(queue,batch)
        update()
        pilot.active=collection
        pilot.token=token
        pilot.message[collection]='Auto-download is checking saved sources.'
    def work():
        try:
            with single_worker(directory):
                keepers={}
                for item in (current.get('source_catalog') or {}).values():
                    if not item.get('quarantine_only'):
                        keepers[item['path']]=item['sha']
                        keepers.update({c['path']:c['sha'] for c in item.get('copies',[]) if not c['quarantine']})
                queue.index_keepers((d,p) for p,d in keepers.items())
            for src,config in zip(batch['rows'],selected):
                if marker.exists():
                    break
                try:
                    if src['kind']=='SocialMediaGirls':
                        forum(queue,install,src,config['archives'],mode,update,token,collection,current)
                    else:
                        with single_worker(directory):
                            sync(queue,install,src,config['archives'],mode,update,marker.exists)
                except Exception as exc:
                    stop_on_storage_error(exc)
                    issue='Source unavailable. Check the session or connection.'
                    if isinstance(exc,HTTPError):
                        issue=f'HTTP {exc.code} reading source.'
                    elif isinstance(exc,FileNotFoundError):
                        issue='Missing archive or downloader. Check saved paths.'
                    elif isinstance(exc,ValueError):
                        issue=str(exc)[:160]
                    src.update(phase='Stopped',detail=issue)
                if marker.exists():
                    src.update(phase='Paused',detail='Run again to check remaining items.')
                update()
        except Exception as exc:
            batch['error']='Download stopped. Check storage and other active downloads. '+type(exc).__name__
        finally:
            batch.update(running=False,paused=marker.exists())
            try:
                update()
                marker.unlink(missing_ok=True)
            finally:
                with pilot.lock:
                    pilot.active=pilot.token=None
                    pilot.message[collection]=''
    threading.Thread(target=work,daemon=True).start()
    return pilot.status(collection)
