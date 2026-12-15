from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from openpyxl import load_workbook
from tri.research import extract, consolidate, main

URL = 'https://help.tableau.com/releases/2026.3'
HTML = '''<title>Tableau Desktop 2026.3</title><main><h2>New features: example rendering</h2>
<p>This synthetic feature is generally available for Tableau Desktop 2026.3 and improves rendering.</p>
<h2>Compatibility requirements</h2><p>Tableau Desktop 2026.3 requires a supported operating system; confirm compatibility before upgrade.</p></main>'''

class ResearchTests(unittest.TestCase):
    def test_grounding_and_unknown_fields(self):
        r = extract(HTML, URL, 'Tableau', '2026.3', date(2026, 12, 15))[0]
        self.assertEqual(r['verification_status'], 'Verified')
        self.assertEqual(r['availability'], 'GA')
        self.assertIsNone(r['business_benefit'])
        self.assertIsNone(r['release_date'])
        self.assertIn(r['source_excerpt'], HTML)
        self.assertEqual(r['supported_products'], ['Tableau Desktop'])

    def test_other_version_not_verified(self):
        rows = extract(HTML, URL, 'Tableau', '2026.2', date(2026, 12, 15))
        self.assertTrue(all(r['verification_status'] == 'Unverified' for r in rows))
        self.assertTrue(all(r['version'] is None for r in rows))

    def test_conflicts_and_exact_dedup(self):
        a = extract(HTML, URL, 'Tableau', '2026.3', date(2026,12,15))[:1]
        b = extract(HTML.replace('generally available', 'beta'), URL+'?variant=2', 'Tableau', '2026.3', date(2026,12,15))[:1]
        result = consolidate(a+b)
        self.assertTrue(all(r['verification_status'] == 'Conflicting' for r in result))
        self.assertEqual(len(consolidate(a+a)), 1)

    def test_full_offline_package_and_repeat(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'page.html').write_text(HTML)
            (root/'manifest.json').write_text(json.dumps([dict(url=URL,html_file='page.html')]))
            args = ['--version','2026.3','--fixtures',str(root/'manifest.json'),'--output',str(root/'out')]
            for _ in range(2):
                self.assertEqual(main(args), 0)
            for filename in ['research.json','comparison.xlsx','sources.json','coverage.json','coverage-summary.json','report.md','upgrade-checklist.md']:
                self.assertTrue((root/'out'/filename).exists())
            wb = load_workbook(root/'out'/'comparison.xlsx', read_only=True)
            self.assertEqual(wb['Evidence'].max_row,3)
            wb.close()
            self.assertIn('Evidence 1', (root/'out'/'report.md').read_text())

    def test_family_preserves_source_patch_version(self):
        html = HTML.replace('2026.3', '2026.2.5')
        row = extract(html, 'https://help.tableau.com/releases/2026.2.5',
                      'Tableau', '2026.2', date(2026, 12, 15))[0]
        self.assertEqual(row['requested_version'], '2026.2')
        self.assertEqual(row['version'], '2026.2.5')
        self.assertEqual(row['matching_source_versions'], ['2026.2.5'])
        unrelated = extract(html, 'https://help.tableau.com/releases/2026.2.5',
                            'Tableau', '2026.2.6', date(2026, 12, 15))[0]
        self.assertEqual(unrelated['release_relevance'], 'unconfirmed')
        self.assertIsNone(unrelated['version'])

if __name__ == '__main__':
    unittest.main()
