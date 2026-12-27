import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from steve.config import Settings
from steve.providers import OpenAIChat,ProviderError
from steve.budget import BudgetLedger,BudgetedLLM,BudgetDenied,token_quote

def wire(*events,done=True):
 out=b''.join(b'data: '+json.dumps(e,ensure_ascii=False).encode()+b'\n\n' for e in events)
 return out+(b'data: [DONE]\n\n' if done else b'')
def event(text=None,finish=None,usage=None):
 if usage is not None:return {'choices':[],'usage':usage}
 return {'choices':[{'index':0,'delta':{} if text is None else {'content':text},'finish_reason':finish}]}

class ChatStreamTests(unittest.TestCase):
 def settings(self):return Settings(llm='openai',model='gpt-6-luna')
 def client(self,raw,seen=None,closed=None):
  def transport(req,*args):
   if seen is not None:seen.append(json.loads(req.data))
   try:
    for i in range(0,len(raw),7):yield raw[i:i+7]
   finally:
    if closed is not None:closed.append(True)
  return OpenAIChat(self.settings(),stream_transport=transport)
 def test_content_before_done_and_usage_only_on_complete_stream(self):
  raw=wire(event('Привет. '),event('Ответ.'),event(finish='stop'),event(usage={'prompt_tokens':10,'completion_tokens':5}))
  seen=[];closed=[];c=self.client(raw,seen,closed);it=c.iter_reply_with_history('вопрос',())
  self.assertEqual(next(it),'Привет. ');self.assertEqual(c.last_usage,{})
  self.assertEqual(''.join(it),'Ответ.');self.assertEqual(c.last_usage,{'prompt_tokens':10,'completion_tokens':5});self.assertTrue(closed)
  self.assertTrue(seen[0]['stream']);self.assertFalse(seen[0]['store']);self.assertTrue(seen[0]['stream_options']['include_usage'])
 def test_missing_done_tool_refusal_invalid_utf8_or_oversize_fail_closed(self):
  for raw in (wire(event('Ответ.'),event(finish='stop'),done=False),b'data: \xff\n\n',b'x'*70000,
              wire({'choices':[{'index':0,'delta':{'tool_calls':[{}]},'finish_reason':None}]}),
              wire({'choices':[{'index':0,'delta':{'refusal':'no'},'finish_reason':None}]})):
   with self.subTest(raw=raw[:30]):
    c=self.client(raw)
    with self.assertRaises(ProviderError):list(c.iter_reply_with_history('вопрос',()))
    self.assertEqual(c.last_usage,{})
 def test_cancel_closes_transport_without_retry_or_usage(self):
  closed=[];seen=[];c=self.client(wire(event('Первое. '),event('Другое.'),event(finish='stop')),seen,closed)
  it=c.iter_reply_with_history('вопрос',());self.assertEqual(next(it),'Первое. ')
  c.cancel_guard=lambda:False
  with self.assertRaises(ProviderError):next(it)
  self.assertEqual(len(seen),1);self.assertTrue(closed);self.assertEqual(c.last_usage,{})
 def test_budget_reserves_before_factory_and_settles_only_complete_usage(self):
  with tempfile.TemporaryDirectory() as d:
   settings=self.settings();ledger=BudgetLedger(Path(d)/'ledger');raw=wire(event('Ответ.'),event(finish='stop'),event(usage={'prompt_tokens':10,'completion_tokens':5}))
   seen=[]
   def factory():
    self.assertEqual(ledger.snapshot()['day_micro_usd'],token_quote('вопрос',settings));seen.append(True);return self.client(raw)
   llm=BudgetedLLM(ledger,factory,settings);it=llm.iter_reply_with_history('вопрос',())
   self.assertEqual(next(it),'Ответ.');self.assertEqual(ledger.snapshot()['day_micro_usd'],token_quote('вопрос',settings));list(it)
   self.assertEqual(ledger.snapshot()['day_requests'],1);self.assertEqual(ledger.snapshot()['day_micro_usd'],4);self.assertEqual(len(seen),1)
 def test_abandoned_stream_retains_quote_and_invalid_history_never_accesses_key(self):
  with tempfile.TemporaryDirectory() as d:
   settings=self.settings();ledger=BudgetLedger(Path(d)/'ledger');llm=BudgetedLLM(ledger,lambda:self.client(wire(event('Ответ.'),event(finish='stop'))),settings)
   it=llm.iter_reply_with_history('вопрос',());next(it);it.close();self.assertEqual(ledger.snapshot()['day_micro_usd'],token_quote('вопрос',settings))
   llm.factory=lambda:self.fail('key access')
   with self.assertRaises(BudgetDenied):list(llm.iter_reply_with_history('вопрос',({'role':'system','content':'bad'},)))
 def test_usage_stream_never_constructs_paid_client(self):
  from steve.usage import UsageAwareLLM
  with tempfile.TemporaryDirectory() as d:
   ledger=BudgetLedger(Path(d)/'ledger');wrapped=BudgetedLLM(ledger,lambda:self.fail('paid client'),self.settings())
   llm=UsageAwareLLM(wrapped);out=''.join(llm.iter_reply_with_history('Бюджет',()))
   self.assertIn('центов',out);self.assertEqual(ledger.snapshot()['day_requests'],0)
 def test_direct_transport_refuses_redirect_and_closes_on_cancel(self):
  from steve.chat_stream import chat_stream_transport
  import urllib.request
  req=urllib.request.Request('https://api.openai.com/v1/chat/completions',data=b'{}')
  for status in (200,302):
   active=[True];closed=[];reads=[]
   class Socket:
    def settimeout(self,n):self.timeout=n
   class Response:
    def read1(self,n):reads.append(n);return b'data: test\n\n'
    def close(self):closed.append('response')
   response=Response();response.status=status
   class Connection:
    sock=Socket()
    def __init__(self,*args,**kw):pass
    def request(self,*args,**kw):pass
    def getresponse(self):return response
    def close(self):closed.append('connection')
   with patch('steve.chat_stream.http.client.HTTPSConnection',Connection):
    gen=chat_stream_transport(req,20,lambda:active[0],50,clock=lambda:0.)
    if status==302:
     with self.assertRaises(ProviderError):next(gen)
     self.assertEqual(reads,[])
    else:
     self.assertEqual(next(gen),b'data: test\n\n');active[0]=False
     with self.assertRaises(ProviderError):next(gen)
     self.assertEqual(reads,[8192])
   self.assertEqual(closed,['response','connection'])
 def test_non_stop_finish_and_wrong_role_do_not_claim_complete_usage(self):
  for raw in (wire(event('Обрезано'),event(finish='length')),wire({'choices':[{'index':0,'delta':{'role':'user','content':'bad'},'finish_reason':None}]})):
   client=self.client(raw)
   with self.assertRaises(ProviderError):list(client.iter_reply_with_history('вопрос',()))
   self.assertEqual(client.last_usage,{})
 def test_invalid_finish_in_same_event_never_exposes_content(self):
  for reason in ('length','content_filter','tool_calls'):
   with self.subTest(reason=reason):
    client=self.client(wire(event('Неверный неполный ответ. ',finish=reason)))
    with self.assertRaises(ProviderError):next(client.iter_reply_with_history('вопрос',()))
    self.assertEqual(client.last_usage,{})
 def test_whitespace_only_answer_is_not_complete(self):
  client=self.client(wire(event('  \n '),event(finish='stop')))
  with self.assertRaises(ProviderError):list(client.iter_reply_with_history('вопрос',()))
  self.assertEqual(client.last_usage,{})
