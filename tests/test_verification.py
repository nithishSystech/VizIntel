from copy import deepcopy
import unittest
from tri.verification import match_official_evidence

def record(source, issue='W-12345678', version='2026.3', product='Tableau Server'):
    return dict(source_type=source, source_url='https://trailhead.salesforce.com/trailblazer-community/feed/example' if source=='Community' else 'https://www.tableau.com/support/releases/server/2026.3',
        source_excerpt=f'{product} crashes on export. Issue {issue}.', description=f'{product} crashes on export. Issue {issue}.',
        feature_name='Export crash', supported_products=[product] if product else [],
        version=version, release_relevance='explicit' if version else 'unconfirmed', external_issue_ids=[issue])

class ConfirmationTests(unittest.TestCase):
    def test_exact_issue_with_scope(self):
        user, official = record('Community'), record('Official')
        rows = match_official_evidence([user,official])
        self.assertEqual(rows[0]['tableau_confirmation']['status'],'official_match')
        self.assertEqual(rows[0]['tableau_confirmation']['matches'][0]['source_url'],official['source_url'])
        self.assertEqual(rows[1]['tableau_confirmation']['status'],'not_applicable')

    def test_similar_text_is_not_confirmation(self):
        rows=match_official_evidence([record('Community'),record('Official','W-99999999')])
        self.assertEqual(rows[0]['tableau_confirmation']['status'],'no_match')

    def test_unknown_and_different_versions_require_review(self):
        for version in [None, '2026.2']:
            rows=match_official_evidence([record('Community',version=version),record('Official')])
            self.assertEqual(rows[0]['tableau_confirmation']['status'],'scope_review')

    def test_conflicting_products_are_not_matched(self):
        rows=match_official_evidence([record('Community',product='Tableau Desktop'),record('Official')])
        self.assertEqual(rows[0]['tableau_confirmation']['status'],'no_match')

    def test_official_community_host_does_not_confirm(self):
        official=record('Official')
        official['source_url']='https://www.tableau.com/community/example'
        rows=match_official_evidence([record('Community'),official])
        self.assertEqual(rows[0]['tableau_confirmation']['status'],'no_match')

    def test_explicit_official_link_matches_without_w_identifier(self):
        user,official=record('Community'),record('Official')
        user['external_issue_ids']=[];user['description']='Tableau Server crashes on workbook export.'
        user['source_excerpt']=user['description']
        user['referenced_issue_urls']=['https://help.salesforce.com/s/issue?id=a02example']
        official['source_url']='https://help.salesforce.com/s/issue?id=a02example'
        rows=match_official_evidence([user,official])
        self.assertEqual(rows[0]['tableau_confirmation']['status'],'official_match')

    def test_feature_discussion_is_not_reported_defect(self):
        user=record('Community')
        user.update(external_issue_ids=[],source_excerpt='New visualization features are generally available.',description='New visualization features are generally available.',feature_name='New features')
        self.assertEqual(match_official_evidence([user])[0]['issue_origin'],'community_context')

if __name__=='__main__':
    unittest.main()
