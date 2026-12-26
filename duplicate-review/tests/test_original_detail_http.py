"""The live companion, not stale scan metadata, supplies replacement decisions."""
import base64
from http.client import HTTPConnection
import io
import json
import sys
import threading
from pathlib import Path
import unittest

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import make_server
import test_library_workflow as fixtures


@unittest.skipUnless(fixtures.RUNTIME, "Needs the companion")
class OriginalDetailHTTP(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.LibraryWorkflowTests()
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.server = make_server(self.case.engine, token='preview-test')
        self.worker = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.worker.start()
        self.addCleanup(self.worker.join,5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        group,left,right = self.case.choices()
        self.body = dict(mode='review',group=group,revision=self.case.engine.revision,
                         left=left['id'],right=right['id'],region='center')

    def request(self,code=200,*,headers=None,**edits):
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            conn.request('POST','/api/compare-copies',json.dumps({**self.body,**edits}),
                         {'X-Review-Token':'preview-test'} if headers is None else headers)
            response=conn.getresponse()
            payload=json.loads(response.read())
            self.assertEqual(response.status,code,payload.get('error','Unexpected detail response'))
            if code!=200:
                self.assertNotIn(str(self.case.base),str(payload))
                self.assertNotIn('png',payload)
            else:
                self.assertIn('no-store',response.getheader('Cache-Control',''))
            return payload
        finally:
            conn.close()

    def test_only_linked_originals_refresh_flag_and_preserve_decisions(self):
        self.request(403,headers={})
        self.request(400,revision=-1)
        self.request(400,region='invalid')
        self.request(400,path=str(self.case.new))
        for value,status in [(None,'automatic'),(False,'cleared'),(True,'manual')]:
            if value is not None:
                self.case.store.set_needs_replacement(self.case.item['id'],value)
            revision=self.case.store.revision
            detail=self.request(region='bottom-right')
            self.assertEqual(detail['right']['role'],'library')
            self.assertEqual(detail['right']['replacement_status'],status)
            self.assertEqual(detail['left']['role'],'workbench')
            self.assertNotIn('replacement_status',detail['left'])
            for side in (detail['left'],detail['right']):
                with Image.open(io.BytesIO(base64.b64decode(side['png'],validate=True))) as im:
                    self.assertEqual(im.size,(side['w'],side['h']))
                    self.assertEqual((im.width+side['x'],im.height+side['y']),(side['width'],side['height']))
                    self.assertNotIn('path',side)
            self.assertEqual(self.case.store.revision,revision)
            self.assertEqual(self.case.engine.revision,self.body['revision'])
        self.case.replace()
        self.request(400)
