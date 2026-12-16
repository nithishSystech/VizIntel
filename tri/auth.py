"""Sign-in for VizIntel: Microsoft Entra ID and the WizarD Portal SSO ticket.

Off by default, so local runs need no sign-in. Set AUTH_ENABLED=true (as on WizarD) to require it. Both sign-in paths end
in the same signed session cookie, so the rest of the app cannot tell which one a user came through.

WizarD serves the app under a path prefix (APP_BASE_PATH, e.g. /vizintel) and removes it before the request reaches the
app. So redirects back into the app are relative and carry the prefix; the Microsoft redirect URI is a full URL.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from http.cookies import SimpleCookie
from threading import Lock
from urllib.parse import parse_qs, quote, urlsplit

SESSION_COOKIE = 'vizintel_session'
FLOW_COOKIE = 'vizintel_auth_flow'
SESSION_SECONDS = 8 * 3600
FLOW_SECONDS = 600
SCOPES = ['User.Read']
PUBLIC_API = ('/api/auth/', '/api/health')

_LOCK = Lock()
_APP = None
_FALLBACK_SECRET = secrets.token_bytes(32)   # used only if SESSION_SECRET is missing: sessions end on restart


def _flag(name):
    return os.getenv(name, '').strip().lower() in ('1', 'true', 'yes', 'on')


def settings():
    try:                                   # local runs keep settings in .env; WizarD passes them as environment variables
        from dotenv import load_dotenv
        load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env'), override=False)
    except ImportError:
        pass
    base = '/' + os.getenv('APP_BASE_PATH', '').strip().strip('/')
    return dict(
        enabled=_flag('AUTH_ENABLED'),
        client_id=os.getenv('AZURE_CLIENT_ID', '').strip(),
        client_secret=os.getenv('AZURE_CLIENT_SECRET', '').strip(),
        tenant_id=os.getenv('AZURE_TENANT_ID', '').strip() or 'organizations',
        redirect_uri=os.getenv('AZURE_REDIRECT_URI', '').strip(),
        frontend_url=os.getenv('FRONTEND_URL', '').strip(),
        base_path='' if base == '/' else base,
        session_secret=os.getenv('SESSION_SECRET', '').strip(),
        wizard_url=os.getenv('WIZARD_BASE_URL', 'https://wizard.systechusa.com').strip().rstrip('/'),
        target_app=os.getenv('WIZARD_TARGET_APP', '').strip(),
    )


def missing_settings(cfg=None):
    cfg = cfg or settings()
    names = (('client_id', 'AZURE_CLIENT_ID'), ('client_secret', 'AZURE_CLIENT_SECRET'),
             ('redirect_uri', 'AZURE_REDIRECT_URI'), ('session_secret', 'SESSION_SECRET'))
    return [env for key, env in names if not cfg[key]]


# ---------- signed cookies ----------

def _key(cfg):
    return hashlib.sha256((cfg['session_secret'] or '').encode()).digest() if cfg['session_secret'] else _FALLBACK_SECRET


def sign(data, cfg, seconds):
    body = dict(data, exp=int(time.time()) + seconds)
    raw = base64.urlsafe_b64encode(json.dumps(body, separators=(',', ':')).encode()).rstrip(b'=')
    mac = base64.urlsafe_b64encode(hmac.new(_key(cfg), raw, hashlib.sha256).digest()).rstrip(b'=')
    return (raw + b'.' + mac).decode()


def unsign(token, cfg):
    try:
        raw, mac = token.encode().split(b'.', 1)
        good = base64.urlsafe_b64encode(hmac.new(_key(cfg), raw, hashlib.sha256).digest()).rstrip(b'=')
        if not hmac.compare_digest(mac, good):
            return None
        data = json.loads(base64.urlsafe_b64decode(raw + b'=' * (-len(raw) % 4)))
        return data if isinstance(data, dict) and data.get('exp', 0) > time.time() else None
    except (ValueError, TypeError):
        return None


def _cookies(handler):
    jar = SimpleCookie()
    try:
        jar.load(handler.headers.get('Cookie', ''))
    except Exception:
        return {}
    return {k: v.value for k, v in jar.items()}


def _cookie_header(name, value, seconds, cfg):
    secure = '; Secure' if cfg['redirect_uri'].startswith('https://') else ''
    return f'{name}={value}; Path=/; Max-Age={seconds}; HttpOnly; SameSite=Lax{secure}'


def current_user(handler, cfg=None):
    cfg = cfg or settings()
    token = _cookies(handler).get(SESSION_COOKIE)
    return unsign(token, cfg) if token else None


# ---------- responses ----------

def _redirect(handler, location, cookies=()):
    handler.send_response(302)
    handler.send_header('Location', location)
    handler.send_header('Cache-Control', 'no-store')
    for c in cookies:
        handler.send_header('Set-Cookie', c)
    handler.send_header('Content-Length', '0')
    handler.end_headers()


def _json(handler, status, data, cookies=()):
    body = json.dumps(data).encode()
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Cache-Control', 'no-store')
    for c in cookies:
        handler.send_header('Set-Cookie', c)
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _home(cfg, error=''):
    # Relative, with the prefix: the WizarD gateway leaves relative redirects alone.
    return f"{cfg['base_path']}/" + (f'?auth_error={quote(error)}' if error else '')


# ---------- Entra ID ----------

def _msal_app(cfg):
    global _APP
    import msal
    key = (cfg['client_id'], cfg['tenant_id'], cfg['client_secret'])
    with _LOCK:
        if _APP is None or _APP[0] != key:
            _APP = (key, msal.ConfidentialClientApplication(
                cfg['client_id'], client_credential=cfg['client_secret'],
                authority=f"https://login.microsoftonline.com/{cfg['tenant_id']}"))
        return _APP[1]


def _session_cookie(user, cfg):
    return _cookie_header(SESSION_COOKIE, sign(user, cfg, SESSION_SECONDS), SESSION_SECONDS, cfg)


def _login(handler, cfg):
    if missing_settings(cfg):
        _redirect(handler, _home(cfg, 'not_configured'))
        return
    flow = _msal_app(cfg).initiate_auth_code_flow(SCOPES, redirect_uri=cfg['redirect_uri'])
    keep = {k: flow[k] for k in ('state', 'redirect_uri', 'scope', 'code_verifier', 'nonce') if k in flow}
    _redirect(handler, flow['auth_uri'], [_cookie_header(FLOW_COOKIE, sign(keep, cfg, FLOW_SECONDS), FLOW_SECONDS, cfg)])


def _callback(handler, cfg):
    clear_flow = _cookie_header(FLOW_COOKIE, '', 0, cfg)
    query = {k: v[0] for k, v in parse_qs(urlsplit(handler.path).query).items()}
    flow = unsign(_cookies(handler).get(FLOW_COOKIE, ''), cfg)
    if not flow or missing_settings(cfg):
        _redirect(handler, _home(cfg, 'expired'), [clear_flow])
        return
    flow.pop('exp', None)
    try:
        result = _msal_app(cfg).acquire_token_by_auth_code_flow(flow, query)
    except ValueError:            # state mismatch or replayed callback
        result = {'error': 'state'}
    claims = result.get('id_token_claims') or {}
    if 'error' in result or not claims:
        _redirect(handler, _home(cfg, 'denied' if result.get('error') == 'access_denied' else 'failed'), [clear_flow])
        return
    user = dict(name=claims.get('name') or claims.get('preferred_username') or 'User',
                email=claims.get('preferred_username') or claims.get('email') or '',
                id=claims.get('oid') or claims.get('sub') or '', method='azure')
    _redirect(handler, _home(cfg), [clear_flow, _session_cookie(user, cfg)])


def _logout(handler, cfg):
    clear = _cookie_header(SESSION_COOKIE, '', 0, cfg)
    target = f"https://login.microsoftonline.com/{cfg['tenant_id']}/oauth2/v2.0/logout"
    if cfg['frontend_url']:
        target += '?post_logout_redirect_uri=' + quote(cfg['frontend_url'], safe='')
    _redirect(handler, target if cfg['enabled'] else _home(cfg), [clear])


# ---------- WizarD Portal ticket ----------

def validate_ticket(ticket, cfg):
    import requests
    res = requests.post(f"{cfg['wizard_url']}/login/api/auth/validate_sso_ticket",
                        json={'ticket': str(ticket).strip(), 'target_app': cfg['target_app']}, timeout=15)
    if not res.ok:
        raise PermissionError(f'WizarD ticket validation failed ({res.status_code})')
    return res.json()


def _ticket(handler, cfg):
    if not cfg['target_app'] or not cfg['session_secret']:
        _json(handler, 501, {'error': 'WizarD Portal sign-in is not configured.'})
        return
    try:
        length = min(int(handler.headers.get('Content-Length', '0')), 4096)
        ticket = (json.loads(handler.rfile.read(length) or b'{}') or {}).get('ticket')
    except (ValueError, AttributeError):
        ticket = None
    if not ticket or not isinstance(ticket, str) or len(ticket) > 512:
        _json(handler, 400, {'error': 'No ticket provided.'})
        return
    try:
        sso = validate_ticket(ticket, cfg)
    except Exception:
        _json(handler, 401, {'error': 'Invalid or expired WizarD ticket.'})
        return
    email = sso.get('email') or sso.get('username') or ''
    user = dict(name=sso.get('name') or sso.get('username') or sso.get('first_name') or 'User', email=email,
                id=str(sso.get('user_id') or sso.get('id') or email), method='wizard-sso')
    _json(handler, 200, {'success': True, 'name': user['name']}, [_session_cookie(user, cfg)])


# ---------- entry points for the web server ----------

def handle(handler, method, path):
    """Serve /api/auth/* routes. Returns True if the request was handled."""
    if not path.startswith('/api/auth/'):
        return False
    cfg = settings()
    route = path.removeprefix('/api/auth/')
    if method == 'GET' and route == 'me':
        user = current_user(handler, cfg) if cfg['enabled'] else None
        _json(handler, 200, dict(enabled=cfg['enabled'], authenticated=bool(user) or not cfg['enabled'],
                                 configured=not missing_settings(cfg), ticket=bool(cfg['target_app']),
                                 user={'name': user['name'], 'email': user['email'], 'method': user['method']} if user else None))
    elif method == 'GET' and route == 'login':
        _login(handler, cfg)
    elif method == 'GET' and route == 'redirect':
        _callback(handler, cfg)
    elif method == 'GET' and route == 'logout':
        _logout(handler, cfg)
    elif method == 'POST' and route == 'validate-sso':
        _ticket(handler, cfg)
    else:
        _json(handler, 404, {'error': 'Endpoint not found'})
    return True


def blocked(handler, path):
    """When sign-in is on, reply 401 to API calls without a session. Returns True if the request was refused."""
    if not path.startswith('/api/') or path.startswith(PUBLIC_API):
        return False
    cfg = settings()
    if not cfg['enabled'] or current_user(handler, cfg):
        return False
    _json(handler, 401, {'error': 'Sign in to use VizIntel.', 'auth_required': True})
    return True

