"""Opt-in text-to-audio path: real budgets, no network or private assets."""
import json,tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace
from steve.budget import BudgetLedger,Limits,BudgetDenied
from steve.core import Audio
from steve.providers import ProviderError
from steve.realtime_reply import BudgetedRealtime,realtime_quote,realtime_charge

class FakeConnection:
 def __init__(self):self.calls=[];self.closed=False;self.answer=('Полный ответ.',bytes(960),{'input_tokens':100,'output_tokens':30})
 def reply(self,items,guard):
  self.calls.append(items)
  if not guard():raise ProviderError('cancelled')
  return self.answer
 def close(self):self.closed=True

class RealtimeReplyTests(unittest.TestCase):
 def settings(self):return SimpleNamespace(realtime_reply=True,allow_remote=True,region_supported=True,base_url='https://api.openai.com/v1',assistant_name='Саймон',conversation_style='sarcastic',home_city='Москва',time_zone='Europe/Moscow')
 def build(self,d,connection=None,limits=None):
  p=Path(d);key=p/'key';key.write_text('fixture-key');ledger=BudgetLedger(p/'ledger',limits or Limits(2000000,3000000,500,10));con=connection or FakeConnection();events=[]
  def connect(key,prompt,guard):events.append((key,prompt));self.assertTrue(guard());return con
  return BudgetedRealtime(ledger,key,self.settings(),connect=connect,convert=lambda raw:Audio(raw)),ledger,con,events
 def test_one_complete_audio_reply_quotes_before_connection_and_preserves_roles(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d)
   history=({'role':'user','content':'Сколько будет три плюс пять?'},{'role':'assistant','content':'Восемь.'})
   reply,audio=client.reply_with_history('А если добавить два?',history,lambda:True)
   self.assertEqual(reply,'Полный ответ.');self.assertEqual(audio.pcm,bytes(960));self.assertEqual(con.calls[0][-1],{'role':'user','content':'А если добавить два?'})
   self.assertEqual(con.calls[0][:-1],history);self.assertIn('гений на батарейках',events[0][1]);self.assertIn('12 слов',events[0][1])
   self.assertEqual(ledger.snapshot()['day_requests'],1);self.assertEqual(ledger.snapshot()['day_micro_usd'],660)
   self.assertGreater(client.last_reserved_micro,660)
 def test_limit_denial_precedes_key_read_and_connection(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d,limits=Limits(1,1,10,10));client.keyfile.unlink()
   with self.assertRaises(BudgetDenied):client.reply_with_history('Вопрос',(),lambda:True)
   self.assertEqual(events,[]);self.assertEqual(con.calls,[])
 def test_pre_cancel_never_reads_key_or_reserves(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d);client.keyfile.unlink()
   with self.assertRaises(ProviderError):client.reply_with_history('Вопрос',(),lambda:False)
   self.assertEqual(ledger.snapshot()['day_requests'],0);self.assertEqual(events,[])
 def test_failure_retains_quote_and_never_replays_request(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d)
   def fail(*args):con.calls.append(args);raise RuntimeError('private provider detail')
   con.reply=fail
   with self.assertRaisesRegex(ProviderError,'^realtime_reply_unavailable$'):client.reply_with_history('Вопрос',(),lambda:True)
   self.assertEqual(len(con.calls),1);self.assertTrue(con.closed);self.assertEqual(ledger.snapshot()['day_micro_usd'],client.last_reserved_micro)
 def test_missing_usage_keeps_quote_but_full_answer_is_not_truncated(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d);con.answer=('Целый ответ.',bytes(1600),{})
   self.assertEqual(client.reply_with_history('Вопрос',(),lambda:True)[0],'Целый ответ.')
   self.assertEqual(ledger.snapshot()['day_micro_usd'],client.last_reserved_micro)
 def test_prewarm_does_not_generate_and_connection_is_reused(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d);thread=client.prewarm(lambda:True);thread.join(2)
   self.assertFalse(thread.is_alive());self.assertEqual(con.calls,[]);self.assertEqual(ledger.snapshot()['day_micro_usd'],0)
   client.reply_with_history('Вопрос',(),lambda:True);self.assertEqual(len(events),1);self.assertEqual(len(con.calls),1)
 def test_cancel_during_prewarm_rejects_late_connection(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d);entered=threading.Event();release=threading.Event()
   def connect(*args):entered.set();release.wait(2);return con
   client.connect=connect;t=client.prewarm(lambda:True);self.assertTrue(entered.wait(1));client.invalidate();release.set();t.join(2)
   self.assertTrue(con.closed);self.assertEqual(con.calls,[]);self.assertEqual(ledger.snapshot()['day_micro_usd'],0)
 def test_inflight_invalidation_never_returns_late_audio(self):
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d);entered=threading.Event();release=threading.Event();result=[]
   def reply(*args):entered.set();release.wait(2);return con.answer
   con.reply=reply
   def work():
    try:client.reply_with_history('Вопрос',(),lambda:True);result.append('unexpected')
    except ProviderError:result.append('cancelled')
   t=threading.Thread(target=work);t.start();self.assertTrue(entered.wait(1));client.invalidate();release.set();t.join(2)
   self.assertEqual(result,['cancelled']);self.assertTrue(con.closed);self.assertEqual(ledger.snapshot()['day_micro_usd'],client.last_reserved_micro)
 def test_audio_and_history_are_bounded_before_playback(self):
  for answer in (('x',b'',{}),('x',bytes(720002),{}),('',bytes(320),{})):
   with self.subTest(length=len(answer[1])),tempfile.TemporaryDirectory() as d:
    client,ledger,con,events=self.build(d);con.answer=answer
    with self.assertRaises(ProviderError):client.reply_with_history('Вопрос',(),lambda:True)
  with tempfile.TemporaryDirectory() as d:
   client,ledger,con,events=self.build(d)
   with self.assertRaises(ValueError):client.reply_with_history('Вопрос',({'role':'system','content':'bad'},),lambda:True)
   self.assertEqual(ledger.snapshot()['day_requests'],0)
 def test_opt_in_and_region_are_explicit(self):
  for field,value in (('realtime_reply',False),('allow_remote',False),('region_supported',False),('base_url','https://elsewhere.example/v1')):
   with self.subTest(field=field),tempfile.TemporaryDirectory() as d:
    s=self.settings();setattr(s,field,value)
    with self.assertRaises(ValueError):BudgetedRealtime(None,Path(d)/'key',s,connect=lambda *a:None,convert=lambda x:x)
 def test_quote_is_utf8_history_and_worst_output_bound(self):
  s=self.settings();quote=realtime_quote('Ж'*100,({'role':'user','content':'История'},{'role':'assistant','content':'Ответ'}),s)
  self.assertGreater(quote,384*20);self.assertEqual(realtime_charge({'input_tokens':100,'output_tokens':30}),660)
  self.assertIsNone(realtime_charge({}));self.assertIsNone(realtime_charge({'input_tokens':True,'output_tokens':30}))
