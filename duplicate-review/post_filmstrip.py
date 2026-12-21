"""Review only. Suggest boundaries in original order, keeping unavailable rows as hard stops."""
from itertools import groupby
import json
import time
import uuid

import numpy as np

import tracking
import post_pairs
from likely_sets import identities, proposal_key
from likely_shoots import eligible_families
from set_matching import MAX_POST, evidence_vectors
from suggested_shoots import MAX_SHOOT

RULE = 'post-filmstrip-v1'
CUT = .30


def upload_hint(index, post, ident):
    # Some downloaders prefix every filename with the post ID itself.
    upload = index.uploads.get((post, ident))
    if not upload or upload == post.rsplit(':', 1)[-1]:
        return None
    size = len(index.series.get((post, upload), ()))
    return upload if 2 <= size <= MAX_SHOOT else None


def boundaries(ids, vectors, post, index):
    """Compare up to three nearby photos on each side. A pose change can have support past the cut."""
    matrix = np.stack([vectors[i] for i in ids])
    hints = ([upload_hint(index, post, i) for i in ids]
             if len(index.orders[post]) > MAX_SHOOT else [])
    for j in range(1, len(ids)):
        left = matrix[max(0, j-3):j][::-1]
        right = matrix[j:j+3]
        sim = left @ right.T
        cross = .5*sim[0, 0] + .25*sim.max(axis=1).mean() + .25*sim.max(axis=0).mean()
        within = [float(side[0] @ v) for side in (left, right) for v in side[1:]]
        score = float(cross - .5*(np.mean(within) if within else .75))
        cut = CUT
        if hints:
            a, b = hints[j-1:j+1]
            if a and b and a != b:
                yield j, True, False
                continue
            # A partial series next to missing upload evidence can bridge separate shoots.
            if a and a == b and len(index.series[post, a]) <= MAX_POST and all(hints[max(0,j-2):j+2]):
                cut = .20
        yield j, score < cut, score < CUT + .045


def propose(items, vectors, free, mixed, dismissed, index, families=None):
    valid = evidence_vectors({i: items[i] for i in free}, vectors)
    posts = {}
    for post, order in index.orders.items():
        if post in mixed or len(order) < 2:
            continue
        # Reposts in other sources are alternatives, never multiple votes in one run.
        seen = set()
        def eligible(ident):
            item = items[ident]
            if ident not in valid or not item.get('sha') or item.get('existing_sets'):
                return False
            hashes = families[ident] if families is not None else identities(item)
            if seen.intersection(hashes):
                return False
            seen.update(hashes)
            return True
        runs = []
        for usable, part in groupby(enumerate(order, 1), key=lambda pair: eligible(pair[1])):
            if not usable:
                continue
            span = list(part)
            if len(span) < 2:
                continue
            start = span[0][0]
            ids = [i for _, i in span]
            begin, checks = 0, []
            def add(end):
                members = ids[begin:end]
                if dismissed and proposal_key(items, members, None) in dismissed:
                    return
                runs.append(dict(start=start+begin, ids=members, checks=list(checks)))
            for j, split, check in boundaries(ids, valid, post, index):
                if split:
                    add(j)
                    begin, checks = j, []
                elif check:
                    checks.append(start+j)
            add(len(ids))
        if any(len(r['ids']) >= 2 for r in runs):
            posts[post] = runs
    return dict(sorted(posts.items(), key=lambda pair: (-sum(len(r['ids']) for r in pair[1]), pair[0])))


def batches(suggestions):
    """Whole groups only. Leave flagged groups in detailed review."""
    result = {}
    rows = []
    size = 0
    for n, row in enumerate(suggestions, 1):
        if row['check_individually']:
            continue
        pair = row.get('rule_version') in post_pairs.PAIR_RULES
        prior = rows[0]['evidence'].get('rule_version') if rows else None
        split = (pair or prior in post_pairs.PAIR_RULES) and row.get('rule_version') != prior
        if not rows or len(rows) == 20 or size + len(row['members']) > 96 or split:
            rows = []
            result[f'batch-{len(result)+1}'] = rows
            size = 0
        rows.append(dict(start=size+1, ids=row['members'], number=n, checks=[], evidence=row))
        size += len(row['members'])
    return result


