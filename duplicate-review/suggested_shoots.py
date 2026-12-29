"""Optional review of likely shoots, independent of all automatic assignment rules."""
from collections import defaultdict
from math import exp
import numpy as np
from video_outfits import NEIGHBORS, clothing_clash
from bulk import clothing

from likely_sets import identities, proposal_key
from set_matching import WEIGHTS, channel_agreement, evidence_vectors, independent_photos, post_ids

RULE = 'shoot-neighbors-v4'
RECOVERY = 'outfit-neighbors-v2'
POST_PARTNERS = 'remaining-post-partners-v1'
CROSS_POST_VIEWS = 'cross-post-outfit-views-v1'
POST_VIEWS = 'same-post-outfit-views-v1'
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


def outfit_colors(members, vectors):
    outfits = np.stack([vectors[i][:768] for i in members]) / np.sqrt(WEIGHTS[0])
    return clothing.clear_colors(outfits @ clothing.detail_axes().T, clothing.classify(outfits))


def group_outfit_checks(current, rows, candidates, vectors):
    """Check visible suggestions against repeated color evidence in both groups."""
    def profile(row):
        ids = row['members']
        if not 2 <= len(ids) <= MAX_SHOOT or any(i not in vectors for i in ids):
            return None
        views = np.stack([vectors[i][:768] for i in ids]) / np.sqrt(WEIGHTS[0])
        if any(c['state']=='limited' for c in clothing.classify(views)):
            return None
        return views @ clothing.detail_axes()[16:29].T

    if not candidates:
        return set()
    left = profile(current)
    if left is None:
        return set()
    x = left.mean(axis=0)
    p = x.argmax()
    checks = set()
    for other in rows:
        if (other is current or other.get('check_individually') or other.get('parent_group')
                or other.get('target') or candidates.isdisjoint(other['members'])):
            continue
        right = profile(other)
        if right is None:
            continue
        y = right.mean(axis=0)
        q = y.argmax()
        if p == q or clothing.adjacent_color(p,q,NEIGHBORS):
            continue
        # Compare each leading color to the competing one across poses.
        # A single vivid view or a change of layers is weak evidence.
        if (min(x[p],y[q]) >= .035 and min(x[p]-x[q],y[q]-y[p]) >= .02
                and np.linalg.norm(x-y) >= .10
                and min((left[:,p]>left[:,q]).mean(),(right[:,q]>right[:,p]).mean()) >= .8):
            checks.update(candidates.intersection(other['members']))
    return checks


def outfit_partition(members, vectors):
    if len(members)<4:
        return None
    views = np.stack([vectors[i] for i in members])
    outfits = views[:,:768] / np.sqrt(WEIGHTS[0])
    details = outfits @ clothing.detail_axes().T
    mask = clothing.distinct_outfits(details,clothing.classify(outfits),NEIGHBORS,views=views)
    if mask is None:
        return None
    return [[i for i,keep in zip(members,side) if keep] for side in (mask,~mask)]


def compatible_profiles(first, second, vectors, *, extended=False):
    """Guard split groups and lower-confidence comparisons against outfit changes."""
    if not (extended or first.get('outfit_parent') or second.get('outfit_parent')):
        return True
    if first.get('outfit_parent') and first['outfit_parent']==second.get('outfit_parent'):
        return False
    if any(i not in vectors for row in (first,second) for i in row['members']):
        return False
    views = [np.stack([vectors[i][:768] for i in row['members']]) / np.sqrt(WEIGHTS[0])
             for row in (first,second)]
    a,b = [clothing.detail_axes() @ v.mean(axis=0) for v in views]
    x,y = a[16:29],b[16:29]
    distance = np.linalg.norm(x-y)
    if distance >= .09:
        return False
    if extended:
        # One side can lose layers. If neither side offers enough clothing
        # evidence, keep the normal review routes for this pair of groups.
        states = [[c['state'] for c in clothing.classify(v)] for v in views]
        if all(s.count('limited')*2 > len(s) for s in states):
            return False
        # A different garment type alone may just be a removed layer.
        p,q = x.argmax(),y.argmax()
        if (all('present' in s for s in states) and a[:16].argmax()!=b[:16].argmax()
                and distance>=.06 and min(x[p],y[q])>=.05
                and p!=q and not clothing.adjacent_color(p,q,NEIGHBORS)):
            return False
    return True


