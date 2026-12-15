# VizIntel — Tableau web intelligence POC

Enter a Tableau version, collect public web content, and read it in React with its original source links.

**Current scope:** phase-one collection. Feature classification, community-to-official matching and release analysis are separate options. A collected page is not automatically verified release information.

## Run locally

Run these commands from the repository root. Use your existing activated Python virtual environment.

Install dependencies once:

```powershell
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
npm --prefix frontend install
```

Terminal 1 — Python API:

```powershell
python -m tri.api --reports .\tableau-results
```

Terminal 2 — React:

```powershell
npm --prefix frontend run dev
```

Open **http://localhost:5173**. Enter a version and click **Fetch web information**. Keep both terminals running. The Python API is independent of Node and does not require a frontend build.

To update an existing installation, run `git pull origin work` and restart both processes.

## What the UI shows

- **Web content:** collected titles, headings, text blocks, full source text, links and retrieval timestamps.
- **Sources & coverage:** visited URLs, errors, skipped sources and coverage gaps.
- **Findings / User-reported issues:** results of a separate analysis run, when available.
- **Research report / Upgrade checklist:** generated analysis documents, when available.

Page captures appear while collection is still running. The UI displays sources checked, pages captured and elapsed time. It does not wait for the full crawl to finish.

The entered version is passed to Python. Phase-one defaults query public Known Issues with Tableau product facets and the entered version, then follow linked issue-detail records. The later analyze phase additionally attempts official release indexes and documentation. Numeric version families include discovered patches; exact patches match exactly. No patch lists or release dates from chat are hardcoded.

A query filter does not prove that all returned content applies to that version. The UI preserves source text and literal version mentions, and reports whether official release links were discovered.

## Performance and source access

API defaults: **8 pages**, **12-second source-operation timeout**, **180-second worker limit**, one active job per API process.

```powershell
python -m tri.api --reports .\tableau-results --max-pages 8 --source-timeout 12 --job-timeout 180
```

The collector reads complete static pages over HTTP and renders JavaScript pages with Playwright. A denied robots endpoint is remembered for that run instead of repeatedly retried. These limits bound work, not completeness. Network and website response times still vary.

**Observed blocker:** live validation received HTTP 403 from https://www.tableau.com/robots.txt. The current access policy therefore stops release-index collection. Salesforce public content was successfully fetched and displayed. This is an access issue, not proof that a version is unavailable. Access restrictions are not bypassed.

Do not call the POC a complete release report until the required official sources are reachable and their version-specific content is checked.

## Validation evidence

The **POC validation** workflow runs:

1. Python unit/integration tests.
2. React production build.
3. A live browser-to-API collection test.
4. A bounded public-source collection smoke test.

Artifacts include a live UI screenshot, timing proof, collected pages and source errors. The latest live UI test displayed **10 official issue-result cards in 9.01 seconds** on the GitHub runner; this is not a latency guarantee or proof of version-specific coverage. The validated result-card build passed **46 tests**, built React, displayed **10 real official issue-result cards** for version 2026.2, and switched to version 2026.3 through the default API without a custom source file. A five-page live issue collection completed in about **66 seconds with zero source failures**. These are runner measurements, not universal timing guarantees.

```powershell
python -m unittest discover -s tests -v
npm --prefix frontend run build
```

Fixtures in tests are synthetic and never mixed into production collections.

## Files and API

Each UI run writes `tableau-results/runs/<id>/`:

| File | Content |
| --- | --- |
| pages.json | Structured source content |
| sources.json | Source outcomes and errors |
| progress.json | Incremental progress |
| run.log / job.json | Execution log and job state |
| coverage-summary.json | Collection counts, version discovery and coverage |
| research.json / comparison.xlsx | Analysis records (empty in collection-only mode) |
| report.md / upgrade-checklist.md | Report package |

API:

- `GET /api/health`
- `POST /api/research` with `{"version":"2026.2"}`
- `GET /api/research/<id>`
- `GET /api/research/<id>/reports/<filename>`

During an active run, only pages.json, sources.json and progress.json are available as partial results. Final report endpoints become available after completion. Existing report-root access through `/api/reports/<filename>` is retained. Only allowlisted filenames are served.

Statuses: queued, running, completed, no_evidence, failed, interrupted. A source failure remains visible even when another page is collected. A server restart marks unfinished jobs interrupted; this is not a durable distributed queue.

