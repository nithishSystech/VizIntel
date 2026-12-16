# VizIntel — Tableau release intelligence

Ask about any Tableau release and get a plain-language briefing: new features, known issues and fixes, security
changes, maintenance releases, and an open-web report of what users are saying. Every answer comes from the
Microsoft Foundry agent `vizintel`, with its sources linked.

| Part | Where |
|---|---|
| Python server (API, sign-in, serves the built UI) | `tri/` — entry point `tri/web.py` |
| Foundry agent calls and the open-web report | `tri/foundry.py` |
| Sign-in (Entra ID + WizarD Portal ticket) | `tri/auth.py` |
| React UI | `frontend/` |
| Tests | `tests/` |

- **Local run:** from Git, no sign-in (this page).
- **WizarD deployment:** Azure DevOps `main`, sign-in on. See [DEPLOYMENT.md](DEPLOYMENT.md).

## Run locally

Needs Python 3.12+, Node 22 and the Azure CLI. Run from the repository root.

1. Install once:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements-foundry.txt
   npm --prefix frontend install
   ```

2. Configure: copy `.env.example` to `.env` and set `FOUNDRY_PROJECT_ENDPOINT`. Keep `AUTH_ENABLED=false`.

   ```powershell
   Copy-Item .env.example .env
   ```

3. Sign in to Azure (the Foundry agent uses your account locally):

   ```powershell
   az login
   ```

4. Start the API (terminal 1):

   ```powershell
   .venv\Scripts\python.exe -m tri.api --reports .\tableau-results
   ```

5. Start the UI (terminal 2):

   ```powershell
   npm --prefix frontend run dev
   ```

Open **http://localhost:5173**. Keep both terminals open.

### Run it the way WizarD does (one server)

```powershell
npm --prefix frontend run build
.venv\Scripts\python.exe -m tri.web --port 3000 --reports .\tableau-results
```

Open **http://localhost:3000**. `GET /health` returns `{"status": "ok"}`.

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests
npm --prefix frontend run build
```

Tests never call Azure or live websites.

## More

- [DEPLOYMENT.md](DEPLOYMENT.md) — WizarD deployment, settings and Entra ID sign-in.
- [FOUNDRY_SETUP.md](FOUNDRY_SETUP.md) — connecting to the Foundry agent.
- [FOUNDRY_AGENT_INSTRUCTIONS.md](FOUNDRY_AGENT_INSTRUCTIONS.md) — the agent's instructions and versions.
