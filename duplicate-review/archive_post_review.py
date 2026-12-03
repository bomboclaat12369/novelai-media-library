"""Confirm a batch of archive identities without changing the files or the source archives."""
from collections import defaultdict
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import uuid
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError
from imagepond_pacing import ImagePondPacing, PreviewCooldown, imagepond

from archive_post_images import image_kind
from download_queue import DownloadQueue, confirmation_label, confirmed_state, file_stamp


def positions(directory):
    path = directory/'source-preview'/'report.sqlite3'
    result = {}
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='historical_names'").fetchone():
                for post,key,pos in db.execute('SELECT post,id,position FROM historical_names'):
                    order = tuple(int(i) for i in pos.split('.') if i.isdigit())
                    if order and ((post,key) not in result or result[post,key] > order):
                        result[post,key] = order
    return result


def available_path(copy, roots):
    path = Path(copy['path'])
    if (not any(path.is_relative_to(root) for root in roots) or path.resolve() != path
            or not path.is_file() or not path.stat().st_size):
        raise ValueError('A candidate changed or moved. Preview the archive again.')
    if path.stat().st_size != copy['bytes'] or file_stamp(path) != copy['stamp']:
        raise ValueError('A candidate changed after the scan. Preview the archive again.')
    return path


def apply_decisions(directory, roots, report):
    database = directory/'downloads.sqlite3'
    if not database.is_file():
        return
    rows = {r['key']:r for r in report['rows']}
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='archive_confirmations'").fetchone():
            return
        for key,post,name,digest,size,stamp,held,position,evidence in db.execute(
                'SELECT media_key,post,path,digest,size,stamp,quarantined,position,evidence FROM archive_confirmations'):
            row = rows.get(key)
            if row is None:
                continue
            path = Path(name)
            inside = any(path.is_relative_to(root) for root in roots)
            status = confirmed_state(directory,(name,digest,size,stamp,held)) if inside or held else 'recovery'
            if status == 'recovery':
                status = 'unlocated'
            report['counts'][row['status']] -= 1
            report['counts'][status] += 1
            row.update(status=status,copies=[dict(path=name,post=post,bytes=size,position=position,
                evidence=confirmation_label(evidence),quarantined=status=='quarantined')] if status!='unlocated' else [])
            if status!='unlocated':
                row.pop('candidates',None)
            elif row.get('candidates'):
                report['counts'][status] -= 1
                report['counts']['ambiguous'] += 1
                row['status'] = 'ambiguous'


