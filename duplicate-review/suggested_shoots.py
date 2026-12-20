"""Optional review of likely shoots, independent of all automatic assignment rules."""
from collections import defaultdict
from math import exp
import numpy as np
from bulk import clothing

from likely_sets import identities, proposal_key
from set_matching import WEIGHTS, evidence_vectors, post_ids

RULE = 'shoot-neighbors-v3'
SETTING_FLOOR = .4
MAX_SHOOT = 80


def neighborhoods(matrix):
    # Compare in blocks. Keep only twenty neighbors per photo, never an N x N graph.
    n = len(matrix)
    limit = min(20, n - 1)
    top = []
    for start in range(0, n, 96):
        scores = matrix[start:start + 96] @ matrix.T
        for index, row in enumerate(scores, start):
            row[index] = -np.inf
            boundary = np.partition(row, n - limit)[n - limit]
            better = np.flatnonzero(row > boundary)
            tied = np.flatnonzero(row == boundary)[:limit - len(better)]
            order = sorted([*better, *tied], key=lambda j: (-row[j], j))
            top.append([int(j) for j in order])
    return top


def connections(ids, vectors, sources):
    matrix = np.stack([vectors[i] for i in ids])
    top = neighborhoods(matrix)
    ranks = [{j: r for r, j in enumerate(row, 1)} for row in top]
    nearest = [set(row[:5]) for row in top]
    ten = [set(row[:10]) for row in top]
    post_sizes = defaultdict(int)
    for posts in sources:
        for p in posts:
            post_sizes[p] += 1
    # Fit and visual fallback use different thresholds. The terms are rounded
    # logistic weights for local similarity, relative rank and shared neighbors.
    # These are proposal scores, never calibrated probabilities or write decisions.
    ends = [(float(matrix[i] @ matrix[row[0]]), float(matrix[i] @ matrix[row[-1]]))
            for i, row in enumerate(top)]
    channels = matrix.reshape(len(ids), 3, -1)
    links = defaultdict(dict)
    for i, row in enumerate(top):
        for j in row[:10]:
            if j < i and i in ten[j]:
                continue
            shared = sources[i] & sources[j]
            if not shared and sources[i] and sources[j]:
                continue
            a, b, c = np.sum(channels[i] * channels[j], axis=1) / WEIGHTS
            if a < .45 or b < .25 or c < SETTING_FLOOR:
                continue
            close, far = sorted((ranks[i].get(j, 21), ranks[j].get(i, 21)))
            strength = float(matrix[i] @ matrix[j])
            gap = strength - max(ends[i][0], ends[j][0])
            margin = strength - max(ends[i][1], ends[j][1])
            common5 = len(nearest[i] & nearest[j])
            common10 = len(ten[i] & ten[j])
            if shared:
                score = (-10.7 + 5.4*a - 9.2*b + 13.7*c + .016*close - .009*far
                         + .25*gap + 10.3*margin + .6*common5 + .14*common10
                         + 2.2 + (5.1 if min(post_sizes[p] for p in shared) <= 16 else 0))
            else:
                score = (-12.4 + 10.9*a - 10.2*b + 13.2*c - .057*close - .006*far
                         - .32*gap + 9.9*margin + .71*common5 + .12*common10)
            value = 1 / (1 + exp(-score))
            if value >= .8:
                links[i][j] = links[j][i] = value
    return links


def shoot_candidates(sources, links):
    posts = defaultdict(set)
    for i, keys in enumerate(sources):
        for key in keys:
            posts[key].add(i)
    candidates = []
    for post, members in sorted(posts.items()):
        if not 3 <= len(members) <= MAX_SHOOT:
            continue
        remaining = members.copy()
        while remaining:
            start = min(remaining)
            remaining.remove(start)
            component, stack = {start}, [start]
            while stack:
                current = stack.pop()
                more = remaining.intersection(links[current])
                remaining -= more
                component.update(more)
                stack.extend(more)
            if len(component) < 3:
                continue
            support = [[s for j, s in links[i].items() if j in component] for i in sorted(component)]
            best = [max(row) for row in support]
            dense = sum(len(row) >= 2 for row in support) / len(component)
            mean = sum(best) / len(component)
            if dense < .5 or mean < .925:
                continue
            score = (.5*mean + .2*min(best) + .15*dense + .1*(component == members)
                     + .05*min(1, len(component)/10))
            candidates.append((score, post, sorted(component), component != members))
    return sorted(candidates, key=lambda row: (-row[0], row[1], row[2]))


