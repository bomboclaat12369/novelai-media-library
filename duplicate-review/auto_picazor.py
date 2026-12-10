"""Check gallery-dl's Picazor index against media from the collection's public posts."""
from contextlib import closing
import re
import subprocess
from urllib.parse import urlsplit

import download_instagram as ig


def entries(install, profile):
    # --print lists extractor metadata and does not transfer the media.
    args = [str(install/'gallery-dl.exe'), '--config-ignore', '--no-input', '--retries', '0',
            '--http-timeout', '25', '-o', 'cache.file=:memory:', '--print',
            'WB|{user}|{id}|{mime}|{path}|{sha256}|{count}', profile]
    user = profile.rsplit('/',1)[1]
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8',
                          errors='replace') as process:
        from threading import Thread
        status = []
        def read_errors():
            for line in process.stderr:
                match = re.search(r'\b(401|403|404|429|5\d\d)\b',line)
                if match:
                    status[:] = [match[1]]
        stderr = Thread(target=read_errors,daemon=True)
        stderr.start()
        try:
            for line in process.stdout:
                fields = line.rstrip('\r\n').split('|')
                if len(fields)!=7 or fields[0]!='WB' or fields[1]!=user:
                    raise ValueError('Picazor returned incomplete profile metadata.')
                _,_,ident,kind,path,digest,total = fields
                if not re.fullmatch('[a-fA-F0-9]{24}',ident) or not re.fullmatch(r'/uploads/[A-Za-z0-9_./%-]+',path) or '..' in path:
                    raise ValueError('Picazor returned an unrecognized item.')
                yield ident,kind,path,digest,int(total) if re.fullmatch(r'\d{1,8}',total) else None
            code = process.wait()
            stderr.join()
            if code:
                reason='HTTP '+status[0] if status else 'gallery-dl exit '+str(code)
                raise ValueError('Picazor listing stopped · '+reason)
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait()
            stderr.join()


def check(queue, install, src, mode, update, paused):
    profile=src['url']
    src.update(phase='Checking',detail='Checking Picazor against public posts',checked=0,known=0,
               photos=0,videos=0,filtered=0,unverified=0)
    update()
    with closing(queue.connect()) as db:
        sources={url for url, in db.execute('SELECT url FROM auto_sources')
                 if ig.account(url) or urlsplit(url).netloc=='x.com'}
        public={}
        for digest,key,entry in db.execute("""SELECT DISTINCT m.digest,m.media_key,s.entry_url
                FROM media m JOIN source_details s USING(media_key) WHERE m.status='complete'"""):
            if entry in sources and digest:
                public[digest]=key
        seen=set()
        with closing(entries(install,profile)) as rows:
            for ident,kind,path,digest,total in rows:
                if paused():
                    return
                if ident in seen:
                    continue
                seen.add(ident)
                src['checked']+=1
                if total:
                    src['detail']=f"Listed {src['checked']} items · source estimate {total}"
                src['photos']+=kind=='photo'
                src['videos']+=kind=='video'
                if kind=='video' and mode=='photos':
                    src['filtered']+=1
                elif kind in ('photo','video') and re.fullmatch('[a-f0-9]{64}',digest) and digest in public:
                    key=public[digest]
                    with db:
                        if queue.stored_in(db,key)=='complete':
                            link='https://picazor.com'+path
                            queue.observe_in(db,key,post_url=link,post_id=ident,post_date=None,position=1,
                                             child='[]',source_url=link,original_name=path.rsplit('/',1)[-1],
                                             entry_url=profile)
                            src['known']+=1
                        else:
                            src['unverified']+=1
                else:
                    src['unverified']+=1
                if src['checked']==1 or src['checked']%25==0:
                    update()
    if not seen:
        raise ValueError('Picazor returned no verified listing. Check the profile or session.')
    if src['unverified']:
        src.update(phase='Needs attention', detail=f"{src['unverified']} items could not be matched to verified public media.")
    else:
        src.update(phase='Finished',detail='Reached end of Picazor listing')
    update()
