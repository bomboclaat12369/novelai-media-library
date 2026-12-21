"""Review-only alternatives when consecutive photos and actual shoots differ."""
from collections import defaultdict

import numpy as np

import download_posts
from likely_sets import proposal_key
from set_matching import channel_agreement, evidence_vectors, independent_photos, post_ids
from suggested_shoots import MAX_SHOOT, POST_PARTNERS, neighborhoods, outfit_warning

PAIR = 'two-photo-post-v1'
SCATTERED = 'scattered-post-v1'
INDEPENDENT = 'separate-source-neighbors-v2'
PAIR_RULES = (PAIR, SCATTERED, INDEPENDENT, POST_PARTNERS)


def complete_receipts(database, items, orders):
    """A failed, filtered or held third photo must not turn a partial download into a pair."""
    urls = set()
    expected = {}
    for post, ids in orders.items():
        if len(ids) != 2:
            continue
        links = {items[i]['sources'][post].get('post_url') for i in ids}
        if not any(links):
            if not any(items[i].get('intake_photo') for i in ids):
                expected[post] = None  # Local folder with no downloader receipts.
        elif len(links) == 1:
            url = next(iter(links))
            urls.add(url)
            expected[post] = url
    actual = defaultdict(set)
    if urls and database.is_file():
        with download_posts.reader(database) as db:
            tables = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if {'occurrences','media'} <= tables:
                for url, key, status, digest in db.execute(
                        "SELECT o.post_url,o.media_key,m.status,m.digest FROM occurrences o LEFT JOIN media m USING(media_key)"):
                    if url in urls:
                        actual[url].add((key, digest if status=='complete' else None))
    return {post for post,url in expected.items() if url is None or
            (len(actual[url]) == 2 and {h for _,h in actual[url]} == {items[i]['sha'] for i in orders[post]})}


def recheck(organizer, rows):
    orders = {next(iter(r['posts'].values())): r['members']
              for r in rows if r.get('rule_version') == PAIR}
    if orders:
        database = download_posts.database(organizer.engine.state_dir, organizer.bulk.current)
        valid = complete_receipts(database, organizer.catalog, orders)
        if valid != orders.keys() or valid.intersection(organizer.held_by_post):
            raise ValueError('The source post changed. Refresh the group before saving.')


def scattered(ids, valid, positions):
    """Compare nearest neighbors with chance proximity. Preserve original gaps."""
    matrix = np.stack([valid[i] for i in ids])
    nearest = neighborhoods(matrix)
    pos = np.array([positions[i] for i in ids])
    ordered = np.sort(pos)
    possible = np.searchsorted(ordered, pos+2, side='right') - np.searchsorted(ordered, pos-2) - 1
    chance = possible.sum() / (len(ids)-1)
    near = sum(abs(positions[i]-positions[ids[nearest[n][0]]]) <= 2 for n,i in enumerate(ids))
    if (near-chance) / len(ids) >= .14:
        return None, []
    info = dict(near=near, count=len(ids), expected=round(float(chance),3), cover=ids[0])
    pairs = []
    for n, i in enumerate(ids):
        m = nearest[n][0]
        if m <= n or nearest[m][0] != n:
            continue
        j = ids[m]
        score = float(matrix[n] @ matrix[m])
        gap = score - max(float(matrix[k] @ matrix[nearest[k][1]]) for k in (n,m))
        if score >= .875 and gap >= .018 and np.all(channel_agreement(valid[i], valid[j]) >= [.86,.70,.76]):
            pairs.append((sorted([i,j],key=positions.__getitem__),score,round(gap,6)))
    return info,pairs


