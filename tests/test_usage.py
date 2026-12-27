import tempfile
import unittest
from pathlib import Path
from steve.budget import BudgetLedger, BudgetedLLM, BudgetDenied
from steve.config import Settings
from steve.usage import UsageAwareLLM, usage_command, usage_text, usage_diagnostic


class UsageTests(unittest.TestCase):
    def test_exact_queries_not_substrings_or_third_party_money(self):
        for text in ('Саймон, сколько потрачено?', 'сколько денег потрачено',
                     'Сайман сколько потрачено на апи', 'какие расходы на апи', 'покажи расходы'):
            self.assertTrue(usage_command(text,'Саймон'),text)
        for text in ('не показывай расходы','почему столько потрачено','сколько я потратил на продукты',
                     'объясни слова сколько потрачено','[сколько потрачено]',None):
            self.assertFalse(usage_command(text,'Саймон'),text)

    def test_budget_route_uses_ledger_before_any_reserve_or_key_access(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=BudgetLedger(Path(d)/'usage');ledger.reserve(65195)
            settings=Settings(llm='openai',model='gpt-6-luna')
            underlying=BudgetedLLM(ledger,lambda:self.fail('API/key access'),settings)
            llm=UsageAwareLLM(underlying)
            before=ledger.snapshot();reply=llm.reply('Саймон сколько потрачено')
            self.assertEqual(ledger.snapshot(),before)
            self.assertIn('6,52',reply);self.assertIn('До этого ответа',reply)
            self.assertIn('учёт Саймона',reply);self.assertLess(len(reply),600)

    def test_report_remains_text_available_at_cap_but_guard_and_history_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=BudgetLedger(Path(d)/'usage');ledger.reserve(100000)
            llm=UsageAwareLLM(BudgetedLLM(ledger,lambda:self.fail('API'),Settings(llm='openai',model='gpt-6-luna')))
            self.assertIn('10',llm.reply('сколько потрачено'))
            with self.assertRaises(BudgetDenied):llm.reply_with_history('сколько потрачено',({'role':'system','content':'bad'},))
            llm.guard=lambda:False
            with self.assertRaises(BudgetDenied):llm.reply('сколько потрачено')

    def test_normal_request_preserves_context_and_guard_on_underlying(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=BudgetLedger(Path(d)/'usage');settings=Settings(llm='openai',model='gpt-6-luna');seen=[]
            class Client:
                last_usage={}
                def reply_with_history(self,text,history):seen.append((text,history));return 'Ответ'
            client=Client();client.settings=settings
            llm=UsageAwareLLM(BudgetedLLM(ledger,lambda:client,settings))
            history=({'role':'user','content':'вопрос'},{'role':'assistant','content':'ответ'})
            self.assertEqual(llm.reply_with_history('другой вопрос',history),'Ответ')
            self.assertEqual(seen,[('другой вопрос',history)])
            self.assertGreater(ledger.snapshot()['day_micro_usd'],0)

    def test_bad_numeric_snapshot_does_not_make_up_a_number(self):
        for snapshot in ({},{'day_micro_usd':-1,'month_micro_usd':0},
                         {'day_micro_usd':True,'month_micro_usd':0}):
            with self.assertRaises(ValueError):usage_text(snapshot,100000,3000000)

    def test_wrapping_preserves_an_existing_cancellation_guard(self):
        with tempfile.TemporaryDirectory() as d:
            wrapped=BudgetedLLM(BudgetLedger(Path(d)/'usage'),lambda:self.fail('API'),Settings())
            wrapped.guard=lambda:False
            with self.assertRaises(BudgetDenied):UsageAwareLLM(wrapped).reply('сколько потрачено')

    def test_short_budget_command_and_numeric_diagnostic_hide_unknown_words(self):
        for command in ('Саймон бюджет','бюджет','расходы','отчёт о расходах',
                        'Саймон сколько мы потратили','сколько денег потратили'):
            self.assertTrue(usage_command(command,'Саймон'))
        d=usage_diagnostic('Саймон приватноеимя бюджет')
        self.assertEqual(d['words'],3);self.assertEqual(d['unknown'],2)
        self.assertNotIn('приватноеимя',str(d));self.assertNotIn('бюджет',str(d))
        self.assertTrue(all(type(code) is int for code in d['codes']))

    def test_real_session_budget_question_bypasses_factory_in_followup_window(self):
        from steve.stream import SpeechSession
        from steve.core import Audio
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            ledger=BudgetLedger(Path(d)/'usage');settings=Settings(llm='openai',model='gpt-6-luna')
            texts=iter(('Саймон','сколько потрачено'));heard=[];diagnostics=[]
            class STT:
                local_only=True
                def transcribe(self,a):return next(texts)
            class TTS:
                def synthesize(self,t):heard.append(t);return Audio(bytes(320))
            def build():return UsageAwareLLM(BudgetedLLM(ledger,lambda:self.fail('no API factory'),settings),diagnostic=diagnostics.append)
            s=SpeechSession(STT(),build,TTS(),lambda a:None,followup_seconds=8,post_reply_followup=True)
            s.prompt_question=s.acknowledge_prompt;s.set_muted(False)
            with patch('steve.stream.time.monotonic',return_value=10):
                self.assertEqual(s.process(Audio(bytes(320))),'listening')
                self.assertEqual(s.process(Audio(bytes(320))),'ok')
            self.assertEqual(ledger.snapshot()['day_requests'],0)
            self.assertIn('учёт Саймона',heard[-1]);self.assertTrue(diagnostics[-1]['matched'])
