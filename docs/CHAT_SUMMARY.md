# VizIntel — Conversation Summary and Project Handover

This document summarizes the discussion so far, the latest implemented behavior, validation evidence, and remaining setup. It is a handover summary rather than a verbatim transcript. Earlier uploaded files are listed for context; their full contents are not reproduced here.

## 1. Project objective

Build a Tableau release-intelligence proof of concept that accepts a version dynamically, retrieves information from trusted web sources, displays structured content in React, and produces detailed category-wise summaries. The POC needs to be credible for a manager/client demonstration, responsive, traceable to sources, and suitable for eventual server deployment.

The user also requested user-reported issues alongside matching official Tableau/Salesforce evidence. Similar wording alone must not establish that Tableau has confirmed a community report.

## 2. Repository and working locations

- GitHub repository: https://github.com/nithishSystech/VizIntel
- Working branch used for implementation: `work`.
- User's Windows checkout: `C:\Nithish\UseCases\VizIntel\VizIntel`.
- This chat cannot directly access that Windows directory. Cloud workspaces and the user's computer are separate.
- The Cloud configuration screenshot showed the repository connected. Repository selection does not by itself establish that a checkout is ready or code has been pushed.
- The Cloud execution environment experienced startup failures. Repository changes and CI validation were performed through the connected GitHub tools when the executor was unavailable.

## 3. Evolution of the requirements

1. Implement a Python scraper for the Tableau intelligence concept described in an uploaded Markdown discussion.
2. Use Playwright for JavaScript-rendered Salesforce/Tableau pages.
3. Add diagnostics and coverage reporting for failures, empty results, and incomplete JavaScript shells.
4. Support research by a user-supplied release version rather than a fixed version.
5. Expose the Python research script through a backend API.
6. Add a React UI with version input, source content, findings, coverage, and reports.
7. Keep frontend and backend separately runnable and support deployment configuration.
8. Improve responsiveness after research runs exceeded five minutes and returned little useful content.
9. Prioritize fetching and displaying structured webpage content before deeper feature classification.
10. Show community reports with traceable official matches when evidence supports them.
11. Integrate an existing Microsoft Foundry agent for detailed category summaries in the React application.

## 4. Sources discussed

Sources included Salesforce Known Issues, Tableau release/download pages, Tableau help/documentation, Tableau community and Trailblazer Community, Salesforce status, and Tableau trust/support resources.

Important URLs:

- https://help.salesforce.com/s/issues
- https://www.tableau.com/support/releases
- https://www.tableau.com/support/releases/server
- https://www.tableau.com/support/releases/online
- https://www.tableau.com/community
- https://trailhead.salesforce.com/trailblazer-community/neighborhoods/tableau
- https://help.tableau.com/
- https://status.salesforce.com/products/Tableau
- https://trust.salesforce.com/

The user supplied a Salesforce Known Issues URL with Tableau product, issue-status, and release-version facets. This established a useful public collection entry point. The latest collection path uses Tableau facets and the requested version dynamically, then follows issue-detail links.

Public Known Issues collection was demonstrated without a community login. This does not establish anonymous access to all community content. No Salesforce/Trailblazer community login integration has been completed in the current implementation.

## 5. Problems encountered and lessons

| Problem | Finding / response |
| --- | --- |
| `.venv/bin/python` failed on Windows | That path is for Unix-like systems. Use activated `python` or `.\.venv\Scripts\python.exe`. |
| `PermissionError: [WinError 5] Access is denied` | A subprocess was denied execution. A later standalone Playwright test printed `Chromium started`, confirming Chromium could launch in that environment. |
| `source-urls.txt` not found | `--url-file` requires an existing file at the specified path relative to the current directory, or an absolute path. |
| `node.exe: Access is denied` | Node itself was blocked; separating frontend/backend does not remove React tooling's Node requirement. The user later reported Node was updated. |
| Unquoted `C:\Program Files\...` failed in PowerShell | Paths containing spaces require quoting and the PowerShell call operator, for example `& "C:\Program Files\nodejs\node.exe" --version`. |
| Backend demanded a React build | A standalone API entry point was added so the Python backend can run independently of a frontend build. |
| Zero records despite apparently successful collection | A rendered page or a collection status is not proof of extracted, relevant issue evidence. Raw page content and classified candidates must be distinguished. |
| Source problems counter showed errors but details were empty | Coverage and diagnostics needed visible source outcomes and errors. An empty details panel should not be interpreted as a successful run. |
| Version-specific release URLs failed | Requested versions must drive discovery, but a constructed URL is not proof that a release exists. Failed URLs and unavailable sources must remain visible. |
| Research took more than five minutes | The immediate priority became public-source collection and progressive UI display, with optional AI summarization afterward. |

