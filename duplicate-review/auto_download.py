"""User-started, per-collection sync. First and subsequent passes use the same ID gate."""
from contextlib import ExitStack, closing
from itertools import groupby
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import time
import uuid
from urllib.error import HTTPError

import auto_sources as feeds
import auto_progress as progress
import download_instagram as ig
from download_intake import read_archive
from download_post import validate_media, stop_on_storage_error
from download_queue import DownloadQueue, WorkerBusy, download_session, single_worker, file_stamp, verified_file
from source_relocation import SourceMove, installation
import tracking


def setup(queue):
    import auto_duplicates
    from download_thread import auto_forum_modes
    with closing(queue.connect()) as db, db:
        upgrade=not db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_checkpoints'").fetchone()
        prior_modes={} if db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_forum_modes'").fetchone() else auto_forum_modes(db)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS auto_sources(url TEXT PRIMARY KEY, archives TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS auto_forum_modes(url TEXT PRIMARY KEY, mode TEXT CHECK(mode IN ('photos','both')));
            CREATE TABLE IF NOT EXISTS auto_review(digest TEXT PRIMARY KEY, media_key TEXT, url TEXT, decision TEXT, added TEXT);
            CREATE TABLE IF NOT EXISTS auto_batches(digest TEXT PRIMARY KEY, token TEXT NOT NULL, number INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS auto_batch_run ON auto_batches(token,number);
            CREATE INDEX IF NOT EXISTS auto_batch_number ON auto_batches(number);
            CREATE TABLE IF NOT EXISTS auto_status(id INTEGER PRIMARY KEY, payload TEXT);
            CREATE TABLE IF NOT EXISTS auto_deferred(url TEXT,post TEXT,PRIMARY KEY(url,post));
            CREATE TABLE IF NOT EXISTS auto_checkpoints(url TEXT,mode TEXT,marker TEXT,updated TEXT,PRIMARY KEY(url,mode));
            CREATE TABLE IF NOT EXISTS auto_source_order(url TEXT PRIMARY KEY, posts TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS auto_positions(token TEXT,url TEXT,payload TEXT,PRIMARY KEY(token,url));
        """)
        tracking.journal().install(db,{
            'auto_sources':(['url'],['url','archives'],'download.auto_source'),
            'auto_forum_modes':(['url'],['url','mode'],'download.auto_forum_mode.v1'),
            'auto_source_order':(['url'],['url','posts'],'download.source_order.v1'),
            'auto_checkpoints':(['url','mode'],['url','mode','marker','updated'],'download.auto_checkpoint.v1'),
            'auto_batches':(['digest'],['digest','token','number'],'download.auto_batch.v1'),
            'auto_review':(['digest'],['digest','media_key','url','decision','added'],'download.auto_review')})
        auto_duplicates.install(db)
        if prior_modes:
            db.executemany("INSERT OR IGNORE INTO auto_forum_modes VALUES(?,?)",prior_modes.items())
        # Old inboxes have no reliable run boundaries. Preserve decisions, including
        # pending states referenced by duplicate Undo, and number the backlog once.
        db.execute("""INSERT OR IGNORE INTO auto_batches
                      SELECT digest,'legacy',1 FROM auto_review
                      WHERE decision IN ('pending','checking','duplicate','skipped')
                      AND NOT EXISTS (SELECT 1 FROM auto_batches b WHERE b.digest=auto_review.digest)""")
        if upgrade:
            restore_last_scan(db)


def save(queue,url,archives,remove=False):
    with download_session(queue.directory):
        return _save_source(queue,url,archives,remove)


def _save_source(queue,url,archives,remove):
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
        if remove or not previous or json.loads(previous[0])!=archives:
            db.execute('DELETE FROM auto_checkpoints WHERE url=?',(url,))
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
        photo_ids = {}
        saved_urls={s['url'] for s in sources}
        digest_sources={}
        for entry,key,digest,name,filename in db.execute("""SELECT DISTINCT s.entry_url,m.media_key,m.digest,s.original_name,o.filename
                FROM source_details s JOIN media m USING(media_key) LEFT JOIN objects o USING(digest)
                WHERE m.status IN ('complete','located')"""):
            if entry in saved_urls and any(Path(n).suffix[1:].lower() in feeds.PHOTOS for n in (filename,name) if n):
                photo_ids.setdefault(entry,set()).add(digest or key)
                if digest:
                    digest_sources.setdefault(digest,set()).add(entry)
        for source in sources:
            found=photo_ids.get(source['url'],())
            source['photo_count'] = len(found)
            if len(sources)>1:
                source['shared_files']=sum(len(digest_sources.get(key,()))>1 for key in found)
        last=db.execute('SELECT payload FROM auto_status WHERE id=1').fetchone()
        batch=json.loads(last[0]) if last else None
        # Older batches counted identified images only. Recover failed posts from that same run.
        for row in (batch or {}).get('rows',[]):
            if (row.get('kind')=='SocialMediaGirls' and 'failed_posts' not in row
                    and row.get('phase') in ('Finished','Needs attention')
                    and db.execute("SELECT 1 FROM sqlite_schema WHERE name='thread_runs'").fetchone()):
                saved=db.execute("""SELECT (SELECT count(*) FROM thread_results WHERE url=t.url AND result='failed')
                                    FROM thread_runs t WHERE t.url=? AND t.token=?""",(row['url'],batch['token'])).fetchone()
                if saved:
                    row['failed_posts']=saved[0]
                    if saved[0]:
                        row['phase']='Needs attention'
        counts=dict(db.execute("""SELECT decision,count(*) FROM auto_review r JOIN media m USING(media_key)
                                  WHERE m.status='complete' AND m.digest=r.digest GROUP BY decision"""))
        legacy=not db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_pairs'").fetchone()
        if legacy and counts.get('pending'):
            counts['checking']=counts.pop('pending')
        pairs=0 if legacy else db.execute('SELECT count(*) FROM auto_pairs WHERE decision IS NULL').fetchone()[0]
        undo=bool(db.execute("SELECT 1 FROM sqlite_schema WHERE name='auto_actions'").fetchone()
                  and db.execute("SELECT 1 FROM auto_actions WHERE state IN ('done','moving','restoring') LIMIT 1").fetchone())
        return dict(sources=sources,counts=counts,batch=batch,pairs=pairs,legacy=legacy,undo=undo)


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
    for src in batch['rows']:
        if src['phase']=='Checking':
            progress.timing(src)
    with closing(queue.connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO auto_status VALUES(1,?)',(json.dumps(batch),))


# Checkpoints are only an optimization. All actual files still go through the queue.
def remember(db,url,mode,mark):
    db.execute("""INSERT OR REPLACE INTO auto_checkpoints VALUES(?,?,?,CURRENT_TIMESTAMP)""",
               (url,mode,json.dumps(mark,separators=(',',':'))))


def restore_last_scan(db):
    """Older versions kept only the latest batch. Never guess from an archive alone."""
    last=db.execute('SELECT payload FROM auto_status WHERE id=1').fetchone()
    if not last:
        return
    batch=json.loads(last[0])
    if batch.get('running') or batch.get('paused') or batch.get('error') or batch.get('mode')!='photos':
        return
    for row in batch.get('rows',[]):
        feed={'Instagram':'posts','X':'media'}.get(row['kind'])
        if not feed or row['phase']!='Finished' or row['failed']:
            continue
        items=db.execute("""SELECT o.post_id,o.media_key,m.status FROM occurrences o
            JOIN source_details s USING(post_url,link_position,child_position,media_key)
            JOIN media m USING(media_key) WHERE s.entry_url=? AND o.post_date IS NOT NULL
            ORDER BY o.post_date DESC,o.rowid""",(row['url'],)).fetchall()
        if len(items)!=row['checked']-row['filtered'] or any(s in ('queued','failed') for _,_,s in items):
            continue
        head={}
        for post,key,_ in items:
            if post not in head and len(head)>=48:
                break
            head.setdefault(post,[]).append(key)
        if len(head)>=12:
            remember(db,row['url'],'photos',{feed:head})


def previous_scan(db,url,mode,full):
    if full:
        db.execute('DELETE FROM auto_checkpoints WHERE url=? AND mode=?',(url,mode))
        return {}
    row=db.execute('SELECT marker FROM auto_checkpoints WHERE url=? AND mode=?',(url,mode)).fetchone()
    return json.loads(row[0]) if row else {}


def recent(rows,feed,previous,mark,src,paused):
    """Read whole posts. A pinned item or one large carousel cannot satisfy the overlap."""
    before=previous.get(feed,{})
    order={post:i for i,post in enumerate(before)}
    last=-1
    head=mark.setdefault(feed,{})
    overlap=set()
    limit=32 if feed=='gallery' else 12
    with closing(rows):
        for post,items in groupby(rows,lambda row:None if paused() else row['post']):
            if post is None:
                return
            keys=[]
            for item in items:
                if paused():
                    return
                keys.append(item['key'])
                yield item
            if paused():
                return
            if len(head)<48 or post in head:
                head[post]=keys
            if order.get(post,-1)<=last:
                overlap.clear()
            last=order.get(post,-1)
            if keys and before.get(post)==keys:
                overlap.add(post)
            else:
                overlap.clear()
            if len(overlap)>=limit:
                src['overlap']=src.get('overlap',0)+len(overlap)
                return


def listing(src,install,update,mode,directory,paused,previous,mark,position=None):
    if position is None:
        position={}
    url=src['url']
    if src['kind']=='Instagram':
        for feed in (('posts',) if mode=='photos' else ('posts','reels')):
            if paused():
                return
            if feed=='posts' and position.get('feed')=='reels':
                continue
            src['detail']='Waiting for Instagram to list '+feed
            update()
            rows=progress.social_rows(lambda cursor:ig.discover(install,ig.account(url),feed,cursor,False),
                                      feed,position,src,update)
            yield from recent(rows,feed,previous,mark,src,paused)
    elif src['kind']=='X':
        rows=progress.social_rows(lambda cursor:feeds.x_feed(install,url,cursor) if cursor else feeds.x_feed(install,url),
                                  'media',position,src,update)
        yield from recent(rows,'media',previous,mark,src,paused)
    elif src['kind']=='Picazor':
        from auto_picazor import entries
        src['detail']='Listing Picazor gallery items'
        update()
        yield from recent(entries(install,url),'picazor',previous,mark,src,paused)
    elif src['kind']=='TWPornstars':
        from auto_cyberdrop import entries as gallery, runtime
        if not runtime().is_file():
            from auto_gallery import gallery
        def note(message):
            if src['detail']!=message:
                src['detail']=message
                update()
        first=max(1,position.get('page',1)-1)
        yield from recent(gallery(directory,url,mode,paused,note,first),'gallery',previous,mark,src,paused)
    else:
        page=max(1,position.get('page',previous.get('page',1))-1)
        first=page
        while not paused():
            src['detail']=f'Reading page {page}'
            update()
            try:
                parsed=feeds.board_page(url,page)
            except HTTPError as error:
                if page!=first or page==1 or error.code not in (404,410):
                    raise
                page=first=1
                continue
            if page==first and page>1 and not position.get('page') and not set(previous.get('boundary',[])).intersection(parsed.posts):
                # Deleted or moved pages can shift the end of a thread. Rebuild our place.
                page=first=1
                continue
            progress.page(src,page,getattr(parsed,'total_pages',None) if parsed.next else page,first)
            update()
            mark['boundary']=mark.get('last',parsed.posts)
            mark['last']=parsed.posts
            mark['page']=page
            if not paused():
                position['page']=page
                if page>position.get('last_counted_page',0):
                    src['other_links']+=parsed.unsupported
                    position['last_counted_page']=page
            for row in parsed.rows:
                yield dict(row,page=page,pages=src.get('page_total'))
            if not parsed.next:
                break
            page+=1
            if page>10000:
                raise ValueError('Thread page limit reached.')


def sync(queue,install,src,archives,mode,update,paused,token=''):
    url=src['url']
    queue.auto_source=url
    resume=progress.restore(queue,token,url) if token else {}
    if resume:
        src.update(resume['stats'])
        src.pop('resumed_listing',None)
    elif src['phase'] in ('Checking','Paused'):
        src.update(checked=0,saved=0,known=0,filtered=0,failed=0,silent=0,other_links=0,posts=0,photos=0,videos=0,seconds=0)
        src['restart_note']='Rechecking from the start. Saved files are kept.'
    src.update(since=time.time(),prior_seconds=src.get('seconds',0))
    archive=set()
    for path in archives:
        archive.update(read_archive(path))
    src.update(phase='Checking',detail='Reading posts',archive_ids=len(archive))
    update()
    social=src['kind']=='Instagram'
    if social:
        ig.install_tables(queue)
    position=resume.get('position',{})
    seen=set(resume.get('seen',[]))
    posts=set(resume.get('posts',[]))
    pending=[]
    retries=[]
    for group in resume.get('retries',[]):
        user=ig.account(url)
        retries.append([ig.row_from(f'WB|{user}|{post}|{media}|{num}|{day}|{ext}|',user,feed)
                        for post,media,num,day,ext,feed in group])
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
                result=dict(key=row['key'],position=row['num'])
                try:
                    result['status']=queue.receive(row['key'],lambda folder:feeds.transfer(row,folder,install),validate_media)
                except Exception as exc:
                    stop_on_storage_error(exc)
                    reason=str(exc) if isinstance(exc,feeds.GalleryTransferError) else (f'HTTP {exc.code}' if isinstance(exc,HTTPError) else type(exc).__name__)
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
    with closing(queue.connect()) as db, db:
        previous=previous_scan(db,url,mode,src.get('full_scan',False))
    mark=resume.get('mark',{})
    src['scan']='Quick check' if previous else 'Full scan'
    update()
    def finish_post():
        if position.get('last_post') and not pending:
            posts.add(position['last_post'])
            src['posts']=len(posts)
    def save_position():
        progress.timing(src)
        if token:
            progress.save(queue,token,src,position,seen,posts,mark,retries)
    listed = dict.fromkeys(position.get('source_order',[]))
    position['source_order'] = list(listed)
    checkpoint=time.monotonic()
    try:
        if not position.get('listing_done'):
            with closing(listing(src,install,update,mode,queue.directory,paused,previous,mark,position)) as rows:
                for row in rows:
                    if paused():
                        return
                    if pending and (pending[0]['post']!=row['post'] or len(pending)>=12):
                        flush()
                    if paused():
                        return
                    if social:
                        src['detail']='Checking Instagram '+row.get('feed','posts')
                    if position.get('last_post')!=row['post']:
                        finish_post()
                        if not pending and time.monotonic()-checkpoint>=20:
                            save_position()
                            checkpoint=time.monotonic()
                    position['last_post']=row['post']
                    progress.observe(src,row,previous,mark,position)
                    if row.get('feed')!='reels' and row['post'] not in listed:
                        listed[row['post']]=None
                        position['source_order'].append(row['post'])
                    key=row['key']
                    if key in seen and src['kind'] not in ('FamousBoard','TWPornstars'):
                        continue
                    repeated=key in seen
                    seen.add(key)
                    src['checked']+=int(not repeated)
                    if not repeated:
                        media='photos' if row['ext'] in feeds.PHOTOS else 'videos'
                        src[media]=src.get(media,0)+1
                    if mode=='photos' and row['ext'] not in feeds.PHOTOS:
                        src['filtered']+=int(not repeated)
                    else:
                        with closing(queue.connect()) as db, db:
                            old=db.execute('SELECT status FROM media WHERE media_key=?',(key,)).fetchone()
                            initial='archive_review' if (key in archive or row.get('archive_key') in archive) and (not old or old[0] in ('queued','failed')) else 'queued'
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
                    if src['checked']==1 or src['checked']%10==0:
                        update()
            flush()
            if paused():
                return
            finish_post()
            position['listing_done']=True
        while retries and not paused():
            src['retrying']=True
            pending.extend(retries[0])
            flush(retrying=True)
            if not pending:
                retries.pop(0)
    finally:
        if paused():
            # A pause can happen between two carousel photos, before the post transfers.
            if not src.get('retrying'):
                if pending:
                    position.pop('last_post',None)
                for row in pending:
                    seen.discard(row['key'])
                    src['checked']-=1
                    src['photos' if row['ext'] in feeds.PHOTOS else 'videos']-=1
            if not pending:
                finish_post()
            save_position()
        src.pop('retrying',None)
    if not seen and src['kind']!='FamousBoard' and not paused():
        raise ValueError('No verified posts returned. Check the saved session.')
    if paused():
        return
    if listed and src['kind'] in ('Picazor','TWPornstars','X','Instagram'):
        with closing(queue.connect()) as db, db:
            old=db.execute('SELECT posts FROM auto_source_order WHERE url=?',(url,)).fetchone()
            sequence=list(listed)+[post for post in (json.loads(old[0]) if old else []) if post not in listed]
            db.execute('INSERT OR REPLACE INTO auto_source_order VALUES(?,?)',(url,json.dumps(sequence)))
    if not src['failed'] and mark:
        with closing(queue.connect()) as db, db:
            remember(db,url,mode,mark)
    if 'from_page' in src and 'page' in mark:
        detail=(f"Pages {src['from_page']}–{mark['page']}" if src['from_page']!=mark['page'] else f"Page {mark['page']}")
    elif src.get('overlap'):
        detail=f"Reached {src['overlap']} familiar posts"
    else:
        detail='Reached end of feed'
    progress.timing(src)
    src.pop('eta',None)
    src.update(phase='Finished' if not src['failed'] else 'Needs attention',detail=detail)


def forum(queue,install,src,archives,mode,update,token,collection,current,continuing=False):
    from download_pilot import DownloadPilot
    from download_intake import archive_preview
    from download_thread import thread_status
    from archive_post_review import apply_decisions
    src.update(phase='Checking',detail='Checking archive and thread',since=time.time(),prior_seconds=src.get('seconds',0),
               scan='Full scan' if src.get('full_scan') else 'Automatic')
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
        db.execute("INSERT OR REPLACE INTO auto_forum_modes VALUES(?,?)",(src['url'],mode))
        before=db.execute('SELECT count(*) FROM auto_review WHERE url=?',(src['url'],)).fetchone()[0]
    args=[str(install/'.gallery-dl-patched'/'Scripts'/'python.exe'),'-B',str(Path(__file__).with_name('download_post.py')),
          '--state',str(queue.directory),'--collection',collection,'--cookies',str(install/'cookies.txt'),
          '--preview-stdin','--auto-mode',mode,'--thread-token',token,src['url']]
    if src.get('full_scan') and not continuing:
        args.append('--full-scan')
    if src.get('retry_failed'):
        args.append('--retry-failed')
    result=subprocess.run(args,input=json.dumps(states),text=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode == WorkerBusy.exit_code:
        raise WorkerBusy('Another worker is using this collection.')
    with closing(queue.connect()) as db:
        src['saved']+=db.execute('SELECT count(*) FROM auto_review WHERE url=?',(src['url'],)).fetchone()[0]-before
        for row in thread_status(db):
            if row['url']==src['url']:
                src.update(checked=row['images']['found'],detail=f"{row['posts']} posts indexed",
                           page=row['page'],page_total=row.get('page_total'),from_page=row.get('from_page') or 1,
                           failed=row['images']['attention'],failed_posts=row['failed'])
                progress.timing(src)
                if row['phase']=='paused':
                    return
    if result.returncode:
        raise ValueError('Forum stopped. Check the session and download failure report.')
    src.update(phase='Needs attention' if src['failed'] or src.get('failed_posts') else 'Finished')


def start(pilot,current,collection,body):
    directory=pilot.directory(collection)
    resume=body.get('resume')
    retry='retry' in body
    mode='photos' if resume or retry else body.get('mode')
    if mode not in ('photos','both'):
        raise ValueError('Choose photos or photos and videos.')
    check_only=body.get('check_only') is True and not resume
    if resume and (not isinstance(resume,str) or not re.fullmatch('[0-9a-f]{32}',resume)):
        raise ValueError('Refresh Downloads to resume the last run.')
    token=resume or uuid.uuid4().hex
    with pilot.lock, ExitStack() as pending:
        if pilot.active:
            raise ValueError('A download is already running.')
        pending.enter_context(download_session(directory,token))
        state=status(directory)
        sources=state.get('sources',[])
        previous=state.get('batch') or {}
        if not resume and (previous.get('paused') or previous.get('running')):
            if check_only or not previous.get('token') or body.get('replace')!=previous['token']:
                raise ValueError('A saved download is waiting. Refresh Downloads to resume or confirm a new check.')
        elif not resume and body.get('replace'):
            raise ValueError('The saved download changed. Refresh Downloads before starting a new check.')
        if retry:
            # Bind Retry to the displayed batch. Ignore changed source checkboxes and media pickers.
            if (resume or check_only or body.get('full_scan') or not body['retry'] or previous.get('mode') not in ('photos','both')
                    or previous.get('token')!=body['retry'] or previous.get('paused') or previous.get('running')):
                raise ValueError('Refresh Downloads to retry the affected sources.')
            mode=previous['mode']
            affected={r['url'] for r in previous['rows'] if r['phase']=='Stopped'
                      or r['phase']=='Needs attention' and r.get('failed_posts',1)}
            selected=[s for s in sources if s['url'] in affected]
            if not selected or len(selected)!=len(affected):
                raise ValueError('The affected sources changed. Refresh Downloads before retrying.')
        elif resume:
            if previous.get('token')!=resume or not (previous.get('paused') or previous.get('running')):
                raise ValueError('Refresh Downloads to resume the last run.')
            mode=previous['mode']
            check_only=previous.get('check_only',False)
            saved={s['url']:s for s in sources}
            remaining=[r for r in previous['rows'] if r['phase'] in ('Checking','Paused','Waiting')]
            if not check_only and any(r['url'] not in saved for r in remaining):
                raise ValueError('Restore the missing source or start a new download.')
            selected=[] if check_only else [saved[r['url']] for r in remaining]
        elif check_only:
            selected=[]
        elif 'urls' in body:
            urls=body['urls']
            if (not isinstance(urls,list) or not urls or not all(isinstance(u,str) for u in urls)
                    or not set(urls).issubset({s['url'] for s in sources})):
                raise ValueError('Choose at least one saved source from this collection.')
            selected=[s for s in sources if s['url'] in urls]
        else:
            selected=[s for s in sources if body.get('url') in ('all',s['url'])]
        if not selected and not check_only and not resume:
            raise ValueError('Save a source first.')
        install=installation(SourceMove.read(pilot.state)) if selected else None
        queue=DownloadQueue(directory,collection)
        setup(queue)
        queue.auto_token=token
        marker=directory/('pause-'+token)
        if resume:
            marker.unlink(missing_ok=True)
        else:
            with closing(queue.connect()) as db,db:
                db.execute('DELETE FROM auto_positions')
        recheck=previous.get('recheck_saved',False) if resume else check_only and body.get('recheck_saved') is True
        batch=dict(mode=mode,token=token,check_only=check_only,recheck_saved=recheck,running=True,rows=[
            dict(url=s['url'],kind=s['kind'],phase='Waiting',detail='',full_scan=body.get('full_scan') is True,
                 saved=0,checked=0,known=0,filtered=0,
                 failed=0,silent=0,other_links=0) for s in selected])
        if retry:
            for row in batch['rows']:
                if row['kind']=='SocialMediaGirls':
                    row['retry_failed']=True
        if resume or check_only:
            batch['rows']=previous.get('rows',[])
            batch['mode']=previous.get('mode',mode)
        todo=remaining if resume else batch['rows']
        def update():
            persist(queue,batch)
        update()
        pilot.active=collection
        pilot.token=token
        pilot.message[collection]='Auto-download is checking saved sources.'
        session=pending.pop_all()
    def work():
        interrupted=False
        try:
            with single_worker(directory):
                keepers={}
                for item in (current.get('source_catalog') or {}).values():
                    if not item.get('quarantine_only'):
                        keepers[item['path']]=item['sha']
                        keepers.update({c['path']:c['sha'] for c in item.get('copies',[]) if not c['quarantine']})
                queue.index_keepers((d,p) for p,d in keepers.items())
            for src,config in zip(todo,selected):
                if marker.exists():
                    break
                continuing=bool(resume and src['phase'] in ('Checking','Paused'))
                try:
                    if src['kind']=='SocialMediaGirls':
                        forum(queue,install,src,config['archives'],mode,update,token,collection,current,continuing)
                    else:
                        with single_worker(directory):
                            sync(queue,install,src,config['archives'],mode,update,marker.exists,token)
                except WorkerBusy:
                    raise
                except Exception as exc:
                    stop_on_storage_error(exc)
                    issue='Source stopped unexpectedly ('+type(exc).__name__+'). Check the session or connection.'
                    if isinstance(exc,HTTPError):
                        issue=f'HTTP {exc.code} reading source.'
                    elif isinstance(exc,FileNotFoundError):
                        issue='Missing archive or downloader. Check saved paths.'
                    elif isinstance(exc,ValueError):
                        issue=str(exc)[:160]
                    src.update(phase='Stopped',detail=issue)
                if marker.exists() and src['phase'] not in ('Finished','Needs attention'):
                    src.update(phase='Paused',detail='Position saved')
                update()
            if not marker.exists():
                import auto_duplicates
                def screen_progress(message):
                    batch['screen']=message
                    update()
                with single_worker(directory):
                    try:
                        auto_duplicates.scan(queue,current,getattr(pilot,'engine',None),screen_progress,marker.exists)
                        if not marker.exists() and getattr(pilot,'organizer',None) is not None:
                            auto_duplicates.recheck_saved(queue,current,pilot.organizer,screen_progress,marker.exists,force=recheck)
                        if 'screen' in batch:
                            batch['screen']='Paused' if marker.exists() else 'Complete'
                    except Exception as exc:
                        stop_on_storage_error(exc)
                        batch['screen']='Incomplete'
                        batch['screen_error']=str(exc)[:170] if isinstance(exc,ValueError) else 'Check the collection and Library connection. '+type(exc).__name__
        except WorkerBusy:
            interrupted=True
            batch['error']='Another worker is using this collection. Resume when it finishes.'
        except Exception as exc:
            interrupted=True
            batch['error']='Download stopped. Check storage and other active downloads. '+type(exc).__name__
        finally:
            batch.update(running=False,paused=interrupted or marker.exists())
            update()
            if not batch['paused']:
                with closing(queue.connect()) as db,db:
                    db.execute('DELETE FROM auto_positions WHERE token=?',(token,))
            marker.unlink(missing_ok=True)
    pilot.launch(collection,session,work)
    return pilot.status(collection)
