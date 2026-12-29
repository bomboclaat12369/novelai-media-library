"""Review suggestions from the original post sequence, including single-post shoots."""
from bisect import bisect_left
from collections import defaultdict
from itertools import groupby

import numpy as np
import video_outfits
from bulk import clothing

from likely_sets import identities, proposal_key
from organizer_finish_shoot import MAX_UPLOAD_HINT, explicit_duplicate, independent
from source_navigation import photo_hashes
from set_matching import WEIGHTS, channel_agreement, independent_photos, post_ids


def appearance_scores(matrix, references, outfit):
    # The cached channels have already been scaled by sqrt(weight).
    if outfit:
        return (matrix[:, :768] @ references[:, :768].T) / WEIGHTS[0]
    return matrix @ references.T


def single_view_adjustments(matrix, ids, reference, visual):
    """Rerank eligible neighbors without changing retrieval or approval thresholds."""
    if len(ids) < 12 or matrix.shape[1]!=2304 or reference not in ids:
        return {}
    pos = ids.index(reference)
    relative = clothing.relative_views(matrix)
    details = clothing.view_details(matrix)
    scores = relative @ relative[pos] + clothing.detail_support(details[[pos]], details)[0]
    # Map the relative evidence into the eligible range. A weaker, post-only
    # candidate must not jump ahead just because it missed the visual cutoff.
    supported = .60 + .40*np.clip(scores,0,1)
    return {i: (float(s)-visual[i])*2/3 for i,s in zip(ids,supported) if visual.get(i,0)>=.60}


PHOTO_REVIEW_RULE = 'shoot-review-outfit-details-v7'
FOCUSED_SCORE = .80
FRAGMENT_SCORE = .84


def source_anchors(index, catalog, seeds):
    anchors = {}
    for ident in seeds:
        for post in catalog[ident]['sources']:
            if ident in index.positions.get(post, {}):
                positions, series = anchors.setdefault(post, ([], set()))
                positions.append(index.positions[post][ident])
                upload = index.uploads.get((post, ident))
                if upload:
                    series.add(upload)
    for positions, _ in anchors.values():
        positions.sort()
    return anchors


def outfit_checks(refs, cues, details, outfits, ids):
    """Compare against multiple views. A limited view cannot establish a change."""
    refs = refs[[r['state']!='limited' for r in cues]]
    if len(refs)<2 or not len(ids):
        return set()
    flagged = np.flatnonzero(clothing.check_outfit(refs,details,video_outfits.NEIGHBORS))
    if not len(flagged):
        return set()
    states = clothing.classify(outfits[flagged]/np.sqrt(WEIGHTS[0]))
    return {ids[i] for i,r in zip(flagged,states) if r['state']!='limited'}


