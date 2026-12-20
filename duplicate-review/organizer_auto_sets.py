"""Save high-confidence matches into the Organizer's normal draft/transfer workflow."""
import hashlib
import json
import threading
import time
import uuid

import tracking
import organizer_finish_shoot
import organizer_splits
from split_sets import reconcile_plan
from bulk.sources import original_sequence
from set_matching import MAX_POST, RULE, evidence_vectors, match_sets
from shoot_scene import RECIPE as SCENE_RECIPE, SceneEvidence
from source_shoots import combine, source_matches


# These per-Set photo decisions only affect the saved Set's additions queue.
REVIEWED_ADDITIONS = 'started-set-reviewed:'


def post_sequences(catalog, posts):
    return {p:original_sequence(catalog,p,g['ids']) for p,g in posts.items()
            if g.get('kind') in ('instagram','forum') and len(g['ids'])>MAX_POST}


def available_stills(organizer):
    return {i for i, item in organizer.catalog.items() if item.get('media_type', 'image') == 'image'
            and not item.get('quarantine_only') and i not in organizer.discarded}


def remaining(organizer, groups=None):
    groups = organizer.sets() if groups is None else groups
    members = {i for g in groups.values() for i in g['members']}
    live = (organizer.library_placement or {}).get('set_ids_by_sha') or {}
    return sorted(i for i in available_stills(organizer) - members
                  if not organizer.catalog[i].get('existing_sets') and organizer.catalog[i]['sha'] not in live)


def exclusions(organizer, groups, state, db, held_references=()):
    ignored = set(state.get('selection', [])) | organizer.discarded
    ignored.update(i for g in groups.values() for i in g.get('removed_members', []))
    ignored.update(i for g in groups.values() if g.get('under_review') for i in g['members'] if i not in held_references)
    rejected = {row[0] for row in db.execute('SELECT id FROM rejected WHERE scope=? AND context NOT LIKE ? AND context NOT LIKE ?',
                (organizer.scope, organizer_finish_shoot.PREFIX + '%', REVIEWED_ADDITIONS + '%'))}
    parked = set().union(*organizer.parked.values()) if organizer.parked else set()
    deferred = {r[0] for r in db.execute("SELECT id FROM posts WHERE scope=? AND status='deferred'", (organizer.scope,))}
    queued = {r['id'] for r in organizer.individual_imports()
              if r['options'].get('destination') in ('review', 'purgatory')}
    ignored.update(queued)
    ignored.update(rejected)
    for ident, item in organizer.catalog.items():
        hashes = organizer.hashes(ident)
        if hashes & parked or any('auto-hold:'+h in rejected for h in hashes) or deferred.intersection(item.get('sources', {})):
            ignored.add(ident)
    return ignored


def matching_inputs(organizer, state, db, *, reviewing_remainders=False, use_saved_held_sets=False):
    groups = organizer.sets(include_discarded=True)
    held_refs = {i for g in groups.values() if use_saved_held_sets and g.get('under_review')
                 and g.get('saved') and not g.get('in_purgatory') for i in g['members']}
    excluded = exclusions(organizer, groups, state, db, held_refs)
    placement = organizer.library_placement or {}
    live_sets = placement.get('set_ids_by_sha')
    local = {}
    for group in groups.values():
        for ident in group['members']:
            local.setdefault(ident, set()).add(group.get('library_id'))
    if not reviewing_remainders:
        excluded.update(i for row in state.get('likely_remainders', {}).values() for i in row['members'] if i not in local)
    for ident, item in organizer.catalog.items():
        digest = item.get('sha')
        if digest in (placement.get('held_hashes') or ()) and not (
                ident in held_refs and digest in placement.get('held_set_hashes', ())):
            excluded.add(ident)
        if live_sets is not None:
            active = live_sets.get(digest,set())
            if active - local.get(ident,set()) or set(item.get('existing_sets',[])) - active:
                excluded.add(ident)
    mixed = {p for p in organizer.posts if organizer.is_mixed(p, state.get('post_evidence', {}))}
    return groups, excluded, mixed


