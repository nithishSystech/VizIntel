"""Local report viewer server; serves only allowlisted reports and built UI assets."""
import argparse
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
import time
from threading import Lock, Thread
import uuid
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from . import auth
from .foundry import (SummaryJobs, SummaryError, agent_chat, community_pulse, community_topic, configuration_status,
                      is_out_of_scope, maintenance_releases)

REPORTS = {'ai-summary.json','ai-summary-state.json','progress.json','pages.json','research.json','issues.json','coverage-summary.json','sources.json','coverage.json',
           'report.md','upgrade-checklist.md','comparison.xlsx','report.xlsx'}


class Jobs:
    """One worker per server; immutable per-run output directories."""
    def __init__(self, reports, source_file=None, max_pages=8, timeout=180, runner=None, phase='collect', source_timeout=12):
        if phase not in ('collect', 'analyze'):
            raise ValueError('Unknown research phase')
        self.phase = phase
        self.source_timeout = source_timeout
        self.root = (reports / 'runs').resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.source_file = source_file.resolve() if source_file else None
        self.max_pages, self.timeout = max_pages, timeout
        self.runner = runner or subprocess.run
        self.lock, self.active = Lock(), None

    def get(self, identifier):
        if not re.fullmatch(r'[a-f0-9]{32}', identifier):
            raise FileNotFoundError()
        path = self.root / identifier / 'job.json'
        for attempt in range(50):  # On Windows the read is denied for a moment while save() swaps the file in.
            try:
                result = json.loads(path.read_text(encoding='utf-8'))
                break
            except PermissionError:
                if attempt == 49:
                    raise
                time.sleep(0.02)
        with self.lock:
            active = self.active
        if result['status'] in ('queued', 'running') and active != identifier:
            result.update(status='interrupted', error='Server restarted before this run finished. Start a new run.')
        log = path.parent / 'run.log'
        if log.exists():
            with log.open('rb') as handle:
                handle.seek(max(0, log.stat().st_size - 6000))
                result['log_tail'] = handle.read().decode('utf-8', errors='replace')
        progress_path = path.parent / 'progress.json'
        if progress_path.is_file():
            try:
                result['progress'] = json.loads(progress_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                pass
        return result

    def save(self, job):
        path = self.root / job['id'] / 'job.json'
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(job, indent=2), encoding='utf-8')
        # On Windows, replace() is denied while a concurrent get() poll has job.json open; retry briefly.
        for attempt in range(50):
            try:
                temporary.replace(path)
                return
            except PermissionError:
                if attempt == 49:
                    raise
                time.sleep(0.02)

    def start(self, version):
        if not isinstance(version, str) or not re.fullmatch(r'20\d{2}\.\d{1,2}(?:\.\d{1,3})?', version):
            raise ValueError('Enter a Tableau version such as 2026.3 or 2026.3.1.')
        with self.lock:
            if self.active:
                raise RuntimeError('A research run is already active. Wait for it to finish.')
            identifier = uuid.uuid4().hex
            self.active = identifier
            job = dict(id=identifier, version=version, phase=self.phase, status='queued', error=None,
                       created_at=datetime.now(timezone.utc).isoformat())
            try:
                (self.root / identifier).mkdir()
                self.save(job)
            except Exception:
                self.active = None
                raise
        Thread(target=self.work, args=(job,), daemon=True).start()
        return job

    def work(self, original):
        job = dict(original)
        folder = self.root / job['id']
        try:
            job['status'] = 'running'
            self.save(job)
            command = [sys.executable, '-u', '-m', 'tri', 'research', '--version', job['version'],
                       '--playwright', '--diagnostics', '--max-pages', str(self.max_pages),
                       '--timeout', str(self.source_timeout), '--phase', self.phase, '--output', str(folder)]
            if self.source_file:
                command += ['--url-file', str(self.source_file)]
            with (folder / 'run.log').open('w', encoding='utf-8') as log:
                result = self.runner(command, cwd=str(Path(__file__).resolve().parent.parent),
                    stdout=log, stderr=subprocess.STDOUT, timeout=self.timeout, check=False)
            job['status'] = 'completed' if result.returncode == 0 else 'no_evidence' if result.returncode == 2 and (folder / 'research.json').is_file() else 'failed'
            if job['status'] == 'failed':
                job['error'] = f'Research process exited with code {result.returncode}. See run log.'
        except subprocess.TimeoutExpired:
            job.update(status='failed', error='Research exceeded its server time limit.')
        except Exception as exc:
            job.update(status='failed', error=str(exc))
        finally:
            job['finished_at'] = datetime.now(timezone.utc).isoformat()
            try:
                self.save(job)
            finally:
                with self.lock:
                    self.active = None

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, reports, assets, jobs=None, api_only=False, summaries=None, **kwargs):
        self.summaries = summaries
        self.api_only = api_only
        self.jobs = jobs
        self.reports, self.assets = reports.resolve(), assets.resolve()
        super().__init__(*args, directory=str(self.assets), **kwargs)

    def json_response(self, status, data):
        body = json.dumps(data).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        path = urlsplit(self.path).path
        if auth.handle(self, 'POST', path) or auth.blocked(self, path):
            return
        summary_route = re.fullmatch(r'/api/research/([a-f0-9]{32})/summary', path)
        ask_route = re.fullmatch(r'/api/research/([a-f0-9]{32})/ask', path)
        agent_chat_route = path == '/api/agent/chat'
        releases_route = path == '/api/agent/releases'
        community_route = path == '/api/agent/community'
        if (path != '/api/research' and not summary_route and not ask_route and not agent_chat_route and not releases_route
                and not community_route) or self.jobs is None:
            self.json_response(404, {'error': 'Endpoint not found'})
            return
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            self.json_response(403, {'error': 'Cross-origin requests are not allowed'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0 or length > 16384:
                raise ValueError('Invalid request size')
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('Use Content-Type: application/json')
            body = json.loads(self.rfile.read(length))
            if releases_route:
                ver = body.get('version') if isinstance(body, dict) and not set(body) - {'version'} else None
                if not isinstance(ver, str) or not re.fullmatch(r'20\d{2}\.\d{1,2}(?:\.\d{1,3})?', ver.strip()):
                    raise ValueError('Enter a valid Tableau version such as 2026.3 or 2026.3.1.')
                try:
                    result = maintenance_releases(ver.strip())
                except SummaryError as exc:
                    self.json_response(400, {'error': str(exc)})
                    return
                except Exception:
                    self.json_response(502, {'error': 'Could not check maintenance releases right now.'})
                    return
                self.json_response(200, result)
                return
            if community_route:
                if not isinstance(body, dict) or set(body) - {'version', 'question'}:
                    raise ValueError('Community request accepts only version and question')
                ver, q = body.get('version'), body.get('question', '')
                if not isinstance(ver, str) or not re.fullmatch(r'20\d{2}\.\d{1,2}(?:\.\d{1,3})?', ver.strip()):
                    raise ValueError('Enter a valid Tableau version such as 2026.3 or 2026.3.1.')
                if not isinstance(q, str) or len(q) > 1000:
                    raise ValueError('Invalid question')
                if is_out_of_scope(q):
                    self.json_response(400, {'error': 'Outside VizIntel scope.'})
                    return
                try:
                    result = community_pulse(ver.strip(), community_topic(q))
                except SummaryError as exc:
                    self.json_response(400, {'error': str(exc)})
                    return
                except Exception:
                    self.json_response(502, {'error': 'Could not check community sources right now.'})
                    return
                self.json_response(200, result)
                return
            if agent_chat_route:
                if not isinstance(body, dict) or set(body) - {'version', 'question', 'history', 'previous_response_id'}:
                    raise ValueError('Agent chat accepts only version, question, history, and previous_response_id')
                ver = body.get('version')
                if not isinstance(ver, str) or not re.fullmatch(r'20\d{2}\.\d{1,2}(?:\.\d{1,3})?', ver.strip()):
                    raise ValueError('Enter a valid Tableau version such as 2026.3 or 2026.3.1.')
                q = body.get('question', '')
                if not isinstance(q, str) or len(q) > 1000:
                    raise ValueError('Invalid question')
                hist = body.get('history')
                if hist is not None and not isinstance(hist, list):
                    raise ValueError('Invalid history')
                prev_id = body.get('previous_response_id')
                if prev_id is not None and not isinstance(prev_id, str):
                    raise ValueError('Invalid previous_response_id')
                try:
                    result = agent_chat(ver.strip(), question=q, history=hist, previous_response_id=prev_id)
                except SummaryError as exc:
                    self.json_response(400, {'error': str(exc)})
                    return
                except Exception:
                    self.json_response(502, {'error': 'Foundry agent request failed. Check Azure sign-in, project access, and agent configuration.'})
                    return
                self.json_response(200, result)
                return
            if ask_route:
                if not self.summaries:
                    self.json_response(503, {'error': 'Summary service is not available'})
                    return
                if not isinstance(body, dict) or set(body) - {'question', 'category', 'context', 'sub_version', 'history'}:
                    raise ValueError('Ask request accepts only question, category, context, sub_version, and history')
                question = body.get('question')
                if not isinstance(question, str) or not question.strip() or len(question.strip()) > 1000:
                    raise ValueError('Enter a question (1 to 1000 characters).')
                category = body.get('category')
                context = body.get('context')
                sub_version = body.get('sub_version')
                history = body.get('history')
                if category is not None and not isinstance(category, str):
                    raise ValueError('Invalid category')
                if context is not None and not isinstance(context, str):
                    raise ValueError('Invalid context')
                if sub_version is not None and not isinstance(sub_version, str):
                    raise ValueError('Invalid sub_version')
                if history is not None and not isinstance(history, list):
                    raise ValueError('Invalid history')
                try:
                    answer = self.summaries.ask(ask_route.group(1), question.strip(), category=category, context=context, sub_version=sub_version, history=history)
                except ValueError as exc:
                    self.json_response(400, {'error': str(exc)})
                    return
                self.json_response(200, answer)
                return
            if summary_route:
                if not self.summaries:
                    self.json_response(503, {'error': 'Summary service is not available'})
                    return
                if not isinstance(body, dict) or set(body) - {'regenerate'} or not isinstance(body.get('regenerate', False), bool):
                    raise ValueError('Summary request accepts only an optional boolean regenerate field')
                state = self.summaries.start(summary_route.group(1), force=body.get('regenerate', False))
                self.json_response(200 if state['status'] == 'completed' else 202, state)
                return
            if not isinstance(body, dict) or set(body) != {'version'}:
                raise ValueError('Request must contain only version')
            job = self.jobs.start(body['version'])
            self.json_response(202, job)
        except (ValueError, json.JSONDecodeError) as exc:
            self.json_response(400, {'error': str(exc)})
        except RuntimeError as exc:
            self.json_response(409, {'error': str(exc)})
        except FileNotFoundError:
            self.json_response(404, {'error': 'Research run or collected pages not found'})

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == '/health':                      # WizarD checks this after every rollout; no Azure or sign-in needed
            self.json_response(200, {'status': 'ok', 'timestamp': datetime.now(timezone.utc).isoformat()})
            return
        if auth.handle(self, 'GET', path) or auth.blocked(self, path):
            return
        if path == '/api/foundry':
            self.json_response(200, configuration_status())
            return
        summary_route = re.fullmatch(r'/api/research/([a-f0-9]{32})/summary', path)
        if summary_route and self.summaries:
            try:
                self.json_response(200, self.summaries.state(summary_route.group(1)))
            except (FileNotFoundError, ValueError):
                self.json_response(404, {'error': 'Summary run not found'})
            return
        if path == '/api/health':
            self.json_response(200, {'status': 'ok', 'service': 'vizintel-api'})
            return
        if path.startswith('/api/research/') and self.jobs:
            parts = path.split('/')
            identifier = parts[3] if len(parts) > 3 else ''
            try:
                job = self.jobs.get(identifier)
            except (FileNotFoundError, ValueError):
                self.json_response(404, {'error': 'Run not found'})
                return
            if len(parts) == 4:
                self.json_response(200, job)
                return
            if len(parts) == 6 and parts[4] == 'reports' and (job['status'] in ('completed', 'no_evidence') or parts[5] in ('pages.json','sources.json','progress.json')):
                self.reports = self.jobs.root / identifier
                path = '/api/reports/' + parts[5]
            else:
                self.json_response(404, {'error': 'Report not available'})
                return
        if path.startswith('/api/reports/'):
            name = path.removeprefix('/api/reports/')
            file = self.reports / name
            if name not in REPORTS or not file.is_file() or file.resolve().parent != self.reports:
                self.send_error(404, 'Report not found')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8' if name.endswith('.json') else 'text/plain; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(file.stat().st_size))
            self.end_headers()
            self.wfile.write(file.read_bytes())
            return
        if self.api_only:
            self.json_response(404, {'error': 'API only. Open the React frontend separately.'})
            return
        if path.startswith('/api/'):
            self.json_response(404, {'error': 'Endpoint not found'})
            return
        file = (self.assets / path.lstrip('/')).resolve()
        if path == '/' or path == '/index.html' or (not file.suffix and not file.is_file()):
            self.send_index()                      # the app is one page; unknown page paths load it too
            return
        if not file.is_relative_to(self.assets) or not file.is_file():
            self.send_error(404)
            return
        super().do_GET()

    def send_index(self):
        # Asset and page links are relative; <base> points them at the WizarD prefix (APP_BASE_PATH) when there is one.
        html = (self.assets / 'index.html').read_text(encoding='utf-8')
        base = auth.settings()['base_path']
        html = html.replace('<head>', f'<head>\n  <base href="{base}/"/>', 1)
        body = html.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.send_error(405)

    def list_directory(self, path):
        self.send_error(404)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=['collect','analyze'], default='collect')
    parser.add_argument('--api-only', action='store_true', help='Run API without requiring or serving React assets')
    parser.add_argument('--source-url-file', type=Path, help='Server-controlled source URL list for new research jobs')
    parser.add_argument('--max-pages', type=int, default=8)
    parser.add_argument('--job-timeout', type=int, default=180)
    parser.add_argument('--source-timeout', type=int, default=12)
    parser.add_argument('--reports', type=Path, default=Path('tableau-results'))
    parser.add_argument('--assets', type=Path, default=Path(__file__).resolve().parent.parent / 'frontend' / 'dist')
    parser.add_argument('--host', default=os.getenv('HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.getenv('PORT', '3000')))
    args = parser.parse_args(argv)
    if not args.api_only and not (args.assets / 'index.html').is_file():
        parser.error('Build the React UI first: cd frontend; npm install; npm run build')
    if args.max_pages < 1 or args.max_pages > 100 or args.job_timeout < 1 or not 1 <= args.source_timeout <= 60:
        parser.error('max-pages must be 1–100; job-timeout must be positive')
    if args.source_url_file and not args.source_url_file.is_file():
        parser.error('Source URL file does not exist')
    args.reports.mkdir(parents=True, exist_ok=True)
    cfg = auth.settings()
    if cfg['enabled'] and auth.missing_settings(cfg):
        print('Sign-in is on but not configured; missing: ' + ', '.join(auth.missing_settings(cfg)), flush=True)
    jobs = Jobs(args.reports, args.source_url_file, args.max_pages, args.job_timeout, phase=args.phase, source_timeout=args.source_timeout)
    summaries = SummaryJobs(jobs.root)
    server = ThreadingHTTPServer((args.host,args.port),partial(Handler,reports=args.reports,assets=args.assets,jobs=jobs,api_only=args.api_only,summaries=summaries))
    print(f'VizIntel {"API" if args.api_only else "UI + API"}: http://{args.host}:{args.port} · reports: {args.reports.resolve()}',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
