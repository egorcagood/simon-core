import json,tempfile,unittest
from pathlib import Path
from steve.providers import OpenAIChat,ProviderError
from steve.config import Settings
from steve.budget import BudgetedLLM,BudgetLedger,BudgetDenied,token_quote

class HistoryRoleTests(unittest.TestCase):
 def history(self):return ({'role':'user','content':'сколько будет три плюс пять'},{'role':'assistant','content':'Восемь'})
 def test_actual_provider_emits_separate_roles_without_storing(self):
  seen=[]
  def send(req,timeout):seen.append(json.loads(req.data));return b'{"choices":[{"message":{"content":"10"}}]}'
  c=OpenAIChat(Settings(llm='openai',model='fixture'),send)
  self.assertEqual(c.reply_with_history('а если прибавить два',self.history()),'10')
  self.assertEqual([m['role'] for m in seen[0]['messages']],['system','user','assistant','user']);self.assertEqual(seen[0]['messages'][2]['content'],'Восемь');self.assertFalse(seen[0]['store'])
 def test_bad_role_order_oversized_or_mutable_history_never_sends(self):
  for h in [[*self.history()],({'role':'system','content':'x'},),tuple(reversed(self.history())),self.history()*3,({'role':'user','content':'x'*2500},{'role':'assistant','content':'y'*2500})]:
   c=OpenAIChat(Settings(llm='openai',model='fixture'),lambda *_:self.fail('transport'))
   with self.assertRaises(ProviderError):c.reply_with_history('вопрос',h)
 def test_budget_reserves_all_history_before_factory(self):
  with tempfile.TemporaryDirectory() as d:
   ledger=BudgetLedger(Path(d)/'budget');settings=Settings(llm='openai',model='gpt-6-luna');seen=[];history=self.history();text='а если прибавить два'
   class Client:
    last_usage={}
    def reply_with_history(self,t,h):seen.append((t,h));return 'Десять'
   c=Client();c.settings=settings
   def factory():
    self.assertEqual(ledger.snapshot()['day_micro_usd'],token_quote(text+''.join(m['content'] for m in history),settings));return c
   llm=BudgetedLLM(ledger,factory,settings)
   self.assertEqual(llm.reply_with_history(text,history),'Десять');self.assertEqual(seen,[(text,history)])
   before=ledger.snapshot();llm.factory=lambda:self.fail('key access')
   with self.assertRaises(BudgetDenied):llm.reply_with_history(text,({'role':'system','content':'x'},))
   self.assertEqual(ledger.snapshot(),before)
 def test_real_session_budget_and_provider_preserve_role_context(self):
  from steve.stream import SpeechSession
  from steve.core import Audio
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as d:
   ledger=BudgetLedger(Path(d)/'budget');settings=Settings(llm='openai',model='gpt-6-luna');seen=[];answers=iter(['Восемь','Десять']);texts=iter(['Саймон сколько будет три плюс пять','а если прибавить два'])
   class STT:
    local_only=True
    def transcribe(self,a):return next(texts)
   class TTS:
    def synthesize(self,t):return Audio(bytes(320))
   def send(req,timeout):seen.append(json.loads(req.data));return json.dumps({'choices':[{'message':{'content':next(answers)}}],'usage':{'prompt_tokens':10,'completion_tokens':3}}).encode()
   def build():return BudgetedLLM(ledger,lambda:OpenAIChat(settings,send),settings)
   s=SpeechSession(STT(),build,TTS(),lambda a:None,followup_seconds=8,post_reply_followup=True);s.prompt_question=s.acknowledge_prompt;s.set_muted(False)
   with patch('steve.stream.time.monotonic',return_value=10):self.assertEqual(s.process(Audio(bytes(320))),'ok')
   with patch('steve.stream.time.monotonic',return_value=11):self.assertEqual(s.process(Audio(bytes(320))),'ok')
   self.assertEqual([m['role'] for m in seen[-1]['messages']],['system','user','assistant','user']);self.assertEqual(seen[-1]['messages'][2]['content'],'Восемь');self.assertEqual(s.last_wake_diagnostic['context_pairs'],1)
