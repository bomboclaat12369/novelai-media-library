"""Review-only group sessions. All decisions use the Organizer's normal transaction."""
import uuid
from concurrent.futures import CancelledError
from urllib.parse import urlencode

import tracking
import suggested_shoots
import post_filmstrip
import post_pairs
import outfit_evidence
import download_posts
from set_matching import independent_photos
from likely_shoots import PHOTO_REVIEW_RULE, FOCUSED_SCORE, FRAGMENT_SCORE
from likely_sets import RULE, proposal_key, review_queue
from likely_shoots import RULE as COMPLETION_RULE, ShootFinder, eligible_additions, eligible_families, without_post
from organizer_auto_sets import REVIEWED_ADDITIONS, live_memberships, matching_inputs, remaining
from organizer_finish_shoot import blocked_hashes, dispositions
from organizer_splits import pair_key, pending

DISMISSED = 'likely-set-group'
SEPARATE_GROUPS = 'separate-pending-shoots'
SHOOT_DECISION = 'Marked Hold or Different shoot for this Set. Reconsider in Finish this shoot.'


def blocked_for_destination(organizer, db, destination, ids):
    if not destination:
        return set()
    blocked = blocked_hashes(destination, dispositions(db, organizer.scope))
    if not blocked:
        return set()
    members = set(destination.get('members', ()))
    return {i for i in ids if i not in members and i in organizer.catalog and organizer.hashes(i) & blocked}


def extra_library_names(library, owner, catalog, known):
    # The duplicate catalog labels regular Sets with images. Empty or video-only
    # Sets and Library review Sets also reserve their names for this character.
    names = {}
    if set(catalog.get('set_dates', {})) - known.keys():
        names.update({g['id']: g['name'] for g in library.request('/api/library').get('sets', [])
                      if g.get('character_id') == owner and g.get('kind', 'set') == 'set'})
    held = library.request('/api/review-sets?' + urlencode({'character_id': owner}))
    names.update({g['id']: g['name'] for g in held.get('sets', [])
                  if g.get('character_id') == owner and g.get('kind', 'set') == 'set'})
    return names


def occupied_names(organizer, groups, except_target=None):
    target = groups.get(except_target, {})
    linked = {target.get('library_id'), target.get('library_review_id')}
    names = [g['name'] for gid, g in groups.items() if gid != except_target]
    placement = organizer.library_placement or {}
    for source in ('set_names', 'reserved_set_names'):
        names.extend(name for sid, name in placement.get(source, {}).items() if sid not in linked)
    return {name.strip().casefold() for name in names if name}


def numbered_name(name, names):
    from organizer import runtime_helpers
    numbered = runtime_helpers()['LibraryStore']._numbered_set_name
    candidate = numbered(name, names)
    # Leave room for the suffix within Workbench's 250-character draft limit.
    while len(candidate) > 250:
        stem, suffix = candidate.rsplit(' ', 1)
        stem = stem[:249-len(suffix)].rstrip()
        next_suffix = numbered(stem, names).rsplit(' ', 1)[1]
        candidate = f'{stem} {max(int(suffix), int(next_suffix))}'
    return candidate


def new_name(names):
    ordinal = 1
    while ('Shoot %03d' % ordinal).casefold() in names:
        ordinal += 1
    return 'Shoot %03d' % ordinal


class Review:
    def __init__(self, organizer, state, breadth):
        self.token = uuid.uuid4().hex
        self.job = organizer.bound
        self.scope = organizer.scope
        self.revision = state.get('revision', 0)
        self.items = organizer.catalog
        self.vectors = organizer.vector_by_id
        self.recipe = organizer.recipe
        self.breadth = breadth
        self.rows = []
        self.training = {}
        self.seen_additions = {}
        self.visual = {}
        self.connected = {}
        self.compared = set()

    def current(self, organizer, state):
        return (self.job == organizer.bound and self.scope == organizer.scope
                and self.revision == state.get('revision',0) and self.items is organizer.catalog
                and self.vectors is organizer.vector_by_id and self.recipe == organizer.recipe)


def session(organizer, body, state):
    review = organizer.likely_reviews.get(body.get('session'))
    if not review or not review.current(organizer, state):
        raise ValueError('The collection changed. Refresh the likely groups before continuing.')
    return review


def register(organizer, review):
    sessions = organizer.likely_reviews
    if len(sessions) >= 4:
        # Stepping through automatic matches should not evict every open suggestion list.
        oldest = next((k for k,r in sessions.items() if r.breadth=='matched'),next(iter(sessions)))
        del sessions[oldest]
    sessions[review.token] = review


def matched_session(organizer, target, previous=None):
    """Manual suggestions for a specific draft. Do not confirm the automatic members."""
    review = Review(organizer, organizer.state(), 'matched')
    review.rows = [dict(key=review.token, target=target, members=[], posts={}, reference_evidence={},
                        source_links=[], rule_version='matched-set-suggestions-v1')]
    # Keep displayed evidence when navigating or confirming the automatic members.
    # Every selected photo is still revalidated in the save transaction.
    prior = organizer.likely_reviews.get(previous) if isinstance(previous,str) else None
    if (prior and prior.breadth=='matched' and prior.scope==review.scope and prior.items is review.items
            and prior.rows and prior.rows[0]['target']==target):
        review.visual[review.token] = dict(prior.visual.get(previous, {}))
        del organizer.likely_reviews[previous]
    register(organizer,review)
    return review.token,review.token in review.visual


def load_page(organizer, body):
    result = load_snapshot(organizer, body)
    check = result.pop('_outfit_check', None)
    if check:
        review, row, inputs = check
        # Only compare the open group. Never run a model under the organizer lock.
        evidence = outfit_evidence.run_local(*inputs)
        with organizer.lock, organizer.bulk.lock:
            organizer.bind()
            if not review.current(organizer, organizer.state()) or organizer.likely_reviews.get(review.token) is not review:
                raise ValueError('The collection changed while checking outfits. Refresh the groups.')
            row['outfit_check'] = evidence
            if evidence['conflicts']:
                row['check_individually'] = True
            result.update(outfit_check=evidence,check_individually=bool(row.get('check_individually')))
    return result


