from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Event, Thread
import time
from types import SimpleNamespace
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from tri.web import Handler, Jobs

class JobTests(unittest.TestCase):
    def test_async_api_and_result_loading(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);assets=root/'assets';assets.mkdir();(assets/'index.html').write_text('UI')
            entered,release=Event(),Event()
            def run(command, **kwargs):
                self.assertEqual(command[:4], [__import__('sys').executable,'-u','-m','tri'])
                self.assertIn('2026.3',command)
                self.assertNotIn('shell',kwargs)
                output=Path(command[command.index('--output')+1])
                (output/'pages.json').write_text('[{"title":"Live page"}]')
                (output/'progress.json').write_text('{"captured_pages":1}')
                entered.set();release.wait(3)
                output=Path(command[command.index('--output')+1])
                (output/'research.json').write_text('[{"feature_name":"Test"}]')
                return SimpleNamespace(returncode=0)
            jobs=Jobs(root/'reports',runner=run)
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,reports=root/'reports',assets=assets,jobs=jobs))
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            def post(body,origin=None):
                headers={'Content-Type':'application/json'}
                if origin:headers['Origin']=origin
                return urlopen(Request(base+'/api/research', data=json.dumps(body).encode(),headers=headers))
            try:
                for payload in [{'version':'2026.3; echo bad'},{'version':'2026.3','output':'/tmp'},{'version':3}]:
                    with self.assertRaises(HTTPError) as e:post(payload)
                    self.assertEqual(e.exception.code,400)
                with self.assertRaises(HTTPError) as e:post({'version':'2026.3'},'https://other.example')
                self.assertEqual(e.exception.code,403)
                with post({'version':'2026.3'}) as response:
                    self.assertEqual(response.status,202);job=json.load(response)
                self.assertTrue(entered.wait(1))
                with urlopen(base+'/api/research/'+job['id']+'/reports/pages.json') as response:
                    self.assertEqual(json.load(response)[0]['title'],'Live page')
                with self.assertRaises(HTTPError) as e:post({'version':'2026.2'})
                self.assertEqual(e.exception.code,409)
                with self.assertRaises(HTTPError):urlopen(base+'/api/research/'+job['id']+'/reports/research.json')
                release.set()
                for _ in range(100):
                    current=jobs.get(job['id'])
                    if current['status']=='completed':break
                    time.sleep(.01)
                self.assertEqual(current['status'],'completed')
                with urlopen(base+'/api/research/'+job['id']) as response:
                    self.assertEqual(json.load(response)['version'],'2026.3')
                with urlopen(base+'/api/research/'+job['id']+'/reports/research.json') as response:
                    self.assertEqual(json.load(response)[0]['feature_name'],'Test')
                with self.assertRaises(HTTPError):urlopen(base+'/api/research/not-a-job')
            finally:
                release.set();server.shutdown();server.server_close();thread.join()

    def test_no_evidence_and_worker_exception(self):
        for mode in ['empty','timeout']:
            with tempfile.TemporaryDirectory() as temp:
                def run(command,**kwargs):
                    if mode=='timeout':raise subprocess.TimeoutExpired(command,1)
                    Path(command[-1],'research.json').write_text('[]')
                    return SimpleNamespace(returncode=2)
                jobs=Jobs(Path(temp),runner=run)
                job=jobs.start('2026.3')
                for _ in range(100):
                    result=jobs.get(job['id'])
                    if result['status'] not in ('queued','running'):break
                    time.sleep(.01)
                self.assertEqual(result['status'],'no_evidence' if mode=='empty' else 'failed')
                self.assertIsNone(jobs.active)
