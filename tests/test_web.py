from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
from tri.web import Handler

class WebTests(unittest.TestCase):
    def test_reports_and_assets_are_isolated(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); assets=root/'assets';reports=root/'reports'
            assets.mkdir();reports.mkdir()
            (assets/'index.html').write_text('<html>VizIntel</html>')
            (reports/'research.json').write_text('[{"feature_name":"Example"}]')
            (reports/'secret.txt').write_text('must not be served')
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,reports=reports,assets=assets))
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            try:
                with urlopen(base+'/') as response:
                    self.assertIn(b'VizIntel',response.read())
                with urlopen(base+'/api/reports/research.json') as response:
                    self.assertEqual(json.load(response)[0]['feature_name'],'Example')
                    self.assertEqual(response.headers['Cache-Control'],'no-store')
                for path in ['/api/reports/secret.txt','/api/reports/../secret.txt','/../reports/secret.txt','/api/reports/%2e%2e%2fsecret.txt']:
                    with self.assertRaises(HTTPError) as exc:
                        urlopen(base+path)
                    self.assertEqual(exc.exception.code,404)
            finally:
                server.shutdown();server.server_close();thread.join()
