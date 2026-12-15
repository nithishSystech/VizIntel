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

## Release research workflow

The existing evidence scraper remains available. The new `research` command adds bounded discovery, passage extraction, conservative product/version checks, exact-claim deduplication, availability conflict flags, and a complete report package:

```powershell
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m tri research --product Tableau --version 2026.3 --cutoff 2026-12-15 --playwright --diagnostics --max-pages 30 --depth 2 --output research-reports
```

Use `--url` or `--url-file source-urls.txt` to supply specific official URLs, including the filtered Known Issues URL. Default discovery follows links from release notes, documentation, known issues, community, and support starting points. Optional targeted web discovery:

```powershell
$env:BRAVE_SEARCH_API_KEY = "your-key"
python -m tri research --version 2026.3 --search brave --playwright --output research-reports
```

The fixed Brave endpoint receives only the research queries. Keys are read from the environment and never included in reports. Original pages must be retrieved; snippets are not used as evidence. Only the existing source host allowlist is collected; third-party articles are not yet ingested. Public community evidence is best effort; private/Slack content requires a separately authorized integration. Search API errors are recorded in coverage.json.

Outputs:

- `report.md`: executive summary, release overview, categorized claims with citations, product counts, source references and gaps.
- `research.json`: structured claims, product/version context, availability, limitations, evidence excerpts, confidence and conflicts.
- `comparison.xlsx`: Evidence and Coverage worksheets.
- `sources.json`: visited sources, errors and pages skipped by the crawl budget.
- `coverage.json`: query plan and discovery outcomes.
- `coverage-summary.json`: category gaps, candidate counts and verification totals.
- `upgrade-checklist.md`: known-issue/upgrade review actions plus generic deployment checks.

Verification is rule-based, not an LLM's assertion. A `Verified` label applies to the literal passage only when an official source explicitly associates the release and named Tableau product. Unknown fields stay null/empty; technical explanations and business benefits are not synthesized. The extractor uses paragraphs, list items, table rows and headings; custom components may require further adapters. Source facts are not independently tested. Different availability claims for the same heading/product/version are flagged for review rather than overwritten. Only identical passages with identical product/version context are merged; semantic duplicates may remain. Records without explicit release relevance are kept for review and excluded from report conclusions. Current pages cannot establish a past snapshot: cutoff dates guide review, not archival reconstruction. Missing coverage must not be described as absence of features or issues. No exhaustive crawl or client-ready factual verification is claimed.

### Offline validation

`--fixtures manifest.json` disables network collection. The manifest is a JSON list of `{ "url": "https://official-source/...", "html_file": "page.html" }`, with HTML paths relative to the manifest. Fixture documents are test inputs, not production evidence. Run `python -m unittest discover -s tests -v` for extraction, conflict, deduplication and full export tests.

### Headless Linux deployment

```sh
docker build -t vizintel .
docker run --rm --init --shm-size=1g --memory=4g --cpus=2 -v "$PWD/research-reports:/data/research" vizintel research --version 2026.3 --playwright --output /data/research
```

Ensure the mounted output directory is writable by the image's `pwuser`. The image pins Playwright and Chromium together, runs as non-root and uses headless mode. No GUI or hardcoded Windows path is required. Set `BRAVE_SEARCH_API_KEY` with your scheduler's secret mechanism and pass it as an environment binding when using Brave. Use a scheduled container/job for recurring research and retain logs and outputs per run. Exit code 2 indicates no release-related candidates. Deployment sizing is provisional; enforce limits, restrict network egress and validate website access on the actual server. The Docker image must be built and smoke-tested in your deployment environment before production use.

## React report viewer

Install Node.js 22 LTS or newer, then run these from the project root in VS Code PowerShell:

```powershell
git pull origin work
npm --prefix frontend install
npm --prefix frontend run build
python -m tri.web --reports .\tableau-results --port 3000
```

