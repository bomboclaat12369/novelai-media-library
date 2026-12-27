"""One explicit post at a time on a byte-checked Library video."""
import copy
import json
import os
import shutil
import sqlite3
import threading
import unittest
import zipfile
from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import test_runtime_stability as fixtures

R = fixtures.RUNTIME
Store = R['LibraryStore']
Journal = R['TrackingJournal']


class VideoPosts(unittest.TestCase):
    def setUp(self):
        fixtures.RuntimeStabilityTests.setUp(self)
        self.addCleanup(fixtures.RuntimeStabilityTests.tearDown, self)
        self.owner = self.character['id']
        self.mid = self.video(b'first')
        self.path = self.store.media_path(self.mid)[0]

    def video(self, raw, source=None):
        item, _ = self.store.import_bytes(raw, '2025-05-01 clip.mp4', self.owner, [],
                                          source or {'kind':'local'}, 'video/mp4')
        return item['id']

    def body(self, mid=None, action='record', **details):
        state = self.store.video_posts(mid or self.mid)
        body = {k:state[k] for k in ('revision','sha256','character_id')}
        if action != 'withdraw':
            body.update(site='smg',post_id='514',post_date='2021-06-25',verified=True)
        return dict(body, action=action, **details)

    def edit(self, mid=None, **fields):
        return self.store.change_video_post(mid or self.mid, self.body(mid, **fields))

    def test_loopback_contract_and_all_sites(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), R['MediaHandler']) as server:
            server.store = self.store
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def call(body=None, status=200, origin=None):
                with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
                    client.request('GET' if body is None else 'POST', '/api/media/'+self.mid+'/video-posts',
                                   None if body is None else json.dumps(body),
                                   {'Content-Type':'application/json','Origin':origin or 'http://127.0.0.1:'+str(server.server_port)})
                    reply = client.getresponse()
                    result = json.loads(reply.read())
                    self.assertEqual(reply.status, status, result)
                    return result
            try:
                start = call()
                self.assertEqual((start['posts'], start['history']), ([], []))
                call(status=403, origin='https://example.invalid')
                call(self.body(), 403, 'https://example.invalid')
                call(self.body(verified=False),400)
                for site, post, kind in [('smg','456','forum'),('famousboard','456','forum'),
                                         ('instagram','Ab_12-p','instagram'),('x','1234567890123456789','twitter')]:
                    body = self.body(site=site, post_id=post)
                    result = call(body)
                    self.assertEqual(result,call())
                    self.assertNotEqual(result['revision'],body['revision'])
                    row = result['posts'][-1]
                    self.assertEqual((row['site'],row['post_id'],row['editable'],row['conflict']), (site,post,True,False))
                    source = self.store.public_library()['media'][0]['source']
                    origin = source['origins'][-1]
                    self.assertEqual((origin['kind'], origin['post_id'], origin['post_date']), (kind,post,'2021-06-25'))
                    self.assertEqual(origin['verified_sha256'],start['sha256'])
                    self.assertEqual(origin['evidence_event'],row['id'])
                    self.assertEqual(R['photo_origin'](origin)[::2],('2021-06-25',False))
                    self.assertNotIn('media_key',origin)
                    self.assertNotIn('receipt_sha256',origin)
                    self.assertIn('error',call(body,400))
                correction = call(self.body(action='correct',entry_id=row['id'],post_date='2022-01-01',site='x',post_id=post))
                changed = correction['posts'][-1]
                self.assertNotEqual(changed['id'],row['id'])
                self.assertEqual(correction['history'][0]['entry_id'],row['id'])
                call(self.body(action='withdraw',entry_id=row['id']),400)
                end = call(self.body(action='withdraw',entry_id=changed['id']))
                self.assertEqual([p['site'] for p in end['posts']],['smg','famousboard','instagram'])
                self.assertEqual([e['action'] for e in end['history'][:2]],['withdraw','correct'])
                self.assertEqual(end['history'][0]['entry_id'],changed['id'])
            finally:
                server.shutdown()
                thread.join(5)

    def test_input_and_owner_guards(self):
        image, _ = self.store.import_bytes(b'photo','sample.jpg',self.owner,[],{'kind':'local'},'image/jpeg')
        untrusted = self.body()
        before = self.store.db_path.read_bytes()
        for item in (image['id'],'unknown'):
            with self.assertRaises(ValueError): self.store.video_posts(item)
            with self.assertRaises(ValueError): self.store.change_video_post(item,untrusted)
        for bad in ([], None, {}, dict(untrusted, action='clear'), dict(untrusted, ids=[self.mid]),
                    dict(untrusted, media_key='no'), dict(untrusted, verified=1), dict(untrusted, site='url'),
                    dict(untrusted, character_id='another'), dict(untrusted, sha256='0'*64),
                    dict(untrusted, post_date=None),dict(untrusted, post_date='2999-01-01'),
                    dict(untrusted, post_date='2021-02-29'),dict(untrusted,post_date='2021-1-1'),
                    dict(untrusted, post_id='2025-01-01.mp4'),dict(untrusted,post_id=52),
                    dict(untrusted, post_id='0'),dict(untrusted,site='instagram',post_id='../../file')):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.store.change_video_post(self.mid,bad)
        self.assertEqual(self.store.db_path.read_bytes(),before)
        self.assertEqual(self.store.video_posts(self.mid)['history'],[])

    def test_earlier_sources_holds_reposts_and_read_only_records(self):
        item = self.store.media_item(self.mid)
        old = dict(kind='forum',key='forum:smg:901',post_id='901',post_date='2018-10-11',media_key='original')
        existing = dict(kind='instagram',post_id='other',post_date='2019-07-01')
        item.update(reference_old=True,in_review=True,review_streams=True,origins=[existing])
        item['source']['origins']=[old]
        self.store.save()
        initial=copy.deepcopy(item)
        readonly = self.store.video_posts(self.mid)['posts'][0]
        self.assertFalse(readonly['editable'])
        for action in ('correct','withdraw'):
            with self.assertRaises(ValueError): self.edit(action=action,entry_id=readonly['id'])
        for day in ('2021-06-25','2018-10-11'):
            with self.assertRaises(ValueError): self.edit(post_id='901',post_date=day)
        created = self.edit()
        self.assertEqual(len(created['posts']),3)
        other = self.video(b'other')
        with self.assertRaises(ValueError): self.edit(other,post_date='2021-06-26')
        with self.assertRaises(ValueError): self.edit(other,action='withdraw',entry_id=created['history'][0]['id'])
        self.edit(action='withdraw',entry_id=created['history'][0]['id'])
        after = copy.deepcopy(self.store.media_item(self.mid))
        self.assertEqual(len(after['source'].pop('video_post_events')),2)
        self.assertEqual(after,initial)

    def test_late_download_conflict_and_disputed_withdrawal(self):
        state = self.edit()
        manual = state['posts'][0]
        item = self.store.media_item(self.mid)
        digest = item['sha256']
        receipt = dict(kind='forum',key='forum:smg:514',post_id='514',post_date='2018-01-01',
                       media_key='receipt', receipt_sha256=digest)
        record = dict(media_type='video',sha=digest,origins=[receipt])
        self.store._attach_video_receipts(item,record)
        self.store.save()
        self.assertTrue(all(r['conflict'] for r in self.store.video_posts(self.mid)['posts']))
        result = self.edit(action='withdraw',entry_id=manual['id'])
        self.assertFalse(result['posts'][0]['conflict'])
        self.assertEqual(self.store.media_item(self.mid)['source']['origins'],[receipt])
        self.store._attach_video_receipts(self.store.media_item(self.mid),record)
        self.assertEqual(self.store.media_item(self.mid)['source']['origins'],[receipt])

    def test_undated_source_stays_unknown_after_withdrawing_only_verified_day(self):
        item = self.store.media_item(self.mid)
        original = dict(kind='forum',key='forum:smg:514',post_id='514',original_name='2023-12-01.mp4')
        item['source']['origins'] = [original]
        self.store.save()
        self.assertIsNone(self.store.video_posts(self.mid)['posts'][0]['post_date'])
        state = self.edit()
        self.assertEqual(len(state['posts']),2)
        withdrawn = self.edit(action='withdraw',entry_id=state['history'][0]['id'])
        self.assertEqual(len(withdrawn['posts']),1)
        self.assertIsNone(withdrawn['posts'][0]['post_date'])
        self.assertEqual(self.store.media_item(self.mid)['source']['origins'],[original])

    def test_same_stamp_swap_stale_form_and_changed_during_read(self):
        saved = self.path.stat()
        body = self.body()
        self.path.write_bytes(b'swap!')
        os.utime(self.path,ns=(saved.st_atime_ns,saved.st_mtime_ns))
        with self.assertRaisesRegex(ValueError,'bytes changed'): self.store.change_video_post(self.mid,body)
        self.path.write_bytes(b'first')
        hash_file = self.store._hash_file
        def change(path):
            digest = hash_file(path)
            self.store.set_favorite(self.mid,True)
            return digest
        with patch.object(self.store,'_hash_file',side_effect=change):
            with self.assertRaisesRegex(ValueError,'changed'): self.store.change_video_post(self.mid,body)
        self.assertTrue(self.store.media_item(self.mid)['favorite'])
        self.assertFalse(self.store.video_posts(self.mid)['history'])

    def test_atomic_save_failure_and_outbox_replay(self):
        before = self.store.db_path.read_bytes()
        with patch.object(self.store,'_write_atomic',side_effect=OSError('full')):
            with self.assertRaises(OSError):self.edit()
        self.assertEqual(self.store.db_path.read_bytes(),before)
        self.assertEqual(self.store.video_posts(self.mid)['history'],[])
        with patch.object(self.store.tracking,'ingest',side_effect=OSError('busy')):
            result = self.edit()
        self.assertTrue(result['posts'][0]['editable'])
        self.assertEqual(len(result['history']),1)
        reopened = Store(self.store.root)
        self.assertEqual(reopened.video_posts(self.mid)['history'],result['history'])
        events = [e for e in Journal.decode(reopened.tracking.export()) if e['kind']=='decision.video_post']
        self.assertEqual([e['id'] for e in events],[result['history'][0]['id']])

    def test_active_dates_history_and_transfer(self):
        first = self.edit()['posts'][0]['id']
        def published():
            item=next(m for m in self.store.public_library()['media'] if m['id']==self.mid)
            copies=R['Copies']()
            copies.record(item)
            return copies.days[item['sha256']]
        self.assertEqual(published(),['2021-06-25'])
        corrected = self.edit(action='correct',entry_id=first,post_date='2020-07-17')
        self.assertEqual(published(),['2020-07-17'])
        current = corrected['posts'][0]['id']
        cp = self.store.create_checkpoint({'include_media':True})
        self.assertEqual(self.edit(action='withdraw',entry_id=current)['posts'],[])
        self.assertEqual(published(),[])
        backup = self.store.manual_backup()
        saved = json.loads(backup.read_text(encoding='utf-8'))['media'][0]
        self.assertFalse(saved['source']['origins'])
        events = Journal.decode(backup.with_suffix('.tracking.jsonl').read_bytes())
        actions = [e['payload']['entry']['action'] for e in events if e['kind']=='decision.video_post']
        self.assertEqual(actions,['record','correct','withdraw'])
        self.store.tracking_import(dict(events=events))
        self.assertEqual(published(),[])
        with zipfile.ZipFile(cp['path']) as archive:
            self.assertEqual(len([e for e in Journal.decode(archive.read('tracking.jsonl'))
                                  if e['kind']=='decision.video_post']),2)
        self.store.checkpoint_restore(self.store.checkpoint_preview(cp))
        self.assertEqual(published(),['2020-07-17'])
        self.assertEqual(self.store.video_posts(self.mid)['history'],corrected['history'])
        with closing(sqlite3.connect(self.store.tracking.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM tracking_events WHERE kind='decision.video_post'").fetchone()[0],3)

    def test_full_checkpoint_transfer_keeps_only_current_evidence_editable(self):
        first = self.edit()['posts'][0]['id']
        corrected = self.edit(action='correct',entry_id=first,post_date='2022-07-17')
        cp = self.store.create_checkpoint({'include_media':True})
        other = Store(self.store.root.parent/'destination')
        shutil.copy2(cp['path'], other.backup_dir)
        other.checkpoint_restore(other.checkpoint_preview(cp))
        result = other.video_posts(self.mid)
        self.assertEqual(result['posts'],corrected['posts'])
        self.assertEqual(result['history'],corrected['history'])
        self.assertEqual(other.media_path(self.mid)[0].read_bytes(),b'first')
        active = result['posts'][0]['id']
        end = other.change_video_post(self.mid,dict(action='withdraw',entry_id=active,
            character_id=self.owner,revision=result['revision'],sha256=result['sha256']))
        self.assertEqual(end['posts'],[])
        self.assertEqual(len(end['history']),3)
        self.assertEqual(self.store.video_posts(self.mid),corrected)
