"""Evidence-first release research and report generation."""
import argparse
from collections import deque
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit, urljoin

from bs4 import BeautifulSoup
import requests

from .verification import match_official_evidence
from .releases import release_feature_targets
from .capture import capture_page, save_snapshot
from .releases import extract_release_records, release_indexes, discover_release_links, version_matches, known_issues_target
from .scraper import Collector, SEEDS, HOSTS, VERSION, canonical, export, now, redact_text

CATEGORIES = {
    'New features': r'new feature|enhancement|what.s new',
    'AI enhancements': r'\bAI\b|artificial intelligence|einstein|pulse',
    'API and developer updates': r'\bAPI\b|developer|extension|SDK',
    'Security and administration': r'security|vulnerability|permission|authentication|administration',
    'Integrations and connectors': r'connector|integration|connectivity|data source',
    'Bug fixes': r'resolved issue|fixed issue|bug fix|issues fixed',
    'Known issues': r'known issue|limitation|workaround|defect',
    'Compatibility and requirements': r'compatib|requirement|supported platform|operating system',
    'Upgrade considerations': r'upgrade|deprecat|removed|migration|breaking change',
    'Support lifecycle': r'end.of.life|end.of.support|support lifecycle',
    'Build and release information': r'build number|release date|download|maintenance release',
    'Performance improvements': r'performance|optimization|faster',
}
PRODUCTS = ['Tableau Desktop', 'Tableau Server', 'Tableau Cloud', 'Tableau Prep Builder',
            'Tableau Next', 'Tableau Bridge', 'Tableau Mobile']
EXTRA_SEEDS = ['https://help.tableau.com/current/pro/desktop/en-us/whatsnew_desktop.htm',
               'https://help.tableau.com/current/server/en-us/whatsnew.htm',
               'https://www.tableau.com/support/services']


def queries(product, version):
    return [f'{product} {version} {topic}' for topic in [
        'release notes new features', 'Desktop enhancements', 'Server enhancements',
        'Cloud enhancements', 'Prep Builder enhancements', 'API updates', 'security updates',
        'known issues bug fixes', 'system requirements compatibility', 'downloads build history',
        'support lifecycle', 'upgrade deprecated features']]


def source_type(url):
    p = urlsplit(url)
    if p.hostname not in HOSTS:
        return 'Secondary'
    if 'community' in p.path.lower() or p.hostname == 'trailhead.salesforce.com':
        return 'Community'
    return 'Official'


