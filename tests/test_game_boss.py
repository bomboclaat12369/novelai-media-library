"""The rare package must settle once and keep legacy timelines readable."""
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from game import bookings, engine, migrations, story_reader, wardrobe
from game.catalog import demo_catalog
from game.store import GameStore


class BossBooking(TestCase):
    def setUp(self):
        self.catalog = demo_catalog()
        self.initial = engine.new_game(self.catalog, ['demo-0','demo-1'], 61)

    def action(self, state, action, **body):
        return engine.command(state, self.catalog, action, body)

    def test_included_round_restores_and_pays_once(self):
        with patch.object(bookings, 'BOSS_CHANCE', 0):
            ordinary = self.action(self.initial, 'start')
        s = self.action(self.initial, 'start')
        n = s['night']
        visit = n['meetings']['demo-0']
        self.assertEqual(n['revenue'], ordinary['night']['revenue'] + 80)
        self.assertEqual(n['earnings']['demo-0'], n['revenue'])
        self.assertEqual(n['energy_spent']['demo-0'], ordinary['night']['energy_spent']['demo-0'] + 12)
        self.assertEqual(s['people']['demo-0']['energy'], ordinary['people']['demo-0']['energy'] - 12)
        self.assertEqual(n['served'],1)
        self.assertFalse(visit['paid_extras'])
        boundary = next(p['start'] for p in visit['segments'] if p['cycle']==2)
        s = self.action(s,'advance',seconds=boundary)
        self.assertEqual(s['night']['meetings']['demo-0']['finish_count'],1)
        with TemporaryDirectory() as tmp:
            store = GameStore(Path(tmp)/'fixture.sqlite3',self.catalog)
            doc = store.export()
            doc['save'] = {'revision':1,'state':s}
            restored = store.restore(doc).read()['state']
            self.assertEqual(restored['night']['revenue'], s['night']['revenue'])
            result = self.action(restored,'finish')
            report = result['reports'][-1]
            self.assertEqual(report,self.action(s,'finish')['reports'][-1])
            self.assertEqual(report['revenue'],sum(report['earnings'].values()))
            boss, = [m for m in report['booking_history'] if m.get('boss')]
            self.assertEqual(boss['finish_count'],2)
            self.assertEqual(boss['value'],boss['boss']['regular_price']+80)
            self.assertEqual(boss['segments'][-1]['slot'],'meeting.complete')
            self.assertFalse(any(d.get('meeting_id')==boss['id'] for d in report['decisions']))
            migrations.validate(result,self.catalog)
            boss['boss']['bonus'] += 1
            with self.assertRaises(engine.RuleError):
                migrations.validate(result,self.catalog)

    def test_low_energy_late_arrivals_and_legacy_nights(self):
        self.initial['people']['demo-0']['energy']=19
        s = self.action(self.initial,'start')
        self.assertNotIn('boss',s['night']['meetings']['demo-0'])
        s['people']['demo-0']['energy']=100
        m = s['night']['meetings']['demo-0']
        m['end']=s['night']['duration']-1
        self.assertFalse(bookings.book_boss(s,m))
        with patch.object(bookings,'BOOKING_RULES_VERSION',6):
            s=self.action(self.initial,'start')
        self.assertNotIn('boss',s['night']['meetings']['demo-0'])
        migrations.validate(self.action(s,'finish'),self.catalog)

    def test_one_boss_per_night(self):
        with patch.object(bookings,'BOSS_CHANCE',1):
            s=self.action(self.initial,'start')
            result=self.action(s,'finish')
            self.assertEqual(sum('boss' in m for m in result['reports'][-1]['booking_history']),1)
            migrations.validate(result,self.catalog)

    def test_credit_existing_read_receipts(self):
        self.assertFalse(story_reader.rewards(self.initial,wardrobe.OUTFITS)[0]['earned'])
        self.initial['reading']={'read':[0,1,2],'place':[2,0]}
        self.assertTrue(story_reader.rewards(self.initial,wardrobe.OUTFITS)[0]['earned'])
        with self.assertRaises(engine.RuleError):
            story_reader.check_completion(None,self.initial,{'episode':2,'complete':True,'paragraph':0})
