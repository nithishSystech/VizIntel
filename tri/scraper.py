"""Bounded, evidence-preserving collection from public Tableau sources."""
import argparse
from collections import deque
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import socket
import time
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

SEEDS = [
    'https://help.salesforce.com/s/issues',
    'https://www.tableau.com/support/releases/server',
    'https://www.tableau.com/support/releases',
    'https://www.tableau.com/support/releases/online',
    'https://www.tableau.com/community',
    'https://trailhead.salesforce.com/trailblazer-community/neighborhoods/tableau',
    'https://help.salesforce.com/s/articleView?id=005461278&language=en_US&type=1',
    'https://www.tableau.com/support/self-help-resources',
    'https://status.salesforce.com/products/Tableau',
    'https://trust.salesforce.com/',
    'https://help.tableau.com/',
]
HOSTS = {urlsplit(u).hostname for u in SEEDS}
VERSION = re.compile(r'\b20\d{2}\.\d{1,2}(?:\.\d{1,3})?\b')
ISSUE = re.compile(r'\b(?:W-\d{5,}|\d{6,9})\b')
AGENT = 'VizIntelResearchBot/0.1'
# Dependencies observed in the public Salesforce Known Issues page, not crawl targets.
DEPENDENCIES = {
    'a.sfdcstatic.com': '/digital/',
    'c.salesforce.com': '/digital/',
    'platform.cloud.coveo.com': '/rest/search/v2',
}


def diagnostic_url(url):
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path, '', ''))


def redact_text(text):
    text = re.sub(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', '[REDACTED_TOKEN]', text)
    return re.sub(r'(?i)((?:access_token|api_key|authorization|token)[=:\s\"\']+)[^&\s\"\'<>]+', r'\1[REDACTED]', text)


def dependency_hosts(page_url, request_url, resource_type, method):
    p = urlsplit(request_url)
    prefix = DEPENDENCIES.get(p.hostname)
    if (urlsplit(page_url).hostname == 'help.salesforce.com'
            and resource_type != 'document' and method in ('GET', 'POST')
            and prefix and p.path.startswith(prefix)):
        return {p.hostname}
    return set()



def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(url):
    p = urlsplit(url)
    fragment = p.fragment if p.hostname == 'help.salesforce.com' and p.path.rstrip('/') == '/s/issues' else ''
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or '/', p.query, fragment))


def browser_target(final, requested):
    destination, original = urlsplit(final), urlsplit(requested)
    if (original.fragment and destination.hostname == original.hostname == 'help.salesforce.com'
            and destination.path.rstrip('/') == original.path.rstrip('/') == '/s/issues'):
        return canonical(urlunsplit(destination._replace(fragment=original.fragment)))
    return canonical(final)


def source_filters(url):
    return {key: value.split(',') for key, value in parse_qsl(urlsplit(url).fragment)
            if key.startswith('f[')}