def review_similarities(matrix, ids, vectors, seeds, *, checks=None):
    """Rank manual suggestions only. Retain the previous sample for full-list recall."""
    refs = [vectors[i] for i in seeds if i in vectors]
    if not refs or not len(matrix):
        return {}, {}
    def sample(limit):
        return np.linspace(0, len(refs)-1, min(limit,len(refs)), dtype=int)
    chosen = np.stack([refs[i] for i in np.union1d(sample(12), sample(48))])
    overall = matrix @ chosen.T
    peak = overall.max(axis=1)
    # Compare clothing and surroundings against the SAME view. A matching
    # room from one reference cannot complete an outfit from another.
    best = overall.argmax(axis=1)
    at = (np.arange(len(ids)), best)
    clothes = (matrix[:,:768] @ chosen[:,:768].T) / WEIGHTS[0]
    garment = clothes[at]
    outer = (matrix[:,1536:] @ chosen[:,1536:].T)[at] / WEIGHTS[2]
    scene = (peak - WEIGHTS[0]*garment - WEIGHTS[2]*outer) / WEIGHTS[1]
    # Discount views that look similar to much of this collection.
    margin = 0.
    if len(matrix) >= 20:
        typical = np.partition(overall, -20, axis=0)[-20]
        margin = np.clip(peak - typical[best], -.1, .12)
    # Rounded logistic ranking weights from local saved Set comparisons.
    # The whole scene overlaps both other channels. Subtract that shared
    # signal and reward support from the group. Scores are not probabilities.
    rank = (-18.93 + 17.08*garment - 7.69*scene + 11.03*outer
            - 9.96*(peak-overall.mean(axis=1)) + 20.17*margin)
    # Only compare clearly clothed views. A removed layer or missing view
    # is not evidence for a different outfit. Reuse cached visual features.
    scale = np.sqrt(WEIGHTS[0])
    # A bounded adjustment against that same reference, never a veto. Similar
    # colors or patterns alone can't override the outfit and context checks.
    axes = clothing.detail_axes().T / scale
    details = matrix[:,:768] @ axes
    chosen_details = chosen[:,:768] @ axes
    reference = chosen_details[best]
    delta = np.linalg.norm(details-reference, axis=1)
    rank += np.clip(25*(.075-delta), -1.5, 1.)
    cues = clothing.classify(chosen[:,:768]/scale)
    if checks is not None:
        # Separate uncertain suggestions without changing the retrieval cutoff.
        indices = np.flatnonzero(peak>=.60)
        checks.update(outfit_checks(chosen_details,cues,details[indices],matrix[indices,:768],
                                    [ids[i] for i in indices]))
    dressed = [r['state']=='present' for r in cues]
    conflict = np.zeros(len(ids), dtype=bool)
    if sum(dressed) >= 2:
        colors = clothing.clear_colors(chosen_details,cues)
        known = set(colors)-{None}
        anchor = next(iter(known)) if len(known)==1 else None
        if colors.count(anchor)<2:
            anchor = None
        different = clothes[:,dressed].max(axis=1)<.75
        check = np.flatnonzero((peak>=.60) & (different | (anchor is not None)))
        if len(check):
            states = clothing.classify(matrix[check,:768]/scale)
            candidates = clothing.clear_colors(details[check],states)
            conflict[check] = [r['state']=='present' and (different[i] or video_outfits.clothing_clash(anchor,color))
                               for i,r,color in zip(check,states,candidates)]
    features = zip(rank.tolist(), garment.tolist(), outer.tolist(), conflict.tolist())
    return dict(zip(ids,peak.tolist())),dict(zip(ids,features))


def review_score(features, shared, ident, index, anchors):
    """Post order and upload identifiers are hints for human review only."""
    if features is None:
        return 0.
    rank, garment, outer, conflict = features
    if conflict or garment < .55 or outer < .40:
        return min(.70, .82 + .04*rank)
    bonus = 0.
    for post in shared:
        positions = index.positions.get(post, {})
        if ident not in positions or not anchors.get(post):
            continue
        size = len(positions)
        order, series = anchors[post]
        pos = positions[ident]
        at = bisect_left(order, pos)
        distance = min(abs(pos-other) for other in order[max(0,at-1):at+1])
        upload = index.uploads.get((post, ident))
        source = 1.95 if size <= 16 else 1.01 if size <= 80 else 0.
        source += 3.86 if distance <= 1 else 3.39 if distance <= 4 else 2.56 if distance <= 12 else 0.
        if upload and series:
            source += 3.14 if upload in series else -1.
        bonus = max(bonus, source)
    # A different outfit can occupy the same room and upload. Partial
    # changes still get the benefit of nearby frames. Always keep Show all.
    return .82 + .04*(rank + bonus)


RULE = 'likely-shoot-completion-v3'


def without_post(item):
    # A Library-only origin identifies the record, but supplies no post order.
    return all(source.get('kind') == 'library' for source in item.get('sources', {}).values())


def eligible_additions(organizer, state, available, groups):
    return set(eligible_families(organizer, state, available, groups))


def eligible_families(organizer, state, available, groups, excluded=()):
    """Existing assignments, duplicate decisions and individual queues take precedence."""
    placement = organizer.library_placement or {}
    queued = {r['id'] for r in organizer.individual_imports()} | set(excluded) | set(state.get('selection', ()))
    reserved = set(placement.get('held_hashes') or ())
    reserved.update(sha for sha, owners in (placement.get('set_ids_by_sha') or {}).items() if owners)
    for group in groups.values():
        queued.update(group['members'])
    choices = state.get('duplicate_choices', {})
    def resolve(ident):
        item = organizer.catalog[ident]
        target, error = explicit_duplicate(item, choices, placement)
        hashes = photo_hashes(item) | identities(item)
        if target:
            hashes.add(target)
        return hashes, error
    for ident in queued & organizer.catalog.keys():
        reserved.update(resolve(ident)[0])
    free = {}
    for ident in available - queued:
        hashes, error = resolve(ident)
        if not error and hashes and not hashes & reserved:
            free[ident] = hashes
    return free


