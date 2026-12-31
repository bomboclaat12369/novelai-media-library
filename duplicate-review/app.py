"""Loopback-only desktop browser UI. No image uploads, analytics, or cloud APIs."""
from __future__ import annotations
import argparse
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

if __name__ == '__main__' and not {'--pick-folder', '--pick-archive'}.intersection(sys.argv):
    from updater import launch_active
    launch_active()

# Avoid loading NumPy for the native folder dialog subprocess.
if {'--pick-folder', '--pick-archive'}.intersection(sys.argv):
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    if '--pick-archive' in sys.argv:
        selected = filedialog.askopenfilename(parent=root, title='Choose a gallery-dl archive',
                                              filetypes=[('SQLite archives', '*.sqlite3 *.sqlite *.db')])
    else:
        selected = filedialog.askdirectory(parent=root, title='Choose an image folder')
    root.destroy()
    print(selected)
    raise SystemExit()

from engine import Engine, VERSION, load_image
import copy_comparison


class WorkbenchHTTPServer(ThreadingHTTPServer):
    # A page can queue 60 thumbnail requests through the suite proxy alongside controls.
    request_queue_size = 96


def make_server(engine, port=0, token=None, *, update_state=None):
    token = token or secrets.token_urlsafe(32)
    html = (Path(__file__).parent / 'ui.html').read_text(encoding='utf-8')
    html = html.replace('__HISTORY_REVIEW__', (Path(__file__).parent / 'history-review.js').read_text(encoding='utf-8'))
    html = html.replace('__COPY_COMPARISON__', (Path(__file__).parent / 'copy-comparison.js').read_text(encoding='utf-8'))
    from bulk.workbench import Workbench
    bulk = Workbench(engine)
    from organizer import Organizer, OrganizerRevisionChanged
    import organizer_finish_shoot
    import organizer_likely_sets
    import video_matches
    from organizer import runtime_helpers
    from updater import Updater
    organizer = Organizer(engine, bulk)
    from library_editing import LibraryEditor
    library_editor = LibraryEditor(organizer)
    from checkpoints import Checkpoints
    checkpoints=Checkpoints(engine,bulk,organizer)
    checkpoints.recover()
    from video_review import VideoReview
    video_review = VideoReview(organizer, runtime_helpers)
    from storage_report import StorageReport
    storage = StorageReport(engine, bulk)
    storage_html = (Path(__file__).parent / 'storage.html').read_text(encoding='utf-8')
    updater = Updater(update_state or engine.state_dir, VERSION)
    operation_lock = threading.RLock()
    download_preview_lock = threading.Lock()
    from download_pilot import DownloadPilot
    from source_relocation import installation
    downloads = DownloadPilot(engine.state_dir)
    downloads.engine=engine
    downloads.organizer=organizer
    import auto_download
    import archive_post_review
    import download_source_preview as source_preview
    import download_stream_review as stream_review
    import download_recovery
    from download_legacy_videos import LegacyVideos
    legacy_videos=LegacyVideos()
    from download_queue import DownloadQueue
    from download_intake import ArchiveInventory, IMGBB_REASON, reconcile_archive
    archive_view = None

    def video_collection(job):
        with bulk.lock:
            current = bulk.current or {}
            if not job or current.get('id') != job:
                raise ValueError('Reopen Downloads for the current collection.')
            directory = downloads.directory(str(current.get('collection_id') or job))
            return directory,tuple(Path(r).absolute() for r in current['config']['roots'])

    def stream_directory(job):
        directory,_=video_collection(job)
        if not (directory/'downloads.sqlite3').is_file():
            raise ValueError('There are no downloaded videos to review.')
        return directory

    def current_review(job, snapshot):
        current = bulk.current or {}
        view = archive_view
        if (not view or view.job != job or current.get('id') != job or view.token != snapshot or
                view.roots != tuple(Path(r).absolute() for r in current['config']['roots'])):
            raise ValueError('The collection or archive preview changed. Preview the archive again.')
        return view

    def prepare_archive(job, inventory, directory):
        result = reconcile_archive(inventory,directory/'source-preview'/'report.sqlite3')
        archive_post_review.apply_decisions(directory,inventory.roots,result)
        view = None
        if not result['issues']:
            view = archive_post_review.ArchivePostReview(job,inventory.roots,directory,result,installation(engine.source_move))
            view.report = result
            view.inventory = inventory
            view.archives = inventory.archives
            result.update(snapshot=view.token,groups=view.groups())
        return view,result

    def remember_archive(view):
        inventory = view.inventory
        downloads.remember(view.job,inventory.roots,inventory.archives,view.report)

    def link_results(view, token, selected=None):
        states,located = downloads.report_evidence(view.report)
        reasons = {r['key']:c['evidence'] for r in view.report['rows'] for c in r['copies']
                   if c.get('evidence','').startswith('Matched by post and filename') or c.get('evidence') == IMGBB_REASON}
        evidence = source_preview.Evidence(view.directory,states,located,reasons)
        scoped = source_preview.sync_archive_results(view.directory,token,evidence,view.posts,selected)
        if scoped is None:
            return False
        view.report.update(source_token=token,source_posts=scoped)
        return True

    def listed_forum(report):
        return report and report['phase'] != 'running' and report['source'].startswith('https://forums.socialmediagirls.com/')

    def source_results(action, job, roots, collection, body):
        nonlocal archive_view
        result = downloads.source_report(action,job,roots,collection,body)
        payload = {'report':result}
        snapshot = body.get('snapshot')
        if not snapshot or not listed_forum(result):
            return payload
        with download_preview_lock, bulk.lock:
            view = archive_view
            current = bulk.current or {}
            if (not view or view.job != job or current.get('id') != job
                    or tuple(current['config']['roots']) != view.inventory.roots
                    or tuple(body.get('archives',())) != view.archives):
                return payload
            if snapshot == view.token and view.report.get('source_token') != result['token']:
                updated, report = prepare_archive(job,view.inventory.current(),view.directory)
                if not updated:
                    raise ValueError('Archive refresh incomplete: '+ '; '.join(report['issues'][:3]))
                if not link_results(updated,result['token']):
                    payload['report'] = downloads.source_report('report',job,roots,collection,body)
                    return payload
                remember_archive(updated)
                updated.previous_snapshot = snapshot
                archive_view = updated
            # A client may retry if the first response was lost.
            if (archive_view.report.get('source_token') == result['token'] and
                    snapshot == getattr(archive_view,'previous_snapshot',None)):
                payload['archive'] = archive_view.report
                payload['report'] = downloads.source_report('report',job,roots,collection,body)
        return payload
    bulk_html = (Path(__file__).parent / 'bulk' / 'ui.html').read_text(encoding='utf-8')
    organizer_html = (Path(__file__).parent / 'organizer.html').read_text(encoding='utf-8')
    activity = '<script nonce="__TOKEN__">'+(Path(__file__).parent/'job-progress.js').read_text(encoding='utf-8')+'</script>'
    html,bulk_html,organizer_html = (page.replace('</head>',activity+'</head>',1)
                                      for page in (html,bulk_html,organizer_html))
    update_js = (Path(__file__).parent / 'update-ui.js').read_text(encoding='utf-8')
    update_tag = '<script nonce="__TOKEN__">'+update_js+'</script>'
    auto_html = html.replace('__AUTO_REVIEW__',(Path(__file__).parent/'auto-review.js').read_text(encoding='utf-8'))
    html = html.replace('__AUTO_REVIEW__','').replace('</body>',update_tag+'</body>')
    bulk_review_js = (Path(__file__).parent/'bulk'/'set-review.js').read_text(encoding='utf-8')
    bulk_html = bulk_html.replace('</body>','<script nonce="__TOKEN__">'+bulk_review_js+'</script>'+update_tag+'</body>')
    organizer_html = organizer_html.replace('__UPDATER__',update_js)
    organizer_html = organizer_html.replace('__ORGANIZER_WORKFLOW__',(Path(__file__).parent/'missing-files.js').read_text(encoding='utf-8')+'\n'+(Path(__file__).parent/'organizer-match-workspace.js').read_text(encoding='utf-8')+'\n'+(Path(__file__).parent/'video-matches.js').read_text(encoding='utf-8')+'\n'+(Path(__file__).parent/'organizer-workflow.js').read_text(encoding='utf-8')+'\n'+(Path(__file__).parent/'organizer-search.js').read_text(encoding='utf-8'))
    review_scripts = ('organizer-session.js', 'organizer-commit.js', 'organizer-selection.js', 'archive-post-review.js','download-video-review.js','organizer-downloads.js',
                      'organizer-match-review.js', 'organizer-filmstrip.js', 'organizer-likely.js', 'organizer-splits.js',
                      'organizer-set-decisions.js', 'reference-dates.js', 'organizer-finish-shoot.js',
                      'organizer-photo-actions.js', 'organizer-videos.js')
    review_js = '\n'.join((Path(__file__).parent/name).read_text(encoding='utf-8') for name in review_scripts)
    # A gallery request from either entry point belongs to the collection shown in its tab.
    gallery_params = 'new URLSearchParams({kind,id,offset:page,'
    organizer_html = organizer_html.replace(gallery_params, gallery_params + "job:data.job??'',", 1)
    before_session, normal_startup = organizer_html.split('__ORGANIZER_SESSION__')
    shared_organizer = before_session + review_js
    _, after_script = normal_startup.split('</script>', 1)
    linked_startup = (Path(__file__).parent / 'organizer-source-post.js').read_text(encoding='utf-8')
    organizer_html = shared_organizer + normal_startup
    linked_organizer_html = shared_organizer + '\n' + linked_startup + '\n</script>' + after_script

    autofill_js=(Path(__file__).parent/'no-autofill.js').read_text(encoding='utf-8')
    def no_autofill(page):
        return page.replace('<html ', '<html data-local-duplicate-review="1" ',1).replace('</body>', '<script nonce="__TOKEN__">'+autofill_js+'</script></body>')
    html=no_autofill(html);bulk_html=no_autofill(bulk_html);organizer_html=no_autofill(organizer_html)
    linked_organizer_html = no_autofill(linked_organizer_html)
    # All entry points use the same offline UI, including the embedded download reviewer.
    theme = '<script nonce="__TOKEN__">'+(Path(__file__).parent/'workbench-theme.js').read_text(encoding='utf-8')+'</script>'
    html,auto_html,bulk_html,organizer_html,linked_organizer_html,storage_html = (
        page.replace('</body>',theme+'</body>',1)
        for page in (html,auto_html,bulk_html,organizer_html,linked_organizer_html,storage_html))

    image_slots = threading.Semaphore(2)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, status, data, kind='application/json'):
            if kind == 'application/json':
                data = json.dumps(data, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            scripts = "'nonce-"+token+"'" if kind.startswith('text/html') else "'none'"
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src "+scripts+"; style-src 'unsafe-inline'; img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            try:
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def allowed(self):
            host = f'127.0.0.1:{self.server.server_port}'
            if self.headers.get('Host') != host:
                return False
            origin = self.headers.get('Origin')
            return not origin or origin == 'http://'+host

        def do_GET(self):
            if not self.allowed():
                return self.send(403, {'error': 'Local access only'})
            url = urlparse(self.path)
            params = parse_qs(url.query, keep_blank_values=url.path == '/organizer')
            if url.path == '/storage':
                return self.send(200, storage_html.replace('__TOKEN__', token).encode(), 'text/html; charset=utf-8')
            if url.path == '/bulk':
                return self.send(200, bulk_html.replace('__TOKEN__', token).encode(), 'text/html; charset=utf-8')
            if url.path == '/organizer':
                linked = any(key in params for key in ('sourceCollection', 'sourcePost', 'sourcePhoto'))
                page = linked_organizer_html if linked else organizer_html
                return self.send(200, page.replace('__TOKEN__', token).encode(), 'text/html; charset=utf-8')
            if url.path == '/api/workbench/post-navigation':
                return self.send(200, {'post_navigation': 1})
            if url.path == '/':
                return self.send(200, html.replace('__TOKEN__', token).replace('__VERSION__', VERSION).encode(), 'text/html; charset=utf-8')
            if self.headers.get('X-Review-Token') != token and params.get('token', [''])[0] != token:
                return self.send(403, {'error': 'Reopen the app using its launcher.'})
            try:
                if url.path == '/api/storage/status':
                    return self.send(200, storage.status(params.get('full') == ['1']))
                if url.path == '/api/organizer/archive-review-image':
                    values = {k:v[0] for k,v in params.items()}
                    view = current_review(values['job'],values['snapshot'])
                    try:
                        with image_slots:
                            image = archive_post_review.thumbnail(view,values['post'],values['key'],int(values['index']),values['side'])
                    except archive_post_review.PreviewCooldown as cooldown:
                        return self.send(429,{'error':'ImagePond is rate-limited.','retry_after':cooldown.args[0]})
                    return self.send(200,image,'image/jpeg')
                if url.path == '/api/organizer/checkpoints':
                    return self.send(200,checkpoints.list())
                if url.path == '/api/organizer/diagnostics':
                    return self.send(200,{'workbench_version':VERSION,'job':(bulk.current or {}).get('id'),'organizer':organizer.summary()['progress'],'library':engine.library.request('/api/diagnostics')})
                if url.path == '/api/organizer/videos':
                    return self.send(200,organizer.video_queue())
                if url.path == '/api/organizer/video-sample':
                    query={k:v[0] for k,v in params.items()}
                    query['token']=query.pop('scan','')
                    return self.send(200,video_matches.preview(organizer,query),'image/jpeg')
                if url.path == '/api/organizer/missing-status':
                    return self.send(200,organizer.file_finder().status(params.get('id',[None])[0],params.get('offset',[0])[0],params.get('limit',[100])[0]))
                if url.path in ('/api/organizer/video-file','/api/organizer/original','/api/organizer/library-image','/api/organizer/held-video','/api/organizer/legacy-video','/api/organizer/auto-file','/api/organizer/clip'):
                    path=organizer.original_path(params.get('id',[''])[0],params.get('job',[None])[0],params.get('scope',[None])[0]) if url.path.endswith('/original') else getattr(organizer,'video_files',{}).get(params.get('id',[''])[0])
                    if url.path.endswith('/clip'):
                        path=video_review.file({key:v[0] for key,v in params.items()})
                    if url.path.endswith('/library-image'):
                        with image_slots:path=organizer.library_image_path(params.get('owner',[''])[0],params.get('id',[''])[0],int(params.get('size',[0])[0]))
                    if url.path.endswith('/auto-file'):
                        directory = stream_directory(params['job'][0])
                        with source_preview.readonly(directory/'downloads.sqlite3') as db:
                            if 'pair' in params:
                                import auto_duplicates
                                with bulk.lock:
                                    current=bulk.current or {}
                                    if current.get('id')!=params['job'][0]:
                                        raise ValueError('Reopen Downloads for this collection.')
                                pair=auto_duplicates.info(db,params['pair'][0])
                                f=next(f for f in pair['files'] if f['sha']==params['id'][0])
                                path=auto_duplicates.checked_path(directory,current,engine,f)
                            else:
                                path = auto_download.preview_path(directory,db,params['id'][0])
                    if url.path.endswith('/held-video'):
                        directory = stream_directory(params['job'][0])
                        with source_preview.readonly(directory/'downloads.sqlite3') as db:
                            path = stream_review.held_path(directory,db,params['key'][0],params['digest'][0])
                    if url.path.endswith('/legacy-video'):
                        directory,roots=video_collection(params['job'][0])
                        with source_preview.readonly(directory/'downloads.sqlite3') as db:
                            path=legacy_videos.file(db,roots,params['key'][0],params['stamp'][0])
                    if not path or not path.is_file():raise ValueError('Refresh the video list.')
                    import re,mimetypes
                    size=path.stat().st_size;start=0;end=size-1;partial=False
                    requested=self.headers.get('Range','')
                    if requested:
                        match=re.fullmatch(r'bytes=(\d*)-(\d*)',requested)
                        if not match:raise ValueError('Unsupported video range.')
                        if match[1]:start=int(match[1]);end=min(end,int(match[2])) if match[2] else end
                        else:start=max(0,size-int(match[2]))
                        if start>end or start>=size:raise ValueError('Video range unavailable.')
                        partial=True
                    self.send_response(206 if partial else 200);self.send_header('Content-Type',mimetypes.guess_type(path.name)[0] or 'video/mp4')
                    self.send_header('Content-Security-Policy',"sandbox; default-src 'none'");self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1))
                    if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                    self.end_headers()
                    with path.open('rb') as stream:
                        stream.seek(start);remaining=end-start+1
                        while remaining:
                            chunk=stream.read(min(1024*1024,remaining))
                            if not chunk:break
                            self.wfile.write(chunk);remaining-=len(chunk)
                    return
                if url.path == '/api/update/status':
                    return self.send(200, updater.status())
                if url.path == '/api/organizer/state':
                    return self.send(200, organizer.summary())
                if url.path == '/api/organizer/page':
                    return self.send(200, organizer.page(params.get('kind',['post'])[0],params['id'][0],int(params.get('offset',[0])[0]),params.get('order',['similar'])[0],params.get('peek',['0'])[0]!='1',params.get('focus',[''])[0],params.get('job',[None])[0], params.get('hide_assigned',['0'])[0]=='1', params.get('reveal_focus',['0'])[0]=='1',int(params.get('batch',['0'])[0]),params.get('include_existing',['0'])[0]=='1'))
                if url.path == '/api/organizer/progress':
                    with organizer.lock:progress=dict(organizer.job)
                    return self.send(200, progress)
                if url.path == '/api/organizer/match-progress':
                    return self.send(200,organizer.match_progress(params.get('token_id',[''])[0]))
                if url.path == '/api/organizer/export':
                    return self.send(200, organizer.export())
                if url.path == '/api/organizer/image':
                    with image_slots:
                        payload=organizer.preview(params['id'][0],int(params.get('size',[1000])[0]),params.get('job',[None])[0],params.get('scope',[None])[0])
                    return self.send(200,payload,'image/jpeg')
                if url.path == '/api/bulk/state':
                    return self.send(200, bulk.status())
                if url.path == '/api/bulk/context':
                    return self.send(200, bulk.context())
                if url.path == '/api/bulk/group':
                    return self.send(200, organizer.evaluation_detail(params['id'][0]))
                if url.path == '/api/bulk/origin-audit':
                    return self.send(200, bulk.origin_audit(int(params['offset'][0]) if 'offset' in params else None,params.get('q',[''])[0],int(params.get('page',[0])[0]),params.get('mode',['suggested'])[0],params.get('filter',['all'])[0],params.get('target',[None])[0]))
                if url.path == '/api/bulk/neighbors':
                    return self.send(200, bulk.neighbors(params['id'][0],int(params.get('offset',[0])[0])))
                if url.path == '/api/bulk/export':
                    return self.send(200, bulk.export())
                if url.path == '/api/bulk/image':
                    path = bulk.preview_path(params['id'][0])
                    with image_slots:
                        image, _, _ = load_image(path, min(2000,max(160,int(params.get('size',[800])[0]))))
                        output = io.BytesIO(); image.save(output, format='JPEG', quality=92)
                    return self.send(200, output.getvalue(), 'image/jpeg')
                if url.path == '/api/state':
                    return self.send(200, engine.view(int(params.get('offset', [0])[0]), params.get('filter', ['all'])[0]))
                if url.path == '/api/group-members':
                    return self.send(200,engine.group_members(int(params['group'][0])))
                if url.path == '/api/groups':
                    return self.send(200, engine.groups(int(params['group'][0]) if 'group' in params else None, params.get('sort',['most'])[0]))
                if url.path == '/api/verified/preview':
                    return self.send(200, engine.verified_preview())
                if url.path == '/api/ui-preferences':
                    return self.send(200, engine.ui_preferences())
                if url.path == '/api/config':
                    return self.send(200, engine.config())
                if url.path == '/api/library':
                    return self.send(200, engine.library.catalog())
                if url.path == '/api/history':
                    return self.send(200, engine.history())
                if url.path == '/api/preview':
                    record = engine.record(int(params['id'][0]))
                    path = engine.validate(record, verify_hash=False)
                    with image_slots:
                        image, _, _ = load_image(path, min(2000,max(160,int(params.get('size',[2000])[0]))))
                        output = io.BytesIO()
                        image.save(output, format='JPEG', quality=94)
                    return self.send(200, output.getvalue(), 'image/jpeg')
                return self.send(404, {'error': 'Not found'})
            except Exception as e:
                return self.send(400, {'error': str(e)})

        def do_POST(self):
            if urlparse(self.path).path in ('/api/organizer/download-preview','/api/organizer/archive-review-open'):
                # A read-only inventory can run alongside ordinary organizer review.
                return self.handle_post()
            with operation_lock:
                self.handle_post()

        def handle_post(self):
            nonlocal archive_view
            if not self.allowed() or self.headers.get('X-Review-Token') != token:
                return self.send(403, {'error': 'Local access only'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 2000000:
                    raise ValueError('Invalid request size')
                body = json.loads(self.rfile.read(length))
                path = urlparse(self.path).path
                if engine.source_move and isinstance(body,dict) and isinstance(body.get('archives'),list):
                    body['archives'] = [engine.source_move.current(item) for item in body['archives']]
                if updater.restart:
                    raise ValueError('The app is restarting to apply an update.')
                if path == '/api/compare-copies':
                    with image_slots:
                        comparison = copy_comparison.compare(engine, bulk, body)
                    return self.send(200, comparison)
                if path == '/api/storage/scan':
                    return self.send(200, storage.start())
                if path == '/api/storage/folder':
                    return self.send(200, storage.configure(body))
                if path == '/api/organizer/download-preview':
                    with bulk.lock:
                        current = bulk.current or {}
                        if not current.get('id') or body.get('job') != current['id']:
                            raise ValueError('Choose a collection and reopen Downloads.')
                        roots = tuple(current['config']['roots'])
                    if not download_preview_lock.acquire(blocking=False):
                        raise ValueError('Another archive preview is running.')
                    try:
                        archives = body.get('archives')
                        if not isinstance(archives, list) or not 1 <= len(archives) <= 32:
                            raise ValueError('Choose between one and 32 archives for this collection.')
                        collection = str(current.get('collection_id') or body['job'])
                        archive_view,result = prepare_archive(body['job'],ArchiveInventory(roots, archives),downloads.directory(collection))
                        if archive_view:
                            latest = source_preview.read_report(archive_view.directory/'source-preview')
                            if listed_forum(latest):
                                link_results(archive_view,latest['token'])
                            remember_archive(archive_view)
                        return self.send(200, result)
                    finally:
                        download_preview_lock.release()
                if path == '/api/organizer/held-video-retry':
                    with download_preview_lock, bulk.lock:
                        directory = stream_directory(body.get('job'))
                        current = bulk.current
                        collection = str(current.get('collection_id') or current['id'])
                        plan = stream_review.retry_plan(DownloadQueue(directory, collection), body.get('selection'))
                        result = downloads.start(current['id'], tuple(current['config']['roots']), collection,
                                                 plan['source'], [], no_archive=True,
                                                 catalog=current.get('source_catalog'), recovery=plan)
                    return self.send(200, result)
                if path in ('/api/organizer/held-video-list','/api/organizer/held-video-accept'):
                    queue = DownloadQueue(stream_directory(body.get('job')))
                    if path.endswith('-accept'):
                        stream_review.accept(queue,body.get('selections'))
                        recent = source_preview.read_report(queue.directory/'source-preview')
                        if recent:
                            evidence = source_preview.Evidence(queue.directory,{},[])
                            source_preview.sync_archive_results(queue.directory,recent['token'],evidence,{},
                                                               [s['key'] for s in body['selections']])
                    return self.send(200,stream_review.listing(queue,body.get('offset',0)))
                if path in ('/api/organizer/legacy-video-scan','/api/organizer/legacy-video-list','/api/organizer/legacy-video-accept'):
                    directory,roots=video_collection(body.get('job'))
                    if path.endswith('-scan'):
                        legacy_videos.scan(directory,roots)
                    elif path.endswith('-accept'):
                        legacy_videos.accept(directory,roots,body.get('selections'))
                    return self.send(200,legacy_videos.listing(directory,roots,body.get('offset',0)))
                if path in ('/api/organizer/recovery-exclusions','/api/organizer/recovery-restore'):
                    queue=DownloadQueue(stream_directory(body.get('job')))
                    if path.endswith('-restore'):
                        download_recovery.restore(queue,body.get('key'))
                    return self.send(200,download_recovery.exclusions(queue,body.get('offset',0)))
                if path in ('/api/organizer/download-recover','/api/organizer/recovery-exclude'):
                    with download_preview_lock, bulk.lock:
                        view=current_review(body['job'],body['snapshot'])
                        recovery=download_recovery.plan(view,body['token'],body.get('keys'))
                        current=bulk.current
                        if path.endswith('-exclude'):
                            download_recovery.exclude(DownloadQueue(view.directory),recovery)
                            return self.send(200,downloads.status(str(current.get('collection_id') or view.job)))
                        result=downloads.start(view.job,view.inventory.roots,str(current.get('collection_id') or view.job),
                                               recovery['source'],list(view.archives),catalog=current.get('source_catalog'),recovery=recovery)
                    return self.send(200,result)
                if path in ('/api/organizer/archive-review-open','/api/organizer/archive-review-confirm'):
                    view = current_review(body['job'],body['snapshot'])
                    post = body['post']
                    if path.endswith('-open'):
                        return self.send(200,view.open(post))
                    with download_preview_lock, bulk.lock:
                        view = current_review(body['job'],body['snapshot'])
                        picked = view.confirm(post,body['selections'],str(bulk.current.get('collection_id') or body['job']))
                        archive_post_review.apply_decisions(view.directory,view.roots,view.report)
                        for rows in view.posts.values():
                            for key in picked:
                                rows.pop(key,None)
                        view.posts = {p:r for p,r in view.posts.items() if r}
                        view.report['groups'] = view.groups()
                        remember_archive(view)
                        if view.report.get('source_token'):
                            latest = source_preview.read_report(view.directory/'source-preview')
                            if latest and latest['token']==view.report['source_token']:
                                link_results(view,latest['token'],picked)
                        return self.send(200,view.report)
                if path in ('/api/organizer/download-test', '/api/organizer/download-status','/api/organizer/download-failures',
                            '/api/organizer/auto-save','/api/organizer/auto-start','/api/organizer/auto-review','/api/organizer/auto-pairs',
                            '/api/organizer/auto-review-screen',
                            '/api/organizer/download-thread','/api/organizer/download-pause',
                            '/api/organizer/source-preview-start','/api/organizer/source-preview-report','/api/organizer/source-preview-stop'):
                    with bulk.lock:
                        current = bulk.current or {}
                        if not current.get('id') or current['id'] != body.get('job'):
                            raise ValueError('Reopen Downloads for the current collection.')
                        roots = tuple(current['config']['roots'])
                        collection = str(current.get('collection_id') or current['id'])
                    if path.endswith('/auto-review-screen'):
                        # Only the bundled template goes into the document. Collection data stays in the JSON API.
                        return self.send(200,{'screen':auto_html.replace('__TOKEN__',token).replace('__VERSION__',VERSION)})
                    if path.endswith('/auto-start'):
                        return self.send(200,auto_download.start(downloads,current,collection,body))
                    if path.endswith('/auto-save'):
                        with downloads.lock:
                            if downloads.active==collection:
                                raise ValueError('Pause downloads before changing sources.')
                            auto_download.save(DownloadQueue(downloads.directory(collection),collection),body.get('url'),
                                               body.get('archives',[]),body.get('remove') is True)
                        return self.send(200,downloads.status(collection))
                    if path.endswith('/auto-pairs'):
                        import auto_duplicates
                        queue=DownloadQueue(downloads.directory(collection),collection)
                        auto_download.setup(queue)
                        if body.get('view') in ('open','reveal'):
                            with source_preview.readonly(queue.database) as db:
                                files=auto_duplicates.info(db,body.get('pair'))['files']
                                record=next((f for f in files if f['sha']==body.get('sha')),None)
                                if not record:
                                    raise ValueError('Refresh duplicate review.')
                                file=auto_duplicates.checked_path(queue.directory,current,engine,record)
                            reveal=body['view']=='reveal'
                            if os.name=='nt':
                                if reveal:
                                    subprocess.Popen(['explorer.exe','/select,',str(file)])
                                else:
                                    os.startfile(str(file))
                            elif sys.platform=='darwin':
                                subprocess.Popen(['open','-R',str(file)] if reveal else ['open',str(file)])
                            else:
                                subprocess.Popen(['xdg-open',str(file.parent if reveal else file)])
                            return self.send(200,{})
                        return self.send(200,auto_duplicates.review(queue,current,engine,body))
                    if path.endswith('/auto-review'):
                        return self.send(200,auto_download.review(DownloadQueue(downloads.directory(collection),collection),body))
                    if path.endswith('/download-failures'):
                        from download_failures import failure_history
                        return self.send(200,failure_history(downloads.directory(collection),body.get('group','attention'),
                                              body.get('offset',0),body.get('snapshot')))
                    if '/source-preview-' in path:
                        action = path.rsplit('-',1)[1]
                        return self.send(200,source_results(action,current['id'],roots,collection,body))
                    if path.endswith('-status'):
                        return self.send(200, downloads.status(collection))
                    if path.endswith('-pause'):
                        return self.send(200, downloads.pause(collection))
                    return self.send(200, downloads.start(current['id'], roots, collection, body.get('url'), body.get('archives', []),
                                                          whole_thread=path.endswith('-thread'), no_archive=body.get('no_archive'),
                                                          catalog=current.get('source_catalog')))
                if path == '/api/organizer/reference-dates':
                    from reference_dates import inventory
                    return self.send(200,inventory(organizer,body))
                if path == '/api/organizer/selection-images':
                    return self.send(200,organizer.selection_images(body))
                if path == '/api/organizer/download-version':
                    from download_posts import confirm_version
                    return self.send(200,confirm_version(organizer,body))
                if path == '/api/organizer/download-compare':
                    from download_posts import compare_downloads
                    return self.send(200,compare_downloads(organizer,body))
                if organizer.job['running'] and not (path.startswith('/api/organizer/') or path in ('/api/ui-preferences','/api/quit','/api/history/open','/api/history/reveal','/api/update/check','/api/update/install')):
                    raise ValueError('Pause visual analysis before changing the source inventory or restarting.')
                if bulk.current and bulk.current['running'] and path not in ('/api/ui-preferences','/api/bulk/cancel','/api/pick','/api/quit'):
                    raise ValueError('Stop the bulk evaluation before changing files or starting another operation.')
                if path == '/api/ui-preferences':
                    result=engine.ui_preferences(body)
                elif path == '/api/update/check':
                    result=updater.start()
                elif path == '/api/update/install':
                    result=updater.start(install=True)
                elif path == '/api/update/apply':
                    if engine.status['running'] or organizer.job['running'] or (bulk.current or {}).get('running'):
                        raise ValueError('Finish or stop the active scan before restarting. Your progress is saved.')
                    result=updater.activate()
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                elif path in ('/api/organizer/missing-start','/api/organizer/missing-stop','/api/organizer/missing-recover'):
                    finder=organizer.file_finder()
                    result=finder.start(body) if path.endswith('-start') else finder.stop(body.get('job_id')) if path.endswith('-stop') else finder.recover(body)
                elif path in ('/api/organizer/checkpoint-create','/api/organizer/checkpoint-preview','/api/organizer/checkpoint-restore'):
                    method=path.rsplit('-',1)[-1];result=getattr(checkpoints,method)(body)
                elif path in ('/api/organizer/transfer-preview','/api/organizer/transfer-import','/api/organizer/transfer-apply','/api/organizer/transfer-receipt'):
                    if path.endswith('transfer-apply') and not getattr(organizer,'transfer_checkpoint',None):
                        organizer.transfer_checkpoint=checkpoints.create({'label':'Before organizer application'})['id']
                    result=organizer.transfer(path.rsplit('-',1)[-1],body)
                    if path.endswith('transfer-preview'):organizer.transfer_checkpoint=None
                elif path == '/api/organizer/switch':
                    result=organizer.switch_collection(body)
                elif path == '/api/organizer/source-post':
                    result=organizer.open_source_post(body)
                elif path == '/api/organizer/collections':
                    result=organizer.refresh_collections(body)
                elif path == '/api/organizer/folders':
                    result=organizer.collection_folders(body)
                elif path == '/api/organizer/assign-collection':
                    result=organizer.assign_collection(body)
                elif path in ('/api/organizer/import-catalog','/api/organizer/import-category-create'):
                    result=organizer.create_import_category(body) if path.endswith('-create') else organizer.import_catalog(body)
                elif path in ('/api/organizer/edit-read','/api/organizer/edit-save'):
                    result=library_editor.read(body) if path.endswith('-read') else library_editor.save(body)
                elif path == '/api/organizer/manual-search':
                    result=organizer.manual_search(body)
                elif path == '/api/organizer/match-review':
                    result=organizer.review_matches(body)
                elif path == '/api/organizer/split-review':
                    import organizer_splits
                    result=organizer_splits.comparison(organizer,body)
                elif path == '/api/organizer/likely-groups':
                    result=organizer_likely_sets.load_page(organizer,body)
                elif path == '/api/organizer/post-merge-preview':
                    import organizer_post_merge
                    result=organizer_post_merge.preview(organizer,body)
                elif path == '/api/organizer/prepare-matches':
                    result=organizer.prepare_matches(body)
                elif path == '/api/organizer/cancel-matching':
                    result=organizer.match_progress(body.get('match_token'),cancel=True)
                elif path == '/api/organizer/attach-library':
                    result=organizer.attach_library(body)
                elif path == '/api/organizer/comparison-source':
                    result=organizer.comparison_source(body)
                elif path == '/api/organizer/duplicate-choice':
                    result=organizer.duplicate_choice(body)
                elif path == '/api/organizer/related':
                    result=organizer.related(body)
                elif path == '/api/organizer/finish-shoot':
                    result=organizer_finish_shoot.load(organizer,body)
                elif path == '/api/organizer/index':
                    result=organizer.index(body.get('ids'),match_request=body if body.get('for_set_matching') else None,request=body)
                elif path == '/api/organizer/clip-list':
                    result=video_review.listing(body)
                elif path == '/api/organizer/clip-scan':
                    result=video_review.start(body)
                elif path == '/api/organizer/clip-status':
                    result=video_review.status(body)
                elif path == '/api/organizer/clip-decision':
                    result=video_review.decide(body)
                elif path == '/api/organizer/clip-open':
                    file=video_review.file(body)
                    if os.name=='nt':
                        os.startfile(str(file))
                    else:
                        subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open',str(file)])
                    result={'message':'Opened video.'}
                elif path == '/api/organizer/video-scan':
                    result=video_matches.start(organizer,body,runtime_helpers)
                elif path == '/api/organizer/video-results':
                    result=video_matches.status(organizer,body)
                elif path == '/api/organizer/video-more':
                    result=video_matches.expand(organizer,body)
                elif path == '/api/organizer/approve-video':
                    result=video_matches.prepare_approval(organizer,body,runtime_helpers)
                elif path in ('/api/organizer/video-step','/api/organizer/video-frame'):
                    if path.endswith('/video-frame') and type(body.get('revision')) is not int:
                        raise ValueError('Reopen videos before saving this frame.')
                    result=organizer.video_action(path.rsplit('-',1)[-1],body)
                elif path == '/api/organizer/pause':
                    result=organizer.pause_analysis(body)
                elif path in ('/api/organizer/load_categories','/api/organizer/create_category'):
                    result=organizer.category_action(path.rsplit('/',1)[-1],body)
                elif path.startswith('/api/organizer/'):
                    result=organizer.mutate(path.rsplit('/',1)[-1],body)
                elif path == '/api/bulk/start':
                    result = bulk.start(body)
                elif path == '/api/history/verify':
                    result = bulk.verify_history(body)
                elif path == '/api/history/inventory':
                    result = bulk.start(body,inventory_only=True)
                elif path == '/api/bulk/reevaluate':
                    result = bulk.reevaluate(body)
                elif path == '/api/bulk/cancel':
                    bulk.cancel.set();result = {'message':'Stopping after the current operation…'}
                elif path == '/api/bulk/activate':
                    result = bulk.activate(str(body['id']))
                elif path == '/api/bulk/mark-origin':
                    result = bulk.mark_origin(body)
                elif path == '/api/bulk/undo-origin':
                    result = bulk.undo_origin(body)
                elif path == '/api/bulk/confirm-origin':
                    result = bulk.confirm_origin(body)
                elif path == '/api/bulk/transfer':
                    result = bulk.transfer(body)
                elif path == '/api/bulk/undo-review':
                    result = bulk.undo_review(body)
                elif path == '/api/bulk/split':
                    result = bulk.split(body)
                elif path == '/api/bulk/review':
                    result = bulk.review(body)
                elif path == '/api/bulk/review-set':
                    result = organizer.review_evaluation(body)
                elif path == '/api/scan':
                    engine.start(body.get('incoming', []), body.get('reference', []), body.get('mode', 'balanced'),
                                 body.get('library_character',''), body.get('library_id',''), body.get('workers',8), body.get('scan_kind','folders'))
                    result = {'message': 'Scan started'}
                elif path == '/api/cancel':
                    engine.cancel.set()
                    result = {'message': 'Stopping after the current file…'}
                elif path == '/api/review':
                    result = engine.review(int(body['pair']), body['action'])
                elif path == '/api/verified/start':
                    result = engine.start_verified(int(body['revision']), body.get('scope', 'all'), preview=body.get('preview') is True)
                elif path == '/api/verified/apply':
                    result = engine.apply_verified_preview(body['token'], body['targets'])
                elif path == '/api/exact/preview':
                    result = engine.preview_exact(body.get('scope', 'all'),bool(body.get('include_pixels')))
                elif path == '/api/exact/start':
                    result = engine.start_exact(body['token'])
                elif path == '/api/selection/move':
                    result = engine.move_selection(body['selection'], int(body['revision']))
                elif path == '/api/group/dismiss':
                    result = engine.dismiss_group(int(body['group']), int(body['revision']))
                elif path == '/api/group/keep':
                    result = engine.mark_keep(int(body['group']),int(body['id']),bool(body['keep']),int(body['revision']))
                elif path == '/api/group/quarantine':
                    result = engine.quarantine_group(int(body['group']),int(body['revision']))
                elif path == '/api/group/finish':
                    result = engine.finish_group(int(body['group']),int(body['revision']))
                elif path == '/api/group/split':
                    result = engine.split_group(int(body['group']),body['ids'],int(body['revision']))
                elif path == '/api/library/replace':
                    result = engine.replace_library(int(body['group']),int(body['source']),int(body['target']),int(body['revision']))
                elif path == '/api/library/cleanup-resume':
                    result = engine.resume_library_cleanup()
                elif path == '/api/library/resume':
                    result = engine.resume_replacements()
                elif path == '/api/undo':
                    result = engine.undo()
                elif path == '/api/reset':
                    result = engine.reset_dismissed()
                elif path in ('/api/pick', '/api/organizer/pick-archive'):
                    args = [sys.executable, str(Path(__file__).resolve()), '--pick-archive' if path.endswith('pick-archive') else '--pick-folder']
                    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
                    child = subprocess.run(args, capture_output=True, text=True, encoding='utf-8',
                                           timeout=300, creationflags=flags,
                                           env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
                    if child.returncode:
                        raise ValueError('Folder picker unavailable. Paste the folder path into the box instead.')
                    result = {'path': child.stdout.strip()}
                elif path in ('/api/open','/api/reveal','/api/history/open','/api/history/reveal'):
                    if path.startswith('/api/history/'):
                        if 'job' in body or 'scope' in body:
                            file = organizer.original_path(str(body['id']),body.get('job') or '',body.get('scope'),allow_video=True)
                        else:
                            file = bulk.preview_path(str(body['id']))
                    else:
                        record = engine.record(int(body['id']))
                        file = engine.validate(record, verify_hash=False)
                    if path.endswith('/reveal') and os.name == 'nt':
                        subprocess.Popen(['explorer.exe','/select,',str(file)])
                    elif path.endswith('/reveal') and sys.platform == 'darwin':
                        subprocess.Popen(['open','-R',str(file)])
                    elif path.endswith('/reveal'):
                        subprocess.Popen(['xdg-open',str(file.parent)])
                    elif os.name == 'nt':
                        os.startfile(str(file))
                    elif sys.platform == 'darwin':
                        subprocess.Popen(['open', str(file)])
                    else:
                        subprocess.Popen(['xdg-open', str(file)])
                    result = {'message': 'Opened the original in your image viewer.'}
                elif path == '/api/quit':
                    organizer.cancel.set()
                    bulk.cancel.set()
                    engine.cancel.set()
                    result = {'message': 'App closed. You can close this tab.'}
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                else:
                    return self.send(404, {'error': 'Not found'})
                self.send(200, result)
            except OrganizerRevisionChanged as e:
                return self.send(409, {'error': str(e), 'code': 'review_changed'})
            except organizer_finish_shoot.SessionExpired as e:
                return self.send(409, {'error': str(e), 'code': 'shoot_session_expired'})
            except Exception as e:
                self.send(400, {'error': str(e)})

    server = WorkbenchHTTPServer(('127.0.0.1', port), Handler)
    server.bulk = bulk
    server.organizer = organizer
    server.updater = updater
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--state-dir')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    state = Path(args.state_dir) if args.state_dir else Path(os.environ.get('LOCALAPPDATA', Path.home()/'.local/share'))/'LocalDuplicateReview'
    from source_relocation import locations
    state, data_root = locations(state)
    state.mkdir(parents=True, exist_ok=True)
    # One app per data directory: prevents two windows moving the same files.
    lock = open(state/'app.lock', 'a+b')
    lock.seek(0)
    lock.write(b'0')
    lock.flush()
    try:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            old_url = (state/'running-url.txt').read_text().strip()
            webbrowser.open(old_url)
        except OSError:
            pass
        print('Media Workbench is already running. Use its existing window.')
        return
    if locations(state)!=(state,data_root):
        raise ValueError("Workbench data location changed while starting.")
    engine = Engine(data_root)
    server = make_server(engine, args.port, update_state=state)
    # One background check on launch; no periodic network traffic while idle.
    server.updater.start()
    url = f'http://127.0.0.1:{server.server_port}/organizer'
    (state/'running-url.txt').write_text(url)
    print(f'Media Workbench {VERSION}\n{url}\nKeep this window open. Use Quit in the app when finished.', flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.organizer.cancel.set()
        server.organizer.finish_shoots.close()
        if server.organizer.thread:
            server.organizer.thread.join(timeout=10)
        server.bulk.cancel.set()
        if server.bulk.thread:
            server.bulk.thread.join(timeout=10)
        engine.cancel.set()
        if engine.thread:
            engine.thread.join(timeout=10)
        server.server_close()
        lock.close()
    if server.updater.restart:
        from updater import active_program
        program=active_program(state)
        if program:os.execv(sys.executable,[sys.executable,str(program),*sys.argv[1:]])


if __name__ == '__main__':
    main()
