import unittest
from types import SimpleNamespace
from steve.core import Audio

class FirstSentenceTests(unittest.TestCase):
 def split(self,chunks):
  from steve.first_sentence import ReplySegments
  s=ReplySegments(iter(chunks));parts=list(s);return s,parts
 def test_first_complete_sentence_before_model_eof_no_duplication(self):
  from steve.first_sentence import ReplySegments
  events=[]
  def model():
   yield 'Первая полезная фраза. ';events.append('rest');yield 'Остальное позже.'
  s=ReplySegments(model());it=iter(s);self.assertEqual(next(it),'Первая полезная фраза.');self.assertEqual(events,[])
  self.assertEqual(list(it),['Остальное позже.']);self.assertEqual(s.text,'Первая полезная фраза. Остальное позже.')
 def test_decimal_abbreviation_short_filler_and_single_answer(self):
  for text in ('Цена 3.14 руб. за штуку. Остальное отдельно.','Да. Это действительно полезный ответ. Остальное отдельно.','Восемь.'):
   s,parts=self.split([text[i:i+1] for i in range(len(text))]);self.assertLessEqual(len(parts),2)
   self.assertEqual(' '.join(parts),text)
  _,parts=self.split(['Цена 3.14 руб. за штуку. Остальное отдельно.'])
  self.assertEqual(parts[0],'Цена 3.14 руб. за штуку.')
 def test_overlap_emits_audio_before_generation_finishes_and_closes_on_failure(self):
  from steve.first_sentence import run_first_sentence
  clock=[0.];events=[];closed=[]
  class LLM:
   def iter_reply_with_history(self,*args):
    try:
     clock[0]=.4;yield 'Первая полезная фраза. '
     events.append('model_eof');clock[0]=max(clock[0],2.);yield 'Остальное позже.'
    finally:closed.append(True)
  class TTS:
   def iter_synthesize_parts(self,text):clock[0]+=.2;yield Audio(bytes(32000))
  def play(a):events.append(('play',clock[0]))
  metrics={};diag={}
  reply,duration=run_first_sentence(LLM(),TTS(),play,'вопрос',(),lambda:True,metrics,diag,0.,clock=lambda:clock[0])
  self.assertEqual(events[0][0],'play');self.assertAlmostEqual(events[0][1],.6);self.assertIn('model_eof',events);self.assertTrue(closed)
  self.assertEqual(reply,'Первая полезная фраза. Остальное позже.');self.assertEqual(duration,2.)
  self.assertEqual(diag['tts_segments'],2);self.assertEqual(diag['first_audio_ready_ms'],600)
 def test_cancel_and_oversize_never_keep_complete_reply_or_emit_later_audio(self):
  from steve.first_sentence import run_first_sentence
  from steve.providers import ProviderError
  state=[True];closed=[];played=[]
  class LLM:
   def iter_reply_with_history(self,*args):
    try:
     yield 'Первая полезная фраза. ';yield 'Ещё.'
    finally:closed.append(True)
  class TTS:
   def iter_synthesize_parts(self,text):yield Audio(bytes(320))
  def play(a):played.append(a);state[0]=False
  with self.assertRaises(ProviderError):run_first_sentence(LLM(),TTS(),play,'q',(),lambda:state[0],{}, {},0.,clock=lambda:0.)
  self.assertEqual(len(played),1);self.assertTrue(closed)
  with self.assertRaises(ValueError):self.split(['x'*601])

 def test_real_session_optin_preserves_history_and_routes_stop_before_client(self):
  import tempfile
  from pathlib import Path
  from steve.config import Settings
  from steve.budget import BudgetedLLM,BudgetLedger
  from steve.stream import SpeechSession
  settings=Settings(llm='openai',model='gpt-6-luna',speech_streaming=True,first_sentence_pipeline=True)
  events=[];seen=[];texts=iter(['Саймон вопрос','ещё вопрос','стоп','как дела'])
  class STT:
   local_only=True
   def transcribe(self,a):return next(texts)
  class Client:
   last_usage={}
   def __init__(self):self.settings=settings
   def reply(self,*args):raise AssertionError('stream required')
   def reply_with_history(self,*args):raise AssertionError('stream required')
   def iter_reply_with_history(self,text,history):
    seen.append(history);yield 'Первый полезный ответ. '
    events.append('model_end');yield 'Остальные подробности.'
    self.last_usage={'prompt_tokens':10,'completion_tokens':5}
  class TTS:
   def __init__(self):self.settings=settings
   def iter_synthesize_parts(self,text):events.append('tts');yield Audio(bytes(32000))
  with tempfile.TemporaryDirectory() as d:
   ledger=BudgetLedger(Path(d)/'ledger')
   session=SpeechSession(STT(),lambda:BudgetedLLM(ledger,Client,settings),TTS(),lambda a:events.append('play'),followup_seconds=8,post_reply_followup=True,require_name=True)
   session.prompt_question=session.acknowledge_prompt;session.set_muted(False)
   self.assertEqual(session.process(Audio(bytes(320))),'ok');self.assertLess(events.index('play'),events.index('model_end'))
   self.assertEqual(session.process(Audio(bytes(320))),'ok');self.assertEqual([m['role'] for m in seen[1]],['user','assistant'])
   calls=len(seen);self.assertEqual(session.process(Audio(bytes(320))),'stopped');self.assertEqual(session.process(Audio(bytes(320))),'no_wake');self.assertEqual(len(seen),calls)
   self.assertEqual(ledger.snapshot()['day_requests'],2)
 def test_partial_failure_keeps_charge_closes_audio_and_model_without_history(self):
  import tempfile,json
  from pathlib import Path
  from steve.config import Settings
  from steve.budget import BudgetedLLM,BudgetLedger,token_quote
  from steve.providers import OpenAIChat
  from steve.cloud_speech import BudgetedSpeech
  from steve.stream import SpeechSession
  from datetime import datetime,timezone
  s=Settings(llm='openai',model='gpt-6-luna',base_url='https://api.openai.com/v1',allow_remote=True,region_supported=True,speech_streaming=True,first_sentence_pipeline=True)
  closed=[];played=[]
  def model_transport(*args):
   try:
    doc={'choices':[{'index':0,'delta':{'content':'Первый полезный ответ. '},'finish_reason':None}]}
    yield b'data: '+json.dumps(doc).encode()+b'\n\n'
    raise OSError('private upstream details')
   finally:closed.append('model')
  def voice_transport(*args):
   try:yield bytes(32000)
   finally:closed.append('tts')
  class STT:
   local_only=True
   def transcribe(self,a):return 'Саймон вопрос'
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);key=p/'key';key.write_text('test-fixture-key');ledger=BudgetLedger(p/'ledger')
   tts=BudgetedSpeech(ledger,key,s,stream_transport=voice_transport,stream_convert=lambda src:src,clock=lambda:datetime(2026,10,29,tzinfo=timezone.utc))
   session=SpeechSession(STT(),lambda:BudgetedLLM(ledger,lambda:OpenAIChat(s,stream_transport=model_transport),s),tts,played.append,followup_seconds=8,post_reply_followup=True,require_name=True)
   session.prompt_question=session.acknowledge_prompt;session.set_muted(False)
   from unittest.mock import patch
   with patch.dict('os.environ',{'STEVE_LLM_API_KEY':'test-fixture-key'}):
    self.assertEqual(session.process(Audio(bytes(320))),'error')
   self.assertEqual(len(played),1);self.assertEqual(session._dialogue,[])
   self.assertEqual(set(closed),{'model','tts'});self.assertEqual(ledger.snapshot()['day_requests'],2)
   self.assertGreaterEqual(ledger.snapshot()['day_micro_usd'],token_quote('вопрос',s))
 def test_budgeted_two_segments_mute_cancellation_and_global_audio_bound(self):
  import tempfile
  from pathlib import Path
  from steve.config import Settings
  from steve.budget import BudgetLedger
  from steve.cloud_speech import BudgetedSpeech
  from steve.first_sentence import run_first_sentence
  from steve.providers import ProviderError
  from datetime import datetime,timezone
  class Model:
   def iter_reply_with_history(self,*args):yield 'Первый полезный ответ. ';yield 'Остальные подробности.'
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);key=p/'key';key.write_text('fixture');s=Settings(base_url='https://api.openai.com/v1',allow_remote=True,region_supported=True,speech_streaming=True)
   for mode in ('normal','muted','overlong'):
    active=[True];plays=[];closed=[];ledger=BudgetLedger(p/('ledger-'+mode))
    def transport(*args):
     try:
      for _ in range(20 if mode=='overlong' else 1):yield bytes(48000)
     finally:closed.append(True)
    tts=BudgetedSpeech(ledger,key,s,stream_transport=transport,stream_convert=lambda src:src,clock=lambda:datetime(2026,10,29,tzinfo=timezone.utc))
    tts.guard=lambda:active[0]
    def play(a):
     plays.append(a)
     if mode=='muted':active[0]=False
    call=lambda:run_first_sentence(Model(),tts,play,'q',(),lambda:active[0],{}, {},0.,clock=lambda:0.)
    if mode=='normal':
     reply,duration=call();self.assertEqual(duration,3.);self.assertEqual(ledger.snapshot()['day_requests'],2)
    else:
     with self.assertRaises(ProviderError):call()
     self.assertEqual(ledger.snapshot()['day_requests'],1 if mode=='muted' else 2)
    self.assertTrue(closed);self.assertLessEqual(sum(len(a.pcm) for a in plays),30*32000)
 def test_numeric_gap_diagnostic_distinguishes_buffered_audio_from_starvation(self):
  from steve.first_sentence import run_first_sentence
  clock=[0.]
  class Model:
   def iter_reply_with_history(self,*a):yield 'Первая полезная фраза. ';yield 'Вторая фраза.'
  class TTS:
   def iter_synthesize_parts(self,text):
    clock[0]+=2.
    yield Audio(bytes(32000))
  diag={}
  run_first_sentence(Model(),TTS(),lambda a:None,'q',(),lambda:True,{},diag,0.,clock=lambda:clock[0])
  self.assertEqual(diag['tts_segments'],2)
  self.assertEqual(diag['estimated_audio_gap_ms'],1000)
  self.assertEqual(diag['segment2_audio_ready_ms'],4000)

 def test_compact_frames_preserve_full_thirty_seconds_and_original_default_bounds(self):
  from steve.first_sentence import run_first_sentence
  from steve.providers import ProviderError
  class LLM:
   def iter_reply_with_history(self,*a):yield 'Полный полезный ответ.'
  class TTS:
   settings=SimpleNamespace(speech_continuous_frames=True)
   def iter_synthesize_parts(self,text):
    for _ in range(60):yield Audio(bytes(16000))
  played=[];diag={};tts=TTS()
  reply,duration=run_first_sentence(LLM(),tts,played.append,'q',(),lambda:True,{},diag,0.,clock=lambda:0.)
  self.assertEqual(duration,30);self.assertEqual(len(played),60);self.assertEqual(diag['reply_parts'],60)
  self.assertEqual(reply,'Полный полезный ответ.')
  tts.settings.speech_continuous_frames=False
  with self.assertRaises(ProviderError):run_first_sentence(LLM(),tts,lambda a:None,'q',(),lambda:True,{}, {},0.,clock=lambda:0.)
