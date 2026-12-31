from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import io
import json
import math
import mimetypes
import os
import stat
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from contextlib import closing
from collections import deque
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from typing import Any

try:
    from PIL import Image, ImageOps
except Exception:
    Image = None
    ImageOps = None

HOST = "127.0.0.1"
PORT = 8765
APP_NAME = "NovelAI Media Library"
API_VERSION = 9
AUTO_FRAME_ALGORITHM = 'centered-edge-fit-v2'
CROP_REVIEW_ALGORITHM = 'body-aware-balanced-v2-safe'
CROP_REVIEW_FIT_ALGORITHM = 'verified-card-fit-v1'
CARD_FRAME_REFERENCE = {'left':.1, 'top':.13, 'width':.8, 'height':1120/1500}
CARD_FRAME_LEGACY_PAN = 1000
CARD_FIT_FRAME = {'x':0., 'y':0., 'zoom':1., 'fit':'contain'}

# Finished studio designs only. Automatic mode uses battle provenance; every finished frame is also selectable.
MANUAL_CARD_EDITIONS = ('cosplay', 'pregnant-orchid', 'hall-of-fame', 'valentines',
                        'signature', 'birthday', 'halloween', 'hidden-gem', 'whore-stage', 'christmas', 'ass-chrome')


def set_name_colors(name, existing=None):
    """Add literal color words; retain manual tags and all non-color metadata."""
    result=list(existing or [])
    known={str(c).casefold() for c in result}
    aliases={'grey':'Gray','gray':'Gray','golden':'Gold','multicolour':'Multicolor','multicolor':'Multicolor'}
    palette=set('white black blue red pink purple green yellow orange brown beige silver gold cream burgundy maroon navy teal turquoise aqua lavender lilac nude tan peach coral olive mint magenta violet bronze ivory rainbow'.split())
    for word in re.findall(r"[a-z]+",str(name).lower()):
        color=aliases.get(word) or (word.title() if word in palette else None)
        if color and color.casefold() not in known:
            result.append(color);known.add(color.casefold())
    return result


def title_case_label(value: str) -> str:
    """Title case a saved Set label, preserving punctuation and deliberate acronyms."""
    value = str(value or '').strip()
    minor = {'a', 'an', 'the', 'and', 'as', 'at', 'but', 'by', 'for', 'from',
             'in', 'into', 'nor', 'of', 'on', 'onto', 'or', 'over', 'per', 'than',
             'through', 'to', 'upon', 'via', 'vs', 'with', 'without', 'yet'}
    words = list(re.finditer(r"[^\W_]+(?:['’][^\W_]+)*", value, re.UNICODE))
    if not words:
        return value
    pieces = []; end = 0
    for index, match in enumerate(words):
        gap = value[end:match.start()]; word = match.group(); lower = word.lower()
        boundary = index == 0 or index == len(words)-1 or bool(re.search(r'[:.!?—–]\s*$', gap))
        if lower in minor:
            word = lower[:1].upper() + lower[1:] if boundary else lower
        elif word.isupper() and len(word) > 1:
            pass  # Explicit AI, PVC, USA, etc. remain intact.
        elif any(c.isupper() for c in word[1:]) and not word.isupper():
            pass  # Preserve deliberate spelling such as iPhone or McQueen.
        else:
            word = lower[:1].upper() + lower[1:]
        pieces.extend((gap, word)); end = match.end()
    return ''.join(pieces) + value[end:]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def set_change_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def set_change_date(value):
    if not isinstance(value, str):
        return None
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return date if date.tzinfo is not None else None
    except ValueError:
        return None


def organizer_set_change_iso(group):
    for field in ('updated', 'created'):
        value = group.get(field)
        if type(value) not in (int, float) or value <= 0:
            continue
        try:
            return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')
        except (ValueError, OverflowError, OSError):
            continue
    return None


def local_store_locations(requested: Path) -> tuple[Path, Path]:
    """Resolve an explicitly configured Workbench move before creating a catalog or reading history."""
    control = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'LocalDuplicateReview'
    marker = control/'source-relocation.json'
    if os.path.lexists(control/'source-move-pending.json'):
        raise ValueError('Finish the Workbench move before opening the Library.')
    try:
        marker.lstat()
    except FileNotFoundError:
        return requested, control

    def plain(path, folder=False):
        for item in (path, *path.parents):
            info = item.lstat()
            expected = stat.S_ISDIR if folder or item != path else stat.S_ISREG
            if not expected(info.st_mode) or getattr(info,'st_file_attributes',0) & 0x400:
                raise ValueError('Check the relocated folder and its contents.')

    def location(value):
        path = Path(value)
        if (not path.is_absolute() or not path.name or '..' in path.parts
                or os.name == 'nt' and (len(path.drive)!=2 or ':' in str(path)[2:])):
            raise ValueError('Invalid relocation folder.')
        return path

    plain(marker)
    pointer = json.loads(marker.read_bytes())
    if pointer.get('schema') == 1:
        return requested, control
    if pointer.get('schema') != 2:
        raise ValueError('Unrecognized Workbench storage settings.')
    if 'data_root' not in pointer:
        if set(pointer.get('roots', {})) != {'sources'}:
            raise ValueError('Check the Workbench storage settings before opening the Library.')
        return requested, control
    state = location(pointer['data_root'])
    plain(state, True)
    if os.path.lexists(state/'source-move-pending.json'):
        raise ValueError('Finish the Workbench move before opening the Library.')
    profile = state/'source-relocation.json'
    plain(profile)
    raw = profile.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pointer.get('profile_sha256'):
        raise ValueError('Workbench locations have changed. Check the move before continuing.')
    data = json.loads(raw)
    chain = data['roots']['state']
    if (data.get('schema') != 2 or location(data['control']) != control or state == control
            or location(chain[0]) != control or location(chain[-1]) != state):
        raise ValueError('Wrong Workbench location history.')
    for name in ('bulk-preparation.sqlite3','organizer.sqlite3','review.sqlite3'):
        plain(state/name)
    libraries = [location(name) for name in data['roots'].get('library', [])]
    if requested in libraries:
        requested = libraries[-1]
        for name in ('library.json','tracking.sqlite3'):
            plain(requested/name)
    return requested, state


def default_library_root() -> Path:
    home = Path.home()
    docs = home / "Documents"
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = the user's current Documents known folder.
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
                docs = Path(buf.value)
        except Exception:
            pass
    base = docs if docs.exists() else home
    return base / APP_NAME


def safe_component(value: str, fallback: str = "item") -> str:
    value = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "_", value).strip().rstrip(".")
    value = re.sub(r"\s+", " ", value)
    return (value[:120] or fallback)


def json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def valid_trio_recipe(recipe):
    if (not isinstance(recipe, dict) or set(recipe) - {'card_number'} != {'version','name','media_ids','crops'}
            or type(recipe['version']) is not int or recipe['version'] != 1):
        return False
    name = recipe['name']
    if not isinstance(name, str) or not name.strip() or len(name) > 80:
        return False
    ids = recipe['media_ids']
    if not isinstance(ids, list) or len(ids) != 3 or not all(isinstance(i,str) and i for i in ids) or len(set(ids)) != 3:
        return False
    crops = recipe['crops']
    if not isinstance(crops, dict) or set(crops) != set(ids):
        return False
    for crop in crops.values():
        if (not isinstance(crop, dict) or set(crop) != {'x','y','zoom'} or
                any(type(crop[k]) not in (int,float) or not lo <= crop[k] <= hi
                    for k,lo,hi in [('x',0,1),('y',0,1),('zoom',1,4)])):
            return False
    return True


def set_duo_recipes(group):
    first = group.get('after_hours_duo')
    if first is not None:
        yield None, first
    extra = group.get('after_hours_duos', {})
    if isinstance(extra, dict):
        yield from extra.items()


class OutfitMatcher:
    """On-demand local image retrieval. Never writes library metadata or originals."""
    MODEL_URL = 'https://huggingface.co/Marqo/marqo-fashionSigLIP/resolve/c56244cc94f92419e8369fa71efdaf403b124ce8/onnx/vision_model.onnx'
    MODEL_SHA = 'a7e773846b27a699c45ba7e3978514b7fca420662d7e69e3b9226982f09f4a13'
    MODEL_BYTES = 371715502
    SCENE_URL = 'https://huggingface.co/Xenova/dinov2-base/resolve/d623d125a29e343851bcedff293fdc8b6bda292b/onnx/model.onnx'
    SCENE_SHA = 'de9c675d214f0171285f90f1d1d7716bce1c5e280e93826d071d57f7b9314d98'
    SCENE_BYTES = 346555570
    # Full-frame resize deliberately retains setting details that a center crop loses.
    SCENE_RECIPE = SCENE_SHA + ':full-frame224-cls-outer-patches-v1'

    def __init__(self, store):
        self.store = store
        self.cache = store.root / '.outfit-search'
        self.lock = threading.RLock()
        self.jobs = {}
        self.contexts = {}
        self.session = None
        self.scene_session = None
        self.thread = None
        self.vector_cache = {}
        self.scene_vector_cache = {}
        self.query_cache = {}
        self.scan_instance = uuid.uuid4().hex
        self.scan_returns = {}
        self.cache_hits = 0
        self.encoded_images = 0

    @staticmethod
    def _return_key(body):
        number = body.get('scan_number')
        if type(number) is not int or not 0 < number < 2**53:
            raise ValueError('Invalid scan number.')
        return (str(body.get('character_id','')), str(body.get('target_set_id','')),
                str(body.get('matching_mode','')), number)

    def _check_photoshoot(self, body, outfit_id=None):
        # Called under both locks. Only a live, full Photoshoot disagreement may
        # request this preview. Neither the hint nor this check grants assignment.
        if 'photoshoot_number' not in body:
            return
        owner, target, mode, _ = self._return_key(body)
        number = body['photoshoot_number']
        mid = str(body.get('compare_photo', ''))
        parent = self.scan_returns.get((owner, '', 'photoshoot', number)) if type(number) is int else None
        source = self.contexts.get(parent, {})
        if (target or mode != 'outfit' or not parent or source.get('hint_revision') != self.store.revision
                or source.get('scan_hints', {}).get(mid, {}).get('outfit_choice') != 'outside'):
            raise ValueError('This photo comparison is no longer current. Return to Photoshoot.')
        if self._validate_match_media(source, mid).get('in_purgatory'):
            raise ValueError('This photo is in Purgatory.')
        if not outfit_id:
            if len(self.jobs) >= 8 and next(iter(self.jobs)) == parent:
                raise ValueError('Starting Outfit would close this Photoshoot scan. Return to Photoshoot to keep your place.')
            return
        job = self.jobs[outfit_id]
        if not job['running'] and not job.get('cancelled') and not job.get('error'):
            row = next((r for r in job['scan_results'] if r['media_id'] == mid), None)
            if row and row['results']:
                self._validate_match_media(self.contexts[outfit_id], mid)
                for example in row['results'][0]['matches']:
                    self._validate_match_media(source, example)
                    self._validate_match_media(self.contexts[outfit_id], example)

    def _validate_recheck(self, body, fresh_id=None):
        # The prior scan identifies a photo only. Its rankings never transfer.
        if 'recheck_number' not in body:
            return
        owner, target, mode, number = self._return_key(body)
        old = body['recheck_number']
        mid = str(body.get('recheck_photo', ''))
        prior = self.scan_returns.get((owner, '', 'photoshoot', old)) if type(old) is int else None
        context = self.contexts.get(prior, {})
        if (target or mode != 'photoshoot' or old == number or not prior
                or context.get('return_revision') != self.store.revision
                or context.get('scan_hints', {}).get(mid, {}).get('outfit_choice') != 'outside'):
            raise ValueError('This photo recheck is no longer available. Start a new scan.')
        if not fresh_id and len(self.jobs) >= 8 and next(iter(self.jobs)) == prior:
            raise ValueError('This recheck would lose the original scan. Start a new scan instead.')
        if fresh_id and (self.jobs[fresh_id]['running'] or self.jobs[fresh_id].get('cancelled')):
            return
        try:
            photo = self._validate_match_media(context, mid)
            if fresh_id:
                self._validate_match_media(self.contexts[fresh_id], mid)
                path, _ = self._checked_image(photo, self.store.root.resolve())
                if self.store._hash_file(path) != photo.get('sha256'):
                    raise ValueError('The photo changed. Start a new scan.')
        except OSError:
            raise ValueError('This photo is unavailable. Start a new scan.') from None
        if photo.get('in_purgatory') or any(mid in s.get('media_ids', []) for table in ('sets','review_sets')
                                            for s in self.store.data.get(table, []) if s.get('character_id') == owner):
            raise ValueError('This photo is no longer available to recheck.')

    def resume_scan(self, body):
        # Exact lookup only, never discover jobs by person or return an expired result.
        key = self._return_key(body)
        with self.lock, self.store.lock:
            ident = self.scan_returns.get(key)
            context = self.contexts.get(ident)
            if (body.get('scan_instance') != self.scan_instance or not context or
                    context.get('return_revision') != self.store.revision):
                raise ValueError('This scan expired or the Library changed. Start a new scan.')
            self._check_photoshoot(body, ident)
            self._validate_recheck(body, ident)
            return self.status(ident)

    def status(self, ident):
        with self.lock:
            if ident not in self.jobs:
                raise ValueError('Search expired. Click Find matching Sets again.')
            snapshot = copy.deepcopy(self.jobs[ident])
            if snapshot['scan'] and not snapshot['running']:
                # A global Undo, a hold or a manual assignment may have changed the remaining queue.
                with self.store.lock:
                    data = self.store.data
                    snapshot['scan_revision'] = self.store.revision
                    context = self.contexts[ident]
                    if context.get('hint_revision') == self.store.revision:
                        for row in snapshot['scan_results']:
                            row.update(context['scan_hints'].get(row['media_id'], {}))
                    assigned = {mid for table in ('sets', 'review_sets') for group in data.get(table, [])
                                if group.get('kind', 'set') == 'set' and group['character_id'] == snapshot['character_id']
                                for mid in group['media_ids']}
                    snapshot['assigned_ids'] = [r['media_id'] for r in snapshot['scan_results'] if r['media_id'] in assigned]
                    history = data.get('undo_history', [])
                    if history and history[-1].get('scan_job') == ident:
                        snapshot['last_addition'] = self._addition(history[-1])
            return snapshot

    @staticmethod
    def _addition(entry):
        return {k: entry[k] for k in ('id', 'media_id', 'filename')}

    def update(self, ident, **fields):
        with self.lock:
            self.jobs[ident].update(fields)

    def start(self, body, scan=False):
        owner = str(body.get('character_id', ''))
        target_set_id = str(body.get('target_set_id', ''))
        media_id = str(body.get('media_id', ''))
        encoded = body.get('image_base64', '')
        video_source=None
        if body.get('video_frame_id'):
            with self.store.lock:
                video_source=copy.deepcopy(self.store.media_item(str(body['video_frame_id'])))
                frame=(video_source or {}).get('video_match_frame')
                if not video_source or video_source.get('character_id')!=owner or video_source.get('media_type')!='video' or not frame or frame.get('video_sha256')!=video_source.get('sha256'):
                    raise ValueError('Select a current frame from this video first.')
                frame_path=self.store.root/frame['stored_rel']
                if self.store._hash_file(frame_path)!=frame['sha256']:raise ValueError('Saved matching frame changed. Select it again.')
                if not encoded:encoded=base64.b64encode(frame_path.read_bytes()).decode()
                body=dict(body,source_media_id=video_source['id'])
        source_id = str(body.get('source_media_id', ''))
        if scan and (media_id or encoded or source_id):
            raise ValueError('Scan uses existing library images only.')
        if not isinstance(encoded, str) or len(encoded) > 6 * 1024 * 1024:
            raise ValueError('Search image is too large.')
        if not scan and bool(media_id) == bool(encoded):
            raise ValueError('Choose one image to find matching Sets.')
        query_bytes = base64.b64decode(encoded, validate=True) if encoded else None
        example_ids, example_images = body.get('example_media_ids', []), body.get('example_images', [])
        if not isinstance(example_ids, list) or not isinstance(example_images, list) or len(example_ids)+len(example_images)>4 or (scan and (example_ids or example_images)):
            raise ValueError('Choose at most five examples of the same outfit or shoot.')
        if any(not isinstance(mid, str) for mid in example_ids) or any(not isinstance(value, str) or len(value)>6*1024*1024 for value in example_images):
            raise ValueError('Invalid matching example.')
        example_bytes = [base64.b64decode(value, validate=True) for value in example_images]
        with self.lock, self.store.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError('Another Set search is running. Wait for it to finish, then retry.')
            if not any(c['id'] == owner for c in self.store.data['characters']):
                raise ValueError('Choose a character first.')
            mode = body.get('matching_mode', self.store.matching_preferences(owner)['mode'])
            if mode not in ('outfit', 'photoshoot'):
                raise ValueError('Choose Outfit or Photoshoot matching.')
            media = {m['id']: m for m in self.store.data['media'] if m.get('character_id') == owner and m.get('media_type', 'image') == 'image'}
            if any(mid not in media for mid in example_ids) or (media_id and media_id not in media) or (source_id and source_id not in media and not (video_source and source_id==video_source['id'])):
                raise ValueError('Choose an image from this character.')
            sets = copy.deepcopy([s for s in self.store.data.get('sets', []) if s.get('character_id') == owner and s.get('kind', 'set') == 'set'])
            if target_set_id and (not scan or not any(s['id'] == target_set_id for s in sets)):
                raise ValueError('Choose an existing Set for this character.')
            candidates = copy.deepcopy(media)
            query = copy.deepcopy(media.get(media_id))
            revision = self.store.revision
            receipt = self._return_key(body) if scan and 'scan_number' in body else None
            if receipt and (body.get('scan_instance') != self.scan_instance or receipt in self.scan_returns
                            or receipt[:3] != (owner,target_set_id,mode)):
                raise ValueError('Scan changed. Reopen Scan for Sets.')
            if receipt:
                self._check_photoshoot(body)
                self._validate_recheck(body)
            if len(self.jobs) >= 8:
                expired = next(iter(self.jobs))
                self.jobs.pop(expired)
                old = self.contexts.pop(expired, {})
                self.scan_returns.pop(old.get('return_key'), None)
            ident = uuid.uuid4().hex
            self.jobs[ident] = {'id': ident, 'character_id': owner, 'matching_mode': mode, 'scan': scan, 'running': True, 'phase': 'Preparing Set scan' if scan else 'Preparing ' + mode + ' search', 'done': 0, 'total': len(candidates), 'results': [], 'individual_results': [], 'scan_results': [], 'assigned_ids': [], 'issues': []}
            self.contexts[ident] = {'owner': owner, 'media': copy.deepcopy(candidates), 'stamps': {}, 'query_id': (media_id or source_id) if not scan else '', 'target_set_id': target_set_id, 'example_ids': list(dict.fromkeys(example_ids)), 'example_bytes': example_bytes,
                                    'held_ids': {mid for group in self.store.data.get('review_sets', [])
                                                 if group['character_id'] == owner for mid in group['media_ids']}}
            if receipt:
                self.scan_returns[receipt] = ident
                self.contexts[ident].update(return_key=receipt, return_revision=revision)
            if video_source:
                self.contexts[ident]['media'][video_source['id']]=video_source
                self.contexts[ident]['stamps'][video_source['id']]=self._stamp(video_source)
            self.thread = threading.Thread(target=self._run, args=(ident, sets, candidates, query, query_bytes, revision, owner, scan), daemon=True)
            self.thread.start()
            return self.status(ident)

    def _prepare(self, ident):
        if self.session is not None:
            return
        self.cache.mkdir(parents=True, exist_ok=True)
        # Separate dependencies from the companion environment; installed only on request.
        deps = self.cache / ('python-' + str(sys.version_info.major) + '.' + str(sys.version_info.minor))
        if deps.is_dir() and str(deps) not in sys.path:
            sys.path.insert(0, str(deps))
        try:
            import numpy as np
            import onnxruntime as ort
        except ImportError:
            import importlib
            self.update(ident, phase='First search: installing local matching engine (internet required)')
            stage = self.cache / ('install-' + uuid.uuid4().hex)
            try:
                proc = subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '--no-warn-script-location',
                                       '--only-binary=:all:', '--target', str(stage), 'onnxruntime==1.31.0', 'numpy>=1.26,<3'],
                                      capture_output=True, timeout=600, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if proc.returncode:
                    raise ValueError('Could not install the matching engine. Check internet access and use 64-bit Python 3.11 or newer. ' + proc.stderr.decode(errors='replace')[-700:])
                if deps.exists():
                    shutil.rmtree(deps)
                stage.rename(deps)
            finally:
                if stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)
            if str(deps) not in sys.path:
                sys.path.insert(0, str(deps))
            importlib.invalidate_caches()
            import numpy as np
            import onnxruntime as ort
        model = self.cache / 'fashion-siglip.onnx'
        if not model.exists() or self.store._hash_file(model) != self.MODEL_SHA:
            self.update(ident, phase='First search: downloading outfit model (355 MB)', done=0, total=self.MODEL_BYTES)
            temp = self.cache / 'fashion-siglip.download'
            try:
                digest = hashlib.sha256();received = 0
                with urllib.request.urlopen(self.MODEL_URL, timeout=45) as response, temp.open('wb') as output:
                    while True:
                        self._check_cancel(ident)
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        received += len(block)
                        if received > self.MODEL_BYTES:
                            raise ValueError('Outfit model download exceeded expected size.')
                        output.write(block);digest.update(block)
                        self.update(ident, done=received)
                if received != self.MODEL_BYTES or digest.hexdigest() != self.MODEL_SHA:
                    raise ValueError('Outfit model download was incomplete. Retry Find matching Sets.')
                os.replace(temp, model)
            finally:
                temp.unlink(missing_ok=True)
        self.update(ident, phase='Loading outfit model', done=0, total=0)
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model), sess_options=options, providers=['CPUExecutionProvider'])
        self.np = np

    def _prepare_scene(self, ident):
        if self.scene_session is not None:
            return
        import onnxruntime as ort
        model = self.cache / 'dinov2-base.onnx'
        if not model.exists() or self.store._hash_file(model) != self.SCENE_SHA:
            self.update(ident, phase='First Photoshoot search: downloading scene model (331 MB)', done=0, total=self.SCENE_BYTES)
            temp = self.cache / 'dinov2-base.download'
            try:
                digest = hashlib.sha256(); received = 0
                with urllib.request.urlopen(self.SCENE_URL, timeout=45) as response, temp.open('wb') as output:
                    while True:
                        self._check_cancel(ident)
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        received += len(block)
                        if received > self.SCENE_BYTES:
                            raise ValueError('Scene model download exceeded expected size.')
                        output.write(block); digest.update(block)
                        self.update(ident, done=received)
                if received != self.SCENE_BYTES or digest.hexdigest() != self.SCENE_SHA:
                    raise ValueError('Scene model download was incomplete. Retry Photoshoot search.')
                os.replace(temp, model)
            finally:
                temp.unlink(missing_ok=True)
        self._check_cancel(ident)
        self.update(ident, phase='Loading scene model', done=0, total=0)
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        self.scene_session = ort.InferenceSession(str(model), sess_options=options, providers=['CPUExecutionProvider'])

    def _encode_scene(self, source, angle=0):
        if Image is None:
            raise ValueError('Pillow is required for image matching.')
        np = self.np
        with Image.open(source) as original:
            im = ImageOps.exif_transpose(original).convert('RGB')
            if angle:
                im = im.rotate(angle, expand=True)
            array = np.asarray(im.resize((224, 224), Image.Resampling.BICUBIC), dtype=np.float32) / 255
        array = (array - np.array([.485, .456, .406], dtype=np.float32)) / np.array([.229, .224, .225], dtype=np.float32)
        tensor = np.transpose(array, (2, 0, 1))[None].copy()
        tokens = self.scene_session.run(None, {self.scene_session.get_inputs()[0].name: tensor})[0]
        if tokens.shape != (1, 257, 768) or not np.isfinite(tokens).all():
            raise ValueError('Invalid scene embedding.')
        # Context is the outer three quarters of the image, not person segmentation.
        # Normalize patches before pooling so one high-norm patch cannot dominate.
        patches = tokens[0, 1:].reshape(16, 16, 768)
        patches = patches / np.maximum(np.linalg.norm(patches, axis=2, keepdims=True), 1e-8)
        outer = np.ones((16, 16), dtype=bool); outer[4:12, 4:12] = False
        features = np.stack([tokens[0, 0], patches[outer].mean(axis=0)])
        norms = np.linalg.norm(features, axis=1, keepdims=True)
        if not np.isfinite(features).all() or (norms <= 0).any():
            raise ValueError('Invalid scene features.')
        return (features / norms).astype(np.float32)

    def _encode(self, source, angle=0):
        if Image is None:
            raise ValueError('Pillow is required for image matching.')
        with Image.open(source) as original:
            im = ImageOps.exif_transpose(original).convert('RGB')
            if angle:
                im = im.rotate(angle, expand=True)
            im = im.resize((224, 224), Image.Resampling.BICUBIC)
            array = self.np.asarray(im, dtype=self.np.float32) / 127.5 - 1
        tensor = self.np.transpose(array, (2, 0, 1))[None].copy()
        vector = self.session.run(None, {self.session.get_inputs()[0].name: tensor})[0].reshape(-1)
        norm = self.np.linalg.norm(vector)
        if vector.size != 768 or not self.np.isfinite(vector).all() or norm <= 0:
            raise ValueError('Invalid image embedding.')
        return vector / norm

    def _vector(self, db, media, path, stamp, scene=False, count=True):
        recipe = self.SCENE_RECIPE if scene else self.MODEL_SHA
        shape = (2, 768) if scene else (768,)
        cache = self.scene_vector_cache if scene else self.vector_cache
        key = hashlib.sha256(json_bytes([recipe, str(path), media.get('sha256'), stamp])).hexdigest()
        cached = cache.get(media['id'])
        if cached and cached[0] == key:
            self.cache_hits += int(count)
            return cached[1]
        row = db.execute('SELECT vector FROM embeddings WHERE key=?', (key,)).fetchone()
        if row:
            value = self.np.frombuffer(row[0], dtype=self.np.float32).copy()
            if value.size == (1536 if scene else 768) and self.np.isfinite(value).all() and (self.np.linalg.norm(value.reshape(shape), axis=-1) > 0).all():
                value = value.reshape(shape)
                cache[media['id']] = (key, value)
                self.cache_hits += int(count)
                return value
        vector = self._encode_scene(path) if scene else self._encode(path)
        self.encoded_images += int(count)
        after = path.stat()
        if stamp != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError('Image changed during matching. Retry search.')
        db.execute('INSERT OR REPLACE INTO embeddings VALUES (?,?)', (key, vector.astype(self.np.float32).tobytes()))
        cache[media['id']] = (key, vector)
        return vector

    @staticmethod
    def _catalog_signature(sets, media):
        return (sorted((s['id'], s['name'], tuple(sorted(s.get('media_ids', [])))) for s in sets),
                sorted((m['id'], m.get('stored_rel'), m.get('sha256')) for m in media.values()))

    def cancel(self, ident):
        with self.lock:
            if ident not in self.jobs:
                raise ValueError('Search expired.')
            self.jobs[ident]['cancel_requested'] = True
            return self.status(ident)

    def _check_cancel(self, ident):
        with self.lock:
            if self.jobs[ident].get('cancel_requested'):
                raise InterruptedError('Scan stopped. Cached image descriptions are kept.')

    def _orientations(self, db, query, query_bytes, base_vector, scene=False):
        import io
        recipe = self.SCENE_RECIPE if scene else self.MODEL_SHA
        cache = self.scene_vector_cache if scene else self.vector_cache
        shape = (2, 768) if scene else (768,)
        source_key = cache[query['id']][0] if query else hashlib.sha256(query_bytes).hexdigest()
        key = 'query-orientation-v1:' + recipe + ':' + source_key
        row = db.execute('SELECT vector FROM embeddings WHERE key=?', (key,)).fetchone()
        rotated = self.np.frombuffer(row[0], dtype=self.np.float32).copy() if row else self.np.array([])
        if rotated.size != (3072 if scene else 1536) or not self.np.isfinite(rotated).all() or not (self.np.linalg.norm(rotated.reshape((2,) + shape), axis=-1) > 0).all():
            source = self.store.root / query['stored_rel'] if query else None
            encode = self._encode_scene if scene else self._encode
            rotated = self.np.stack([encode(source if query else io.BytesIO(query_bytes), angle) for angle in (90, 270)])
            if query:
                stat = source.stat()
                current_key = hashlib.sha256(json_bytes([recipe, str(source.resolve()), query.get('sha256'), (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)])).hexdigest()
                if current_key != source_key:
                    raise ValueError('Image changed during matching. Retry search.')
            db.execute('INSERT OR REPLACE INTO embeddings VALUES (?,?)', (key, rotated.astype(self.np.float32).tobytes()))
        return self.np.concatenate([base_vector.reshape((1,) + shape), rotated.reshape((2,) + shape)])

    def _uploaded_vector(self, data, scene=False):
        import io
        key = (self.SCENE_RECIPE if scene else self.MODEL_SHA) + ':' + hashlib.sha256(data).hexdigest()
        vector = self.query_cache.get(key)
        if vector is None:
            vector = self._encode_scene(io.BytesIO(data)) if scene else self._encode(io.BytesIO(data))
            if len(self.query_cache) >= 32:
                self.query_cache.pop(next(iter(self.query_cache)))
            self.query_cache[key] = vector
        return vector

    @staticmethod
    def _rank_sets(sets, scores, scan_vectors=None):
        groups = []
        for group in sets:
            ranked = sorted([(scores[mid], mid) for mid in set(group.get('media_ids', [])) if mid in scores], reverse=True)
            if ranked:
                groups.append((group, ranked))
        groups.sort(key=lambda pair: (-pair[1][0][0], pair[0]['name'].casefold(), pair[0]['id']))
        # Scans show five Sets. Pick examples only after the order and scores are fixed.
        results = []
        for group, ranked in (groups[:5] if scan_vectors is not None else groups):
            examples = [mid for score, mid in ranked[:3]]
            if scan_vectors is not None and len(ranked) >= 5:
                # A tight burst can occupy all three slots. Keep both best matches.
                # Only consider the next view if it is closer to the burst than to the tail.
                gap = ranked[2][0] - ranked[3][0]
                if ranked[0][0] - ranked[2][0] < gap < ranked[3][0] - ranked[-1][0]:
                    a,b,c,d = (scan_vectors[mid] for _,mid in ranked[:4])
                    if min(a @ b, a @ c, b @ c) > max(a @ d, b @ d, c @ d):
                        examples[2] = ranked[3][1]
            results.append({'set_id': group['id'], 'name': group['name'], 'in_purgatory':bool(group.get('in_purgatory')), 'score': ranked[0][0],
                            'matches': examples, 'image_count': len(ranked)})
        return results

    @staticmethod
    def _stronger_lead(results):
        # A conservative review filter, NOT a calibrated probability or absence test.
        return bool(results and results[0]['score'] >= .86 and
                    (len(results) == 1 or results[0]['score'] - results[1]['score'] >= .025))

    @staticmethod
    def _description(media):
        return {'media_id': media['id'], 'name': media.get('original_name') or 'Library image',
                'placement': 'Purgatory' if media.get('in_purgatory') else 'Review' if media.get('in_review') else 'Main' if media.get('in_all') else 'Library'}

    def _checked_image(self, media, root):
        path = (self.store.root / media['stored_rel']).resolve()
        if not path.is_relative_to(root):
            raise ValueError('Image is outside the library.')
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Original image missing or outside library.')
        return path, (info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def _stamp(self, media):
        return self._checked_image(media, self.store.root.resolve())[1]

    def _run(self, ident, sets, candidates, query, query_bytes, revision, owner, scan=False):
        import sqlite3
        started = time.monotonic()
        self.cache_hits = self.encoded_images = 0
        coverage=[]
        photoshoot = self.jobs[ident]['matching_mode'] == 'photoshoot'
        grouped = {mid for group in sets for mid in group.get('media_ids', [])}
        held = self.contexts[ident].get('held_ids', set())
        ungrouped = [mid for mid in candidates if mid not in grouped and mid not in held]
        try:
            if not candidates or (scan and (not ungrouped or not grouped.intersection(candidates))):
                self.update(ident, phase='No ungrouped images to scan' if scan and not ungrouped else 'No existing Set images to compare' if scan else 'No library images to compare', unsearchable_sets=len(sets), indexed_images=0)
                return
            self._prepare(ident)
            if photoshoot:
                self._prepare_scene(ident)
            self._check_cancel(ident)
            issues = [];vectors = {};scenes = {}
            self.vector_cache = {mid: value for mid, value in self.vector_cache.items() if mid in candidates}
            self.scene_vector_cache = {mid: value for mid, value in self.scene_vector_cache.items() if mid in candidates}
            with closing(sqlite3.connect(self.cache / 'embeddings.sqlite')) as db, db:
                db.execute('CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, vector BLOB NOT NULL)')
                self.update(ident, phase='Checking scene cache; indexing new Photoshoot images' if photoshoot else 'Checking image cache; indexing new library images', done=0, total=len(candidates))
                root = self.store.root.resolve()
                for index, (mid, media) in enumerate(candidates.items()):
                    self._check_cancel(ident)
                    before=None;encoded_before=self.encoded_images
                    try:
                        # Share one checked path and stamp across both lookups. Recheck even on cache hits.
                        path, before = self._checked_image(media, root)
                        vector = self._vector(db, media, path, before, count=not photoshoot)
                        scene = self._vector(db, media, path, before, scene=True) if photoshoot else None
                        if (path, before) != self._checked_image(media, root):
                            raise ValueError('Image changed during matching.')
                        vectors[mid] = vector
                        if photoshoot:
                            scenes[mid] = scene
                        self.contexts[ident]['stamps'][mid] = before
                        coverage.append({'media_id':mid,'sha256':media.get('sha256'),'stamp':before,'recipes':[self.MODEL_SHA]+([self.SCENE_RECIPE] if photoshoot else []),'status':'completed','retrieval':'computed' if self.encoded_images>encoded_before else 'cached','implementation':'outfit-matcher-v1'})
                    except Exception as exc:
                        issues.append({'media_id': mid, 'message': str(exc)})
                        coverage.append({'media_id':mid,'sha256':media.get('sha256'),'stamp':before,'recipes':[self.MODEL_SHA]+([self.SCENE_RECIPE] if photoshoot else []),'status':'failed','error':str(exc),'implementation':'outfit-matcher-v1'})
                    if (index + 1) % 32 == 0:
                        db.commit()
                        if hasattr(self.store,'tracking'):self.store.tracking.coverage(coverage)
                        coverage=[]
                    self.update(ident, done=index+1, cached_images=self.cache_hits, new_images=self.encoded_images)
                db.commit()
                if hasattr(self.store,'tracking'):self.store.tracking.coverage(coverage)
                coverage=[]
                target_ids = [mid for mid in vectors if not scan or mid in grouped]
                matrix = self.np.stack([vectors[mid] for mid in target_ids]) if target_ids else None
                scene_matrix = self.np.stack([scenes[mid] for mid in target_ids]) if photoshoot and target_ids else None
                target = self.contexts[ident].get('target_set_id') if scan else None
                def compare(views, scene_views=None, outfit_top=None):
                    if matrix is None:
                        return {}
                    values = views @ matrix.T
                    if photoshoot:
                        if outfit_top is not None:
                            # Keep Outfit's own best orientation before scene weighting.
                            best = self.np.clip(values.max(axis=0), -1, 1)
                            outfit_top.extend(target_ids[i] for i in self.np.flatnonzero(best >= best.max() - 1e-6))
                        # Score each orientation coherently before taking the best one.
                        # Setting and surrounding detail outweigh clothing; no skin/face classifier.
                        values = .10 * values + .55 * (scene_views[:, 0] @ scene_matrix[:, 0].T) + .35 * (scene_views[:, 1] @ scene_matrix[:, 1].T)
                    values = self.np.clip(values.max(axis=0), -1, 1)
                    if target:
                        return values
                    return {mid: float(values[i]) for i, mid in enumerate(target_ids)}
                def query_scores(item, data=None, outfit_top=None):
                    self._check_cancel(ident)
                    if item and item['id'] not in vectors:
                        raise ValueError('A query or selected example could not be checked. Check its original file or remove the example.')
                    vector = vectors[item['id']] if item else self._uploaded_vector(data)
                    views = self._orientations(db, item, data, vector)
                    scene_views = None
                    if photoshoot:
                        self._check_cancel(ident)
                        scene = scenes[item['id']] if item else self._uploaded_vector(data, scene=True)
                        scene_views = self._orientations(db, item, data, scene, scene=True)
                    return compare(views, scene_views, outfit_top)
                results = [];individuals = [];scan_results = []
                if scan:
                    self.update(ident, phase='Checking non-set images against existing Sets', done=0, total=len(ungrouped))
                    targets = [s for s in sets if s['id'] == target] if target else sets
                    # Context only. Never add a competing Set to the authorized results.
                    peers = set()
                    hints = {}
                    memberships = {}
                    if photoshoot and not target:
                        for group in sets:
                            for k in group['media_ids']:
                                if k in vectors:
                                    eligible = not (group.get('in_purgatory') or k in held or candidates[k].get('in_purgatory'))
                                    memberships[k] = group['id'] if eligible and k not in memberships else None
                    if target and not targets[0].get('in_purgatory'):
                        peers = {k for s in sets if s['id'] != target and not s.get('in_purgatory')
                                 for k in s['media_ids'] if k in vectors and k not in held
                                 and not candidates[k].get('in_purgatory')}
                    if target:
                        # Keep the same matrix and angles. Only the requested Set needs Python scores.
                        members = set(targets[0]['media_ids'])
                        peers.difference_update(members)
                        columns = [(i,k) for i,k in enumerate(target_ids) if k in members]
                        outside = self.np.array([i for i,k in enumerate(target_ids) if k in peers], dtype=self.np.intp)
                    for index, mid in enumerate(ungrouped):
                        self._check_cancel(ident)
                        if mid in vectors:
                            try:
                                top = [] if memberships else None
                                scores = query_scores(candidates[mid], outfit_top=top)
                                if target:
                                    values = scores
                                    scores = {k: float(values[i]) for i,k in columns}
                                ranked = self._rank_sets(targets, scores, vectors)
                                if peers and ranked and float(values[outside].max()) - ranked[0]['score'] >= .025:
                                    hints[mid] = {'higher_elsewhere': True}
                                if top and len(ranked) > 1 and ranked[0]['score'] - ranked[1]['score'] > 1e-6:
                                    # Abstain on a tie, shared winner or unavailable evidence.
                                    leaders = {memberships[k] for k in top}
                                    leader = next(iter(leaders)) if len(leaders) == 1 else None
                                    if leader and leader != ranked[0]['set_id'] and memberships.get(ranked[0]['matches'][0]) == ranked[0]['set_id']:
                                        choice = next((i for i,r in enumerate(ranked,1) if r['set_id'] == leader), 'outside')
                                        hints[mid] = {'outfit_choice': choice}
                                row = self._description(candidates[mid])
                                row.update(results=ranked, stronger=self._stronger_lead(ranked))
                                scan_results.append(row)
                            except Exception as exc:
                                issues.append({'media_id': mid, 'message': str(exc)})
                        if (index + 1) % 16 == 0:
                            db.commit()
                        self.update(ident, done=index+1)
                    scan_results.sort(key=lambda row: (not row['stronger'], -(row['results'][0]['score'] if row['results'] else -1), row['media_id']))
                else:
                    self.update(ident, phase='Comparing setting, surrounding details and outfit' if photoshoot else 'Analyzing query outfit and orientation', done=0, total=0)
                    scores = query_scores(query, query_bytes)
                    evidence = [scores]
                    context = self.contexts[ident]
                    for mid in context['example_ids']:
                        if mid == context['query_id']:
                            continue
                        evidence.append(query_scores(candidates[mid]))
                    for data in context['example_bytes']:
                        evidence.append(query_scores(None, data))
                    if len(evidence)>1:
                        # Preserve a strong angle while rewarding agreement across outfit examples.
                        scores = {mid: .75*max(e[mid] for e in evidence)+.25*sum(e[mid] for e in evidence)/len(evidence) for mid in scores}
                    results = self._rank_sets(sets, scores)
                    for mid in ungrouped:
                        if mid in scores and mid != self.contexts[ident]['query_id'] and mid not in self.contexts[ident]['example_ids']:
                            item = self._description(candidates[mid]);item['score'] = scores[mid];individuals.append(item)
                    individuals.sort(key=lambda row: (-row['score'], row['media_id']))
            self._check_cancel(ident)
            with self.store.lock:
                if self.store.revision != revision:
                    live_sets = [s for s in self.store.data.get('sets', []) if s.get('character_id') == owner and s.get('kind', 'set') == 'set']
                    live_media = {m['id']: m for m in self.store.data['media'] if m.get('character_id') == owner and m.get('media_type', 'image') == 'image'}
                    if self._catalog_signature(sets, candidates) != self._catalog_signature(live_sets, live_media):
                        raise ValueError('Set images changed during search. Run the search again to refresh results.')
            searchable_sets = sum(any(mid in vectors for mid in group.get('media_ids', [])) for group in sets)
            if scan and hints and not issues and searchable_sets == len(sets):
                self.contexts[ident].update(hint_revision=revision, scan_hints=hints)
            self.update(ident, results=results, individual_results=individuals, scan_results=scan_results,
                        query_sets=[{'set_id': group['id'], 'name': group['name']} for group in sets if self.contexts[ident]['query_id'] in group.get('media_ids', [])],
                        issues=issues, unsearchable_sets=len(sets)-searchable_sets, indexed_images=len(vectors),
                        phase=f"Scanned {len(scan_results)} non-set images against {searchable_sets} Sets" if scan else f"Compared {len(vectors)} library images across {searchable_sets} Sets and {len(individuals)} ungrouped images")
        except InterruptedError as exc:
            self.update(ident, cancelled=True, phase=str(exc))
        except Exception as exc:
            self.update(ident, error=str(exc), phase='Set search could not finish')
        finally:
            try:
                if coverage and hasattr(self.store,'tracking'):self.store.tracking.coverage(coverage)
            except Exception as exc:
                self.update(ident,error='Could not persist analysis coverage: '+str(exc))
            self.update(ident, running=False, elapsed_seconds=round(time.monotonic()-started, 2))

    def _completed(self, ident):
        job = self.jobs.get(ident)
        if not job or job['running'] or job.get('error') or job.get('cancelled'):
            raise ValueError('Run a complete search before assigning images.')
        return job, self.contexts[ident]

    def _validate_match_media(self, context, mid):
        expected = context['media'].get(mid)
        current = self.store.media_item(mid)
        if (not current or not expected or any(current.get(k) != expected.get(k) for k in ('character_id', 'stored_rel', 'sha256', 'media_type'))
                or self._stamp(current) != context['stamps'].get(mid)):
            raise ValueError('A matching image changed or was removed. Search again before assigning it.')
        return current

    def assign_scan(self, body, under_review=False):
        ident, mid, sid = str(body.get('job_id', '')), str(body.get('media_id', '')), str(body.get('set_id', ''))
        with self.lock, self.store.lock:
            job, context = self._completed(ident)
            if 'photoshoot_number' in body:
                # A guided review may only narrow an ordinary scan confirmation.
                key = self._return_key(body)
                if (body.get('scan_instance') != self.scan_instance or self.scan_returns.get(key) != ident
                        or body.get('compare_photo') != mid or context.get('return_revision') != self.store.revision
                        or job.get('issues') or job.get('unsearchable_sets')):
                    raise ValueError('This Outfit review changed. Return to Photoshoot.')
                self._check_photoshoot(body, ident)
            row = next((r for r in job['scan_results'] if r['media_id'] == mid), None)
            result = next((r for r in row['results'] if r['set_id'] == sid), None) if row else None
            target = self.store.set_item(sid)
            if not job['scan'] or not result or not target or target.get('character_id') != context['owner']:
                raise ValueError('This scan suggestion is no longer available.')
            self._validate_match_media(context, mid)
            if any(mid in s.get('media_ids', []) for s in self.store.data.get('sets', []) if s.get('kind', 'set') == 'set'):
                raise ValueError('This image already belongs to a Set. It was not moved.')
            for example in result['matches']:
                self._validate_match_media(context, example)
                if example not in target.get('media_ids', []):
                    raise ValueError('The suggested Set changed. Search again before assigning.')
            self.store._check_review_members(context['owner'], [mid])
            previous = self.store.revision
            media = self.store.media_item(mid)
            prior = self.store.review_set_item(sid) if under_review else target
            entry = dict(kind='scan_addition', scan_job=ident, media_id=mid, set_id=sid, held=under_review,
                         filename=media.get('original_name', ''), label=('Hold addition to ' if under_review else 'Add to ') + target['name'],
                         previous=copy.deepcopy(prior), placement=self.store._scan_placement(media),
                         stamp=list(context['stamps'][mid]))
            if under_review:
                item = self.store.hold_set_additions(sid, [mid], scan_undo=entry)
            else:
                item = self.store.update_set(sid, add_media_ids=[mid], preserve_placement=True, scan_undo=entry)
            return dict(copy.deepcopy(item), last_addition=self._addition(entry),
                        patch=self.store._scan_patch(previous, entry))

    def create_from_matches(self, body, under_review=False):
        ident = str(body.get('job_id', ''))
        ids = body.get('media_ids', [])
        if not isinstance(ids, list) or not ids or any(not isinstance(mid, str) for mid in ids):
            raise ValueError('Select matching library images first.')
        ids = list(dict.fromkeys(ids))
        with self.lock, self.store.lock:
            job, context = self._completed(ident)
            if job['scan']:
                raise ValueError('Use individual image matching to create a Set.')
            available = {r['media_id'] for r in job['individual_results']}
            if not set(ids).issubset(available):
                raise ValueError('Selected images are not in these search results.')
            query_id = str(body.get('query_media_id', ''))
            target_id = str(body.get('target_set_id', ''))
            if query_id:
                # Only the query used for this job may be included or anchor a Set.
                if query_id != context.get('query_id'):
                    raise ValueError('Query image does not match this search.')
                self._validate_match_media(context, query_id)
            memberships = [s for s in self.store.data.get('sets', []) if s.get('kind', 'set') == 'set']
            for mid in ids:
                self._validate_match_media(context, mid)
                if any(mid in group.get('media_ids', []) for group in memberships):
                    raise ValueError('A selected image already belongs to a Set. Search again; nothing was moved.')
            if target_id:
                target = self.store.set_item(target_id)
                if not query_id or not target or target.get('character_id') != context['owner'] or query_id not in target.get('media_ids', []):
                    raise ValueError('The query image is no longer in this Set.')
                self.store._check_review_members(context['owner'], ids, target_id if under_review else None)
                if under_review:
                    return self.store.hold_set_additions(target_id, ids)
                return copy.deepcopy(self.store.update_set(target_id, add_media_ids=ids, preserve_placement=True))
            if query_id:
                if any(query_id in group.get('media_ids', []) for group in memberships):
                    raise ValueError('The query already belongs to a Set. Search again to add matches to that Set.')
                ids.append(query_id)
            self.store._check_review_members(context['owner'], ids)
            return copy.deepcopy(self.store.create_set(context['owner'], str(body.get('name', '')), ids,
                                 preserve_placement=True, under_review=under_review, review_id=body.get('review_id')))


class BattleRankings:
    """Personal rankings, atomic vote persistence and resumable per-character rounds."""
    MODEL = 'joint-history-v1'
    FAVORITE_START = 1360.
    REFINE_MODES = ('refine10', 'refine25', 'refine50')
    STARTER_SIZE = 12
    STARTER_PLACED = 8
    def __init__(self, store):
        self.store = store
        self.path = store.root / 'battles.json'
        self.data = None
        self._tracked_batch = None
        self.rng = random.SystemRandom()

    def _load(self):
        if self.data is None:
            self.data = json.loads(self.path.read_text('utf-8')) if self.path.exists() else {'version':1, 'boards':{}}
            if self.data.get('version') != 1 or not isinstance(self.data.get('boards'), dict):
                self.data = None
                raise ValueError('Battle rankings could not be read. Existing rankings have not been replaced.')
            if self.data.get('boards') and self.data.get('rating_model') != self.MODEL:
                try:
                    migrated = copy.deepcopy(self.data)
                    for board in migrated['boards'].values():
                        self._priors(board)
                        self._fit_history(board)
                        board['revision'] = uuid.uuid4().hex
                    migrated['rating_model'] = self.MODEL
                    self._save(migrated)
                except Exception:
                    self.data = None
                    raise
        self._flush_tracking(self.data)
        return self.data

    def _flush_tracking(self, data):
        batch = data.get('_tracking_batch')
        if batch and batch != self._tracked_batch:
            self.store.tracking.ingest(data['_tracking_pending'])
            self._tracked_batch = batch

    def _save(self, data):
        temporary = self.path.with_suffix('.json.tmp')
        try:
            with temporary.open('w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            if self.path.exists():
                if data.get('rating_model') == self.MODEL and (self.data or {}).get('rating_model') != self.MODEL:
                    migration = self.store.backup_dir / 'battles-before-joint-history.json'
                    if not migration.exists():
                        shutil.copy2(self.path, migration)
                if data.get('rating_model') and not (self.data or {}).get('rating_model'):
                    migration = self.store.backup_dir / 'battles-before-placement.json'
                    if not migration.exists():
                        shutil.copy2(self.path, migration)
                shutil.copy2(self.path, self.store.backup_dir / 'battles-previous.json')
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        self.data = data
        try:
            self._flush_tracking(data)
        except Exception as error:
            # The battle already committed. Replay its outbox before the next board write.
            self.store.recent_errors = (self.store.recent_errors + [
                {'operation':'battle_tracking_replay', 'error':str(error), 'at':now_iso()}])[-20:]

    @staticmethod
    def _active_history(board):
        undone = {e.get('vote_id') for e in board.get('history', []) if e.get('type') == 'undo'}
        return [e for e in board.get('history', []) if e.get('type') == 'vote' and e.get('id') not in undone]

    def _priors(self, board):
        """Freeze pre-log evidence, NOT the latest rating that already includes the log.

        Earliest before-values include older unlogged battles. Even an undone first
        event supplies the correct starting point. New entries use 1200/350,
        with any recorded one-time favorite preference applied explicitly.
        """
        if 'history_priors' in board:
            return board['history_priors']
        priors = {}
        for event in board.get('history', []):
            if event.get('type') == 'starting_preferences':
                for ident, change in event.get('changes', {}).items():
                    priors[ident] = dict(change['after'])
                continue
            if event.get('type') != 'vote':
                continue
            for ident, score in zip((event['left'], event['right']), event['before']):
                priors.setdefault(ident, {'rating':score['rating'], 'rd':score['rd']})
        for ident in board['ratings']:
            score = self._score(board, ident)
            priors.setdefault(ident, {'rating':score['rating'], 'rd':score['rd']})
        board['history_priors'] = priors
        return priors

    def _starting_preferences(self, board, entries, kind):
        """Freeze a modest favorite hint once, without inventing votes/confidence.

        Early existing entries can use the hint only when their original prior
        was the neutral new-image prior. Legacy evidence and developed rankings
        are never replaced. Observed non-favorites are frozen too: toggling a
        favorite later cannot repeatedly boost a rating.
        """
        if kind != 'images':
            return False
        priors = self._priors(board)
        observed = board.setdefault('starting_preferences', {})
        changes = {}
        at = now_iso()
        for ident, entry in entries.items():
            if ident in observed or entry.get('duo_side') or 'trio_face' in entry:
                continue
            score = self._score(board, ident)
            prior = priors.get(ident, {'rating':1200., 'rd':350.})
            favorite = bool(entry.get('favorite'))
            apply = (favorite and score['played'] <= 4 and
                     self._quality(score) in ('Unrated', 'Provisional') and
                     prior['rating'] == 1200. and prior['rd'] == 350.)
            observed[ident] = {'version':1, 'at':at, 'favorite':favorite, 'applied':apply}
            if apply:
                updated = {'rating':self.FAVORITE_START, 'rd':350.}
                changes[ident] = {'before':dict(prior), 'after':dict(updated)}
                priors[ident] = updated
        if changes:
            board.setdefault('history', []).append({'id':uuid.uuid4().hex, 'type':'starting_preferences',
                'version':1, 'at':at, 'source':'favorite', 'changes':changes})
        return any(ident in board['ratings'] for ident in changes)

    @staticmethod
    def _sparse_inverse_diagonal(diagonal, edges):
        """Exact-to-solver-tolerance inverse diagonal with bounded NumPy batches.

        CSR gathers avoid an n-by-n allocation and Python edge loops. Each RHS
        has the same 1e-18 squared residual tolerance as the established PCG.
        No stochastic approximation or change to the rating/uncertainty model.
        """
        import numpy as np
        d = np.asarray(diagonal, dtype=np.float64)
        n = len(d)
        a = np.fromiter((e[0] for e in edges), dtype=np.intp)
        b = np.fromiter((e[1] for e in edges), dtype=np.intp)
        w = np.fromiter((e[2] for e in edges), dtype=np.float64)
        order = np.argsort(np.concatenate((a, b)), kind='stable')
        rows = np.concatenate((a, b))[order]
        columns = np.concatenate((b, a))[order]
        weights = np.concatenate((w, w))[order]
        nodes, starts = np.unique(rows, return_index=True)
        # Bound the largest gather to 16 MiB, even for a very dense vote graph.
        batch = max(1, min(32, (16 * 1024 * 1024) // max(8, 8 * len(rows))))
        # Validate once. Non-raising take can then reuse the output buffer
        # without changing any index or allocating a copy at every iteration.
        if columns.size and (columns.min() < 0 or columns.max() >= n):
            raise ValueError('Invalid sparse indices.')
        answer = np.empty(n, dtype=np.float64)
        for first in range(0, n, batch):
            selected = np.arange(first, min(first + batch, n))
            size = len(selected)
            gather = np.empty((len(columns), size), dtype=np.float64)
            x = np.zeros((n, size), dtype=np.float64)
            residual = np.zeros_like(x)
            residual[selected, np.arange(size)] = 1.
            direction = residual / d[:, None]
            product = np.sum(residual * direction, axis=0)
            active = np.ones(size, dtype=bool)
            for _ in range(max(20, n * 2)):
                hd = d[:, None] * direction
                np.take(direction, columns, axis=0, out=gather, mode='clip')
                gather *= weights[:, None]
                hd[nodes] -= np.add.reduceat(gather, starts, axis=0)
                denominator = np.sum(direction * hd, axis=0)
                if np.any(denominator[active] <= 0):
                    raise ValueError('Historical uncertainty solver failed; no vote has been saved.')
                alpha = np.divide(product, denominator, out=np.zeros(size), where=active)
                x += direction * alpha
                residual -= hd * alpha
                active = np.sum(residual * residual, axis=0) > 1e-18
                if not active.any():
                    break
                z = residual / d[:, None]
                updated = np.sum(residual * z, axis=0)
                beta = np.divide(updated, product, out=np.zeros(size), where=active)
                direction = z + direction * beta
                direction[:, ~active] = 0.
                product = updated
            else:
                raise ValueError('Historical uncertainty did not converge; no vote has been saved.')
            answer[selected] = x[selected, np.arange(size)]
            del gather
        if not np.isfinite(answer).all() or (answer <= 0).any():
            raise ValueError('Invalid historical uncertainty; no vote has been saved.')
        return answer.tolist()

    @staticmethod
    def _inverse_diagonal(diagonal, edges):
        """Exact dense Cholesky inverse diagonal for medium-sized boards.

        Factor once instead of running one iterative solve per rated entry.
        Keep sparse PCG for large boards to bound dense memory and cubic work.
        No change to priors, evidence, convergence or uncertainty semantics.
        """
        n = len(diagonal)
        # Reuse one native factorization. NumPy also ships with the local matcher;
        # the established pure-Python solver remains available without it.
        if not edges:return [1/value for value in diagonal]
        # Large, lightly played boards also benefit from a single factorization.
        # Keep the same upper memory bound and small-board Python fallback.
        if 24 <= n <= 2048 and (n >= 200 or len(edges)>=n*3):
            try:
                import numpy as np
                matrix=np.diag(np.asarray(diagonal,dtype=np.float64))
                for a,b,weight in edges:
                    matrix[a,b]-=weight;matrix[b,a]-=weight
                lower=np.linalg.cholesky(matrix)
                inverse=np.linalg.solve(lower,np.eye(n))
                values=np.sum(inverse*inverse,axis=0)
                if np.isfinite(values).all() and (values>0).all():return values.tolist()
            except (ImportError,ValueError,ArithmeticError):
                pass
        if n > 2048:
            try:
                return BattleRankings._sparse_inverse_diagonal(diagonal, edges)
            except ImportError:
                pass  # Compatibility fallback when NumPy is unavailable.
        if not 24 <= n <= 384 or len(edges) < n * 3:
            return None
        lower = [[0.] * n for _ in range(n)]
        for i, value in enumerate(diagonal):
            lower[i][i] = value
        for a, b, weight in edges:
            lower[max(a,b)][min(a,b)] -= weight
        for i, row in enumerate(lower):
            for j in range(i):
                other = lower[j]
                row[j] = (row[j] - sum(row[k]*other[k] for k in range(j))) / other[j]
            pivot = row[i] - sum(row[k]*row[k] for k in range(i))
            if not math.isfinite(pivot) or pivot <= 0:
                return None  # Retain the established solver on numerical failure.
            row[i] = math.sqrt(pivot)
        inverse = [[0.] * n for _ in range(n)]
        for i, row in enumerate(lower):
            inverse[i][i] = 1 / row[i]
            for j in range(i):
                inverse[i][j] = -sum(row[k]*inverse[k][j] for k in range(j,i)) / row[i]
        return [sum(inverse[k][i]**2 for k in range(i,n)) for i in range(n)]

    def _fit_during_vote(self,board):
        """Fit a private board while allowing unrelated library reads/writes.

        Called by battle actions with one store-lock acquisition. Optimistic
        validation discards the private fit if either persisted state changed.
        """
        revision=self.store.revision;previous=self.data;started=time.perf_counter()
        self.store.lock.release()
        try:self._fit_history(board)
        finally:self.store.lock.acquire()
        self.store.record_timing('battle_fit',time.perf_counter()-started)
        if revision!=self.store.revision or self.data is not previous:
            raise ValueError('Library or battles changed during calculation. Refresh and retry; this vote was not saved.')

    def _fit_history(self, board, confidence=True):
        """Regularized joint Bradley-Terry fit; a tie is one half-result.

        Fixed Gaussian priors anchor the scale; each active vote enters once.
        Newton/PCG solves the sparse convex problem. Marginal Laplace variances
        include opponent uncertainty (not just the Hessian diagonal). No numeric
        dependencies or arbitrary re-awarding of old Elo gains are needed.
        """
        priors = self._priors(board)
        events = self._active_history(board)
        ids = sorted(set(board['ratings']) | {e[k] for e in events for k in ('left','right')})
        if not ids:
            return
        scale = 400 / math.log(10)
        index = {ident:i for i,ident in enumerate(ids)}
        n = len(ids)
        means, precision = [], []
        for ident in ids:
            prior = priors.setdefault(ident, {'rating':1200., 'rd':350.})
            means.append((prior['rating'] - 1200) / scale)
            precision.append((scale / max(50., min(350., prior['rd']))) ** 2)
        aggregated = {}
        for event in events:
            a, b = index[event['left']], index[event['right']]
            value = {'left':1., 'right':0., 'tie':.5}[event['outcome']]
            if a > b:
                a, b, value = b, a, 1-value
            count, wins = aggregated.get((a,b), (0,0.))
            aggregated[a,b] = (count+1, wins+value)
        pairs = [(a,b,count,wins) for (a,b),(count,wins) in sorted(aggregated.items())]

        def system(x, *, loss_only=False):
            # Backtracking only compares losses. Do not rebuild the weighted
            # graph for every rejected step. Keep the original summation order.
            if not loss_only:
                diagonal = list(precision)
                gradient = [precision[i]*(x[i]-means[i]) for i in range(n)]
                edges = []
            loss = sum(.5*precision[i]*(x[i]-means[i])**2 for i in range(n))
            for a,b,count,wins in pairs:
                difference = x[a]-x[b]
                if not loss_only:
                    probability = 1 / (1 + math.exp(-max(-40.,min(40.,difference))))
                    residual = count*probability-wins
                    gradient[a] += residual; gradient[b] -= residual
                    weight = count*probability*(1-probability)
                    diagonal[a] += weight; diagonal[b] += weight
                    edges.append((a,b,weight))
                loss += count*(max(difference,0)+math.log1p(math.exp(-abs(difference))))-wins*difference
            if loss_only:
                return loss
            return loss, gradient, diagonal, edges

        def solve(rhs, diagonal, edges):
            # Symmetric positive definite: positive prior precision fixes even
            # disconnected components and perfectly one-sided win records.
            result = [0.]*n
            residual = list(rhs)
            direction = [residual[i]/diagonal[i] for i in range(n)]
            product = sum(residual[i]*direction[i] for i in range(n))
            threshold = max(1e-22, sum(v*v for v in rhs)*1e-18)
            for _ in range(max(20,n*2)):
                if sum(v*v for v in residual) <= threshold:
                    break
                hd = [diagonal[i]*direction[i] for i in range(n)]
                for a,b,weight in edges:
                    hd[a] -= weight*direction[b]; hd[b] -= weight*direction[a]
                denominator = sum(direction[i]*hd[i] for i in range(n))
                if denominator <= 0:
                    raise ValueError('Historical rating solver failed; no vote has been saved.')
                alpha = product/denominator
                result = [result[i]+alpha*direction[i] for i in range(n)]
                residual = [residual[i]-alpha*hd[i] for i in range(n)]
                z = [residual[i]/diagonal[i] for i in range(n)]
                updated = sum(residual[i]*z[i] for i in range(n))
                beta = updated/product
                direction = [z[i]+beta*direction[i] for i in range(n)]
                product = updated
            return result

        x = list(means)  # deterministic; the saved current ratings are NOT evidence
        for _ in range(40):
            loss, gradient, diagonal, edges = system(x)
            if max(abs(g) for g in gradient) < 1e-8:
                break
            step = solve(gradient, diagonal, edges)
            factor = 1.
            while factor > 1e-8:
                candidate = [x[i]-factor*step[i] for i in range(n)]
                if system(candidate, loss_only=True) <= loss+1e-12:
                    break
                factor *= .5
            x = candidate
        _, gradient, diagonal, edges = system(x)
        if max(abs(g) for g in gradient) > 1e-5:
            raise ValueError('Historical ratings did not converge; no vote has been saved.')
        variances = self._inverse_diagonal(diagonal, edges) if confidence else None
        for ident,i in index.items():
            if ident not in board['ratings']:
                continue
            score = board['ratings'][ident]
            score['rating'] = 1200 + scale*x[i]
            if confidence:
                if variances is None:
                    unit = [0.]*n; unit[i] = 1.
                    variance = solve(unit,diagonal,edges)[i]
                else:
                    variance = variances[i]
                score['rd'] = max(50., min(350., scale*math.sqrt(max(0.,variance))))

    @staticmethod
    def _score(board, ident):
        prior = board.get('history_priors', {}).get(ident, {'rating':1200., 'rd':350.})
        score = dict(board['ratings'].get(ident, {**prior, 'played':0, 'wins':0, 'ties':0, 'losses':0}))
        # Retain old Elo scores; their uncertainty is only an initial estimate.
        score.setdefault('rd', max(160., 350. / math.sqrt(1 + score['played']/3)))
        score.setdefault('opponents', {})
        score.setdefault('last_seen', 0)
        return score

    @staticmethod
    def _quality(score):
        varied = len(score.get('opponents', {}))
        if not score['played']:
            return 'Unrated'
        if score['played'] < 3 or varied < 3 or score['rd'] > 220:
            return 'Provisional'
        if score['played'] >= 12 and varied >= 8 and score['rd'] <= 85:
            return 'Established'
        return 'Developing'

    @staticmethod
    def _glicko(rating, rd, games):
        """Glickman original Glicko, static preferences: no inactivity inflation.
        games contains pre-update (opponent rating, RD, result) tuples.
        https://www.glicko.net/glicko/glicko.pdf ; a one-vote rating period.
        """
        q = math.log(10)/400
        information = evidence = 0.
        for other_rating, other_rd, outcome in games:
            g = 1/math.sqrt(1 + 3*q*q*other_rd*other_rd/(math.pi*math.pi))
            expected = 1/(1+10**max(-12., min(12., -g*(rating-other_rating)/400)))
            information += q*q*g*g*expected*(1-expected)
            evidence += g*(outcome-expected)
        precision = 1/(rd*rd) + information
        return rating + q*evidence/precision, max(50., math.sqrt(1/precision))

    @staticmethod
    def _trio_recipes(group):
        recipes = group.get('after_hours_trios')
        if not isinstance(recipes, dict):
            return
        for key, recipe in recipes.items():
            if isinstance(key, str) and re.fullmatch(r'[0-9a-f]{32}', key) and valid_trio_recipe(recipe):
                yield key, recipe

    def _entries(self, owner, kind):
        media = {m['id']:m for m in self.store.data['media'] if m.get('character_id') == owner
                 and (kind=='sets' or m.get('media_type') != 'video') and not m.get('in_review') and not m.get('in_purgatory')}
        groups=[g for g in self.store.data.get('sets',[]) if g.get('character_id')==owner and g.get('kind','set')=='set']
        if kind == 'images':
            memberships,captains={},{}
            for group in groups:
                label={'id':group['id'],'name':group.get('name','Set')}
                for ident in group.get('media_ids',[]):memberships.setdefault(ident,[]).append(label)
                captain=self._captain(owner,group,media)
                if captain:captains.setdefault(captain,[]).append(label)
            entries = {ident:{'id':ident, 'name':m.get('original_name',m.get('filename','Image')), 'images':[ident], 'count':1,
                           'favorite':bool(m.get('favorite')),
                           'categories':list(m.get('categories',[])), 'flagged_for_removal':bool(m.get('flagged_for_removal')),
                           'sets':memberships.get(ident,[]),'captain_sets':captains.get(ident,[])}
                    for ident,m in media.items() if self.store._in_main(m)}
            claimed = set()
            for kind_name in ('duo', 'trio'):
                for group in groups:
                    if group.get('in_purgatory'):
                        continue
                    recipes = set_duo_recipes(group) if kind_name == 'duo' else self._trio_recipes(group)
                    for recipe_id, recipe in recipes:
                        if not isinstance(recipe, dict) or type(recipe.get('version')) is not int or recipe['version'] != 1:
                            continue
                        sides = recipe.get('media_ids')
                        count = 2 if kind_name == 'duo' else 3
                        if (not isinstance(sides, list) or len(sides) != count
                                or any(not isinstance(mid, str) or not mid for mid in sides)
                                or len(set(sides)) != count or claimed.intersection(sides)
                                or self.store._set_photo_problem(group, sides, media)):
                            continue
                        ident = kind_name + ':' + uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(sorted(sides))).hex
                        claimed.update(sides)
                        for mid in sides:
                            entries.pop(mid, None)
                        details = {'duo_side':'front'} if kind_name == 'duo' else {
                            'trio_face':0, 'recipe_id':recipe_id,
                            'crops':copy.deepcopy(recipe['crops']),
                        }
                        entries[ident] = {
                            **details, 'id':ident, 'name':recipe['name'] if kind_name == 'trio' else group.get('name', 'Set'),
                            'images':list(sides), 'count':count, 'preview_id':sides[0],
                            'favorite':any(media[mid].get('favorite') for mid in sides),
                            'categories':list(dict.fromkeys(c for mid in sides for c in media[mid].get('categories', []))),
                            'flagged_for_removal':False, 'sets':[{'id':group['id'], 'name':group.get('name', 'Set')}],
                            'captain_sets':[label for mid in sides for label in captains.get(mid, [])],
                        }
            return entries
        entries = {}
        for group in groups:
            if group.get('in_purgatory'):continue
            images = list(dict.fromkeys(i for i in group.get('media_ids',[]) if i in media))
            if not images:continue
            cover = group.get('cover_media_id')
            if cover in images:images.remove(cover);images.insert(0,cover)
            entries[group['id']] = {'id':group['id'], 'name':group.get('name','Set'), 'images':images, 'count':len(images),
                                    'categories':list(group.get('categories',[])), 'captain_id':self._captain(owner,group,media),
                                    'preview_id':self._captain(owner,group,media) or images[0],
                                    'video_ids':[i for i in images if media[i].get('media_type')=='video']}
            entries[group['id']]['video_count']=len(entries[group['id']]['video_ids'])
            entries[group['id']]['image_count']=len(images)-entries[group['id']]['video_count']
        return entries

    def _seed_duos(self, board, entries, owner):
        """Freeze the stronger side once. Its original votes keep their original identities."""
        events = []
        for ident, entry in entries.items():
            if (not entry.get('duo_side') and 'trio_face' not in entry) or ident in board['ratings']:
                continue
            priors = self._priors(board)
            sides = entry['images']
            slots = self.store.character(owner).get('battle_slots', {})
            scores = {mid:self._score(board, slots.get(mid, mid)) for mid in sides}
            source = max(sorted(sides), key=lambda mid:(scores[mid]['rating'], scores[mid]['played'], -scores[mid]['rd']))
            seed = copy.deepcopy(scores[source])
            board['ratings'][ident] = seed
            priors[ident] = {k:seed[k] for k in ('rating', 'rd')}
            at = now_iso()
            kind = 'trio' if 'trio_face' in entry else 'duo'
            origin = {
                'type':kind + '_seed', 'version':1, 'at':at, 'character_id':owner, 'entry_id':ident, 'set_id':entry['sets'][0]['id'],
                'media_ids':list(sides), 'source_id':source,
                'sources':{mid:{k:s[k] for k in ('rating','rd','played')} for mid,s in scores.items()},
                'inherited':copy.deepcopy(seed),
            }
            board.setdefault('history', []).append(origin)
            events.append(self.store._tracking_event('battle.' + origin['type'], ident, {
                **origin, 'actor':'system', 'provenance':'derived', 'model':self.MODEL}))
            board.setdefault('rating_paths', {})[ident] = [[board.get('path_clock', 0), at,
                round(seed['rating'], 1), round(seed['rd'], 1), seed['played'], kind.title() + ' formed']]
        return events

    def _refresh_duo_pair(self, board, entries, aliases):
        """Replace obsolete opponents on refresh, never while accepting a vote."""
        session = board.get('session') or {}
        pair = session.get('pair')
        if not pair:
            return False
        missing = [pair[k] for k in ('left','right') if pair[k] not in entries]
        if not any(mid in aliases or mid.startswith(('duo:', 'trio:')) for mid in missing):
            return False
        if 'challenge_return' in session:
            left, right = (aliases.get(pair[k], pair[k]) for k in ('left','right'))
            if left != right and all(mid in entries and self._in_scope(entries[mid],session,True) for mid in (left,right)):
                session['pair'] = {**pair, 'left':left, 'right':right, 'id':uuid.uuid4().hex}
                return True
            session = board['session'] = session['challenge_return']
        target = session.get('target_id')
        if target and target not in entries:
            if target in aliases:
                session['target_id'] = aliases[target]
            else:
                self._finish_focus(session)
        session['pair'] = self._pair(board,entries) if not session['limit'] or session['done'] < session['limit'] else None
        return True

    def _captain(self, owner, group, media):
        collection=self.store.character(owner).get('collection') or {}
        # Legacy data did not distinguish a chosen captain from an automatic cover.
        if collection.get('captain_schema')!=2:return None
        saved=collection.get('captains',{}).get(group['id'])
        return saved if saved in group.get('media_ids',[]) and saved in media and media[saved].get('media_type')!='video' else None

    def _sync_cards(self, board, entries):
        """Observe eligibility, never infer unrecorded historical ranks."""
        eligible={i:e for i,e in entries.items() if not e.get('flagged_for_removal')}
        now=now_iso();cards=board.get('cards')
        if cards is None:
            cards=board['cards']={'started_at':now,'eligible':list(eligible),'arrivals':{},'leaders':{},'best':{}}
        previous=set(cards['eligible'])
        for ident in set(eligible)-previous:
            cards['arrivals'][ident]={'at':now,'token':uuid.uuid4().hex,'seen':False}
        cards['eligible']=list(eligible)
        rows=self._ranked_rows(board,entries)
        qualified=sum(not r['provisional'] for r in rows)>=10
        for row in rows:
            if not row['provisional']:
                best=cards['best'].setdefault(row['id'],{'rating':row['rating'],'position':row.get('position'),'at':now})
                if row['rating']>best['rating']:best.update(rating=row['rating'],at=now)
                if row.get('position'):best['position']=min(best.get('position') or row['position'],row['position'])
            if qualified and row['leader'] and row['rating_status']=='Established' and row['id'] in eligible:
                cards['leaders'].setdefault(row['id'],now)
        return cards

    def _card_metadata(self, board, rows, owner, kind):
        person=self.store.character(owner)
        cards=board.get('cards') or {};collection=person.get('collection') or {};prefs=collection.get('titles',{})
        jersey_eligible=person['name'].strip().casefold() in ('mikayla','mikayla demaiter')
        edition_pool_qualified=sum(not r['provisional'] for r in rows)>=10
        for row in rows:
            row['arrival']=copy.deepcopy(cards.get('arrivals',{}).get(row['id']))
            row['best_recorded']=copy.deepcopy(cards.get('best',{}).get(row['id']))
            row['titles']=[]
            at=cards.get('leaders',{}).get(row['id'])
            if at and not row.get('leader'):
                row['titles'].append({'id':'former_number_one','name':'Former #1','at':at,'detail':'Recorded as outright #1 with Established confidence in a pool of at least 10 placed '+kind+'.'})
            # Captain lettering is only for eligible main images, never set cards.
            if kind=='images' and row.get('captain_sets'):
                row['titles'].append({'id':'team_captain','name':'Captain','detail':'Captain of '+', '.join(g['name'] for g in row['captain_sets'])})
            # Collection preferences use the displayed photo's public ID.
            key = 'set:'+row['id'] if kind == 'sets' else row.get('photo_id', row['id'])
            row['automatic_title_ids']=[t['id'] for t in row['titles']]
            overrides=collection.get('title_overrides',{}).get(key,{})
            allowed={'former_number_one':'Former #1',**({'team_captain':'Captain'} if kind=='images' else {})}
            row['title_overrides']={i:v for i,v in overrides.items() if i in allowed and v in ('grant','suppress')}
            for ident,name in allowed.items():
                value=row['title_overrides'].get(ident)
                if value=='suppress':row['titles']=[t for t in row['titles'] if t['id']!=ident]
                elif value=='grant' and ident not in row['automatic_title_ids']:
                    row['titles'].append({'id':ident,'name':name,'detail':'Manually restored in title corrections.','manual':True})
            row['titles'].sort(key=lambda t:0 if t['id']=='former_number_one' else 1)
            row['title_choice']=prefs.get(key,'auto')
            automatic=[]
            if row.get('leader') and row.get('rating_status')=='Established' and edition_pool_qualified:
                automatic.append('number-one')
            if any(t['id']=='former_number_one' for t in row['titles']):
                automatic.append('former-one')
            settings=copy.deepcopy(collection.get('editions',{}).get(key,{}))
            choice=settings.get('choice','auto')
            # Honor an existing explicit title opt-out until an edition is selected.
            if not settings and row['title_choice']=='none':choice='none'
            available=['number-one','former-one']+list(MANUAL_CARD_EDITIONS)
            if jersey_eligible and not row.get('duo_side') and 'trio_face' not in row:
                available.append('demaiter-jersey')
            traits=[t for t in settings.get('traits',([choice] if choice in available else [])) if t in available]
            owned=list(dict.fromkeys(traits+automatic))
            row['owned_editions']=owned
            row['automatic_editions']=automatic
            row['edition_settings']={'choice':choice,'rating_style':'side',
                                     'captain_corner':settings.get('captain_corner','left'),
                                     'show_captain':bool(row.get('captain_sets')),'traits':traits}
            row['available_editions']=available
            row['edition_id']=(automatic[0] if automatic else owned[0] if len(owned)==1 else None) if choice=='auto' else (choice if choice in owned else None)

    @staticmethod
    def _in_scope(entry, session, scheduling=False):
        return (entry['count'] >= session['minimum'] and
                (not session.get('category') or session['category'] in entry.get('categories',[])) and
                (not scheduling or not entry.get('flagged_for_removal')))

    def _placement_candidates(self, board, pool, scores, waiting, rng):
        """Finish a connected starter group, then place small rotating batches.

        Persist identity rather than reselecting the least-played image from the
        whole collection after every vote. Bound each turn so a difficult image
        cannot block new arrivals. Read-only lookahead works on a private copy.
        """
        scheduler = board.setdefault('scheduler', {})
        if scheduler.get('version') != 2:
            scheduler.clear()
            scheduler.update(version=2, batch=[], batch_start={}, rotations={})
        by_id = {e['id']:e for e in pool}
        pending = set(waiting)
        ready = set(by_id) - pending
        calibrating = len(ready) < min(self.STARTER_PLACED, len(pool))
        scheduler['phase'] = 'starter' if calibrating else 'placement'
        if calibrating:
            starter = [i for i in scheduler.get('starter', []) if i in by_id]
            size = min(self.STARTER_SIZE, len(pool))
            # Reuse work already done, including partially placed collections.
            known = sorted((i for i in by_id if i not in starter and scores[i]['played']),
                           key=lambda i:(i not in ready, scores[i]['rd'], -scores[i]['played'], i))
            starter += known[:max(0, size-len(starter))]
            favorites = [i for i,e in by_id.items() if i not in starter and e.get('favorite')]
            ordinary = [i for i,e in by_id.items() if i not in starter and not e.get('favorite')]
            rng.shuffle(favorites); rng.shuffle(ordinary)
            favorite_slots = max(0, size//3 - sum(bool(by_id[i].get('favorite')) for i in starter))
            chosen = favorites[:min(favorite_slots, max(0, size-len(starter)))]
            starter += chosen
            starter += ordinary[:max(0, size-len(starter))]
            starter += [i for i in favorites if i not in chosen][:max(0, size-len(starter))]
            scheduler['starter'] = starter
            candidates = [i for i in starter if i in pending]
            candidates.sort(key=lambda i:(scores[i]['played'] >= 8, scores[i]['played'] == 0,
                scores[i]['last_seen'] if scores[i]['played'] >= 8 else -scores[i]['played'],
                scores[i]['rd'], rng.random()))
            scheduler['batch'] = candidates[:8]
            scheduler['batch_start'] = {}
            return candidates, set(starter) | ready, True

        starts = scheduler.setdefault('batch_start', {})
        rotations = scheduler.setdefault('rotations', {})
        batch = []
        for ident in scheduler.get('batch', []):
            if ident not in pending:
                continue
            start = starts.get(ident, scores[ident]['played'])
            if scores[ident]['played'] - start >= 6:
                rotations[ident] = rotations.get(ident, 0) + 1
            else:
                batch.append(ident)
        candidates = [i for i in waiting if i not in batch]
        candidates.sort(key=lambda i:(rotations.get(i, 0), scores[i]['played'] == 0,
            scores[i]['rd'], -scores[i]['played'], scores[i]['last_seen'], rng.random()))
        batch = batch[:4]
        for ident in candidates[:max(0, 4-len(batch))]:
            batch.append(ident); starts[ident] = scores[ident]['played']
        scheduler['batch'] = batch
        scheduler['batch_start'] = {i:starts.get(i, scores[i]['played']) for i in batch}
        batch.sort(key=lambda i:(rotations.get(i, 0), scores[i]['played'] == 0,
                                 scores[i]['rd'], -scores[i]['played'], rng.random()))
        return batch, ready, False

    def _pair(self, board, entries, champion=None, rng=None):
        rng = rng or self.rng
        session = board['session']
        pool = [e for e in entries.values() if self._in_scope(e,session,scheduling=True)]
        refining = session['mode'] in self.REFINE_MODES
        if refining:
            pool = sorted((e for e in pool if self._score(board,e['id'])['played']),
                          key=lambda e:(-self._score(board,e['id'])['rating'],e['id']))[:int(session['mode'][6:])]
        by_id = {e['id']:e for e in pool}
        if len(pool) < 2:
            return None
        scores = {e['id']:self._score(board, e['id']) for e in pool}
        recent = {tuple(sorted(p)) for p in board.get('recent', [])}
        scheduler = board.setdefault('scheduler', {'batch':[]})
        waiting = [e['id'] for e in pool if self._quality(scores[e['id']]) in ('Unrated','Provisional')]
        calibration_pool = set()
        calibrating = False
        skipped = set(scheduler.pop('skip_once', []))
        target = session.get('target_id')
        forced = champion if champion in by_id else target if target in by_id else None
        if target and target not in by_id:
            return None
        if forced:
            candidates = [by_id[forced]]
        elif waiting and not refining:
            batch, calibration_pool, calibrating = self._placement_candidates(board,pool,scores,waiting,rng)
            candidates = [by_id[i] for i in batch]
            candidates.sort(key=lambda e:e['id'] in skipped)
        else:
            if session['mode']=='placements' and not waiting:
                scheduler['batch'] = []
                return None
            # Developing ratings get attention; established images mainly serve
            # as opponents. Occasional recency-first turns preserve broad coverage.
            candidates = sorted(pool,key=lambda e:((scores[e['id']]['last_seen'], -scores[e['id']]['rd'])
                                if board.get('votes',0)%8==7 else
                                (self._quality(scores[e['id']])=='Established',-scores[e['id']]['rd'],scores[e['id']]['last_seen'])))
        if not forced and (session['mode']!='placements' or waiting):
            chosen = {e['id'] for e in candidates}
            candidates += [e for e in pool if e['id'] not in chosen and
                           (session['mode']!='placements' or e['id'] in waiting)]
        for attempt in range(2):
            for left in candidates:
                ls = scores[left['id']]
                choices = [e for e in pool if e['id'] != left['id'] and
                           (not session['similar'] or max(e['count'],left['count']) <= 2*min(e['count'],left['count'])) and
                           (attempt or tuple(sorted((left['id'],e['id']))) not in recent)]
                if not choices:
                    continue
                if not forced and waiting and not refining:
                    anchors = [e for e in choices if e['id'] in calibration_pool]
                    if anchors:
                        choices = anchors
                def utility(right):
                    rs = scores[right['id']]
                    q = math.log(10)/400
                    g = 1/math.sqrt(1+3*q*q*rs['rd']**2/(math.pi**2))
                    probability = 1/(1+10**max(-12.,min(12.,-g*(ls['rating']-rs['rating'])/400)))
                    information = g*g*probability*(1-probability)
                    # Reliable, similarly rated and varied opponents are informative.
                    diversity = 1/math.sqrt(1+ls.get('opponents',{}).get(right['id'],0))
                    progress = 1.2 if calibrating and self._quality(rs) in ('Unrated','Provisional') else 1.
                    return information*diversity*progress*(.9+.2*rng.random())
                choices.sort(key=utility,reverse=True)
                # Periodic broad comparisons keep rating ranges connected.
                right = rng.choice(choices[:min(8,len(choices))]) if board.get('votes',0)%8 == 7 else choices[0]
                ids = [left['id'],right['id']]
                if rng.random()<.5:
                    ids.reverse()
                return {'id':uuid.uuid4().hex, 'left':ids[0], 'right':ids[1],
                        'reason':'Focus comparisons' if target else 'Refine top rankings' if refining else
                        'Starter calibration' if calibrating else 'Fast placement' if left['id'] in waiting else 'Calibration'}
        return None

    def _ranked_rows(self, board, entries):
        rows = [{**e, **self._score(board, i)} for i, e in entries.items()]
        rows.sort(key=lambda r: (r['played'] == 0, -r['rating'], -r['played'], r['id']))
        for row in rows:
            row['rating_status'] = self._quality(row)
            row['opponent_count'] = len(row.pop('opponents', {}))
        placed = sorted((r for r in rows if r['rating_status'] in ('Developing','Established')), key=lambda r: -r['rating'])
        enough = len(placed) >= 5 and round(placed[0]['rating'], 8) > round(placed[-1]['rating'], 8)
        positions, counts = {}, {}
        for index, item in enumerate(placed, 1):
            rating = round(item['rating'], 8)
            positions.setdefault(rating, index)
            counts[rating] = counts.get(rating, 0) + 1
        for row in rows:
            row['provisional'] = row['rating_status'] in ('Unrated','Provisional')
            row['tier_rank'] = None
            if not row['played']:
                tier = 'Unranked'
            elif row['provisional']:
                tier = 'Provisional'
            elif not enough:
                tier = 'Placement'
            else:
                rating = round(row['rating'], 8)
                rank = positions[rating]
                row['tier_rank'] = rank
                tier = next((name for fraction,name in ((.02,'Grandmaster'),(.08,'Master'),(.20,'Diamond'),(.45,'Platinum'),(.70,'Gold'),(.90,'Silver'))
                             if rank <= max(1,math.ceil(len(placed)*fraction))), 'Bronze')
            row['leader'] = bool(enough and row['tier_rank'] == 1 and counts.get(round(row['rating'],8)) == 1)
            row['tier'] = tier
        positions = {}
        played = [r for r in rows if r['played']]
        for index,row in enumerate(played,1):
            row['position'] = positions.setdefault(round(row['rating'],8),index)
            neighbors = played[max(0,index-2):min(len(played),index+1)]
            row['close_contender'] = any(other is not row and abs(row['rating']-other['rating']) <= math.hypot(row['rd'],other['rd']) for other in neighbors)
        return rows

    def _awards(self, board, rows, legacy=False):
        awards = {}
        def add(key, title, detail, level='Gold', entry=None):
            awards[key] = {'id': key, 'title': title, 'detail': detail, 'level': level,
                           'entry_id': entry['id'] if entry else None,
                           'name': entry['name'] if entry else '',
                           'image_id': entry['images'][0] if entry else None,
                           'earned_at': None if legacy else now_iso(), 'legacy': legacy}
        for family in self._achievement_progress(board, rows):
            for milestone in family['milestones']:
                if family['value'] >= milestone:
                    add('progress:'+family['id']+':'+str(milestone),family['title'],str(milestone)+family['unit'],
                        'Grandmaster' if family['id']=='grandmaster' else 'Gold')
        return awards

    @staticmethod
    def _achievement_progress(board, rows):
        placed=sum(not r['provisional'] for r in rows)
        specifications=[('placements','Placement progress',placed,[10,25,50,100,250,500,1000],' entries placed'),
                        ('coverage','Collection coverage',100*placed/len(rows) if rows else 0,[25,50,75,100],'% placed'),
                        ('established','Established collection',sum(r['rating_status']=='Established' for r in rows),[5,10,25,50,100,250],' established entries'),
                        ('grandmaster','First Grandmaster',int(any(r['tier']=='Grandmaster' for r in rows)),[1],' Grandmaster'),
                        ('votes','Comparisons completed',board.get('votes',0),[1,25,100,500,1000,2500,5000],' saved comparisons')]
        awards=board.get('trophies',{})
        result=[]
        for ident,title,value,milestones,unit in specifications:
            earned=[m for m in milestones if value>=m or 'progress:'+ident+':'+str(m) in awards or
                    (ident=='votes' and 'votes:'+str(m) in awards) or
                    (ident=='grandmaster' and any(k.startswith(('tier:Grandmaster:','tier:Champion:')) for k in awards))]
            achieved=max(earned,default=0)
            result.append({'id':ident,'title':title,'value':value,'milestones':milestones,'achieved':achieved,
                           'next':next((m for m in milestones if m>achieved),None),'unit':unit})
        return result

    def _record_rating_path(self, board, before, action, pair):
        paths=board.setdefault('rating_paths',{})
        clock=board['path_clock']=board.get('path_clock',0)+1
        at=now_iso()
        participants={pair.get('left'),pair.get('right')}
        for ident in set(before)|set(board['ratings'])|participants:
            if not ident:continue
            old=self._score({'ratings':before},ident);new=self._score(board,ident)
            values=lambda s:[round(s['rating'],1),round(s['rd'],1),s['played']]
            if values(old)==values(new):continue
            points=paths.setdefault(ident,[[clock-1,at,*values(old),'baseline']])
            points.append([clock,at,*values(new),'starting preference' if action=='starting_preferences' else
                           'undo' if action=='undo' else 'direct' if ident in participants else 'indirect'])
            # Keep a long overview and detailed recent history, bounded per entry.
            if len(points)>400:paths[ident]=points[:200:2]+points[200:]

    def _rating_path(self, board, ident, entries):
        if ident not in entries:raise ValueError('This entry is no longer eligible for this leaderboard.')
        points=board.get('rating_paths',{}).get(ident,[])
        past=[]
        cutoff=points[0][1] if points else None
        for event in self._active_history(board):
            if ident not in (event['left'],event['right']) or (cutoff and event['at']>=cutoff):continue
            side=0 if event['left']==ident else 1
            score=event['after'][side]
            past.append([len(past),event['at'],round(score['rating'],1),round(score['rd'],1),score['played'],'older direct'])
        # Downsample only the older display points; raw vote history is preserved.
        if len(past)>200:past=[past[round(i*(len(past)-1)/199)] for i in range(200)]
        opponents=[]
        for event in reversed(self._active_history(board)):
            if ident not in (event['left'],event['right']):continue
            side='left' if event['left']==ident else 'right';other=event['right' if side=='left' else 'left']
            opponents.append({'at':event['at'],'opponent':entries.get(other,{}).get('name','Unavailable entry'),
                              'result':'Tie' if event['outcome']=='tie' else 'Win' if event['outcome']==side else 'Loss'})
            if len(opponents)==20:break
        return {'entry':entries[ident],'points':past+points,'comparisons':opponents,
                'note':'Older points show recorded direct results only. New history includes indirect changes and Undo. Older graph points may be sampled.'}

    def _apply_comparison(self, board, pair, outcome):
        ids=[pair['left'],pair['right']]
        a,b=[self._score(board,i) for i in ids]
        result={'left':1.,'right':0.,'tie':.5}[outcome]
        for ident,other_id,score,opponent,value in ((ids[0],ids[1],a,b,result),(ids[1],ids[0],b,a,1-result)):
            updated=dict(score)
            updated['rating'],updated['rd']=self._glicko(score['rating'],score['rd'],[(opponent['rating'],opponent['rd'],value)])
            updated['played']+=1
            updated['opponents']=dict(score['opponents'])
            updated['opponents'][other_id]=updated['opponents'].get(other_id,0)+1
            updated['last_seen']=board['votes']+1
            updated['wins' if value==1 else 'losses' if value==0 else 'ties']+=1
            updated['streak']=score.get('streak',0)+1 if value==1 else 0
            updated['best_streak']=max(score.get('best_streak',0),updated['streak'])
            board['ratings'][ident]=updated
        board['session']['done']+=1
        board['votes']+=1
        return a,b

    @staticmethod
    def _finish_focus(session):
        target=session.pop('target_id',None)
        session.update(session.pop('return_settings',{'mode':'rank','limit':0,'minimum':session['minimum'],'similar':False}))
        session['done']=0
        session['focus_completed']=target

    def _advance_pair(self, board, entries, previous_pair, outcome):
        session=board['session']
        if 'challenge_return' in session:
            restored=session['challenge_return']
            board['session']=session=restored
        if session.get('target_id') and session['done']>=10:
            self._finish_focus(session)
        champion=previous_pair[outcome] if session['mode']=='winner' and outcome in ('left','right') else None
        # Stable seed for likely next opponents. Forecasts approximate confidence;
        # only saved votes run the full joint uncertainty calculation.
        rng=random.Random(previous_pair['id']+':'+outcome)
        if outcome=='skip':board.setdefault('scheduler', {})['skip_once']=[previous_pair['left'],previous_pair['right']]
        session['pair']=self._pair(board,entries,champion,rng) if not session['limit'] or session['done']<session['limit'] else None

    def _forecast(self, board, entries):
        session=board.get('session') or {};pair=session.get('pair')
        if not pair or any(pair[k] not in entries for k in ('left','right')):
            return []
        candidates=[]
        for outcome in ('left','right','tie','skip'):
            # Do not copy the growing history or undo buffers for previews.
            forecast={key:copy.deepcopy(board.get(key,default)) for key,default in
                      (('ratings',{}),('session',{}),('scheduler',{}),('recent',[]),('votes',0))}
            # _score reads fixed starting priors; forecasts never modify them.
            forecast['history_priors']=board.get('history_priors',{})
            forecast['recent']=(forecast['recent']+[[pair['left'],pair['right']]])[-32:]
            if outcome!='skip':
                self._apply_comparison(forecast,pair,outcome)
                # A cheap provisional estimate is sufficient for image preloading.
                # Only the actual saved vote fits the complete comparison history.
            self._advance_pair(forecast,entries,pair,outcome)
            upcoming=forecast['session'].get('pair')
            if upcoming:
                for side in ('left','right'):
                    if upcoming[side] not in candidates:candidates.append(upcoming[side])
        return candidates

    @staticmethod
    def _revision(board, person):
        # Reissue the public board revision and pair token after a switch,
        # including a switch back. Leave persisted ballots and Undo untouched.
        token = person.get('last_main_switch', {}).get('operation_id')
        return board['revision'] + (':' + token if token else '')

    def _switch_revision(self, person, mid, groups):
        # Thumbnail generation and crop analysis can save the Library during
        # comparison. Only invalidate a choice when its inputs have changed.
        collection = person.get('collection', {})
        def properties(ident):
            media = self.store.media_item(ident) or {}
            return [ident, person.get('battle_slots', {}).get(ident, ident),
                    [media.get(k) for k in ('sha256','character_id','in_all','in_review','in_purgatory',
                                            'flagged_for_removal','categories','favorite','featured','main_added_at')],
                    [collection.get(k, {}).get(ident) for k in ('titles','title_overrides','editions')]]
        evidence = [properties(mid)]
        for group in groups:
            picks = group.get('main_shortlist', {})
            evidence.append([group['id'], group.get('name'), group.get('media_ids'), picks,
                             [properties(i) for i in sorted(picks)]])
        return hashlib.sha256(json_bytes(evidence)).hexdigest()

    def _image_view(self, result, person, entries):
        slots = person.get('battle_slots', {})
        photos = {slot:mid for mid,slot in slots.items()}
        def photo(slot):
            return photos.get(slot, slot)

        def project_session(session):
            if not session:
                return
            if session.get('target_id'):
                session['target_id'] = photo(session['target_id'])
            pair = session.get('pair')
            if pair:
                pair['left'], pair['right'] = photo(pair['left']), photo(pair['right'])
                if person.get('last_main_switch'):
                    pair['id'] += ':' + person['last_main_switch']['operation_id']
            if 'baseline' in session:
                session['baseline'] = {photo(key):value for key,value in session['baseline'].items()}
            project_session(session.get('challenge_return'))

        project_session(result['session'])
        for key in ('placement_batch','preload_entries'):
            result[key] = [photo(i) for i in result[key]]
        reserved = {mid for entry in entries.values() if entry['count'] > 1 for mid in entry['images']}
        alternatives, sources = {}, {}
        for group in self.store.data.get('sets', []):
            if group.get('character_id') != person['id'] or group.get('in_purgatory') or not group.get('main_shortlist'):
                continue
            choices = []
            for mid in group['media_ids']:
                state = group['main_shortlist'].get(mid)
                if not state:
                    continue
                item = self.store.media_item(mid)
                if (item and item.get('in_all') is False and not self.store._set_photo_problem(group, [mid], {mid:item})):
                    choices.append({'id':mid, 'switched':state == 'switched', 'reserved':mid in reserved})
            if choices:
                alternatives[group['id']] = choices
                sources[group['id']] = group
        for row in result['entries']:
            if row['count'] != 1:
                continue
            # Existing viewers, rank badges and crops address the actual photo.
            row['slot_id'] = row['id']
            row['id'] = row.pop('photo_id', row['id'])
            if row.get('flagged_for_removal'):
                continue
            for group in row.get('sets', []):
                if group['id'] in alternatives:
                    row.setdefault('alternatives', []).append({**group, 'photos':alternatives[group['id']]})
            if row.get('alternatives'):
                row['switch_revision'] = self._switch_revision(person, row['id'],
                    [sources[g['id']] for g in row['alternatives']])
                row['board_revision'] = result['revision']
        return result

    def _view(self, board, entries, owner, kind, preload=True):
        session = copy.deepcopy(board.get('session'))
        if session and session.get('pair'):
            pair=session['pair']
            session['available'] = all(i in entries and self._in_scope(entries[i],session) for i in (pair['left'],pair['right']))
        rows = self._ranked_rows(board, entries)
        self._card_metadata(board,rows,owner,kind)
        baseline = (session or {}).get('baseline', {})
        for row in rows:
            row['round_change'] = round(row['rating'] - baseline.get(row['id'], row['rating']), 1)
        awards = board.get('trophies')
        if awards is None:
            awards = self._awards(board, rows, legacy=True)
        # Historical awards remain, even if their entry is no longer eligible.
        existing_media = {m['id'] for m in self.store.data['media'] if m.get('character_id') == owner}
        trophies = [{**award, 'kind': kind, 'image_id': award.get('image_id') if award.get('image_id') in existing_media else None}
                    for award in awards.values()]
        trophies.sort(key=lambda t: (t.get('earned_at') or '', t['id']), reverse=True)
        if session:session.pop('baseline',None)
        person = self.store.character(owner) if kind == 'images' else {}
        result = {'character_id':owner,'kind':kind,'revision':self._revision(board, person), 'entries':rows,
                'session':session, 'can_undo':bool(board.get('undo')), 'votes':board.get('votes',0),
                'trophies':trophies, 'ranked_count':sum(not r['provisional'] for r in rows), 'rating_model':self.MODEL,
                'achievements':self._achievement_progress(board,rows),
                'scope_count':sum(self._in_scope(e,session or {'minimum':5 if kind=='sets' else 1},True) for e in entries.values()),
                'unfinished_count':sum(r['provisional'] and self._in_scope(r,session or {'minimum':5 if kind=='sets' else 1},True) for r in rows),
                'placement_batch':list(board.get('scheduler',{}).get('batch',[])),
                'new_count':sum(bool(r.get('arrival')) and not r['arrival']['seen'] and not r.get('flagged_for_removal') for r in rows),
                'cards_started_at':(board.get('cards') or {}).get('started_at'),
                'recorded_votes':len(self._active_history(board)),
                'preload_entries':self._forecast(board,entries) if preload else []}
        return self._image_view(result, person, entries) if kind == 'images' else result

    def request(self, action, body):
        with self.store.lock:
            owner=str(body.get('character_id',''));kind=body.get('kind','images')
            if not self.store.character(owner) or kind not in ('images','sets'):
                raise ValueError('Choose one character and a valid battle type.')
            data=dict(self._load());data['boards']=dict(data['boards']);key=owner+':'+kind
            board=copy.deepcopy(data['boards'].get(key,{'revision':uuid.uuid4().hex,'ratings':{},'recent':[],'undo':[],'votes':0,'session':None}))
            data['boards'][key]=board
            entries=self._entries(owner,kind)
            person = self.store.character(owner) if kind == 'images' else {}
            slots = person.get('battle_slots', {})
            if slots:
                # Keep the ranking engine entirely in stable slot coordinates.
                entries = {slots.get(mid, mid):{**entry, 'id':slots[mid], 'photo_id':mid}
                           if mid in slots else entry for mid,entry in entries.items()}
                if action == 'seen' and isinstance(body.get('tokens'), dict):
                    body = {**body, 'tokens':{slots.get(k,k):v for k,v in body['tokens'].items()}}
            seeded = self._seed_duos(board, entries, owner) if kind == 'images' else []
            if seeded:
                # Commit ranking and journal outbox together. Read-only views use the private board.
                data['_tracking_batch'] = uuid.uuid4().hex
                data['_tracking_pending'] = seeded
            # A Library action may start from either original photo.
            aliases = {mid:entry['id'] for entry in entries.values() if entry.get('duo_side') or 'trio_face' in entry for mid in entry['images']}
            if slots:
                aliases = {slots.get(mid,mid):value for mid,value in aliases.items()}
            if action in ('history', 'place', 'challenge') and (aliases or slots):
                body = dict(body)
                for field in ('entry_id','opponent_id'):
                    if isinstance(body.get(field), str):
                        slot = slots.get(body[field], body[field])
                        body[field] = aliases.get(slot, slot)
            if action=='cards':
                data.setdefault('rating_model',self.MODEL)
                refreshed = kind == 'images' and self._refresh_duo_pair(board, entries, aliases)
                before=copy.deepcopy(board.get('cards'))
                self._sync_cards(board,entries)
                if seeded or refreshed or board['cards']!=before:
                    board['revision']=uuid.uuid4().hex
                    self._save(data)
                return self._view(board,entries,owner,kind)
            if action == 'history':
                history = self._rating_path(board, str(body.get('entry_id','')), entries)
                entry = history['entry']
                if 'photo_id' in entry:
                    entry['slot_id'] = entry['id']
                    entry['id'] = entry.pop('photo_id')
                return history
            if action=='summary':return self._view(board,entries,owner,kind,preload=False)
            if action=='state':return self._view(board,entries,owner,kind)
            # New boards can be started without persisting a read-only state request.
            existing=self._load()['boards'].get(key)
            if existing and body.get('revision') != self._revision(existing, person):
                raise ValueError('Rankings changed in another window. Refresh battles before continuing.')
            if 'trophies' not in board:
                board['trophies'] = self._awards(board, self._ranked_rows(board, entries), legacy=True)
            data['rating_model'] = self.MODEL
            board.setdefault('history', [])
            self._priors(board)
            if action in ('start','place','challenge','vote','resume') and self._starting_preferences(board,entries,kind):
                previous_ratings=copy.deepcopy(board['ratings'])
                self._fit_during_vote(board)
                self._record_rating_path(board,previous_ratings,'starting_preferences',{})
            if action=='seen':
                cards=self._sync_cards(board,entries);tokens=body.get('tokens',{})
                if not isinstance(tokens,dict) or len(tokens)>200:raise ValueError('Invalid arrival selection.')
                for ident,token in tokens.items():
                    arrival=cards['arrivals'].get(ident)
                    if ident in entries and arrival and arrival['token']==token:arrival['seen']=True
            elif action=='challenge':
                left,right=body.get('entry_id'),body.get('opponent_id')
                if left==right or any(i not in entries or entries[i].get('flagged_for_removal') for i in (left,right)):
                    raise ValueError('Choose two different eligible opponents belonging to this person.')
                previous=copy.deepcopy(board.get('session')) or {'mode':'rank','limit':0,'done':0,'minimum':1,'similar':False,'category':'','baseline':{i:self._score(board,i)['rating'] for i in entries}}
                if 'challenge_return' in previous:previous=previous['challenge_return']
                board['session']={'mode':'rank','limit':0,'done':0,'minimum':1,'similar':False,'category':'','baseline':previous.get('baseline',{}),
                                  'challenge_return':previous,'pair':{'id':uuid.uuid4().hex,'left':left,'right':right,'reason':'Direct challenge'}}
            elif action in ('start','place'):
                target = str(body.get('entry_id','')) if action=='place' else None
                if action=='place' and target not in entries:
                    raise ValueError('Choose a Main image or an available saved Duo or Trio for Image Battles, or a current Set for Set Battles.')
                mode = 'rank' if target else body.get('mode','rank')
                previous = board.get('session') or {}
                return_settings={k:previous.get(k,v) for k,v in {'mode':'rank','limit':0,'minimum':1 if kind=='images' else min(5,entries[target]['count']) if target else 5,'similar':False,'category':''}.items()}
                if previous.get('target_id'):return_settings=copy.deepcopy(previous.get('return_settings',return_settings))
                limit = 10 if target else body.get('limit',0)
                minimum = min(5,entries[target]['count']) if target and kind=='sets' else body.get('minimum',5) if kind=='sets' else 1
                if mode not in ('rank','placements','winner',*self.REFINE_MODES) or type(limit) is not int or limit not in (0,10,25,50):
                    raise ValueError('Choose a valid mode and round length.')
                if type(minimum) is not int or not 1<=minimum<=10000:
                    raise ValueError('Minimum set size must be between 1 and 10,000 images.')
                category='' if target else str(body.get('category',''))
                categories=self.store.character(owner).get('categories' if kind=='images' else 'set_categories',[])
                if category and not any(c['id']==category and (kind=='sets' or c.get('media_type','image')=='image') for c in categories):
                    raise ValueError('Choose a valid category for this battle type.')
                board['session']={'mode':mode,'limit':limit,'done':0,'minimum':minimum,
                                  'category':category,
                                  'similar':not target and kind=='sets' and body.get('similar') is True, 'target_id':target,
                                  'baseline':{i:self._score(board,i)['rating'] for i in entries}}
                if target:board['session']['return_settings']=return_settings
                pair=self._pair(board,entries)
                if not pair and mode!='placements':raise ValueError('Not enough eligible opponents in this category. Check the minimum size and removal flags.')
                board['session']['pair']=pair
            elif action=='resume':
                if not (board.get('session') or {}).get('target_id'):raise ValueError('No focused comparison is active.')
                previous_pair=board['session']['pair']
                self._finish_focus(board['session'])
                self._advance_pair(board,entries,previous_pair,'skip')
            elif action=='vote':
                session=board.get('session');pair=(session or {}).get('pair');outcome=body.get('outcome')
                suffix = ':' + person['last_main_switch']['operation_id'] if person.get('last_main_switch') else ''
                if not pair or pair['id'] + suffix != body.get('pair_id') or outcome not in ('left','right','tie','skip'):
                    raise ValueError('This matchup is no longer active. Refresh battles.')
                ids=[pair['left'],pair['right']]
                if any(i not in entries or not self._in_scope(entries[i],session) for i in ids):
                    raise ValueError('An opponent is no longer eligible. Start a new round.')
                before={'session':copy.deepcopy(session),'recent':list(board['recent']),'votes':board['votes'],
                        'ratings':{i:copy.deepcopy(board['ratings'].get(i)) for i in ids}, 'card_record_before':{k:copy.deepcopy((board.get('cards') or {}).get(k,{})) for k in ('leaders','best')}, 'awarded_trophy_ids':[], 'scheduler':copy.deepcopy(board.get('scheduler',{}))}
                board['recent']=(board['recent']+[ids])[-32:]
                champion=None
                if outcome!='skip':
                    previous_ratings=copy.deepcopy(board['ratings'])
                    a,b=self._apply_comparison(board,pair,outcome)
                    event_id=uuid.uuid4().hex
                    before['history_vote_id']=event_id
                    summary=lambda score:{k:score[k] for k in ('rating','rd','played')}
                    board['history'].append({'id':event_id,'type':'vote','at':now_iso(),'left':ids[0],'right':ids[1],
                                             'outcome':outcome,'model':self.MODEL,'before':[summary(a),summary(b)],
                                             'after':[summary(board['ratings'][i]) for i in ids]})
                    if kind == 'images':
                        board['history'][-1]['photo_ids'] = [list(entries[i]['images']) for i in ids]
                    self._fit_during_vote(board)
                    self._record_rating_path(board,previous_ratings,'vote',pair)
                    board['history'][-1]['after'] = [summary(board['ratings'][i]) for i in ids]
                    awards = self._awards(board, self._ranked_rows(board, entries))
                    for trophy_id, award in awards.items():
                        if trophy_id not in board['trophies']:
                            board['trophies'][trophy_id] = award
                            before['awarded_trophy_ids'].append(trophy_id)
                    board['undo']=(board['undo']+[before])[-20:]
                    if session['mode']=='winner' and outcome in ('left','right'):champion=pair[outcome]
                self._advance_pair(board,entries,pair,outcome)
            elif action=='undo':
                if not board['undo']:raise ValueError('No vote to undo in this round.')
                previous_ratings=copy.deepcopy(board['ratings'])
                before=board['undo'].pop()
                for ident,score in before['ratings'].items():
                    if score is None:board['ratings'].pop(ident,None)
                    else:board['ratings'][ident]=score
                for field in ('session','recent','votes'):board[field]=before[field]
                board['scheduler']=before.get('scheduler',{'batch':[]})
                if 'card_record_before' in before and 'cards' in board:
                    board['cards'].update(copy.deepcopy(before['card_record_before']))
                board['history'].append({'type':'undo','at':now_iso(),'vote_id':before.get('history_vote_id'),
                                         'legacy':not bool(before.get('history_vote_id'))})
                if not before.get('history_vote_id'):
                    # An undo from before event logging changes the legacy prior.
                    for ident in before['ratings']:
                        score = self._score(board, ident)
                        board['history_priors'][ident] = {k:score[k] for k in ('rating','rd')}
                self._fit_during_vote(board)
                self._record_rating_path(board,previous_ratings,'undo',before['session'].get('pair') or {})
                if 'awarded_trophy_ids' in before:
                    for trophy_id in before['awarded_trophy_ids']:
                        board['trophies'].pop(trophy_id, None)
                else:
                    board['trophies'] = self._awards(board, self._ranked_rows(board, entries), legacy=True)
            else:raise ValueError('Unknown battle action.')
            self._sync_cards(board,entries)
            board['revision']=uuid.uuid4().hex
            self._save(data)
            return self._view(board,entries,owner,kind)


_VIDEO_TOOL_LOCK=threading.Lock()

def local_video_tool(cache):
    """Use an installed FFmpeg, or prepare the small local-only decoder on demand."""
    executable=shutil.which('ffmpeg')
    if executable:return executable
    with _VIDEO_TOOL_LOCK:
        deps=Path(cache)/('python-'+str(sys.version_info.major)+'.'+str(sys.version_info.minor))
        if deps.is_dir() and str(deps) not in sys.path:sys.path.insert(0,str(deps))
        try:import imageio_ffmpeg
        except ImportError:
            deps.parent.mkdir(parents=True,exist_ok=True)
            stage=deps.parent/('install-'+uuid.uuid4().hex)
            try:
                result=subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','--only-binary=:all:',
                    '--target',str(stage),'imageio-ffmpeg==0.6.0'],capture_output=True,timeout=180,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if result.returncode:raise ValueError('Could not prepare local video controls. Check internet access and retry.')
                if deps.exists():shutil.rmtree(deps)
                stage.rename(deps)
            finally:
                if stage.exists():shutil.rmtree(stage,ignore_errors=True)
            sys.path.insert(0,str(deps));import importlib;importlib.invalidate_caches();import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()

def video_stream_override(log):
    # Chromium uses the first default picture track, or the first playable
    # one if none is marked. FFmpeg alone can prefer a larger alternate.
    # 0:V:0 already excludes embedded covers and thumbnails.
    inputs=log.partition('Stream mapping:')[0]
    tracks=re.findall(r'(?m)^ *Stream #0:(\d+)[^:\r\n]*: Video: ([^\r\n]+)',inputs)
    pictures=[(int(index),details) for index,details in tracks
              if not any(flag in details for flag in ('(attached pic)','(timed thumbnails)','(still image)'))]
    for position,(index,details) in enumerate(pictures):
        if '(default)' in details:
            return index if position else None
    return None


def video_frame_data(path,at,cache,direction=0,capture=False):
    at=float(at)
    if not math.isfinite(at) or at<0 or at>7*86400:raise ValueError('Choose a valid video timestamp.')
    if direction not in (-1,0,1):raise ValueError('Choose previous or next frame.')
    tool=local_video_tool(cache);start=max(0,at-2)
    # Player time includes MP4 start offsets. Seek in that clock on both passes.
    # Trim explicitly so accurate seeking cannot add the start offset a second time.
    source=[tool,'-hide_banner','-nostdin','-copyts','-seek_timestamp','1','-noaccurate_seek',
            '-ss',str(start),'-i',str(path),'-map']
    def probe(track):
        command=source+[track,'-vf',f'trim=start={start}:end={start+4.2},showinfo','-an','-sn','-f','null','-']
        result=subprocess.run(command,capture_output=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise ValueError('The local video decoder could not read this clip.')
        return result.stderr.decode(errors='replace')
    track='0:V:0'
    log=probe(track)
    alternate=video_stream_override(log)
    if alternate is not None:
        track=f'0:{alternate}'
        log=probe(track)
    times=sorted(set(float(t) for t in re.findall(r'\bpts_time:([0-9.eE+-]+)',log)))
    times=[t for t in times if math.isfinite(t) and t>=0]
    if not times:raise ValueError('No video frames found near this position.')
    current=max((t for t in times if t<=at+1e-6),default=times[0])
    if direction<0:chosen=max((t for t in times if t<current-1e-6),default=current)
    elif direction>0:chosen=min((t for t in times if t>current+1e-6),default=current)
    else:chosen=current
    data={'seconds':chosen,'times':times,'exact':True}
    if capture:
        # Repeat the same bounded seek. A separate precise input seek can skip
        # over the chosen frame on variable-rate streams.
        index=times.index(chosen)
        command=source+[track,'-loglevel','error','-frames:v','1','-an','-sn',
            '-vf',f'trim=start={start}:end={start+4.2},select=eq(n\\,{index}),scale=min(1920\\,iw):-2',
            '-fps_mode','passthrough','-f','image2pipe','-vcodec','mjpeg','-q:v','2','-']
        result=subprocess.run(command,capture_output=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode or not result.stdout:raise ValueError('Could not capture the selected frame.')
        data['image']=result.stdout
    return data


class MissingFileFinder:
    """Read-only inventory/search, followed by explicit hash-verified recovery.

    Recovering copies bytes to the recorded location; it never rewrites paths,
    memberships, duplicate decisions, or the source file. Existing destinations
    are never replaced. Reports describe the selected inventory at scan time.
    """
    def __init__(self, provider, guard, authorize=None):
        self.provider, self.guard = provider, guard
        self.authorize = authorize
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.thread = None
        self.job = None
        self.records = {}
        self.issues = []

    @staticmethod
    def linked(path):
        return any(p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction())
                   for p in (path, *path.parents))

    @staticmethod
    def digest(path, cancel=None):
        h = hashlib.sha256()
        with path.open('rb') as f:
            for block in iter(lambda: f.read(1024 * 1024), b''):
                if cancel is not None and cancel.is_set():raise InterruptedError('Scan stopped')
                h.update(block)
        return h.hexdigest()

    def status(self, ident=None, offset=0, limit=100):
        with self.lock:
            if not self.job or (ident and ident != self.job['id']):
                raise ValueError('Start a new missing-file scan.')
            offset=max(0,int(offset));limit=max(1,min(500,int(limit)))
            return {**self.job, 'issues':copy.deepcopy(self.issues[offset:offset+limit]),
                    'offset':offset, 'total_issues':len(self.issues),
                    'recoverable':sum(bool(i.get('candidate')) and not i.get('recovered') for i in self.issues)}

    def start(self, body):
        roots=body.get('search_roots',[])
        if not isinstance(roots,list) or len(roots)>8 or any(not isinstance(p,str) for p in roots):
            raise ValueError('Choose up to eight search folders.')
        folders=[]
        for name in roots:
            path=Path(name).expanduser()
            if not path.is_absolute() or not path.is_dir() or self.linked(path):
                raise ValueError('Search folder is unavailable or is a link: '+str(path))
            if path not in folders:folders.append(path)
        with self.lock:
            if self.thread and self.thread.is_alive():raise ValueError('Wait for the current scan, or stop it first.')
            with self.guard:records=self.provider()
            self.records={r['id']:dict(r) for r in records}
            self.issues=[];self.cancel.clear()
            self.job={'id':uuid.uuid4().hex,'running':True,'phase':'Checking originals','checked':0,
                      'total':len(records),'searched':0,'missing':0,'errors':[], 'cancelled':False}
            self.thread=threading.Thread(target=self._run,args=(folders,),daemon=True)
            self.thread.start()
            return self.status()

    def stop(self, ident):
        with self.lock:
            self.status(ident);self.cancel.set()
            return {'stopping':True}

    def _update(self, **fields):
        with self.lock:self.job.update(fields)

    def _run(self, folders):
        try:
            missing=[]
            for number,row in enumerate(self.records.values(),1):
                if self.cancel.is_set():break
                path=Path(row['path']);problem=None
                try:
                    if not row.get('path') or not path.is_absolute() or self.linked(path):problem='Unsafe or linked path'
                    elif not path.is_file():problem='Missing original' if not path.exists() else 'Expected a file'
                    else:
                        with path.open('rb') as stream:stream.read(1)
                except OSError as error:problem='Unavailable: '+str(error)
                if problem:
                    issue={**row,'problem':problem,'candidate':None,'recovered':False}
                    if not re.fullmatch('[0-9a-fA-F]{64}',str(row.get('sha256',''))):issue['problem']+='; no saved checksum'
                    missing.append(issue)
                    with self.lock:self.issues.append(issue)
                self._update(checked=number,missing=len(missing))
            unresolved={i['sha256'].lower() for i in missing if re.fullmatch('[0-9a-fA-F]{64}',str(i.get('sha256','')))}
            sizes={i['bytes'] for i in missing if i.get('bytes') is not None}
            unknown=any(i.get('bytes') is None for i in missing)
            seen=set()
            self._update(phase='Searching selected folders' if folders and unresolved else 'Scan complete')
            for folder in folders:
                if not unresolved or self.cancel.is_set():break
                def failed(error):
                    with self.lock:
                        if len(self.job['errors'])<100:self.job['errors'].append(str(error))
                for directory,dirs,files in os.walk(folder,followlinks=False,onerror=failed):
                    dirs[:]=[d for d in dirs if not self.linked(Path(directory)/d)]
                    if self.cancel.is_set() or not unresolved:break
                    for name in files:
                        if self.cancel.is_set() or not unresolved:break
                        path=Path(directory)/name
                        if str(path) in seen:continue
                        seen.add(str(path))
                        if len(seen)>500000:raise ValueError('Search limit reached. Choose a smaller folder and scan again.')
                        self._update(searched=len(seen))
                        try:
                            if self.linked(path) or not path.is_file():continue
                            before=path.stat()
                            if not unknown and before.st_size not in sizes:continue
                            digest=self.digest(path,self.cancel)
                            after=path.stat()
                            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):continue
                            if digest in unresolved:
                                with self.lock:
                                    for issue in missing:
                                        if str(issue.get('sha256','')).lower()==digest:issue['candidate']=str(path)
                                unresolved.remove(digest)
                        except OSError as error:
                            with self.lock:
                                if len(self.job['errors'])<100:self.job['errors'].append(str(error))
            self._update(phase='Stopped' if self.cancel.is_set() else 'Scan complete',cancelled=self.cancel.is_set())
        except Exception as error:
            self._update(phase='Scan failed',error=str(error))
        finally:self._update(running=False)

    def recover(self, body):
        with self.lock:
            self.status(body.get('job_id'))
            if self.job['running'] or self.job.get('error') or self.job.get('cancelled'):
                raise ValueError('Finish a complete scan before recovering originals.')
            issue=next((r for r in self.issues if r['id']==body.get('id')),None)
            if not issue or not issue.get('candidate') or issue.get('recovered'):
                raise ValueError('Choose a missing original with a verified match.')
            source=Path(issue['candidate']);target=Path(issue['path'])
            if not source.is_absolute() or not target.is_absolute() or self.linked(source) or self.linked(target):raise ValueError('Relative or linked paths cannot be recovered automatically.')
            with self.guard:
                current={r['id']:r for r in self.provider()}.get(issue['id'])
                if not current or any(current.get(k)!=issue.get(k) for k in ('path','sha256')):
                    raise ValueError('The collection changed. Scan again before recovering.')
                if target.exists():raise ValueError('The original location is occupied. Existing files are never replaced.')
                target.parent.mkdir(parents=True,exist_ok=True)
                temporary=target.with_name('.nai-recover-'+uuid.uuid4().hex+'.tmp')
                try:
                    with source.open('rb') as src,temporary.open('xb') as dst:
                        shutil.copyfileobj(src,dst,1024*1024);dst.flush();os.fsync(dst.fileno())
                    if self.digest(temporary)!=issue['sha256'].lower():raise ValueError('The matching file changed. Scan again.')
                    if self.linked(target):raise ValueError('The original location changed. Scan again.')
                    if self.authorize is not None:self.authorize(current)
                    # Atomic no-clobber publication; the temporary and target are on one volume.
                    os.link(temporary,target)
                finally:temporary.unlink(missing_ok=True)
            issue['recovered']=True
            self.job['missing']=sum(not i.get('recovered') for i in self.issues)
            return {'id':issue['id'],'recovered':True,'path':str(target)}


class TrackingJournal:
    """Versioned, local metadata history. Never stores image bytes or UI telemetry.

    SQLite owners use transactional triggers. The JSON library uses an atomic
    outbox: committed events are replayed idempotently before the next write.
    Historical observations have an observation date, not an invented action date.
    """
    SCHEMA = 1
    _local = threading.local()

    @classmethod
    def context(cls):
        return getattr(cls._local, 'context', {'actor': 'unknown', 'operation': 'application', 'provenance': 'application_record'})

    @classmethod
    def action(cls, actor):
        import functools
        def decorate(fn):
            @functools.wraps(fn)
            def wrapped(*args, **kwargs):
                previous = cls.context()
                cls._local.context = {'actor': actor, 'operation': (previous['operation']+'/' if previous.get('operation') not in (None,'application') else '')+fn.__name__, 'provenance': 'application_record', 'implementation':'background-tracking-v1','operation_id':previous.get('operation_id') or uuid.uuid4().hex}
                try:
                    return fn(*args, **kwargs)
                finally:
                    cls._local.context = previous
            return wrapped
        return decorate

    @staticmethod
    def encode(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

    @staticmethod
    def delta(before, after):
        if before == after:
            return None
        if before is None or after is None:
            return {'before': before, 'after': after}
        changes = {}
        for key in sorted(before.keys() | after.keys()):
            a, b = before.get(key), after.get(key)
            if a == b and (key in before) == (key in after):
                continue
            if key in ('media_ids', 'members', 'removed_members') and isinstance(a, list) and isinstance(b, list):
                aa, bb = set(a), set(b)
                changes[key] = {'added': [[i, v] for i, v in enumerate(b) if v not in aa],
                                'removed': [[i, v] for i, v in enumerate(a) if v not in bb]}
                if [v for v in a if v in bb] != [v for v in b if v in aa]:
                    changes[key]['order'] = b
            else:
                changes[key] = {'before': a, 'after': b, 'removed': key not in after}
        return {'changes': changes}

    @classmethod
    def configure(cls, db):
        # Register on EVERY writer, including connections opened after restore.
        def project(table, raw):
            if raw is None:
                return 'null'
            value = json.loads(raw)
            if table in ('cache','features','vectors'):value['status']='completed'
            if table=='errors':value['status']='failed'
            if table=='settings' and value.get('key')!='config':return 'null'
            if table in ('sets', 'state', 'video_references', 'category_catalog'):
                data = json.loads(value.pop('data', '{}'))
                if table == 'state':
                    data = {k: data[k] for k in ('pins', 'post_evidence', 'duplicate_choices') if k in data}
                value.update(data)
            return cls.encode(value)
        def patch(before, after):
            change = cls.delta(json.loads(before or 'null'), json.loads(after or 'null'))
            return cls.encode({'schema': cls.SCHEMA, **cls.context(), 'change': change}) if change else None
        db.create_function('tracking_project', 2, project)
        db.create_function('tracking_patch', 2, patch)

    @classmethod
    def schema(cls, db, store=None):
        # Do not executescript here: it implicitly commits the caller's transaction.
        for sql in (
            'CREATE TABLE IF NOT EXISTS tracking_meta(key TEXT PRIMARY KEY,value TEXT)',
            'CREATE TABLE IF NOT EXISTS tracking_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,store TEXT NOT NULL,at TEXT NOT NULL,kind TEXT NOT NULL,entity TEXT NOT NULL,payload TEXT NOT NULL)',
            'CREATE INDEX IF NOT EXISTS tracking_entity ON tracking_events(kind,entity,seq)',
            'CREATE TABLE IF NOT EXISTS tracking_heads(kind TEXT,entity TEXT,value TEXT,PRIMARY KEY(kind,entity))',
            'CREATE TABLE IF NOT EXISTS tracking_identities(kind TEXT,alias TEXT,identity TEXT,PRIMARY KEY(kind,alias))',
        ):
            db.execute(sql)
        db.execute("INSERT OR IGNORE INTO tracking_meta VALUES ('store',?)", (store or uuid.uuid4().hex,))
        db.execute("INSERT OR IGNORE INTO tracking_meta VALUES ('schema','1')")
        db.execute("INSERT OR IGNORE INTO tracking_meta VALUES ('instance',?)",(uuid.uuid4().hex,))
        cls.configure(db)

    @classmethod
    def event(cls, db, kind, entity, payload, ident=None, at=None, store=None):
        store = store or db.execute("SELECT value FROM tracking_meta WHERE key='store'").fetchone()[0]
        db.execute('INSERT OR IGNORE INTO tracking_events(id,store,at,kind,entity,payload) VALUES (?,?,?,?,?,?)',
                   (ident or uuid.uuid4().hex, store, at or now_iso(), kind, str(entity), cls.encode(payload)))

    @classmethod
    def observe(cls, db, kind, entity, value, legacy=False):
        entity = str(entity)
        raw = cls.encode(value)
        row = db.execute('SELECT value FROM tracking_heads WHERE kind=? AND entity=?', (kind, entity)).fetchone()
        if row and row[0] == raw:
            return
        before = json.loads(row[0]) if row else None
        cls.event(db, kind, entity, {'schema': 1, 'actor': 'unknown',
                  'provenance': 'legacy_observation' if legacy else 'application_record',
                  'occurred_at': None if legacy else now_iso(), 'change': cls.delta(before, value)})
        db.execute('INSERT OR REPLACE INTO tracking_heads VALUES (?,?,?)', (kind, entity, raw))

    @classmethod
    def identity(cls, db, kind, alias, identity=None):
        row = db.execute('SELECT identity FROM tracking_identities WHERE kind=? AND alias=?', (kind, alias)).fetchone()
        if row:
            return row[0]
        ident = identity or uuid.uuid4().hex
        db.execute('INSERT INTO tracking_identities VALUES (?,?,?)', (kind, alias, ident))
        cls.event(db, 'identity', ident, {'kind': kind, 'alias': alias, 'identity': ident, 'provenance': 'observed_alias'})
        return ident

    @classmethod
    def install(cls, db, tables):
        """Track durable columns, including REPLACE and revocations, atomically.

        A head per logical key handles SQLite's INSERT OR REPLACE without relying
        on recursive deletion triggers. Transient rows/BLOBs never enter history.
        """
        cls.schema(db)
        for table, spec in tables.items():
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                continue
            keys, columns = spec[:2]
            kind = spec[2] if len(spec) > 2 else table
            def entity(prefix):
                return 'json_array(' + ','.join(prefix + '.' + k for k in keys) + ')'
            def projection(prefix):
                parts = ["'%s',%s.%s" % (c, prefix, c) for c in columns]
                if table=='features':
                    parts.append("'sha',(SELECT sha FROM cache WHERE path=%s.path AND stamp=%s.stamp)" % (prefix,prefix))
                if table=='errors':
                    parts.append("'last_known_sha',(SELECT sha FROM cache WHERE path=%s.path)" % prefix)
                if table == 'pairs':
                    for side in ('a', 'b'):
                        for col in ('sha', 'path', 'stamp'):
                            parts.append("'%s_%s',(SELECT %s FROM files WHERE id=%s.%s)" % (side, col, col, prefix, side))
                return "tracking_project('%s',json_object(%s))" % (table, ','.join(parts))
            for action in ('INSERT', 'UPDATE', 'DELETE'):
                prefix = 'OLD' if action == 'DELETE' else 'NEW'
                ident = entity(prefix)
                after = "'null'" if action == 'DELETE' else projection(prefix)
                before = "(SELECT value FROM tracking_heads WHERE kind='%s' AND entity=%s)" % (kind, ident)
                payload = 'tracking_patch(%s,%s)' % (before, after)
                # Undecided pair creation/scan resets are not review decisions.
                condition = " AND (%s.decision IS NOT NULL OR OLD.decision IS NOT NULL)" % prefix if table == 'pairs' and action=='UPDATE' else " AND %s.decision IS NOT NULL" % prefix if table=='pairs' else ''
                if table in ('pairs','files','cache','features','vectors','hashes','errors','aligned_tasks') and action == 'DELETE':
                    continue  # pairs are transient; durable ignored/separation tables cover revocation.
                db.execute("""CREATE TRIGGER IF NOT EXISTS tracking_%s_%s AFTER %s ON %s BEGIN
                    INSERT INTO tracking_events(id,store,at,kind,entity,payload)
                    SELECT lower(hex(randomblob(16))),(SELECT value FROM tracking_meta WHERE key='store'),
                    strftime('%%Y-%%m-%%dT%%H:%%M:%%fZ','now'),'%s',%s,%s WHERE %s IS NOT NULL%s;
                    INSERT OR REPLACE INTO tracking_heads(kind,entity,value)
                    SELECT '%s',%s,%s WHERE 1%s;
                    END""" % (table, action.lower(), action, table, kind, ident, payload, payload, condition, kind, ident, after, condition))
            marker = 'backfill:' + table
            if not db.execute('SELECT 1 FROM tracking_meta WHERE key=?', (marker,)).fetchone():
                where = " WHERE decision IS NOT NULL AND decision != ''" if table == 'pairs' else ''
                for entity_key, raw in db.execute('SELECT %s,%s FROM %s AS row%s' % (entity('row'), projection('row'), table, where)).fetchall():
                    cls.observe(db, kind, entity_key, json.loads(raw), legacy=True)
                db.execute('INSERT INTO tracking_meta VALUES (?,?)', (marker, now_iso()))

    def __init__(self, path, store=None):
        import sqlite3
        self.path = Path(path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.schema(db, store)

    def ingest(self, events):
        import sqlite3
        if not events:
            return
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            for e in events:
                self.event(db, e['kind'], e['entity'], e['payload'], e['id'], e['at'], e['store'])
                if e['kind']=='source.appearance':
                    payload=e['payload'];source=payload.get('source');record=payload.get('catalog_record')
                    origins=[v for v in (source,record) if isinstance(v,dict)]
                    origins += [o for v in list(origins) for o in (v.get('origins') if isinstance(v.get('origins'),list) else []) if isinstance(o,dict)]
                    for origin in origins:
                        for key in ('path','original_path','quarantine_path'):
                            path=origin.get(key)
                            if isinstance(path,str) and path:
                                parent=str((PureWindowsPath(path) if '\\' in path else Path(path)).parent)
                                self.identity(db,'folder',parent)

    @classmethod
    def rows(cls, db, after=0, limit=None):
        query = 'SELECT seq,id,store,at,kind,entity,payload FROM tracking_events WHERE seq>? ORDER BY seq'
        args = [after]
        if limit is not None:
            query += ' LIMIT ?'; args.append(limit)
        return [{'seq': r[0], 'id': r[1], 'store': r[2], 'at': r[3], 'kind': r[4], 'entity': r[5],
                 'payload': json.loads(r[6])} for r in db.execute(query, args)]

    def export(self):
        import sqlite3
        with closing(sqlite3.connect(self.path)) as db, db:
            return ('\n'.join(self.encode(e) for e in self.rows(db)) + '\n').encode()

    @staticmethod
    def decode(content):
        events = [json.loads(line) for line in content.splitlines() if line.strip()]
        for e in events:
            if not all(isinstance(e.get(k), str) for k in ('id', 'store', 'at', 'kind', 'entity')) or not isinstance(e.get('payload'), dict):
                raise ValueError('Invalid tracking archive.')
        return events

    def coverage(self, records):
        import sqlite3
        if not records:return
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            for record in records:
                key = hashlib.sha256(self.encode([record.get('media_id'),record.get('sha256'),record.get('stamp'),record.get('recipes')]).encode()).hexdigest()
                self.observe(db,'analysis.library',key,record)

    def diagnostics(self):
        import sqlite3
        with closing(sqlite3.connect(self.path)) as db, db:
            return {'schema': self.SCHEMA, 'instance':db.execute("SELECT value FROM tracking_meta WHERE key='instance'").fetchone()[0], 'events': db.execute('SELECT count(*) FROM tracking_events').fetchone()[0],
                    'bytes': self.path.stat().st_size}


def original_post_order(name, post):
    # Match Workbench bulk.sources.original_order_key, including Instagram slides 2 and 10.
    parts = tuple((1, int(p)) if p.isdecimal() and len(p) <= 255 else (0, p.casefold())
                  for p in re.split(r'(\d+)', name))
    slide = re.search(r'(?:^|_)(\d{1,255})\.[^.]+$', name) if post.startswith('instagram:') else None
    return (0, int(slide[1]), parts) if slide else (1, 0, parts)


class OriginalPostHistory:
    """Rebuildable read index over the Library and transferred Workbench journal."""
    PAGE = 24
    fields = ('sha', 'path', 'sources', 'origins', 'copies', 'media_type', 'quarantine_only')
    cursor = 'original-post-index-v1'

    def __init__(self, store):
        from collections import OrderedDict
        self.store = store
        self.lock = threading.Lock()
        self.preview_salt = uuid.uuid4()
        self.preview_sources = OrderedDict()
        self.preview_slots = threading.BoundedSemaphore(2)

    @staticmethod
    def basename(path):
        return re.split(r'[/\\]', path)[-1] if isinstance(path, str) else ''

    @staticmethod
    def hashes(record):
        copies = record.get('copies')
        values = [record.get('sha')]
        if isinstance(copies, list):
            values.extend(c.get('sha') for c in copies if isinstance(c, dict))
        return {v for v in values if isinstance(v, str) and re.fullmatch('[a-f0-9]{64}', v)}

    @classmethod
    def memberships(cls, record, name=''):
        sources = record.get('sources')
        origins = record.get('origins')
        observed = [record]
        if isinstance(origins, list):
            observed.extend(o for o in origins if isinstance(o, dict))
        if isinstance(sources, dict):
            observed.extend({**s, 'key': k} for k, s in sources.items() if isinstance(s, dict))
        posts = {}
        for origin in observed:
            key, kind = origin.get('key'), origin.get('kind')
            if kind not in ('instagram', 'forum') or not isinstance(key, str) or not key:
                continue
            filename = cls.basename(origin.get('original_path') or origin.get('path')) or name or cls.basename(record.get('path'))
            info = {k: origin[k] for k in ('kind', 'label', 'post_id', 'post_date') if isinstance(origin.get(k), str) and origin[k]}
            info.setdefault('label', info.get('post_id') or key)
            if key not in posts or (filename and original_post_order(filename, key) < original_post_order(posts[key][1], key)):
                posts[key] = (info, filename)
        return posts

    @staticmethod
    def change(previous, payload, fields):
        change = payload.get('change') or {}
        if 'after' in change:
            value = change['after']
            return {k: value[k] for k in fields if k in value} if isinstance(value, dict) else {}
        result = dict(previous)
        for key, delta in (change.get('changes') or {}).items():
            if key in fields and isinstance(delta, dict):
                if delta.get('removed'):
                    result.pop(key, None)
                elif 'after' in delta:
                    result[key] = delta['after']
        return result

    def index_event(self, db, event):
        kind, origin, entity, raw = event
        payload = json.loads(raw)
        if kind == 'inventory.batch':
            prior = db.execute('SELECT collection,owner,roots FROM post_batches WHERE store=? AND job=?', (origin, entity)).fetchone()
            before = {'collection_id': prior[0], 'config': {'character_id': prior[1], 'roots': json.loads(prior[2])}} if prior else {}
            value = self.change(before, payload, ('collection_id', 'config'))
            config = value.get('config') if isinstance(value.get('config'), dict) else {}
            roots = config.get('roots') if isinstance(config.get('roots'), list) else []
            db.execute('INSERT OR REPLACE INTO post_batches VALUES (?,?,?,?,?)',
                       (origin, entity, value.get('collection_id') or '', config.get('character_id') or '',
                        TrackingJournal.encode([r for r in roots if isinstance(r, str)])))
            return
        if kind == 'source.catalog':
            collection, sep, key = entity.partition(':')
            if not sep or not key:
                return
            previous = db.execute('SELECT id,data FROM post_records WHERE store=? AND entry=? AND collection=?',
                                  (origin, key, collection)).fetchone()
            record = self.change(json.loads(previous[1]) if previous else {}, payload, self.fields)
            if previous:
                db.execute('DELETE FROM post_hashes WHERE record=?', (previous[0],))
                db.execute('DELETE FROM post_members WHERE record=?', (previous[0],))
            digest = record.get('sha') or ''
            rid = self.record(db, origin, key, collection, digest, record)
            hashes = self.hashes(record)
            posts = self.memberships(record)
        else:
            if kind == 'library.media':
                # Libraries created before source.appearance have an initial observed snapshot.
                snapshot = (payload.get('change') or {}).get('after') or {}
                payload = snapshot if isinstance(snapshot, dict) else {}
            digest = payload.get('sha256')
            if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
                return
            source = payload.get('source') or {}
            catalog = payload.get('catalog_record') or {}
            name = payload.get('original_name') or ''
            posts = {}
            hashes = {digest}
            for record in (source, catalog):
                if isinstance(record, dict):
                    posts.update(self.memberships(record, name))
                    hashes.update(self.hashes(record))
            if not posts and len(hashes) == 1:
                return
            # A different file can later replace this stable Library ID. Keep the two byte identities separate.
            rid = self.record(db, digest, entity, '', digest, {})
        db.executemany('INSERT OR IGNORE INTO post_hashes VALUES (?,?)', ((rid, h) for h in hashes))
        for key, (info, name) in posts.items():
            db.execute('INSERT OR IGNORE INTO post_members VALUES (?,?,?,?)',
                       (rid, key, TrackingJournal.encode(info), name))

    @staticmethod
    def record(db, store, entry, collection, digest, data):
        encoded = TrackingJournal.encode(data)
        db.execute('''INSERT INTO post_records(store,entry,collection,digest,data) VALUES (?,?,?,?,?)
                      ON CONFLICT(store,entry,collection) DO UPDATE SET digest=excluded.digest,data=excluded.data''',
                   (store, entry, collection, digest, encoded))
        return db.execute('SELECT id FROM post_records WHERE store=? AND entry=? AND collection=?', (store, entry, collection)).fetchone()[0]

    def refresh(self, db):
        db.executescript('''
            CREATE TABLE IF NOT EXISTS post_records(id INTEGER PRIMARY KEY,store TEXT,entry TEXT,collection TEXT,digest TEXT,data TEXT,UNIQUE(store,entry,collection));
            CREATE TABLE IF NOT EXISTS post_hashes(record INTEGER,sha TEXT,PRIMARY KEY(record,sha));
            CREATE INDEX IF NOT EXISTS post_hash_lookup ON post_hashes(sha,record);
            CREATE TABLE IF NOT EXISTS post_members(record INTEGER,post TEXT,info TEXT,name TEXT,PRIMARY KEY(record,post));
            CREATE INDEX IF NOT EXISTS post_member_lookup ON post_members(post,record);
            CREATE TABLE IF NOT EXISTS post_batches(store TEXT,job TEXT,collection TEXT,owner TEXT,roots TEXT,PRIMARY KEY(store,job));
        ''')
        row = db.execute('SELECT value FROM tracking_meta WHERE key=?', (self.cursor,)).fetchone()
        after = int(row[0]) if row else 0
        through = db.execute('SELECT COALESCE(max(seq),0) FROM tracking_events').fetchone()[0]
        while after < through:
            # A batch commits its cursor with its rows. Large histories yield the writer lock between batches.
            with db:
                rows = db.execute("""SELECT seq,kind,store,entity,payload FROM tracking_events
                    WHERE seq>? AND seq<=? AND (kind IN ('source.appearance','source.catalog','inventory.batch')
                      OR (kind='library.media' AND json_extract(payload,'$.provenance')='legacy_observation'))
                    ORDER BY seq LIMIT 512""", (after, through)).fetchall()
                for seq, *event in rows:
                    self.index_event(db, event)
                after = rows[-1][0] if len(rows) == 512 else through
                db.execute('INSERT OR REPLACE INTO tracking_meta VALUES (?,?)', (self.cursor, str(after)))

    def saved_sources(self, db, item):
        seen = {}
        def add(source, fallback):
            if not isinstance(source, dict):
                return
            url = source.get('url')
            if not isinstance(url, str) or not re.match(r'^https?://[^\s/?#]+', url, re.I):
                url = ''
            path = source.get('original_path') or source.get('path') or ''
            path = path if isinstance(path, str) else ''
            name = self.basename(path) or fallback or ''
            if name or path or url:
                seen[(name, path, url)] = {'name': name, 'path': path, 'url': url}
            for child in (source.get('origins') if isinstance(source.get('origins'), list) else []):
                if isinstance(child, dict) and (child.get('original_path') or child.get('path')):
                    add({k: child.get(k) for k in ('path','original_path','url')}, name)
        add(item.get('source') or {}, item.get('original_name'))
        for (raw,) in db.execute("SELECT payload FROM tracking_events WHERE kind='source.appearance' AND entity=? ORDER BY seq", (item['id'],)):
            observed = json.loads(raw)
            if observed.get('sha256') == item['sha256']:
                add(observed.get('source'), observed.get('original_name'))
                if isinstance(observed.get('catalog_record'), dict):
                    add(observed['catalog_record'], observed.get('original_name'))
        return list(seen.values())

    @classmethod
    def collect_order(cls, posts, record):
        """Save the strongest position observed for this photo in each named post."""
        if not isinstance(record, dict):
            return
        sources = record.get('sources') or {}
        origins = [record]
        if isinstance(record.get('origins'), list):
            origins.extend(record['origins'])
        if isinstance(sources, dict):
            origins.extend(dict(value, key=key) for key, value in sources.items() if isinstance(value, dict))
        for origin in origins:
            if not isinstance(origin, dict) or origin.get('kind') not in ('forum', 'instagram'):
                continue
            post = origin.get('key')
            if not isinstance(post, str) or not post.startswith(origin['kind'] + ':'):
                continue
            name = cls.basename(origin.get('original_path') or origin.get('path') or record.get('path'))
            position = origin.get('position')
            if isinstance(position, list) and position and all(type(n) is int and n >= 0 for n in position):
                key = (0, tuple(position))
            elif name:
                key = (1, original_post_order(name, post), name)
            else:
                continue
            if post not in posts or key < posts[post]:
                posts[post] = key

    @staticmethod
    def ordered_members(members, evidence, media):
        by_post = {}
        for mid in members:
            for post, rank in evidence.get(mid, {}).items():
                by_post.setdefault(post, {})[mid] = rank
        ordered = []
        while by_post:
            post = min(by_post, key=lambda key: (-len(by_post[key]), key))
            rows = by_post.pop(post)
            # Workbench can recover a missing forum ordinal from its download filename
            # when other members have recorded link positions.
            has_positions = any(rank[0] == 0 for rank in rows.values())
            def key(mid):
                rank = rows[mid]
                if has_positions and rank[0] and post.startswith('forum:smg:'):
                    match = re.match(r'(\d{1,255})_(\d{1,255})_', rank[2])
                    if match and post.endswith(':' + match[1]):
                        rank = (0, (int(match[2]),))
                return rank, media[mid]['sha256'], mid
            ordered.extend(sorted(rows, key=key))
            for mid in rows:
                for other in evidence[mid]:
                    if other in by_post:
                        by_post[other].pop(mid, None)
                        if not by_post[other]:
                            del by_post[other]
        known = set(ordered)
        return ordered + [mid for mid in members if mid not in known]

    def order_sets(self, groups, incoming=None):
        """Reorder existing member IDs using current imports and digest-bound transfer history."""
        groups = [group for group in groups if not group.get('manual_order')]
        if not groups:
            return False
        import sqlite3
        media = {m['id']: m for m in self.store.data['media']}
        wanted = {mid for group in groups if len(group['media_ids']) > 1 for mid in group['media_ids'] if mid in media}
        evidence = {}
        if wanted:
            with self.lock, closing(sqlite3.connect(self.store.tracking.path, timeout=30)) as db:
                self.refresh(db)
                owners = {}
                for store, collection, owner in db.execute('SELECT DISTINCT store,collection,owner FROM post_batches'):
                    owners.setdefault((store, collection), set()).add(owner)
                for mid in wanted:
                    item = media[mid]
                    posts = evidence[mid] = {}
                    self.collect_order(posts, item.get('source'))
                    digests = {item['sha256']}
                    # Receipts carry explicit keeper choices and downloader positions,
                    # including exact reimports whose Library file predates Workbench.
                    for raw, in db.execute("SELECT payload FROM tracking_events WHERE kind='source.appearance' AND entity=?", (mid,)):
                        obs = json.loads(raw)
                        if obs.get('sha256') == item['sha256']:
                            self.collect_order(posts, obs.get('source'))
                            record = obs.get('catalog_record') or {}
                            self.collect_order(posts, record)
                            digests.update(self.hashes(record))
                    record = (incoming or {}).get(mid)
                    if record:
                        self.collect_order(posts, record)
                        digests.update(self.hashes(record))
                    for digest in digests:
                        for store, collection, raw in db.execute('''SELECT r.store,r.collection,r.data
                                FROM post_hashes h JOIN post_records r ON r.id=h.record
                                WHERE h.sha=? AND length(r.collection)>0''', (digest,)):
                            if owners.get((store, collection)) == {item['character_id']}:
                                self.collect_order(posts, json.loads(raw))
        changed = False
        for group in groups:
            members = group['media_ids']
            if not any(evidence.get(mid) for mid in members):
                continue
            ordered = self.ordered_members(members, evidence, media)
            if ordered != members:
                group['media_ids'] = ordered
                changed = True
                if group.get('under_review'):
                    group['review_revision'] = uuid.uuid4().hex
            if group.get('organizer_member_order') != 'post-v1':
                group['organizer_member_order'] = 'post-v1'
                changed = True
        return changed

    def view(self, mid, requested=None, offset=None):
        import sqlite3
        with self.store.lock:
            item = self.store.media_item(mid)
            if not item:
                raise KeyError('This photo is no longer in the Library.')
            item = dict(item)
            owner = item['character_id']
            library = {m['id']: (m['sha256'], m.get('media_type', 'image')) for m in self.store.data['media'] if m['character_id'] == owner}
        by_hash = {digest: ident for ident, (digest, _) in library.items()}
        with self.lock, closing(sqlite3.connect(self.store.tracking.path, timeout=30)) as db:
            self.refresh(db)
            owners = {}
            for store, collection, character in db.execute("SELECT DISTINCT store,collection,owner FROM post_batches WHERE owner<>''"):
                owners.setdefault((store, collection), set()).add(character)
            # Seed Workbench lookup with the current file and any copy the user explicitly kept at import.
            direct = db.execute("SELECT id FROM post_records WHERE store=? AND entry=? AND collection=''", (item['sha256'], mid)).fetchone()
            seeds = {item['sha256']}
            if direct:
                seeds.update(row[0] for row in db.execute('SELECT sha FROM post_hashes WHERE record=?', direct))
            anchors = {}
            for digest in seeds:
                for key, info, store, collection, entry, sha in db.execute('''SELECT m.post,m.info,r.store,r.collection,r.entry,r.digest
                    FROM post_hashes h JOIN post_records r ON r.id=h.record JOIN post_members m ON m.record=r.id
                    WHERE h.sha=?''', (digest,)):
                    scope = (store, collection)
                    if collection and scope in owners and owner not in owners[scope]:
                        continue
                    if not collection and (entry != mid or sha != item['sha256']):
                        continue
                    anchor = anchors.setdefault(key, {'info': dict(json.loads(info), key=key), 'scopes': set()})
                    if collection:
                        anchor['scopes'].add(scope)
            # Legacy media snapshots are also usable if the first full backup had no journal.
            source = item.get('source') if isinstance(item.get('source'), dict) else {}
            for key, (info, _) in self.memberships(source, item.get('original_name') or '').items():
                anchors.setdefault(key, {'info': dict(info, key=key), 'scopes': set()})
            posts = sorted((a['info'] for a in anchors.values()), key=lambda p: (p['label'].casefold(), p['key']))
            result = {'posts': posts, 'sources': self.saved_sources(db, item), 'page': None}
            if requested is not None and requested not in anchors:
                raise ValueError('This post is not connected to the selected photo.')
            if not posts:
                return result
            post = requested or posts[0]['key']
            scopes = anchors[post]['scopes']
            rows = db.execute('''SELECT r.entry,r.digest,r.store,r.collection,m.name,group_concat(h.sha),r.id
                FROM post_members m JOIN post_records r ON r.id=m.record JOIN post_hashes h ON h.record=r.id
                WHERE m.post=? GROUP BY r.id''', (post,)).fetchall()
            photos = {}
            # Library records first, so a deliberately retained copy resolves to its Library identity.
            aliases = dict(by_hash)
            for entry, digest, _, collection, _, hashes, _ in rows:
                if not collection and entry in library and library[entry][0] == digest:
                    for h in hashes.split(','):
                        aliases.setdefault(h, entry)
            # From the selected keeper, identify its explicitly retained source copy as this photo.
            aliases.update(dict.fromkeys(seeds, mid))
            previews = {}
            for entry, digest, store, collection, name, hashes, rid in rows:
                if collection:
                    if (store, collection) not in scopes:
                        continue
                    connected = [aliases[h] for h in hashes.split(',') if h in aliases]
                    media = mid if mid in connected else aliases.get(digest) or next(iter(sorted(connected)), None)
                else:
                    if entry not in library or library[entry][0] != digest:
                        continue
                    media = entry
                key = media or digest
                row = photos.setdefault(key, {'name': name, 'media_id': media, 'current': media == mid})
                if name and (not row['name'] or original_post_order(name, post) < original_post_order(row['name'], post)):
                    row['name'] = name
                if media:
                    row['media_type'] = library[media][1]
                if collection and 'workbench' not in row:
                    row['workbench'] = {'collection': collection, 'photo': digest}
                if collection and not media:
                    previews.setdefault(key, []).append((rid, store, collection))
            if mid not in photos:
                photos[mid] = {'name': item['original_name'], 'media_id': mid, 'current': True, 'media_type': item.get('media_type', 'image')}
            ordered = sorted(photos.items(), key=lambda kv: (original_post_order(kv[1]['name'], post), kv[0]))
            focus = next(i for i, (k, _) in enumerate(ordered) if k == mid)
            start = focus if offset is None else max(0, min(int(offset), len(ordered) - 1))
            start = start // self.PAGE * self.PAGE
            page = ordered[start:start + self.PAGE]
            roots_by_scope = {}
            for key, photo in page:
                for rid, store, collection in previews.get(key, []):
                    scope = (store, collection)
                    if scope not in roots_by_scope:
                        roots_by_scope[scope] = sorted({p for (paths,) in db.execute(
                            "SELECT roots FROM post_batches WHERE store=? AND collection=? AND (owner='' OR owner=?)",
                            (store, collection, owner)) for p in json.loads(paths)})
                    if roots_by_scope[scope]:
                        record = json.loads(db.execute('SELECT data FROM post_records WHERE id=?', (rid,)).fetchone()[0])
                        preview = self.offer_preview(record, roots_by_scope[scope])
                        if preview:
                            photo['preview'] = preview
                            break
            result['page'] = {'post': post, 'offset': start, 'total': len(ordered), 'limit': self.PAGE, 'focus': focus,
                              'workbench': photos[mid].get('workbench'), 'items': [r for _, r in page]}
            return result

    @staticmethod
    def local_path(raw):
        if not isinstance(raw, str) or not raw or '\x00' in raw:
            return None
        if os.name == 'nt' and (not re.match(r'^[a-zA-Z]:[/\\]', raw) or ':' in raw[2:]):
            return None
        path = Path(raw)
        if not path.is_absolute() or '..' in path.parts or raw.startswith(('//', '\\\\')):
            return None
        if os.name == 'nt' and any(PureWindowsPath(p).is_reserved() for p in path.parts[1:]):
            return None
        return path

    def offer_preview(self, record, roots):
        # Only paths from the recorded Workbench inventory can reach the photo reader.
        # The browser receives a short-lived handle, never an arbitrary-path file service.
        digest = record.get('sha')
        if record.get('media_type') == 'video' or not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
            return None
        folders = [p for root in roots if (p := self.local_path(root))]
        locations = [record.get('path')]
        for c in (record.get('copies') if isinstance(record.get('copies'), list) else []):
            if isinstance(c, dict) and c.get('sha') == digest:
                locations.append(c.get('path'))
        paths = [p for raw in locations if (p := self.local_path(raw)) and any(f in p.parents for f in folders)]
        if not paths:
            return None
        paths = tuple(dict.fromkeys(paths))
        token = uuid.uuid5(self.preview_salt, TrackingJournal.encode([digest, *map(str, paths)])).hex
        self.preview_sources[token] = (time.monotonic(), digest, paths)
        self.preview_sources.move_to_end(token)
        while len(self.preview_sources) > 1024:
            self.preview_sources.popitem(last=False)
        return token

    def preview(self, token, large):
        import io, stat, warnings
        with self.lock:
            source = self.preview_sources.get(token)
        if not source or time.monotonic() - source[0] > 3600 or Image is None:
            return None
        limit = 96 * 1024 * 1024
        with self.preview_slots:
            for path in source[2]:
                try:
                    # Refuse junctions, links and special files before opening an inventory path.
                    if any(p.is_symlink() or getattr(p.lstat(), 'st_file_attributes', 0) & 0x400 for p in [*reversed(path.parents), path]):
                        continue
                    entry = path.stat()
                    if not stat.S_ISREG(entry.st_mode) or not 0 < entry.st_size <= limit:
                        continue
                    with path.open('rb') as stream:
                        raw = stream.read(entry.st_size + 1)
                    if len(raw) != entry.st_size or hashlib.sha256(raw).hexdigest() != source[1]:
                        continue
                    with warnings.catch_warnings():
                        warnings.simplefilter('error', Image.DecompressionBombWarning)
                        with Image.open(io.BytesIO(raw)) as photo:
                            size = (1280, 1280) if large else (320, 320)
                            photo.draft('RGB', size)
                            photo.thumbnail(size)
                            image = ImageOps.exif_transpose(photo).convert('RGB')
                            output = io.BytesIO()
                            image.save(output, format='JPEG', quality=86)
                            return output.getvalue()
                except (OSError, ValueError, OverflowError, Image.DecompressionBombError, Image.DecompressionBombWarning):
                    continue
        return None


def running_post_organizer():
    """Use the same loopback address file as the Windows suite. No redirects, proxy, or browser token."""
    import http.client
    local = os.environ.get('LOCALAPPDATA')
    if not local:
        return None
    try:
        with (Path(local) / 'LocalDuplicateReview' / 'running-url.txt').open(encoding='utf-8-sig') as url_file:
            addr = url_file.read(160).strip()
        match = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})/organizer', addr)
        if not match or int(match[1]) > 65535:
            return None
        with closing(http.client.HTTPConnection('127.0.0.1', int(match[1]), timeout=0.8)) as client:
            client.request('GET', '/api/workbench/post-navigation')
            reply = client.getresponse()
            if reply.status == 200 and json.loads(reply.read(256)).get('post_navigation') == 1:
                return addr
    except (OSError, ValueError, http.client.HTTPException, AttributeError):
        pass
    return None


# Balanced v2 crop geometry. This consumes only normalized evidence from the local model.
BODY_CROP_MEDIAPIPE_VERSION = '0.10.32'
BODY_CROP_MODEL_SHA256 = '5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1'
BODY_CROP_MODEL_URL = ('https://storage.googleapis.com/mediapipe-models/pose_landmarker/'
                       'pose_landmarker_full/float16/1/pose_landmarker_full.task')
_BODY_CROP_CONFIG = {'max_foreground_trim': .075, 'padding_weight': 1.75, 'headroom': .028}


def _body_fit(size):
    # The card aperture is 840 by 1120 in the reference artwork.
    scale = min(840 / size[0], 1120 / size[1])
    width, height = size[0] * scale / 840, size[1] * scale / 1120
    result = _body_cover([.5 - width / 2, .5 - height / 2, width, height])
    result['rect'] = [0, 0, 1, 1]
    return result


def _body_cover(rect):
    x, y, w, h = rect
    clip = lambda value: min(1, max(0, value))
    visible = [clip(-x/w), clip(-y/h), clip((1-x)/w), clip((1-y)/h)]
    photo_area = _body_area(visible)*w*h
    return {'rect': visible, 'padding': max(0, min(1, 1 - photo_area)), 'render':rect}


def _body_area(rect):
    return max(0, rect[2]-rect[0])*max(0, rect[3]-rect[1])


_BODY_GROUPS = {
    'head':range(0,11), 'shoulders':range(11,13), 'arms and hands':range(13,23),
    'hips':range(23,25), 'legs and feet':range(25,33),
}
_BODY_CORE = {11,12,23,24}
_BODY_CONFIDENCE = .55
_BODY_MAX_PADDING = .18


def _body_trusted(landmarks):
    return {
        i:(point['x'],point['y']) for i,point in enumerate(landmarks)
        if all(isinstance(point.get(k),(float,int)) and math.isfinite(point[k]) for k in ('x','y','visibility','presence'))
        and 0 <= point['x'] <= 1 and 0 <= point['y'] <= 1
        and min(point['visibility'],point['presence']) >= _BODY_CONFIDENCE
    }


def _body_plausible(points):
    # Either anchored torso evidence or an upper-body crop with head and shoulder evidence.
    return bool({11,12}&points.keys()) and (len(_BODY_CORE&points.keys()) >= 2 or
                                           (len(set(_BODY_GROUPS['head'])&points.keys()) >= 3 and len(points)>=5))


def _body_supported(points, mask):
    if not mask or not all(math.isfinite(v) and 0 <= v <= 1 for v in mask['bounds']):
        return False
    # Check mask agreement around visible head and torso anchors.
    anchor = (_BODY_CORE|set(_BODY_GROUPS['head']))&points.keys()
    return len(anchor&set(mask['anchored'])) >= max(2, math.ceil(.50*len(anchor)))


def _body_guarded_area(evidence):
    left, top, right, bottom = evidence['mask']['bounds']
    for x,y in evidence['points'].values():
        left, top, right, bottom = min(left,x), min(top,y), max(right,x), max(bottom,y)
    # Allow for hair, hands, and stride around the actual observed evidence. Guards stop at source edges.
    margin_x = max(.015,.045*(right-left))
    margin_y = max(.015,.045*(bottom-top))
    return [max(0,left-margin_x),max(0,top-margin_y),min(1,right+margin_x),min(1,bottom+margin_y)]


def _body_dimension_start(length, left, right):
    if length >= 1:
        return (1-length)/2
    aim = .35*.5 + .65*(left+right)/2
    return min(1-length,left,max(0,right-length,aim-length/2))


def _body_retention(rect, credible):
    def inside(x, y):
        return rect[0]-1e-9 <= x <= rect[2]+1e-9 and rect[1]-1e-9 <= y <= rect[3]+1e-9
    points = [point for pose in credible for point in pose['points'].values()]
    retained = sum(inside(x,y) for x,y in points)
    result = {'retainedLandmarks':retained, 'droppedLandmarks':len(points)-retained}
    if len(credible) == 1 and _body_supported(credible[0]['points'],credible[0]['mask']):
        mask = credible[0]['mask']
        g = mask['gridSize']
        visible = sum(count for i,count in mask['grid'] if inside((i%g+.5)/g,(i//g+.5)/g))
        result['foregroundRetainedPercentApprox'] = round(100*visible/mask['foregroundPixels'],1)
    return result


def _body_wide_geometry(size, points, mask):
    # The wider variant keeps the supported outline and all reliable joints.
    guard = _body_guarded_area({'points': points, 'mask': mask})
    ratio = .75 * size[1] / size[0]
    height = max(min(1, 1 / ratio), guard[3] - guard[1], (guard[2] - guard[0]) / ratio)
    width = height * ratio
    left = _body_dimension_start(width, guard[0], guard[2])
    top = _body_dimension_start(height, guard[1], guard[3])
    geometry = _body_cover([-left / width, -top / height, 1 / width, 1 / height])
    if geometry['padding'] > _BODY_MAX_PADDING or _body_area(geometry['rect']) >= .995:
        return _body_fit(size)
    return geometry


_BODY_MAJOR_JOINTS = {13,14,25,26}
_BODY_HEAD = set(_BODY_GROUPS['head'])
_BODY_ENDPOINTS = {15,16,27,28}


def _body_protection(size, points, mask):
    """Protect reliable head/core points and mask-supported elbows and knees."""
    major = _BODY_MAJOR_JOINTS & set(mask['anchored'])
    hard = {i:p for i,p in points.items() if i in _BODY_HEAD | _BODY_CORE | major}
    # Hair/face and core get space in actual source pixels, including for reclined subjects.
    face = [p for i,p in hard.items() if i in _BODY_HEAD]
    face_span = max((math.dist((x*size[0],y*size[1]),(u*size[0],v*size[1]))
                     for x,y in face for u,v in face), default=0)
    edge = [[],[]]
    for i,point in hard.items():
        margin = (.037 if i in _BODY_HEAD else .018) * min(size)
        if i in _BODY_HEAD:
            margin = max(margin,.22*face_span)
        for axis in (0,1):
            edge[axis].extend((point[axis]-margin/size[axis],point[axis]+margin/size[axis]))
    guard = [max(0,min(edge[0])),max(0,min(edge[1])),min(1,max(edge[0])),min(1,max(edge[1]))]
    soft = {i:p for i,p in points.items() if i not in hard}
    return guard, hard, soft


def _body_foreground_axis(mask, axis):
    counts = [0]*mask['gridSize']
    for cell,pixels in mask['grid']:
        index = cell % len(counts) if axis == 0 else cell // len(counts)
        counts[index] += pixels
    denominator = mask['foregroundPixels']
    return [count/denominator for count in counts]


def _body_outside_mass(hist, start, length):
    bins = len(hist)
    stop = start+length
    kept = sum(count*max(0,min(stop,(i+1)/bins)-max(start,i/bins))*bins
               for i,count in enumerate(hist))
    return max(0,min(1,1-kept))


def _body_crop_geometries(size, guard, mask, soft, config):
    ratio = .75 * size[1] / size[0]
    axis = 0 if ratio <= 1 else 1
    full_length = min(ratio,1/ratio)
    bins = _body_foreground_axis(mask,axis)
    target_center = .35*.5 + .65*(mask['bounds'][axis]+mask['bounds'][axis+2])/2
    for step in range(21):
        length = full_length+(1-full_length)*step/20
        low = max(0,guard[axis+2]-length)
        high = min(guard[axis],1-length)
        if low > high+1e-9:
            continue
        aim = min(high,max(low,target_center-length/2))
        starts = {low,high,aim,*(low+(high-low)*j/12 for j in range(1,12))}
        for start in sorted(starts):
            mass = _body_outside_mass(bins,start,length)
            if mass > config['max_foreground_trim']+1e-9:
                continue
            trimmed = [i for i,p in soft.items() if not start-1e-9 <= p[axis] <= start+length+1e-9]
            endpoint_cost = sum(.045 if i in _BODY_ENDPOINTS else .012 if i in _BODY_MAJOR_JOINTS else .006 for i in trimmed)
            # Penalize whole endpoints more than individual fingers or toes, independent of area.
            wide = length/full_length
            other = (1-wide)/2
            view = (start,other,length,wide) if axis == 0 else (other,start,wide,length)
            padding = 1-1/wide
            composition = abs(start+length/2-target_center)*.12
            loss = config['padding_weight']*padding + 2*mass + endpoint_cost + composition
            yield (loss,-length,start), view, mass, trimmed


def _body_fuller_geometry(size, points, mask, config):
    guard, _, soft = _body_protection(size, points, mask)
    solution = min(_body_crop_geometries(size, guard, mask, soft, config), key=lambda row: row[0], default=None)
    if solution is None:
        return _body_fit(size)
    _, (x, y, w, h), _, _ = solution
    geometry = _body_cover([-x / w, -y / h, 1 / w, 1 / h])
    return _body_fit(size) if _body_area(geometry['rect']) >= .995 else geometry


_BODY_WEAK_MAX_TRIM = .10
_BODY_EYES = set(range(1,7))
_BODY_LINKED_TIPS = {15:13,16:14,27:25,28:26,29:27,30:28,31:27,32:28}


def _body_midpoint(points, indexes, size):
    axes = [p for i,p in points.items() if i in indexes]
    return tuple(sum(row[a] for row in axes)*size[a]/len(axes) for a in (0,1)) if axes else None


def _body_unit_between(origin, destination):
    delta = [b-a for a,b in zip(origin,destination)]
    length = math.hypot(*delta)
    return tuple(x/length for x in delta) if length else None


def _body_anchored_component(mask, points, origin, size):
    """Follow observed neighboring mask bins from the nearest supported face region."""
    n = mask['gridSize']
    minimum = max(1,max(count for _,count in mask['grid'])*.10)
    grid = {(i%n,i//n):count for i,count in mask['grid'] if count>=minimum}
    if not grid or not (_BODY_HEAD&points.keys()&set(mask['anchored'])):
        return []
    def center(cell):
        return tuple((cell[a]+.5)*size[a]/n for a in (0,1))
    seed = min(grid,key=lambda cell:math.dist(center(cell),origin))
    if math.dist(center(seed),origin) > .05*min(size):
        return []
    seen = {seed}
    queue = deque([seed])
    while queue:
        x,y = queue.popleft()
        for cell in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            if cell in grid and cell not in seen:
                seen.add(cell)
                queue.append(cell)
    return [(center(cell),grid[cell]) for cell in sorted(seen)]


def _body_bounds_for(size, centers, margin):
    return [max(0,(min(p[a] for p in centers)-margin)/size[a]) for a in (0,1)]+[
        min(1,(max(p[a] for p in centers)+margin)/size[a]) for a in (0,1)]


def _body_extend(guard, bounds):
    return [min(guard[0],bounds[0]),min(guard[1],bounds[1]),max(guard[2],bounds[2]),max(guard[3],bounds[3])]


def _body_observed_guard(size, points, mask, headroom, axis):
    guard,hard,soft = _body_protection(size,points,mask)
    evidence = {}
    anchored = set(mask['anchored'])
    tips = {i:p for i,p in soft.items() if i in _BODY_LINKED_TIPS and i in anchored and _BODY_LINKED_TIPS[i] in points.keys() & anchored}
    if tips:
        guard = _body_extend(guard,_body_bounds_for(size,[(x*size[0],y*size[1]) for x,y in tips.values()],.012*min(size)))
        hard.update(tips)
        soft = {i:p for i,p in soft.items() if i not in tips}
        evidence['linkedEndpoints'] = sorted(tips)

    head = _body_midpoint(points,_BODY_EYES,size) or _body_midpoint(points,_BODY_HEAD,size)
    shoulders = _body_midpoint(points,{11,12},size)
    if not head or not shoulders:
        return guard,hard,soft,evidence
    direction = _body_unit_between(shoulders,head)
    mouth = _body_midpoint(points,{9,10},size)
    face_direction = _body_unit_between(mouth,head) if mouth else None
    if not direction:
        return guard,hard,soft,evidence
    if face_direction and sum(a*b for a,b in zip(direction,face_direction)) >= .45:
        direction = _body_unit_between((0,0),tuple(.65*a+.35*b for a,b in zip(direction,face_direction)))

    component = _body_anchored_component(mask,points,head,size)
    face = [(p[0]*size[0],p[1]*size[1]) for i,p in points.items() if i in _BODY_HEAD]
    span = max((math.dist(p,q) for p in face for q in face),default=0)
    minimum = min(size)
    reach = min(.24*minimum,max(.092*minimum,1.55*span))
    width = max(.043*minimum,.74*span)
    crown = []
    for center,_ in component:
        dx,dy = center[0]-head[0],center[1]-head[1]
        forward = dx*direction[0]+dy*direction[1]
        lateral = abs(dx*direction[1]-dy*direction[0])
        if 0 <= forward <= reach and lateral <= width:
            crown.append(center)
    if crown:
        bounds = _body_bounds_for(size,crown,headroom*minimum)
        evidence['observedCrownGuard'] = bounds
        guard = _body_extend(guard,bounds)

    # A long, upright or reclined silhouette may extend past unreliable distal joints.
    # Protect the observed far edge along the head-to-body axis only, never predicted limbs.
    if component and abs(direction[axis]) >= .72:
        orientation = -1 if direction[axis]>0 else 1
        distals = [(center[axis]/size[axis],count) for center,count in component
                   if orientation*(center[axis]-head[axis]) >= .45*size[axis]]
        if distals:
            edge_mass = sum(count for _,count in distals)
            cutoff = max(1,edge_mass*.025)
            running = 0
            for position,count in sorted(distals,reverse=orientation>0):
                running += count
                if running < cutoff:
                    continue
                distal = position+orientation*(.010*minimum/size[axis] + .5/mask['gridSize'])
                distal = max(0,min(1,distal))
                edge = axis if orientation<0 else axis+2
                direction_value = min(guard[edge],distal) if orientation<0 else max(guard[edge],distal)
                guard[edge] = direction_value
                evidence['observedDistalEdge'] = distal
                break
    return guard,hard,soft,evidence


def _body_centered_geometry(axis, length, cover_length):
    wide = length/cover_length
    centered = ((1-length)/2,(1-wide)/2,length,wide)
    x,y,w,h = centered if axis==0 else (centered[1],centered[0],centered[3],centered[2])
    return _body_cover([-x/w,-y/h,1/w,1/h])


def _body_balanced_geometry(size, detections, config):
    """Return balanced framing and optional explicitly reviewable variants."""
    pose = detections[0] if len(detections)==1 else {}
    points = _body_trusted(pose.get('landmarks',[]))
    mask = pose.get('mask')
    credible = [{'points':points,'mask':mask}] if _body_plausible(points) else []
    evidence = {'detectedPoses':len(detections), 'reliableLandmarks':len(points) if credible else 0,
                'observedGroups':{name:sum(i in ids for i in points) if credible else 0 for name,ids in _BODY_GROUPS.items()}}
    ratio = .75*size[1]/size[0]
    axis = 0 if ratio <= 1 else 1
    cover_length = min(ratio,1/ratio)
    fit = _body_fit(size)

    def result(status, reason, geometry, alternate=None, vary=False):
        evidence['retention'] = {'body':_body_retention(geometry['rect'],credible)}
        top = {'status':status,'reason':reason,'evidence':evidence,**geometry}
        if vary:
            variants = {}
            if geometry['padding'] < fit['padding']-.005:
                wider = _body_wide_geometry(size, points, mask) if credible and _body_supported(points, mask) else fit
                if wider['padding'] <= geometry['padding']+.005:
                    wider = fit
                variants['wider'] = {**{k:wider[k] for k in ('render','rect','padding')},
                                     'reason':'Preview more space around the subject.'}
            if alternate and alternate['padding'] < geometry['padding']-.005:
                variants['fuller'] = {**{k:alternate[k] for k in ('render','rect','padding')},
                                      'reason':'Preview less padding. Check the silhouette edges before choosing it.'}
            if variants:
                top['variants'] = variants
        return top

    if len(detections) > 1:
        return result('default','Multiple pose detections. Showing the full photo.',fit)
    if not credible or not _body_supported(points,mask):
        if 1-_BODY_WEAK_MAX_TRIM <= cover_length < .995:
            return result('centered-trim','Pose evidence is limited. Showing a small centered trim.',
                          _body_centered_geometry(axis,cover_length,cover_length),vary=True)
        alt = _body_centered_geometry(axis,max(cover_length,1-_BODY_WEAK_MAX_TRIM),cover_length) if cover_length < 1-_BODY_WEAK_MAX_TRIM else None
        return result('default','Pose evidence is limited. Showing the full photo.',fit,alt,vary=True)
    if cover_length < .48:
        return result('default','Showing the full photo to avoid a large trim at this aspect ratio.',fit)

    guard,hard,soft,extras = _body_observed_guard(size,points,mask,config['headroom'],axis)
    evidence.update(extras,guard=guard,protectedLandmarks=sorted(hard))
    fuller = _body_fuller_geometry(size, points, mask, config)
    solution = min(_body_crop_geometries(size,guard,mask,soft,config),key=lambda row:row[0],default=None)
    if solution is None:
        return result('default','Showing the full photo keeps important visible features in frame.',fit,fuller,vary=True)
    _, (x,y,w,h), mass, trimmed = solution
    geometry = _body_cover([-x/w,-y/h,1/w,1/h])
    rect = geometry['rect']
    if (rect[2]-rect[0])*(rect[3]-rect[1]) >= .995:
        return result('default','Showing the full photo keeps important visible features in frame.',fit,fuller,vary=True)
    evidence['estimatedForegroundTrimPercent'] = round(100*mass,2)
    evidence['trimmedPeripheralLandmarks'] = trimmed
    reason = 'Keeps a little room around important visible features.' if geometry['padding']>.001 else 'Fills the opening using the visible subject as a guide.'
    return result('balanced-guided',reason,geometry,fuller,vary=True)


def _body_protect_placement(geometry, axis, guard):
    """Return the same window, shifted only as much as its guard requires."""
    render = geometry['render']
    length = 1/render[axis+2]
    if length >= 1:
        return geometry
    low = max(0,guard[axis+2]-length)
    high = min(1-length,guard[axis])
    if low > high + 1e-9:
        return None
    start = -render[axis]*length
    if low-1e-9 <= start <= high+1e-9:
        return geometry
    corrected = list(render)
    corrected[axis] = -min(high,max(low,start))/length
    return {**geometry,**_body_cover(corrected)}


def body_crop_geometry(size, detections):
    """Use the frozen v2 profile with reliable face/core protection when masks fail."""
    proposal = _body_balanced_geometry(size, detections, _BODY_CROP_CONFIG)
    if len(detections) != 1:
        return proposal
    pose = detections[0]
    points = _body_trusted(pose.get('landmarks',[]))
    if _body_plausible(points) and _body_supported(points,pose.get('mask')):
        return proposal
    if not points.keys() & (_BODY_HEAD | _BODY_CORE):
        return proposal

    guard, protected, _ = _body_protection(size,points,{'anchored':[]})
    axis = 0 if .75*size[1] <= size[0] else 1
    corrected = _body_protect_placement(proposal,axis,guard)
    if corrected is None:
        ratio = .75*size[1]/size[0]
        fit = _body_centered_geometry(axis,1,min(ratio,1/ratio))
        fit['rect'] = [0,0,1,1]
        corrected = {**proposal,**fit,'status':'default',
                     'reason':'Pose outline is uncertain. Showing the full photo to keep the reliable face and body points in view.'}
    elif corrected is not proposal:
        corrected.update(status='landmark-trim',
                         reason='Pose outline is uncertain. The small trim is shifted to keep reliable face and body points in view.')

    evidence = corrected['evidence']
    evidence.update(guard=guard,protectedLandmarks=sorted(protected),reliableLandmarks=len(points),
                    observedGroups={name:sum(i in ids for i in points) for name,ids in _BODY_GROUPS.items()},
                    retention={'body':_body_retention(corrected['rect'],[{'points':points,'mask':None}])})
    variants = {}
    for name,option in corrected.get('variants',{}).items():
        option = _body_protect_placement(option,axis,guard)
        if option is None or abs(option['padding']-corrected['padding']) <= .005:
            continue
        if name == 'fuller':
            option = {**option,'reason':'Preview a small trim that keeps the reliable landmarks in view. Check the rest of the subject before choosing it.'}
        variants[name] = option
    if variants:
        corrected['variants'] = variants
    else:
        corrected.pop('variants',None)
    return corrected

_BODY_CROP_WORKER_ARG = '--body-crop-worker'
_BODY_CROP_MODEL_BYTES = 9_398_198
_BODY_CROP_PREVIEW_EDGE = 1000
_BODY_CROP_READY_WAIT = 35
_BODY_CROP_INFERENCE_WAIT = 30
_BODY_CROP_RETRY_DELAY = 20
_BODY_CROP_LOCK = threading.Lock()
_BODY_CROP_WORKER = None
_BODY_CROP_START_FAILURE = None


def _body_crop_preview(path, size):
    from io import BytesIO

    with Image.open(path) as source:
        upright = ImageOps.exif_transpose(source).convert('RGB')
        if upright.size != tuple(size):
            raise ValueError('The recorded photo dimensions do not match the file.')
        preview_size = tuple(max(1, round(value * _BODY_CROP_PREVIEW_EDGE / max(size))) for value in size)
        resized = upright.resize(preview_size, Image.Resampling.LANCZOS)
    # Reproduce the pilot's neutral JPEG preprocessing in memory. Strip metadata.
    clean = Image.frombytes('RGB', preview_size, resized.tobytes())
    buffer = BytesIO()
    clean.save(buffer, 'JPEG', quality=93, optimize=True, subsampling=0)
    return buffer.getvalue()


def _body_crop_model(cache):
    directory = cache / 'models'
    directory.mkdir(parents=True, exist_ok=True)
    model = directory / (BODY_CROP_MODEL_SHA256 + '.task')

    def verified(content):
        return len(content) == _BODY_CROP_MODEL_BYTES and hashlib.sha256(content).hexdigest() == BODY_CROP_MODEL_SHA256

    if model.is_file() and model.stat().st_size == _BODY_CROP_MODEL_BYTES and verified(model.read_bytes()):
        return model
    with urllib.request.urlopen(BODY_CROP_MODEL_URL, timeout=20) as response:
        content = response.read(_BODY_CROP_MODEL_BYTES + 1)
    if not verified(content):
        raise ValueError('Unexpected pose model content.')
    stage = directory / (model.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        stage.write_bytes(content)
        os.replace(stage, model)
    finally:
        stage.unlink(missing_ok=True)
    return model


def _body_crop_dependencies(cache):
    version = f'{sys.implementation.cache_tag}-{sys.platform}-{64 if sys.maxsize > 2**32 else 32}bit'
    deps = cache / f'mediapipe-{BODY_CROP_MEDIAPIPE_VERSION}-{version}'
    if deps.is_dir():
        return deps
    cache.mkdir(parents=True, exist_ok=True)
    stage = cache / ('install-' + uuid.uuid4().hex)
    try:
        result = subprocess.run(
            [sys.executable, '-I', '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input',
             '--only-binary=:all:', '--ignore-installed', '--target', str(stage),
             'mediapipe==' + BODY_CROP_MEDIAPIPE_VERSION],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=180, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if result.returncode:
            raise ValueError('Could not install the local pose packages.')
        try:
            stage.rename(deps)
        except OSError:
            if not deps.is_dir():
                raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return deps


class _BodyCropWorker:
    def __init__(self, cache):
        self.cache = cache
        self.results = queue.Queue()
        self.preview_dir = cache / 'previews'
        self.preview_dir.mkdir(parents=True, exist_ok=True)
        # Clear stale neutral copies left only if the companion itself was forcibly stopped.
        cutoff = time.time() - 3600
        for preview in self.preview_dir.glob('body-crop-*.jpg'):
            try:
                if re.fullmatch(r'body-crop-[0-9a-f]{32}\.jpg', preview.name) and preview.stat().st_mtime < cutoff:
                    preview.unlink()
            except OSError:
                pass
        dependencies = _body_crop_dependencies(cache)
        model = _body_crop_model(cache)
        self.process = subprocess.Popen(
            [sys.executable, '-I', '-S', '-u', str(Path(__file__).resolve()),
             _BODY_CROP_WORKER_ARG, str(dependencies), str(model)],
            cwd=self.preview_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        self.reader = threading.Thread(target=self._read_results, daemon=True)
        self.reader.start()
        try:
            if self.results.get(timeout=_BODY_CROP_READY_WAIT) != {'ready': True}:
                raise ValueError('The local pose worker could not start.')
        except Exception:
            self.close()
            raise

    def _read_results(self):
        try:
            for message in self.process.stdout:
                self.results.put(json.loads(message))
        except (OSError, ValueError):
            pass
        finally:
            self.results.put(None)

    def request(self, preview):
        self.process.stdin.write((preview.name + '\n').encode('ascii'))
        self.process.stdin.flush()
        result = self.results.get(timeout=_BODY_CROP_INFERENCE_WAIT)
        if not isinstance(result, dict) or not isinstance(result.get('poses'), list):
            raise ValueError('The local pose worker could not process the photo.')
        return result['poses']

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=5)
        self.reader.join(timeout=1)
        self.process.stdin.close()
        self.process.stdout.close()


def body_crop_proposal(path, size, cache_dir):
    """Prepare and frame a photo locally. Failures are retryable and have no geometry."""
    global _BODY_CROP_WORKER, _BODY_CROP_START_FAILURE
    if Image is None or ImageOps is None:
        return {'status': 'unavailable', 'reason': 'Photo decoding is unavailable in the companion.'}
    try:
        jpeg = _body_crop_preview(path, size)
    except (OSError, ValueError, TypeError, SyntaxError, Image.DecompressionBombError):
        return {'status': 'error', 'reason': 'The local engine could not read this photo.'}

    cache = Path(cache_dir).resolve()
    with _BODY_CROP_LOCK:
        worker = _BODY_CROP_WORKER
        if worker is not None and (worker.cache != cache or worker.process.poll() is not None):
            _BODY_CROP_WORKER = None
            worker.close()
            worker = None
        if worker is None:
            unavailable = {'status': 'unavailable', 'reason': (
                'The local pose model could not start. Check internet access and retry with a supported 64-bit Python installation.')}
            if _BODY_CROP_START_FAILURE and _BODY_CROP_START_FAILURE[0] == cache:
                if time.monotonic() - _BODY_CROP_START_FAILURE[1] < _BODY_CROP_RETRY_DELAY:
                    return unavailable
            try:
                worker = _BODY_CROP_WORKER = _BodyCropWorker(cache)
                _BODY_CROP_START_FAILURE = None
            except (OSError, ValueError, queue.Empty, subprocess.SubprocessError):
                _BODY_CROP_START_FAILURE = (cache, time.monotonic())
                return unavailable
        preview = worker.preview_dir / ('body-crop-' + uuid.uuid4().hex + '.jpg')
        try:
            preview.write_bytes(jpeg)
            poses = worker.request(preview)
        except (OSError, ValueError, queue.Empty):
            _BODY_CROP_WORKER = None
            worker.close()
            return {'status': 'error', 'reason': 'The local pose model could not process this photo. Retry to try again.'}
        finally:
            preview.unlink(missing_ok=True)
    return body_crop_geometry(size, poses)


def _body_mask_evidence(mask, landmarks, left_pad, source_width, np):
    if not mask.is_contiguous():
        return None
    threshold = .65
    grid_size = 64
    values = mask.numpy_view().reshape(mask.height, mask.width)[:, left_pad:left_pad + source_width]
    height, width = values.shape
    y, x = np.nonzero(values >= threshold)
    if x.size < width * height * .006:
        return None
    nx, ny = (x + .5) / width, (y + .5) / height
    bounds = [float(np.quantile(axis, quantile))
              for quantile in (.0025, .9975) for axis in (nx, ny)]
    indices = ((y * grid_size) // height) * grid_size + (x * grid_size) // width
    grid = np.bincount(indices, minlength=grid_size * grid_size)
    anchored = []
    dx, dy = max(2, int(width * .018)), max(2, int(height * .018))
    for index, point in enumerate(landmarks):
        px_norm, py_norm = point['x'], point['y']
        if px_norm is None or py_norm is None or not (0 <= px_norm <= 1 and 0 <= py_norm <= 1):
            continue
        px, py = min(width - 1, int(px_norm * width)), min(height - 1, int(py_norm * height))
        if np.max(values[max(0, py - dy):py + dy + 1, max(0, px - dx):px + dx + 1]) >= threshold:
            anchored.append(index)
    return {'bounds': bounds, 'foregroundPixels': int(x.size), 'anchored': anchored,
            'threshold': threshold, 'gridSize': grid_size,
            'grid': [[int(i), int(grid[i])] for i in np.flatnonzero(grid)]}


def _body_detect_photo(detector, image, mp, np):
    width = image.width
    # The Windows 0.10.32 native float-mask reader needs 16-pixel-aligned rows.
    extra = -width % 16
    left = extra // 2
    if extra:
        values = np.pad(image.numpy_view(), ((0, 0), (left, extra - left), (0, 0)), mode='edge')
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=values)
    frame = detector.detect(image)
    masks = frame.segmentation_masks or []

    def number(value):
        return float(value) if value is not None and math.isfinite(value) else None

    poses = []
    for index, pose in enumerate(frame.pose_landmarks):
        points = [{'x': number((p.x * image.width - left) / width), 'y': number(p.y),
                   'visibility': number(p.visibility), 'presence': number(p.presence)} for p in pose]
        mask = _body_mask_evidence(masks[index], points, left, width, np) if index < len(masks) else None
        poses.append({'landmarks': points, 'mask': mask})
    return poses


def _body_crop_worker_main(deps, model):
    """Isolated native CPU model. Read only the companion’s neutral temporary JPEGs."""
    sys.path.insert(0, deps)
    os.environ['MPLCONFIGDIR'] = str(Path(deps).parent / 'matplotlib-cache')

    def deny_network(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.bind', 'socket.sendto'):
            raise PermissionError('The local pose worker does not use the network.')

    sys.addaudithook(deny_network)
    import mediapipe as mp
    import numpy as np
    from mediapipe.tasks import python
    from mediapipe.tasks.python import vision

    if mp.__version__ != BODY_CROP_MEDIAPIPE_VERSION:
        raise ValueError('Unexpected local pose package version.')
    model_data = Path(model).read_bytes()
    if hashlib.sha256(model_data).hexdigest() != BODY_CROP_MODEL_SHA256:
        raise ValueError('Unexpected local pose model content.')
    options = vision.PoseLandmarkerOptions(
        base_options=python.BaseOptions(model_asset_buffer=model_data, delegate=python.BaseOptions.Delegate.CPU),
        running_mode=vision.RunningMode.IMAGE, num_poses=2, min_pose_detection_confidence=.50,
        min_pose_presence_confidence=.50, output_segmentation_masks=True,
    )
    with vision.PoseLandmarker.create_from_options(options) as detector:
        print('{"ready":true}', flush=True)
        for name in sys.stdin:
            name = name.strip()
            if not re.fullmatch(r'body-crop-[0-9a-f]{32}\.jpg', name):
                return
            image = mp.Image.create_from_file(name)
            poses = _body_detect_photo(detector, image, mp, np)
            print(json.dumps({'poses': poses}, separators=(',', ':'), allow_nan=False), flush=True)


# BEGIN shared photo dates
from collections import defaultdict
from contextlib import contextmanager
from datetime import date
from functools import lru_cache
import sqlite3
import struct

def day(value):
    if isinstance(value,str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None

def photo_day(value):
    stamp=day(value)
    if stamp and date(1990,1,1)<=stamp<=date.today():
        return value
    return None

def inferred_post_day(kind,post):
    # UTC ID timestamps are estimates only. Prefer a recorded post date.
    if kind=='instagram' and re.fullmatch(r'[A-Za-z0-9_-]{10,11}',post):
        letters='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
        n=0
        for char in post:n=n*64+letters.index(char)
        ms=(n>>23)+1314220021721
    elif kind in ('twitter','x') and re.fullmatch(r'[1-9][0-9]{16,18}',post):
        ms=(int(post)>>22)+1288834974657
    else:return None
    return photo_day(datetime.fromtimestamp(ms/1000,timezone.utc).date().isoformat())

def photo_origin(origin):
    if not isinstance(origin,dict):return None
    post=str(origin.get('post_id') or '')
    kind=str(origin.get('kind') or '').lower()
    if not post or not post.strip():return None
    source={'twitter':'X','x':'X','instagram':'Instagram','forum':'Forum'}.get(kind,'Post')
    when=photo_day(origin.get('post_date'))
    if when:return when,source,False
    if kind=='forum' and post.isdecimal():
        # Older Workbench imports stored the dated post directory as a label.
        match=re.fullmatch(r'(\d{4}-\d\d-\d\d)\s*[-–—·]\s*Post\s+#?(\d+)\s*',str(origin.get('label','')),re.I)
        if match and match[2]==post and photo_day(match[1]):return match[1],'Forum label',False
    when=inferred_post_day(kind,post)
    if when:return when,source+' ID',True
    return None

@lru_cache(maxsize=25000)
def photo_header_date(path,size,mtime,sha):
    if Image is None:return None
    try:
        with Image.open(path) as im:
            tags=im.getexif()
            if not tags:return None
            nested=tags.get_ifd(34665) if 34665 in tags else {}
            for key,label in ((36867,'EXIF original'),(36868,'EXIF digitized')):
                raw=str(nested.get(key) or tags.get(key) or '').strip(' \x00')
                if re.fullmatch(r'\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}',raw):
                    stamp=photo_day(raw[:10].replace(':','-'))
                    if stamp:return stamp,label,True
    except (OSError,ValueError,TypeError,KeyError,OverflowError,struct.error,SyntaxError,IndexError,Image.DecompressionBombError):
        pass
    return None

def photo_filename(name,known):
    if not isinstance(name,str):return None
    name=re.split(r'[/\\]',name)[-1]
    match=re.fullmatch(r'([0-9]{19}|[A-Za-z0-9_-]{11})(?:_\d{1,3})?\.(?:jpe?g|webp|png|avif)',name,re.I)
    if match:
        key=match[1]
        if key in known:
            stamp,label=known[key]
            return stamp,label+' filename',True
        if key.isdecimal() and len(key)==19 and int(key)>=2200000000000000000 and name.startswith(key+'_'):
            stamp=photo_day(datetime.fromtimestamp(((int(key)>>23)+1314220021721)/1000,timezone.utc).date().isoformat())
            if stamp:return stamp,'Possible Instagram ID',True
        # Require a platform-shaped ID plus an export index. A random basename is insufficient.
        if re.fullmatch(r'[BCD][A-Za-z0-9_-]{10}_\d{1,3}\.\w+',name):
            stamp=inferred_post_day('instagram',key)
            if stamp:return stamp,'Possible Instagram ID',True
    x=re.fullmatch(r'([12][0-9]{18})_\d{1,3}_[A-Za-z0-9_-]{15}\.(?:jpe?g|webp|png|avif)',name,re.I)
    if x:
        stamp=inferred_post_day('x',x[1])
        if stamp:return stamp,'Possible X ID',True
    dates={photo_day('-'.join(parts)) for parts in re.findall(
        r'(?<!\d)(20[012]\d)[-_.]?(0[1-9]|1[0-2])[-_.]?([0-3]\d)(?!\d)',name)}
    dates.discard(None)
    if len(dates)==1:return dates.pop(),'Filename',True
    return None

def photo_headers(root,media,records,progress=None):
    root=root.resolve()
    base=root/'media'
    for i,m in enumerate(media,1):
        if progress:progress(i,len(media))
        rel=m.get('stored_rel')
        if not rel:continue
        try:
            path=root/rel
            if not path.is_relative_to(base) or path.resolve()!=path:continue
            st=path.stat()
            if m.get('file_bytes') and st.st_size!=m['file_bytes']:continue
            info=photo_header_date(path,st.st_size,st.st_mtime_ns,m['sha256'])
            if info:records.add_date(m['sha256'],info)
        except (OSError,RuntimeError,ValueError):
            continue

def decide(rule, sha, dates, marked=False):
    """A post establishes an upper bound on capture date, never proof of current appearance."""
    known = [d for raw in dates if (d:=day(raw)) and d <= date.today()]
    first = min(known).isoformat() if known else None
    if marked or sha in rule.get('old', []):
        return 'manual-old', first
    cutoff = rule.get('from')
    if cutoff and first and first < cutoff:
        return 'date-old', first
    if cutoff and not first and sha not in rule.get('confirmed', []):
        return 'date-review', None
    return 'eligible', first

@contextmanager
def readonly(path):
    """Read committed state without creating SQLite sidecars on an idle WAL database."""
    if path.resolve() != path or not path.is_file():
        raise ValueError('Check local database path')
    def stamp():
        st = path.stat()
        return st.st_size, st.st_mtime_ns, st.st_ino
    def sidecars():
        return {ext for ext in ('-wal', '-shm', '-journal') if Path(str(path) + ext).exists()}
    before, active = stamp(), sidecars()
    if active and active != {'-wal', '-shm'}:
        raise ValueError('Retry after the local database finishes its transaction')
    # immutable is safe only for the quiescent case. Discard reads on any change.
    suffix = '?mode=ro' if active else '?mode=ro&immutable=1'
    with closing(sqlite3.connect(path.as_uri() + suffix, uri=True)) as db:
        db.execute('pragma query_only=on')
        db.execute('begin')
        yield db
    if stamp() != before or sidecars() != active:
        raise ValueError('Source changed during read. Refresh the inventory.')


def post_days(db):
    # Exact bytes can recur in different posts under different media keys.
    days=defaultdict(list)
    for sha,post,when in db.execute("""select m.digest,o.post_id,o.post_date
            from occurrences o join media m using(media_key)
            where m.status='complete' and m.digest is not null"""):
        if post:
            days[sha].append(when)
    return days

def _hash(value):
    return isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value)

class Copies:
    """Only retained decisions count. Keep separate and pending records out of positive evidence."""
    def __init__(self):
        self.links=defaultdict(set)
        self.different=set()
        self.days=defaultdict(list)
        self.sources=defaultdict(set)
        self.names=defaultdict(set)
        self.post_ids={}
        self.id_estimates=defaultdict(set)
        self.saved_posts=set()
        self.marked=set()
        self.foreign=set()

    def link(self,a,b,kind):
        if a==b or not (_hash(a) and _hash(b)):
            return
        if kind=='different':
            self.different.add(tuple(sorted((a,b))))
        else:
            self.links[a].add((b,kind))
            self.links[b].add((a,kind))

    def add_date(self,h,info):
        if not info:return
        stamp,source,estimated=info
        self.sources[h].add(info)
        if not estimated:self.days[h].append(stamp)

    def add_origin(self,h,origin):
        info=photo_origin(origin)
        if not info:return None
        token=(str(origin.get('kind','')).lower(),str(origin.get('post_id')))
        if info[2]:
            self.id_estimates[h].add((token,info))
        else:
            self.saved_posts.add((h,token))
            self.add_date(h,info)
        return info

    def record(self,item):
        h=item.get('sha256') or item.get('sha')
        if not _hash(h):return
        if item.get('reference_old'):self.marked.add(h)
        if isinstance(item.get('original_name'),str):self.names[h].add(item['original_name'])
        origins=item.get('origins') or (item.get('source') or {}).get('origins',[])
        self.days.setdefault(h,[])
        for origin in origins:self.add_origin(h,origin)
        self.add_origin(h,item.get('source'))

    def library(self,owner,data):
        by_id={m['id']:m for m in [*data['media'],*data.get('rapid_queue',[])]
               if m.get('id') and m.get('media_type','image')=='image'}
        cleanups=[op for op in data.get('duplicate_cleanups',{}).values() if op.get('state')=='removed']
        for op in cleanups:
            for record in op['records']:
                m=record['media']
                by_id.setdefault(m['id'],m)
        own={i for i,m in by_id.items() if m.get('character_id')==owner}
        self.foreign={m.get('sha256') for i,m in by_id.items() if i not in own}
        self.foreign.difference_update(by_id[i].get('sha256') for i in own)
        lineage=defaultdict(set)
        for i in own:
            m=by_id[i]
            lineage[i].add(m.get('sha256'))
            self.record(m)
        # Only walk applied changes that still terminate at the current original.
        history=defaultdict(list)
        for op in data.get('duplicate_replacements',{}).values():
            if op.get('state')=='applied' and op.get('media_id') in own:
                history[op['media_id'],op['after']['sha256']].append(op)
        for i in own:
            stack=list(lineage[i])
            while stack:
                h=stack.pop()
                for op in history.get((i,h),()):
                    before=op['before']['sha256']
                    self.link(before,h,'library-replacement')
                    self.record(op['before'])
                    self.record(op['after'])
                    if before not in lineage[i]:
                        lineage[i].add(before)
                        stack.append(before)
        for op in cleanups:
            for pair in op['selection']:
                if all(pair[k+'_sha'] in lineage.get(pair[k],()) for k in ('target','keeper')):
                    self.link(pair['target_sha'],pair['keeper_sha'],'library-cleanup')

    def decisions(self,keys,rule):
        keys=set(keys)
        result={}
        marked=self.marked | set(rule.get('old',[]))
        for h in sorted(keys):
            if h in result:continue
            group={h}
            stack=[h]
            proof=set()
            while stack:
                current=stack.pop()
                for other,kind in self.links.get(current,()):
                    if other in self.foreign or current in self.foreign:continue
                    if (min(current,other),max(current,other)) in self.different:continue
                    proof.add((min(current,other),max(current,other),kind))
                    if other not in group:
                        group.add(other)
                        stack.append(other)
            conflict=any(a in group and b in group for a,b in self.different) if proof else False
            days=[d for member in group for d in self.days.get(member,())]
            for sha in group & keys:
                status,first=decide(rule,sha,days,bool(marked & group))
                # Only exclusions transfer. A late repost cannot certify an undated original.
                if proof and status=='eligible' and rule.get('from'):
                    status,_=decide(rule,sha,self.days.get(sha,()))
                if conflict:
                    # Never infer Old across a disputed link, or silently pick one side.
                    status,first=decide(rule,sha,self.days.get(sha,()),sha in marked)
                    if status not in ('date-old','manual-old'):status='duplicate-review'
                observed=group if not conflict else {sha}
                choices=[(stamp,weak,member!=sha,source) for member in observed
                         for stamp,source,weak in self.sources.get(member,())]
                for member in observed:
                    for token,(stamp,source,_) in self.id_estimates.get(member,()):
                        if not any((other,token) in self.saved_posts for other in observed):
                            choices.append((stamp,True,member!=sha,source))
                # Avoid displacing a real post or camera date with a filename guess.
                if not choices:
                    for member in observed:
                        for name in self.names.get(member,()):
                            info=photo_filename(name,self.post_ids)
                            if info:choices.append((info[0],True,member!=sha,info[1]))
                row=dict(status=status,earliest=first)
                if choices:
                    stamp,weak,related,source=min(choices)
                    row['display']=dict(day=stamp,source=source,estimate=weak,copy=related,post=first)
                    if (weak and rule.get('from') and stamp<rule['from'] and
                            status in ('eligible','date-review') and sha not in rule.get('confirmed',[])):
                        row['status']='estimated-old'
                if proof:
                    row.update(family=sorted(group),evidence=sorted([list(x) for x in proof]),conflict=conflict)
                result[sha]=row
        return result


def _tables(db):
    return {r[0] for r in db.execute("select name from sqlite_master where type='table'")}

def _review_edges(db,collection,copies):
    tables=_tables(db)
    if 'separations' in tables:
        for a,b in db.execute('select a,b from separations'):copies.link(a,b,'different')
    if 'moves' in tables:
        for a,b in db.execute("select sha,keeper_sha from moves where state='moved' and keeper_sha is not null"):
            copies.link(a,b,'keeper')
        if 'exact_cleanup' in tables:
            for a,b in db.execute("""select m.sha,json_extract(e.previous,'$.keeper_sha') from exact_cleanup e
                    join moves m using(id) where m.state='moved'"""):
                copies.link(a,b,'prior-keeper')
    if collection and 'download_version_choices' in tables:
        for payload, in db.execute('select evidence from download_version_choices where collection=?',(collection,)):
            record=json.loads(payload)
            files=record['files']
            keeper=record['preferred']
            if record.get('collection')!=collection or keeper not in {f['sha'] for f in files}:continue
            for f in files:
                copies.record(f)
                copies.link(keeper,f['sha'],'version-choice')

def _download_edges(db,copies):
    tables=_tables(db)
    if 'auto_pairs' in tables:
        for a,b,decision,keeper in db.execute('select a,b,decision,chosen from auto_pairs where decision is not null'):
            if decision=='different':
                copies.link(a,b,'different')
            elif ((decision=='first' and keeper==a) or (decision=='second' and keeper==b)
                  or (decision=='replace' and keeper in (a,b))):
                copies.link(a,b,'download-'+decision)
    if 'source_replacements' in tables:
        for a,b in db.execute('select original,preferred from source_replacements'):
            copies.link(a,b,'source-replacement')

def workbench(owner,data,library_root,workspace,copies):
    def key_hash(b):
        return hashlib.sha256(b).hexdigest()
    with readonly(library_root/'tracking.sqlite3') as db:
        info=dict(db.execute("select key,value from tracking_meta where key in ('instance','store')"))
    if info['store']!=data['_tracking_store']:
        raise ValueError('Library store changed')
    key='girl:'+key_hash((info['instance']+':'+owner).encode())[:32]
    with readonly(workspace/'bulk-preparation.sqlite3') as db:
        record=db.execute('select data from character_sections where id=?',(key,)).fetchone()
        if 'confirmed_origins' in _tables(db):
            for a,b in db.execute('select target,keeper from confirmed_origins'):
                copies.link(a,b,'confirmed-origin')
    section=json.loads(record[0]) if record else {}
    if record and (section['id'],section['character_id'],section['library_instance'])!=(key,owner,info['instance']):
        raise ValueError('Recheck collection identity')
    if section.get('scope'):
        with readonly(workspace/'organizer.sqlite3') as db:
            for sha,payload in db.execute('select sha,data from individual_imports where scope=?',(section['scope'],)):
                row=json.loads(payload)
                if not row.get('applied_at') and row.get('options',{}).get('reference_old'):
                    copies.marked.add(sha)
    collection=key_hash(section['collection_id'].encode()) if section.get('collection_id') else None
    if (workspace/'review.sqlite3').is_file():
        with readonly(workspace/'review.sqlite3') as db:
            _review_edges(db,collection,copies)
    if not collection:return
    path=workspace/'download-intake'/collection/'downloads.sqlite3'
    if path.is_file():
        with readonly(path) as db:
            if 'source_details' in _tables(db):
                for post,stamp,url,h in db.execute("""select distinct o.post_id,o.post_date,s.entry_url,m.digest
                        from occurrences o join source_details s using(media_key) join media m using(media_key)
                        where m.status='complete' and m.digest is not null"""):
                    kind='instagram' if str(url).startswith('https://www.instagram.com/') else (
                        'twitter' if str(url).startswith(('https://x.com/','https://twitter.com/')) else 'forum')
                    info=copies.add_origin(h,dict(post_id=post,post_date=stamp,kind=kind))
                    if not info:continue
                    if info[2] or kind=='forum':continue
                    post=str(post)
                    copies.post_ids[post]=info[:2]
                    if kind=='instagram' and re.fullmatch(r'[A-Za-z0-9_-]{11}',post):
                        number=0
                        for char in post:number=64*number+'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'.index(char)
                        copies.post_ids[str(number)]=info[:2]
            for h,days in post_days(db).items():
                for stamp in days:
                    if photo_day(stamp) and stamp not in copies.days[h]:copies.add_date(h,(stamp,'Workbench',False))
            _download_edges(db,copies)

def evidence(owner,data,library_root=None,workspace=None):
    copies=Copies()
    copies.library(owner,data)
    if library_root and workspace:
        workbench(owner,data,library_root,workspace,copies)
    return copies


def library_photo_dates(data,owner,library_root,workspace,progress=None):
    media=[m for m in data['media'] if m.get('character_id')==owner and m.get('media_type')=='image' and m.get('sha256')]
    records=Copies()
    records.library(owner,data)
    incomplete=False
    if (library_root/'tracking.sqlite3').is_file() and (workspace/'bulk-preparation.sqlite3').is_file():
        try:
            workbench(owner,data,library_root,workspace,records)
        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
            # Never use a partial or mismatched Workbench graph.
            records=Copies()
            records.library(owner,data)
            incomplete=True
    photo_headers(library_root,media,records,progress)
    results=records.decisions({m['sha256'] for m in media},{})
    out={}
    for item in media:
        decision=results[item['sha256']]
        if decision.get('display'):
            out[item['id']]=decision['display']
    return dict(version=1,owner=owner,photos=out,total=len(media),partial=incomplete)
# END shared photo dates


class LibraryStore:
    def __init__(self, root: Path):
        self.root = root
        self.media_dir = root / "media"
        self.thumb_dir = root / "thumbnails"
        self.backup_dir = root / "backups"
        self.db_path = root / "library.json"
        self.lock = threading.RLock()
        self.revision = uuid.uuid4().hex
        self.last_import_debug: dict[str, Any] = {}
        self._thumbnail_revisions = {}
        self._thumbnail_queue = queue.Queue()
        self._thumbnail_generation = 0
        self._last_image_queued = 0.
        self._thumbnail_worker = None
        self._preview_lock = threading.Lock()
        self._crop_analysis_lock = threading.Lock()
        self._crop_analysis = {}
        self._crop_analysis_failures = {}
        self._crop_analysis_index = None
        self._crop_review_undo = {}
        self._metadata_index_worker = None
        self._metadata_index = {"running": False, "total": 0, "processed": 0, "updated": 0}
        self.root.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.thumb_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self._encoded_media = None
        self._save_media_ids = None
        self._media_lookup = None
        self._recover_restore()
        self.data = self._load()
        self._saved_data=copy.deepcopy(self.data)
        self._saved_positions={m["id"]:i for i,m in enumerate(self.data["media"])}
        self.timings={}
        self.recent_errors=[]
        self._tracking_start()
        self._legacy_set_dates = self._recover_set_recency()
        self.original_posts = OriginalPostHistory(self)
        recovered_order = self._recover_organizer_order()
        matching_deps=self.root/'.outfit-search'/('python-'+str(sys.version_info.major)+'.'+str(sys.version_info.minor))
        if matching_deps.is_dir() and str(matching_deps) not in sys.path:sys.path.insert(0,str(matching_deps))
        recovered_discards = self._recover_set_discards()
        if self._refresh_set_metadata() or recovered_order or recovered_discards:
            self.save()
        self._upload_lock = threading.RLock()
        self._uploads: dict[str, dict[str, Any]] = {}
        self._upload_dir = self.root / ".incoming" / "chunked-uploads"
        self.battles = BattleRankings(self)
        self.outfit_matcher = OutfitMatcher(self)
        self.missing_files = MissingFileFinder(self.missing_file_records, self.lock)

    def _recover_organizer_order(self):
        regular, held = set(), set()
        for namespace, links in self.data.get('organizer_links', {}).items():
            regular.update((namespace.rpartition(':')[2], sid) for sid in links.values())
        for namespace, receipts in self.data.get('organizer_review_links', {}).items():
            for receipt in receipts.values():
                key = (namespace.rpartition(':')[2], receipt['id'])
                if receipt.get('disposition') == 'promoted':
                    regular.add(key)
                elif receipt.get('disposition') == 'held':
                    held.add(key)
        pending = [g for table, links in [('sets', regular), ('review_sets', held)]
                   for g in self.data.get(table, []) if (g['character_id'], g['id']) in links
                   and not g.get('organizer_member_order')]
        return self.original_posts.order_sets(pending)

    def _tracking_start(self):
        import sqlite3
        self._tracking_queue = []
        ident = self.data.setdefault('_tracking_store', uuid.uuid4().hex)
        self.tracking = TrackingJournal(self.root / 'tracking.sqlite3', ident)
        self._tracking_flush()
        with closing(sqlite3.connect(self.tracking.path)) as db, db:
            TrackingJournal.identity(db,'library.root',str(self.root.resolve()),ident)
            if not db.execute("SELECT 1 FROM tracking_meta WHERE key='library_backfill'").fetchone():
                for table in ('media', 'rapid_queue', 'sets', 'review_sets', 'characters'):
                    for item in self.data.get(table, []):
                        TrackingJournal.observe(db, 'library.' + table, item['id'], item, legacy=True)
                for entry in self.data.get('undo_history', []):
                    TrackingJournal.observe(db, 'legacy.undo', entry.get('id', TrackingJournal.encode(entry)), entry, legacy=True)
                for table in ('duplicate_replacements', 'duplicate_cleanups', 'organizer_links', 'organizer_review_links'):
                    for key, value in self.data.get(table, {}).items():
                        TrackingJournal.observe(db, 'legacy.' + table, key, value, legacy=True)
                db.execute("INSERT INTO tracking_meta VALUES ('library_backfill',?)", (now_iso(),))
        if self._saved_data.get('_tracking_store') != ident:
            self._write_atomic(self.data)
            self._saved_data = copy.deepcopy(self.data)

    def _tracking_event(self, kind, entity, payload, deterministic=False):
        store = self.data['_tracking_store']
        ident = uuid.uuid5(uuid.NAMESPACE_URL, store + kind + str(entity) + TrackingJournal.encode(payload)).hex if deterministic else uuid.uuid4().hex
        return {'id': ident, 'store': store, 'at': now_iso(), 'kind': kind, 'entity': str(entity), 'payload': payload}

    def _recover_set_recency(self):
        """Recover imported draft order where the saved identity and journal agree."""
        import sqlite3
        drafts = {}
        groups = {g['id']: g for g in self.data.get('sets', [])}
        for namespace, links in self.data.get('organizer_links', {}).items():
            for draft, ident in links.items():
                group = groups.get(ident)
                if not group:
                    continue
                owner_suffix = ':' + group.get('character_id', '')
                if namespace.endswith(owner_suffix):
                    entity = TrackingJournal.encode([namespace.removesuffix(owner_suffix), draft])
                    drafts.setdefault(ident, []).append(entity)
        recovered = {}
        with closing(sqlite3.connect(self.tracking.path)) as db:
            cursor = self.data.get('_set_recency_restore_event')
            if cursor is not None:
                fence = db.execute('SELECT seq FROM tracking_events WHERE id=?',(cursor,)).fetchone()
                if not fence:
                    return recovered
                through = fence[0]
            else:
                through = db.execute('SELECT coalesce(max(seq),0) FROM tracking_events').fetchone()[0]
            for ident, entities in drafts.items():
                stamp = groups[ident].get('updated_at')
                if len(entities) != 1 or not isinstance(stamp,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',stamp):
                    continue
                history = db.execute("SELECT seq,payload FROM tracking_events WHERE kind='library.sets' AND entity=? AND store=? AND seq<=? ORDER BY seq DESC",
                                     (ident,self.data['_tracking_store'],through))
                date = self._legacy_imported_set_date(db, history, entities[0], stamp)
                if date and date != stamp:
                    recovered[ident] = (stamp,date)
        return recovered

    @staticmethod
    def _legacy_imported_set_date(db, history, draft_entity, stamp):
        transfer_seq = None
        expected = stamp
        library_date = None
        skipped_repeats = False
        for seq, raw in history:
            payload = json.loads(raw)
            event = payload.get('change', {})
            fields = event.get('changes', {})
            after = event.get('after') or {}
            touched = fields.get('updated_at')
            operation = payload.get('operation')
            if transfer_seq is None:
                # Follow only a continuous history of no-op Apply rewrites.
                written = touched.get('after') if touched else after.get('updated_at')
                if (touched or after) and written != expected:
                    return None
                if operation != 'organizer_apply':
                    return expected if skipped_repeats and written and operation else None
                if after or fields.keys() - {'updated_at','organizer_name_resolution'}:
                    # A member loss without other draft evidence can have come from
                    # moving an image to a different Set in that transfer.
                    membership = fields.get('media_ids', {})
                    if membership.get('removed') and not membership.get('added') and fields.keys() <= {'updated_at','media_ids','cover_media_id','cover_source'}:
                        return expected if skipped_repeats else None
                    transfer_seq = seq
                    if after:
                        break
                else:
                    skipped_repeats = True
                if touched:
                    expected = touched.get('before')
            elif operation != 'organizer_apply':
                recorded = (touched or {}).get('after') or after.get('updated_at') or after.get('created_at')
                if set_change_date(recorded):
                    library_date = recorded
                    break
        if transfer_seq is None:
            return None
        dates = {}
        for raw, in db.execute("SELECT payload FROM tracking_events WHERE kind='organizer.set' AND entity=? AND seq<? ORDER BY seq DESC",
                              (draft_entity,transfer_seq)):
            event = json.loads(raw).get('change', {})
            fields = event.get('changes', {})
            if 'after' in event and event['after'] is None:
                return None
            after = event.get('after', {})
            for field in ('updated','created','under_review'):
                if field in fields:
                    dates.setdefault(field,fields[field].get('after'))
                elif field in after:
                    dates.setdefault(field,after[field])
            if ('updated' in dates and 'under_review' in dates) or 'after' in event:
                break
        draft_date = organizer_set_change_iso(dates)
        if dates.get('under_review') or not draft_date or draft_date[:19] > stamp[:19]:
            return None
        if library_date and set_change_date(library_date) > set_change_date(draft_date):
            return library_date
        return draft_date

    def _set_recency(self, group):
        if self._legacy_set_dates is None:
            self._legacy_set_dates = self._recover_set_recency()
        stamp = group.get('updated_at')
        original, recovered = self._legacy_set_dates.get(group['id'], (None,None))
        return recovered if stamp == original and recovered else stamp

    def _advance_set_recency(self, group, stamp):
        previous = set_change_date(self._set_recency(group)) or set_change_date(group.get('created_at'))
        date = set_change_date(stamp)
        if date is not None and (previous is None or date > previous):
            group['updated_at'] = stamp

    def _source_observation(self, item, source, original_name=None, record=None):
        payload = {'sha256': item.get('sha256'), 'original_name': original_name or item.get('original_name'),
                   'source': copy.deepcopy(source), 'provenance': 'observed_source', 'actor': 'unknown'}
        if record is not None:
            payload['catalog_record'] = copy.deepcopy(record)
        self._tracking_queue.append(self._tracking_event('source.appearance', item['id'], payload, deterministic=True))

    @staticmethod
    def _tracking_crop_projection(character):
        """Project image framing separately from the rest of a character record."""
        collection = (character or {}).get('collection')
        if not isinstance(collection, dict):
            return character, {}, None
        other = dict(collection)
        crops = {}
        for field in ('frames', 'frame_meta', 'crop_review'):
            records = collection.get(field)
            if not isinstance(records, dict):
                continue
            untouched = {}
            for key, value in records.items():
                if field == 'crop_review' or key.startswith('image:'):
                    mid = key if field == 'crop_review' else key[6:]
                    crops.setdefault(mid, {})[field] = value
                else:
                    untouched[key] = value
            if untouched:
                other[field] = untouched
            else:
                other.pop(field, None)
        return {**character, 'collection':other}, crops, collection.get('revision')

    def _tracking_character_crops(self, ident, old, new, context, source):
        if old and new and old.get('collection') == new.get('collection'):
            return old, new, []
        old, before, revision_before = self._tracking_crop_projection(old)
        new, after, revision_after = self._tracking_crop_projection(new)
        events = []
        for mid in sorted(before.keys() | after.keys()):
            change = TrackingJournal.delta(before.get(mid), after.get(mid))
            if change:
                events.append(self._tracking_event('library.card_crop', mid, {
                    'schema':1, 'character_id':ident, 'change':change, 'source':source(mid),
                    'revision':{'before':revision_before, 'after':revision_after}, **context,
                }))
        if events and isinstance((old or {}).get('collection'), dict) and isinstance((new or {}).get('collection'), dict):
            # The per-photo entries already carry the revision. Avoid retransmitting
            # unchanged properties such as titles and editions for a crop-only edit.
            if ({k:v for k,v in old['collection'].items() if k != 'revision'} ==
                    {k:v for k,v in new['collection'].items() if k != 'revision'}):
                old['collection'] = new['collection']
        return old, new, events

    def _tracking_changes(self, media_ids=None):
        events = list(self._tracking_queue)
        context={**TrackingJournal.context()};context.setdefault('operation_id',uuid.uuid4().hex)

        def crop_source(mid):
            old, new = before_media.get(mid), after_media.get(mid)
            if media_ids is not None and mid not in before_media and mid in self._saved_positions:
                position = self._saved_positions[mid]
                old, new = self._saved_data['media'][position], self.data['media'][position]
                if new['id'] != mid:
                    new = None
            return {'before':self._frame_source(old) if old else None,
                    'after':self._frame_source(new) if new else None}

        for table in ('media', 'rapid_queue', 'sets', 'review_sets', 'characters'):
            if table == 'media' and media_ids is not None:
                before = {i: self._saved_data['media'][self._saved_positions[i]] for i in media_ids}
                after = {i: self.data['media'][self._saved_positions[i]] for i in media_ids}
            else:
                before = {i['id']: i for i in self._saved_data.get(table, [])}
                after = {i['id']: i for i in self.data.get(table, [])}
            if table == 'media':
                before_media, after_media = before, after
            for ident in before.keys() | after.keys():
                old, new = before.get(ident), after.get(ident)
                if table == 'characters':
                    if old == new:
                        continue
                    old, new, crop_events = self._tracking_character_crops(ident, old, new, context, crop_source)
                    events.extend(crop_events)
                change = TrackingJournal.delta(old, new)
                if change:
                    events.append(self._tracking_event('library.' + table, ident,
                        {'schema': 1, 'change': change, 'field_rules':{'colors':'manual_tags_and_literal_name_colors_v1','width':'file_metadata','height':'file_metadata','cover_media_id':(new or old or {}).get('cover_source','unknown')}, **context}))
                    if table in ('media', 'rapid_queue') and new and (not old or any(old.get(k) != new.get(k) for k in ('source', 'sha256', 'original_name'))):
                        payload = {'sha256': new.get('sha256'), 'original_name': new.get('original_name'),
                                   'source': copy.deepcopy(new.get('source', {})), 'provenance': 'observed_source', 'actor': 'unknown'}
                        events.append(self._tracking_event('source.appearance', ident, payload, deterministic=True))
                    if table == 'media' and old and new and old.get('sha256') != new.get('sha256'):
                        events.append(self._tracking_event('relationship.replacement', ident,
                            {'before_sha256': old.get('sha256'), 'after_sha256': new.get('sha256'),
                             'relationship': 'replacement', 'same_photo_verified': False, **context}))
        for table in ('duplicate_replacements','duplicate_cleanups','organizer_links','organizer_review_links','retired_sets','_wardrobe','_outfit_queue','workbench_discards'):
            before=self._saved_data.get(table,{})
            after=self.data.get(table,{})
            for key in before.keys() | after.keys():
                delta=TrackingJournal.delta(before.get(key),after.get(key))
                if delta:events.append(self._tracking_event('library.'+table,key,{'schema':1,'change':delta,**context}))
        if self._saved_data.get('quality_settings')!=self.data.get('quality_settings'):
            events.append(self._tracking_event('configuration.quality','library',{'before':self._saved_data.get('quality_settings'),'after':self.data.get('quality_settings'),**context}))
        return events

    def _tracking_flush(self):
        batch=self.data.get('_tracking_batch')
        if getattr(self,'_tracking_applied_batch','not-loaded')!=batch:
            self.tracking.ingest(self.data.get('_tracking_pending', []))
            self._tracking_applied_batch=batch

    def tracking_import(self, body):
        fragment=body.get('fragment')
        if fragment is not None:
            digest=fragment.get('digest');index=fragment.get('index');total=fragment.get('total');content=fragment.get('text')
            if (not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest) or type(index) is not int
                    or type(total) is not int or not 0<=index<total<=2048 or not isinstance(content,str) or len(content)>64000):
                raise ValueError('Invalid tracking fragment.')
            with self.lock:
                directory=self.root/'.incoming'/'tracking'/digest;directory.mkdir(parents=True,exist_ok=True)
                target=directory/str(index);temp=directory/(str(index)+'.tmp')
                with temp.open('w',encoding='utf-8') as handle:
                    handle.write(content);handle.flush();os.fsync(handle.fileno())
                os.replace(temp,target)
                if all((directory/str(i)).is_file() for i in range(total)):
                    raw=''.join((directory/str(i)).read_text('utf-8') for i in range(total)).encode()
                    if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Tracking transfer checksum mismatch.')
                    events=TrackingJournal.decode(raw)
                    self.tracking.ingest(events);shutil.rmtree(directory)
                    if any(event['kind']=='organizer.set' for event in events):self._legacy_set_dates=None
                    return {'received':1,'complete':True}
                return {'received':0,'complete':False}
        events = body.get('events', [])
        if not isinstance(events, list) or len(events) > 250:
            raise ValueError('Tracking transfers require pages of at most 250 events.')
        events = TrackingJournal.decode(
            '\n'.join(TrackingJournal.encode(e) for e in events).encode())
        with self.lock:
            self.tracking.ingest(events)
            if any(event['kind']=='organizer.set' for event in events):self._legacy_set_dates=None
        return {'received': len(events)}

    def _empty(self) -> dict[str, Any]:
        return {
            "version": API_VERSION,
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "characters": [],
            "media": [],
            "sets": [],
        }

    def _load(self) -> dict[str, Any]:
        if not self.db_path.exists():
            data = self._empty()
            self._write_atomic(data, backup_existing=False)
            return data
        try:
            with self.db_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("library.json is not a JSON object")
            changed = self._apply_library_defaults(data, preserve_legacy=True)
            if changed:
                self._write_atomic(data, backup_existing=True)
            return data
        except Exception:
            broken = self.backup_dir / f"library-corrupt-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
            try:
                shutil.copy2(self.db_path, broken)
            except Exception:
                pass
            raise

    def _apply_library_defaults(self, data, *, preserve_legacy=False):
        """Normalize restored records exactly as on restart, before recording a receipt."""
        data.setdefault("version", API_VERSION)
        data.setdefault("characters", [])
        data.setdefault("media", [])
        data.setdefault("sets", [])
        if not isinstance(data.get("sets"), list):
            data["sets"] = []
        set_member_ids = {
            str(media_id)
            for item in data.get("sets", [])
            if item.get("kind", "set") == "set"
            for media_id in (item.get("media_ids", []) if isinstance(item.get("media_ids", []), list) else [])
        }
        changed = False
        for group in data['sets']:
            if group.get('kind','set')=='set':
                colors=set_name_colors(group.get('name',''),group.get('colors',[]))
                if colors!=group.get('colors',[]):group['colors']=colors;changed=True
        retired = [item for item in data["sets"] if item.get("kind") == "connection"]
        if retired:
            # Retire only the removed feature's metadata. Keep originals,
            # placement flags and all existing Sets exactly as they were.
            if preserve_legacy:
                backup = self.backup_dir / f"library-before-connections-removal-{uuid.uuid4().hex}.json"
                shutil.copy2(self.db_path, backup)
            retired_ids = {item.get("id") for item in retired}
            data["sets"] = [item for item in data["sets"] if item.get("id") not in retired_ids]
            for entry in data.get("undo_history", []):
                if "sets" in entry:
                    entry["sets"] = [change for change in entry["sets"] if change.get("id") not in retired_ids]
            changed = True
        # Categories are media-type specific. Existing categories predate
        # video categories, so they retain their established image-only type.
        for character in data.get("characters", []):
            if not isinstance(character.get("categories"), list):
                character["categories"] = []
                changed = True
            for category in character["categories"]:
                if category.get("media_type") not in ("image", "video"):
                    category["media_type"] = "image"
                    changed = True
        for m in data.get("media", []):
            if "favorite" not in m:
                m["favorite"] = False
                changed = True
            if "featured" not in m:
                m["featured"] = False
                changed = True
            if "file_bytes" not in m:
                m["file_bytes"] = None
                changed = True
            if "width" not in m:
                m["width"] = None
                changed = True
            if "height" not in m:
                m["height"] = None
                changed = True
            if "in_review" not in m:
                m["in_review"] = False
                changed = True
            if "in_purgatory" not in m:
                m["in_purgatory"] = False
                changed = True
            if "categories" not in m or not isinstance(m.get("categories"), list):
                m["categories"] = []
                changed = True
            if "crop_top" not in m:
                m["crop_top"] = 0.0
                changed = True
            if "crop_bottom" not in m:
                m["crop_bottom"] = 0.0
                changed = True
            if "in_all" not in m:
                # Before this flag existed, set-only images were visible in All
                # only after receiving a custom category. Preserve that behavior
                # for existing libraries while making the choice explicit.
                m["in_all"] = False if m.get("media_type") == "video" else (False if m.get("id") in set_member_ids and not m.get("categories") else True)
                changed = True
            if m.get("media_type") == "video":
                if "in_videos" not in m:
                    m["in_videos"] = True
                    changed = True
                if m.get("in_all"):
                    m["in_all"] = False
                    changed = True
                if not isinstance(m.get("video_markers"), list) or len(m.get("video_markers")) != 3:
                    markers = m.get("video_markers") if isinstance(m.get("video_markers"), list) else []
                    m["video_markers"] = [markers[i] if i < len(markers) else None for i in range(3)]
                    changed = True
                if "video_thumb_seconds" not in m:
                    m["video_thumb_seconds"] = 0.0
                    changed = True
            else:
                if "video_markers" not in m:
                    m["video_markers"] = [None, None, None]
                    changed = True
                if "video_thumb_seconds" not in m:
                    m["video_thumb_seconds"] = None
                    changed = True
        return changed

    def _write_atomic(self, data: dict[str, Any], backup_existing: bool = True, *, preserve_previous=False) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if backup_existing and self.db_path.exists():
            try:
                previous = self.backup_dir / "library-before-last-change.json"
                if not preserve_previous or not previous.exists():
                    shutil.copy2(self.db_path, previous)
                daily = self.backup_dir / f"library-{datetime.now().strftime('%Y-%m-%d')}.json"
                if not daily.exists():
                    if hasattr(self,'tracking'):
                        daily.with_suffix('.tracking.jsonl').write_bytes(self.tracking.export())
                    shutil.copy2(self.db_path, daily)
            except Exception:
                pass
        temp = self.db_path.with_suffix(".json.tmp")
        encode = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))
        changed = getattr(self, '_save_media_ids', None)
        cached = getattr(self, '_encoded_media', None)
        positions = getattr(self, '_saved_positions', {})
        if changed is not None and cached is not None and len(cached) == len(data['media']):
            encoded = list(cached)
            for ident in changed:
                index = positions[ident]
                encoded[index] = encode(data['media'][index])
        else:
            encoded = [encode(m) for m in data['media']]
        metadata = encode({k:v for k,v in data.items() if k != 'media'})
        document = metadata[:-1] + ',"media":[' + ','.join(encoded) + ']}'
        with temp.open("w", encoding="utf-8", newline='') as f:
            f.write(document)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.db_path)
        self._encoded_media = encoded

    @staticmethod
    def _evolution_problem(group, record, media):
        if not isinstance(record, dict) or type(record.get('version')) is not int or record['version'] != 1:
            return 'Unsupported evolution format.'
        status = record.get('status')
        ids = record.get('media_ids')
        if status not in ('candidate', 'ready') or not isinstance(ids, list):
            return 'Invalid evolution status or photo list.'
        if len(ids) > 4 or any(not isinstance(mid, str) or not mid for mid in ids) or len(set(ids)) != len(ids):
            return 'Choose up to four distinct photos.'
        if status == 'ready':
            if group.get('in_purgatory'):
                return 'Restore this Set from Purgatory before marking it ready.'
            if len(ids) not in (3, 4):
                return 'Choose three or four photos before marking the evolution ready.'
        return LibraryStore._set_photo_problem(group, ids, media)

    @staticmethod
    def _set_photo_problem(group, ids, media):
        members = set(group.get('media_ids', []))
        for mid in ids:
            item = media.get(mid)
            if (mid not in members or not item or item.get('character_id') != group.get('character_id')
                    or item.get('media_type', 'image') != 'image'
                    or any(item.get(key) for key in ('in_review', 'in_purgatory', 'flagged_for_removal'))):
                return 'A selected photo is unavailable. Choose a current image from this Set.'

    def _require_set_originals(self, ids, media):
        root = self.root.resolve()
        for mid in ids:
            original = (root / (media[mid].get('stored_rel') or '')).resolve()
            if not original.is_relative_to(root) or not original.is_file():
                raise ValueError('An original photo is missing. Recover it or choose another photo.')

    def _refresh_set_metadata(self, groups=None) -> bool:
        """Recheck derived Set state against current membership before committing it."""
        media = {m["id"]: m for m in self.data.get("media", [])}
        changed = False
        if groups is None:
            groups = (*self.data.get("sets", []), *self.data.get("review_sets", []))
        reviewed = {g['id']:g for g in self._saved_data.get('sets',[])
                    if g.get('reviewed') or 'review_new_ids' in g}
        for group in groups:
            if group.get('main_shortlist'):
                members = set(group.get('media_ids', []))
                kept = {mid: state for mid, state in group['main_shortlist'].items()
                        if mid in members and mid in media and media[mid].get('in_all') is False}
                if kept != group['main_shortlist']:
                    group['main_shortlist'] = kept
                    changed = True
            previous = reviewed.get(group['id'])
            if previous and group.get('media_ids') != previous.get('media_ids'):
                # Keep a running list across imports until the next review.
                existing = set(previous.get('media_ids', []))
                pending = set(previous.get('review_new_ids', []))
                additions = [mid for mid in group.get('media_ids', [])
                             if (mid not in existing or mid in pending)
                             and media.get(mid, {}).get('media_type') == 'image']
                # A held addition shares the regular Set ID. Their member lists can
                # differ on every open even when the pending metadata is up to date.
                if ((additions or 'review_new_ids' in group)
                        and (group.get('reviewed') is not False or group.get('review_new_ids') != additions)):
                    group.update(reviewed=False, review_new_ids=additions)
                    changed = True
            evolution = group.get('after_hours_evolution')
            if isinstance(evolution, dict) and type(evolution.get('version')) is int and evolution['version'] == 1:
                # Check before removing departed members: even a four-to-three change needs another review.
                if evolution.get('status') == 'ready' and self._evolution_problem(group, evolution, media):
                    evolution['status'] = 'candidate'
                    changed = True
                selected = evolution.get('media_ids')
                if isinstance(selected, list):
                    members = set(group.get('media_ids', []))
                    remaining = [mid for mid in selected if isinstance(mid, str) and mid in members and mid in media]
                    if remaining != selected:
                        evolution['media_ids'] = remaining
                        changed = True
            if group.get("cover_source") != "auto":
                continue
            members = [mid for mid in group.get("media_ids", []) if mid in media]
            preferred = [mid for mid in members if media[mid].get("media_type") != "video" and self._in_main(media[mid])]
            choices = preferred or members
            cover = group.get("cover_media_id")
            if cover not in choices:
                next_cover = choices[0] if choices else None
                if cover != next_cover:
                    group["cover_media_id"] = next_cover
                    if group.get('under_review'):
                        group['review_revision'] = uuid.uuid4().hex
                    changed = True
        return changed

    def save(self, media_ids=None, *, thumbnail_id=None) -> None:
        with self.lock:
            started=time.perf_counter()
            positions=getattr(self,'_saved_positions',{})
            incremental=(media_ids is not None and self._encoded_media is not None
                         and len(self._saved_data['media'])==len(self.data['media'])
                         and all(i in positions and self.data['media'][positions[i]]['id']==i for i in media_ids))
            self._save_media_ids=set(media_ids) if incremental else None
            try:
                self._tracking_flush()
                self._refresh_set_metadata()
                self.data['_tracking_pending'] = self._tracking_changes(self._save_media_ids)
                self.data['_tracking_batch']=uuid.uuid4().hex
                self.data["updated_at"] = now_iso()
                if thumbnail_id is None:
                    self._write_atomic(self.data)
                else:
                    # A background preview must not replace the last manual recovery point.
                    self._write_atomic(self.data, preserve_previous=True)
            except Exception as error:
                self.data=copy.deepcopy(self._saved_data)
                self._encoded_media=None
                self._media_lookup=None
                self._tracking_queue=[]
                self.recent_errors=(self.recent_errors+[{'operation':'metadata_save','error':str(error),'at':now_iso()}])[-20:]
                raise
            finally:
                self._save_media_ids=None
            if incremental:
                for ident in media_ids:
                    index=positions[ident]
                    self._saved_data['media'][index]=copy.deepcopy(self.data['media'][index])
                for key in list(self._saved_data):
                    if key not in self.data:del self._saved_data[key]
                for key,value in self.data.items():
                    if key!='media':self._saved_data[key]=copy.deepcopy(value)
            else:
                self._saved_data=copy.deepcopy(self.data)
                self._saved_positions={m['id']:i for i,m in enumerate(self.data['media'])}
            self._media_lookup=None
            # A bulk edit may span background previews of unrelated photos.
            # Any other commit breaks the chain, including a real edit in another tab.
            if thumbnail_id is None:
                self._thumbnail_revisions.clear()
            else:
                self._thumbnail_revisions[self.revision] = thumbnail_id
                if len(self._thumbnail_revisions) > 256:
                    del self._thumbnail_revisions[next(iter(self._thumbnail_revisions))]
            self.revision = uuid.uuid4().hex
            self._tracking_queue=[]
            try:
                self._tracking_flush()
            except Exception as error:
                # JSON already committed. Keep its outbox for restart/next-save replay;
                # do not tell callers the application mutation rolled back.
                self.recent_errors=(self.recent_errors+[{'operation':'tracking_replay','error':str(error),'at':now_iso()}])[-20:]
            self.record_timing('metadata_save',time.perf_counter()-started)

    def record_timing(self,name,seconds):
        with self.lock:
            samples=self.timings.setdefault(name,[])
            samples.append(round(seconds*1000,3));del samples[:-100]

    def diagnostics(self):
        with self.lock:
            timings={}
            for name,values in self.timings.items():
                ranked=sorted(values)
                timings[name]={'count':len(values),'last_ms':values[-1],'median_ms':ranked[len(ranked)//2],
                    'p95_ms':ranked[min(len(ranked)-1,int(len(ranked)*.95))],'max_ms':max(values)}
            return {'schema':1,'api_version':API_VERSION,'revision':self.revision,'python':sys.version.split()[0],
                'counts':{name:len(self.data.get(name,[])) for name in ('media','sets','characters')},
                'tracking':self.tracking.diagnostics(),'timings':timings,'recent_errors':copy.deepcopy(self.recent_errors),
                'note':'Session measurements, no media contents or original filenames.'}

    def undo_history(self) -> dict[str, Any]:
        with self.lock:
            entries = self.data.get("undo_history", [])
            return {"limit": 20, "entries": [
                {"id": e["id"], "label": e["label"], "filename": e.get("filename", ""),
                 "recorded_at": e["recorded_at"], "media_id": e["media_id"]}
                for e in reversed(entries)
            ]}

    def _recover_set_discards(self):
        """Only a committed, still retired Set and an explicit removed-photo list prove intent."""
        changed = False
        for entry in self.data.get('undo_history', []):
            if entry.get('kind') != 'set_operation' or entry.get('kept') or not entry.get('removed_photos'):
                continue
            if entry.get('id') in self.data.get('workbench_discards', {}):
                continue
            removed = entry['removed']
            retired = self.data.get('retired_sets', {}).get(removed['id'])
            if retired != {'owner':removed['character_id'], 'successor':None} or self.set_item(removed['id']):
                continue
            self._retain_set_discards(entry)
            changed = True
        return changed

    def _retain_set_discards(self, entry):
        group = entry['removed']
        photos = [{k:m[k] for k in ('id','stored_rel','sha256','original_name') if k in m}
                  for record in entry['removed_photos'] for m in [record['media']]
                  if m['character_id']==group['character_id'] and m['id'] in group['media_ids']
                  and m.get('media_type')=='image']
        self.data.setdefault('workbench_discards', {})[entry['id']] = dict(
            owner=group['character_id'], source=group['id'], at=entry['recorded_at'], photos=photos)

    @staticmethod
    def _discard_media(data):
        return [m for group in data.get('workbench_discards', {}).values() for m in group['photos']]

    @staticmethod
    def _retained_media(data):
        # The same originals must survive both Undo pruning and a full restore.
        for entry in data.get('undo_history', []):
            if entry['kind'] == 'set_operation':
                for record in entry.get('removed_photos', []):
                    yield record['media']
            elif entry['kind'] == 'delete':
                yield entry['media']
            elif entry['kind'] == 'replace':
                yield entry['before']
                yield entry['after']
        for operation in data.get('duplicate_replacements', {}).values():
            yield operation['before']
            yield operation['after']
        for operation in data.get('duplicate_cleanups', {}).values():
            if operation['state'] == 'removed':
                for record in operation['records']:
                    yield record['media']

    def _protected_media_files(self) -> set:
        return {m.get(key) for group in (self.data['media'], self.data.get('rapid_queue', []),
                                          self._discard_media(self.data), self._retained_media(self.data))
                for m in group for key in ('stored_rel', 'thumb_rel')}

    def _purge_undo_files(self, expired: list[dict[str, Any]]) -> None:
        protected = self._protected_media_files()
        for entry in expired:
            if entry['kind']=='set_operation':
                paths=[r['media'].get(k) for r in entry.get('removed_photos',[]) for k in ('stored_rel','thumb_rel')]
            elif entry["kind"] == "delete":
                paths = [entry["media"].get(k) for k in ("stored_rel", "thumb_rel")]
            elif entry["kind"] == "replace":
                paths = [entry[side].get("stored_rel") for side in ("before", "after")]
            else:
                continue
            for rel in paths:
                if not rel or rel in protected:
                    continue
                path = (self.root / rel).resolve()
                if not any(path.is_relative_to(folder.resolve()) for folder in (self.media_dir, self.thumb_dir)):
                    continue
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass  # Windows may still have the file open.

    @TrackingJournal.action("manual")
    def _save_undo(self, entry: dict[str, Any]) -> None:
        previous = self.data.get("undo_history", [])
        entry.update(id=uuid.uuid4().hex, recorded_at=now_iso())
        # An existing-file Review assignment commits these field edits with its Set.
        if entry['kind'] == 'fields' and getattr(self, '_review_fields', None) is not None:
            self._review_fields.append(entry)
            return
        if entry['kind']=='set_operation' and entry.get('removed_photos'):
            self._retain_set_discards(entry)
        combined = previous + [entry]
        self.data["undo_history"] = combined[-20:]
        try:
            ids = None
            if entry['kind'] == 'wardrobe':
                ids = []
            elif entry['kind'] == 'fields':
                ids = [entry['media_id']]
            elif entry['kind'] == 'bulk_images':
                ids = [change['id'] for change in entry['changes']]
            self.save(media_ids=ids)
        except Exception:
            self.data["undo_history"] = previous
            raise
        self._purge_undo_files(combined[:-20])

    @staticmethod
    def _in_main(media: dict[str, Any]) -> bool:
        return not media.get("in_review") and not media.get("in_purgatory") and bool(
            media.get("in_videos" if media.get("media_type") == "video" else "in_all", True))

    def _stamp_main_entry(self, media: dict[str, Any], was_in_main: bool) -> None:
        if not was_in_main and self._in_main(media):
            media["main_added_at"] = now_iso()

    @TrackingJournal.action("manual")
    def edit_images(self, body):
        """Validate a whole selection before writing any changes. One save and one Undo."""
        with self.lock:
            ids = body.get('ids')
            field, value = body.get('field'), body.get('value')
            owner = body.get('character_id')
            if (not isinstance(ids, list) or not ids or len(ids)>10000
                    or not all(isinstance(i,str) and i for i in ids)
                    or field not in ('main','favorite','needs_replacement','category','reference_old') or type(value) is not bool):
                raise ValueError('Choose images and an action.')
            previews = set()
            revision = body.get('revision')
            if revision != self.revision:
                prior = list(self._thumbnail_revisions)
                if revision in prior:
                    previews = {self._thumbnail_revisions[key] for key in prior[prior.index(revision):]}
                if not previews or previews.intersection(ids):
                    raise ValueError('The Library changed. Refresh and review the selection again.')
            if field == 'category':
                category = body.get('category')
                if not isinstance(category,str) or self._validate_categories(owner,[category],'image')!=[category]:
                    raise ValueError('Choose a valid image category.')
            plan = []
            for mid in dict.fromkeys(ids):
                m = self.media_item(mid)
                if (not m or m['character_id']!=owner or m.get('media_type')!='image'
                        or (field!='reference_old' and (m.get('in_purgatory') or m.get('in_review')))):
                    raise ValueError('Select saved images from one character outside Review and Purgatory.')
                if field == 'main':
                    delta = dict(in_all=value, main_explicit=value)
                elif field == 'reference_old':
                    if bool(m.get(field)) == value:
                        continue
                    delta = dict(reference_old=value, reference_change=uuid.uuid4().hex)
                elif field == 'needs_replacement':
                    delta = dict(needs_replacement=value, replacement_auto=False, replacement_override_sha=m.get('sha256'))
                elif field == 'favorite':
                    delta = dict(favorite=value)
                else:
                    current = m.get('categories', [])
                    if (category in current)==value:
                        continue
                    delta = dict(categories=current+[category] if value else [c for c in current if c!=category])
                delta = self._media_delta(m, delta)
                if delta:
                    plan.append(dict(id=mid, before={k: copy.deepcopy(m[k]) for k in delta if k in m}, after=delta))
            if plan:
                for change in plan:
                    self.media_item(change['id']).update(copy.deepcopy(change['after']))
                self._save_undo(dict(kind='bulk_images', media_id=plan[0]['id'], changes=plan,
                                     label='Edit '+str(len(plan))+' images · '+('Reference exclusions' if field=='reference_old' else field.replace('_',' '))))
            result = {'changed':len(plan)}
            if body.get('partial'):
                changed = previews | {change['id'] for change in plan}
                groups = [g for g in self.data['sets'] if changed.intersection(g.get('media_ids', []))]
                result.update(self._library_patch(body['revision'], groups, changed))
            return result

    def _undo_images(self, entry, history):
        for change in entry['changes']:
            m=self.media_item(change['id'])
            if not m or any(m.get(k)!=v for k,v in change['after'].items()):
                raise ValueError('A selected image has changed. The batch cannot be safely undone.')
            if 'categories' in change['before']:
                cats = change['before']['categories']
                if self._validate_categories(m['character_id'],cats,'image') != cats:
                    raise ValueError('A category needed for Undo is missing.')
        for change in entry['changes']:
            m=self.media_item(change['id'])
            for key in change['after']:
                m.pop(key,None)
            m.update(copy.deepcopy(change['before']))
        self.data['undo_history']=history[:-1]
        self.save()

    @TrackingJournal.action("manual")
    def mark_reviewed(self, body):
        with self.lock:
            requests = body.get('groups', [body])
            if not isinstance(requests, list) or not requests or type(body.get('reviewed')) is not bool:
                raise ValueError('Choose saved Sets and a review status.')
            groups = []
            for request in requests:
                group = self.set_item(request.get('id')) if isinstance(request, dict) else None
                if (not group or group.get('kind', 'set') != 'set' or
                        ('groups' in body and group.get('character_id') != body.get('character_id'))):
                    raise ValueError('Choose saved Sets belonging to this character.')
                if group.get('media_ids') != request.get('members'):
                    raise ValueError('The photos changed. Refresh before marking the Set reviewed.')
                groups.append(group)
            previous = self.revision
            for group in groups:
                group['reviewed'] = body['reviewed']
                group.pop('review_new_ids', None)
            self.save(media_ids=[])
            if body.get('partial'):
                return self._library_patch(previous, groups)
            return groups[0]

    def _library_patch(self, previous, groups, media_ids=()):
        return {'previous_revision':previous, 'revision':self.revision,
                'sets':[self._public_set(g) for g in groups],
                'media':[copy.deepcopy(self.media_item(mid)) for mid in media_ids]}

    @TrackingJournal.action('manual')
    def save_shortlist(self, body):
        with self.lock:
            group = self.set_item(body.get('set_id'))
            if (not group or group.get('kind', 'set') != 'set' or group.get('in_purgatory')
                    or group.get('character_id') != body.get('character_id')):
                raise ValueError('Choose an active Set.')
            saved = group.get('main_shortlist', {})
            changes = body.get('changes')
            if (not isinstance(changes, dict) or not changes or
                    any(type(v) is not bool for v in changes.values())):
                raise ValueError('Select Set photos to shortlist.')
            if body.get('expected') != saved or body.get('members') != group['media_ids']:
                raise ValueError('The Set changed. Reopen its shortlist and try again.')
            result = dict(saved)
            for mid, checked in changes.items():
                if checked:
                    photo = self.media_item(mid)
                    if self._set_photo_problem(group, [mid], {mid:photo}) or photo.get('in_all', True):
                        raise ValueError('Choose available Set-only photos.')
                    result.setdefault(mid, 'shortlisted')
                else:
                    result.pop(mid, None)
            group['main_shortlist'] = result
            previous = self.revision
            self.save(media_ids=[])
            return {'main_shortlist':dict(group['main_shortlist']),
                    'previous_revision':previous, 'revision':self.revision}

    @TrackingJournal.action('manual')
    def switch_main_photo(self, body):
        # The board never changes hands. Store the photo-to-slot permutation in
        # the same atomic write as placement, properties and the journal outbox.
        with self.lock:
            owner = body.get('character_id')
            person = self.character(owner)
            group = self.set_item(body.get('set_id'))
            old, new = body.get('from_id'), body.get('to_id')
            operation = body.get('operation_id')
            if (not person or not group or group.get('character_id') != owner or group.get('in_purgatory')
                    or group.get('kind', 'set') != 'set' or not isinstance(operation, str)
                    or not re.fullmatch(r'[0-9a-f]{32}', operation)
                    or not all(isinstance(i, str) and i for i in (old,new)) or old == new):
                raise ValueError('Choose two different photos in the same active Set.')
            slots = dict(person.get('battle_slots', {}))
            slot = body.get('slot_id')
            receipt = dict(operation_id=operation, set_id=group['id'], from_id=old, to_id=new, slot_id=slot)
            previous = person.get('last_main_switch', {})
            if previous == receipt:
                return receipt
            if previous.get('operation_id') == operation:
                raise ValueError('This switch has already been used. Reopen the card.')
            media = {i:self.media_item(i) for i in (old,new)}
            if self._set_photo_problem(group, [old,new], media):
                raise ValueError('Both photos must be available in this Set.')
            before, after = media[old], media[new]
            board = self.battles._load()['boards'].get(owner+':images')
            # Derive eligible groups through the same path as the expanded card.
            current = self.battles.request('summary', {'character_id':owner, 'kind':'images'})
            row = next((r for r in current['entries'] if r['id'] == old), None)
            if (not row or not row.get('switch_revision') or body.get('switch_revision') != row['switch_revision']
                    or slots.get(old, old) != slot
                    or (board and body.get('revision') != self.battles._revision(board, person))
                    or not self._in_main(before) or self._in_main(after)
                    or new not in group.get('main_shortlist', {})):
                raise ValueError('The shortlist, Main photo or rankings changed. Refresh Battles and try again.')
            self._require_set_originals([old,new], media)
            self._require_unused_card_photos(group, 'single', None, [old,new])
            slots[old], slots[new] = slots.get(new, new), slot
            person['battle_slots'] = {mid:key for mid,key in slots.items() if mid != key}
            person['last_main_switch'] = receipt

            def exchange(values):
                missing = object()
                a, b = values.pop(old, missing), values.pop(new, missing)
                if a is not missing:
                    values[new] = a
                if b is not missing:
                    values[old] = b

            collection = person.get('collection')
            if collection:
                for field in ('titles', 'title_overrides', 'editions'):
                    exchange(collection.get(field, {}))
                collection['revision'] = uuid.uuid4().hex
            # Move Main sorting evidence with its categories. Review and
            # replacement dates, source links and all crops stay photo-specific.
            keys = {'favorites', 'featured', *before.get('categories', []), *after.get('categories', [])}
            for key in keys:
                dates = {mid:item['category_added_at'][key] for mid,item in media.items()
                         if key in item.get('category_added_at', {})}
                exchange(dates)
                for mid,item in media.items():
                    if mid in dates:
                        item.setdefault('category_added_at', {})[key] = dates[mid]
                    else:
                        item.get('category_added_at', {}).pop(key, None)
            for field in ('categories','favorite','featured','main_added_at'):
                a, b = before.pop(field, None), after.pop(field, None)
                if b is not None:
                    before[field] = b
                if a is not None:
                    after[field] = a
            before.update(in_all=False, main_explicit=False)
            after.update(in_all=True, main_explicit=True)
            group['main_shortlist'].pop(new)
            group['main_shortlist'][old] = 'switched'
            self._tracking_queue.append(self._tracking_event('decision.main_switch', slot, {
                **receipt, 'character_id':owner, 'from_sha256':before.get('sha256'),
                'to_sha256':after.get('sha256'), 'displaced_slot':slots[old],
                'actor':'manual', 'schema':1, 'at':now_iso()}))
            self.save()
            return receipt

    def storage_overview(self):
        """Measure on request only. Never follow junctions or inspect external collections."""
        with self.lock:
            active = {m.get('stored_rel') for m in self.data['media'] + self.data.get('rapid_queue', [])}
            protected = self._protected_media_files() - active
        sizes = dict(originals=0, thumbnails=0, retained=0, backups=0, other=0)
        skipped = 0
        def error(_):
            nonlocal skipped
            skipped += 1
        def linked(path):
            return path.is_symlink() or getattr(path,'is_junction',lambda:False)()
        for base, dirs, files in os.walk(self.root, onerror=error, followlinks=False):
            folder=Path(base)
            dirs[:]=[d for d in dirs if not linked(folder/d)]
            for name in files:
                file=folder/name
                try:
                    if linked(file):
                        continue
                    rel=file.relative_to(self.root)
                    if rel.parts[0]=='thumbnails': bucket='thumbnails'
                    elif rel.parts[0]=='backups': bucket='backups'
                    elif str(rel) in active or rel.as_posix() in active: bucket='originals'
                    elif str(rel) in protected or rel.as_posix() in protected or rel.parts[0]=='replacement-originals': bucket='retained'
                    else: bucket='other'
                    sizes[bucket]+=file.stat().st_size
                except OSError as exc:
                    error(exc)
        return dict(sizes=sizes, skipped=skipped, free=shutil.disk_usage(self.root).free)

    @TrackingJournal.action("manual")
    def set_operation(self, body):
        """Compute the preview again under lock. Never migrate card identities or combine votes."""
        with self.lock:
            action = body.get('action')
            source = self.set_item(body.get('source'))
            if action not in ('merge','delete') or not source or source.get('kind','set')!='set':
                raise ValueError('Choose a saved Set.')
            owner=source['character_id']
            target=self.set_item(body.get('target')) if action=='merge' else None
            if action=='merge' and (not target or source is target or target['character_id']!=owner
                    or target.get('kind','set')!='set' or target.get('in_purgatory') or source.get('in_purgatory')):
                raise ValueError('Choose two different regular Sets belonging to this character.')
            groups=[source]+([target] if target else [])
            if any(self.review_set_item(g['id']) for g in groups):
                raise ValueError('Resolve the pending Set membership review first.')
            recipes=[label for key,label in [('after_hours_duo','Duo'),('after_hours_duos','Duos'),
                        ('after_hours_trios','Trios'),('after_hours_evolution','Evolution')] if source.get(key)]
            if target and recipes:
                raise ValueError('The Set being removed has saved cards. Keep that Set instead or resolve the card conflict first.')
            old_ids=source.get('media_ids',[])
            members=self._validate_set_media(owner, (target or {}).get('media_ids',[])+old_ids)
            photos=[self.media_item(i) for i in members]
            if target and any(set(members).intersection(g.get('media_ids',[])) for g in self.data.get('review_sets',[])):
                raise ValueError('Resolve the pending Set membership review first.')
            if target and any(m.get('in_review') or m.get('in_purgatory') for m in photos):
                raise ValueError('Review held photos before merging these Sets.')
            changed=None
            if target:
                changed=copy.deepcopy(target)
                def combine(k):
                    return list(dict.fromkeys(target.get(k,[])+source.get(k,[])))
                if source.get('main_shortlist'):
                    merged = dict(target.get('main_shortlist', {}))
                    for mid, state in source['main_shortlist'].items():
                        if mid not in merged or state == 'switched':
                            merged[mid] = state
                    changed['main_shortlist'] = merged
                aliases=combine('aliases')
                if source['name'] not in aliases: aliases.append(source['name'])
                notes='\n\n'.join(dict.fromkeys(n for n in [target.get('notes'),source.get('notes')] if n))
                changed.update(self._set_details(aliases,combine('colors'),notes))
                changed.update(categories=self._validate_set_categories(owner,combine('categories')),media_ids=members)
                for key in ['favorite','possible_duo','possible_evolution']:
                    if source.get(key): changed[key]=True
                if target.get('cover_media_id') in members:
                    changed['cover_source']='manual'
                elif members:
                    changed.update(cover_media_id=source.get('cover_media_id') or members[0],cover_source='manual')
            delete_photos=body.get('delete_photos', False)
            if type(delete_photos) is not bool or (delete_photos and target):
                raise ValueError('Choose a valid photo deletion option.')
            elsewhere={mid for g in (*self.data.get('sets',[]),*self.data.get('review_sets',[]))
                       if g is not source for mid in g.get('media_ids',[])}
            eligible=[m for m in photos if not target and m.get('media_type')=='image'
                      and m.get('in_all') is False and not m.get('in_purgatory') and not m.get('in_review')
                      and m['id'] not in elsewhere]
            board=self.battles._load()['boards'].get(owner+':sets',{})
            ratings=board.get('ratings',{})
            result={'removed':source['name'],'kept':target['name'] if target else None,
                    'members':len(members),'main':sum(self._in_main(m) and m.get('media_type')=='image' for m in photos),
                    'cards':recipes,'eligible':[m['id'] for m in eligible],'delete_photos':delete_photos,
                    'workbench_discard':True,
                    'votes':{g['id']:ratings.get(g['id'],{}).get('played',0) for g in groups}}
            token=hashlib.sha256(json.dumps([action,groups,result,self.revision],sort_keys=True).encode()).hexdigest()
            if 'token' not in body:
                return dict(result,token=token)
            if body['token']!=token:
                raise ValueError('This preview is out of date. Check both Sets again before saving.')
            if delete_photos:
                for m in eligible:
                    path = (self.root / m['stored_rel']).resolve()
                    if (not path.is_relative_to(self.media_dir.resolve()) or not path.is_file()
                            or self._hash_file(path) != m.get('sha256')):
                        raise ValueError('A photo could not be verified for Workbench Discard. The Set is unchanged.')
            entry=dict(kind='set_operation',media_id=members[0] if members else '',label='Merge Sets' if target else 'Delete Set',
                       filename=source['name'],removed=copy.deepcopy(source),index=self.data['sets'].index(source),
                       kept=copy.deepcopy(target))
            if target:
                self._advance_set_recency(changed,set_change_iso())
                target.update(changed)
            self.data['sets'].remove(source)
            if delete_photos:
                deleting={m['id'] for m in eligible}
                entry['removed_photos']=[dict(index=i,media=copy.deepcopy(m)) for i,m in enumerate(self.data['media']) if m['id'] in deleting]
                self.data['media']=[m for m in self.data['media'] if m['id'] not in deleting]
                self._media_lookup=None
            # Keep placement, media IDs and files unchanged. Unassigned photos remain accessible via Unfiled.
            self.data.setdefault('retired_sets',{})[source['id']]={'owner':owner,'successor':target['id'] if target else None}
            self._refresh_set_metadata()
            entry['after']=copy.deepcopy(target)
            self._save_undo(entry)
            return result

    def _undo_set_operation(self,entry,history):
        source=entry['removed']
        kept=entry['kept']
        owner=source['character_id']
        members=set(source.get('media_ids',[]))
        restoring=entry.get('removed_photos',[])
        restored_ids={r['media']['id'] for r in restoring}
        existing={m.get('sha256') for m in self.data['media'] if m['character_id']==owner}
        for record in restoring:
            m=record['media']
            file=(self.root/m['stored_rel']).resolve()
            if (self.media_item(m['id']) or m.get('sha256') in existing or not file.is_relative_to(self.media_dir.resolve())
                    or not file.is_file() or self._hash_file(file)!=m.get('sha256')
                    or self._validate_categories(owner,m.get('categories',[]),'image')!=m.get('categories',[])):
                raise ValueError('An original or category changed, or a photo was imported again. Cannot safely restore the Set.')
        if (self.set_item(source['id']) or self.review_set_item(source['id']) or
                any(not self.media_item(mid) or self.media_item(mid)['character_id']!=owner for mid in members-restored_ids)
                or source['name'].casefold() in self._set_names(owner)
                or (kept and self.set_item(kept['id'])!=entry['after'])
                or any(members.intersection(group.get('media_ids',[])) for group in self.data.get('review_sets',[]))
                or any(members.intersection(group.get('media_ids',[])) for group in self.data.get('sets',[])
                       if not kept or group['id']!=kept['id'])):
            raise ValueError('The Sets or their photos have changed. Cannot safely undo this action.')
        self._validate_set_categories(owner,source.get('categories',[]))
        if kept:
            target=self.set_item(kept['id'])
            target.clear()
            target.update(copy.deepcopy(kept))
        for record in restoring:
            self.data['media'].insert(record['index'],copy.deepcopy(record['media']))
        self._media_lookup=None
        self.data['sets'].insert(entry['index'],copy.deepcopy(source))
        self.data.get('retired_sets',{}).pop(source['id'],None)
        self.data.get('workbench_discards',{}).pop(entry['id'],None)
        self.data['undo_history']=history[:-1]
        self.save()

    def _media_delta(self, media, changes):
        dates = dict(media.get('category_added_at') or {})
        added = set(changes.get('categories', media.get('categories', []))) - set(media.get('categories', []))
        for flag, category in [('favorite','favorites'),('featured','featured'),('in_review','review'),('in_purgatory','purgatory')]:
            if changes.get(flag) and not media.get(flag):added.add(category)
        if added:
            dates.update({key:now_iso() for key in added})
            changes = {**changes, 'category_added_at':dates}
        if not self._in_main(media) and self._in_main({**media, **changes}):
            changes = {**changes, "main_added_at": now_iso()}
        changes = {k: v for k, v in changes.items() if media.get(k) != v}
        return changes

    def _change_media(self, media: dict[str, Any], changes: dict[str, Any], label: str) -> dict[str, Any]:
        changes = self._media_delta(media, changes)
        if not changes:
            return media
        before = {k: copy.deepcopy(media.get(k)) for k in changes}
        missing = [k for k in changes if k not in media]
        media.update(changes)
        try:
            self._save_undo({"kind": "fields", "media_id": media["id"], "filename": media.get("original_name", ""),
                             "label": label, "before": before, "missing": missing, "after": copy.deepcopy(changes)})
        except Exception:
            media.update(before)
            for k in missing:
                media.pop(k, None)
            raise
        return media

    def set_needs_replacement(self, media_id: str, needed: bool) -> dict[str, Any]:
        with self.lock:
            media = self.media_item(media_id)
            if not media:
                raise KeyError("Media not found")
            if media.get("media_type") != "image":
                raise ValueError("Only images can be marked for replacement")
            return self._change_media(media, {"needs_replacement": bool(needed), "replacement_auto": False,
                "replacement_override_sha": media.get("sha256")}, "Change replacement flag")

    def set_featured(self, media_id: str, featured: bool) -> dict[str, Any]:
        with self.lock:
            media = self.media_item(media_id)
            if not media:
                raise KeyError("Media not found")
            # Featured is a library-wide quality marker, so it applies to images and videos.
            if bool(media.get("featured")) == bool(featured):
                return media
            return self._change_media(media, {"featured": bool(featured)}, "Change Featured status")

    def set_removal_flag(self, media_id, flagged):
        if type(flagged) is not bool:raise ValueError('Removal flag must be true or false.')
        with self.lock:
            media=self.media_item(media_id)
            if not media or media.get('media_type')!='image':raise ValueError('Choose an image to flag.')
            return self._change_media(media, {'flagged_for_removal':flagged}, 'Change removal flag')

    _SCAN_PLACEMENT = ('in_all', 'in_purgatory', 'in_review', 'set_added_at', 'main_added_at')

    def _scan_placement(self, media):
        return {k: media[k] for k in self._SCAN_PLACEMENT if k in media}

    def _scan_guard(self, group, media):
        identity = {k: media.get(k) for k in ('id', 'character_id', 'media_type', 'sha256', 'stored_rel', 'categories', 'main_explicit')}
        return hashlib.sha256(TrackingJournal.encode([group, identity, self._scan_placement(media)]).encode()).hexdigest()

    def _scan_patch(self, previous, entry):
        # Follow just this scan's own assignments and Undo, never a concurrent edit.
        context = self.outfit_matcher.contexts.get(entry['scan_job'])
        if context and context.get('return_revision') == previous:
            context['return_revision'] = self.revision
        # A hold advances the revision but never adds a public Set or changes placement.
        if entry['held']:
            return self._library_patch(previous, [])
        return self._library_patch(previous, [self.set_item(entry['set_id'])], [entry['media_id']])

    def _save_set_change(self, group, scan_undo):
        if scan_undo is None:
            self.save()
            return
        # Include derived cover and Reviewed state in the guard for this single commit.
        self._refresh_set_metadata([group])
        scan_undo['guard'] = self._scan_guard(group, self.media_item(scan_undo['media_id']))
        self._save_undo(scan_undo)

    @TrackingJournal.action('manual')
    def _undo_scan_addition(self, entry, history):
        mid, sid, held = entry['media_id'], entry['set_id'], entry['held']
        media = self.media_item(mid)
        group = self.review_set_item(sid) if held else self.set_item(sid)
        try:
            current = list(self.outfit_matcher._stamp(media)) if media else None
        except OSError:
            current = None
        if (current != entry['stamp'] or not group or mid not in group['media_ids']
                or self._scan_guard(group, media) != entry['guard']):
            raise ValueError('The photo or Set changed. Cannot safely undo this addition.')
        self._check_review_members(media['character_id'], [mid], sid if held else None, None if held else sid)
        if held and entry['previous'] is None:
            self.data['review_sets'].remove(group)
        else:
            group.clear()
            group.update(copy.deepcopy(entry['previous']))
        for key in self._SCAN_PLACEMENT:
            media.pop(key, None)
        media.update(entry['placement'])
        self.data['undo_history'] = history[:-1]
        self.save()

    def undo_last(self, entry_id: str) -> dict[str, Any]:
        with self.lock:
            history = self.data.get("undo_history", [])
            if not history or history[-1]["id"] != entry_id:
                raise ValueError("History changed. Reopen Undo before trying again.")
            entry = history[-1]
            if entry['kind'] == 'scan_addition':
                previous = self.revision
                self._undo_scan_addition(entry, history)
                prior = history[-2] if len(history) > 1 else {}
                return dict(ok=True, media_id=entry['media_id'], label=entry['label'], kind=entry['kind'],
                            patch=self._scan_patch(previous, entry),
                            last_addition=OutfitMatcher._addition(prior) if prior.get('scan_job') == entry['scan_job'] else None)
            if entry['kind'] == 'wardrobe':
                self._undo_outfit(entry, history)
                return dict(ok=True, media_id=entry['media_id'], label=entry['label'], kind=entry['kind'])
            if entry['kind'] in ('bulk_images','set_operation'):
                if entry['kind']=='bulk_images':
                    self._undo_images(entry,history)
                else:
                    self._undo_set_operation(entry,history)
                return dict(ok=True,media_id=entry['media_id'],label=entry['label'],kind=entry['kind'])
            if entry["kind"] == "fields":
                media = self.media_item(entry["media_id"])
                if not media or any(media.get(k) != v for k, v in entry["after"].items()):
                    raise ValueError("This item changed after that action; it cannot be safely undone.")
                old = copy.deepcopy(media)
                restored_categories = entry["before"].get("categories")
                if restored_categories is not None and self._validate_categories(media["character_id"], restored_categories, media.get("media_type", "image")) != restored_categories:
                    raise ValueError("A category needed by this action no longer exists.")
                media.update(copy.deepcopy(entry["before"]))
                for k in entry.get("missing", []):
                    media.pop(k, None)
                self.data["undo_history"] = history[:-1]
                try:
                    self.save()
                except Exception:
                    media.clear(); media.update(old)
                    self.data["undo_history"] = history
                    raise
            elif entry["kind"] == "replace":
                media = self.media_item(entry["media_id"])
                if not media or media.get("sha256") != entry["after"]["sha256"]:
                    raise ValueError("The image source changed again. Undo its newer replacement first.")
                current = self.root / media["stored_rel"]
                retained = self.root / entry["before"]["stored_rel"]
                if not current.is_file() or self._hash_file(current) != entry["after"]["sha256"]:
                    raise ValueError("The current image source is missing or changed on disk")
                if not retained.is_file() or self._hash_file(retained) != entry["before"]["sha256"]:
                    raise ValueError("The retained original is missing or changed; nothing was restored")
                if any(m["id"] != media["id"] and m.get("character_id") == media["character_id"] and m.get("sha256") == entry["before"]["sha256"] for m in self.data["media"]):
                    raise ValueError("The old source was imported again. Undo would create a duplicate.")
                old = copy.deepcopy(media)
                for key in self._replacement_fields:
                    media.pop(key, None)
                media.update(copy.deepcopy(entry["before"]))
                media["thumb_rel"] = None
                self.data["undo_history"] = history[:-1]
                try:
                    self.save()
                except Exception:
                    media.clear(); media.update(old)
                    self.data["undo_history"] = history
                    raise
                self._purge_undo_files([entry])
            elif entry["kind"] == "delete":
                media = copy.deepcopy(entry["media"])
                if self.media_item(media["id"]) or not self.character(media["character_id"]):
                    raise ValueError("The original character is missing or this item already exists.")
                retained = self._checkpoint_target(media['stored_rel'])
                if not retained.is_file():
                    raise ValueError("The retained original file is missing; deletion cannot be undone.")
                if self._hash_file(retained) != media.get('sha256'):
                    raise ValueError("The retained original changed; deletion cannot be undone.")
                if any(m.get("character_id") == media["character_id"] and m.get("sha256") == media.get("sha256") for m in self.data["media"]):
                    raise ValueError("This source has already been imported again; undo would create a duplicate.")
                if self._validate_categories(media["character_id"], media.get("categories", []), media.get("media_type", "image")) != media.get("categories", []):
                    raise ValueError("A category needed by this image no longer exists.")
                for change in entry.get("sets", []):
                    if self.set_item(change["id"]) != change["after"]:
                        raise ValueError("This image's set changed after deletion; it cannot be safely restored.")
                if media.get("media_type") == "image" and (not media.get("thumb_rel") or not (self.root / media["thumb_rel"]).is_file()):
                    media["thumb_rel"] = None
                previous_media, previous_sets = self.data["media"], self.data.get("sets", [])
                restored = list(previous_media)
                restored.insert(min(entry["index"], len(restored)), media)
                restores = {change["id"]: copy.deepcopy(change["before"]) for change in entry.get("sets", [])}
                self.data["media"] = restored
                self.data["sets"] = [restores.get(s["id"], s) for s in previous_sets]
                self.data["undo_history"] = history[:-1]
                try:
                    self.save()
                except Exception:
                    self.data["media"], self.data["sets"] = previous_media, previous_sets
                    self.data["undo_history"] = history
                    raise
            else:
                raise ValueError("Unknown history action")
            if entry["kind"] in ("delete", "replace") and media.get("media_type") == "image" and not media.get("thumb_rel"):
                owner = self.character(media["character_id"])
                self._queue_image_thumbnail(self.root / media["stored_rel"], media["id"], owner["name"])
            return {"ok": True, "media_id": entry["media_id"], "label": entry["label"], "kind": entry["kind"], "item": copy.deepcopy(media)}

    def clear_undo_history(self, expected_id: str) -> dict[str, Any]:
        with self.lock:
            history = self.data.get("undo_history", [])
            if history and history[-1]["id"] != expected_id:
                raise ValueError("History changed. Reopen Undo before clearing it.")
            self.data["undo_history"] = []
            try:
                self.save()
            except Exception:
                self.data["undo_history"] = history
                raise
            self._purge_undo_files(history)
            return {"ok": True}

    def _organizer_fingerprint(self,owner):
        # Opening Battles updates card progress, which is independent of an organizer transfer.
        character = self.character(owner)
        membership = {key: value for key, value in character.items() if key != 'collection'} if character else None
        return hashlib.sha256(json.dumps({'character':membership,
            'sets':[g for g in self.data.get('sets',[]) if g.get('character_id')==owner],
            'held_sets':[g for g in self.data.get('review_sets',[]) if g.get('character_id')==owner],
            'review_links':{scope: links for scope, links in self.data.get('organizer_review_links', {}).items()
                            if scope.endswith(':'+owner)},
            'links':{scope: links for scope, links in self.data.get('organizer_links', {}).items()
                     if scope.endswith(':'+owner)},
            'media':[(m['id'],m['sha256'],m.get('in_review'),m.get('in_purgatory')) for m in self.data['media']
                     if m['character_id']==owner and not m.get('source',{}).get('organizer_pending')]},sort_keys=True).encode()).hexdigest()

    @staticmethod
    def organizer_options(value):
        """Shared validation for individual-image drafts, independent of membership."""
        if not isinstance(value,dict):raise ValueError('Invalid individual import options.')
        destination=value.get('destination','main')
        if destination not in ('main','categories','review','purgatory'):raise ValueError('Choose an import destination.')
        categories=value.get('categories',[])
        if not isinstance(categories,list) or len(categories)>100 or any(not isinstance(c,str) for c in categories):
            raise ValueError('Choose valid image categories.')
        result={'destination':destination,'categories':list(dict.fromkeys(categories))}
        for key in ('favorite','featured','needs_replacement'):
            flag=value.get(key,False)
            if type(flag) is not bool:raise ValueError('Invalid import flag.')
            result[key]=flag
        if type(value.get('reference_old', False)) is not bool:
            raise ValueError('Invalid reference exclusion flag.')
        if value.get('reference_old'):
            result['reference_old'] = True
        return result

    @staticmethod
    def importable_organizer_sets(drafts, *, include_review=False):
        deferred={i for g in drafts if g.get('under_review') for i in g.get('members',[])}
        groups=[]
        for draft in drafts:
            if not draft.get('saved') or (draft.get('under_review') and not include_review):continue
            removed=draft.get('removed_members',[])
            if not draft.get('library_id') and not draft.get('members') and deferred.intersection(removed):continue
            group=copy.deepcopy(draft)
            if not group.get('under_review'):
                group['removed_members']=[i for i in removed if i not in deferred]
            groups.append(group)
        return groups

    def _organizer_created_set(self, namespace, draft_id, target):
        """Require this draft's link and creation in the same recorded import."""
        import sqlite3

        sid = target['id']
        links = self.data.get('organizer_links', {})
        owners = [(scope, ident) for scope, destinations in links.items()
                  for ident, destination in destinations.items() if destination == sid]
        if owners != [(namespace, draft_id)] or draft_id.startswith('library:'):
            return None
        store = self.data['_tracking_store']
        with closing(sqlite3.connect(self.tracking.path)) as db:
            history = "SELECT seq,payload FROM tracking_events WHERE kind=? AND entity=? AND store=? ORDER BY seq"
            transfers = [(seq, json.loads(raw)) for seq, raw in db.execute(history, ('library.sets', sid, store))]
            created_seq, creation = next(((seq, event) for seq, event in reversed(transfers)
                                          if event.get('change', {}).get('before', False) is None
                                          and event['change'].get('after')), (0, {}))
            created = creation.get('change', {}).get('after', {})
            operation = creation.get('operation_id')
            if (not operation or creation.get('operation') != 'organizer_apply'
                    or created.get('character_id') != target['character_id']):
                return None
            for _, raw in db.execute(history, ('library.organizer_links', namespace, store)):
                event = json.loads(raw)
                if event.get('operation_id') != operation:
                    continue
                change = event['change']
                added = (change.get('after') or {}).get(draft_id, change.get('changes', {}).get(draft_id, {}).get('after'))
                previous = (change.get('before') or {}).get(draft_id, change.get('changes', {}).get(draft_id, {}).get('before'))
                if added == sid and previous is None:
                    imported = {mid: [created_seq] for mid in created.get('media_ids', [])}
                    for seq, transfer in transfers:
                        if seq > created_seq and transfer.get('operation') == 'organizer_apply':
                            delta = transfer['change'].get('changes', {}).get('media_ids', {})
                            for _, mid in delta.get('added', []):
                                imported.setdefault(mid, []).append(seq)
                    # Bound source evidence by the recorded import membership.
                    # Only use bytes current at each transfer, including saved
                    # source aliases of those bytes from explicit keeper decisions.
                    sources, digests = set(), set()
                    for mid, positions in imported.items():
                        for through in positions:
                            snapshots = [json.loads(raw) for raw, in db.execute(
                                "SELECT payload FROM tracking_events WHERE kind='source.appearance' "
                                "AND entity=? AND store=? AND seq<=? ORDER BY seq DESC", (mid, store, through))]
                            if snapshots:
                                digest = snapshots[0].get('sha256')
                                digests.add(digest)
                                for snapshot in snapshots:
                                    if snapshot.get('sha256') == digest:
                                        record = snapshot.get('catalog_record') or {}
                                        sources.add(record.get('id'))
                                        digests.add(record.get('sha'))
                    sources.discard(None)
                    digests.discard(None)
                    return set(imported), sources, digests
        return None

    def _can_reconcile_organizer_review(self, owner, namespace, draft_id, regular, issues):
        sid = regular['id']
        if self.review_set_item(sid):
            issues.append('Resolve the existing held additions to “' + regular['name'] + '” in Library before holding the whole Set.')
            return False
        if any(other == sid and (scope, ident) != (namespace, draft_id)
               for scope, links in self.data.get('organizer_links', {}).items() for ident, other in links.items()):
            issues.append('“' + regular['name'] + '” is linked to another Workbench draft. Verify its Library destination first.')
            return False
        try:
            self._check_review_members(owner, regular['media_ids'], sid, sid)
        except ValueError as error:
            issues.append(str(error))
            return False
        return True

    def _plan_organizer_review(self, group, owner, namespace, linked, receipt, repair_only, issues):
        draft_id = group['id']
        regular_id = group.get('library_id') or linked.get(draft_id)
        review_id = (receipt or {}).get('id')
        regular = self.set_item(review_id or regular_id)
        held = self.review_set_item(review_id)
        if receipt and receipt.get('disposition') in ('promoted', 'unchanged_target'):
            held = None
        if any(target and target['character_id'] != owner for target in (regular, held)):
            issues.append('Destination Set belongs to another character: ' + group['name'])
            return False
        if (group.get('library_id') and linked.get(draft_id, group['library_id']) != group['library_id']
                or group.get('library_review_id') and group['library_review_id'] != review_id
                or regular_id and review_id and regular_id != review_id):
            issues.append('This review destination changed. Reconnect the Library used for “' + group['name'] + '”.')
            return False
        reviewed = bool(group.get('under_review'))
        if not reviewed and not receipt:
            return False
        if not reviewed:
            # Keep an explicit promotion on the same identity, using the latest
            # Library review object and its membership.
            decision = group.get('review_decision_at')
            explicit = type(decision) in (int, float) and decision > receipt.get('decision_at', 0)
            if held and not explicit:
                issues.append('Confirm promotion in Workbench before changing “' + held['name'] + '” in Library.')
                return False
            previous = set(receipt.get('members', []))
            additions = [member for member in group['members'] if member not in previous]
            if additions and not held:
                issues.append('“' + group['name'] + '” has photos that were never sent for review. Review those additions in Library before continuing.')
                return False
            group.update(review_mode='promote' if held else 'link' if regular else 'unchanged',
                         destination_id=review_id, name=(held or regular or group)['name'],
                         source_members=additions, already_applied=not (held or regular))
            return True
        if receipt:
            known = set(receipt.get('members', []))
            additions = [member for member in group['members'] if member not in known]
            explicit_hold = (type(group.get('review_decision_at')) in (int, float)
                             and group['review_decision_at'] > receipt.get('decision_at', 0))
            rehold = bool(regular and receipt['disposition'] == 'promoted' and receipt['kind'] == 'whole' and explicit_hold)
            if repair_only and not rehold:
                return False
            target = held or regular
            # An unchanged retry must never reopen a Library-reviewed decision.
            changed = bool(additions or explicit_hold)
            if not target or not changed:
                mode = 'unchanged'
            elif held:
                mode = 'update'
            elif rehold:
                if not self._can_reconcile_organizer_review(owner, namespace, draft_id, regular, issues):
                    return False
                mode = 'reconcile'
            else:
                mode = 'target'
            group.update(review_mode=mode, review_kind=receipt['kind'], name=(target or group)['name'],
                         destination_id=review_id, source_members=additions if mode != 'unchanged' and not repair_only else [],
                         already_applied=mode == 'unchanged')
            return True
        if regular_id and not regular:
            issues.append('Destination Set unavailable: ' + group['name'])
            return False
        imported = self._organizer_created_set(namespace, draft_id, regular) if regular and linked.get(draft_id) == regular_id else None
        if repair_only and imported is None:
            if regular:
                issues.append('Could not verify that Workbench created “' + group['name'] + '”. Its Library Set stays in place.')
            return False
        if imported is not None:
            if not self._can_reconcile_organizer_review(owner, namespace, draft_id, regular, issues):
                return False
            mode, kind = 'reconcile', 'whole'
        elif regular:
            mode, kind = 'target', 'target'
        else:
            mode, kind = 'create', 'whole'
        target = (self.review_set_item(regular_id) or regular) if mode == 'target' else regular
        previous_members, seen_sources, digests = imported or (set(), set(), set())
        acknowledged = [ident for ident in group['members']
                        if ident in seen_sources or ident.removeprefix('video:') in digests]
        acknowledged_set = set(acknowledged)
        group.update(review_mode=mode, review_kind=kind, name=target['name'] if target else title_case_label(group['name']),
                     destination_id=regular_id,
                     source_members=[] if repair_only else [ident for ident in group['members'] if ident not in acknowledged_set],
                     previous_members=previous_members, acknowledged_members=acknowledged, already_applied=False)
        return True

    def _plan_organizer_names(self, owner, groups, namespace, linked):
        # Work only on preview copies. Reserve explicitly requested names first so
        # numbering an earlier draft cannot take a later draft's chosen suffix.
        occupied = self._set_names(owner)
        reserved = occupied | {g['name'].casefold() for g in groups}
        destinations = {}
        for group in groups:
            key = ('library', group['destination_id']) if group['destination_id'] else ('draft', group['id'])
            destinations.setdefault(key, []).append(group)
        for (kind, ident), drafts in sorted(destinations.items()):
            # Existing transfers apply edits to the same explicit target in order.
            last = next((g for g in reversed(drafts) if not g['already_applied']), drafts[-1])
            requested = last['name']
            target = self.set_item(ident) if kind == 'library' else None
            current = target['name'] if target else ''
            previous = (target or {}).get('organizer_name_resolution', {})
            if target and current.casefold() == requested.casefold():
                name = requested
            elif (target and linked.get(last['id']) == ident and previous.get('namespace') == namespace
                  and previous.get('draft') == last['id'] and previous.get('requested') == requested
                  and previous.get('assigned') == current):
                # Apply committed, but Workbench may still have the original draft name.
                name = current
            elif requested.casefold() in occupied:
                name = self._numbered_set_name(requested, reserved)
            else:
                name = requested
            occupied.add(name.casefold())
            reserved.add(name.casefold())
            for group in drafts:
                group['requested_name'] = group['name']
                group['name'] = name

    def organizer_preview(self,body):
        draft=body.get('draft',{});owner=str(body.get('character_id',''))
        if draft.get('format')!='folder-organizer-2':raise ValueError('Unsupported organizer export.')
        with self.lock:
            if not self.character(owner):raise ValueError('Choose the destination character.')
            review_transfer = draft.get('review_set_transfer') == 1
            repair_only = review_transfer and draft.get('review_set_reconcile_only') is True
            groups=self.importable_organizer_sets(draft.get('sets',[]), include_review=review_transfer)
            if len(groups)>10000:raise ValueError('Too many draft sets.')
            namespace=str(draft.get('scope') or hashlib.sha256(json.dumps(draft.get('config',{}).get('roots',[]),sort_keys=True).encode()).hexdigest())+':'+owner
            linked=self.data.get('organizer_links',{}).get(namespace,{})
            receipts=self.data.get('organizer_review_links',{}).get(namespace,{})
            catalog=draft.get('source_catalog',{});known={m['sha256']:m for m in self.data['media'] if m['character_id']==owner}
            mapping={};imports=[];issues=[];review_warnings=[];conflicts=[];claims={};plan=[]
            for group in groups:
                draft_id = group['id']
                if repair_only and not group.get('under_review'):
                    continue
                if not review_transfer and draft_id in receipts:
                    issues.append('Update Workbench to import a draft previously sent to Sets under review.')
                    continue
                if group.get('library_review_id') and draft_id not in receipts:
                    (review_warnings if repair_only else issues).append(
                        'Reconnect the Library used for “' + group['name'] + '” before transferring it.')
                    continue
                receipt = receipts.get(draft_id)
                regular_acknowledged = (receipt and group.get('review_library_disposition') == 'promoted'
                    and group.get('library_id') == linked.get(draft_id) == receipt['id']
                    and (group.get('applied_at') or 0) > (group.get('review_applied_at') or 0)
                    and not self.review_set_item(receipt['id']))
                if review_transfer and (group.get('under_review') or (draft_id in receipts and
                        not regular_acknowledged)):
                    if self._plan_organizer_review(group, owner, namespace, linked, receipt, repair_only,
                                                   review_warnings if repair_only else issues):
                        if group['review_mode'] == 'create' and (not group['name'] or len(group['name']) > 250):
                            issues.append('Invalid Set name.')
                        if group['review_mode'] in ('create', 'target'):
                            self._set_details(group.get('aliases'), group.get('colors'), group.get('notes'))
                        plan.append(group)
                    continue
                acknowledged=group.get('applied_at')
                edited=group.get('updated') or group.get('created')
                # A confirmed, complete transfer cannot reapply stale metadata or
                # memberships after an independent edit in Library.
                group['already_applied']=bool(group.get('library_id') and group['library_id']==linked.get(group['id'])
                    and not group.get('applied_partial') and not group.get('purgatory_edited')
                    and type(acknowledged) in (int,float) and type(edited) in (int,float)
                    and 0 < edited <= acknowledged and math.isfinite(acknowledged))
                sid=group.get('library_id') or linked.get(draft_id)
                retired=self.data.get('retired_sets',{}).get(sid)
                if retired and retired['owner']==owner:
                    if not group['already_applied']:
                        issues.append('This Set was merged or deleted in Library. Choose a current destination for '+group['name'])
                    continue
                target=self.set_item(sid) if sid else None
                if sid and (not target or target.get('character_id')!=owner):issues.append('Destination set unavailable: '+group['name']);continue
                if group['already_applied']:
                    group['name']=target['name']
                name=target['name'] if target and group['name']==target['name'] else title_case_label(group['name'])
                if not name or (len(name)>250 and not (target and target['name']==name)):issues.append('Invalid set name.');continue
                group.update(destination_id=sid, name=name, source_members=[] if group['already_applied'] else group['members'])
                plan.append(group)
            self._plan_organizer_names(owner, [g for g in plan if not g.get('review_mode') or g['review_mode']=='create'], namespace, linked)
            solo={}
            individual_rows=[] if repair_only else draft.get('individuals',[])
            if not isinstance(individual_rows,list) or len(individual_rows)>15000:raise ValueError('Choose up to 15,000 individual images per transfer.')
            instance=self.tracking.diagnostics()['instance']
            for row in individual_rows:
                if not isinstance(row,dict):raise ValueError('Invalid individual import selection.')
                if row.get('library_instance') and row['library_instance']!=instance:raise ValueError('Individual imports belong to another library. Reconnect the original library.')
                ident=row.get('id')
                if not isinstance(ident,str) or ident in solo:raise ValueError('Invalid individual import selection.')
                options=self.organizer_options(row.get('options',{}))
                if row.get('character_id') and row['character_id']!=owner:raise ValueError('Individual imports belong to another character.')
                valid=self._validate_categories(owner,options['categories'],'image')
                if valid!=options['categories']:raise ValueError('Image categories changed. Edit the queued import before applying.')
                if options['destination']=='categories' and not valid:raise ValueError('Choose at least one category or use Main.')
                if catalog.get(ident,{}).get('media_type','image')!='image':raise ValueError('Individual imports currently accept images. Use video matching for videos.')
                solo[ident]=options
            hashes=[catalog.get(i,{}).get('sha') for i in solo]
            if len(set(hashes))!=len(hashes):raise ValueError('Select each image once for individual import; duplicate hashes have conflicting choices.')
            set_members={i for g in plan for i in g['source_members']}
            held_members={i for g in plan if g.get('review_mode') for i in g['source_members']}
            if any(solo[i]['destination'] in ('review','purgatory') for i in set_members.intersection(solo)):
                issues.append('An image is queued for both a set and Review/Purgatory. Apply these separately or choose Main for that image.')
            pending={m['sha256']:m for m in self.data.get('rapid_queue',[]) if m['character_id']==owner}
            reused_pending=set();resolutions={}
            choices=draft.get('state',{}).get('duplicate_choices',{})
            if not isinstance(choices,dict):raise ValueError('Invalid duplicate decisions.')
            library_id=hashlib.sha256(str(self.db_path.resolve()).encode()).hexdigest()
            selected=set_members|set(solo)
            for ident in sorted(selected):
                record=catalog.get(ident,{})
                if record.get('quarantine_only') or not re.fullmatch('[0-9a-f]{64}',str(record.get('sha',''))):
                    issues.append('Unresolved or invalid source: '+str(ident));continue
                choice=choices.get(record['sha'])
                if choice and choice.get('action') in ('keep','replace'):
                    target=self.media_item(choice.get('target',''))
                    if choice.get('library_id')!=library_id or choice.get('library_instance')!=instance or not target or target['character_id']!=owner or target.get('media_type')!='image':
                        issues.append('Duplicate target is unavailable or belongs to another library. Review it again.');continue
                    expected=choice.get('target_sha')
                    already=choice['action']=='replace' and target['sha256']==record['sha']
                    if target['sha256']!=expected and not already:issues.append('Duplicate target changed. Review '+Path(record['path']).name+' again.');continue
                    resolutions[ident]={**choice,'expected_sha':target['sha256']}
                    if choice['action']=='keep' or already:mapping[ident]=target['id'];continue
                    if not re.fullmatch('[0-9a-f]{32}',str(choice.get('operation',''))):raise ValueError('Invalid duplicate operation.')
                    if ident in held_members:
                        issues.append('Apply the duplicate replacement separately before holding “'+Path(record['path']).name+'” in a Set.')
                        continue
                existing=known.get(record['sha'])
                if existing:mapping[ident]=existing['id'];continue
                queued=pending.get(record['sha'])
                if queued:
                    if ident in set_members:issues.append('Finish Rapid Review for '+queued['original_name']+' before assigning it to a set.')
                    mapping[ident]=queued['id'];reused_pending.add(ident);continue
                path=Path(record.get('path',''))
                if not path.is_file() or path.is_symlink():issues.append('Missing or linked source: '+str(path));continue
                stamp=[path.stat().st_size,path.stat().st_mtime_ns]
                if ident in resolutions and stamp[0]>256*1024*1024:issues.append('Replacement images must be smaller than 256 MB.');continue
                imports.append({'id':ident,'name':path.name,'path':str(path),'sha':record['sha'],'stamp':stamp})
            for group in plan:
                if group['already_applied']:continue
                sid, name = group['destination_id'], group['name']
                if group.get('review_mode') == 'target':
                    current = set(self.set_item(sid)['media_ids'])
                    if all(mapping.get(ident) in current for ident in group['source_members']):
                        group.update(review_mode='target_noop', already_applied=True,
                                     acknowledged_members=group['source_members'], source_members=[])
                        review_warnings.append('All selected files already belong to “'+name+'”. There are no additions to review.')
                        continue
                for ident in group['source_members']:
                    if ident in claims and claims[ident]!=group['id']:issues.append('Image appears in two saved drafts: '+ident)
                    claims[ident]=group['id']
                    mid=mapping.get(ident) or resolutions.get(ident,{}).get('target')
                    others=[g['name'] for g in self.data.get('sets',[]) if mid and g['id']!=sid and mid in g.get('media_ids',[])]
                    held_others=[g['name'] for g in self.data.get('review_sets',[])
                                 if mid and (g['id']!=sid or not group.get('review_mode')) and mid in g.get('media_ids',[])]
                    if held_others or (others and group.get('review_mode')):
                        issues.append('A selected file already belongs to “'+(held_others or others)[0]+'”. Review its membership first.')
                    elif others:conflicts.append({'id':ident,'name':Path(catalog[ident]['path']).name,'from':others,'to':name})
            # Check claims before a batch can copy any files. A member the
            # operator can skip must not block the other members.
            frame_issues=[]
            skippable={row['id'] for row in conflicts}
            for group in plan:
                if group['already_applied']:continue
                for ident in group['source_members']:
                    record=catalog.get(ident,{})
                    if record.get('frame_seconds') is None:continue
                    current=known.get(record.get('sha'),{}).get('video_match_frame')
                    try:self._organizer_frame_claim(record,current)
                    except ValueError as error:
                        can_skip=ident in skippable
                        message=f"{group['name']} · {error}"
                        if can_skip:message+=' You can also skip conflicting members.'
                        frame_issues.append(dict(id=ident,set_id=group['id'],message=message,can_skip=can_skip))
                        (review_warnings if can_skip else issues).append(message)
            resolved_targets=list(mapping.values())+[v['target'] for i,v in resolutions.items() if i not in mapping]
            if len(set(resolved_targets))!=len(resolved_targets):issues.append('Multiple selected images resolve to the same library image. Keep only one of them in this import.')
            token=uuid.uuid4().hex
            sessions=getattr(self,'_organizer_sessions',{});self._organizer_sessions=sessions
            while len(sessions)>=8:sessions.pop(next(iter(sessions)))
            sessions[token]={'owner':owner,'namespace':namespace,'instance':instance,'groups':plan,'mapping':mapping,'imports':imports,'issues':issues,'conflicts':conflicts,
                'review_transfer':review_transfer, 'review_set_reconcile_only':repair_only,
                'tracking':draft.get('tracking') or {},'fingerprint':self._organizer_fingerprint(owner),'catalog':copy.deepcopy(catalog),'categories':draft.get('category_catalog',{}).get('categories',[]),'individuals':solo,'reused_pending':reused_pending,'resolutions':resolutions,'created':time.monotonic()}
            result = {'token':token,'duplicates':resolutions,'character_id':owner,'sets':[{'id':g['id'],'name':g['name'],'count':len(g['members']),'action':'unchanged' if g['already_applied'] else 'update' if g['destination_id'] else 'create'} for g in plan],
                    'imports':[{'id':i['id'],'name':i['name']} for i in imports],'existing_count':len(mapping),'conflicts':conflicts,'issues':list(dict.fromkeys(issues)),
                    'individuals':[{'id':i,'name':Path(catalog[i]['path']).name,'options':v,'status':'already_in_review' if i in reused_pending else 'existing' if i in mapping else 'new'} for i,v in solo.items()]}
            # Only the images in this transfer, never removed members, existing
            # destination extras, status-only reconciliations or videos.
            result['reference_flags'] = 1
            result['receipt_instance'] = instance
            for row, group in zip(result['sets'], plan):
                if not group['already_applied'] and group.get('review_mode') != 'reconcile':
                    row['reference_photos'] = [i for i in group['source_members']
                        if i in catalog and catalog[i].get('media_type','image') == 'image']
            if review_transfer:
                result['review_set_transfer'] = 1
                result['review_warnings'] = list(dict.fromkeys(review_warnings))
                result['review_mapping'] = {}
                result['review_dispositions'] = {}
                for row, group in zip(result['sets'], plan):
                    row['under_review'] = bool(group.get('under_review'))
                    if row['under_review'] and group.get('review_mode') == 'unchanged':
                        ident, sid = group['id'], group['destination_id']
                        disposition = self._organizer_review_disposition(sid, receipts[ident])
                        result['review_mapping'][ident] = sid
                        result['review_dispositions'][ident] = disposition
                        target = self.review_set_item(sid) if disposition == 'held' else self.set_item(sid) if disposition == 'promoted' else None
                        row['count'] = len(target['media_ids']) if target else 0
                    if group.get('review_mode') == 'reconcile':
                        row['action'] = 'reconcile'
                        target = self.set_item(group['destination_id'])
                        row['count'] = len(target['media_ids']) + sum(mapping.get(i) not in target['media_ids'] for i in group['source_members'])
                    elif group.get('review_mode') in ('promote', 'link'):
                        row['action'] = 'promote'
                        if group['review_mode'] == 'promote':
                            held = self.review_set_item(group['destination_id'])
                            row['count'] = len(held['media_ids']) + sum(mapping.get(i) not in held['media_ids'] for i in group['source_members'])
                        else:
                            row['count'] = 0
                    elif group.get('review_mode') in ('target', 'target_noop'):
                        target = self.set_item(group['destination_id'])
                        row['count'] = sum(mapping.get(i) not in target['media_ids'] for i in group['source_members'])
            if frame_issues:
                result['frame_issues']=frame_issues
                result['review_warnings']=list(dict.fromkeys(review_warnings))
                sessions[token]['frame_issue']=next((i['message'] for i in frame_issues if not i['can_skip']),None)
            return result

    def _organizer_review_disposition(self, sid, receipt):
        if receipt.get('disposition') == 'held' and self.review_set_item(sid):
            return 'held'
        if receipt.get('disposition') == 'promoted' and self.set_item(sid):
            return 'promoted'
        return 'unchanged_target'

    def _apply_organizer_review(self, group, session, category_map, transfer_at):
        owner = session['owner']
        mode = group['review_mode']
        sid = group['destination_id'] or uuid.uuid4().hex
        held = self.review_set_item(sid)
        regular = self.set_item(sid)
        previous = group.get('previous_members') or set()
        members = list(dict.fromkeys(session['mapping'][ident] for ident in group['source_members']
                                     if session['mapping'][ident] not in previous))
        if mode == 'promote':
            if regular:
                members = [mid for mid in members if mid not in regular['media_ids']]
            self._append_review_members(held, members)
            self._promote_review_set(held, held['review_revision'])
            return sid, 'promoted', True
        if mode == 'link':
            return sid, 'promoted', False
        if mode == 'target_noop':
            receipt = self.data.get('organizer_review_links', {}).get(session['namespace'], {}).get(group['id'], {})
            return sid, self._organizer_review_disposition(sid, receipt), False
        if mode == 'unchanged':
            receipt = self.data['organizer_review_links'][session['namespace']][group['id']]
            return sid, self._organizer_review_disposition(sid, receipt), False
        if mode == 'target':
            current = set(regular['media_ids'])
            members = [mid for mid in members if mid not in current]
            self._check_review_members(owner, members, sid, sid)
            if not members:
                return sid, 'unchanged_target', False
            if not held:
                held = self._new_review_additions(regular, transfer_at)
                held.update(self._set_details(group.get('aliases'), group.get('colors'), group.get('notes')))
                self.data.setdefault('review_sets', []).append(held)
            self._append_review_members(held, members)
        elif mode == 'update':
            if regular:
                members = [mid for mid in members if mid not in regular['media_ids']]
            self._check_review_members(owner, members, sid, held.get('target_set_id'))
            changed = self._append_review_members(held, members)
            return sid, 'held', changed
        elif mode == 'reconcile':
            if held:
                raise ValueError('Resolve the existing held additions before holding the whole Set.')
            self._check_review_members(owner, members, sid, sid)
            self.data['sets'].remove(regular)
            regular.update(under_review=True, review_revision=uuid.uuid4().hex, confirmed_at=transfer_at)
            self._append_review_members(regular, members)
            self.data.setdefault('review_sets', []).append(regular)
        else:
            self._check_review_members(owner, members)
            categories = self._validate_set_categories(owner, [category_map.get(c,c) for c in group.get('categories', [])])
            details = self._set_details(group.get('aliases'), group.get('colors'), group.get('notes'))
            cover = session['mapping'].get(group.get('cover_media_id'))
            if cover not in members:
                cover = None
            held = dict(id=sid, character_id=owner, kind='set', name=group['name'], media_ids=members,
                        cover_media_id=cover or next(iter(members), None),
                        cover_source='manual' if cover and group.get('cover_source') == 'manual' else 'auto',
                        categories=categories, favorite=bool(group.get('favorite')),
                        in_purgatory=bool(group.get('in_purgatory')), under_review=True, confirmed_at=transfer_at,
                        created_at=transfer_at, updated_at=organizer_set_change_iso(group) or transfer_at,
                        review_revision=uuid.uuid4().hex, **details)
            held['colors'] = set_name_colors(held['name'], held.get('colors', []))
            self.data.setdefault('review_sets', []).append(held)
        return sid, 'held', True

    def _organizer_session(self,token):
        session=getattr(self,'_organizer_sessions',{}).get(str(token))
        if not session or time.monotonic()-session['created']>24*3600:raise ValueError('Preview expired. Preview again to resume.')
        if session['issues']:
            if session.get('frame_issue'):raise ValueError(session['frame_issue'])
            raise ValueError('Resolve the preview issues first.')
        return session

    @staticmethod
    def _organizer_clip(record):
        name=str(record.get('path') or '').replace('\\','/').rsplit('/',1)[-1]
        return ' '.join(name.split())[:255] or 'Video'

    @classmethod
    def _organizer_frame_claim(cls,record,current):
        # Workbench hashes the JPEG used for analysis. Seconds alone are
        # ambiguous across decoder versions, especially with MP4 offsets.
        seconds=record.get('frame_seconds')
        if seconds is None:return
        expected=record.get('analysis_sha')
        if (record.get('media_type')!='video' or not isinstance(expected,str)
                or not re.fullmatch('[0-9a-f]{64}',expected)):
            raise ValueError(f'{cls._organizer_clip(record)} · In Workbench, open the assigned video, save the reference frame again and preview the transfer.')
        if isinstance(seconds,bool) or not isinstance(seconds,(int,float)) or not 0<=seconds<=7*86400:
            raise ValueError(f'{cls._organizer_clip(record)} · Check the saved video reference time in Workbench.')
        if current is not None:
            if (not isinstance(current,dict) or current.get('sha256')!=expected
                    or current.get('video_sha256')!=record['sha'] or current.get('seconds')!=seconds):
                saved=current.get('seconds') if isinstance(current,dict) else None
                times=f'Workbench {seconds:.6f} s'
                if type(saved) in (int,float) and 0<=saved<=7*86400:times+=f', Library {saved:.6f} s'
                raise ValueError(f'{cls._organizer_clip(record)} · A different video reference is saved in the Library. {times}. Check Loop & frame in Library or reselect the frame in Workbench.')

    def _checked_organizer_frame(self,path,record,current=None):
        self._organizer_frame_claim(record,current)
        seconds=record.get('frame_seconds')
        if seconds is None:return
        expected=record['analysis_sha']
        if current is not None:
            name=current.get('stored_rel')
            if not isinstance(name,str) or not name.startswith('thumbnails/'):
                raise ValueError('Check the saved Library frame before transferring.')
            try:
                existing=self._checkpoint_target(name)
                if not existing.is_file() or self._hash_file(existing)!=expected:
                    raise ValueError('Saved matching frame changed. Check it in the Library.')
            except OSError as exc:
                raise ValueError('Could not verify the saved Library frame.') from exc
            return
        frame=video_frame_data(path,seconds,self.root/'.video-tools',capture=True)
        if frame['seconds']!=seconds or hashlib.sha256(frame['image']).hexdigest()!=expected:
            raise ValueError(f'{self._organizer_clip(record)} · Video reference differs from the saved frame. Review the original in Workbench and preview again.')
        return frame

    def organizer_import(self,body):
        with self.lock:
            session=self._organizer_session(body.get('token'));ident=body.get('id')
            row=next((r for r in session['imports'] if r['id']==ident),None)
            if not row:raise ValueError('Image is not in this preview.')
            existing=next((m for m in self.data['media']+self.data.get('rapid_queue',[]) if m['character_id']==session['owner'] and m['sha256']==row['sha']),None)
            if existing:
                if existing.get('media_type')=='video':
                    self._checked_organizer_frame(self.root/existing['stored_rel'],session['catalog'][ident],existing.get('video_match_frame'))
                self._source_observation(existing, {'kind':'organizer'}, row['name'], session['catalog'][ident])
                self.save()
                if self.rapid_item(existing['id']):session['reused_pending'].add(ident)
                session['mapping'][ident]=existing['id']
                return {'id':existing['id'],'reused':True}
        path=Path(row['path']);temp=self.root/'.incoming'/('organizer-'+uuid.uuid4().hex+'.part');temp.parent.mkdir(exist_ok=True)
        try:
            if path.is_symlink() or not path.is_file() or [path.stat().st_size,path.stat().st_mtime_ns]!=row['stamp']:raise ValueError('Source changed. Preview again: '+row['name'])
            shutil.copyfile(path,temp)
            if self._hash_file(temp)!=row['sha']:raise ValueError('Source bytes changed. Preview again: '+row['name'])
            content_type=mimetypes.guess_type(row['name'])[0] or ''
            if not content_type.startswith(('image/','video/')):raise ValueError('Unsupported media file.')
            resolution=session.get('resolutions',{}).get(ident)
            if resolution and resolution['action']=='replace':
                with self.lock:
                    if self._organizer_fingerprint(session['owner'])!=session['fingerprint']:raise ValueError('Library changed. Preview again before replacing.')
                    self.create_checkpoint({'label':'Before import duplicate replacement'})
                    result=self.duplicate_replace(temp.read_bytes(),row['name'],resolution['target'],resolution['target_sha'],resolution['operation'],resolution['library_id'])
                    session['mapping'][ident]=result['item']['id'];resolution['expected_sha']=row['sha']
                    session['fingerprint']=self._organizer_fingerprint(session['owner'])
                    return {'id':result['item']['id'],'reused':True,'replaced':True}
            # Preflight against the verified source. Only Apply can publish a
            # reference, after membership, conflicts and current media are checked.
            if content_type.startswith('video/'):
                self._checked_organizer_frame(temp,session['catalog'][ident])
            item,reused=self._register_file(temp,row['name'],session['owner'],[],
                {'kind':'organizer','organizer_pending':True,'original_path':str(path),'origins':session['catalog'][ident].get('origins',[])},content_type)
            with self.lock:session['mapping'][ident]=item['id']
            return {'id':item['id'],'reused':reused}
        finally:temp.unlink(missing_ok=True)

    @staticmethod
    def _organizer_request_key(body, namespace, instance):
        fields = [instance, namespace, body.get('token'), body.get('conflicts','move'), body.get('old_photos',[])]
        return hashlib.sha256(TrackingJournal.encode(fields).encode()).hexdigest()

    def _transfer_media(self, owner, ids, *, allow_missing=False):
        rapid = {m['id']:m for m in self.data.get('rapid_queue',[])}
        hashes = {}
        for mid in ids:
            item = self.media_item(mid) or rapid.get(mid)
            if allow_missing and item is None:
                continue
            if not item or item['character_id'] != owner:
                return None, []
            hashes[mid] = item['sha256']
        return hashes, [mid for mid in hashes if mid in rapid]

    def _saved_transfer(self, owner, key=None):
        # Restores retain later journal events. Only pointers in this snapshot are active.
        if key:
            marker = next((row for row in reversed(self.data.get('_organizer_receipts',[]))
                           if row['owner']==owner and row['key']==key), None)
        else:
            marker = self.data.get('_organizer_latest',{}).get(owner)
        if not marker or marker['owner']!=owner or not self.character(owner):
            return None
        ident = marker['id']
        store = self.data['_tracking_store']
        kind = 'library.organizer_transfer'
        with closing(sqlite3.connect(self.tracking.path)) as db:
            if db.execute("SELECT value FROM tracking_meta WHERE key='instance'").fetchone() != (marker['instance'],):
                return None
            row = db.execute('SELECT payload FROM tracking_events WHERE id=? AND store=? AND kind=? AND entity=?',
                             (ident,store,kind,owner)).fetchone()
        # The JSON save may have committed just before a journal flush failed.
        payload = json.loads(row[0]) if row else next((e['payload'] for e in self.data.get('_tracking_pending',[])
            if e['id']==ident and e['store']==store and e['kind']==kind and e['entity']==owner), None)
        if not payload or payload.get('key') != marker['key']:
            return None
        result = payload['result']
        expected = payload['media_hashes']
        ids = result['media_ids']
        if result['owner'] != owner or result['receipt_id'] != ident or set(ids)!=expected.keys():
            return None
        # Lost-response recovery requires the complete transfer. Browsing may
        # omit a deleted file, but never accept a reused ID with different bytes.
        found, rapid = self._transfer_media(owner,ids,allow_missing=not key)
        if found is None or any(expected[mid]!=sha for mid,sha in found.items()):
            return None
        if key:
            return copy.deepcopy(result)
        if not found:
            return None
        latest = dict(owner=owner,receipt_id=ident,media_ids=list(found),rapid_ids=rapid)
        if len(found)<len(ids):
            latest['missing_count'] = len(ids)-len(found)
        return latest

    def organizer_latest(self, owner):
        with self.lock:
            latest=self._saved_transfer(owner) or dict(owner=owner,receipt_id=None,media_ids=[],rapid_ids=[])
            return dict(latest,revision=self.revision)

    def organizer_receipt(self, body):
        with self.lock:
            owner = str(body.get('character_id') or '')
            key = self._organizer_request_key(body,str(body.get('scope') or '')+':'+owner,body.get('receipt_instance'))
            return {'receipt':self._saved_transfer(owner,key)}

    @staticmethod
    def _attach_video_receipts(item, record):
        """Retain exact Workbench post evidence when Apply reuses a Library video."""
        digest = item.get('sha256')
        if (not digest or item.get('media_type') != 'video' or record.get('media_type') != 'video'
                or record.get('sha') != digest or not isinstance(record.get('origins'), list)):
            return
        source = item.get('source', {})
        if not isinstance(source, dict) or not isinstance(source.get('origins', []), list):
            return
        for origin in record['origins']:
            if (not isinstance(origin, dict) or origin.get('receipt_sha256') != digest
                    or origin.get('matched_version_sha', digest) != digest
                    or not origin.get('media_key') or not origin.get('post_id')):
                continue
            # A missing post_date stays unknown. Keep the first source, all
            # earlier observations and distinct reposts, even on repeated Apply.
            origins = item.setdefault('source', {}).setdefault('origins', [])
            if not any(isinstance(old, dict) and {'receipt_sha256': digest, **old} == origin for old in origins):
                origins.append(copy.deepcopy(origin))

    def _organizer_frame_sources(self,session,mode):
        # A stored frame can survive removal or replacement of its original.
        skipped={c['id'] for c in session['conflicts']} if mode=='skip' else set()
        catalog=session['catalog']
        selected={i for g in session['groups'] if not g['already_applied']
                  for i in g['source_members'] if i not in skipped and catalog[i].get('frame_seconds') is not None}
        sources={}
        for ident in selected:
            media=self.media_item(session['mapping'].get(ident,''))
            if (not media or media['character_id']!=session['owner'] or media.get('media_type')!='video'
                    or media['sha256']!=catalog[ident]['sha']):
                raise ValueError('Video reference source changed. Preview again.')
            self._organizer_frame_claim(catalog[ident],media.get('video_match_frame'))
            path=self._checkpoint_target(media['stored_rel'])
            try:
                if not path.is_file():raise ValueError('The original video for a reference is missing. Recover it and preview again.')
                stat=path.stat()
            except OSError as exc:
                raise ValueError('Could not check the original video for a reference.') from exc
            sources[ident]=(path,media['sha256'],media['id'],stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)
        return sources

    @TrackingJournal.action("manual")
    def organizer_apply(self,body):
        # Hash only selected originals, outside the Library lock. A completed
        # transfer already has a receipt and needs no files to retrieve it.
        with self.lock:
            preview=self._organizer_session(body.get('token'))
            sources={} if preview.get('receipt_key') else self._organizer_frame_sources(preview,body.get('conflicts','move'))
        for path,digest,*_ in sources.values():
            try:
                if self._hash_file(path)!=digest:
                    raise ValueError('The original video for a reference changed. Check the Library copy and preview again.')
            except OSError as exc:
                raise ValueError('Could not read the original video for a reference.') from exc
        with self.lock:
            session=self._organizer_session(body.get('token'))
            key = self._organizer_request_key(body,session['namespace'],session['instance'])
            if session.get('receipt_key'):
                receipt = self._saved_transfer(session['owner'], key)
                if not receipt:raise ValueError('Import choices changed or receipt unavailable. Preview again.')
                return receipt
            mode=body.get('conflicts','move')
            if mode not in ('move','skip'):raise ValueError('Choose Move or Skip.')
            if self._organizer_fingerprint(session['owner'])!=session['fingerprint']:raise ValueError('Library membership changed. Preview again before applying.')
            mapping=session['mapping'];groups=session['groups'];catalog=session['catalog'];owner=session['owner']
            pending_groups=[g for g in groups if not g['already_applied']]
            set_members={i for g in pending_groups for i in g['source_members']}
            solo=session.get('individuals',{});pending_by_id={m['id']:m for m in self.data.get('rapid_queue',[])}
            requested = body.get('old_photos', [])
            allowed = {i for g in pending_groups if g.get('review_mode') != 'reconcile'
                       for i in g['source_members'] if catalog[i].get('media_type','image') == 'image'}
            if not isinstance(requested, list) or any(not isinstance(i,str) or i not in allowed for i in requested):
                raise ValueError('Choose reference exclusions from the current Set import preview.')
            for ident in set_members|set(solo):
                media=self.media_item(mapping.get(ident,'')) or pending_by_id.get(mapping.get(ident,''))
                if not media or media['character_id']!=owner or media['sha256']!=session.get('resolutions',{}).get(ident,{}).get('expected_sha',catalog[ident]['sha']):raise ValueError('Imports are incomplete or changed. Preview again to resume.')
                if media['id'] in pending_by_id and (ident in set_members or ident not in session.get('reused_pending',set())):raise ValueError('Review queue changed. Preview again.')
            if session is not preview or sources!=self._organizer_frame_sources(session,mode):
                raise ValueError('Video reference source changed during verification. Preview again.')
            self.tracking.ingest(TrackingJournal.decode('\n'.join(TrackingJournal.encode(e) for e in session.get('tracking',{}).get('events',[])).encode()))
            checkpoint=self.create_checkpoint({'label':'Before organizer transfer'})
            before=copy.deepcopy(self.data)
            before_tracking=self._tracking_queue.copy()
            try:
                category_map={};character=self.character(owner);categories=character.setdefault('set_categories',[])
                for category in ([] if session['review_set_reconcile_only'] else session['categories']):
                    match=next((c for c in categories if c['id']==category['id'] or c['name'].casefold()==category['name'].casefold()),None)
                    if match is None:
                        match={'id':uuid.uuid4().hex,'name':title_case_label(category['name']),'created_at':now_iso()};categories.append(match)
                    category_map[category['id']]=match['id']
                skipped={c['id'] for c in session['conflicts']} if mode=='skip' else set()
                for ident in set_members - skipped:
                    item=self.media_item(mapping[ident]);seconds=catalog[ident].get('frame_seconds')
                    if item.get('media_type')!='video':continue
                    self._attach_video_receipts(item,catalog[ident])
                    if seconds is None:continue
                    if catalog[ident]['sha']!=item['sha256']:
                        raise ValueError('The selected reference belongs to another video. Preview again.')
                    frame=self._checked_organizer_frame(self.root/item['stored_rel'],catalog[ident],item.get('video_match_frame'))
                    if frame is None:continue
                    digest=hashlib.sha256(frame['image']).hexdigest();target=self.thumb_dir/(item['id']+'-match-'+digest[:16]+'.jpg')
                    target.parent.mkdir(exist_ok=True);target.write_bytes(frame['image'])
                    item['video_match_frame']={'seconds':frame['seconds'],'sha256':digest,'video_sha256':item['sha256'],'stored_rel':target.relative_to(self.root).as_posix()}
                for ident, mid in mapping.items():
                    if ident in session.get('resolutions',{}):self._tracking_queue.append(self._tracking_event('decision.import_duplicate',mid,{'source':catalog[ident],'choice':session['resolutions'][ident],'actor':'manual'}))
                    if ident in catalog:
                        self._source_observation(self.media_item(mid) or pending_by_id.get(mid), {'kind':'organizer'}, record=catalog[ident])
                if sources and sources!=self._organizer_frame_sources(session,mode):
                    raise ValueError('Video reference source changed while applying. Preview again.')
                links=self.data.setdefault('organizer_links',{}).setdefault(session['namespace'],{})
                review_mappings={};review_dispositions={};review_count=0;reconciled=0;regular_count=0
                receipts = (self.data.setdefault('organizer_review_links', {}).setdefault(session['namespace'], {})
                            if session['review_transfer'] else {})
                transfer_at=set_change_iso()
                order_groups = []
                for group in groups:
                    if group.get('review_mode'):
                        sid, disposition, changed = self._apply_organizer_review(group, session, category_map, transfer_at)
                        ident = group['id']
                        if changed:
                            target = self.review_set_item(sid) if disposition == 'held' else self.set_item(sid)
                            if target:
                                order_groups.append(target)
                        for source_id in group['source_members']:
                            if source_id not in solo:
                                self.media_item(mapping[source_id]).get('source', {}).pop('organizer_pending', None)
                        if group.get('under_review'):
                            review_mappings[ident] = sid
                            review_dispositions[ident] = disposition
                            review_count += changed
                            reconciled += group['review_mode'] == 'reconcile' and changed
                            if group['review_mode'] != 'unchanged':
                                decision = group.get('review_decision_at')
                                receipt = receipts.get(ident, {})
                                receipts[ident] = dict(id=sid, kind=group['review_kind'], disposition=disposition,
                                    members=list(dict.fromkeys(receipt.get('members', []) + group.get('acknowledged_members', [])
                                                               + group['source_members'])),
                                    decision_at=decision if type(decision) in (int, float) else receipt.get('decision_at', 0))
                        elif disposition == 'promoted':
                            links[ident] = sid
                            regular_count += changed
                            receipt = receipts[ident]
                            receipt['members'] = list(dict.fromkeys(receipt.get('members', []) + group['source_members']))
                        continue
                    if group['already_applied']:
                        continue
                    regular_count += 1
                    sid=group['destination_id'] or uuid.uuid4().hex;target=self.set_item(sid)
                    members=[mapping[i] for i in group['members'] if i not in skipped]
                    created=target is None
                    changed_at=organizer_set_change_iso(group) or transfer_at
                    if created:
                        target={'id':sid,'character_id':owner,'kind':'set','created_at':transfer_at,'updated_at':changed_at,
                                'cover_source':'auto','cover_media_id':None}
                        self.data.setdefault('sets',[]).append(target)
                    # Do not lose unrepresented library members in an older inventory.
                    removed={mapping[i] for i in group.get('removed_members',[]) if i in mapping and i not in skipped}
                    old=target.get('media_ids',[])
                    members=list(dict.fromkeys([mid for mid in old if mid not in removed]+members))
                    self._detach_set_members(owner,members,except_set_id=sid,changed_at=changed_at)
                    if group['name'] != group['requested_name']:
                        target['organizer_name_resolution'] = dict(namespace=session['namespace'], draft=group['id'],
                            requested=group['requested_name'], assigned=group['name'])
                    fields=dict(name=group['name'],media_ids=members,colors=self._set_details(colors=group.get('colors',[])).get('colors',[]),
                        in_purgatory=bool(group.get('in_purgatory',False) if created or group.get('purgatory_edited') else target.get('in_purgatory',False)),
                        favorite=bool(group.get('favorite')),categories=[category_map.get(c,c) for c in group.get('categories',[])])
                    defaults={'colors':[], 'categories':[], 'media_ids':[], 'favorite':False, 'in_purgatory':False}
                    if not created and any(target.get(key,defaults.get(key))!=value for key,value in fields.items()):
                        self._advance_set_recency(target,changed_at)
                    target.update(fields)
                    self._validate_set_categories(owner,target['categories'])
                    for mid in members:
                        item=self.media_item(mid)
                        if mid not in old:
                            item['in_review']=False;item['in_purgatory']=False;item['set_added_at']=now_iso()
                        if item.get('source',{}).get('organizer_pending'):item['source'].pop('organizer_pending',None)
                    links[group['id']]=sid
                    order_groups.append(target)
                if order_groups:
                    incoming = {mid:catalog[ident] for ident,mid in mapping.items() if ident in catalog}
                    self.original_posts.order_sets(order_groups, incoming)
                # Add-only. Clearing a Workbench checkbox must never erase an
                # earlier Library decision. Apply to reused and queued photos too.
                old_ids = (set(requested) - skipped) | {i for i,v in solo.items() if v.get('reference_old')}
                marked = 0
                for ident in old_ids:
                    mid = mapping[ident]
                    item = self.media_item(mid) or pending_by_id.get(mid)
                    if not item or item.get('media_type') != 'image':
                        raise ValueError('Reference exclusions require a photo in this transfer.')
                    if not item.get('reference_old'):
                        item.update(reference_old=True, reference_change=uuid.uuid4().hex)
                        marked += 1
                individual_results={};review_moves=[]
                for ident,options in solo.items():
                    mid=mapping[ident];item=self.media_item(mid) or pending_by_id.get(mid)
                    # An existing queue item has its own reviewed choices. Never
                    # promote it, overwrite them or create a second pending copy.
                    if mid in pending_by_id:
                        individual_results[ident]={'id':mid,'destination':'review','reused':True};continue
                    new=bool(item.get('source',{}).get('organizer_pending'))
                    destination=options['destination'];was_main=self._in_main(item)
                    dates=item.setdefault('category_added_at',{})
                    merged=list(dict.fromkeys(item.get('categories',[])+options['categories']))
                    for category in set(merged)-set(item.get('categories',[])):dates[category]=now_iso()
                    item['categories']=merged
                    for flag,label in [('favorite','favorites'),('featured','featured'),('needs_replacement','needs_replacement')]:
                        if options[flag] and not item.get(flag):item[flag]=True;dates[label]=now_iso()
                    if destination=='main':
                        item.update(in_all=True,main_explicit=True,in_review=False,in_purgatory=False)
                    elif new:
                        item.update(in_all=False,in_review=False,in_purgatory=destination=='purgatory',main_explicit=False)
                        if destination=='categories':item['in_all']=bool(self._main_categories(item))
                        if destination=='purgatory':dates['purgatory']=now_iso()
                        if destination=='review':
                            item['rapid_main']=True
                            review_moves.append(item)
                    elif destination=='categories' and self._main_categories(item) and not item.get('in_review') and not item.get('in_purgatory'):
                        item['in_all']=True
                    # Review/Purgatory only stage new imports; an existing library
                    # image keeps its placement, membership, crop and ratings.
                    item.get('source',{}).pop('organizer_pending',None)
                    self._stamp_main_entry(item,was_main)
                    individual_results[ident]={'id':mid,'destination':destination if new or destination in ('main','categories') else 'existing','reused':not new}
                if review_moves:
                    review_ids={m['id'] for m in review_moves}
                    self.data['media']=[m for m in self.data['media'] if m['id'] not in review_ids]
                    self.data.setdefault('rapid_queue',[]).extend(review_moves)
                result={'sets':regular_count,'unchanged_sets':len(groups)-regular_count-review_count,'marked_old':marked,
                        'mapping':{draft_id: sid for draft_id, sid in links.items() if draft_id not in review_mappings},
                        'individuals':individual_results,'skipped':sorted(skipped),'checkpoint':checkpoint['id']}
                if session['review_transfer']:
                    result.update(review_set_transfer=1, review_mapping=review_mappings, review_dispositions=review_dispositions,
                                  review_sets=review_count, reconciled_sets=reconciled)
                ids = [mapping[i] for g in pending_groups if g.get('review_mode')!='reconcile'
                       for i in g['source_members'] if i not in skipped]
                ids = list(dict.fromkeys(ids + [row['id'] for row in individual_results.values()]))
                hashes, rapid = self._transfer_media(owner,ids)
                if hashes is None:raise ValueError('Import destinations changed. Preview again.')
                event = self._tracking_event('library.organizer_transfer',owner,dict(schema=1,key=key,
                    namespace=session['namespace'],conflicts=mode,old_photos=requested,media_hashes=hashes,result=result))
                result.update(owner=owner,receipt_id=event['id'],media_ids=ids,rapid_ids=rapid)
                self._tracking_queue.append(event)
                marker = dict(owner=owner,id=event['id'],key=key,instance=session['instance'])
                self.data['_organizer_receipts'] = self.data.get('_organizer_receipts',[])[-7:]+[marker]
                if ids:
                    self.data.setdefault('_organizer_latest',{})[owner] = marker
                self.save()
            except Exception:
                self.data=before
                self._tracking_queue=before_tracking
                self._media_lookup=None
                raise
            session['receipt_key']=key
            return copy.deepcopy(result)

    @staticmethod
    def _checkpoint_digest(source, destination=None):
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
            if destination is not None:
                destination.write(block)
        return digest.hexdigest()

    def _checkpoint_target(self, name):
        # Validate Windows paths even when a checkpoint is verified on another OS.
        parts = PureWindowsPath(name).parts
        if (len(parts) < 2 or '/'.join(parts) != name or parts[0] not in ('media','thumbnails','replacement-originals')
                or any(p.endswith(('.', ' ')) or ':' in p for p in parts)
                or (os.path.isreserved(name) if hasattr(os.path, 'isreserved') else PureWindowsPath(name).is_reserved())):
            raise ValueError('Unsafe checkpoint path.')
        path = self.root / name
        if path.resolve() != self.root.resolve() / name or path.is_symlink():
            raise ValueError('Unsafe checkpoint media link.')
        return path

    def _checkpoint_assets(self, library, selected_only=False):
        assets, required = {}, set()
        def add(name, digest, kind, item=None, retained=False):
            if not isinstance(name, str) or not name:
                raise ValueError('Invalid checkpoint media reference.')
            if kind == 'original':
                # Duplicate Undo can promote the retained copy to the live source.
                if not name.startswith('media/'):
                    op = Path(name).stem
                    replacement = library.get('duplicate_replacements', {}).get(op, {}).get('before', {})
                    if (not re.fullmatch(r'replacement-originals/[0-9a-f]{32}(?:\.[^/]+)?', name)
                            or replacement.get('stored_rel') != name or replacement.get('sha256') != digest):
                        raise ValueError('Invalid retained original in checkpoint.')
            elif kind != 'wardrobe' and not name.startswith('thumbnails/'):
                raise ValueError('Invalid checkpoint thumbnail path.')
            if kind not in ('thumb', 'manual') and not _hash(digest):
                raise ValueError('Invalid checkpoint media digest.')
            old, role, rows = assets.setdefault(name, (digest, kind, []))
            if digest != old or kind != role:
                raise ValueError('Conflicting checkpoint media digests: ' + name)
            if item is not None:
                rows.append(item)
            if not retained:
                required.add(name)

        def frame_ref(frame, expected, retained):
            if frame:
                if frame.get('video_sha256') != expected:
                    raise ValueError('Selected video frame source changed.')
                add(frame.get('stored_rel'), frame.get('sha256'), 'frame', retained=retained)

        videos = {}
        active = library['media'] + library.get('rapid_queue', []) + self._discard_media(library)
        for group, retained in ((active, False), (self._retained_media(library), True)):
            for item in group:
                if not selected_only:
                    add(item.get('stored_rel'), item.get('sha256'), 'original', retained=retained)
                video = item.get('media_type') == 'video'
                if video:
                    videos[item['id']] = item.get('sha256')
                manual = video and not item.get('video_thumb_automatic')
                if item.get('thumb_rel') and (manual or not selected_only):
                    add(item['thumb_rel'], None, 'manual' if manual else 'thumb', item, retained)
                frame_ref(item.get('video_match_frame'), item.get('sha256'), retained)
        for entry in library.get('undo_history', []):
            if entry['kind'] == 'fields':
                for side in ('before', 'after'):
                    frame_ref(entry[side].get('video_match_frame'), videos.get(entry['media_id']), True)
        if not selected_only:
            for row in library.get('_wardrobe', {}).values():
                for photo in row.get('photos', []):
                    if photo.get('asset'):
                        digest = photo['asset']
                        add(f'media/.wardrobe/{digest}.png', digest, 'wardrobe')
        if len({name.casefold() for name in assets}) != len(assets):
            raise ValueError('Ambiguous checkpoint media paths.')
        return assets, required

    def create_checkpoint(self,body):
        import zipfile
        with self.lock:
            ident=datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
            self._tracking_flush()
            path=self.backup_dir/('checkpoint-'+ident+'.zip');files={'library.json':json.dumps(self.data,ensure_ascii=False).encode(), 'tracking.jsonl':self.tracking.export()}
            if self.battles.path.exists():files['battles.json']=self.battles.path.read_bytes()
            media=bool(body.get('include_media'));manifest={'schema':1,'id':ident,'at':now_iso(),'label':str(body.get('label','Manual checkpoint'))[:200],
                'include_media':media,'retained_media':True,'files':{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}
            temp=path.with_suffix('.tmp')
            try:
                with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as archive:
                    for name,content in files.items():archive.writestr(name,content)
                    # Automatic pre-transfer snapshots never open the originals.
                    assets, _ = self._checkpoint_assets(self.data, selected_only=not media)
                    for name, (expected, _, _) in assets.items():
                        source = self._checkpoint_target(name)
                        if not source.is_file():
                            if not media:
                                manifest.setdefault('missing_files', []).append(name)
                                continue
                            raise ValueError('Cannot checkpoint missing media: ' + name)
                        info = zipfile.ZipInfo.from_file(source, name)
                        info.compress_type = zipfile.ZIP_DEFLATED
                        with source.open('rb') as src, archive.open(info, 'w') as dst:
                            digest = self._checkpoint_digest(src, dst)
                        if expected is not None and expected != digest:
                            raise ValueError('Checkpoint media changed on disk: ' + name)
                        manifest['files'][name] = digest
                    archive.writestr('checkpoint.json',json.dumps(manifest))
                os.replace(temp,path)
            finally:temp.unlink(missing_ok=True)
            return {'id':ident,'path':str(path),'manifest':manifest}

    def checkpoint_list(self):
        import zipfile
        result=[]
        for path in sorted(self.backup_dir.glob('checkpoint-*.zip'),reverse=True):
            try:
                with zipfile.ZipFile(path) as z:entry=json.loads(z.read('checkpoint.json'))
                row={k:entry.get(k) for k in ('id','at','label','include_media')}
                if entry.get('missing_files'):row['missing_file_count']=len(entry['missing_files'])
                result.append(row)
            except (OSError,ValueError,KeyError,zipfile.BadZipFile):continue
        return {'checkpoints':result}

    def _checkpoint_plan(self, ident):
        import zipfile
        if not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[0-9a-f]{8}',str(ident)):
            raise ValueError('Invalid checkpoint.')
        path = self.backup_dir / ('checkpoint-' + ident + '.zip')
        files = {}
        metadata = {'library.json', 'battles.json', 'tracking.jsonl'}
        try:
            with path.open('rb') as raw, zipfile.ZipFile(raw) as archive:
                raw.seek(0)
                archive_sha = self._checkpoint_digest(raw)
                manifest = json.loads(archive.read('checkpoint.json'))
                entries = manifest['files']
                names = archive.namelist()
                if (manifest.get('schema') != 1 or manifest.get('id') != ident
                        or type(manifest['include_media']) is not bool or not isinstance(entries, dict)
                        or len(set(n.casefold() for n in names)) != len(names)
                        or set(names) != {*entries, 'checkpoint.json'} or 'checkpoint.json' in entries
                        or not all(_hash(digest) for digest in entries.values())):
                    raise ValueError('Invalid checkpoint manifest or archive members.')
                for name in metadata.intersection(entries):
                    content = archive.read(name)
                    if hashlib.sha256(content).hexdigest() != entries[name]:
                        raise ValueError('Checkpoint verification failed: ' + name)
                    files[name] = content
                if 'tracking.jsonl' in files:
                    TrackingJournal.decode(files['tracking.jsonl'])
                library = json.loads(files['library.json'])
                if not isinstance(library.get('media'),list) or not isinstance(library.get('characters'),list):
                    raise ValueError('Invalid library snapshot.')
                if 'battles.json' in files:
                    battles=json.loads(files['battles.json'])
                    if battles.get('version')!=1 or not isinstance(battles.get('boards'),dict):
                        raise ValueError('Invalid battle snapshot.')
                assets, required = self._checkpoint_assets(library)
                # Older full checkpoints left Undo sources on disk. Check those
                # against their records below, even when absent from the archive.
                if manifest.get('retained_media'):
                    required = assets.keys()
                if manifest['include_media'] and not required <= entries.keys():
                    raise ValueError('Media missing from full checkpoint.')
                for name in entries.keys() - metadata:
                    if name not in assets or (not manifest['include_media'] and assets[name][1] not in ('frame', 'manual')):
                        raise ValueError('Unexpected checkpoint member: ' + name)
                    expected = assets[name][0]
                    if expected is not None and entries[name] != expected:
                        raise ValueError('Checkpoint digest differs from library: ' + name)
                    with archive.open(name) as member:
                        if self._checkpoint_digest(member) != entries[name]:
                            raise ValueError('Checkpoint verification failed: ' + name)
        except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, EOFError) as error:
            raise ValueError('Invalid checkpoint or missing archive member.') from error

        missing, changed, install = [], [], {}
        # A thumbnail filename is tied to the media ID, which survives a
        # replacement. Never pair newer pixels with the restored original.
        current = {m.get('thumb_rel'):m for group in (self.data['media'], self.data.get('rapid_queue', []),
                                                    self._retained_media(self.data))
                   for m in group if m.get('thumb_rel')}
        for name, (expected, kind, rows) in assets.items():
            target = self._checkpoint_target(name)
            source = name
            archived = entries.get(name)
            if kind in ('thumb', 'manual'):
                if not archived:
                    if kind == 'manual' and manifest.get('retained_media') and not target.is_file():
                        missing.append(name)
                        continue
                    prior = current.get(name, {})
                    for item in rows:
                        if not target.is_file() or any(prior.get(k) != item.get(k) for k in
                                                       ('sha256', 'video_thumb_seconds', 'video_thumb_automatic')):
                            item['thumb_rel'] = None
                    continue
                if target.is_file():
                    if self._hash_file(target) == archived:
                        continue
                    name = 'thumbnails/restored-' + archived + target.suffix
                    target = self._checkpoint_target(name)
                    for item in rows:
                        item['thumb_rel'] = name
            if target.exists():
                if not target.is_file() or self._hash_file(target) != (expected or archived):
                    changed.append(name)
            elif not target.parent.is_dir() and any(parent.is_file() for parent in target.parents):
                changed.append(name)
            elif not archived:
                missing.append(name)
            else:
                install[target] = (source, archived)
        token = hashlib.sha256((archive_sha + self.revision).encode())
        if self.battles.path.exists():
            token.update(self._hash_file(self.battles.path).encode())
        count = lambda data: {k:len(data.get(k, [])) for k in ('media','sets','characters')}
        preview = {'id':ident, 'token':token.hexdigest(), 'archive_sha256':archive_sha, 'restore_protocol':1,
                   'current':count(self.data), 'restore':count(library),
                   'missing_media':missing, 'changed_media':changed,
                   'includes_battles':'battles.json' in files, 'include_media':manifest['include_media']}
        return preview, path, files, library, install

    @staticmethod
    def _restore_event_id(operation):
        if not isinstance(operation, str) or not re.fullmatch('[0-9a-f]{32}', operation):
            raise ValueError('Invalid project restore operation.')
        return uuid.uuid5(uuid.NAMESPACE_URL, 'workbench-restore/' + operation).hex

    def _restore_state(self):
        # Omit the outbox itself, which carries this fingerprint.
        state = {key:value for key,value in self.data.items() if key != '_tracking_pending'}
        return hashlib.sha256(TrackingJournal.encode(state).encode()).hexdigest()

    def _restore_status(self, operation):
        import sqlite3
        event_id = self._restore_event_id(operation)
        for event in self.data.get('_tracking_pending', ()):
            if event['id'] != event_id:
                continue
            payload = event['payload']
            battles = self._hash_file(self.battles.path) if self.battles.path.exists() else None
            if (event['kind'] == 'checkpoint.restore' and payload.get('operation') == operation
                    and payload.get('state') == self._restore_state() and payload.get('battles') == battles):
                return 'applied'
            return 'superseded'
        # A later edit replaces the outbox. Its predecessor was flushed to the
        # durable journal first. Never roll that edit back for a lost response.
        with closing(sqlite3.connect(self.tracking.path)) as db:
            seen = db.execute('SELECT 1 FROM tracking_events WHERE id=?', (event_id,)).fetchone()
        return 'superseded' if seen else 'absent'

    def _require_rollback_media(self, install):
        # The previous state must be recoverable if the other application fails.
        # A full restore may itself supply an absent file with the right digest.
        assets, _ = self._checkpoint_assets(self.data)
        for name, (expected, kind, _) in assets.items():
            if kind == 'thumb':
                continue
            path = self._checkpoint_target(name)
            if path in install and expected and install[path][1] == expected:
                continue
            if not path.is_file() or (expected and self._hash_file(path) != expected):
                raise ValueError('Cannot safely roll back this project restore. Recover the current file first: ' + name)

    def checkpoint_preview(self,body):
        with self.lock:
            preview = self._checkpoint_plan(body.get('id'))[0]
            if 'probe_operation' in body:
                preview['restore_status'] = self._restore_status(body['probe_operation'])
            return preview

    def checkpoint_restore(self,body):
        import zipfile
        with self.lock:
            preview, path, files, library, install = self._checkpoint_plan(body.get('id'))
            if preview['token']!=body.get('token'):raise ValueError('State changed. Preview restore again.')
            if preview['missing_media']:raise ValueError('Required media is missing. Restore those files first.')
            if preview['changed_media']:raise ValueError('A media file differs from the checkpoint: ' + preview['changed_media'][0])
            operation = body.get('restore_operation')
            if 'restore_operation' in body:
                if self._restore_status(operation) != 'absent':
                    raise ValueError('Project restore already applied. Preview again.')
                self._require_rollback_media(install)
            rollback=self.create_checkpoint({'label':'Before checkpoint restore'})
            journal=self.root/'.restore-pending';journal.mkdir(exist_ok=False)
            try:
                for current in (self.db_path, self.battles.path):
                    if current.exists():
                        shutil.copyfile(current, journal/current.name)
                targets = [p.relative_to(self.root).as_posix() for p in install]
                (journal/'targets.json').write_text(json.dumps(targets), encoding='utf-8')
                (journal/'ready').write_text('1')
                with zipfile.ZipFile(path) as archive:
                    for index, (target, (name, digest)) in enumerate(install.items()):
                        staged = journal/str(index)
                        with archive.open(name) as src, staged.open('xb') as dst:
                            if self._checkpoint_digest(src, dst) != digest:
                                raise ValueError('Media checkpoint verification failed.')
                        target.parent.mkdir(parents=True, exist_ok=True)
                        self._checkpoint_target(targets[index])
                        # Rename is create-only on Windows. Keep the staged file's
                        # identity so rollback never removes an unrelated arrival.
                        stat = staged.stat()
                        (journal/f'{index}.id').write_text(json.dumps([stat.st_dev, stat.st_ino, digest]))
                        if os.name == 'nt':
                            os.rename(staged, target)
                        else:
                            os.link(staged, target)
                self._tracking_flush()
                restored_events=TrackingJournal.decode(files['tracking.jsonl']) if 'tracking.jsonl' in files else []
                self.tracking.ingest(restored_events)
                # Legacy Set dates must use the restored checkpoint's timeline.
                # The durable journal retains later activity after a restore.
                library.setdefault('_set_recency_restore_event',restored_events[-1]['id'] if restored_events else '')
                library['_tracking_store']=self.data['_tracking_store']
                self._apply_library_defaults(library)
                self.data=library
                self._recover_set_discards()
                self._refresh_set_metadata()
                library['_tracking_pending']=self._tracking_changes()
                library['_tracking_batch']=uuid.uuid4().hex
                event = self._tracking_event('checkpoint.restore',body['id'],{'actor':'manual','checkpoint':body['id']})
                if operation:
                    event['id'] = self._restore_event_id(operation)
                    event['payload'].update(operation=operation, state=self._restore_state(),
                        battles=hashlib.sha256(files['battles.json']).hexdigest() if 'battles.json' in files else None)
                library['_tracking_pending'].append(event)
                self._write_atomic(library)
                if 'battles.json' in files:
                    temp = journal/'next-battles.json'
                    temp.write_bytes(files['battles.json'])
                    os.replace(temp, self.battles.path)
                else:self.battles.path.unlink(missing_ok=True)
                self.data=library;self._saved_data=copy.deepcopy(library);self._encoded_media=None;self._media_lookup=None;self.battles.data=None;self.revision=uuid.uuid4().hex
                self._organizer_sessions={}
                self._thumbnail_revisions.clear()
                self._legacy_set_dates=None
                # Once committed, interrupted cleanup must not trigger another rollback.
                (journal/'ready').unlink()
                self._thumbnail_generation += 1
            except Exception:
                self._recover_restore()
                self._encoded_media = self._media_lookup = None
                self.data = self._load()
                self._saved_data = copy.deepcopy(self.data)
                self.battles.data = None
                raise
            shutil.rmtree(journal, ignore_errors=True)
            self._tracking_queue=[]
            self._saved_positions={m['id']:i for i,m in enumerate(self.data['media'])}
            # Replay happens only after both application files committed.
            try:self._tracking_flush()
            except Exception as error:self.recent_errors.append({'operation':'tracking_replay','error':str(error),'at':now_iso()})
            result = {'restored':body['id'],'rollback':rollback['id']}
            if operation:
                result['restore_operation'] = operation
            return result

    def _recover_restore(self):
        journal=self.root/'.restore-pending'
        if not journal.exists():return
        if (journal/'ready').exists():
            for name in ('library.json','battles.json'):
                source=journal/name;target=self.root/name
                if source.exists():shutil.copyfile(source,target)
                else:target.unlink(missing_ok=True)
            targets = journal/'targets.json'
            if targets.exists():
                for index, name in enumerate(json.loads(targets.read_text(encoding='utf-8'))):
                    identity = journal/f'{index}.id'
                    if not identity.is_file():
                        continue
                    target = self._checkpoint_target(name)
                    if target.is_file():
                        device, inode, digest = json.loads(identity.read_text())
                        stat = target.stat()
                        if (inode and (stat.st_dev, stat.st_ino) == (device, inode)
                                and self._hash_file(target) == digest):
                            target.unlink()
            (journal/'ready').unlink()
        shutil.rmtree(journal)


    def manual_backup(self) -> Path:
        with self.lock:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            dst = self.backup_dir / f"library-manual-{stamp}.json"
            self._tracking_flush()
            dst.with_suffix('.tracking.jsonl').write_bytes(self.tracking.export())
            shutil.copy2(self.db_path, dst)
            return dst

    def rapid_item(self, ident):
        return next((m for m in self.data.get('rapid_queue', []) if m['id'] == ident), None)

    def rapid_queue(self, owner):
        with self.lock:
            if not self.character(owner):
                raise ValueError('Choose a character first.')
            return copy.deepcopy({'items': [m for m in self.data.get('rapid_queue', []) if m['character_id'] == owner],
                                  'state': self.data.get('rapid_states', {}).get(owner, {})})

    def rapid_state(self, body):
        owner = str(body.get('character_id', ''))
        with self.lock:
            if not self.character(owner):
                raise ValueError('Choose a character first.')
            choices = body.get('choices', {})
            if not isinstance(choices, dict):
                raise ValueError('Invalid queue choices.')
            pending = {m['id']: m for m in self.data.get('rapid_queue', []) if m['character_id'] == owner}
            updates = []
            for ident, values in choices.items():
                if ident in pending:
                    updated = copy.deepcopy(pending[ident])
                    self._rapid_choices(updated, values)
                    updates.append((pending[ident], updated))
            states = self.data.setdefault('rapid_states', {})
            current = str(body.get('current_id', ''))
            selected = body.get('selected_ids', [])
            if not isinstance(selected, list):
                raise ValueError('Invalid queue selection.')
            scroll = float(body.get('scroll_top', 0))
            if not math.isfinite(scroll):
                raise ValueError('Invalid queue position.')
            for item, updated in updates:
                item.update(updated)
            states[owner] = {'current_id': current, 'selected_ids': [mid for mid in selected if isinstance(mid, str) and mid in pending],
                             'known_ids': list(pending), 'scroll_top': max(0, min(10000000, scroll))}
            self.save()
            return {'ok': True}

    def _rapid_choices(self, item, values):
        if not isinstance(values, dict):
            raise ValueError('Invalid queue choices.')
        if 'categories' in values:
            item['categories'] = self._validate_categories(item['character_id'], values['categories'], item['media_type'])
        for key in ('favorite', 'featured', 'needs_replacement', 'in_review', 'rapid_main', 'rapid_edited'):
            if key in values:
                if type(values[key]) is not bool:
                    raise ValueError('Invalid queue flag.')
                item[key] = values[key]
        for key in ('crop_top', 'crop_bottom'):
            if key in values:
                value = float(values[key])
                if not math.isfinite(value) or not 0 <= value < .95:
                    raise ValueError('Invalid crop.')
                item[key] = value
        if item.get('crop_top', 0) + item.get('crop_bottom', 0) >= .95:
            raise ValueError('Crop removes too much of the image.')

    @TrackingJournal.action('manual')
    def assign_review_files(self, body):
        """Commit saved Library choices and membership once, under the same revision guard."""
        owner, sid = body.get('character_id'), body.get('set_id')
        held, rows = body.get('under_review'), body.get('files')
        required = {'id','sha256','categories','favorite','featured','needs_replacement','rapid_main','rapid_edited','in_review'}
        if (type(held) is not bool or not isinstance(rows, list) or not rows
                or (sid is not None and (not isinstance(sid, str) or not sid))
                or not all(isinstance(r, dict) and set(r) == required and isinstance(r['id'], str) for r in rows)):
            raise ValueError('Choose saved files for this Set.')
        ids = [r['id'] for r in rows]
        with self.lock:
            if body.get('revision') != self.revision:
                raise ValueError('The Library changed. Reopen the Set picker before saving.')
            if len(set(ids)) != len(ids) or self._validate_set_media(owner, ids) != ids:
                raise ValueError('Check the selected files.')
            target = self.set_item(sid) if sid else None
            if sid is not None and (not target or target['character_id'] != owner):
                raise ValueError('Choose an existing Set for this character.')
            additions = set(ids) - set(target['media_ids'] if target else [])
            if held:
                # As in hold_set_additions, a repeat selection may include this same hold.
                self._check_review_members(owner, additions, sid, sid)
            else:
                self._check_regular_additions(owner, additions)
            for row in rows:
                media = self.media_item(row['id'])
                if not row.get('sha256') or row['sha256'] != media.get('sha256'):
                    raise ValueError('A selected file changed. Reopen Review.')
                checked = {'character_id':owner, 'media_type':media['media_type']}
                if not isinstance(row['categories'], list) or not all(isinstance(c,str) for c in row['categories']):
                    raise ValueError('Choose valid categories.')
                self._rapid_choices(checked, row)
                if checked['categories'] != row['categories']:
                    raise ValueError('A category changed. Reopen Review.')

            # Keep the existing field Undo entries, but publish none until the Set save succeeds.
            before = copy.deepcopy(self.data)
            self._review_fields = []
            try:
                for row in rows:
                    if held and not row.get('rapid_edited'):
                        continue
                    mid = row['id']
                    explicit = True if row.get('rapid_main') else None
                    item = self.set_categories(mid, row['categories'], explicit, explicit)
                    self.set_favorite(mid, row['favorite'])
                    self.set_featured(mid, row['featured'])
                    if item['media_type'] == 'image':
                        self.set_needs_replacement(mid, row['needs_replacement'])
                    if held and row.get('in_review'):
                        self.set_review(mid, True)
                    elif not held and (item.get('in_review') or item.get('in_purgatory')):
                        self.clear_holding(mid)
                        self.set_categories(mid, row['categories'], explicit, explicit)
                history = self.data.get('undo_history', []) + self._review_fields
                if self._review_fields:
                    self.data['undo_history'] = history[-20:]
                if not target:
                    group = self.create_set(owner, body.get('name',''), ids, colors=body.get('colors'),
                                            under_review=held, review_id=body.get('review_id'))
                elif held:
                    group = self.hold_set_additions(sid, ids)
                    # An unchanged hold skips its save. Commit any explicit field edits once.
                    if self._review_fields and self.revision == body['revision']:
                        self.save()
                else:
                    group = self.update_set(sid, add_media_ids=ids)
            except Exception:
                self.data = before
                self._media_lookup = None
                raise
            finally:
                del self._review_fields
            self._purge_undo_files(history[:-20])
            return {'set_id':group['id']}

    @TrackingJournal.action('manual')
    def resolve_rapid(self, body):
        owner, action = str(body.get('character_id', '')), body.get('action')
        ids = body.get('media_ids', [])
        if action not in ('save', 'main', 'purgatory', 'review', 'set', 'new_set', 'new_review_set', 'review_set_add', 'discard') or not isinstance(ids, list) or not ids or any(not isinstance(mid, str) for mid in ids):
            raise ValueError('Choose queue files and an action.')
        ids = list(dict.fromkeys(ids))
        with self.lock:
            items = [self.rapid_item(mid) for mid in ids]
            if any(not m or m['character_id'] != owner for m in items):
                raise ValueError('The queue changed in another window. Resume it again before continuing.')
            group = self.set_item(str(body.get('set_id', ''))) if action == 'set' else None
            if action == 'set' and (not group or group['character_id'] != owner):
                raise ValueError('Choose a Set for this character.')
            if action == 'review_set_add':
                target_id = str(body.get('set_id', ''))
                group = self.review_set_item(target_id) or self.set_item(target_id)
                if not group or group['character_id'] != owner:
                    raise ValueError('Choose a Set for this character.')
            name = str(body.get('name', '')).strip()
            if action in ('new_set', 'new_review_set') and not name:
                raise ValueError('Enter a Set name.')
            before = copy.deepcopy(self.data)
            promoted, duplicates = [], []
            try:
                for item in items:
                    self._rapid_choices(item, body.get('choices', {}).get(item['id'], {}))
                    if action == 'discard':
                        continue
                    if not (self.root / item['stored_rel']).is_file():
                        raise ValueError('A queued original is unavailable. The queue was kept.')
                    existing = next((m for m in self.data['media'] if m['character_id'] == owner and m.get('sha256') == item.get('sha256')), None)
                    if existing:
                        duplicates.append(item['id'])
                        continue  # Never change a previously imported image through a duplicate queue copy.
                    item['in_review'] = action == 'review' or (action in ('save', 'new_review_set', 'review_set_add') and item.get('in_review', False))
                    item['in_purgatory'] = action == 'purgatory'
                    item['main_explicit'] = action != 'purgatory' and (action == 'main' or bool(item.get('rapid_main')) or (action == 'save' and not item.get('categories') and not item['in_review']))
                    main = not item['in_review'] and not item['in_purgatory'] and (item['main_explicit'] or self._main_categories(item))
                    item['in_all'] = main and item['media_type'] != 'video'
                    item['in_videos'] = main and item['media_type'] == 'video'
                    if main:
                        item['main_added_at'] = now_iso()
                    item['category_added_at'] = {key:now_iso() for key in item.get('categories',[])}
                    if item['in_review']:item['category_added_at']['review']=now_iso()
                    if item['in_purgatory']:item['category_added_at']['purgatory']=now_iso()
                    self.data['media'].append(item)
                    promoted.append(item['id'])
                # Remove pending references before any Set helper persists the transaction.
                self.data['rapid_queue'] = [m for m in self.data.get('rapid_queue', []) if m['id'] not in ids]
                if action in ('new_set', 'new_review_set') and promoted:
                    group = self.create_set(owner, name, promoted, preserve_placement=True, colors=body.get("colors"),
                                            aliases=body.get("aliases"), notes=body.get("notes"),
                                            under_review=action == 'new_review_set', review_id=body.get('review_id'))
                elif action == 'review_set_add' and promoted:
                    group = self.hold_set_additions(group['id'], promoted)
                elif action == 'set' and promoted:
                    self.update_set(group['id'], add_media_ids=promoted, preserve_placement=True)
                else:
                    self.save()
            except Exception:
                self.data = before
                self._media_lookup = None
                raise
            # Only private pending copies are removed; source-folder files are never touched.
            for item in items:
                if item['id'] not in promoted:
                    for key in ('stored_rel', 'thumb_rel'):
                        if item.get(key):
                            try:
                                (self.root / item[key]).unlink(missing_ok=True)
                            except OSError:
                                pass
            return {'ok': True, 'resolved_ids': ids, 'saved_ids': promoted, 'duplicate_ids': duplicates,
                    'set': copy.deepcopy(group) if group else None}

    def reorder_categories(self, owner, media_type, ids):
        with self.lock:
            character = self.character(owner)
            if not character or media_type not in ('image', 'video') or not isinstance(ids, list):
                raise ValueError('Invalid category order.')
            cats = character.get('categories', [])
            selected = {c['id']: c for c in cats if c.get('media_type', 'image') == media_type}
            if len(ids) != len(selected) or set(ids) != set(selected):
                raise ValueError('Categories changed. Reopen the editor before ordering them.')
            ordered = iter(selected[ident] for ident in ids)
            character['categories'] = [next(ordered) if c['id'] in selected else c for c in cats]
            self.save()
            return copy.deepcopy(character)

    def reorder_set(self, ident, ids):
        with self.lock:
            group = self.set_item(ident)
            if not group or not isinstance(ids, list) or len(ids) != len(set(ids)) or set(ids) != set(group.get('media_ids', [])):
                raise ValueError('Set contents changed. Reopen the Set before ordering its images.')
            if ids == group.get('media_ids', []) and group.get('manual_order'):
                return copy.deepcopy(group)
            group['media_ids'] = ids
            group['manual_order'] = True
            self._advance_set_recency(group,set_change_iso())
            self.save()
            return copy.deepcopy(group)

    @TrackingJournal.action('manual')
    def set_evolution(self, set_id, body):
        """Commit a versioned, manually ordered selection without reassigning any media."""
        with self.lock:
            group = self.set_item(set_id)
            if not group or group.get('kind', 'set') != 'set':
                raise ValueError('Choose a library Set.')
            if not isinstance(body, dict) or 'expected' not in body or 'evolution' not in body:
                raise ValueError('Reopen the evolution editor before saving.')
            previous = group.get('after_hours_evolution')
            value = body['evolution']
            if isinstance(previous, dict) and type(previous.get('version')) is int and previous['version'] > 1:
                raise ValueError('Update the Library to edit this evolution format.')
            if value is not None:
                if not isinstance(value, dict) or set(value) != {'version', 'status', 'media_ids'}:
                    raise ValueError('Invalid evolution record.')
                media = {m['id']: m for m in self.data['media']}
                problem = self._evolution_problem(group, value, media)
                if problem:
                    raise ValueError(problem)
                if value['status'] == 'ready':
                    self._require_set_originals(value['media_ids'], media)
            if previous == value:
                return copy.deepcopy(group)
            if body['expected'] != previous:
                raise ValueError('This evolution changed in another window. Reopen the editor to see the latest sequence.')
            if value is None:
                group.pop('after_hours_evolution', None)
            else:
                group['after_hours_evolution'] = copy.deepcopy(value)
            self._advance_set_recency(group,set_change_iso())
            self.save()
            return copy.deepcopy(group)

    def _require_unused_card_photos(self, group, kind, slot, media_ids):
        for other in self.data.get('sets', []):
            trios = other.get('after_hours_trios', {})
            for card_kind, recipes in [('duo', set_duo_recipes(other)),
                                       ('trio', trios.items() if isinstance(trios, dict) else ())]:
                for key, recipe in recipes:
                    if other['id'] == group['id'] and (card_kind, key) == (kind, slot):
                        continue
                    if isinstance(recipe, dict) and isinstance(recipe.get('media_ids'), list) and any(
                            mid in recipe['media_ids'] for mid in media_ids):
                        raise ValueError('A selected photo already belongs to another Duo or Trio.')

    @TrackingJournal.action('manual')
    def set_trio(self, set_id, slot, body):
        with self.lock:
            group = self.set_item(set_id)
            if not group or group.get('kind', 'set') != 'set':
                raise ValueError('Choose a library Set.')
            if not re.fullmatch(r'[0-9a-f]{32}', slot) or not isinstance(body, dict) or not {'expected','trio'} <= body.keys():
                raise ValueError('Reopen the Trio editor before saving.')
            recipes = group.get('after_hours_trios', {})
            if not isinstance(recipes, dict):
                raise ValueError('Unsupported Trio collection.')
            previous = recipes.get(slot)
            if previous is not None and (not isinstance(previous, dict) or type(previous.get('version')) is not int or previous['version'] != 1):
                raise ValueError('Update the Library to edit this Trio.')
            trio = body['trio']
            if trio is not None:
                if not valid_trio_recipe(trio):
                    raise ValueError('Enter a name and three distinct Set photos with valid crops.')
                trio = {k:v for k,v in trio.items() if k != 'card_number'}
                # Retain historical metadata for older readers without using it for display.
                if previous and 'card_number' in previous:
                    trio['card_number'] = previous['card_number']
                ids = trio['media_ids']
                if group.get('in_purgatory'):
                    raise ValueError('Restore this Set before saving a Trio.')
                media = {mid:self.media_item(mid) for mid in ids}
                problem = self._set_photo_problem(group, ids, media)
                if problem:
                    raise ValueError(problem)
                self._require_unused_card_photos(group, 'trio', slot, ids)
                self._require_set_originals(ids, media)
            if previous == trio:
                return copy.deepcopy(group)
            if previous != body['expected']:
                raise ValueError('This Trio changed. Reopen it before saving.')
            if trio is None:
                recipes.pop(slot, None)
            else:
                recipes[slot] = copy.deepcopy(trio)
            if recipes:
                group['after_hours_trios'] = recipes
            else:
                group.pop('after_hours_trios', None)
            self._advance_set_recency(group,set_change_iso())
            revision = self.revision
            self.save(media_ids=[])
            if body.get('partial') and trio:
                return self._library_patch(revision, [group], ids)
            return copy.deepcopy(group)

    @TrackingJournal.action('manual')
    def set_duo(self, set_id, body, slot=None):
        """Keep the two side identities on the Set, including if a member later moves."""
        with self.lock:
            group = self.set_item(set_id)
            if not group or group.get('kind', 'set') != 'set':
                raise ValueError('Choose a library Set.')
            if not isinstance(body, dict) or 'expected' not in body or 'duo' not in body:
                raise ValueError('Reopen the Duo editor before saving.')
            extra = group.get('after_hours_duos', {})
            if not isinstance(extra, dict):
                raise ValueError('Update the Library to edit this Duo collection.')
            if slot is not None and not re.fullmatch(r'[0-9a-f]{32}', slot):
                raise ValueError('Invalid Duo identifier.')
            previous = extra.get(slot) if slot is not None else group.get('after_hours_duo')
            if previous is not None and (not isinstance(previous, dict)
                    or type(previous.get('version')) is not int or previous['version'] != 1):
                raise ValueError('Update the Library to edit this Duo format.')
            duo = body['duo']
            if duo is not None:
                if (not isinstance(duo, dict) or set(duo) != {'version', 'media_ids'}
                        or type(duo.get('version')) is not int or duo['version'] != 1):
                    raise ValueError('Unsupported Duo format.')
                ids = duo['media_ids']
                if (not isinstance(ids, list) or len(ids) != 2
                        or any(not isinstance(mid, str) or not mid for mid in ids) or ids[0] == ids[1]):
                    raise ValueError('Choose two distinct photos for the front and back.')
                if group.get('in_purgatory'):
                    raise ValueError('Restore this Set from Purgatory before saving its Duo.')
                media = {mid:self.media_item(mid) for mid in ids}
                problem = self._set_photo_problem(group, ids, media)
                if problem:
                    raise ValueError(problem)
                self._require_set_originals(ids, media)
                self._require_unused_card_photos(group, 'duo', slot, ids)
            if previous == duo:
                return copy.deepcopy(group)
            if previous != body['expected']:
                raise ValueError('The saved Duo changed. Reopen the editor to see the current sides.')
            if slot is not None:
                if duo is None:
                    extra.pop(slot, None)
                else:
                    extra[slot] = copy.deepcopy(duo)
                if extra:
                    group['after_hours_duos'] = extra
                else:
                    group.pop('after_hours_duos', None)
            elif duo is None:
                group.pop('after_hours_duo', None)
            else:
                group['after_hours_duo'] = copy.deepcopy(duo)
            self._advance_set_recency(group,set_change_iso())
            revision = self.revision
            self.save(media_ids=[])
            if body.get('partial') and duo:
                return self._library_patch(revision, [group], ids)
            return copy.deepcopy(group)

    @staticmethod
    def _set_details(aliases=None, colors=None, notes=None):
        result = {}
        for key, value in (('aliases', aliases), ('colors', colors)):
            if value is not None:
                if not isinstance(value, list) or len(value) > 50 or any(not isinstance(v, str) or len(v) > 150 for v in value):
                    raise ValueError('Invalid Set ' + key)
                result[key] = list(dict.fromkeys(title_case_label(v) if key == 'colors' else v.strip() for v in value if v.strip()))
        if notes is not None:
            if not isinstance(notes, str) or len(notes) > 5000:
                raise ValueError('Set notes must be at most 5000 characters.')
            result['notes'] = notes.strip()
        return result

    def missing_file_records(self):
        with self.lock:
            owners={c['id']:c['name'] for c in self.data['characters']}
            records=[]
            for m in self.data['media']+self.data.get('rapid_queue',[]):
                rel=m.get('stored_rel','')
                path=self.root/rel
                if not rel or not path.resolve().is_relative_to(self.root.resolve()):
                    path=Path('')
                records.append({'id':m['id'],'name':m.get('original_name',m['id']),
                    'collection':owners.get(m.get('character_id'),'Pending import'),
                    'path':str(path),'sha256':m.get('sha256',''),'bytes':m.get('file_bytes')})
            return records

    def _wardrobe_file(self, name):
        # File names are internal constants or a validated digest. Never accept a client path.
        folder = self.root / 'media' / '.wardrobe'
        path = folder / name
        if folder.resolve() != self.root.resolve() / 'media' / '.wardrobe' or path.resolve() != folder.resolve() / name:
            raise ValueError('Invalid Wardrobe folder')
        return path

    def wardrobe_asset(self, digest):
        with self.lock:
            if not any(photo.get('asset') == digest for row in self.data.get('_wardrobe', {}).values()
                       for photo in row.get('photos', [])):
                raise ValueError('Unknown Wardrobe reference')
        path = self._wardrobe_file(digest + '.png')
        if not path.is_file() or self._hash_file(path) != digest:
            raise ValueError('Wardrobe reference missing or changed')
        return path

    @staticmethod
    def _wardrobe_text(values):
        fields = {'title':120, 'kind':40, 'quick':1600, 'standard':1600, 'detail':1600, 'notes':4000}
        result = {}
        for key, limit in fields.items():
            value = values.get(key, '')
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError('Check the length of ' + key)
            result[key] = value.strip()
        if not result['title'] or not result['kind']:
            raise ValueError('Choose an outfit name and type.')
        colors = values.get('colors', [])
        if not isinstance(colors, list) or len(colors)>20 or any(not isinstance(c,str) or not 0<len(c)<=30 for c in colors):
            raise ValueError('Invalid colors')
        result['colors'] = list(dict.fromkeys(colors))
        result['status'] = values.get('status', '')
        result['favorite'] = values.get('favorite', False)
        if result['status'] not in ('', 'planned', 'used') or type(result['favorite']) is not bool:
            raise ValueError('Invalid Wardrobe status')
        return result

    @staticmethod
    def _outfit_suggestion(item, name):
        """Turn only supported clothing observations into a short editable sentence."""
        kind = item.get('type')
        color = item['colors'].get('main')
        for word in (kind, color):
            if word is not None and (not isinstance(word, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z -]{0,29}", word)):
                raise ValueError('Invalid clothing label.')
        details = item.get('details', [])
        notes = item.get('holds', [])
        if any(not isinstance(lines, list) or len(lines) > 24 or any(
                not isinstance(line, str) or len(line) > 180 for line in lines) for lines in (details, notes)):
            raise ValueError('Invalid outfit notes.')
        if not (kind or color or 'Continuous fabric through the waist.' in details or 'Separate upper and lower fabric.' in details):
            return None
        phrase = ' '.join(w for w in (color, kind or 'outfit') if w).lower()
        article = '' if phrase.endswith(('lingerie', 'swimwear', 'shorts', 'jeans', 'pants')) else (
            'an ' if phrase[0] in 'aeiou' else 'a ')
        text = f'{name} wears {article}{phrase}.'
        if 'Continuous fabric through the waist.' in details:
            text = text[:-1] + ' with continuous fabric through the waist.'
        if 'Separate upper and lower fabric.' in details and kind not in ('bikini', 'lingerie'):
            text = text[:-1] + ' with separate upper and lower sections.'
        if 'Light neutral fabric.' in details and not color:
            text = text[:-1] + ' in a light neutral shade.'
        if 'Mixed warm tones with brown.' in details and not color:
            text = text[:-1] + ' in warm shades including brown.'
        return {'kind':(kind or 'Outfit').capitalize(), 'colors':[color.title()] if color else [],
                'standard':text, 'notes':notes, 'details':details}

    def _wardrobe_reference(self, source):
        """Resolve a report link only against current managed Library originals."""
        owner, sid, mid = source['owner'], source['sid'], source['mid']
        group, media = self.set_item(sid), self.media_item(mid)
        if (not group or group.get('kind','set') != 'set' or group.get('in_purgatory')
                or group.get('under_review') or group['character_id'] != owner
                or mid not in group['media_ids'] or not media or media['character_id'] != owner
                or media.get('sha256') != source['sha'] or media.get('media_type') != 'image'
                or (media.get('source') or {}).get('organizer_pending')
                or any(media.get(k) for k in ('in_review', 'in_purgatory', 'flagged_for_removal',
                                              'reference_old', 'needs_replacement'))):
            raise ValueError('A Set or reference changed. Run a fresh outfit review.')
        return group

    def _check_outfit_selection(self, row, members, held, *, verify=False):
        """Validate the exact choice. Only a separate studio handoff can authorize its use."""
        owner, sid, ids, hashes = (row.get(k) for k in ('character_id', 'set_id', 'media_ids', 'hashes'))
        if (not isinstance(ids, list) or not ids or not all(isinstance(mid, str) and mid for mid in ids)
                or len(set(ids)) != len(ids) or not isinstance(hashes, dict) or set(ids) != hashes.keys()):
            raise ValueError('Select distinct photos and check the selection again.')
        if sid is None:
            if len(ids) != 1 or ids[0] in members:
                raise ValueError('Choose one standalone photo or open its Set.')
        elif not isinstance(sid, str) or not sid:
            raise ValueError('Select an active Set.')
        for mid in ids:
            photo = self.media_item(mid)
            sha = hashes[mid]
            if (not photo or mid in held or photo.get('character_id') != owner or photo.get('media_type') != 'image'
                    or not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha)
                    or photo.get('sha256') != sha or not photo.get('stored_rel')):
                raise ValueError('A selected photo changed. Reopen the selection.')
            if sid is not None:
                self._wardrobe_reference(dict(owner=owner, sid=sid, mid=mid, sha=sha))
            elif (not self._in_main(photo) or (photo.get('source') or {}).get('organizer_pending')
                    or any(photo.get(k) for k in ('flagged_for_removal', 'reference_old', 'needs_replacement'))):
                raise ValueError('This standalone photo is unavailable.')
            try:
                original, _ = self.media_path(mid)
                if (not original.is_relative_to(self.media_dir.resolve()) or not original.is_file()
                        or (verify and self._hash_file(original) != sha)):
                    raise ValueError('An original changed. Review the selected photos again.')
            except OSError as exc:
                raise ValueError('An original photo is missing or unreadable.') from exc

    def _outfit_receipt(self, owner, digest):
        # The local studio stages one receipt. No client paths, arbitrary status
        # writes, or import as a side effect of opening the queue.
        try:
            with self._wardrobe_file('outfit-status.json').open('rb') as f:
                data = f.read(1024 * 1024 + 1)
            if len(data) > 1024 * 1024 or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('Mismatched receipt')
            entry = json.loads(data.decode('utf-8'))
        except (OSError, ValueError, RecursionError) as exc:
            raise ValueError('Check the local outfit receipt and try again.') from exc
        store = hashlib.sha256(self.data['_tracking_store'].encode()).hexdigest()
        if (not isinstance(entry, dict) or type(entry.get('schema')) is not int
                or entry['schema'] != 1 or entry.get('store') != store
                or entry.get('character_id') != owner or 'id' not in entry or 'set_id' not in entry
                or entry.get('variant') not in ('original', 'A', 'B', 'change')
                or entry.get('status') not in ('working', 'blocked', 'review', 'revision', 'completed')):
            raise ValueError('This receipt does not match the Library or profile.')
        for key in ('attempt', 'evidence', 'output', 'approval', 'completion'):
            value = entry.get(key)
            required = key in ('attempt', 'evidence') or entry['status'] == 'completed' or (
                key == 'output' and entry['status'] == 'review')
            if value is None and not required:
                continue
            if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
                raise ValueError('Incomplete outfit evidence.')
        if ((entry['status'] in ('blocked', 'working', 'revision') and entry.get('output') is not None)
                or (entry['status'] != 'completed' and any(entry.get(k) for k in ('approval','completion')))
                or (entry['status'] == 'completed' and entry['approval'] == entry['completion'])):
            raise ValueError('The outfit evidence conflicts with the reported result.')
        return entry

    @staticmethod
    def _check_outfit_result(rows, receipt, choice):
        old = rows[-1] if rows else None
        if not old:
            if (receipt['id'] is not None or receipt['status'] == 'working'
                    or receipt['variant'] in ('A', 'B')):
                raise ValueError('No matching selection for this attempt.')
            return
        if (old['id'] != receipt['id'] or any(old[k] != v for k,v in choice.items())
                or old['status'] == 'cancelled'):
            raise ValueError('This result belongs to a different or closed selection.')
        # A blocked original stays in history even if an authorized variant succeeds.
        start = max((i for i,r in enumerate(rows) if r['status'] == 'queued'), default=0)
        attempts = rows[start:]
        prior = next((r for r in reversed(rows) if r.get('attempt') == receipt['attempt']), None)
        if prior:
            allowed = {'working': ('review', 'blocked', 'revision'), 'review': ('revision', 'completed')}
            if (prior['version'] < attempts[0]['version'] or prior['variant'] != receipt['variant']
                    or receipt['status'] not in allowed.get(prior['status'], ())
                    or (receipt['status'] == 'completed' and receipt['output'] != prior['output'])):
                raise ValueError('This attempt changed or has already ended.')
        elif (receipt['status'] == 'completed' or (old['status'] == 'completed' and receipt['variant'] not in ('A','B'))
                or (receipt['variant'] in ('A', 'B') and not any(
                    r.get('variant') == 'original' and r['status'] == 'blocked' for r in attempts))
                or (receipt['variant'] != 'change' and any(r.get('variant') == receipt['variant'] for r in attempts))):
            raise ValueError('Check the outfit attempt and its preceding decision.')

    def _wardrobe_bytes(self, name, limit):
        # Only internal names. Never follow a link, or read a different file after checking it.
        path = self.root
        for part in ('media', '.wardrobe', name):
            path = path / part
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('Invalid Wardrobe path')
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError('Invalid Wardrobe file')
        with self._wardrobe_file(name).open('rb') as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise ValueError('Wardrobe file moved')
            raw = stream.read(limit + 1)
        if len(raw) != info.st_size:
            raise ValueError('Wardrobe file changed')
        return raw

    def _outfit_display_rows(self, name, schema):
        """Optional display evidence only. Never infer a request, approval or permission."""
        def unique(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate field')
            return result

        try:
            raw = self._wardrobe_bytes(name, 1048576)
            data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
        except (OSError, ValueError, RuntimeError):
            return []

        if (not isinstance(data, dict) or set(data) != {'schema', 'store', 'items'}
                or data['schema'] != schema
                or data['store'] != hashlib.sha256(self.data['_tracking_store'].encode()).hexdigest()
                or not isinstance(data['items'], list) or len(data['items']) > 4000):
            return []
        return data['items']

    def _archived_blocks(self, owner):
        # Older attempts can predate any queue entry. An independent archive PNG
        # is display-only. A Library reference must still match its original ID and hash.
        rows = self._outfit_display_rows('blocked-outfits.json', 'outfit-blocks-1')
        result = []
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {'character_id', 'title', 'stage', 'refs'}
                    or not isinstance(row['character_id'], str) or not re.fullmatch('[a-zA-Z0-9_-]{1,128}', row['character_id'])
                    or not isinstance(row['title'], str) or not 1 <= len(row['title']) <= 160
                    or not row['title'].isprintable() or row['stage'] not in ('input', 'output', 'unknown')
                    or not isinstance(row['refs'], list) or len(row['refs']) > 24):
                return []
            for ref in row['refs']:
                if (not isinstance(ref, dict) or set(ref) not in ({'asset'}, {'media_id', 'sha256'})
                        or not all(isinstance(v, str) for v in ref.values())
                        or ('media_id' in ref and not re.fullmatch('[a-zA-Z0-9_-]{1,128}', ref['media_id']))
                        or not re.fullmatch('[a-f0-9]{64}', ref.get('asset', ref.get('sha256')))):
                    return []
            if row['character_id'] == owner:
                result.append(row)
        return result

    def blocked_outfit_preview(self, owner, digest):
        with self.lock:
            if not self.character(owner) or not any(ref.get('asset') == digest
                    for row in self._archived_blocks(owner) for ref in row['refs']):
                raise ValueError('Unknown archived reference')
        raw = self._wardrobe_bytes('block-' + digest + '.png', 32 * 1024 * 1024)
        if not raw.startswith(b'\x89PNG\r\n\x1a\n') or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Archived reference changed')
        return raw

    def _outfit_history_check(self, owner, members, held):
        active = {mid for g in self.data.get('sets', []) if g.get('character_id') == owner
                  and g.get('kind', 'set') == 'set' and not g.get('in_purgatory') and not g.get('under_review')
                  for mid in g.get('media_ids', [])}

        def visible(ref):
            mid = ref['media_id']
            m = self.media_item(mid)
            return (mid not in held and m and m.get('character_id') == owner and m.get('media_type') == 'image'
                    and m.get('sha256') == ref['sha256'] and m.get('stored_rel')
                    and not (m.get('source') or {}).get('organizer_pending')
                    and not any(m.get(k) for k in ('in_review', 'in_purgatory', 'flagged_for_removal',
                                                 'reference_old', 'needs_replacement'))
                    and (mid in active or (mid not in members and self._in_main(m))))
        return visible

    def _past_outfits(self, owner, visible):
        rows = self._outfit_display_rows('past-outfits.json', 'outfit-marks-1')
        matches = []
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {'character_id', 'media_id', 'sha256', 'kind'}
                    or not all(isinstance(row[k], str) and re.fullmatch('[a-zA-Z0-9_-]{1,128}', row[k])
                               for k in ('character_id', 'media_id'))
                    or not isinstance(row['sha256'], str) or not re.fullmatch('[a-f0-9]{64}', row['sha256'])
                    or row['kind'] not in ('completed', 'study')):
                return []
            if row['character_id'] == owner and visible(row):
                matches.append(row)
        return matches

    def _block_history(self, owner, versions, visible):
        rows = self._archived_blocks(owner)
        for entries in versions.values():
            for event in entries:
                if event['status'] == 'blocked':
                    rows.append(dict(character_id=owner, request=event['id'], version=event['version'],
                                     variant=event.get('variant'), at=event['updated_at'],
                                     refs=[dict(media_id=mid, sha256=event['hashes'][mid]) for mid in event['media_ids']]))
        for row in rows:
            for i, ref in enumerate(row['refs']):
                if 'asset' not in ref and not visible(ref):
                    row['refs'][i] = None
        return rows

    @TrackingJournal.action('manual')
    def outfit_queue(self, body):
        """One current choice per Set or standalone photo. Keep every revision in the outbox."""
        with self.lock:
            action, owner = body.get('action'), body.get('character_id')
            if not isinstance(owner, str) or not self.character(owner):
                raise ValueError('Choose a Library profile.')
            previous = self.revision
            members = {mid for g in self.data.get('sets', []) if g.get('character_id') == owner
                       for mid in g.get('media_ids', [])}
            held = {mid for g in self.data.get('review_sets', []) for mid in g.get('media_ids', [])}
            versions = {}
            for entry in self.data.get('_outfit_queue', {}).values():
                if entry['character_id'] == owner:
                    versions.setdefault(entry['id'], []).append(entry)
            for rows in versions.values():
                rows.sort(key=lambda r: r['version'])

            instruction_limit = 1000

            def note_key(text):
                return ' '.join(text.lower().split())

            def current_status(rows):
                # A block can arrive while a different design is still active. Use the
                # latest status per attempt for both the displayed state and edit permission.
                if rows[-1]['status'] != 'blocked' and rows[-1].get('variant') not in ('A', 'B'):
                    return rows[-1]['status']
                latest = {}
                for r in reversed(rows):
                    if r['status'] == 'queued':
                        break
                    latest.setdefault(r.get('attempt') or r.get('variant'), r['status'])
                return next(s for s in ('review','working','revision','completed','blocked') if s in latest.values())

            def result():
                items = []
                for rows in versions.values():
                    latest = rows[-1]
                    try:
                        self._check_outfit_selection(latest, members, held)
                        stale = False
                    except ValueError:
                        stale = True
                    history = [dict(status=r['status'], at=r['updated_at'], media_ids=r['media_ids'],
                                    version=r['version'], variant=r.get('variant')) for r in rows]
                    item = {k:latest[k] for k in ('id','version','status','updated_at','character_id',
                                                  'set_id','media_ids','hashes')}
                    item['status'] = current_status(rows)
                    # Only an updated Companion can accept a design change after a block.
                    item['change_required'] = any(r['status'] == 'blocked' for r in rows)
                    items.append(dict(item, history=history, stale=stale, instructions=latest.get('instructions','')))
                visible = self._outfit_history_check(owner, members, held)
                return dict(items=items, instructions_limit=instruction_limit, previous_revision=previous, revision=self.revision,
                            past_outfits=self._past_outfits(owner, visible),
                            block_history=self._block_history(owner, versions, visible))

            if action == 'list':
                return result()
            if action == 'record':
                body = self._outfit_receipt(owner, body.get('digest'))
            expected = body.get('expected')
            if type(expected) is not int or expected < 0:
                raise ValueError('Reopen the outfit queue and try again.')
            if action in ('queue', 'record'):
                if 'set_id' not in body:
                    raise ValueError('Choose a Set or a standalone photo.')
                choice = {k:body.get(k) for k in ('character_id', 'set_id', 'media_ids', 'hashes')}
                self._check_outfit_selection(choice, members, held, verify=True)
                sid = choice['set_id']
                old = next((rows[-1] for rows in versions.values() if rows[-1]['set_id'] == sid
                            and (sid is not None or rows[-1]['media_ids'] == choice['media_ids'])), None)
                status = 'queued'
            elif action == 'cancel' and isinstance(body.get('id'), str) and body['id'] in versions:
                old = versions[body['id']][-1]
                choice = {k:old[k] for k in ('character_id', 'set_id', 'media_ids', 'hashes')}
                status = 'cancelled'
            else:
                raise ValueError('Unknown outfit request.')
            if expected != (old['version'] if old else 0):
                raise ValueError('The outfit queue changed. Reopen it before saving.')
            prior = old.get('instructions', '') if old else ''
            instructions = prior
            if action == 'queue' and 'instructions' in body:
                instructions = body['instructions']
                if not isinstance(instructions, str):
                    raise ValueError('Outfit instructions must be plain text.')
                instructions = instructions.replace('\r\n', '\n').replace('\r', '\n')
                if len(instructions) > instruction_limit or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]', instructions):
                    raise ValueError(f'Use plain text up to {instruction_limit:,} characters for outfit instructions.')
            evidence = {}
            if action == 'record':
                self._check_outfit_result(versions[old['id']] if old else [], body, choice)
                status = body['status']
                evidence = {k:body.get(k) for k in ('variant','attempt','evidence','output','approval','completion')}
            elif old:
                rows = versions[old['id']]
                allowed = ('queued',) if action == 'cancel' else ('queued', 'revision', 'cancelled', 'blocked')
                if current_status(rows) not in allowed:
                    raise ValueError('This request is no longer editable. Check its status.')
                # A revision is a new queue version. Keep the original attempt closed even
                # after editing the new request, cancelling it, or changing its photo order.
                if action == 'queue':
                    blocked = {note_key(r.get('instructions', '')) for r in rows if r['status'] == 'blocked'}
                    key = note_key(instructions)
                    if blocked and (not key or key in blocked or
                                    (old['status'] == 'cancelled' and 'instructions' not in body)):
                        raise ValueError('Describe a different outfit in the instructions. This design was blocked.')
                if status == old['status'] and instructions == prior and all(old[k] == v for k, v in choice.items()):
                    return result()
            ident = old['id'] if old else uuid.uuid4().hex
            event = dict(choice, id=ident, version=expected + 1, status=status, updated_at=now_iso(), **evidence)
            if instructions:
                event['instructions'] = instructions
            self.data.setdefault('_outfit_queue', {})[ident + ':' + str(event['version'])] = event
            self.save(media_ids=[])
            versions.setdefault(ident, []).append(event)
            return result()

    def wardrobe_search(self):
        """Local, read-only index of current saved wording. Never opens the seed."""
        with self.lock:
            groups = {g['id']:g['character_id'] for g in self.data.get('sets', [])
                      if g.get('kind','set') == 'set' and not any(g.get(k) for k in
                      ('in_purgatory','in_review','under_review','flagged_for_removal'))}
            rows = []
            for outfit in self.data.get('_wardrobe', {}).values():
                owner, sid = outfit.get('owner'), outfit.get('sid')
                if not owner or not sid or groups.get(sid) != owner:
                    continue
                fields = [outfit.get(k) for k in ('title','kind','quick','standard','detail')]
                for key in ('colors', 'tags'):
                    if isinstance(outfit.get(key), list):
                        fields.extend(outfit[key])
                # Only search words leave the store, not sentences, notes or original suggestions.
                words = sorted({word for field in fields if isinstance(field, str)
                                for word in field.lower().split()})
                if words:
                    rows.append(dict(owner=owner, sid=sid, words=words))
            return dict(revision=self.revision, items=rows)

    def _check_outfit_report(self, report):
        if (not isinstance(report, dict) or report.get('schema') != 1 or report.get('automatic') is not False
                or report.get('writingEligible') is not False or not isinstance(report.get('items'), list)
                or not 1 <= len(report['items']) <= 32 or not re.fullmatch('[0-9a-f]{64}', str(report.get('policy')))):
            raise ValueError('Choose a local outfit review report.')
        if report.get('checkedOn') != date.today().isoformat() or report.get('snapshot') != self._hash_file(self.db_path):
            raise ValueError('The date or Library changed. Run a fresh outfit review before loading drafts.')
        if self._wardrobe_file('catalog.json').is_file() and not self.data.get('_wardrobe_initialized'):
            raise ValueError('Open Wardrobe before generating a review.')

    def _outfit_draft(self, item, store, existing):
        if item['state'] != 'review' or item.get('hold') or item.get('uncertain'):
            return None
        primary = item['primary']
        views = item['views']
        if not isinstance(views, list) or not 1 <= len(views) <= 12:
            raise ValueError('Invalid reference list.')
        if views[0]['role'] != 'primary' or views[0]['source'] != primary or views[0]['state'] != 'eligible':
            return None
        sources = []
        for index, view in enumerate(views):
            if view['state'] != 'eligible':
                continue
            observation = view.get('observations')
            if not observation or observation.get('skip'):
                if index == 0:
                    return None
                continue
            source = view['source']
            if (view['role'] != ('alternate' if index else 'primary')
                    or set(source) != {'store','owner','sid','mid','sha'}
                    or any(not isinstance(source[k], str) for k in source)
                    or source['store'] != store or source['owner'] != primary['owner']
                    or source['sid'] != primary['sid'] or any(r['mid'] == source['mid'] for r in sources)):
                raise ValueError('Conflicting Wardrobe references. Run a fresh review.')
            group = self._wardrobe_reference(source)
            sources.append(source)
        person = self.character(primary['owner'])
        current = existing.get(primary['sid'])
        if not person or (current and current['owner'] != primary['owner']):
            raise ValueError('The Wardrobe profile changed.')
        if current and current.get('standard', '').strip():
            return None
        suggestion = self._outfit_suggestion(item, person['name'])
        if not suggestion:
            return None
        return {**suggestion, 'sources':sources, 'person':person['name'], 'set_name':group['name'],
                'label_source':'Desk review' if item.get('reviewedLabels') is True else 'Local analysis',
                'title':current['title'] if current else group['name'], 'existing':bool(current),
                'item_id':current['id'] if current else None, 'version':current['version'] if current else 0,
                'code':item['code']}

    def wardrobe_drafts(self, report):
        # Reports stay in the local review window. Only approved evidence is saved.
        with self.lock:
            self._check_outfit_report(report)
            store = hashlib.sha256(self.data['_tracking_store'].encode()).hexdigest()
            existing = {r['sid']:r for r in self.data.get('_wardrobe', {}).values() if r.get('sid')}
            rows, seen = [], set()
            try:
                for item in report['items']:
                    draft = self._outfit_draft(item, store, existing)
                    if not draft:
                        continue
                    sid = draft['sources'][0]['sid']
                    if sid in seen or not isinstance(draft['code'], str) or not 1 <= len(draft['code']) <= 80:
                        raise ValueError('Repeated Set or invalid report label.')
                    seen.add(sid)
                    rows.append(draft)
            except (TypeError, KeyError, AttributeError, IndexError) as exc:
                raise ValueError('Invalid outfit review report.') from exc
            token = uuid.uuid4().hex
            sessions = self.__dict__.setdefault('_outfit_sessions', {})
            while len(sessions) >= 8:
                sessions.pop(next(iter(sessions)))
            if rows:
                sessions[token] = {'drafts':copy.deepcopy(rows), 'revision':self.revision,
                                   'file_stamp':self.db_path.stat().st_mtime_ns,
                                   'until':time.monotonic()+1800,
                                   'report':{k:report[k] for k in ('snapshot','checkedOn','policy','schema')}}
            return {'token':token, 'items':rows, 'omitted':len(report['items'])-len(rows),
                    'checkedOn':report['checkedOn'], 'revision':self.revision}

    def _pending_outfit(self, body):
        session = getattr(self, '_outfit_sessions', {}).get(str(body.get('token')))
        i = body.get('index')
        if (not session or session['revision'] != self.revision or time.monotonic() > session['until']
                or session['file_stamp'] != self.db_path.stat().st_mtime_ns
                or session['report']['checkedOn'] != date.today().isoformat()
                or type(i) is not int or not 0 <= i < len(session['drafts']) or not session['drafts'][i]):
            raise ValueError('The Library changed or review expired. Reopen Wardrobe and run a fresh review.')
        return session, session['drafts'][i]

    def wardrobe_preview(self, body):
        with self.lock:
            _, draft = self._pending_outfit(body)
            index = body.get('view')
            if type(index) is not int or not 0 <= index < len(draft['sources']):
                raise ValueError('Unknown reference.')
            source = draft['sources'][index]
            self._wardrobe_reference(source)
            path, mime = self.media_path(source['mid'])
            if not path.is_relative_to(self.media_dir.resolve()) or not mime.startswith('image/'):
                raise ValueError('Unavailable reference.')
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != source['sha']:
                raise ValueError('The reference changed. Run a fresh review.')
            if index == 0:
                draft['opened'] = True
            return raw, mime

    @TrackingJournal.action("manual")
    def decide_outfit(self, body):
        with self.lock:
            session, draft = self._pending_outfit(body)
            if body.get('decision') == 'skip':
                session['drafts'][body['index']] = None
                return {'revision':self.revision}
            if body.get('decision') != 'approve':
                raise ValueError('Choose Approve or Skip.')
            if not draft.get('opened'):
                raise ValueError('Inspect the primary photo before approving.')
            photos = []
            for index, source in enumerate(draft['sources']):
                group = self._wardrobe_reference(source)
                original, _ = self.media_path(source['mid'])
                if not original.is_relative_to(self.media_dir.resolve()) or self._hash_file(original) != source['sha']:
                    raise ValueError('A reference changed on disk. Run a fresh review.')
                photos.append(dict(mid=source['mid'], sha=source['sha'], label='Primary' if not index else 'Alternate'))
            records = self.data.get('_wardrobe', {})
            prior = next((r for r in records.values() if r.get('sid') == group['id']), None)
            if ((prior or {}).get('id') != draft['item_id'] or (prior or {}).get('version', 0) != draft['version']
                    or (prior and prior.get('standard')) or group['name'] != draft['set_name']):
                raise ValueError('A saved outfit changed. Reopen Wardrobe.')
            entry = copy.deepcopy(prior) if prior else dict(
                id=uuid.uuid4().hex, sid=group['id'], owner=group['character_id'], photos=photos,
                title=group['name'], kind=body.get('kind', draft['kind']), colors=body.get('colors', draft['colors']),
                source='Library Set', version=0)
            fields = self._wardrobe_text({**entry, 'standard':body.get('standard')})
            if not fields['standard']:
                raise ValueError('Write a description or skip this Set.')
            if prior:
                entry['standard'] = fields['standard']
            else:
                entry.update(fields)
                entry['original'] = fields
            entry['version'] += 1
            entry['outfit_review'] = {**session['report'], 'code':draft['code'], 'sources':draft['sources'],
                                      'label_source':draft['label_source'], 'kind':draft['kind'], 'colors':draft['colors'],
                                      'suggested':draft['standard'], 'approved':fields['standard'], 'at':now_iso()}
            self.data.setdefault('_wardrobe', {})[entry['id']] = entry
            self._save_undo(dict(kind='wardrobe', media_id=photos[0]['mid'], label='Approve outfit description',
                                 filename=entry['title'], before=prior, after=copy.deepcopy(entry)))
            session['drafts'][body['index']] = None
            session['revision'] = self.revision
            session['file_stamp'] = self.db_path.stat().st_mtime_ns
            return {'item':copy.deepcopy(entry), 'revision':self.revision}

    @TrackingJournal.action("manual")
    def _undo_outfit(self, entry, history):
        records = self.data.get('_wardrobe', {})
        key = entry['after']['id']
        if records.get(key) != entry['after']:
            raise ValueError('This outfit was edited after approval. Undo will not replace your changes.')
        if entry['before'] is None:
            del records[key]
        else:
            records[key] = {**entry['before'], 'version':entry['after']['version']+1}
        self.data['undo_history'] = history[:-1]
        self.save(media_ids=[])

    @TrackingJournal.action("manual")
    def wardrobe(self, body, *, opening=False):
        with self.lock:
            records = self.data.get('_wardrobe', {})
            if opening:
                # The optional local catalog is viewer data, never part of a release.
                # Import once, preserving edits across restarts and metadata restores.
                pack = self._wardrobe_file('catalog.json')
                if not self.data.get('_wardrobe_initialized') and pack.is_file():
                    seed = json.loads(pack.read_bytes())
                    source = self.data.get('_tracking_store') or hashlib.sha256(str(self.root).encode()).hexdigest()
                    if seed.get('schema') != 1 or seed.get('store') != hashlib.sha256(str(source).encode()).hexdigest():
                        raise ValueError('Wardrobe catalog belongs to another library.')
                    rows = dict(records)
                    known = {r['sid'] for r in rows.values() if r.get('sid')}
                    for raw in seed['items']:
                        ident = raw['id']
                        if not re.fullmatch('[a-f0-9]{32}',ident) or ident in rows or raw.get('sid') in known:
                            raise ValueError('Duplicate or invalid Wardrobe entry')
                        if not self.character(raw['owner']):
                            raise ValueError('Unknown Wardrobe profile')
                        if raw.get('sid'):
                            known.add(raw['sid'])
                        for p in raw['photos']:
                            if 'asset' in p:
                                if not re.fullmatch('[0-9a-f]{64}', p['asset']):
                                    raise ValueError('Invalid Wardrobe reference')
                            else:
                                m = self.media_item(p['mid'])
                                if m and m.get('character_id') != raw['owner']:
                                    raise ValueError('Wardrobe photo belongs to another profile')
                        text = self._wardrobe_text(raw)
                        rows[ident] = {**raw, **text, 'original':text, 'version':1}
                    self.data['_wardrobe'] = rows
                    self.data['_wardrobe_initialized'] = True
                    self.save(media_ids=[])
                    records = rows
                return {'items':copy.deepcopy(list(records.values())), 'revision':self.revision}

            ident = str(body.get('id', ''))
            current = records.get(ident)
            if current:
                if body.get('version') != current['version']:
                    raise ValueError('This outfit changed in another window. Reopen Wardrobe to see that edit.')
            else:
                if ident:
                    raise ValueError('Outfit missing. Reopen Wardrobe.')
                sid = body.get('sid')
                group = next((s for s in self.data['sets'] if s['id']==sid and not s.get('in_purgatory')
                              and s.get('kind','set')=='set'), None)
                if not group or group['character_id']!=body.get('owner'):
                    raise ValueError('Choose an available Set for this profile.')
                if any(r.get('sid') == sid for r in records.values()):
                    raise ValueError('This Set already has an outfit. Reopen Wardrobe.')
                ids = list(dict.fromkeys([group.get('cover_media_id'), *group['media_ids']]))
                photos = []
                for mid in ids:
                    if mid not in group['media_ids']:
                        continue
                    m = self.media_item(mid)
                    if m and m['character_id']==group['character_id'] and m.get('media_type')!='video' and not m.get('in_review') and not m.get('in_purgatory'):
                        photos.append({'mid':mid, 'sha':m.get('sha256'), 'label':'Library'})
                    if len(photos)>=12:break
                if not photos:
                    raise ValueError('This Set has no available photos.')
                ident = uuid.uuid4().hex
                current = dict(id=ident, owner=group['character_id'], sid=sid, photos=photos,
                               source='Library Set', version=0, original=self._wardrobe_text(body))
            entry = {**current, **self._wardrobe_text(body), 'version':current['version']+1}
            self.data.setdefault('_wardrobe', {})[ident] = entry
            # Manual saves supersede this outfit's approval. A stale approval
            # at the top of the stack would block Undo for every earlier item.
            if self.data.get('undo_history'):
                self.data['undo_history'] = [
                    step for step in self.data['undo_history']
                    if step['kind'] != 'wardrobe' or step['after']['id'] != ident
                ]
            self.save(media_ids=[])
            return {'item':copy.deepcopy(entry), 'revision':self.revision}


    def _public_set(self, group):
        result = copy.deepcopy(group)
        date = self._set_recency(group)
        if date != group.get('updated_at'):
            result['recent_updated_at'] = date
        return result

    def _public_data(self):
        private = {'sets', 'undo_history', 'duplicate_replacements', 'duplicate_cleanups', 'rapid_queue',
                   'rapid_states', 'review_sets', 'organizer_review_links', '_tracking_store',
                   '_tracking_pending', '_tracking_batch', '_set_recency_restore_event', '_organizer_receipts', '_organizer_latest',
                   '_wardrobe', '_wardrobe_initialized', '_outfit_queue', 'workbench_discards'}
        return {**{k:v for k,v in self.data.items() if k not in private},
                'sets':[self._public_set(g) for g in self.data.get('sets', [])], 'revision':self.revision}

    def photo_dates(self, owner):
        with self.lock:
            if not owner or not any(c['id']==owner for c in self.data.get('characters',[])):
                raise ValueError('Select a character')
            revision=self.revision
            snapshot=copy.deepcopy({key:self.data[key] for key in
                ('characters','media','rapid_queue','duplicate_cleanups','duplicate_replacements','_tracking_store')
                if key in self.data})
        active,workspace=local_store_locations(self.root)
        if active != self.root:
            raise ValueError('The Library has moved. Reopen it before checking dates.')
        result=library_photo_dates(snapshot,owner,self.root,workspace)
        with self.lock:
            if self.revision!=revision:raise ValueError('Library changed. Refresh photo dates.')
        return dict(result,revision=revision)

    def public_library(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json_bytes(self._public_data()))

    def public_library_bytes(self):
        # Concurrent readers share one immutable encoding of the committed revision.
        with self.lock:
            if getattr(self, '_public_revision', None) != self.revision:
                self._public_bytes = json_bytes(self._public_data())
                self._public_revision = self.revision
            return self._public_bytes

    def duplicate_catalog(self, character_id: str = "", *, placement_only: bool = False) -> dict[str, Any]:
        """Only live images. Single-owner placement checks don't need filesystem paths."""
        with self.lock:
            include_paths = not placement_only or character_id in ("", "*")
            library_id = hashlib.sha256(str(self.db_path.resolve()).encode()).hexdigest()
            files = []
            characters={c['id']:c for c in self.data['characters']}
            categories={c['id']:{v['id']:v['name'] for v in c.get('categories',[])} for c in self.data['characters']}
            memberships={}
            held_media = {mid for group in self.data.get('review_sets', []) for mid in group['media_ids']}
            for group in self.data.get('sets',[]):
                for mid in group.get('media_ids',[]):memberships.setdefault(mid,[]).append(group)
            if character_id:
                if character_id != "*" and not self.character(character_id):
                    raise ValueError("Choose an existing character")
                for item in self.data["media"]:
                    if (character_id != "*" and item.get("character_id") != character_id) or item.get("media_type") != "image":
                        continue
                    files.append({"id": item["id"],
                                  "sha": item["sha256"], "name": item.get("original_name", ""),
                                  "in_all": item.get("in_all", True),
                                  "favorite": bool(item.get("favorite")), "featured": bool(item.get("featured")),
                                  "categories": [name for cid,name in categories.get(item['character_id'],{}).items() if cid in item.get('categories',[])],
                                  "in_review": bool(item.get("in_review")),
                                  "in_purgatory": bool(item.get("in_purgatory")),
                                  "flagged_for_removal": bool(item.get("flagged_for_removal")),
                                  "character_id": item["character_id"],
                                  "character_name": characters.get(item['character_id'],{}).get('name','Unknown'),
                                  "set_under_review": item['id'] in held_media,
                                  "sets": [g['name'] for g in memberships.get(item['id'],[])],
                                  "set_ids": [g['id'] for g in memberships.get(item['id'],[])]})
                    if include_paths:
                        files[-1]["path"] = str((self.root / item["stored_rel"]).resolve())
                    # Both catalog forms carry the same metadata. Only the path is optional.
                    if item.get("needs_replacement"):
                        status = "automatic" if item.get("replacement_auto") else "manual"
                    elif item.get("replacement_override_sha") == item["sha256"]:
                        status = "cleared"
                    else:
                        status = "unflagged"
                    files[-1]["replacement_status"] = status
            set_dates = {g['id']: {'created_at':g.get('created_at'),'updated_at':self._set_recency(g)}
                         for g in self.data.get('sets',[]) if character_id and g.get('character_id') == character_id}
            return {"library_id": library_id, "stable_library_id":self.data["_tracking_store"], "root": str(self.root.resolve()), "revision": self.revision,
                    "characters": [{"id": c["id"], "name": c["name"]} for c in self.data["characters"]],
                    "coverage_version": 2, "library_cleanup": True, "files": files, "set_dates": set_dates,
                    "workbench_discards": self._discard_catalog(character_id)}

    def _discard_catalog(self, owner):
        # Do not expose these as duplicate candidates. A later import takes precedence.
        live = {m.get('sha256') for m in self.data['media'] + self.data.get('rapid_queue', [])}
        return {ident:dict(group, photos=[m.copy() for m in group['photos'] if m['sha256'] not in live])
                for ident,group in self.data.get('workbench_discards', {}).items() if group['owner']==owner}

    def duplicate_cleanup_status(self, operation: str, library_id: str) -> dict[str, Any]:
        with self.lock:
            if library_id != self.duplicate_catalog()["library_id"]:
                raise ValueError("The active library changed. Connect and scan again.")
            entry = self.data.get("duplicate_cleanups", {}).get(operation)
            return {"operation": operation, "state": entry["state"] if entry else "missing"}

    @TrackingJournal.action("manual")
    def duplicate_cleanup(self, operation: str, library_id: str, selection: Any) -> dict[str, Any]:
        """Atomic metadata removal. Retain originals and snapshots for durable Undo."""
        if not re.fullmatch(r"[0-9a-f]{32}", operation):
            raise ValueError("Invalid library cleanup operation")
        with self.lock:
            status = self.duplicate_cleanup_status(operation, library_id)
            if status["state"] != "missing":
                if self.data["duplicate_cleanups"][operation]["selection"] != selection:
                    raise ValueError("Cleanup operation does not match its original selection")
                return status
            if not isinstance(selection, list) or not 1 <= len(selection) <= 500:
                raise ValueError("Choose between 1 and 500 library copies to remove")
            if any(not isinstance(pair, dict) or not isinstance(pair.get("target"), str) or not isinstance(pair.get("keeper"), str) for pair in selection):
                raise ValueError("Invalid library cleanup selection")
            targets = {pair["target"] for pair in selection}
            if len(targets) != len(selection) or any(pair["keeper"] in targets for pair in selection):
                raise ValueError("Keep at least one copy; a keeper cannot also be removed")
            checked = set()
            for pair in selection:
                for role in ("target", "keeper"):
                    media = self.media_item(pair[role])
                    expected = pair.get(role + "_sha")
                    if not media or media.get("media_type") != "image" or media.get("sha256") != expected:
                        raise ValueError("A selected library image changed or was removed. Scan again.")
                    if media["id"] not in checked:
                        path, _ = self.media_path(media["id"])
                        if self._hash_file(path) != expected:
                            raise ValueError("A selected original changed on disk. Scan again.")
                        checked.add(media["id"])
            before_media, before_sets = self.data["media"], self.data.get("sets", [])
            records = [{"index": i, "media": copy.deepcopy(m)} for i, m in enumerate(before_media) if m["id"] in targets]
            changes, next_sets = [], []
            stamp = set_change_iso()
            for item in before_sets:
                if not targets.intersection(item.get("media_ids", [])):
                    next_sets.append(item)
                    continue
                updated = copy.deepcopy(item)
                updated["media_ids"] = [mid for mid in item["media_ids"] if mid not in targets]
                if updated.get("cover_media_id") not in updated["media_ids"]:
                    updated["cover_media_id"] = next(iter(updated["media_ids"]), None)
                    updated["cover_source"] = "auto"
                self._advance_set_recency(updated,stamp)
                changes.append({"id": item["id"], "before": copy.deepcopy(item), "after": copy.deepcopy(updated)})
                next_sets.append(updated)
            history = self.data.setdefault("duplicate_cleanups", {})
            history[operation] = {"state": "removed", "selection": copy.deepcopy(selection), "records": records, "sets": changes}
            self.data["media"] = [m for m in before_media if m["id"] not in targets]
            self.data["sets"] = next_sets
            try:
                self.save()
            except Exception:
                self.data["media"], self.data["sets"] = before_media, before_sets
                history.pop(operation, None)
                raise
            return self.duplicate_cleanup_status(operation, library_id)

    def duplicate_cleanup_undo(self, operation: str, library_id: str) -> dict[str, Any]:
        with self.lock:
            status = self.duplicate_cleanup_status(operation, library_id)
            if status["state"] in ("missing", "restored"):
                return status
            entry = self.data["duplicate_cleanups"][operation]
            for record in entry["records"]:
                media = record["media"]
                if self.media_item(media["id"]) or not self.character(media["character_id"]):
                    raise ValueError("The original character is missing or the image ID already exists")
                path = self.root / media["stored_rel"]
                if not path.is_file() or self._hash_file(path) != media["sha256"]:
                    raise ValueError("A retained original is missing or changed; nothing was restored")
                if self._validate_categories(media["character_id"], media.get("categories", []), media.get("media_type", "image")) != media.get("categories", []):
                    raise ValueError("A category needed by this image no longer exists")
            for change in entry["sets"]:
                if self.set_item(change["id"]) != change["after"]:
                    raise ValueError("A Set changed after cleanup. Undo its later changes before restoring this batch.")
            before_media, before_sets = self.data["media"], self.data.get("sets", [])
            restored = list(before_media)
            for record in sorted(entry["records"], key=lambda r: r["index"]):
                restored.insert(min(record["index"], len(restored)), copy.deepcopy(record["media"]))
            restores = {change["id"]: copy.deepcopy(change["before"]) for change in entry["sets"]}
            self.data["media"] = restored
            self.data["sets"] = [restores.get(item["id"], item) for item in before_sets]
            entry["state"] = "restored"
            try:
                self.save()
            except Exception:
                self.data["media"], self.data["sets"] = before_media, before_sets
                entry["state"] = "removed"
                raise
            return self.duplicate_cleanup_status(operation, library_id)

    def duplicate_operation(self, operation: str, library_id: str) -> dict[str, Any]:
        with self.lock:
            if library_id != self.duplicate_catalog()["library_id"]:
                raise ValueError("The active library changed. Connect and scan again.")
            entry = self.data.get("duplicate_replacements", {}).get(operation)
            if not entry:
                return {"state": "missing"}
            item = self.media_item(entry["media_id"])
            return {"state": entry["state"], "operation": operation, "media_id": entry["media_id"],
                    "new_sha": entry["after"]["sha256"], "old_sha": entry["before"]["sha256"],
                    "item": copy.deepcopy(item),
                    "path": str((self.root / item["stored_rel"]).resolve()) if item else None}

    def duplicate_item(self, media_id: str, library_id: str) -> dict[str, Any]:
        with self.lock:
            if self.duplicate_catalog()["library_id"] != library_id:
                raise ValueError("The active library changed")
            item = self.media_item(media_id)
            if not item or item.get("media_type") != "image":
                raise ValueError("This image is no longer in the library. Scan again.")
            return {"sha": item["sha256"], "path": str((self.root / item["stored_rel"]).resolve())}

    # These are source properties only. Undo must preserve later edits to categories,
    # favorites, set membership, crops, and other user metadata.
    _replacement_fields = ("original_name", "stored_rel", "content_type", "sha256", "source", "width", "height",
                           "file_bytes", "needs_replacement", "replacement_auto", "replacement_override_sha")

    @TrackingJournal.action("manual")
    def duplicate_replace(self, payload: bytes, name: str, media_id: str, expected_sha: str,
                          operation: str, library_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-f]{32}", operation):
            raise ValueError("Invalid replacement operation")
        if Image is None:
            raise ValueError("Image support is unavailable. Restart the companion after installing Pillow.")
        temp = self.root / ".incoming" / (uuid.uuid4().hex + ".replace")
        temp.parent.mkdir(parents=True, exist_ok=True)
        try:
            with temp.open("xb") as handle:
                handle.write(payload); handle.flush(); os.fsync(handle.fileno())
            digest = self._hash_file(temp)
            with Image.open(temp) as image:
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Choose a still image")
                width, height = image.size
                content_type = Image.MIME.get(image.format, "image/png")
                image.verify()
            with self.lock:
                existing = self.duplicate_operation(operation, library_id)
                if existing["state"] != "missing":
                    if existing["media_id"] != media_id or existing["new_sha"] != digest or existing["old_sha"] != expected_sha:
                        raise ValueError("Replacement operation does not match the original request")
                    return existing
                item = self.media_item(media_id)
                if not item or item.get("media_type") != "image" or item.get("sha256") != expected_sha:
                    raise ValueError("The imported image changed. Scan again before replacing it.")
                old_path = self.root / item["stored_rel"]
                if self._hash_file(old_path) != expected_sha:
                    raise ValueError("The imported original changed on disk. Replacement stopped.")
                if digest == expected_sha:
                    raise ValueError("This is already the same source; keep the library copy instead.")
                if any(m["id"] != media_id and m.get("character_id") == item["character_id"] and m.get("sha256") == digest for m in self.data["media"]):
                    raise ValueError("That source is already imported for this character")
                before = {k: copy.deepcopy(item[k]) for k in self._replacement_fields if k in item}
                retained = self.root / "replacement-originals" / (operation + old_path.suffix)
                retained.parent.mkdir(parents=True, exist_ok=True)
                # A separate retained copy cannot be overwritten by a later manual replacement.
                with old_path.open("rb") as src, retained.open("wb") as dst:
                    shutil.copyfileobj(src, dst); dst.flush(); os.fsync(dst.fileno())
                if self._hash_file(retained) != expected_sha:
                    raise ValueError("Could not verify the retained original")
                before["stored_rel"] = retained.relative_to(self.root).as_posix()
                safe_name = safe_component(Path(name).name, "replacement.png")
                char_folder = self.media_dir / safe_component(self.character(item["character_id"])["name"], "Character")
                char_folder.mkdir(parents=True, exist_ok=True)
                destination = char_folder / (media_id + "_" + operation + Path(safe_name).suffix)
                os.replace(temp, destination)
                old = copy.deepcopy(item)
                item.update(original_name=safe_name, stored_rel=destination.relative_to(self.root).as_posix(),
                            content_type=content_type, sha256=digest, source={"kind": "local", "original_name": safe_name},
                            width=width, height=height, file_bytes=len(payload), thumb_rel=None,
                            needs_replacement=False, replacement_auto=False)
                item.pop("replacement_override_sha", None)
                self._apply_resolution_flag(item)
                journal = self.data.setdefault("duplicate_replacements", {})
                journal[operation] = {"state": "applied", "media_id": media_id, "created_at": now_iso(),
                                      "before": before, "after": {k: copy.deepcopy(item[k]) for k in self._replacement_fields if k in item}}
                try:
                    self.save()
                except Exception:
                    item.clear(); item.update(old); journal.pop(operation, None)
                    # Keep both files on a failed save. Never remove a possibly committed source.
                    raise
                # The durable retained copy now owns undo. Avoid keeping a second
                # redundant original in media; leave older retained backups intact.
                if old_path.is_relative_to(self.media_dir) and old["stored_rel"] not in self._protected_media_files():
                    try:
                        old_path.unlink(missing_ok=True)
                    except OSError:
                        pass  # Windows may still have the old image open.
                self._queue_image_thumbnail(destination, media_id, self.character(item["character_id"])["name"])
                return self.duplicate_operation(operation, library_id)
        finally:
            temp.unlink(missing_ok=True)

    def duplicate_undo(self, operation: str, library_id: str) -> dict[str, Any]:
        with self.lock:
            current = self.duplicate_operation(operation, library_id)
            if current["state"] == "undone":
                return current
            if current["state"] != "applied":
                raise ValueError("Replacement not found")
            entry = self.data["duplicate_replacements"][operation]
            item = self.media_item(entry["media_id"])
            if not item or item.get("sha256") != entry["after"]["sha256"]:
                raise ValueError("The library source changed again. Undo the newer replacement first.")
            if self._hash_file(self.root / item["stored_rel"]) != entry["after"]["sha256"]:
                raise ValueError("The library source changed on disk")
            retained = self.root / entry["before"]["stored_rel"]
            if self._hash_file(retained) != entry["before"]["sha256"]:
                raise ValueError("The retained original is missing or changed")
            if any(m["id"] != item["id"] and m.get("character_id") == item["character_id"] and m.get("sha256") == entry["before"]["sha256"] for m in self.data["media"]):
                raise ValueError("The old source was imported again. Undo would create a duplicate.")
            old = copy.deepcopy(item)
            for key in self._replacement_fields:
                item.pop(key, None)
            item.update(copy.deepcopy(entry["before"])); item["thumb_rel"] = None
            entry["state"] = "undone"
            try:
                self.save()
            except Exception:
                item.clear(); item.update(old); entry["state"] = "applied"
                raise
            self._queue_image_thumbnail(retained, item["id"], self.character(item["character_id"])["name"])
            return self.duplicate_operation(operation, library_id)

    def character(self, character_id: str) -> dict[str, Any] | None:
        return next((c for c in self.data["characters"] if c["id"] == character_id), None)

    def manual_search(self,body):
        with self.lock:
            owner=str(body.get('character_id',''));character=self.character(owner)
            if not character:raise ValueError('Choose an existing girl.')
            kind=body.get('kind','sets');placement=body.get('placement','all')
            if kind not in ('sets','images') or placement not in ('all','main','purgatory','review','unassigned'):raise ValueError('Invalid search filter.')
            terms=str(body.get('query',''))[:500].casefold().split();category=str(body.get('category',''))
            offset=max(0,int(body.get('offset',0)));groups=[g for g in self.data.get('sets',[]) if g.get('character_id')==owner and g.get('kind','set')=='set']
            memberships={}
            for g in groups:
                for mid in g.get('media_ids',[]):memberships.setdefault(mid,[]).append({'id':g['id'],'name':g['name'],'in_purgatory':bool(g.get('in_purgatory'))})
            media={m['id']:m for m in self.data['media'] if m['character_id']==owner}
            categories=character.get('set_categories' if kind=='sets' else 'categories',[])
            if kind=='images':categories=[c for c in categories if c.get('media_type','image')=='image']
            names={c['id']:c['name'] for c in categories};rows=[]
            allowed=set(body['media_ids']) if isinstance(body.get('media_ids'),list) else None
            for item in groups if kind=='sets' else media.values():
                if allowed is not None and item['id'] not in allowed:continue
                if kind=='images' and item.get('media_type')!='image':continue
                hold=bool(item.get('in_purgatory'))
                if placement=='purgatory' and not hold:continue
                if placement=='main' and (hold or (kind=='images' and not self._in_main(item))):continue
                if placement=='review' and (kind=='sets' or not item.get('in_review')):continue
                if placement=='unassigned' and (kind=='sets' or memberships.get(item['id'])):continue
                cats=item.get('categories',[])
                if category and (bool(cats) if category=='__none' else category not in cats):continue
                title=item.get('name',item.get('original_name',''))
                labels=memberships.get(item['id'],[]) if kind=='images' else []
                text=' '.join([title,*item.get('aliases',[]),*item.get('colors',[]),item.get('notes',''),*[names.get(c,'') for c in cats],*[g['name'] for g in labels]]).casefold()
                if not all(t in text for t in terms):continue
                ids=[mid for mid in item.get('media_ids',[]) if mid in media]
                cover=item.get('cover_media_id');cover=cover if cover in ids and media[cover].get('media_type')=='image' else next((mid for mid in ids if media[mid].get('media_type')=='image'),None)
                rows.append({'id':item['id'],'name':title,'categories':cats,'in_purgatory':hold,'sets':labels,
                    'count':len(ids) if kind=='sets' else 1,'cover':cover if kind=='sets' else item['id'],
                    'sha':item.get('sha256'),'width':item.get('width'),'height':item.get('height'),'bytes':item.get('file_bytes'),
                    'placement':'Set Purgatory' if kind=='sets' and hold else 'Purgatory' if hold else 'Review' if item.get('in_review') else 'Main' if kind=='images' and self._in_main(item) else 'Set' if kind=='sets' else 'Library'})
            rows.sort(key=lambda r:(r['name'].casefold(),r['id']))
            return {'rows':rows[offset:offset+60],'total':len(rows),'offset':offset,'categories':copy.deepcopy(categories),'character_id':owner,'library_instance':self.tracking.diagnostics()['instance']}

    @TrackingJournal.action("manual")
    def manual_group(self,body,under_review=False):
        with self.lock:
            owner=str(body.get('character_id',''));ids=body.get('media_ids',[])
            if not isinstance(ids,list) or not ids or len(ids)>15000:raise ValueError('Choose images first.')
            ids=self._validate_set_media(owner,ids)
            if any(mid in g.get('media_ids',[]) for g in self.data.get('sets',[]) for mid in ids):raise ValueError('An image now belongs to a Set. Search again; nothing was moved.')
            if any(self.media_item(mid).get('media_type')!='image' for mid in ids):raise ValueError('Choose still images.')
            self._check_review_members(owner, ids)
            return self.create_set(owner,str(body.get('name','')),ids,preserve_placement=True,
                                   under_review=under_review, review_id=body.get('review_id'))

    def matching_preferences(self, character_id, mode=None):
        with self.lock:
            character = self.character(character_id)
            if not character:
                raise ValueError('Choose a character first.')
            if mode is not None:
                if mode not in ('outfit', 'photoshoot'):
                    raise ValueError('Choose Outfit or Photoshoot matching.')
                previous = character.get('matching_mode')
                if previous != mode:
                    character['matching_mode'] = mode
                    try:
                        self.save()
                    except Exception:
                        if previous is None:
                            character.pop('matching_mode', None)
                        else:
                            character['matching_mode'] = previous
                        raise
            saved = character.get('matching_mode')
            default = 'photoshoot' if re.match(r'^mikayla\b', character.get('name', '').strip(), re.I) else 'outfit'
            return {'character_id': character_id, 'mode': saved if saved in ('outfit', 'photoshoot') else default,
                    'scan_return_v1': self.outfit_matcher.scan_instance, 'outfit_check_v1': True, 'outfit_review_v1': True,
                    'scan_recheck_v1': True}

    @staticmethod
    def _frame_source(item):
        return {k:item.get(k) for k in ('sha256','width','height','crop_top','crop_bottom')}

    @staticmethod
    def _automatic_card_zoom(width, height):
        """Close a visible gap in the 840 × 1120 opening with a small centered crop."""
        if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in (width, height)):
            return None
        ratio = width / height
        opening = 840 / 1120
        if ratio > opening:
            # Fit leaves space above and below. Allow up to 4% off each side.
            if 1120 - 840 / ratio >= 1 and ratio <= opening / .92:
                return ratio / opening
        elif ratio < opening:
            # Fit leaves space on either side. Limit the top and bottom trim to 2% each.
            if 840 - 1120 * ratio >= 1 and ratio >= opening * .96:
                return opening / ratio
        return None

    def _automatic_card_frame(self, item):
        """Use stored dimensions to shortlist files, then verify the displayed orientation."""
        if (Image is None or item.get('media_type') != 'image' or not self._in_main(item) or
                item.get('flagged_for_removal') or item.get('crop_top') or item.get('crop_bottom') or
                not item.get('sha256')):
            return None
        width,height=item.get('width'),item.get('height')
        if self._automatic_card_zoom(width, height) is None and self._automatic_card_zoom(height, width) is None:
            return None
        try:
            with Image.open(self.root / item['stored_rel']) as image:
                if getattr(image,'n_frames',1)!=1:return None
                width,height=image.size
                orientation=image.getexif().get(274,1)
                if orientation not in range(1,9):return None
                if orientation in (5,6,7,8):width,height=height,width
        except (OSError,ValueError,KeyError,TypeError,SyntaxError,Image.DecompressionBombError):
            return None
        zoom = self._automatic_card_zoom(width, height)
        if zoom is None:
            return None
        trim = (1 - 1 / zoom) * 50
        crop_sides = width * 4 > height * 3
        frame={'x':0.,'y':0.,'zoom':zoom,'fit':'contain',
               'reference':{'left':.1,'top':.13,'width':.8,'height':1120/1500}}
        return {'frame':frame,'dimensions':[width,height],
                'side_crop_percent':trim if crop_sides else 0,
                'vertical_crop_percent':0 if crop_sides else trim}

    def _sync_automatic_card_frames(self, data, media):
        """Apply once per source; explicit saved/reset frames always take priority.

        Collection changes use the existing atomic save/outbox, whose durable
        character history retains before/after framing and versioned evidence.
        """
        frames=data['frames'];metadata=data.setdefault('frame_meta',{})
        for mid,item in media.items():
            key='image:'+mid;record=metadata.get(key,{})
            automatic = self._automatic_card_frame_record(record)
            if key in frames and not automatic:continue
            if automatic:
                if frames.get(key)!=record.get('frame'):
                    # Preserve an external/older-client override without claiming
                    # to know who made it. The saved frame now blocks automation.
                    metadata.pop(key,None)
                    if key in frames:continue
                else:
                    if record.get('source') == self._frame_source(item):
                        algorithm = record.get('algorithm', '')
                        if (algorithm in (AUTO_FRAME_ALGORITHM, CROP_REVIEW_ALGORITHM, CROP_REVIEW_FIT_ALGORITHM) or
                                (record.get('checked') and str(algorithm).startswith('body-aware-')) or
                                (record.get('choice') == 'suggested' and record.get('reason') == 'crop_review')):
                            continue
                        # v1 verified these dimensions against the original. If its exact
                        # frame still qualifies, retain its token and any existing review.
                        dimensions = record.get('dimensions')
                        if record.get('algorithm') == 'center-height-v1' and isinstance(dimensions, list) and len(dimensions) == 2:
                            zoom = self._automatic_card_zoom(*dimensions)
                            if zoom is not None and zoom == record['frame']['zoom']:
                                record.update(algorithm=AUTO_FRAME_ALGORITHM, vertical_crop_percent=0)
                                continue
                    frames.pop(key,None);metadata.pop(key,None)
            candidate=self._automatic_card_frame(item)
            if candidate:
                frames[key]=candidate['frame']
                metadata[key]={'mode':'auto','algorithm':AUTO_FRAME_ALGORITHM,'token':uuid.uuid4().hex,
                               'at':now_iso(),'checked':False,'source':self._frame_source(item),
                               **copy.deepcopy(candidate)}

    @staticmethod
    def _automatic_card_frame_record(meta):
        return (meta.get('mode') == 'auto' or
                (meta.get('mode') == 'reviewed' and meta.get('reason') == 'crop_review' and
                 meta.get('choice') == 'suggested'))

    @staticmethod
    def _crop_review_items(body, key):
        items = body.get(key)
        if not isinstance(items, list) or not 1 <= len(items) <= 12:
            raise ValueError('Choose between one and twelve displayed crops.')
        return items

    def _crop_review_eligible(self, item):
        return (item and item.get('media_type') == 'image' and self._in_main(item)
                and not item.get('flagged_for_removal')
                and not item.get('crop_top') and not item.get('crop_bottom')
                and item.get('sha256') and item.get('stored_rel'))

    @staticmethod
    def _crop_fit_padding(size):
        width, height = size
        if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in size):
            return None
        ratio = .75 * height / width
        return 1 - min(ratio, 1 / ratio)

    @staticmethod
    def _crop_token(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    @staticmethod
    def _card_image_header(path, *, single_frame=False):
        if Image is None:
            return None
        try:
            with Image.open(path) as image:
                if single_frame and getattr(image, 'n_frames', 1) != 1:
                    return None
                orientation = image.getexif().get(274, 1)
                if orientation not in range(1, 9):
                    return None
                size = image.size[::-1] if orientation in (5, 6, 7, 8) else image.size
                return size, orientation
        except (OSError, ValueError, KeyError, TypeError, SyntaxError, Image.DecompressionBombError):
            return None

    def _crop_image_snapshot(self, item):
        if not self._crop_review_eligible(item) or Image is None:
            return None
        path = self.root / item['stored_rel']
        try:
            stat = path.stat()
        except OSError:
            return None
        header = self._card_image_header(path, single_frame=True)
        if header is None:
            return None
        size, orientation = header
        source = self._crop_token((CROP_REVIEW_ALGORITHM, self._frame_source(item), item['stored_rel'], size,
                                   orientation, stat.st_size, stat.st_mtime_ns, stat.st_ino))
        return {'path':path, 'size':size, 'source':source}

    def _crop_cache_key(self, item):
        return CROP_REVIEW_ALGORITHM, *self._frame_source(item).values(), item.get('stored_rel')

    def _crop_cache_db(self):
        import sqlite3
        db = sqlite3.connect(self.root / '.card-crop-analysis.sqlite3')
        try:
            db.execute("""CREATE TABLE IF NOT EXISTS analyses (
                media_id TEXT PRIMARY KEY, cache_key TEXT NOT NULL, source TEXT NOT NULL,
                category TEXT NOT NULL, result TEXT NOT NULL)""")
        except Exception:
            db.close()
            raise
        return db

    def _crop_cached_analysis(self, mid, source):
        if self._crop_analysis_failures.get(mid) == source:
            return source, None
        cache = self._crop_analysis.get(mid)
        if cache and cache[0] == source:
            return cache
        if not self._crop_analysis_index or mid not in self._crop_analysis_index:
            return None
        import sqlite3
        try:
            with closing(self._crop_cache_db()) as db:
                row = db.execute('SELECT result FROM analyses WHERE media_id=? AND source=?', (mid, source)).fetchone()
            return (source, json.loads(row[0])) if row else None
        except (sqlite3.Error, OSError, ValueError):
            return None

    def _remember_crop_analysis(self, mid, item, snapshot, result, category):
        cache_key = self._crop_cache_key(item)
        source = snapshot['source'] if snapshot else None
        self._crop_analysis_index[mid] = cache_key, category
        if not result:
            self._crop_analysis_failures[mid] = source
            return
        self._crop_analysis_failures.pop(mid, None)
        self._crop_analysis[mid] = source, result
        if len(self._crop_analysis) > 512:
            self._crop_analysis.pop(next(iter(self._crop_analysis)))
        import sqlite3
        try:
            with closing(self._crop_cache_db()) as db, db:
                db.execute('INSERT OR REPLACE INTO analyses VALUES (?, ?, ?, ?, ?)',
                           (mid, json.dumps(cache_key), source, category, json.dumps(result, separators=(',', ':'))))
        except (sqlite3.Error, OSError):
            pass

    def _read_crop_analysis_index(self):
        if self._crop_analysis_index is not None:
            return
        import sqlite3
        try:
            with closing(self._crop_cache_db()) as db:
                self._crop_analysis_index = {
                    mid:(tuple(json.loads(cache_key)), category) for mid, cache_key, category in
                    db.execute('SELECT media_id, cache_key, category FROM analyses')
                }
        except (sqlite3.Error, OSError, ValueError):
            self._crop_analysis_index = {}

    @staticmethod
    def _crop_frame_from_render(size, render):
        width, height = size
        scale = min(840 / width, 1120 / height)
        left, top, photo_width, photo_height = render
        return {'x':100 * (left + photo_width / 2 - .5),
                'y':100 * (top + photo_height / 2 - .5),
                'zoom':max(1., photo_width * 840 / (width * scale)), 'fit':'contain',
                'reference':dict(CARD_FRAME_REFERENCE)}

    @staticmethod
    def _crop_triage(size, proposal):
        """Separate likely good crops from consequential decisions and trivial fits."""
        fit_padding = LibraryStore._crop_fit_padding(size)
        if fit_padding < .015:
            return 'fit', 'The whole photo nearly fills the card opening.'
        if not proposal:
            return 'needs_look', 'The body outline is unavailable. Preview Fit or adjust the crop.'
        evidence = proposal.get('evidence', {})
        status = proposal['status']
        left, top, right, bottom = proposal['rect']
        if status != 'balanced-guided':
            trim = max(left, top, 1 - right, 1 - bottom)
            if status in ('centered-trim', 'landmark-trim') and trim <= .03:
                return 'likely', 'A small trim closes the gap around the photo.'
            if status == 'default' and fit_padding < .055:
                return 'fit', 'Fit preserves the whole photo with very little padding.'
            return 'needs_look', proposal['reason']
        groups = evidence.get('observedGroups', {})
        distal = evidence.get('observedDistalEdge')
        vertical = size[0] / size[1] < .75
        low, high = (top, bottom) if vertical else (left, right)
        trailing_trim = (low if distal < .5 else 1 - high) if distal is not None else (1 - bottom if vertical else 0)
        linked_feet = set(evidence.get('linkedEndpoints', ())) & {27,28,29,30,31,32}
        uncertain_legs = not groups.get('legs and feet', 0) or (distal is not None and not linked_feet)
        if groups.get('hips', 0) and uncertain_legs and trailing_trim >= .075:
            return 'needs_look', 'This crop trims space beyond the hips. Check the visible legs and feet against Fit.'
        fuller = proposal.get('variants', {}).get('fuller')
        if fuller and proposal['padding'] - fuller['padding'] >= .08:
            return 'needs_look', 'A fuller crop reduces the padding substantially. Compare the visible body at the edges.'
        if (not groups.get('head', 0) or evidence.get('trimmedPeripheralLandmarks') or
                evidence.get('estimatedForegroundTrimPercent', 0) >= 3.5):
            return 'needs_look', 'Check the visible subject near the cropped edges.'
        if fit_padding - proposal['padding'] < .035 and proposal['padding'] > .18:
            return 'fit', 'Fit preserves the whole photo with nearly the same amount of padding.'
        return 'likely', proposal['reason']

    @staticmethod
    def _crop_saved_state(collection, mid, item):
        key = 'image:' + mid
        frame = collection.get('frames', {}).get(key)
        meta = collection.get('frame_meta', {}).get(key, {})
        pending = collection.get('crop_review', {}).get(mid, {})
        # Old automatic decisions are source-bound. Deliberate positioning always wins.
        auto = LibraryStore._automatic_card_frame_record(meta) and meta.get('frame') == frame
        checked = bool(frame is not None and meta.get('checked') and
                       (not auto or meta.get('source') == LibraryStore._frame_source(item)))
        saved = frame is not None and (not auto or checked)
        deferred = bool(pending.get('deferred') and pending.get('deferred_source') == LibraryStore._frame_source(item))
        return frame, meta, checked, saved, bool(pending.get('flagged')), deferred

    def _crop_proposal(self, collection, mid, item, snapshot):
        frame, meta, checked, saved, flagged, deferred = self._crop_saved_state(collection, mid, item)
        result = {'category':'unavailable', 'reason':'This photo is unavailable for crop review.',
                  'analysis_status':'unavailable', 'options':{}, 'checked':checked,
                  'flagged':flagged, 'deferred':deferred}
        if not snapshot:
            return result
        options = {'fit':{'label':'Fit whole photo', 'frame':dict(CARD_FIT_FRAME)}}
        size, source = snapshot['size'], snapshot['source']
        cached = self._crop_cached_analysis(mid, source)
        analysis = cached[1] if cached else None
        analysis_status = 'ready' if analysis else 'unavailable' if cached else 'pending'
        if saved:
            category, reason = 'saved', 'The existing crop is protected.'
            options['suggested'] = {'label':'Current crop', 'frame':frame}
            analysis_status = 'ready'
        else:
            category, reason = self._crop_triage(size, analysis)
            if category == 'fit':
                suggested = dict(CARD_FIT_FRAME)
                analysis_status = 'ready'
            elif analysis:
                suggested = self._crop_frame_from_render(size, analysis['render'])
                for name, label in [('wider', 'Wider'), ('fuller', 'Fuller')]:
                    variant = analysis.get('variants', {}).get(name)
                    if variant and variant['rect'] != analysis['rect'] and variant['rect'] != [0, 0, 1, 1]:
                        options[name] = {'label':label, 'frame':self._crop_frame_from_render(size, variant['render'])}
            else:
                mild = meta.get('mode') == 'auto' and meta.get('source') == self._frame_source(item) and meta.get('frame') == frame
                suggested = frame if mild else dict(CARD_FIT_FRAME)
                if mild and analysis_status == 'unavailable':
                    category, reason = 'needs_look', 'Check the existing small trim against Fit whole photo.'
                if analysis_status == 'pending':
                    category, reason = 'pending', 'This photo is waiting for crop analysis.'
            options['suggested'] = {'label':'Suggested crop', 'frame':suggested}
        token = self._crop_token((CROP_REVIEW_ALGORITHM, mid, source, frame, meta, flagged, deferred,
                                  analysis_status, {key: option['frame'] for key, option in options.items()}))
        result.update(category=category, reason=reason, analysis_status=analysis_status,
                      token=token, source_token=self._crop_token((mid, source, frame, meta, flagged, deferred)),
                      options=options)
        return result

    def _crop_review_queue(self, collection, media):
        buckets = {key:[] for key in ('needs_look', 'likely', 'fit', 'later', 'flagged', 'checked', 'pending', 'unavailable')}
        for mid, item in media.items():
            if not self._crop_review_eligible(item):
                continue
            _, _, checked, saved, flagged, deferred = self._crop_saved_state(collection, mid, item)
            if flagged:
                buckets['flagged'].append(mid)
            elif deferred:
                buckets['later'].append(mid)
            elif checked:
                buckets['checked'].append(mid)
            elif not saved:
                cache = self._crop_analysis_index.get(mid)
                category = cache[1] if cache and cache[0] == self._crop_cache_key(item) else 'pending'
                buckets[category].append(mid)
        return buckets

    @TrackingJournal.action("automatic")
    def crop_review_state(self, body):
        owner = str(body.get('character_id', ''))
        requested = self._crop_review_items(body, 'media_ids') if 'media_ids' in body else []
        if any(not isinstance(mid, str) for mid in requested) or len(set(requested)) != len(requested):
            raise ValueError('Each crop must appear once.')
        with self.lock:
            character = self.character(owner)
            if not character:
                raise ValueError('Choose a character first.')
            self._read_crop_analysis_index()
            collection = character.get('collection') or {}
            sources = {}
            for mid in requested:
                item = self.media_item(mid)
                if item and item.get('character_id') == owner:
                    sources[mid] = (copy.deepcopy(item), self._crop_image_snapshot(item),
                                    self._crop_saved_state(collection, mid, item)[3])
                else:
                    sources[mid] = ({}, None, False)
        if requested and body.get('analyze') is not False:
            # Serialize the local vision worker, without blocking routine Library work.
            with self._crop_analysis_lock:
                for mid, (item, snapshot, saved) in sources.items():
                    if not snapshot:
                        if self._crop_review_eligible(item):
                            self._remember_crop_analysis(mid, item, snapshot, None, 'unavailable')
                        continue
                    if saved:
                        continue
                    cache = self._crop_cached_analysis(mid, snapshot['source'])
                    if cache and (cache[1] or body.get('retry') is not True):
                        continue
                    if self._crop_fit_padding(snapshot['size']) < .015:
                        # EXIF-aware source dimensions verify a fit without running a pose model.
                        self._remember_crop_analysis(mid, item, snapshot, {'status':CROP_REVIEW_FIT_ALGORITHM}, 'fit')
                        continue
                    result = self._analyze_card_crop(snapshot)
                    if result and result.get('status') in ('unavailable', 'error'):
                        result = None
                    category = self._crop_triage(snapshot['size'], result)[0]
                    self._remember_crop_analysis(mid, item, snapshot, result, category)
        with self.lock:
            character = self.character(owner)
            if not character:
                raise ValueError('Crop review changed. Refresh the sheet before continuing.')
            previous = character.get('collection')
            collection = copy.deepcopy(previous or {}) if requested else previous or {}
            proposals = {}
            changed_frames = {}
            for mid, (item, snapshot, _) in sources.items():
                current = self.media_item(mid)
                if current and current.get('character_id') == owner:
                    current = self._crop_image_snapshot(current)
                else:
                    current = None
                if current != snapshot:
                    proposals[mid] = self._crop_proposal(collection, mid, item, None)
                    proposals[mid]['reason'] = 'This photo changed during analysis. Refresh the sheet to try again.'
                    continue
                proposal = self._crop_proposal(collection, mid, item, snapshot)
                if body.get('analyze') is not False and self._apply_likely_crop(collection, mid, item, snapshot, proposal):
                    changed_frames['image:' + mid] = collection['frames']['image:' + mid]
                    proposal = self._crop_proposal(collection, mid, item, snapshot)
                proposals[mid] = proposal
            if changed_frames:
                collection['revision'] = uuid.uuid4().hex
                character['collection'] = collection
                try:
                    self.save(media_ids=[])
                except Exception:
                    if previous is None:
                        character.pop('collection', None)
                    else:
                        character['collection'] = previous
                    raise
            media = {item['id']:item for item in self.data['media'] if item.get('character_id') == owner}
            return {'revision':collection.get('revision', ''), 'queue':self._crop_review_queue(collection, media),
                    'proposals':proposals, 'changed_frames':changed_frames}

    def _apply_likely_crop(self, collection, mid, item, snapshot, proposal):
        if (not snapshot or proposal['category'] != 'likely' or
                proposal['analysis_status'] != 'ready' or proposal['flagged'] or proposal['deferred']):
            return False
        key = 'image:' + mid
        frames = collection.setdefault('frames', {})
        metadata = collection.setdefault('frame_meta', {})
        existing = metadata.get(key, {})
        if existing.get('algorithm') == CROP_REVIEW_ALGORITHM and existing.get('source_fingerprint') == snapshot['source']:
            return False
        frame = copy.deepcopy(proposal['options']['suggested']['frame'])
        analysis = self._crop_cached_analysis(mid, snapshot['source'])[1]
        frames[key] = frame
        metadata[key] = {'mode':'auto', 'algorithm':CROP_REVIEW_ALGORITHM, 'token':uuid.uuid4().hex,
                         'at':now_iso(), 'checked':False, 'source':self._frame_source(item),
                         'source_fingerprint':snapshot['source'], 'dimensions':list(snapshot['size']),
                         'frame':copy.deepcopy(frame), 'analysis_status':analysis['status'],
                         'triage':proposal['category'], 'review_reason':proposal['reason'],
                         'evidence':copy.deepcopy(analysis.get('evidence', {}))}
        return True

    def _analyze_card_crop(self, snapshot):
        return body_crop_proposal(snapshot['path'], snapshot['size'], self._crop_engine_cache())

    @staticmethod
    def _crop_engine_cache():
        """Keep the worker's temporary previews outside the potentially synced library."""
        local = os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CACHE_HOME')
        return (Path(local) if local else Path.home() / '.cache') / APP_NAME / 'card-crop-engine'

    def _validate_card_frame(self, frame, *, item=None, size=None, profile=False):
        if not isinstance(frame, dict):
            raise ValueError('Invalid card framing.')
        # Require numbers within JavaScript's safe numeric range before doing
        # geometry. Range comparisons also reject infinity and NaN.
        safe = 2**53 - 1
        for name, low, high in [('x',-safe,safe), ('y',-safe,safe), ('zoom',1,3)]:
            value = frame.get(name)
            if type(value) not in (int,float) or not low <= value <= high:
                raise ValueError('Invalid card position or zoom.')
        fit = frame.get('fit','contain')
        if fit not in ('fill','contain'):
            raise ValueError('Choose fill opening or fit whole photo.')
        cleaned = {name:frame[name] for name in ('x','y','zoom')}
        cleaned['fit'] = fit
        reference = frame.get('reference')
        if reference is not None:
            if not isinstance(reference,dict) or set(reference) != set(CARD_FRAME_REFERENCE):
                raise ValueError('Invalid card framing reference.')
            if any(type(v) not in (int,float) or not 0 <= v <= 1 for v in reference.values()):
                raise ValueError('Invalid card framing reference.')
            if not (0 <= reference['left'] < 1 and 0 <= reference['top'] < 1 and
                    0 < reference['width'] <= 1 and 0 < reference['height'] <= 1 and
                    reference['left']+reference['width'] <= 1.001 and reference['top']+reference['height'] <= 1.001):
                raise ValueError('Invalid card framing reference.')
            cleaned['reference'] = dict(reference)
        if any(abs(cleaned[axis]) > CARD_FRAME_LEGACY_PAN for axis in ('x','y')):
            if size is None and item and item.get('media_type') == 'image' and item.get('stored_rel'):
                header = self._card_image_header(self.root / item['stored_rel'])
                if header:
                    size = header[0]
            if reference is None or size is None:
                raise ValueError('Invalid card position or zoom.')
            card_width = 2 / 3.25 if profile else 7 / 10
            width, height = size
            scale = (min if fit == 'contain' else max)(card_width * reference['width'] / width,
                                                       reference['height'] / height)
            # The exact opening differs on legacy frames. An extended pan must
            # leave the zoomed source overlapping the card on that axis.
            for axis, start, span, card, source in [
                ('x','left','width',card_width,width), ('y','top','height',1,height),
            ]:
                origin = reference[start] + reference[span] / 2
                position = cleaned[axis]
                reach = source * scale * cleaned['zoom'] / 2 + card * (origin if position < 0 else 1 - origin)
                movement = abs(position) / 100 * card * reference[span]
                if abs(position) > CARD_FRAME_LEGACY_PAN and movement > reach * (1 + 1e-6):
                    raise ValueError('Invalid card position or zoom.')
        return cleaned

    @staticmethod
    def _crop_decision_state(collection, mid):
        key = 'image:' + mid
        return {name:copy.deepcopy(collection.get(name, {}).get(mid if name == 'crop_review' else key))
                for name in ('frames', 'frame_meta', 'crop_review')}

    def _save_crop_decisions(self, data, media, body):
        self._read_crop_analysis_index()
        reviews = self._crop_review_items(body, 'reviews')
        before = {}
        checked_at = now_iso()
        pending = data.setdefault('crop_review', {})
        for review in reviews:
            if not isinstance(review, dict):
                raise ValueError('Choose a crop decision for each displayed photo.')
            mid, choice = review.get('media_id'), review.get('choice')
            if not isinstance(mid, str) or mid in before:
                raise ValueError('Each crop must appear once.')
            item = media.get(mid)
            snapshot = self._crop_image_snapshot(item)
            if not snapshot:
                raise ValueError('A photo changed or is unavailable. Refresh the sheet before saving.')
            proposal = self._crop_proposal(data, mid, item, snapshot)
            reposition = choice in ('suggested', 'fit', 'fuller', 'wider', 'manual')
            acceptable = proposal['token'] if reposition else proposal['source_token']
            if review.get('token') not in (proposal['token'], acceptable):
                raise ValueError('A crop changed. Refresh the sheet and review it again.')
            before[mid] = {'state':self._crop_decision_state(data, mid), 'source':snapshot['source']}
            marker = pending.get(mid, {})
            if choice == 'flag':
                marker['flagged'] = True
            elif choice == 'unflag':
                marker.pop('flagged', None)
            elif choice == 'later':
                marker.update(deferred=True, deferred_source=self._frame_source(item))
                marker.pop('flagged', None)
            elif reposition:
                key = 'image:' + mid
                if choice == 'suggested' and proposal['analysis_status'] != 'ready':
                    raise ValueError('Crop analysis is unavailable. Refresh the sheet or choose Fit or Adjust.')
                if choice != 'suggested' or proposal['category'] != 'saved':
                    if choice != 'manual' and choice not in proposal['options']:
                        raise ValueError('Choose one of the displayed crop options.')
                    frame = (self._validate_card_frame(review.get('frame'), size=snapshot['size']) if choice == 'manual'
                             else dict(proposal['options'][choice]['frame']))
                    record = data.get('frame_meta', {}).get(key, {})
                    if (choice == 'suggested' and self._automatic_card_frame_record(record) and
                            record.get('frame') == data['frames'].get(key) == frame and
                            record.get('source') == self._frame_source(item)):
                        record.update(checked=True, checked_at=checked_at, choice=choice)
                    else:
                        cached = self._crop_cached_analysis(mid, snapshot['source'])
                        analysis = cached[1] if cached else None
                        if analysis and analysis['status'] == CROP_REVIEW_FIT_ALGORITHM:
                            analysis = None
                        algorithm = CROP_REVIEW_ALGORITHM if analysis else 'explicit-card-frame-v1'
                        if proposal['category'] == 'fit' and not analysis:
                            algorithm = CROP_REVIEW_FIT_ALGORITHM
                        data['frames'][key] = frame
                        data.setdefault('frame_meta', {})[key] = {
                            'mode':{'manual':'manual', 'suggested':'auto'}.get(choice, 'reviewed'), 'reason':'crop_review',
                            'choice':choice, 'at':checked_at, 'checked':True, 'checked_at':checked_at,
                            'algorithm':algorithm,
                            'dimensions':list(snapshot['size']),
                            'token':proposal['token'], 'source':self._frame_source(item),
                            'source_fingerprint':snapshot['source'], 'analysis_status':proposal['analysis_status'],
                            'triage':proposal['category'], 'review_reason':proposal['reason'],
                            'frame':copy.deepcopy(frame), 'evidence':copy.deepcopy((analysis or {}).get('evidence', {})),
                        }
                marker = {}
            else:
                raise ValueError('Choose a crop decision for each displayed photo.')
            if marker:
                pending[mid] = marker
            else:
                pending.pop(mid, None)
        return before

    def _undo_crop_decisions(self, data, media, owner, token):
        record = self._crop_review_undo.get(owner)
        if not record or token != record['token']:
            raise ValueError('This crop decision changed. Refresh the sheet before editing.')
        for mid, change in record['before'].items():
            snapshot = self._crop_image_snapshot(media.get(mid))
            if not snapshot or snapshot['source'] != change['source']:
                raise ValueError('A photo changed after this decision. Refresh the sheet before editing.')
            if self._crop_decision_state(data, mid) != record['after'][mid]:
                raise ValueError('A crop changed after this decision. Refresh the sheet before editing.')
            for name, value in change['state'].items():
                key = mid if name == 'crop_review' else 'image:' + mid
                target = data.setdefault(name, {})
                if value is None:
                    target.pop(key, None)
                else:
                    target[key] = copy.deepcopy(value)

    @TrackingJournal.action("manual")
    def crop_review_edit(self, action, body):
        return self.collection_request(action, body)

    def collection_request(self, action, body):
        """Presentation/progress metadata is independent of battle ratings and profiles."""
        with self.lock:
            owner = str(body.get('character_id', ''))
            character = self.character(owner)
            if not character:
                raise ValueError('Choose a character first.')
            previous = copy.deepcopy(character.get('collection'))
            data = copy.deepcopy(previous or {})
            data.setdefault('revision', '')
            data.setdefault('attributes', [{'label':label, 'value':None, 'weight':1} for label in ('Face','Breasts','Butt','Style')])
            data.setdefault('frames', {})
            data.setdefault('frame_meta', {})
            data.setdefault('reviewed', {})
            data.setdefault('earned', {})
            data.setdefault('finish', 'obsidian')
            data.setdefault('captains', {})
            data.setdefault('titles', {})
            data.setdefault('title_overrides', {})
            data.setdefault('editions', {})
            if data.get('captain_schema')!=2:
                data['legacy_captains']=copy.deepcopy(data['captains'])
                data['captains']={}
                data['captain_schema']=2
            media = {m['id']:m for m in self.data['media'] if m.get('character_id') == owner and m.get('media_type') != 'video'}
            groups={g['id']:g for g in self.data.get('sets',[]) if g.get('character_id')==owner and g.get('kind','set')=='set'}
            for ident,mid in list(data['captains'].items()):
                if ident not in groups or mid not in groups[ident].get('media_ids',[]) or mid not in media:
                    data['captains'].pop(ident,None)
            if action not in ('state', 'save', 'frame', 'frame-review', 'frame-review-batch', 'frame-default', 'review', 'captain', 'title', 'title-correction', 'edition', 'crop-review-save', 'crop-review-undo'):
                raise ValueError('Unknown collection action.')
            # Crop review validates the exact affected rows. Analysis may advance
            # the collection revision while the user works on different photos.
            if action not in ('state', 'crop-review-save', 'crop-review-undo') and body.get('revision', '') != data['revision']:
                raise ValueError('Collection changed in another window. Reopen it before saving.')
            changes = None
            undo_token = None
            if action == 'crop-review-save':
                changes = self._save_crop_decisions(data, media, body)
                undo_token = uuid.uuid4().hex
            elif action == 'crop-review-undo':
                self._undo_crop_decisions(data, media, owner, body.get('undo_token'))
            else:
                self._sync_automatic_card_frames(data,media)
            if action == 'save':
                attrs = body.get('attributes', data['attributes'])
                if not isinstance(attrs, list) or len(attrs) != 4:
                    raise ValueError('A profile card has exactly four attributes.')
                cleaned = []
                for a in attrs:
                    if not isinstance(a, dict):
                        raise ValueError('Invalid attribute.')
                    label, value, weight = a.get('label'), a.get('value'), a.get('weight', 1)
                    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 18:
                        raise ValueError('Attribute labels must have 1–18 characters.')
                    if value is not None and (type(value) is not int or not 1 <= value <= 99):
                        raise ValueError('Attribute ratings must be whole numbers from 1 to 99, or blank.')
                    if type(weight) not in (int, float) or not math.isfinite(weight) or not 0 < weight <= 10:
                        raise ValueError('Attribute weights must be greater than 0 and at most 10.')
                    cleaned.append({'label':label.strip(), 'value':value, 'weight':weight})
                data['attributes'] = cleaned
                finish = body.get('finish', data['finish'])
                required = {'obsidian':0, 'emerald':800, 'platinum':1600}
                if finish not in required or len(data['earned'])*100 < required[finish]:
                    raise ValueError('That card finish has not been unlocked.')
                data['finish'] = finish
            elif action == 'captain':
                ident,mid=body.get('set_id'),body.get('media_id')
                if ident not in groups or (mid is not None and (mid not in media or mid not in groups[ident].get('media_ids',[]))):
                    raise ValueError('Choose an image belonging to this set and person.')
                if mid is None:data['captains'].pop(ident,None)
                else:data['captains'][ident]=mid
            elif action == 'title-correction':
                ident,kind=body.get('entry_id'),body.get('kind','images')
                if kind not in ('images','sets') or ident not in self.battles._entries(owner,kind):
                    raise ValueError('Choose an eligible card belonging to this person.')
                overrides=body.get('overrides')
                allowed={'former_number_one','team_captain'} if kind=='images' else {'former_number_one'}
                if not isinstance(overrides,dict) or any(i not in allowed or v not in ('auto','grant','suppress') for i,v in overrides.items()):
                    raise ValueError('Choose automatic, grant or suppress for each available title.')
                key=('set:' if kind=='sets' else '')+ident
                data['title_overrides'][key]={i:v for i,v in overrides.items() if v!='auto'}
            elif action == 'title':
                mid,choice=body.get('entry_id',body.get('media_id')),body.get('choice')
                kind=body.get('kind','images')
                if kind not in ('images','sets'):raise ValueError('Choose images or sets.')
                rows=self.battles.request('summary',{'character_id':owner,'kind':kind})['entries']
                row=next((r for r in rows if r['id']==mid),None)
                if not row or choice not in ['auto','none']+[t['id'] for t in row['titles']]:
                    raise ValueError('Choose an available title for an eligible card.')
                data['titles'][('set:' if kind=='sets' else '')+mid]=choice
            elif action == 'edition':
                kind=body.get('kind','images')
                if kind not in ('images','sets'):
                    raise ValueError('Choose images or sets.')
                ids=body.get('entry_ids',[body.get('entry_id')])
                if not isinstance(ids,list) or not ids or any(not isinstance(i,str) for i in ids):
                    raise ValueError('Select at least one eligible card.')
                ids=list(dict.fromkeys(ids))
                rows={r['id']:r for r in self.battles.request('summary',{'character_id':owner,'kind':kind})['entries'] if not r.get('flagged_for_removal')}
                changes={}
                # Validate the whole selection before applying any appearance changes.
                for ident in ids:
                    row=rows.get(ident)
                    key=('set:' if kind=='sets' else '')+ident
                    settings=copy.deepcopy(data['editions'].get(key,{}))
                    if not row:raise ValueError('Choose eligible cards belonging to this person.')
                    traits=list(row['edition_settings']['traits'])
                    additions,removals=body.get('add_traits',[]),body.get('remove_traits',[])
                    if any(not isinstance(v,list) or any(t not in row['available_editions'] for t in v) for v in (additions,removals)):
                        raise ValueError('Choose finished edition traits.')
                    traits=list(dict.fromkeys([t for t in traits if t not in removals]+additions))
                    owned=list(dict.fromkeys(traits+row['automatic_editions']))
                    choice=body.get('choice',settings.get('choice','auto'))
                    if 'choice' not in body and choice not in ['auto','none']+owned:choice='auto'
                    if choice not in ['auto','none']+owned:
                        raise ValueError('Choose an available finished edition for eligible cards belonging to this person.')
                    rating_style='side'  # OVR always accompanies the number in the designed slot.
                    captain_corner=body.get('captain_corner',settings.get('captain_corner','left'))
                    show_captain=body.get('show_captain',settings.get('show_captain',row['title_choice']!='none'))
                    if type(show_captain) is not bool:
                        raise ValueError('Choose whether to show the Captain crest.')
                    if rating_style not in ('side','number') or captain_corner not in ('left','right'):
                        raise ValueError('Choose a valid rating display and Captain corner.')
                    changes[key]={'choice':choice,'rating_style':rating_style,'captain_corner':captain_corner,'show_captain':bool(row.get('captain_sets')),'traits':traits}
                data['editions'].update(changes)
            elif action == 'frame':
                key, mid = body.get('key', ''), body.get('media_id', '')
                if mid not in media or key not in ('image:'+mid, 'profile:'+mid):
                    raise ValueError('Choose an image belonging to this person.')
                data['frames'][key] = self._validate_card_frame(body.get('frame', {}), item=media[mid],
                                                                profile=key.startswith('profile:'))
                data['frame_meta'][key]={'mode':'manual','at':now_iso()}
            elif action == 'frame-review-batch':
                reviews = body.get('reviews')
                if not isinstance(reviews, list) or not 1 <= len(reviews) <= 12:
                    raise ValueError('Choose between one and twelve displayed crops.')
                seen = set()
                checked_at = now_iso()
                for review in reviews:
                    mid = review.get('media_id') if isinstance(review, dict) else None
                    if not isinstance(mid, str) or mid in seen:
                        raise ValueError('Each crop must appear once.')
                    seen.add(mid)
                    item = media.get(mid)
                    record = data['frame_meta'].get('image:' + mid, {})
                    if (not item or not self._in_main(item) or item.get('flagged_for_removal') or
                            record.get('mode') != 'auto' or record.get('checked') or
                            not record.get('token') or record['token'] != review.get('token')):
                        raise ValueError('A crop changed. Refresh the sheet and review it again.')
                    record.update(checked=True, checked_at=checked_at)
            elif action in ('frame-review','frame-default'):
                mid=body.get('media_id');key='image:'+str(mid)
                record=data['frame_meta'].get(key,{})
                if mid not in media or record.get('mode')!='auto' or body.get('token')!=record.get('token'):
                    raise ValueError('Automatic positioning changed. Refresh the card before checking or restoring it.')
                if action=='frame-review':
                    checked=body.get('checked')
                    if type(checked) is not bool:raise ValueError('Choose whether this positioning has been checked.')
                    record['checked']=checked
                    record['checked_at']=now_iso() if checked else None
                else:
                    data['frames'][key]={'x':0.,'y':0.,'zoom':1.,'fit':'contain'}
                    data['frame_meta'][key]={'mode':'manual','at':now_iso(),'reason':'restored_default'}
            elif action == 'review':
                mid = body.get('media_id')
                if mid not in media:
                    raise ValueError('Image no longer exists in this collection.')
                if body.get('reviewed'):
                    data['reviewed'][mid] = media[mid].get('sha256') or media[mid].get('filename')
                else:
                    data['reviewed'].pop(mid, None)
            # Scope mirrors battle eligibility. Holding areas remain a separate backlog.
            boards = [self.battles.request('summary', {'character_id':owner,'kind':kind}) for kind in ('images','sets')]
            tracks = []
            for board in boards:
                rows = [e for e in board['entries'] if not e.get('flagged_for_removal')]
                placed = sum(e['rating_status'] in ('Developing','Established') for e in rows)
                established = sum(e['rating_status'] == 'Established' for e in rows)
                # A sole card cannot be placed: show this explicitly rather than a false 100%.
                tracks.append({'id':board['kind']+'-placement','label':('Image' if board['kind']=='images' else 'Set')+' placements','done':placed,'total':len(rows),'kind':board['kind'],'mode':'placements'})
                tracks.append({'id':board['kind']+'-confidence','label':('Image' if board['kind']=='images' else 'Set')+' confidence','done':established,'total':len(rows),'kind':board['kind'],'mode':'rank'})
            saved = [m for m in media.values() if not m.get('in_review') and not m.get('in_purgatory')]
            members = {mid for group in self.data.get('sets',[]) if group.get('character_id')==owner and group.get('kind','set')=='set' for mid in group.get('media_ids',[])}
            checked = {m['id'] for m in saved if m['id'] in members or data['reviewed'].get(m['id']) == (m.get('sha256') or m.get('filename'))}
            tracks.append({'id':'organization','label':'Set organization','done':len(checked),'total':len(saved)})
            photos = [mid for mid in (character.get('profile') or {}).get('photos',[]) if mid in media]
            tracks.append({'id':'profile','label':'Profile showcase','done':len(photos),'total':min(5,len(media))})
            for track in tracks:
                if track['total']:
                    for milestone in (25,50,75,100):
                        if track['done']*100 >= milestone*track['total']:
                            data['earned'].setdefault(track['id']+':'+str(milestone), {'title':track['label']+' · '+str(milestone)+'%', 'at':now_iso()})
            if action != 'state' or data != (previous or {}):
                data['revision'] = uuid.uuid4().hex
                character['collection'] = data
                try:
                    if action in ('crop-review-save', 'crop-review-undo'):
                        self.save(media_ids=[])
                    else:
                        self.save()
                except Exception:
                    if previous is None: character.pop('collection', None)
                    else: character['collection'] = previous
                    raise
            if changes is not None:
                self._crop_review_undo[owner] = {'before':changes, 'token':undo_token,
                                                 'after':{mid:self._crop_decision_state(data, mid) for mid in changes}}
            elif action == 'crop-review-undo':
                self._crop_review_undo.pop(owner, None)
            active = [t for t in tracks if t['total']]
            return {'character_id':owner, 'name':character['name'], 'collection':copy.deepcopy(data), 'tracks':tracks,
                    **({'undo_token':undo_token} if undo_token else {}),
                    'completion':math.floor(sum(t['done']/t['total'] for t in active)/len(active)*100 + 1e-9) if active else None,
                    'xp':len(data['earned'])*100, 'boards':boards,
                    'stats':{'images':len(media),'sets':len(boards[1]['entries']), 'review':sum(bool(m.get('in_review')) for m in media.values()),
                             'purgatory':sum(bool(m.get('in_purgatory')) for m in media.values()),'flags':sum(bool(m.get('flagged_for_removal')) for m in media.values()),'votes':sum(b.get('votes',0) for b in boards)},
                    'unorganized':[m['id'] for m in saved if m['id'] not in checked]}

    def profile_request(self, action, body):
        with self.lock:
            owner = str(body.get('character_id', ''))
            character = self.character(owner)
            if not character:
                raise ValueError('Choose a character first.')
            profile = copy.deepcopy(character.get('profile') or {})
            revision = profile.get('revision', '')
            valid = {m['id'] for m in self.data['media'] if m.get('character_id') == owner and m.get('media_type') != 'video'}
            if action == 'save':
                if body.get('revision', '') != revision:
                    raise ValueError('This profile changed in another window. Reopen it before editing.')
                proposed = body.get('profile')
                if not isinstance(proposed, dict):
                    raise ValueError('Invalid profile.')
                photos = proposed.get('photos', [])
                if not isinstance(photos, list) or len(photos) > 5 or any(not isinstance(i, str) or i not in valid for i in photos) or len(set(photos)) != len(photos):
                    raise ValueError('Choose up to five different images belonging to this person.')
                measurements = proposed.get('measurements', {})
                if not isinstance(measurements, dict):
                    raise ValueError('Invalid measurements.')
                cleaned = {}
                for key in ('height', 'bust', 'waist', 'hips', 'bra'):
                    item = measurements.get(key, {})
                    if not isinstance(item, dict):
                        raise ValueError('Invalid measurement.')
                    value = str(item.get('value', '')).strip()
                    status = item.get('status', 'estimated')
                    if status not in ('estimated', 'confirmed'):
                        raise ValueError('Choose Estimated or Confirmed.')
                    if value:
                        if key == 'bra':
                            if len(value) > 30:
                                raise ValueError('Bra size must be 30 characters or less.')
                        else:
                            try:
                                number = float(value)
                            except (ValueError, OverflowError):
                                raise ValueError('Measurements must be positive numbers in inches.')
                            if not 0 < number <= 200:
                                raise ValueError('Measurements must be between 0 and 200 inches.')
                            value = format(number, 'g')
                        cleaned[key] = {'value': value, 'status': status}
                notes = proposed.get('notes', '')
                if not isinstance(notes, str) or len(notes) > 10000:
                    raise ValueError('Notes must be 10,000 characters or less.')
                appearance={}
                for key in ('eye_color','hair_color'):
                    value=proposed.get(key,profile.get(key,''))
                    if not isinstance(value,str) or len(value)>80:raise ValueError('Hair and eye colors must be 80 characters or less.')
                    appearance[key]=value.strip()
                position = proposed.get('favorite_position', profile.get('favorite_position', ''))
                if not isinstance(position, str) or len(position) > 500:
                    raise ValueError('Favorite position must be 500 characters or less.')
                profile = {**appearance,'favorite_position':position.strip(),'photos': photos, 'measurements': cleaned, 'notes': notes.strip(), 'revision': uuid.uuid4().hex}
                previous = character.get('profile')
                character['profile'] = profile
                try:
                    self.save()
                except Exception:
                    if previous is None:
                        character.pop('profile', None)
                    else:
                        character['profile'] = previous
                    raise
            elif action != 'state':
                raise ValueError('Unknown profile action.')
            profile.setdefault('eye_color', '')
            profile.setdefault('hair_color', '')
            profile.setdefault('favorite_position', '')
            profile.setdefault('measurements', {})
            profile.setdefault('notes', '')
            profile.setdefault('revision', '')
            profile['photos'] = [i for i in profile.get('photos', []) if i in valid]
            return {'character_id': owner, 'name': character['name'], 'profile': profile}

    def media_item(self, media_id: str) -> dict[str, Any] | None:
        media=self.data['media']
        cache=getattr(self,'_media_lookup',None)
        if cache is None or cache[0] is not media or cache[1]!=len(media):
            cache=(media,len(media),{m['id']:m for m in media})
            self._media_lookup=cache
        return cache[2].get(media_id)

    def set_item(self, set_id: str) -> dict[str, Any] | None:
        return next((s for s in self.data.get("sets", []) if s.get("id") == set_id), None)

    @TrackingJournal.action("manual")
    def add_character(self, name: str) -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValueError("Character name cannot be empty")
        with self.lock:
            for c in self.data["characters"]:
                if c["name"].casefold() == name.casefold():
                    return c
            c = {"id": uuid.uuid4().hex, "name": name, "categories": [], "created_at": now_iso()}
            self.data["characters"].append(c)
            self.save()
            return c

    @TrackingJournal.action("manual")
    def delete_character(self, character_id: str) -> dict[str, Any]:
        # Removing an accidental empty character must never delete media files.
        # Check under the import lock too, so a concurrent import cannot be orphaned.
        with self.lock:
            if not self.character(character_id):
                raise KeyError("Character not found")
            if any(m.get("character_id") == character_id for m in self.data.get("rapid_queue", [])):
                raise ValueError("This character has a pending Rapid Review queue. Finish or discard it first.")
            if any(m.get("character_id") == character_id for m in self.data["media"]):
                raise ValueError("This character contains images or videos. Remove or move them before deleting the character.")
            if any(s.get("character_id") == character_id and s.get("media_ids") for s in self.data.get("sets", [])):
                raise ValueError("This character contains set images.")
            if any(s['character_id'] == character_id for s in self.data.get('review_sets', [])):
                raise ValueError('This character has Sets under review. Review those Sets first.')
            self.data["characters"] = [c for c in self.data["characters"] if c["id"] != character_id]
            self.data["sets"] = [s for s in self.data.get("sets", []) if s.get("character_id") != character_id]
            self.save()
            return {"ok": True, "character_id": character_id}

    @TrackingJournal.action("manual")
    def add_set_category(self, character_id: str, name: str) -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValueError("Set category name cannot be empty")
        with self.lock:
            owner = self.character(character_id)
            if not owner:
                raise KeyError("Character not found")
            categories = owner.setdefault("set_categories", [])
            for category in categories:
                if category["name"].casefold() == name.casefold():
                    return category
            category = {"id": uuid.uuid4().hex, "name": name, "created_at": now_iso()}
            categories.append(category)
            self.save()
            return category

    @TrackingJournal.action("manual")
    def edit_set_category(self, category_id: str, name: str | None = None) -> dict[str, Any]:
        with self.lock:
            for owner in self.data["characters"]:
                categories = owner.get("set_categories", [])
                category = next((c for c in categories if c["id"] == category_id), None)
                if category is None:
                    continue
                if name is None:
                    owner["set_categories"] = [c for c in categories if c["id"] != category_id]
                    stamp = set_change_iso()
                    for item in (*self.data.get("sets", []), *self.data.get("review_sets", [])):
                        if item.get("character_id") == owner["id"] and category_id in item.get("categories", []):
                            item["categories"] = [c for c in item["categories"] if c != category_id]
                            self._advance_set_recency(item,stamp)
                            if item.get('under_review'):
                                item['review_revision'] = uuid.uuid4().hex
                else:
                    name = name.strip()
                    if not name:
                        raise ValueError("Set category name cannot be empty")
                    if any(c["id"] != category_id and c["name"].casefold() == name.casefold() for c in categories):
                        raise ValueError("A Set category with that name already exists")
                    category["name"] = name
                self.save()
                return category
            raise KeyError("Set category not found")

    def _validate_set_categories(self, character_id: str, categories: Any) -> list[str]:
        valid = {c["id"] for c in (self.character(character_id) or {}).get("set_categories", [])}
        if not isinstance(categories, list) or any(not isinstance(c, str) or c not in valid for c in categories):
            raise ValueError("Choose Set categories belonging to this character")
        return list(dict.fromkeys(categories))

    def _main_categories(self, media):
        owner = self.character(media['character_id'])
        ids = set(media.get('categories', []))
        return any(c['id'] in ids and not c.get('ghost', False) for c in (owner or {}).get('categories', []))

    def set_category_ghost(self, category_id, ghost):
        if type(ghost) is not bool:
            raise ValueError('Ghost must be true or false.')
        with self.lock:
            owner = next((c for c in self.data['characters'] if any(k['id'] == category_id for k in c.get('categories', []))), None)
            if not owner:
                raise KeyError('Category not found')
            category = next(c for c in owner['categories'] if c['id'] == category_id)
            affected = [m for m in self.data['media'] if m['character_id'] == owner['id'] and category_id in m.get('categories', [])]
            for m in affected:
                flag = 'in_videos' if m['media_type'] == 'video' else 'in_all'
                m.setdefault('main_explicit', bool(m.get(flag, True)) and not self._main_categories(m))
            category['ghost'] = ghost
            for m in affected:
                was = self._in_main(m)
                flag = 'in_videos' if m['media_type'] == 'video' else 'in_all'
                if not m.get('in_review') and not m.get('in_purgatory'):
                    m[flag] = bool(m.get('main_explicit')) or self._main_categories(m)
                self._stamp_main_entry(m, was)
            self.save()
            return owner

    @TrackingJournal.action("manual")
    def add_category(self, character_id: str, name: str, media_type: str = "image") -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValueError("Category name cannot be empty")
        if name.casefold() == "all":
            raise ValueError("All is automatic and cannot be created as a category")
        media_type = str(media_type or "image").strip().lower()
        if media_type not in ("image", "video"):
            raise ValueError("Category type must be image or video")
        with self.lock:
            c = self.character(character_id)
            if not c:
                raise KeyError("Character not found")
            for cat in c["categories"]:
                if cat["name"].casefold() == name.casefold() and cat.get("media_type", "image") == media_type:
                    return cat
            cat = {"id": uuid.uuid4().hex, "name": name, "media_type": media_type, "created_at": now_iso()}
            c["categories"].append(cat)
            self.save()
            return cat

    @TrackingJournal.action("manual")
    def rename_category(self, category_id: str, name: str) -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValueError("Category name cannot be empty")
        if name.casefold() == "all":
            raise ValueError("All is automatic and cannot be used as a category name")
        with self.lock:
            owner = None
            category = None
            for character in self.data["characters"]:
                for candidate in character.get("categories", []):
                    if candidate.get("id") == category_id:
                        owner = character
                        category = candidate
                        break
                if category:
                    break
            if not owner or not category:
                raise KeyError("Category not found")
            media_type = category.get("media_type", "image")
            for candidate in owner.get("categories", []):
                if candidate.get("id") != category_id and candidate.get("media_type", "image") == media_type and candidate.get("name", "").casefold() == name.casefold():
                    raise ValueError(f"A {media_type} category with that name already exists")
            category["name"] = name
            self.save()
            return category

    @TrackingJournal.action("manual")
    def delete_category(self, category_id: str) -> dict[str, Any]:
        with self.lock:
            owner = None
            category = None
            for c in self.data["characters"]:
                for cat in c.get("categories", []):
                    if cat.get("id") == category_id:
                        owner = c
                        category = cat
                        break
                if owner:
                    break
            if not owner or not category:
                raise KeyError("Category not found")

            owner["categories"] = [cat for cat in owner.get("categories", []) if cat.get("id") != category_id]
            affected = 0
            for m in self.data["media"] + self.data.get("rapid_queue", []):
                if m.get("character_id") != owner.get("id"):
                    continue
                cats = list(m.get("categories", []))
                if category_id in cats:
                    m["categories"] = [x for x in cats if x != category_id]
                    affected += 1
            self.save()
            return {
                "ok": True,
                "character_id": owner.get("id"),
                "category_id": category_id,
                "category_name": category.get("name", ""),
                "media_updated": affected,
            }

    def _validate_categories(self, character_id: str, categories: list[str], media_type: str | None = None) -> list[str]:
        c = self.character(character_id)
        if not c:
            raise KeyError("Character not found")
        valid = {
            cat["id"] for cat in c["categories"]
            if media_type is None or cat.get("media_type", "image") == media_type
        }
        return [x for x in dict.fromkeys(categories) if x in valid]

    def _hash_file(self, path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def _make_thumbnail(self, original: Path, media_id: str, character_name: str) -> tuple[str | None, int | None, int | None]:
        if Image is None:
            return None, None, None
        folder = self.thumb_dir / safe_component(character_name, "Character")
        folder.mkdir(parents=True, exist_ok=True)
        # A decode can finish after a source replacement or restore. Never
        # overwrite the file owned by a different version of this media ID.
        out = folder / f"{uuid.uuid4().hex}.webp"
        try:
            with Image.open(original) as im:
                source_width, source_height = im.size
                # JPEG can decode directly at a reduced resolution, avoiding a full-size
                # decode for thumbnails of very large source images.
                try:
                    if str(getattr(im, "format", "")).upper() == "JPEG":
                        im.draft("RGB", (840, 840))
                except Exception:
                    pass
                if ImageOps is not None:
                    im = ImageOps.exif_transpose(im)
                try:
                    im.seek(0)
                except Exception:
                    pass
                # Thumbnails are only 420px. High-effort LANCZOS + WebP method 5 can
                # take many seconds on large phone/AI images and used to block imports.
                # Use the fast thumbnail path; the untouched original is never changed.
                im.thumbnail((420, 420), Image.Resampling.BILINEAR)
                if im.mode not in ("RGB", "RGBA"):
                    im = im.convert("RGBA" if "transparency" in im.info else "RGB")
                im.save(out, "WEBP", quality=82, method=1)
            return out.relative_to(self.root).as_posix(), source_width, source_height
        except Exception:
            try:
                if out.exists():
                    out.unlink()
            except Exception:
                pass
            return None, None, None

    def resume_image_thumbnails(self):
        # Only resume committed imports after the server owns its port. No legacy rescan.
        with self.lock:
            owners = {c['id']: c['name'] for c in self.data['characters']}
            for table in ('media', 'rapid_queue'):
                for item in self.data.get(table, []):
                    if (item.get('thumbnail_pending') is True and not item.get('thumb_rel')
                            and item.get('media_type') == 'image' and item.get('stored_rel')
                            and item.get('sha256') and item.get('character_id') in owners):
                        self._queue_image_thumbnail(self.root / item['stored_rel'], item['id'],
                                                    owners[item['character_id']], True)

    def _queue_image_thumbnail(self, original: Path, media_id: str, character_name: str, resume=False) -> None:
        # One daemon processes the queue. A batch must not start dozens of simultaneous
        # full-size image decoders and compete with imports, Review, and the browser.
        # Enqueue only: saving the original remains the entire import critical path.
        with self.lock:
            if not resume:
                self._last_image_queued = time.monotonic()
            self._thumbnail_queue.put((original, media_id, character_name, self._thumbnail_generation, resume))
            if self._thumbnail_worker is None or not self._thumbnail_worker.is_alive():
                self._thumbnail_worker = threading.Thread(
                    target=self._run_thumbnail_queue,
                    name="nai-thumbnails",
                    daemon=True,
                )
                self._thumbnail_worker.start()

    @TrackingJournal.action("automatic")
    def _run_thumbnail_queue(self) -> None:
        while True:
            job = self._thumbnail_queue.get()
            try:
                if job is None:
                    return
                original, media_id, character_name, generation, resume = job
                # Skip items deleted/replaced while waiting, before decoding anything.
                with self.lock:
                    if generation != self._thumbnail_generation:
                        continue
                    item = self.media_item(media_id) or self.rapid_item(media_id)
                    if not item or (self.root / str(item.get("stored_rel") or "")).resolve() != original.resolve():
                        continue
                    digest = item.get('sha256')
                    if resume and (item.get('thumb_rel') or not item.get('thumbnail_pending')):
                        continue
                # Leave time for live import responses. Drain an idle backlog sooner.
                time.sleep(0.10 if time.monotonic() - self._last_image_queued < 0.10 else 0.04)
                if resume:
                    path = original.resolve()
                    if (self.root.resolve() not in path.parents or self.media_dir.resolve() not in path.parents
                            or not path.is_file()):
                        continue
                    stamp = path.stat()
                    if self._hash_file(path) != digest:
                        continue
                thumbnail_result = self._make_thumbnail(original, media_id, character_name)
                # Keep the worker compatible with lightweight test/custom thumbnail
                # hooks that return only a path (or None), while the built-in path
                # returns source dimensions together with the thumbnail.
                if isinstance(thumbnail_result, tuple):
                    thumb_rel, width, height = thumbnail_result
                else:
                    thumb_rel, width, height = thumbnail_result, None, None
                if not thumb_rel:
                    continue
                if resume:
                    try:
                        current = original.stat()
                        same = (original.resolve() == path and current.st_size == stamp.st_size
                                and current.st_mtime_ns == stamp.st_mtime_ns and current.st_ctime_ns == stamp.st_ctime_ns)
                    except OSError:
                        same = False
                    if not same:
                        (self.root / thumb_rel).unlink(missing_ok=True)
                        continue
                with self.lock:
                    item = self.media_item(media_id) or self.rapid_item(media_id)
                    if (generation != self._thumbnail_generation or not item or item.get("sha256") != digest
                            or (self.root / str(item.get("stored_rel") or "")).resolve() != original.resolve()):
                        (self.root / thumb_rel).unlink(missing_ok=True)
                        continue
                    item["thumb_rel"] = thumb_rel
                    item.pop('thumbnail_pending', None)
                    item["width"] = width
                    item["height"] = height
                    self._apply_resolution_flag(item)
                    try:
                        item["file_bytes"] = original.stat().st_size
                    except Exception:
                        pass
                    data = self.data
                    try:
                        ids = [media_id] if self.media_item(media_id) is item else None
                        self.save(media_ids=ids, thumbnail_id=media_id)
                    except Exception:
                        # Only discard this worker's new WebP after save rolled back.
                        if self.data is not data:
                            (self.root / thumb_rel).unlink(missing_ok=True)
                        raise
            except Exception:
                # A bad image or failed thumbnail save must not stop the remaining queue.
                try:
                    traceback.print_exc()
                except Exception:
                    pass
            finally:
                self._thumbnail_queue.task_done()

    def _make_video_thumbnail(self, original: Path, media_id: str, character_name: str, seconds: float = 0.0) -> str | None:
        folder = self.thumb_dir / safe_component(character_name, "Character")
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{media_id}.jpg"
        seconds = max(0.0, float(seconds or 0.0))
        cmd = [
            "ffmpeg", "-y",
            "-i", str(original),
            "-ss", f"{seconds:.3f}",
            "-frames:v", "1",
            "-vf", "scale=420:420:force_original_aspect_ratio=decrease",
            "-q:v", "3",
            str(out),
        ]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)
            if out.exists() and out.stat().st_size > 0:
                return out.relative_to(self.root).as_posix()
        except Exception:
            try:
                if out.exists():
                    out.unlink()
            except Exception:
                pass
        return None

    @TrackingJournal.action("import")
    def _register_file(
        self,
        temp_path: Path,
        original_name: str,
        character_id: str,
        categories: list[str],
        source: dict[str, Any],
        content_type: str | None = None,
        pending: bool = False,
        review_set_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        # Hashing can read a large video for many seconds. Do it before taking the
        # library lock so playback, metadata reads, and other UI requests remain
        # responsive while duplicate detection is in progress. The final duplicate
        # check and registration still happen under the lock, so concurrent imports
        # cannot register the same file twice.
        if not content_type:
            guessed_type, _ = mimetypes.guess_type(original_name)
            content_type = guessed_type or "application/octet-stream"
        media_type = "video" if content_type.startswith("video/") else "image"
        sha = self._hash_file(temp_path)
        width = height = None
        if media_type == "image" and Image is not None:
            try:
                with Image.open(temp_path) as image:
                    width, height = image.size
            except Exception:
                pass
        with self.lock:
            c = self.character(character_id)
            if not c:
                raise KeyError("Character not found")
            categories = self._validate_categories(character_id, categories, media_type)
            review_group = self.review_set_item(review_set_id) if review_set_id else None
            if review_set_id and (not review_group or review_group['character_id'] != character_id):
                raise ValueError('This Set is no longer under review. Reopen it before uploading.')
            for existing in (self.data.get("rapid_queue", []) if pending else self.data["media"]):
                if existing.get("character_id") == character_id and existing.get("sha256") == sha:
                    if review_group:
                        self._check_review_members(character_id, [existing['id']], review_set_id, review_group.get('target_set_id'))
                        target = self.set_item(review_group['target_set_id']) if review_group.get('target_set_id') else None
                        if not target or existing['id'] not in target['media_ids']:
                            self._append_review_members(review_group, [existing['id']])
                    self._source_observation(existing, source, original_name)
                    changed = True
                    if existing.get("media_type") == "video":
                        merged = list(dict.fromkeys(existing.get("categories", []) + categories))
                        if merged != existing.get("categories", []):
                            existing["categories"] = merged
                            changed = True
                        if not isinstance(existing.get("video_markers"), list) or len(existing.get("video_markers")) != 3:
                            existing["video_markers"] = [None, None, None]
                            changed = True
                        if existing.get("video_thumb_seconds") is None:
                            existing["video_thumb_seconds"] = 0.0
                            changed = True
                    else:
                        merged = list(dict.fromkeys(existing.get("categories", []) + categories))
                        if merged != existing.get("categories", []):
                            existing["categories"] = merged
                            changed = True
                    if changed:
                        self.save()
                    try:
                        temp_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    return existing, True

            media_id = uuid.uuid4().hex
            original_name = safe_component(Path(original_name).name, f"media-{media_id}")
            suffix = Path(original_name).suffix.lower()
            if not suffix:
                guessed = mimetypes.guess_extension((content_type or "").split(";")[0].strip()) or ""
                suffix = guessed
                original_name += suffix

            char_folder = self.media_dir / safe_component(c["name"], "Character")
            char_folder.mkdir(parents=True, exist_ok=True)
            stored_name = f"{media_id}_{original_name}"
            destination = char_folder / stored_name
            shutil.move(str(temp_path), destination)
            try:
                file_bytes = destination.stat().st_size
            except Exception:
                file_bytes = None

            # Import completion must not wait for image decoding/resizing. The media endpoint
            # already falls back to the original while thumb_rel is empty, and a background
            # worker fills in the thumbnail shortly after the successful import response.
            thumb_rel = None
            video_markers = [None, None, None]
            video_thumb_seconds = None
            if media_type == "video":
                # Video thumbnails are captured from the exact frame chosen in the browser.
                video_thumb_seconds = 0.0

            item = {
                "id": media_id,
                "character_id": character_id,
                "original_name": original_name,
                "stored_rel": destination.relative_to(self.root).as_posix(),
                "thumb_rel": thumb_rel,
                "media_type": media_type,
                "content_type": content_type,
                "categories": categories,
                "in_all": media_type != "video" and (not categories or self._main_categories({"character_id": character_id, "categories": categories})),
                "in_videos": media_type == "video" and (not categories or self._main_categories({"character_id": character_id, "categories": categories})),
                "favorite": False,
                "featured": False,
                "in_review": False,
                "in_purgatory": False,
                "crop_top": 0.0,
                "crop_bottom": 0.0,
                "sha256": sha,
                "source": source,
                "video_markers": video_markers,
                "video_thumb_seconds": video_thumb_seconds,
                "file_bytes": file_bytes,
                "width": width,
                "height": height,
                "created_at": now_iso(),
            }
            if not pending:
                item["main_added_at"] = item["created_at"]
            if media_type == 'image' and width and height:
                item['thumbnail_pending'] = True
            item['category_added_at'] = {key:item['created_at'] for key in categories}
            if review_group:
                self._append_review_members(review_group, [media_id])
            if review_group or source.get("organizer_pending"):
                item["in_all"]=False;item["in_videos"]=False;item.pop("main_added_at",None)
            self._apply_resolution_flag(item)
            self.data.setdefault("rapid_queue" if pending else "media", []).append(item)
            try:
                self.save()
            except Exception:
                if review_group:
                    destination.unlink(missing_ok=True)
                raise
            if media_type == "image":
                self._queue_image_thumbnail(destination, media_id, c["name"])
            return item, False

    def cleanup_upload_orphans(self) -> None:
        # Called only after binding the port: a second companion must not remove
        # uploads belonging to the instance that is already running.
        for orphan in self._upload_dir.glob("*.part"):
            orphan.unlink(missing_ok=True)

    def _expire_uploads(self) -> None:
        # On-demand cleanup only: no idle polling or network activity.
        cutoff = time.monotonic() - 3600
        for token, job in list(self._uploads.items()):
            if job["touched"] < cutoff:
                (self._upload_dir / f"{token}.part").unlink(missing_ok=True)
                del self._uploads[token]

    def chunk_upload(self, token: str, action: str, body: dict[str, Any]) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,96}", token):
            raise ValueError("Invalid upload ID")
        with self._upload_lock:
            self._expire_uploads()
            temp = self._upload_dir / f"{token}.part"
            job = self._uploads.get(token)
            if action == "cancel":
                if job and job["state"] == "done":
                    return {"state": "done"}
                temp.unlink(missing_ok=True)
                # A cancellation may arrive before a delayed start request.
                self._uploads[token] = {"state": "canceled", "touched": time.monotonic()}
                return {"state": "canceled"}
            if job and job["state"] == "canceled":
                raise ValueError("Import canceled")
            if action == "start":
                size = body.get("size")
                if type(size) is not int or size <= 0 or size > 16 * 1024**3:
                    raise ValueError("File must be between 1 byte and 16 GiB")
                meta = {k: body.get(k) for k in ("character_id", "filename", "size", "content_type", "categories", "source_url", "pending_review")}
                if job:
                    if job["meta"] != meta:
                        raise ValueError("Upload ID already belongs to another file")
                    job["touched"] = time.monotonic()
                    return {"offset": job["offset"], "state": job["state"]}
                if sum(j["state"] == "receiving" for j in self._uploads.values()) >= 32:
                    raise ValueError("Too many unfinished uploads; cancel or restart the companion")
                if not isinstance(meta["filename"], str) or not meta["filename"]:
                    raise ValueError("Uploaded file has no filename")
                content_type = str(meta["content_type"] or "")
                if not content_type.startswith(("image/", "video/")):
                    content_type = mimetypes.guess_type(meta["filename"])[0] or ""
                if not content_type.startswith(("image/", "video/")):
                    raise ValueError("Only image and video files are supported")
                source_url = str(meta["source_url"] or "")
                if source_url and urllib.parse.urlparse(source_url).scheme not in ("http", "https"):
                    raise ValueError("Only http:// and https:// source URLs are supported")
                with self.lock:
                    if not self.character(str(meta["character_id"])):
                        raise KeyError("Character not found")
                self._upload_dir.mkdir(parents=True, exist_ok=True)
                temp.touch(exist_ok=False)
                job = {"state": "receiving", "meta": meta, "content_type": content_type,
                       "offset": 0, "touched": time.monotonic(), "started": time.perf_counter()}
                self._uploads[token] = job
                self.last_import_debug = {"state": "receiving", "filename": meta["filename"], "received_bytes": 0, "file_bytes": size}
                return {"offset": 0, "state": "receiving"}
            if not job:
                raise ValueError("Upload expired or companion restarted; please retry saving")
            job["touched"] = time.monotonic()
            if action == "chunk":
                if job["state"] != "receiving":
                    raise ValueError("Upload is already complete")
                offset = body.get("offset")
                encoded = body.get("data")
                if type(offset) is not int or offset < 0 or not isinstance(encoded, str) or len(encoded) > 22400000:
                    raise ValueError("Invalid upload chunk")
                data = base64.b64decode(encoded, validate=True)
                if not data or len(data) > 16 * 1024**2 or hashlib.sha256(data).hexdigest() != body.get("sha256"):
                    raise ValueError("Upload chunk integrity check failed")
                end = offset + len(data)
                if end > job["meta"]["size"] or offset > job["offset"]:
                    raise ValueError("Upload chunk is out of order or exceeds file size")
                with temp.open("r+b") as output:
                    output.seek(offset)
                    if offset < job["offset"]:
                        # Lost acknowledgments can safely retry an identical chunk.
                        if end > job["offset"] or output.read(len(data)) != data:
                            raise ValueError("Retry does not match previously received bytes")
                    else:
                        output.write(data)
                        job["offset"] = end
                self.last_import_debug = {"state": "receiving", "filename": job["meta"]["filename"],
                                          "received_bytes": job["offset"], "file_bytes": job["meta"]["size"]}
                return {"offset": job["offset"]}
            if action == "finish":
                if job["state"] == "done":
                    return job["result"]
                if job["offset"] != job["meta"]["size"] or temp.stat().st_size != job["offset"]:
                    raise ValueError("Upload is incomplete")
                meta = job["meta"]
                self.last_import_debug = {"state": "registering", "filename": meta["filename"], "file_bytes": job["offset"]}
                source = {"kind": "url", "url": meta["source_url"]} if meta["source_url"] else {"kind": "local", "original_name": meta["filename"]}
                item, duplicate = self._register_file(temp, meta["filename"], str(meta["character_id"]),
                    meta["categories"] if isinstance(meta["categories"], list) else [], source, job["content_type"], pending=meta.get("pending_review") is True)
                job["result"] = {"item": item, "duplicate": duplicate}
                job["state"] = "done"
                self.last_import_debug = {"state": "done", "recorded_at_epoch_ms": int(time.time()*1000),
                    "filename": meta["filename"], "file_bytes": job["offset"], "duplicate": duplicate,
                    "debug_timing_ms": {"chunked_total": round((time.perf_counter()-job["started"])*1000, 1)}}
                return job["result"]
            raise ValueError("Unknown upload action")

    def import_bytes(
        self,
        payload: bytes,
        original_name: str,
        character_id: str,
        categories: list[str],
        source: dict[str, Any],
        content_type: str | None,
    ) -> tuple[dict[str, Any], bool]:
        temp_dir = self.root / ".incoming"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp = temp_dir / f"{uuid.uuid4().hex}.part"
        with temp.open("wb") as f:
            f.write(payload)
        return self._register_file(temp, original_name, character_id, categories, source, content_type)

    def import_bytes_profiled(
        self,
        payload: bytes,
        original_name: str,
        character_id: str,
        categories: list[str],
        source: dict[str, Any],
        content_type: str | None,
        *, review_set_id: str | None = None,
    ) -> tuple[dict[str, Any], bool, dict[str, float]]:
        timing: dict[str, float] = {}
        backend_started = time.perf_counter()
        temp_dir = self.root / ".incoming"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp = temp_dir / f"{uuid.uuid4().hex}.part"

        phase = time.perf_counter()
        with temp.open("wb") as f:
            f.write(payload)
            f.flush()
        timing["temp_write"] = round((time.perf_counter() - phase) * 1000, 1)

        phase = time.perf_counter()
        try:
            item, duplicate = self._register_file(temp, original_name, character_id, categories, source, content_type, review_set_id=review_set_id)
        finally:
            temp.unlink(missing_ok=True)
        timing["register"] = round((time.perf_counter() - phase) * 1000, 1)
        timing["backend_total"] = round((time.perf_counter() - backend_started) * 1000, 1)
        return item, duplicate, timing

    def performance_probe(self) -> dict[str, Any]:
        # Small explicit local-disk probe used only by the diagnostics endpoint. It does not
        # alter library.json or any media. This helps distinguish loopback/Tampermonkey delay
        # from Windows Defender/OneDrive/disk latency in the managed library directory.
        incoming = self.root / ".incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        probe = incoming / f"diag-{uuid.uuid4().hex}.tmp"
        payload = b"\0" * (2 * 1024 * 1024)
        result: dict[str, Any] = {
            "library_root": str(self.root),
            "root_mentions_onedrive": "onedrive" in str(self.root).casefold(),
            "media_count": len(self.data.get("media", [])),
            "library_json_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "probe_bytes": len(payload),
        }
        try:
            phase = time.perf_counter()
            with probe.open("wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            result["write_fsync_ms"] = round((time.perf_counter() - phase) * 1000, 1)

            phase = time.perf_counter()
            h = hashlib.sha256()
            with probe.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            result["read_hash_ms"] = round((time.perf_counter() - phase) * 1000, 1)

            phase = time.perf_counter()
            probe.unlink(missing_ok=True)
            result["delete_ms"] = round((time.perf_counter() - phase) * 1000, 1)
        finally:
            try:
                probe.unlink(missing_ok=True)
            except Exception:
                pass
        return result

    def download_url_preview(self, url: str) -> tuple[Path, str, str]:
        """Download to a temporary file without registering media or generating thumbnails."""
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("Only http:// and https:// URLs are supported")
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/152 Safari/537.36",
                "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,video/*,*/*;q=0.8",
            },
        )
        temp_dir = self.root / ".incoming"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp = temp_dir / f"{uuid.uuid4().hex}.part"
        max_bytes = 512 * 1024 * 1024
        total = 0
        try:
            with urllib.request.urlopen(req, timeout=45) as resp, temp.open("wb") as out:
                content_type = (resp.headers.get_content_type() or "application/octet-stream").lower()
                if not (content_type.startswith("image/") or content_type.startswith("video/")):
                    raise ValueError(f"URL did not return an image or video (content type: {content_type})")
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("Remote media is larger than 512 MB")
                    out.write(chunk)
                disp = resp.headers.get("Content-Disposition", "")
                filename = None
                match = re.search(r'filename\*?=(?:UTF-8\'\')?[\"\']?([^\"\';]+)', disp, re.I)
                if match:
                    filename = urllib.parse.unquote(match.group(1).strip())
                if not filename:
                    filename = Path(urllib.parse.unquote(parsed.path)).name or "download"
                if not Path(filename).suffix:
                    filename += mimetypes.guess_extension(content_type) or ""
            return temp, filename, content_type
        except Exception:
            try:
                temp.unlink(missing_ok=True)
            except Exception:
                pass
            raise

    def import_url(self, url: str, character_id: str, categories: list[str]) -> tuple[dict[str, Any], bool]:
        temp, filename, content_type = self.download_url_preview(url)
        try:
            return self._register_file(temp, filename, character_id, categories, {"kind": "url", "url": url}, content_type)
        finally:
            temp.unlink(missing_ok=True)

    def rotate_image(self, media_id, direction, expected_sha):
        if direction not in ('left', 'right') or not isinstance(expected_sha, str) or not re.fullmatch(r'[a-f0-9]{64}', expected_sha):
            raise ValueError('Choose a rotation for the current image.')
        with self.lock:
            item = self.media_item(media_id)
            if not item or item.get('media_type') != 'image':
                raise ValueError('Choose a saved image to rotate.')
            if item.get('sha256') != expected_sha:
                raise ValueError('The source changed. Reopen Edit Library before rotating.')
            path, _ = self.media_path(media_id)
            name = item['original_name']
        if Image is None:
            raise ValueError('Image rotation requires Pillow in the companion.')
        from PIL.PngImagePlugin import PngInfo
        turn = Image.Transpose.ROTATE_90 if direction == 'left' else Image.Transpose.ROTATE_270
        with Image.open(path) as source:
            # Save actual turned pixels, including the displayed EXIF orientation.
            # Lossless output avoids generation loss on repeated edits.
            output_format = 'TIFF' if source.format == 'TIFF' or source.mode in ('CMYK', 'F', 'LAB') else 'PNG'
            options = {}
            if source.info.get('icc_profile'):
                options['icc_profile'] = source.info['icc_profile']
            if source.info.get('dpi'):
                options['dpi'] = tuple(reversed(source.info['dpi']))
            if source.format == 'PNG':
                metadata = PngInfo()
                for key, value in source.text.items():
                    metadata.add_text(key, value)
                options['pnginfo'] = metadata
            count = getattr(source, 'n_frames', 1)
            frames, durations = [], []
            for index in range(count):
                source.seek(index)
                upright = ImageOps.exif_transpose(source)
                if not index and source.format != 'TIFF' and upright.info.get('exif'):
                    exif = upright.getexif()
                    exif.pop(274, None)
                    options['exif'] = exif.tobytes()
                if output_format == 'PNG' and (count > 1 or upright.mode in ('P', 'PA') or 'transparency' in upright.info):
                    upright = upright.convert('RGBA')
                frames.append(upright.transpose(turn))
                durations.append(source.info.get('duration', 0))
            if count > 1:
                options.update(save_all=True, append_images=frames[1:])
                if output_format == 'PNG':
                    poster = bool(source.info.get('default_image'))
                    options.update(duration=durations[1:] if poster else durations,
                                   loop=source.info.get('loop', 1), default_image=poster)
            output = io.BytesIO()
            frames[0].save(output, format=output_format, **options)
        suffixes = ('.tif', '.tiff') if output_format == 'TIFF' else ('.png',)
        filename = name if Path(name).suffix.lower() in suffixes else str(Path(name).with_suffix(suffixes[0]))
        return self.replace_media_bytes(output.getvalue(), filename, media_id, Image.MIME[output_format],
                                        rotation=direction, expected_sha=expected_sha)

    @TrackingJournal.action("manual")
    def replace_media_bytes(
        self,
        payload: bytes,
        original_name: str,
        media_id: str,
        content_type: str | None,
        *, rotation=None, expected_sha=None,
    ) -> dict[str, Any]:
        """Replace one image's source while retaining its stable media record.

        The media ID is intentionally preserved: categories, favorites, Review state,
        crop settings, set membership, cover references, and array position all point
        at that ID. Hashing happens before taking the library lock for the same reason
        as normal imports: replacing a large source must not pause metadata requests.
        """
        temp_dir = self.root / ".incoming"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp = temp_dir / f"{uuid.uuid4().hex}.replace"
        try:
            with temp.open("wb") as f:
                f.write(payload)
                f.flush()
            sha = self._hash_file(temp)
            with self.lock:
                item = self.media_item(media_id)
                if not item:
                    raise KeyError("Media not found")
                if item.get("media_type") != "image":
                    raise ValueError("Only images can have their source replaced")
                if expected_sha is not None and item.get('sha256') != expected_sha:
                    raise ValueError('The source changed. Reopen Edit Library before rotating.')
                owner = self.character(item.get("character_id", ""))
                if not owner:
                    raise KeyError("Character not found")
                for other in self.data["media"]:
                    if other.get("id") != media_id and other.get("character_id") == item.get("character_id") and other.get("sha256") == sha:
                        raise ValueError("That source image is already in this character's library")

                content_type = (content_type or "").split(";", 1)[0].strip().lower()
                if not content_type.startswith("image/"):
                    guessed, _ = mimetypes.guess_type(original_name)
                    content_type = guessed or content_type
                if not content_type.startswith("image/"):
                    raise ValueError("Only image files are supported for source replacement")

                if sha == item.get("sha256"):
                    return item
                old_path = self.root / item["stored_rel"]
                if not old_path.is_file() or self._hash_file(old_path) != item["sha256"]:
                    raise ValueError("The current source is missing or changed. Replacement stopped to protect Undo.")
                old = copy.deepcopy(item)
                before = {k: copy.deepcopy(item[k]) for k in self._replacement_fields if k in item}
                safe_name = safe_component(Path(original_name).name, f"image-{media_id}")
                if not Path(safe_name).suffix:
                    safe_name += mimetypes.guess_extension(content_type) or ".img"
                char_folder = self.media_dir / safe_component(owner["name"], "Character")
                char_folder.mkdir(parents=True, exist_ok=True)
                # Unique destinations also protect originals when names are identical.
                destination = char_folder / f"{media_id}_{uuid.uuid4().hex}_{safe_name}"
                os.replace(temp, destination)

                # Update only source-derived fields. All user/library relationships stay
                # on the same object, so its list position and set membership are stable.
                item["original_name"] = safe_name
                item["stored_rel"] = destination.relative_to(self.root).as_posix()
                item["thumb_rel"] = None
                item["content_type"] = content_type
                item["sha256"] = sha
                if rotation:
                    if item.get("replacement_override_sha") == expected_sha:
                        item["replacement_override_sha"] = sha
                else:
                    item["source"] = {"kind": "local", "original_name": safe_name}
                    item["in_all"] = bool(item.get("in_all", True))
                    item["needs_replacement"] = False
                    item["replacement_auto"] = False
                    item.pop("replacement_override_sha", None)
                item["width"] = item["height"] = None
                item["file_bytes"] = destination.stat().st_size
                if Image is not None:
                    try:
                        with Image.open(destination) as image:
                            item["width"], item["height"] = image.size
                    except Exception:
                        pass
                if not rotation:
                    self._apply_resolution_flag(item)
                try:
                    label = f"Rotate image {rotation}" if rotation else "Replace image source"
                    self._save_undo({"kind": "replace", "label": label, "media_id": media_id,
                                     "filename": str(old.get("original_name", "")) + " → " + safe_name,
                                     "before": before,
                                     "after": {k: copy.deepcopy(item[k]) for k in self._replacement_fields if k in item}})
                except Exception:
                    item.clear(); item.update(old)
                    # Both source files remain if persistence fails.
                    raise
                result = item
            self._queue_image_thumbnail(destination, media_id, owner["name"])
            return result
        finally:
            temp.unlink(missing_ok=True)

    def _validate_set_media(self, character_id: str, media_ids: list[Any]) -> list[str]:
        c = self.character(character_id)
        if not c:
            raise KeyError("Character not found")
        result: list[str] = []
        seen: set[str] = set()
        for raw in media_ids:
            media_id = str(raw or "").strip()
            if not media_id or media_id in seen:
                continue
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            if m.get("character_id") != character_id:
                raise ValueError("All collection media must belong to the selected character")
            seen.add(media_id)
            result.append(media_id)
        return result

    def _detach_set_members(self, character_id: str, media_ids: list[str], except_set_id: str | None = None, *, changed_at: str | None = None) -> None:
        member_ids = set(media_ids)
        if not member_ids:
            return
        stamp = changed_at or set_change_iso()
        kept_sets = []
        for item in self.data.get("sets", []):
            if item.get("kind", "set") != "set" or item.get("character_id") != character_id or item.get("id") == except_set_id:
                kept_sets.append(item)
                continue
            old_members = list(item.get("media_ids", []))
            new_members = [mid for mid in old_members if mid not in member_ids]
            if new_members != old_members:
                item["media_ids"] = new_members
                if item.get("cover_media_id") not in new_members:
                    item["cover_media_id"] = new_members[0] if new_members else None
                    item["cover_source"] = "auto"
                self._advance_set_recency(item,stamp)
            kept_sets.append(item)
        self.data["sets"] = kept_sets

    def review_set_item(self, ident):
        return next((s for s in self.data.get('review_sets', []) if s['id'] == ident), None)

    def review_sets(self, owner):
        with self.lock:
            if not self.character(owner):
                raise ValueError('Choose a character first.')
            return {'sets': copy.deepcopy([s for s in self.data.get('review_sets', []) if s['character_id'] == owner])}

    def _check_regular_additions(self, owner, additions):
        # Only new regular memberships need clearance. Keep existing overlaps editable.
        if additions and any(g['character_id'] == owner and additions.intersection(g['media_ids'])
                             for g in self.data.get('review_sets', [])):
            raise ValueError('A selected file is held. Check Sets under review before adding it to a regular Set.')

    def _check_review_members(self, owner, members, review_id=None, regular_id=None):
        selected = set(members)
        for table, permitted in (('sets', regular_id), ('review_sets', review_id)):
            for group in self.data.get(table, []):
                if (group['character_id'] == owner and group['id'] != permitted
                        and selected.intersection(group.get('media_ids', []))):
                    raise ValueError(f'A selected file already belongs to “{group["name"]}”. Review its membership first.')

    @TrackingJournal.action('manual')
    def edit_review_set(self, ident, body):
        with self.lock:
            group = self.review_set_item(ident)
            if not group:
                raise KeyError('Set under review no longer available')
            if body.get('review_revision') != group['review_revision']:
                raise ValueError('This Set changed. Reopen Sets under review before editing it.')
            owner = group['character_id']
            raw = body.get('media_ids', group['media_ids'])
            if not isinstance(raw, list):
                raise ValueError('Choose the files for this Set.')
            members = self._validate_set_media(owner, raw)
            self._check_review_members(owner, members, ident, group.get('target_set_id'))
            name = title_case_label(body.get('name', group['name']))
            if not name:
                raise ValueError('Enter a Set name.')
            cover = body.get('cover_media_id', group.get('cover_media_id'))
            source = body.get('cover_source', group.get('cover_source', 'unknown'))
            if source not in ('manual', 'auto', 'unknown'):
                raise ValueError('Invalid cover source.')
            if cover not in members:
                cover, source = next(iter(members), None), 'auto'
            details = self._set_details(body.get('aliases'), body.get('colors'), body.get('notes'))
            if 'categories' in body:
                details['categories'] = self._validate_set_categories(owner, body['categories'])
            name = self._unique_set_name(owner, name, ident)
            group.update(details)
            group.update(name=name, colors=set_name_colors(name, group.get('colors', [])), media_ids=members,
                         cover_media_id=cover, cover_source=source, updated_at=now_iso(), review_revision=uuid.uuid4().hex)
            self.save()
            return copy.deepcopy(group)

    @TrackingJournal.action('manual')
    def hold_set_additions(self, ident, media_ids, *, scan_undo=None):
        """Record proposed additions separately even when the destination is already a regular Set."""
        with self.lock:
            group = self.review_set_item(ident)
            target = self.set_item(ident)
            if not group and not target:
                raise KeyError('Choose an existing Set.')
            if not isinstance(media_ids, list) or not media_ids:
                raise ValueError('Select files for this Set.')
            owner = (group or target)['character_id']
            members = self._validate_set_media(owner, media_ids)
            current = set(target['media_ids']) if target else set()
            additions = [mid for mid in members if mid not in current]
            self._check_review_members(owner, additions, ident, ident if target else None)
            if not additions and not group:
                raise ValueError('These files already belong to the regular Set.')
            if not group:
                group = self._new_review_additions(target, now_iso())
                self.data.setdefault('review_sets', []).append(group)
            if self._append_review_members(group, additions):
                self._save_set_change(group, scan_undo)
            return copy.deepcopy(group)

    @staticmethod
    def _new_review_additions(target, stamp):
        ident = target['id']
        return {'id':ident, 'target_set_id':ident, 'character_id':target['character_id'], 'kind':'set',
                'name':target['name'], 'media_ids':[], 'cover_source':'auto', 'categories':[], 'favorite':False,
                'under_review':True, 'confirmed_at':stamp, 'created_at':stamp}

    @staticmethod
    def _append_review_members(group, additions):
        merged = list(dict.fromkeys(group['media_ids'] + additions))
        if group['media_ids'] == merged:
            return False
        group.update(media_ids=merged, cover_media_id=group.get('cover_media_id') or merged[0],
                     updated_at=now_iso(), review_revision=uuid.uuid4().hex)
        return True

    @TrackingJournal.action('manual')
    def promote_review_set(self, ident, revision):
        with self.lock:
            held = self.review_set_item(ident)
            regular = self.set_item(ident)
            if not held:
                if revision and regular and regular.get('promoted_review_revision') == revision:
                    return copy.deepcopy(regular)
                raise KeyError('Set under review no longer available')
            regular = self._promote_review_set(held, revision)
            self.save()
            return copy.deepcopy(regular)

    def _promote_review_set(self, held, revision):
        if not revision or revision != held['review_revision']:
            raise ValueError('This Set changed. Reopen Sets under review before promoting it.')
        owner, ident = held['character_id'], held['id']
        regular = self.set_item(ident)
        members = self._validate_set_media(owner, held['media_ids'])
        target_id = held.get('target_set_id')
        if bool(target_id) != bool(regular):
            raise ValueError('The original Set changed. Review the held files before continuing.')
        self._check_review_members(owner, members, ident, target_id)
        stamp = set_change_iso()
        if regular:
            previous = set(regular['media_ids'])
            members = [mid for mid in members if mid not in previous]
            regular['media_ids'] = regular['media_ids'] + members
            if held.get('organizer_member_order') and members:
                self.original_posts.order_sets([regular])
        else:
            regular = {key:value for key,value in held.items() if key not in ('review_revision','under_review')}
            self.data['sets'].append(regular)
        for mid in members:
            self.media_item(mid)['set_added_at'] = stamp
        self._advance_set_recency(regular,stamp)
        regular.update(promoted_at=stamp, promoted_review_revision=revision)
        self.data['review_sets'].remove(held)
        for receipts in self.data.get('organizer_review_links', {}).values():
            for receipt in receipts.values():
                if receipt['id'] == ident and receipt.get('disposition') == 'held':
                    receipt['disposition'] = 'promoted'
        return regular

    def _set_names(self, character_id, except_set_id=None):
        return {str(s.get("name", "")).strip().casefold()
                 for s in (*self.data.get("sets", []), *self.data.get("review_sets", []))
                 if s.get("character_id") == character_id and s.get("kind", "set") == "set"
                 and s.get("id") != except_set_id}

    @staticmethod
    def _numbered_set_name(name, names):
        pattern = re.compile(re.escape(name.casefold()) + r" ([0-9]+)$")
        suffix = max((int(m.group(1)) for n in names if (m := pattern.fullmatch(n))), default=0) + 1
        return f"{name} {suffix}"

    def _unique_set_name(self, character_id: str, name: str, except_set_id: str | None = None) -> str:
        names = self._set_names(character_id, except_set_id)
        return self._numbered_set_name(name, names) if name.casefold() in names else name

    @TrackingJournal.action("manual")
    def create_set(self, character_id: str, name: str, media_ids: list[Any], cover_media_id: Any = None, kind: str = "set", preserve_placement: bool = False, cover_source: Any = None, categories: Any = None, aliases: Any = None, colors: Any = None, notes: Any = None, *, under_review=False, review_id=None) -> dict[str, Any]:
        if kind != "set":
            raise ValueError("Only Sets are supported")
        name = title_case_label(name)
        if not name:
            raise ValueError("Set name cannot be empty")
        details = self._set_details(aliases, colors, notes)
        with self.lock:
            if not self.character(character_id):
                raise KeyError("Character not found")
            categories = self._validate_set_categories(character_id, [] if categories is None else categories)
            members = self._validate_set_media(character_id, list(media_ids or []))
            if under_review:
                if review_id is not None and not re.fullmatch(r'[0-9a-f]{32}', str(review_id)):
                    raise ValueError('Invalid review Set identity.')
                existing = self.review_set_item(review_id)
                if existing and existing['character_id'] == character_id and existing['media_ids'] == members:
                    return copy.deepcopy(existing)
                if existing or (review_id and self.set_item(review_id)):
                    raise ValueError('This Set was already changed. Reopen Sets under review.')
                self._check_review_members(character_id, members)
            name = self._unique_set_name(character_id, name)
            stamp = set_change_iso()
            if not under_review:
                self._check_regular_additions(character_id, set(members))
                self._detach_set_members(character_id, members, changed_at=stamp)
            joined_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            # Holding a shoot records its relationships without changing individual placement.
            for media_id in ([] if under_review else members):
                media = self.media_item(media_id)
                was_in_main = self._in_main(media) if media else False
                if media and (media.get("in_purgatory") or media.get("in_review")):
                    media["in_purgatory"] = False
                    media["in_review"] = False
                    media["in_videos" if media.get("media_type") == "video" else "in_all"] = self._main_categories(media) or bool(media.get("main_explicit"))
                elif kind == "set" and not preserve_placement and media and not self._main_categories(media) and not media.get("main_explicit"):
                    media["in_videos" if media.get("media_type") == "video" else "in_all"] = False
                if media:
                    media["set_added_at"] = joined_at
                    self._stamp_main_entry(media, was_in_main)
            cover = str(cover_media_id or "")
            if cover not in members:
                cover = members[0] if members else None
            item = {
                "id": uuid.uuid4().hex,
                "character_id": character_id,
                "name": name,
                "media_ids": members,
                "kind": kind,
                "categories": categories,
                "cover_media_id": cover,
                "cover_source": "manual" if cover_source == "manual" and str(cover_media_id or "") in members else "auto",
                "favorite": False,
                "created_at": stamp,
                "updated_at": stamp,
            }
            item.update(details)
            item["colors"]=set_name_colors(name,item.get("colors",[]))
            if under_review:
                item.update(id=review_id or item['id'], under_review=True, confirmed_at=stamp,
                            review_revision=uuid.uuid4().hex)
            self.data.setdefault("review_sets" if under_review else "sets", []).append(item)
            self.save()
            return copy.deepcopy(item) if under_review else item

    @TrackingJournal.action("manual")
    def update_set(self, set_id: str, name: Any = None, media_ids: Any = None, cover_media_id: Any = None, preserve_placement: bool = False, add_media_ids: Any = None, cover_source: Any = None, favorite: Any = None, categories: Any = None, remove_media_ids: Any = None, aliases: Any = None, colors: Any = None, notes: Any = None, in_purgatory: Any = None, possible_duo: Any = None, possible_evolution: Any = None, *, scan_undo=None) -> dict[str, Any]:
        if in_purgatory is not None and not isinstance(in_purgatory,bool):raise ValueError("Invalid Set Purgatory status")
        reminders = {}
        for field, value in (("possible_duo", possible_duo), ("possible_evolution", possible_evolution)):
            if value is not None:
                if not isinstance(value, bool):
                    raise ValueError("Set reminders must be true or false.")
                reminders[field] = value
        details = self._set_details(aliases, colors, notes)
        with self.lock:
            item = self.set_item(set_id)
            if not item:
                raise KeyError("Set not found")
            previous = item.copy()
            character_id = str(item.get("character_id", ""))
            kind = item.get("kind", "set")
            next_name = str(item.get("name", "")) if name is None else title_case_label(name)
            if not next_name:
                raise ValueError("Set name cannot be empty")
            next_name = self._unique_set_name(character_id, next_name, set_id)
            if cover_source is not None and cover_source not in ("manual", "auto", "unknown"):
                raise ValueError("Invalid cover source")
            if favorite is not None and not isinstance(favorite, bool):
                raise ValueError("Invalid set favorite")
            next_categories = item.get("categories", []) if categories is None else self._validate_set_categories(character_id, categories)
            previous_members = list(item.get("media_ids", []))
            previous_member_ids = set(previous_members)
            if remove_media_ids is not None:
                if media_ids is not None or add_media_ids is not None or not isinstance(remove_media_ids, list) or any(not isinstance(mid, str) for mid in remove_media_ids):
                    raise ValueError("Invalid Set removal")
                media_ids = [mid for mid in previous_members if mid not in remove_media_ids]
            if add_media_ids is not None:
                if media_ids is not None or not isinstance(add_media_ids, list):
                    raise ValueError("Invalid collection assignment")
                media_ids = previous_members + add_media_ids
            members = previous_members if media_ids is None else self._validate_set_media(character_id, list(media_ids or []))
            if media_ids is None:
                members = self._validate_set_media(character_id, members)
            assigned_ids = set(add_media_ids) if add_media_ids is not None else (set(members) - previous_member_ids if media_ids is not None else set())
            if remove_media_ids is not None:
                assigned_ids = set()
            stamp = set_change_iso()
            if kind == "set" and assigned_ids:
                additions = assigned_ids - previous_member_ids
                self._check_regular_additions(character_id, additions)
                self._detach_set_members(character_id, list(additions), except_set_id=set_id, changed_at=stamp)
            joined_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            for media_id in members:
                media = self.media_item(media_id)
                was_in_main = self._in_main(media) if media else False
                if media_id in assigned_ids and media and (media.get("in_purgatory") or media.get("in_review")):
                    media["in_purgatory"] = False
                    media["in_review"] = False
                    media["in_videos" if media.get("media_type") == "video" else "in_all"] = self._main_categories(media) or bool(media.get("main_explicit"))
                elif media_id not in previous_member_ids and kind == "set" and not preserve_placement and media and not self._main_categories(media) and not media.get("main_explicit"):
                    media["in_videos" if media.get("media_type") == "video" else "in_all"] = False
                if media:
                    if media_id not in previous_member_ids:
                        media["set_added_at"] = joined_at
                    self._stamp_main_entry(media, was_in_main)
            cover = str(item.get("cover_media_id", "")) if cover_media_id is None else str(cover_media_id or "")
            source = item.get("cover_source", "unknown")
            if cover not in members:
                cover = members[0] if members else None
                source = "auto"
            elif cover_source is not None:
                source = cover_source
            elif cover_media_id is not None and (cover != item.get("cover_media_id") or media_ids is None):
                source = "manual"
            item.update(details)
            item.update(reminders)
            if in_purgatory is not None:item["in_purgatory"] = in_purgatory
            item["categories"] = next_categories
            item["cover_source"] = source
            if favorite is not None:
                item["favorite"] = favorite
            item["name"] = next_name
            item["colors"]=set_name_colors(next_name,item.get("colors",[]))
            item["media_ids"] = members
            item["cover_media_id"] = cover
            if any(previous.get(key, default) != item.get(key, default) for key, default in (
                    ('name', ''), ('media_ids', []), ('cover_media_id', None), ('cover_source', 'unknown'),
                    ('categories', []), ('aliases', []), ('colors', []), ('notes', ''), ('favorite', False),
                    ('in_purgatory', False), ('possible_duo', False), ('possible_evolution', False))):
                self._advance_set_recency(item,stamp)
            self._release_set_members(previous_member_ids - set(members))
            self._save_set_change(item, scan_undo)
            return item

    @TrackingJournal.action("manual")
    def bulk_set_purgatory(self,body):
        with self.lock:
            ids=body.get('set_ids',[]);owner=body.get('character_id');held=body.get('in_purgatory')
            if not isinstance(ids,list) or not ids or len(ids)>10000 or any(not isinstance(i,str) for i in ids) or not isinstance(held,bool):raise ValueError('Choose Sets and their Purgatory status.')
            targets=[self.set_item(i) for i in dict.fromkeys(ids)]
            if any(not g or g.get('character_id')!=owner for g in targets):raise ValueError('Sets changed or belong to another girl. Refresh before saving.')
            stamp=set_change_iso()
            for group in targets:
                if bool(group.get('in_purgatory'))!=held:
                    group['in_purgatory']=held
                    self._advance_set_recency(group,stamp)
            self.save()
            return {'updated':len(targets),'in_purgatory':held}

    @TrackingJournal.action("manual")
    def bulk_set_categories(self, character_id: str, set_ids: Any, categories: Any, action: str) -> dict[str, Any]:
        with self.lock:
            if action not in ("add", "remove") or not isinstance(set_ids, list) or not set_ids or any(not isinstance(i, str) for i in set_ids):
                raise ValueError("Choose Sets and an add/remove action")
            categories = self._validate_set_categories(character_id, categories)
            targets = [self.set_item(i) for i in dict.fromkeys(set_ids)]
            if any(not s or s.get("character_id") != character_id for s in targets):
                raise ValueError("All Sets must belong to this character")
            before = [copy.deepcopy(s) for s in targets]
            for item in targets:
                current = item.get("categories", [])
                updated = list(dict.fromkeys(current + categories)) if action == "add" else [c for c in current if c not in categories]
                if updated != current:
                    item["categories"] = updated
                    self._advance_set_recency(item,set_change_iso())
            try:
                self.save()
            except Exception:
                for item, old in zip(targets, before):
                    item.clear(); item.update(old)
                raise
            return {"ok": True, "set_ids": list(dict.fromkeys(set_ids))}

    def _release_set_members(self, media_ids) -> None:
        for media_id in media_ids:
            media = self.media_item(media_id)
            if media and not media.get("in_review") and not media.get("in_purgatory") and not any(media_id in s.get("media_ids", []) for s in self.data.get("sets", [])):
                was_in_main = self._in_main(media)
                media["in_videos" if media.get("media_type") == "video" else "in_all"] = True
                self._stamp_main_entry(media, was_in_main)

    @TrackingJournal.action("manual")
    def delete_set(self, set_id: str) -> dict[str, Any]:
        with self.lock:
            item = self.set_item(set_id)
            if not item:
                raise KeyError("Set not found")
            self.data["sets"] = [s for s in self.data.get("sets", []) if s.get("id") != set_id]
            held = self.review_set_item(set_id)
            if held and held.pop('target_set_id', None):
                held.update(updated_at=now_iso(), review_revision=uuid.uuid4().hex)
            self._release_set_members(item.get("media_ids", []))
            self.save()
            return {"ok": True, "set_id": set_id}

    @TrackingJournal.action("manual")
    def set_categories(self, media_id: str, categories: list[str], in_all: Any = None, in_videos: Any = None) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            categories = self._validate_categories(m["character_id"], categories, m.get("media_type", "image"))
            video = m.get("media_type") == "video"
            flag = "in_videos" if video else "in_all"
            explicit = in_videos if video else in_all
            next_main = bool(m.get(flag, True)) if explicit is None else bool(explicit)
            changes = {"categories": categories, flag: next_main}
            if explicit is not None:
                changes["main_explicit"] = bool(explicit)
            if video:
                changes["in_all"] = False
            shortlisted = any(media_id in g.get('main_shortlist', {}) for g in self.data.get('sets', []))
            if self._main_categories({**m, "categories": categories}) and explicit is None and not shortlisted:
                changes[flag] = True
            # Only new assignments (or explicit Main) leave holding areas. Saving
            # unchanged categories or removing one must not silently release Review.
            added_categories = set(categories) - set(m.get("categories", []))
            if (m.get("in_purgatory") or m.get("in_review")) and (added_categories or explicit is True):
                main = self._main_categories({**m, "categories": categories}) or bool(changes.get("main_explicit", m.get("main_explicit")))
                changes.update({"in_purgatory": False, "in_review": False, flag: main})
            return self._change_media(m, changes, "Change video categories / All" if video else "Change categories / All")

    @TrackingJournal.action("manual")
    def set_favorite(self, media_id: str, favorite: bool) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            if bool(m.get("favorite")) == bool(favorite):
                return m
            return self._change_media(m, {"favorite": bool(favorite)}, "Change favorite")

    def clear_holding(self, media_id: str) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:raise KeyError('Media not found')
            # Explicitly leave both holding areas without promoting or changing sets.
            return self._change_media(m, {'in_review':False,'in_purgatory':False,'in_all':False,'in_videos':False,'main_explicit':False}, 'Remove from holding area')

    @TrackingJournal.action("manual")
    def set_review(self, media_id: str, in_review: bool) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            if bool(m.get("in_review")) == bool(in_review) and not (not in_review and bool(m.get("in_purgatory"))):
                return m
            if in_review:
                return self._change_media(m, {"in_review": True, "in_purgatory": False}, "Change Review status")
            # Keep the original import date; _change_media records entry into Main.
            return self._change_media(m, {"in_review": False, "in_purgatory": False, "in_all": m.get("media_type") != "video", "in_videos": m.get("media_type") == "video", "main_explicit": True}, "Promote from Review")

    @TrackingJournal.action("manual")
    def set_purgatory(self, media_id: str, in_purgatory: bool) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            target = bool(in_purgatory)
            changes = {"in_purgatory": target}
            if target:
                changes.update({"in_review": False, "in_all": False, "in_videos": False, "main_explicit": False})
            if all(m.get(key) == value for key, value in changes.items()):
                return m
            return self._change_media(m, changes, "Send to Purgatory" if target else "Restore from Purgatory")

    @TrackingJournal.action("manual")
    def set_crop(self, media_id: str, top: Any = 0.0, bottom: Any = 0.0) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            if m.get("media_type") != "image":
                raise ValueError("Only images can be cropped")
            try:
                top = float(top or 0.0)
            except Exception:
                top = 0.0
            try:
                bottom = float(bottom or 0.0)
            except Exception:
                bottom = 0.0
            top = max(0.0, min(0.89, top))
            bottom = max(0.0, min(0.89, bottom))
            total = top + bottom
            if total > 0.90:
                scale = 0.90 / total
                top *= scale
                bottom *= scale
            m["crop_top"] = round(top, 6)
            m["crop_bottom"] = round(bottom, 6)
            self.save()
            return m

    _video_post_sites = {'smg':'forum', 'famousboard':'forum', 'instagram':'instagram', 'x':'twitter'}

    @staticmethod
    def _video_post_source(origin):
        # Only an explicit publication day belongs here. No label, filename or ID estimates.
        if not isinstance(origin, dict) or not origin.get('post_id'):
            return None
        kind = origin.get('kind')
        site = origin.get('site')
        if kind == 'forum':
            key = str(origin.get('key') or '')
            if key.startswith('forum:famousboard:'):
                site = 'famousboard'
            elif key.startswith('forum:smg:'):
                site = 'smg'
            elif site not in ('smg','famousboard'):
                site = 'forum'
        elif kind in ('twitter','x'):
            site = 'x'
        elif kind == 'instagram':
            site = 'instagram'
        else:
            site = 'other'
        return dict(site=site, post_id=str(origin['post_id']), post_date=photo_day(origin.get('post_date')))

    @staticmethod
    def _video_origins(item):
        source = item.get('source') or {}
        yield source
        for parent in (source, item):
            if isinstance(parent, dict) and isinstance(parent.get('origins'), list):
                yield from parent['origins']

    def _video_post_item(self, media_id):
        item = self.media_item(media_id)
        if (not item or item.get('media_type') != 'video' or not _hash(item.get('sha256'))
                or not self.character(item['character_id'])):
            raise ValueError('Choose a Library video.')
        source = item.get('source', {})
        if (not isinstance(source, dict) or not isinstance(source.get('origins', []), list)
                or not isinstance(source.get('video_post_events', []), list)
                or not all(isinstance(e,str) for e in source.get('video_post_events', []))):
            raise ValueError('Check the saved video source before editing its posts.')
        return item

    def _video_post_history(self, item):
        import sqlite3
        # The snapshot selects the timeline, even after a full restore into a
        # different store. Historical observations never reactivate a post.
        ids = item.get('source', {}).get('video_post_events', [])
        if not ids:
            return []
        events = {}
        with closing(sqlite3.connect(self.tracking.path)) as db:
            for ident, at, raw in db.execute(
                    "SELECT id,at,payload FROM tracking_events WHERE kind='decision.video_post' AND entity=?",
                    (item['id'],)):
                events[ident] = (at, json.loads(raw))
        for event in self.data.get('_tracking_pending', []):
            if event['entity'] == item['id'] and event['kind'] == 'decision.video_post':
                events[event['id']] = (event['at'],event['payload'])
        history = []
        for ident in reversed(ids):
            at, decision = events.get(ident, (None, {}))
            if (decision.get('character_id') == item['character_id'] and decision.get('sha256') == item['sha256']
                    and decision.get('schema') == 1 and decision.get('actor') == 'manual'
                    and isinstance(decision.get('entry'),dict)):
                history.append(dict(id=ident, at=at, **decision['entry']))
        return history

    def _video_post_rows(self, item, history):
        records = {e['id']:e for e in history if e['action'] in ('record','correct')}
        rows = []
        editable = {}
        for origin in self._video_origins(item):
            info = self._video_post_source(origin)
            if not info:
                continue
            event_id = origin.get('evidence_event')
            event = records.get(event_id) if isinstance(event_id,str) else None
            manual = bool(event and origin.get('provenance') == 'user_verified_original_post'
                          and origin.get('verified_sha256') == item['sha256']
                          and not origin.get('media_key') and not origin.get('receipt_sha256')
                          and all(event.get(k) == v for k,v in info.items())
                          and any(o is origin for o in item.get('source',{}).get('origins',[])))
            if manual:
                editable[event_id] = origin
            rows.append(dict(info,id=event_id if manual else 'source-'+str(len(rows)),editable=manual))
        return rows, editable

    def _video_post_days(self, owner, post_ids, skip=None):
        # Another clip or photo from the same post may already establish its day.
        days = {}
        if post_ids:
            for item in self.data['media']:
                if item.get('character_id') != owner:
                    continue
                for origin in self._video_origins(item):
                    if (origin is skip or not isinstance(origin,dict)
                            or str(origin.get('post_id')) not in post_ids):
                        continue
                    row = self._video_post_source(origin)
                    if row and row['post_date']:
                        days.setdefault((row['site'],row['post_id']),set()).add(row['post_date'])
        return days

    def _video_post_view(self, item, history):
        posts, _ = self._video_post_rows(item, history)
        days = self._video_post_days(item['character_id'], {p['post_id'] for p in posts})
        for p in posts:
            p['conflict'] = len(days.get((p['site'],p['post_id']),())) > 1
        return dict(media_id=item['id'], character_id=item['character_id'], sha256=item['sha256'],
                    revision=self.revision, posts=posts, history=history)

    def video_posts(self, media_id):
        with self.lock:
            item = self._video_post_item(media_id)
            return self._video_post_view(item, self._video_post_history(item))

    @TrackingJournal.action('manual')
    def change_video_post(self, media_id, body):
        if not isinstance(body,dict) or body.get('action') not in ('record','correct','withdraw'):
            raise ValueError('Choose a single video post action.')
        action = body['action']
        fields = {'action','character_id','sha256','revision'}
        if action != 'record':
            fields.add('entry_id')
        if action != 'withdraw':
            fields.update(('site','post_id','post_date','verified'))
        if set(body) != fields:
            raise ValueError('Supply one complete post decision.')

        def current():
            item = self._video_post_item(media_id)
            if (body['revision'] != self.revision or body['character_id'] != item['character_id']
                    or body['sha256'] != item['sha256']):
                raise ValueError('Video or Library changed. Reopen the post list.')
            if not (item.get('stored_rel') or '').startswith('media/'):
                raise ValueError('Check the Library original before editing this post.')
            path = self._checkpoint_target(item['stored_rel'])
            if not path.is_file():
                raise ValueError('The original video is unavailable. Reconnect it before editing its posts.')
            stat = path.stat()
            return item, path, (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

        with self.lock:
            item, path, stamp = current()
            history = self._video_post_history(item)
            posts, editable = self._video_post_rows(item, history)
            old = None
            if action != 'record':
                key = body['entry_id']
                if not isinstance(key,str) or key not in editable:
                    raise ValueError('Only an active user-entered post on this video can be changed.')
                old = editable[key]
            if action == 'withdraw':
                info = self._video_post_source(old)
            else:
                site, post, day = body['site'], body['post_id'], body['post_date']
                if (body['verified'] is not True or not isinstance(site,str) or site not in self._video_post_sites
                        or not isinstance(post,str) or not re.fullmatch(
                            r'[A-Za-z0-9_-]{5,32}' if site == 'instagram' else r'[1-9][0-9]{0,18}', post)
                        or not photo_day(day)):
                    raise ValueError('Check the source, post ID and publication date, then confirm you verified the video.')
                info = dict(site=site, post_id=post, post_date=day)
                if old and self._video_post_source(old) == info:
                    raise ValueError('This post is unchanged.')
                days = self._video_post_days(item['character_id'], {post}, skip=old)
                if days.get((site,post),set()) - {day}:
                    raise ValueError('A different day is recorded for this post. Check the existing source first.')
                if any(p['site']==site and p['post_id']==post and p['post_date']==day for p in posts):
                    raise ValueError('This video already has that post and date.')

        # A large original must not hold the Library lock during verification.
        if self._hash_file(path) != body['sha256']:
            raise ValueError('The video bytes changed. Check the original before editing its posts.')
        with self.lock:
            latest, checked, after = current()
            if latest is not item or checked != path or after != stamp:
                raise ValueError('The video changed while checking the source. Reopen the post list.')
            entry = dict(info,action=action)
            if old:
                entry['entry_id'] = body['entry_id']
            event = self._tracking_event('decision.video_post', media_id, dict(
                schema=1, actor='manual', character_id=item['character_id'], sha256=item['sha256'],
                provenance='user_verified_original_post', entry=entry, previous=self._video_post_source(old)))
            source = item.setdefault('source',{})
            origins = source.setdefault('origins',[])
            if old:
                origins.remove(old)
            if action != 'withdraw':
                origins.append(dict(info,kind=self._video_post_sites[info['site']],
                                    provenance='user_verified_original_post', evidence_event=event['id'],
                                    verified_sha256=item['sha256']))
            source.setdefault('video_post_events',[]).append(event['id'])
            self._tracking_queue.append(event)
            self.save(media_ids={media_id})
            # The metadata and outbox are committed even if SQLite needs a retry.
            history.insert(0, dict(id=event['id'],at=event['at'],**entry))
            return self._video_post_view(item, history)

    @TrackingJournal.action("manual")
    def set_video_meta(self, media_id: str, thumb_seconds: float | None = None, markers: list[Any] | None = None) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            if m.get("media_type") != "video":
                raise ValueError("Selected media is not a video")
            changed = False
            if markers is not None:
                normalized = []
                for i in range(3):
                    value = markers[i] if i < len(markers) else None
                    if value in (None, "", False):
                        normalized.append(None)
                    else:
                        normalized.append(max(0.0, float(value)))
                if normalized != m.get("video_markers"):
                    m["video_markers"] = normalized
                    changed = True
            if thumb_seconds is not None:
                seconds = max(0.0, float(thumb_seconds))
                stored_path, _ = self.media_path(media_id, thumb=False)
                owner = self.character(m["character_id"])
                thumb_rel = self._make_video_thumbnail(stored_path, media_id, owner["name"] if owner else "Character", seconds)
                m["video_thumb_seconds"] = seconds
                if thumb_rel:
                    m["thumb_rel"] = thumb_rel
                changed = True
            if changed:
                self.save()
            return m

    def _video_references(self, media):
        """Only the immediate prior choice recorded for this clip can be restored."""
        current=media.get('video_match_frame')
        previous=None
        for entry in reversed(self.data.get('undo_history', [])):
            if (entry.get('media_id')==media['id'] and entry.get('kind')=='fields'
                    and 'video_match_frame' in entry.get('after',{})):
                if entry['after']['video_match_frame']==current:
                    previous=entry['before'].get('video_match_frame')
                break
        return current,previous

    def _missing_reference(self,media,ref):
        # Only rebuild an absent, canonical file belonging to this exact clip.
        # A different file (including a broken link) must never be replaced.
        if (not isinstance(ref,dict) or not _hash(ref.get('sha256'))
                or ref.get('video_sha256')!=media['sha256']
                or type(ref.get('seconds')) not in (int,float) or not 0<=ref['seconds']<=7*86400
                or not re.fullmatch('[0-9a-f]{32}',media['id'])):
            return None
        name=f"thumbnails/{media['id']}-match-{ref['sha256'][:16]}.jpg"
        if ref.get('stored_rel')!=name:return None
        try:
            path=self._checkpoint_target(name)
            if not path.exists():return path
        except (OSError,ValueError):
            pass
        return None

    def _first_missing_reference(self,media,current,prior):
        # A checkpoint retains every Undo reference. Only the immediate
        # previous choice may be selected again, even after an older file returns.
        seen=set()
        def missing(ref):
            if not isinstance(ref,dict) or not _hash(ref.get('sha256')) or ref['sha256'] in seen:return False
            seen.add(ref['sha256'])
            return self._missing_reference(media,ref) is not None
        if missing(current):return 'current',current
        if missing(prior):return 'previous',prior
        for entry in reversed(self.data.get('undo_history',[])):
            if entry.get('kind')!='fields' or entry.get('media_id')!=media['id']:continue
            for side in ('after','before'):
                ref=entry[side].get('video_match_frame')
                if missing(ref):return 'history',ref
        return None,None

    def _rebuild_reference(self,media,ref,frame,source,stamp):
        target=self._missing_reference(media,ref)
        if target is None:raise ValueError('The matching frame changed. Reopen the editor.')
        if (frame['seconds']!=ref['seconds'] or len(frame['image'])>12*1024*1024
                or hashlib.sha256(frame['image']).hexdigest()!=ref['sha256']):
            raise ValueError('Could not reproduce the exact picture. Recover it from a checkpoint.')
        target.parent.mkdir(exist_ok=True)
        staged=target.with_name('.frame-'+uuid.uuid4().hex+'.tmp')
        try:
            with staged.open('xb') as dst:
                dst.write(frame['image'])
                dst.flush()
                os.fsync(dst.fileno())
            if self._checkpoint_target(ref['stored_rel'])!=target or self._hash_file(staged)!=ref['sha256']:
                raise ValueError('The frame file changed. Reopen the editor.')
            now=source.stat()
            if (self._checkpoint_target(media['stored_rel'])!=source or not os.path.samestat(stamp,now)
                    or (now.st_mtime_ns,now.st_size)!=(stamp.st_mtime_ns,stamp.st_size)):
                raise ValueError('The original video changed. Reopen the editor.')
            # The same create-only publication as checkpoint restore.
            if os.name=='nt':os.rename(staged,target)
            else:os.link(staged,target)
        except OSError as error:
            raise ValueError('Could not restore the missing frame. Reopen the editor and check free space.') from error
        finally:staged.unlink(missing_ok=True)
        return {'rebuilt':True}

    def _reference_picture(self, media, ref):
        if ref is None:return None
        if not isinstance(ref,dict):raise ValueError('Invalid matching frame.')
        name=ref.get('stored_rel','')
        if (ref.get('video_sha256')!=media['sha256'] or not isinstance(name,str) or not name.startswith('thumbnails/')
                or not isinstance(ref.get('seconds'),(int,float)) or not 0<=ref['seconds']<=7*86400):
            raise ValueError('The matching frame does not belong to this clip.')
        path=self._checkpoint_target(name)
        if not path.is_file() or path.stat().st_size>12*1024*1024:
            raise ValueError('The saved frame is unavailable.')
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=ref.get('sha256'):
            raise ValueError('The saved frame has changed.')
        return dict(seconds=ref['seconds'],sha256=ref['sha256'],jpeg=base64.b64encode(data).decode('ascii'))

    @TrackingJournal.action("manual")
    def video_workflow(self,media_id,action,body):
        reference=action=='reference'
        op=body.get('action') if reference else None
        def key(ref):
            return {'seconds':ref['seconds'],'sha256':ref['sha256']} if ref else None
        with self.lock:
            media=self.media_item(media_id)
            if not media or media.get('media_type')!='video':raise ValueError('Choose a video.')
            original=copy.deepcopy(media);path=self.root/media['stored_rel']
            if reference:
                if not media.get('sha256') or body.get('video_sha256')!=media['sha256'] or body.get('character_id')!=media['character_id']:
                    raise ValueError('The video changed. Reopen the editor.')
                current,prior=self._video_references(media)
                if op in ('inspect','rebuild'):
                    role,missing=self._first_missing_reference(media,current,prior)
                if op=='inspect':
                    saved=None if role=='current' else self._reference_picture(media,current)
                    try:previous=None if role in ('current','previous') else self._reference_picture(media,prior)
                    except (OSError,ValueError):previous=None
                    result=dict(current=saved,previous=previous)
                    if missing:result['missing']=dict(role=role,**key(missing))
                    return result
                if op not in ('preview','save','restore','release','rebuild') or 'expected' not in body or body['expected']!=key(current):
                    raise ValueError('The matching frame changed. Reopen the editor.')
                if op=='release' and (not current or body.get('confirmed') is not True):
                    raise ValueError('Confirm release of the current matching frame.')
                if op=='rebuild':
                    # Capture the exact choice under the lock. The request supplies
                    # neither the output filename nor a trusted seek position.
                    rebuilding=copy.deepcopy(missing)
                    if not rebuilding or key(rebuilding)!=body.get('choice'):
                        raise ValueError('The matching frame changed. Reopen the editor.')
                path=self._checkpoint_target(media['stored_rel'])
                stamp=path.stat()
                action='frame'
            if action=='loop':
                loop=body.get('loop')
                if loop is not None:
                    if not isinstance(loop,dict):raise ValueError('Invalid loop.')
                    start,end=float(loop.get('start',-1)),float(loop.get('end',-1))
                    if not math.isfinite(start) or not math.isfinite(end) or not 0<=start<end<=7*86400:raise ValueError('Loop end must follow its start.')
                    loop={'start':start,'end':end}
                return self._change_media(media,{'video_loop':loop},'Change video loop')
        if action not in ('step','frame'):raise ValueError('Unknown video action.')
        if reference and op!='preview' and self._hash_file(path)!=original['sha256']:
            raise ValueError('The original video changed. No frame was saved.')
        if op=='rebuild':
            frame=video_frame_data(path,rebuilding['seconds'],self.root/'.video-tools',capture=True)
            # Exact repair is exceptional. Detect a replaced original even if
            # its timestamp and size were restored while decoding.
            if self._hash_file(path)!=original['sha256']:
                raise ValueError('The original video changed. No frame was restored.')
        elif op not in ('restore','release'):
            frame=video_frame_data(path,body.get('seconds',0),self.root/'.video-tools',int(body.get('direction',0)),capture=action=='frame')
        with self.lock:
            media=self.media_item(media_id)
            if not media or media['sha256']!=original['sha256'] or media['stored_rel']!=original['stored_rel']:raise ValueError('Video changed. Select a frame again.')
            if reference:
                now=path.stat()
                if (media['character_id']!=original['character_id'] or media.get('video_match_frame')!=current
                        or (stamp.st_size,stamp.st_mtime_ns,stamp.st_ino)!=(now.st_size,now.st_mtime_ns,now.st_ino)):
                    raise ValueError('The video or frame changed. Reopen the editor.')
                if op=='rebuild':
                    if self._first_missing_reference(media,*self._video_references(media))!=(role,rebuilding):
                        raise ValueError('The matching frame changed. Reopen the editor.')
                    return self._rebuild_reference(media,rebuilding,frame,path,stamp)
                if op=='release':
                    self._reference_picture(media,current)
                    return self._change_media(media,{'video_match_frame':None},'Release video matching frame')
                if op=='restore':
                    if not prior or key(prior)!=body.get('choice') or self._video_references(media)[1]!=prior:
                        raise ValueError('The previous frame is no longer available.')
                    self._reference_picture(media,prior)
                    self._reference_picture(media,current)
                    return self._change_media(media,{'video_match_frame':copy.deepcopy(prior)},'Restore video matching frame')
                chosen=dict(seconds=frame['seconds'],sha256=hashlib.sha256(frame['image']).hexdigest())
                if len(frame['image'])>12*1024*1024:
                    raise ValueError('This frame is too large to preview.')
                if op=='preview':
                    return dict(**chosen,jpeg=base64.b64encode(frame['image']).decode('ascii'))
                if chosen!=body.get('choice'):
                    raise ValueError('The decoded frame changed. Preview again before saving.')
                self._reference_picture(media,current)
            if action=='step':return frame
            directory=self.root/'thumbnails';directory.mkdir(exist_ok=True)
            digest=hashlib.sha256(frame['image']).hexdigest();target=directory/(media_id+'-match-'+digest[:16]+'.jpg')
            if reference:
                target=self._checkpoint_target(target.relative_to(self.root).as_posix())
                if target.exists():
                    if self._hash_file(target)!=digest:raise ValueError('An existing frame has changed.')
                else:
                    with target.open('xb') as f:f.write(frame['image'])
            else:target.write_bytes(frame['image'])
            return self._change_media(media,{'video_match_frame':{'seconds':frame['seconds'],'sha256':digest,'video_sha256':media['sha256'],
                'stored_rel':target.relative_to(self.root).as_posix()}},'Select video matching frame')

    def set_video_thumbnail_bytes(self, media_id: str, payload: bytes, content_type: str, seconds: float | None = None, automatic: bool = False) -> dict[str, Any]:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            if m.get("media_type") != "video":
                raise ValueError("Selected media is not a video")
            # A delayed automatic capture must never overwrite a manual choice.
            if automatic and m.get("thumb_rel"):
                return m
            if not payload or len(payload) > 12 * 1024 * 1024:
                raise ValueError("Thumbnail image is empty or too large")
            if content_type not in ("image/jpeg", "image/png", "image/webp"):
                raise ValueError("Unsupported thumbnail image format")
            owner = self.character(m.get("character_id", ""))
            folder = self.thumb_dir / safe_component(owner["name"] if owner else "Character", "Character")
            folder.mkdir(parents=True, exist_ok=True)
            ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[content_type]
            out = folder / f"{media_id}{ext}"
            # Remove an older generated thumbnail with a different extension.
            for candidate in folder.glob(f"{media_id}.*"):
                if candidate != out:
                    try:
                        candidate.unlink()
                    except Exception:
                        pass
            tmp = out.with_suffix(out.suffix + ".tmp")
            with tmp.open("wb") as f:
                f.write(payload)
            os.replace(tmp, out)
            m["thumb_rel"] = out.relative_to(self.root).as_posix()
            m["video_thumb_automatic"] = automatic
            if seconds is not None:
                m["video_thumb_seconds"] = max(0.0, float(seconds))
            self.save()
            return m

    @TrackingJournal.action("manual")
    def delete_media(self, media_id: str) -> None:
        with self.lock:
            m = self.media_item(media_id)
            if not m:
                raise KeyError("Media not found")
            previous_media, previous_sets = self.data["media"], self.data.get("sets", [])
            changes, next_sets = [], []
            stamp = set_change_iso()
            for item in previous_sets:
                if media_id not in item.get("media_ids", []):
                    next_sets.append(item)
                    continue
                updated = copy.deepcopy(item)
                updated["media_ids"] = [mid for mid in item.get("media_ids", []) if mid != media_id]
                if updated.get("cover_media_id") not in updated["media_ids"]:
                    updated["cover_media_id"] = next(iter(updated["media_ids"]), None)
                    updated["cover_source"] = "auto"
                self._advance_set_recency(updated,stamp)
                changes.append({"id": item["id"], "before": copy.deepcopy(item), "after": updated})
                next_sets.append(updated)
            entry = {"kind": "delete", "label": "Delete media", "media_id": media_id,
                     "filename": m.get("original_name", ""), "media": copy.deepcopy(m),
                     "index": previous_media.index(m), "sets": changes}
            self.data["media"] = [x for x in previous_media if x["id"] != media_id]
            self.data["sets"] = next_sets
            try:
                # Capture the actual saved Set, including derived Evolution and cover changes.
                self._refresh_set_metadata([change["after"] for change in changes])
                for change in changes:
                    change["after"] = copy.deepcopy(change["after"])
                self._save_undo(entry)
            except Exception:
                self.data["media"], self.data["sets"] = previous_media, previous_sets
                raise

    def media_path(self, media_id: str, thumb: bool = False) -> tuple[Path, str]:
        with self.lock:
            m = self.media_item(media_id) or self.rapid_item(media_id)
            if not m:
                raise KeyError("Media not found")
            rel = m.get("thumb_rel") if thumb else m.get("stored_rel")
            if thumb and not rel:
                rel = m.get("stored_rel")
            path = (self.root / rel).resolve()
            if self.root.resolve() not in path.parents and path != self.root.resolve():
                raise ValueError("Invalid media path")
            if not path.exists():
                raise FileNotFoundError("Media file is missing")
            if thumb and m.get("thumb_rel"):
                return path, mimetypes.guess_type(path.name)[0] or "image/webp"
            return path, m.get("content_type") or mimetypes.guess_type(path.name)[0] or "application/octet-stream"

    def grid_preview(self, media_id: str, requested_size: int) -> tuple[Path, str]:
        """On-demand sharp grid images. Never block metadata on image decoding."""
        size = next((n for n in (256, 512, 768, 1024) if n >= requested_size), 1024)
        with self.lock:
            item = self.media_item(media_id)
            if not item:
                raise KeyError("Media not found")
            # Video thumbnails preserve the chosen frame/crop. Browser captures
            # already keep full-resolution manual frames; never substitute a frame.
            video = item.get("media_type") == "video"
            source, content_type = self.media_path(media_id, thumb=video)
        if Image is None or not content_type.startswith("image/"):
            return self.media_path(media_id, thumb=True)
        info = source.stat()
        revision = hashlib.sha256(f"{source}:{info.st_mtime_ns}:{info.st_size}".encode()).hexdigest()[:20]
        folder = self.thumb_dir / "grid-previews" / media_id
        out = folder / f"{size}-{revision}.webp"
        if out.is_file():
            return out, "image/webp"
        # Only one extra decode at a time across tabs; ordinary originals and
        # edits keep their own request threads and do not take this lock.
        with self._preview_lock:
            if out.is_file():
                return out, "image/webp"
            folder.mkdir(parents=True, exist_ok=True)
            try:
                with Image.open(source) as im:
                    width, height = im.size
                    scale = min(1.0, size / max(1, min(width, height)), 2048 / max(width, height))
                    target = (max(1, round(width * scale)), max(1, round(height * scale)))
                    if im.format == "JPEG":
                        im.draft("RGB", (target[0] * 2, target[1] * 2))
                    im = ImageOps.exif_transpose(im) if ImageOps is not None else im.copy()
                    # Rotation may swap axes; preserve the source proportions.
                    ratio = min(1.0, size / max(1, min(im.size)), 2048 / max(im.size))
                    bounds = (max(1, round(im.width * ratio)), max(1, round(im.height * ratio)))
                    im.thumbnail(bounds, Image.Resampling.LANCZOS, reducing_gap=3.0)
                    if im.mode not in ("RGB", "RGBA"):
                        im = im.convert("RGBA" if "transparency" in im.info else "RGB")
                    tmp = out.with_suffix(".tmp")
                    im.save(tmp, "WEBP", quality=90, method=1)
                    os.replace(tmp, out)
                # Replace only obsolete revisions of this regenerable cache.
                for old in folder.glob("*.webp"):
                    if not old.name.endswith(f"-{revision}.webp"):
                        try:
                            old.unlink()
                        except OSError:
                            pass
                return out, "image/webp"
            except Exception:
                return self.media_path(media_id, thumb=True)

    def media_quality(self, media_id: str) -> dict[str, Any]:
        """Return lightweight source-size metadata for the selected media item."""
        with self.lock:
            item = self.media_item(media_id)
            if not item:
                raise KeyError("Media not found")
            source = self.root / str(item.get("stored_rel") or "")
            media_type = str(item.get("media_type") or "image")
        if not source.exists():
            raise FileNotFoundError("Media file not found")
        result: dict[str, Any] = {
            "media_id": media_id,
            "media_type": media_type,
            "file_bytes": source.stat().st_size,
            "width": None,
            "height": None,
        }
        if media_type == "image" and Image is not None:
            try:
                with Image.open(source) as image:
                    result["width"], result["height"] = image.size
            except Exception:
                pass
        return result

    def metadata_index_status(self) -> dict[str, Any]:
        with self.lock:
            return dict(self._metadata_index)

    def start_metadata_index(self, character_id: str | None = None, scan_quality: bool = False) -> dict[str, Any]:
        """Index existing source headers only when the user asks to sort by size."""
        with self.lock:
            if self._metadata_index_worker is not None and self._metadata_index_worker.is_alive():
                return dict(self._metadata_index)
            jobs = [
                (str(m.get("id") or ""), str(m.get("stored_rel") or ""), str(m.get("media_type") or "image"))
                for m in self.data.get("media", [])
                if m.get("stored_rel") and (not character_id or m.get("character_id") == character_id) and (
                    scan_quality or m.get("file_bytes") is None or
                    (m.get("media_type") == "image" and (m.get("width") is None or m.get("height") is None))
                )
            ]
            self._metadata_index = {"running": bool(jobs), "total": len(jobs), "processed": 0, "updated": 0}
            if not jobs:
                return dict(self._metadata_index)
            self._metadata_index_worker = threading.Thread(
                target=self._run_metadata_index, args=(jobs,), name="nai-metadata-index", daemon=True,
            )
            self._metadata_index_worker.start()
            return dict(self._metadata_index)

    @TrackingJournal.action("automatic")
    def _run_metadata_index(self, jobs: list[tuple[str, str, str]]) -> None:
        dirty = False
        try:
            for position, (media_id, stored_rel, media_type) in enumerate(jobs, start=1):
                source = (self.root / stored_rel).resolve()
                file_bytes = width = height = None
                try:
                    if source.exists() and self.root.resolve() in source.parents:
                        file_bytes = source.stat().st_size
                        if media_type == "image" and Image is not None:
                            # Image.open reads headers; it does not fully decode the source.
                            with Image.open(source) as image:
                                width, height = image.size
                except Exception:
                    pass
                with self.lock:
                    item = self.media_item(media_id)
                    changed = False
                    if item and item.get("stored_rel") == stored_rel:
                        if file_bytes is not None and item.get("file_bytes") != file_bytes:
                            item["file_bytes"] = file_bytes; changed = True
                        if width and height and (item.get("width") != width or item.get("height") != height):
                            item["width"] = width; item["height"] = height; changed = True
                        changed = self._apply_resolution_flag(item) or changed
                    dirty = dirty or changed
                    self._metadata_index["processed"] = position
                    if changed:
                        self._metadata_index["updated"] += 1
                    # Persist in batches, so a large library never performs one database
                    # rewrite per item and interruption still leaves useful progress.
                    if dirty and (position % 100 == 0 or position == len(jobs)):
                        self.save(); dirty = False
                time.sleep(0.003)
        finally:
            with self.lock:
                if dirty:
                    self.save()
                self._metadata_index["running"] = False

    def quality_settings(self) -> dict[str, Any]:
        with self.lock:
            return {"enabled": True, "min_pixels": 500000, **self.data.get("quality_settings", {})}

    @TrackingJournal.action("manual")
    def set_quality_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        threshold = body.get("min_pixels", 500000)
        if isinstance(threshold, bool) or not isinstance(threshold, int) or not 10000 <= threshold <= 100000000:
            raise ValueError("Threshold must be between 0.01 and 100 megapixels")
        if not isinstance(body.get("enabled", True), bool):
            raise ValueError("Enabled must be true or false")
        with self.lock:
            self.data["quality_settings"] = {"enabled": body.get("enabled", True), "min_pixels": threshold}
            self.save()
            return self.quality_settings()

    def _apply_resolution_flag(self, item: dict[str, Any]) -> bool:
        if item.get("media_type") != "image" or not item.get("width") or not item.get("height"):
            return False
        if item.get("replacement_override_sha") and item.get("replacement_override_sha") == item.get("sha256"):
            return False
        settings = self.quality_settings()
        low = settings["enabled"] and item["width"] * item["height"] < settings["min_pixels"]
        if low and not item.get("needs_replacement"):
            item["needs_replacement"] = True
            item["replacement_auto"] = True
            return True
        if not low and item.get("replacement_auto"):
            item["needs_replacement"] = False
            item["replacement_auto"] = False
            return True
        return False

    def character_stats(self, character_id: str) -> dict[str, Any]:
        with self.lock:
            character = self.character(character_id)
            if not character:
                raise KeyError("Character not found")
            media = [m for m in self.data["media"] if m.get("character_id") == character_id]
            sets = [g for g in self.data.get("sets", []) if g.get("character_id") == character_id and g.get("kind", "set") == "set"]
            in_sets = {id for group in sets for id in group.get("media_ids", [])}
            saved = [m for m in media if not m.get("in_review") and not m.get("in_purgatory")]
            def counts(items):
                return {"images": sum(m.get("media_type") == "image" for m in items),
                        "videos": sum(m.get("media_type") == "video" for m in items)}
            return {"name": character["name"], "saved": counts(saved),
                    "in_sets": counts([m for m in saved if m["id"] in in_sets]),
                    "outside_sets": counts([m for m in saved if m["id"] not in in_sets]),
                    "pending": counts([m for m in media if m.get("in_review") or m.get("in_purgatory")]),
                    "sets": len(sets), "needs_replacement": sum(bool(m.get("needs_replacement")) for m in saved),
                    "image_bytes": sum(m.get("file_bytes") or 0 for m in media if m.get("media_type") == "image"),
                    "video_bytes": sum(m.get("file_bytes") or 0 for m in media if m.get("media_type") == "video"),
                    "unknown_sizes": sum(m.get("file_bytes") is None for m in media)}


class StandaloneUI:
    """Download the verified standalone document on demand; keep an offline copy."""
    BASE = "https://raw.githubusercontent.com/bomboclaat12369/novelai-media-library/main/"
    MANIFEST_API = "https://api.github.com/repos/bomboclaat12369/novelai-media-library/contents/manifest.json"
    # Thirteen lossless native card frames exceed the former 12 MiB document cap.
    MAX_DOCUMENT_BYTES = 32 * 1024 * 1024

    def __init__(self, root: Path):
        self.directory = root / ".ui-cache"
        self.lock = threading.Lock()
        self.checked_at = 0.0
        self.cached: bytes | None = None

    def _download(self, url: str, limit: int, timeout: int = 20) -> bytes:
        if not url.startswith(self.BASE):
            raise ValueError("Untrusted standalone payload URL")
        if url.split("?", 1)[0] == self.BASE + "manifest.json":
            # Read the branch through the contents API instead of depending on
            # raw GitHub's cached branch resolution. Never redirect payload URLs.
            request = urllib.request.Request(
                self.MANIFEST_API + "?ref=main&_=" + str(time.time_ns()),
                headers={"User-Agent": "NovelAI-Media-Library", "Accept": "application/vnd.github.raw+json",
                         "Cache-Control": "no-cache, no-store", "Pragma": "no-cache"})
            try:
                with urllib.request.urlopen(request, timeout=min(timeout, 8)) as response:
                    data = response.read(limit + 1)
            except (OSError, urllib.error.URLError):
                # Unauthenticated API quotas and temporary outages must not
                # prevent updates through the existing verified download path.
                url = self.BASE + "manifest.json?_=" + str(time.time_ns())
            else:
                if len(data) > limit:
                    raise ValueError("Standalone manifest is too large")
                return data
        request = urllib.request.Request(url, headers={"User-Agent": "NovelAI-Media-Library", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Standalone payload is too large")
        return data

    def document(self, force: bool = False) -> bytes:
        with self.lock:
            cached_path = self.directory / "standalone.json"
            if self.cached is None and cached_path.exists():
                try:
                    saved = json.loads(cached_path.read_text(encoding="utf-8"))
                    body = base64.b64decode(saved["body"], validate=True)
                    if hashlib.sha256(body).hexdigest() == saved["sha256"]:
                        self.cached = body
                except Exception:
                    pass
            if not force and self.cached is not None and time.monotonic() - self.checked_at < 60:
                return self.cached
            try:
                manifest = json.loads(self._download(self.BASE + "manifest.json?_=" + str(time.time_ns()), 256 * 1024, 8))
                url, digest = manifest.get("standalone_url", ""), manifest.get("standalone_sha256", "")
                if not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise ValueError("The standalone update is not available yet. Please retry shortly.")
                if self.cached is None or hashlib.sha256(self.cached).hexdigest() != digest:
                    body = self._download(url, self.MAX_DOCUMENT_BYTES)
                    if hashlib.sha256(body).hexdigest() != digest:
                        raise ValueError("Standalone download verification failed")
                    self.directory.mkdir(parents=True, exist_ok=True)
                    temp = cached_path.with_suffix(".tmp")
                    temp.write_text(json.dumps({"sha256": digest, "body": base64.b64encode(body).decode("ascii")}), encoding="utf-8")
                    os.replace(temp, cached_path)
                    self.cached = body
            except Exception:
                if force or self.cached is None:
                    raise
            self.checked_at = time.monotonic()
            return self.cached


class UIUpdates:
    """On-demand verified downloads; idle clients wait on a condition, not GitHub."""
    def __init__(self, standalone: StandaloneUI):
        self.standalone = standalone
        self.condition = threading.Condition()
        self.check_lock = threading.Lock()
        self.checked_at = 0.0
        self.version = ""
        self.code = ""
        self.digest = ""
        self.activation = ""
        self.cursor = uuid.uuid4().hex
        self.error = ""

    def status(self, after: str | None = None) -> dict[str, Any]:
        with self.condition:
            if after == self.cursor:
                self.condition.wait_for(lambda: after != self.cursor, timeout=25)
            return {"version": self.version, "activation": self.activation, "cursor": self.cursor, "error": self.error}

    def _notify(self) -> None:
        with self.condition:
            self.cursor = uuid.uuid4().hex
            self.condition.notify_all()

    def check(self, force: bool = False) -> dict[str, Any]:
        with self.check_lock:
            if not force and self.version and time.monotonic() - self.checked_at < 60:
                return self.status()
            ui = self.standalone
            try:
                manifest = json.loads(ui._download(ui.BASE + "manifest.json?_=" + str(time.time_ns()), 256 * 1024, 10))
                version = str(manifest.get("userscript_payload_version", ""))
                standalone_version = str(manifest.get("standalone_version", version))
                digest = str(manifest.get("userscript_sha256", ""))
                html_digest = str(manifest.get("standalone_sha256", ""))
                parts = manifest.get("userscript_parts", [])
                if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}", version) or not re.fullmatch(r"[0-9a-f]{64}", digest) or not re.fullmatch(r"[0-9a-f]{64}", html_digest) or not isinstance(parts, list) or not 1 <= len(parts) <= 80:
                    raise ValueError("Invalid interface release manifest")
                if version == self.version and digest == self.digest and html_digest == getattr(self, 'html_digest', None):
                    self.checked_at = time.monotonic()
                    return self.status()
                cache = ui.directory / "coordinated-update.json"
                code_bytes = None
                if cache.exists():
                    try:
                        saved = json.loads(cache.read_text(encoding="utf-8"))
                        candidate = saved["code"].encode("utf-8")
                        if hashlib.sha256(candidate).hexdigest() == digest:
                            code_bytes = candidate
                    except Exception:
                        pass
                if code_bytes is None:
                    from concurrent.futures import ThreadPoolExecutor
                    with ThreadPoolExecutor(max_workers=4) as pool:
                        code_bytes = b"".join(pool.map(lambda url: ui._download(url, 4 * 1024 * 1024), parts))
                if hashlib.sha256(code_bytes).hexdigest() != digest:
                    raise ValueError("Interface verification failed; current version kept")
                html = ui._download(manifest.get("standalone_url", ""), ui.MAX_DOCUMENT_BYTES)
                if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}", standalone_version) or hashlib.sha256(html).hexdigest() != html_digest or f'data-nai-media-payload-version="{standalone_version}"'.encode() not in html:
                    raise ValueError("Standalone verification failed; current version kept")
                code = code_bytes.decode("utf-8")
                ui.directory.mkdir(parents=True, exist_ok=True)
                temp = cache.with_suffix(".tmp")
                temp.write_text(json.dumps({"code": code}), encoding="utf-8")
                os.replace(temp, cache)
                with ui.lock:
                    path = ui.directory / "standalone.json"
                    temp = path.with_suffix(".tmp")
                    temp.write_text(json.dumps({"sha256": html_digest, "body": base64.b64encode(html).decode("ascii")}), encoding="utf-8")
                    os.replace(temp, path)
                    ui.cached = html
                    ui.checked_at = time.monotonic()
                with self.condition:
                    self.code, self.digest, self.version = code, digest, version
                    self.html_digest = html_digest
                    self.error = ""
                    # An activation always refers to the version prepared at the time.
                    self.activation = ""
                    self.checked_at = time.monotonic()
                    self._notify()
            except Exception as error:
                with self.condition:
                    self.error = str(error)
                    self._notify()
                raise
            return self.status()

    def activate(self, version: str) -> dict[str, Any]:
        with self.condition:
            if not self.code or version != self.version:
                raise ValueError("The requested update is not prepared. Check for updates again.")
            self.activation = uuid.uuid4().hex
            self._notify()
            return self.status()

    def payload(self) -> dict[str, str]:
        with self.condition:
            if not self.code:
                raise ValueError("No verified update is ready")
            return {"version": self.version, "code": self.code, "sha256": self.digest}


class MediaHandler(BaseHTTPRequestHandler):
    server_version = "NovelAIMedia/1.0"

    @property
    def store(self) -> LibraryStore:
        return self.server.store  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep the GUI quiet; errors are returned to the caller.
        return

    def _origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        try:
            parsed = urllib.parse.urlparse(origin)
        except Exception:
            return False
        return (parsed.scheme == "https" and parsed.hostname in {"novelai.net", "www.novelai.net"}) or origin in {
            f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"
        }

    def _cors(self) -> None:
        origin = self.headers.get("Origin")
        if origin and self._origin_allowed():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Range")
        self.send_header("Access-Control-Expose-Headers", "Content-Length, Content-Range, Accept-Ranges")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")

    def _send_json(self, status: int, obj: Any) -> None:
        self._send_json_bytes(status, json_bytes(obj))

    def _send_json_bytes(self, status, body):
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Any:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length > 24 * 1024 * 1024:
            raise ValueError("JSON request is too large")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8") or "{}")

    def _read_raw(self, max_bytes: int = 24 * 1024 * 1024) -> bytes:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > max_bytes:
            raise ValueError("Request body is empty or too large")
        return self.rfile.read(length)

    def _read_multipart(self) -> dict[str, list[tuple[str | None, bytes, str | None]]]:
        ctype = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in ctype:
            raise ValueError("Expected multipart/form-data")
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 600 * 1024 * 1024:
            raise ValueError("Upload size is invalid or exceeds 600 MB")
        body = self.rfile.read(length)
        header = f"Content-Type: {ctype}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        msg = BytesParser(policy=email_policy).parsebytes(header + body)
        result: dict[str, list[tuple[str | None, bytes, str | None]]] = {}
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if not name:
                continue
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            content_type = part.get_content_type()
            result.setdefault(name, []).append((filename, payload, content_type))
        return result

    def _field_text(self, fields: dict[str, list[tuple[str | None, bytes, str | None]]], name: str, default: str = "") -> str:
        values = fields.get(name)
        if not values:
            return default
        return values[0][1].decode("utf-8", errors="replace")

    def _send_file_with_range(self, file_path: Path, content_type: str, preview_name: str | None = None) -> None:
        size = file_path.stat().st_size
        range_header = self.headers.get("Range", "")
        start = 0
        end = size - 1
        partial = False

        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self.send_response(416)
                self._cors()
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            start_text, end_text = match.groups()
            if not start_text and not end_text:
                self.send_response(416)
                self._cors()
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if start_text:
                start = int(start_text)
                end = int(end_text) if end_text else size - 1
            else:
                suffix = int(end_text)
                if suffix <= 0:
                    self.send_response(416)
                    self._cors()
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                suffix = min(suffix, size)
                start = size - suffix
                end = size - 1

            if start >= size or start < 0 or end < start:
                self.send_response(416)
                self._cors()
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            end = min(end, size - 1)
            partial = True

        length = max(0, end - start + 1)
        self.send_response(206 if partial else 200)
        self._cors()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        # An original may now be opened as a document on the companion origin.
        self.send_header("Content-Security-Policy", "sandbox")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Accept-Ranges", "bytes")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-store" if preview_name is not None else "private, max-age=86400")
        if preview_name is not None:
            self.send_header("X-NovelAI-Filename", urllib.parse.quote(preview_name, safe=""))
        self.end_headers()

        if self.command == "HEAD" or length <= 0:
            return

        with file_path.open("rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                remaining -= len(chunk)

    def _wardrobe_origin(self):
        host = self.headers.get('Host')
        return (host in {f'localhost:{self.server.server_port}', f'127.0.0.1:{self.server.server_port}'}
                and self.headers.get('Origin', 'http://' + host) == 'http://' + host
                and self.headers.get('Sec-Fetch-Site', 'same-origin') in ('same-origin', 'none'))

    def do_HEAD(self) -> None:
        try:
            path = urllib.parse.urlparse(self.path).path
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/(?:(thumb)|(original))", path)
            if not match:
                self.send_response(404)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            media_id = match.group(1)
            thumb = bool(match.group(2))
            file_path, content_type = self.store.media_path(media_id, thumb=thumb)
            self._send_file_with_range(file_path, content_type)
        except Exception:
            self.send_response(500)
            self._cors()
            self.send_header("Content-Length", "0")
            self.end_headers()

    def do_OPTIONS(self) -> None:
        if not self._origin_allowed():
            self.send_error(403)
            return
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        try:
            path = urllib.parse.urlparse(self.path).path
            block = re.fullmatch(r'/api/wardrobe/blocks/([a-zA-Z0-9_-]{1,128})/([0-9a-f]{64})', path)
            if block:
                if not self._wardrobe_origin():
                    self._send_json(403, {'error':'Local Library only'})
                    return
                try:
                    raw = self.store.blocked_outfit_preview(*block.groups())
                except (OSError, ValueError, RuntimeError):
                    self._send_json(404, {'error':'Archived reference unavailable'})
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'image/png')
                self.send_header('Content-Length', str(len(raw)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(raw)
                return
            asset = re.fullmatch(r'/api/wardrobe/assets/([0-9a-f]{64})',path)
            if asset:
                if not self._wardrobe_origin():
                    self._send_json(403, {'error':'Local Library only'})
                    return
                image = self.store.wardrobe_asset(asset.group(1))
                self._send_file_with_range(image, 'image/png')
                return
            if path in {"/", "/library", "/library/"}:
                # Bind the UI to loopback, including its browser Origin. Never serve
                # executable library pages to arbitrary Host names (DNS rebinding).
                if self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}:
                    self._send_json(403, {"error": "Host not allowed"})
                    return
                if self.headers.get("Host") == f"localhost:{self.server.server_port}":
                    self.send_response(302)
                    self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/library/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                try:
                    body = self.server.standalone.document()
                    status = 200
                except Exception:
                    status = 503
                    body = b'''<!doctype html><meta charset="utf-8"><title>NovelAI Media Library</title>
                    <body style="background:#11142c;color:#eee;font:16px system-ui;padding:40px">
                    <h2>The standalone library could not load yet.</h2>
                    <p>Keep the companion running. The first launch needs internet access to download the interface.</p>
                    <p>If the update was just published, wait a moment and retry.</p><a href="/library/" style="color:#bcb5ff">Retry</a></body>'''
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/review-sets":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.store.review_sets(query.get('character_id', [''])[0]))
                return
            if path == "/api/rapid-review":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.store.rapid_queue(query.get('character_id', [''])[0]))
                return
            if path == "/api/sets/match-status":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.store.outfit_matcher.status(query.get("id", [""])[0]))
                return
            if path == "/api/sets/matching-preferences":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.store.matching_preferences(query.get('character_id', [''])[0]))
                return
            if path == "/api/ui-update/status":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.server.ui_updates.status(query.get("after", [None])[0]))
                return
            if path == "/api/ui-update/payload":
                self._send_json(200, self.server.ui_updates.payload())
                return
            if path == "/api/quality/settings":
                self._send_json(200, self.store.quality_settings())
                return
            match = re.fullmatch(r"/api/characters/([0-9a-f]+)/stats", path)
            if match:
                self._send_json(200, self.store.character_stats(match.group(1)))
                return
            if path == "/api/library/revision":
                with self.store.lock:
                    self._send_json(200, {"revision": self.store.revision})
                return
            frame_match=re.fullmatch(r'/api/media/([0-9a-f]+)/matching-frame',path)
            if frame_match:
                with self.store.lock:
                    m=self.store.media_item(frame_match[1]);f=(m or {}).get('video_match_frame')
                    if not f or f.get('video_sha256')!=m['sha256']:raise ValueError('Select a matching frame first.')
                    frame_path=self.store.root/f['stored_rel']
                self._send_file_with_range(frame_path,'image/jpeg');return
            if path == '/api/missing-files/status':
                query=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200,self.store.missing_files.status(query.get('id',[None])[0],query.get('offset',[0])[0],query.get('limit',[100])[0]));return
            if path == "/api/diagnostics":
                self._send_json(200,self.store.diagnostics());return
            if path == "/api/storage-overview":
                self._send_json(200,self.store.storage_overview())
                return
            if path == "/api/checkpoints":
                self._send_json(200,self.store.checkpoint_list());return
            if path == "/api/health":
                self._send_json(200, {"ok": True, "version": API_VERSION, "duplicate_review": 1, "standalone_library": True, "coordinated_updates": True, "independent_updates": True, "set_categories": True, "set_removal": True, "sets_under_review": True, "set_preferences": True, "character_profiles": True, "image_set_battles": True, "outfit_matching": True, "outfit_library_scan": True, "photoshoot_matching": True, "persistent_rapid_review": True, "organizer_individual_imports": True, "set_examples": True, "resolution_flags": True, "mixed_collections": True, "video_set_only": True, "chunked_uploads": True, "automatic_video_thumbnails": True, "undo_history": True, "replacement_flags": True, "featured_flags": True, "library_root": str(self.store.root)})
                return
            if path == "/api/duplicate-review/catalog":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.store.duplicate_catalog(
                    query.get("character_id", [""])[0], placement_only=query.get("view") == ["placement"]))
                return
            if path == "/api/duplicate-review/item":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.store.duplicate_item(query.get("media_id", [""])[0], query.get("library_id", [""])[0]))
                return
            if path == "/api/duplicate-review/operation":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200, self.store.duplicate_operation(query.get("operation", [""])[0], query.get("library_id", [""])[0]))
                return
            if path == "/api/diagnostics/last-import":
                payload = dict(self.store.last_import_debug) if self.store.last_import_debug else {"state": "none"}
                self._send_json(200, payload)
                return
            if path == "/api/diagnostics/performance":
                self._send_json(200, self.store.performance_probe())
                return
            if path == "/api/undo":
                self._send_json(200, self.store.undo_history())
                return
            if path == "/api/tracking/status":
                self._send_json(200,self.store.tracking.diagnostics());return
            if path == "/api/library":
                self._send_json_bytes(200, self.store.public_library_bytes())
                return
            if path == '/api/organizer/latest':
                if not self._wardrobe_origin():
                    self._send_json(403, {'error':'Local Library only'})
                    return
                query=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200,self.store.organizer_latest(query.get('character_id',[''])[0]))
                return
            if path == "/api/photo-dates":
                if not self._wardrobe_origin():
                    self._send_json(403, {'error':'Local Library only'})
                    return
                query=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._send_json(200,self.store.photo_dates(query.get('character_id',[''])[0]))
                return
            if path == "/api/media/metadata-index":
                self._send_json(200, self.store.metadata_index_status())
                return
            match = re.fullmatch(r'/api/post-previews/([0-9a-f]{32})', path)
            if match:
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                image = self.store.original_posts.preview(match[1], query.get('size') == ['large'])
                if image is None:
                    self._send_json(404, {'error': 'The recorded source photo is unavailable.'})
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Content-Length', str(len(image)))
                self.send_header('Cache-Control', 'private, max-age=300')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(image)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/video-posts", path)
            if match:
                if not self._wardrobe_origin():
                    self._send_json(403, {'error':'Local Library only'})
                    return
                try:
                    self._send_json(200, self.store.video_posts(match[1]))
                except ValueError as error:
                    self._send_json(400, {'error':str(error)})
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/post-history", path)
            if match:
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                try:
                    view = self.store.original_posts.view(match[1], query.get('post', [None])[0], query.get('offset', [None])[0])
                except KeyError:
                    self._send_json(404, {'error': 'This photo is no longer in the Library.'})
                    return
                except ValueError as error:
                    self._send_json(400, {'error': str(error)})
                    return
                view['organizer'] = running_post_organizer() if view['page'] and view['page']['workbench'] else None
                self._send_json(200, view)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/quality", path)
            if match:
                self._send_json(200, self.store.media_quality(match.group(1)))
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/(?:(thumb)|(original))", path)
            if match:
                media_id = match.group(1)
                thumb = bool(match.group(2))
                requested = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("size", ["0"])[0]
                size = int(requested) if str(requested).isdigit() else 0
                if thumb and size > 0 and not self.store.rapid_item(media_id):
                    file_path, content_type = self.store.grid_preview(media_id, size)
                else:
                    file_path, content_type = self.store.media_path(media_id, thumb=thumb)
                self._send_file_with_range(file_path, content_type)
                return
            self._send_json(404, {"error": "Not found"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_POST(self) -> None:
        if not self._origin_allowed():
            self._send_json(403, {"error": "Origin not allowed"})
            return
        try:
            path = urllib.parse.urlparse(self.path).path
            if path in ('/api/wardrobe/open', '/api/wardrobe/save', '/api/wardrobe/drafts',
                        '/api/wardrobe/preview', '/api/wardrobe/decide', '/api/wardrobe/search', '/api/wardrobe/queue'):
                if not self._wardrobe_origin() or self.headers.get('X-Library-Wardrobe') != '1':
                    self._send_json(403, {'error':'Local Library only'})
                    return
                body = self._read_json()
                if not isinstance(body, dict):
                    raise ValueError('Invalid outfit')
                if path.endswith('/preview'):
                    raw, mime = self.store.wardrobe_preview(body)
                    self.send_response(200)
                    self.send_header('Content-Type', mime)
                    self.send_header('Content-Length', str(len(raw)))
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.end_headers()
                    self.wfile.write(raw)
                elif path == '/api/wardrobe/queue':
                    self._send_json(200, self.store.outfit_queue(body))
                elif path.endswith('/search'):
                    self._send_json(200, self.store.wardrobe_search())
                elif path.endswith('/drafts'):
                    self._send_json(200, self.store.wardrobe_drafts(body))
                elif path.endswith('/decide'):
                    self._send_json(200, self.store.decide_outfit(body))
                else:
                    self._send_json(200, self.store.wardrobe(body, opening=path.endswith('/open')))
                return
            if path in ('/api/missing-files/start','/api/missing-files/stop','/api/missing-files/recover'):
                body=self._read_json();finder=self.store.missing_files
                result=finder.start(body) if path.endswith('/start') else finder.stop(body.get('job_id')) if path.endswith('/stop') else finder.recover(body)
                self._send_json(200,result);return
            if path == '/api/tracking/import':
                self._send_json(200,self.store.tracking_import(self._read_json()));return
            if path == '/api/organizer/receipt':
                if not self._wardrobe_origin():
                    self._send_json(403, {'error':'Local Library only'})
                    return
                self._send_json(200,self.store.organizer_receipt(self._read_json()))
                return
            if path in ('/api/organizer/preview','/api/organizer/import','/api/organizer/apply','/api/checkpoints/create','/api/checkpoints/preview','/api/checkpoints/restore'):
                methods={'/api/organizer/preview':self.store.organizer_preview,'/api/organizer/import':self.store.organizer_import,
                    '/api/organizer/apply':self.store.organizer_apply,'/api/checkpoints/create':self.store.create_checkpoint,
                    '/api/checkpoints/preview':self.store.checkpoint_preview,'/api/checkpoints/restore':self.store.checkpoint_restore}
                self._send_json(200,methods[path](self._read_json()));return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/video-posts", path)
            if match:
                if not self._wardrobe_origin():
                    self._send_json(403, {'error':'Local Library only'})
                    return
                body = json.loads(self._read_raw(4096).decode('utf-8'))
                self._send_json(200, self.store.change_video_post(match[1],body))
                return
            video_match=re.fullmatch(r'/api/media/([0-9a-f]+)/video-(loop|step|frame|reference)',path)
            if video_match:
                self._send_json(200,self.store.video_workflow(video_match[1],video_match[2],self._read_json()));return
            if path == "/api/duplicate-review/replace":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                field = lambda key: query.get(key, [""])[0]
                self._send_json(200, self.store.duplicate_replace(self._read_raw(256 * 1024 * 1024), field("name"),
                    field("media_id"), field("expected_sha"), field("operation"), field("library_id")))
                return
            if path == "/api/duplicate-review/undo":
                body = self._read_json()
                self._send_json(200, self.store.duplicate_undo(str(body.get("operation", "")), str(body.get("library_id", ""))))
                return
            if path in {"/api/duplicate-review/cleanup", "/api/duplicate-review/cleanup-status", "/api/duplicate-review/cleanup-undo"}:
                body = self._read_json()
                args = (str(body.get("operation", "")), str(body.get("library_id", "")))
                if path.endswith("cleanup-status"):
                    result = self.store.duplicate_cleanup_status(*args)
                elif path.endswith("cleanup-undo"):
                    result = self.store.duplicate_cleanup_undo(*args)
                else:
                    result = self.store.duplicate_cleanup(*args, body.get("selection"))
                self._send_json(200, result)
                return
            if path == "/api/standalone/check":
                body = self.server.standalone.document(force=True)
                version = re.search(rb'data-nai-media-payload-version="([0-9.]+)"', body)
                if not version:
                    raise ValueError("Standalone version is missing")
                self._send_json(200, {"version": version.group(1).decode("ascii")})
                return
            if path == "/api/set-categories":
                body = self._read_json()
                self._send_json(200, self.store.add_set_category(str(body.get("character_id", "")), str(body.get("name", ""))))
                return
            match = re.fullmatch(r"/api/set-categories/([0-9a-f]+)", path)
            if match:
                body = self._read_json()
                self._send_json(200, self.store.edit_set_category(match.group(1), str(body.get("name", ""))))
                return
            if path == "/api/ui-update/check":
                body = self._read_json()
                self._send_json(200, self.server.ui_updates.check(body.get("force") is True))
                return
            if path == "/api/ui-update/activate":
                body = self._read_json()
                self._send_json(200, self.server.ui_updates.activate(str(body.get("version", ""))))
                return
            if path == "/api/collection/crop-review-state":
                self._send_json(200, self.store.crop_review_state(self._read_json()))
                return
            if path in {"/api/collection/crop-review-save", "/api/collection/crop-review-undo"}:
                self._send_json(200, self.store.crop_review_edit(path.rsplit("/", 1)[1], self._read_json()))
                return
            if path in {"/api/collection/state", "/api/collection/save", "/api/collection/frame", "/api/collection/frame-review", "/api/collection/frame-review-batch", "/api/collection/frame-default", "/api/collection/review", "/api/collection/captain", "/api/collection/title", "/api/collection/title-correction", "/api/collection/edition"}:
                self._send_json(200, self.store.collection_request(path.rsplit("/", 1)[1], self._read_json()))
                return
            if path == '/api/sets/shortlist':
                self._send_json(200, self.store.save_shortlist(self._read_json()))
                return
            if path == '/api/battles/switch-main':
                self._send_json(200, self.store.switch_main_photo(self._read_json()))
                return
            if path in {"/api/profile/state", "/api/profile/save"}:
                self._send_json(200, self.store.profile_request(path.rsplit("/", 1)[1], self._read_json()))
                return
            if path in {"/api/battles/state", "/api/battles/start", "/api/battles/vote", "/api/battles/undo", "/api/battles/place", "/api/battles/resume", "/api/battles/summary", "/api/battles/history", "/api/battles/cards", "/api/battles/seen", "/api/battles/challenge"}:
                self._send_json(200, self.store.battles.request(path.rsplit("/",1)[1], self._read_json()))
                return
            removal_match=re.fullmatch(r"/api/media/([0-9a-f]+)/removal-flag",path)
            if removal_match:
                self._send_json(200,self.store.set_removal_flag(removal_match.group(1),self._read_json().get('flagged')))
                return
            if path == "/api/quality/settings":
                self._send_json(200, self.store.set_quality_settings(self._read_json()))
                return
            if path == "/api/quality/scan":
                body = self._read_json()
                cid = str(body.get("character_id", ""))
                if not self.store.character(cid):
                    raise ValueError("Choose a character")
                self._send_json(200, self.store.start_metadata_index(cid, True))
                return
            if path == "/api/undo":
                body = self._read_json()
                self._send_json(200, self.store.undo_last(str(body.get("entry_id", ""))))
                return
            if path == "/api/undo/clear":
                body = self._read_json()
                self._send_json(200, self.store.clear_undo_history(str(body.get("entry_id", ""))))
                return
            if path == "/api/media/metadata-index":
                self._read_json()
                self._send_json(200, self.store.start_metadata_index())
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/rotate", path)
            if match:
                body = self._read_json()
                updated = self.store.rotate_image(match[1], body.get('direction'), body.get('expected_sha'))
                self._send_json(200, updated)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/reveal", path)
            if match:
                self._read_json()
                file, _ = self.store.media_path(match[1], thumb=False)
                if not file.is_file():
                    raise FileNotFoundError('The original image file is missing.')
                reveal_original(file)
                self._send_json(200, {'ok': True})
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/needs-replacement", path)
            if match:
                body = self._read_json()
                self._send_json(200, self.store.set_needs_replacement(match.group(1), bool(body.get("needs_replacement"))))
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/featured", path)
            if match:
                body = self._read_json()
                self._send_json(200, self.store.set_featured(match.group(1), bool(body.get("featured"))))
                return
            if path == "/api/characters":
                body = self._read_json()
                self._send_json(200, self.store.add_character(str(body.get("name", ""))))
                return
            if path == "/api/rapid-review/state":
                self._send_json(200, self.store.rapid_state(self._read_json()))
                return
            if path == "/api/rapid-review/resolve":
                self._send_json(200, self.store.resolve_rapid(self._read_json()))
                return
            if path == "/api/categories/ghost":
                body = self._read_json()
                self._send_json(200, self.store.set_category_ghost(str(body.get('category_id', '')), body.get('ghost')))
                return
            if path == "/api/categories/order":
                body = self._read_json()
                self._send_json(200, self.store.reorder_categories(str(body.get('character_id', '')), body.get('media_type'), body.get('category_ids')))
                return
            if path == "/api/sets/order":
                body = self._read_json()
                self._send_json(200, self.store.reorder_set(str(body.get('set_id', '')), body.get('media_ids')))
                return
            if path == "/api/categories":
                body = self._read_json()
                self._send_json(200, self.store.add_category(str(body.get("character_id", "")), str(body.get("name", "")), str(body.get("media_type", "image"))))
                return
            match = re.fullmatch(r"/api/categories/([0-9a-f]+)", path)
            if match:
                body = self._read_json()
                self._send_json(200, self.store.rename_category(match.group(1), str(body.get("name", ""))))
                return
            if path == "/api/sets/scan-resume":
                self._send_json(200, self.store.outfit_matcher.resume_scan(self._read_json()))
                return
            if path == "/api/sets/scan":
                self._send_json(200, self.store.outfit_matcher.start(self._read_json(), scan=True))
                return
            if path == "/api/sets/matching-preferences":
                body = self._read_json()
                if 'mode' not in body or body['mode'] is None:
                    raise ValueError('Choose Outfit or Photoshoot matching.')
                self._send_json(200, self.store.matching_preferences(str(body.get('character_id', '')), body['mode']))
                return
            if path == "/api/sets/match-cancel":
                self._send_json(200, self.store.outfit_matcher.cancel(str(self._read_json().get('id', ''))))
                return
            if path in ("/api/sets/scan-assign", "/api/review-sets/scan-assign"):
                self._send_json(200, self.store.outfit_matcher.assign_scan(self._read_json(), path.startswith('/api/review-sets/')))
                return
            if path in ("/api/sets/manual-search","/api/sets/manual-group","/api/review-sets/manual-group"):
                body=self._read_json()
                self._send_json(200,self.store.manual_search(body) if path.endswith("manual-search") else self.store.manual_group(body, path.startswith('/api/review-sets/')))
                return
            if path in ("/api/sets/matching-create", "/api/review-sets/matching-create"):
                self._send_json(200, self.store.outfit_matcher.create_from_matches(self._read_json(), path.startswith('/api/review-sets/')))
                return
            if path == "/api/sets/find-matches":
                self._send_json(200, self.store.outfit_matcher.start(self._read_json()))
                return
            if path == "/api/images/edit-selection":
                self._send_json(200,self.store.edit_images(self._read_json()))
                return
            if path == "/api/sets/operation":
                self._send_json(200,self.store.set_operation(self._read_json()))
                return
            if path == "/api/sets/reviewed":
                self._send_json(200,self.store.mark_reviewed(self._read_json()))
                return
            if path == "/api/sets/purgatory-bulk":
                self._send_json(200,self.store.bulk_set_purgatory(self._read_json()))
                return
            if path == "/api/sets/categories-bulk":
                body = self._read_json()
                self._send_json(200, self.store.bulk_set_categories(str(body.get("character_id", "")), body.get("set_ids"), body.get("categories"), str(body.get("action", ""))))
                return
            review = re.fullmatch(r"/api/review-sets/([0-9a-f]+)(?:/(add|promote))?", path)
            if review:
                body = self._read_json()
                ident, action = review.groups()
                if action == 'promote':
                    result = self.store.promote_review_set(ident, body.get('review_revision'))
                elif action == 'add':
                    result = self.store.hold_set_additions(ident, body.get('media_ids'))
                else:
                    result = self.store.edit_review_set(ident, body)
                self._send_json(200, result)
                return
            if path == '/api/sets/assign-review':
                self._send_json(200, self.store.assign_review_files(self._read_json()))
                return
            if path in ("/api/sets", "/api/review-sets"):
                body = self._read_json()
                if path == '/api/review-sets' and not isinstance(body.get('media_ids', []), list):
                    raise ValueError('Choose the files for this Set.')
                item = self.store.create_set(
                    str(body.get("character_id", "")),
                    str(body.get("name", "")),
                    list(body.get("media_ids", [])) if isinstance(body.get("media_ids", []), list) else [],
                    body.get("cover_media_id"),
                    str(body.get("kind", "set")),
                    bool(body.get("preserve_placement", False)),
                    body.get("cover_source"),
                    body.get("categories"),
                    body.get("aliases"), body.get("colors"), body.get("notes"),
                    under_review=path == '/api/review-sets', review_id=body.get('review_id'),
                )
                self._send_json(200, item)
                return
            match = re.fullmatch(r"/api/sets/([0-9a-f]+)/evolution", path)
            if match:
                self._send_json(200, self.store.set_evolution(match.group(1), self._read_json()))
                return
            match = re.fullmatch(r"/api/sets/([0-9a-f]+)/trio/([0-9a-f]{32})", path)
            if match:
                self._send_json(200, self.store.set_trio(match[1], match[2], self._read_json()))
                return
            match = re.fullmatch(r"/api/sets/([0-9a-f]+)/duo(?:/([0-9a-f]{32}))?", path)
            if match:
                self._send_json(200, self.store.set_duo(match.group(1), self._read_json(), match.group(2)))
                return
            match = re.fullmatch(r"/api/sets/([0-9a-f]+)", path)
            if match:
                body = self._read_json()
                item = self.store.update_set(
                    match.group(1),
                    body.get("name") if "name" in body else None,
                    body.get("media_ids") if "media_ids" in body else None,
                    body.get("cover_media_id") if "cover_media_id" in body else None,
                    bool(body.get("preserve_placement", False)),
                    body.get("add_media_ids"),
                    body.get("cover_source"),
                    body.get("favorite"),
                    body.get("categories"),
                    body.get("remove_media_ids"),
                    body.get("aliases"), body.get("colors"), body.get("notes"), body.get("in_purgatory"),
                    possible_duo=body.get("possible_duo"), possible_evolution=body.get("possible_evolution"),
                )
                self._send_json(200, item)
                return
            if path == "/api/preview/url":
                body = self._read_json()
                temp, filename, content_type = self.store.download_url_preview(str(body.get("url", "")).strip())
                try:
                    self._send_file_with_range(temp, content_type, preview_name=filename)
                finally:
                    temp.unlink(missing_ok=True)
                return
            upload = re.fullmatch(r"/api/import/chunked/([A-Za-z0-9_-]{16,96})/(start|chunk|finish|cancel)", path)
            if upload:
                body = self._read_json()
                if not isinstance(body, dict):
                    raise ValueError("Expected upload object")
                self._send_json(200, self.store.chunk_upload(upload.group(1), upload.group(2), body))
                return
            held_upload = re.fullmatch(r'/api/review-sets/([0-9a-f]+)/import-file', path)
            if path == "/api/import/file" or held_upload:
                import_started = time.perf_counter()
                fields = self._read_multipart()
                multipart_done = time.perf_counter()
                character_id = self._field_text(fields, "character_id")
                categories = json.loads(self._field_text(fields, "categories", "[]"))
                files = fields.get("file", [])
                if len(files) != 1:
                    raise ValueError("Exactly one file must be uploaded per request")
                filename, payload, content_type = files[0]
                if not filename:
                    raise ValueError("Uploaded file has no filename")
                if not (content_type or "").startswith(("image/", "video/")):
                    guessed, _ = mimetypes.guess_type(filename)
                    content_type = guessed or content_type
                if not (content_type or "").startswith(("image/", "video/")):
                    raise ValueError("Only image and video files are supported")
                source_url = self._field_text(fields, "source_url").strip()
                if source_url and urllib.parse.urlparse(source_url).scheme not in ("http", "https"):
                    raise ValueError("Only http:// and https:// source URLs are supported")
                item, duplicate, backend_timing = self.store.import_bytes_profiled(
                    payload,
                    filename,
                    character_id,
                    list(categories) if isinstance(categories, list) else [],
                    {"kind": "url", "url": source_url} if source_url else {"kind": "local", "original_name": filename},
                    content_type, review_set_id=held_upload.group(1) if held_upload else None,
                )
                finished = time.perf_counter()
                debug_timing = {
                    "multipart": round((multipart_done - import_started) * 1000, 1),
                    **backend_timing,
                    "server_total": round((finished - import_started) * 1000, 1),
                }
                self.store.last_import_debug = {
                    "state": "done",
                    "recorded_at_epoch_ms": int(time.time() * 1000),
                    "filename": filename,
                    "file_bytes": len(payload),
                    "duplicate": bool(duplicate),
                    "debug_timing_ms": debug_timing,
                    "library_root": str(self.store.root),
                }
                self._send_json(200, {
                    "item": item,
                    "duplicate": duplicate,
                    "debug_timing_ms": debug_timing,
                })
                return
            if path == "/api/import/url":
                body = self._read_json()
                item, duplicate = self.store.import_url(
                    str(body.get("url", "")).strip(),
                    str(body.get("character_id", "")),
                    list(body.get("categories", [])) if isinstance(body.get("categories", []), list) else [],
                )
                self._send_json(200, {"item": item, "duplicate": duplicate})
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/replace", path)
            if match:
                fields = self._read_multipart()
                files = fields.get("file", [])
                if len(files) != 1:
                    raise ValueError("Exactly one image must be selected")
                filename, payload, content_type = files[0]
                if not filename:
                    raise ValueError("Replacement image has no filename")
                if not (content_type or "").startswith("image/"):
                    guessed, _ = mimetypes.guess_type(filename)
                    content_type = guessed or content_type
                if not (content_type or "").startswith("image/"):
                    raise ValueError("Only image files are supported for source replacement")
                item = self.store.replace_media_bytes(payload, filename, match.group(1), content_type)
                self._send_json(200, item)
                return
            if path == "/api/backup":
                dst = self.store.manual_backup()
                self._send_json(200, {"ok": True, "path": str(dst)})
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/categories", path)
            if match:
                body = self._read_json()
                item = self.store.set_categories(match.group(1), list(body.get("categories", [])), body.get("in_all") if "in_all" in body else None, body.get("in_videos") if "in_videos" in body else None)
                self._send_json(200, item)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/favorite", path)
            if match:
                body = self._read_json()
                item = self.store.set_favorite(match.group(1), bool(body.get("favorite")))
                self._send_json(200, item)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/clear-holding", path)
            if match:
                self._read_json()
                self._send_json(200,self.store.clear_holding(match.group(1)))
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/review", path)
            if match:
                body = self._read_json()
                item = self.store.set_review(match.group(1), bool(body.get("in_review")))
                self._send_json(200, item)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/purgatory", path)
            if match:
                body = self._read_json()
                item = self.store.set_purgatory(match.group(1), bool(body.get("in_purgatory")))
                self._send_json(200, item)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/crop", path)
            if match:
                body = self._read_json()
                item = self.store.set_crop(match.group(1), body.get("top", 0.0), body.get("bottom", 0.0))
                self._send_json(200, item)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/thumbnail", path)
            if match:
                parsed = urllib.parse.urlparse(self.path)
                query = urllib.parse.parse_qs(parsed.query)
                seconds_text = (query.get("seconds") or [None])[0]
                seconds = float(seconds_text) if seconds_text not in (None, "") else None
                content_type = (self.headers.get("Content-Type", "") or "").split(";", 1)[0].strip().lower()
                payload = self._read_raw()
                automatic = (query.get("automatic") or ["0"])[0] == "1"
                item = self.store.set_video_thumbnail_bytes(match.group(1), payload, content_type, seconds, automatic)
                self._send_json(200, item)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)/video-meta", path)
            if match:
                body = self._read_json()
                item = self.store.set_video_meta(match.group(1), body.get("thumb_seconds"), body.get("markers"))
                self._send_json(200, item)
                return
            self._send_json(404, {"error": "Not found"})
        except (ValueError, KeyError, FileNotFoundError) as exc:
            self._send_json(400, {"error": str(exc).strip("'\"")})
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"error": str(exc)})

    def do_DELETE(self) -> None:
        if not self._origin_allowed():
            self._send_json(403, {"error": "Origin not allowed"})
            return
        try:
            path = urllib.parse.urlparse(self.path).path
            match = re.fullmatch(r"/api/characters/([0-9a-f]+)", path)
            if match:
                result = self.store.delete_character(match.group(1))
                self._send_json(200, result)
                return
            match = re.fullmatch(r"/api/categories/([0-9a-f]+)", path)
            if match:
                result = self.store.delete_category(match.group(1))
                self._send_json(200, result)
                return
            match = re.fullmatch(r"/api/set-categories/([0-9a-f]+)", path)
            if match:
                self._send_json(200, self.store.edit_set_category(match.group(1)))
                return
            match = re.fullmatch(r"/api/sets/([0-9a-f]+)", path)
            if match:
                result = self.store.delete_set(match.group(1))
                self._send_json(200, result)
                return
            match = re.fullmatch(r"/api/media/([0-9a-f]+)", path)
            if match:
                self.store.delete_media(match.group(1))
                self._send_json(200, {"ok": True})
                return
            self._send_json(404, {"error": "Not found"})
        except (ValueError, KeyError, FileNotFoundError) as exc:
            self._send_json(400, {"error": str(exc).strip("'\"")})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


class MediaHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    # Older Python versions default to five pending connections. UI metadata, media,
    # and thumbnail bursts must not overflow that backlog and wait for TCP retries.
    request_queue_size = 128

    def __init__(self, address: tuple[str, int], store: LibraryStore):
        super().__init__(address, MediaHandler)
        self.store = store
        self.standalone = StandaloneUI(store.root)
        self.ui_updates = UIUpdates(self.standalone)
        store.cleanup_upload_orphans()
        store.resume_image_thumbnails()


def reveal_original(path: Path) -> None:
    if sys.platform.startswith('win'):
        import ctypes
        ole = ctypes.OleDLL('ole32')
        shell = ctypes.OleDLL('shell32')
        ole.CoInitialize(None)
        item = ctypes.c_void_p()
        try:
            shell.SHParseDisplayName(ctypes.c_wchar_p(str(path)), None, ctypes.byref(item), 0, None)
            shell.SHOpenFolderAndSelectItems(item, 0, None, 0)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(item)
            ctypes.windll.ole32.CoUninitialize()
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', '-R', str(path)])
    else:
        subprocess.Popen(['xdg-open', str(path.parent)])


def open_folder(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        os.system(f'open "{path}"')
    else:
        os.system(f'xdg-open "{path}" >/dev/null 2>&1 &')


def run_gui(server: MediaHTTPServer, store: LibraryStore) -> None:
    import tkinter as tk
    from tkinter import messagebox

    thread = threading.Thread(target=server.serve_forever, name="media-http", daemon=True)
    thread.start()

    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("520x290")
    root.resizable(False, False)

    frame = tk.Frame(root, padx=18, pady=18)
    frame.pack(fill="both", expand=True)

    tk.Label(frame, text=APP_NAME, font=("Segoe UI", 16, "bold")).pack(anchor="w")
    tk.Label(frame, text=f"Running locally on http://{HOST}:{PORT}", font=("Segoe UI", 10)).pack(anchor="w", pady=(8, 2))
    tk.Label(frame, text="Keep this open while you use the NovelAI media viewer.", font=("Segoe UI", 10)).pack(anchor="w")
    tk.Label(frame, text=f"Library: {store.root}", font=("Segoe UI", 9), wraplength=480, justify="left").pack(anchor="w", pady=(8, 12))

    buttons = tk.Frame(frame)
    buttons.pack(fill="x")

    tk.Button(buttons, text="Open Library Folder", width=20, command=lambda: open_folder(store.root)).pack(side="left", padx=(0, 8))

    def backup() -> None:
        try:
            dst = store.manual_backup()
            messagebox.showinfo(APP_NAME, f"Metadata backup created:\n{dst}")
        except Exception as exc:
            messagebox.showerror(APP_NAME, str(exc))

    tk.Button(buttons, text="Backup Metadata Now", width=20, command=backup).pack(side="left")

    def close() -> None:
        try:
            server.shutdown()
            server.server_close()
        finally:
            root.destroy()

    tk.Button(frame, text="Open Library Tab", width=20, command=lambda: webbrowser.open_new_tab(f"http://{HOST}:{PORT}/library/")).pack(anchor="w", pady=(12, 0))

    tk.Button(frame, text="Stop & Exit", width=18, command=close).pack(anchor="e", pady=(22, 0))
    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--headless", action="store_true", help="Run without the small control window")
    parser.add_argument("--root", type=Path, default=default_library_root(), help="Override the media library folder")
    args = parser.parse_args()

    root,_ = local_store_locations(args.root.expanduser().absolute())
    store = LibraryStore(root.resolve())
    try:
        server = MediaHTTPServer((HOST, PORT), store)
    except OSError as exc:
        message = f"Could not start {APP_NAME} on {HOST}:{PORT}.\n\n{exc}\n\nAnother copy may already be running."
        if args.headless:
            print(message, file=sys.stderr)
        else:
            try:
                import tkinter as tk
                from tkinter import messagebox
                root = tk.Tk(); root.withdraw(); messagebox.showerror(APP_NAME, message); root.destroy()
            except Exception:
                pass
        raise SystemExit(1)

    if args.headless:
        print(f"{APP_NAME} running at http://{HOST}:{PORT}")
        print(f"Library: {store.root}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    else:
        run_gui(server, store)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == _BODY_CROP_WORKER_ARG:
        _body_crop_worker_main(sys.argv[2], sys.argv[3])
    else:
        main()
