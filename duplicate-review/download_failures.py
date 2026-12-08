"""Explain recorded download attempts without exposing session URLs or response bodies."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from urllib.parse import urlsplit


def instagram_diagnostic(stderr):
    """Only return fixed descriptions. Extractor messages may contain private URLs or credentials."""
    text=(stderr.decode('utf-8','replace') if isinstance(stderr,bytes) else stderr or '').lower()
    result={}
    match=re.search(r'\b(?:http(?:error)?(?:/\d(?:\.\d)?)?|status(?: code)?)\s*[:= -]*([45]\d\d)\b',text)
    if match:
        result['http_status']=int(match[1])
    code=result.get('http_status')
    if code==429 or re.search(r'rate.limit|too many requests|please wait a few minutes',text):
        result.update(detail='Instagram rate limit. Try again later.',stop_source=True)
    elif code==401 or re.search(r'login_required|login required|log in to continue|authenticationerror|session (?:has )?expired|checkpoint_required|challenge_required',text):
        result.update(detail='Instagram requires sign-in or verification. Check the saved session.',stop_source=True)
    elif re.search(r'age.restrict|age.limit|age.gat|minimum age|not old enough',text):
        result.update(detail='Instagram reported an age restriction on this post.',no_retry=True)
    elif code==403 or re.search(r'private (?:profile|account)|authorizationerror|access denied|not authorized',text):
        result.update(detail='Instagram denied access to this post.',no_retry=True)
    elif code in (404,410) or re.search(r'notfounderror|post (?:is )?unavailable',text):
        result.update(detail='Instagram reported this post unavailable.',no_retry=True)
    elif re.search(r'timed? ?out|timeout',text):
        result.update(detail='The Instagram request timed out.')
    elif re.search(r'connectionerror|connection reset|name resolution',text):
        result.update(detail='Could not connect to Instagram.')
    return result


def failure_fields(exc):
    fields = {}
    response = getattr(exc, 'response', None)
    code = getattr(response, 'status_code', None)
    if type(code) is int and 400 <= code <= 599:
        fields['http_status'] = code
    network_types={'ConnectTimeout':'Connection timed out.', 'ReadTimeout':'Timed out waiting for data.',
                   'Timeout':'The request timed out.', 'SSLError':'Secure connection failed.',
                   'ConnectionError':'Could not connect to the host.', 'ProxyError':'Proxy connection failed.'}
    for cause in (exc,exc.__cause__,exc.__context__):
        name=type(cause).__name__
        if name in network_types:
            fields['detail']=network_types[name]
            break
    if isinstance(exc, AttributeError):
        name = getattr(exc, 'name', '') or ''
        if re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]{0,47}', name):
            fields['detail'] = f'{type(exc.obj).__name__} has no attribute {name}'
    elif isinstance(exc, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        cmd = exc.cmd
        tool = Path(cmd[0]).stem.lower() if isinstance(cmd,(list,tuple)) and cmd else ''
        if tool in ('ffmpeg','ffprobe'):
            fields['detail'] = (f'{tool} timed out' if isinstance(exc, subprocess.TimeoutExpired)
                                else f'{tool} exited with code {exc.returncode}')
        elif tool=='gallery-dl-instagram':
            fields['detail'] = ('The Instagram post transfer timed out.' if isinstance(exc, subprocess.TimeoutExpired)
                                else f'The Instagram post transfer exited with code {exc.returncode} before returning this item.')
            fields.update(instagram_diagnostic(getattr(exc,'stderr',None)))
    elif type(exc) is ValueError and str(exc) in (
        'Instagram did not return this verified media item.', 'Instagram returned a linked stream file.',
        'Existing stored file failed its checksum.', 'Media has no image or video stream.',
        'Transfer produced no staged media file.', 'Transfer produced an empty file.'):
        fields['detail'] = str(exc)
    return fields


def explain(row):
    error = row.get('error') or ''
    code = row.get('http_status')
    if not code and (match := re.fullmatch(r'Media host: HTTP (\d{3})',error)):
        code = int(match[1])
    if row['status'] == 'unsupported':
        return 'unsupported', row.get('detail') or 'Workbench could not follow this source link.'
    if row.get('host')=='instagram.com' and row.get('detail') and (row.get('stop_source') or row.get('no_retry')):
        return ('unavailable' if code in (404,410) else 'attention'),row['detail']
    if code in (404,410):
        return 'unavailable',f'The requested URL returned HTTP {code} ('+('not found).' if code==404 else 'gone).')
    if error == 'NotFoundError':
        return 'unavailable','The source extractor reported that the requested item could not be found.'
    if code in (401,403) or error in ('AuthorizationError','AuthenticationError','AuthRequired'):
        return 'attention','Access denied'+(f' (HTTP {code}).' if code else '.')
    if code==429:
        return 'attention','The host rate-limited the request (HTTP 429).'
    if code and code<400:
        return 'attention',f'The transfer failed after an HTTP {code} response. File availability is unknown.'
    if code:
        return 'attention',f'The host returned HTTP {code}.'
    if error=='AttributeError':
        return 'attention','Downloader error · '+(row.get('detail') or 'AttributeError. The older record has no further detail.')
    if error in ('HttpError','HttpRetry'):
        return 'attention',row.get('detail') or 'The source request failed. No HTTP response code was recorded.'
    return 'attention',row.get('detail') or error or 'The attempt failed without a recorded reason.'


def failure_history(directory, group='attention', offset=0, snapshot=None):
    groups=('attention','unavailable','unsupported')
    if group not in (*groups,'all') or type(offset) is not int or offset<0:
        raise ValueError('Choose a valid failure group and page.')
    if snapshot is not None and (type(snapshot) is not int or snapshot<0):
        raise ValueError('Invalid failure history snapshot.')
    counts=Counter()
    rows=[]
    matching=0
    database=directory/'downloads.sqlite3'
    if database.is_file():
        with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            has_names=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_details'").fetchone()
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempts'").fetchone():
                if snapshot is None:
                    snapshot=db.execute('SELECT coalesce(max(id),0) FROM attempts').fetchone()[0]
                for post,when,raw in db.execute('SELECT post_url,happened,outcomes FROM attempts WHERE id<=? ORDER BY id DESC',(snapshot,)):
                    for item in json.loads(raw):
                        if item.get('status') not in ('failed','unsupported'):
                            continue
                        category,reason=explain(item)
                        counts[category]+=1
                        if group not in ('all',category):
                            continue
                        matching+=1
                        if offset < matching <= offset+40:
                            source=item.get('source') or ''
                            name=item.get('name')
                            if not name and has_names and item.get('key'):
                                found=db.execute('SELECT original_name FROM source_details WHERE post_url=? AND link_position=? AND media_key=? LIMIT 1',
                                                 (post,item.get('position'),item['key'])).fetchone()
                                name=found[0] if found else None
                            rows.append(dict(post=post,when=when,position=item.get('position'),child=item.get('child',[]),
                                             item=name or item.get('key') or source or post,key=item.get('key'),
                                             reason=reason,host=item.get('host') or urlsplit(source).hostname,
                                             stage=item.get('stage'),category=category))
    return dict(rows=rows,counts=dict(counts),matching=matching,snapshot=snapshot or 0)