def page(organizer, review, body):
    posts = list(review.strips)
    offset = max(0, min(int(body.get('offset', 0)), len(posts)-1))
    focus = body.get('filmstrip_post')
    if focus and focus in review.strips:
        offset = posts.index(focus)
    batch = review.breadth == 'batch'
    answer = dict(session=review.token, total=len(posts), offset=offset, batch=batch)
    if batch and focus and focus not in review.strips:
        found = next((n for n,p in enumerate(posts) if any(
            run['evidence'].get('rule_version') == post_pairs.SCATTERED and focus in run['evidence']['posts'].values()
            for run in review.strips[p])),None)
        if found is None:
            answer['no_pairs'] = True
        else:
            offset = answer['offset'] = found
    def title(p, runs):
        if not batch:
            return organizer.posts[p]['label']
        kind = runs[0]['evidence'].get('rule_version')
        label = {post_pairs.PAIR:'Two-photo posts',post_pairs.SCATTERED:'Visual pairs',
                 post_pairs.POST_PARTNERS:'Visual pairs within posts',
                 post_pairs.INDEPENDENT:'Visual pairs across sources'}.get(kind,'Shoots')
        return f"{label} {runs[0]['number']}–{runs[-1]['number']}"
    if body.get('include_queue'):
        if hasattr(review,'shoot_counts'):
            answer['shoot_counts'] = review.shoot_counts
        answer['queue'] = [dict(key=p, cover=runs[0]['ids'][0] if runs else review.order_checks[p]['cover'], name=title(p,runs),
                                count=sum(len(r['ids']) for r in runs), groups=len(runs))
                           for p, runs in review.strips.items()]
    if posts:
        post = posts[offset]
        runs = review.strips[post]
        answer.update(post=post, post_label=title(post,runs), runs=runs,
                      post_size=sum(len(r['ids']) for r in runs) if batch else len(review.finder.sources.orders[post]))
        if not batch and post in review.order_checks:
            answer['order_check'] = review.order_checks[post]
        if batch:
            visible = []
            for run in runs:
                row = run['evidence']
                sources = set(row['posts'].values())
                origin = next(iter(sources)) if len(sources)==1 else None
                label = organizer.posts[origin]['label'] if origin else 'Visual match'
                visible.append(dict(start=run['start'], ids=run['ids'], number=run['number'],
                                    checks=[], key=row['key'], label=label,
                                    pair=row.get('rule_version') in post_pairs.PAIR_RULES,
                                    positions=[row['positions'].get(i) for i in run['ids']]))
            answer['runs'] = visible
    return answer