def load_snapshot(organizer, body):
    with organizer.lock, organizer.bulk.lock:
        organizer.bind()
        organizer.check_collection_idle(body)
        state = organizer.state()
        if body.get('session'):
            review = session(organizer, body, state)
            if review.breadth == 'matched':
                if not (body.get('related') and review.rows and body.get('target')==review.rows[0]['target']):
                    raise ValueError('Reopen the matched Set to see current suggestions.')
                return related_page(organizer, review, body, state)
            if review.breadth in ('filmstrip','batch'):
                return post_filmstrip.page(organizer, review, body)
            if 'source_post' in body:
                return source_page(organizer, review, body, state)
            if body.get('related'):
                return related_page(organizer, review, body, state)
            return page(organizer, review, body, state)
        breadth = body.get('breadth','closest')
        pairs_only = breadth == 'pairs'
        if pairs_only:
            breadth = 'batch'
        organizer.refresh_library_placement(force=True, include_set_names=True, include_rapid=breadth in ('filmstrip','batch','shoots'))
        if breadth not in ('closest','broader','partial','started','shoots','filmstrip','batch'):
            raise ValueError('Choose a group review list.')
        review = Review(organizer, state, breadth)
        with organizer.db() as db:
            groups, excluded, mixed, available = reviewable_photos(organizer, state, db, started=breadth=='started')
            dismissed = {r[0] for r in db.execute('SELECT id FROM rejected WHERE scope=? AND context=?',
                                                   (organizer.scope, DISMISSED))}
            unfinished = []
            for saved in state.get('likely_remainders', {}).values():
                members = [i for i in saved['members'] if i in available and saved['posts'].get(i) not in mixed]
                if not members:
                    continue
                excluded.update(members)
                if saved['breadth'] == breadth:
                    unfinished.append(remainder(organizer, saved, members, breadth))
            families = eligible_families(organizer, state, available - excluded, groups, excluded)
            free = set(families)
            decisions = dispositions(db, organizer.scope)
            holds = {gid: blocked_hashes(g, decisions) for gid, g in groups.items()} if decisions else {}
            if breadth == 'started':
                for context, digest in db.execute('SELECT context,id FROM rejected WHERE scope=? AND context LIKE ?',
                                                  (organizer.scope, REVIEWED_ADDITIONS + '%')):
                    holds.setdefault(context[len(REVIEWED_ADDITIONS):], set()).add(digest)
        sources = organizer.finish_shoots.source
        if breadth in ('shoots','batch'):
            intake = download_posts.database(organizer.engine.state_dir, organizer.bulk.current)
            held_posts = set(organizer.held_by_post)
        matrix, vector_ids = organizer.matrix, organizer.vector_ids
    # All expensive comparisons run on a read-only snapshot outside the writer lock.
    if breadth not in ('started','shoots','filmstrip','batch'):
        review.rows, review.training = review_queue(review.items, review.vectors, groups, excluded, mixed,
                                                   dismissed, review.breadth)
    try:
        source_index = sources.result()
    except CancelledError:
        raise ValueError('The collection changed while finding groups. Refresh to use the current photos.') from None
    review.finder = ShootFinder(review.items, review.vectors, matrix, vector_ids, source_index, mixed, free)
    if breadth == 'filmstrip':
        review.strips = post_filmstrip.propose(review.items, review.vectors, free, mixed, dismissed, source_index, families)
        review.order_checks,_ = post_pairs.find(review.items,review.vectors,source_index,families,
                                               mixed,dismissed,set(),set(),warnings_only=True)
        for post in review.order_checks:
            review.strips.setdefault(post, [])
    if breadth in ('shoots','batch'):
        reserved = set()
        suggestions = suggested_shoots.suggestions(review.items, review.vectors, free, mixed, dismissed, source_index, families, reserved)
        receipts = post_pairs.complete_receipts(intake, review.items, source_index.orders) - held_posts
        _,pairs = post_pairs.find(review.items,review.vectors,source_index,families,mixed,dismissed,receipts,reserved)
        # Reserve all original proposals before looking for additional outfit groups.
        suggestions.extend(pairs)
        reserved.update(i for row in pairs for i in row['members'])
        suggestions.extend(suggested_shoots.recover(review.items, review.vectors, source_index,
                                                    families, mixed, dismissed, reserved))
        review.shoot_counts = dict(shoots=len(suggestions),
                                   pairs=sum(r['rule_version'] in post_pairs.PAIR_RULES for r in suggestions),
                                   batch=sum(not r['check_individually'] for r in suggestions))
        if breadth == 'batch':
            review.strips = post_filmstrip.batches(suggestions)
            if pairs_only:
                review.strips = {p:runs for p,runs in review.strips.items()
                                 if runs[0]['evidence']['rule_version'] in post_pairs.PAIR_RULES}
        else:
            review.rows = suggestions
    if breadth == 'started':
        review.rows = review.finder.started_sets(groups, excluded, dismissed, holds,
                                                 outfit=body.get('suggestion_mode') == 'outfit')
    if breadth in ('closest','partial'):
        review.rows.extend(review.finder.missed_groups(review.rows, groups, excluded, dismissed, holds,
                                                       partial=breadth == 'partial'))
    review.rows = unfinished + review.rows
    with organizer.lock, organizer.bulk.lock:
        organizer.bind()
        if not review.current(organizer, organizer.state()):
            raise ValueError('The collection changed while finding groups. Refresh to use the current photos.')
        register(organizer,review)
        if breadth in ('filmstrip','batch'):
            return post_filmstrip.page(organizer, review, body)
        return page(organizer, review, body, state)


def matching_posts(organizer, row, *, include_browsed=True):
    keys = list(row['posts'].values())
    keys.extend(row.get('matching_sources', ()))
    if include_browsed:
        keys.extend(row.get('browsed_sources', ()))
    keys.extend(hit['post'] for hit in row.get('addition_evidence', {}).values())
    for link in row['source_links']:
        keys.extend([link['source']] if 'source' in link else link.get('sources', []))
    return [key for key in dict.fromkeys(keys) if key in organizer.posts]


def remainder(organizer, row, members, breadth, placed=()):
    sources = matching_posts(organizer, row)
    posts = {i: row['posts'].get(i) or next((p for p in sources if p in organizer.catalog[i]['sources']), None)
             for i in members}
    return {'key': 'remaining:' + proposal_key(organizer.catalog, members, None),
            'parent_group': row.get('parent_group') or row['key'], 'members': members,
            'check_individually': bool(row.get('check_individually')),
            'outfit_warning': bool(row.get('outfit_warning')),
            'posts': posts, 'positions': {i: row['positions'][i] for i in members if i in row['positions']},
            'matching_sources': sources, 'breadth': breadth, 'placed_sets': list(dict.fromkeys(placed or row.get('placed_sets', ()))),
            'target': None, 'alternatives': [], 'references': [], 'reference_evidence': {}, 'source_links': [],
            'rule_version': 'manual-group-remainder-v1'}


def advance(organizer, review, offer, consumed, state, unavailable_targets, keep, retained=(), placed=(), discarded=()):
    # Stage the next queue alongside the database transaction. Install it only after commit.
    pending_rows = []
    before = state.get('likely_remainders', {})
    saved = dict(before)
    current_key = None
    claimed = consumed.union(retained)
    for row in review.rows:
        original = row.get('parent_group') or row['key']
        current = row is offer
        remaining = [i for i in row['members'] if i not in (consumed if current else claimed)]
        affected = (current or len(remaining) != len(row['members']) or row['target'] in unavailable_targets
                    or bool(discarded and any(i in discarded for i in row['posts'])))
        if not affected:
            pending_rows.append(row)
            continue
        saved.pop(original, None)
        if not keep:
            continue
        if current:
            remaining = list(dict.fromkeys([*remaining, *retained]))
        if remaining:
            if review.breadth == 'started':
                if row['target'] in unavailable_targets:
                    continue
                # These candidates can be rebuilt from their saved Set. Leave candidates
                # for other Sets available and keep this destination on a partial save.
                key = proposal_key(organizer.catalog, remaining, row['target'])
                remaining_ids=set(remaining)
                evidence={i:hit for i,hit in row['reference_evidence'].items() if i in remaining_ids}
                posts={i:row['posts'].get(i) or next((p for p in matching_posts(organizer,row)
                       if p in organizer.catalog[i]['sources']),None) for i in remaining}
                pending_rows.append(dict(row, key=key, members=remaining, posts=posts,
                                    seeded_hits={i:h for i,h in row['seeded_hits'].items() if i in remaining_ids},
                                    reference_evidence=evidence))
                if current:
                    current_key = key
                continue
            next_row = remainder(organizer, row, remaining, review.breadth, placed if current else ())
            pending_rows.append(next_row)
            saved[original] = next_row
            if current:
                current_key = next_row['key']
    if before != saved:
        changed = set(before) | set(saved)
        state['undo']['previous_likely_remainders'] = {k: before.get(k) for k in changed if before.get(k) != saved.get(k)}
        state['likely_remainders'] = saved
    return pending_rows, current_key