## Optional source configuration

Default collection needs no URL file. To restrict starting sources, create a UTF-8 file with one full URL per line, preserving any filters after #:

```powershell
python -m tri.api --source-url-file .\source-urls.txt --reports .\tableau-results
```

Explicit source lists override the default starting URLs. Only the source host allowlist and scoped Salesforce rendering dependencies are permitted.

## Optional later analysis

```powershell
python -m tri research --version 2026.2 --phase analyze --playwright --output research-reports
```

Or start the API with `--phase analyze`. Analysis extracts literal passages into categories, keeps unknowns empty, flags availability conflicts, and matches community reports to collected official issue evidence using exact identifiers. It does not invent business benefits, dates, fixes or defect IDs. Semantic matching and unrestricted third-party crawling are not implemented.

A generic Verified label means support for a literal claim in collected official evidence. It does not mean Tableau certified a user report. Official issue matching also requires product and version scope; unclear scope stays in review.

Optional Brave search discovery requires `BRAVE_SEARCH_API_KEY` in the environment and `--search brave` on the research CLI. Search snippets are not evidence. Never commit API keys.

## Deployment

Separate images: Dockerfile.api (Python/Chromium) and Dockerfile.frontend (React/Nginx).

```sh
docker compose up --build
```

React is exposed on localhost:5173 and the API on localhost:8004. Generated reports use a named volume. For local use Docker is optional; the two-terminal instructions above are sufficient.

The Vite proxy forwards /api to localhost:8004. Set `VIZINTEL_API_TARGET` before starting Vite to change the upstream. In deployment, configure Nginx's API upstream for the independent API service.

The services run locally by default. Add platform authentication and HTTPS before remote/client deployment. Chromium and Playwright versions are pinned together in requirements-browser.txt and Docker images. The older combined viewer remains available after a UI build through `python -m tri.web --reports tableau-results --port 3000`.


### Focused phase-one results

The default POC source scope is public Tableau Known Issues and linked issue records. It is shown in the UI and saved in coverage metadata. This is deliberately narrower than comprehensive release research, whose official indexes currently return access errors.

Known Issues search results are displayed as structured cards with original title, official issue URL, issue reference and numeric versions literally mentioned in the title. Unknown descriptions/statuses are not filled in. An official issue listing is distinct from independently verified affected/fixed versions or a confirmed community match.

The live test now uses the default API source selection, asserts actual issue cards are visible for 2026.2, switches the input to 2026.3, and checks that the source query changes dynamically. Proof artifacts contain screenshots for both versions. A query with no matching results must be reported honestly; do not manufacture records for a demo.


Latest validated run: https://github.com/nithishSystech/VizIntel/actions/runs/49514163739

Its `poc-validation-results` artifact includes screenshots for 2026.2 and 2026.3, `proof.json`, source captures, logs and the built frontend. This verifies focused Known Issues collection and UI delivery; it does not certify comprehensive release dates, feature coverage or a client deployment.


## Microsoft Foundry category summaries

**[Connection and setup instructions](FOUNDRY_SETUP.md)**

The **AI Summary** tab connects to your existing Foundry agent through Python. Configure the project endpoint and existing classic agent ID or named Responses agent, authenticate the backend with Microsoft Entra ID, and generate a summary after collection finishes. No agent is recreated or modified, and Azure credentials are never placed in React.

```powershell
python -m pip install -r requirements-foundry.txt
Copy-Item foundry.env.example .env
# Edit .env with your actual endpoint and existing agent ID/name.
az login
python -m tri.api --reports .\tableau-results
```

Eight categories cover features, user reports, official evidence, workarounds, fixes, compatibility, upgrade risks and uncertainty. Findings include exact source quotations and source links. The backend rejects malformed responses and citations absent from the supplied excerpts. These checks do not prove semantic correctness; AI summaries require review and do not certify Tableau confirmation.

Summary generation is asynchronous, separately requested and cached for unchanged input/configuration. Explicit regeneration requests a fresh Azure call. Summary and collection remain separate so model latency does not delay web content. Optional Foundry dependencies are installed in the backend images; Compose reads backend values from environment/.env substitution. For deployed authentication use managed identity or approved backend secret bindings.

Automated Foundry tests use mocked Azure calls. A private project connection requires your actual configuration, Azure identity and invocation permissions; no live private-agent connection is claimed from CI.
