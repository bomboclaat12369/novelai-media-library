"""Read a locally pinned index and export. Only requested unlocked paragraphs leave this module."""
import hashlib
import json
import os
from pathlib import Path

# These are zero-based reading milestones in the pinned selection order.
# The private source, episode IDs and text never enter the save or release.
REWARDS = {
    2: {'collectible':'Gold bookmark'},
    7: {'outfit':'patricia-sporty-black-white'},
    11: {'collectible':'Closing bookmark','outfit':'patricia-pink-floral-long-dress'},
}


def rewards(state, outfits):
    read = state.get('reading', {}).get('read', [])
    rows = []
    for episode, prize in REWARDS.items():
        row = dict(prize, episode=episode, earned=episode in read)
        if 'outfit' in prize:
            outfit = outfits[prize['outfit']]
            row.update(owner=outfit['owner'],name=outfit['name'])
        rows.append(row)
    return rows


def check_completion(config, state, body):
    from .engine import RuleError
    episode = body.get('episode')
    if not state or type(episode) is not int or episode not in REWARDS or body.get('complete') is not True:
        return
    source = load(config, unlocked(state), episode)
    if source['status'] != 'ready' or body.get('paragraph') != len(source['paragraphs']) - 1:
        raise RuleError('Open the verified scene and finish its final paragraph to earn the reward.')


def unlocked(state):
    # Settled nights remain credited beyond the rolling report window.
    nights = len(state['reports'])
    credits = max(nights, min(3, state['totals']['packs']))
    return min(12, (credits + 1) // 2)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bounded(path, maximum):
    with path.open('rb') as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError()
    return data


def load(config, credits, episode=None):
    if not config or not config.is_file():
        return {'status':'missing'}
    try:
        cfg = json.loads(bounded(config, 16384))
        index_bytes = bounded(Path(cfg['index']), 1024*1024)
        if digest(index_bytes) != cfg['index_sha256']:
            raise ValueError()
        index = json.loads(index_bytes)
        data = bounded(Path(cfg['source']), 128*1024*1024)
        if digest(data) != index['source_sha256']:
            raise ValueError()
        end = index['canonical_end_exclusive']
        entries = index['episodes']
        if type(end) is not int or not 0 < end <= len(data) or not isinstance(entries,list) or not 1 <= len(entries) <= 64:
            raise ValueError()
        last = 0
        library = []
        selected = None
        for i, item in enumerate(entries):
            ranges = item['paragraphs']
            if not ranges or not isinstance(item['label'],str):
                raise ValueError()
            paragraphs = []
            for span in ranges:
                a, b = span['start'], span['end']
                if type(a) is not int or type(b) is not int or not last <= a < b <= end:
                    raise ValueError()
                raw = data[a:b]
                if digest(raw) != span['sha256']:
                    raise ValueError()
                value = raw.decode('utf-8')
                if i == episode and i < credits:
                    paragraphs.append(value)
                last = b
            if i < credits:
                library.append({'number':i,'label':item['label'],'count':len(ranges)})
                if i == episode:
                    selected = paragraphs
        if episode is not None and selected is None:
            return {'status':'locked'}
        result = {'status':'ready','episodes':library,'total':len(entries)}
        if selected is not None:
            result['paragraphs'] = selected
        return result
    except FileNotFoundError:
        return {'status':'missing'}
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return {'status':'unverified'}


def config_path(preview):
    if preview:
        return None
    override = os.environ.get('AFTER_HOURS_STORY_CONFIG')
    if override:
        return Path(override)
    local = os.environ.get('LOCALAPPDATA')
    return Path(local)/'AfterHours'/'story-source.json' if local else None


def bookmark(state, body):
    from .engine import RuleError
    ep, p = body.get('episode'), body.get('paragraph')
    if (type(ep) is not int or not 0 <= ep < unlocked(state)
            or type(p) is not int or not 0 <= p < 100000):
        raise RuleError('This reading place is unavailable.')
    notes = state.setdefault('reading', {'read':[], 'place':[0,0]})
    notes['place'] = [ep,p]
    if body.get('complete') is True and ep not in notes['read']:
        notes['read'].append(ep)