The user pasted release dates for Tableau 2026.2 and tested versions including 2026.2, 2026.3, and 2026.5. Those pasted dates are user-provided context, not independently established release facts in this summary. The application must use fetched evidence for availability, dates, affected versions, and fixes.

## 6. Current application architecture

```text
React UI
  -> Python API
      -> Public web collection / Playwright
      -> Saved source pages, coverage, and progress
      -> Optional Microsoft Foundry summary request
          -> Validate structured output and quotations
          -> Save and display category summaries
```

- Frontend: React, with a separate development server, normally port `5173`.
- Backend: Python; standalone entry point `python -m tri.api`, normally port `8004`.
- Collection and summary work run asynchronously.
- Source snapshots are persisted as collection progresses, allowing early display.
- Reports are written to the configured reports directory rather than existing only in terminal output.
- The API uses research-run subdirectories beneath its configured reports root.
- Common files include `pages.json`, `sources.json`, and `progress.json`; other report files depend on the selected workflow.
- Earlier workflows also produced `issues.json`, `coverage.json`, and `report.xlsx`.

UI areas include Web content, Findings, User-reported issues, Sources & coverage, Research report, Upgrade checklist, and the new AI Summary tab.

## 7. Latest Microsoft Foundry integration

The user has already created a Foundry agent. The implementation invokes that existing agent; it does not create or modify the agent.

### Backend

- Added `tri/foundry.py` for configuration, source preparation, agent invocation, validation, asynchronous summary jobs, and caching.
- Supports classic agents using `FOUNDRY_AGENT_ID` and named Responses agents using `FOUNDRY_AGENT_NAME`.
- Uses Microsoft Entra ID through `DefaultAzureCredential`.
- Loads optional backend settings from the repository-root `.env`.
- Credentials remain in the backend; they must not be placed in React/VITE settings or committed.
- Summarization uses collected source excerpts and disables agent tools.
- Maximum input: 20 excerpts, 60,000 characters total, up to 6,000 characters per page, prioritizing issue-detail pages.
- The user explicitly requests generation after collection finishes. Collection does not automatically call Foundry.
- Cached summaries are reused for unchanged input/configuration. Explicit regeneration makes another model request and may incur Azure charges.
- Summary files: `ai-summary.json` and `ai-summary-state.json` in the research-run folder.

### Categories

1. Features and enhancements
2. User-reported issues
3. Official issue evidence
4. Workarounds
5. Fixes and resolutions
6. Compatibility and requirements
7. Upgrade risks
8. Coverage gaps and uncertainty

### Grounding and limitations

The model is instructed to return structured JSON containing an executive summary and category items. Each finding must cite a known source ID and an exact supporting quotation. The backend rejects malformed output, missing citations, unknown source IDs, invented quotations, and invalid categories. Source URLs are assigned from collected evidence rather than trusted from the model response.

Quotation matching does not prove that an interpretation is correct. Summaries remain AI-generated and require human review. Unsupported categories remain empty. Foundry cannot recover information that the collector did not obtain, and this integration does not establish a community-to-official match merely through similarity.

### API endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/foundry` | Configuration presence, agent mode, and categories; does not verify live authorization. |
| `POST /api/research/<run-id>/summary` with `{}` | Start a summary or retrieve a matching cached result. |
| Same POST with `{"regenerate":true}` | Explicitly generate again. |
| `GET /api/research/<run-id>/summary` | Poll state and retrieve the completed result. |
| `GET /api/research/<run-id>/reports/ai-summary.json` | Download validated output. |

### React behavior

The AI Summary tab provides configuration status, generation controls, progress/errors, an executive summary, eight category sections, a category filter, expandable supporting quotations and source links, and JSON export. Loading imported data clears previous run/summary state to avoid mixing results.

## 8. Validation completed

Latest implementation validation commit: `2f6dadd1b5e274fa816f7638d33c6eddb9e4dd5f`.

CI run: https://github.com/nithishSystech/VizIntel/actions/runs/49524831371

- Foundry SDK imports passed.
- All 56 Python regression tests passed.
- React production build passed.
- Foundry summary UI browser test passed using a mocked model response.
- Live React-to-Python public collection browser test passed.
- In that live test, the first issue result became visible in approximately 11.11 seconds. This is one measured CI run, not a latency guarantee.
- Dynamic source URLs were exercised for 2026.2 and 2026.3.
- A public collection smoke run retrieved the Known Issues listing and four issue-detail pages.

The collection-only smoke run reported zero classified candidates while saving webpage text. This reflects the phase-one distinction: captured content is available for display and summarization, while classified findings are a separate output.

