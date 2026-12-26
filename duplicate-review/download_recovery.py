"""Recover explicitly selected historical IDs from their verified source posts."""
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sys

import download_instagram as instagram
import download_source_preview as preview
from download_post import FORUM_POST, run_post
from download_queue import DownloadQueue, single_worker
import tracking


def plan(view, token, selected):
    if not isinstance(selected,list) or not 1<=len(selected)<=40 or not all(isinstance(k,str) for k in selected):
        raise ValueError('Select missing files from this page.')
    if view.inventory.current() is not view.inventory:
        raise ValueError('A collection folder or archive changed. Preview the archive again before recovery.')
    missing = {r['key'] for r in view.report['rows'] if r['status']=='unlocated' and not r.get('candidates')}
    keys = list(dict.fromkeys(selected))
    if not missing.issuperset(keys):
        raise ValueError('A selected ID has local evidence. Refresh the archive before recovery.')
    directory = view.directory
    with preview.readonly(directory/'source-preview'/'report.sqlite3') as db:
        db.execute('BEGIN')
        run = db.execute('SELECT token,source,phase FROM run').fetchone()
        if not run or run[0]!=token or run[2]=='running':
            raise ValueError('Refresh the finished source preview before choosing files.')
        items = []
        for key in keys:
            row=db.execute("SELECT post,name,position,day FROM assets WHERE id=? AND category='review' AND reason='Review for recovery'",(key,)).fetchone()
            if not row:
                raise ValueError('A selected file is no longer on the recovery list.')
            post,name,position,day=row
            item=dict(key=key,post_url=post,name=name or key)
            owner=instagram.account(run[1])
            if owner:
                match=re.fullmatch(r'https://www\.instagram\.com/p/([A-Za-z0-9_-]{5,32})/',post)
                filename=re.fullmatch(r'(\d{5,25})_(\d+)\.([a-z0-9]{1,8})',name or '')
                if not match or not filename or key!='instagram'+filename[1] or position!=filename[2]:
                    raise ValueError('This Instagram file needs a fresh source listing.')
                item['instagram']=instagram.row_from(f'WB|{owner}|{match[1]}|{filename[1]}|{position}|{day}|{filename[3]}|',owner,'posts')
            elif not FORUM_POST.fullmatch(post):
                raise ValueError('No verified forum post is available for this file.')
            items.append(item)
    return dict(source=run[1],token=token,items=items)


def exclusions(queue,offset=0):
    with closing(queue.connect()) as db:
        db.execute('BEGIN')
        total,=db.execute('SELECT COUNT(*) FROM recovery_exclusions WHERE excluded=1').fetchone()
        offset=min(max(0,int(offset)),max(0,(total-1)//40*40))
        rows=db.execute("""SELECT media_key,name,post FROM recovery_exclusions WHERE excluded=1
                           ORDER BY rowid DESC LIMIT 40 OFFSET ?""",(offset,))
        return dict(total=total,offset=offset,items=[dict(key=k,name=n,post=p) for k,n,p in rows])


def exclude(queue,plan):
    with single_worker(queue.directory), closing(queue.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for item in plan['items']:
            if not queue.recovery_allowed(item['key']):
                raise ValueError('A file or a prior decision was found. Refresh the recovery list.')
            db.execute("""INSERT INTO recovery_exclusions VALUES(?,?,?,1) ON CONFLICT(media_key)
                          DO UPDATE SET excluded=1,name=excluded.name,post=excluded.post""",
                       (item['key'],item['name'],item['post_url']))
    keys=[i['key'] for i in plan['items']]
    refresh_decisions(queue,keys)


def refresh_decisions(queue,keys):
    latest=preview.read_report(queue.directory/'source-preview')
    if latest:
        evidence=preview.Evidence(queue.directory,dict.fromkeys(keys,'recovery'),[])
        preview.sync_archive_results(queue.directory,latest['token'],evidence,{},keys)


def restore(queue,key):
    with closing(queue.connect()) as db, db:
        if not isinstance(key,str) or not db.execute('SELECT 1 FROM recovery_exclusions WHERE media_key=?',(key,)).fetchone():
            raise ValueError('Choose an excluded file from this collection.')
        db.execute('UPDATE recovery_exclusions SET excluded=0 WHERE media_key=? AND excluded=1',(key,))
    refresh_decisions(queue,[key])


def execute(queue,install,plan,*,forum=run_post,transfer=instagram.transfer_post):
    if plan.get('type')=='video-retry':
        from download_stream_review import retry
        return retry(queue,install,plan,transfer)
    posts=defaultdict(list)
    for item in plan['items']:
        posts[item['post_url']].append(item)
    with closing(queue.connect()) as db,db:
        for item in plan['items']:
            tracking.journal().observe(db,'download.recovery_selected',item['key'],
                                       {'post':item['post_url'],'source':plan['source'],'preview':plan['token']})
    states={i['key']:'recovery' for i in plan['items']}
    protected_keys=set()
    if instagram.account(plan['source']):
        instagram.install_tables(queue)
    for post,items in posts.items():
        protected=[{'key':i['key'],'status':'protected'} for i in items if not queue.recovery_allowed(i['key'])]
        if protected:
            queue.record_attempt(post,protected)
        skipped={row['key'] for row in protected}
        protected_keys.update(skipped)
        remaining=[i for i in items if i['key'] not in skipped]
        if not remaining:
            continue
        if 'instagram' in remaining[0]:
            rows=[i['instagram'] for i in remaining]
            for row in rows:
                instagram.register(queue,row,states)
            try:
                instagram.save_post(queue,install,rows,transfer,recover=True)
            except ValueError:
                # save_post records the per-file failures before signalling an unavailable post.
                continue
        else:
            selected={i['key'] for i in remaining}
            result=forum(queue,post,states,install/'cookies.txt',None,thread=plan['source'],recovery_keys=selected)
            protected_keys.update(r['key'] for r in result if r.get('status')=='protected')
            unseen=selected.difference(r.get('key') for r in result)
            if unseen:
                queue.record_attempt(post,[{'key':k,'status':'failed','error':'Source did not return the selected ID.'} for k in sorted(unseen)])
    evidence=preview.Evidence(queue.directory,{k:v for k,v in states.items() if k not in protected_keys},[])
    for key in protected_keys:
        if evidence.classify(key)[0]=='new':
            evidence.archive[key]='archive_review'
    preview.sync_archive_results(queue.directory,plan['token'],evidence,{},states)
    return all(evidence.classify(key)[0]=='known' or evidence.media.get(key,(None,))[0]=='review_streams' for key in states)


if __name__=='__main__':
    state,collection,install=sys.argv[1:]
    with single_worker(Path(state)):
        success=execute(DownloadQueue(state,collection),Path(install),json.load(sys.stdin))
    sys.exit(0 if success else 1)
