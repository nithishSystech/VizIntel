import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from openpyxl import load_workbook
from tri.scraper import Collector, canonical, export, parse_page, safe_url


class ScraperTests(unittest.TestCase):
    def test_resolved_rows_keep_fixed_and_affected_separate(self):
        html = '''<title>Tableau Server 2026.2.3</title><main>
        <h2>Resolved Issues</h2><table><tr><td>1234567</td>
        <td>Workbook export fails when connecting to published data sources.</td></tr></table>
        <h2>Known Issues</h2><p>W-12345678 A separate error remains under investigation.</p></main>'''
        _, _, _, rows = parse_page(html, 'https://www.tableau.com/support/releases/server/2026.2.3', ['2026.2'])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['fixed_versions'], ['2026.2.3'])
        self.assertEqual(rows[0]['affected_versions'], [])
        self.assertEqual(rows[1]['fixed_versions'], [])
        self.assertIsNone(rows[0]['latest_evidence_at'])

    def test_family_filter_does_not_match_other_family(self):
        html = '<title>Tableau Server 2026.3.1</title><p>Performance error on large workbook exports.</p>'
        self.assertEqual(parse_page(html, 'https://www.tableau.com/', ['2026.2'])[3], [])

    def test_modified_date_and_canonical_links(self):
        html = '''<title>Tableau Desktop</title><meta property="article:modified_time" content="2026-12-01T12:00:00Z">
        <p>Error in 2026.2 reported by a user; investigation is ongoing.</p><a href="/support/releases#section">Releases</a>'''
        _, _, links, rows = parse_page(html, 'https://www.tableau.com/', [])
        self.assertEqual(rows[0]['latest_evidence_at'], '2026-12-01T12:00:00+00:00')
        self.assertIn('https://www.tableau.com/support/releases', links)

    def test_excel_strings_do_not_become_formulas(self):
        with tempfile.TemporaryDirectory() as directory:
            export(Path(directory), [{'latest_evidence_at': None, 'title': '=HYPERLINK("evil")'}], [])
            sheet = load_workbook(Path(directory) / 'report.xlsx')['Evidence']
            self.assertEqual(sheet['B2'].data_type, 's')

    def test_unsafe_urls_rejected_before_request(self):
        for url in ['http://www.tableau.com/', 'https://localhost/', 'https://www.tableau.com:8443/']:
            with self.assertRaises(ValueError):
                safe_url(url)
        with patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('127.0.0.1', 443))]):
            with self.assertRaises(ValueError):
                safe_url('https://www.tableau.com/')

    def test_browser_waits_and_records_blocked_assets(self):
        collector = Collector(browser=True)
        collector.pw = MagicMock()
        collector.context = MagicMock()
        page = collector.context.new_page.return_value
        page.goto.return_value.status = 200
        page.url = 'https://help.salesforce.com/s/issues'
        page.title.return_value = 'Known Issues'
        page.content.return_value = '<title>Known Issues</title><main></main>'
        page.locator.return_value.inner_text.return_value = 'Still loading'
        route = MagicMock()
        route.request.url = 'https://unapproved.example/script.js'
        def navigate(*args, **kwargs):
            with patch('tri.scraper.safe_url', side_effect=ValueError('outside allowlist')):
                page.route.call_args.args[1](route)
            response = MagicMock()
            response.status = 200
            return response
        page.goto.side_effect = navigate
        with patch.object(collector, 'allowed', return_value=True), patch.object(collector, 'get', return_value=(page.url, '<html></html>')):
            collector.fetch(page.url)
        page.wait_for_function.assert_called_once()
        page.close.assert_called_once()
        self.assertEqual(collector.last_diagnostics['visible_characters'], 13)
        route.abort.assert_called_once()
        route.continue_.assert_not_called()
        self.assertEqual(collector.last_diagnostics['blocked_requests'][0]['reason'], 'outside allowlist')
        collector.close()

    def test_robots_denial(self):
        collector = Collector()
        with patch.object(collector, 'get', return_value=('https://www.tableau.com/robots.txt', 'User-agent: *\nDisallow: /private')):
            self.assertFalse(collector.allowed('https://www.tableau.com/private'))
            self.assertTrue(collector.allowed('https://www.tableau.com/support'))
        collector.close()


if __name__ == '__main__':
    unittest.main()