An SDK dependency mismatch was found and fixed during CI: Foundry Projects 2.0.0 expected the `httpx` transport, while an unconstrained newer OpenAI dependency no longer supplied it. Requirements now constrain OpenAI to a compatible major version and explicitly include `httpx`.

**Not yet live-validated:** invoking the user's private Foundry agent. That requires their endpoint, agent identifier, authorized identity, and network access. Mocked tests do not prove private Azure access, actual model quality, or actual model latency.

## 9. User-side Foundry setup

Run commands from the repository root in the activated Python virtual environment.

### Pull and install

```powershell
git pull origin work
python -m pip install -r requirements-foundry.txt
```

For a new local configuration only:

```powershell
Copy-Item foundry.env.example .env
```

If `.env` already exists, edit it instead of replacing your existing settings.

### Configure one agent mode

Find the project endpoint and identifier in the agent's View code / connection details. Use the project endpoint, not a model deployment endpoint or API key.

Classic agent:

```dotenv
FOUNDRY_PROJECT_ENDPOINT=https://YOUR-RESOURCE.services.ai.azure.com/api/projects/YOUR-PROJECT
FOUNDRY_AGENT_MODE=classic
FOUNDRY_AGENT_ID=asst_YOUR_EXISTING_AGENT_ID
```

Named Responses agent:

```dotenv
FOUNDRY_PROJECT_ENDPOINT=https://YOUR-RESOURCE.services.ai.azure.com/api/projects/YOUR-PROJECT
FOUNDRY_AGENT_MODE=responses
FOUNDRY_AGENT_NAME=YOUR_EXISTING_AGENT_NAME
# Optional:
# FOUNDRY_AGENT_VERSION=1
```

Choose one mode and remove/comment out settings for the other. Existing operating-system environment variables take precedence over `.env`. Restart the backend after changes.

### Authenticate

Install Azure CLI if necessary, then:

```powershell
az login
# If multiple subscriptions are available:
az account set --subscription "YOUR-SUBSCRIPTION-ID"
```

Use an account authorized to invoke agents in the project. Ask the Azure administrator for the appropriate project-level permission, commonly Azure AI User depending on the setup; subscription Owner is not required just to invoke an agent.

The existing agent must be able to follow the backend's structured JSON and citation instructions. Agent tools are disabled for this summarization path. If its View code uses another endpoint/protocol, a redacted example is needed to adapt the integration.

### Start backend

```powershell
python -m tri.api --reports .\tableau-results
```

### Start frontend in a second terminal

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Open http://localhost:5173, enter a Tableau version, fetch web information, wait for completion, then select **AI Summary -> Generate AI summary**.

Configuration presence is not proof of successful Azure sign-in. The first generation verifies the actual project/agent connection.

Full setup guide: https://github.com/nithishSystech/VizIntel/blob/work/FOUNDRY_SETUP.md

## 10. Deployment considerations

- Frontend and backend can run separately.
- Docker-related configuration exists, but Docker is not required for local development; the user reported not having Docker.
- For server deployment, use a managed identity or approved service-principal secret bindings with project-level permissions.
- Local `az login` authentication does not automatically carry into a container/server.
- Keep `.env`, client secrets, tokens, and API keys out of source control and frontend bundles.
- One AI summary runs at a time per backend process in the current implementation. Multi-worker production job orchestration remains a separate scaling concern.
- Some Tableau release sources were blocked or unavailable in prior collection checks, including robots-related 403 responses. Source coverage remains bounded and must be visible.

## 11. Outstanding actions

1. Configure the actual Foundry endpoint and existing agent ID/name locally.
2. Authenticate using the intended Azure identity and confirm project execution permission.
3. Perform a live summary request and review output quality against original source quotations.
4. Confirm agent instructions allow the required JSON format and text-only execution.
5. If authenticated community content is needed, identify the exact community and account/access requirements. Community login support has not been implemented yet.
6. Continue improving trusted-source coverage and official-match quality using real examples; do not present empty categories or failed sources as complete research.
7. Measure end-to-end latency with the actual Foundry agent before the client demonstration.

## 12. Materials shared during the discussion

- `Tableau_Release_Intelligence_Project_Discussion.md`: original concept discussion.
- Multiple `issues.json`, `coverage.json`, and `report.xlsx` outputs: examples of empty or incomplete results.
- Several pasted-text attachments: terminal output and revised requirements.
- Screenshots: Cloud repository configuration, Windows/VS Code command errors, and the React UI showing zero evidence with source problems.

These materials informed the discussion. This handover does not reconstruct missing attachment contents or claim that every earlier reported issue has been eliminated.
