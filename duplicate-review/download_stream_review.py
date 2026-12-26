"""Review downloaded videos with missing audio in their original collection."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid

import download_instagram as instagram
from download_failures import failure_fields
from download_intake import STREAM_PART
from download_post import INCOMPLETE_VIDEO, NO_AUDIO, SEPARATE_AUDIO, stream_parts, validate_media
from download_queue import PreparedVideo, file_stamp, reviewed_move, single_worker, verified_file
import tracking


STALE = 'This video or its source evidence changed. Refresh the list.'
VERIFIED = ('verified_audio','verified_silent')
MESSAGES = {
    'verified_audio':'The source returned the identical video with audio. Review it before accepting.',
    'verified_silent':'The source returned the identical video without audio. Accept only if intentionally silent.',
    'different':'The source returned different bytes. Both copies were kept. The original is still held.',
    'started':'A verification was started. No completed result is available.',
    'failed':'Verification failed or returned other streams. The original is still held.',
}


def held_path(directory, db, key, digest, *, check_hash=False):
    row = db.execute("""SELECT m.size,o.filename,s.external_path,s.stamp FROM media m
        JOIN objects o ON o.digest=m.digest JOIN object_sites s ON s.digest=m.digest
        WHERE m.media_key=? AND m.digest=? AND m.status='review_streams'""",(key,digest)).fetchone()
    if not row or not re.fullmatch(r'[0-9a-f]{64}',digest) or not re.fullmatch(digest+r'\.(mp4|mkv|wmv|avi|ts)',row[1]):
        raise ValueError('This video is no longer available for review.')
    size,name,external,stamp = row
    path = Path(external) if external else directory/'files'/name
    if not path.is_file() or path.resolve()!=path:
        raise ValueError('The held video moved. Refresh the list.')
    if (check_hash or file_stamp(path)!=stamp) and not verified_file(path,digest,size):
        raise ValueError('The held video changed. Refresh the list.')
    return path


def index_legacy(queue,key):
    tag = hashlib.sha256(key.encode()).hexdigest()[:16]
    # Older releases left a per-ID scratch directory, without a file receipt.
    # Multiple attempts cannot establish which version the original hold used.
    files = [p for folder in queue.directory.glob('incoming-'+tag+'-*') if folder.resolve()==folder
             for p in folder.iterdir() if p.is_file() and p.resolve()==p and
             p.suffix.lower() in {'.mp4','.mkv','.webm','.wmv','.avi','.mov','.m4v','.ts'} and not STREAM_PART.search(p.name)]
    if len(files)!=1:
        return
    def copy_to_stage(stage):
        for source in [files[0],*stream_parts(files[0])]:
            if source.resolve()!=source or not source.is_file():
                raise ValueError('A saved component moved.')
            dest=stage/source.name
            try:
                os.link(source,dest)
            except OSError:
                shutil.copyfile(source,dest)
        return stage/files[0].name
    def validate(path):
        result = validate_media(path)
        if isinstance(result,str) and result not in ('.mkv','.mp4','.wmv','.avi','.ts'):
            raise ValueError('The saved file is not a video.')
        return result
    queue.receive(key,copy_to_stage,validate,legacy_hold=True)


def _source(db,directory,key,digest):
    """One unambiguous managed member with this release's exact transfer receipt."""
    if not isinstance(key,str) or not re.fullmatch(r'instagram\d{5,25}',key):
        return
    state = db.execute('SELECT media_key,status,error FROM media WHERE digest=?',(digest,)).fetchall()
    if len(state)!=1 or state[0][:2]!=(key,'review_streams') or state[0][2] not in (INCOMPLETE_VIDEO,SEPARATE_AUDIO):
        return
    reason = state[0][2]
    tables={name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    if 'ig_items' not in tables:
        return
    rows=db.execute('SELECT user,post,media,num,day,ext FROM ig_items WHERE media=?',(key[9:],)).fetchall()
    if len(rows)!=1:
        return
    user,post,media,num,day,ext=rows[0]
    if not isinstance(user,str) or instagram.account(instagram.profile(user))!=user or ext not in instagram.VIDEO_EXTENSIONS:
        return
    try:
        row=instagram.row_from(f'WB|{user}|{post}|{media}|{num}|{day}|{ext}|',user,'posts')
    except ValueError:
        return
    source=instagram.profile(user)
    name=f'{media}_{num}.{ext}'
    occurrences=db.execute("""SELECT post_url,post_id,post_date,link_position,child_position,source_url
                              FROM occurrences WHERE media_key=?""",(key,)).fetchall()
    details=db.execute("""SELECT post_url,link_position,child_position,original_name,entry_url
                          FROM source_details WHERE media_key=?""",(key,)).fetchall()
    if occurrences!=[(row['url'],post,day,num,'[]',row['url'])] or details!=[(row['url'],num,'[]',name,source)]:
        return
    # Exclude saved, shared, moved, superseded, archived and previously reviewed copies.
    if db.execute("""SELECT 1 FROM object_sites WHERE digest=? AND external_path IS NOT NULL
                     UNION ALL SELECT 1 FROM keeper_index WHERE digest=?
                     UNION ALL SELECT 1 FROM recovery_exclusions WHERE media_key=? AND excluded=1
                     UNION ALL SELECT 1 FROM archive_locations WHERE media_key=? OR digest=?
                     UNION ALL SELECT 1 FROM archive_confirmations WHERE media_key=? OR digest=?""",
                  (digest,digest,key,key,digest,key,digest)).fetchone():
        return
    for table,condition in [('auto_quarantine','digest=?1'),('auto_keeps','digest=?1'),
                            ('auto_pairs','a=?1 OR b=?1'),('discard_upgrades','original=?1 OR preferred=?1'),
                            ('source_replacements','original=?1 OR preferred=?1')]:
        if table in tables and db.execute(f'SELECT 1 FROM {table} WHERE {condition}',(digest,)).fetchone():
            return
    if 'auto_review' in tables:
        decisions=db.execute("SELECT media_key,url,decision,digest FROM auto_review WHERE media_key=? OR digest=?",
                             (key,digest)).fetchall()
        if decisions and decisions!=[(key,source,'pending',digest)]:
            return
        if decisions and 'auto_sources' in tables and not db.execute('SELECT 1 FROM auto_sources WHERE url=?',(source,)).fetchone():
            return
    path=held_path(directory,db,key,digest)
    if path.parent!=directory/'files' or reviewed_move(directory,path,digest):
        return
    receipt=instagram.video_receipt(row,digest,reason)
    events=db.execute("""SELECT a.id,json_extract(j.value,'$.video_receipt'),json_extract(j.value,'$.video_retry'),
        json_extract(j.value,'$.scratch')
        FROM attempts a,json_each(a.outcomes) j WHERE a.post_url=? AND json_extract(j.value,'$.key')=?
        AND json_extract(j.value,'$.status')='review_streams' AND json_extract(j.value,'$.video_receipt') IS NOT NULL
        ORDER BY a.id""",(row['url'],key)).fetchall()
    if not events or events[0][2] is not None or any(r[1]!=receipt for r in events):
        return
    for previous,current in zip(events,events[1:]):
        # A second start may follow an interrupted worker. A final receipt must belong
        # to the preceding start. Ambiguous or duplicated receipts never clear a hold.
        if (current[2] not in MESSAGES or previous[2] in VERIFIED or current[0]==previous[0]
                or not isinstance(current[3],str) or not re.fullmatch(r'video-check-[0-9a-f]{32}',current[3])
                or current[2]!='started' and previous[2:]!=('started',current[3])):
            return
    latest,_,result,_=events[-1]
    token=hashlib.sha256(f'{directory}|{receipt}|{latest}'.encode()).hexdigest()
    return row,receipt,token,result


def retry_plan(queue,selection):
    """The client chooses an existing receipt. All provider details come from the queue."""
    if not isinstance(selection,dict) or not all(isinstance(selection.get(k),str) for k in ('key','digest','retryToken')):
        raise ValueError(STALE)
    key,digest=selection['key'],selection['digest']
    with closing(queue.connect()) as db:
        db.execute('BEGIN')
        evidence=_source(db,queue.directory,key,digest)
    if not evidence or evidence[2]!=selection['retryToken'] or evidence[3] in VERIFIED:
        raise ValueError(STALE)
    item=dict(key=key,digest=digest,retryToken=evidence[2])
    return dict(type='video-retry',source=instagram.profile(evidence[0]['user']),items=[item])


def _verify_retry(stage,install,row,digest,size,transfer):
    if not transfer(install,stage,[row]):
        return 'failed'
    path=stage/f"{row['media']}_{row['num']}.{row['ext']}"
    if list(stage.iterdir())!=[path] or not path.is_file() or path.resolve()!=path:
        return 'failed'
    if not verified_file(path,digest,size):
        return 'different'
    result=validate_media(path,check_parts=False)
    if isinstance(result,PreparedVideo) and result.review==NO_AUDIO:
        verdict='verified_silent'
    elif isinstance(result,str) and result in ('.mp4','.mkv','.wmv','.avi','.ts'):
        verdict='verified_audio'
    else:
        return 'failed'
    # A retry is rare. Verify the entire returned stream, not just its first frame.
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file,pipe',
                    '-format_whitelist','mov,matroska,webm,avi,asf,mpegts','-i',str(path),
                    '-map','0:V:0','-map','0:a?','-f','null','-'],
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=1800)
    return verdict if verified_file(path,digest,size) else 'failed'


