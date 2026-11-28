import copy
import tempfile
import unittest
from unittest.mock import patch

from app import make_server
from organizer import Organizer, OrganizerRevisionChanged
from test_organizer import fixture
from test_organizer_evidence import add_large_post


class OrganizerSelectionTests(unittest.TestCase):
    def test_workbench_listener_queues_a_thumbnail_page_and_controls(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,_,_,_=fixture(temp)
            with make_server(engine) as server:
                self.assertEqual(server.server_address[0],'127.0.0.1')
                self.assertEqual(server.request_queue_size,96)

    def test_page_hydrates_only_its_requested_ids_without_review_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,organizer,ids=fixture(temp)
            add_large_post(bulk,ids,count=65)
            organizer.bind()
            context={'job':'fixture-job','scope':organizer.scope}
            wanted=['dump-image-0060',ids[2],ids[7],ids[2],'stale']
            before=copy.deepcopy(organizer.state())
            with patch.object(organizer,'refresh_library_placement',side_effect=AssertionError('No placement refresh')), \
                 patch.object(organizer,'sets',side_effect=AssertionError('No review scan')), \
                 patch('organizer.load_image',side_effect=AssertionError('No image decode')):
                result=organizer.selection_images(dict(context,ids=wanted))
            self.assertEqual([i['id'] for i in result['images']],wanted[:3])
            self.assertEqual(organizer.state(),before)
            with self.assertRaisesRegex(ValueError,'up to 60'):
                organizer.selection_images(dict(context,ids=['dump-image-0060']*61))
            with self.assertRaisesRegex(ValueError,'active collection changed'):
                organizer.selection_images(dict(context,scope='wrong',ids=[ids[2]]))
            with self.assertRaisesRegex(ValueError,'active collection changed'):
                organizer.preview(ids[2],600,'fixture-job','wrong')
            bulk.current['id']='another-job'
            with self.assertRaisesRegex(ValueError,'active collection changed'):
                organizer.selection_images(dict(context,ids=[ids[2]]))

    def test_confirmed_save_receipt_survives_retry_reopen_and_later_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            engine,bulk,organizer,ids=fixture(temp)
            context={'job':'fixture-job','scope':organizer.scope}
            organizer.mutate('save',dict(context,revision=0,name='Destination',ids=[ids[5]]))
            target=next(g['id'] for g in organizer.sets().values() if g['name']=='Destination')
            draft=dict(context,revision=1,ids=[ids[0],ids[2]],target=target,new_name='Keep this draft name',new_colors=['Blue'])
            organizer.mutate('draft',draft)
            request=dict(context,revision=1,request_id='a'*32,ids=draft['ids'],target=target)
            warning=organizer.mutate('save',request)
            self.assertTrue(warning['confirmation_required'])
            self.assertEqual(organizer.state()['selection'],draft['ids'])
            self.assertEqual(organizer.state()['new_name'],draft['new_name'])
            request['membership_confirmation']=warning['membership_confirmation']
            with patch.object(organizer,'summary',side_effect=AssertionError('No follow-up summary in commit')):
                result=organizer.mutate('save',request)
            self.assertEqual(result['save_receipt']['id'],target)
            self.assertEqual(organizer.sets()[target]['members'],[ids[5],ids[0],ids[2]])
            reopened=Organizer(engine,bulk)
            reopened.mutate('pin',dict(context,revision=2,id=ids[7],pinned=True))
            self.assertEqual(reopened.mutate('save',request),result)
            self.assertEqual(reopened.state()['revision'],3)
            with self.assertRaisesRegex(ValueError,'already been used'):
                reopened.mutate('save',dict(request,ids=[ids[2]]))
            with self.assertRaises(OrganizerRevisionChanged):
                reopened.mutate('draft',draft)
            self.assertEqual(reopened.state()['selection'],[])
            self.assertNotIn('save_receipts',reopened.summary()['state'])
            reopened.mutate('undo',dict(context,revision=3))
            self.assertEqual(reopened.sets()[target]['members'],[ids[5]])
            self.assertIn(ids[0],reopened.sets()['library:existing']['members'])
