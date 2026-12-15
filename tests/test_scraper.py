import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from openpyxl import load_workbook
from tri.scraper import Collector, canonical, export, parse_page, safe_url, dependency_hosts, diagnostic_url, redact_text, browser_target, source_filters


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

    def test_known_issues_navigation_is_not_an_issue(self):
        html = """<title>Known Issues | Salesforce Help</title><main>
        <p>Learn more about how to navigate the Known Issues site.</p>
        <p>Get updates from the Known Issues team and connect with the Trailblazer Community.</p>
        <p>Known Issues | Salesforce Help</p></main>"""
        self.assertEqual(parse_page(html, 'https://help.salesforce.com/s/issues', [])[3], [])

    def test_known_issue_detail_link_is_a_candidate(self):
        html = '<main><p><a href="/s/issue?id=example">Unable to export a workbook with a published data source</a></p></main>'
        rows = parse_page(html, 'https://help.salesforce.com/s/issues', [])[3]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['linked_urls'], ['https://help.salesforce.com/s/issue?id=example'])

    def test_results_outside_main_and_nested_lists_are_extracted(self):
        html = """<title>Known Issues</title><body><main><p>Learn how to navigate Known Issues.</p></main>
        <div><ul><li><div><a href="/s/issue?id=one">App menu setup page fails to load in Lightning Experience</a></div></li>
        <li><div><a href="/s/issue?id=two">Unable to export a workbook with a published data source</a></div></li></ul></div></body>"""
        rows = parse_page(html, 'https://help.salesforce.com/s/issues', [])[3]
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0]['title'].startswith('App menu'))
        self.assertEqual(rows[0]['linked_urls'], ['https://help.salesforce.com/s/issue?id=one'])
        self.assertEqual(rows[0]['product'], 'Unknown')
        self.assertEqual(rows[0]['affected_versions'], [])

    def test_search_dependencies_are_scoped(self):
        page = 'https://help.salesforce.com/s/issues'
        search = 'https://platform.cloud.coveo.com/rest/search/v2?access_token=secret'
        self.assertEqual(dependency_hosts(page, search, 'fetch', 'POST'), {'platform.cloud.coveo.com'})
        self.assertEqual(dependency_hosts(page, search, 'document', 'GET'), set())
        self.assertEqual(dependency_hosts('https://www.tableau.com/', search, 'fetch', 'POST'), set())
        self.assertEqual(dependency_hosts(page, 'https://platform.cloud.coveo.com/admin', 'fetch', 'GET'), set())
        self.assertEqual(diagnostic_url(search), 'https://platform.cloud.coveo.com/rest/search/v2')
        self.assertNotIn('secret', redact_text('access_token=secret&x=1'))

    def test_hash_filters_survive_queue_and_language_redirect(self):
        requested = "https://help.salesforce.com/s/issues#f[sfcategoryfull]=Tableau%7CTableau%20Server&f[sffound_in_version_external__c]=Winter%20'26"
        queued = canonical(requested)
        final = browser_target('https://help.salesforce.com/s/issues?language=en_US', queued)
        self.assertEqual(source_filters(final)['f[sfcategoryfull]'], ['Tableau|Tableau Server'])
        self.assertEqual(source_filters(final)["f[sffound_in_version_external__c]"], ["Winter '26"])
        self.assertIn('?language=en_US#', final)
        self.assertEqual(canonical('https://www.tableau.com/support/releases#heading'), 'https://www.tableau.com/support/releases')
        self.assertEqual(browser_target('https://help.salesforce.com/login', requested), 'https://help.salesforce.com/login')

    def test_seasonal_filters_are_not_tableau_version_evidence(self):
        url = "https://help.salesforce.com/s/issues#f[sfcategoryfull]=Tableau%7CTableau%20Server&f[sffound_in_version_external__c]=Winter%20'26"
        html = '<main><a href="/s/issue?id=one">Unable to export workbook with a published data source</a></main>'
        row = parse_page(html, url, [])[3][0]
        self.assertEqual(row['requested_source_filters']["f[sffound_in_version_external__c]"], ["Winter '26"])
        self.assertEqual(row['affected_versions'], [])
        self.assertEqual(row['product'], 'Unknown')

    def test_robots_denial(self):
        collector = Collector()
        with patch.object(collector, 'get', return_value=('https://www.tableau.com/robots.txt', 'User-agent: *\nDisallow: /private')):
            self.assertFalse(collector.allowed('https://www.tableau.com/private'))
            self.assertTrue(collector.allowed('https://www.tableau.com/support'))
        collector.close()


if __name__ == '__main__':
    unittest.main()
