"""Enumerate native Picazor gallery items with stable provider IDs."""
import re
import subprocess
from pathlib import PurePosixPath

from threading import Thread


def entries(install, profile):
    # --print lists extractor metadata and does not transfer the media.
    args = [str(install/'gallery-dl.exe'), '--config-ignore', '--no-input', '--retries', '0',
            '--http-timeout', '25', '-o', 'cache.file=:memory:', '--print',
            'WB|{user}|{id}|{mime}|{path}|{num}|{count}', profile]
    user = profile.rsplit('/',1)[1]
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8',
                          errors='replace') as process:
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
                _,_,ident,kind,path,num,total = fields
                if not re.fullmatch('[a-fA-F0-9]{24}',ident) or not re.fullmatch(r'/uploads/[A-Za-z0-9_./%-]+',path) or '..' in path:
                    raise ValueError('Picazor returned an unrecognized item.')
                if kind not in ('photo','video') or not num.isdecimal():
                    raise ValueError('Picazor returned an unrecognized media type or gallery position.')
                name=PurePosixPath(path).name
                ext=PurePosixPath(path).suffix[1:].lower()
                from auto_sources import PHOTOS,VIDEOS
                if ext not in (PHOTOS if kind=='photo' else VIDEOS):
                    raise ValueError('Picazor returned an unsupported file extension.')
                link='https://picazor.com'+path
                yield dict(post=ident,key='picazor'+ident,archive_key=f'picazor{ident}_{num}',
                           url=link,cdn=link,name=name,ext=ext,num=1,date=None,feed='picazor',
                           profile_total=int(total) if total.isdecimal() else None)
            code = process.wait()
            stderr.join()
            if code:
                reason='HTTP '+status[0] if status else 'gallery-dl exit '+str(code)
                raise ValueError('Picazor listing stopped · '+reason)
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.terminate()
            process.wait()
            stderr.join()
