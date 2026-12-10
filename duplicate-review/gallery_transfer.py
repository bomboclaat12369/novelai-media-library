"""Run one already-approved transfer in Workbench's isolated gallery-dl runtime."""
import json
import logging
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


def download(url, token, folder):
    from gallery_dl import config, extractor, job, output

    output.initialize_logging(logging.ERROR)
    for key, value in {
        'base-directory': str(folder), 'directory': [], 'filename': 'media.{extension}',
        'retries': 0, 'timeout': 30, 'cookies-update': False,
    }.items():
        config.set(('extractor',), key, value)
    config.set(('extractor', 'twitter'), 'size', 'orig')
    config.set(('cache',), 'file', ':memory:')
    config.set(('output',), 'mode', 'null')
    host = urlsplit(url).netloc
    if token:
        if not re.fullmatch(r'[a-z0-9]{12}', token) or url != 'https://imagetwist.com/' + token:
            raise ValueError('Invalid image link')
    elif host=='picazor.com':
        if not re.fullmatch(r'https://picazor\.com/uploads/[A-Za-z0-9_./%-]+',url) or '..' in url:
            raise ValueError('Invalid Picazor media URL')
    elif urlsplit(url).scheme != 'https' or host not in ('pbs.twimg.com', 'video.twimg.com'):
        raise ValueError('Invalid media host')
    extr = extractor.find(url)
    allowed = ('imagetwist',) if token else ('twitter', 'directlink')
    if extr is None or extr.category not in allowed:
        raise ValueError('Unsupported gallery-dl media URL')

    # Scope every page and media request, including URLs supplied by remote HTML.
    extr._init_session()
    extr.session.max_redirects = 0
    send = extr.session.send
    http_error = None

    def checked_send(request, **kwargs):
        nonlocal http_error
        parts = urlsplit(request.url)
        if token:
            permitted = (request.url == url or
                         (re.fullmatch(r'[a-z0-9]+\.imagetwist\.com', parts.netloc)
                          and parts.path.startswith('/i/') and token in parts.path))
        else:
            permitted = parts.netloc == host
        if parts.scheme != 'https' or not permitted:
            raise ValueError('Unexpected media location')
        response = send(request, **kwargs)
        if response.status_code >= 400:
            http_error = response.status_code
        return response

    extr.session.send = checked_send
    job_ = job.DownloadJob(extr)
    job_.run()
    files = list(folder.glob('media.*'))
    if job_.status or len(files) != 1 or files[0].suffix == '.part' or not files[0].stat().st_size:
        return f'HTTP {http_error}' if http_error else 'gallery-dl did not save a complete file'
    return None


if __name__ == '__main__':
    try:
        url, token = json.load(sys.stdin)
        error = download(url, token, Path(sys.argv[1]))
    except Exception:
        error = 'gallery-dl could not complete this transfer'
    if error:
        print(error, file=sys.stdout)
        sys.exit(1)
