"""Contract tests for factual speaker identity in real outgoing provider prompts."""
import json
import os
from unittest.mock import patch
import tempfile
import unittest
from types import SimpleNamespace
from steve.config import Settings
from steve.persona import system_prompt
from steve.providers import OpenAIChat
from steve.realtime_reply import realtime_prompt,realtime_quote
import tests.test_realtime_reply as fixtures


class SelfStoryTests(unittest.TestCase):
    def assert_story(self,prompt):
        for fact in ('проект Steve','Яндекс Станции Лайт 2','Автор','ChatGPT','OpenAI','своём сервере'):
            self.assertIn(fact,prompt)
        for boundary in ('не создавал модели OpenAI','не прошивали новый образ','не проси писать','до 30 слов'):
            self.assertIn(boundary,prompt)
        self.assertIn('кто ты',prompt)
        self.assertIn('как тебя создали',prompt)
        self.assertIn('сказал',prompt)

    def test_actual_chat_request_has_identity_and_voice_truth_in_both_styles(self):
        for style in ('plain','sarcastic'):
            seen=[]
            def transport(req,timeout):
                seen.append(json.loads(req.data));return b'{"choices":[{"message":{"content":"fixture"}}]}'
            s=Settings(llm='openai',model='fixture',conversation_style=style,allow_remote=True,region_supported=True,base_url='https://api.openai.com/v1',realtime_reply=True,realtime_vendor_dir='/fixture',realtime_vendor_sha256='a'*64)
            with patch.dict(os.environ,{'STEVE_LLM_API_KEY':'fixture-not-a-real-key'}):
                OpenAIChat(s,transport).reply_with_history('Кто ты такой?',())
            self.assert_story(seen[0]['messages'][0]['content'])
            self.assertFalse(seen[0]['store'])
            self.assertEqual(seen[0]['max_completion_tokens'],128)

    def test_actual_realtime_connection_gets_facts_without_losing_short_normal_mode(self):
        with tempfile.TemporaryDirectory() as d:
            c,ledger,wire,events=fixtures.RealtimeReplyTests().build(d)
            c.reply_with_history('Расскажи как тебя создали',(),lambda:True)
            prompt=events[0][1]
            self.assert_story(prompt)
            self.assertIn('Обычный ответ',prompt)
            self.assertIn('до 12 слов',prompt)
            self.assertIn('Только на прямой вопрос',prompt)
            self.assertEqual(ledger.snapshot()['day_requests'],1)
            self.assertEqual(wire.calls[0][-1]['content'],'Расскажи как тебя создали')
            self.assertLessEqual(len(prompt),7000)

    def test_brief_mode_does_not_override_identity_exception_or_add_nicknames_to_plain(self):
        for style in ('plain','sarcastic'):
            values=vars(Settings(conversation_style=style,base_url='https://api.openai.com/v1',realtime_reply=True,realtime_vendor_dir='/fixture',realtime_vendor_sha256='a'*64)).copy()
            values.update(speech_brief_reply=True,speech_whole_reply=True)
            s=SimpleNamespace(**values)
            self.assert_story(realtime_prompt(s))
            if style=='plain':self.assertNotIn('мешок с костями',system_prompt(s))
            else:self.assertIn('не повторяй одно обращение подряд',system_prompt(s))

    def test_quote_covers_full_changed_prompt_and_history(self):
        s=fixtures.RealtimeReplyTests().settings();history=({'role':'user','content':'Кто ты?'},{'role':'assistant','content':'Саймон.'})
        text='Как тебя создали?'
        size=len((text+realtime_prompt(s)).encode())+sum(len(m['content'].encode()) for m in history)
        self.assertEqual(realtime_quote(text,history,s),((size+2048)*6+9)//10+384*20)

    def test_other_name_mock_and_non_openai_runtime_do_not_inherit_installed_biography(self):
        for s in (Settings(), Settings(assistant_name='Стив',llm='openai',model='local'),
                  Settings(llm='openai',model='local',base_url='http://localhost:1234/v1')):
            self.assertNotIn('Твоя биография',system_prompt(s))
            self.assertNotIn('голосовое имя Саймон',system_prompt(s))

    def test_chat_plain_brief_limit_is_explicitly_ordinary_with_final_identity_exception(self):
        values=vars(Settings(base_url='https://api.openai.com/v1',realtime_reply=True,
                             realtime_vendor_dir='/fixture',realtime_vendor_sha256='a'*64)).copy()
        values.update(speech_brief_reply=True,speech_whole_reply=True)
        s=SimpleNamespace(**values)
        prompt=system_prompt(s)
        self.assertNotIn('Сначала отвечай одним предложением до 12 слов',prompt)
        self.assertIn('В обычном ответе',prompt)
        self.assertGreater(prompt.index('Твоя биография'),prompt.index('12 слов'))
