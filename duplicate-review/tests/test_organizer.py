import copy, io, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import Engine,sha256,stat_key,fingerprint
from bulk.workbench import Workbench
from bulk.sources import source_of
from organizer import Organizer


def fixture(root):
    root=Path(root);engine=Engine(root/'state');bulk=Workbench(engine);catalog={}
    for n in range(18):
        path=root/'images'/('Post '+str(n//6+1))/(str(n)+'.jpg');path.parent.mkdir(parents=True,exist_ok=True)
        im=Image.new('RGB',(600,900),[(57,91,122),(125,82,65),(73,112,83)][n//6]);draw=ImageDraw.Draw(im)
        draw.rectangle((80+n*7,160,450,750),fill=(180,150+n*3,115));draw.text((30,30),'Photo '+str(n),fill='white');im.save(path)
        digest=sha256(path);source={'key':'post:'+str(n//6+1),'kind':'forum','label':'2025-01-0'+str(n//6+1)+' · Post '+str(n//6+1),'path':str(path),'quarantine':False}
        catalog[digest]={'id':digest,'path':str(path),'stamp':stat_key(path),'sha':digest,'origins':[source],'sources':{source['key']:source},'copies':[],'reference':False,'existing_sets':['existing'] if n<2 else []}
        w,h,ph,mh,sketch=fingerprint(path)
        with engine.db() as db:db.execute('INSERT INTO cache(path,stamp,algorithm,sha,w,h,ph,mh,sketch,size,pixel) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(str(path),stat_key(path),1,digest,w,h,ph,mh,sketch,path.stat().st_size,digest))
    ids=list(catalog);origin={'key':'post:recovered','kind':'forum','label':'Recovered post · no remaining originals','path':str(root/'old-copy.jpg'),'original_path':str(root/'old-copy.jpg'),'quarantine_path':str(root/'quarantine/old-copy.jpg'),'quarantine':True}
    catalog[ids[0]]['origins'].append(origin);catalog[ids[0]]['sources'][origin['key']]=origin
    path=root/'quarantine'/'unresolved.jpg';path.parent.mkdir(exist_ok=True);Image.new('RGB',(600,900),'#513d66').save(path);digest=sha256(path)
    source={'key':'post:1','kind':'forum','label':'2025-01-01 · Post 1','path':str(path),'quarantine':True,'original_path':str(root/'old-unresolved.jpg'),'quarantine_path':str(path)}
    catalog['q:'+digest]={'id':'q:'+digest,'sha':digest,'path':str(path),'stamp':stat_key(path),'quarantine_only':True,'origins':[source],'sources':{source['key']:source},'copies':[]}
    bulk.current={'id':'fixture-job','config':{'roots':[str(root/'images')]},'running':False,'phase':'Duplicate history ready','inventory_complete':True,'inventory_only':True,'source_catalog':catalog,'items':{},'proposals':[],'library_sets':{'existing':{'id':'existing','name':'Existing shoot'}},'inventory':{'unlinked_quarantine':1},'history_matches':{},'issues':[]};bulk.persist()
    org=Organizer(engine,bulk);org.bind()
    # Existing compatible features: no model or image reanalysis is needed.
    for n,ident in enumerate(ids):
        v=np.zeros((3,768),np.float32);v[:,n//6]=1
        with bulk.db() as db:db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)',(ident,org.recipe,v.tobytes()))
    org.load_vectors()
    return engine,bulk,org,ids

def add_review_candidate(bulk,org,ident):
    # Similar enough to surface for manual review, below automatic assignment.
    v=np.zeros((3,768),np.float32)
    v[:,1:3]=2**-.5
    with bulk.db() as db:
        db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)',(ident,org.recipe,v.tobytes()))
    org.load_vectors()

def add_instagram(bulk,ids):
    for n,number in enumerate([10,2,1]):
        for folder in ['IG','IG done']:
            path=rf'C:\collection\{folder}\test_account\P2\P2_{number}.jpg'
            origin={'key':'instagram:test_account:P2','kind':'instagram','label':'test_account / P2','path':path,'original_path':path,'quarantine_path':rf'C:\quarantine\{folder}\P2_{number}.jpg','quarantine':True}
            item=bulk.current['source_catalog'][ids[n]]
            item['origins'].append(origin);item['sources'][origin['key']]=origin
    # The same keepers can have a different filename order in a second post.
    for n,number in enumerate([1,2]):
        origin={'key':'instagram:test_account:P10','kind':'instagram','label':'test_account / P10','path':rf'C:\IG\test_account\P10\P10_{number}.jpg','quarantine':True}
        item=bulk.current['source_catalog'][ids[n]]
        item['origins'].append(origin);item['sources'][origin['key']]=origin
    bulk.persist()


class OrganizerTests(unittest.TestCase):
    def test_confirmed_visual_keeper_follows_saved_set_and_undo(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            old,new=ids[0],ids[7]
            source=Path(org.catalog[old]['path'])
            keeper=org.original_path(new)
            original=org.preview(old,300)
            version=org.image_revision
            moved=Path(temp)/'quarantined.jpg'
            source.rename(moved)
            with engine.db() as db:
                db.execute("INSERT INTO moves(id,src,dst,sha,state,created,keeper_sha,keeper_path) VALUES (?,?,?,?,?,?,?,?)",
                           ('m',str(source),str(moved),old,'moved',1,new,str(keeper)))
            engine.revision+=1
            org.bind(check_downloads=True)
            self.assertNotIn(old,org.catalog)
            self.assertIn(new,org.sets()['library:existing']['members'])
            self.assertIn(new,org.post_ids('post:1'))
            self.assertIn(old,org.hashes(new))
            self.assertNotEqual(version,org.image_revision)
            self.assertNotEqual(original,org.preview(new,300))
            moved.rename(source)
            with engine.db() as db:db.execute("UPDATE moves SET state='restored' WHERE id='m'")
            engine.revision+=1
            org.bind(check_downloads=True)
            self.assertIn(old,org.sets()['library:existing']['members'])
            self.assertNotIn(new,org.post_ids('post:1'))
            self.assertEqual(org.image_revision,version)

    def test_exact_move_keeps_original_post_and_preview(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            ident=ids[0]
            record=copy.deepcopy(org.catalog[ident])
            source=Path(record['path'])
            keeper=Path(temp)/'library.jpg'
            keeper.write_bytes(source.read_bytes())
            quarantine=Path(temp)/'quarantined.jpg'
            source.rename(quarantine)
            with engine.db() as db:
                db.execute("INSERT INTO moves(id,src,dst,sha,state,created,keeper_sha,keeper_path) VALUES (?,?,?,?,?,?,?,?)",
                           ('m',str(source),str(quarantine),ident,'moved',1,ident,str(keeper)))
            self.assertEqual(org.original_path(ident),keeper)
            self.assertTrue(org.preview(ident,400).startswith(b'\xff\xd8'))
            self.assertEqual(org.catalog[ident],record)
            self.assertTrue(quarantine.is_file())
            with engine.db() as db:db.execute("UPDATE moves SET state='restored' WHERE id='m'")
            with self.assertRaisesRegex(ValueError,'could not be verified'):org.preview(ident,400)
            with engine.db() as db:db.execute("UPDATE moves SET state='moved',keeper_sha='different' WHERE id='m'")
            with self.assertRaisesRegex(ValueError,'could not be verified'):org.original_path(ident)
            with engine.db() as db:db.execute("UPDATE moves SET keeper_sha=? WHERE id='m'",(ident,))
            keeper.write_bytes(b'other bytes')
            with self.assertRaisesRegex(ValueError,'could not be verified'):org.preview(ident,400)

    def test_dated_instagram_carousel_order_from_recovered_origins(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            names=['3557829444977182002_4.jpg','3557829444985579989_6.jpg',
                   '3557829444985644244_1.jpg','3557829444993921426_2.jpg',
                   '3557829444993961675_3.jpg','3557829445363133351_5.jpg','100_10.jpg']
            for n,name in enumerate(names):
                origin=source_of(r'C:\SMG\Alice\_Duplicate_Review_Quarantine\batch\Instagram-alice-delish\2025-01-31 - Post DFf8wpaySM6'+'\\'+name)
                item=bulk.current['source_catalog'][ids[n]]
                item['origins'].append(origin);item['sources'][origin['key']]=origin
            key=origin['key']
            # The same surviving image at two carousel positions appears once, at its earliest position.
            later=source_of(r'C:\SMG\Alice\Instagram-alice-delish\2025-01-31 - Post DFf8wpaySM6\1_12.jpg')
            bulk.current['source_catalog'][ids[2]]['origins'].append(later)
            bulk.persist();org.bound=None;before=copy.deepcopy(bulk.current)
            expected=[ids[n] for n in (2,3,4,0,5,1,6)]
            with patch.object(Engine,'start',side_effect=AssertionError('No rescan')),patch.object(Workbench,'start',side_effect=AssertionError('No inventory')),patch('organizer.load_image',side_effect=AssertionError('No image decode')):
                page=org.page('post',key,order='original')
                self.assertEqual(page['ids'],expected)
                self.assertEqual([i['display_name'] for i in page['images']],[names[n] for n in (2,3,4,0,5,1,6)])
                for image in page['images']:
                    self.assertEqual(image['path'],before['source_catalog'][image['id']]['path'])
                    self.assertFalse(image['quarantined'])
                self.assertEqual(org.page('post',key,order='filename')['ids'],ids[:7])
                forum_ids=org.page('post','post:1',order='original')['ids']
                self.assertEqual([i for i in forum_ids if not i.startswith('q:')],ids[:6])
                reopened=Organizer(engine,Workbench(engine))
                self.assertEqual(reopened.page('post',key,order='original')['ids'],expected)
                self.assertEqual(reopened.summary()['indexed'],18)
            self.assertEqual(bulk.current,before)

    def test_categories_create_cache_assign_export_and_undo_without_library_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            library={'characters':[{'id':'owner','name':'Mikayla','set_categories':[{'id':'blue','name':'Blue outfits'}]}]}
            bulk.current['library_sets']['existing']['categories']=['blue']
            with patch.object(engine.library,'request',return_value=library) as request:
                org.category_action('load_categories',{'job':'fixture-job'})
                request.assert_called_once_with('/api/library')
            local=org.category_action('create_category',{'job':'fixture-job','name':' Swimwear '})['category']
            self.assertEqual(org.category_action('create_category',{'job':'fixture-job','name':'swimwear'})['category']['id'],local['id'])
            org.mutate('draft',{'job':'fixture-job','ids':[ids[2]],'new_categories':['blue',local['id']]})
            org.mutate('save',{'job':'fixture-job','revision':0,'name':'New Shoot','ids':[ids[2]]})
            group=next(g for g in org.sets().values() if g['name']=='New Shoot');target=group['id'];created=group['created']
            org.mutate('save',{'job':'fixture-job','revision':1,'target':target,'ids':[ids[3]]})
            self.assertEqual(org.sets()[target]['categories'],['blue',local['id']])
            self.assertEqual(org.sets()[target]['created'],created)
            org.mutate('set_details',{'job':'fixture-job','revision':2,'target':target,'colors':['White'],'categories':[]})
            self.assertEqual(org.sets()[target]['categories'],[])
            self.assertEqual(org.sets()[target]['created'],created)
            org.mutate('undo',{'job':'fixture-job','revision':3})
            reopened=Organizer(engine,bulk);exported=reopened.export()
            self.assertEqual(next(g for g in exported['sets'] if g['id']==target)['categories'],['blue',local['id']])
            self.assertEqual(exported['category_catalog']['character_id'],'owner')
            self.assertTrue(any(c['id']==local['id'] for c in exported['category_catalog']['categories']))
            reopened.mutate('set_details',{'job':'fixture-job','revision':4,'target':'library:existing','categories':[local['id']]})
            self.assertEqual(bulk.current['library_sets']['existing']['categories'],['blue'])
            self.assertNotIn('created',reopened.sets()['library:existing'])
            with self.assertRaises(ValueError):reopened.mutate('set_details',{'job':'fixture-job','revision':5,'target':target,'categories':['unrelated']})

    def test_creation_dates_are_immutable_and_legacy_dates_stay_unknown(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            with org.db() as db:
                db.execute('INSERT INTO sets VALUES (?,?,?)',(org.scope,'old',json.dumps({'id':'old','name':'Old shoot','members':[ids[2]],'updated':100})))
            org.mutate('set_details',{'job':'fixture-job','revision':0,'target':'old','colors':['White'],'categories':[]})
            self.assertNotIn('created',org.sets()['old'])
            org.mutate('save',{'job':'fixture-job','revision':1,'target':'old','ids':[ids[3]]})
            self.assertNotIn('created',org.sets()['old'])
            with patch('organizer.time.time',return_value=200):org.mutate('save',{'job':'fixture-job','revision':2,'name':'New','ids':[ids[4]]})
            target=next(g['id'] for g in org.sets().values() if g['name']=='New')
            with patch('organizer.time.time',return_value=300):org.mutate('set_colors',{'job':'fixture-job','revision':3,'target':target,'colors':['Blue']})
            self.assertEqual(org.sets()[target]['created'],200)
            self.assertEqual(org.sets()[target]['updated'],300)
            org.mutate('remove',{'job':'fixture-job','revision':4,'target':target,'ids':[ids[4]]})
            self.assertEqual(org.sets()[target]['created'],200)
            org.mutate('undo',{'job':'fixture-job','revision':5})
            self.assertEqual(org.sets()[target]['created'],200)

    def test_suggested_additions_include_saved_set_names_and_refresh_after_undo(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            def suggestions(organizer):
                return {i['id']:i for i in organizer.related({'ids':[ids[2]]})['images']}
            initial=suggestions(org)
            self.assertEqual(initial[ids[0]]['sets'],['Existing shoot'])
            self.assertEqual(initial[ids[3]]['sets'],[])
            body={'job':'fixture-job','revision':0,'name':'Second Shoot','ids':[ids[0],ids[3]]}
            warning=org.mutate('save',body)
            org.mutate('save',dict(body,membership_confirmation=warning['membership_confirmation']))
            reopened=Organizer(engine,bulk)
            saved=suggestions(reopened)
            self.assertEqual(saved[ids[0]]['sets'],['Second Shoot'])
            self.assertEqual(saved[ids[3]]['sets'],['Second Shoot'])
            self.assertEqual(saved[ids[4]]['sets'],[])
            self.assertEqual(list(saved),list(initial))
            reopened.mutate('undo',{'job':'fixture-job','revision':1})
            self.assertEqual(suggestions(reopened),initial)

    def test_second_set_membership_requires_specific_confirmation_and_noops_do_not_warn(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);before=org.state();sets=copy.deepcopy(org.sets())
            body={'job':'fixture-job','revision':0,'name':'Second Shoot','ids':[ids[0],ids[2]]}
            warning=org.mutate('save',body)
            self.assertTrue(warning['confirmation_required'])
            self.assertEqual([r['id'] for r in warning['conflicts']],[ids[0]])
            self.assertEqual(warning['conflicts'][0]['sets'],[{'id':'library:existing','name':'Existing shoot'}])
            self.assertEqual(org.state(),before);self.assertEqual(org.sets(),sets)
            # A confirmation for a different selection must not bypass the check.
            stale=org.mutate('save',dict(body,ids=[ids[0]],membership_confirmation=warning['membership_confirmation']))
            self.assertTrue(stale['confirmation_required']);self.assertEqual(org.state(),before)
            result=org.mutate('save',dict(body,membership_confirmation=warning['membership_confirmation']))
            self.assertEqual(len(result['sets']),2)
            # Re-select an image that still belongs to this destination.
            result=org.mutate('save',{'job':'fixture-job','revision':1,'target':'library:existing','ids':[ids[1]]})
            self.assertNotIn('confirmation_required',result)
            self.assertEqual(org.sets()['library:existing']['members'].count(ids[1]),1)
            local=next(g for g in org.sets().values() if g['name']=='Second Shoot')
            warning=org.mutate('save',{'job':'fixture-job','revision':2,'target':'library:existing','ids':[ids[2]]})
            self.assertEqual(warning['conflicts'][0]['sets'][0]['id'],local['id'])

    def test_set_color_descriptors_save_edit_preserve_export_and_undo(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            bulk.current['library_sets']['existing']['colors']=['Blue','white'];bulk.persist()
            org.mutate('draft',{'job':'fixture-job','ids':[ids[2]],'new_colors':[' Red ','white','Red','']})
            org.mutate('save',{'job':'fixture-job','revision':0,'name':'Colored Shoot','ids':[ids[2]]})
            group=next(g for g in org.sets().values() if g['name']=='Colored Shoot');target=group['id']
            self.assertEqual(group['colors'],['Red','White'])
            org.mutate('save',{'job':'fixture-job','revision':1,'target':target,'ids':[ids[3]]})
            self.assertEqual(org.sets()[target]['colors'],['Red','White'])
            org.mutate('set_colors',{'job':'fixture-job','revision':2,'target':target,'colors':[]})
            self.assertEqual(org.sets()[target]['colors'],[])
            org.mutate('undo',{'job':'fixture-job','revision':3})
            reopened=Organizer(engine,Workbench(engine));reopened.summary()
            self.assertEqual(reopened.sets()[target]['colors'],['Red','White'])
            self.assertEqual(set(reopened.sets()[target]['members']),set(ids[2:4]))
            exported=next(g for g in reopened.export()['sets'] if g['id']==target)
            self.assertEqual(exported['colors'],['Red','White'])
            reopened.mutate('save',{'job':'fixture-job','revision':4,'target':'library:existing','ids':[ids[4]]})
            self.assertEqual(reopened.sets()['library:existing']['colors'],['Blue','White'])
            reopened.mutate('set_colors',{'job':'fixture-job','revision':5,'target':'library:existing','colors':['Green']})
            self.assertEqual(bulk.current['library_sets']['existing']['colors'],['Blue','white'])
            reopened.mutate('undo',{'job':'fixture-job','revision':6})
            self.assertEqual(reopened.sets()['library:existing']['colors'],['Blue','White'])
            with self.assertRaises(ValueError):reopened.mutate('set_colors',{'job':'fixture-job','revision':7,'target':target,'colors':'invalid'})

    def test_discard_filters_every_view_and_known_copies_survives_inventory_and_restores(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);alias='a'*64
            bulk.current['source_catalog'][ids[0]]['copies']=[{'sha':alias,'path':'old-copy.jpg'}]
            before=copy.deepcopy(bulk.current);original=Path(org.catalog[ids[0]]['path']).read_bytes()
            org.mutate('discard',{'job':'fixture-job','revision':0,'ids':[ids[0]]})
            self.assertNotIn(ids[0],org.page('post','post:1')['ids'])
            self.assertNotIn(ids[0],org.sets()['library:existing']['members'])
            self.assertNotIn(ids[0],[i['id'] for i in org.related({'ids':[ids[1]]})['images']])
            self.assertEqual(org.page('discarded','discarded')['ids'],[ids[0]])
            with self.assertRaises(ValueError):org.valid_ids([ids[0]])
            self.assertEqual(Path(org.catalog[ids[0]]['path']).read_bytes(),original)
            self.assertEqual(bulk.current,before)
            org.mutate('undo',{'job':'fixture-job','revision':1})
            self.assertIn(ids[0],org.page('post','post:1')['ids'])
            org.mutate('discard',{'job':'fixture-job','revision':2,'ids':[ids[0]]})
            bulk.current['id']='replacement-job'
            other=copy.deepcopy(bulk.current['source_catalog'][ids[0]])
            other.update(id=alias,sha=alias,copies=[])
            bulk.current['source_catalog'][alias]=other;bulk.persist()
            reopened=Organizer(engine,Workbench(engine));reopened.summary()
            self.assertTrue({ids[0],alias}<=reopened.discarded)
            reopened.mutate('restore_discard',{'job':'replacement-job','revision':3,'ids':[ids[0]]})
            self.assertFalse(reopened.discarded)
            self.assertIn(ids[0],reopened.sets()['library:existing']['members'])

    def test_unsorted_remaining_is_post_scoped_excludes_assigned_and_undo_survives_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);add_instagram(bulk,ids);org.bound=None;before=copy.deepcopy(bulk.current)
            result=org.mutate('unsort',{'job':'fixture-job','revision':0,'post':'post:1','remaining':True})
            self.assertEqual(result['unsorted_count'],4)
            self.assertEqual(set(org.page('unsorted','unsorted')['ids']),set(ids[2:6]))
            self.assertIn(ids[2],org.page('post','instagram:test_account:P2')['ids'])
            self.assertNotIn(ids[2],org.page('post','post:1')['ids'])
            self.assertIn(ids[0],org.page('post','post:1')['ids'])
            org2=Organizer(engine,Workbench(engine));self.assertEqual(org2.summary()['unsorted_count'],4)
            org2.mutate('undo',{'job':'fixture-job','revision':1});self.assertIn(ids[2],org2.page('post','post:1')['ids'])
            with self.assertRaisesRegex(ValueError,'not assigned'):org2.mutate('unsort',{'job':'fixture-job','revision':2,'post':'post:1','ids':[ids[0]]})
            org2.mutate('unsort',{'job':'fixture-job','revision':2,'post':'post:1','ids':[ids[2]]})
            org2.mutate('restore_unsorted',{'job':'fixture-job','revision':3,'ids':[ids[2]]})
            self.assertEqual(org2.summary()['unsorted_count'],0)
            self.assertEqual(bulk.current,before)

    def test_reference_cap_includes_newest_and_destination_members_and_mixed_dump_not_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            org.vector_ids=ids;org.matrix=np.eye(len(ids),dtype=np.float32)
            org.vector_by_id=dict(zip(ids,org.matrix))
            scores=org.scores(ids[:17]);self.assertAlmostEqual(scores[ids[16]],1)
            self.assertEqual(sum(v>.5 for v in scores.values()),12)
            with patch.object(org,'scores',wraps=org.scores) as scored:
                r=org.related({'ids':[ids[16]],'target':'library:existing'})
                self.assertEqual(scored.call_args.args[0],[ids[0],ids[1],ids[16]])
                self.assertFalse({ids[0],ids[1],ids[16]} & {i['id'] for i in r['images']})
            org.posts['forum:smg:603571']={'ids':[ids[0],ids[8]],'label':'Mixed dump','id':'forum:smg:603571'}
            for ident in (ids[0],ids[8]):org.catalog[ident]['sources']['forum:smg:603571']={}
            r=org.related({'ids':[ids[0]]})
            self.assertNotIn(ids[8],[i['id'] for i in r['images']])
            self.assertNotIn('forum:smg:603571',[p['id'] for p in r['posts']])
            org.matrix[8]=org.matrix[0]
            self.assertIn(ids[8],[i['id'] for i in org.related({'ids':[ids[0]]})['images']])

    def test_sidebar_preview_does_not_replace_saved_main_view(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            org.page('post','post:1',order='filename');before=org.state()
            preview=org.page('set','library:existing',remember=False)
            self.assertEqual(set(preview['ids']),set(ids[:2]));self.assertEqual(org.state(),before)

    def test_original_post_order_uses_keepers_without_inventory_or_image_reads(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);add_instagram(bulk,ids);org.bound=None
            before=copy.deepcopy(bulk.current)
            with patch.object(Engine,'start',side_effect=AssertionError('No rescan')),patch.object(Workbench,'start',side_effect=AssertionError('No inventory')),patch('organizer.load_image',side_effect=AssertionError('No image decode')):
                ig=[p for p in org.summary()['posts'] if p['kind']=='instagram']
                self.assertEqual(len(ig),2)
                self.assertEqual(next(p for p in ig if p['id'].endswith(':P2'))['count'],3)
                page=org.page('post','instagram:test_account:P2',order='original')
                self.assertEqual(page['ids'],[ids[2],ids[1],ids[0]])
                self.assertEqual([i['display_name'] for i in page['images']],['P2_1.jpg','P2_2.jpg','P2_10.jpg'])
                for image in page['images']:
                    self.assertEqual(image['path'],before['source_catalog'][image['id']]['path'])
                    self.assertFalse(image['quarantined'])
                second=org.page('post','instagram:test_account:P10',order='original')
                self.assertEqual(second['ids'],ids[:2])
                by_keeper=org.page('post','instagram:test_account:P2',order='filename')
                self.assertEqual(by_keeper['ids'],ids[:3])
                body={'job':'fixture-job','revision':0,'name':'IG Shoot','ids':page['ids']}
                warning=org.mutate('save',body)
                org.mutate('save',dict(body,membership_confirmation=warning['membership_confirmation']))
                saved=next(g for g in org.sets().values() if g['name']=='IG Shoot')
                self.assertEqual(set(saved['members']),set(ids[:3]))
                reopened=Organizer(engine,Workbench(engine))
                self.assertEqual(reopened.page('post','instagram:test_account:P2',order='original')['ids'],page['ids'])
            self.assertEqual(bulk.current,before)

    def test_saved_inventory_drafts_and_undo_survive_reopen_without_scan(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);before=copy.deepcopy(bulk.current)
            with patch.object(Engine,'start',side_effect=AssertionError('No rescan')),patch.object(Workbench,'start',side_effect=AssertionError('No inventory')),patch('organizer.load_image',side_effect=AssertionError('No image decode')):
                state=org.summary();self.assertEqual(state['images'],18);self.assertEqual(state['indexed'],18)
                recovered=org.page('post','post:recovered');self.assertEqual(recovered['ids'],[ids[0]])
                self.assertFalse(recovered['images'][0]['quarantined'])
                org.mutate('draft',{'job':'fixture-job','ids':[ids[2]],'target':''})
                result=org.mutate('save',{'job':'fixture-job','revision':0,'name':'My shoot','ids':[ids[2],ids[3]]})
                self.assertEqual(len(result['sets']),2)
                org2=Organizer(Engine(Path(temp)/'state'),Workbench(engine));reopened=org2.summary()
                self.assertEqual(reopened['state']['revision'],1);self.assertEqual(reopened['indexed'],18)
                self.assertEqual(reopened['state']['view']['id'],'post:recovered')
                org2.mutate('undo',{'job':'fixture-job','revision':1});self.assertEqual(len(org2.sets()),1)
                self.assertEqual(org2.state()['selection'],[ids[2],ids[3]])
                self.assertEqual(org2.index()['remaining'],0)
            self.assertEqual(bulk.current,before)

    def test_quarantine_is_evidence_and_rejects_stale_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);q=next(i for i in org.catalog if i.startswith('q:'))
            with self.assertRaisesRegex(ValueError,'surviving'):org.mutate('save',{'job':'fixture-job','revision':0,'name':'Bad','ids':[q]})
            with self.assertRaisesRegex(ValueError,'another window'):org.mutate('save',{'job':'fixture-job','revision':99,'name':'Bad','ids':[ids[0]]})
            result=org.related({'ids':[ids[0]]});self.assertIn('post:recovered',[p['id'] for p in result['posts']]);self.assertTrue(result['sets']);self.assertNotIn(q,[i['id'] for i in result['images']])
            target=result['images'][0]['id'];org.mutate('reject',{'job':'fixture-job','revision':0,'ids':[target],'context':result['context']})
            self.assertNotIn(target,[i['id'] for i in org.related({'ids':[ids[0]]})['images']])

    def test_thumbnail_reuses_disk_cache_across_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);first=org.preview(ids[0],1000)
            with patch('organizer.load_image',side_effect=AssertionError('Cached thumbnail must not decode again')):
                self.assertEqual(Organizer(engine,bulk).preview(ids[0],1000),first)
            image=Image.open(io.BytesIO(first));self.assertEqual(image.size,(600,900))

    def test_saved_library_additions_preserve_members_and_no_files_change(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);before={i:Path(r['path']).read_bytes() for i,r in org.catalog.items()}
            result=org.mutate('save',{'job':'fixture-job','revision':0,'target':'library:existing','ids':[ids[3]]})
            g=next(g for g in result['sets'] if g['id']=='library:existing');self.assertEqual(set(g['members']),{ids[0],ids[1],ids[3]})
            self.assertEqual({i:Path(r['path']).read_bytes() for i,r in org.catalog.items()},before)
            self.assertEqual(bulk.current['library_sets']['existing']['name'],'Existing shoot')

    def test_library_slot_refreshes_thumbnail_and_only_reindexes_replacement(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp)
            ident=ids[0]
            old=bulk.current['source_catalog'][ident]
            mid='a'*32
            path=Path(old['path'])
            before=org.preview(ident,400)
            old.update(reference=True,path=str(path.with_name(mid+'_missing.jpg')))
            new=path.with_name(mid+'_replacement.jpg')
            Image.new('RGB',(700,900),'blue').save(new)
            bulk.current['config'].update(character_id='owner',library_instance='instance')
            row=dict(id=mid,character_id='owner',sha=sha256(new),path=str(new),set_ids=['existing'])
            snapshot=('owner','instance',dict(files=[row],sets=[],library_id='library'))
            cache=engine.state_dir/'bulk-models'/'.outfit-search'
            cache.mkdir(parents=True,exist_ok=True)
            for name in ('fashion-siglip.onnx','dinov2-base.onnx'):(cache/name).touch()
            with patch.object(org,'index') as refresh:
                org.summary(placement=snapshot)
                org.summary(placement=snapshot)
                refresh.assert_called_once_with(only=[ident])
            self.assertEqual(org.original_path(ident),new)
            self.assertNotEqual(org.preview(ident,400),before)
            self.assertIn(ident,org.sets()['library:existing']['members'])
            self.assertIn(ident,org.post_ids('post:1'))
            self.assertNotIn(ident,org.vector_by_id)
            self.assertIn(ident,org.hashes(ident))

    def test_visual_analysis_resumes_only_missing_features(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,org,ids=fixture(temp);before=copy.deepcopy(bulk.current)
            with bulk.db() as db:db.execute('DELETE FROM vectors')
            org.load_vectors();encoded=[]
            class FakeEncoder:
                def __init__(self,store):pass
                def _prepare(self,ident):pass
                def _prepare_scene(self,ident):pass
                def _encode(self,path):
                    encoded.append(str(path))
                    if len(encoded)==2:org.cancel.set()
                    return np.ones(768,np.float32)
                def _encode_scene(self,path):return np.ones((2,768),np.float32)
            org.encoder_type=FakeEncoder
            org.index();org.thread.join(10)
            self.assertFalse(org.job['running']);self.assertEqual(len(org.vector_by_id),2)
            self.assertEqual(org.job['done'],2)
            self.assertIsNone(org.job['eta_seconds'])  # No ticking ETA while paused.
            org.index();org.thread.join(10)
            self.assertEqual(len(encoded),18);self.assertEqual(len(set(encoded)),18)
            self.assertEqual(len(org.vector_by_id),18);self.assertEqual(org.job['total'],16)
            self.assertEqual(org.job['eta_seconds'],0);self.assertEqual(bulk.current,before)

if __name__=='__main__':unittest.main()
