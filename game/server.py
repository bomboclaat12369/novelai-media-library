"""Run an isolated preview; optionally read an existing library folder without editing it."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import html
import io
import json
import mimetypes
import os
import re
from pathlib import Path
import secrets
import select
import sys
import tempfile
import time
import urllib.parse
import webbrowser
import threading
import zlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from game.catalog import demo_catalog,read_library,public_catalog
from game.engine import PACKS,PACK_RARITY_WEIGHTS,UPGRADES,NIGHT_SPEEDS,RuleError,forecast,upkeep,recurring_cost,hire_cost,upgrade_cost,suggested_rest
from game.store import GameStore,Conflict
from game import bookings, evolution, management, meetings, stage_labels, videos, wardrobe, writing, engagement, story_reader

WEB=Path(__file__).resolve().parent/'web'
PROJECT=WEB.parents[1]
RESTART_EXIT_CODE=75
HANDOFF_QUIET_SECONDS=3
SAVE_FILE_LIMIT=256*1024*1024
RENDERER={key:next(p for p in json.loads((PROJECT/'release-standalone.json').read_text())['parts'] if p.endswith('.'+suffix+'.txt'))
          for key,suffix in [('ranks','ranks'),('collection','collection'),('editions','editions'),('base','base-layout'),('encore','encore')]}


def renderer_assets():
    def urls(value):
        if isinstance(value,str) and value.startswith('assets/'): return '/game/'+value
        if isinstance(value,list): return [urls(v) for v in value]
        if isinstance(value,dict): return {k:urls(v) for k,v in value.items()}
        return value
    config=json.loads((PROJECT/'release-standalone.json').read_text())
    return urls({'editions':json.loads((PROJECT/config['edition_catalog']).read_text()),
                 'base':json.loads((PROJECT/config['base_catalog']).read_text()),'titles':config['title_artwork']})


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass

    def permitted(self):
        if self.server.preview: return True
        return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}

    def send(self,status,body,mime='application/json',extra=None):
        if isinstance(body,(dict,list)): body=json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
        if isinstance(body,str): body=body.encode()
        self.send_response(status)
        self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; font-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'")
        for k,v in (extra or {}).items(): self.send_header(k,v)
        self.end_headers()
        if self.command!='HEAD': self.wfile.write(body)

    def state_payload(self,result=None):
        result=result or self.server.store.read();s=result['state']
        if s:
            visible = evolution.visible_owned(s)
            result['derived']={'demand':forecast(s)[0],'recurring':recurring_cost(s),'upkeep':upkeep(s),
                                'suggested_rest':suggested_rest(s),
                                'week':engagement.planner(s),'story_credits':story_reader.unlocked(s),
                                'story_rewards':story_reader.rewards(s,wardrobe.OUTFITS),
                                'hire_cost':hire_cost(s),'upgrade_costs':{k:upgrade_cost(s,k) for k in UPGRADES},
                                'meetings':meetings.views(s,self.server.store.catalog),
                                'evolutions':evolution.progress(self.server.store.catalog,visible),
                                'wardrobe':wardrobe.views(s,self.server.store.catalog),
                                'videos':videos.library_views(self.server.store.catalog,s),
                                **{kind+'s':evolution.side_views(self.server.store.catalog,visible,kind) for kind in evolution.CARD_SIDES},**management.derived(s)}
        result['stage_labels']=self.server.store.label_info()
        return result

    def game_request(self, dispatch):
        if not self.permitted(): return self.send(403,{'error':'Host not allowed.'})
        session=self.server.suite_session
        if not session: return dispatch()
        with session.lock:
            if session.closing: return self.send(503,{'error':'The game is closing for an update.'})
            session.requests+=1
        try: return dispatch()
        finally:
            with session.lock:
                session.requests-=1
                session.last_request=time.monotonic()

    def do_GET(self):
        return self.game_request(self.get_game)

    def do_HEAD(self):
        return self.game_request(self.clip_response) if self.path.split('?')[0].startswith(('/game/api/video/','/api/video/')) else self.send(404,{'error':'Unknown media.'})

    def clip_response(self):
        vid=urllib.parse.unquote(urllib.parse.urlsplit(self.path).path).split('/api/video/',1)[-1]
        with self.server.operation_lock:
            store=self.server.store
            current=store.read()['state']
            clip=videos.unlocked(store.catalog,current).get(vid)
            if not clip: return self.send(403,{'error':'Collect a matching photo to unlock this video.'})
            file=Path(clip['original']).resolve()
            if not self.server.library_root or self.server.library_root not in file.parents:
                return self.send(404,{'error':'Video unavailable.'})
            try: stream=file.open('rb')
            except OSError: return self.send(404,{'error':'Video unavailable.'})
        with stream:
            size=os.fstat(stream.fileno()).st_size
            start,end=0,size-1
            request=self.headers.get('Range')
            if request is not None:
                match=re.fullmatch(r'bytes=(\d*)-(\d*)',request)
                if not match or not any(match.groups()) or max(map(len,match.groups()))>20:
                    return self.send(416,b'',extra={'Content-Range':f'bytes */{size}'})
                left,right=match.groups()
                start=int(left) if left else max(0,size-int(right))
                end=min(size-1,int(right)) if left and right else size-1
                if start>end: return self.send(416,b'',extra={'Content-Range':f'bytes */{size}'})
            self.send_response(206 if request else 200)
            self.send_header('Content-Type',mimetypes.guess_type(file.name)[0] or 'video/mp4')
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1))
            if request: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.end_headers()
            if self.command=='HEAD': return
            stream.seek(start)
            remaining=end-start+1
            try:
                while remaining:
                    chunk=stream.read(min(262144,remaining))
                    if not chunk: break
                    self.wfile.write(chunk);remaining-=len(chunk)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass

    def get_game(self):
        path=urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path.startswith('/game/'): path=path[5:]
        if path == '/api/story':
            if self.headers.get('X-Game-Token') != self.server.token:
                return self.send(403,{'error':'Open the reader in your game.'})
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            number = query.get('episode',[''])[0]
            if number and not re.fullmatch(r'[0-9]{1,2}',number):
                return self.send(400,{'error':'Unknown selection.'})
            with self.server.operation_lock:
                state = self.server.store.read()['state']
                if not state: return self.send(403,{'status':'locked'})
                result = story_reader.load(self.server.story_config,story_reader.unlocked(state),int(number) if number else None)
            return self.send(200,result)
        if path.startswith('/api/video/'): return self.clip_response()
        if path=='/api/player-presence':
            session=self.server.suite_session
            key=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('key',[''])[0]
            if not session or not secrets.compare_digest(key.encode(),session.player_key.encode()):
                return self.send(403,{'error':'Invalid player session.'})
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            try:
                while True:
                    self.wfile.write(b': connected\n\n')
                    self.wfile.flush()
                    # A closed browser socket becomes readable even if the page
                    # was frozen and could not run a final JavaScript callback.
                    if select.select([self.connection],[],[],5)[0]: break
            except OSError: pass
            return
        if path=='/api/bootstrap':
            current=self.state_payload()
            return self.send(200,{'token':self.server.token,'catalog':public_catalog(self.server.store.catalog),
                                  'player_presence':self.server.suite_session.player_key if self.server.suite_session else None,
                                  'restartable':self.server.restartable,'restarting':self.server.restarting,'night_speeds':NIGHT_SPEEDS,
                                  'night_duration':bookings.NIGHT_SECONDS,
                                  'reservation_horizon':management.RESERVATION_HORIZON,
                                  'collection_rules':{'rarity_weights':PACK_RARITY_WEIGHTS},
                                  'packs':PACKS,'upgrades':UPGRADES,'projects':management.PROJECTS,
                                  'stays':management.STAYS,'departments':management.DEPARTMENTS,
                                  'department_play':{'stages':management.ops.STAGES,'plans':management.ops.SERVICE_PLANS,
                                                     'preferences':management.ops.PREFERENCES},
                                  'decisions':management.DECISIONS,'profiles':management.PROFILES,**current})
        if path=='/api/state': return self.send(200,self.state_payload())
        if path=='/api/reservation-options':
            query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                department,owner,kind=(query[key][0] for key in ('department','owner','kind'))
            except KeyError:
                return self.send(400,{'error':'Choose a department, worker and booking.'})
            with self.server.operation_lock:
                current=self.server.store.read()
                state=current['state']
                if not state or not state['departments'].get(department):
                    return self.send(400,{'error':'Open this department to plan a reservation.'})
                try:
                    selected={key: query[key][0] for key in ('costar','guest','service_plan') if key in query}
                    spec=management.contract_quote(state,department,kind,owner,selected)
                except RuleError as exc:
                    return self.send(400,{'error':str(exc)})
                options=management.reservation_options(state,department,owner,spec,kind)
                return self.send(200,{'revision':current['revision'],'token':self.server.token,'options':options,'quote':spec})
        if path=='/api/backups': return self.send(200,{'backups':self.server.store.backups(),'save_name':self.server.store.path.name})
        if path=='/api/renderer': return self.send(200,renderer_assets())
        if path=='/api/export':
            if urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('download')==['1']:
                body=json.dumps(self.server.store.export(),ensure_ascii=False,separators=(',',':')).encode()
                if len(body)>8*1024*1024:
                    return self.send(200,gzip.compress(body,compresslevel=4),'application/gzip',
                                     {'Content-Disposition':'attachment; filename="club-game-save.json.gz"'})
                return self.send(200,body,extra={'Content-Disposition':'attachment; filename="club-game-save.json"'})
            return self.send(200,self.server.store.export(),extra={'Content-Disposition':'attachment; filename="club-game-save.json"'})
        if path.startswith('/api/outfit/'):
            key=path.removeprefix('/api/outfit/')
            outfit=wardrobe.OUTFITS.get(key)
            if not outfit: return self.send(404,{'error':'Unknown outfit.'})
            with self.server.operation_lock:
                state=self.server.store.read()['state']
                if not state or key not in state['wardrobe']['unlocked']:
                    return self.send(403,{'error':'Earn this outfit to see its artwork.'})
                view=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query,keep_blank_values=True).get('view',['front'])
                if len(view)!=1 or view[0] not in ('front','side','back') or view[0] not in outfit:
                    return self.send(404,{'error':'This outfit has no such view.'})
                return self.send(200,(wardrobe.ART_DIR/outfit[view[0]]).read_bytes(),'image/png')
        if path.startswith('/api/image/'):
            ident=path.removeprefix('/api/image/')
            with self.server.operation_lock:
                store=self.server.store
                state=store.read()['state']
                card=store.catalog['cards'].get(ident)
            if not state or ident not in state['owned'] or ident in evolution.hidden_discoveries(state):
                return self.send(403,{'error':'Reveal this card before viewing its artwork.'})
            query=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query,keep_blank_values=True)
            if card and card.get('source') in evolution.CARD_SIDES:
                kind=card['source']
                sides=evolution.CARD_SIDES[kind]
                side=query.get('side',[state['owned'][ident].get(kind+'_side',sides[0])])
                if len(side)!=1 or side[0] not in sides or 'form' in query:
                    return self.send(404,{'error':'Choose an available card face.'})
                card=card['forms'][sides.index(side[0])]
            elif 'side' in query:
                return self.send(404,{'error':'This card has no selectable sides.'})
            elif card and card.get('source')=='evolution':
                earned=evolution.earned_forms(card,state['owned'][ident])
                requested=query.get('form',[str(len(earned))])
                indices={str(i):form for i,form in enumerate(earned,1)}
                if len(requested)!=1 or requested[0] not in indices:
                    return self.send(403,{'error':'Earn this form before viewing it.'})
                card=indices[requested[0]]
            elif 'form' in query:
                return self.send(404,{'error':'This card has no evolution forms.'})
            if not card or card.get('available') is False or not card.get('image'):
                return self.send(404,{'error':'Artwork unavailable.'})
            if query.get('original')==['1'] and not card.get('original'): return self.send(404,{'error':'Original artwork unavailable.'})
            file=Path(card.get('original') if query.get('original')==['1'] and card.get('original') else card['image']).resolve()
            root=self.server.library_root
            if not root or root not in file.parents or not file.is_file(): return self.send(404,{'error':'Artwork unavailable.'})
            return self.send(200,file.read_bytes(),mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        if path.startswith('/renderer/') and path.endswith('.js'):
            key=path[10:-3]
            if key not in RENDERER: return self.send(404,{'error':'Unknown renderer module.'})
            return self.send(200,(PROJECT/RENDERER[key]).read_bytes(),'text/javascript; charset=utf-8')
        if path.startswith('/assets/cards/'):
            file=(PROJECT/path.lstrip('/')).resolve();root=(PROJECT/'assets'/'cards').resolve()
            if root not in file.parents or not file.is_file(): return self.send(404,{'error':'Asset not found.'})
            return self.send(200,file.read_bytes(),mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        name='index.html' if path in ('/','/game','/game/') else path.lstrip('/')
        if name not in ('index.html','app.js','play.js','gallery.js','phone.js','style.css','favicon.svg','renderer.js','management-ui.js','departments.js','venue.js','venue.css','illustrations/characters.json','illustrations/patricia-front.png','illustrations/alice-front.png','illustrations/patricia-side.png','illustrations/alice-side.png'): return self.send(404,{'error':'Not found.'})
        file=WEB/name
        return self.send(200,file.read_bytes(),mimetypes.guess_type(file.name)[0] or 'text/plain')

    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path=='/game/api/suite-handoff':
            return self.suite_handoff()
        return self.game_request(self.post_game)

    def suite_handoff(self):
        session=self.server.suite_session
        owner=self.headers.get('X-After-Hours-Owner','').encode()
        if not self.permitted() or self.headers.get('Origin') or not session or not secrets.compare_digest(owner,session.secret):
            return self.send(403,{'error':'Unrecognized update session.'})
        with session.lock:
            if (session.requests or session.closing or self.server.restarting or
                    time.monotonic()-session.last_request<HANDOFF_QUIET_SECONDS):
                return self.send(409,{'error':'The game is in use.'})
            # Admission and the request count share this lock. Once accepted,
            # an action cannot start between the backup and process exit.
            session.closing=True
        try:
            with self.server.operation_lock: self.server.store.backup()
        except Exception:
            with session.lock: session.closing=False
            return self.send(503,{'error':'The saved game could not be backed up.'})
        try: self.send(202,{'closing':True})
        finally: threading.Thread(target=self.server.shutdown,daemon=True).start()

    def post_game(self):
        path=urllib.parse.urlparse(self.path).path
        if path.startswith('/game/'): path=path[5:]
        if path not in ('/api/action','/api/refresh','/api/restore','/api/new-career','/api/backup','/api/restart','/api/stage-labels','/api/writing-pack','/api/video-pairings'): return self.send(404,{'error':'Not found.'})
        origin=self.headers.get('Origin')
        if origin and origin not in {f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'}:
            return self.send(403,{'error':'Origin not allowed.'})
        if not secrets.compare_digest(self.headers.get('X-Game-Token',''),self.server.token):
            return self.send(403,{'error':'Refresh this game tab to reconnect.'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            mime=self.headers.get('Content-Type','').split(';')[0]
            save_file=path=='/api/restore' and mime=='application/octet-stream'
            limit=SAVE_FILE_LIMIT if save_file else writing.LIMIT if path=='/api/writing-pack' else stage_labels.MAX_BYTES if path in ('/api/restore','/api/stage-labels') else 65536
            if not 0<length<=limit: raise RuleError('Invalid request size.')
            allowed=('application/json','application/zip','application/octet-stream') if save_file or path in ('/api/stage-labels','/api/writing-pack') else ('application/json',)
            if mime not in allowed: raise RuleError('Unsupported request format.')
            raw=self.rfile.read(length)
            if save_file:
                if raw.startswith(b'\x1f\x8b'):
                    try:
                        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as source: raw=source.read(SAVE_FILE_LIMIT+1)
                    except (OSError,EOFError,zlib.error) as exc: raise RuleError('The compressed career file is incomplete.') from exc
                if len(raw)>SAVE_FILE_LIMIT: raise RuleError('Choose a career export up to 256 MiB after decompression.')
                request={'revision':int(self.headers.get('X-Game-Revision','-1')),'export':json.loads(raw)}
            else:
                request={} if path in ('/api/stage-labels','/api/writing-pack') else json.loads(raw)
            if not isinstance(request,dict) or not isinstance(request.get('body',{}),dict): raise RuleError('Invalid request.')
            with self.server.operation_lock:
                # A restore can change the active file while this request is waiting.
                # Recheck the session inside the same lock as every mutation.
                if not secrets.compare_digest(self.headers.get('X-Game-Token',''),self.server.token):
                    return self.send(403,{'error':'Refresh this game tab to reconnect.'})
                if self.server.restarting:
                    return self.send(503,{'error':'The game is restarting. Reconnect in a moment.'})
                if path=='/api/video-pairings':
                    store=self.server.store
                    if 'clip' in request:
                        store.set_video_pairing(request['clip'],request.get('photo'),request.get('previous'))
                    return self.send(200,{'editor':store.video_pairs.editor(store.catalog),**self.state_payload()})
                if path=='/api/stage-labels':
                    self.server.store.import_labels(raw)
                    return self.send(200,self.state_payload())
                if path=='/api/writing-pack':
                    with self.server.store.lock: self.server.store.writing.install(raw)
                    return self.send(200,self.state_payload())
                if path=='/api/restart':
                    if not self.server.restartable:
                        raise RuleError('Open the game with its Windows launcher to use Restart game.')
                    self.server.store.backup()
                    self.server.restarting=True
                    # Respond before stopping the listener; the launcher owns the next process.
                    try:
                        self.send(202,{'restarting':True})
                    finally:
                        threading.Thread(target=self.server.shutdown,daemon=True).start()
                    return
                if path in ('/api/restore','/api/new-career'):
                    if self.server.store.read()['revision']!=request.get('revision'): raise Conflict('The game changed. Refresh and try again.')
                    if path=='/api/new-career':
                        cat=read_library(self.server.library_root) if self.server.library_root else demo_catalog()
                        restored=self.server.store.new_career(cat)
                    else:
                        restored=self.server.store.restore(request.get('export'),request.get('backup'))
                    pointer=self.server.save_origin.with_suffix('.active.json')
                    temp=pointer.with_suffix('.tmp');temp.write_text(json.dumps({'file':restored.path.name}),encoding='utf-8');os.replace(temp,pointer)
                    self.server.store=restored;self.server.token=secrets.token_urlsafe(32)
                    return self.send(200,{'restored':path=='/api/restore','new_career':path=='/api/new-career',
                                          'token':self.server.token,**self.state_payload()})
                if path=='/api/backup':
                    self.server.store.backup()
                    return self.send(200,{'backups':self.server.store.backups()})
                if path=='/api/refresh':
                    cat=read_library(self.server.library_root) if self.server.library_root else demo_catalog()
                    self.server.store.refresh_catalog(cat,request.get('revision'))
                    return self.send(200,{'catalog':public_catalog(self.server.store.catalog),**self.state_payload()})
                if request.get('action')=='reading_place':
                    story_reader.check_completion(self.server.story_config,self.server.store.read()['state'],request.get('body',{}))
                result=self.server.store.apply(request.get('action'),request.get('body',{}),request.get('id'),request.get('revision'))
                self.send(200,self.state_payload(result))
        except Conflict as exc:
            self.send(409,{'error':str(exc),**self.state_payload()})
        except (RuleError,ValueError,TypeError,KeyError) as exc:
            self.send(400,{'error':str(exc)})
        except Exception:
            self.send(500,{'error':'The action could not be saved. Refresh before trying again.'})


class SuiteSession:
    def __init__(self,secret):
        self.secret=secret.encode()
        self.player_key=secrets.token_urlsafe(24)
        self.lock=threading.Lock()
        self.requests=0
        self.closing=False
        self.last_request=time.monotonic()


def build_server(port=8877,save=None,library=None,preview=False,restartable=False):
    if preview and library: raise ValueError('Managed preview uses demo data only.')
    root=Path(library).resolve() if library else None
    cat=read_library(root) if root else demo_catalog()
    if save is None:
        home=Path(os.environ.get('AFTER_HOURS_DATA') or Path(__file__).resolve().parent/('test-data' if preview else 'data'))
        save=home/(hashlib.sha256(cat['source_id'].encode()).hexdigest()[:16]+'.sqlite3')
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.save_origin=Path(save).resolve()
    pointer=server.save_origin.with_suffix('.active.json')
    if pointer.exists():
        name=json.loads(pointer.read_text(encoding='utf-8')).get('file','')
        candidate=(server.save_origin.parent/name).resolve()
        if candidate.parent!=server.save_origin.parent or not candidate.is_file(): raise RuleError('The selected restored save is missing. Preserve the data folder and review the restore pointer.')
        save=candidate
    server.store=GameStore(save,cat);server.token=secrets.token_urlsafe(32)
    server.preview=preview;server.library_root=root
    server.story_config=story_reader.config_path(preview)
    server.restartable=restartable;server.restarting=False
    server.operation_lock=threading.RLock()
    owner=os.environ.get('AFTER_HOURS_SUITE_OWNER','')
    server.suite_session=SuiteSession(owner) if restartable and library and len(owner)==32 and all(c in '0123456789abcdef' for c in owner) else None
    return server


def serve(server):
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
    return RESTART_EXIT_CODE if server.restarting else 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=int(os.environ.get('PORT',8877)))
    parser.add_argument('--host',choices=['127.0.0.1'],default='127.0.0.1',help=argparse.SUPPRESS)
    parser.add_argument('--strictPort',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--save');parser.add_argument('--library');parser.add_argument('--preview',action='store_true')
    parser.add_argument('--open',action='store_true');parser.add_argument('--choose-library',action='store_true')
    parser.add_argument('--restartable',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.choose_library:
        import tkinter as tk
        from tkinter import filedialog
        window=tk.Tk();window.withdraw()
        selected=filedialog.askopenfilename(title='Select your library.json (read-only)',filetypes=[('Media library','library.json')])
        window.destroy()
        if not selected: return
        args.library=str(Path(selected).parent)
    server=build_server(args.port,args.save,args.library,args.preview,restartable=args.restartable)
    url=f'http://127.0.0.1:{server.server_port}/game/'
    print(f'After Hours: {url}',flush=True)
    print('Demo catalog' if not args.library else 'Read-only library catalog; separate game save',flush=True)
    if args.open: webbrowser.open_new_tab(url)
    return serve(server)


if __name__=='__main__': sys.exit(main())