Open **http://localhost:3000**. Keep the terminal running. If your report folder is `research-reports`, replace `tableau-results` in the command with that folder name. The UI loads the existing JSON/Markdown files; **Refresh** reads the latest completed output. The version form starts new research jobs through the Python API; existing reports are never edited. Findings support text search, category/status filters, evidence detail panels and JSON export. Sources & coverage shows incomplete/failed collection and missing categories. Report and checklist tabs show the original Markdown as plain text with download buttons. Verified counts use only explicit `Verified` labels; candidate counts are never presented as confirmed defects.

Alternatively use **Import reports** to select `research.json` (or legacy `issues.json`) alongside `sources.json`, `coverage-summary.json`, `coverage.json`, `report.md` and `upgrade-checklist.md`. Files stay in the browser tab and are not uploaded. This works on a statically hosted build with no Python server. Importing a new batch replaces the previous run. Empty datasets and errors are shown explicitly; no synthetic/demo data is mixed into real results.

The report server defaults to localhost and serves only an allowlist of report filenames and built frontend assets. No directory listing or arbitrary file access is exposed. The research API accepts only a validated version. Bind to another host only behind your deployment's authentication and access controls; reports may contain confidential data. This lightweight server is for local viewing and controlled deployments, not a public authenticated application.

For UI development: `npm --prefix frontend run dev` (static file import mode). For a deployable viewer container:

```sh
docker build -f Dockerfile.ui -t vizintel-ui .
docker run --rm -p 127.0.0.1:3000:3000 -v "$PWD/tableau-results:/reports" vizintel-ui
```

The viewer container runs as a non-root user and reads reports from a writable mount when starting jobs. Existing worker Dockerfile remains the research execution image. Put public hosting behind HTTPS/authentication using your organization's platform; no login system is bundled.


## Run research from the React UI

From the project root in your activated Python environment:

```powershell
git pull origin work
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
npm --prefix frontend install
npm --prefix frontend run build
python -m tri.web --reports .\tableau-results --port 3000
```

Open **http://localhost:3000**, enter `2026.3` in **Research a Tableau release**, and click **Start research**. The UI polls the job status, shows the research log, and loads that run's results when finished. No source URL file is required. If you want to restrict collection to your selected sources, create the file first and start the server with `--source-url-file .\source-urls.txt`. Source selection is server configuration; clients cannot supply commands, paths or arbitrary URLs.

API endpoints:

- `POST /api/research` with JSON `{ "version": "2026.3" }` returns HTTP 202 and a run ID.
- `GET /api/research/<id>` returns status, version, timestamps, errors and a bounded log tail.
- `GET /api/research/<id>/reports/research.json` (or another allowlisted report filename) reads a finished run.
- `GET /api/reports/<filename>` continues to serve files at the configured report folder's root.

Statuses: `queued`, `running`, `completed`, `no_evidence`, `failed`, `interrupted`. A completed job does not imply verified release coverage. `no_evidence` loads the empty dataset and coverage gaps rather than claiming collection succeeded. Only one job runs per server process; a concurrent request receives HTTP 409. Reports and job metadata are saved in `tableau-results/runs/<id>/`, including `run.log` and `job.json`. Runs have a default 30-minute process timeout and 30-page crawl cap, adjustable with `--job-timeout` and `--max-pages` (1–100). A restarted server reports unfinished runs as interrupted; it does not resume them. Refreshing the browser loses its selected job; its output remains available by run ID or file import. Static hosting supports viewing/import only; starting jobs needs the Python backend.

The worker uses the active Python interpreter with an argument list and no shell. Version input is strictly validated. The backend keeps Playwright work outside HTTP request threads so status requests stay responsive. This is a local/single-process job service, not a durable multi-worker queue. Protect the backend with platform authentication before remote deployment. The UI Dockerfile now includes Python research dependencies and Chromium; `/reports` must be writable by `pwuser` for job output. Container build validation remains subject to registry availability.

For separate development processes, use the standalone API instructions below. Vite proxies `/api` to port 8004; no frontend build is needed to start the API.


## Separate backend and frontend (recommended)