def separate_outfits(rows, items, vectors, dismissed):
    """Keep both outfits reviewable and preserve the original proposal as evidence."""
    result = []
    for row in rows:
        parts = outfit_partition(row['members'],vectors)
        if not parts:
            result.append(row)
            continue
        for members in sorted(parts,key=lambda part:row['members'].index(part[0])):
            key = proposal_key(items,members,None)
            if key in dismissed:
                continue
            part = dict(row,key=key,members=members,outfit_parent=row['key'],
                        parent_rule=row['rule_version'],rule_version='garment-split-v2',
                        run_reason='Repeated differences in clothing and color suggest separate outfits.')
            for field in ('positions','posts'):
                part[field] = {k:v for k,v in row[field].items() if k in members}
            result.append(part)
    return result


def outfit_warning(members, vectors):
    """A possible outfit switch needs manual checks, even in a single post."""
    if len(members)<2:
        return False
    outfits = np.stack([vectors[i][:768] for i in members]) / np.sqrt(WEIGHTS[0])
    # Don't use absent or ambiguous clothing to split a shoot.
    states = clothing.classify(outfits)
    details = outfits @ clothing.detail_axes().T
    colors = set(clothing.clear_colors(details, states)) - {None}
    if any(clothing_clash(a,b) for a in colors for b in colors):
        return True
    if len(members)>=3 and clothing.repeated_contrast(details,states,NEIGHBORS):
        return True
    dressed = outfits[[r['state']=='present' for r in states]]
    return bool(len(dressed)>=3 and (dressed @ dressed.T).min()<.70)


def outfit_links(ids, matrix, sources, index, *, top=None):
    """Compare nearby views and small upload runs, including inside large compilations."""
    if top is None:
        top = neighborhoods(matrix)
    row_by_id = {ident:i for i,ident in enumerate(ids)}
    floor = [float(matrix[i] @ matrix[row[-1]]) for i,row in enumerate(top)]
    details = matrix[:,:768] @ clothing.detail_axes().T / np.sqrt(WEIGHTS[0])
    edges = defaultdict(dict)
    seeds = []
    partners = []
    for i, ident in enumerate(ids):
        candidates = set(top[i])
        for post in sources[i]:
            upload = index.uploads.get((post,ident))
            if upload:
                series = index.series[post,upload]
                if len(series) <= 32:
                    candidates.update(row_by_id[k] for k in series if row_by_id.get(k,-1) > i)
            if len(index.orders[post]) <= 20:
                candidates.update(row_by_id[k] for k in index.orders[post] if row_by_id.get(k,-1) > i)
        for j in candidates:
            if j < i and (i in top[j] or j in edges[i]):
                continue
            visual = float(matrix[i] @ matrix[j])
            if visual < .56:
                continue
            garment, scene, outer = channel_agreement(matrix[i],matrix[j])
            if garment < .59 or scene < .31 or outer < .40:
                continue
            other = ids[j]
            shared = sources[i] & sources[j]
            same_upload = any(index.uploads.get((p,ident)) and
                              index.uploads[p,ident] == index.uploads.get((p,other)) for p in shared)
            compact = any(len(index.orders[p]) <= 20 for p in shared)
            close = any(abs(index.positions[p][ident]-index.positions[p][other]) <= 3 for p in shared)
            # Without a source clue, demand agreement on the setting as well.
            if not (same_upload or compact or close) and outer < .80:
                continue
            delta = float(np.linalg.norm(details[i]-details[j]))
            margin = min(.10, visual - max(floor[i],floor[j]))
            score = (.60*garment + .40*outer + .60*margin + .70*(.085-delta)
                     + (.14 if same_upload else .055 if compact else 0) + (.045 if close else 0))
            if score < .80:
                continue
            edges[i][j] = edges[j][i] = float(score)
            # Compare against the runner-up on both sides before taking away
            # larger groups. A missing competitor must not manufacture a pair.
            if (shared and score>=.90 and visual>=.75 and garment>=.75 and outer>=.60
                    and delta<=.12 and top[i][0]==j and top[j][0]==i
                    and len(top[i])>=2 and len(top[j])>=2
                    and all(len(index.orders[p])>2 for p in shared)):
                lead = visual-max(float(matrix[i] @ matrix[top[i][1]]),
                                  float(matrix[j] @ matrix[top[j][1]]))
                if lead>=.025:
                    partners.append((-float(score),i,j,lead))
            if score >= .94 and (same_upload or compact or (j in top[i][:10] and i in top[j][:10])):
                seeds.append((-float(score),min(i,j),max(i,j)))
    return sorted(seeds), edges, sorted(partners)


