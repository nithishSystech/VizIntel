"""Cross-reference user reports with collected official Tableau evidence.

Exact identifiers only. A matched issue is not proof of reproduction or resolution.
"""
from urllib.parse import parse_qs, urlsplit
import re


def official_issue_url(url):
    p = urlsplit(url)
    return p.scheme == 'https' and (
        (p.hostname == 'help.salesforce.com' and p.path.rstrip('/') == '/s/issue')
        or (p.hostname == 'www.tableau.com' and p.path.startswith('/support/releases/')))


def identifiers(record):
    ids = {str(value).upper() for value in record.get('external_issue_ids', []) if value}
    text = ' '.join(str(record.get(k) or '') for k in ['source_excerpt', 'description', 'feature_name'])
    ids.update(re.findall(r'\bW-\d{5,}\b', text.upper()))
    urls = [record.get('source_url', '')] + record.get('referenced_issue_urls', []) + record.get('linked_urls', [])
    for url in urls:
        p = urlsplit(url)
        if p.hostname == 'help.salesforce.com' and p.path.rstrip('/') == '/s/issue':
            ids.update('SF:' + value.upper() for value in parse_qs(p.query).get('id', []))
    return ids


def is_community(record):
    if record.get('source_type') == 'Community':
        return True
    p = urlsplit(record.get('source_url', ''))
    return p.hostname == 'trailhead.salesforce.com' or (
        p.hostname in ('www.tableau.com', 'help.salesforce.com') and 'community' in p.path.lower())


def match_official_evidence(records):
    official = []
    for r in records:
        if is_community(r) or not official_issue_url(r.get('source_url', '')):
            continue
        # A Salesforce record must carry Tableau evidence, not merely be on an official host.
        context = ' '.join([r.get('description', ''), r.get('feature_name', ''), ' '.join(r.get('supported_products', []))])
        if 'tableau' not in context.lower():
            continue
        ids = identifiers(r)
        if ids:
            official.append((r, ids))
    for record in records:
        if not is_community(record):
            record['issue_origin'] = 'official_source' if official_issue_url(record.get('source_url', '')) else 'other'
            record['tableau_confirmation'] = dict(status='not_applicable', matches=[])
            continue
        text = ' '.join(str(record.get(k) or '') for k in ['description', 'feature_name', 'source_excerpt'])
        ids = identifiers(record)
        if not ids and not re.search(r'issue|error|failure|fails|crash|bug|workaround|defect', text, re.I):
            record['issue_origin'] = 'community_context'
            record['tableau_confirmation'] = dict(status='not_applicable', matches=[])
            continue
        record['issue_origin'] = 'user_reported'
        matches = []
        for candidate, candidate_ids in official:
            shared = ids & candidate_ids
            if not shared:
                continue
            user_products, official_products = set(record.get('supported_products', [])), set(candidate.get('supported_products', []))
            if user_products and official_products and not user_products.intersection(official_products):
                continue
            scoped = bool(user_products.intersection(official_products)) and (
                record.get('release_relevance') == candidate.get('release_relevance') == 'explicit'
                and record.get('version') and record.get('version') == candidate.get('version'))
            matches.append(dict(source_url=candidate['source_url'],
                source_excerpt=candidate.get('source_excerpt') or candidate.get('description', ''),
                title=candidate.get('feature_name'), shared_issue_ids=sorted(shared),
                scope_verified=bool(scoped), supported_products=candidate.get('supported_products', []),
                version=candidate.get('version'), source_type='Official'))
        matched = any(m['scope_verified'] for m in matches)
        record['tableau_confirmation'] = dict(
            status='official_match' if matched else 'scope_review' if matches else 'no_match',
            basis='Exact issue identifier or explicit official issue link; no semantic matching.',
            limitation='Matching evidence does not confirm reproduction, an affected build or a fix. No match means no match in this collected dataset.',
            matches=matches)
    return records