class MatchPreparation:
    """Compute image evidence without a writer lock. Only the explicit commit edits drafts."""
    def __init__(self,organizer,state,db):
        self.job=organizer.bound
        self.revision=state.get('revision',0)
        self.items=organizer.catalog
        self.vectors=organizer.vector_by_id
        self.groups,self.excluded,self.mixed=matching_inputs(organizer,state,db)
        saved=organizer_finish_shoot.dispositions(db,organizer.scope)
        self.destination_holds={key:organizer_finish_shoot.blocked_hashes(group,saved)
                                for key,group in self.groups.items()}
        self.held = organizer_splits.pending(organizer,db,self.groups,self.excluded)
        self.excluded.update(i for g in self.held.values() for i in g['members'])
        self.sequences=post_sequences(self.items,organizer.posts)
        self.scene = SceneEvidence(self.items, organizer.engine.recovered_original,
                                   organizer.engine.state_dir/'set-scene-cache.sqlite3', organizer.recipe)
        self.token=uuid.uuid4().hex
        self.cancel=threading.Event()
        self.status={'running':True,'phase':'Comparing saved analysis','done':0,'total':0}
        self.plan=None
        self.thread=None

    def collect(self):
        try:
            plan=match_sets(self.items,self.vectors,self.groups,self.excluded,self.mixed,self.sequences)
            valid=evidence_vectors(self.items,self.vectors)
            def progress(done,total):
                if self.cancel.is_set():raise InterruptedError('Matching stopped.')
                self.status={'running':True,'phase':'Checking outfits and scene details','done':done,'total':total}
            hits=source_matches(self.items,valid,self.groups,self.excluded,self.mixed,self.scene,progress)
            raw=combine(plan,hits,self.items,valid,self.groups)
            for target,matches in raw['add'].items():
                blocked=self.destination_holds.get(target,set())
                raw['add'][target]={i:match for i,match in matches.items()
                                    if not (organizer_finish_shoot.photo_hashes(self.items[i]) & blocked)}
            raw['add']={g:matches for g,matches in raw['add'].items() if matches}
            visible={gid:dict(g,members=[i for i in g['members'] if i not in self.excluded]) for gid,g in self.groups.items()}
            self.plan=reconcile_plan(raw,self.items,valid,visible,self.mixed)
            if 'held_fragments' in self.plan:
                self.plan['held_fragments']=[fragment for fragment in self.plan['held_fragments']
                    if not any(organizer_finish_shoot.photo_hashes(self.items[i]) & self.destination_holds.get(fragment['anchor'],set())
                               for i in fragment['members'])]
            self.status={'running':False,'phase':'Matches prepared'}
        except Exception as error:
            self.status={'running':False,'phase':'Matching stopped','error':str(error)}
        finally:
            self.scene.close()

    def compatible(self,organizer,state,db):
        if (self.job != organizer.bound or self.revision != state.get('revision',0)
                or self.items is not organizer.catalog or self.vectors is not organizer.vector_by_id
                or self.scene.analysis_recipe != organizer.recipe):
            return False
        groups,excluded,mixed=matching_inputs(organizer,state,db)
        held=organizer_splits.pending(organizer,db,groups,excluded)
        if self.held!=held:return False
        excluded.update(i for g in held.values() for i in g['members'])
        return (self.groups==groups and self.excluded==excluded and self.mixed==mixed
                and all(self.scene.stamp(i)==stamp for i,stamp in list(self.scene.verified_stamps.items())))


@tracking.journal().action('automatic')
def apply_matches(organizer, state, db, prepared, hold_new=False):
    groups=prepared.groups
    plan=prepared.plan
    before = {}
    anchors = {}
    destinations = dict(groups)
    names = {g['name'].casefold() for g in groups.values()}
    ordinal = 1
    stamp = time.time()
    event = {'rule':RULE+'+'+SCENE_RECIPE, 'recipe':organizer.recipe, 'inventory':organizer.bound[0],
             'collection':organizer.collection_id, 'sets':[],'scene_proofs':{}}
    def record(match):
        if 'scene' not in match:return match
        proof=match['scene']
        key=hashlib.sha256(json.dumps(proof,sort_keys=True).encode()).hexdigest()
        event['scene_proofs'][key]=proof
        return {k:v for k,v in match.items() if k!='scene'}|{'scene_proof':key}
    for core in plan['new']:
        while ('Shoot %03d' % ordinal).casefold() in names:
            ordinal += 1
        name = 'Shoot %03d' % ordinal
        ordinal += 1
        ident = uuid.uuid4().hex
        ids = core['members']
        group = {'id':ident,'name':name,'members':ids,'auto_members':ids,'auto_pending':ids,
                 'created':stamp,'updated':stamp,'colors':[],'categories':[],'favorite':False,'library_id':None}
        if hold_new:
            organizer.set_review_status(db,group,True,'hold_new_auto_drafts')
        db.execute('INSERT INTO sets VALUES (?,?,?)',(organizer.scope,ident,json.dumps(group)))
        before[ident] = None
        if 'plan_key' in core:anchors[core['plan_key']]=ident
        destinations[ident]=group
        event['sets'].append({'id':ident,'kind':'new',**record(core)})
    for ident, matches in plan['add'].items():
        old = db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(organizer.scope,ident)).fetchone()
        before[ident] = old[0] if old else None
        group = dict(groups[ident])
        for key in ('members','auto_members','auto_pending'):
            group[key] = list(dict.fromkeys(group.get(key,[])+list(matches)))
        group['updated'] = stamp
        db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(organizer.scope,ident,json.dumps(group)))
        event['sets'].append({'id':ident,'kind':'extend','matches':{i:record(m) for i,m in matches.items()}})
    added = sum(len(matches) for matches in plan['add'].values())
    created = sum(len(g['members']) for g in plan['new'])
    held=organizer_splits.hold(organizer,db,plan.get('held_fragments',[]),anchors,destinations)
    if before or held:
        if held:event['held_for_split_review']=held
        event['source_hashes'] = {i:organizer.catalog[i]['sha'] for i in {
            i for g in plan['new'] for i in g['members']} | {
            i for matches in plan['add'].values() for i in matches} | {
            a for matches in plan['add'].values() for match in matches.values() for a in match['anchors']}}
        tracking.journal().event(db,'decision.automatic_set_match',organizer.scope,event)
        state['undo'] = {'action':'auto_sets','previous':before,'held_fragments':held}
    return {'created_sets':len(plan['new']), 'new_members':created, 'extended_sets':len(plan['add']),
            'added_members':added,'matched':created+added,'remaining':len(remaining(organizer,groups))-created-added,
            'held_fragments':len(held)}


