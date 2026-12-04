import argparse, json, runpy, shutil, subprocess, tempfile, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def rate_fixture(store):
    import io
    import itertools
    from PIL import Image
    owner = store.data['sets'][0]['character_id']
    for i in range(5):
        data = io.BytesIO()
        Image.new('RGB',(310,420),(10+i*29,120,200)).save(data,'PNG')
        store.import_bytes(data.getvalue(),f'Board {i}.png',owner,[],{'kind':'fixture'},'image/png')
    def battle(action,**params):
        return store.battles.request(action,{'character_id':owner,**params})
    state=battle('cards')
    entries=[e['id'] for e in state['entries']]
    trio=next(i for i in entries if i.startswith('trio:'))
    for outcome in ['left','tie']:
        for a,b in itertools.combinations(entries,2):
            state=battle('challenge',revision=state['revision'],entry_id=a,opponent_id=b)
            state=battle('vote',revision=state['revision'],pair_id=state['session']['pair']['id'],outcome=outcome)
    battle('challenge',revision=state['revision'],entry_id=trio,opponent_id=next(i for i in entries if i!=trio))

def exercise(fixture, channel, battles):
    runtime = runpy.run_path(str(ROOT/'runtime-src/companion-runtime.pyw'))
    version = json.loads((ROOT/'release-standalone.json').read_text())['version']
    with tempfile.TemporaryDirectory() as tmp:
        copied = Path(tmp)/'library'
        shutil.copytree(fixture,copied)
        # Reproduce a 2.9.50 manual number in the disposable copy only.
        database = copied/'library.json'
        saved = json.loads(database.read_bytes())
        next(iter(saved['sets'][0]['after_hours_trios'].values()))['card_number'] = '123'
        database.write_text(json.dumps(saved), encoding='utf8')
        store = runtime['LibraryStore'](copied)
        if battles:
            rate_fixture(store)
        server = runtime['MediaHTTPServer'](('127.0.0.1',0),store)
        server.standalone.document = lambda force=False:(ROOT/'payload'/f'standalone-{version}.html').read_bytes()
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            subprocess.run(['node',str(ROOT/'tests'/('exercise-battle-trios.cjs' if battles else 'exercise-trio-editor.cjs')),f'http://127.0.0.1:{server.server_port}',channel],check=True)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
            if store._thumbnail_worker:
                store._thumbnail_queue.put(None)
                store._thumbnail_worker.join()
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('fixture',type=Path)
    parser.add_argument('--channel',default='msedge')
    parser.add_argument('--battles',action='store_true')
    args=parser.parse_args()
    exercise(args.fixture,args.channel,args.battles)