The Python backend and React frontend now run independently. **Separating them does not remove the need for Node.js to run/build React.** If Windows denies `node.exe`, you can still run the API now; the frontend needs an approved Node installation or a separate Docker/server build.

**Terminal 1 — Python API**, from the project root with your virtual environment active:

```powershell
git pull origin work
python -m tri.api --reports .\tableau-results
```

API: **http://localhost:8004/api/health**. It does not require `frontend/dist`, npm or Node. Research jobs still require the Python dependencies and Playwright/Chromium installation documented above. Optional source configuration: `--source-url-file .\source-urls.txt`.

**Terminal 2 — React frontend**, from the same project root, once Node is working:

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

UI: **http://localhost:5173**. Enter a version and click **Start research**. React calls `/api`; the Vite development proxy forwards requests to Python on port 8004. Keep both terminals running. No `npm run build` is required for this development setup. To change the API port, start Python with `--port` and set `$env:VIZINTEL_API_TARGET = "http://127.0.0.1:YOUR_PORT"` before starting Vite. This environment variable is a server-side proxy target, not a browser secret or build-time setting.

You can test research without React in another PowerShell terminal:

```powershell
$job = Invoke-RestMethod -Method Post -Uri "http://localhost:8004/api/research" -ContentType "application/json" -Body '{"version":"2026.3"}'
Invoke-RestMethod -Uri "http://localhost:8004/api/research/$($job.id)"
```

Separate deployment images are `Dockerfile.api` (Python/Chromium only) and `Dockerfile.frontend` (React build and Nginx). With Docker installed and permitted:

```sh
docker compose up --build
```

This exposes React on **localhost:5173** and the API on **localhost:8004**. Nginx forwards `/api` to the independent `api` service, keeping browser requests on one origin. The named `reports` volume persists generated runs; `docker compose down` preserves it, whereas adding `-v` deletes it. Each image can be deployed independently with the proxy upstream adjusted for your server. Compose does not supply authentication/HTTPS; configure those on your deployment platform before remote access. The older combined `python -m tri.web` launch mode remains available for existing installations.


## Community reports and matching official Tableau evidence

The UI includes a **User-reported issues** view, match-state filters and a comparison panel showing the community passage next to the collected official issue/release-note passage. These are separate from the generic claim-level Verified label.

New research runs save `issue_origin` and `tableau_confirmation` on each record:

- `official_match`: an exact issue identifier (W-ID or official Salesforce issue permalink) connects collected community and official evidence, with agreeing named Tableau product and explicit release scope.
- `scope_review`: an official issue identifier matches, but product/version association is incomplete or differs.
- `no_match`: no matching official evidence was found in the collected dataset. This is not evidence that a defect does not exist.
- `not_applicable`: the record is not a user-reported issue.

Only collected official Salesforce issue-detail pages and Tableau release notes qualify as matching official evidence, and they must explicitly carry Tableau context. Community pages on an official domain cannot confirm themselves. Similar wording alone is never matched. Exact shared IDs, original URLs and source passages remain visible. Matching does not prove reproduction, an affected patch or a fix, and nothing is submitted to Tableau for certification.

Community collection is still best effort and access-dependent. Missing or private discussions will not appear. Older report files lack the new classification; **start a new research run** to populate matches. The UI does not invent examples when none are collected.

Regression tests: `python -m unittest discover -s tests -v`. The tests in `tests/test_verification.py` cover exact IDs, official permalinks, product conflicts, version uncertainty, non-defect discussions and false confirmation from community hosts. This enhancement was prepared through GitHub while the Cloud execution environment was unavailable; these new tests and the frontend build still need to run before deployment.


## Release index and short metadata rows

Default research now attempts version-specific Desktop, Server and Prep release URLs before the broad discovery indexes. These URLs are discovery candidates, not assertions that the release exists. Explicit `--url` / `--url-file` source lists retain priority. Matching version links are prioritized during bounded crawling.