def extract(html, url, product, version, cutoff):
    soup = BeautifulSoup(html, 'html.parser')
    title = soup.title.get_text(' ', strip=True) if soup.title else url
    for element in soup.select('script, style, nav, header, footer, noscript'):
        element.decompose()
    root = soup.find('main') or soup.find('article') or soup.body or soup
    page_versions = set(VERSION.findall(title + ' ' + urlsplit(url).path))
    nodes = root.select('p, li, tr')
    results, seen = [], set()
    for node in nodes:
        if node.find_parent(['tr', 'li']):
            continue
        excerpt = node.get_text(' ', strip=True)
        if len(excerpt) < 40 or excerpt in seen:
            continue
        seen.add(excerpt)
        heading = node.find_previous(['h1', 'h2', 'h3', 'h4'])
        label = heading.get_text(' ', strip=True) if heading else title
        context = label + ' ' + excerpt
        categories = [key for key, pattern in CATEGORIES.items() if re.search(pattern, context, re.I)]
        if source_type(url) == 'Community' and re.search(r'issue|error|failure|fails|crash|bug|workaround|defect', context, re.I):
            categories = ['Known issues'] + [c for c in categories if c != 'Known issues']
        if not categories:
            continue
        local_versions = set(VERSION.findall(context))
        explicit = local_versions or page_versions
        matching_versions = sorted(v for v in explicit if version_matches(v, version))
        relevant = bool(matching_versions)
        # Cross-product mentions are not silently attributed to the requested product.
        supported = [p for p in PRODUCTS if p.lower() in (title + ' ' + context).lower()]
        if product.lower() not in (title + ' ' + context + ' ' + url).lower():
            continue
        availability = None
        for status, pattern in [('Coming Soon', r'coming soon'), ('Preview', r'\bpreview\b'),
                                ('Beta', r'\bbeta\b'), ('GA', r'generally available|general availability')]:
            if re.search(pattern, context, re.I):
                availability = status
                break
        dates = re.findall(r'\b\d{4}-\d{2}-\d{2}\b', excerpt)
        published = None
        for value in dates:
            try:
                if date.fromisoformat(value) <= cutoff:
                    published = value
                    break
            except ValueError:
                pass
        evidence = dict(source_url=url, source_type=source_type(url), source_excerpt=excerpt,
                        section=label, retrieved_at=now(), content_hash=hashlib.sha256(excerpt.encode()).hexdigest())
        limitations = [excerpt] if re.search(r'limit|not supported|cannot|requires', excerpt, re.I) else []
        record = dict(product=product, version=matching_versions[0] if len(matching_versions) == 1 else None,
            matching_source_versions=matching_versions,
            requested_version=version, feature_name=label, category=categories[0], categories=categories,
            description=excerpt, technical_details=None, business_benefit=None,
            availability=availability, supported_products=supported, platform_availability=[],
            release_date=published if re.search(r'release date|released on', excerpt, re.I) else None,
            version_build_numbers=sorted(explicit), limitations=limitations, dependencies=[],
            source_url=url, source_excerpt=excerpt, source_type=source_type(url), evidence=[evidence],
            external_issue_ids=re.findall(r'\bW-\d{5,}\b', context, re.I),
            referenced_issue_urls=[urljoin(url, a['href']) for a in node.select('a[href]')],
            latest_evidence_at=None, verification_status='Unverified', release_relevance='explicit' if relevant else 'unconfirmed',
            verification_notes=[], conflicts=[], review_status='needs_review')
        # Verification applies only to the literal extracted claim, never missing fields.
        if relevant and source_type(url) == 'Official' and supported:
            record['verification_status'] = 'Verified'
            record['verification_notes'].append('Literal passage on an official source explicitly associates version and product; interpretation still requires review.')
        elif relevant:
            record['verification_status'] = 'Partially verified'
        if not relevant:
            record['verification_notes'].append('No explicit association with requested version; excluded from release conclusions.')
        if dates and any(v > cutoff.isoformat() for v in dates):
            record['verification_status'] = 'Unverified'
            record['verification_notes'].append('Passage mentions dates after the research cutoff; historical applicability requires review.')
        results.append(record)
    return results + extract_release_records(html, url, product, version, cutoff)


def consolidate(records):
    """Merge identical claims, retain different claims, flag concrete conflicts."""
    merged = {}
    for record in records:
        key = (record['product'], record['version'], record.get('source_type'), tuple(record['supported_products']),
               re.sub(r'\s+', ' ', record['description']).strip().casefold())
        if key not in merged:
            merged[key] = record
        else:
            for evidence in record['evidence']:
                if evidence not in merged[key]['evidence']:
                    merged[key]['evidence'].append(evidence)
            # Prefer explicit official support for an identical claim.
            if record['verification_status'] == 'Verified':
                merged[key]['verification_status'] = 'Verified'
    values = list(merged.values())
    groups = {}
    for record in values:
        key = (record['feature_name'].casefold(), record['version'], tuple(record['supported_products']))
        groups.setdefault(key, []).append(record)
    for group in groups.values():
        statuses = {r['availability'] for r in group if r['availability']}
        if len(statuses) > 1:
            for record in group:
                record['verification_status'] = 'Conflicting'
                record['conflicts'] = ['Availability differs for the same heading, product and version: ' + ', '.join(sorted(statuses)) + '. Human review required; rollout timing may explain the difference.']
    return values


