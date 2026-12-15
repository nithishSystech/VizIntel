from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from tri.capture import capture_page
from tri.research import main

class CaptureTests(unittest.TestCase):
    def test_structure_is_kept_without_feature_keywords(self):
        page=capture_page('<title>Tableau 2026.2</title><main><h1>Release</h1><p>June 9, 2026</p><h2>Details</h2><p>Short text.</p><a href="/support">Read more</a></main>','https://www.tableau.com/support/releases','2026.2')
        self.assertEqual(page['sections'][0]['heading'],'Release')
        self.assertEqual(page['sections'][0]['paragraphs'],['June 9, 2026'])
        self.assertEqual(page['observed_versions'],['2026.2'])
        self.assertEqual(page['interpretation_status'],'collected_content_only')
        self.assertNotIn('verification_status',page)

    def test_navigation_and_scripts_not_shown(self):
        page=capture_page('<head><title>Example</title></head><body><nav>Navigation</nav><main><p>Source content</p><script>secret()</script></main></body>','https://www.tableau.com/','2026.2')
        text=json.dumps(page['sections'])
        self.assertNotIn('Navigation',text)
        self.assertNotIn('secret()',text)

    def test_empty_shell_is_not_a_content_page(self):
        page=capture_page('<head><title>Empty app</title></head><body><main></main></body>','https://www.tableau.com/','2026.2')
        self.assertEqual(page['content_characters'],0)

    def test_collection_package_succeeds_without_claims(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'page.html').write_text('<main><h1>Release information</h1><p>Short visible source text.</p></main>')
            (root/'manifest.json').write_text(json.dumps([dict(url='https://www.tableau.com/support/releases',html_file='page.html')]))
            result=main(['--version','2026.2','--phase','collect','--fixtures',str(root/'manifest.json'),'--output',str(root/'out')])
            self.assertEqual(result,0)
            self.assertEqual(json.loads((root/'out'/'research.json').read_text()),[])
            self.assertEqual(len(json.loads((root/'out'/'pages.json').read_text())),1)
            self.assertEqual(json.loads((root/'out'/'coverage-summary.json').read_text())['phase'],'collect')

    def test_official_issue_titles_are_structured_and_version_scoped(self):
        html='<main><p>Two results</p><a href="/s/issue?id=example1">Tableau Server 2026.2.3 logging issue</a><a href="/s/issue?id=example2">General server behavior</a></main>'
        page=capture_page(html,'https://help.salesforce.com/s/issues','2026.2')
        self.assertEqual(len(page['items']),2)
        self.assertIn('2026.2.3',page['observed_versions'])
        self.assertEqual(page['items'][0]['version_scope'],'explicit_mention')
        self.assertEqual(page['items'][1]['version_scope'],'needs_review')
        self.assertIsNone(page['items'][0]['description'])
        self.assertNotIn('verification_status',page['items'][0])

if __name__=='__main__':
    unittest.main()
