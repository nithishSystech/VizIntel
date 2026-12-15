from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import unittest
from tri.web import Handler, Jobs
from tri.foundry import SummaryJobs
from test_foundry import PAGE, response

class SummaryApiTests(unittest.TestCase):
    def test_generate_poll_and_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);jobs=Jobs(root);identifier='c'*32;folder=jobs.root/identifier;folder.mkdir()
            (folder/'job.json').write_text(json.dumps(dict(id=identifier,status='completed',version='2026.2')))
            (folder/'pages.json').write_text(json.dumps([PAGE]))
            service=SummaryJobs(jobs.root,generator=lambda *args:json.dumps(response()),config_reader=lambda:dict(agent='test-agent',mode='responses'))
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,reports=root,assets=root/'unused',jobs=jobs,api_only=True,summaries=service))
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            try:
                route=base+'/api/research/'+identifier+'/summary'
                with urlopen(Request(route,data=b'{}',headers={'Content-Type':'application/json'})) as result:
                    self.assertIn(result.status,(200,202))
                for _ in range(100):
                    with urlopen(route) as result:state=json.load(result)
                    if state['status']!='running':break
                    time.sleep(.01)
                self.assertEqual(state['status'],'completed')
                self.assertEqual(len(state['result']['categories']),8)
                with urlopen(base+'/api/research/'+identifier+'/reports/ai-summary.json') as result:
                    self.assertEqual(json.load(result)['agent'],'test-agent')
                with self.assertRaises(HTTPError) as exc:
                    urlopen(Request(route,data=b'{}',headers={'Content-Type':'application/json','Origin':'https://other.example'}))
                self.assertEqual(exc.exception.code,403)
            finally:
                server.shutdown();server.server_close();thread.join()
