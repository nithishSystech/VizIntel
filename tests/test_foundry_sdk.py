import importlib.util
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

try:
    SDK_AVAILABLE=importlib.util.find_spec('azure.ai.projects') is not None and importlib.util.find_spec('azure.ai.agents') is not None
except ModuleNotFoundError:
    SDK_AVAILABLE=False

@unittest.skipUnless(SDK_AVAILABLE,'Install requirements-foundry.txt for SDK adapter checks')
class AgentAdapterTests(unittest.TestCase):
    def test_named_existing_agent_reference(self):
        from tri.foundry import invoke_foundry
        credential=MagicMock();credential.__enter__.return_value=credential
        project=MagicMock();project.__enter__.return_value=project
        client=MagicMock();client.__enter__.return_value=client
        project.get_openai_client.return_value=client
        client.responses.create.return_value.output_text='{"ok":true}'
        config=dict(endpoint='https://example.services.ai.azure.com/api/projects/demo',mode='responses',agent='existing-agent',agent_version='1',timeout=120)
        with patch('azure.identity.DefaultAzureCredential',return_value=credential),patch('azure.ai.projects.AIProjectClient',return_value=project):
            self.assertEqual(invoke_foundry('Evidence',config),'{"ok":true}')
        request=client.responses.create.call_args.kwargs
        self.assertEqual(request['extra_body']['agent_reference']['name'],'existing-agent')
        self.assertEqual(request['tool_choice'],'none')
        project.agents.create_version.assert_not_called()

    def test_classic_existing_agent_and_temporary_thread(self):
        from tri.foundry import invoke_foundry
        credential=MagicMock();credential.__enter__.return_value=credential
        client=MagicMock();client.__enter__.return_value=client
        client.threads.create.return_value.id='temporary-thread'
        client.runs.create.return_value=SimpleNamespace(id='run1',status='completed')
        message=SimpleNamespace(role='assistant',text_messages=[SimpleNamespace(text=SimpleNamespace(value='{"ok":true}'))])
        client.messages.list.return_value=[message]
        config=dict(endpoint='https://example.services.ai.azure.com/api/projects/demo',mode='classic',agent='asst_existing',timeout=120)
        with patch('azure.identity.DefaultAzureCredential',return_value=credential),patch('azure.ai.agents.AgentsClient',return_value=client):
            self.assertEqual(invoke_foundry('Evidence',config),'{"ok":true}')
        self.assertEqual(client.runs.create.call_args.kwargs['agent_id'],'asst_existing')
        client.create_agent.assert_not_called()
        client.threads.delete.assert_called_once_with(thread_id='temporary-thread')
