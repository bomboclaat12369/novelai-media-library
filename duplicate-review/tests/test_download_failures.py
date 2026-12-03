from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from download_failures import explain, failure_history
from download_queue import DownloadQueue


class FailureHistoryTests(unittest.TestCase):
    def test_report_includes_all_positions_and_keeps_page_stable_during_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            q=DownloadQueue(root)
            q.record_attempt('post-a',[dict(position=i,key=str(i),status='failed',error='Media host: HTTP 404') for i in range(1,62)])
            for i in range(6):
                q.record_attempt('post-b',[dict(position=i,status='failed',error='HttpError',http_status=403)])
            first=failure_history(root,'unavailable')
            self.assertEqual(first['counts'],{'unavailable':61,'attention':6})
            q.record_attempt('post-c',[dict(position=1,status='unsupported')])
            second=failure_history(root,'unavailable',40,first['snapshot'])
            self.assertEqual([r['position'] for r in first['rows']+second['rows']],list(range(1,62)))
            self.assertEqual(first['counts'],second['counts'])
            self.assertEqual(failure_history(root,'unsupported')['matching'],1)
            self.assertEqual(failure_history(root)['rows'][0]['reason'],'Access denied (HTTP 403).')

    def test_unknown_and_generic_errors_do_not_imply_removal(self):
        for error in ('AttributeError','HttpError','Media host: HTTP 200','Media host: HTTP 429',''):
            self.assertEqual(explain({'status':'failed','error':error})[0],'attention')