def finish_additions(organizer, db, state, offer, selected):
    # Only the proposed photos in this Set's review were considered. Photos from
    # browsing a whole post or the similar-photo sidebar can still be suggested.
    unchecked = sorted(set(offer['members']) - set(selected))
    context = REVIEWED_ADDITIONS + offer['target']
    hashes = sorted({h for ident in unchecked for h in organizer.hashes(ident)})
    added = [h for h in hashes if db.execute('INSERT OR IGNORE INTO rejected VALUES (?,?,?)',
                                             (organizer.scope, context, h)).rowcount]
    state['undo']['reviewed_additions'] = {'context': context, 'hashes': added}
    tracking.journal().event(db, 'decision.finish_set_additions', organizer.scope,
                             {'set': offer['target'], 'key': offer['key'], 'selected': list(selected),
                              'unchecked': unchecked, 'source_hashes': hashes, 'rule': offer['rule_version']})


def mark_separate(organizer, db, state, other_sets, target):
    added = []
    for other in dict.fromkeys(other_sets):
        if not other or other == target:
            continue
        key = pair_key(other, target)
        if db.execute("INSERT OR IGNORE INTO rejected VALUES (?,'split-set-pair',?)", (organizer.scope, key)).rowcount:
            added.append(key)
    if added:
        state['undo']['likely_separate_pairs'] = added
        tracking.journal().event(db, 'decision.keep_likely_sets_separate', organizer.scope,
                                 {'set': target, 'other_sets': list(other_sets), 'pairs': added})


def reviewable_photos(organizer, state, db, *, started=False):
    groups, excluded, mixed = matching_inputs(organizer, state, db, reviewing_remainders=True, use_saved_held_sets=started)
    excluded.update(i for g in pending(organizer, db, groups, excluded).values() for i in g['members'])
    return groups, excluded, mixed, set(remaining(organizer, groups)) - excluded


def post_photos(organizer, source):
    original = organizer.ordered(organizer.posts[source]['ids'], 'original', source)
    post_ids = organizer.post_ids(source)
    visible = set(post_ids)
    photos = [i for i in original if i in visible and not organizer.catalog[i].get('quarantine_only')
              and organizer.catalog[i].get('media_type', 'image') == 'image']
    return original, post_ids, photos


def owns_photo(organizer, group, ident):
    if ident in group.get('removed_members', ()):
        return False
    sid = group.get('library_id')
    if sid:
        if sid in live_memberships(organizer, ident):
            return True
        if sid in organizer.catalog[ident].get('existing_sets', ()):
            return False
    return ident in group['members']


def destination_photos(organizer, destination):
    members = destination.get('members', ())
    ownership = dict(destination, members=set(members), removed_members=set(destination.get('removed_members', ())))
    return [i for i in members if i in organizer.catalog
            and i not in organizer.discarded and not organizer.catalog[i].get('quarantine_only')
            and organizer.catalog[i].get('media_type', 'image') == 'image' and owns_photo(organizer, ownership, i)]


def photo_memberships(organizer, groups, ids):
    """Resolve the same saved and live destinations for both review grids."""
    placement = organizer.library_placement or {}
    linked = {g['library_id']: g for g in groups.values() if g.get('library_id')}
    library_names = placement.get('set_names', {})
    assigned = {ident: [] for ident in ids}
    for group in groups.values():
        for ident in group['members']:
            if ident in assigned and owns_photo(organizer, group, ident):
                assigned[ident].append(group)
    result = {}
    for ident, memberships in assigned.items():
        for sid in sorted(live_memberships(organizer, ident)):
            group = linked.get(sid)
            if group and ident in group.get('removed_members', ()):
                continue
            memberships.append(group or {'id': 'library:' + sid, 'name': library_names.get(sid, 'a Library Set')})
        names = list(dict.fromkeys(g['name'] for g in memberships))
        targets = {g['id']: g['name'] for g in memberships if not g.get('in_purgatory')}
        if not names and organizer.catalog[ident]['sha'] in placement.get('held_set_hashes', ()):
            names.append('a Set under review')
        result[ident] = dict(set_names=names, destination_sets=targets)
    return result


def related_fragments(rows, current, candidates):
    """Only offer a shortcut when the whole other group is visible and eligible."""
    if len(candidates)<2:
        return []
    positions={i:n for n,i in enumerate(candidates)}
    fragments=[]
    for number,other in enumerate(rows,1):
        members=other['members']
        if (other is current or other.get('check_individually') or other.get('parent_group')
                or (current.get('outfit_parent') and current['outfit_parent']==other.get('outfit_parent'))
                or other.get('target') or not 2<=len(members)<=12 or not set(members)<=positions.keys()):
            continue
        fragments.append(dict(number=number,ids=members))
    return sorted(fragments,key=lambda g:min(positions[i] for i in g['ids']))


def mutual_fragments(organizer, rows, current, fragments, mixed, dismissed, unassigned_only):
    """Confirm a whole second group against the open one. Never follow a chain."""
    members = current['members']
    can_join = (not current.get('parent_group') and not current.get('target')
                and not current.get('check_individually') and 2 <= len(members) <= 12)
    def needs_support(other):
        return any(r.get('rule_version')==post_pairs.POST_PARTNERS for r in (current,other))
    supported = set()
    fragments[:] = [f for f in fragments if suggested_shoots.compatible_profiles(
        current,rows[f['number']-1],organizer.vector_by_id)]
    # Bound reverse ranking to the best few fully visible groups, on demand only.
    for fragment in (fragments[:3] if can_join else []):
        other = rows[fragment['number']-1]
        combined = members + other['members']
        if (len(set(combined)) != len(combined)
                or any(mixed.intersection(organizer.catalog[i]['sources']) for i in combined)
                or proposal_key(organizer.catalog,combined,None) in dismissed
                or suggested_shoots.outfit_warning(combined,organizer.vector_by_id)):
            continue
        reverse = organizer.related(dict(ids=other['members'],focused=True,
                                         unassigned_only=unassigned_only),review=True)
        if needs_support(other):
            visible = {p['id'] for p in reverse['images']} - set(reverse.get('outfit_checks',()))
            if len(visible.intersection(members))*2<len(members):
                continue
            # In a compilation one shared pose can link two unrelated pairs.
            if len(members)==len(other['members'])==2 and not set(members)<=visible:
                shared = set(current.get('posts',{}).values()) & set(other.get('posts',{}).values())
                if any(len(organizer.posts[p]['ids']) > suggested_shoots.MAX_SHOOT
                       for p in shared if p in organizer.posts):
                    continue
            supported.add(fragment['number'])
        if set(members) <= set(reverse.get('fragment_candidates',())):
            fragment.update(join_key=other['key'],combined=len(combined))
    # A pair can be internally convincing but unrelated to the open Set.
    # The individual photos remain accessible when reverse support is weak.
    fragments[:] = [f for f in fragments if f['number'] in supported
                    or not needs_support(rows[f['number']-1])]
    fragments.sort(key=lambda f:'join_key' not in f)


