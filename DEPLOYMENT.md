# Deploying VizIntel to WizarD

WizarD builds the **`main` branch of the Azure DevOps repo** with the root `Dockerfile` and serves the app at
`https://wizard.systechusa.com/vizintel/`. The gateway removes `/vizintel` before requests reach the app.

| Item | VizIntel |
|---|---|
| Repo / branch | Azure DevOps `Systech MarketPlace/VizIntel`, `main` |
| Image | Root `Dockerfile`: builds the React UI, then runs `python -m tri.web` as non-root user `vizintel` |
| Port | `8000` (set by `PORT`) |
| Health check | `GET /health` → `200 {"status":"ok"}`; no Azure or sign-in needed |
| Sign-in | Microsoft Entra ID (+ WizarD Portal ticket when `WIZARD_TARGET_APP` is set) |
| Data | Nothing to migrate; no database. Chats are kept in each user's browser |

## How the app handles the `/vizintel` prefix

- **Page and assets:** the server adds `<base href="/vizintel/">` (from `APP_BASE_PATH`), and the build uses relative
  asset paths, so scripts, styles and fonts load under the prefix.
- **API calls** (`fetch('/api/...')`): the gateway adds the prefix in the browser.
- **Links that open a page** (sign-in, sign-out): built from `<base>`, so they include `/vizintel`.
- **Redirects back into the app:** relative, with the prefix (`/vizintel/`). The gateway leaves relative redirects
  alone, so the prefix is never doubled.
- **The app is one page:** any unknown path loads it, so refreshing never 404s.

## 1. Entra ID app registration (Azure admin)

1. Create or reuse an app registration for VizIntel.
2. **Authentication → Add a platform → Web → Redirect URIs:**
   - `https://wizard.systechusa.com/vizintel/api/auth/redirect`
   - optional, to test sign-in locally: `http://localhost:3000/api/auth/redirect`
3. **Front-channel logout URL** (optional): `https://wizard.systechusa.com/vizintel/`
4. **Certificates & secrets → New client secret.** Copy the value at once.
5. **API permissions:** `Microsoft Graph → User.Read` (delegated). This is the default.
6. **Foundry access:** on WizarD the same app also calls the Foundry agent. In the Azure portal, open the Foundry
   project → **Access control (IAM)** → add role **Azure AI User** for this app registration.

## 2. WizarD app settings

Set these in the WizarD app settings (stored as the `custom-app-vizintel-env` secret). Never put them in the repo.

| Variable | Secret | Value |
|---|---|---|
| `FOUNDRY_PROJECT_ENDPOINT` | No | Foundry project endpoint (same as local `.env`) |
| `FOUNDRY_AGENT_MODE` | No | `responses` |
| `FOUNDRY_AGENT_NAME` | No | `vizintel` |
| `FOUNDRY_AGENT_VERSION` | No | `19` |
| `AUTH_ENABLED` | No | `true` |
| `AZURE_TENANT_ID` | No | Directory (tenant) ID |
| `AZURE_CLIENT_ID` | No | Application (client) ID |
| `AZURE_CLIENT_SECRET` | **Yes** | Client secret value |
| `AZURE_REDIRECT_URI` | No | `https://wizard.systechusa.com/vizintel/api/auth/redirect` |
| `FRONTEND_URL` | No | `https://wizard.systechusa.com/vizintel/` |
| `SESSION_SECRET` | **Yes** | 32+ random characters: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `APP_BASE_PATH` | No | `/vizintel` |
| `WIZARD_TARGET_APP` | No | The tile's `target_app` ID from the WizarD team; leave empty until you have it |

If the app is given its own subdomain instead of `/vizintel`, set `APP_BASE_PATH` empty and use the new host in
`AZURE_REDIRECT_URI`, `FRONTEND_URL` and the Entra redirect URI.

## 3. Deploy and check

1. Push to Azure DevOps `main`, then deploy from WizarD.
2. In the deployment log, check:
   - `Checked out main @ <commit>` is the commit you pushed;
   - the UI build finishes (`✓ built`);
   - `[ROLLOUT] All pods are ready.`
   - `[HEALTH_CHECK] GET /health -> 200`
3. Wait 1–2 minutes. A 503 or 502 from nginx during rollout is normal.
4. Smoke test:

   | URL / action | Expected |
   |---|---|
   | `/vizintel/health` | `200 {"status":"ok"}` |
   | `/vizintel/api/auth/me` | `{"enabled": true, "authenticated": false, ...}` |
   | `/vizintel/` | Sign-in page with **Continue with Microsoft** |
   | Continue with Microsoft | Microsoft sign-in, then back on `/vizintel/` (one prefix, not two) with your name in the sidebar |
   | Ask "Give me the briefing on Tableau 2026.3" | Briefing and open-web report appear |
   | Refresh the page | App reloads, still signed in |
   | Sign out (sidebar icon) | Microsoft sign-out, then the sign-in page |
   | WizarD Portal tile (`/vizintel/?ticket=…`) | Signed in without Microsoft prompt (only when `WIZARD_TARGET_APP` is set) |

5. Never share the raw deployment log: WizarD prints the clone access token in it.

## Quick diagnosis

| You see | Likely cause | Fix |
|---|---|---|
| nginx 503/502 for more than 2 minutes | Pod crashing on start | Pod logs; usually a missing setting |
| Sign-in page says sign-in isn't set up | `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_REDIRECT_URI` or `SESSION_SECRET` missing | Set them in WizarD |
| Microsoft error `AADSTS50011` (redirect URI mismatch) | Redirect URI not registered or different | Register exactly `AZURE_REDIRECT_URI` in Entra |
| Back on the sign-in page with "took too long" | Sign-in cookie lost or more than 10 minutes passed | Try again; check the browser allows cookies |
| `/vizintel/vizintel/...` | Prefix added twice | `APP_BASE_PATH` must be `/vizintel`, not a full URL |
| Blank page, missing scripts | Assets requested without the prefix | Check `/vizintel/` returns HTML containing `<base href="/vizintel/">` |
| Signed in, but answers fail with an agent or permission error | App registration lacks Foundry access | Add **Azure AI User** on the Foundry project (step 1.6) |
| Ticket launch fails | Wrong or missing `WIZARD_TARGET_APP`, or the gateway's ticket route is down | Confirm the ID with the WizarD team; use Microsoft sign-in meanwhile |

## Open items for the WizarD team

1. Confirm the path (`/vizintel`) or give VizIntel its own subdomain.
2. The `target_app` ID for the VizIntel portal tile, and confirm `?ticket=` launches reach the app.
3. Mask clone credentials in deployment logs.