def undo_matches(organizer, db, undo):
    from organizer import set_transfer_receipts
    db.executemany('DELETE FROM split_fragments WHERE scope=? AND id=?',((organizer.scope,k) for k in undo.get('held_fragments',())))
    for ident, previous in undo['previous'].items():
        row = db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(organizer.scope,ident)).fetchone()
        current = json.loads(row[0]) if row else {}
        if undo.get('action') == 'filmstrip' and not current:
            raise ValueError('A saved draft changed. Refresh before undoing this batch.')
        old = json.loads(previous) if previous is not None else {}
        if set_transfer_receipts(current) != set_transfer_receipts(old):
            raise ValueError('This batch reached the Library. Restore its import checkpoint to undo that transfer.')
    for ident, previous in undo['previous'].items():
        if previous is None:
            db.execute('DELETE FROM sets WHERE scope=? AND id=?',(organizer.scope,ident))
        else:
            db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(organizer.scope,ident,previous))
    event = 'decision.undo_filmstrip' if undo.get('action') == 'filmstrip' else 'decision.undo_automatic_set_match'
    tracking.journal().event(db,event,organizer.scope,{'sets':list(undo['previous'])})


def live_memberships(organizer,ident):
    memberships=(organizer.library_placement or {}).get('set_ids_by_sha')
    item=organizer.catalog[ident]
    return item.get('existing_sets',[]) if memberships is None else memberships.get(item['sha'],())


def can_decline(group,state):
    """Never retire a saved, edited, transferred or actively targeted Set."""
    return (group['id']!=state.get('target') and group.get('created') and group.get('created')==group.get('updated')
            and group.get('name','').startswith('Shoot ') and not any(group.get(k) for k in (
                'library_id','library_review_id','auto_reviewed','under_review','in_purgatory',
                'categories','colors','favorite','notes','merged_sources','review_applied_at'))
            and set(group['members'])==set(group.get('auto_pending',()))==set(group.get('auto_members',())))


def review_page(organizer, body):
    groups=organizer.sets()
    only=None
    if body.get('period')=='latest':
        with organizer.db() as db:
            row=db.execute("SELECT payload FROM tracking_events WHERE kind='decision.automatic_set_match' AND entity=? ORDER BY seq DESC LIMIT 1",
                           (organizer.scope,)).fetchone()
        only={}
        for hit in json.loads(row[0])['sets'] if row else ():
            only[hit['id']]=set(hit.get('members',hit.get('matches',{})))
    entries=[]
    photos={}
    for gid,g in groups.items():
        members=set(g['members'])
        from_batch=None if only is None else set().union(*(only.get(k,()) for k in [gid,*g.get('merged_sources',())]))
        ids=[i for i in g.get('auto_members',[]) if i in members and (from_batch is None or i in from_batch)]
        if not ids:continue
        reviewed=set(g.get('auto_reviewed',[]))
        photos[gid]=ids
        entries.append({'id':gid,'name':g['name'],'cover':ids[0],'count':len(ids),'reviewed':len(reviewed.intersection(ids)),
                        'under_review':bool(g.get('under_review')),'members':len(members),
                        'unconfirmed_in_set':len(members.intersection(g.get('auto_members',[]))-reviewed)})
    entries.sort(key=lambda e:(e['reviewed']==e['count'],e['name'].casefold(),e['id']))
    target=body.get('target')
    if target not in photos:target=entries[0]['id'] if entries else None
    total=sum(e['count'] for e in entries)
    if not target:return {'sets':[],'target':None,'photos':[],'total':0,'offset':0}
    ids=photos[target];group=groups[target];reviewed=set(group.get('auto_reviewed',[]))
    pending=set(group.get('auto_pending',[]));automatic=set(group.get('auto_members',[]))
    offset=max(0,min(int(body.get('offset',0)),len(ids)-1))//24*24
    examples=[i for i in group['members'] if i not in automatic][:4]
    return {'sets':entries,'target':target,'total':total,'offset':offset,'count':len(ids),
            'can_decline':len(ids)<=24 and len(ids)==len(group['members']) and can_decline(group,organizer.state()),
            'examples':[organizer.image(i) for i in examples],
            'photos':[dict(organizer.image(i),reviewed=i in reviewed,
                           removable=i in pending and group.get('library_id') not in live_memberships(organizer,i),
                           other_membership=bool(live_memberships(organizer,i)))
                      for i in ids[offset:offset+24]]}