def comparison_support(ids, scores):
    """Keep bulk eligibility separate from evidence for individual review."""
    strong = [i for i in ids if scores[i] >= FRAGMENT_SCORE]
    if len(strong)*4 >= len(ids)*3:
        return strong, 'strong'
    # Require more than a single shared pose. Only compare entire groups
    # from the bounded window, even if their other views are less similar.
    focused = sum(scores[i] >= FOCUSED_SCORE for i in ids)
    if (focused >= 2 and focused*2 >= len(ids)
            and (len(strong) >= 3 or max(scores[i] for i in ids) >= .90)):
        return strong, 'individual'
    return strong, None


def comparison_groups(organizer, rows, current, window, existing, available, mixed, dismissed, unassigned_only):
    """Find review-only siblings. A weak member never qualifies for a bulk check."""
    members = current['members']
    if (current.get('parent_group') or current.get('target') or current.get('check_individually')
            or not 2 <= len(members) <= 32):
        return []
    positions = {k:n for n,k in enumerate(window)}
    options = []
    for number,other in enumerate(rows,1):
        ids = other['members']
        if (other is current or number in existing or other.get('parent_group')
                or (current.get('outfit_parent') and current['outfit_parent']==other.get('outfit_parent'))
                or other.get('target') or other.get('check_individually') or not 2 <= len(ids) <= 32
                or not set(ids) <= window.keys() or not set(ids) <= available):
            continue
        strong, mode = comparison_support(ids,window)
        if not mode:
            continue
        combined = members + ids
        if (len(set(combined)) != len(combined)
                or any(mixed.intersection(organizer.catalog[i]['sources']) for i in combined)
                or proposal_key(organizer.catalog,combined,None) in dismissed):
            continue
        options.append((-len(strong)/len(ids), min(positions[i] for i in strong), number, strong, mode))
    result = []
    for _,_,number,strong,mode in sorted(options)[:3]:
        other = rows[number-1]
        ids = other['members']
        if (not suggested_shoots.compatible_profiles(current,other,organizer.vector_by_id)
                or suggested_shoots.outfit_warning(members+ids,organizer.vector_by_id)):
            continue
        reverse = {}
        organizer.related(dict(ids=ids,focused=True,unassigned_only=unassigned_only),
                          review=True,group_window=reverse)
        if not set(members) <= reverse.keys():
            continue
        back, reverse_mode = comparison_support(members,reverse)
        if not reverse_mode:
            continue
        individual = 'individual' in (mode,reverse_mode)
        if individual and not suggested_shoots.compatible_profiles(
                current,other,organizer.vector_by_id,extended=True):
            continue
        result.append(dict(number=number,key=other['key'],ids=ids,strong=strong,
                           individual=individual,reverse_count=len(back),reverse_total=len(members)))
    return result


def linked_groups(organizer, rows, current, window, pool, existing, available, mixed, dismissed,
                  unassigned_only, *, browsing=None):
    """Open the rest of a related proposal for individual review, including other posts."""
    members = current['members']
    if not 2 <= len(members) <= 32 or not set(members) <= available:
        return []
    hits = {i:n for n,(i,score) in enumerate(window.items()) if score >= FOCUSED_SCORE}
    if browsing is None and len(hits) < 2:
        return []
    options = []
    result = []
    for number,other in enumerate(rows,1):
        ids = other['members']
        if (number in existing or other is current or other.get('target') or other.get('parent_group')
                or other.get('check_individually') or other.get('outfit_warning') or not 2 <= len(ids) <= 32):
            continue
        matched = [i for i in ids if i in hits]
        if browsing is not None and browsing.isdisjoint(ids):
            continue
        if browsing is None and len(matched) < 2:
            continue
        if not set(ids) <= pool or not set(ids) <= available:
            continue
        combined = members + ids
        if (not independent_photos(organizer.catalog,combined)
                or any(mixed.intersection(organizer.catalog[i]['sources']) for i in combined)
                or proposal_key(organizer.catalog,combined,None) in dismissed
                or not suggested_shoots.compatible_profiles(current,other,organizer.vector_by_id,extended=True)
                or suggested_shoots.outfit_warning(combined,organizer.vector_by_id)):
            continue
        if browsing is not None:
            # Show all preserves the original ranks. This is a link back to
            # the photo's own group, never a recommendation or a bulk action.
            result.append(dict(number=number,key=other['key'],ids=ids,strong=[],individual=True,browse=True))
        else:
            options.append((min(hits[i] for i in matched),number,matched))
    for _,number,matched in sorted(options)[:2]:
        other = rows[number-1]
        reverse, reverse_pool = {}, set()
        organizer.related(dict(ids=other['members'],focused=True,unassigned_only=unassigned_only),
                          review=True,group_window=reverse,group_pool=reverse_pool)
        back = sum(reverse.get(i,0) >= FOCUSED_SCORE for i in members)
        # Use the same peak as the existing individual comparison. A cluster
        # of borderline matches can come from unrelated shoots in one room.
        if (back < 2 or not set(members) <= reverse_pool or
                max(max(window[i] for i in matched), max(reverse.get(i,0) for i in members)) < .90):
            continue
        result.append(dict(number=number,key=other['key'],ids=other['members'],strong=[],
                           individual=True,linked=matched,reverse_count=back,reverse_total=len(members)))
    return result


def comparison_key(first, second):
    # Each proposal key already binds the full, ordered-by-hash membership.
    return '|'.join(sorted((first['key'],second['key'])))


def separated_photos(db, scope, review, row):
    pairs = {r[0] for r in db.execute('SELECT id FROM rejected WHERE scope=? AND context=?',
                                     (scope,SEPARATE_GROUPS))}
    if not pairs:
        return set()
    return {i for other in review.rows if comparison_key(row,other) in pairs for i in other['members']}


def separate_groups(organizer, body, state, db):
    review, row, groups, mixed, free = current_offer(organizer,body,state,db)
    _, other, _, _, _ = current_offer(organizer,dict(body,key=body.get('other_key')),state,db)
    key = comparison_key(row,other)
    ids = row['members'] + other['members']
    if (review.breadth!='shoots' or row is other or key not in review.compared
            or body.get('target') or len(set(ids))!=len(ids)
            or any(mixed.intersection(organizer.catalog[i]['sources']) for i in ids)
            or not set(ids) <= eligible_additions(organizer,state,set(ids)&free,groups)
            or any(r.get('parent_group') or r.get('target') or r.get('check_individually')
                   or r['key']!=proposal_key(organizer.catalog,r['members'],None) for r in (row,other))):
        raise ValueError('These groups changed. Refresh suggestions before separating them.')
    if not db.execute('INSERT OR IGNORE INTO rejected VALUES (?,?,?)',(organizer.scope,SEPARATE_GROUPS,key)).rowcount:
        raise ValueError('These groups are already marked separate.')
    state['undo'] = dict(action='reject',context=SEPARATE_GROUPS,ids=[key],likely_review=key)
    tracking.journal().event(db,'decision.separate_pending_groups',organizer.scope,dict(
        key=key,groups={r['key']:r['members'] for r in (row,other)},
        source_hashes={i:organizer.catalog[i]['sha'] for i in ids}))
    return review


