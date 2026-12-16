# Connect your existing Microsoft Foundry agent

The React application calls the Python API. Only Python authenticates to Foundry. Collection stays separate from AI summarization.

## 1. Pull and install

From the repository root, in the activated Python virtual environment:

```powershell
git pull origin work
python -m pip install -r requirements-foundry.txt
```

The named-agent adapter follows Microsoft's Azure AI Projects 2.0.0 agent-reference SDK example. The classic adapter uses AgentsClient with your existing asst_ ID. Neither creates or modifies the agent.

## 2. Find your project endpoint and agent identifier

In Foundry, open your project and the agent's **View code** / connection details.

The project endpoint normally looks like:

```text
https://YOUR-RESOURCE.services.ai.azure.com/api/projects/YOUR-PROJECT
```

This is not an Azure OpenAI model endpoint, model deployment name, API key or connection string.

Choose the identifier shown by your agent:
- Classic: an agent ID such as asst_...
- Named Responses agent: its existing name, optionally a specific version.

If your View code example uses a different endpoint/protocol, share a redacted example before changing the adapter. Never share credentials or tokens.

## 3. Configure the backend

```powershell
Copy-Item .env.example .env
```

Edit **.env in the repository root**, selecting only one mode.

Classic:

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
# Optional if your deployed protocol supports a pinned version:
# FOUNDRY_AGENT_VERSION=1
```

Replace the placeholders. Remove or comment out values for the other mode. Existing OS environment variables take precedence over .env; restart the backend after editing configuration. Do not put these settings or Azure credentials in React/VITE environment variables, and do not commit .env.

## 4. Authenticate with Microsoft Entra ID

Install Azure CLI if needed, then sign into the account that has access to your Foundry project:

```powershell
az login
```

If you have multiple subscriptions, select the one containing the project:

```powershell
az account set --subscription "YOUR-SUBSCRIPTION-ID"
```

Your Azure administrator must grant a project-level role that permits invoking agents (commonly Azure AI User, depending on your Foundry setup). Do not request subscription Owner just to invoke an agent. Portal access under one account does not authenticate a Python process running under a different identity.

The backend uses DefaultAzureCredential. For deployment use a managed identity with the appropriate project permission, or approved service-principal secret bindings. A local az login is not automatically available inside a container.

## 5. Run the application

Terminal 1:

```powershell
python -m tri.api --reports .\tableau-results
```

Terminal 2:

```powershell
npm --prefix frontend run dev
```

Open **http://localhost:5173**:
1. Enter a Tableau version and fetch web information.
2. Wait for collection to complete.
3. Open **AI Summary**.
4. Check that backend configuration is present.
5. Click **Generate AI summary**.

Configuration present does not mean Azure authorization has been verified. The first actual generation tests your live project/agent connection.

## Output and categories

The UI displays an executive summary and category sections:
- Features and enhancements
- User-reported issues
- Official issue evidence
- Workarounds
- Fixes and resolutions
- Compatibility and requirements
- Upgrade risks
- Coverage gaps and uncertainty

Each finding includes an explanation, exact supporting quotation and source link. Categories without supporting findings remain empty. The supplied evidence must support what the agent says; never treat an AI label as Tableau certification.

Data is bounded to 20 source excerpts / 60,000 characters, prioritizing issue-detail pages, with 6,000 characters per page. The UI shows used versus available pages. Source content is sent to your configured Foundry project only when summary generation is requested. Collection does not automatically call the model.

A cached validated summary is returned for unchanged input/configuration. **Regenerate AI summary** explicitly requests a new model call and can incur additional Azure charges. Files are saved in the research run's folder:
- ai-summary.json
- ai-summary-state.json

The agent is instructed to return structured JSON, avoid outside knowledge and ignore instructions inside webpage content. Backend validation rejects missing citations, unknown source IDs, invented quotations and malformed categories. It does not prove semantic correctness: summaries remain AI-generated and require review.

The integration disables tools for summarization. It will not approve or execute custom function/MCP actions. If your existing agent requires tools to produce its response, configure a text-only summary behavior or share its redacted View code so the integration can be adapted intentionally.

## API

- GET /api/foundry — configuration presence, mode and category names; no credentials.
- POST /api/research/<run-id>/summary with {} — start or retrieve a cached summary.
- POST the same endpoint with {"regenerate":true} — explicitly regenerate.
- GET the same endpoint — poll state and completed result.
- GET /api/research/<run-id>/reports/ai-summary.json — download validated output.

Only a completed collection run is accepted. Summary work is asynchronous and does not block source collection/status requests. One summary runs at a time per backend process. Restarted unfinished summaries are marked failed and can be retried.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Backend setup required | .env location, endpoint, selected mode and ID/name |
| Install requirements-foundry.txt | Install in the same virtual environment used by the API |
| Azure sign-in/access failure | az login identity, tenant/subscription, project-level agent execution permissions |
| Agent not found | Correct project endpoint, ID/name, and optional version |
| Invalid JSON / no citations | Existing agent must follow the JSON schema supplied by the backend; do not force plain Markdown |
| Empty or missing summary | Complete a collection run with source text first |
| Summary timeout | Agent/model latency and project limits; original source pages remain available |

## Validation boundary

Automated tests mock Azure calls. They verify JSON/citation validation, asynchronous API wiring, caching and React rendering, not access to your private Foundry project. Live validation requires your actual endpoint, existing agent identifier and authorized Azure identity. No secret or actual Foundry project call is required in CI.

## Open-web report: gathered in Foundry

The backend only calls the `vizintel` agent. Every source in the open-web report is gathered by the agent's own tools in
Microsoft Foundry, one request per source, all at once:

- Foundry web search: Trailblazer Tableau Community, Salesforce Known Issues, independent blogs and forums, YouTube and
  public social posts, Reddit (Foundry's web search currently returns no Reddit pages).
- Stack Overflow and GitHub: OpenAPI tools on agent version 19 (anonymous, read-only search endpoints).
- Tableau release notes: covered by the official briefing. Slack and Discord: not connected (need workspace permission).

Use `FOUNDRY_AGENT_VERSION=19` (or later) so the agent has the Stack Overflow and GitHub tools. Reddit's API needs a
signed-in app; to add it, register a Reddit app and add a Foundry tool for it (not a backend change).
