from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from tri.foundry import CATEGORIES, SummaryError, SummaryJobs, configuration_status, prepare_sources, settings, validate_response

TEXT='Tableau Server 2026.2 may produce increased logging after an upgrade. The workaround requires review.'
PAGE=dict(source_url='https://help.salesforce.com/s/issue?id=example',title='Logging issue',source_text=TEXT,observed_versions=['2026.2'])
def response():
    item=dict(title='Logging behavior',summary='The source reports increased logging after upgrade; review the documented workaround.',
              citations=[dict(source_id='s1',quote=TEXT)])
    return dict(executive_summary=[item],categories=[dict(name='Official issue evidence',items=[item])])

class FoundryTests(unittest.TestCase):
    def test_grounded_categories_and_server_owned_urls(self):
        sources=prepare_sources([PAGE],'2026.2')
        raw=response();raw['executive_summary'][0]['citations'][0]['source_url']='https://invented.invalid'
        result=validate_response(json.dumps(raw),sources,'2026.2')
        self.assertEqual(len(result['categories']),len(CATEGORIES))
        self.assertEqual(result['executive_summary'][0]['citations'][0]['source_url'],PAGE['source_url'])
        self.assertIn('human review',result['executive_summary'][0]['review_status'])

    def test_fabricated_quote_or_unknown_source_is_rejected(self):
        sources=prepare_sources([PAGE],'2026.2')
        for mutate in ['quote','source_id']:
            raw=response();raw['executive_summary'][0]['citations'][0][mutate]='fabricated content'
            with self.assertRaises(SummaryError):
                validate_response(json.dumps(raw),sources,'2026.2')

    def test_uncited_and_malformed_output_are_rejected(self):
        sources=prepare_sources([PAGE],'2026.2')
        raw=response();raw['executive_summary'][0]['citations']=[]
        for text in [json.dumps(raw),'not json','{}']:
            with self.assertRaises(SummaryError):
                validate_response(text,sources,'2026.2')
        with self.assertRaises(SummaryError):
            prepare_sources([],'2026.2')

    def test_bounded_inputs(self):
        pages=[dict(PAGE,source_text='A'*10000) for _ in range(40)]
        sources=prepare_sources(pages,'2026.2')
        self.assertLessEqual(sum(len(s['text']) for s in sources),60000)
        self.assertLessEqual(len(sources),20)

    @patch('dotenv.load_dotenv')  # keep a developer's real .env out of this test
    def test_configuration_modes_and_missing_settings(self, _load_dotenv):
        endpoint='https://example.services.ai.azure.com/api/projects/demo'
        with patch.dict(os.environ,{},clear=True):
            self.assertFalse(configuration_status()['configured'])
        for values,mode in [({'FOUNDRY_AGENT_ID':'asst_demo'},'classic'),({'FOUNDRY_AGENT_NAME':'existing-agent'},'responses')]:
            with patch.dict(os.environ,dict(FOUNDRY_PROJECT_ENDPOINT=endpoint,**values),clear=True):
                self.assertEqual(settings()['mode'],mode)
        with patch.dict(os.environ,dict(FOUNDRY_PROJECT_ENDPOINT='https://example.openai.azure.com/',FOUNDRY_AGENT_ID='asst_demo'),clear=True):
            with self.assertRaises(SummaryError):settings()

    def test_async_summary_and_cached_response(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);identifier='a'*32;folder=root/identifier;folder.mkdir()
            (folder/'job.json').write_text(json.dumps(dict(status='completed',version='2026.2')))
            (folder/'pages.json').write_text(json.dumps([PAGE]))
            calls=[]
            def generate(prompt,config):
                calls.append(prompt);return json.dumps(response())
            config=dict(agent='existing-test-agent',mode='responses',endpoint='https://example.services.ai.azure.com/api/projects/demo',timeout=120)
            service=SummaryJobs(root,generator=generate,config_reader=lambda:config)
            service.start(identifier)
            for _ in range(100):
                state=service.state(identifier)
                if state['status']!='running':break
                time.sleep(.01)
            self.assertEqual(state['status'],'completed')
            self.assertEqual(state['result']['agent'],'existing-test-agent')
            self.assertEqual(service.start(identifier)['status'],'completed')
            self.assertEqual(len(calls),1)
            self.assertTrue((folder/'ai-summary.json').is_file())

    def test_collection_must_finish_and_empty_sources_are_not_sent(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)/('b'*32);folder.mkdir()
            (folder/'job.json').write_text(json.dumps(dict(status='running',version='2026.2')))
            service=SummaryJobs(Path(temp),generator=lambda *a:self.fail('Do not call agent'))
            with self.assertRaises(RuntimeError):service.start('b'*32)
            with self.assertRaises(SummaryError):service.folder('../outside')
