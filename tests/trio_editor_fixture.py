import argparse, json, runpy, shutil, subprocess, tempfile, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def exercise(fixture, channel):
    runtime = runpy.run_path(str(ROOT/'runtime-src/companion-runtime.pyw'))
    version = json.loads((ROOT/'release-standalone.json').read_text())['version']
    with tempfile.TemporaryDirectory() as tmp:
        copied = Path(tmp)/'library'
        shutil.copytree(fixture,copied)
        store = runtime['LibraryStore'](copied)
        server = runtime['MediaHTTPServer'](('127.0.0.1',0),store)
        server.standalone.document = lambda force=False:(ROOT/'payload'/f'standalone-{version}.html').read_bytes()
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            subprocess.run(['node',str(ROOT/'tests/exercise-trio-editor.cjs'),f'http://127.0.0.1:{server.server_port}',channel],check=True)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('fixture',type=Path)
    parser.add_argument('--channel',default='msedge')
    args=parser.parse_args()
    exercise(args.fixture,args.channel)

