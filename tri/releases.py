"""Extract short release rows and explicit release-date labels without guessing dates."""
from datetime import datetime
import re
from urllib.parse import urljoin, urlsplit, quote

from bs4 import BeautifulSoup
from .scraper import VERSION, now

PRODUCT_PATHS = {'desktop': 'Tableau Desktop', 'server': 'Tableau Server',
                 'prep': 'Tableau Prep Builder', 'prep-builder': 'Tableau Prep Builder'}
RELEASE_PATH = re.compile(r'^/support/releases/(desktop|server|prep|prep-builder)/(20\d{2}\.\d{1,2}(?:\.\d+)?)/?$')
MONTH_DATE = re.compile(r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b', re.I)


def parse_release_date(value):
    iso = re.search(r'\b\d{4}-\d{2}-\d{2}\b', value)
    if iso:
        try:
            return datetime.strptime(iso.group(), '%Y-%m-%d').date()
        except ValueError:
            return None
    match = MONTH_DATE.search(value)
    if match:
        for fmt in ('%B %d, %Y', '%B %d %Y'):
            try:
                return datetime.strptime(match.group(), fmt).date()
            except ValueError:
                pass
    return None


def version_matches(observed, requested):
    """A two-part input selects a family; a three-part input selects one exact patch."""
    if not re.fullmatch(r'20\d{2}\.\d{1,2}(?:\.\d+)?', str(observed)):
        return False
    if not re.fullmatch(r'20\d{2}\.\d{1,2}(?:\.\d+)?', str(requested)):
        return False
    observed_parts, requested_parts = observed.split('.'), requested.split('.')
    return observed_parts[:2] == requested_parts if len(requested_parts) == 2 else observed_parts == requested_parts


def known_issues_target(version):
    """Use the public Tableau facet and the entered version, not Salesforce-wide results."""
    if not version_matches(version, version):
        raise ValueError('Invalid Tableau version')
    products = ['Tableau Cloud', 'Tableau Desktop', 'Tableau Next', 'Tableau Server',
                'Tableau Bridge', 'Tableau Prep Builder', 'Tableau Mobile',
                'Tableau APIs and Extensions']
    facet = ','.join('Tableau|' + product for product in products)
    return 'https://help.salesforce.com/s/issues#q=' + quote(version, safe='') + '&f[sfcategoryfull]=' + quote(facet, safe=',')


def release_indexes():
    return ['https://www.tableau.com/support/releases',
            'https://www.tableau.com/support/releases/server']


def release_feature_targets(version):
    parts = version.split('.')
    if len(parts) < 2:
        return []
    family = f'{parts[0]}.{parts[1]}'
    slug = f'{parts[0]}-{parts[1]}'
    return [
        f'https://www.tableau.com/{slug}-features',
        f'https://www.tableau.com/support/releases/desktop/{family}',
        f'https://www.tableau.com/support/releases/server/{family}',
        f'https://www.tableau.com/support/releases/prep/{family}',
        'https://www.tableau.com/support/releases/online',
    ]


def discover_release_links(html, source_url, requested_version=None):
    """Only return links actually present on a collected official page."""
    if urlsplit(source_url).hostname != 'www.tableau.com':
        return []
    soup = BeautifulSoup(html, 'html.parser')
    links, seen = [], set()
    for anchor in soup.select('a[href]'):
        url = urljoin(source_url, anchor['href'])
        parsed = urlsplit(url)
        match = RELEASE_PATH.fullmatch(parsed.path)
        if parsed.scheme != 'https' or parsed.hostname != 'www.tableau.com' or not match:
            continue
        version = match.group(2)
        if requested_version and not version_matches(version, requested_version):
            continue
        if url in seen:
            continue
        seen.add(url)
        links.append(dict(product=PRODUCT_PATHS[match.group(1)], version=version,
                          url=url, discovered_from=source_url))
    return links


def extract_release_records(html, source_url, product, requested_version, cutoff):
    if urlsplit(source_url).hostname != 'www.tableau.com' or 'tableau' not in product.lower():
        return []
    soup = BeautifulSoup(html, 'html.parser')
    candidates = []
    page_match = RELEASE_PATH.fullmatch(urlsplit(source_url).path)
    if page_match:
        for node in soup.select('p, li, tr, div'):
            text = node.get_text(' ', strip=True)
            if len(text) <= 250 and re.search(r'\brelease date\b|\bdate released\b|\breleased on\b', text, re.I) and parse_release_date(text):
                candidates.append((source_url, text, parse_release_date(text)))
                break
    for a in soup.select('a[href]'):
        url = urljoin(source_url, a['href'])
        match = RELEASE_PATH.fullmatch(urlsplit(url).path)
        if urlsplit(url).hostname != 'www.tableau.com' or not match:
            continue
        row = a.find_parent('tr')
        container = row or a.parent
        excerpt = container.get_text(' ', strip=True)
        if len(excerpt) > 1200:
            excerpt = a.get_text(' ', strip=True)
        released = None
        if row:
            table = row.find_parent('table')
            headings = [h.get_text(' ', strip=True) for h in table.select('thead th')] if table else []
            if not headings and table:
                first = table.find('tr')
                headings = [h.get_text(' ', strip=True) for h in first.find_all(['th','td'], recursive=False)] if first else []
            cells = row.find_all(['td', 'th'], recursive=False)
            for index, heading in enumerate(headings):
                if re.fullmatch(r'release date|released|date released', heading, re.I) and index < len(cells):
                    released = parse_release_date(cells[index].get_text(' ', strip=True))
                    break
        if not released and re.search(r'release date|date released|released on', excerpt, re.I):
            released = parse_release_date(excerpt)
        candidates.append((url, excerpt, released))
    results, seen = [], set()
    for release_url, excerpt, released in candidates:
        match = RELEASE_PATH.fullmatch(urlsplit(release_url).path)
        named_product, version = PRODUCT_PATHS[match.group(1)], match.group(2)
        if not version_matches(version, requested_version):
            continue
        if product.lower() != 'tableau' and product.lower() != named_product.lower():
            continue
        key = (release_url, excerpt)
        if not excerpt or key in seen:
            continue
        seen.add(key)
        within_cutoff = not released or released <= cutoff
        results.append(dict(product=product, version=version, requested_version=requested_version,
            feature_name=f'{named_product} {version} release information',
            category='Build and release information', categories=['Build and release information'],
            description=excerpt, technical_details=None, business_benefit=None, availability=None,
            supported_products=[named_product], platform_availability=[],
            release_date=released.isoformat() if released and within_cutoff else None,
            version_build_numbers=[version], limitations=[], dependencies=[],
            source_url=source_url, source_excerpt=excerpt, source_type='Official',
            evidence=[dict(source_url=source_url, source_type='Official', source_excerpt=excerpt,
                           section='Release information', retrieved_at=now())],
            linked_urls=[release_url], referenced_issue_urls=[], external_issue_ids=[],
            latest_evidence_at=None,
            verification_status='Verified' if released and within_cutoff else 'Partially verified',
            release_relevance='explicit' if within_cutoff else 'unconfirmed',
            verification_notes=['Product and version read from an official release link. Release date is populated only from an explicit date label or release-date table column.' +
                (' Date exceeds the research cutoff; excluded from release conclusions.' if not within_cutoff else '')],
            conflicts=[], review_status='needs_review'))
    return results
