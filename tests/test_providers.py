import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from steve.config import Settings, load_settings
from steve.providers import OpenAIChat, ProviderError, WhisperSTT, PiperTTS, MacSayTTS, write_wav
from steve.core import Audio


class ProviderTests(unittest.TestCase):
    def test_whisper_explicit_single_thread_and_invalid_counts(self):
        with tempfile.TemporaryDirectory() as d, patch('steve.providers.shutil.which',return_value='/mock/whisper'):
            model=Path(d)/'model';model.write_bytes(b'fixture');seen=[]
            def run(args,**kwargs):
                seen.extend(args);Path(args[args.index('-of')+1]+'.txt').write_text('fixture');return ''
            with patch('steve.providers.command',side_effect=run):WhisperSTT(model,threads=1).transcribe(Audio(b'\0\0'*160))
            self.assertEqual(seen[seen.index('-t')+1],'1')
            for count in (0,65,True):
                with self.assertRaises(ValueError):WhisperSTT(model,threads=count)

    def test_cancel_guard_prevents_transport_at_last_send_boundary(self):
        calls=[]
        def transport(req,timeout):
            calls.append(1)
            return b'{"choices":[{"message":{"content":"fixture"}}]}'
        client=OpenAIChat(Settings(llm='openai',model='fixture'),transport)
        client.cancel_guard=lambda:False
        with self.assertRaises(ProviderError):client.reply('fixture')
        self.assertEqual(calls,[])

    def settings(self, **kw):
        d=dict(llm='openai', base_url='https://example.test/v1', model='configured-model',
               allow_remote=True, region_supported=True)
        d.update(kw)
        return Settings(**d)

    def test_default_offline_and_unknown_config_rejected(self):
        self.assertEqual(Settings().llm, 'mock')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.toml'
            p.write_text('api_key="must-not-store"')
            with self.assertRaises(ValueError): load_settings(p)

    def test_invalid_config_rejected(self):
        for kwargs in [dict(timeout=0),dict(max_requests=0),dict(max_output_tokens=-1),
                       dict(allow_remote='true'),dict(llm='typo')]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError): Settings(**kwargs)

    def test_no_remote_without_explicit_consent_and_supported_region(self):
        for kwargs in [dict(allow_remote=False),dict(region_supported=False)]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ProviderError):
                OpenAIChat(self.settings(**kwargs))

    def test_key_missing_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ProviderError):
            OpenAIChat(self.settings())

    def test_unsafe_urls_rejected(self):
        for url in ['http://example.test/v1','https://user:password@example.test/v1',
                    'https://example.test/v1?key=foo','https://example.test/v1#x']:
            with self.subTest(url=url), self.assertRaises(ValueError): self.settings(base_url=url)

    def test_local_endpoint_no_key_required(self):
        with patch.dict(os.environ, {}, clear=True):
            p=OpenAIChat(self.settings(base_url='http://localhost:1234/v1', allow_remote=False,
                                      region_supported=False))
            self.assertIsNotNone(p)

    def test_request_schema_limit_and_no_retry(self):
        calls=[]
        def send(req, timeout):
            calls.append(req)
            self.assertEqual(timeout, 20)
            return json.dumps({'choices':[{'message':{'content':'Лондон'}}]}).encode()
        with patch.dict(os.environ, {'STEVE_LLM_API_KEY':'private-test-value'}):
            p=OpenAIChat(self.settings(max_requests=1), transport=send)
        self.assertEqual(p.reply('Столица?'), 'Лондон')
        body=json.loads(calls[0].data)
        self.assertEqual(body['max_completion_tokens'],128)
        self.assertEqual(body['model'],'configured-model')
        self.assertFalse(body['store'])
        with self.assertRaises(ProviderError): p.reply('again')
        self.assertEqual(len(calls), 1)
        self.assertNotIn('private-test-value', repr(p))

    def test_transport_error_body_not_exposed(self):
        def fail(req, timeout): raise RuntimeError('private response and key')
        p=OpenAIChat(self.settings(base_url='http://localhost:1234/v1'), transport=fail)
        with self.assertRaisesRegex(ProviderError,'provider_unavailable') as e: p.reply('private prompt')
        self.assertNotIn('private',str(e.exception))

    def test_local_engines_require_models_and_do_not_download(self):
        for constructor in [WhisperSTT, PiperTTS]:
            with self.assertRaises(ProviderError): constructor(Path('/nonexistent/model'))

    def test_mac_say_adapter_is_not_labelled_mock(self):
        # Actual host smoke runs separately; unit tests never spawn synthesis processes.
        self.assertFalse(MacSayTTS.simulated)

    def test_tts_never_silently_trims_speech(self):
        commands=[]
        def run(args,**kwargs):
            commands.append(args)
            if args[0]=='ffmpeg': write_wav(Path(args[-1]),Audio(b'\0\0'*16000))
            return ''
        with patch('steve.providers.shutil.which',return_value='/mock/tool'), patch('steve.providers.command',side_effect=run):
            MacSayTTS().synthesize('short test')
        self.assertNotIn('-t',commands[-1])

class EconomyReasoningTests(unittest.TestCase):
    def test_explicit_none_is_sent_and_default_preserves_compatibility(self):
        calls=[]
        def send(req,timeout):
            calls.append(json.loads(req.data))
            return b'{"choices":[{"message":{"content":"ok"}}]}'
        settings=Settings(llm='openai',model='chosen-model',reasoning_effort='none',max_requests=1)
        OpenAIChat(settings,transport=send).reply('test')
        self.assertEqual(calls[-1]['reasoning_effort'],'none')
        OpenAIChat(Settings(llm='openai',model='other-compatible-provider'),transport=send).reply('test')
        self.assertNotIn('reasoning_effort',calls[-1])
        with self.assertRaises(ValueError):Settings(reasoning_effort='unbounded')

class AssistantNameTests(unittest.TestCase):
    def test_configured_name_in_system_prompt(self):
        calls=[]
        def send(req,timeout):
            calls.append(json.loads(req.data));return b'{"choices":[{"message":{"content":"ok"}}]}'
        OpenAIChat(Settings(llm='openai',model='real',assistant_name='Саймон'),transport=send).reply('test')
        self.assertIn('Ты Саймон.',calls[0]['messages'][0]['content'])
        with self.assertRaises(ValueError):Settings(assistant_name='Саймон\nдругие инструкции')
