import copy,json,tempfile,unittest
from test_organizer import fixture
from test_organizer_evidence import add_large_post
from organizer import Organizer
from bulk.workbench import Workbench

class ResumeTests(unittest.TestCase):
 def test_review_navigation_does_not_follow_last_window_to_close(self):
  with tempfile.TemporaryDirectory() as temp:
   _,_,org,ids=fixture(temp)
   def session(ui):return org.mutate('session',{'job':'fixture-job','ui':ui})
   stamp=['fixture-job',org.scope,0,org.image_revision,23,23,'photoshoot']
   here=dict(list='matched',key='one',stamp=json.dumps(stamp),offset=24,visited=10)
   session(dict(savedAt=11,match=here))
   session(dict(savedAt=100,search='other window'))
   self.assertEqual(org.state()['ui']['match']['offset'],24)
   session(dict(savedAt=90,match=dict(here,visited=80,key='two',finished=True,shootsDone=True)))
   session(dict(savedAt=105,match=here,search='latest layout'))
   session(dict(savedAt=110,match=dict(here,stamp=json.dumps(stamp[:2]+[1]+stamp[3:]),visited=109)))
   self.assertEqual(org.state()['ui']['match']['key'],'two')
   self.assertTrue(org.state()['ui']['match']['shootsDone'])
   org.mutate('save',dict(job='fixture-job',revision=0,name='New Set',ids=[ids[3]]))
   self.assertEqual(org.state()['revision'],1)
   session(dict(savedAt=120,match=dict(here,visited=120)))
   self.assertNotIn('match',org.state()['ui'])

 def test_old_draft_write_cannot_erase_a_different_windows_selection(self):
  with tempfile.TemporaryDirectory() as temp:
   _,_,org,ids=fixture(temp)
   form=dict(job='fixture-job',scope=org.scope,revision=0,draft_serial=0,ids=[ids[0]],new_name='My picks')
   saved=org.mutate('draft',form)
   self.assertEqual(org.mutate('draft',form),saved)
   with self.assertRaisesRegex(ValueError,'another window'):
    org.mutate('draft',dict(form,ids=[],new_name=''))
   self.assertEqual(org.state()['selection'],[ids[0]])
   self.assertEqual(org.state()['new_name'],'My picks')
   org.mutate('draft',dict(form,draft_serial=saved['draft_serial'],ids=[ids[1]]))
   self.assertEqual(org.state()['selection'],[ids[1]])

 def test_review_bookmark_is_navigation_only(self):
  place=dict(list='shoots',key='likely:example',stamp='current inventory',latest=False,finished=False,
             shootsDone=False,additionsDone=True)
  prefs=Organizer.session_preferences({'match':dict(place,session='expired',checked_ids=['photo'],action='approve')})
  self.assertEqual(prefs,{'match':place})
  for malformed in (None, 'shoots', dict(place,key='x'*501),dict(place,list='delete'),dict(place,stamp=[])):
   self.assertEqual(Organizer.session_preferences({'match':malformed}),{})

 def test_shoot_inputs_are_inert_and_scoped(self):
  with tempfile.TemporaryDirectory() as temp:
   _,_,org,ids=fixture(temp)
   stamp=['fixture-job',org.scope,0,org.image_revision,23,23,'photoshoot']
   draft=dict(key='likely:example',target='',name='Unfinished',group=ids[:3],picked=ids[:2],members=[])
   def save(version,when,drafts):
    match=dict(list='shoots',key=draft['key'],stamp=json.dumps(version),visited=when,shootDrafts=drafts)
    org.mutate('session',dict(job='fixture-job',ui=dict(savedAt=when,match=match)))
   save(stamp,1,[dict(draft,action='approve_likely',discards=ids,hold_for_review=True,session='expired'),
                 dict(draft,picked='not a list'),dict(draft,group=[{}])])
   self.assertEqual(org.state()['ui']['match']['shootDrafts'],[draft])
   for index in range(4):
    changed=stamp.copy()
    changed[index]='another' if index<2 else 1
    save(changed,2+index,[dict(draft,name='Wrong scope or revision')])
    self.assertEqual(org.state()['ui']['match']['shootDrafts'],[draft])
   save(stamp,10,[])
   save(stamp,9,[draft])
   self.assertNotIn('shootDrafts',org.state()['ui']['match'])

 def test_session_survives_restart_and_stale_saves_without_touching_drafts(self):
  with tempfile.TemporaryDirectory() as temp:
   engine,bulk,org,ids=fixture(temp)
   org.mutate('draft',{'job':'fixture-job','ids':[ids[2]],'new_name':'Unfinished'})
   before=copy.deepcopy(org.state());inventory=copy.deepcopy(bulk.current)
   ui={'tab':'sets','search':'blue','filter':'all','postSort':'most','setFilter':'favorites','setSort':'createdDesc','sourceFilter':'instagram','order':'filename','columns':4,'limit':160,'gridScroll':333,'navScroll':222,'suggestionsScroll':444,'sidebarWidth':650,'sidebarSet':'library:existing','sidebarOffset':60,'relatedOffset':30,'relatedVisible':True,'unassignedOnly':True,'highlight':True,'savedAt':100,'view':{'kind':'set','id':'library:existing','offset':0}}
   org.mutate('session',{'job':'fixture-job','ui':ui})
   self.assertEqual(org.state(),dict(before,ui=ui));self.assertEqual(bulk.current,inventory)
   reopened=Organizer(engine,Workbench(engine));self.assertEqual(reopened.summary()['state']['ui'],ui)
   self.assertTrue(org.mutate('session',{'job':'fixture-job','ui':dict(ui,search='stale',savedAt=99)})['stale'])
   self.assertEqual(org.state()['ui'],ui)
   bulk.current=copy.deepcopy(inventory);bulk.current['id']='alice';bulk.current['config']['roots']=['Alice'];bulk.persist();org.bound=None
   self.assertNotIn('ui',org.summary()['state'])
   with self.assertRaisesRegex(ValueError,'Inventory changed'):org.mutate('session',{'job':'fixture-job','ui':ui})
   org.mutate('session',{'job':'alice','ui':dict(ui,search='Alice',savedAt=101)})
   org.switch_collection({'job':'alice','id':'fixture-job'})
   self.assertEqual(org.state()['ui'],ui)

 def test_unassigned_filter_counts_pages_and_preserves_source_context(self):
  with tempfile.TemporaryDirectory() as temp:
   engine,bulk,org,ids=fixture(temp);add_large_post(bulk,ids);org.bound=None;org.bind()
   params={'ids':[ids[2]]}
   all_results=org.related(params)
   assigned=[i['id'] for i in all_results['images'][:12] if not i['sets']]
   org.mutate('save',{'job':'fixture-job','revision':0,'name':'Assigned elsewhere','ids':assigned})
   before=copy.deepcopy(bulk.current);sets=copy.deepcopy(org.sets())
   all_results=org.related(params);filtered=org.related(dict(params,unassigned_only=True))
   assigned_all={i for g in org.sets().values() for i in g['members']}
   self.assertEqual(len(filtered['images']),30)
   self.assertFalse(assigned_all&{i['id'] for i in filtered['images']})
   self.assertLess(filtered['total'],all_results['total'])
   self.assertEqual(filtered['posts'],all_results['posts']);self.assertEqual(filtered['sets'],all_results['sets'])
   last=org.related(dict(params,unassigned_only=True,offset=999999))
   self.assertEqual(last['offset'],(filtered['total']-1)//30*30)
   self.assertTrue(last['images']);self.assertFalse(any(i['sets'] for i in last['images']))
   self.assertEqual(bulk.current,before);self.assertEqual(org.sets(),sets)
   # Filtering works when a single-image reference or existing destination supplies the seeds.
   for extra in ({'suggestion_reference':ids[3]},{'target':'library:existing'}):
    result=org.related(dict(params,unassigned_only=True,**extra));self.assertFalse(any(i['sets'] for i in result['images']))

if __name__=='__main__':unittest.main()
