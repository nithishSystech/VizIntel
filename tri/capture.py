"""Phase-one page capture. Preserves source structure without feature classification."""
import hashlib
import re
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup
from .scraper import VERSION, now, redact_text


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
    text = ' '.join([title] + [s['heading'] + ' ' + ' '.join(s['paragraphs']) for s in sections])
    return dict(page_id=hashlib.sha256(url.encode()).hexdigest()[:16], source_url=url,
        title=redact_text(title), requested_version=requested_version, source_text=full_text,
        observed_versions=sorted(set(VERSION.findall(text))),
        retrieved_at=now(), sections=sections, links=links,
        content_characters=len(full_text),
        truncated=truncated or full_text_truncated, interpretation_status='collected_content_only',
        note='Source text is displayed as collected. Version mentions do not establish product applicability, verification or resolution.')