def discover_brave(search_queries, limit=3):
    key = os.environ.get('BRAVE_SEARCH_API_KEY')
    if not key:
        raise ValueError('BRAVE_SEARCH_API_KEY is required for --search brave')
    found, coverage = [], []
    for query in search_queries:
        try:
            response = requests.get('https://api.search.brave.com/res/v1/web/search',
                headers={'X-Subscription-Token': key, 'Accept': 'application/json'},
                params={'q': query, 'count': limit}, timeout=30)
            response.raise_for_status()
            for result in response.json().get('web', {}).get('results', []):
                url = result.get('url', '')
                # Search snippets never become evidence. The existing collector
                # enforces the public host allowlist for original-page retrieval.
                if urlsplit(url).hostname in HOSTS:
                    found.append(url)
            coverage.append(dict(query=query, status='searched', error=None))
        except Exception as exc:
            coverage.append(dict(query=query, status='failed', error=redact_text(str(exc))))
    return found, coverage


def write_reports(output, records, inventory, coverage, target):
    output.mkdir(parents=True, exist_ok=True)
    pages = coverage.pop('collected_pages', [])
    (output / 'pages.json').write_text(json.dumps(pages, indent=2), encoding='utf-8')
    records = match_official_evidence(consolidate(records))
    export(output, records, inventory)
    # Reuse safe Excel cell serialization; its generic filenames are renamed.
    (output / 'issues.json').replace(output / 'research.json')
    (output / 'report.xlsx').replace(output / 'comparison.xlsx')
    (output / 'coverage.json').write_text(json.dumps(coverage, indent=2), encoding='utf-8')
    (output / 'sources.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
    eligible = [r for r in records if r['release_relevance'] == 'explicit']
    sections = list(CATEGORIES)
    missing = [c for c in sections if not any(c in r['categories'] for r in eligible)]
    catalog = list({(r['product'], r['version'], r['url']): r for r in coverage.get('release_catalog', [])}.values())
    requested = target['version']
    matches = [r for r in catalog if version_matches(r['version'], requested)]
    discovery_status = 'discovered' if matches else 'not_observed_in_visited_pages' if catalog else 'unable_to_verify'
    summary = dict(target=target, collected_pages=len(pages), phase=coverage.get('phase', 'analyze'), source_scope=coverage.get('source_scope', 'offline_or_unspecified'), version_discovery=dict(status=discovery_status,
        matched_releases=matches, observed_versions=sorted({r['version'] for r in catalog}, reverse=True),
        note='Absence from a bounded or failed crawl is not proof that a release does not exist.'), generated_at=now(), total_candidates=len(records),
        release_related_candidates=len(eligible), missing_categories=missing,
        verified_claims=sum(r['verification_status'] == 'Verified' for r in eligible),
        unresolved_claims=sum(r['verification_status'] != 'Verified' for r in records),
        user_reported_issues=sum(r.get('issue_origin') == 'user_reported' for r in records),
        officially_matched_reports=sum(r.get('tableau_confirmation', {}).get('status') == 'official_match' for r in records),
        source_failures=sum(s['status'] == 'failed' for s in inventory),
        completeness='bounded research; category coverage is not proof of exhaustive discovery')
    (output / 'coverage-summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    lines = [f"# {target['product']} {target['version']} release research", '', '## Executive summary', '',
        f"Research cutoff: {target['cutoff']}. Extracted {len(records)} candidates; {len(eligible)} explicitly mention the requested release.",
        '', 'Unknown fields remain empty. Verified means the literal claim is supported by an official passage, not independent testing or a guarantee of complete coverage.',
        '', '## Release overview', '', 'Version discovery: ' + discovery_status + '. Only original source links count as discovered releases.', '', 'Release dates, editions and build numbers require explicit evidence; no defaults are inferred.']
    for category in sections:
        lines += ['', '## ' + category, '']
        selected = [r for r in eligible if category in r['categories']]
        if not selected:
            lines += ['No release-specific evidence collected.']
        for record in selected:
            lines += ['### ' + record['feature_name'].replace('\n', ' '), '', record['description'], '',
                f"Status: {record['verification_status']}; availability: {record['availability'] or 'unknown'}; products: {', '.join(record['supported_products']) or 'unknown'}.", '',
                'Sources: ' + ' '.join(f"[Evidence {i+1}]({e['source_url']})" for i, e in enumerate(record['evidence']))]
            if record['conflicts']:
                lines += ['', 'Conflict: ' + ' '.join(record['conflicts'])]
    lines += ['', '## Product-specific changes', '']
    for product in PRODUCTS:
        lines += [f"- {product}: {sum(product in r['supported_products'] for r in eligible)} candidates."]
    lines += ['', '## Coverage and unresolved verification', '', 'Missing categories: ' + ', '.join(missing), '',
        'Unconfirmed-version candidates are retained in research.json and excluded from release conclusions.', '',
        '## Detailed source references', '']
    lines += [f"- [{s['url']}]({s['url']}): {s['status']}; {s.get('error') or ''}" for s in inventory]
    (output / 'report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    checklist = ['# Known issues and upgrade checklist', '', '- [ ] Confirm target product and exact installed/target builds.',
        '- [ ] Review compatibility, installation requirements and support lifecycle.',
        '- [ ] Validate backups, rollback and staging tests.', '- [ ] Resolve conflicting and unverified claims before upgrade.']
    for r in eligible:
        if any(c in r['categories'] for c in ['Known issues', 'Bug fixes', 'Upgrade considerations']):
            checklist += [f"- [ ] Review {r['feature_name']} ({r['verification_status']}): {r['source_url']}"]
    (output / 'upgrade-checklist.md').write_text('\n'.join(checklist) + '\n', encoding='utf-8')
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=['collect', 'analyze'], default='analyze', help='Collect displays web structure; analyze additionally extracts and verifies claims')
    parser.add_argument('--product', default='Tableau')
    parser.add_argument('--version', required=True)
    parser.add_argument('--cutoff', type=date.fromisoformat, default=date.today())
    parser.add_argument('--url', action='append', default=[])
    parser.add_argument('--url-file', type=Path)
    parser.add_argument('--fixtures', type=Path, help='Offline JSON list: url and html_file (relative to manifest)')
    parser.add_argument('--search', choices=['none', 'brave'], default='none')
    parser.add_argument('--playwright', action='store_true')
    parser.add_argument('--diagnostics', action='store_true')
    parser.add_argument('--max-pages', type=int, default=30)
    parser.add_argument('--depth', type=int, default=2)
    parser.add_argument('--timeout', type=int, default=45)
    parser.add_argument('--output', type=Path, default=Path('research-reports'))
    args = parser.parse_args(argv)
    if not re.fullmatch(r'20\d{2}\.\d{1,2}(?:\.\d+)?', args.version):
        parser.error('--version must be a numeric Tableau release such as 2026.3')
    if args.max_pages < 1 or args.depth < 0 or args.timeout < 1:
        parser.error('Invalid crawl bounds')
    plan = queries(args.product, args.version)
    coverage = dict(phase=args.phase, collected_pages=[], queries=plan, discovery=[], release_catalog=[], scope='Official public sources; community collection is best effort. No private access.', cutoff_policy='Current pages are not historical snapshots; post-cutoff claims require review.')
    records, inventory = [], []
    started = time.monotonic()
    args.output.mkdir(parents=True, exist_ok=True)
    save_snapshot(args.output, [], [], args.version, args.max_pages, 0)
    if args.fixtures:
        for fixture in json.loads(args.fixtures.read_text(encoding='utf-8'))[:args.max_pages]:
            html = (args.fixtures.parent / fixture['html_file']).read_text(encoding='utf-8')
            coverage['release_catalog'].extend(discover_release_links(html, fixture['url']))
            page = capture_page(html, fixture['url'], args.version)
            if page['content_characters']:
                coverage['collected_pages'].append(page)
            found = extract(html, fixture['url'], args.product, args.version, args.cutoff) if args.phase == 'analyze' else []
            records.extend(found)
            inventory.append(dict(url=fixture['url'], status='offline_fixture', record_count=len(found), error=None))
    else:
        seeds = list(args.url)
        if args.url_file:
            seeds.extend(u.strip() for u in args.url_file.read_text(encoding='utf-8-sig').splitlines() if u.strip())
        if args.search == 'brave':
            found, coverage['discovery'] = discover_brave(plan)
            seeds.extend(found)
        defaults = [known_issues_target(args.version)] + release_feature_targets(args.version)
        if args.phase == 'analyze':
            defaults += release_indexes() + EXTRA_SEEDS[:2] + [u for u in SEEDS if urlsplit(u).path.rstrip('/') != '/s/issues'] + EXTRA_SEEDS[2:]
        coverage['source_scope'] = 'explicit_source_list' if seeds else 'public_tableau_known_issues' if args.phase == 'collect' else 'comprehensive_discovery'
        queue = deque((canonical(u), 0) for u in (seeds or list(dict.fromkeys(defaults))))
        collector = Collector(timeout=args.timeout, browser=args.playwright,
                              diagnostics=args.output / 'diagnostics' if args.diagnostics else None)
        visited = set()
        try:
            while queue and len(visited) < args.max_pages:
                url, depth = queue.popleft()
                if url in visited:
                    continue
                visited.add(url)
                entry = dict(url=url, status='failed', record_count=0, error=None)
                try:
                    final, html = collector.fetch(url)
                    discovered = discover_release_links(html, final)
                    coverage['release_catalog'].extend(discovered)
                    requested_links = {r['url'] for r in discover_release_links(html, final, args.version)}
                    page = capture_page(html, final, args.version)
                    if page['content_characters']:
                        coverage['collected_pages'].append(page)
                    entry['content_characters'] = page['content_characters']
                    found = extract(html, final, args.product, args.version, args.cutoff) if args.phase == 'analyze' else []
                    records.extend(found)
                    entry.update(status='collected' if found or (args.phase == 'collect' and page['content_characters']) else 'no_matching_evidence', record_count=len(found), final_url=final)
                    if depth < args.depth:
                        soup = BeautifulSoup(html, 'html.parser')
                        from urllib.parse import urljoin
                        anchors = soup.select('a[href]')
                        anchors.sort(key=lambda a: (0 if '/s/issue?' in a['href'] else 1 if args.version in a['href'] else 2, a['href']))
                        for a in anchors:
                            link = canonical(urljoin(final, a['href']))
                            if urlsplit(link).hostname == 'help.salesforce.com' and urlsplit(link).path.rstrip('/') == '/s/issues':
                                continue  # Keep the version/product filters; do not revisit an unfiltered landing page.
                            if urlsplit(link).hostname in HOSTS and re.search(r'release|whatsnew|issue|support|upgrade|requirement|compatib|security|api|lifecycle', link, re.I):
                                if link in requested_links or (args.phase == 'collect' and urlsplit(link).hostname == 'help.salesforce.com' and urlsplit(link).path.rstrip('/') == '/s/issue'):
                                    queue.appendleft((link, depth + 1))
                                else:
                                    queue.append((link, depth + 1))
                except Exception as exc:
                    entry['error'] = redact_text(str(exc))
                entry['diagnostics'] = collector.last_diagnostics
                inventory.append(entry)
                save_snapshot(args.output, coverage['collected_pages'], inventory, args.version, args.max_pages, time.monotonic() - started)
                print(f"{entry['status']}: {url} ({entry.get('content_characters', 0)} text characters, {entry['record_count']} candidates)" + (f" — {entry['error']}" if entry['error'] else ""), flush=True)
        finally:
            collector.close()
        for url in sorted({u for u, _ in queue} - visited):
            inventory.append(dict(url=url, status='not_visited_page_limit', record_count=0, error=None))
    summary = write_reports(args.output, records, inventory, coverage,
        dict(product=args.product, version=args.version, cutoff=args.cutoff.isoformat()))
    progress_path = args.output / 'progress.json'
    progress_path.write_text(json.dumps(dict(status='finished', captured_pages=summary['collected_pages'], processed_pages=len([s for s in inventory if s['status'] != 'not_visited_page_limit']), elapsed_seconds=round(time.monotonic() - started, 1)), indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))
    if args.phase == 'collect':
        return 0 if summary['collected_pages'] else 2
    return 0 if any(r['release_relevance'] == 'explicit' for r in records) else 2
