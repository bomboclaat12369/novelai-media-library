"""Active Auto-download positions are private to intake, separate from completed scans."""
from contextlib import closing
import json
import re
import time


def restore(queue,token,url):
    with closing(queue.connect()) as db:
        row=db.execute('SELECT payload FROM auto_positions WHERE token=? AND url=?',(token,url)).fetchone()
    return json.loads(row[0]) if row else {}


def save(queue,token,src,position,seen,posts,mark,retries):
    # No CDN URLs or cookie material. The only replayable requests are validated Instagram IDs.
    retry_ids=[[[r['post'],r['media'],r['num'],r['date'],r['ext'],r['feed']] for r in group] for group in retries]
    state=dict(position=position,seen=list(seen),posts=list(posts),mark=mark,retries=retry_ids,stats=src)
    with closing(queue.connect()) as db,db:
        db.execute('INSERT OR REPLACE INTO auto_positions VALUES(?,?,?)',
                   (token,src['url'],json.dumps(state,separators=(',',':'))))


def social_rows(open_feed,feed,position,src,update):
    cursor=position.get('cursor') if position.get('feed')==feed else None
    if cursor and not re.fullmatch(r'[a-zA-Z0-9_./+=:-]{1,1500}',cursor):
        cursor=None
    if cursor:
        try:
            with closing(open_feed(cursor)) as rows:
                first=next(rows,None)
                if first and first['post']==position.get('anchor'):
                    if not first.get('cursor'):
                        first['cursor']=cursor
                    src['resumed_listing']=True
                    yield first
                    for row in rows:
                        if not row.get('cursor'):
                            row['cursor']=cursor
                        yield row
                    return
        except ValueError as exc:
            if not str(exc).startswith(('Instagram listing stopped.', 'X listing stopped.')):
                raise
            # A session or rate limit must not trigger an automatic retry.
            if src.get('resumed_listing'):
                raise
        src['restart_note']='Saved position unavailable. Rechecking the feed and skipping processed files.'
        src['detail']='Reopening feed'
        update()
    yield from open_feed(None)


def page(src,number,total,first):
    src['page']=number
    src.setdefault('from_page',first)
    if total and total>=number:
        src['page_total']=total
    elif number>(src.get('page_total') or 0):
        src.pop('page_total',None)


def observe(src,row,previous,mark,position):
    feed=row.get('feed','')
    if feed:
        cursor=row.get('cursor')
        if position.get('feed')!=feed or position.get('cursor')!=cursor:
            position.update(feed=feed,cursor=cursor,anchor=row['post'])
        src['feed']=feed
        total=row.get('profile_total')
        if total:
            mark['profile_total']=total
            src['profile_total']=total
            prior=previous.get('profile_total')
            if previous and prior:
                src['estimate']=max(0,total-prior)+12
            elif not previous:
                src['estimate']=total
        if feed=='reels':
            src.pop('estimate',None)
    if row.get('page'):
        position['page']=row['page']
        page(src,row['page'],row.get('pages'),1)
    if feed or row.get('page'):
        position['last_post']=row['post']


def timing(src,now=None):
    # Estimate the active listing only. Separate retries, reels and duplicate checks
    # have different costs and never contribute to this speed.
    now=time.time() if now is None else now
    if 'since' not in src:
        return
    elapsed=max(0,now-src['since'])+src.get('prior_seconds',0)
    src['seconds']=round(elapsed,1)
    src.pop('eta',None)
    if src.get('phase')!='Checking' or src.get('retrying'):
        return
    if src.get('page'):
        if src.get('scan')=='Quick check' and src['kind']=='TWPornstars':
            return
        if src['kind']=='SocialMediaGirls' and src.get('page_total')==src['page']:
            return
        done=max(0,src['page']-src.get('from_page',1))
        total=(src.get('page_total') or 0)-src.get('from_page',1)+1
        minimum=1
    else:
        done=src.get('posts',0)
        total=src.get('estimate',0)
        minimum=5
    if elapsed>=10 and minimum<=done<total:
        src['eta']=max(1,round(elapsed*(total-done)/done))
