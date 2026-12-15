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
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from tri.releases import known_issues_target

root=Path('poc-ui-proof');root.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    temp=Path(temp)
    sources=temp/'sources.txt'
    sources.write_text(known_issues_target('2026.2'),encoding='utf-8')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    log=(root/'server.log').open('w')
    server=subprocess.Popen([sys.executable,'-m','tri.web','--reports',str(root/'reports'),'--port',str(port),'--max-pages','1','--source-timeout','12','--job-timeout','75'],stdout=log,stderr=subprocess.STDOUT)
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
            page.locator('.source-result').first.wait_for(state='visible',timeout=85000)
            first_page_seconds=round(time.monotonic()-start,2)
            page.screenshot(path=str(root/'live-ui.png'),full_page=True)
            proof=dict(first_issue_result_visible_seconds=first_page_seconds, visible_issue_results=page.locator('.source-result').count(),title=page.locator('.captured-page h2').first.inner_text(),
                       source_url=page.locator('.captured-page a').first.get_attribute('href'),
                       captured_text_excerpt=page.locator('.source-section p').first.inner_text()[:500],
                       limitation='This validates live source capture and UI delivery, not confirmed version-specific release coverage.')
            files=list((root/'reports'/'runs').glob('*/pages.json'))
            captured=json.loads(files[0].read_text()) if files else []
            if captured:
                proof['observed_versions']=captured[0].get('observed_versions',[])
                proof['issue_links']=[link for link in captured[0].get('links',[]) if '/s/issue?' in link.get('url','')][:5]
            (root/'proof.json').write_text(json.dumps(proof,indent=2))
            print(json.dumps(proof,indent=2))
            # Exercise a second version through the default API source selection.
            page.get_by_label('Tableau release version').fill('2026.3')
            page.get_by_role('button',name='Fetch web information').click()
            page.wait_for_function("() => document.querySelector('.captured-page a')?.href.includes('q=2026.3')",timeout=85000)
            proof['second_requested_version']='2026.3'
            proof['second_source_url']=page.locator('.captured-page a').first.get_attribute('href')
            proof['second_visible_issue_results']=page.locator('.source-result').count()
            page.screenshot(path=str(root/'dynamic-version-2026-3.png'),full_page=True)
            (root/'proof.json').write_text(json.dumps(proof,indent=2))
            print('DYNAMIC_VERSION_PROOF '+json.dumps(proof,indent=2))
            browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=5)
        except subprocess.TimeoutExpired:server.kill();server.wait()
        log.close()
