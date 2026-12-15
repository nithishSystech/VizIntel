"""Live UI proof: real Salesforce content -> Python job -> React page."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

root=Path('poc-ui-proof');root.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    temp=Path(temp)
    sources=temp/'sources.txt'
    sources.write_text('https://help.salesforce.com/s/issues#q=2026.2&f[sfcategoryfull]=Tableau%7CTableau%20Server,Tableau%7CTableau%20Desktop,Tableau%7CTableau%20Cloud',encoding='utf-8')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    log=(root/'server.log').open('w')
    server=subprocess.Popen([sys.executable,'-m','tri.web','--reports',str(root/'reports'),'--source-url-file',str(sources),'--port',str(port),'--max-pages','1','--source-timeout','12','--job-timeout','75'],stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1)
                break
            except Exception:
                time.sleep(.1)
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport=dict(width=1440,height=1000))
            start=time.monotonic()
            page.goto(f'http://127.0.0.1:{port}',wait_until='networkidle')
            page.get_by_label('Tableau release version').fill('2026.2')
            page.get_by_role('button',name='Fetch web information').click()
            page.locator('.captured-page').first.wait_for(state='visible',timeout=85000)
            first_page_seconds=round(time.monotonic()-start,2)
            page.screenshot(path=str(root/'live-ui.png'),full_page=True)
            proof=dict(first_page_visible_seconds=first_page_seconds,title=page.locator('.captured-page h2').first.inner_text(),
                       source_url=page.locator('.captured-page a').first.get_attribute('href'),
                       limitation='This validates live source capture and UI delivery, not confirmed version-specific release coverage.')
            (root/'proof.json').write_text(json.dumps(proof,indent=2))
            print(json.dumps(proof,indent=2))
            browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=5)
        except subprocess.TimeoutExpired:server.kill();server.wait()
        log.close()
