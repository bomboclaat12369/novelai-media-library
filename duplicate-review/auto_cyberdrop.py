"""TWPornStars discovery and transfers using the isolated Cyberdrop-DL runtime."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from auto_gallery import ROOT
from auto_sources import GalleryTransferError


def runtime():
    return Path(os.environ.get('LOCALAPPDATA', Path.home()))/'MediaWorkbenchGallery'/'Cyberdrop-DL'/'Scripts'/'python.exe'


def run_native(state, operation, url, folder, *, number=1, evidence="", paused=lambda: False):
    python = runtime()
    if not python.is_file():
        raise GalleryTransferError('The Workbench Cyberdrop-DL runtime is missing.')
    state.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=state) as temp:
        result = Path(temp)/'result.json'
        log = Path(temp)/'native.log'
        args = [str(python), '-B', str(Path(__file__).with_name('cyberdrop_worker.py')),
                operation, url, str(folder), str(result), str(number), evidence]
        env = dict(os.environ, CDL_APPDATA_FOLDER=str(state), PYTHONIOENCODING='utf-8')
        with log.open('wb') as console:
            proc = subprocess.Popen(args, cwd=state, env=env, stdout=console, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                while proc.poll() is None:
                    if paused():
                        return None
                    try:
                        proc.wait(timeout=.5)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()
        if result.is_file():
            report = json.loads(result.read_text(encoding='utf-8'))
            if 'error' in report:
                raise GalleryTransferError(report['error'])
            if not proc.returncode:
                return report
        status = None
        with log.open(encoding='utf-8', errors='replace') as stream:
            for line in stream:
                if any(key in line.lower() for key in ('cloudflareturnstile', 'anti-bot protection', 'turnstile challenge')):
                    raise GalleryTransferError('TWPornStars requires browser verification. Cyberdrop could not access this page.')
                match = re.search(r'(?:HTTP(?: status)?\s*[:=]?\s*|Response\s*\[)([45]\d\d)\b', line, re.I)
                if match:
                    status = match[1]
        if status:
            raise GalleryTransferError('TWPornStars returned HTTP ' + status + ' to Cyberdrop.')
        raise GalleryTransferError('Cyberdrop did not return a verified ' + ('gallery page.' if operation=='list' else 'media file.'))


def entries(directory, url, mode, paused, note, start_page=1):
    if not re.fullmatch(re.escape(ROOT) + r'/[A-Za-z0-9_]{1,30}', url):
        raise ValueError('Invalid TWPornStars profile URL.')
    state = directory/'cyberdrop'/url.rsplit('/', 1)[1]
    number = start_page
    seen = set()
    while not paused():
        target = url if number == 1 else url + '?page=' + str(number)
        note(f'Cyberdrop · reading gallery page {number}')
        report = run_native(state, 'list', target, state/'files', number=number, paused=paused)
        if report is None:
            return
        rows = report['rows']
        signature = frozenset(row['post'] for row in rows)
        if signature in seen:
            raise ValueError('Cyberdrop received a repeated gallery page.')
        seen.add(signature)
        for row in rows:
            yield dict(row, page=number, pages=None if report['more'] else number, cyberdrop_state=state)
        if not report['more']:
            return
        number += 1


def transfer(row, folder):
    if not re.fullmatch(re.escape(ROOT) + r'/p/\d+', row['url']):
        raise GalleryTransferError('Invalid TWPornStars media permalink.')
    kind = 'video' if row['ext']=='mp4' else 'photo'
    run_native(row['cyberdrop_state'], kind, row['url'], folder, evidence=row['poster'] if kind=='video' else row['key'])
    candidates = [p for p in folder.rglob('*') if p.is_file() and
                  p.suffix.lower() in (('.mp4',) if kind=='video' else ('.jpg','.jpeg','.png','.webp'))]
    if len(candidates)!=1 or not candidates[0].resolve().is_relative_to(folder.resolve()) or not candidates[0].stat().st_size:
        raise GalleryTransferError('Cyberdrop did not save exactly one complete ' + kind + '.')
    source = candidates[0]
    payload = folder/('media'+source.suffix.lower())
    if source != payload:
        source.replace(payload)
    return payload
