"""Review downloaded videos with missing audio in their original collection."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess

from download_post import NO_AUDIO, stream_parts, validate_media
from download_queue import file_stamp, single_worker, verified_file
import tracking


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
             p.suffix.lower() in {'.mp4','.mkv','.webm','.wmv','.avi','.mov','.m4v','.ts'} and '.fdash-' not in p.name.lower()]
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
            except (ValueError,OSError):
                available = False
            name,post,position = source or (None,None,None)
            items.append(dict(key=key,digest=digest,name=name or key,post=post,position=position,
                              playable=available,eligible=available and reason==NO_AUDIO,
                              reason=reason if available else 'The saved video file could not be verified.'))
        return dict(items=items,total=total,offset=offset)


def accept(queue, selections):
    if not isinstance(selections,list) or not 1<=len(selections)<=24:
        raise ValueError('Select the videos to accept from this page.')
    with closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for selection in selections:
            key,digest = selection['key'],selection['digest']
            row = db.execute('SELECT status,error,digest FROM media WHERE media_key=?',(key,)).fetchone()
            if row==('complete',None,digest):
                continue
            if row!=('review_streams',NO_AUDIO,digest):
                raise ValueError('A selected video changed. Refresh the list.')
            held_path(queue.directory,db,key,digest,check_hash=True)
            db.execute("UPDATE media SET status='complete',error=NULL WHERE media_key=?",(key,))
            tracking.journal().observe(db,'download.accept_silent',key,{'digest':digest,'decision':'accept_silent'})
