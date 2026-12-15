# VizIntel — Tableau Release Intelligence

Collect public Tableau release and issue evidence from the sources listed in the project discussion. This is a bounded research collector, not a complete search index or an AI summarizer. Findings require review before client delivery.

## Setup

Python 3.10 or newer:

```sh
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Run

```sh
python -m tri --family 2026.2 --family 2026.3 --max-pages 30 --output reports
```

Omit `--family` to collect all discoverable version families. Release versions are extracted from source content, not a hardcoded patch list. Filter values do not assert that the releases exist.

Run one source first:

```sh
python -m tri --url https://www.tableau.com/support/releases/server --max-pages 5 --depth 1
```

Default seeds cover Salesforce Known Issues, Tableau Server/release index/Cloud release notes, Tableau Community, Trailblazer Tableau neighborhood, the migration article, self-help resources, Tableau status, Salesforce Trust, and Tableau documentation. Crawling follows relevant release, issue, article, question, and incident links up to `--depth` (default 1) and a global `--max-pages` limit. Increase bounds deliberately. Broad documentation, community and status homepages are discovery starting points; full-site search, Slack access and authenticated APIs are not implemented.

For JavaScript-rendered sites, optionally install Playwright:

```sh
python -m pip install 'playwright>=1.49,<2'
python -m playwright install chromium
python -m tri --playwright --url https://help.salesforce.com/s/issues --max-pages 3
```

On Linux, Chromium may also require OS dependencies (`python -m playwright install --with-deps chromium` where installation is permitted). Browser requests are restricted to the source host allowlist; third-party assets are blocked, which can prevent some sites from rendering. Authentication/CAPTCHA barriers are reported, not bypassed. The scraper uses public access only; it does not read saved browser credentials.

## Output

- `issues.json`: evidence candidates with excerpts, source and linked URLs, product, mentioned/page versions, IDs, source dates and retrieval dates.
- `coverage.json`: collection outcomes, errors, empty results, rendering warnings and URLs skipped by the page limit.
- `report.xlsx`: Evidence and Coverage worksheets, with untrusted strings stored as text.

Records sort by explicit source update date; undated records come last. Retrieval time is never substituted for an issue update date. Page update dates describe the page, not necessarily each individual issue. Only release rows under an explicit resolved/fixed heading are marked as fixed; affected versions are left empty rather than inferred. Other records remain unverified candidates. Product/version attribution and extraction are heuristic and need human review. Exact page-and-excerpt duplicates are removed; cross-source semantic deduplication is not performed.

HTTP failures (including 403/429), robots denials and access challenges are retained in Coverage. No matching evidence is not proof of no issues. Read Coverage even when the command completes successfully. Requests have a 30-second timeout and 5 MB response limit. Requests are sequential with a default 1.5-second minimum interval; no automatic retries occur. Use only sources you are authorized to collect and retain.

## Verification

```sh
python -m unittest discover -s tests -v
```

Tests cover fixed/affected distinctions, family filtering, dates, URL restrictions, robots handling, and Excel formula injection protection.

### Diagnose an empty browser run

```powershell
python -m tri --playwright --diagnostics --url "https://help.salesforce.com/s/issues" --max-pages 1 --timeout 45 --output reports-playwright
```

The browser now waits up to `--timeout` seconds for substantive main/article content instead of a fixed 1.5 seconds. `--diagnostics` saves the rendered HTML, visible text, screenshot and blocked/failed request list in `reports-playwright/diagnostics`. Coverage includes the title, character count, readiness result and diagnostic prefix. These public-page captures may contain source content; review them before sharing. A timeout is diagnostic evidence, not proof that the source has no issues. The allowlist remains enforced: inspect blocked request hosts before considering additional source integrations. No access restrictions are bypassed. Headless mode remains the default for deployment servers.

Salesforce Known Issues uses Coveo search. Browser subrequests from Salesforce Help now permit the observed `/rest/search/v2` dependency on `platform.cloud.coveo.com`, and `/digital/` assets on `a.sfdcstatic.com` and `c.salesforce.com`, subject to public-address and robots checks. These hosts are not crawl targets or permitted document navigations. Analytics/chat providers remain blocked. The Known Issues landing page requires issue detail links or explicit W-IDs before producing candidates; navigation/help text is excluded. Diagnostic request URLs omit query strings, and text captures redact common token values. Treat captures as potentially sensitive and inspect them before sharing.

Known Issues result links are read across the rendered document, including open shadow roots and results outside `<main>`. Each detail link becomes a separate unverified candidate with its own title and URL. Detail pages are prioritized when the crawl budget permits. A one-page run only collects the index; use `--max-pages 6 --depth 1` to follow some results. The default Known Issues index includes all Salesforce products: its records must not be treated as Tableau-specific until product and version evidence is validated.

### Use a filtered Known Issues URL

Copy the complete browser URL (including everything after `#`) into a UTF-8 text file named `source-urls.txt`, one URL per line. Then run:

```powershell
python -m tri --playwright --diagnostics --url-file source-urls.txt --max-pages 6 --depth 1 --timeout 45 --output tableau-check
```

Known Issues hash filters survive canonicalization and HTTP language redirects before browser navigation. Hash-filtered URLs require Playwright; HTTP alone cannot apply them. Requested filters and final URL filters are recorded as provenance, not proof of an issue's affected versions or product. Salesforce seasonal selections such as `Winter '26` are not mapped to Tableau `2026.2`/`2026.3`. Do not add `--family` unless you want to discard results lacking explicit numeric version evidence. Linked detail pages are prioritized; pagination through every search result is not implemented. Confirm the rendered filters and result content before claiming complete Tableau coverage.
