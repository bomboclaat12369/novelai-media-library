"""Focused checks for the calendar, settlement and optional local reader."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from game import engagement, engine, migrations, story_reader
from game.catalog import demo_catalog
from game.store import GameStore


class FirstWeek(unittest.TestCase):
    def setUp(self):
        self.catalog = demo_catalog()
        self.team = list(self.catalog['people'])[:2]
        self.start = engine.new_game(self.catalog,self.team,seed=81)

    def command(self,state,action,**body):
        return engine.command(state,self.catalog,action,body)

    def book(self,state,route,term='standard'):
        owner=self.team[1]
        stage=engagement.current(state)
        offer=stage['terms'][term] if stage else engagement.step_offer(route,0,term,False)
        shifts=engagement.coverage(state,owner,offer['role'])
        return self.command(state,'engagement',owner=owner,route=route,term=term,shifts=shifts)

    def finish(self,state):
        return self.command(self.command(state,'start'),'finish')

    def test_calendar_branches_earn_once_and_keep_assignments(self):
        paths=[]
        for route in ('host','talent'):
            s=copy.deepcopy(self.start)
            for day in range(1,8):
                if day in (1,3,7):
                    s=self.book(s,route,'album' if day==7 else 'standard')
                    migrations.validate(s,self.catalog)
                    with self.assertRaises(engine.RuleError):
                        self.book(s,route)
                elif day==2:
                    for p in self.team:
                        s=self.command(s,'plan',owner=p,role='rest')
                s=self.finish(s)
                migrations.validate(s,self.catalog)
            w=s['engagement']
            self.assertEqual([r['day'] for r in w['receipts']],[1,3,7])
            self.assertTrue(all(r['met'] for r in w['receipts']))
            self.assertIsNone(engagement.current(s))
            self.assertIn('weekend_album',s['milestones'])
            self.assertEqual(s['people'][self.team[1]]['role'],'rest')
            self.assertIn({'source':'milestone','milestone':'weekend_album','amount':1},s['reports'][-1]['voucher_rewards'])
            paths.append([r['role'] for r in w['receipts']])
        self.assertEqual(paths,[['lounge']*3,['train','room','room']])

    def test_missed_shift_opens_rehearsal(self):
        s=self.book(self.start,'host')
        s=self.command(s,'plan',owner=self.team[1],role='rest')
        s=self.finish(s)
        self.assertFalse(s['engagement']['receipts'][0]['met'])
        self.assertEqual(engagement.current(s)['terms']['standard']['role'],'train')
        self.assertNotIn('stretch',engagement.current(s)['terms'])

    def test_export_restore_on_a_booked_date(self):
        s=self.finish(self.book(self.start,'talent'))
        s=self.command(s,'reading_place',episode=0,paragraph=2,complete=True)
        s=self.finish(s)
        s=self.command(self.book(s,'talent'),'start')
        with tempfile.TemporaryDirectory() as folder:
            store=GameStore(Path(folder)/'initial.sqlite3',self.catalog)
            doc=store.export()
            doc['save']={'revision':1,'state':s}
            restored=store.restore(doc)
            reopened=GameStore(restored.path,self.catalog).read()['state']
            for key in ('engagement','reading','contracts','people','cash','owned'):
                self.assertEqual(reopened[key],s[key])
            finished=self.command(reopened,'finish')
            self.assertEqual(len(finished['engagement']['receipts']),2)
            self.assertEqual(finished['engagement']['receipts'][-1]['paid'],55)

    def test_recommended_rest_only_lasts_one_shift(self):
        s=copy.deepcopy(self.start)
        first,second=self.team
        s['people'][first]['energy']=19
        s=self.command(s,'plan',owner=second,role='train')
        before={p:(w['role'],w['card']) for p,w in s['people'].items()}
        self.assertEqual(engine.suggested_rest(s),[first])
        with self.assertRaises(engine.RuleError):
            self.command(s,'next_choice',rest=[second])
        s=self.command(s,'next_choice',rest=[first],day=s['day'])
        if s['night']:
            migrations.validate(s,self.catalog)
            s=self.command(s,'finish')
        self.assertEqual(s['reports'][-1]['assignments'],{first:'rest',second:'train'})
        self.assertEqual(before,{p:(w['role'],w['card']) for p,w in s['people'].items()})
        self.assertEqual(engine.suggested_rest(s),[])
        with self.assertRaises(engine.RuleError):
            self.command(s,'next_choice',day=1)

    def test_suggestion_honors_signed_work_and_promised_coverage(self):
        s=copy.deepcopy(self.start)
        first,second=self.team
        s.update(day=7,cash=3000)
        s['totals']['services']=30
        s=self.command(s,'department',kind='studio')
        s=self.command(s,'schedule',department='studio',kind='portrait',owner=first)
        s=self.book(s,'host')
        for worker in s['people'].values():
            worker['energy']=20
        self.assertEqual(engine.suggested_rest(s),[])
        s=self.command(s,'start')
        self.assertEqual(s['night']['assignments'],{first:'studio',second:'lounge'})

    def test_fast_play_matches_manual_declines(self):
        self.start=engine.new_game(self.catalog,self.team,seed=1)
        s=self.command(self.start,'routine_orders',pass_extras=True)
        fast=self.command(s,'next_choice')
        stops=0
        while fast['night']:
            n=fast['night']
            d=next(x for x in n['decisions'] if not x['choice'] and x['at']<=n['elapsed']<x['until'])
            self.assertFalse(d.get('meeting_id'));stops+=1
            fast=self.command(fast,'decision',decision=d['id'],choice='decline')
            if fast['night']: fast=self.command(fast,'next_choice')
        slow=self.command(self.start,'start')
        while slow['night']:
            slow=self.command(slow,'advance',seconds=300,stop_at_decision=True)
            if slow['night']:
                n=slow['night']
                d=next(x for x in n['decisions'] if not x['choice'] and x['at']<=n['elapsed']<x['until'])
                slow=self.command(slow,'decision',decision=d['id'],choice='decline')
        self.assertGreater(stops,0)
        for k in ('cash','people','owned','totals'):
            self.assertEqual(fast[k],slow[k])

    def test_verbatim_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder);raw='First — note.\r\nSecond paragraph.\r\nunused'.encode()
            (f/'text').write_bytes(raw)
            stop=raw.index(b'\r\nunused'); split=raw.index(b'\r\n')
            digest=lambda data:hashlib.sha256(data).hexdigest()
            episodes=[dict(label='Test',paragraphs=[dict(start=a,end=b,sha256=digest(raw[a:b]))])
                      for a,b in ((0,split),(split+2,stop))]
            idx=json.dumps(dict(source_sha256=digest(raw),canonical_end_exclusive=stop,episodes=episodes)).encode()
            (f/'idx').write_bytes(idx)
            cfg=f/'config';cfg.write_text(json.dumps(dict(index=str(f/'idx'),source=str(f/'text'),index_sha256=digest(idx))))
            self.assertEqual(story_reader.load(cfg,1,0)['paragraphs'],[raw[:split].decode()])
            self.assertEqual(story_reader.load(cfg,1,1),{'status':'locked'})
            (f/'text').write_bytes(raw+b'!')
            self.assertEqual(story_reader.load(cfg,1,0),{'status':'unverified'})
            self.assertEqual(story_reader.load(None,1,0),{'status':'missing'})
