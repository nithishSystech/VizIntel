"""Phase-one page capture. Preserves source structure without feature classification."""
import hashlib
import re
from urllib.parse import urljoin, urlsplit, parse_qs
from bs4 import BeautifulSoup
from .scraper import VERSION, now, redact_text
from .releases import version_matches


def capture_page(html, url, requested_version):
    soup = BeautifulSoup(html, 'html.parser')
    title = soup.title.get_text(' ', strip=True) if soup.title else url
    for element in soup.select('script, style, nav, header, footer, noscript, form, head'):
        element.decompose()
    body = soup.body or soup
    root = soup.find('main') or soup.find('article') or body
    if len(root.get_text(' ', strip=True)) < 150 and len(body.get_text(' ', strip=True)) > len(root.get_text(' ', strip=True)):
        root = body
    full_text = redact_text(root.get_text(' ', strip=True))
    full_text_truncated = len(full_text) > 200000
    full_text = full_text[:200000]
    sections, current = [], dict(heading='Page content', level=0, paragraphs=[])
    sections.append(current)
    count, characters, truncated = 0, 0, False
    for node in root.select('h1, h2, h3, h4, p, li, tr'):
        if node.find_parent(['li', 'tr']):
            continue
        value = redact_text(node.get_text(' ', strip=True))
        if not value:
            continue
        if count >= 500 or characters + len(value) > 200000:
            truncated = True
            break
        count += 1
        characters += len(value)
        if re.fullmatch(r'h[1-4]', node.name):
            current = dict(heading=value, level=int(node.name[1]), paragraphs=[])
            sections.append(current)
        elif value not in current['paragraphs']:
            current['paragraphs'].append(value)
    sections = [s for s in sections if s['paragraphs'] or s['heading'] != 'Page content']
    # Some sites put content in custom components instead of paragraphs.
    if not any(s['paragraphs'] for s in sections):
        fallback_text = redact_text(root.get_text(' ', strip=True))
        if len(fallback_text) > 200000:
            truncated = True
        text = fallback_text[:200000]
        if text:
            sections.append(dict(heading='Visible page text', level=0, paragraphs=[text]))
    links = []
    seen = set()
    for anchor in root.select('a[href]'):
        href = urljoin(url, anchor['href'])
        if urlsplit(href).scheme not in ('http', 'https') or href in seen:
            continue
        seen.add(href)
        links.append(dict(title=anchor.get_text(' ', strip=True) or href, url=href))
        if len(links) >= 150:
            break
    text = ' '.join([title, full_text] + [link['title'] for link in links] + [s['heading'] + ' ' + ' '.join(s['paragraphs']) for s in sections])
    items = []
    if urlsplit(url).hostname == 'help.salesforce.com' and urlsplit(url).path.rstrip('/') == '/s/issues':
        seen_issues = set()
        for link in links:
            parsed = urlsplit(link['url'])
            if parsed.hostname != 'help.salesforce.com' or parsed.path.rstrip('/') != '/s/issue':
                continue
            issue_id = parse_qs(parsed.query).get('id', [''])[0]
            if not issue_id or issue_id in seen_issues:
                continue
            seen_issues.add(issue_id)
            versions = sorted(set(VERSION.findall(link['title'])))
            items.append(dict(title=link['title'], source_url=link['url'], external_issue_id=issue_id,
                mentioned_versions=versions, listing_source=url, source_type='Official issue listing',
                version_scope='explicit_mention' if any(version_matches(v, requested_version) for v in versions) else 'needs_review',
                description=None, interpretation_status='source_listing_only'))
    return dict(page_id=hashlib.sha256(url.encode()).hexdigest()[:16], source_url=url,
        title=redact_text(title), requested_version=requested_version, source_text=full_text,
        observed_versions=sorted(set(VERSION.findall(text))),
        retrieved_at=now(), sections=sections, links=links, items=items,
        content_characters=len(full_text),
        truncated=truncated or full_text_truncated, interpretation_status='collected_content_only',
        note='Source text is displayed as collected. Version mentions do not establish product applicability, verification or resolution.')


def save_snapshot(output, pages, sources, requested_version, max_pages, elapsed_seconds):
    """Atomic per-file checkpoints let the UI read the first captured page early."""
    import json
    from pathlib import Path
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    progress = dict(status='collecting', requested_version=requested_version,
                    processed_pages=sum(s.get('status') != 'not_visited_page_limit' for s in sources),
                    captured_pages=len(pages), max_pages=max_pages,
                    source_failures=sum(s.get('status') == 'failed' for s in sources),
                    elapsed_seconds=round(elapsed_seconds, 1), updated_at=now())
    for name, value in [('pages.json', pages), ('sources.json', sources), ('progress.json', progress)]:
        path = output / name
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(value, indent=2), encoding='utf-8')
        temporary.replace(path)
