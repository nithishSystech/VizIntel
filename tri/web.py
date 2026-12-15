"""Local report viewer server; serves only allowlisted reports and built UI assets."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

REPORTS = {'research.json','issues.json','coverage-summary.json','sources.json','coverage.json',
           'report.md','upgrade-checklist.md','comparison.xlsx','report.xlsx'}

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, reports, assets, **kwargs):
        self.reports, self.assets = reports.resolve(), assets.resolve()
        super().__init__(*args, directory=str(self.assets), **kwargs)

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', type=Path, default=Path('tableau-results'))
    parser.add_argument('--assets', type=Path, default=Path(__file__).resolve().parent.parent / 'frontend' / 'dist')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=3000)
    args = parser.parse_args()
    if not (args.assets / 'index.html').is_file():
        parser.error('Build the React UI first: cd frontend; npm install; npm run build')
    if not args.reports.is_dir():
        parser.error(f'Report folder does not exist: {args.reports}')
    server = ThreadingHTTPServer((args.host,args.port),partial(Handler,reports=args.reports,assets=args.assets))
    print(f'VizIntel UI: http://{args.host}:{args.port} · reports: {args.reports.resolve()}',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
