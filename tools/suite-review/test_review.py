import hashlib
from pathlib import Path
import tempfile
import unittest
import review

class ReviewTests(unittest.TestCase):
    def test_old_live_reference_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            config=root/'.suite-private/art/reference-library.json'
            config.parent.mkdir(parents=True)
            path=root/'library.json'
            config.write_text(review.json.dumps(dict(file=str(path),store='one')))
            m=dict(id='photo',media_type='image',character_id='a',sha256='a'*64,in_all=False)
            alias=dict(m,id='alias',sha256='b'*64)
            data=dict(_tracking_store='one',media=[m,alias,dict(m,id='copy'),dict(m,id='other',character_id='b',sha256='c'*64)])
            def save():
                path.write_text(review.json.dumps(data))
            save()
            plan=dict(library_character_id='a',items=[dict(id='r',use='check',sha256=m['sha256'],library_media_id=m['id'])])
            stamp=review.reference_check(plan,root)[1]
            self.assertEqual(len(review.reference_pool(root,'a')),3)
            m.update(reference_old=True,reference_change='1')
            save()
            self.assertEqual(review.reference_pool(root,'a'),[alias])
            with self.assertRaisesRegex(ValueError,'Old photo'):
                review.reference_check(plan,root)
            m.update(reference_old=False,reference_change='2')
            alias.update(reference_old=True)
            save()
            self.assertNotEqual(stamp,review.reference_check(plan,root)[1])
            with self.assertRaisesRegex(ValueError,'Old photo'):
                review.reference_check(plan,root,dict(rows=[dict(sha256=m['sha256'],aliases=[alias])]))
            m['sha256']='d'*64
            save()
            with self.assertRaisesRegex(ValueError,'changed'):
                review.reference_check(plan,root)
            data['_tracking_store']='another'
            save()
            with self.assertRaisesRegex(ValueError,'Library changed'):
                review.reference_pool(root,'a')

    def test_grading_and_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows, items, send = [], [], []
            for name,grade in zip('abcd','SABC'):
                (root/name).write_text(name)
                h=review.digest(root/name)
                rows.append(dict(id=name,family=name,sha256=h,why='Visible contour',
                    grades={'face.side':grade,'body.side':'B','face.front':'A'}))
                items.append(dict(subject='demo',id=name,file=name,sha256=h,use='input',
                    role='Profile',avoid='Hair',allows=['identity'],risks=[]))
                send.append({'ref':name,'for':['identity'],'axes':{'identity':'face.side'}})
            book=dict(subject='demo',version=1,axes=list(rows[0]['grades']),rows=rows)
            (root/'book.json').write_text(review.json.dumps(book))
            p=dict(subject='demo',view='side',purpose='turnaround',items=items,send=send[:2])
            with self.assertRaisesRegex(ValueError,'Grade the requested'):
                review.routing(p,root)
            p['grading']=dict(file='book.json',targets=['face.side'])
            def preview(**changes):
                return review.routing(dict(p,**changes),root,preview=True)
            key=preview()['shortlist']
            with self.assertRaisesRegex(ValueError,'decision'):
                review.routing(p,root)
            p['grading']['review']=dict(shortlist=key,decision='Fixture accepts a and b')
            self.assertEqual(len(review.routing(p,root)),2)
            for i in (2,3):
                with self.assertRaisesRegex(ValueError,'is [BC] for'):
                    preview(send=[send[0],send[i]])
            with self.assertRaisesRegex(ValueError,'lacks S'):
                preview(send=[send[1]])
            with self.assertRaisesRegex(ValueError,'primary photo'):
                preview(grading=dict(file='book.json',targets=['body.side']))
            with self.assertRaisesRegex(ValueError,'requested view'):
                preview(view='front')
            with self.assertRaisesRegex(ValueError,'Wrong feature'):
                preview(send=[{'ref':'a','for':['hips'],'axes':{'hips':'face.side'}}],
                        items=[dict(items[0],allows=['hips'])])
            with self.assertRaisesRegex(ValueError,'decision'):
                review.routing(dict(p,send=send[1::-1]),root)
            crop=dict(file='c',sha256=rows[2]['sha256'],source=rows[0]['sha256'],box=[0,0,1,1])
            with self.assertRaisesRegex(ValueError,'different original'):
                preview(send=[dict(send[0],frame=crop),send[1]])
            (root/'crop').write_text('crop')
            crop.update(file='crop',sha256=review.digest(root/'crop'))
            with self.assertRaisesRegex(ValueError,'decision'):
                review.routing(dict(p,send=[dict(send[0],frame=crop),send[1]]),root)
            with self.assertRaisesRegex(ValueError,'duplicate'):
                review.grade_summary(dict(book,rows=rows+rows))
            omitted = dict(book,excluded=[{'sha256':crop['sha256']}])
            (root/'book.json').write_text(review.json.dumps(omitted))
            with self.assertRaisesRegex(ValueError,'Excluded source'):
                preview(send=[dict(send[0],frame=crop),send[1]])
            rows[3]['family']='a'
            (root/'book.json').write_text(review.json.dumps(book))
            with self.assertRaisesRegex(ValueError,'reserved'):
                preview(items=items[:3]+[dict(items[3],use='check')])

    def test_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'x').write_bytes(b'original')
            h=hashlib.sha256(b'original').hexdigest()
            r=dict(subject='t',id='a',file='x',sha256=h,role='eye contour',avoid='scale',
                   risks=['lean'],allows=['identity','headScale'],use='input',family='one')
            p=dict(subject='t',items=[r],send=[{'ref':'a','for':['identity']}],sent=[h])
            self.assertEqual(review.routing(p,root)[0]['source'],h)
            for variant in (dict(subject='other'),dict(use='check'),dict(use='hold'),dict(issue='bad'),dict(allows=['stance'])):
                with self.assertRaises(ValueError):review.routing(dict(p,items=[dict(r,**variant)]),root)
            for variant in (dict(exclude=[h]),dict(sent=['different']),dict(items=[r,dict(r,id='b',sha256='b'*64,use='check')]),
                            dict(send=[{'ref':'a','for':['headScale']}])):
                with self.assertRaises(ValueError):review.routing(dict(p,**variant),root)
            held=root/'.agents/skills/media-suite-character-likeness/references/revision-holds.json'
            held.parent.mkdir(parents=True)
            held.write_text(review.json.dumps({h:'seam'}))
            with self.assertRaises(ValueError):review.routing(p,root)
            result=review.routing(p,root,history=True)[0]
            self.assertTrue(result['history_only'])
            self.assertEqual(result['known_issues'],['seam'])
            for change in (dict(sent=[]),dict(sent=['bad']),dict(exclude=[h])):
                with self.assertRaises(ValueError):review.routing(dict(p,**change),root,history=True)
            held.write_text('{}')
            (root/'x').write_bytes(b'changed')
            with self.assertRaises(ValueError):review.routing(p,root)

    def test_style_does_not_supply_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            locks=root/'.suite-private/art/locks'
            locks.mkdir(parents=True)
            items=[]
            for name in ('model','hair'):
                (root/name).write_bytes(name.encode())
                items.append(dict(subject='t',id=name,file=name,sha256=hashlib.sha256(name.encode()).hexdigest(),
                                  role='fixture',avoid='body changes',risks=[],allows=['identity','style','stance'],use='input'))
            (locks/'t-front.json').write_text(review.json.dumps(dict(subject='t',view='front',base=items[0])))
            plan=dict(subject='t',purpose='hairstyle',items=items,
                      send=[{'ref':'model','for':['identity']},{'ref':'hair','for':['style']}])
            self.assertEqual(len(review.routing(plan,root)),2)
            for guidance in (['identity','style'],['stance']):
                plan['send'][1]['for']=guidance
                with self.assertRaises(ValueError):review.routing(plan,root)
            plan['send'].pop(0)
            plan['send'][0]['for']=['identity']
            with self.assertRaises(ValueError):review.routing(plan,root)

    def test_ratios(self):
        self.assertEqual(review.ratio_values({'hips':[0,0,10,0],'waist':[0,0,4,0]}),{'waist / hips':.4})

    def test_decisions(self):
        row=dict(subject='t',job='one',kind='fit')
        events=[dict(row,attempt=i,result=v) for i,v in enumerate(('technical','revise','pending'))]
        pending=review.decisions(events)[0]
        self.assertEqual(pending['first'],'revise')
        self.assertIsNone(pending['minutes'])
        self.assertIsNone(pending['revisions_to_approval'])
        events[-1]['result']='approved'
        self.assertEqual(review.decisions(events)[0]['revisions_to_approval'],1)
        with self.assertRaises(ValueError):review.decisions(events+events)

    def test_cases(self):
        rows=[dict(id=str(i),kind=k,hashes=['a'*64,'b'*64],expected=bool(i),decision='fixture') for i,k in enumerate(('duplicate','set'))]
        actual=[dict(r,build='sample',match=r['expected']) for r in rows]
        self.assertFalse(review.cases(rows,actual)['failures'])
        for r in actual:r['match']=not r['match']
        self.assertEqual([e['error'] for e in review.cases(rows,actual)['failures']],['false positive','miss'])
        with self.assertRaises(ValueError):review.cases(rows,actual[:1])
        actual[1]['hashes']=['a'*64,'c'*64]
        with self.assertRaises(ValueError):review.cases(rows,actual)

    def test_scope(self):
        self.assertEqual(review.release(['runtime-src/a.py'])['minimum_components'],['runtime','workbench'])
        self.assertEqual(review.release(['tools/suite-review/x'])['minimum_components'],[])
        self.assertTrue(review.release(['unknown'])['check_manually'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for app in ('userscript','standalone'):
                (root/('release-'+app+'.json')).write_text('{"module_sources":{"file":"ui-src/both.js"}}')
            self.assertEqual(review.release(['ui-src/both.js'],root)['minimum_components'],['standalone','userscript'])

if __name__=='__main__':unittest.main()