def retry(queue,install,plan,transfer):
    """Called under the recovery worker's lock. Never replace bytes or clear a hold."""
    item,=plan['items']
    key,digest=item['key'],item['digest']
    stage=queue.directory/('video-check-'+uuid.uuid4().hex)
    with closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        evidence=_source(db,queue.directory,key,digest)
        if (not evidence or evidence[2]!=item['retryToken'] or evidence[3] in VERIFIED
                or instagram.profile(evidence[0]['user'])!=plan['source']):
            raise ValueError(STALE)
        row,receipt,_,_=evidence
        held=held_path(queue.directory,db,key,digest,check_hash=True)
        size=held.stat().st_size
        # Commit before starting the transfer. A crash leaves a receipt pointing at the retained stage.
        event=dict(key=key,position=row['num'],status='review_streams',stage='Verifying one saved video',
                   video_receipt=receipt,video_retry='started',scratch=stage.name)
        db.execute("INSERT INTO attempts(post_url,outcomes) VALUES(?,?)",(row['url'],json.dumps([event])))
        started=_source(db,queue.directory,key,digest)
        if not started or started[3]!='started':
            raise ValueError(STALE)
    try:
        stage.mkdir()
        if stage.resolve()!=stage:
            raise ValueError(STALE)
        result=_verify_retry(stage,install,row,digest,size,transfer)
    except (ValueError,OSError,subprocess.SubprocessError) as error:
        result='failed'
        event.update(error=type(error).__name__,**failure_fields(error))
    with closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if _source(db,queue.directory,key,digest)!=started:
            raise ValueError(STALE)
        held_path(queue.directory,db,key,digest,check_hash=True)
        event['video_retry']=result
        db.execute("INSERT INTO attempts(post_url,outcomes) VALUES(?,?)",(row['url'],json.dumps([event])))
    if result in VERIFIED:
        # Only the redundant verified retry file can be removed. Never touch partial or different data.
        duplicate=stage/f"{row['media']}_{row['num']}.{row['ext']}"
        if verified_file(duplicate,digest,size):
            duplicate.unlink()
    if stage.is_dir() and stage.resolve()==stage and not any(stage.iterdir()):
        stage.rmdir()
    return result in VERIFIED


