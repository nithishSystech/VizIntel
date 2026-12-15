from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen
from tri.web import Handler, Jobs, main

class SeparateApiTests(unittest.TestCase):
    def test_api_runs_without_frontend_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,reports=root,assets=root/'missing-ui',jobs=Jobs(root),api_only=True))
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            try:
                with urlopen(base+'/api/health') as response:
                    self.assertEqual(json.load(response)['status'],'ok')
                with self.assertRaises(HTTPError) as e:urlopen(base+'/')
                self.assertEqual(e.exception.code,404)
                (root/'research.json').write_text('[]')
                with urlopen(base+'/api/reports/research.json') as response:
                    self.assertEqual(json.load(response),[])
            finally:
                server.shutdown();server.server_close();thread.join()

    def test_api_startup_does_not_require_a_build(self):
        with tempfile.TemporaryDirectory() as temp, patch('tri.web.ThreadingHTTPServer') as factory:
            main(['--api-only','--reports',temp,'--assets',temp+'/nonexistent','--port','8004'])
            factory.assert_called_once()
            self.assertTrue(factory.call_args.args[1].keywords['api_only'])
            factory.return_value.serve_forever.assert_called_once()