class ShootFinder:
    def __init__(self, items, vectors, matrix, vector_ids, sources, mixed, free):
        self.items = items
        self.vectors = vectors
        self.matrix = matrix
        self.vector_ids = vector_ids
        self.sources = sources
        self.free = free
        self.mixed = mixed
        self.posts = {p for p, order in sources.orders.items()
                      if order and p not in mixed and p in post_ids(items[order[0]])}

    def visual_runs(self, post):
        """A change of upload or a break in appearance starts a fresh stretch."""
        run = []
        last_upload = None
        for ident in self.sources.orders[post]:
            upload = self.sources.uploads.get((post, ident))
            vector = self.vectors.get(ident)
            if run and (upload != last_upload or vector is None or
                        not self.resembles(ident, run[0]) or not self.resembles(ident, run[-1])):
                yield run, last_upload
                run = []
            if vector is not None and self.items[ident].get('media_type', 'image') == 'image' and not self.items[ident].get('quarantine_only'):
                run.append(ident)
            last_upload = upload
        if run:
            yield run, last_upload

    def resembles(self, ident, reference):
        return np.all(channel_agreement(self.vectors[ident], self.vectors[reference]) >= (.80, .67, .68))

    def missed_groups(self, existing, groups, excluded, dismissed, holds, *, partial=False):
        claimed = {i for row in existing for i in row['members']}
        owners = defaultdict(set)
        for gid, group in groups.items():
            for ident in group['members']:
                owners[ident].add(gid)
        found = []
        for post in sorted(self.posts, key=lambda p: (len(self.sources.orders[p]), p)):
            for run, upload in self.visual_runs(post):
                if (len(run) < (3 if upload else 4) or len(run) > MAX_UPLOAD_HINT
                        or claimed.intersection(run) or not independent_photos(self.items, run)):
                    continue
                assigned = set().union(*(owners.get(i, ()) for i in run))
                if len(assigned) > 1:
                    continue
                target = next(iter(assigned), None)
                if partial and not target:
                    continue
                refs = [i for i in run if owners.get(i)]
                if target:
                    group = groups[target]
                    unreviewed = set(group.get('auto_members', ())) - set(group.get('auto_reviewed', ()))
                    refs = [i for i in refs if i not in excluded and i not in unreviewed]
                    if len(refs) < 2 or group.get('under_review') or group.get('in_purgatory'):
                        continue
                members = [i for i in run if i in self.free and i not in excluded]
                if target:
                    members = [i for i in members if not identities(self.items[i]) & holds.get(target, set())]
                proof = {}
                if target and members:
                    sampled = [refs[n] for n in np.linspace(0, len(refs)-1, min(8,len(refs)), dtype=int)]
                    for i in members:
                        witnesses = [r for r in sampled if self.resembles(i, r)]
                        if len(witnesses) >= 2:
                            proof[i] = [{'id': r, 'post': post} for r in witnesses[:3]]
                    members = list(proof)
                    refs = list(dict.fromkeys(w['id'] for votes in proof.values() for w in votes))
                minimum = 3 if upload else 4
                if len(members) < (1 if target else minimum):
                    continue
                # A hidden or assigned gap cannot substantiate a new shoot.
                if not target and len(members) != len(run):
                    continue
                key = proposal_key(self.items, members, target)
                if key in dismissed:
                    continue
                reason = 'Consecutive photos with matching appearance'
                if upload:
                    reason += ' and the same upload ID'
                refs = refs[:4]
                found.append(dict(key=key, members=members, target=target, references=refs,
                                  posts=dict.fromkeys(members + refs, post), alternatives=[], source_links=[],
                                  reference_evidence=proof,
                                  positions={i: self.sources.positions[post][i]+1 for i in members + refs},
                                  rule_version=RULE, run_reason=reason, upload_id=upload))
                claimed.update(members)
        return found

    def started_sets(self, groups, excluded, dismissed, holds, *, outfit=False):
        """Use confirmed members of Library Sets and saved Workbench drafts."""
        rows = []
        proposals = {}
        contenders = defaultdict(list)
        for gid, group in sorted(groups.items(), key=lambda item: -float(item[1].get('updated') or 0)):
            if not (group.get('saved') or group.get('library_id')) or group.get('in_purgatory'):
                continue
            pending = set(group.get('auto_members', ())) - set(group.get('auto_reviewed', ()))
            seeds = [i for i in group['members'] if i in self.items and i not in excluded and i not in pending]
            if not seeds:
                continue
            # Rank before per-Set dismissals so finishing a review does not promote
            # progressively weaker destinations the next time the list opens.
            hits = self.additions({**group, 'members': seeds}, skip_hashes=() if outfit else holds.get(gid, ()),
                                  started=True, outfit=outfit)
            proposals[gid] = hits
            if outfit:
                for ident, hit in hits.items():
                    contenders[ident].append((hit['rank'], gid))
        for ident, options in contenders.items():
            options.sort(key=lambda pair: (-pair[0], pair[1]))
            for n, (score, gid) in enumerate(options):
                if n >= 2 or score < options[0][0] - .015 or not identities(self.items[ident]).isdisjoint(holds.get(gid, ())):
                    del proposals[gid][ident]
        for gid, hits in proposals.items():
            if not hits:
                continue
            members = list(hits)
            key = proposal_key(self.items, members, gid)
            if key in dismissed:
                continue
            evidence = {i: [dict(id=r, reason=h['reason']) for r in h['references']] for i, h in hits.items()}
            references = list(dict.fromkeys(w['id'] for ws in evidence.values() for w in ws))
            rows.append(dict(key=key, members=members, target=gid, references=references[:4],
                             posts={i:h['post'] for i,h in hits.items()}, positions={i:h['position'] for i,h in hits.items()},
                             alternatives=[], source_links=[], reference_evidence=evidence,
                             seeded_hits=hits, suggestion_mode='outfit' if outfit else 'photoshoot', rule_version='started-set-additions-v3'))
        return rows

    def additions(self, row, references=(), *, skip_hashes=(), started=False, outfit=False, include_unsourced=False):
        """Find optional photos from an upload, shared post positions, or two visual matches."""
        src = self.sources
        seeds = list(dict.fromkeys([*row['members'], *references]))
        members = set(seeds)
        known = set(skip_hashes).union(*(identities(self.items[i]) for i in members))
        hits = {}
        hue = video_outfits.reference_hue(row,self.items,seeds) if started else None

        def offer(ident, post, rank, reason, refs, upload=None, *, visual=False):
            if ident not in self.free or ident in members or identities(self.items[ident]) & known:
                return
            if hue and video_outfits.clash(hue,video_outfits.photo_hue(self.items[ident])):
                rank -= .105
                reason += ' · Different color'
            if ident not in hits or rank > hits[ident]['rank']:
                hits[ident] = dict(post=post, position=src.positions[post][ident]+1 if post else None,
                                   rank=rank, reason=reason, references=refs, visual=visual)
                if upload:
                    hits[ident]['upload_id'] = upload

        def plausible(ident, refs):
            # Check for contradictory appearance when evidence exists. A shared
            # upload can still bring previously unindexed photos into review.
            available = [r for r in refs if r in self.vectors]
            return (ident not in self.vectors or not available or
                    any(self.vectors[ident] @ self.vectors[r] >= .62 for r in available))

        anchors = defaultdict(list)
        if not outfit:
            for i in seeds:
                for post, source in self.items[i].get('sources', {}).items():
                    if post in self.posts or (source.get('kind') == 'twitter' and post not in self.mixed and post in src.orders):
                        anchors[post].append(i)
        for post, refs in anchors.items():
            order, pos = src.orders[post], src.positions[post]
            for upload, same in groupby(sorted(refs, key=lambda i: src.uploads.get((post, i), '')),
                                        key=lambda i: src.uploads.get((post, i))):
                if upload:
                    peers = src.series[post, upload]
                    witnesses = list(same)
                    if len(peers) <= MAX_UPLOAD_HINT:
                        for ident in peers:
                            if plausible(ident, witnesses):
                                offer(ident, post, 3, f'Same upload as #{pos[witnesses[0]]+1}', witnesses, upload)
            ordered = sorted(refs, key=pos.get)
            for left, right in zip(ordered, ordered[1:]):
                if pos[right] - pos[left] > 16:
                    continue
                shared = (post_ids(self.items[left]) & post_ids(self.items[right])) - {post}
                for ident in order[pos[left]+1:pos[right]]:
                    upload = src.uploads.get((post, ident))
                    edge_uploads = {src.uploads.get((post, r)) for r in (left, right)}
                    if upload and None not in edge_uploads and upload not in edge_uploads:
                        continue
                    if (shared and plausible(ident, (left, right))) or (ident in self.vectors and any(
                            r in self.vectors and self.resembles(ident, r) for r in (left, right))):
                        offer(ident, post, 2, 'Between two group photos', [left, right])
            for ref in ordered:
                if ref in self.vectors:
                    for ident in order[max(0, pos[ref]-3):pos[ref]+4]:
                        if ident in self.vectors and self.resembles(ident, ref):
                            offer(ident, post, 1, 'Next to a similar group photo', [ref])

        analyzed = [i for i in seeds if i in self.vectors]
        sample = [analyzed[n] for n in np.linspace(0,len(analyzed)-1,min(16,len(analyzed)),dtype=int)]
        refs = independent(self.items, sample, 8)
        unsourced = {}
        if len(refs) >= (1 if started else 2) and len(self.matrix):
            scores = appearance_scores(self.matrix, np.stack([self.vectors[i] for i in refs]), outfit)
            best = scores.max(axis=1)
            if len(refs) == 1:
                rank = best
                candidates = np.flatnonzero(best >= (.86 if outfit else .92))
            else:
                second = np.partition(scores, -2, axis=1)[:, -2]
                rank = best if outfit else second
                candidates = np.flatnonzero((best >= .83) if outfit else (second >= .83) & (best >= .87))
            visual_hits = 0
            for ix in candidates[np.argsort(-rank[candidates], kind='stable')]:
                ident = self.vector_ids[ix]
                if ident not in self.free or ident in hits or ident in members:
                    continue
                # A post locates a visual hit. It is not required evidence of a match.
                posts = (self.items[ident].get('sources', {}).keys() & src.orders.keys()) - self.mixed
                # Never turn an ignored post into a source-free suggestion. Keep these
                # optional hits separate so they cannot displace a post-supported hit.
                if (include_unsourced and not started and not outfit and without_post(self.items[ident])
                        and not identities(self.items[ident]) & known):
                    top = np.argsort(-scores[ix], kind='stable')[:2]
                    unsourced[ident] = dict(post=None, position=None, visual=True, rank=float(rank[ix]),
                                            references=[refs[n] for n in top], scores=[float(scores[ix,n]) for n in top],
                                            reason='Resembles two group photos')
                elif visual_hits < 24 and (posts or started) and not identities(self.items[ident]) & known:
                    post = min(posts, key=lambda p: (len(src.orders[p]), p), default='')
                    top = np.argsort(-scores[ix], kind='stable')[:1 if outfit else 2]
                    reason = 'Similar outfit' if outfit else ('Resembles two group photos' if len(top) == 2 else 'Similar to Set photo')
                    offer(ident, post, float(rank[ix]) if started else 0, reason, [refs[n] for n in top], visual=True)
                    visual_hits += 1
                if visual_hits == 24 and (not include_unsourced or len(unsourced) >= 3):
                    break
        ranked = sorted(hits, key=lambda i: (-hits[i]['rank'], hits[i]['post'], hits[i]['position'], i))
        chosen = independent(self.items, ranked, MAX_UPLOAD_HINT)
        results = {i: hits[i] for i in chosen}
        if unsourced:
            for i in independent(self.items, [*chosen, *unsourced], len(chosen)+3):
                if i in unsourced:
                    results[i] = unsourced[i]
        if include_unsourced and len(sample)>=2 and results:
            ids = [i for i in results if i in self.vectors]
            if ids:
                scale = np.sqrt(WEIGHTS[0])
                refs = np.stack([self.vectors[i][:768] for i in sample])/scale
                outfits = np.stack([self.vectors[i][:768] for i in ids])
                axes = clothing.detail_axes().T
                for i in outfit_checks(refs@axes,clothing.classify(refs),outfits@axes/scale,outfits,ids):
                    results[i].update(check_outfit=True,outfit_rule=PHOTO_REVIEW_RULE)
        return results