def visual_candidates(sources, links, taken):
    # No usable post for at least one member. Require a strong direct link to
    # every member so a chain of similar outfits cannot glue two shoots together.
    pairs = [(score, i, j) for i, row in links.items() for j, score in row.items()
             if i < j and score >= .98 and not (sources[i] and sources[j])]
    for score, i, j in sorted(pairs, key=lambda row: (-row[0], row[1], row[2])):
        if i in taken or j in taken:
            continue
        group = [i, j]
        for other in sorted(links[i].keys() & links[j].keys()):
            if other not in taken and all(links[k].get(other, 0) >= .94 for k in group):
                group.append(other)
            if len(group) == 12:
                break
        yield score, None, group, False


def needs_review(members, positions, vectors):
    # On split posts, a chain of strong links can bridge two different settings.
    # Also check interleaved runs. Allow a single missing shot in the span.
    order = positions.values()
    if max(order) - min(order) + 1 - len(members) > 1:
        return True
    settings = np.stack([vectors[i].reshape(3, -1)[2] for i in members])
    return bool((settings @ settings.T).min() < SETTING_FLOOR * WEIGHTS[2])


def outfit_warning(members, vectors):
    """A possible outfit switch needs manual checks, even in a single post."""
    if len(members)<3:
        return False
    outfits = np.stack([vectors[i][:768] for i in members]) / np.sqrt(WEIGHTS[0])
    # Don't use absent or ambiguous clothing to split a shoot.
    dressed = outfits[[r['state']=='present' for r in clothing.classify(outfits)]]
    return bool(len(dressed)>=3 and (dressed @ dressed.T).min()<.70)


def suggestions(items, vectors, free, mixed, dismissed, index, families=None, reserved=None):
    valid = evidence_vectors({i: items[i] for i in free}, vectors)
    ids, sources, known = [], [], set()
    for ident in sorted(valid):
        item = items[ident]
        keys = post_ids(item)
        hashes = families[ident] if families is not None else identities(item)
        if (not item.get('sha') or item.get('existing_sets') or hashes & known
                or (keys and not keys - mixed)):
            continue
        known.update(hashes)
        ids.append(ident)
        sources.append(keys - mixed)
    if len(ids) < 2:
        return []
    links = connections(ids, valid, sources)
    rows, taken = [], set()
    for candidates in (shoot_candidates(sources, links), visual_candidates(sources, links, taken)):
        for score, post, group, partial in candidates:
            if taken.intersection(group):
                continue
            members = [ids[i] for i in group]
            if post:
                members.sort(key=index.positions[post].__getitem__)
            key = proposal_key(items, members, None)
            # A dismissed group must not resurface as several smaller suggestions.
            taken.update(group)
            if reserved is not None:
                reserved.update(members)
            if key in dismissed:
                continue
            origins = {ids[i]: post or min(sources[i], default=None) for i in group}
            positions = {i: index.positions[p][i]+1 for i,p in origins.items() if p}
            reason = ('Shared post and similar clothing or setting. Check for changes of shoot.'
                      if post else 'Visual match only. Some photos have no source post to check.')
            conflict = outfit_warning(members, valid)
            rows.append(dict(key=key, members=members, posts=origins, positions=positions,
                             outfit_warning=conflict,
                             check_individually=conflict or (partial and needs_review(members, positions, valid)),
                             target=None, alternatives=[], references=[], source_links=[],
                             reference_evidence={}, rule_version=RULE, run_reason=reason,
                             strength=round(float(score), 5)))
    return sorted(rows, key=lambda row: row['check_individually'])