def related_page(organizer, review, body, state):
    """Use the Posts ranker, keeping manual picks scoped to this review offer."""
    row = next((r for r in review.rows if r['key'] == body.get('key')), None)
    if not row:
        raise ValueError('Choose a pending group.')
    # Only the focused first page can recommend groups. On wider searches
    # the user can inspect a visible photo's group in its original context.
    original = set(row['members']) == set(organizer.valid_ids(body.get('ids',[])))
    inspect = (original and review.breadth=='shoots' and not body.get('target')
               and not body.get('suggestion_reference') and not row.get('check_individually')
               and not row.get('parent_group') and not row.get('target'))
    check_groups = inspect and body.get('suggestion_mode') != 'outfit'
    compare = check_groups and body.get('focused') and not body.get('offset')
    browse = inspect and (not check_groups or not body.get('focused'))
    window, pool = {}, set()
    with organizer.db() as db:
        groups, _, mixed, free = reviewable_photos(organizer, state, db)
        destination = destination_group(organizer, groups, body.get('target'))
        skipped = separated_photos(db,organizer.scope,review,row) if inspect else set()
        result = organizer.related(body,review=True,group_window=window if compare else None,
                                   shoots=review.breadth=='shoots',group_pool=pool if browse or compare else None,
                                   skip_focused=skipped)
        if skipped:
            for i in skipped:
                window.pop(i,None)
            result['fragment_candidates'] = [i for i in result.get('fragment_candidates',()) if i not in skipped]
        ids = {photo['id'] for photo in result['images']} | window.keys()
        if window or browse:
            ids.update(row['members'])
            for other in review.rows:
                if len(other['members']) <= 32 and not ids.isdisjoint(other['members']):
                    ids.update(other['members'])
        available = eligible_additions(organizer, state, ids & free, groups)
        blocked = blocked_for_destination(organizer, db, destination, ids)
        dismissed = {r[0] for r in db.execute('SELECT id FROM rejected WHERE scope=? AND context=?',
                     (organizer.scope,DISMISSED))} if window or browse or result.get('fragment_candidates') else set()
    seen = review.visual.setdefault(row['key'], {})
    connected = review.connected.setdefault(row['key'], set())
    # A pinned visual reference narrows the sidebar, while the post browser
    # follows all photos in the shoot, including its pending checks.
    shoot = dict.fromkeys([*destination_photos(organizer, destination), *body.get('ids', ())])
    if review.breadth == 'matched':
        result['sets'] = [g for g in result['sets'] if g['id'] != row['target']]
        reference = body.get('suggestion_reference')
        seeds = [reference] if reference else shoot
        seed_hashes = {i: organizer.catalog[i]['sha'] for i in seeds}
    posts = {}
    for ident in shoot:
        for key in organizer.catalog[ident]['sources']:
            if key in organizer.posts and key not in mixed:
                post = posts.setdefault(key, dict(id=key, label=organizer.posts[key]['label'], shared=0))
                post.update(shared=post['shared'] + 1, anchor_id=ident)
    result['shoot_posts'] = sorted(posts.values(), key=lambda p: (-p['shared'], p['label'], p['id']))
    connected.update((p['id'], p['anchor_id']) for p in [*result['posts'], *result['shoot_posts']])
    comparisons = []
    browsing = []
    checks = set(result.pop('outfit_checks',()))
    conflicts = set()
    if inspect and set(row['members']) <= free:
        visible = {p['id'] for p in result['images']} - checks
        if check_groups:
            conflicts = suggested_shoots.group_outfit_checks(row,review.rows,visible,organizer.vector_by_id)
            checks.update(conflicts)
        if browse:
            browsing = linked_groups(organizer,review.rows,row,{},pool-checks-skipped,set(),
                                     available-blocked,mixed,dismissed,False,browsing=visible)
    if window and set(row['members']) <= free:
        if conflicts:
            for i in conflicts:
                window.pop(i,None)
            result['fragment_candidates'] = [i for i in result.get('fragment_candidates',()) if i not in conflicts]
        first = related_fragments(review.rows,row,[i for i in result.get('fragment_candidates',())
                                                   if i in available and i not in blocked])
        comparisons = comparison_groups(organizer,review.rows,row,window,{f['number'] for f in first},
                                        available-blocked,mixed,dismissed,body.get('unassigned_only') is True)
        comparisons.extend(linked_groups(organizer,review.rows,row,window,pool-conflicts,
                           {f['number'] for f in first+comparisons},available-blocked,mixed,dismissed,
                           body.get('unassigned_only') is True))
    photos = {photo['id']:photo for photo in result['images']}
    for part in comparisons+browsing:
        for i in part['ids']:
            if i not in photos:
                photos[i] = dict(organizer.image(i),reason='Group comparison',sets=[])
    memberships = photo_memberships(organizer, groups, set(photos))
    for photo in photos.values():
        ident = photo['id']
        photo.update(memberships[ident])
        sources = [p for p in organizer.catalog[ident]['sources'] if p in organizer.posts and p not in mixed]
        source = sources[0] if sources else ''
        photo.update(source_key=source, source_label=organizer.posts[source]['label'] if source else '',
                     unavailable_reason=SHOOT_DECISION if ident in blocked else
                     'Already assigned or unavailable' if ident not in available or photo.get('media_type') == 'video' else '')
        seen[ident] = dict(source=source, reason=photo['reason'], context=result.get('context'),
                           suggestion_mode='outfit' if body.get('suggestion_mode') == 'outfit' else 'photoshoot')
        if 'strong' in result:
            seen[ident].update(ranking_rule=PHOTO_REVIEW_RULE,focused=bool(body.get('focused')))
        if ident in checks:
            photo['check_outfit'] = True
            seen[ident].update(check_outfit=True,outfit_check_source='group' if ident in conflicts else 'photo')
        if review.breadth == 'matched':
            seen[ident]['seed_hashes'] = seed_hashes
    for part in comparisons+browsing:
        part['photos'] = [photos[i] for i in part['ids']]
        for i in part['ids']:
            if part.get('browse'):
                if i not in visible:
                    seen[i].update(comparison_group=part['key'],comparison_rule='browse-group-v1')
                continue
            seen[i].update(comparison_group=part['key'],
                           comparison_rule=('linked-views-v1' if part.get('linked') else
                                            'group-review-individual-v1' if part['individual'] else 'group-review-90-v1'),
                           strong_member=i in part['strong'],reverse_count=part['reverse_count'],
                           reverse_total=part['reverse_total'])
    if comparisons:
        result['comparisons'] = comparisons
    if browsing:
        result['browse_groups'] = browsing
    candidates=result.pop('fragment_candidates',[])
    if (review.breadth=='shoots' and candidates and not destination and not row.get('check_individually')
            and set(row['members'])==set(body.get('ids',()))):
        eligible={p['id'] for p in result['images'] if not p['unavailable_reason']}
        result['fragments']=related_fragments(review.rows,row,[i for i in candidates if i in eligible])
        if result['fragments'] and set(row['members']) <= free:
            mutual_fragments(organizer,review.rows,row,result['fragments'],mixed,dismissed,
                             body.get('unassigned_only') is True)
        elif result['fragments']:
            result['fragments'] = []
        for fragment in result['fragments']:
            sibling=review.rows[fragment['number']-1]
            fragment['key']=sibling['key']
            for ident in fragment['ids']:
                seen[ident].update(suggested_group=sibling['key'],group_rule=sibling.get('rule_version'))
                if fragment.get('join_key'):
                    seen[ident]['mutual_group'] = 'whole-group-both-ways-v1'
    if inspect:
        for part in comparisons+browsing+result.get('fragments',[]):
            review.compared.add(comparison_key(row,part))
    return result