def separate_sources(items, valid, index, families, mixed, dismissed, used):
    """Last pass on remaining stills. Never displace an existing group or pair."""
    ids = [i for i in sorted(valid) if not items[i].get('existing_sets')
           and not families[i].intersection(used) and not mixed.intersection(items[i]['sources'])]
    if len(ids)<3:
        return
    matrix = np.stack([valid[i] for i in ids])
    # Only the closest neighbor and its lead over the next one are needed.
    nearest = []
    for start in range(0,len(ids),96):
        for n,row in enumerate(matrix[start:start+96] @ matrix.T,start):
            row[n]=-np.inf
            best=int(row.argmax())
            score=float(row[best])
            row[best]=-np.inf
            nearest.append((best,score,score-float(row.max())))
    for n,(m,score,gap) in enumerate(nearest):
        lead = min(gap,nearest[m][2])
        # A pair isolated from every alternative can survive a moderate
        # pose change. Keep these suggestions after stronger existing pairs.
        if n>=m or nearest[m][0]!=n or not (
                (score>=.90 and lead>=.025) or (score>=.85 and lead>=.065)):
            continue
        i,j=pair=[ids[n],ids[m]]
        # A shared post belongs to the sequence/receipt rules, even if incomplete.
        if (items[i]['sources'].keys() & items[j]['sources'].keys() or
                families[i] & families[j] or not independent_photos(items,pair)
                or not np.all(channel_agreement(valid[i],valid[j]) >= [.85,.70,.76])):
            continue
        key=proposal_key(items,pair,None)
        if key in dismissed:
            continue
        origins={k:min(post_ids(items[k]) & index.orders.keys(),default=None) for k in pair}
        yield dict(key=key,members=pair,posts=origins,
                   positions={k:index.positions[p][k]+1 for k,p in origins.items() if p},
                   check_individually=False,target=None,alternatives=[],references=[],source_links=[],
                   reference_evidence={},rule_version=INDEPENDENT,
                   run_reason='Closest visual match without a shared post. Check the outfit and setting.',
                   neighbor_margin=round(lead,6),strength=round(score,6))


def find(items, vectors, index, families, mixed, dismissed, receipts, reserved, *, warnings_only=False):
    from post_filmstrip import boundaries
    valid = evidence_vectors({i:items[i] for i in families}, vectors)
    warnings, candidates = {}, []
    for post, order in index.orders.items():
        if post in mixed or (len(order)!=2 and len(order)<=MAX_SHOOT):
            continue
        positions = index.positions[post]
        if len(order)==2:
            if warnings_only or post not in receipts or not all(i in valid for i in order):
                continue
            _, split, check = next(boundaries(order,valid,post,index))
            if split or check:
                continue
            score = float(valid[order[0]] @ valid[order[1]])
            options = [(order,score,None)]
        else:
            seen, ids = set(), []
            for i in order:
                if i in valid and not items[i].get('existing_sets') and not seen.intersection(families[i]):
                    ids.append(i)
                    seen.update(families[i])
            if len(ids)<=MAX_SHOOT:
                continue
            warning,options = scattered(sorted(ids),valid,positions)
            if not warning:
                continue
            warnings[post] = warning
            if warnings_only:
                continue
        for pair,score,gap in options:
            i,j = pair
            if (any(post_ids(items[k])!={post} or items[k].get('existing_sets') for k in pair)
                    or families[i] & families[j] or not independent_photos(items,pair)):
                continue
            key = proposal_key(items,pair,None)
            if key in dismissed:
                continue
            kind = PAIR if gap is None else SCATTERED
            reason = ('Both photos in this post look related. Check whether they belong to a larger Set.'
                      if kind==PAIR else 'The post order looks unreliable. These photos are each other’s closest visual match.')
            row = dict(key=key,members=list(pair),posts={k:post for k in pair},
                       positions={k:positions[k]+1 for k in pair},check_individually=False,
                       target=None,alternatives=[],references=[],source_links=[],reference_evidence={},
                       rule_version=kind,run_reason=reason,strength=round(score,6))
            if gap is not None:
                row.update(order_check=warnings[post],neighbor_margin=gap)
            candidates.append(row)
    used = {h for i in reserved for h in families[i]}
    result = []
    for row in sorted(candidates,key=lambda r:(r['rule_version']!=PAIR,-r['strength'],r['key'])):
        hashes = set().union(*(families[i] for i in row['members']))
        if not hashes & used:
            result.append(row)
            used.update(hashes)
    if not warnings_only:
        for row in sorted(separate_sources(items,valid,index,families,mixed,dismissed,used),
                          key=lambda r:(-r['strength'],r['key'])):
            hashes = set().union(*(families[i] for i in row['members']))
            if not hashes & used:
                result.append(row)
                used.update(hashes)
    for row in result:
        if outfit_warning(row['members'], valid):
            row.update(outfit_warning=True, check_individually=True)
    return warnings,result