def save(organizer, state, db, body):
    """Validate the complete batch inside the Organizer transaction, before writing any Set."""
    from organizer import title_case_label, set_name_colors
    import organizer_likely_sets as likely
    review = likely.session(organizer, body, state)
    post = body.get('post')
    batch = review.breadth == 'batch'
    if (not batch and review.breadth != 'filmstrip') or not isinstance(post, str) or post not in review.strips:
        raise ValueError('Choose a current filmstrip post.')
    submitted = body.get('drafts')
    if not isinstance(submitted, list) or not submitted or len(submitted) > 7500:
        raise ValueError('Choose the shoots to save as draft Sets.')
    groups, excluded, mixed, available = likely.reviewable_photos(organizer, state, db)
    if not batch and post in mixed:
        raise ValueError('This post is now marked mixed. Refresh the filmstrip.')
    for row in state.get('likely_remainders', {}).values():
        excluded.update(row['members'])
    runs = review.strips[post]
    if batch:
        order = [i for run in runs for i in run['ids']]
        positions = {i:n for n,i in enumerate(order)}
        by_first = {run['ids'][0]:run for run in runs}
    else:
        order = review.finder.sources.orders[post]
        positions = review.finder.sources.positions[post]
    offered = {i for r in runs for i in r['ids']}
    dismissed = {r[0] for r in db.execute('SELECT id FROM rejected WHERE scope=? AND context=?',
                                         (organizer.scope, likely.DISMISSED))}
    names = likely.occupied_names(organizer, groups)
    plans, all_ids, span = [], [], set()
    last = -1
    for draft in submitted:
        if not isinstance(draft, dict) or not isinstance(draft.get('ids'), list) or any(
                not isinstance(i, str) for i in draft['ids']):
            raise ValueError('Invalid shoot selection.')
        ids = organizer.valid_ids(draft['ids'])
        if len(ids) < 2 or len(ids) != len(draft['ids']) or not set(ids) <= offered:
            raise ValueError('Choose at least two different photos from each suggested run.')
        if batch:
            run = by_first.get(ids[0])
            if (not run or ids != run['ids'] or run['evidence']['check_individually']
                    or mixed.intersection(run['evidence']['posts'].values())):
                raise ValueError('Save only complete suggestions here. Use Suggested shoots to edit a group.')
        offsets = [positions[i] for i in ids]
        if offsets[0] <= last or offsets != sorted(offsets) or not set(order[offsets[0]:offsets[-1]+1]) <= offered:
            raise ValueError('Keep each shoot in original order without crossing unavailable photos.')
        span.update(order[offsets[0]:offsets[-1]+1])
        last = offsets[-1]
        if proposal_key(organizer.catalog, ids, None) in dismissed:
            raise ValueError('This group was dismissed. Choose different members or skip the group.')
        requested = draft.get('name', '')
        if not isinstance(requested, str) or len(requested) > 250:
            raise ValueError('Use a Set name of up to 250 characters.')
        requested = requested.strip()
        name = title_case_label(requested) if requested else likely.new_name(names)
        if not name or len(name) > 250:
            raise ValueError('Use a Set name of up to 250 characters.')
        if name.casefold() in names:
            name = likely.numbered_name(name, names)
        names.add(name.casefold())
        all_ids.extend(ids)
        plan = dict(id=uuid.uuid4().hex, name=name, requested=requested, ids=ids)
        if batch:
            plan['proposal'] = run['evidence']['key']
        else:
            plan.update(first=offsets[0]+1, last=offsets[-1]+1)
        plans.append(plan)
    chosen = set(all_ids)
    if batch:
        post_pairs.recheck(organizer, (run['evidence'] for run in runs if chosen.intersection(run['ids'])))
    # A basket edit can reserve a skipped photo without changing the review revision.
    families = eligible_families(organizer, state, span & (available - excluded), groups, excluded)
    if len(all_ids) > 15000 or len(chosen) != len(all_ids) or families.keys() != span:
        raise ValueError('A photo is duplicated, held or assigned. Refresh the filmstrip before saving.')
    seen = set()
    for hashes in families.values():
        if seen.intersection(hashes):
            raise ValueError('Two photos refer to the same original. Select just one copy.')
        seen.update(hashes)
    for i in all_ids:
        try:
            organizer.original_path(i, organizer.bound[0], organizer.scope)
        except (ValueError, OSError) as error:
            raise ValueError(f'Check photo #{positions[i]+1} or leave it out. {error}') from error
    stamp = time.time()
    held = body.get('hold_for_review') is True
    for plan in plans:
        group = dict(id=plan['id'], name=plan['name'], members=plan['ids'], favorite=False,
                     categories=[], colors=set_name_colors(plan['name']), library_id=None,
                     created=stamp, updated=stamp)
        if held:
            organizer.set_review_status(db, group, True, 'save_filmstrip')
        db.execute('INSERT INTO sets VALUES (?,?,?)', (organizer.scope, plan['id'], json.dumps(group)))
    # Retain suggested boundaries even when the user joined, split or omitted individual photos.
    shown = [r for r in runs if chosen.intersection(r['ids'])]
    tracking.journal().event(db, 'decision.save_filmstrip', organizer.scope, {
        'rule':'whole-shoot-batch-v1' if batch else RULE, 'analysis_recipe':review.recipe, 'inventory':organizer.bound[0],
        'collection':organizer.collection_id, 'post':None if batch else post, 'under_review':held,
        'suggested':shown, 'sets':plans, 'order_check':getattr(review,'order_checks',{}).get(post),
        'source_hashes':{i:organizer.catalog[i]['sha'] for r in shown for i in r['ids']}})
    state['undo'] = {'action':'filmstrip', 'post':post, 'breadth':review.breadth,
                     'previous':{p['id']:None for p in plans}}
    return {'saved':len(all_ids), 'post':post, 'sets':[{'id':p['id'], 'name':p['name']} for p in plans]}