def source_page(organizer, review, body, state):
    row = next((r for r in review.rows if r['key'] == body.get('key')), None)
    source = body['source_post']
    if row is None or source not in organizer.posts:
        raise ValueError('Choose a matching post for this group.')
    with organizer.db() as db:
        groups, _, mixed, available = reviewable_photos(organizer, state, db)
    if source in mixed:
        raise ValueError('This post changed. Refresh the likely groups.')
    focus_id = body.get('focus_id')
    visual = review.visual.get(row['key'], {})
    if source not in matching_posts(organizer, row):
        known = set(visual) | set(row['members']) | set(row['references'])
        if (source, focus_id) not in review.connected.get(row['key'], ()) and (
                focus_id not in known or source not in organizer.catalog[focus_id]['sources']):
            raise ValueError('Choose a matching post for this group.')
        row.setdefault('browsed_sources', []).append(source)
    order = body.get('post_order', 'original')
    if order not in ('original', 'similar'):
        raise ValueError('Choose original post order or visual grouping.')
    original, post_ids, visible_photos = post_photos(organizer, source)
    available = eligible_additions(organizer, state, available & set(visible_photos), groups)
    chosen = body.get('destination', row['target']) or ''
    with organizer.db() as db:
        blocked = blocked_for_destination(organizer, db, destination_group(organizer, groups, chosen), visible_photos)
    positions = {ident: pos for pos, ident in enumerate(original, 1)}
    context = body.get('post_context') is True
    suggested = set(row['members'])
    included = set(visible_photos)
    if not context:
        included.difference_update(suggested)
    before_filter = len(included)
    if body.get('hide_assigned') is True:
        included.difference_update(organizer.assigned_photos(groups))
    ordered = original if order == 'original' else organizer.ordered(post_ids, 'similar', source)
    page_ids = [i for i in ordered if i in included]
    focus = None
    if context and 'post_offset' not in body:
        requested = body.get('focus_id')
        additions = [i for i, hit in row.get('addition_evidence', {}).items() if hit['post'] == source]
        if body.get('preserve_position') is True and requested in ordered:
            at = ordered.index(requested)
            focus = next((i for i in ordered[at:] if i in included), None) or next((i for i in reversed(ordered[:at]) if i in included), None)
        elif requested in included and (requested in suggested or requested in additions or requested in visual
                                      or requested in row['references'] or (source, requested) in review.connected.get(row['key'], ())):
            focus = requested
        else:
            candidates = [i for i in row['members'] if row['posts'].get(i) == source]
            focus = next((i for i in [*candidates, *row['members'], *row['references'], *additions] if i in included), None)
            if focus is None:
                witnesses = {link['survivor_sha'] for link in row['source_links']
                             if source in link.get('sources', ()) and link.get('survivor_sha')}
                focus = next((i for i in page_ids if organizer.catalog[i]['sha'] in witnesses), None)
    limit = 24
    at = page_ids.index(focus) if focus is not None else int(body.get('post_offset', 0))
    offset = max(0, min(at, len(page_ids) - 1)) // limit * limit
    photos = []
    visible_page = page_ids[offset:offset + limit]
    memberships = photo_memberships(organizer, groups, visible_page)
    for ident in visible_page:
        names = memberships[ident]['set_names']
        reason = SHOOT_DECISION if ident in blocked else '' if ident in available else ('In ' + ', '.join(names) if names else 'Unavailable for this group')
        photos.append(dict(organizer.image(ident), source_position=positions[ident], suggested=ident in suggested,
                           **memberships[ident], unavailable_reason=reason,
                           reason=row.get('seeded_hits', {}).get(ident, {}).get('reason', ''),
                           display_name=organizer.original_name(ident, source)))
    result = {'photos': photos, 'offset': offset, 'total': len(page_ids), 'limit': limit, 'focus_id': focus,
              'hidden_assigned': before_filter - len(included)}
    if body.get('include_selectable'):
        result['selectable_ids'] = [i for i in visible_photos if i in available and i not in blocked
                                    and (not body.get('hide_assigned') or i in included)]
    return result


def destination_group(organizer, groups, target):
    if not target:
        return {}
    group = groups.get(target)
    # A matching-post badge can refer to a Library Set created after the last inventory.
    if group is None and target.startswith('library:'):
        sid = target[len('library:'):]
        placement = organizer.library_placement or {}
        by_hash = placement.get('set_ids_by_sha') or {}
        if sid in placement.get('set_names', {}) and any(sid in owners for owners in by_hash.values()):
            owner = organizer.bulk.current.get('config', {}).get('character_id') or organizer.category_catalog().get('character_id')
            library = organizer.engine.library.request('/api/library')
            record = next((g for g in library.get('sets', []) if g['id'] == sid and owner and
                           g.get('character_id') == owner and g.get('kind', 'set') == 'set'), None)
            if record:
                group = {k: record.get(k) for k in ('name', 'favorite', 'colors', 'categories', 'in_purgatory')}
                group.update(id=target, library_id=sid, saved=False,
                             members=[i for i,r in organizer.catalog.items() if sid in by_hash.get(r['sha'], ())
                                      and not r.get('quarantine_only') and i not in organizer.discarded])
                group['colors'] = group['colors'] or []
                group['categories'] = group['categories'] or []
                group['favorite'] = bool(group['favorite'])
    if not group or group.get('in_purgatory'):
        raise ValueError('That destination Set is no longer available.')
    return group


