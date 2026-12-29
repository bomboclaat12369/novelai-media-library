"""Folder-first review over a saved inventory. No automatic scans or file moves."""
from __future__ import annotations
import base64, copy, hashlib, io, json, re, runpy, sqlite3, threading, time, uuid
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode
from types import SimpleNamespace
import numpy as np
from PIL import Image
import same_photo
import tracking
import video_matches
import video_outfits
import download_posts
import library_discards
import organizer_auto_sets
from likely_shoots import (FOCUSED_SCORE, FRAGMENT_SCORE, appearance_scores, review_score,
                           review_similarities, single_view_adjustments, source_anchors)
import organizer_finish_shoot
import organizer_likely_sets
import post_filmstrip
import organizer_post_merge
import organizer_splits
import source_navigation
from match_history import MatchHistory
from bulk.sources import natural, original_name, original_order_key, original_sequence
from engine import load_image, sha256, stat_key, linked


@lru_cache(maxsize=4096)
def recovered_jpeg(path,stamp,digest):
    # Check only absent Library references, once per file version.
    with Image.open(path) as image:
        if not same_photo.single_jpeg_with_stale_index(image):return False
        image.load()
    return sha256(path)==digest and stat_key(path)==stamp


@lru_cache(maxsize=1)
def runtime_helpers():
    # The same runtime ships with both apps; share the actual saved-label rules.
    return runpy.run_path(str(Path(__file__).resolve().parents[1]/'runtime-src'/'companion-runtime.pyw'))


def title_case_label(value):
    return runtime_helpers()['title_case_label'](value)


def set_name_colors(name, colors=None):
    return runtime_helpers()['set_name_colors'](name,colors)


def library_set_date(group,field):
    value=runtime_helpers()['set_change_date'](group.get(field))
    return value.timestamp() if value is not None else 0


def set_transfer_receipts(group):
    return group.get('applied_at'), group.get('review_applied_at')


@lru_cache(maxsize=1024)
def keeper_digest(path, stamp):
    digest = sha256(path)
    if stat_key(path) != stamp:
        raise ValueError('The duplicate keeper changed while being read.')
    return digest


class OrganizerRevisionChanged(ValueError):
    pass