def safe_url(url, extra_hosts=()):
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname not in HOSTS | set(extra_hosts) or p.username or p.password or p.port not in (None, 443):
        raise ValueError('URL is outside the HTTPS source allowlist')
    addresses = socket.getaddrinfo(p.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('Source resolved to a non-public address')


def parse_page(html, url, families):
    soup = BeautifulSoup(html, 'html.parser')
    links = sorted({canonical(urljoin(url, a['href'])) for a in soup.select('a[href]')
                    if urlsplit(urljoin(url, a['href'])).hostname in HOSTS
                    and urlsplit(urljoin(url, a['href'])).scheme == 'https'})
    title = soup.title.get_text(' ', strip=True) if soup.title else url
    for tag in soup.select('script, style, nav, footer, header, noscript'):
        tag.decompose()
    known_issues = urlsplit(url).hostname == 'help.salesforce.com' and urlsplit(url).path.rstrip('/') == '/s/issues'
    main = (soup.body or soup) if known_issues else (soup.find('main') or soup.find('article') or soup.body or soup)
    text = main.get_text(' ', strip=True)
    # Capture explicit machine-readable update dates only; retrieval is separate.
    updated = None
    for selector in ['meta[property="article:modified_time"]', 'meta[name="last-modified"]']:
        node = soup.select_one(selector)
        if node and node.get('content'):
            try:
                updated = datetime.fromisoformat(node['content'].replace('Z', '+00:00')).isoformat()
            except ValueError:
                pass
    records = []
    # A table row preserves a release issue's own context. For non-table content,
    # paragraphs/list items become evidence candidates, never inferred defects.
    nodes = list(main.select('tr')) + list(main.select('p, li'))
    if known_issues:
        nodes = [a for a in main.select('a[href]')
                  if re.search(r'/s/issue(?:\?|/|$)', urljoin(url, a['href']))]
    seen = set()
    for node in nodes:
        if not known_issues and node.name != 'tr' and (node.find_parent('tr') or node.find_parent('li')):
            continue
        excerpt = node.get_text(' ', strip=True)
        if len(excerpt) < 30 or excerpt in seen:
            continue
        if known_issues:
            detail_links = [a for a in ([node] if node.name == 'a' else node.select('a[href]'))
                            if re.search(r'/s/issue(?:\?|/|$)', urljoin(url, a['href']))]
            if not detail_links and not re.search(r'\bW-\d{5,}\b', excerpt):
                continue
        versions = sorted(set(VERSION.findall(excerpt)))
        page_versions = sorted(set(VERSION.findall(title)))
        matched = sorted({v for v in versions + page_versions
                          if not families or any(v == f or v.startswith(f + '.') for f in families)})
        if families and not matched:
            continue
        if not known_issues and not versions and not page_versions and not re.search(r'issue|error|workaround|incident|defect|resolved', excerpt, re.I):
            continue
        seen.add(excerpt)
        heading = node.find_previous(['h1', 'h2', 'h3', 'h4'])
        section = heading.get_text(' ', strip=True) if heading else ''
        fixed_section = bool(re.search(r'resolved issues|fixed issues|issues fixed', section, re.I))
        product = next((p for p in ['Server', 'Desktop', 'Cloud', 'Prep']
                        if re.search(r'\b' + p + r'\b', title + ' ' + url, re.I)), 'Unknown')
        issue_ids = ISSUE.findall(excerpt) if node.name == 'tr' else re.findall(r'\bW-\d{5,}\b', excerpt)
        evidence_urls = sorted({canonical(urljoin(url, a['href'])) for a in ([node] if node.name == 'a' else node.select('a[href]'))
                                if urlsplit(urljoin(url, a['href'])).scheme == 'https'})
        records.append(dict(
            record_id=hashlib.sha256((url + '\n' + excerpt).encode()).hexdigest()[:20],
            product=product, release_families=sorted(set('.'.join(v.split('.')[:2]) for v in matched)),
            mentioned_versions=versions, page_versions=page_versions,
            affected_versions=[], fixed_versions=page_versions if fixed_section and '/support/releases/' in url else [],
            external_issue_ids=issue_ids, title=excerpt if known_issues else title, section=section,
            evidence_excerpt=excerpt, source_urls=[url], linked_urls=evidence_urls,
            evidence_classification='official_release_entry' if fixed_section and '/support/releases/' in url else 'unverified_candidate',
            resolution_status='fixed_in_release' if fixed_section and '/support/releases/' in url else 'unknown',
            requested_source_filters=source_filters(url),
            published_at=None, source_updated_at=updated, latest_evidence_at=updated,
            retrieved_at=now(), review_status='needs_review',
        ))
    return title, text, links, records


def has_static_content(html, url):
    """Avoid rendering a complete static article or release table a second time."""
    if source_filters(url) or urlsplit(url).hostname in ('help.salesforce.com', 'trailhead.salesforce.com', 'status.salesforce.com'):
        return False
    soup = BeautifulSoup(html, 'html.parser')
    for element in soup.select('script, style, nav, footer, header, head, noscript'):
        element.decompose()
    root = soup.find('main') or soup.find('article') or soup.body or soup
    text = root.get_text(' ', strip=True)
    paragraphs = ' '.join(n.get_text(' ', strip=True) for n in root.select('p, li'))
    return len(text) >= 400 and (len(root.select('tr')) >= 2 or
        (bool(root.select('h1, h2, h3')) and len(paragraphs) >= 300))


class Collector:
    def __init__(self, delay=1.0, timeout=30, browser=False, diagnostics=None):
        self.delay, self.timeout, self.browser = delay, timeout, browser
        self.session = requests.Session()
        self.session.headers['User-Agent'] = AGENT
        self.diagnostics = Path(diagnostics) if diagnostics else None
        self.last_diagnostics = {}
        self.robots = {}
        self.robots_failures = {}
        self.last_request = 0
        self.pw = self.context = self.browser_process = None

    def close(self):
        if self.context:
            self.context.close()
        if self.browser_process:
            self.browser_process.close()
        if self.pw:
            self.pw.stop()
        self.session.close()

    def get(self, url, extra_hosts=()):
        for _ in range(6):
            safe_url(url, extra_hosts)
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            response = self.session.get(url, timeout=self.timeout, allow_redirects=False, stream=True)
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get('Location')
                response.close()
                if not location:
                    raise RuntimeError('Redirect without Location')
                url = canonical(urljoin(url, location))
                continue
            try:
                response.raise_for_status()
                chunks, size = [], 0
                for chunk in response.iter_content(65536):
                    size += len(chunk)
                    if size > 5_000_000:
                        raise RuntimeError('Response exceeded 5 MB limit')
                    chunks.append(chunk)
                return url, b''.join(chunks).decode(response.encoding or 'utf-8', errors='replace')
            finally:
                response.close()
        raise RuntimeError('Too many redirects')

    def allowed(self, url, extra_hosts=()):
        p = urlsplit(url)
        origin = f'{p.scheme}://{p.netloc}'
        if origin in self.robots_failures:
            raise RuntimeError(self.robots_failures[origin])
        if origin not in self.robots:
            rp = RobotFileParser()
            try:
                _, body = self.get(origin + '/robots.txt', extra_hosts)
                rp.parse(body.splitlines())
            except requests.HTTPError as exc:
                if exc.response.status_code != 404:
                    message = 'Cannot verify robots.txt: ' + str(exc)
                    self.robots_failures[origin] = message
                    raise RuntimeError(message) from exc
                rp.parse([])
            except requests.RequestException as exc:
                message = 'Cannot verify robots.txt: ' + str(exc)
                self.robots_failures[origin] = message
                raise RuntimeError(message) from exc
            self.robots[origin] = rp
        return self.robots[origin].can_fetch(AGENT, url)

    def fetch(self, url):
        self.last_diagnostics = {}
        if not self.allowed(url):
            raise RuntimeError('Disallowed by robots.txt')
        final, html = self.get(url)
        if not self.allowed(final):
            raise RuntimeError('Redirect destination disallowed by robots.txt')
        if urlsplit(url).fragment and source_filters(url) and not self.browser:
            raise RuntimeError('Hash-based filters require --playwright; HTTP cannot apply them')
        self.last_diagnostics = dict(retrieval_mode='http')
        if self.browser and not has_static_content(html, final):
            final = browser_target(final, url)
            if self.pw is None:
                from playwright.sync_api import sync_playwright
                self.pw = sync_playwright().start()
                self.browser_process = self.pw.chromium.launch(headless=True)
                self.context = self.browser_process.new_context(user_agent=AGENT, service_workers='block', accept_downloads=False)
            page = self.context.new_page()
            blocked, failed = [], []
            page.on("requestfailed", lambda request: failed.append(dict(url=diagnostic_url(request.url), error=redact_text(request.failure or "unknown"))))
            def route_request(route):
                try:
                    extra = dependency_hosts(final, route.request.url, route.request.resource_type, route.request.method)
                    safe_url(route.request.url, extra)
                    if not self.allowed(route.request.url, extra):
                        raise ValueError('robots denied')
                    route.continue_()
                except Exception as exc:
                    blocked.append(dict(url=diagnostic_url(route.request.url), reason=redact_text(str(exc))))
                    route.abort()
            page.route('**/*', route_request)
            try:
                response = page.goto(final, wait_until='domcontentloaded', timeout=self.timeout * 1000)
                if response and response.status >= 400:
                    raise RuntimeError(f'Browser HTTP {response.status}')
                # Poll the rendered DOM, before extraction. Do not assume
                # DOMContentLoaded means a Salesforce Lightning app has loaded.
                ready = True
                try:
                    page.wait_for_function(r"""() => {
                        if (location.pathname.replace(/\/$/, '') === '/s/issues') {
                            const hasResults = root => {
                                if (root.querySelector('a[href*="/s/issue?"], a[href*="/s/issue/"]')) return true;
                                return [...root.querySelectorAll('*')].some(el => el.shadowRoot && hasResults(el.shadowRoot));
                            };
                            return hasResults(document);
                        }
                        const nodes = [...document.querySelectorAll('main, article, [role=main]')];
                        const text = nodes.map(n => n.innerText || '').join(' ');
                        return text.trim().length >= 300;
                    }""", timeout=self.timeout * 1000)
                except Exception as exc:
                    from playwright.sync_api import TimeoutError as PlaywrightTimeout
                    if not isinstance(exc, PlaywrightTimeout):
                        raise
                    ready = False
                html, final = page.content(), canonical(page.url)
                if urlsplit(final).path.rstrip('/') == '/s/issues':
                    # Playwright pierces open shadow roots; serialized HTML does not.
                    result_links = page.locator('a[href*="/s/issue?"], a[href*="/s/issue/"]').evaluate_all(
                        '(nodes) => nodes.map(a => ({href: a.href, text: a.innerText || a.textContent || ""}))')
                    rendered = BeautifulSoup(html, 'html.parser')
                    container = rendered.new_tag('section')
                    for link in result_links:
                        a = rendered.new_tag('a', href=link['href'])
                        a.string = link['text']
                        container.append(a)
                    (rendered.body or rendered).append(container)
                    html = str(rendered)
                rendered_text = page.locator('body').inner_text(timeout=5000)
                self.last_diagnostics = dict(retrieval_mode='playwright', render_ready=ready, page_title=page.title(),
                    visible_characters=len(rendered_text), requested_source_filters=source_filters(url),
                    final_source_filters=source_filters(final), blocked_requests=blocked[:100],
                    failed_requests=failed[:100])
                if self.diagnostics:
                    self.diagnostics.mkdir(parents=True, exist_ok=True)
                    prefix = self.diagnostics / hashlib.sha256(url.encode()).hexdigest()[:16]
                    prefix.with_suffix('.html').write_text(redact_text(html), encoding='utf-8')
                    prefix.with_suffix('.txt').write_text(redact_text(rendered_text), encoding='utf-8')
                    prefix.with_suffix('.json').write_text(json.dumps(self.last_diagnostics, indent=2), encoding='utf-8')
                    page.screenshot(path=str(prefix.with_suffix('.png')), full_page=True)
                    self.last_diagnostics['artifact_prefix'] = str(prefix)
                # BeautifulSoup cannot inspect shadow DOM. Retain rendered text as
                # unverified evidence only when serialized HTML has no usable text.
                _, parsed_text, _, _ = parse_page(html, final, [])
                if len(parsed_text) < 150 and len(rendered_text) >= 150:
                    fallback = BeautifulSoup(html, 'html.parser')
                    article = fallback.new_tag('article')
                    for line in rendered_text.splitlines():
                        para = fallback.new_tag('p')
                        para.string = line
                        article.append(para)
                    target = fallback.find('main') or fallback.find('article') or fallback.body or fallback
                    target.append(article)
                    html = str(fallback)
            finally:
                page.close()
        visible = BeautifulSoup(html, 'html.parser').get_text(' ', strip=True)
        if re.search(r'verify you are human|access denied|captcha|sign in to (?:continue|view)|log in to continue', visible, re.I):
            raise RuntimeError('Authentication or access challenge; collection stopped')
        return final, html


def export(directory, records, coverage):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    directory.mkdir(parents=True, exist_ok=True)
    records.sort(key=lambda r: r['latest_evidence_at'] or '', reverse=True)
    (directory / 'issues.json').write_text(json.dumps(records, indent=2), encoding='utf-8')
    (directory / 'coverage.json').write_text(json.dumps(coverage, indent=2), encoding='utf-8')
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in [('Evidence', records), ('Coverage', coverage)]:
        ws = wb.create_sheet(name)
        if rows:
            fields = list(rows[0])
            ws.append(fields)
            for row in rows:
                values = []
                for field in fields:
                    value = row.get(field)
                    if isinstance(value, (list, dict)):
                        value = json.dumps(value, ensure_ascii=False)
                    # All collected strings are untrusted; force text cells.
                    if isinstance(value, str):
                        value = ILLEGAL_CHARACTERS_RE.sub('', value)[:32767]
                    values.append(value)
                ws.append(values)
                for cell in ws[ws.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = 's'
            ws.freeze_panes = 'A2'
            ws.auto_filter.ref = ws.dimensions
    wb.save(directory / 'report.xlsx')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--family', action='append', default=[], help='Repeat for each family, e.g. 2026.2; omitted means all')
    parser.add_argument('--url', action='append', help='Override seeds; quote the complete URL including # filters')
    parser.add_argument('--url-file', type=Path, help='UTF-8 file with one complete source URL per line')
    parser.add_argument('--max-pages', type=int, default=30)
    parser.add_argument('--depth', type=int, default=1)
    parser.add_argument('--delay', type=float, default=1.5)
    parser.add_argument('--timeout', type=int, default=30)
    parser.add_argument('--playwright', action='store_true', help='Render using optional Chromium dependency')
    parser.add_argument('--diagnostics', action='store_true', help='Save rendered HTML, text, screenshot and request failures under output/diagnostics')
    parser.add_argument('--output', type=Path, default=Path('reports'))
    args = parser.parse_args()
    if args.max_pages < 1 or args.depth < 0 or args.delay < 0.5 or args.timeout < 1:
        parser.error('Require max-pages >= 1, depth >= 0, delay >= 0.5 and timeout >= 1')
    if any(not re.fullmatch(r'20\d{2}\.\d{1,2}', f) for f in args.family):
        parser.error('Families must use YYYY.N format')
    seeds = list(args.url or [])
    if args.url_file:
        try:
            seeds.extend(line.strip() for line in args.url_file.read_text(encoding='utf-8-sig').splitlines() if line.strip())
        except OSError as exc:
            parser.error(str(exc))
        if not seeds:
            parser.error('URL file is empty')
    if any(source_filters(u) for u in seeds) and not args.playwright:
        parser.error('Hash-based source filters require --playwright')
    queue = deque((canonical(u), 0) for u in (seeds or SEEDS))
    visited, records, coverage = set(), {}, []
    collector = Collector(args.delay, args.timeout, args.playwright, args.output / 'diagnostics' if args.diagnostics else None)
    try:
        while queue and len(visited) < args.max_pages:
            url, depth = queue.popleft()
            if url in visited:
                continue
            visited.add(url)
            row = dict(url=url, final_url=None, status='failed', record_count=0, retrieved_at=now(), error=None, diagnostics={})
            try:
                final, html = collector.fetch(url)
                title, text, links, findings = parse_page(html, final, args.family)
                row.update(final_url=final, status='collected' if findings else 'no_matching_evidence', record_count=len(findings))
                if len(text) < 150 or (args.playwright and not findings and collector.last_diagnostics.get('render_ready') is False):
                    row.update(status='incomplete_or_javascript_shell', error='Insufficient content after rendering; inspect diagnostics for blocked assets, load errors or access barriers' if args.playwright else 'Insufficient visible content; try --playwright --diagnostics')
                for record in findings:
                    records[record['record_id']] = record
                if depth < args.depth:
                    for link in sorted(links, key=lambda value: (0 if re.search(r'/s/issue(?:\?|/)', value) else 1, value)):
                        if urlsplit(link).path.rstrip('/') == '/s/issues':
                            continue  # Do not leave the selected search for an unfiltered index.
                        if re.search(r'/support/releases|/s/issue|/s/article|/questions/|/question/|/incidents/', link, re.I):
                            queue.append((link, depth + 1))
            except Exception as exc:
                row['error'] = redact_text(f'{type(exc).__name__}: {exc}')
            row['diagnostics'] = collector.last_diagnostics
            coverage.append(row)
            print(f"{row['status']}: {url} ({row['record_count']} records)", flush=True)
    finally:
        collector.close()
    queued = sorted({u for u, _ in queue} - visited)
    for url in queued:
        coverage.append(dict(url=url, final_url=None, status='not_visited_page_limit', record_count=0, retrieved_at=None, error=None))
    export(args.output, list(records.values()), coverage)
    print(f'Saved {len(records)} evidence records and coverage to {args.output}')
    return 0


if __name__ == '__main__':
    main()