class ArchivePostReview:
    def __init__(self, job, roots, directory, report, install=None):
        from source_relocation import installation
        self.install = install or installation(None)
        self.job = job
        self.roots = tuple(Path(root).absolute() for root in roots)
        self.directory = directory
        self.token = uuid.uuid4().hex
        self.posts = defaultdict(dict)
        self.sources = {}
        self.opened_digests = {}
        order = positions(directory)
        for row in report['rows']:
            for candidate in row.get('candidates',()):
                post = candidate['post']
                if not post or not re.fullmatch(r'\d+',post):
                    continue
                item = self.posts[post].setdefault(row['key'],dict(order=order.get((post,row['key']),()),copies=[]))
                copy = dict(candidate)
                try:
                    copy['stamp'] = file_stamp(Path(copy['path']))
                    available_path(copy,self.roots)
                except (OSError,ValueError):
                    continue
                item['copies'].append(copy)
        self.posts = {p:{k:i for k,i in rows.items() if i['copies']} for p,rows in self.posts.items()}
        self.posts = {p:rows for p,rows in self.posts.items() if rows}

    def groups(self):
        return [{'post':p,'count':len(rows)} for p,rows in self.posts.items()]

    def open(self, post):
        rows = dict(self.posts[post])
        note = ''
        if post not in self.sources:
            python = self.install/'.gallery-dl-patched/Scripts/python.exe'
            try:
                proc = subprocess.run([str(python),'-B',str(Path(__file__).with_name('archive_post_images.py')),post,str(self.install/'cookies.txt')],
                    capture_output=True,timeout=22,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                self.sources[post] = json.loads(proc.stdout)
            except (OSError,subprocess.SubprocessError,ValueError):
                note = 'Source previews are unavailable. You can still open the original post.'
        sources = self.sources.get(post,{})
        choices = []
        for key,item in rows.items():
            ref = sources.get(key,{})
            order = item['order'] or ((ref['order'],) if ref else ())
            choices.append(dict(key=key,order=order,source=ref.get('kind'),copies=item['copies']))
            for copy in item['copies']:
                path = available_path(copy,self.roots)
                with path.open('rb') as handle:
                    self.opened_digests[post,key,copy['path']] = hashlib.file_digest(handle,'sha256').hexdigest()
        choices.sort(key=lambda r:(not r['order'],r['order'],r['key']))
        return dict(items=choices,note=note)

    def confirm(self, post, selections, collection):
        if not isinstance(selections,list) or not selections:
            raise ValueError('Choose at least one match.')
        picked = {}
        for selection in selections:
            key, index = selection['key'],selection['index']
            if key in picked or type(index) is not int or not 0 <= index < len(self.posts[post][key]['copies']):
                raise ValueError('Choose one file for each archive ID.')
            copy = self.posts[post][key]['copies'][index]
            path = available_path(copy,self.roots)
            with path.open('rb') as handle:
                digest = hashlib.file_digest(handle,'sha256').hexdigest()
            if digest != self.opened_digests.get((post,key,copy['path'])):
                raise ValueError('A candidate changed or was not opened. Review the post again.')
            available_path(copy,self.roots)
            order = self.posts[post][key]['order']
            picked[key] = (key,post,str(path),digest,copy['bytes'],copy['stamp'],int(copy['quarantined']),
                           '.'.join(map(str,order)) or None,copy.get('evidence'))
        queue = DownloadQueue(self.directory,collection)
        with closing(queue.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for record in picked.values():
                previous = db.execute('SELECT path,digest,size,stamp,quarantined FROM archive_confirmations WHERE media_key=?',(record[0],)).fetchone()
                if previous and previous[1] != record[3] and confirmed_state(self.directory, previous)!='recovery':
                    raise ValueError('This ID already has a different confirmed file. No changes were saved.')
                db.execute('INSERT OR REPLACE INTO archive_confirmations VALUES(?,?,?,?,?,?,?,?,?)',record)
        return picked


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def thumbnail(review,post,key,index,side):
    from PIL import Image, ImageOps
    if side == 'local':
        copies = review.posts[post][key]['copies']
        if not 0 <= index < len(copies):
            raise ValueError('Unknown candidate')
        source = available_path(copies[index],review.roots)
        if source.suffix.lower() in {'.mp4','.mov','.avi','.mkv','.webm','.wmv','.ts','.m4v'}:
            frame = subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe',
                '-format_whitelist','mov,matroska,webm,avi,mpegts,asf','-i',str(source),'-frames:v','1',
                '-vf','scale=600:600:force_original_aspect_ratio=decrease','-f','image2pipe','-vcodec','mjpeg','pipe:1'],
                capture_output=True,timeout=15,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            return frame.stdout
    elif side == 'source':
        url = review.sources[post][key]['url']
        if not image_kind(url):
            raise ValueError('No supported source image')
        pacing = ImagePondPacing(review.directory) if imagepond(url) else None
        if pacing and (delay := pacing.remaining()):
            raise PreviewCooldown(delay)
        try:
            response = build_opener(NoRedirect()).open(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=10)
        except HTTPError as error:
            if pacing and error.code == 429:
                pacing.limited(error.headers.get('Retry-After'))
                error.close()
                raise PreviewCooldown(pacing.remaining()) from error
            error.close()
            raise
        with response as result:
            limit = 12*1024*1024
            data = result.read(limit+1)
            if len(data)>limit:
                raise ValueError('Source image exceeds the preview size limit')
            source = io.BytesIO(data)
    else:
        raise ValueError('Unknown preview')
    with Image.open(source) as original:
        original.thumbnail((600,600))
        image = ImageOps.exif_transpose(original).convert('RGB')
        output = io.BytesIO()
        image.save(output,'JPEG',quality=87)
        return output.getvalue()