def listing(queue, offset=0):
    offset = max(0,int(offset))
    with closing(queue.connect()) as db:
        ids = db.execute("""SELECT media_key FROM media WHERE status='review_streams'
            ORDER BY rowid LIMIT 24 OFFSET ?""",(offset,)).fetchall()
        legacy = [key for key, in ids if db.execute('SELECT digest FROM media WHERE media_key=?',(key,)).fetchone()==(None,)]
    if legacy:
        try:
            with single_worker(queue.directory):
                for key in legacy:
                    try:
                        index_legacy(queue,key)
                    except (ValueError,OSError,subprocess.SubprocessError):
                        continue
        except (ValueError,OSError):
            pass
    with closing(queue.connect()) as db:
        db.execute('BEGIN')
        total, = db.execute("SELECT COUNT(*) FROM media WHERE status='review_streams'").fetchone()
        offset = min(offset,max(0,(total-1)//24*24))
        items = []
        for key,digest,reason in db.execute("""SELECT media_key,digest,error FROM media
                WHERE status='review_streams' ORDER BY rowid LIMIT 24 OFFSET ?""",(offset,)):
            source = db.execute("""SELECT s.original_name,o.post_url,o.link_position FROM occurrences o
                LEFT JOIN source_details s USING(post_url,link_position,child_position,media_key)
                WHERE media_key=? ORDER BY o.rowid LIMIT 1""",(key,)).fetchone()
            try:
                available = bool(digest and held_path(queue.directory,db,key,digest))
                evidence=_source(db,queue.directory,key,digest) if available and reason in (INCOMPLETE_VIDEO,SEPARATE_AUDIO) else None
            except (ValueError,OSError):
                available = False
                evidence = None
            name,post,position = source or (None,None,None)
            result=evidence[3] if evidence else None
            retryable=bool(evidence and result not in VERIFIED)
            items.append(dict(key=key,digest=digest,name=name or key,post=post,position=position,
                              retryable=retryable,retryToken=evidence[2] if retryable else None,
                              verifiedRetry=result in VERIFIED,hasAudio=result=='verified_audio',
                              playable=available,eligible=available and (reason==NO_AUDIO or result in VERIFIED),
                              reason=MESSAGES.get(result,reason) if available else 'The saved video file could not be verified.'))
        return dict(items=items,total=total,offset=offset)


def accept(queue, selections):
    if not isinstance(selections,list) or not 1<=len(selections)<=24:
        raise ValueError('Select the videos to accept from this page.')
    with closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for selection in selections:
            if not isinstance(selection,dict) or not all(isinstance(selection.get(k),str) for k in ('key','digest')):
                raise ValueError(STALE)
            key,digest = selection['key'],selection['digest']
            row = db.execute('SELECT status,error,digest FROM media WHERE media_key=?',(key,)).fetchone()
            if row==('complete',None,digest):
                continue
            action='accept_silent'
            if row!=('review_streams',NO_AUDIO,digest):
                evidence=_source(db,queue.directory,key,digest)
                if (not evidence or evidence[3] not in VERIFIED or selection.get('verifiedRetry') is not True
                        or selection.get('hasAudio') is not (evidence[3]=='verified_audio')):
                    raise ValueError(STALE)
                action='accept_verified_video' if selection['hasAudio'] else 'accept_verified_silent'
            elif selection.get('verifiedRetry') or selection.get('hasAudio'):
                raise ValueError(STALE)
            held_path(queue.directory,db,key,digest,check_hash=True)
            db.execute("UPDATE media SET status='complete',error=NULL WHERE media_key=?",(key,))
            tracking.journal().observe(db,'download.'+action,key,{'digest':digest,'decision':action})
