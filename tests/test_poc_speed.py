import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import requests
from tri.capture import save_snapshot
from tri.scraper import Collector, has_static_content
from tri.releases import known_issues_target
from urllib.parse import urlsplit, parse_qs

class PocSpeedTests(unittest.TestCase):
    def test_static_content_does_not_need_browser(self):
        html='<main><h1>Release details</h1><p>'+'Official documentation text. '*30+'</p></main>'
        self.assertTrue(has_static_content(html,'https://help.tableau.com/current/pro/desktop/en-us/whatsnew_desktop.htm'))
        self.assertFalse(has_static_content('<main>Loading</main>','https://www.tableau.com/support/releases'))
        self.assertFalse(has_static_content(html,'https://help.salesforce.com/s/issues'))

    def test_denied_robots_is_not_retried_for_every_page(self):
        collector=Collector()
        response=requests.Response();response.status_code=403;response.url='https://www.tableau.com/robots.txt'
        failure=requests.HTTPError('Forbidden',response=response)
        with patch.object(collector,'get',side_effect=failure) as get:
            for url in ['https://www.tableau.com/support/releases','https://www.tableau.com/support/releases/server']:
                with self.assertRaises(RuntimeError):
                    collector.allowed(url)
            self.assertEqual(get.call_count,1)
        collector.close()

    def test_checkpoint_is_readable_before_completion(self):
        with tempfile.TemporaryDirectory() as temp:
            save_snapshot(Path(temp),[dict(title='Captured')],[dict(url='https://example.org',status='collected')],'2026.2',8,1.25)
            self.assertEqual(json.loads((Path(temp)/'pages.json').read_text())[0]['title'],'Captured')
            progress=json.loads((Path(temp)/'progress.json').read_text())
            self.assertEqual(progress['captured_pages'],1)
            self.assertEqual(progress['processed_pages'],1)
            self.assertFalse((Path(temp)/'progress.tmp').exists())

    def test_public_search_is_tableau_and_version_scoped(self):
        for version in ['2026.2','2026.2.5','2026.3']:
            target=known_issues_target(version)
            filters=parse_qs(urlsplit(target).fragment)
            self.assertEqual(filters['q'],[version])
            self.assertIn('Tableau|Tableau Server',filters['f[sfcategoryfull]'][0])
            self.assertNotIn('Winter',target)

if __name__=='__main__':
    unittest.main()