class Organizer:
    def __init__(self, engine, bulk):
        self.engine=engine;self.bulk=bulk;self.path=engine.state_dir/'organizer.sqlite3'
        self.lock=threading.RLock();self.cancel=threading.Event();self.thread=None
        self.job={'running':False,'phase':'Saved inventory ready','done':0,'total':0,'eta_seconds':None}
        self.library_placement=None
        self.main_category_snapshot=None
        self.match_preparation=None
        self.finish_shoots=organizer_finish_shoot.FinishShoots()
        self.likely_reviews={}
        self.intake_revision = 0
        self.intake_stamps = {}
        self.download_review_index = None
        self.bound=None;self.catalog={};self.posts={};self.order_cache={};self.vector_by_id={};self.quick={};self.photo_sizes={}
        self.encoder_type=None;self.recipe=None;self.scope='';self.revision=0;self.discarded=set();self.parked={}
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS scope_merges(target TEXT,source TEXT,PRIMARY KEY(target,source))')
            db.execute('CREATE TABLE IF NOT EXISTS split_fragments(scope TEXT,id TEXT,data TEXT,PRIMARY KEY(scope,id))')
            db.executescript('''CREATE TABLE IF NOT EXISTS state(scope TEXT PRIMARY KEY,data TEXT);
                CREATE TABLE IF NOT EXISTS category_catalog(scope TEXT PRIMARY KEY,data TEXT);
                CREATE TABLE IF NOT EXISTS sets(scope TEXT,id TEXT,data TEXT,PRIMARY KEY(scope,id));
                CREATE TABLE IF NOT EXISTS posts(scope TEXT,id TEXT,status TEXT,PRIMARY KEY(scope,id));
                CREATE TABLE IF NOT EXISTS rejected(scope TEXT,context TEXT,id TEXT,PRIMARY KEY(scope,context,id));
                CREATE TABLE IF NOT EXISTS discarded(hash TEXT PRIMARY KEY,batch TEXT,data TEXT);
                CREATE TABLE IF NOT EXISTS parked(scope TEXT,post TEXT,hash TEXT,PRIMARY KEY(scope,post,hash));''')
            db.execute('CREATE TABLE IF NOT EXISTS video_references(scope TEXT,sha TEXT,data TEXT,PRIMARY KEY(scope,sha))')
            db.execute('CREATE TABLE IF NOT EXISTS individual_imports(scope TEXT,sha TEXT,data TEXT,PRIMARY KEY(scope,sha))')
            library_discards.ensure_schema(db)
            tracking.journal().install(db,tracking.ORGANIZER)
            # Upgrade every saved collection's tags without touching membership,
            # timestamps, inventory, matching results, selections or progress.
            for scope,ident,raw in db.execute('SELECT scope,id,data FROM sets').fetchall():
                group=json.loads(raw);colors=set_name_colors(group.get('name',''),group.get('colors',[]))
                if colors!=group.get('colors',[]):
                    group['colors']=colors;db.execute('UPDATE sets SET data=? WHERE scope=? AND id=?',(json.dumps(group),scope,ident))

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=30)
        tracking.configure(db)
        try:
            with db:yield db
        finally:db.close()

    def bind(self, *, check_downloads=False, library_relinks=None):
        current=self.bulk.current or {};cat=current.get('source_catalog',{})
        base=(current.get('id'),len(cat),id(cat) if 'source_catalog' in current else None)
        intake=download_posts.database(self.engine.state_dir, current)
        if check_downloads or not self.bound or self.bound[:3] != base:
            receipt=download_posts.revision(intake)
            self.intake_revision=(receipt,self.engine.revision)
        if library_relinks is None:
            library_relinks=self.library_relinks if self.bound and self.bound[:3]==base else {}
        signature=tuple(sorted((mid,r['sha'],r['path'],r['stamp']) for mid,r in library_relinks.items()))
        key=(*base,self.intake_revision,signature)
        if self.bound==key:return
        if self.job['running'] and not self.job.get('analysis_id'):return
        if self.match_preparation:
            self.match_preparation.cancel.set()
            self.match_preparation=None
        self.likely_reviews.clear()
        self.download_review_index = None
        self.bound=key;self.catalog=dict(cat);self.posts={};self.order_cache={}
        self.discard_fallbacks={};self.retired_discards={}
        self.recovered_refs=set()
        self.library_relinks=library_relinks
        download_posts.current_library_paths(self.catalog,self.engine,intake.parent,library_relinks)
        download_posts.attach(self.catalog, intake, self.intake_stamps)
        download_posts.attach_versions(self.catalog, self.engine, intake.parent)
        self.keeper_aliases=download_posts.project_kept_versions(self.catalog,self.engine)
        switches=sorted((i,r['sha'],r['stamp']) for i,r in self.catalog.items() if r.get('retired_hashes'))
        self.image_revision=hashlib.sha256(repr(switches).encode()).hexdigest()[:16]
        self.intake_videos={item['path']:item for item in self.catalog.values() if item.get('media_type')=='video' and 'download_name' in item}
        self.video_receipts={}
        for video in self.intake_videos.values():
            digest=video['sha']
            self.video_receipts[digest]=[o for o in video['origins'] if o.get('receipt_sha256')==digest
                                         and o.get('matched_version_sha',digest)==digest]
            del self.catalog[video['id']]
        self.video_files={}
        alias=tracking.collection_alias(current)
        with self.db() as db:
            collection=tracking.journal().identity(db,'collection',alias,current.get('collection_id') if current.get('collection_roots')==current.get('config',{}).get('roots',[]) else None)
            # Keep existing scope keys and explicitly bind their stable identity.
            self.scope=tracking.journal().identity(db,'organizer_scope',collection,current.get('organizer_scope') or alias)
        self.collection_id=collection
        self.merge_scopes(current.get('source_scopes',[]))
        with self.db() as db:
            for digest,raw in db.execute('SELECT sha,data FROM video_references WHERE scope=?',(self.scope,)):
                record=json.loads(raw)
                self._attach_video_receipts(record)
                self.catalog[record['id']]=record
        cat=self.catalog
        for ident,item in cat.items():
            for sid,source in item.get('sources',{}).items():
                if source.get('kind')=='library':continue
                post=self.posts.setdefault(sid,{'id':sid,'label':source.get('label',sid),'kind':source.get('kind','folder'),'ids':[]})
                post['ids'].append(ident)
        self.held_by_post=download_posts.held_post_counts(intake,self.posts)
        self.source_profiles=download_posts.ordered_sources(intake,self.posts)
        download_posts.include_folder_sources(self.source_profiles,self.posts)
        self.batch_members,self.mixed_batch_members=download_posts.batch_post_members(self.posts,self.catalog)
        # Load only saved analysis. No source-image reads, comparisons or model downloads.
        self.load_vectors()
        self.load_dispositions()
        with self.engine.db() as db:
            sketches={r['sha']:r for r in db.execute('SELECT sha,sketch,w,h FROM cache WHERE sketch IS NOT NULL')}
        self.photo_sizes={}
        self.quick={}
        for ident,r in cat.items():
            cached=sketches.get(r['sha'])
            if cached is None:continue
            if cached['w'] and cached['h']:self.photo_sizes[ident]=(cached['w'],cached['h'])
            raw=cached['sketch']
            if raw and len(raw)==3072:
                a=np.frombuffer(raw,dtype=np.uint8).reshape(32,32,3).astype(np.float32)/255
                # Broad color/layout ordering only, never a duplicate or membership decision.
                v=np.concatenate([a.mean((0,1)),a.reshape(4,8,4,8,3).mean((1,3)).ravel()])
                self.quick[ident]=v/(np.linalg.norm(v)+1e-8)
        self.finish_shoots.prepare(self)

    def hashes(self,ident):
        return source_navigation.photo_hashes(self.catalog[ident])

    def load_dispositions(self):
        with self.db() as db:
            discarded={r[0] for r in db.execute('SELECT hash FROM discarded')}
            parked=list(db.execute('SELECT post,hash FROM parked WHERE scope=?',(self.scope,)))
        self.discarded={i for i in self.catalog if self.hashes(i)&discarded}
        self.parked={}
        for post,digest in parked:self.parked.setdefault(post,set()).add(digest)

    def post_ids(self,post,batch=0,include_existing=False):
        parked=self.parked.get(post,set())
        membership=self.mixed_batch_members if include_existing else self.batch_members
        by_batch=membership.get(post,{})
        allowed=set().union(*by_batch.values()) if batch==-1 else by_batch.get(batch,set()) if batch else None
        return [i for i in self.posts[post]['ids'] if (allowed is None or i in allowed) and i not in self.discarded and not self.hashes(i)&parked]

    def gallery_ids(self, group, batch=0, include_existing=False):
        photos={}
        for post in group['posts']:
            ids=self.post_ids(post,batch,include_existing)
            if len(ids)>1:
                ids=original_sequence(self.catalog,post,ids)
            for i in ids:
                item=self.catalog[i]
                if not item.get('quarantine_only') and item.get('media_type','image')=='image':
                    photos[i]=None
        return list(photos)

    def gallery_summary(self, group, assigned):
        photos=set()
        batches={}
        mixed={}
        for sid in group['posts']:
            live={i for i in self.post_ids(sid) if not self.catalog[i].get('quarantine_only')
                  and self.catalog[i].get('media_type','image')=='image'}
            photos.update(live)
            for membership,target in ((self.batch_members,batches),(self.mixed_batch_members,mixed)):
                for number,members in membership.get(sid,{}).items():
                    target.setdefault(number,set()).update(live & members)

        def counts(ids):
            return dict(count=len(ids),remaining=len(ids-assigned))

        incoming=set().union(*batches.values())
        return dict(id=group['id'],label=group['label'],source=group['source'],kind='source_gallery',
                    status='pending',post_ids=group['posts'],**counts(photos),
                    auto_count=len(incoming),auto_remaining=len(incoming-assigned),
                    batch_counts={n:counts(ids) for n,ids in batches.items() if ids},
                    mixed_batch_counts={n:counts(ids) for n,ids in mixed.items() if ids})

    def unsorted_ids(self):
        parked=set().union(*self.parked.values()) if self.parked else set()
        assigned={i for g in self.sets().values() for i in g['members']}
        return [i for i in self.catalog if i not in assigned and i not in self.discarded and not self.catalog[i].get('quarantine_only') and self.hashes(i)&parked]

    def is_mixed(self,post,evidence=None):
        # Keep the known dump excluded by default. Size alone does not prove a dump.
        if evidence is None:evidence=self.state().get('post_evidence',{})
        return evidence.get(post,post=='forum:smg:603571')

    def model(self):
        if self.encoder_type is None:
            self.encoder_type=runtime_helpers()['OutfitMatcher']
            self.recipe=self.encoder_type.MODEL_SHA+':'+self.encoder_type.SCENE_RECIPE
        return self.encoder_type

    def load_vectors(self):
        self.model();self.vector_by_id={}
        with self.bulk.db() as db:
            rows={sha:raw for sha,raw in db.execute('SELECT sha,data FROM vectors WHERE recipe=?',(self.recipe,))}
        for ident,item in self.catalog.items():
            raw=rows.get(item.get('analysis_sha',item['sha']))
            if not raw:continue
            v=np.frombuffer(raw,dtype=np.float32)
            if v.size!=2304 or not np.isfinite(v).all():continue
            v=v.reshape(3,768).copy();v/=np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-8)
            self.vector_by_id[ident]=(v*np.sqrt(np.array([.45,.35,.20],np.float32))[:,None]).ravel()
        self.vector_ids=sorted(self.vector_by_id)
        self.matrix=np.stack([self.vector_by_id[i] for i in self.vector_ids]) if self.vector_ids else np.zeros((0,2304),np.float32)
        self.order_cache={}

    def state(self,db=None):
        if db is None:
            with self.db() as connection:return self.state(connection)
        row=db.execute('SELECT data FROM state WHERE scope=?',(self.scope,)).fetchone()
        return json.loads(row[0]) if row else {'revision':0,'selection':[]}

    def put_state(self,db,state):
        db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(self.scope,json.dumps(state)))

    def sets(self,include_discarded=False,*,show_hidden_counts=False):
        current=self.bulk.current or {};result={}
        for sid,g in current.get('library_sets',{}).items():
            result['library:'+sid]={'id':'library:'+sid,'name':g['name'],'colors':g.get('colors') or [],'categories':g.get('categories') or [],'favorite':bool(g.get('favorite')),'in_purgatory':bool(g.get('in_purgatory')),'members':[], 'library_id':sid,'saved':False}
        for ident,item in self.catalog.items():
            if item.get('quarantine_only'):continue
            for sid in item.get('existing_sets',[]):
                if 'library:'+sid in result:result['library:'+sid]['members'].append(ident)
        with self.db() as db:
            for sid,raw in db.execute('SELECT id,data FROM sets WHERE scope=?',(self.scope,)):
                g=json.loads(raw)
                library_key='library:'+str(g.get('library_id') or '')
                if library_key!=sid and library_key in result:
                    result[sid]=result.pop(library_key)
                g.setdefault('colors',result.get(sid,{}).get('colors',[]))
                g.setdefault('categories',result.get(sid,{}).get('categories',[]))
                g.setdefault('favorite',bool(result.get(sid,{}).get('favorite')))
                g.setdefault('in_purgatory',bool(result.get(sid,{}).get('in_purgatory')))
                # Existing library members remain visible alongside locally reviewed additions.
                aliases=getattr(self,'keeper_aliases',{})
                removed={aliases.get(i,i) for i in g.get('removed_members',[])}
                members=(aliases.get(i,i) for i in result.get(sid,{}).get('members',[])+g['members'])
                g['members']=list(dict.fromkeys(i for i in members if i not in removed))
                g['saved']=True;result[sid]=g
        # A review flag may postdate Apply. An exact retired membership still
        # belongs to the deleted Set. Preserve the stored draft for Library Undo.
        for key,g in list(result.items()):
            retired=getattr(self,'retired_discards',{}).get(g.get('library_id'))
            if retired is None:continue
            members={self.catalog.get(i,{}).get('sha',i) for i in g['members']}
            complete=g.get('applied_at') and not g.get('applied_partial') and not g.get('purgatory_edited')
            exact=members and members==retired and not g.get('removed_members')
            if not g.get('saved') or (complete and (exact or (g.get('updated') or 0)<=g['applied_at'])):
                del result[key]
        for g in result.values():g['colors']=set_name_colors(g['name'],g.get('colors',[]))
        if not include_discarded:
            for g in result.values():
                if show_hidden_counts:
                    g['discarded_count']=sum(i in self.discarded for i in g['members'])
                g['members']=[i for i in g['members'] if i in self.catalog and i not in self.discarded]
        for g in result.values():
            # Sources and origins include confirmed duplicate-to-keeper provenance.
            # Derive this tag so removals and undone connections cannot leave a stale label.
            g['instagram']=any(self.has_instagram(self.catalog.get(i,{})) for i in g['members'])
        return result

    @staticmethod
    def has_instagram(item):
        sources=list(item.get('sources',{}).values())+item.get('origins',[])
        return any(s.get('kind')=='instagram' or str(s.get('key','')).startswith('instagram:') for s in sources)

    def switch_collection(self,body):
        with self.engine.lock,self.lock,self.bulk.lock:
            self.check_collection_idle(body,switching=True)
            ident=str(body.get('id',''))
            if ident not in {c['id'] for c in self.bulk.collections()}:
                raise ValueError('Choose an available saved collection.')
            self.activate_collection(ident)
            return self.summary()

    def activate_collection(self,ident,validate=None):
        if ident.startswith('girl:'):self.bulk.sections.activate(ident,validate)
        else:self.bulk.activate(ident,validate)
        self.bound=None
        if not self.job['running']:
            self.job={'running':False,'phase':'Saved inventory ready','done':0,'total':0,'eta_seconds':None}

    def open_source_post(self,body):
        with self.engine.lock,self.lock,self.bulk.lock:
            if body.get('job')!=(self.bulk.current or {}).get('id'):
                raise ValueError('The collection changed in another window. Reopen the post.')
            self.bind()
            return source_navigation.locate(self,body)

    def merge_scopes(self,sources):
        """Copy once; retain original rows and journal all adopted evidence."""
        with self.db() as db:
            for source in sources:
                if source==self.scope or db.execute('SELECT 1 FROM scope_merges WHERE target=? AND source=?',(self.scope,source)).fetchone():continue
                for table,columns in [('sets','id,data'),('posts','id,status'),('rejected','context,id'),('parked','post,hash'),('video_references','sha,data'),('individual_imports','sha,data'),('split_fragments','id,data')]:
                    for row in db.execute('SELECT '+columns+' FROM '+table+' WHERE scope=?',(source,)).fetchall():
                        if table=='sets':
                            old=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,row[0])).fetchone()
                            if old and old[0]!=row[1]:
                                g=json.loads(row[1]);g['id']='recovered:'+source+':'+row[0];row=(g['id'],json.dumps(g))
                        db.execute('INSERT OR IGNORE INTO '+table+' VALUES (?,?,?)',(self.scope,*row))
                other=db.execute('SELECT data FROM state WHERE scope=?',(source,)).fetchone()
                if other:
                    from character_collections import union
                    old=json.loads(other[0]);live=db.execute('SELECT data FROM state WHERE scope=?',(self.scope,)).fetchone()
                    state=json.loads(live[0]) if live else old
                    if live:
                        state['pins']=union(state.get('pins',[]),old.get('pins',[]))
                        state['post_evidence']={**old.get('post_evidence',{}),**state.get('post_evidence',{})}
                        state['duplicate_choices']={**old.get('duplicate_choices',{}),**state.get('duplicate_choices',{})}
                        # Keep independent unfinished drafts and resume states recoverable.
                        state.setdefault('previous_collections',{})[source]=old
                    self.put_state(db,state)
                db.execute('INSERT INTO scope_merges VALUES (?,?)',(self.scope,source))
                tracking.journal().observe(db,'organizer.scope_merge',self.scope+':'+source,{'source':source,'target':self.scope})

    def refresh_collections(self,body):
        with self.engine.lock,self.lock,self.bulk.lock:
            self.check_collection_idle(body)
            try:result=self.bulk.sections.sync()
            except ValueError as error:return {'connected':False,'connection_note':str(error)}
            # Adopt only a known character UUID, never an inherited display name.
            current=self.bulk.current or {}
            row=next((r for r in self.bulk.sections.rows() if self.bulk.sections.belongs(current,r)),None)
            if row:self.bulk.sections.activate(row['id']);self.bound=None
            elif not current:
                rows=self.bulk.sections.rows()
                if rows:self.bulk.sections.activate(rows[0]['id']);self.bound=None
            return result

    def background_analysis(self):
        return bool(self.job['running'] and self.job.get('analysis_id') and self.job['owner_scope']!=self.scope)

    def check_collection_idle(self,body,*,switching=False):
        blocked=self.job['running'] and not self.background_analysis()
        if switching and self.job.get('analysis_id'):blocked=False
        if self.engine.status['running'] or blocked or (self.bulk.current or {}).get('running'):
            raise ValueError('Finish or pause the current scan or analysis first.')
        if body.get('job')!=(self.bulk.current or {}).get('id'):
            raise ValueError('Collection changed in another window. Reload before continuing.')

    def collection_folders(self,body):
        with self.engine.lock,self.lock,self.bulk.lock:
            self.check_collection_idle(body)
            current=self.bulk.current or {}
            if not current.get('section_id'):raise ValueError('Choose a girl in Collection first.')
            from character_collections import union
            roots=union(current['config']['roots'],body.get('roots',[]))
            if not roots:raise ValueError('Add at least one folder.')
            # All previous roots remain attached; hashes and saved decisions are reused.
            previous=copy.deepcopy(current)
            result=self.bulk.start({**current['config'],'roots':roots,'limit':0},inventory_only=True,section=previous)
            self.bound=None
            return result

    def assign_collection(self,body):
        with self.engine.lock,self.lock,self.bulk.lock:
            self.check_collection_idle(body)
            current=self.bulk.current or {}
            if not current or current.get('section_id'):raise ValueError('Choose an unassigned folder collection first.')
            row=next((r for r in self.bulk.sections.rows() if r['id']==body.get('id')),None)
            if not row:raise ValueError('Choose a girl from the library.')
            owner=current.get('config',{}).get('character_id')
            if owner and owner!=row['character_id']:raise ValueError('This collection already belongs to a different girl.')
            current['config'].update(character_id=row['character_id'],library_instance=row['library_instance'],person=row['name'])
            self.bulk.persist();self.bulk.sections.activate(row['id']);self.bound=None
            return self.summary()

    def individual_imports(self,include_applied=False):
        # Saved hashes survive rescans and verified duplicate-to-keeper changes.
        by_hash={h:i for i,r in self.catalog.items() if not r.get('quarantine_only') and i not in self.discarded for h in self.hashes(i)}
        with self.db() as db:rows=db.execute('SELECT sha,data FROM individual_imports WHERE scope=? ORDER BY rowid',(self.scope,)).fetchall()
        result=[]
        for digest,raw in rows:
            row=json.loads(raw)
            if row.get('applied_at') and not include_applied:continue
            ident=next((by_hash[h] for h in [digest]+row.get('hashes',[]) if h in by_hash),None)
            result.append(dict(row,key=digest,id=ident))
        return result

    def import_catalog(self,body):
        with self.lock,self.bulk.lock:
            self.bind();self.check_collection_idle(body)
            owner=self.category_catalog().get('character_id') or str(body.get('character_id',''))
            library=self.engine.library.request('/api/library');characters=library.get('characters',[])
            if not owner and len(characters)==1:owner=characters[0]['id']
            if not owner:return {'choose_character':[{'id':c['id'],'name':c['name']} for c in characters]}
            instance=self.engine.library.request('/api/tracking/status')['instance']
            return self.main_category_catalog(library,owner,instance)

    def main_category_catalog(self, library, owner, instance):
        character=next((c for c in library.get('characters',[]) if c['id']==owner),None)
        if not character:raise ValueError('The saved character is not available in the connected library.')
        catalog={'character_id':owner,'library_instance':instance,'name':character['name'],
                 'categories':[c for c in character.get('categories',[]) if c.get('media_type','image')=='image']}
        self.main_category_snapshot=((owner,instance,library.get('revision')),catalog)
        return catalog

    def rapid_review_holds(self,owner):
        staged=self.engine.library.request('/api/rapid-review?'+urlencode({'character_id':owner}))['items']
        return {r['sha256'] for r in staged if r.get('character_id')==owner}

    def create_import_category(self,body):
        with self.lock,self.bulk.lock:
            catalog=self.import_catalog(body)
            if not catalog.get('character_id'):raise ValueError('Choose the destination girl first.')
            name=str(body.get('name','')).strip()
            if not name or len(name)>100:raise ValueError('Enter an image category name (up to 100 characters).')
            return self.engine.library.request('/api/categories',{'character_id':catalog['character_id'],'name':name,'media_type':'image'})

    def main_preset(self, body):
        if body.get('clear') is True:
            return None
        catalog=self.import_catalog(body)
        if not catalog.get('character_id') or catalog['character_id']!=body.get('character_id') or catalog['library_instance']!=body.get('library_instance'):
            raise ValueError('The destination changed. Open the Main shortcut setup again.')
        options=runtime_helpers()['LibraryStore'].organizer_options({'destination':'main','categories':body.get('categories')})
        names={c['id']:c['name'] for c in catalog['categories']}
        if any(c not in names for c in options['categories']):
            raise ValueError('Image categories changed. Open the Main shortcut setup again.')
        return {
            'character_id':catalog['character_id'], 'library_instance':catalog['library_instance'],
            'name':catalog['name'], 'categories':options['categories'],
            'category_names':[names[c] for c in options['categories']],
        }

    def main_preset_targets(self, body, state, existing):
        preset=state.get('main_preset')
        if not preset:
            raise ValueError('Set up the Main shortcut first.')
        if (self.bulk.current or {}).get('running'):
            raise ValueError('Finish the current inventory before queuing images.')
        owner=self.category_catalog().get('character_id') or preset['character_id']
        if owner!=preset['character_id'] or self.engine.library.request('/api/tracking/status')['instance']!=preset['library_instance']:
            raise ValueError('The destination changed. Edit the Main shortcut before queuing images.')
        ids=body.get('ids')
        following=body.get('following',[])
        if (not isinstance(ids,list) or not 0<len(ids)<=15000 or not isinstance(following,list) or len(following)>60
                or any(not isinstance(i,str) for i in ids+following)):
            raise ValueError('Choose valid images for the Main shortcut.')
        live=self.engine.library.catalog(owner)
        placement=(owner,preset['library_instance'],live)
        # The duplicate catalog includes the Library revision, but only category names
        # on individual media. Read the category list once per revision when needed.
        revision=live.get('revision')
        key=(owner,preset['library_instance'],revision)
        cached=self.main_category_snapshot
        categories=(cached[1] if revision is not None and cached and cached[0]==key else
                    self.main_category_catalog(self.engine.library.request('/api/library'),owner,preset['library_instance']))
        names={c['id']:c['name'] for c in categories['categories']}
        missing=[name for ident,name in zip(preset['categories'],preset['category_names']) if ident not in names]
        if missing:
            return [], {'queued':0,'repair':'Library removed '+', '.join('“'+name+'”' for name in missing)+'. Choose categories for the shortcut and try again.'}, placement

        # Existing individual decisions and held material require the full editor.
        excluded={r['id'] for r in existing}
        excluded.update(i for g in self.sets().values() if g.get('under_review') or g.get('in_purgatory') for i in g['members'])
        parked=set().union(*self.parked.values())
        held=[r for r in live['files'] if any(r.get(flag) for flag in
              ('in_review','in_purgatory','set_under_review','flagged_for_removal'))]
        held_hashes={r['sha'] for r in held}|self.rapid_review_holds(owner)
        excluded_hashes=parked|held_hashes
        held_ids={r['id'] for r in held}
        choices=state.get('duplicate_choices',{})

        def eligible(ident):
            item=self.catalog.get(ident)
            if (not item or ident in excluded or ident in self.discarded or item.get('quarantine_only')
                    or item.get('reference') or item.get('media_type','image')!='image'):
                return False
            hashes=self.hashes(ident)
            choice=choices.get(item['sha'],{})
            if hashes.intersection(excluded_hashes) or choice.get('target') in held_ids:
                return False
            try:
                return self.original_path(ident,body['job'],body['scope']).is_file()
            except (ValueError,OSError):
                return False

        selected=list(dict.fromkeys(ids))
        queued=[i for i in selected if eligible(i)]
        fresh=set(queued)
        next_id=next((i for i in following if i not in fresh and eligible(i)),None)
        if queued:
            preset['name']=categories['name']
            preset['category_names']=[names[ident] for ident in preset['categories']]
        return queued, {'queued':len(queued),'skipped':len(selected)-len(queued),'next_id':next_id}, placement

    def refresh_replacement_vectors(self):
        if (self.job['running'] or self.engine.status['running'] or (self.bulk.current or {}).get('running')
                or self.match_preparation or not self.vector_by_id):
            return
        missing=[i for i,r in self.catalog.items() if r.get('retired_hashes') and i not in self.vector_by_id
                 and i not in self.discarded and not r.get('quarantine_only') and r.get('media_type','image')=='image']
        if not missing:
            return
        key=(self.scope,self.image_revision)
        if key==getattr(self,'refreshed_replacements',None):
            return
        cache=Path(self.bulk.current.get('model_root') or self.engine.state_dir/'bulk-models')/'.outfit-search'
        if all((cache/name).is_file() for name in ('fashion-siglip.onnx','dinov2-base.onnx')):
            self.refreshed_replacements=key
            self.index(only=missing)

    def summary(self, *, placement=None):
        with self.lock,self.bulk.lock:
            self.bind(check_downloads=True);self.refresh_library_placement(force=True, snapshot=placement,recover=True)
            self.refresh_replacement_vectors()
            with self.db() as db:
                state=self.state(db)
                transfer=self._transfer_record(db)
            pending_receipt=bool(transfer and 'plan' in transfer and transfer.get('job')==self.bound[0]
                                 and transfer.get('revision')==state['revision'])
            state.pop('save_receipts',None);state['selection']=[i for i in state.get('selection',[]) if i in self.catalog and i not in self.discarded]
            sets=self.sets(show_hidden_counts=True);assigned={i for g in sets.values() for i in g['members']}
            reference=state.get('suggestion_reference')
            if reference not in self.catalog or reference in self.discarded or self.catalog[reference].get('quarantine_only'):state['suggestion_reference']='';reference=None
            with self.db() as db:statuses=dict(db.execute('SELECT id,status FROM posts WHERE scope=?',(self.scope,)))
            posts=[]
            for p in self.posts.values():
                visible=self.post_ids(p['id']);live=[i for i in visible if not self.catalog[i].get('quarantine_only')]
                batch_info={}
                for field,membership in (('batch_counts',self.batch_members),('mixed_batch_counts',self.mixed_batch_members)):
                    counts={}
                    for number,members in membership.get(p['id'],{}).items():
                        shown=members.intersection(live)
                        if shown:
                            counts[number]={'count':len(shown),'remaining':len(shown-assigned),'cover':min(shown)}
                    for number,held in self.held_by_post.get(p['id'],{}).items():
                        counts.setdefault(number,{'count':0,'remaining':0,'cover':None})['held']=len(held)
                    if counts:batch_info[field]=counts
                if batch_info:
                    batch_info['batches']=sorted(set().union(*batch_info.values()))
                posts.append({k:v for k,v in p.items() if k!='ids'}|batch_info|{'held':sum(map(len,self.held_by_post.get(p['id'],{}).values())),'count':len(visible),'remaining':sum(i not in assigned for i in live),'unresolved':len(visible)-len(live),'status':statuses.get(p['id'],'pending'),'mixed':self.is_mixed(p['id'],state.get('post_evidence',{})),'large':len(p['ids'])>=1000,'source_count':len(p['ids']),'cover':next(iter(live or visible),None)})
            galleries=[]
            for group in self.source_profiles.values():
                galleries.append(self.gallery_summary(group,assigned))
            posts.sort(key=lambda p:(p['status']!='pending',p['remaining']==0,natural(p['label'])))
            total=sum(not r.get('quarantine_only') and i not in self.discarded for i,r in self.catalog.items())
            stills=organizer_auto_sets.available_stills(self)
            return {'job':(self.bulk.current or {}).get('id'),'section_id':(self.bulk.current or {}).get('section_id'),'roots':(self.bulk.current or {}).get('config',{}).get('roots',[]),'inventory_running':bool((self.bulk.current or {}).get('running')),'scope':self.scope,'collections':self.bulk.collections(),'posts':posts,'source_galleries':galleries,'image_revision':self.image_revision,'sets':self.set_summaries(sets),
                'individuals':self.individual_imports(),'up_next':self.pinned_ids(state),'later_count':sum(p['status']=='deferred' for p in posts),
                'match_stills':len(stills),'match_analyzed':len(stills.intersection(self.vector_by_id)),
                'pending_receipt':pending_receipt,'match_remaining':len(organizer_auto_sets.remaining(self,sets)),
                'reference_image':self.image(reference)|{'analyzed':reference in self.vector_by_id} if reference else None,'category_catalog':self.category_catalog(),'state':state,'images':total,'unresolved':sum(bool(r.get('quarantine_only')) for i,r in self.catalog.items() if i not in self.discarded),'indexed':sum(i in self.vector_by_id for i,r in self.catalog.items() if not r.get('quarantine_only') and i not in self.discarded),
                'unassigned_count':sum(not r.get('quarantine_only') and i not in self.discarded and i not in assigned for i,r in self.catalog.items()),'unsorted_count':len(self.unsorted_ids()),'discarded_count':sum(not self.catalog[i].get('quarantine_only') for i in self.discarded),
                'progress':dict(self.job),'inventory_complete':bool((self.bulk.current or {}).get('inventory_complete') or (self.bulk.current or {}).get('complete'))}

    def set_summaries(self,sets):
        inventory=(self.bulk.current or {}).get('library_sets',{})
        live=(self.library_placement or {}).get('set_dates',{})
        rows=[]
        for group in sets.values():
            sid=group.get('library_id')
            dates=live.get(sid,inventory.get(sid,{}))
            created=library_set_date(dates,'created_at')
            updated=library_set_date(dates,'recent_updated_at') or library_set_date(dates,'updated_at') or created
            rows.append(dict(group,count=len(group['members']),display_created=group.get('created') or (created if not group['saved'] else None),
                            recent_updated=max(group.get('updated') or group.get('created') or 0,updated) or None))
        return rows

    def scores(self,seeds,*,outfit=False):
        vectors=[self.vector_by_id[i] for i in seeds if i in self.vector_by_id]
        if not vectors or not len(self.matrix):return {}
        # Evenly cover the reference pool, including its newest selected image.
        chosen=np.stack([vectors[n] for n in np.linspace(0,len(vectors)-1,min(12,len(vectors)),dtype=int)])
        values=appearance_scores(self.matrix,chosen,outfit).max(axis=1)
        return dict(zip(self.vector_ids,values.tolist()))

    def original_name(self,ident,source):
        return original_name(self.catalog[ident],source)

    original_order_key=staticmethod(original_order_key)

    def ordered(self,ids,mode,source=None):
        ids=list(ids);cache=(tuple(ids),mode,source)
        if cache in self.order_cache:return self.order_cache[cache]
        if mode=='original':
            return original_sequence(self.catalog,source,ids)
        base=sorted(ids,key=lambda i:(self.catalog[i].get('quarantine_only',False),natural(self.catalog[i]['path'])))
        if mode=='filename' or len(base)<3:return base
        # Preserve coarse source neighborhoods in very large mixed posts; each block
        # is bounded so a 5,000-image folder never stalls the UI with an N² sort.
        result=[]
        for start in range(0,len(base),240):
            left=base[start:start+240];ordered=[left.pop(0)]
            while left:
                prior=ordered[-1]
                def distance(i):
                    if prior in self.vector_by_id and i in self.vector_by_id:return 2+float(self.vector_by_id[prior]@self.vector_by_id[i])
                    if prior in self.quick and i in self.quick:return float(self.quick[prior]@self.quick[i])
                    return -1
                best=max(range(len(left)),key=lambda j:distance(left[j]));ordered.append(left.pop(best))
            result.extend(ordered)
        self.order_cache[cache]=result
        if len(self.order_cache)>100:self.order_cache.pop(next(iter(self.order_cache)))
        return result

    def recover_library_jpegs(self,owner,catalog):
        # Legacy scans omitted some stills. Restore only verified references in
        # memory, leaving saved inventories, drafts and decisions intact.
        groups=self.bulk.current.get('library_sets',{})
        if not groups:return
        previous=self.recovered_refs
        for key in previous:self.catalog.pop(key,None)
        self.recovered_refs=set()
        known={item.get('sha') for item in self.catalog.values()}
        for row in catalog['files']:
            digest=row.get('sha')
            if not digest or digest in known or digest in self.catalog or row.get('character_id')!=owner:continue
            memberships=[sid for sid in row.get('set_ids',[]) if sid in groups]
            if not memberships or not row.get('path') or not row.get('id'):continue
            path=Path(row['path'])
            if path.suffix.lower() not in ('.jpeg','.jpg','.jpe'):continue
            try:
                if linked(path) or not path.is_file():continue
                stamp=stat_key(path)
                if not recovered_jpeg(path,stamp,digest):continue
            except (OSError,ValueError,SyntaxError,Image.DecompressionBombError):
                continue
            source={'key':'library:'+row['id'],'kind':'library','label':'Media library','path':str(path),'quarantine':False}
            self.catalog[digest]={'id':digest,'path':str(path),'stamp':stamp,'sha':digest,'sources':{source['key']:source},
                                  'origins':[source],'copies':[],'reference':True,'existing_sets':memberships}
            self.recovered_refs.add(digest)
        if self.recovered_refs!=previous:
            self.load_dispositions()

    def refresh_library_placement(self,force=False,*,snapshot=None,include_rapid=False,include_set_names=False,recover=False):
        # Live metadata also covers inventories saved before placement badges existed.
        # Cache across the many image() calls in one page/suggestions response.
        config=(self.bulk.current or {}).get('config',{})
        key=(self.scope,config.get('character_id'),config.get('library_instance'))
        cached=self.library_placement
        prior=cached if cached and cached['key']==key else {}
        now=time.monotonic()
        if (not force and prior and now-prior['at']<5
                and (not include_rapid or now-prior.get('rapid_checked_at',0)<5)
                and (not include_set_names or 'reserved_name_version' in prior)):return
        owner=config.get('character_id') or self.category_catalog().get('character_id')
        if prior.get('owner')!=owner:prior={}
        rapid=prior.get('rapid_held_hashes',set())
        result={'key':key,'owner':owner,'at':now,'main':None,'review':None,'purgatory':None,
                'set_dates':prior.get('set_dates',{}),'rapid_held_hashes':rapid,'held_hashes':rapid,
                'rapid_checked_at':now if include_rapid else prior.get('rapid_checked_at',0)}
        self.library_placement=result
        if not owner:return
        try:
            expected=config.get('library_instance')
            # Sections store tracking's instance ID, not the catalog's store ID.
            if snapshot and snapshot[0]==owner:
                _,instance,catalog=snapshot
                if expected and instance!=expected:return
            else:
                # Recovery needs paths for relinking and restoring JPEGs.
                catalog=(self.engine.library.catalog(owner) if recover else
                         self.engine.library.catalog(owner, placement_only=True))
                instance=(self.engine.library.request('/api/tracking/status')['instance'] if expected or include_rapid else
                          prior.get('instance') if prior.get('library_id')==catalog.get('library_id') else None)
                if expected and instance!=expected:return
            if include_rapid:
                try:
                    rapid=self.rapid_review_holds(owner)
                    result['rapid_held_hashes']=rapid
                    result['rapid_verified']=True
                except (ValueError,OSError,KeyError,TypeError):
                    # Keep the latest observed holds for this Library and girl.
                    pass
            main={};review=set();purgatory=set();held=set();set_ids_by_sha={};held_sets=set();set_names={};digests_by_id={}
            live_members={}
            for group in catalog.get('sets',[]):
                if group.get('name'):set_names[group['id']]=group['name']
                for media_id in group.get('media_ids',[]):
                    live_members.setdefault(media_id,set()).add(group['id'])
            for row in catalog['files']:
                if row.get('character_id',owner)!=owner:continue
                digest=row.get('sha')
                if not digest:continue
                if row.get('id'):digests_by_id[row['id']]=digest
                visible=bool(row.get('in_all',True)) and not row.get('in_review') and not row.get('in_purgatory')
                main[digest]=main.get(digest,False) or bool(visible)
                if row.get('in_review'):review.add(digest)
                if row.get('in_purgatory'):purgatory.add(digest)
                if row.get('flagged_for_removal') or row.get('in_review') or row.get('in_purgatory') or row.get('set_under_review'):held.add(digest)
                if row.get('set_under_review'):held_sets.add(digest)
                set_names.update(zip(row.get('set_ids',[]),row.get('sets',[])))
                current_sets=set(row.get('set_ids',[]))|live_members.get(row.get('id'),set())
                if current_sets:set_ids_by_sha.setdefault(digest,set()).update(current_sets)
            result.update(main=main,review=review,purgatory=purgatory,held_hashes=held|rapid,set_ids_by_sha=set_ids_by_sha,
                          stable_library_id=catalog.get('stable_library_id'),catalog_revision=catalog.get('revision'),
                          held_set_hashes=held_sets,set_names=set_names,digests_by_id=digests_by_id,
                          library_id=catalog.get('library_id'),instance=instance)
            if 'set_dates' in catalog:result['set_dates']=catalog['set_dates']
            if recover and expected and config.get('character_id')==owner:
                links=download_posts.library_relinks(self.bulk.current.get('source_catalog',{}),catalog['files'],owner)
                if links or self.library_relinks:
                    self.bind(library_relinks=links)
                    self.library_placement=result
                self.recover_library_jpegs(owner,catalog)
            if recover and (expected or self.category_catalog().get('character_id')==owner):
                library_discards.sync(self,owner,catalog)
            name_version=(owner,catalog.get('library_id'),catalog.get('revision'))
            if prior.get('reserved_name_version')==name_version and name_version[2] is not None:
                result.update(reserved_set_names=prior['reserved_set_names'],reserved_name_version=name_version)
            elif include_set_names:
                reserved=organizer_likely_sets.extra_library_names(self.engine.library,owner,catalog,set_names)
                result.update(reserved_set_names=reserved,reserved_name_version=name_version)
        except (ValueError,OSError,KeyError,TypeError):
            # Disconnected or changed library is unknown, never "not in Main".
            pass
        finally:
            # A slow lookup must not consume the cache lifetime before returning.
            result['at']=time.monotonic()
            if include_rapid:result['rapid_checked_at']=result['at']

    def image(self,ident,*,refresh_placement=True):
        if refresh_placement:self.refresh_library_placement()
        r=self.catalog[ident];placement=self.library_placement or {}
        main=placement.get('main') if placement.get('key',(None,))[0]==self.scope else None
        present=None if main is None else r.get('sha') in main
        in_main=None if main is None else main.get(r.get('sha'),False)
        in_review=None if main is None else r.get('sha') in self.library_placement['review']
        in_purgatory=None if main is None else r.get('sha') in self.library_placement['purgatory']
        return {'id':ident,'dimensions':self.photo_sizes.get(ident),'library_present':present,'in_main':in_main,'in_review':in_review,'in_purgatory':in_purgatory,'name':re.split(r'[\\/]',r['path'])[-1],'path':r['path'],'media_type':r.get('media_type','image'),'frame_seconds':r.get('frame_seconds'),'quarantined':bool(r.get('quarantine_only')),
                'sources':list(r.get('sources',{})),'origins':r.get('origins',[]),'reference':bool(r.get('reference')),'discarded':ident in self.discarded}

    def check_selection_scope(self,job,scope):
        if not job or not self.bound or job!=(self.bulk.current or {}).get('id') or job!=self.bound[0] or scope!=self.scope:
            raise ValueError('The active collection changed. Reopen this Workbench collection to continue.')

    def selection_images(self,body):
        with self.lock,self.bulk.lock:
            self.check_selection_scope(body.get('job'),body.get('scope'))
            ids=body.get('ids')
            if not isinstance(ids,list) or len(ids)>60 or any(not isinstance(i,str) for i in ids):
                raise ValueError('Choose up to 60 selected photos per page.')
            posts=body.get('source_posts',{})
            if not isinstance(posts,dict) or len(posts)>60 or any(not isinstance(post,str) for post in posts.values()):
                raise ValueError('Choose recorded source posts for the selected photos.')
            images=[]
            for ident in dict.fromkeys(ids):
                if ident not in self.catalog or self.catalog[ident].get('quarantine_only') or ident in self.discarded:
                    continue
                post=posts.get(ident)
                if post not in self.catalog[ident].get('sources',{}):
                    post=None
                images.append(self.image(ident,refresh_placement=False)|{'display_name':self.original_name(ident,post)})
            return {'images':images}

    def pinned_ids(self,state=None):
        """Resolve saved hashes through verified keeper/copy provenance after rescans."""
        pins=(state if state is not None else self.state()).get('pins',[])
        by_hash={}
        for ident,item in self.catalog.items():
            if item.get('quarantine_only') or ident in self.discarded:continue
            for digest in self.hashes(ident):by_hash[digest]=ident
        result=[]
        for pin in pins:
            ident=next((by_hash[h] for h in pin['hashes'] if h in by_hash),None)
            if ident and ident not in result:result.append(ident)
        return result

    def assigned_photos(self, groups):
        self.refresh_library_placement()
        placement = self.library_placement or {}
        held = placement.get('held_set_hashes', ())
        assigned = {i for i, photo in self.catalog.items()
                    if photo['sha'] in held or organizer_auto_sets.live_memberships(self, i)}
        for group in groups.values():
            sid=group.get('library_id')
            # Current Library memberships are already in assigned. Include local
            # drafts and pending additions to linked Sets as well.
            assigned.update(i for i in group['members'] if i in self.catalog
                            and (not sid or sid not in self.catalog[i].get('existing_sets', ())))
        return assigned

    def page(self,kind,ident,offset=0,order='similar',remember=True,focus_id=None,expected_job=None,hide_assigned=False,reveal_focus=False,batch=0,include_existing=False):
        with self.lock,self.bulk.lock:
            self.bind()
            if expected_job is not None and expected_job!=self.bound[0]:
                raise ValueError('The collection changed in another window. Reopen the post.')
            if kind=='post':
                group=self.posts.get(ident)
                ids=self.post_ids(ident,batch,include_existing) if group else []
            elif kind=='set':
                group=self.sets().get(ident);ids=group.get('members',[]) if group else []
            elif kind=='source_gallery':
                group=self.source_profiles.get(ident)
                ids=self.gallery_ids(group,batch,include_existing) if group else []
            elif kind=='unsorted':group={'label':'Unsorted'};ids=self.unsorted_ids()
            elif kind=='unmatched':group={'label':'Unmatched photos'};ids=organizer_auto_sets.remaining(self)
            elif kind=='up_next':group={'label':'★ Up next'};ids=self.pinned_ids()
            elif kind=='imports':group={'label':'Individual import queue'};ids=list(dict.fromkeys(r['id'] for r in self.individual_imports() if r['id']))
            elif kind=='all_images':group={'label':'All available images'};ids=[i for i,r in self.catalog.items() if not r.get('quarantine_only') and i not in self.discarded and r.get('media_type','image')=='image']
            elif kind=='discarded':group={'label':'Discarded · recoverable'};ids=[i for i in self.discarded if not self.catalog[i].get('quarantine_only')]
            else:raise ValueError('Invalid collection.')
            if not group:raise ValueError('Choose an available post or set.')
            ids=[i for i in ids if i in self.catalog]
            source=ident if kind=='post' else None
            if kind!='source_gallery' or order!='original':
                ids=self.ordered(ids,order,source)
            sets=self.sets()
            hidden=0
            revealed_focus=False
            positions={}
            if hide_assigned and kind in ('post','source_gallery','all_images','unmatched','unsorted','up_next'):
                assigned=self.assigned_photos(sets)
                if source:
                    positions={i:n for n,i in enumerate(self.ordered(self.posts[source]['ids'],'original',source),1)}
                revealed_focus=bool(reveal_focus and source and focus_id in assigned and focus_id in ids)
                if revealed_focus:
                    assigned.remove(focus_id)
                visible=[i for i in ids if i not in assigned]
                hidden=len(ids)-len(visible)
                if focus_id in ids and focus_id in assigned:
                    at=ids.index(focus_id)
                    focus_id=next((i for i in ids[at:] if i not in assigned),
                                  next((i for i in reversed(ids[:at]) if i not in assigned),None))
                ids=visible
            elif ids:
                # assigned_photos already refreshed placement on the filtered path.
                self.refresh_library_placement()
            focus_id=focus_id if focus_id in ids else None
            if focus_id is not None:offset=ids.index(focus_id)
            offset=max(0,min(int(offset),max(0,len(ids)-1)))//60*60
            if remember:
                with self.db() as db:
                    db.execute('BEGIN IMMEDIATE')
                    state=self.state(db);state.update(view={'kind':kind,'id':ident,'offset':offset,'order':order})
                    self.put_state(db,state)
            labels={}
            for g in sets.values():
                for i in g['members']:labels.setdefault(i,[]).append(g['name'])
            held = {}
            if kind=='post' and offset==0:
                for number,photos in self.held_by_post.get(ident,{}).items():
                    if batch in (0,-1) or number==batch:
                        held.update(photos)
            return {'held_photos':sorted(held.items(),key=lambda row:row[1]),'label':group.get('label',group.get('name')),'total':len(ids),'offset':offset,'ids':ids,'focus_id':focus_id,'hidden_assigned':hidden,'revealed_focus':revealed_focus,
                    'images':[self.image(i,refresh_placement=False)|{'display_name':self.original_name(i,source),'source_position':positions.get(i),'post_position':((self.catalog[i].get('sources',{}).get(source,{}).get('position') or [None])[0] if held else None),'sets':labels.get(i,[])} for i in ids[offset:offset+60]],'job':self.bound[0]}

    def manual_search(self,body):
        with self.lock,self.bulk.lock:
            self.bind();self.check_collection_idle(body)
            origin=body.get('match_origin','all')
            kind=body.get('kind','sets')
            allowed=None
            if origin!='all':
                with self.db() as db:history=MatchHistory(self,db)
                groups=self.sets()
                allowed=history.matching(self,groups,kind,origin)
            if body.get('source','library')=='library':
                info=self.import_catalog(body)
                if not info.get('character_id'):return info
                catalog=self.engine.library.catalog(info['character_id'])
                self.search_library_catalog={'owner':info['character_id'],'catalog':catalog,'files':{r['id']:r for r in catalog['files']},'at':time.monotonic()}
                extra={}
                if allowed is not None:
                    if kind=='sets':
                        extra['media_ids']=[groups[i]['library_id'] for i in allowed if groups[i].get('library_id')]
                    else:
                        hashes=set(history.suggested if origin=='approved' else history.placements)
                        for i in allowed:hashes.update(self.hashes(i))
                        extra['media_ids']=[r['id'] for r in catalog['files'] if r.get('sha') in hashes]
                if body.get('duplicate_source'):
                    ident=self.valid_ids([body['duplicate_source']])[0];digest=self.catalog[ident]['sha'];candidates=set()
                    live={r['sha']:r['id'] for r in catalog['files']}
                    with self.engine.db() as db:
                        for a,b in db.execute('SELECT a.sha,b.sha FROM pairs p JOIN files a ON a.id=p.a JOIN files b ON b.id=p.b WHERE p.decision IS NULL AND a.moved=0 AND b.moved=0 AND (a.sha=? OR b.sha=?)',(digest,digest)):
                            other=b if a==digest else a
                            if other in live:candidates.add(live[other])
                    if 'media_ids' in extra:candidates.intersection_update(extra['media_ids'])
                    extra={'media_ids':sorted(candidates)}
                result=self.engine.library.request('/api/sets/manual-search',{**body,**extra,'character_id':info['character_id']})
                expected=(self.bulk.current or {}).get('config',{}).get('library_instance')
                if expected and expected!=result['library_instance']:raise ValueError('A different library is connected.')
                return result
            kind=body.get('kind','sets');terms=str(body.get('query','')).casefold().split();category=body.get('category','');placement=body.get('placement','all');sets=self.sets();rows=[]
            categories=self.category_catalog().get('categories',[]);names={c['id']:c['name'] for c in categories};labels={}
            for g in sets.values():
                for ident in g['members']:labels.setdefault(ident,[]).append(g)
            source=sets.values() if kind=='sets' else (self.image(i) for i,v in self.catalog.items() if not v.get('quarantine_only') and i not in self.discarded and v.get('media_type','image')=='image')
            for row in source:
                if allowed is not None and row['id'] not in allowed:continue
                groups=labels.get(row['id'],[]);cats=row.get('categories',[]) if kind=='sets' else list({c for g in groups for c in g.get('categories',[])})
                held=bool(row.get('in_purgatory')) if kind=='sets' else any(g.get('in_purgatory') for g in groups)
                under_review=bool(row.get('under_review')) if kind=='sets' else any(g.get('under_review') for g in groups)
                if placement=='under_review' and not under_review or placement=='main' and (held or under_review) or placement=='purgatory' and (not held or under_review) or placement=='unassigned' and (kind=='sets' or groups):continue
                if category and (bool(cats) if category=='__none' else category not in cats):continue
                text=' '.join([row['name'],row.get('path',''),*row.get('colors',[]),*[names.get(c,'') for c in cats],*[g['name'] for g in groups]]).casefold()
                if not all(t in text for t in terms):continue
                rows.append({'id':row['id'],'name':row['name'],'count':len(row['members']) if kind=='sets' else 1,'cover':next(iter(row['members']),None) if kind=='sets' else row['id'],'sets':[{'id':g['id'],'name':g['name']} for g in groups],'in_purgatory':held,'placement':'Sets under review' if under_review else 'Set Purgatory' if held else 'Saved inventory'})
            rows.sort(key=lambda x:(x['name'].casefold(),x['id']));offset=max(0,int(body.get('offset',0)))
            return {'rows':rows[offset:offset+60],'total':len(rows),'offset':offset,'categories':categories}

    def attach_library(self,body):
        with self.lock,self.bulk.lock:
            self.bind();self.check_collection_idle(body);info=self.import_catalog(body);owner=info.get('character_id')
            if not owner:raise ValueError('Choose a girl first.')
            if body.get('library_instance')!=info['library_instance']:raise ValueError('Library changed. Search again.')
            library=self.engine.library.request('/api/library');catalog=self.engine.library.catalog(owner)
            groups={g['id']:g for g in library.get('sets',[]) if g.get('character_id')==owner and g.get('kind','set')=='set'}
            target=groups.get(body.get('set_id'));ids=target.get('media_ids',[]) if target else body.get('media_ids',[])
            if body.get('set_id') and not target:raise ValueError('Set changed. Search again.')
            files={m['id']:m for m in catalog['files']};ids=[i for i in ids if i in files] if target else ids
            if not isinstance(ids,list) or any(i not in files for i in ids):raise ValueError('Images changed. Search again.')
            current=self.bulk.current;attached=[]
            for mid in ids:
                row=files[mid];path=Path(row['path'])
                if linked(path) or not path.is_file() or sha256(path)!=row['sha']:raise ValueError('Library original changed or is missing.')
                memberships=[sid for sid,g in groups.items() if mid in g.get('media_ids',[])]
                for sid in memberships:current.setdefault('library_sets',{})[sid]={k:groups[sid].get(k) for k in ('id','name','categories','colors','favorite','in_purgatory','created_at','updated_at','recent_updated_at')}
                ident=next((i for i,v in self.catalog.items() if v.get('sha')==row['sha']),row['sha'])
                old=copy.deepcopy(current.setdefault('source_catalog',{}).get(ident,{}));source={'key':'library:'+mid,'kind':'library','label':'Media library','path':str(path),'quarantine':False}
                if not old:old={'id':ident,'path':str(path),'stamp':stat_key(path),'sha':row['sha'],'sources':{source['key']:source},'origins':[source],'copies':[],'reference':True}
                old['existing_sets']=memberships;old.setdefault('sources',{})[source['key']]=source
                current['source_catalog'][ident]=old;attached.append(ident)
            if target:current.setdefault('library_sets',{})[target['id']]={k:target.get(k) for k in ('id','name','categories','colors','favorite','in_purgatory','created_at','updated_at','recent_updated_at')}
            current.setdefault('config',{})['library_instance']=info['library_instance']
            current['config']['character_id']=owner
            self.bulk.persist();self.bound=None;self.bind()
            state=self.state();state['revision']=state.get('revision',0)+1
            with self.db() as db:self.put_state(db,state)
            return {'ids':attached,'target':next((g['id'] for g in self.sets().values() if target and g.get('library_id')==target['id']),None)}

    def library_image_path(self,owner,ident,size=0):
        cached=getattr(self,'search_library_catalog',{})
        catalog=cached['catalog'] if size and cached.get('owner')==owner and time.monotonic()-cached['at']<120 else self.engine.library.catalog(owner)
        row=cached['files'].get(ident) if size and catalog is cached.get('catalog') else next((r for r in catalog['files'] if r['id']==ident),None)
        if not row:raise ValueError('Library image unavailable.')
        path=Path(row['path'])
        target=self.engine.state_dir/'search-thumbnails'/(row['sha']+'.jpg')
        if size and target.is_file():return target
        if linked(path) or not path.is_file() or sha256(path)!=row['sha']:raise ValueError('Library original changed or is unavailable.')
        if size:
            if not target.is_file():
                target.parent.mkdir(exist_ok=True)
                with runtime_helpers()['Image'].open(path) as image:
                    image.thumbnail((600,600));buffer=io.BytesIO();image.convert('RGB').save(buffer,format='JPEG',quality=88)
                temp=target.with_suffix('.'+uuid.uuid4().hex+'.tmp');temp.write_bytes(buffer.getvalue());temp.replace(target)
            return target
        return path

    def comparison_source(self,body):
        with self.lock,self.bulk.lock:
            self.bind();self.check_collection_idle(body);ident=self.valid_ids([body.get('id')])[0];path=self.original_path(ident)
            with runtime_helpers()['Image'].open(path) as image:width,height=image.size
            return {'name':path.name,'width':width,'height':height,'bytes':path.stat().st_size,'sha':self.catalog[ident]['sha']}

    def duplicate_choice(self,body):
        with self.lock,self.bulk.lock:
            self.bind();self.check_collection_idle(body);state=self.state()
            if body.get('revision')!=state.get('revision',0):raise ValueError('Import choices changed. Refresh before saving.')
            ident=self.valid_ids([body.get('id')])[0];source=self.catalog[ident]
            if source.get('media_type','image')!='image':raise ValueError('Choose a still image.')
            action=body.get('action');choices=state.setdefault('duplicate_choices',{})
            if action=='separate':choice={'action':'separate','source_sha':source['sha'],'at':time.time()}
            elif action in ('keep','replace'):
                info=self.import_catalog(body);owner=info.get('character_id');catalog=self.engine.library.catalog(owner)
                target=next((r for r in catalog['files'] if r['id']==body.get('target')),None)
                if not target or target['character_id']!=owner or body.get('target_sha')!=target['sha'] or body.get('library_instance')!=info['library_instance']:raise ValueError('Comparison changed. Search and compare again.')
                if target['sha']==source['sha']:raise ValueError('This is an exact match; the import automatically reuses it.')
                self.original_path(ident);self.library_image_path(owner,target['id'])
                choice={'action':action,'source_sha':source['sha'],'target':target['id'],'target_sha':target['sha'],'target_name':target['name'],'library_id':catalog['library_id'],'library_instance':info['library_instance'],'operation':uuid.uuid4().hex,'at':time.time()}
            else:raise ValueError('Choose Keep, Replace or Import separately.')
            choices[source['sha']]=choice;state['revision']=state.get('revision',0)+1
            with self.db() as db:self.put_state(db,state)
            return {'choice':choice}

    def related(self,body,*,review=False,group_window=None,shoots=False,group_pool=None,skip_focused=()):
        with self.lock,self.bulk.lock:
            self.bind()
            if 'scope' in body:self.check_selection_scope(body.get('job'),body['scope'])
            selection=self.valid_ids(body.get('ids',[]));allsets=self.sets()
            selected_ids=set(selection)
            members=allsets.get(str(body.get('target','')),{}).get('members',[])
            seeds=list(dict.fromkeys([i for i in members if i not in selected_ids]+selection))
            reference=body.get('suggestion_reference') or ''
            if reference:self.valid_ids([reference])
            evidence_ids=[reference] if reference else seeds
            context=self.context_key(body,evidence_ids)
            if not evidence_ids:return {'images':[],'posts':[],'sets':[],'total':0}
            evidence=self.state().get('post_evidence',{})
            outfit=body.get('suggestion_mode')=='outfit'
            focus=review and not outfit
            group_review=focus and len(evidence_ids)>1
            checks=set()
            if group_review:
                visual,strength=review_similarities(self.matrix,self.vector_ids,self.vector_by_id,evidence_ids,
                                                    checks=checks)
                index=self.finish_shoots.source.result()
                anchors=source_anchors(index,self.catalog,evidence_ids)
            else:
                visual=self.scores(evidence_ids,outfit=True) if outfit else self.scores(evidence_ids)
            adjustments = {}
            if not outfit and len(evidence_ids)==1:
                adjustments = single_view_adjustments(self.matrix,self.vector_ids,evidence_ids[0],visual)
            selected=set(seeds)|set(evidence_ids);sources={s for i in evidence_ids for s in self.catalog[i]['sources'] if s in self.posts and not self.is_mixed(s,evidence)}
            with self.db() as db:
                rejected={r[0] for r in db.execute('SELECT id FROM rejected WHERE scope=? AND context=?',(self.scope,context))}
                held=organizer_finish_shoot.blocked_hashes(allsets.get(str(body.get('target',''))),
                                                          organizer_finish_shoot.dispositions(db,self.scope))
                if review and body.get('target'):
                    held.update(row[0] for row in db.execute('SELECT id FROM rejected WHERE scope=? AND context=?',
                        (self.scope,organizer_auto_sets.REVIEWED_ADDITIONS+body['target'])))
            ranked=[]
            assigned=self.assigned_photos(allsets) if body.get('unassigned_only') is True else set()
            for ident,item in self.catalog.items():
                if ident in selected or ident in rejected or ident in self.discarded or ident in assigned or item.get('quarantine_only') or (held and self.hashes(ident)&held):continue
                shared=set() if outfit else sources & item['sources'].keys();v=visual.get(ident,0)
                if not shared and v<.60:continue
                if group_review:
                    score=review_score(strength.get(ident),shared,ident,index,anchors)
                elif focus and sources and item['sources']:
                    size=min((len(self.posts[s]['ids']) for s in shared),default=0)
                    score=v+(.19 if 0<size<=16 else .055 if 0<size<=80 else .012 if size else 0.)
                else:
                    source_score=sum(1/(max(1,len(self.posts[s]['ids']))**.5) for s in shared)
                    score=min(.35,.3*source_score)+v
                ranked.append((score,ident,'Shared source post'+(' · visually similar' if v>=.60 else '') if shared else ('Similar outfit' if outfit else 'Visually similar')))
            ranked.sort(key=lambda r:(-r[0],r[1]))
            target = {} if reference else allsets.get(str(body.get('target','')),{})
            hue = video_outfits.reference_hue(target,self.catalog,evidence_ids)
            # Rerank a bounded shortlist, keeping every original result reachable
            # and pagination stable. Never promote a below-threshold suggestion.
            if hue:
                head = [(score-.105,ident,reason+' · Different color')
                        if video_outfits.clash(hue,video_outfits.photo_hue(self.catalog[ident]))
                        else (score,ident,reason) for score,ident,reason in ranked[:90]]
                ranked[:90] = sorted(head,key=lambda r:(-r[0],r[1]))
            if adjustments:
                # Keep the original focused boundary, even after a hue warning.
                ranked.sort(key=lambda r:(focus and r[0]<.82, -r[0]-adjustments.get(r[1],0.), r[1]))
            counts={}
            if group_pool is not None:
                # Inspect a sibling's other views only if they passed this search's filters.
                group_pool.update(i for _,i,_ in ranked if i not in checks)
            if focus:
                # Only a presentation boundary. The wider list remains accessible.
                cutoff=FOCUSED_SCORE if group_review else .82
                strong=next((n for n,(score,_,_) in enumerate(ranked) if score<cutoff),len(ranked))
                counts=dict(strong=strong,available_total=len(ranked))
                if group_review and body.get('focused') and not body.get('offset'):
                    counts['fragment_candidates']=[i for score,i,_ in ranked[:min(strong,30)] if score>=FRAGMENT_SCORE and i not in checks]
                    # Internal comparison evidence only. Leave pagination and the first page untouched.
                    if group_window is not None:
                        group_window.update((i,score) for score,i,_ in ranked[:90] if i not in checks)
                if body.get('focused'):
                    ranked=ranked[:strong]
                    if skip_focused:
                        ranked=[r for r in ranked if r[1] not in skip_focused]
                        counts['strong']=len(ranked)
            # Keep strong individual matches together without expanding the
            # 30-photo threshold for Check all and two-way approval.
            page_size=90 if shoots and group_review and body.get('focused') else 30
            offset=min(max(0,int(body.get('offset',0))),max(0,(len(ranked)-1)//page_size*page_size));sets=[];labels={}
            if checks:
                counts['outfit_checks']=[i for _,i,_ in ranked[offset:offset+page_size] if i in checks]
            for g in allsets.values():
                members=set(g['members']);overlap=len(selected & members)
                for i in members:labels.setdefault(i,[]).append(g['name'])
                shared=0 if outfit else len(sources & {s for i in members if i in self.catalog for s in self.catalog[i]['sources']})
                v=max((visual.get(i,0) for i in members),default=0)
                tags=video_outfits.tagged_hues(g)
                if len(tags)==1 and video_outfits.clash(hue,next(iter(tags))):v_adjust=-.105
                else:v_adjust=0.
                if overlap or shared or v>=.60:
                    if adjustments and v>=.60:
                        v=max(visual[i]+adjustments[i] for i in members if i in adjustments)
                    sets.append({'id':g['id'],'name':g['name'],'count':len(members),'overlap':overlap,'score':overlap*10+bool(shared)+v+v_adjust,'library':bool(g.get('library_id')),'in_purgatory':bool(g.get('in_purgatory'))})
            sets.sort(key=lambda g:(-g['score'],g['name']))
            posts=[{'id':s,'label':self.posts[s]['label'],'count':len(self.posts[s]['ids']),'shared':sum(s in self.catalog[i]['sources'] for i in evidence_ids),'anchor_id':next(i for i in reversed(evidence_ids) if s in self.catalog[i]['sources'])} for s in sources]
            posts.sort(key=lambda p:(-p['shared'],p['count'],p['label']))
            return {'reference':self.image(reference)|{'analyzed':reference in self.vector_by_id} if reference else None,'context':context,'images':[self.image(i)|{'reason':reason,'sets':labels.get(i,[])} for _,i,reason in ranked[offset:offset+page_size]],'total':len(ranked),'offset':offset,'page_size':page_size,'sets':sets[:12],'posts':posts,**counts}

    def valid_ids(self,ids):
        if not isinstance(ids,list) or len(ids)>15000:raise ValueError('Invalid selection.')
        ids=list(dict.fromkeys(ids))
        if any(i not in self.catalog or self.catalog[i].get('quarantine_only') or i in self.discarded for i in ids):raise ValueError('Select surviving images only. Quarantine remains evidence only.')
        return ids

    def context_key(self,body,ids):
        target=body.get('target')
        if body.get('suggestion_reference'):return 'reference:'+hashlib.sha256(json.dumps([target,body['suggestion_reference']]).encode()).hexdigest()
        return str(target) if target else hashlib.sha256('\n'.join(sorted(ids)).encode()).hexdigest()

    @staticmethod
    def colors(value):
        # Same descriptor format and limits as the media library's Set details.
        if not isinstance(value,list) or len(value)>50 or any(not isinstance(v,str) or len(v)>150 for v in value):
            raise ValueError('Invalid Set colors (up to 50 descriptors, 150 characters each).')
        return list(dict.fromkeys(title_case_label(v) for v in value if v.strip()))

    @staticmethod
    def favorite(value):
        if not isinstance(value,bool):raise ValueError('Choose a valid Set favorite setting.')
        return value

    def category_catalog(self):
        with self.db() as db:row=db.execute('SELECT data FROM category_catalog WHERE scope=?',(self.scope,)).fetchone()
        return json.loads(row[0]) if row else {'character_id':(self.bulk.current or {}).get('config',{}).get('character_id',''),'categories':[]}

    def category_action(self,action,body):
        # Explicit metadata-only actions. No media scan or library writes.
        with self.lock,self.bulk.lock:
            self.bind()
            if body.get('job')!=self.bound[0]:raise ValueError('Inventory changed. Reopen the organizer.')
            catalog=self.category_catalog()
            if action=='load_categories':
                library=self.engine.library.request('/api/library')
                characters=library.get('characters',[])
                owner=catalog['character_id'] or str(body.get('character_id',''))
                if not owner and len(characters)==1:owner=characters[0]['id']
                if not owner:return {'choose_character':[{'id':c['id'],'name':c['name']} for c in characters]}
                character=next((c for c in characters if c['id']==owner),None)
                if not character:raise ValueError('The saved character is not available in this media library.')
                catalog['character_id']=owner
                by_id={c['id']:c for c in catalog['categories']}
                for c in character.get('set_categories',[]):by_id[c['id']]={'id':c['id'],'name':c['name'],'local':False}
                catalog['categories']=list(by_id.values())
            elif action=='create_category':
                name=str(body.get('name','')).strip()
                if not name or len(name)>150:raise ValueError('Enter a category name (up to 150 characters).')
                category=next((c for c in catalog['categories'] if c['name'].casefold()==name.casefold()),None)
                if not category:
                    category={'id':uuid.uuid4().hex,'name':name,'local':True}
                    catalog['categories'].append(category)
            else:raise ValueError('Invalid category action.')
            with self.db() as db:db.execute('INSERT OR REPLACE INTO category_catalog VALUES (?,?)',(self.scope,json.dumps(catalog)))
            return {'category_catalog':catalog,**({'category':category} if action=='create_category' else {})}

    def categories(self,value,previous=()):
        valid={c['id'] for c in self.category_catalog()['categories']}|set(previous)
        if not isinstance(value,list) or any(not isinstance(c,str) or c not in valid for c in value):
            raise ValueError('Choose available Set categories.')
        return list(dict.fromkeys(value))

    @staticmethod
    def session_preferences(value):
        if not isinstance(value,dict):raise ValueError('Invalid organizer preferences.')
        result={}
        choices={'tab':('posts','sets'),'sourceFilter':('all','instagram','twitter','forum','picazor','twpornstars','auto'),
            'filter':('pending','all','remaining','large','ignored','deferred','reviewed'),
            'postSort':('default','nameAsc','nameDesc','most','fewest','remaining'),
            'setFilter':('all','favorites','uncategorized','categorized','purgatory','under_review'),
            'setSort':('default','nameAsc','nameDesc','createdAsc','createdDesc','updatedDesc'),
            'order':('similar','original','filename')}
        for key,options in choices.items():
            if value.get(key) in options:result[key]=value[key]
        source=value.get('sourceFilter')
        if isinstance(source,str) and re.fullmatch(r'(?:batch|mixed):[1-9][0-9]{0,9}',source):
            result['sourceFilter']=source
        for key in ('search','sidebarSet'):
            if isinstance(value.get(key),str):result[key]=value[key][:500]
        for key in ('unassignedOnly','hideAssigned','highlight','relatedVisible'):
            if isinstance(value.get(key),bool):result[key]=value[key]
        # The bookmark may carry unfinished inputs, never a review token,
        # pending action, discard list or approved membership.
        match=value.get('match')
        if isinstance(match,dict) and match.get('list') in ('matched','shoots','started','closest','broader','partial','filmstrip','batch','pairs'):
            if all(isinstance(match.get(k),str) and len(match[k])<=500 for k in ('key','stamp')):
                result['match']={'list':match['list'],'key':match['key'],'stamp':match['stamp'],
                                 'latest':match.get('latest') is True,'finished':match.get('finished') is True,
                                 'shootsDone':match.get('shootsDone') is True,'additionsDone':match.get('additionsDone') is True}
                drafts=match.get('shootDrafts')
                if isinstance(drafts,list):
                    for draft in drafts:
                        if not isinstance(draft,dict) or not all(
                                isinstance(draft.get(k),str) and len(draft[k])<=500 for k in ('key','target')):
                            continue
                        if not all(isinstance(draft.get(k),list) and len(draft[k])<=15000
                                   and all(isinstance(i,str) and 0<len(i)<=128 for i in draft[k])
                                   and len(set(draft[k]))==len(draft[k]) for k in ('group','members','picked')):
                            continue
                        clean={k:draft[k] for k in ('key','target','group','members','picked')}
                        if isinstance(draft.get('name'),str):clean['name']=draft['name'][:250]
                        if isinstance(draft.get('anchor'),str):clean['anchor']=draft['anchor'][:128]
                        result['match'].setdefault('shootDrafts',[]).append(clean)
                for key,maximum in [('visited',10000000000000),('offset',1000000)]:
                    number=match.get(key)
                    if type(number) is int and 0<=number<=maximum:result['match'][key]=number
        for key,maximum in [('limit',1000000),('columns',8),('sidebarWidth',5000),('sidebarOffset',1000000),('relatedOffset',1000000),('gridScroll',100000000),('navScroll',100000000),('suggestionsScroll',100000000),('savedAt',10000000000000)]:
            n=value.get(key)
            if isinstance(n,(int,float)) and 0<=n<=maximum:result[key]=int(n)
        view=value.get('view')
        if isinstance(view,dict) and view.get('kind') in ('post','source_gallery','set','unsorted','unmatched','discarded','up_next','imports','all_images') and isinstance(view.get('id'),str):
            n=view.get('offset',0)
            if isinstance(n,(int,float)) and 0<=n<=1000000:
                result['view']={'kind':view['kind'],'id':view['id'][:500],'offset':int(n)}
        return result

    def evaluation_set(self,proposal_id):
        return next((g for g in self.sets().values() if g.get('evaluation_source',{}).get('proposal')==proposal_id),None)

    def evaluation_detail(self,ident):
        with self.lock,self.bulk.lock:
            self.bind()
            result=self.bulk.detail(ident)
            group=self.evaluation_set(ident)
            result['folder_set']={'id':group['id'],'name':group['name'],'under_review':bool(group.get('under_review'))} if group else None
            result['organizer_revision']=self.state()['revision']
            return result

    def review_evaluation(self,body):
        with self.lock,self.bulk.lock:
            self.bind();self.check_collection_idle(body)
            proposal=next((g for g in self.bulk.current.get('proposals',[]) if g['id']==body.get('proposal')),None)
            if not proposal:raise ValueError('Reopen a current evaluation draft.')
            existing=self.evaluation_set(proposal['id'])
            if existing:
                if body.get('target')!=existing['id']:raise ValueError('This proposal already has a saved Set. Reopen it to see your decision.')
                result=self.mutate('set_review',{'job':body['job'],'revision':body['revision'],'target':existing['id'],'under_review':body.get('under_review')})
            else:
                if body.get('target') or body.get('under_review') is not True:raise ValueError('Reopen this draft before saving.')
                ids=self.valid_ids(body.get('ids',[]))
                if len(ids)<2 or not set(ids)<=set(proposal['members']):raise ValueError('Choose at least two photos from this proposal.')
                if body.get('categories') and not set(body['categories'])<={c['id'] for c in self.category_catalog().get('categories',[])}:
                    self.category_action('load_categories',{'job':body['job']})
                fields={k:body[k] for k in ('job','revision','ids','name','colors','categories','notes','membership_confirmation') if k in body}
                fields.update(hold_for_review=True,proposal=proposal['id'],favorite=False)
                result=self.mutate('save_evaluation',fields)
            if result.get('confirmation_required'):return result
            return self.evaluation_detail(proposal['id'])

    @tracking.journal().action("manual")
    def mutate(self,action,body,*,video_record=None):
        with self.lock,self.bulk.lock:
            self.bind()
            if body.get('job')!=self.bound[0]:raise ValueError('Inventory changed. Reopen the organizer.')
            state=self.state()
            finish_action=action=='finish-shoot-action'
            strip_action=action=='save_filmstrip'
            request_id=body.get('request_id') if action=='save' or finish_action or strip_action else None
            if (finish_action or strip_action) and request_id is None:
                raise ValueError('Use a request ID for the shoot decision.')
            if request_id is not None:
                if not isinstance(request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',request_id):
                    raise ValueError('Invalid Set save request.')
                self.check_selection_scope(body.get('job'),body.get('scope'))
                fingerprint=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
                receipt=state.get('save_receipts',{}).get(request_id)
                if receipt:
                    if receipt['fingerprint']!=fingerprint:raise ValueError('This Set save request has already been used.')
                    return {'save_receipt':receipt['result']}
            if action=='session':
                ui=self.session_preferences(body.get('ui'))
                with self.db() as db:
                    db.execute('BEGIN IMMEDIATE');state=self.state(db)
                    previous=state.get('ui',{})
                    # Layout can change on pagehide. Only navigation advances a bookmark.
                    stale=ui.get('savedAt',0)<previous.get('savedAt',0)
                    merged=dict(previous if stale else ui)
                    merged.pop('match',None)
                    for place in (previous.get('match'),ui.get('match')):
                        if not place:continue
                        try:stamp=json.loads(place['stamp'])
                        except (ValueError,TypeError,KeyError,RecursionError):continue
                        if not isinstance(stamp,list) or len(stamp)!=7 or stamp[:4]!=[
                            self.bound[0],self.scope,state.get('revision',0),self.image_revision]:continue
                        if place.get('visited',0)>merged.get('match',{}).get('visited',-1):merged['match']=place
                    if stale and merged==previous:return {'saved':False,'stale':True}
                    self.put_state(db,dict(state,ui=merged))
                return {'saved':True}
            if action=='draft':
                fields={}
                if 'new_name' in body:fields['new_name']=str(body['new_name'])[:200]
                if 'suggestion_reference' in body:
                    reference=body['suggestion_reference']
                    if reference:self.valid_ids([reference])
                    fields['suggestion_reference']=reference or ''
                fields['selection']=self.valid_ids(body.get('ids',[]));fields['target']=str(body.get('target',''))
                if 'new_favorite' in body:fields['new_favorite']=self.favorite(body['new_favorite'])
                if 'new_colors' in body:fields['new_colors']=self.colors(body['new_colors'])
                with self.db() as db:
                    db.execute('BEGIN IMMEDIATE');state=self.state(db)
                    if 'scope' in body:self.check_selection_scope(body.get('job'),body['scope'])
                    if 'revision' in body and body['revision']!=state.get('revision',0):
                        raise OrganizerRevisionChanged('Review changed in another window. Refresh before saving your draft.')
                    if 'new_categories' in body:fields['new_categories']=self.categories(body['new_categories'],state.get('new_categories',[]))
                    # Draft edits share a review revision. Check the form's own
                    # serial inside the transaction, including on deferred writes.
                    serial=state.get('draft_serial',0)
                    defaults={'selection':[],'new_colors':[],'new_categories':[],'new_favorite':False}
                    if any(state.get(k,defaults.get(k,''))!=v for k,v in fields.items()):
                        if body.get('draft_serial',serial)!=serial:
                            raise OrganizerRevisionChanged('Draft changed in another window. Reopen the collection before saving.')
                        serial+=1
                    self.put_state(db,dict(state,draft_serial=serial,**fields))
                return {'saved':True,'draft_serial':serial}
            if int(body.get('revision',-1))!=state.get('revision',0):raise OrganizerRevisionChanged('Review changed in another window. Reload before saving.')
            match_result=None
            main_preset_result=None
            main_preset_placement=None
            unavailable_targets=set()
            likely_action=action in ('approve_likely','dismiss_likely','discard_likely')
            keep_remaining=body.get('keep_remaining') is True or action=='discard_likely'
            separate=body.get('separate') is True
            separate_from=body.get('separate_from')
            split_action=action in ('combine_split','separate_split')
            if finish_action:
                if self.engine.status['running'] or (self.bulk.current or {}).get('running'):
                    raise ValueError('Wait until the inventory is ready before saving this shoot.')
                self.refresh_library_placement(force=True,include_rapid=True)
            viewer_change=body.get('viewer_photo') and action in ('save','queue_individuals','discard')
            if viewer_change or likely_action or strip_action or split_action or action in ('merge_likely_post','separate_likely') or (action=='undo' and (state.get('undo') or {}).get('split_review')):
                self.check_collection_idle(body)
                self.refresh_library_placement(force=True,include_rapid=bool(viewer_change) or strip_action or likely_action,
                    include_set_names=strip_action or action in ('approve_likely','merge_likely_post'))
            if action=='auto_sets':
                self.check_collection_idle(body)
                self.refresh_library_placement(force=True)
                if body.get('match_token'):
                    prepared=self.match_preparation
                    if not prepared or prepared.token!=body['match_token'] or prepared.cancel.is_set() or prepared.plan is None:
                        raise ValueError('This analysis is no longer current. Reopen Auto-match Sets.')
                else:
                    with self.db() as db:prepared=organizer_auto_sets.MatchPreparation(self,state,db)
                    prepared.collect()
                    if prepared.plan is None:raise ValueError(prepared.status.get('error','Matching stopped.'))
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                state=self.state(db)
                if int(body.get('revision',-1))!=state.get('revision',0):
                    raise OrganizerRevisionChanged('Review changed in another window. Reload before saving.')
                previous_undo=copy.deepcopy(state.get('undo'))
                viewer_id=body.get('viewer_photo')
                viewer_review=None
                if viewer_id:
                    self.check_selection_scope(body.get('job'),body.get('scope'))
                    if action not in ('pin','queue_individuals','save','discard','restore_discard') or (
                            [body.get('id')] if action=='pin' else body.get('ids')) != [viewer_id] or body.get('keys'):
                        raise ValueError('Choose one open photo.')
                    item=self.catalog.get(viewer_id)
                    if not item or item.get('quarantine_only') or item.get('media_type','image')!='image':
                        raise ValueError('This photo is unavailable.')
                    if viewer_change and item.get('reference'):
                        raise ValueError('This Library reference is protected.')
                    if viewer_change and item['sha'] in (self.library_placement or {}).get('held_hashes',()):
                        raise ValueError('This photo is protected by an existing Library review.')
                    if action=='queue_individuals' and any(viewer_id in g['members'] and (
                            g.get('under_review') or g.get('in_purgatory')) for g in self.sets().values()):
                        raise ValueError('Finish the Set review before queueing this photo.')
                    viewer_selection=state.get('selection',[])
                    if body.get('viewer_session'):
                        viewer_review=organizer_likely_sets.session(self,{'session':body['viewer_session']},state)
                        viewer_row=next((r for r in viewer_review.rows if r['key']==body.get('viewer_key')),None)
                        if not viewer_row:
                            raise ValueError('Reopen this group before making changes.')
                        if action in ('save','discard') and viewer_id in viewer_row['references']:
                            raise ValueError('Use the original Set to edit a saved reference.')
                        if action in ('save','discard','queue_individuals'):
                            groups,_,mixed,free=organizer_likely_sets.reviewable_photos(self,state,db)
                            pending=body.get('viewer_checks',[])
                            if not isinstance(pending,list) or any(not isinstance(i,str) for i in pending):
                                raise ValueError('Review the checked photos again.')
                            retained=organizer_likely_sets.checked_photos(self,viewer_row,
                                {'ids':[i for i in pending if i!=viewer_id]},mixed,free,
                                viewer_review.visual.get(viewer_row['key'],{}))
                        if action=='save':
                            destination=organizer_likely_sets.destination_group(self,groups,body.get('target'))
                            eligible=organizer_likely_sets.eligible_additions(self,state,{viewer_id} & free,groups)
                            if not eligible or organizer_likely_sets.blocked_for_destination(self,db,destination,[viewer_id]):
                                raise ValueError('This photo is already assigned or unavailable for this Set.')
                finish_save=False
                if finish_action:
                    finish_review,finish_decision,finish_ids,finish_groups=organizer_finish_shoot.validate(self,body,state)
                    finish_save=finish_decision=='add'
                    if finish_save:
                        body={'ids':finish_ids,'target':finish_review.target,
                              'name':body.get('name'),
                              'hold_for_review':body.get('hold_for_review') is True}
                        if not finish_review.target:
                            body.update(colors=[],categories=[],favorite=False)
                if likely_action:
                    review,offer,choices=organizer_likely_sets.validate(self,action,body,state,db)
                    finish_additions=(body.get('finish_additions') is True and review.breadth=='started'
                                      and action in ('approve_likely','dismiss_likely') and not separate
                                      and offer['target'] and body.get('target')==offer['target'])
                    if action=='approve_likely':
                        body={**choices,'hold_for_review':body.get('hold_for_review',False)}
                if action=='auto_sets':
                    if not prepared.compatible(self,state,db):
                        raise ValueError('The collection or its selection changed. Run matching again to use your latest choices.')
                    match_result=organizer_auto_sets.apply_matches(self,state,db,prepared,hold_new=body.get('hold_for_review') is True)
                    if not match_result['matched'] and not match_result.get('held_fragments'):
                        db.commit()
                        return dict(self.summary(), auto_result=match_result)
                elif strip_action:
                    result=post_filmstrip.save(self,state,db,body)
                elif action=='approve-video':
                    video_matches.approve(self,db,state,body,video_record)
                elif split_action:
                    organizer_splits.apply(self,db,state,body,action)
                elif action=='merge_likely_post':
                    review,offer,reviewed_ids,unavailable_targets=organizer_post_merge.apply(self,db,state,body)
                elif action=='pin':
                    ident=self.valid_ids([body.get('id')])[0];hashes=self.hashes(ident)
                    if not isinstance(body.get('pinned'),bool):raise ValueError('Choose star or unstar.')
                    pins=[p for p in state.get('pins',[]) if not hashes.intersection(p['hashes'])]
                    if body['pinned']:pins.append({'hashes':sorted(hashes),'created':time.time()})
                    state['pins']=pins
                elif action=='set_main_preset':
                    self.check_selection_scope(body.get('job'),body.get('scope'))
                    state['main_preset']=self.main_preset(body)
                elif action in ('queue_individuals','queue_main_preset','remove_individuals'):
                    quick=action=='queue_main_preset'
                    existing=self.individual_imports(include_applied=True)
                    if quick:
                        self.check_selection_scope(body.get('job'),body.get('scope'))
                        ids,main_preset_result,main_preset_placement=self.main_preset_targets(body,state,existing)
                        if not ids:
                            return dict(self.summary(placement=main_preset_placement),main_preset_result=main_preset_result)
                        preset=state['main_preset']
                        body=dict(body,character_id=preset['character_id'],library_instance=preset['library_instance'],
                                  options={'destination':'main','categories':preset['categories']})
                    else:
                        ids=self.valid_ids(body.get('ids',[]))
                    keys=body.get('keys',[]) if action=='remove_individuals' else []
                    if not isinstance(keys,list) or any(not isinstance(k,str) for k in keys):raise ValueError('Choose valid queued images.')
                    if not ids and not keys:raise ValueError('Select at least one image.')
                    if any(self.catalog[i].get('media_type','image')!='image' for i in ids):raise ValueError('Select images for individual import. Video matching remains separate.')
                    if any(k not in {r['key'] for r in existing} for k in keys):raise ValueError('Import queue changed. Refresh it.')
                    touched={self.catalog[i]['sha'] for i in ids}|{r['key'] for r in existing if r['id'] in ids or r['key'] in keys}
                    previous={key:(db.execute('SELECT data FROM individual_imports WHERE scope=? AND sha=?',(self.scope,key)).fetchone() or [None])[0] for key in touched}
                    if action!='remove_individuals':
                        options=runtime_helpers()['LibraryStore'].organizer_options(body.get('options',{}))
                        owner=self.category_catalog().get('character_id') or str(body.get('character_id',''))
                        if not owner:raise ValueError('Choose the destination girl first.')
                        if body.get('character_id') and body['character_id']!=owner:raise ValueError('The selected images belong to another girl.')
                        if options['destination']=='categories' and not options['categories']:raise ValueError('Choose a category or use Main.')
                    state['undo']={'action':'individuals','previous':previous}
                    if not quick:state['undo']['selection']=ids
                    for key in touched:db.execute('DELETE FROM individual_imports WHERE scope=? AND sha=?',(self.scope,key))
                    if action!='remove_individuals':
                        for ident in ids:
                            item=self.catalog[ident];row={'hashes':sorted(self.hashes(ident)),'name':self.image(ident)['name'],'character_id':owner,'library_instance':body.get('library_instance') or (self.bulk.current or {}).get('config',{}).get('library_instance'),'options':options,'created':time.time()}
                            db.execute('INSERT OR REPLACE INTO individual_imports VALUES (?,?,?)',(self.scope,item['sha'],json.dumps(row)))
                    if not quick:state['selection']=[]
                elif action=='separate_likely':
                    review=organizer_likely_sets.separate_groups(self,body,state,db)
                elif action=='dismiss_likely':
                    context=organizer_likely_sets.DISMISSED
                    db.execute('INSERT INTO rejected VALUES (?,?,?)',(self.scope,context,offer['key']))
                    state['undo']={'action':'reject','context':context,'ids':[offer['key']],'likely_review':offer['key']}
                    organizer_likely_sets.record(self,db,review,offer,'dismissed_likely',[])
                elif finish_action and not finish_save:
                    organizer_finish_shoot.decide(db,self,state,finish_review,finish_decision,finish_ids)
                    ident=finish_review.target;name=finish_review.group['name'];ids=finish_ids
                elif action in ('save','approve_likely','save_evaluation') or finish_save:
                    if action=='save_evaluation':
                        proposal=next((g for g in self.bulk.current.get('proposals',[]) if g['id']==body.get('proposal')),None)
                        if not proposal or self.evaluation_set(proposal['id']) or body.get('target') or len(set(body.get('ids',[])))<2 or not set(body['ids'])<=set(proposal['members']):
                            raise ValueError('This proposal changed. Reopen the evaluation.')
                        if len(str(body.get('notes','')))>5000:raise ValueError('Notes are too long.')
                    ids=self.valid_ids(body.get('ids',[]))
                    if not ids:raise ValueError('Select at least one image.')
                    target=str(body.get('target',''));allsets=finish_groups if finish_save else self.sets(include_discarded=True);previous=allsets.get(target)
                    if likely_action and target and not previous:
                        previous=choices['destination_set']
                    if target and not previous:raise ValueError('Set no longer available.')
                    if likely_action:
                        name=choices['name']
                    else:
                        name=previous['name'] if finish_save and previous else title_case_label(body.get('name') or (previous or {}).get('name',''))
                        if not name or len(name)>250:raise ValueError('Give the set a name (up to 250 characters).')
                    # Adding the same keeper from another source post must not
                    # silently place it in a second set. Re-check on every save.
                    already=set((previous or {}).get('members',[]))
                    adding=set(ids)-already;memberships={i:[] for i in adding}
                    for sid,g in allsets.items():
                        if sid==target:continue
                        for i in adding.intersection(g.get('members',[])):
                            memberships[i].append({'id':sid,'name':g['name']})
                    conflicts=[{'id':i,'name':self.image(i)['name'],'sets':sorted(memberships[i],key=lambda g:g['id'])} for i in ids if memberships.get(i)]
                    if conflicts:
                        if finish_save:raise ValueError('A photo is already assigned. Reopen Finish this shoot.')
                        if likely_action:raise ValueError('A photo has been assigned. Refresh the likely groups.')
                        signature=hashlib.sha256(json.dumps({'target':target,'ids':sorted(ids),'conflicts':conflicts},sort_keys=True).encode()).hexdigest()
                        if body.get('membership_confirmation')!=signature:
                            return {'confirmation_required':True,'conflicts':conflicts,'membership_confirmation':signature,'destination':name}
                    ident=target or uuid.uuid4().hex
                    old=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,ident)).fetchone()
                    state['undo']={'action':'set','id':ident,'previous':old[0] if old else None,'selection':ids}
                    # A confirmed assignment is a move, matching the main library.
                    moved={}
                    for sid,other in allsets.items():
                        if sid==ident or not adding.intersection(other['members']):continue
                        old_other=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,sid)).fetchone()
                        moved[sid]=old_other[0] if old_other else None
                        other=dict(other,members=[i for i in other['members'] if i not in adding],
                            removed_members=list(set(other.get('removed_members',[]))|adding.intersection(other['members'])),updated=time.time())
                        for field in ('auto_members','auto_pending','auto_reviewed'):
                            if field in other:other[field]=[i for i in other[field] if i not in adding]
                        db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(self.scope,sid,json.dumps(other)))
                    state['undo']['moved']=moved
                    members=list(dict.fromkeys((previous or {}).get('members',[])+ids))
                    colors=self.colors(body.get('colors',(previous or {}).get('colors',state.get('new_colors',[]))))
                    categories=self.categories(body.get('categories',(previous or {}).get('categories',state.get('new_categories',[]))),(previous or {}).get('categories',[]))
                    stamp=time.time()
                    favorite=self.favorite(body.get('favorite',(previous or {}).get('favorite',state.get('new_favorite',False))))
                    group=dict(previous or {},id=ident,name=name,colors=set_name_colors(name,colors),categories=categories,favorite=favorite,members=members,library_id=(previous or {}).get('library_id'))
                    if likely_action and 'in_purgatory' in body:
                        if body['in_purgatory'] != bool(group.get('in_purgatory')):
                            group.update(in_purgatory=body['in_purgatory'], purgatory_edited=True)
                    group['removed_members']=[i for i in group.get('removed_members',[]) if i not in ids]
                    confirmed=set(ids).intersection(group.get('auto_members',[]))
                    if confirmed:
                        group['auto_reviewed']=list(dict.fromkeys([*group.get('auto_reviewed',[]),*sorted(confirmed)]))
                    if action=='approve_likely' and review.breadth=='matched' and body.get('keep_matches'):
                        self.confirm_matches(db,group,body['keep_matches'])
                    if previous is None:group['created']=stamp
                    if action=='save_evaluation':
                        group.update(evaluation_source={'inventory':self.bound[0],'proposal':proposal['id'],
                            'original_members':list(proposal.get('original_members',proposal['members']))},notes=str(body.get('notes','')))
                    if body.get('hold_for_review') is True:
                        self.set_review_status(db,group,True,action)
                    if previous is None or any(group.get(key,default)!=previous.get(key,default) for key,default in (
                            ('name',''),('colors',[]),('categories',[]),('favorite',False),('members',[]),
                            ('in_purgatory',False),('under_review',False),('removed_members',[]),
                            ('auto_reviewed',[]),('evaluation_source',None),('notes',''))):
                        group['updated']=stamp
                    if group.get('under_review'):
                        state['undo']['set_review']=True
                    db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(self.scope,ident,json.dumps(group)))
                    if likely_action:
                        state['undo'].update(selection=state.get('selection',[]),likely_review=offer['key'])
                        if review.breadth=='matched':
                            state['undo']['match_review']=True
                        organizer_likely_sets.record(self,db,review,offer,'approved_likely',ids,ident,
                                                     name_resolution=choices.get('name_resolution'),joined_group=body.get('join_key'))
                        if separate or offer.get('placed_sets'):
                            other=separate_from if separate_from in allsets else offer['target']
                            organizer_likely_sets.mark_separate(self,db,state,[other,*offer.get('placed_sets',())],ident)
                        if group.get('under_review') or group.get('in_purgatory'):
                            unavailable_targets.add(ident)
                    elif finish_save:
                        state['undo'].update(selection=state.get('selection',[]),finish_shoot=True,
                                             finish_hashes=sorted(set().union(*(self.hashes(i) for i in ids))))
                        organizer_finish_shoot.record(db,self,finish_review,'add',ids,ident)
                    elif action=='save_evaluation':
                        state['undo']['selection']=state.get('selection',[])
                    elif not viewer_id:
                        state.update(selection=[],target='',new_name='',new_colors=[],new_categories=[],new_favorite=False)
                elif action in ('set_colors','set_details'):
                    target=str(body.get('target',''));group=self.sets(include_discarded=True).get(target)
                    if not group:raise ValueError('Choose an available set.')
                    if group.get('under_review') and group.get('library_review_id'):
                        raise ValueError('Edit the transferred Set’s details in Media Library.')
                    name=title_case_label(body.get('name',group['name']))
                    if not name or len(name)>250:raise ValueError('Enter a set name (up to 250 characters).')
                    colors=self.colors(body.get('colors',group.get('colors',[])))
                    categories=self.categories(body.get('categories',group.get('categories',[])),group.get('categories',[]))
                    old=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,target)).fetchone()
                    favorite=self.favorite(body.get('favorite',group.get('favorite',False)))
                    purgatory=self.favorite(body.get('in_purgatory',group.get('in_purgatory',False)))
                    fields=dict(name=name,colors=set_name_colors(name,colors),categories=categories,favorite=favorite,in_purgatory=purgatory)
                    if any(value!=group.get(key,False if key=='in_purgatory' else None) for key,value in fields.items()):
                        state['undo']={'action':'set','id':target,'previous':old[0] if old else None,'selection':state.get('selection',[])}
                        if purgatory!=bool(group.get('in_purgatory')):group['purgatory_edited']=True
                        group.update(fields,updated=time.time())
                        db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(self.scope,target,json.dumps(group)))
                elif action=='set_review':
                    target=str(body.get('target',''))
                    group=self.sets(include_discarded=True).get(target)
                    held=body.get('under_review')
                    if not group or not isinstance(held,bool):
                        raise ValueError('Choose a current Set and a review decision.')
                    if not held and not group.get('under_review'):
                        raise ValueError('Choose a Set under review to promote.')
                    old=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,target)).fetchone()
                    # A whole-Set decision covers every current automatic member, including other pages.
                    if held:
                        confirmed=set(group.get('auto_members',[])).intersection(group['members'])
                        group['auto_reviewed']=list(dict.fromkeys([*group.get('auto_reviewed',[]),*sorted(confirmed)]))
                    self.set_review_status(db,group,held,'confirm_set' if held else 'promote_set')
                    group['updated']=time.time()
                    db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(self.scope,target,json.dumps(group)))
                    state['undo']={'action':'set','id':target,'previous':old[0] if old else None,
                                   'selection':state.get('selection',[]),'set_review':True,'match_review':bool(body.get('match_review'))}
                elif action=='confirm_matches':
                    target=str(body.get('target',''))
                    old=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,target)).fetchone()
                    if not old:raise ValueError('This Set has changed. Reopen match review.')
                    group=json.loads(old[0])
                    self.confirm_matches(db,group,body.get('ids',[]))
                    state['undo']={'action':'set','id':target,'previous':old[0],'selection':state.get('selection',[]),'match_review':True}
                    db.execute('UPDATE sets SET data=? WHERE scope=? AND id=?',(json.dumps(group),self.scope,target))
                elif action=='remove':
                    target=str(body.get('target',''));old=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,target)).fetchone()
                    if not old:raise ValueError('Only locally saved drafts can be edited here.')
                    group=json.loads(old[0])
                    ids=self.valid_ids(body.get('ids',[]))
                    if not ids or not set(ids)<=set(group['members']):raise ValueError('Select current members of this Set.')
                    if (group.get('library_id') or group.get('library_review_id')) and not set(ids)<=set(group.get('auto_pending',[])):
                        raise ValueError('Existing library membership is preserved; edit removals in the media library.')
                    reviewing=bool(body.get('match_review'))
                    if reviewing and not set(ids)<=set(group.get('auto_pending',[])):
                        raise ValueError('Only pending draft matches can be returned to unmatched.')
                    decline=reviewing and body.get('decline_draft') is True
                    if decline and (not organizer_auto_sets.can_decline(group,state) or set(ids)!=set(group['members'])):
                        raise ValueError('Only a complete, untouched automatic draft can be returned together.')
                    if reviewing and group.get('library_id'):
                        self.refresh_library_placement(force=True)
                        if any(group['library_id'] in organizer_auto_sets.live_memberships(self,i) for i in ids):
                            raise ValueError('This photo is already in this Library Set. Use the Library to change its membership.')
                    state['undo']={'action':'set','id':target,'previous':old[0],'selection':state.get('selection',[]) if reviewing else ids,'match_review':reviewing}
                    holds={'auto-hold:'+h for i in ids for h in self.hashes(i)}
                    old_holds={r[0] for r in db.execute("SELECT id FROM rejected WHERE scope=? AND context='auto-hold'",(self.scope,))}
                    state['undo']['new_auto_holds']=sorted(holds-old_holds)
                    db.executemany('INSERT OR IGNORE INTO rejected VALUES (?,?,?)',((self.scope,'auto-hold',v) for v in holds))
                    for key in ('auto_pending','auto_members','auto_reviewed'):
                        if key in group:group[key]=[i for i in group[key] if i not in ids]
                    group['members']=[i for i in group['members'] if i not in ids];group['updated']=time.time()
                    if decline:
                        db.execute('DELETE FROM sets WHERE scope=? AND id=?',(self.scope,target))
                        tracking.journal().event(db,'decision.decline_automatic_draft',self.scope,
                            {'set':target,'members':ids,'hashes':sorted(holds)})
                    else:
                        db.execute('INSERT OR REPLACE INTO sets VALUES (?,?,?)',(self.scope,target,json.dumps(group)))
                    if not reviewing:state['selection']=[]
                elif action in ('discard','discard_likely','restore_discard','unsort','restore_unsorted'):
                    ids=body.get('ids',[])
                    if action=='unsort' and body.get('remaining'):
                        post=body.get('post')
                        if post not in self.posts:raise ValueError('Choose a post.')
                        assigned={i for g in self.sets().values() for i in g['members']}
                        ids=[i for i in self.post_ids(post,int(body.get('batch') or 0),body.get('include_existing') is True) if i not in assigned and not self.catalog[i].get('quarantine_only')]
                    if action=='restore_discard':
                        if not isinstance(ids,list) or len(ids)>15000 or any(i not in self.discarded for i in ids):raise ValueError('Choose discarded images to restore.')
                    else:ids=self.valid_ids(ids)
                    if not ids:raise ValueError('No eligible images selected.')
                    hashes=set().union(*(self.hashes(i) for i in ids))
                    if action in ('discard','discard_likely','restore_discard'):
                        old=[list(row) for row in db.execute('SELECT hash,batch,data FROM discarded') if row[0] in hashes]
                        if action!='restore_discard':
                            batch=uuid.uuid4().hex;metadata=json.dumps({'created':time.time(),'ids':ids})
                            for digest in hashes:db.execute('INSERT OR REPLACE INTO discarded VALUES (?,?,?)',(digest,batch,metadata))
                        else:
                            # Restore hashes belonging to the chosen image and its known copies.
                            for digest in hashes:db.execute('DELETE FROM discarded WHERE hash=?',(digest,))
                        state['undo']={'action':'disposition','table':'discarded','hashes':sorted(hashes),'previous':old}
                        if action=='discard_likely':
                            state['undo']['likely_review']=offer['key']
                            state['undo']['selection']=state.get('selection',[])
                            organizer_likely_sets.record(self,db,review,offer,'discarded_likely',ids)
                    else:
                        assigned={i for g in self.sets().values() for i in g['members']}
                        if action=='unsort' and any(i in assigned for i in ids):raise ValueError('Move only images not assigned to any set.')
                        post=str(body.get('post',''))
                        if action=='unsort' and (post not in self.posts or any(i not in self.posts[post]['ids'] for i in ids)):raise ValueError('Choose images from the current post.')
                        old=[list(row) for row in db.execute('SELECT scope,post,hash FROM parked WHERE scope=?',(self.scope,)) if row[2] in hashes and (action=='restore_unsorted' or row[1]==post)]
                        if action=='unsort':
                            for digest in hashes:db.execute('INSERT OR IGNORE INTO parked VALUES (?,?,?)',(self.scope,post,digest))
                        else:
                            for digest in hashes:db.execute('DELETE FROM parked WHERE scope=? AND hash=?',(self.scope,digest))
                        state['undo']={'action':'disposition','table':'parked','post':post if action=='unsort' else None,'hashes':sorted(hashes),'previous':old}
                    if action!='discard_likely':state['selection']=[]
                elif action=='post_evidence':
                    ident=body.get('id');ignored=body.get('ignored')
                    if ident not in self.posts or not isinstance(ignored,bool):raise ValueError('Choose a post and a valid grouping setting.')
                    evidence=state.setdefault('post_evidence',{})
                    state['undo']={'action':'post_evidence','id':ident,'previous':evidence.get(ident)}
                    evidence[ident]=ignored
                elif action=='post':
                    ident=body.get('id');status=body.get('status')
                    if ident not in self.posts or status not in ('pending','reviewed','deferred'):raise ValueError('Invalid post status.')
                    old=db.execute('SELECT status FROM posts WHERE scope=? AND id=?',(self.scope,ident)).fetchone()
                    state['undo']={'action':'post','id':ident,'previous':old[0] if old else None}
                    db.execute('INSERT OR REPLACE INTO posts VALUES (?,?,?)',(self.scope,ident,status))
                elif action=='reject':
                    ids=self.valid_ids(body.get('ids',[]));context=str(body.get('context',''))
                    if not context or len(context)>200:raise ValueError('Invalid suggestion context.')
                    for ident in ids:db.execute('INSERT OR IGNORE INTO rejected VALUES (?,?,?)',(self.scope,context,ident))
                    state['undo']={'action':'reject','context':context,'ids':ids}
                elif action=='undo':
                    undo=state.pop('undo',None)
                    if not undo:raise ValueError('No organizer action to undo.')
                    if undo['action']=='finish_shoot_decision':
                        organizer_finish_shoot.undo(db,self,undo)
                    elif undo['action'] in ('auto_sets','filmstrip'):
                        organizer_auto_sets.undo_matches(self,db,undo)
                    elif undo['action']=='set':
                        current=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,undo['id'])).fetchone()
                        previous=json.loads(undo['previous']) if undo.get('previous') else {}
                        current_group=json.loads(current[0]) if current else {}
                        review_transfer_changed=current_group.get('review_applied_at')!=previous.get('review_applied_at')
                        guarded=any(undo.get(field) for field in ('likely_review','split_review','set_review','finish_shoot','video_match'))
                        if review_transfer_changed or (guarded and (not current or set_transfer_receipts(current_group)!=set_transfer_receipts(previous))):
                            raise ValueError('This group has reached the Library. Restore its import checkpoint to undo the transfer.')
                        if undo.get('video_match'):
                            video_matches.undo(self,db,undo)
                        if undo.get('split_review'):
                            if any(db.execute('SELECT 1 FROM sets WHERE scope=? AND id=?',(self.scope,sid)).fetchone() for sid in undo['moved']):
                                raise ValueError('The retired draft changed. Refresh before undoing.')
                            if undo.get('fragment'):
                                key,raw=undo['fragment']
                                db.execute('INSERT INTO split_fragments VALUES (?,?,?)',(self.scope,key,raw))
                            if undo.get('split_separate_id'):
                                db.execute("DELETE FROM rejected WHERE scope=? AND context='split-set-pair' AND id=?",(self.scope,undo['split_separate_id']))
                            if undo.get('old_draft_target') and state.get('target')==undo['id']:
                                state['target']=undo['old_draft_target']
                        db.executemany("DELETE FROM rejected WHERE scope=? AND context='auto-hold' AND id=?",((self.scope,h) for h in undo.get('new_auto_holds',[])))
                        db.execute('DELETE FROM sets WHERE scope=? AND id=?',(self.scope,undo['id']))
                        if undo['previous']:db.execute('INSERT INTO sets VALUES (?,?,?)',(self.scope,undo['id'],undo['previous']))
                        for sid,raw in undo.get('moved',{}).items():
                            db.execute('DELETE FROM sets WHERE scope=? AND id=?',(self.scope,sid))
                            if raw:db.execute('INSERT INTO sets VALUES (?,?,?)',(self.scope,sid,raw))
                        state['selection']=undo.get('selection',[])
                    elif undo['action']=='individuals':
                        for key,raw in undo['previous'].items():
                            db.execute('DELETE FROM individual_imports WHERE scope=? AND sha=?',(self.scope,key))
                            if raw:db.execute('INSERT INTO individual_imports VALUES (?,?,?)',(self.scope,key,raw))
                        if 'selection' in undo:state['selection']=undo['selection']
                    elif undo['action']=='disposition':
                        if undo.get('likely_review') or undo.get('viewer_photo'):state['selection']=undo.get('selection',[])
                        table=undo['table']
                        if table=='discarded':
                            for digest in undo['hashes']:db.execute('DELETE FROM discarded WHERE hash=?',(digest,))
                            db.executemany('INSERT OR REPLACE INTO discarded VALUES (?,?,?)',undo['previous'])
                        else:
                            for digest in undo['hashes']:
                                if undo.get('post'):db.execute('DELETE FROM parked WHERE scope=? AND post=? AND hash=?',(self.scope,undo['post'],digest))
                                else:db.execute('DELETE FROM parked WHERE scope=? AND hash=?',(self.scope,digest))
                            db.executemany('INSERT OR REPLACE INTO parked VALUES (?,?,?)',undo['previous'])
                    elif undo['action']=='post_evidence':
                        evidence=state.setdefault('post_evidence',{})
                        if undo['previous'] is None:evidence.pop(undo['id'],None)
                        else:evidence[undo['id']]=undo['previous']
                    elif undo['action']=='post':
                        db.execute('DELETE FROM posts WHERE scope=? AND id=?',(self.scope,undo['id']))
                        if undo['previous']:db.execute('INSERT INTO posts VALUES (?,?,?)',(self.scope,undo['id'],undo['previous']))
                    elif undo['action']=='reject':
                        for sid,raw in undo.get('review_sets',{}).items():
                            row=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,sid)).fetchone()
                            if not row or set_transfer_receipts(json.loads(row[0]))!=set_transfer_receipts(json.loads(raw) if raw else {}):
                                raise ValueError('A reviewed Set reached the Library. Restore its import checkpoint to undo the transfer.')
                            db.execute('DELETE FROM sets WHERE scope=? AND id=?',(self.scope,sid))
                            if raw:db.execute('INSERT INTO sets VALUES (?,?,?)',(self.scope,sid,raw))
                        for ident in undo['ids']:db.execute('DELETE FROM rejected WHERE scope=? AND context=? AND id=?',(self.scope,undo['context'],ident))
                else:raise ValueError('Unknown organizer action.')
                if action=='undo':
                    if 'previous_likely_remainders' in undo:
                        saved=state.setdefault('likely_remainders',{})
                        for key,previous in undo['previous_likely_remainders'].items():
                            if previous is None:saved.pop(key,None)
                            else:saved[key]=previous
                    db.executemany("DELETE FROM rejected WHERE scope=? AND context='split-set-pair' AND id=?",
                                   ((self.scope,key) for key in undo.get('likely_separate_pairs',())))
                    if undo.get('set_review'):
                        previous=json.loads(undo['previous']) if undo.get('previous') else {}
                        tracking.journal().event(db,'decision.undo_set_review',self.scope,
                            {'set':undo['id'],'under_review':bool(previous.get('under_review')),'members':previous.get('members',[])})
                    if undo.get('split_review'):
                        tracking.journal().event(db,'decision.undo_split_review',self.scope,{'set':undo.get('id'),'sources':list(undo.get('moved',{})),'separate_pairs':undo.get('ids',[]),'placement_restored':list(undo.get('review_sets',{}))})
                    reviewed=undo.get('reviewed_additions')
                    if reviewed:
                        db.executemany('DELETE FROM rejected WHERE scope=? AND context=? AND id=?',
                                       ((self.scope,reviewed['context'],h) for h in reviewed['hashes']))
                    if undo.get('likely_review'):
                        tracking.journal().event(db,'decision.undo_likely_group',self.scope,
                                                 {'action':undo['action'],'set':undo.get('id'),'key':undo['likely_review']})
                    if undo.get('finish_shoot'):
                        tracking.journal().event(db,'decision.undo_finish_shoot',self.scope,
                            {'set':undo['id'],'source_hashes':undo['finish_hashes'],'rule':organizer_finish_shoot.RULE})
                    history=state.get('undo_stack',[])
                    if history:state['undo']=history.pop()
                elif action!='pin' and previous_undo and state.get('undo')!=previous_undo:
                    state['undo_stack']=(state.get('undo_stack',[])+[previous_undo])[-19:]
                if likely_action or action=='merge_likely_post':
                    consumed=set(choices.get('ids',())) if likely_action else set(reviewed_ids)
                    if likely_action and finish_additions:
                        keep_remaining=True
                        organizer_likely_sets.finish_additions(self,db,state,offer,consumed)
                        unavailable_targets.add(offer['target'])
                    retained=()
                    if action=='discard_likely':
                        consumed.update(i for i in self.catalog if hashes.intersection(self.hashes(i)))
                        retained=[i for i in choices['retained'] if i not in consumed]
                    placed=list(offer.get('placed_sets',()))
                    if action=='approve_likely' and (separate or placed):placed.append(ident)
                    rows,remaining_key=organizer_likely_sets.advance(self,review,offer,consumed,state,unavailable_targets,
                        keep_remaining and action in ('approve_likely','discard_likely'),retained,placed,
                        consumed if action=='discard_likely' else ())
                if viewer_id:
                    consumed={viewer_id} if action in ('save','discard','queue_individuals') else set()
                    if action=='discard':
                        consumed.update(i for i in self.catalog if hashes.intersection(self.hashes(i)))
                        if state.get('suggestion_reference') in consumed:
                            state['suggestion_reference']=''
                    state['selection']=[i for i in viewer_selection if i not in consumed]
                    if action!='pin':
                        state['undo']['selection']=viewer_selection
                        state['undo']['viewer_photo']=viewer_id
                    if viewer_review and consumed:
                        affected=viewer_row if consumed.intersection(viewer_row['members']) else None
                        # Keep extra checks reachable if the last proposed photo was just handled.
                        extras=[i for i in retained if i not in consumed] if affected and consumed.issuperset(viewer_row['members']) else []
                        rows,remaining_key=organizer_likely_sets.advance(
                            self,viewer_review,affected,consumed,state,set(),True,retained=extras,
                            discarded=consumed if action=='discard' else ())
                        if not affected:
                            remaining_key=viewer_row['key']
                state['revision']=state.get('revision',0)+1
                if request_id is not None:
                    if strip_action:
                        result['revision']=state['revision']
                    else:
                        result={'id':ident,'name':name,'saved':len(ids),'revision':state['revision']}
                    if finish_action:result['action']=finish_decision
                    saved=state.get('save_receipts',{})
                    saved[request_id]={'fingerprint':fingerprint,'result':result}
                    state['save_receipts']=dict(list(saved.items())[-32:])
                self.put_state(db,state)
            if request_id is not None:return {'save_receipt':result}
            if viewer_review:
                viewer_review.revision=state['revision']
                if consumed:
                    viewer_review.rows=rows
                    if remaining_key and remaining_key!=viewer_row['key']:
                        for cache in (viewer_review.visual,viewer_review.connected,viewer_review.seen_additions):
                            if viewer_row['key'] in cache:
                                cache[remaining_key]=cache.pop(viewer_row['key'])
            if action=='approve-video' or (action=='undo' and undo.get('video_match')):
                self.bound=None
                self.bind()
            if action=='separate_likely':
                review.revision=state['revision']
            if likely_action or action=='merge_likely_post':
                review.revision=state['revision']
                review.rows=rows
            self.load_dispositions()
            summary=self.summary(placement=main_preset_placement)
            if viewer_review and consumed:
                summary['viewer_remaining']={'key':remaining_key,'consumed':sorted(consumed),
                    'offset':next((n for n,r in enumerate(rows) if r['key']==remaining_key),None)}
            if likely_action:
                summary['likely_result']={'remaining_key':remaining_key,'retained_ids':retained,
                    'offset':next((n for n,r in enumerate(rows) if r['key']==remaining_key),None)}
                if action=='approve_likely':
                    summary['likely_result']['saved_name']=name
            if match_result is not None:summary['auto_result']=match_result
            if main_preset_result is not None:summary['main_preset_result']=main_preset_result
            return summary

    def confirm_matches(self,db,group,requested):
        ids=self.valid_ids(requested)
        if not ids or not set(ids)<=set(group.get('auto_members',[])).intersection(group['members']):
            raise ValueError('Choose current automatic matches in this Set.')
        group['auto_reviewed']=list(dict.fromkeys(group.get('auto_reviewed',[])+ids))
        tracking.journal().event(db,'decision.confirm_automatic_matches',self.scope,{'set':group['id'],'members':ids})

    def set_review_status(self,db,group,held,reason):
        previous=bool(group.get('under_review'))
        if not held and group.get('in_purgatory'):
            group.update(in_purgatory=False,purgatory_edited=True)
        group['under_review']=held
        if held!=previous:
            group['review_decision_at']=time.time()
        tracking.journal().event(db,'decision.set_review_status',self.scope,{
            'set':group['id'],'from_under_review':previous,'under_review':held,'reason':reason,
            'inventory':self.bound[0],'collection':self.collection_id,'members':list(group['members']),
            'hashes':{i:self.catalog[i]['sha'] for i in group['members'] if i in self.catalog}})

    def prepare_matches(self,body):
        with self.lock,self.bulk.lock:
            self.bind();self.check_collection_idle(body)
            state=self.state()
            if state.get('revision',0)!=body.get('revision'):raise ValueError('Review changed. Reopen Auto-match Sets.')
            self.refresh_library_placement(force=True)
            prior=self.match_preparation
            with self.db() as db:
                if prior and not prior.cancel.is_set() and not prior.status.get('error') and prior.compatible(self,state,db):
                    return dict(prior.status,token=prior.token)
                prep=organizer_auto_sets.MatchPreparation(self,state,db)
            if prior:prior.cancel.set()
            def collect():
                if prior and prior.thread and prior.thread.is_alive():prior.thread.join()
                prep.collect()
            self.match_preparation=prep
            prep.thread=threading.Thread(target=collect,daemon=True);prep.thread.start()
            return dict(prep.status,token=prep.token)

    def match_progress(self,token,cancel=False):
        prep=self.match_preparation
        if not prep or prep.token!=token:raise ValueError('This matching session has ended.')
        if cancel:prep.cancel.set()
        # Another tab can stop a completed preparation before its plan is applied.
        if prep.cancel.is_set():
            return dict(prep.status,running=False,phase='Matching stopped',error='Matching stopped.')
        return dict(prep.status)

    def review_matches(self,body):
        with self.lock,self.bulk.lock:
            self.bind()
            if body.get('job')!=self.bound[0]:raise ValueError('Collection changed. Reopen match review.')
            page=organizer_auto_sets.review_page(self,body)
            if body.get('suggestions') and page['target']:
                page['session'],page['retained']=organizer_likely_sets.matched_session(
                    self,page['target'],body.get('previous_session'))
            return page

    def pause_analysis(self,body):
        with self.lock:
            if body.get('analysis_id')!=self.job.get('analysis_id'):
                raise ValueError('Analysis changed. Refresh before pausing.')
            self.cancel.set()
            return {'paused':True}

    def index(self,only=None,match_request=None,*,request=None):
        with self.lock,self.bulk.lock:
            self.bind()
            if request and not match_request and 'job' in request:
                self.check_selection_scope(request['job'],request.get('scope'))
            if self.job['running'] and self.job.get('analysis_id'):
                raise ValueError('Visual analysis is running for '+self.job['owner_name']+'. Pause it or wait for it to finish.')
            if match_request is not None:
                self.check_collection_idle(match_request)
                if match_request.get('revision')!=self.state().get('revision',0):
                    raise ValueError('Review changed in another window. Reopen Auto-match Sets.')
            if self.job['running'] or self.engine.status['running'] or (self.bulk.current or {}).get('running'):raise ValueError('Wait for the current operation.')
            todo=[copy.copy(r) for i,r in self.catalog.items() if not r.get('quarantine_only') and i not in self.vector_by_id and i not in self.discarded]
            if match_request is not None:todo=[r for r in todo if r.get('media_type','image')=='image']
            if only is not None:
                requested=set(self.valid_ids(only));todo=[r for r in todo if r['id'] in requested]
            if not todo:return dict(self.job)|{'phase':'All saved images already indexed','remaining':0}
            # Save every worker input before releasing the lock. The open catalog can change.
            current=self.bulk.current
            ident=current.get('section_id') or current['id']
            name=next((c['name'] for c in self.bulk.collections() if c['id']==ident),'Saved collection')
            root=Path(current.get('model_root') or self.engine.state_dir/'bulk-models')
            self.cancel.clear()
            self.job=dict(running=True,phase='Preparing visual matching',done=0,total=len(todo),eta_seconds=None,
                          elapsed_seconds=0,reused=len(self.vector_by_id),issues=[],analysis_id=uuid.uuid4().hex,
                          owner_scope=self.scope,owner_name=name)
            self.thread=threading.Thread(target=self.run_index,args=(todo,root,self.recipe),daemon=True)
            self.thread.start()
            return dict(self.job)

    def run_index(self,todo,root,recipe):
        owner=self;base=self.model();started=time.monotonic()
        class Encoder(base):
            stage_started=time.monotonic()
            stage_done=0
            def update(self,ident,**fields):
                with owner.lock:
                    if 'phase' in fields and fields['phase']!=owner.job['phase']:
                        self.stage_started=time.monotonic();self.stage_done=0
                        owner.job.update(done=0,total=fields.get('total',0),eta_seconds=None)
                    owner.job.update({k:v for k,v in fields.items() if k in ('phase','done','total')})
                    elapsed=time.monotonic()-self.stage_started;done=owner.job['done'];total=owner.job['total']
                    owner.job.update(elapsed_seconds=round(elapsed),eta_seconds=round(elapsed/done*max(0,total-done)) if done and total else None)
            def _check_cancel(self,ident):
                if owner.cancel.is_set():raise InterruptedError('Paused. Completed visual analysis is saved.')
        try:
            encoder=Encoder(SimpleNamespace(root=root,_hash_file=sha256))
            encoder._prepare('organizer');encoder._prepare_scene('organizer');started=time.monotonic()
            with self.lock:self.job.update(phase='Analyzing missing images',done=0,total=len(todo),elapsed_seconds=0,eta_seconds=None)
            for at,item in enumerate(todo):
                encoder._check_cancel('organizer')
                try:
                    path=Path(item['path'])
                    if linked(path) or (stat_key(path)!=item['stamp'] and not self.engine.recovered_original(item)):raise ValueError('File changed since the saved inventory.')
                    search_path=Path(item.get('matching_frame_path') or path)
                    value=np.concatenate((encoder._encode(search_path),encoder._encode_scene(search_path).reshape(-1))).astype(np.float32)
                    if value.size!=2304 or not np.isfinite(value).all():raise ValueError('Invalid visual analysis')
                    if stat_key(path)!=item['stamp'] and not self.engine.recovered_original(item):raise ValueError('File changed during analysis.')
                    with self.lock,self.bulk.db() as db:db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)',(item.get('analysis_sha',item['sha']),recipe,value.tobytes()))
                except InterruptedError:raise
                except Exception as e:
                    with self.lock:self.job['issues'].append({'path':item['path'],'message':str(e)})
                elapsed=time.monotonic()-started
                with self.lock:self.job.update(phase='Analyzing missing images',done=at+1,elapsed_seconds=round(elapsed),eta_seconds=round(elapsed/(at+1)*(len(todo)-at-1)))
            with self.lock:self.job.update(phase='Visual analysis saved',eta_seconds=0)
        except Exception as e:
            with self.lock:self.job.update(phase=str(e),eta_seconds=None)
        finally:
            with self.lock:
                self.job['running']=False
                if self.scope==self.job['owner_scope']:self.load_vectors()

    def readable_source(self, item):
        path = Path(item['path'])
        try:
            stamp = stat_key(path)
        except FileNotFoundError:
            # Keep the inventory ID and original post path. Only the bytes used
            # for reading follow a completed, byte-exact duplicate decision.
            digest = item['sha']
            if item.get('quarantine_only') or item.get('media_type', 'image') != 'image':
                raise
            with self.engine.db() as db:
                seen = {path}
                while True:
                    row = db.execute(
                        "SELECT keeper_path,keeper_sha FROM moves WHERE src=? AND state='moved' AND sha=? "
                        "ORDER BY created DESC,rowid DESC LIMIT 1", (str(path), digest)).fetchone()
                    if not row or not row[0] or row[1] != digest:
                        break
                    path = Path(row[0])
                    if (path in seen or not path.is_absolute() or path.resolve() != path
                            or '_duplicate_review_quarantine' in (p.casefold() for p in path.parts)):
                        break
                    seen.add(path)
                    if path.is_file() and not linked(path):
                        stamp = stat_key(path)
                        if keeper_digest(path, stamp) == digest:
                            return path, stamp
                        break
            raise ValueError('The original is missing and its exact duplicate keeper could not be verified. Check Missing files.')
        if linked(path) or (stamp != item['stamp'] and not self.engine.recovered_original(item)):
            raise ValueError('Image changed or moved since inventory.')
        return path, stamp

    def original_path(self,ident,expected_job=None,expected_scope=None,*,allow_video=False):
        with self.lock,self.bulk.lock:
            if expected_job is None:self.bind()
            else:self.check_selection_scope(expected_job,expected_scope)
            item=self.catalog.get(ident)
            allowed=('image','video') if allow_video else ('image',)
            if not item or item.get('media_type','image') not in allowed:
                raise ValueError('Choose a photo or clip from the saved inventory.' if allow_video else 'Choose an image from the saved inventory.')
            return self.readable_source(item)[0]

    def preview(self,ident,size,expected_job=None,expected_scope=None):
        with self.lock,self.bulk.lock:
            if expected_job is None:self.bind()
            else:self.check_selection_scope(expected_job,expected_scope)
            item=self.catalog.get(ident)
            if not item:raise ValueError('Image is not in the saved inventory.')
            path,stamp=self.readable_source(item)
            size=min(2400,max(240,int(size)))
            key=hashlib.sha256((item.get('analysis_sha',item['sha'])+':'+stamp+':'+str(size)+':preview-v1').encode()).hexdigest()
            path=Path(item.get('matching_frame_path') or path)
        target=self.engine.state_dir/'organizer-thumbnails'/key[:2]/(key+'.jpg')
        if target.is_file():return target.read_bytes()
        im,_,_=load_image(path,size);out=io.BytesIO();im.save(out,format='JPEG',quality=94)
        data=out.getvalue();target.parent.mkdir(parents=True,exist_ok=True)
        temp=target.with_name(key+'.'+uuid.uuid4().hex+'.tmp');temp.write_bytes(data);temp.replace(target)
        return data

    def export(self,include_tracking=True):
        with self.lock,self.bulk.lock:
            self.bind();summary=self.summary()
            with self.db() as db:
                dispositions={'discarded':[list(r) for r in db.execute('SELECT hash,batch,data FROM discarded')],'parked':[list(r) for r in db.execute('SELECT scope,post,hash FROM parked WHERE scope=?',(self.scope,))]}
                match_history=MatchHistory(self,db).export()
                fragments={k:json.loads(v) for k,v in db.execute('SELECT id,data FROM split_fragments WHERE scope=?',(self.scope,))}
            return {'tracking':tracking.export_history(self.engine,self.bulk,self) if include_tracking else None,'format':'folder-organizer-2','collection_id':self.collection_id,'dispositions':dispositions,'source_job':self.bound[0],'config':(self.bulk.current or {}).get('config',{}),'sets':summary['sets'],'individuals':self.individual_imports(include_applied=True),'state':summary['state'],'category_catalog':summary['category_catalog'],
                    'post_review':[{k:p[k] for k in ('id','status')} for p in summary['posts']],'source_catalog':self.catalog,
                    'match_history':match_history,'split_fragments':fragments,
                    'notice':'Local set drafts and individual import choices; source files stay in place.'}

    def record_set_transfer(self,db,plan,result,*,preview_only=False):
        regular=result.get('mapping',{})
        held=result.get('review_mapping',{})
        dispositions=result.get('review_dispositions',{})
        skipped=set(result.get('skipped',[]))
        for ident,preview in plan['sets'].items():
            review=bool(preview.get('under_review'))
            if preview_only and (not review or preview['action']!='unchanged'):
                continue
            sid=held.get(ident) if review else regular.get(ident)
            if not sid:continue
            row=db.execute('SELECT data FROM sets WHERE scope=? AND id=?',(self.scope,ident)).fetchone()
            if not row:continue
            group=json.loads(row[0])
            id_field,at_field=('library_review_id','review_applied_at') if review else ('library_id','applied_at')
            disposition=dispositions.get(ident,'held')
            if (preview['action']=='unchanged' and group.get(id_field)==sid and group.get(at_field)
                    and (not review or group.get('review_library_disposition')==disposition)):
                continue
            group[id_field]=sid
            group[at_field]=time.time()
            if review:
                group['review_library_disposition']=disposition
            else:
                group['purgatory_edited']=False
                if group.get('library_review_id'):group['review_library_disposition']='promoted'
            if preview['action'] not in ('unchanged','reconcile'):
                if not review:
                    group['applied_partial']=bool(skipped.intersection(plan['set_members'].get(ident,set())))
                group['name']=preview['name']
                if 'auto_pending' in group:
                    # Only unapplied conflicts remain removable in the local draft.
                    group['auto_pending']=[i for i in group['auto_pending'] if i in plan.get('protected_auto_conflicts',[])]
            db.execute('UPDATE sets SET data=? WHERE scope=? AND id=?',(json.dumps(group),self.scope,ident))

    @staticmethod
    def _apply_request(body):
        request={'token':body.get('token'),'conflicts':body.get('conflicts','move')}
        if body.get('old_photos'):request['old_photos']=copy.deepcopy(body['old_photos'])
        return request

    def _transfer_record(self,db):
        row=db.execute('SELECT value FROM tracking_meta WHERE key=?',('organizer.transfer:'+self.scope,)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def _transfer_stamp(record):
        return [record['request']['token'],record.get('receipt_id')] if record else None

    def _save_transfer(self,db,record,result):
        plan=record['plan']
        if type(result.get('sets')) is not int or (record['instance'] and
                (result.get('owner')!=record['owner'] or not result.get('receipt_id'))):
            raise ValueError('The Library did not confirm this import.')
        if plan['review_transfer'] and result.get('review_set_transfer')!=1:
            raise ValueError('A review transfer receipt was unavailable. Preview again with the updated Media Library companion.')
        for row in plan['individuals']:
            outcome=result.get('individuals',{}).get(row['id'])
            if not outcome or not outcome.get('id'):raise ValueError('An individual import receipt was missing.')
            saved={**row,'applied_at':time.time(),'library_id':outcome['id'],'outcome':outcome}
            if not db.execute('UPDATE individual_imports SET data=? WHERE scope=? AND sha=?',(json.dumps(saved),self.scope,row['key'])).rowcount:
                raise ValueError('The import queue changed. Review the Library before importing again.')
        self.record_set_transfer(db,plan,result)
        if record['instance']:
            ident=result['receipt_id']
            tracking.journal().event(db,'organizer.transfer',ident,dict(schema=1,scope=self.scope,
                owner=record['owner'],instance=record['instance'],checkpoint=result['checkpoint']))
            confirmed=dict(record,receipt_id=ident)
            del confirmed['plan']
            db.execute('INSERT OR REPLACE INTO tracking_meta VALUES (?,?)',('organizer.transfer:'+self.scope,json.dumps(confirmed)))

    def _transfer_receipt(self,body,*,pending_only=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            record=self._transfer_record(db)
            if not record or record['job']!=self.bound[0] or record['revision']!=self.state(db)['revision']:
                return None
            if pending_only:
                if 'plan' not in record:return None
            elif record['request']!=self._apply_request(body):return None
            if body.get('character_id') and body['character_id']!=record['owner']:return None
            lookup=dict(record['request'],scope=self.scope,character_id=record['owner'],receipt_instance=record['instance'])
            result=self.engine.library.request('/api/organizer/receipt',lookup).get('receipt')
            if not result:return None
            if 'plan' in record:
                self._save_transfer(db,record,result)
            elif result.get('receipt_id')!=record['receipt_id'] or result.get('owner')!=record['owner']:
                return None
            return dict(result,library_url=self.engine.library.base+'/library')

    def transfer(self,action,body):
        with self.lock,self.bulk.lock:
            self.bind()
            if body.get('job')!=self.bound[0]:raise ValueError('Collection changed. Preview again.')
            if (self.job['running'] and not self.background_analysis()) or self.engine.status['running'] or (self.bulk.current or {}).get('running'):
                raise ValueError('Pause analysis before applying drafts.')
            if action=='receipt':
                return {'receipt':self._transfer_receipt(body)}
            if action=='preview':
                self.transfer_plan={}
                recovered=self._transfer_receipt(body,pending_only=True)
                if recovered and body.get('check_pending'):return {'recovered':recovered}
                with self.db() as db:
                    starting_revision=self.state(db)['revision']
                    previous_transfer=self._transfer_stamp(self._transfer_record(db))
                reconcile_only=body.get('review_set_reconcile_only') is True
                library=self.engine.library.request('/api/library')
                owner=str(body.get('character_id') or self.category_catalog().get('character_id') or (self.bulk.current or {}).get('config',{}).get('character_id') or '')
                if not owner:
                    owners={r['character_id'] for r in self.individual_imports()}
                    if len(owners)==1:owner=owners.pop()
                if not owner and len(library.get('characters',[]))==1:owner=library['characters'][0]['id']
                if not owner:return {'choose_character':[{'id':c['id'],'name':c['name']} for c in library.get('characters',[])]}
                # A preview is not a backup: undo snapshots, dispositions, post
                # history and UI state can exceed the companion's JSON limit.
                # Full provenance still travels through tracking.transfer on Apply.
                draft={'format':'folder-organizer-2','scope':self.scope,'category_catalog':self.category_catalog(),
                       'review_set_transfer':1,'review_set_reconcile_only':reconcile_only}
                groups=list(self.sets().values())
                draft['sets']=runtime_helpers()['LibraryStore'].importable_organizer_sets(groups,include_review=True) if reconcile_only or body.get('include_sets',True) else []
                if reconcile_only:
                    draft['sets']=[g for g in draft['sets'] if g.get('under_review')]
                draft['individuals']=self.individual_imports() if not reconcile_only and body.get('include_individuals',True) else []
                if any(not r['id'] for r in draft['individuals']):raise ValueError('A queued image is unavailable or discarded. Restore it or remove it from the import queue before applying.')
                if len({r['id'] for r in draft['individuals']})!=len(draft['individuals']):raise ValueError('Queued copies now share a keeper. Select that image and save its import choices again to combine them.')
                wanted={i for g in draft['sets'] for i in g['members']+g.get('removed_members',[])}|{r['id'] for r in draft['individuals']}
                if reconcile_only:wanted=set()
                draft['source_catalog']={i:r for i,r in self.catalog.items() if i in wanted}
                hashes={r['sha'] for r in draft['source_catalog'].values()}
                draft['state']={'duplicate_choices':{h:v for h,v in self.state().get('duplicate_choices',{}).items() if h in hashes}}
                result=self.engine.library.request('/api/organizer/preview',{'character_id':owner,'draft':draft})
                if any(r['options'].get('reference_old') for r in draft['individuals']) and result.get('reference_flags') != 1:
                    raise ValueError('Update and restart the Library companion to import reference exclusions.')
                review_transfer=reconcile_only or any(g.get('under_review') or g.get('library_review_id') for g in draft['sets'])
                if review_transfer and result.get('review_set_transfer')!=1:
                    raise ValueError('Update and restart the Media Library companion to transfer Sets under review. Nothing has been imported.')
                if reconcile_only and (result['imports'] or result.get('individuals') or result.get('conflicts') or
                                       any(g['action'] not in ('reconcile','unchanged') for g in result['sets'])):
                    raise ValueError('The Library returned work outside the selected review status changes. Nothing has been imported.')
                if draft['individuals'] and 'individuals' not in result:raise ValueError('Update the Media Library companion to use individual Workbench imports. Nothing has been imported.')
                if (any(g.get('purgatory_edited') for g in draft['sets']) or draft['state'].get('duplicate_choices')) and 'duplicates' not in result:raise ValueError('Update and restart the companion to apply Set Purgatory and duplicate choices. Nothing has been imported.')
                automatic={i for g in draft['sets'] for i in g.get('auto_members',[]) if i in g['members']}
                protected=[c['id'] for c in result.get('conflicts',[]) if c['id'] in automatic]
                if protected:result['protected_auto_conflicts']=len(protected)
                if starting_revision!=self.state()['revision']:raise ValueError('Drafts changed. Preview again to resume safely.')
                self.transfer_plan={'token':result['token'],'revision':starting_revision,'scope':self.scope,
                                    'owner':owner,'instance':result.get('receipt_instance'),'previous_transfer':previous_transfer,
                                    'individuals':draft['individuals'],'protected_auto_conflicts':protected,
                                    'review_transfer':review_transfer,'reconcile_only':reconcile_only,
                                    'ready_to_reconcile':any(g['action']=='reconcile' for g in result['sets'])}
                self.transfer_plan['sets'] = {g['id']: g for g in result['sets']}
                self.transfer_plan['reference_flags'] = result.get('reference_flags')
                self.transfer_plan['set_members'] = {g['id']: g['members']+g.get('removed_members', []) for g in draft['sets']}
                if result.get('review_mapping'):
                    # The Library can confirm Apply committed even if Workbench lost its HTTP response.
                    with self.db() as db:
                        db.execute('BEGIN IMMEDIATE')
                        self.record_set_transfer(db,self.transfer_plan,result,preview_only=True)
                return result
            plan=getattr(self,'transfer_plan',{})
            if plan.get('token')!=body.get('token') or plan.get('scope')!=self.scope or plan.get('revision')!=self.state()['revision']:
                raise ValueError('Drafts changed. Preview again to resume safely.')
            if action not in ('import','apply'):raise ValueError('Unknown transfer action.')
            if plan['reconcile_only'] and (action=='import' or not plan['ready_to_reconcile']):
                raise ValueError('No matching Library Set needs a review status change in this preview.')
            if action=='apply' and plan.get('protected_auto_conflicts') and body.get('conflicts','move')!='skip':
                raise ValueError('An automatic match already belongs to another Library Set. Choose Skip conflicts to preserve its membership.')
            if action=='apply':
                request=self._apply_request(body)
                if body.get('character_id') and body['character_id']!=plan['owner']:
                    raise ValueError('Import destination changed. Preview again.')
                if plan.get('request') and plan['request']!=request:raise ValueError('Import choices changed. Preview again.')
                with self.db() as db:stored=self._transfer_record(db)
                if stored and stored['request']['token']==request['token']:
                    if stored['request']!=request:raise ValueError('Import choices changed. Preview again.')
                    if stored['instance']!=plan['instance'] or stored['owner']!=plan['owner']:
                        raise ValueError('Import destination changed. Preview again.')
                    receipt=self._transfer_receipt(body)
                    if not receipt:raise ValueError('Import receipt unavailable. Review the Library before importing again.')
                    return receipt
                if plan.get('request'):
                    if not plan['instance'] and plan.get('result'):return copy.deepcopy(plan['result'])
                    raise ValueError('Import receipt unavailable. Review the Library before importing again.')
                if request['conflicts'] not in ('move','skip'):raise ValueError('Choose Move or Skip.')
                if 'old_photos' in request:
                    if plan.get('reference_flags') != 1:
                        raise ValueError('Update the Library companion before excluding photos from references.')
                    allowed={i for group in plan['sets'].values() for i in group.get('reference_photos',[])}
                    if not isinstance(request['old_photos'],list) or any(not isinstance(i,str) or i not in allowed for i in request['old_photos']):
                        raise ValueError('Choose reference exclusions from the current Set import preview.')
                tracking.transfer(self.engine,self.bulk,self,plan['instance'])
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                if plan['revision']!=self.state(db)['revision']:raise ValueError('Drafts changed. Preview again to resume safely.')
                if action=='import':return self.engine.library.request('/api/organizer/import',{'token':body['token'],'id':body.get('id')})
                record=dict(job=self.bound[0],revision=plan['revision'],owner=plan['owner'],instance=plan['instance'],
                            request=request,plan=plan)
                if plan['instance']:
                    # A second Workbench can claim this preview while history is being sent.
                    if self._transfer_stamp(self._transfer_record(db))!=plan['previous_transfer']:
                        raise ValueError('Another import started. Check its receipt before previewing again.')
                    # Commit the exact intent before crossing the HTTP boundary. A lost reply leaves it recoverable.
                    db.execute('INSERT OR REPLACE INTO tracking_meta VALUES (?,?)',('organizer.transfer:'+self.scope,json.dumps(record)))
                    db.commit()
                    db.execute('BEGIN IMMEDIATE')
                    if plan['revision']!=self.state(db)['revision']:raise ValueError('Drafts changed. Preview again.')
                    if self._transfer_stamp(self._transfer_record(db))!=[request['token'],None]:
                        raise ValueError('Import changed. Check its receipt before previewing again.')
                plan['request']=request
                result=self.engine.library.request('/api/organizer/apply',request)
                self._save_transfer(db,record,result)
            result['library_url']=self.engine.library.base+'/library'
            plan['result']=copy.deepcopy(result)
            return result

    def missing_file_records(self):
        with self.lock,self.bulk.lock:
            if self.engine.status['running'] or self.job['running'] or (self.bulk.current or {}).get('running'):
                raise ValueError('Pause scanning and analysis before checking original files.')
            self.bind()
            return [{'id':self.scope+':'+i,'name':Path(r['path']).name,'collection':str((self.bulk.current or {}).get('id','')),
                     'path':r['path'],'sha256':r.get('sha',''),'bytes':None}
                    for i,r in self.catalog.items() if not r.get('quarantine_only') and i not in self.discarded]

    def file_finder(self):
        if not hasattr(self,'_file_finder'):
            self._file_finder=runtime_helpers()['MissingFileFinder'](self.missing_file_records,self.lock,self.engine.authorize_original_recovery)
        return self._file_finder

    def video_queue(self):
        from bulk.sources import source_of
        with self.lock,self.bulk.lock:
            self.bind(check_downloads=True);roots=(self.bulk.current or {}).get('config',{}).get('roots',[])
            self.video_files={};rows=[];assigned={i for g in self.sets().values() for i in g['members']}
            references={r['path']:r for r in self.catalog.values() if r.get('media_type')=='video'}
            for name,item in self.intake_videos.items():
                if not Path(name).is_file():continue
                key=hashlib.sha256(name.encode()).hexdigest()
                self.video_files[key]=Path(name)
                rows.append({'id':key,'name':item['download_name'] or Path(name).name,'source':' · '.join(s['label'] for s in item['sources'].values()),
                    'frame_seconds':references.get(name,{}).get('frame_seconds'),'assigned':item['id'] in assigned})
            for root in roots:
                folder=Path(root)
                if not folder.is_dir() or linked(folder):continue
                for path in folder.rglob('*'):
                    if path.suffix.lower() not in ('.mp4','.webm','.mov','.mkv','.m4v','.avi') or not path.is_file() or linked(path):continue
                    if any('_Duplicate_Review_Quarantine'==p for p in path.parts):continue
                    if str(path) in self.intake_videos:continue
                    identity_path=self.engine.source_move.original(str(path)) if self.engine.source_move else str(path)
                    key=hashlib.sha256(identity_path.encode()).hexdigest();self.video_files[key]=path
                    record=references.get(str(path));source=source_of(str(path),move=self.engine.source_move)
                    rows.append({'id':key,'name':path.name,'source':source.get('label',''),'frame_seconds':record.get('frame_seconds') if record else None,
                        'assigned':bool(record and record['id'] in assigned)})
                    if len(rows)>=10000:break
            notice=video_matches.add_library(self,rows,assigned,references)
            # A Library copy can replace the source row in this queue. Associate
            # the draft by its verified content identity, never just a filename.
            saved={r['sha']:r['id'] for r in references.values()}
            for row in rows:
                linked_media=self.library_videos.get(row['id'])
                digest=linked_media['digest'] if linked_media else references.get(str(self.video_files[row['id']]),{}).get('sha')
                if digest in saved:row['reference_id']=saved[digest]
            return {'revision':self.state()['revision'],'videos':sorted(rows,key=lambda r:(r['assigned'],natural(r['name']))),'notice':notice}

    def _attach_video_receipts(self,record):
        # A Library copy wins the video picker even if the exact download is
        # present. Keep its own path and add only occurrences for these bytes.
        digest=record['sha']
        for origin in self.video_receipts.get(digest,()):
            # Upgrade an otherwise identical pre-marker observation in place.
            for old in record['origins']:
                if {'receipt_sha256':digest,**old}==origin:
                    old.setdefault('receipt_sha256',digest)
                    break
            else:
                record['origins'].append(origin)
            record['sources'].setdefault(origin['key'],origin)

    def video_record(self,path,stamp,digest,result,*,library_key=None):
        from bulk.sources import source_of
        frame_sha=hashlib.sha256(result['image']).hexdigest();frame=self.engine.state_dir/'video-frames'/(frame_sha+'.jpg');frame.parent.mkdir(exist_ok=True);frame.write_bytes(result['image'])
        if library_key:
            source=dict(key=library_key,label='Media Library',kind='library',path=str(path),quarantine=False)
        elif str(path) in self.intake_videos and self.video_receipts.get(digest):
            source=self.video_receipts[digest][0]
        else:
            source=source_of(str(path),move=self.engine.source_move)
        ident='video:'+digest
        record={'id':ident,'sha':digest,'analysis_sha':frame_sha,'path':str(path),'stamp':stamp,'media_type':'video',
            'matching_frame_path':str(frame),'frame_seconds':result['seconds'],'origins':[source],'sources':{source['key']:source},'copies':[],'reference':bool(library_key),'existing_sets':[]}
        self._attach_video_receipts(record)
        return record

    def video_action(self,action,body):
        with self.lock,self.bulk.lock:
            self.bind()
            if body.get('job')!=(self.bulk.current or {}).get('id'):raise ValueError('Collection changed. Reopen videos.')
            if self.job['running']:raise ValueError('Pause analysis before changing its reference frames.')
            if action=='frame':
                revision=self.state()['revision']
                if body.get('revision',revision)!=revision:
                    raise ValueError('Drafts changed. Reopen videos or preview again before choosing a frame.')
            path=getattr(self,'video_files',{}).get(str(body.get('id')))
            if not path or not path.is_file() or linked(path):raise ValueError('Video unavailable. Refresh the video queue.')
            library=getattr(self,'library_videos',{}).get(body['id'])
            scope=self.scope;stamp=stat_key(path)
        preview=action=='step' and body.get('preview') is True
        result=runtime_helpers()['video_frame_data'](path,body.get('seconds',0),self.engine.state_dir/'video-tools',int(body.get('direction',0)),capture=preview or action=='frame')
        if action=='step':
            if preview:
                # Return the exact decoded frame. A browser seek can skip this
                # timestamp on variable-rate video. This does not save a reference.
                with self.lock,self.bulk.lock:
                    if (self.scope!=scope or self.video_files.get(body['id'])!=path or linked(path)
                            or not path.is_file() or stat_key(path)!=stamp):
                        raise ValueError('Video or collection changed. Select the frame again.')
                result['step_key']=video_matches.stepped_frame_key(stamp,result)
                result['preview_jpeg']=base64.b64encode(result.pop('image')).decode('ascii')
            return result
        if action!='frame':raise ValueError('Unknown video action.')
        video_matches.check_stepped_frame(body,stamp,result)
        digest=sha256(path)
        with self.lock,self.bulk.lock:
            if self.scope!=scope or stat_key(path)!=stamp:raise ValueError('Video or collection changed. Select the frame again.')
            if library and (library['path']!=path or library['digest']!=digest):raise ValueError('Library video changed. Refresh the queue.')
            original=self.catalog.get('video:'+digest)
            if 'review_id' in body and (not original or original['id']!=body['review_id'] or body.get('scope')!=scope):
                raise ValueError('The video or draft changed. Preview again before choosing a frame.')
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                state=self.state(db)
                # A saved frame changes the transfer payload even when membership
                # stays identical. Serialize both editors against the preview.
                if revision!=state['revision']:
                    raise ValueError('Drafts changed. Reopen videos or preview again before choosing a frame.')
                record=self.video_record(path,stamp,digest,result,library_key=body['id'] if library else None)
                if original and ('review_id' in body or library):
                    # Playing an exact Library copy must not replace intake evidence.
                    record=dict(original,analysis_sha=record['analysis_sha'],matching_frame_path=record['matching_frame_path'],
                                frame_seconds=record['frame_seconds'])
                ident=record['id']
                db.execute('INSERT OR REPLACE INTO video_references VALUES (?,?,?)',(scope,digest,json.dumps(record)))
                state['suggestion_reference']=ident
                state['revision']+=1
                self.put_state(db,state)
            self.bound=None;self.bind()
            return {'id':ident,'seconds':result['seconds'],'state':self.summary()}