def page(organizer, review, body, state):
    rows = review.rows
    offset = max(0, min(int(body.get('offset',0)), len(rows)-1))
    if body.get('focus_group'):
        offset = next((i for i, row in enumerate(rows) if row['key'] == body['focus_group']), offset)
    answer = {'session': review.token, 'total': len(rows), 'offset': offset,
              'photos_left': sum(len(r['members']) for r in rows), 'training': review.training}
    if review.breadth == 'started':
        answer['photos_left'] = len({i for r in rows for i in r['members']})
    if body.get('include_queue'):
        sets = organizer.sets()
        if hasattr(review, 'shoot_counts'):
            answer['shoot_counts'] = review.shoot_counts
        answer['queue'] = [dict(key=r['key'], cover=r['members'][0], count=len(r['members']),
                                name=sets.get(r['target'], {}).get('name', ''),
                                post=organizer.posts.get(r['posts'].get(r['members'][0]), {}).get('label', ''))
                           for r in rows]
        if review.breadth=='shoots':
            for entry,group in zip(answer['queue'],rows):
                # Keep each position attached to its own post in multi-post groups.
                entry['locations'] = [[organizer.posts.get(group['posts'].get(i),{}).get('label',''),
                                       group['positions'].get(i)] for i in group['members']]
                entry['post_pair'] = group['rule_version']==post_pairs.POST_PARTNERS
    if not rows:
        return answer
    row = rows[offset]
    groups = organizer.sets()
    chosen = body.get('destination', row['target']) or ''
    destination = destination_group(organizer, groups, chosen)
    checked = body.get('checked_ids', [])
    if not isinstance(checked, list) or len(checked) > 15000 or any(not isinstance(i, str) for i in checked):
        raise ValueError('Choose valid checked photos.')
    refs = row['references'] if chosen == row['target'] else destination.get('members', ())[:4]
    confirmed = [i for i in row['references'] if destination and chosen == row['target'] and i in destination['members']]
    hits = {} if row.get('parent_group') or review.breadth == 'started' else review.finder.additions(
        row, confirmed, include_unsourced=review.breadth == 'shoots')
    seen = review.seen_additions.setdefault(row['key'], {})
    for ident in checked:
        if ident in seen and ident not in hits:
            hits[ident] = seen[ident]
    with organizer.db() as db:
        blocked = blocked_for_destination(organizer, db, destination, [*row['members'], *checked, *hits])
        if review.breadth=='shoots' and not destination and hits:
            for i in separated_photos(db,organizer.scope,review,row):
                if i not in checked:
                    hits.pop(i,None)
        available = set()
        if hits:
            live, _, _, free = reviewable_photos(organizer, state, db)
            available = eligible_additions(organizer, state, hits.keys() & free, live) - blocked
            extra = [i for i in hits if hits[i]['post'] is None and i in available]
            if extra:
                families = eligible_families(organizer, state, available | set(row['members']), live)
                used = {sha for i in families.keys()-set(extra) for sha in families[i]}
                for i in extra:
                    if i not in families or used.intersection(families[i]):
                        available.discard(i)
                    else:
                        used.update(families[i])
    row['addition_evidence'] = {i: hit for i, hit in hits.items() if i in available}
    seen.update(row['addition_evidence'])
    additions = {}
    for ident, hit in row['addition_evidence'].items():
        source = hit['post']
        additions.setdefault(source, []).append(dict(organizer.image(ident, refresh_placement=False),
                source_position=hit['position'], display_name=organizer.original_name(ident, source),
                check_outfit=bool(hit.get('check_outfit')), reason=hit['reason']))
    used = occupied_names(organizer, groups)
    separate_name = numbered_name(destination['name'], used) if destination else ''
    def photo(ident):
        item = organizer.image(ident)
        key = row['posts'].get(ident)
        return dict(item, source_key=key, source_label=organizer.posts.get(key,{}).get('label',key),
                    source_position=row['positions'].get(ident), reason=row.get('seeded_hits', {}).get(ident, {}).get('reason', ''),
                    unavailable_reason=SHOOT_DECISION if ident in blocked else '')
    reason = row.get('run_reason', '')
    if row.get('partial_post') and chosen == row['target']:
        post = row['partial_post']
        label = organizer.posts.get(post, {}).get('label', post)
        name = groups[row['target']]['name']
        reason = f'Each suggested photo resembles at least two photos from {label} already in {name}.'
    if row['source_links']:
        link = next((p for p in row['source_links'] if 'source' in p),row['source_links'][0])
        if 'source' in link:
            label = organizer.posts.get(link['source'],{}).get('label',link['source'])
            a,b = link['positions']
            reason = f'Two of these photos appear at positions {a} and {b} in {label}.'
        else:
            labels = [organizer.posts.get(p,{}).get('label',p) for p in link['sources']]
            reason = f'The same surviving photo links nearby images in {labels[0]} and {labels[1]}.'
    if destination:
        answer['destination_members'] = destination_photos(organizer, destination)
    if review.breadth == 'started':
        answer['visual_only'] = all(hit.get('visual') for hit in row.get('seeded_hits', {}).values())
    if review.breadth == 'shoots':
        answer['check_individually'] = bool(row.get('check_individually'))
        answer['outfit_warning'] = bool(row.get('outfit_warning'))
        answer['pair'] = row['rule_version'] in post_pairs.PAIR_RULES
    if review.breadth == 'closest' and not row.get('target') and len(row['members'])>=4:
        if 'outfit_check' in row:
            answer.update(outfit_check=row['outfit_check'],check_individually=bool(row.get('check_individually')))
        elif not row.get('parent_group'):
            inputs = outfit_evidence.sources(organizer,row)
            if inputs:
                answer['_outfit_check'] = review,row,inputs
    if row.get('parent_group') and row.get('check_individually'):
        answer['check_individually'] = True
    answer.update(key=row['key'], proposed_target=row['target'], destination=chosen, new_name=new_name(used),
                  remaining_group=bool(row.get('parent_group')), separate_name=separate_name,
                  blocked_checked=sorted(blocked),
                  destination_set=destination if chosen and chosen not in groups else None,
                  additions=[{'post':p, 'label':organizer.posts[p]['label'] if p else 'Visual matches without a post',
                              'photos':sorted(photos, key=lambda item:item['source_position']) if p else photos}
                             for p, photos in additions.items()],
                  alternatives=row['alternatives'], source_reason=reason,
                  source_posts=[{'id': key, 'label': organizer.posts[key].get('label') or key}
                                for key in matching_posts(organizer, row, include_browsed=False)],
                  photos=[photo(i) for i in row['members']], references=[photo(i) for i in refs])
    if review.breadth == 'shoots' and body.get('restore_draft') is True:
        # A browser bookmark is not evidence that an extra photo was offered.
        # Check the new session without expanding its permissions.
        with organizer.db() as db:
            live, _, mixed, free = reviewable_photos(organizer, state, db)
        extras = set(checked) - set(row['members'])
        visible = {i for post in matching_posts(organizer, row) if post not in mixed
                   for i in organizer.post_ids(post)} if extras or body.get('draft_anchor') else set()
        visible.update(review.visual.get(row['key'], {}))
        allowed = eligible_additions(organizer, state, extras & free, live) if extras else set()
        answer['draft_excluded'] = sorted(extras - (allowed & (visible | unposted_offers(organizer, row))))
        anchor = body.get('draft_anchor')
        answer['draft_anchor_valid'] = not anchor or (anchor in visible and anchor in answer.get('destination_members', ()))
    return answer


def current_offer(organizer, body, state, db):
    review = session(organizer, body, state)
    row = next((r for r in review.rows if r['key'] == body.get('key')), None)
    if row is None:
        raise ValueError('This suggestion is no longer pending.')
    post_pairs.recheck(organizer, [row])
    groups, excluded, mixed, available = reviewable_photos(organizer, state, db, started=review.breadth=='started')
    if not set(row['members']) <= available or mixed.intersection(row['posts'].values()):
        raise ValueError('A photo or source changed. Refresh the likely groups.')
    old_target = row['target']
    witnesses = {w['id'] for matches in row['reference_evidence'].values() for w in matches}
    if old_target and (old_target not in groups or groups[old_target].get('in_purgatory') or
            not witnesses <= set(groups[old_target]['members'])-excluded):
        raise ValueError('The suggested Set changed. Refresh the likely groups.')
    if db.execute('SELECT 1 FROM rejected WHERE scope=? AND context=? AND id=?',
                  (organizer.scope, DISMISSED, row['key'])).fetchone():
        raise ValueError('This group was already dismissed.')
    return review, row, groups, mixed, available


def unposted_offers(organizer, row):
    return {i for i, hit in row.get('addition_evidence', {}).items()
            if hit['post'] is None and hit.get('visual') and without_post(organizer.catalog[i])}


def checked_photos(organizer, row, body, mixed, available, visual=()):
    ids = organizer.valid_ids(body.get('ids',[]))
    extras = set(ids) - set(row['members'])
    if extras:
        visible = {i for post in matching_posts(organizer, row) if post not in mixed for i in organizer.post_ids(post)}
        if not extras <= (visible | set(visual) | unposted_offers(organizer, row)) & available:
            raise ValueError('Select available photos from this group or its matching posts.')
    return ids


