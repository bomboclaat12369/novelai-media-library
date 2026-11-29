"""Review the rest of a shoot using saved source order and appearance analysis."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePath
import json
import re
import threading
import uuid

import numpy as np

from bulk.sources import original_name, original_sequence
from likely_sets import identities
from source_navigation import photo_hashes
import tracking


RULE = 'finish-shoot-review-v1'
PREFIX = 'finish-shoot:'
DECISIONS = ('hold', 'different')
VIEWS = ('review', 'held', 'different')
REVIEW_PAGE = 6
ANCHOR_SIZE = 24
STRIP_SIZE = 12
MAX_REFERENCES = 8
MAX_HITS = 360
MAX_POST_HITS = 72
MAX_UPLOAD_HINT = 240
MAX_SESSIONS = 8
WARMED_SETS = 4
UPLOAD = re.compile(r'^(\d{5,})[-_ .]+.+$')
DUPLICATE_UNVERIFIED = 'Saved Library copy decision needs to be checked again'


class SessionExpired(ValueError):
    pass


def contexts(group):
    if not group:
        return ()
    keys = [group['id']]
    if group.get('library_id'):
        keys.append('library:' + group['library_id'])
    return tuple(PREFIX + k + ':' + status for k in dict.fromkeys(keys) for status in DECISIONS)


def dispositions(db, scope):
    rows = defaultdict(set)
    for context, digest in db.execute('SELECT context,id FROM rejected WHERE scope=? AND context LIKE ?',
                                      (scope, PREFIX + '%')):
        rows[context].add(digest)
    return rows


def blocked_hashes(group, saved):
    return set().union(*(saved.get(context, ()) for context in contexts(group)))


def decide(db, organizer, state, review, action, ids):
    keys = contexts(review.group)
    if not keys:
        raise ValueError('Save the shoot as a Set before recording these decisions.')
    hashes = sorted(set().union(*(organizer.hashes(i) for i in ids)))
    old = {(context, digest) for context in keys for digest in hashes if db.execute(
        'SELECT 1 FROM rejected WHERE scope=? AND context=? AND id=?',
        (organizer.scope, context, digest)).fetchone()}
    db.executemany('DELETE FROM rejected WHERE scope=? AND context=? AND id=?',
                   ((organizer.scope, context, digest) for context, digest in old))
    added = [(keys[DECISIONS.index(action)], digest) for digest in hashes] if action != 'reconsider' else []
    db.executemany('INSERT INTO rejected VALUES (?,?,?)',
                   ((organizer.scope, context, digest) for context, digest in added))
    state['undo'] = {'action': 'finish_shoot_decision', 'added': added, 'previous': sorted(old),
                     'target': review.target, 'hashes': hashes}
    record(db, organizer, review, action, ids, review.target)


def undo(db, organizer, prior):
    db.executemany('DELETE FROM rejected WHERE scope=? AND context=? AND id=?',
                   ((organizer.scope, *row) for row in prior['added']))
    db.executemany('INSERT OR IGNORE INTO rejected VALUES (?,?,?)',
                   ((organizer.scope, *row) for row in prior['previous']))
    tracking.journal().event(db, 'decision.undo_finish_shoot', organizer.scope,
                             {'set': prior['target'], 'source_hashes': prior['hashes'], 'rule': RULE})


def record(db, organizer, review, action, ids, target):
    tracking.journal().event(db, 'decision.finish_shoot', organizer.scope, {
        'action': action, 'set': target, 'library_set': (review.group or {}).get('library_id'),
        'collection': organizer.collection_id, 'inventory': organizer.bound[0], 'rule': RULE,
        'recipe': review.recipe, 'references': {i: sorted(organizer.hashes(i)) for i in review.references},
        'explicit_seeds': [i for i in ids if i in review.starting],
        'source_hashes': {i: sorted(organizer.hashes(i)) for i in ids},
        'source_evidence': {i: review.evidence(i) for i in ids},
    })


def independent(items, ordered, limit=MAX_REFERENCES, *, key=None):
    """One vote per recorded copy family, including old keepers."""
    used = set()
    found = []
    for ident in ordered:
        known = key(ident) if key else identities(items[ident])
        duplicate = known & used
        used |= known
        if not known or duplicate:
            continue
        found.append(ident)
        if len(found) == limit:
            break
    return found


def upload_id(item, post):
    # An ID is local to the recorded forum post. Names from a different origin
    # (including a keeper from a different source) cannot establish this series.
    if item['sources'][post].get('kind') != 'forum':
        return None
    values = set()
    for origin in item.get('origins', ()):
        path = origin.get('original_path') or origin.get('path')
        if path and origin.get('key') == post:
            stem = PurePath(re.split(r'[\\/]', path)[-1]).stem
            match = UPLOAD.fullmatch(stem)
            if match:
                values.add(match[1])
    return next(iter(values)) if len(values) == 1 else None


class SourceIndex:
    """Original order and filename evidence are shared by every review in this inventory."""
    def __init__(self, items, posts):
        self.orders = {key: original_sequence(items, key, value['ids']) for key, value in posts.items()}
        self.positions = {p: {i: n for n, i in enumerate(order)} for p, order in self.orders.items()}
        self.uploads = {}
        self.series = defaultdict(list)
        for post, order in self.orders.items():
            if posts[post]['kind'] != 'forum':
                continue
            for ident in order:
                value = upload_id(items[ident], post)
                if value:
                    self.uploads[post, ident] = value
                    self.series[post, value].append(ident)


def group_label(group):
    return {k: group.get(k) for k in ('id', 'name', 'under_review')} | {
        'library': bool(group.get('library_id'))}


def balanced(hits, post):
    """A prolific compilation can claim a portion of the review, never the entire queue."""
    counts = defaultdict(int)
    for ident in hits:
        source = post(ident)
        if counts[source] < MAX_POST_HITS:
            counts[source] += 1
            yield ident


def explicit_duplicate(item, choices, placement):
    source = item.get('sha')
    choice = choices.get(source, {})
    if choice.get('action') not in ('keep', 'replace'):
        return None, None
    current = (placement.get('digests_by_id') or {}).get(choice.get('target'))
    if (not current or not placement.get('owner') or choice.get('source_sha') != source
            or choice.get('library_id') != placement.get('library_id')
            or choice.get('library_instance') != placement.get('instance')
            or (current != choice.get('target_sha') and not (choice['action'] == 'replace' and current == source))):
        return None, DUPLICATE_UNVERIFIED
    if choice['action'] == 'replace' and current != source and not re.fullmatch('[a-f0-9]{32}', str(choice.get('operation') or '')):
        return None, DUPLICATE_UNVERIFIED
    return current, None


def live_groups(organizer, placement, *, include_discarded=False):
    groups = organizer.sets(include_discarded=include_discarded)
    members = placement.get('set_ids_by_sha')
    if members is None:
        return groups
    ids = {g['library_id']: key for key, g in groups.items() if g.get('library_id')}
    with organizer.db() as db:
        drafts = {key: json.loads(raw) for key, raw in db.execute(
            'SELECT id,data FROM sets WHERE scope=?', (organizer.scope,))}
    for group in groups.values():
        sid = group.get('library_id')
        if sid:
            group['name'] = placement.get('set_names', {}).get(sid, group['name']) if not group['saved'] else group['name']
            if not group['saved']:
                group['members'] = []
            else:
                # Retain local choices. Drop stale inventory-only links.
                local = set(drafts[group['id']]['members'])
                group['members'] = [i for i in group['members'] if i in local]
    for ident, item in organizer.catalog.items():
        if ident in organizer.discarded or item.get('quarantine_only'):
            continue
        live_sets = set().union(*(members.get(digest, ()) for digest in photo_hashes(item)))
        for sid in live_sets:
            key = ids.get(sid, 'library:' + sid)
            group = groups.setdefault(key, {'id': key, 'name': placement.get('set_names', {}).get(sid, 'Library Set'),
                                             'library_id': sid, 'members': [], 'saved': False})
            if ident not in group['members'] and ident not in group.get('removed_members', ()):
                group['members'].append(ident)
    return groups


class Collection:
    """Stable evidence for one inventory, analysis generation, and revision."""
    def __init__(self, organizer, state, source):
        self.binding = organizer.bound
        self.scope = organizer.scope
        self.revision = state['revision']
        self.items = organizer.catalog
        self.posts = organizer.posts
        self.vectors = organizer.vector_by_id
        self.vector_ids = organizer.vector_ids
        self.matrix = organizer.matrix
        self.recipe = organizer.recipe
        self.source = source
        self.mixed = {p for p in self.posts if organizer.is_mixed(p, state.get('post_evidence', {}))}
        self.placement = organizer.library_placement or {}
        self.choices = state.get('duplicate_choices', {})
        self.groups = live_groups(organizer, self.placement)
        self.library_groups = {g['library_id']: key for key, g in self.groups.items() if g.get('library_id')}
        self.digest_owners = defaultdict(set)
        for target, group in self.groups.items():
            for i in group['members']:
                for digest in self.effective_hashes(i):
                    self.digest_owners[digest].add(target)
        with organizer.db() as db:
            self.decisions = dispositions(db, organizer.scope)
            deferred = {r[0] for r in db.execute("SELECT id FROM posts WHERE scope=? AND status='deferred'", (organizer.scope,))}
            holds = {r[0].removeprefix('auto-hold:') for r in db.execute(
                "SELECT id FROM rejected WHERE scope=? AND context='auto-hold'", (organizer.scope,))}
            fragments = {i for (raw,) in db.execute('SELECT data FROM split_fragments WHERE scope=?', (organizer.scope,))
                         for i in json.loads(raw).get('members', ())}
        parked = set().union(*organizer.parked.values())
        parked |= self.placement.get('held_hashes', set())
        self.manual_corrections = holds
        self.hidden = set(organizer.discarded)
        self.held = fragments | {r['id'] for r in organizer.individual_imports() if r['options'].get('destination') in ('review', 'purgatory')}
        self.available = set()
        for ident, item in self.items.items():
            if item.get('quarantine_only') or item.get('media_type', 'image') != 'image' or ident in self.hidden:
                continue
            self.available.add(ident)
            resolved, error = explicit_duplicate(item, self.choices, self.placement)
            if item['sources'].keys() & deferred or photo_hashes(item) & parked or resolved in parked or error:
                self.held.add(ident)
        self.queue = sorted(
            ({**group_label(g), 'count': len(g['members']), 'recent': max(g.get('updated') or 0, g.get('created') or 0)}
             for g in self.groups.values()
             if not g.get('in_purgatory') and set(g['members']) & self.available),
            key=lambda g: (-g['recent'], -g['count'], g['name'].casefold(), g['id']))[:120]
        self.total_photos = len(self.available)
        self.analyzed = len(self.available.intersection(self.vectors))

    def membership(self, ident):
        known = self.effective_hashes(ident)
        live = self.placement.get('set_ids_by_sha') or {}
        local = set().union(*(self.digest_owners.get(h, ()) for h in known))
        target, _ = explicit_duplicate(self.items[ident], self.choices, self.placement)
        if target:
            local.update(self.library_groups.get(key, 'library:'+key) for key in live.get(target, ()))
        return local

    def effective_hashes(self, ident):
        item = self.items[ident]
        target, _ = explicit_duplicate(item, self.choices, self.placement)
        return photo_hashes(item) | ({target} if target else set())

    def family(self, ident):
        return self.effective_hashes(ident) | identities(self.items[ident])

    def current(self, organizer, state, check_placement=False):
        latest = organizer.library_placement or {}
        placement_unchanged = (not check_placement or self.placement is latest or all(
            self.placement.get(key) == latest.get(key)
            for key in ('key', 'set_ids_by_sha', 'set_names', 'held_hashes', 'digests_by_id', 'library_id', 'instance')))
        return (self.binding == organizer.bound and self.scope == organizer.scope
                and self.items is organizer.catalog and self.vectors is organizer.vector_by_id
                and self.recipe == organizer.recipe and self.revision == state['revision'] and placement_unchanged)

    def confirmed(self, target):
        group = self.groups[target]
        if group.get('in_purgatory'):
            return []
        automatic = set(group.get('auto_members', ())) - set(group.get('auto_reviewed', ()))
        removed = set(group.get('removed_members', ()))
        return [i for i in group['members'] if i in self.available and i not in self.held and i not in automatic
                and i not in removed and self.membership(i) == {target} and not (photo_hashes(self.items[i]) & self.manual_corrections)]


class Review:
    def __init__(self, collection, target, picked, focus):
        self.collection = collection
        self.target = target
        self.group = collection.groups.get(target)
        self.picked = picked
        self.focus = focus
        self.token = uuid.uuid4().hex
        self.recipe = collection.recipe
        self.seen = defaultdict(dict)
        self.reference_hashes = set()
        self.stop = threading.Event()
        self.removed = set((self.group or {}).get('removed_members', ()))
        confirmed = collection.confirmed(target) if self.group else []
        if self.group:
            picked = [i for i in picked if i in confirmed]
        else:
            picked = [i for i in picked if self.obstacle(i) is None]
        self.starting = independent(collection.items, picked, 15000, key=collection.family) if not self.group else []
        # Evenly sample large confirmed Sets; start with explicitly chosen views.
        evenly = [confirmed[n] for n in np.linspace(0, len(confirmed)-1, min(24, len(confirmed)), dtype=int)]
        self.references = independent(collection.items, [*picked, *evenly], key=collection.family)
        self.reference_hashes = set().union(*(collection.family(i) for i in self.references))
        self.decisions = {}
        for context in contexts(self.group):
            for digest in collection.decisions.get(context, ()):
                self.decisions[digest] = context.rsplit(':', 1)[-1]
        self.future = None

    def cancel(self):
        self.stop.set()
        if self.future:
            self.future.cancel()

    def obstacle(self, ident):
        c = self.collection
        if ident not in c.available:
            return 'Unavailable still'
        if ident in (self.group or {}).get('members', ()):
            return 'Already in this Set'
        resolved, error = explicit_duplicate(c.items[ident], c.choices, c.placement)
        if error:
            return error
        if resolved and resolved in c.placement.get('held_hashes', ()):
            return 'Saved Library copy is held in Library'
        owners = c.membership(ident)
        if owners:
            if resolved and owners != {self.target}:
                return 'Saved Library copy is in another Set'
            return 'Recorded copy of a Set member' if owners == {self.target} else 'Already in another Set'
        known = photo_hashes(c.items[ident])
        if ident in c.held:
            return 'Held or deferred in Workbench or Library'
        if ident in self.removed or known & c.manual_corrections:
            return 'Previously removed from a Set'
        if c.family(ident) & self.reference_hashes and ident not in self.picked:
            return 'Recorded copy of a reference'
        return None

    def disposition(self, ident):
        names = {self.decisions[h] for h in photo_hashes(self.collection.items[ident]) if h in self.decisions}
        return 'different' if 'different' in names else 'hold' if 'hold' in names else None

    def evidence(self, ident):
        return [dict(value) for value in self.seen.get(ident, {}).values()]

    def calculate(self):
        source = self.collection.source.result()
        if not self.references or self.stop.is_set():
            return {v: [] for v in VIEWS}
        c = self.collection
        refs = [i for i in self.references if i in c.vectors]
        known = set(self.references)
        nominated = defaultdict(dict)
        direct = {}

        def original_posts(ident):
            return {p for p in c.items[ident].get('sources', {}) if p in c.posts
                    and c.posts[p].get('kind') in ('forum', 'instagram')}

        def source_posts(ident):
            posts = (original_posts(ident) - c.mixed) or (c.items[ident].get('sources', {}).keys() & c.posts.keys())
            return sorted(posts, key=lambda p: (len(source.orders[p]), p))[:3]

        if refs and len(c.matrix):
            scores = c.matrix @ np.stack([c.vectors[i] for i in refs]).T
            for ident, row in zip(c.vector_ids, scores):
                best = float(row.max())
                if best >= .65 and ident not in known and self.obstacle(ident) is None:
                    second = float(np.partition(row, -2)[-2]) if len(row) > 1 else 0
                    direct[ident] = (best + (.12 if second >= .60 else 0), second >= .60)
        ranked = sorted(direct, key=lambda i: (-direct[i][0], i))
        preferred = {i: next(iter(source_posts(i)), None) for i in ranked}
        direct = {i: direct[i] for i in independent(c.items, balanced(ranked, preferred.get), MAX_HITS, key=c.family)}

        def suggest(ident, post, strength, clue):
            if ident in known or self.obstacle(ident):
                return
            old = nominated[post].get(ident)
            if old is None or strength > old[0]:
                nominated[post][ident] = (strength, clue)

        for ident, (strength, multiple) in direct.items():
            for post in source_posts(ident):
                suggest(ident, post, strength, 'Similar to several independent views' if multiple else 'Similar appearance')
        anchors = defaultdict(list)
        for ref in self.references:
            posts = original_posts(ref)
            for post in sorted(posts - c.mixed, key=lambda p: (len(source.orders[p]), p))[:8]:
                i = source.positions[post][ref]
                anchors[post].append((i, ref))
                order = source.orders[post]
                series = source.uploads.get((post, ref))
                if series:
                    for ident in source.series[post, series][:60]:
                        suggest(ident, post, .73, 'Recorded upload ID ' + series)
                if len(posts) > 1:
                    for ident in order[max(0, i-3):i+4]:
                        suggest(ident, post, .70, 'Near a verified shared reference photo')
        for post, chain in anchors.items():
            chain.sort()
            for (first, a), (last, b) in zip(chain, chain[1:]):
                if last - first > 16 or identities(c.items[a]) & identities(c.items[b]):
                    continue
                # The target post supplies adjacency. Another recorded post
                # proves the originals were shared even when it is marked mixed.
                if not original_posts(a).intersection(original_posts(b)) - {post}:
                    continue
                for ident in source.orders[post][first+1:last]:
                    suggest(ident, post, .82, 'Between two verified shared reference photos')
        # One occurrence per candidate across global strips. Prefer the source
        # with the strongest witness, then the most specific recorded post.
        best = {}
        for post, rows in nominated.items():
            for ident, (strength, clue) in rows.items():
                current = (-strength, len(source.orders[post]), post, clue)
                if ident not in best or current < best[ident]:
                    best[ident] = current
        ranked = sorted(best, key=lambda i: (best[i], i))
        ordered = independent(c.items, balanced(ranked, lambda i: best[i][2]), MAX_HITS, key=c.family)
        placements = defaultdict(list)
        for ident in ordered:
            strength, _, post, clue = best[ident]
            status = {'hold': 'held', 'different': 'different'}.get(self.disposition(ident), 'review')
            placements[status, post].append((source.positions[post][ident], ident, -strength, clue))
        # Saved decisions can be reopened even if a future model would no longer nominate the photo.
        if self.decisions:
            seen = set(ordered)
            for ident in c.available:
                status = {'hold': 'held', 'different': 'different'}.get(self.disposition(ident))
                if not status or ident in seen:
                    continue
                posts = c.items[ident]['sources'].keys() & c.posts.keys()
                if not posts:
                    continue
                post = min(posts, key=lambda p: (len(source.orders[p]), p))
                placements[status, post].append((source.positions[post][ident], ident, 0, 'Saved review decision'))
        competitors = competing_sets(c, ordered, self.target, direct, self.stop)
        result = {v: [] for v in VIEWS}
        for (status, post), rows in placements.items():
            run = []
            for row in sorted(rows):
                if run and (row[0] != run[-1][0]+1 or len(run) == STRIP_SIZE or post in c.mixed):
                    result[status].append(make_strip(post, run, competitors, source))
                    run = []
                run.append(row)
            if run:
                result[status].append(make_strip(post, run, competitors, source))
        for strips in result.values():
            strips.sort(key=lambda s: (-s['strength'], s['post'], s['rows'][0][0]))
        return result


def competing_sets(collection, ids, target, direct, stop):
    opposing = []
    for key, group in collection.groups.items():
        if key == target:
            continue
        refs = [i for i in collection.confirmed(key) if i in collection.vectors]
        picked = [refs[n] for n in np.linspace(0, len(refs)-1, min(8, len(refs)), dtype=int)]
        opposing.extend((group['id'], i) for i in independent(collection.items, picked, 4, key=collection.family))
    rows = [i for i in ids if i in collection.vectors]
    if not opposing or not rows:
        return {}
    vectors = np.stack([collection.vectors[i] for i in rows])
    best = defaultdict(dict)
    for start in range(0, len(opposing), 96):
        if stop.is_set():
            return {}
        chunk = opposing[start:start+96]
        matrix = vectors @ np.stack([collection.vectors[i] for _, i in chunk]).T
        for ident, score in zip(rows, matrix):
            target_score = direct.get(ident, (.72, False))
            floor = max(.72, target_score[0] - (.12 if target_score[1] else 0) - .055)
            for idx in np.flatnonzero(score >= floor):
                key, ref = chunk[idx]
                value = (float(score[idx]), ref)
                if value > best[ident].get(key, (-1, '')):
                    best[ident][key] = value
    return {i: sorted(r.items(), key=lambda pair: (-pair[1][0], pair[0]))[:3] for i, r in best.items()}


def make_strip(post, rows, competitors, source):
    order = source.orders[post]
    start, end = rows[0][0], rows[-1][0]
    return {'post': post, 'before': order[start-1] if start else None,
            'after': order[end+1] if end+1 < len(order) else None,
            'rows': [(n, i, clue, competitors.get(i, [])) for n, i, _, clue in rows],
            'strength': max(row[2] for row in rows)}


class FinishShoots:
    def __init__(self):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='finish-shoot')
        self.source = None
        self.collections = None
        self.sessions = {}

    def prepare(self, organizer):
        if self.source:
            self.source.cancel()
        for review in self.sessions.values():
            review.cancel()
        self.collections = None
        self.sessions.clear()
        self.source = self.worker.submit(SourceIndex, organizer.catalog, organizer.posts)

    def open(self, organizer, state, body, *, queue=True):
        collection = self.collections
        if not collection or not collection.current(organizer, state, check_placement=True):
            for review in self.sessions.values():
                review.cancel()
            self.sessions.clear()
            collection = self.collections = Collection(organizer, state, self.source)
        target = body.get('target') or ''
        if not isinstance(target, str) or (target and target not in collection.groups):
            raise ValueError('Choose an available Set.')
        if target and collection.groups[target].get('in_purgatory'):
            raise ValueError('Choose a Set outside Purgatory.')
        picked = photo_ids(organizer, body.get('ids', []))
        focus = body.get('focus_id') or ''
        if focus:
            photo_ids(organizer, [focus])
            picked = list(dict.fromkeys([focus, *picked]))
        for review in self.sessions.values():
            if (review.target, review.picked, review.focus) == (target, picked, focus):
                return review
        review = Review(collection, target, picked, focus)
        if len(self.sessions) >= MAX_SESSIONS:
            previous = self.sessions.pop(next(iter(self.sessions)))
            previous.cancel()
        self.sessions[review.token] = review
        if review.references:
            review.future = self.worker.submit(review.calculate)
        elif queue and not target and not picked:
            # Shortlist a bounded number of recognized shoots before opening them.
            # Everyone else is searchable on demand against the same source index.
            for row in collection.queue[:WARMED_SETS]:
                self.open(organizer, state, {'target': row['id']}, queue=False)
        return review

    def current(self, organizer, body, state, check_placement=False):
        review = self.sessions.get(body.get('session'))
        if review is None or not review.collection.current(organizer, state, check_placement):
            raise SessionExpired('The collection, Library placements or analysis changed. Reopen Finish this shoot.')
        return review

    def inbox(self, collection):
        warmed = {}; preparing = False
        for review in self.sessions.values():
            if review.collection is not collection or not review.target or not review.future:
                continue
            if not review.future.done():
                preparing = True
            elif not review.future.cancelled() and not review.future.exception():
                warmed[review.target] = sum(len(s['rows']) for s in review.future.result()['review'])
        rows = [dict(row, candidate_count=warmed.get(row['id'])) for row in collection.queue]
        return sorted(rows, key=lambda row: (row['candidate_count'] is None, -(row['candidate_count'] or 0))), preparing

    def close(self):
        for review in tuple(self.sessions.values()):
            review.cancel()
        self.worker.shutdown(wait=False, cancel_futures=True)


def photo_ids(organizer, ids):
    if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
        raise ValueError('Choose saved photos.')
    ids = organizer.valid_ids(ids)
    if any(organizer.catalog[i].get('media_type', 'image') != 'image' for i in ids):
        raise ValueError('Choose still photos for this shoot.')
    return ids


def _row(organizer, ident, post, position, **fields):
    return dict(organizer.image(ident, refresh_placement=False), position=position,
                display_name=original_name(organizer.catalog[ident], post), **fields)


def _post(source, post, count):
    return {k: source[post][k] for k in ('id', 'label')} | {'count': count}


def _row_choice(organizer, review, post, pos, ident, clue, view, competitors=()):
    disposition = review.disposition(ident)
    obstacle = review.obstacle(ident)
    if view == 'review':
        eligible = not obstacle and not disposition
        reason = obstacle or {'hold': 'Held for this Set', 'different': 'Different shoot for this Set'}.get(disposition) or clue
    else:
        eligible = bool(disposition)
        reason = 'Held for this Set' if disposition == 'hold' else 'Different shoot for this Set'
    rivals = [dict(group_label(review.collection.groups[key]),
                    reference=organizer.image(ref, refresh_placement=False), score=round(score, 3))
                    for key, (score, ref) in competitors]
    for key in sorted(review.collection.membership(ident) - {review.target}):
        group = review.collection.groups.get(key) or {'id': key, 'library_id': key.removeprefix('library:'),
            'members': [], 'name': review.collection.placement.get('set_names', {}).get(key.removeprefix('library:'), 'Library Set')}
        ref = next((i for i in group['members'] if i != ident), None)
        rivals.append(dict(group_label(group), reference=organizer.image(ref, refresh_placement=False) if ref else None))
    return _row(organizer, ident, post, pos+1, eligible=eligible, reason=reason,
                disposition=disposition, competitors=rivals)


def _observe(review, row, post, surface, view):
    key = (post, row['position'], surface)
    eligible = row['eligible']
    if eligible:
        review.seen[row['id']][key] = {'post': post, 'position': row['position'], 'surface': surface,
                                      'view': view, 'reason': row['reason']}


def _anchor(organizer, review, body):
    c = review.collection
    focus = review.focus or next(iter(review.references), None)
    if not focus:
        return None, [], None
    posts = c.items[focus].get('sources', {}).keys() & c.posts.keys()
    posts = sorted(posts, key=lambda p: (c.posts[p]['kind'] == 'folder', p in c.mixed, len(c.posts[p]['ids']), p))
    options = [_post(c.posts,p,len(c.posts[p]['ids'])) for p in posts]
    if not posts:
        if body.get('source_post'):
            raise ValueError('The focused photo is unavailable in that original post.')
        return None, options, None
    post = body.get('source_post') or posts[0]
    if post not in posts:
        raise ValueError('The focused photo is unavailable in that original post.')
    if c.source.done():
        source = c.source.result()
        order = source.orders[post]
        focus_at = source.positions[post][focus]
        upload = source.uploads.get((post, focus))
    else:
        order = original_sequence(c.items, post, c.posts[post]['ids'])
        focus_at = order.index(focus)
        upload = upload_id(c.items[focus], post)
    count = len(order)
    offset_default = max(0, min(count-ANCHOR_SIZE, focus_at-ANCHOR_SIZE//2))
    offset = min(max(0, int(body.get('anchor_offset', offset_default))), max(0, count-1))
    end = min(count, offset+ANCHOR_SIZE)
    reason = 'Original post order' if post not in c.mixed else 'Original post order · marked mixed'
    rows = [_row_choice(organizer, review, post, n, order[n], reason, 'review') for n in range(offset, end)]
    for row in rows:
        _observe(review, row, post, 'anchor', 'review')
    range_hint = None
    if post not in c.mixed and upload:
        first = last = focus_at
        while first > 0 and last-first < MAX_UPLOAD_HINT and upload_id(c.items[order[first-1]], post) == upload:
            first -= 1
        while last+1 < count and last-first < MAX_UPLOAD_HINT and upload_id(c.items[order[last+1]], post) == upload:
            last += 1
        if 1 < last-first < MAX_UPLOAD_HINT:
            eligible = [i for i in order[first:last+1] if not review.obstacle(i) and not review.disposition(i)]
            range_hint = {'start': first+1, 'end': last+1, 'total': last-first+1,
                          'count': len(independent(c.items, eligible, MAX_UPLOAD_HINT, key=c.family)), 'reason': 'Recorded upload ID ' + upload}
    range_offer = None
    if 'range_start' in body or 'range_end' in body:
        first, last = sorted((int(body.get('range_start', 0)), int(body.get('range_end', 0))))
        if not 1 <= first <= last <= count or last-first >= 15000:
            raise ValueError('Choose two positions in this original post (up to 15,000 photos).')
        eligible = {order[pos]: pos for pos in range(first-1, last)
                    if not review.obstacle(order[pos]) and not review.disposition(order[pos])}
        included = independent(c.items, eligible, 15000, key=c.family)
        for ident in included:
            pos = eligible[ident]
            review.seen[ident][(post, pos+1, 'anchor')] = {
                'post':post, 'position':pos+1, 'surface':'anchor', 'view':'review', 'reason':'Explicit original-order range'}
        range_offer = {'start': first, 'end': last, 'ids': included,
                       'positions': [eligible[ident]+1 for ident in included],
                       'excluded': last-first+1-len(included)}
    at = lambda n: _row(organizer, order[n], post, n+1) if 0 <= n < count else None
    anchor = {'id': 'anchor:'+post, 'post': _post(c.posts, post, count), 'before': at(offset-1),
              'after': at(end), 'rows': rows, 'focus_id': focus, 'focus_position': focus_at+1,
              'offset': offset, 'total': count, 'page_size': ANCHOR_SIZE, 'has_before': offset>0, 'has_after': end<count,
              'suggested_range': range_hint, 'mixed': post in c.mixed}
    return anchor, options, range_offer


def _retain(organizer, previous, review, ids):
    retained = []
    for ident in photo_ids(organizer, ids):
        if review.obstacle(ident) or review.disposition(ident):
            continue
        proofs = [proof for proof in previous.evidence(ident) if proof['view'] == 'review']
        if not proofs:
            continue
        for proof in proofs:
            post, pos = proof['post'], proof['position']
            review.seen[ident][(post, pos, 'retained')] = {
                'post': post, 'position': pos, 'surface': 'retained', 'view': 'review',
                'previous_set': previous.target, 'reason': 'Selected and retained when choosing a destination'}
        retained.append(ident)
    return retained


def load(organizer, body):
    with organizer.lock, organizer.bulk.lock:
        organizer.bind()
        organizer.check_selection_scope(body.get('job'), body.get('scope'))
        state = organizer.state()
        if body.get('revision') != state['revision']:
            from organizer import OrganizerRevisionChanged
            raise OrganizerRevisionChanged('Review changed in another window. Reopen Finish this shoot.')
        organizer.refresh_library_placement(force=not body.get('session'), include_rapid=True)
        finish = organizer.finish_shoots
        view = body.get('view', 'review')
        if view not in VIEWS:
            raise ValueError('Choose a shoot review list.')
        prior = (finish.current(organizer, {'session': body['previous_session']}, state, check_placement=True)
                 if body.get('previous_session') else None)
        review = (finish.current(organizer, body, state, check_placement=True) if body.get('session')
                  else finish.open(organizer, state, body))
        retained = _retain(organizer, prior, review, body.get('recheck_ids', [])) if prior else []
        c = review.collection
        anchor, posts, range_offer = _anchor(organizer, review, body) if view == 'review' else (None, [], None)
        preparing = bool(review.future and not review.future.done())
        results = review.future.result() if review.future and not preparing else {}
        rows = results.get(view, [])
        if anchor is not None:
            post = anchor['post']['id']
            first = anchor['offset']; end = first + len(anchor['rows'])
            other = [row for row in rows if row['post'] != post]
            same = [row for row in rows if row['post'] == post
                    and (row['rows'][-1][0] < first or row['rows'][0][0] >= end)]
            rows = other + same
        queue, warming = finish.inbox(c)
        preparing = preparing or (body.get('queue_only') is True and warming)
        total = len(rows)
        offset = min(max(0, int(body.get('offset', 0))), max(0, (total-1)//REVIEW_PAGE*REVIEW_PAGE))
        strips = []
        for raw in rows[offset:offset+REVIEW_PAGE]:
            post = raw['post']
            count = len(c.source.result().orders[post])
            images = [_row_choice(organizer, review, post, pos, ident, clue, view, others)
                      for pos, ident, clue, others in raw['rows']]
            for row in images:
                _observe(review, row, post, 'strip', view)
            before = _row(organizer, raw['before'], post, images[0]['position']-1) if raw['before'] else None
            after = _row(organizer, raw['after'], post, images[-1]['position']+1) if raw['after'] else None
            strips.append({'id': post+':'+str(images[0]['position']), 'post': _post(c.posts, post, count),
                           'before': before, 'after': after, 'rows': images, 'mixed': post in c.mixed})
        return {'status': 'preparing' if preparing else 'ready', 'session': review.token,
                'target': group_label(review.group) if review.group else None, 'anchor': anchor,
                'anchor_posts': posts, 'range': range_offer, 'queue': queue,
                'references': [organizer.image(i, refresh_placement=False) for i in review.references],
                'starting_ids': review.starting, 'rechecked_ids': retained,
                'strips': strips, 'total': total, 'offset': offset, 'page_size': REVIEW_PAGE,
                'analyzed': c.analyzed, 'total_photos': c.total_photos,
                'held_count': sum(len(s['rows']) for s in results.get('held', [])),
                'different_count': sum(len(s['rows']) for s in results.get('different', []))}


def validate(organizer, body, state):
    review = organizer.finish_shoots.current(organizer, body, state)
    action = body.get('action')
    if action not in ('add', 'hold', 'different', 'reconsider'):
        raise ValueError('Choose a shoot review action.')
    ids = photo_ids(organizer, body.get('ids', []))
    if not ids and not (action == 'add' and review.starting):
        raise ValueError('Select at least one photo.')
    allowed = ('held', 'different') if action == 'reconsider' else ('review',)
    starting = set(review.starting)
    if any(not (action == 'add' and i in starting)
           and not any(proof['view'] in allowed for proof in review.evidence(i)) for i in ids):
        raise ValueError('Select photos shown as eligible in this shoot review.')
    if action != 'add' and not review.group:
        raise ValueError('Save the shoot as a Set before recording these decisions.')
    # Check the current private projection before the normal save transaction.
    placement = organizer.library_placement or {}
    live = placement.get('set_ids_by_sha')
    owner = placement.get('key', (None, None))[1] or organizer.category_catalog().get('character_id')
    if review.group and review.group.get('library_id') and live is None and owner:
        raise ValueError('Connect the Library before changing this Set.')
    groups = live_groups(organizer, placement, include_discarded=True)
    target = groups.get(review.target)
    if review.target and (not target or target.get('in_purgatory') or target.get('library_id') != review.group.get('library_id')):
        raise ValueError('This destination changed. Reopen Finish this shoot.')
    if target and target.get('library_id') and live is not None:
        linked = target['library_id']
        if 'set_dates' in placement and linked not in placement['set_dates'] and linked not in placement.get('set_names', {}):
            raise ValueError('This destination is no longer in the active Library.')
    if action != 'add':
        return review, action, ids, None
    # The Selected view supplies the starting photo's exact position in the ordered choices.
    ordered = body.get('use_selection_order') is True and starting.issubset(ids)
    chosen = ids if ordered or not starting else list(dict.fromkeys([*review.starting, *ids]))
    if len(chosen) != len(independent(organizer.catalog, chosen, 15000)):
        raise ValueError('Some selected photos are recorded copies. Choose one keeper for each photo.')
    # Only explicitly selected, surviving, unassigned photos can create a Set.
    if any(review.obstacle(i) or review.disposition(i) for i in chosen):
        raise ValueError('A selected photo is already assigned, unavailable, or held. Refresh this shoot.')
    known = set()
    choices = state.get('duplicate_choices', {})
    def current_hashes(ident):
        return organizer.hashes(ident) | ({target} if (target := explicit_duplicate(organizer.catalog[ident], choices, placement)[0]) else set())
    for ident in chosen:
        resolved, error = explicit_duplicate(organizer.catalog[ident], choices, placement)
        if error:
            raise ValueError(error + '. Reopen Finish this shoot.')
        hashes = current_hashes(ident)
        if hashes & known:
            raise ValueError('Some selected photos resolve to the same Library copy. Choose one photo for it.')
        if resolved and live and live.get(resolved):
            raise ValueError('A saved Library copy is now assigned. Reopen Finish this shoot.')
        known.update(hashes)
    occupied = {i for group in groups.values() for i in group['members'] if i in organizer.catalog}
    if (known & (placement.get('held_hashes') or set())
            or any(known & current_hashes(i) for i in occupied)):
        raise ValueError('A selected photo is now assigned or held. Reopen Finish this shoot.')
    return review, action, chosen, groups
