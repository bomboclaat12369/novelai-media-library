"""Review suggestions from the original post sequence, including single-post shoots."""
from collections import defaultdict
from itertools import groupby

import numpy as np
import video_outfits

from likely_sets import identities, proposal_key
from organizer_finish_shoot import MAX_UPLOAD_HINT, explicit_duplicate, independent
from source_navigation import photo_hashes
from set_matching import WEIGHTS, channel_agreement, independent_photos, post_ids


def appearance_scores(matrix, references, outfit):
    # The cached channels have already been scaled by sqrt(weight).
    if outfit:
        return (matrix[:, :768] @ references[:, :768].T) / WEIGHTS[0]
    return matrix @ references.T


PHOTO_REVIEW_RULE = 'shoot-review-outer-scene-v1'


def review_similarities(matrix, ids, vectors, seeds):
    """Rank manual suggestions only. Retain the previous sample for full-list recall."""
    refs = [vectors[i] for i in seeds if i in vectors]
    if not refs or not len(matrix):
        return {}, {}
    def sample(limit):
        return np.linspace(0, len(refs)-1, min(limit,len(refs)), dtype=int)
    chosen = np.stack([refs[i] for i in np.union1d(sample(12), sample(48))])
    overall = matrix @ chosen.T
    peak = overall.max(axis=1)
    support = np.partition(overall,-2,axis=1)[:,-2] if len(chosen)>1 else peak
    # The outer frame helps distinguish similar poses in different settings.
    # Compare each setting with its own outfit, never the best from two photos.
    outer = (matrix[:,1536:] @ chosen[:,1536:].T) / WEIGHTS[2]
    scene = (matrix[:,768:1536] @ chosen[:,768:1536].T) / WEIGHTS[1]
    strength = (overall + .30*(outer-scene)).max(axis=1) - .25*(peak-support)
    return dict(zip(ids,peak.tolist())),dict(zip(ids,strength.tolist()))


def review_score(strength, post_size):
    # A small shared post helps. A large compilation is very weak evidence.
    if not post_size:
        return strength
    return strength + (.19 if post_size<=16 else .055 if post_size<=80 else .012)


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
        return results
