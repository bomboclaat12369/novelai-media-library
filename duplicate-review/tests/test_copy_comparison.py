"""Actual local duplicate workflows on temporary generated photos. No live companion."""
import base64
from contextlib import closing
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageOps
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import auto_download
import auto_duplicates
from bulk.workbench import Workbench
import copy_comparison as comparison
from download_posts import database
from download_queue import DownloadQueue
from engine import sha256
from test_engine import artwork
from test_download_posts import receive
import test_verified_copies


class Comparison(unittest.TestCase):
    setUp = test_verified_copies.VerifiedCopies.setUp
    tearDown = test_verified_copies.VerifiedCopies.tearDown
    scan = test_verified_copies.VerifiedCopies.scan

    def work(self):
        self.bulk = Workbench(self.engine)
        self.engine.library = Mock()
        self.engine.library.request.side_effect = ValueError('Offline')

    def files(self):
        return {p:(p.stat().st_mtime_ns,sha256(p)) for p in self.base.rglob('*') if p.is_file()}

    def request(self,**kwargs):
        return comparison.compare(self.engine,self.bulk,{**self.body,**kwargs})

    def denied(self,**kwargs):
        with self.assertRaises(ValueError) as err:
            self.request(**kwargs)
        self.assertNotIn(str(self.base),str(err.exception))

    def review(self,exif=False):
        self.work()
        photo = artwork()
        if exif:
            metadata = Image.Exif()
            metadata[274],metadata[270] = 6,'private metadata'
            photo = photo.transpose(Image.Transpose.ROTATE_90)
            photo.save(self.incoming/'left.jpg',quality=92,exif=metadata)
        else:
            photo.save(self.incoming/'left.jpg',quality=92)
        artwork().resize((320,420)).save(self.reference/'right.jpg',quality=87)
        self.scan(reference=True)
        group, = self.engine.groups()['groups']
        rows = self.engine.groups(group['id'])['files']
        left,right = sorted(rows,key=lambda r:r['reference'])
        self.body = dict(mode='review',group=group['id'],revision=self.engine.revision,
                         left=left['id'],right=right['id'],region='center')
        return left,right

    def test_native_regions_exif_metadata_and_no_writes(self):
        rows = self.review(exif=True)
        before = self.files()
        for region in comparison.REGIONS:
            reply = self.request(region=region)
            self.assertEqual(set(reply),{'left','right','region'})
            self.assertEqual(reply['region'],region)
            self.assertLess(len(json.dumps(reply)),1_100_000)
            for side,row,role in zip(('left','right'),rows,('workbench','reference')):
                tile = reply[side]
                self.assertEqual(tile['role'],role)
                self.assertEqual(set(tile),{'width','height','role','x','y','w','h','png'})
                with Image.open(row['path']) as original:
                    reference = ImageOps.exif_transpose(original)
                self.assertEqual((tile['width'],tile['height']),reference.size)
                w,h = min(360,reference.width),min(360,reference.height)
                dx,dy = reference.width-w,reference.height-h
                x,y = {'center':(dx//2,dy//2),'top-left':(0,0),'top-right':(dx,0),
                       'bottom-left':(0,dy),'bottom-right':(dx,dy)}[region]
                self.assertEqual((tile['x'],tile['y'],tile['w'],tile['h']),(x,y,w,h))
                with Image.open(io.BytesIO(base64.b64decode(tile['png'],validate=True))) as result:
                    self.assertEqual(result.format,'PNG')
                    self.assertFalse(result.info)
                    self.assertEqual(result.tobytes(),reference.crop((x,y,x+w,y+h)).tobytes())
        self.assertEqual(before,self.files())

    def test_tampering_stale_state_and_changed_bytes_same_stamp(self):
        row,_ = self.review()
        self.denied(group=9999)
        self.denied(left=True)
        self.denied(left=row['path'])
        self.denied(left=self.body['right'])
        self.denied(path=row['path'])
        self.denied(region='unknown')
        self.denied(revision=self.body['revision']+1)
        with self.engine.db() as db:
            db.execute("UPDATE pairs SET decision='both'")
        self.denied()
        with self.engine.db() as db:
            db.execute("UPDATE pairs SET decision=NULL")
        path = Path(row['path'])
        stat = path.stat()
        data = path.read_bytes()
        path.write_bytes(data[:-1]+bytes([data[-1]^1]))
        os.utime(path,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        with patch.object(comparison,'stat_key',return_value=row['stamp']):
            with patch.object(comparison.Image,'open',side_effect=AssertionError('must check bytes first')) as decode:
                self.denied()
                decode.assert_not_called()
        path.unlink()
        self.denied()

    def test_dismissed_pair_and_concurrent_journal_change(self):
        self.review()
        with self.engine.db() as db:
            db.execute('INSERT INTO ignored SELECT key FROM pairs')
        self.denied()
        with self.engine.db() as db:
            db.execute('DELETE FROM ignored')
        render = comparison.tile
        def dismiss(*args):
            result = render(*args)
            if args[1]=='reference':
                with self.engine.db() as db:
                    db.execute("UPDATE pairs SET decision='both'")
            return result
        with patch.object(comparison,'tile',side_effect=dismiss):
            self.denied()

    def test_indirect_group_members_are_not_an_authorized_pair(self):
        self.work()
        for quality in (95,89,83):
            artwork().save(self.incoming/(str(quality)+'.jpg'),quality=quality)
        self.scan()
        with self.engine.db() as db:
            db.execute('DELETE FROM pairs WHERE a IN (1,2) AND b IN (1,2)')
        self.engine.invalidate_groups()
        group, = self.engine.groups()['groups']
        self.assertEqual(group['count'],3)
        self.body = dict(mode='review',revision=self.engine.revision,group=group['id'],left=1,right=2,region='center')
        self.denied()
        self.assertEqual(self.request(right=3)['right']['role'],'workbench')

    def test_active_preview_pair_only_and_change_during_read(self):
        self.work()
        artwork().save(self.reference/'reference.png')
        path = self.incoming/'small.png'
        artwork().resize((320,420)).save(path)
        self.scan(reference=True)
        self.engine.start_verified(self.engine.revision,preview=True)
        self.engine.thread.join(30)
        plan = self.engine.verified_preview()
        move, = plan['moves']
        self.body = dict(mode='move',revision=plan['revision'],token=plan['token'],region='bottom-left',
                         left=move['keeper']['id'],right=move['target']['id'])
        self.assertEqual(self.request()['left']['role'],'reference')
        self.denied(token='expired')
        self.denied(left=self.body['right'],right=self.body['left'])
        tile = comparison.tile
        def after_read(*args):
            out = tile(*args)
            if args[1]=='workbench':
                path.unlink()
            return out
        with patch.object(comparison,'tile',side_effect=after_read):
            self.denied()

    def test_upgrade_needs_current_owner_and_reads_live_flag_only(self):
        self.work()
        source = self.incoming/'source.png'
        artwork().save(source)
        target = self.reference/'library.jpg'
        artwork().resize((320,420)).save(target,quality=98)
        owner = 'owner-one'
        item = dict(id='photo',path=str(target),sha=sha256(target),name='fixture',character_id=owner,sets=[],
                    replacement_status='cleared')
        catalog = dict(root=str(self.reference),library_id='fixture',stable_library_id='store-1',files=[item])
        self.engine.library.catalog.return_value = catalog
        self.engine.library.item.return_value = item
        self.engine.start([str(self.incoming)],[],'balanced',owner,'fixture')
        self.engine.thread.join(30)
        self.assertEqual(self.engine.status['phase'],'Scan complete')
        self.engine.start_verified(self.engine.revision,preview=True)
        self.engine.thread.join(30)
        plan = self.engine.verified_preview()
        offer, = plan['upgrades']
        self.body = dict(mode='upgrade',revision=plan['revision'],token=plan['token'],group=offer['group'],
                         left=offer['source']['id'],right=offer['current']['id'],region='top-right')
        item.pop('replacement_status')
        self.assertNotIn('replacement_status',self.request()['right'])
        for status in ('manual','automatic','cleared','unflagged'):
            item['replacement_status'] = status
            result = self.request()
            self.assertEqual(result['right']['replacement_status'],status)
            self.assertNotIn('replacement_status',result['left'])
        self.denied(token='expired')
        with patch.dict(catalog,stable_library_id='other'):
            self.denied()
        with patch.dict(item,character_id='other'):
            self.denied()
        with patch.dict(item,sha=sha256(source)):
            self.denied()
        self.engine.library.catalog.side_effect = ValueError(str(self.base))
        self.denied()

    def test_download_job_pair_membership_and_live_decision(self):
        self.work()
        self.bulk.current = dict(id='fixture',running=False,collection_id='bound',source_catalog={},
                                 config=dict(roots=[str(self.incoming)]))
        self.bulk.persist()
        job = self.bulk.current
        queue = DownloadQueue(database(self.engine.state_dir,job).parent,job['collection_id'])
        queue.auto_source = 'https://x.com/fixture'
        auto_download.setup(queue)
        for key,quality in [('one',91),('two',79)]:
            data = io.BytesIO()
            artwork().save(data,'JPEG',quality=quality)
            receive(queue,key,123,1,key+'.jpg',data.getvalue())
        auto_duplicates.scan(queue,job,self.engine,lambda _:None,lambda:False)
        with closing(queue.connect()) as db:
            view = auto_duplicates.groups(db,queue.directory)
        edge = view['groups'][0]['edges'][0]
        self.body = dict(mode='auto',job=job['id'],pair=edge['id'],left=edge['a'],right=edge['b'],
                         expected=view['undo'],region='top-left')
        before = self.files()
        self.assertEqual(self.request()['left']['role'],'download')
        self.assertEqual(before,self.files())
        self.denied(job='other')
        self.denied(expected='expired')
        self.denied(pair='not-a-pair')
        self.denied(right='0'*64)
        with patch.dict(job,collection_id='other'):
            self.denied()
        with self.engine.db() as db:
            db.execute('INSERT INTO separations VALUES (?,?)',sorted((edge['a'],edge['b'])))
        self.denied()
        with self.engine.db() as db:
            db.execute('DELETE FROM separations')
        with closing(queue.connect()) as db, db:
            original = db.execute('SELECT stamp,digest FROM object_sites').fetchall()
            db.execute("UPDATE object_sites SET stamp='stale'")
        self.denied()
        with closing(queue.connect()) as db, db:
            db.executemany('UPDATE object_sites SET stamp=? WHERE digest=?',original)
        self.assertEqual(self.request()['right']['role'],'download')
        with closing(queue.connect()) as db, db:
            db.execute("UPDATE auto_pairs SET decision='different'")
        self.denied()

    def test_download_library_role_instance_and_owner(self):
        self.work()
        target = self.reference/'library.jpg'
        artwork().resize((320,420)).save(target,quality=98)
        item = dict(id='photo',path=str(target),sha=sha256(target),name='fixture',character_id='owner',
                    replacement_status='automatic',sets=[])
        self.engine.library.catalog.return_value = dict(root=str(self.reference),library_id='fixture',files=[item])
        self.engine.library.request.side_effect = None
        self.engine.library.request.return_value = dict(instance='local')
        self.bulk.current = dict(id='fixture',running=False,collection_id='bound',source_catalog={},
            config=dict(roots=[str(self.incoming)],character_id='owner',library_instance='local'))
        self.bulk.persist()
        job = self.bulk.current
        queue = DownloadQueue(database(self.engine.state_dir,job).parent,job['collection_id'])
        queue.auto_source = 'https://x.com/fixture'
        auto_download.setup(queue)
        data = io.BytesIO()
        artwork().save(data,'PNG')
        receive(queue,'one',123,1,'one.png',data.getvalue())
        auto_duplicates.scan(queue,job,self.engine,lambda _:None,lambda:False)
        with closing(queue.connect()) as db:
            view = auto_duplicates.groups(db,queue.directory)
        edge = view['groups'][0]['edges'][0]
        self.body = dict(mode='auto',job=job['id'],pair=edge['id'],left=edge['a'],right=edge['b'],
                         expected=view['undo'],region='top-left')
        result = self.request()
        self.assertEqual(result['right']['role'],'library')
        self.assertEqual(result['right']['replacement_status'],'automatic')
        with patch.dict(item,character_id='other'):
            self.denied()
        self.engine.library.request.return_value = dict(instance='other')
        self.denied()

    def test_history_needs_direct_match_current_move_and_original_path(self):
        row,other = self.review()
        # Put the keeper under the same study root and produce a journalled
        # unresolved quarantine move with no inferred survivor.
        (self.incoming/'survivor.jpg').write_bytes(Path(other['path']).read_bytes())
        self.scan()
        group, = self.engine.groups()['groups']
        target = next(r for r in self.engine.groups(group['id'])['files'] if r['sha']==row['sha'])
        with self.engine.db() as db:
            self.engine._move_records(db,target,None)
        with patch.object(self.bulk,'recover_visual_aliases',return_value=0):
            self.bulk.start(dict(roots=[str(self.incoming)],limit=0,duplicate_mode='broad',workers=1),inventory_only=True)
            self.bulk.thread.join(30)
        job = self.bulk.current
        q = next(r for r in job['source_catalog'].values() if r.get('quarantine_only'))
        self.body = dict(mode='history',job=job['id'],left=q['id'],right=other['sha'],region='center')
        before = self.files()
        self.assertEqual(self.request()['left']['role'],'quarantine')
        self.assertEqual(before,self.files())
        with patch.dict(job,history_matches={}):
            self.denied()
        with patch.dict(q['origins'][0],original_path=other['path']):
            self.denied()
        with self.bulk.db() as db:
            db.execute("INSERT INTO origin_review VALUES (?,'discarded',0)",(q['sha'],))
        self.denied()
        with self.bulk.db() as db:
            db.execute('DELETE FROM origin_review')
        with self.engine.db() as db:
            db.execute("UPDATE moves SET state='restored'")
        self.denied()