def cross_post_views(items, valid, ids, sources, index, matrix, top, taken, dismissed):
    """Manual last pass. Never remove stronger competitors before comparing ranks."""
    for a,i in enumerate(ids):
        b = top[a][0]
        if b <= a or top[b][0] != a or a in taken or b in taken:
            continue
        j = ids[b]
        if not sources[a] or not sources[b] or items[i]['sources'].keys() & items[j]['sources'].keys():
            continue
        score = float(matrix[a] @ matrix[b])
        lead = score - max(float(matrix[n] @ matrix[top[n][1]]) for n in (a,b))
        if (score < .75 or lead < .025 or not independent_photos(items,[i,j])
                or not np.all(channel_agreement(matrix[a],matrix[b]) >= [.75,.60,.60])):
            continue
        views = matrix[[a,b],:768] / np.sqrt(WEIGHTS[0])
        if (not all(r['state']=='present' for r in clothing.classify(views))
                or np.linalg.norm((views[0]-views[1]) @ clothing.detail_axes().T) > .09
                or outfit_warning([i,j],valid)):
            continue
        # The same room or color isn't enough. Clothing must independently
        # pick the same two photos, with no tied alternatives.
        ranks = views @ matrix[:,:768].T
        best = min(ranks[0,b],ranks[1,a])
        ranks[:,[a,b]] = -np.inf
        if best <= ranks.max():
            continue
        key = proposal_key(items,[i,j],None)
        if key in dismissed:
            continue
        posts = {ids[n]:min(sources[n],key=lambda p:(len(index.orders[p]),p)) for n in (a,b)}
        yield dict(key=key,members=[i,j],posts=posts,positions={k:index.positions[p][k]+1 for k,p in posts.items()},
                   outfit_warning=False,check_individually=True,target=None,alternatives=[],references=[],
                   source_links=[],reference_evidence={},rule_version=CROSS_POST_VIEWS,
                   run_reason='Closest clothing and photo matches across different posts. Check both before saving.',
                   strength=round(score,6),neighbor_margin=round(lead,6))


def post_views(items, valid, ids, sources, index, matrix, top, taken, dismissed):
    """Last, review-only pairs with independent support from the original post."""
    if len(ids)<12:
        return
    candidates = []
    for a,i in enumerate(ids):
        if a in taken:
            continue
        for b in top[a][:3]:
            if b<=a or b in taken or a not in top[b][:3]:
                continue
            j = ids[b]
            shared = sources[a] & sources[b]
            # Two-photo posts have their own receipt requirement. Never
            # reconstruct a pair from a shortened or mixed compilation.
            if not shared or any(len(index.orders[p])<=2 for p in shared):
                continue
            mutual = top[a][0]==b and top[b][0]==a
            posts = [p for p in shared if len(index.orders[p])<=MAX_SHOOT and
                     (mutual or abs(index.positions[p][i]-index.positions[p][j])<=3)]
            if not posts or not independent_photos(items,[i,j]):
                continue
            if (matrix[a] @ matrix[b] < .75 or
                    not np.all(channel_agreement(matrix[a],matrix[b]) >= [.80,.60,.60])):
                continue
            candidates.append((a,b,min(posts,key=lambda p:(len(index.orders[p]),p))))
    if not candidates:
        return

    views = clothing.relative_views(matrix)
    profiles = clothing.view_details(matrix)
    # All photos still compete, including stronger proposals already shown.
    # Bound memory for large collections by comparing only candidate blocks.
    queries = sorted({n for a,b,_ in candidates for n in (a,b)})
    winners = {}
    for start in range(0,len(queries),64):
        block = queries[start:start+64]
        scores = views[block] @ views.T + clothing.detail_support(profiles[block],profiles)
        for n,row in zip(block,scores):
            row[n] = -np.inf
            best = int(row.argmax())
            score = float(row[best])
            row[best] = -np.inf
            margin = score - float(row.max())
            if score>=.55 and margin>=.05:
                winners[n] = best,score,margin
    for a,b,post in candidates:
        if winners.get(a,(None,))[0]!=b or winners.get(b,(None,))[0]!=a:
            continue
        members = sorted([ids[a],ids[b]],key=index.positions[post].__getitem__)
        key = proposal_key(items,members,None)
        if (key in dismissed or np.linalg.norm(profiles[a]-profiles[b])>.09
                or outfit_warning(members,valid)):
            continue
        yield dict(key=key,members=members,posts=dict.fromkeys(members,post),
                   positions={k:index.positions[post][k]+1 for k in members},
                   outfit_warning=False,check_individually=True,target=None,alternatives=[],references=[],
                   source_links=[],reference_evidence={},rule_version=POST_VIEWS,
                   run_reason='Same post with similar outfit details and surroundings. Check both photos.',
                   strength=round(winners[a][1],5),neighbor_margin=round(min(winners[a][2],winners[b][2]),5))