A separate parser reads short official release-table rows and explicitly labelled release-date fields, including English month dates. It preserves maintenance versions and product associations. Unlabelled dates and last-update columns are not promoted to release dates; future dates outside the research cutoff remain unconfirmed. No dates from chat or search snippets are hardcoded.

Source access errors (including robots 403 responses) still stop collection. Seeing information in a normal browser does not establish automated access from the worker. Inspect the latest run's `sources.json` and `run.log` when the UI shows source problems. These parser changes and `tests/test_releases.py` were prepared while Cloud execution was unavailable; the new tests and live extraction still require validation.


## Dynamic release discovery (replaces generated candidate URLs)

The entered version is passed unchanged from React to the API and the research worker. The worker now starts at official release indexes and follows actual discovered release links. It no longer generates Desktop/Server/Prep release URLs by inserting the input. Families include discovered patches (`2026.2` includes `2026.2.1`); exact patches use their own numeric boundary (`2026.2.5` does not match `2026.2.50`). No list of supported release versions is hardcoded.

`coverage-summary.json` and the UI show `version_discovery`: `discovered`, `not_observed_in_visited_pages`, or `unable_to_verify`. The latter two do not declare the version invalid or nonexistent; index access, pagination and crawl limits can prevent discovery. Observed versions and matched product-specific links are retained. Explicit source URL lists remain supported and constrain the starting scope. The old version-specific candidate URL behavior described earlier in this README is superseded by this index-first workflow.

Failure lines in the research log now include their actual error message instead of just `failed`. This does not bypass access denials. A failed index must be resolved before complete release discovery can be claimed.

New discovery tests and the frontend build still require execution: these changes were prepared through the GitHub connection while the Cloud workspace was unavailable.


## Version attribution

The same numeric-boundary matcher is now used for release-link discovery, metadata extraction and claim extraction. A family input (`2026.2`) can match observed `2026.2` and its patches, while a patch input (`2026.2.5`) matches only that exact patch. It cannot match `2026.2.50`, another family or a Salesforce seasonal label.

Claim records retain `requested_version` separately from `matching_source_versions`. The primary `version` field is populated only when exactly one matching version is observed in the source context. A family request no longer relabels a `2026.2.5` passage as `2026.2`. Multiple source versions remain explicitly listed rather than arbitrarily choosing one. These associations do not imply affected/fixed versions; role-specific evidence is still required.

Source-access failures remain independent from version matching. If a new run returns zero candidates, inspect the actual error text in its research log. These changes were prepared while the Cloud workspace was unavailable; the new version-boundary and attribution tests have not been executed here.


## Phase 1: fetch web pages and show their structure

The API now defaults to **collection mode**. Start it normally:

```powershell
python -m tri.api --reports .\tableau-results
```

Open React, enter a version and click **Fetch web information**. The default **Web content** view displays original page titles, section headings, text blocks, links, retrieval timestamps and versions literally mentioned in the page. It does not require a feature classification or verification match. The UI distinguishes collected pages from classified features. A page may cover multiple releases; selecting a version does not make every paragraph apply to it.

Each run writes `pages.json`, available at `GET /api/research/<id>/reports/pages.json` and through file import. Collection succeeds when visible page content is captured, even if no claim records are extracted. An empty application shell does not count as content. Captures are bounded to 500 blocks / 200,000 text characters and 150 links per page; truncation is marked. Navigation, scripts and forms are omitted, and text is rendered without executing HTML.

Standalone collection:

```powershell
python -m tri research --version 2026.2 --phase collect --playwright --output tableau-results
```

Later feature/issue analysis remains available with `--phase analyze` on either the research command or API startup. The standalone research CLI retains its prior analyze default for backward compatibility; the UI/API default is collect. Source access errors still stop collection and are displayed directly in Web content. These changes do not bypass 403 responses or authentication.

The phase-one tests in `tests/test_capture.py` cover structured short text, navigation exclusion, empty shells and collection output without classified claims. They and the updated frontend build remain unexecuted here because the Cloud workspace is unavailable. After pulling, restart the API so its new collection default takes effect.