def validate(organizer, action, body, state, db):
    review, row, groups, mixed, available = current_offer(organizer, body, state, db)
    visual = review.visual.get(row['key'], {})
    if 'join_key' in body:
        if (action != 'approve_likely' or review.breadth != 'shoots' or body.get('target')
                or body.get('separate') or body.get('hold_for_review') or not body['join_key']):
            raise ValueError('Approve both groups only as a new Set.')
        _, other, _, _, _ = current_offer(organizer, dict(body,key=body['join_key']), state, db)
        combined = row['members'] + other['members']
        if (row is other or len(set(combined)) != len(combined)
                or db.execute('SELECT 1 FROM rejected WHERE scope=? AND context=? AND id=?',
                              (organizer.scope,SEPARATE_GROUPS,comparison_key(row,other))).fetchone()
                or body.get('ids') != combined
                or any(mixed.intersection(organizer.catalog[i]['sources']) for i in combined)
                or any(not visual.get(i,{}).get('mutual_group') or
                       visual[i].get('suggested_group') != other['key'] for i in other['members'])
                or db.execute('SELECT 1 FROM rejected WHERE scope=? AND context=? AND id=?',
                              (organizer.scope,DISMISSED,proposal_key(organizer.catalog,combined,None))).fetchone()):
            raise ValueError('The two groups changed. Refresh suggestions before approving both.')
    if review.breadth=='matched':
        if action!='approve_likely' or body.get('target')!=row['target']:
            raise ValueError('Choose the current matched Set.')
        ids = organizer.valid_ids(body.get('ids',[]))
        if not set(ids) <= visual.keys():
            raise ValueError('Only suggested photos can be added here.')
        if any(organizer.catalog[i].get('media_type')=='video' for i in ids):
            raise ValueError('Choose still photos for this Set.')
        families = eligible_families(organizer,state,set(ids) & available,groups)
        hashes = [h for family in families.values() for h in family]
        if len(families)!=len(ids) or len(hashes)!=len(set(hashes)):
            raise ValueError('A selected photo is assigned, duplicated or unavailable. Refresh the Set.')
    if action == 'dismiss_likely':
        return review, row, {}
    if action == 'discard_likely':
        ids = organizer.valid_ids(body.get('ids', []))
        visible = set(row['members'])
        offered = unposted_offers(organizer, row) & set(ids)
        if offered and eligible_additions(organizer, state, offered & available, groups) != offered:
            raise ValueError('A suggested photo is unavailable. Refresh the group.')
        visible.update(offered)
        visible.update(i for i in visual if organizer.catalog[i].get('media_type', 'image') == 'image')
        for post in matching_posts(organizer, row):
            if post not in mixed:
                visible.update(i for i in organizer.post_ids(post) if organizer.catalog[i].get('media_type', 'image') == 'image')
        if not ids or not set(ids) <= visible:
            raise ValueError('Choose photos to discard from this group or its matching posts.')
        retained = checked_photos(organizer, row, {'ids': body.get('retain_ids', [])}, mixed, available, visual)
        return review, row, {'ids': ids, 'retained': retained}
    ids = checked_photos(organizer, row, body, mixed, available, visual)
    completion = set(ids) if row.get('run_reason') or review.breadth in ('started','shoots') else set(ids).intersection(row.get('addition_evidence', {}))
    completion.update(set(ids) - set(row['members']))
    if completion and eligible_additions(organizer, state, completion, groups) != completion:
        raise ValueError('A suggested photo is already queued or assigned. Refresh the group to check the available photos.')
    if unposted_offers(organizer, row).intersection(ids) or (review.breadth=='shoots' and set(ids)-set(row['members'])):
        families = eligible_families(organizer, state, set(ids), groups)
        all_hashes = [sha for hashes in families.values() for sha in hashes]
        if len(families) != len(ids) or len(all_hashes) != len(set(all_hashes)):
            raise ValueError('Two photos refer to the same original or are unavailable. Refresh the group.')
    target = str(body.get('target') or '')
    if not ids:
        raise ValueError('Select photos from this group.')
    destination = destination_group(organizer, groups, target)
    if destination:
        groups[target] = destination
        if blocked_for_destination(organizer, db, destination, ids):
            raise ValueError(SHOOT_DECISION)
    anchor = body.get('destination_anchor')
    if anchor:
        if (anchor not in organizer.catalog or anchor in organizer.discarded or not destination or
                (anchor not in visual and not any(anchor in organizer.posts[p]['ids'] for p in matching_posts(organizer, row))) or
                not owns_photo(organizer, destination, anchor)):
            raise ValueError('That photo’s Set changed. Choose the destination again.')
    if not target and len(ids) < 2:
        raise ValueError('Select at least two photos for a new Set, or choose an existing Set.')
    for i in ids:
        try:
            organizer.original_path(i)
        except (ValueError, OSError) as error:
            name = organizer.original_name(i, row['posts'].get(i)) if row['posts'].get(i) else organizer.catalog[i]['path']
            raise ValueError(f'Check the original for {name} or uncheck that photo. {error}') from error
    return review, row, dict(ids=ids, target=target, destination_set=destination, join_key=body.get('join_key'),
                             keep_matches=body.get('keep_matches') if review.breadth=='matched' else None,
                             **set_details(organizer, groups, target, body))


def set_details(organizer, groups, target, body):
    from organizer import title_case_label
    previous = groups.get(target,{})
    details = body.get('set_details', {})
    if not isinstance(details, dict):
        raise ValueError('Choose valid Set details.')
    used = occupied_names(organizer, groups, target)
    prior_name = previous.get('name')
    requested = str(details.get('name', prior_name or body.get('name') or new_name(used))).strip()
    name = requested if requested == prior_name else title_case_label(requested)
    if not name or (name != prior_name and max(len(requested), len(name)) > 250):
        raise ValueError('Give the Set a name (up to 250 characters).')
    choices = {'colors': details.get('colors', previous.get('colors', [])),
               'categories': details.get('categories', previous.get('categories', [])),
               'favorite': details.get('favorite', previous.get('favorite', False))}
    if name != prior_name and name.casefold() in used:
        assigned = numbered_name(name, used)
        choices['name_resolution'] = {'requested': requested, 'assigned': assigned}
        name = assigned
    choices['name'] = name
    if target and 'in_purgatory' in details:
        choices['in_purgatory'] = organizer.favorite(details['in_purgatory'])
    return choices


def record(organizer, db, review, row, action, selected, target=None, *, name_resolution=None, joined_group=None):
    identities = set(row['posts']) | {w['id'] for values in row['reference_evidence'].values() for w in values}
    visual = review.visual.get(row['key'], {})
    sources = list(dict.fromkeys([*matching_posts(organizer, row), *(v['source'] for v in visual.values() if v['source'])]))
    additions = {i: [p for p in sources if p in organizer.catalog[i].get('sources', {})]
                 for i in selected if i not in row['members']}
    identities.update(additions)
    offered = row.get('addition_evidence', {})
    identities.update(offered)
    post_choices = 'manual_post_discards' if action == 'discarded_likely' else 'manual_post_additions'
    evidence = {**row, post_choices: additions, 'rule': row.get('rule_version', RULE), 'breadth':review.breadth, 'analysis_recipe': review.recipe, 'ranking': review.training,
                'inventory': organizer.bound[0], 'collection': organizer.collection_id,
                'source_hashes': {i: organizer.catalog[i]['sha'] for i in identities},
                'selected': list(selected), 'destination': target}
    manual = {i: visual[i] for i in additions if i in visual}
    if manual:
        evidence['visual_suggestions_selected'] = manual
    if joined_group:
        evidence['joined_group'] = joined_group
    if offered:
        evidence['addition_rule'] = COMPLETION_RULE
    if name_resolution:
        evidence['name_resolution'] = name_resolution
    tracking.journal().event(db, 'decision.'+action+'_group', organizer.scope, evidence)