def recover(items, vectors, index, families, mixed, dismissed, reserved):
    """Look for remaining groups after existing shoots and pairs have first choice."""
    known = {h for i in reserved for h in families[i]}
    ids, sources = [], []
    valid = evidence_vectors({i:items[i] for i in families if i not in reserved}, vectors)
    for ident in sorted(valid):
        item = items[ident]
        if (not item.get('sha') or item.get('existing_sets') or families[ident] & known
                or mixed.intersection(item.get('sources', {}))):
            continue
        known.update(families[ident])
        ids.append(ident)
        sources.append({p for p in post_ids(item) if ident in index.positions.get(p, {})})
    if len(ids) < 3:
        return []
    def origin(posts):
        return min(posts, key=lambda p:(len(index.orders[p]),p), default=None)

    matrix = np.stack([valid[i] for i in ids])
    top = neighborhoods(matrix)
    seeds, edges, partners = outfit_links(ids, matrix, sources, index, top=top)
    taken, rows = set(), []
    for _, i, j in seeds:
        if i in taken or j in taken:
            continue
        group = [i,j]
        common = (edges[i].keys() & edges[j].keys()) - taken
        for k in sorted(common, key=lambda k:(-min(edges[i][k],edges[j][k]),k)):
            # Require a direct link to every member. A single bridge can't join outfits.
            scores = [edges[k].get(n,0) for n in group]
            if min(scores) >= .80 and sum(scores) >= .88*len(group) and max(scores) >= .915:
                group.append(k)
            if len(group) == 32:
                break
        if len(group) < 3:
            continue
        members = [ids[n] for n in group]
        key = proposal_key(items,members,None)
        if key in dismissed or (dismissed and any(
                proposal_key(items,[a,b],None) in dismissed
                for n,a in enumerate(members) for b in members[:n])):
            taken.update(group)
            continue
        # A repeated, unambiguous color can isolate a conflicting view even
        # when framing and upload order made the whole group look similar.
        colors = outfit_colors(members, valid)
        repeated = {c for c in colors if c and colors.count(c)>=2}
        if len(repeated)==1:
            anchor = repeated.pop()
            keep = [n for n,c in zip(group,colors) if not clothing_clash(anchor,c)]
            if len(keep)!=len(group):
                # Retain a two-photo remainder only on an original seed link.
                if len(keep)>=3 or keep==[i,j]:
                    group = keep
                    members = [ids[n] for n in group]
                    key = proposal_key(items,members,None)
        taken.update(group)
        if key in dismissed:
            continue
        shared = set.intersection(*(sources[n] for n in group))
        posts = {ids[n]:origin(shared or sources[n]) for n in group}
        positions = {k:index.positions[p][k]+1 for k,p in posts.items() if p}
        members.sort(key=lambda k:(posts[k] or '',positions.get(k,0),k))
        conflict = outfit_warning(members, valid)
        rows.append(dict(key=key, members=members, posts=posts, positions=positions,
                         outfit_warning=conflict, check_individually=conflict,
                         target=None, alternatives=[], references=[], source_links=[],
                         reference_evidence={}, rule_version=RECOVERY,
                         run_reason='Similar outfit details and surroundings. Check that these photos belong together.',
                         strength=round(min(edges[a][b] for n,a in enumerate(group) for b in group[:n]),5)))
    result = separate_outfits(rows,items,valid,dismissed)
    # Mutual first choices are disjoint. Keep every earlier group, including
    # dismissed groups, ahead of these last two-photo suggestions.
    for score,i,j,lead in partners:
        if i in taken or j in taken:
            continue
        # For compilations use the original positions, never gaps compressed
        # by earlier approvals. A shared compilation alone is insufficient.
        shared = sources[i] & sources[j]
        post = origin({p for p in shared if len(index.orders[p])<=MAX_SHOOT or
                       abs(index.positions[p][ids[i]]-index.positions[p][ids[j]])<=32})
        if post is None:
            continue
        members = sorted([ids[i],ids[j]],key=index.positions[post].__getitem__)
        key = proposal_key(items,members,None)
        if key in dismissed or not independent_photos(items,members) or outfit_warning(members,valid):
            continue
        result.append(dict(key=key,members=members,posts=dict.fromkeys(members,post),
                           positions={k:index.positions[post][k]+1 for k in members},
                           outfit_warning=False,check_individually=False,
                           target=None,alternatives=[],references=[],source_links=[],
                           reference_evidence={},rule_version=POST_PARTNERS,
                           run_reason='Closest remaining match in the same post. Check for a larger Set.',
                           strength=round(-score,5),neighbor_margin=round(lead,6)))
    result.extend(cross_post_views(items,valid,ids,sources,index,matrix,top,taken,dismissed))
    used = {i for group in result for i in group['members']}
    taken.update(n for n,i in enumerate(ids) if i in used)
    result.extend(post_views(items,valid,ids,sources,index,matrix,top,taken,dismissed))
    return result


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
    return separate_outfits(sorted(rows,key=lambda row:row['check_individually']),items,valid,dismissed)
