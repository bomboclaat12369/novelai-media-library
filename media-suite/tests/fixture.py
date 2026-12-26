"""Build throwaway copies of the three installations and a real existing QA save."""
import argparse
import base64
import hashlib
import io
import json
import re
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
from contextlib import ExitStack
from PIL import Image

REPO = Path(__file__).resolve().parents[2]

def published_library(manifest):
    # The installed interface tracks the public manifest. A parallel Library source
    # release can already name its next version before that payload has been built.
    filename = f"standalone-{manifest['standalone_version']}.html"
    assert manifest["standalone_url"].endswith("/payload/" + filename)
    body = (REPO / "payload" / filename).read_bytes()
    if hashlib.sha256(body).hexdigest() != manifest["standalone_sha256"]:
        body = body.replace(b"\r\n", b"\n")  # Windows checkout of Git text.
    if hashlib.sha256(body).hexdigest() != manifest["standalone_sha256"]:
        raise ValueError("The installed Library fixture differs from the published manifest.")
    return body

def prepare(root, source, isolated_ports=False):
    root.mkdir(parents=True, exist_ok=False)
    # A browser from an earlier packaged-shortcut test can reconnect to its
    # original loopback address. Give this fixture four origins of its own.
    profile = root / "Suite profile"
    profile.mkdir()
    with ExitStack() as sockets:
        origins = []
        for _ in range(4):
            listener = sockets.enter_context(socket.socket())
            listener.bind(("127.0.0.1", 0))
            origins.append(listener.getsockname()[1])
        (profile / "chrome-ports.json").write_text(json.dumps(origins))
    ports = [8765, 8877]
    if isolated_ports:
        with socket.socket() as library_socket, socket.socket() as game_socket:
            for i, sock in enumerate((library_socket, game_socket)):
                sock.bind(("127.0.0.1", 0))
                ports[i] = sock.getsockname()[1]
    (root / "test-ports.json").write_text(json.dumps(ports))
    media = root / "Media data"
    runtime = runpy.run_path(str(REPO / "runtime-src/companion-runtime.pyw"))
    store = runtime["LibraryStore"](media)
    store._queue_image_thumbnail = lambda *a: None
    owners = [store.add_character(name)["id"] for name in ("Suite QA Patricia", "Suite QA Nikki")]
    for owner_index, owner in enumerate(owners):
        for index in range(4):
            data = io.BytesIO()
            Image.new("RGB", (120, 160), (50 * index, 65 * owner_index, 120)).save(data, "PNG")
            item, _ = store.import_bytes(data.getvalue(), f"{owner_index}-{index}.png", owner, [], {}, "image/png")
            item["in_all"] = True
    store.save()
    manifest = json.loads((REPO / "manifest.json").read_text())
    body = published_library(manifest)
    cache = media / ".ui-cache"
    cache.mkdir(exist_ok=True)
    (cache / "standalone.json").write_text(json.dumps({"sha256": hashlib.sha256(body).hexdigest(),
                                                      "body": base64.b64encode(body).decode("ascii")}))
    companion = root / "Companion program"
    (companion / ".runtime").mkdir(parents=True)
    shutil.copy(REPO / "companion.pyw", companion)
    shutil.copy(REPO / "runtime-src/companion-runtime.pyw", companion / ".runtime")
    (companion / ".runtime/version.txt").write_text(manifest["runtime_version"])

    shutil.copytree(REPO / "runtime-src", root / "runtime-src")
    bench = root / "Workbench program"
    shutil.copytree(REPO / "duplicate-review", bench, ignore=shutil.ignore_patterns(".venv", "__pycache__", "tests"))
    if isolated_ports:
        # Only the disposable copies use alternate ports when normal services are running on the PC.
        for path, old, new in (
            (companion / ".runtime/companion-runtime.pyw", "PORT = 8765", f"PORT = {ports[0]}"),
            (bench / "library_bridge.py", "port=8765", f"port={ports[0]}"),
        ):
            original = path.read_text(encoding="utf-8")
            assert original.count(old) == 1, path
            path.write_text(original.replace(old, new), encoding="utf-8")
    sys.path.insert(0, str(REPO / "duplicate-review/tests"))
    from test_organizer import fixture
    _, bulk, _, identifiers = fixture(root / "Workbench data")
    bulk.current["config"]["character_id"] = owners[0]
    bulk.persist()
    (root / "import-id.txt").write_text(identifiers[8])

    project = root / "Game project"
    game = project / "game"
    game.mkdir(parents=True)
    for pattern in ("*.py", "Launch.ps1", "release-version.txt"):
        for path in (source / "game").glob(pattern):
            shutil.copy(path, game)
    # Exercise a cold service that is busy for the first script request. Only
    # the disposable server is instrumented, and the real renderer must run.
    with (game / "server.py").open("a", encoding="utf-8") as script:
        script.write('''
class SuiteTestHandler(Handler):
    def do_GET(self):
        marker = Path(__file__).with_name('suite-retried-renderer')
        if self.path.split('?', 1)[0] == '/game/renderer.js' and not marker.exists():
            marker.touch()
            return self.send(503, {'error': 'Fixture service is starting.'})
        return super().do_GET()

Handler = SuiteTestHandler
''')
    shutil.copytree(source / "game/web", game / "web")
    for folder in ("stage-data", "wardrobe-data"):
        if (source / "game" / folder).is_dir():
            shutil.copytree(source / "game" / folder, game / folder)
    shutil.copytree(source / "runtime-src", project / "runtime-src")
    shutil.copytree(source / "assets", project / "assets")
    shutil.copy(source / "release-standalone.json", project)
    game_config = json.loads((source / "release-standalone.json").read_text())
    for relative in game_config["parts"]:
        (project / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source / relative, project / relative)
    sys.path.insert(0, str(project))
    from game.catalog import read_library
    from game.store import GameStore
    save = root / "Original game save.sqlite3"
    game_store = GameStore(save, read_library(media))
    game_store.apply("new", {"selected": owners, "seed": 123456}, "suite-original-save", 0)
    (game / "local.json").write_text(json.dumps({"python": sys.executable, "library": str(media), "save": str(save)}))
    if sys.platform == "win32":
        for program in (companion, bench):
            subprocess.run([sys.executable, "-m", "venv", "--without-pip", "--system-site-packages", str(program / ".venv")], check=True)
        # Interface and companion use the real download/verification paths.
        # All requests in this test resolve to known bytes, including on a
        # runner whose Git checkout uses Windows line endings.
        runtime_part = "https://raw.githubusercontent.com/bomboclaat12369/novelai-media-library/main/payload/fixture-runtime.b64"
        next_runtime = (companion / ".runtime/companion-runtime.pyw").read_bytes() + b"\n# Updated suite fixture\n"
        (root/"fixture-runtime.b64").write_bytes(base64.b64encode(next_runtime))
        test_manifest = {**manifest, "runtime_version":"9.9.1", "runtime_sha256":hashlib.sha256(next_runtime).hexdigest(),
                         "runtime_parts":[runtime_part]}
        (root/"fixture-library-feed.json").write_text(json.dumps(test_manifest))
        html_path = root / "fixture-installed-library.html"
        html_path.write_bytes(body)
        (companion/".venv/Lib/site-packages/sitecustomize.py").write_text(
            "import urllib.request\nfrom pathlib import Path\n_original = urllib.request.urlopen\n"
            "def _fixture(req, *args, **kwargs):\n"
            "    url = getattr(req, 'full_url', req).split('?',1)[0]\n"
            f"    if url.endswith('/manifest.json'): return Path({str(root/'fixture-library-feed.json')!r}).open('rb')\n"
            f"    if url == {runtime_part!r}: return Path({str(root/'fixture-runtime.b64')!r}).open('rb')\n"
            f"    if url == {manifest['standalone_url']!r}: return Path({str(html_path)!r}).open('rb')\n"
            "    return _original(req, *args, **kwargs)\nurllib.request.urlopen = _fixture\n", encoding="utf-8")
        # Drive the real installed Workbench updater through the suite against a
        # deterministic newer release. Only this disposable venv sees the feed.
        from test_updater import payload
        encoded = base64.b64encode(payload())
        part_url = "https://raw.githubusercontent.com/bomboclaat12369/novelai-media-library/" + "b"*40 + "/payload/fixture.txt"
        feed = {"schema": 1, "version": "2.0.1", "sha256": hashlib.sha256(base64.b64decode(encoded)).hexdigest(),
                "parts": [{"url": part_url, "sha256": hashlib.sha256(encoded).hexdigest()}]}
        (root / "fixture-workbench-feed.json").write_text(json.dumps(feed))
        (root / "fixture-workbench-part.txt").write_bytes(encoded)
        engine = bench / "engine.py"
        engine.write_text(re.sub(r"^VERSION = .*", "VERSION = '2.0.0'", engine.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
        (bench / ".venv/Lib/site-packages/sitecustomize.py").write_text(
            "import io, urllib.request\nfrom pathlib import Path\n_original = urllib.request.urlopen\n"
            "def _fixture(req, *args, **kwargs):\n"
            "    url = getattr(req, 'full_url', req)\n"
            f"    if url == {part_url!r}: return io.BytesIO(Path({str(root/'fixture-workbench-part.txt')!r}).read_bytes())\n"
            f"    if url.endswith('/main/release-duplicate-review.json'): return io.BytesIO(Path({str(root/'fixture-workbench-feed.json')!r}).read_bytes())\n"
            "    return _original(req, *args, **kwargs)\nurllib.request.urlopen = _fixture\n", encoding="utf-8")
    # The existing installation must be reconnected through Locations before the first cold start.
    (root / "suite-qa.json").write_text(json.dumps({"LibraryFolder": str(media), "CompanionFolder": str(companion),
        "WorkbenchFolder": str(root / "Missing Workbench"), "GameFolder": str(game), "LastSection": "Writing"}))

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_directory", type=Path)
    p.add_argument("game_checkout", type=Path)
    p.add_argument("--isolated-ports", action="store_true")
    a = p.parse_args()
    prepare(a.new_directory.resolve(), a.game_checkout.resolve(), a.isolated_ports)
