"""UI/API wiring test with a mocked model provider. Makes no Azure requests."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright
from tri.foundry import SummaryJobs
from tri.web import Handler, Jobs

TEXT='TEST FIXTURE: Tableau Server 2026.2 may produce increased logging after an upgrade.'
PAGE=dict(source_url='https://help.salesforce.com/s/issue?id=test-fixture',
          title='TEST FIXTURE: Logging report',source_text=TEXT,observed_versions=['2026.2'])
def generate(prompt,config):
    item=dict(title='TEST FIXTURE: Logging',summary='This mocked provider response summarizes the supplied logging test fixture.',
              citations=[dict(source_id='s1',quote=TEXT)])
    return json.dumps(dict(executive_summary=[item],categories=[dict(name='Official issue evidence',items=[item])]))
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    def runner(command,**kwargs):
        output=Path(command[command.index('--output')+1])
        (output/'pages.json').write_text(json.dumps([PAGE]))
        (output/'research.json').write_text('[]')
        return SimpleNamespace(returncode=0)
    jobs=Jobs(root,runner=runner)
    config=dict(mode='responses',agent='mock-agent-for-wiring-test',endpoint='https://example.services.ai.azure.com/api/projects/test',timeout=120)
    summaries=SummaryJobs(jobs.root,generator=generate,config_reader=lambda:config)
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,reports=root,assets=Path('frontend/dist'),jobs=jobs,summaries=summaries))
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with patch('tri.web.configuration_status',return_value=dict(configured=True,mode='responses',agent='mock-agent-for-wiring-test')):
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport=dict(width=1440,height=1000))
                page.goto(f'http://127.0.0.1:{server.server_port}',wait_until='networkidle')
                page.get_by_label('Tableau release version').fill('2026.2')
                page.get_by_role('button',name='Fetch web information').click()
                page.wait_for_function("() => document.querySelector('.job-status strong')?.textContent.includes('completed')")
                page.locator('.captured-page').first.wait_for(state='visible')
                page.get_by_role('button',name='AI Summary').click()
                page.get_by_role('button',name='Generate AI summary').click()
                page.locator('.summary-finding').first.wait_for(state='visible')
                assert 'TEST FIXTURE' in page.locator('.summary-finding h3').first.inner_text()
                assert page.locator('.summary-category').count()==8
                page.locator('.summary-finding details').first.locator('summary').click()
                assert page.locator('.summary-finding blockquote').first.is_visible()
                Path('foundry-ui-proof').mkdir(exist_ok=True)
                page.screenshot(path='foundry-ui-proof/mock-summary-ui.png',full_page=True)
                Path('foundry-ui-proof/result.json').write_text(json.dumps(dict(provider='mock; no Azure calls',categories=8,citations_visible=True)))
                browser.close()
    finally:
        server.shutdown();server.server_close();thread.join()
