"""Sign-in: off for local runs, required on WizarD; health check, prefix-aware page and redirects."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from tri import auth
from tri.web import Handler

WIZARD = dict(AUTH_ENABLED='true', AZURE_CLIENT_ID='client-id', AZURE_CLIENT_SECRET='client-secret',
              AZURE_TENANT_ID='tenant-id', AZURE_REDIRECT_URI='https://wizard.example/vizintel/api/auth/redirect',
              FRONTEND_URL='https://wizard.example/vizintel/', SESSION_SECRET='s' * 40, APP_BASE_PATH='/vizintel',
              WIZARD_TARGET_APP='')
LOCAL = dict(AUTH_ENABLED='false', APP_BASE_PATH='')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        (root / 'assets').mkdir()
        (root / 'reports').mkdir()
        (root / 'assets' / 'index.html').write_text('<!doctype html><html><head><title>VizIntel</title></head><body></body></html>')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, reports=root / 'reports', assets=root / 'assets'))
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.http = build_opener(NoRedirect)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def call(self, path, method='GET', body=None, cookie=None):
        headers = {'Content-Type': 'application/json'}
        if cookie:
            headers['Cookie'] = cookie
        req = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers, method=method)
        try:
            res = self.http.open(req)
        except HTTPError as err:
            res = err
        raw = res.read()
        return res.status if hasattr(res, 'status') else res.code, res.headers, raw

    def session(self, env):
        with patch.dict(os.environ, env):
            cfg = auth.settings()
            return f"{auth.SESSION_COOKIE}={auth.sign({'name': 'Ana', 'email': 'ana@example.com', 'id': '1', 'method': 'azure'}, cfg, 60)}"

    def test_health_needs_no_sign_in(self):
        with patch.dict(os.environ, WIZARD):
            status, headers, raw = self.call('/health')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)['status'], 'ok')

    def test_local_run_has_no_sign_in(self):
        with patch.dict(os.environ, LOCAL):
            _, _, raw = self.call('/api/auth/me')
            status, _, _ = self.call('/api/agent/chat', 'POST', {})
        me = json.loads(raw)
        self.assertEqual((me['enabled'], me['authenticated']), (False, True))
        self.assertNotEqual(status, 401)

    def test_wizard_requires_a_valid_session(self):
        cookie = self.session(WIZARD)
        with patch.dict(os.environ, WIZARD):
            self.assertEqual(self.call('/api/agent/chat', 'POST', {})[0], 401)
            self.assertEqual(self.call('/api/foundry')[0], 401)
            self.assertEqual(self.call('/api/foundry', cookie=cookie[:-3] + 'xyz')[0], 401)   # tampered
            _, _, raw = self.call('/api/auth/me', cookie=cookie)
            self.assertNotEqual(self.call('/api/foundry', cookie=cookie)[0], 401)
        me = json.loads(raw)
        self.assertEqual((me['authenticated'], me['user']['name']), (True, 'Ana'))

    def test_expired_session_is_refused(self):
        with patch.dict(os.environ, WIZARD):
            token = auth.sign({'name': 'Ana'}, auth.settings(), -5)
            self.assertEqual(self.call('/api/foundry', cookie=f'{auth.SESSION_COOKIE}={token}')[0], 401)

    def test_page_gets_the_wizard_prefix_and_unknown_paths_load_the_app(self):
        with patch.dict(os.environ, WIZARD):
            _, _, page = self.call('/')
            status, _, deep = self.call('/some/page')
        self.assertIn(b'<base href="/vizintel/"/>', page)
        self.assertEqual(status, 200)
        self.assertIn(b'<title>VizIntel</title>', deep)
        with patch.dict(os.environ, LOCAL):
            self.assertIn(b'<base href="/"/>', self.call('/')[2])

    def test_login_sends_users_to_microsoft_and_back_with_one_prefix(self):
        app = MagicMock()
        app.initiate_auth_code_flow.return_value = {'auth_uri': 'https://login.microsoftonline.com/tenant-id/oauth2/v2.0/authorize?x=1',
                                                    'state': 'st', 'redirect_uri': WIZARD['AZURE_REDIRECT_URI'],
                                                    'scope': ['User.Read'], 'code_verifier': 'cv', 'nonce': 'n'}
        app.acquire_token_by_auth_code_flow.return_value = {'id_token_claims': {'name': 'Ana Ray', 'preferred_username': 'ana@example.com', 'oid': 'o1'}}
        with patch.dict(os.environ, WIZARD), patch.object(auth, '_msal_app', return_value=app):
            status, headers, _ = self.call('/api/auth/login')
            self.assertEqual(status, 302)
            self.assertTrue(headers['Location'].startswith('https://login.microsoftonline.com/'))
            flow = headers['Set-Cookie'].split(';')[0]
            self.assertIn('Secure', headers['Set-Cookie'])
            status, headers, _ = self.call('/api/auth/redirect?code=abc&state=st', cookie=flow)
        self.assertEqual((status, headers['Location']), (302, '/vizintel/'))     # relative: the gateway leaves it alone
        session = [c for c in headers.get_all('Set-Cookie') if c.startswith(auth.SESSION_COOKIE + '=')][0]
        self.assertIn('HttpOnly', session)
        sent_flow = app.acquire_token_by_auth_code_flow.call_args[0][0]
        self.assertEqual(sent_flow['state'], 'st')
        self.assertNotIn('exp', sent_flow)

    def test_callback_without_a_started_login_is_refused(self):
        with patch.dict(os.environ, WIZARD):
            status, headers, _ = self.call('/api/auth/redirect?code=abc&state=st')
        self.assertEqual((status, headers['Location']), (302, '/vizintel/?auth_error=expired'))

    def test_login_without_settings_explains_instead_of_failing(self):
        with patch.dict(os.environ, dict(WIZARD, AZURE_CLIENT_SECRET='')):
            status, headers, _ = self.call('/api/auth/login')
        self.assertEqual((status, headers['Location']), (302, '/vizintel/?auth_error=not_configured'))

    def test_wizard_ticket_signs_in_without_microsoft(self):
        env = dict(WIZARD, WIZARD_TARGET_APP='vizintel')
        with patch.dict(os.environ, env), patch.object(auth, 'validate_ticket', return_value={'name': 'Ana', 'email': 'ana@example.com', 'user_id': 7}) as check:
            status, headers, raw = self.call('/api/auth/validate-sso', 'POST', {'ticket': 't-123'})
            cookie = headers['Set-Cookie'].split(';')[0]
            me = json.loads(self.call('/api/auth/me', cookie=cookie)[2])
        self.assertEqual(status, 200)
        self.assertEqual(check.call_args[0][0], 't-123')
        self.assertEqual((me['user']['name'], me['user']['method']), ('Ana', 'wizard-sso'))
        with patch.dict(os.environ, env), patch.object(auth, 'validate_ticket', side_effect=PermissionError('no')):
            self.assertEqual(self.call('/api/auth/validate-sso', 'POST', {'ticket': 'bad'})[0], 401)

    def test_logout_clears_the_session(self):
        with patch.dict(os.environ, WIZARD):
            status, headers, _ = self.call('/api/auth/logout', cookie=self.session(WIZARD))
        self.assertEqual(status, 302)
        self.assertIn('post_logout_redirect_uri=https%3A%2F%2Fwizard.example%2Fvizintel%2F', headers['Location'])
        self.assertIn('Max-Age=0', headers['Set-Cookie'])


if __name__ == '__main__':
    unittest.main()
