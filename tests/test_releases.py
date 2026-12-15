from datetime import date
import unittest
from tri.releases import extract_release_records, release_indexes, discover_release_links, version_matches

INDEX='https://www.tableau.com/support/releases'
# Synthetic fixture data, not independently researched release dates.
HTML='''<table><thead><tr><th>Version</th><th>Release date</th></tr></thead><tbody>
<tr><td><a href="/support/releases/desktop/2026.2">2026.2</a></td><td>June 9, 2026</td></tr>
<tr><td><a href="/support/releases/desktop/2026.2.1">2026.2.1</a></td><td>July 21, 2026</td></tr>
<tr><td><a href="/support/releases/desktop/2026.20">2026.20</a></td><td>August 1, 2026</td></tr>
</tbody></table>'''

class ReleaseExtractionTests(unittest.TestCase):
    def test_short_rows_and_english_dates(self):
        rows=extract_release_records(HTML,INDEX,'Tableau','2026.2',date(2026,12,15))
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['release_date'],'2026-06-09')
        self.assertEqual(rows[1]['version'],'2026.2.1')
        self.assertEqual(rows[1]['supported_products'],['Tableau Desktop'])

    def test_ambiguous_date_column_remains_unknown(self):
        rows=extract_release_records(HTML.replace('Release date','Last updated'),INDEX,'Tableau','2026.2',date(2026,12,15))
        self.assertIsNone(rows[0]['release_date'])

    def test_direct_short_date_label(self):
        rows=extract_release_records('<p>Release date: June 9, 2026</p>',
          INDEX+'/server/2026.2','Tableau','2026.2',date(2026,12,15))
        self.assertEqual(rows[0]['release_date'],'2026-06-09')

    def test_cutoff_and_other_products(self):
        rows=extract_release_records(HTML,INDEX,'Tableau','2026.2',date(2026,7,1))
        self.assertEqual(rows[1]['release_relevance'],'unconfirmed')
        self.assertIsNone(rows[1]['release_date'])
        self.assertEqual(extract_release_records(HTML,INDEX,'Tableau Server','2026.2',date(2026,12,15)),[])
        self.assertEqual(extract_release_records(HTML,'https://example.org','Tableau','2026.2',date(2026,12,15)),[])

    def test_release_discovery_uses_observed_links(self):
        records=discover_release_links(HTML,INDEX,'2026.2')
        self.assertEqual([r['version'] for r in records],['2026.2','2026.2.1'])
        self.assertEqual(discover_release_links(HTML,INDEX,'2026.5'),[])
        self.assertEqual(discover_release_links(HTML,'https://example.org','2026.2'),[])
        self.assertEqual(discover_release_links('<a href="/support/releases/desktop/2026.2.5">Patch</a>',INDEX,'2026.2.5')[0]['version'],'2026.2.5')

    def test_indexes_do_not_assume_a_version(self):
        self.assertEqual(release_indexes(),[INDEX,INDEX+'/server'])
        self.assertEqual(discover_release_links('<p>Index temporarily unavailable</p>',INDEX,'2026.3'),[])

    def test_family_and_patch_version_boundaries(self):
        self.assertTrue(version_matches('2026.2', '2026.2'))
        self.assertTrue(version_matches('2026.2.5', '2026.2'))
        self.assertTrue(version_matches('2026.2.5', '2026.2.5'))
        self.assertFalse(version_matches('2026.2.6', '2026.2.5'))
        self.assertFalse(version_matches('2026.20', '2026.2'))
        self.assertFalse(version_matches('2026.2.50', '2026.2.5'))
        self.assertFalse(version_matches('2026.2', '2026.2.5'))
        self.assertFalse(version_matches("Winter '26", '2026.2'))

if __name__=='__main__':
    unittest.main()
