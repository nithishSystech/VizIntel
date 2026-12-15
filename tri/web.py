"""Local report viewer server; serves only allowlisted reports and built UI assets."""
import argparse
from datetime import datetime, timezone
import json
import re
import subprocess
import sys
from threading import Lock, Thread
import uuid
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from .foundry import SummaryJobs, SummaryError, configuration_status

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
        result = json.loads(path.read_text(encoding='utf-8'))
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
        temporary.replace(path)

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
        summary_route = re.fullmatch(r'/api/research/([a-f0-9]{32})/summary', urlsplit(self.path).path)
        if (urlsplit(self.path).path != '/api/research' and not summary_route) or self.jobs is None:
            self.json_response(404, {'error': 'Endpoint not found'})
            return
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            self.json_response(403, {'error': 'Cross-origin requests are not allowed'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0 or length > 4096:
                raise ValueError('Invalid request size')
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('Use Content-Type: application/json')
            body = json.loads(self.rfile.read(length))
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
        file = (self.assets / path.lstrip('/')).resolve()
        if path == '/':
            file = self.assets / 'index.html'
        if not file.is_relative_to(self.assets) or not file.is_file():
            self.send_error(404)
            return
        super().do_GET()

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
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=3000)
    args = parser.parse_args(argv)
    if not args.api_only and not (args.assets / 'index.html').is_file():
        parser.error('Build the React UI first: cd frontend; npm install; npm run build')
    if args.max_pages < 1 or args.max_pages > 100 or args.job_timeout < 1 or not 1 <= args.source_timeout <= 60:
        parser.error('max-pages must be 1–100; job-timeout must be positive')
    if args.source_url_file and not args.source_url_file.is_file():
        parser.error('Source URL file does not exist')
    args.reports.mkdir(parents=True, exist_ok=True)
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
