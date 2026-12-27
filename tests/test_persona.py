import json
import unittest
from steve.config import Settings
from steve.persona import system_prompt,VOICE_CONTEXT
from steve.providers import OpenAIChat
from steve.budget import token_quote, _cost


class PersonaTests(unittest.TestCase):
    def test_default_prompt_and_invalid_style(self):
        self.assertEqual(system_prompt(Settings()),'Ты Саймон. Отвечай кратко по-русски. Не выдумывай факты.'+VOICE_CONTEXT)
        for value in ('unknown',True,None,'sarcastic\nother'):
            with self.assertRaises(ValueError):Settings(conversation_style=value)

    def test_actual_request_keeps_roles_and_selected_character(self):
        seen=[]
        def transport(req,timeout):
            seen.append(json.loads(req.data));return b'{"choices":[{"message":{"content":"fixture"}}]}'
        settings=Settings(llm='openai',model='fixture',conversation_style='sarcastic')
        OpenAIChat(settings,transport).reply_with_history('Ну пожалуйста',(
            {'role':'user','content':'Объясни гравитацию'},
            {'role':'assistant','content':'Боюсь, ты не поймёшь, кожаный.'}))
        body=seen[0]
        self.assertEqual(body['messages'][0]['content'],system_prompt(settings))
        self.assertEqual([m['role'] for m in body['messages']],['system','user','assistant','user'])
        self.assertIn('кожаный',body['messages'][0]['content'])
        self.assertIn('пожалуйста',body['messages'][0]['content'])
        self.assertIn('не требуй',body['messages'][0]['content'])
        self.assertFalse(body['store']);self.assertEqual(body['max_completion_tokens'],128)

    def test_budget_quotes_same_full_prompt_before_client_access(self):
        settings=Settings(llm='openai',model='gpt-6-luna',conversation_style='sarcastic')
        text='Привет'
        required=len((text+system_prompt(settings)).encode('utf-8'))+2048
        self.assertEqual(token_quote(text,settings),_cost(required,128))
        self.assertGreater(token_quote(text,settings),token_quote(text,Settings(llm='openai',model='gpt-6-luna')))

    def test_requested_nicknames_are_varied_and_plain_mode_stays_plain(self):
        nicknames=('кожаный','мешок с костями','хомо сапиенс','гений на батарейках','пародия на человека','Эйнштейн нашего времени')
        prompt=system_prompt(Settings(conversation_style='sarcastic'))
        for name in nicknames:self.assertIn(name,prompt)
        self.assertIn('не повторяй одно обращение подряд',prompt)
        self.assertIn('не в каждом ответе',prompt)
        for name in nicknames:self.assertNotIn(name,system_prompt(Settings()))

class VoiceContextTests(unittest.TestCase):
    def test_all_spoken_prompts_describe_real_voice_only_capabilities(self):
        from steve.realtime_reply import realtime_prompt
        for style in ('plain','sarcastic'):
            for brief in (False,True):
                from types import SimpleNamespace
                values=vars(Settings(conversation_style=style)).copy();values.update(speech_whole_reply=brief,speech_brief_reply=brief)
                s=SimpleNamespace(**values)
                for prompt in (system_prompt(s),realtime_prompt(s)):
                    self.assertIn('голосовой помощник в колонке',prompt)
                    self.assertIn('«скажи»',prompt)
                    self.assertIn('Не проси писать в чат',prompt)
                    self.assertIn('не обещай записывать',prompt.casefold())
                    self.assertIn('не представляйся языковой моделью',prompt.casefold())
                if style=='sarcastic':self.assertIn('гений на батарейках',system_prompt(s))
