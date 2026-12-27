from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import hashlib,json,tempfile,unittest
from steve.core import Audio
from steve.providers import ProviderError
from steve.vosk_stt import VoskSTT
from steve.config import Settings

class Fn:
 def __init__(self,call):self.call=call
 def __call__(self,*args):return self.call(*args)

class VoskTests(unittest.TestCase):
 def assets(self,d):
  root=Path(d);model=root/'model';model.mkdir();(model/'weights').write_bytes(b'fixture-model');library=root/'native';library.write_bytes(b'fixture-library')
  record={'library_sha256':hashlib.sha256(library.read_bytes()).hexdigest(),'model_files':[{'name':'weights','bytes':13,'sha256':hashlib.sha256((model/'weights').read_bytes()).hexdigest()}]};manifest=root/'manifest.json';manifest.write_text(json.dumps(record));return model,library,manifest,hashlib.sha256(manifest.read_bytes()).hexdigest()
 def fake(self,segments=None,final=b'{"text":"hello"}',status=0):
  calls=[];segments=iter(segments or [0]*20)
  funcs={'vosk_set_log_level':lambda n:None,'vosk_model_new':lambda p:1,'vosk_model_free':lambda p:calls.append('model_free'),'vosk_recognizer_new':lambda m,r:2,'vosk_recognizer_free':lambda p:calls.append('recognizer_free'),'vosk_recognizer_accept_waveform':lambda p,b,n:next(segments,status),'vosk_recognizer_result':lambda p:b'{"text":"first"}','vosk_recognizer_final_result':lambda p:final}
  return SimpleNamespace(**{k:Fn(v) for k,v in funcs.items()}),calls
 def test_segment_results_are_collected_and_native_handles_released(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,calls=self.fake([1,0])
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets)
   self.assertEqual(stt.transcribe(Audio(bytes(16000))),'first hello');self.assertEqual(calls,['recognizer_free']);stt.close();stt.close();self.assertEqual(calls,['recognizer_free','model_free'])
 def test_tampered_model_or_manifest_never_loads_native_code(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);(assets[0]/'weights').write_bytes(b'changed')
   with patch('steve.vosk_stt.ctypes.CDLL',side_effect=AssertionError('must not load')):
    with self.assertRaises(ProviderError):VoskSTT(*assets)
    with self.assertRaises(ProviderError):VoskSTT(*assets[:3],'0'*64)
 def test_invalid_results_and_native_errors_are_sanitized_and_freed(self):
  for final,status in [(b'private invalid JSON',0),(b'{"text":42}',0),(b'{"text":"ok"}',-1)]:
   with self.subTest(final=final,status=status),tempfile.TemporaryDirectory() as d:
    assets=self.assets(d);lib,calls=self.fake(final=final,status=status,segments=[status])
    with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets)
    with self.assertRaises(ProviderError) as e:stt.transcribe(Audio(bytes(8000)))
    self.assertNotIn('private',str(e.exception));self.assertIn('recognizer_free',calls);stt.close()
 def test_same_model_uses_fresh_recognizer_and_busy_calls_fail(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,calls=self.fake()
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets)
   stt.transcribe(Audio(bytes(8000)));stt.transcribe(Audio(bytes(8000)));self.assertEqual(calls.count('recognizer_free'),2)
   stt._lock.acquire()
   try:
    with self.assertRaises(ProviderError):stt.transcribe(Audio(bytes(8000)))
   finally:stt._lock.release()
   stt.close()
 def test_settings_default_mock_and_vosk_profile_is_explicit(self):
  self.assertEqual(Settings().stt,'mock');self.assertEqual(Settings(stt='vosk',vosk_model='model',vosk_library='lib',vosk_manifest='manifest',vosk_manifest_sha256='0'*64).stt,'vosk')
 def test_large_assets_are_hashed_without_whole_file_allocations(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,_=self.fake();original=Path.read_bytes
   def bounded(path):
    if path in (assets[1],assets[0]/'weights'):raise AssertionError('unbounded_asset_read')
    return original(path)
   with patch.object(Path,'read_bytes',bounded),patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):
    stt=VoskSTT(*assets);stt.close()
 def test_model_cache_hint_runs_only_after_successful_load_and_is_optional(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,_=self.fake();order=[]
   lib.vosk_model_new=Fn(lambda p:order.append('loaded') or 1)
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib),patch('os.posix_fadvise',side_effect=lambda *a:order.append('hint'),create=True),patch('os.POSIX_FADV_DONTNEED',4,create=True):
    stt=VoskSTT(*assets);stt.close()
   self.assertEqual(order,['loaded','hint'])
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib),patch('os.posix_fadvise',side_effect=OSError('unsupported'),create=True),patch('os.POSIX_FADV_DONTNEED',4,create=True):
    stt=VoskSTT(*assets);stt.close()

 def test_opt_in_reuse_reset_keeps_one_handle_and_close_frees_it_first(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,calls=self.fake();created=[]
   lib.vosk_recognizer_new=Fn(lambda m,r:created.append(1) or 2)
   lib.vosk_recognizer_reset=Fn(lambda p:calls.append('reset'))
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets,reuse_recognizer=True)
   self.assertEqual(stt.transcribe(Audio(bytes(8000))),'hello')
   self.assertEqual(stt.transcribe(Audio(bytes(8000))),'hello')
   self.assertEqual(created,[1]);self.assertEqual(calls,['reset','reset','reset','reset'])
   stt.close();self.assertEqual(calls[-2:],['recognizer_free','model_free'])

 def test_reused_error_handle_is_discarded_and_next_clip_starts_clean(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,calls=self.fake(final=b'private invalid JSON');created=[]
   lib.vosk_recognizer_new=Fn(lambda m,r:created.append(1) or len(created)+1)
   lib.vosk_recognizer_reset=Fn(lambda p:calls.append('reset'))
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets,reuse_recognizer=True)
   with self.assertRaises(ProviderError):stt.transcribe(Audio(bytes(8000)))
   self.assertIn('recognizer_free',calls)
   lib.vosk_recognizer_final_result=Fn(lambda p:b'{"text":"new clip only"}')
   self.assertEqual(stt.transcribe(Audio(bytes(8000))),'new clip only');self.assertEqual(len(created),2)
   stt.close()

 def test_reuse_setting_is_boolean_and_default_has_no_reset_requirement(self):
  self.assertFalse(Settings().vosk_reuse_recognizer)
  for value in (1,'true',None):
   with self.assertRaises(ValueError):Settings(vosk_reuse_recognizer=value)

 def test_reuse_reset_failures_discard_handle_and_release_lock(self):
  for failure_at in (1,2):
   with tempfile.TemporaryDirectory() as d:
    assets=self.assets(d);lib,calls=self.fake();resets=[]
    def reset(handle):
     resets.append(handle)
     if len(resets)==failure_at:raise RuntimeError('private native state')
    lib.vosk_recognizer_reset=Fn(reset)
    with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets,reuse_recognizer=True)
    with self.assertRaises(ProviderError) as caught:stt.transcribe(Audio(bytes(8000)))
    self.assertNotIn('private',str(caught.exception));self.assertEqual(calls,['recognizer_free'])
    self.assertFalse(stt._lock.locked());self.assertIsNone(stt._recognizer)
    lib.vosk_recognizer_reset=Fn(lambda p:None)
    self.assertEqual(stt.transcribe(Audio(bytes(8000))),'hello');stt.close()

 def test_stateful_reused_native_result_cannot_leak_previous_clip(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,calls=self.fake();words=[];clips=iter(('first','second'))
   lib.vosk_recognizer_reset=Fn(lambda p:words.clear())
   lib.vosk_recognizer_accept_waveform=Fn(lambda *a:words.append(next(clips)) or 0)
   lib.vosk_recognizer_final_result=Fn(lambda p:json.dumps({'text':' '.join(words)}).encode())
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets,reuse_recognizer=True)
   self.assertEqual(stt.transcribe(Audio(bytes(8000))),'first')
   self.assertEqual(stt.transcribe(Audio(bytes(8000))),'second');self.assertEqual(words,[]);stt.close()

 def test_optional_heap_release_runs_after_model_and_clip_cleanup_not_while_native_is_active(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,calls=self.fake();lib.vosk_recognizer_reset=Fn(lambda p:calls.append('reset'))
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib),patch('steve.vosk_stt._heap_releaser',return_value=lambda:calls.append('trim')):
    # Isolate heap cleanup; pressure-triggered disposal has separate coverage.
    stt=VoskSTT(*assets,reuse_recognizer=True,release_heap=True,recognizer_memory_ceiling=0)
   self.assertEqual(calls,['trim']);stt.transcribe(Audio(bytes(8000)))
   self.assertEqual(calls,['trim','reset','reset','trim']);stt.close()
   self.assertEqual(calls[-3:],['recognizer_free','model_free','trim'])

 def test_heap_release_default_off_and_error_cleanup_are_safe(self):
  with tempfile.TemporaryDirectory() as d:
   assets=self.assets(d);lib,calls=self.fake(final=b'bad json')
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib),patch('steve.vosk_stt._heap_releaser',return_value=lambda:calls.append('trim')) as make:
    stt=VoskSTT(*assets);make.assert_not_called();stt.close()
    calls.clear();stt=VoskSTT(*assets,release_heap=True)
   with self.assertRaises(ProviderError):stt.transcribe(Audio(bytes(8000)))
   self.assertEqual(calls,['trim','recognizer_free','trim']);self.assertFalse(stt._lock.locked());stt.close()

 def test_heap_release_unsupported_platform_is_noop_and_setting_requires_boolean(self):
  from steve.vosk_stt import _heap_releaser
  with patch('steve.vosk_stt.ctypes.CDLL',side_effect=OSError('unavailable')):
   self.assertIsNone(_heap_releaser())
  self.assertFalse(Settings().vosk_release_heap)
  for v in (None,1,'true'):
   with self.assertRaises(ValueError):Settings(vosk_release_heap=v)

 def test_linux_heap_symbol_signature_and_missing_symbol_fallback(self):
  import ctypes
  from steve.vosk_stt import _heap_releaser
  calls=[];trim=Fn(lambda pad:calls.append(pad) or 0)
  with patch('steve.vosk_stt.sys.platform','linux'),patch('steve.vosk_stt.ctypes.CDLL',return_value=SimpleNamespace(malloc_trim=trim)):
   release=_heap_releaser();self.assertTrue(callable(release));release()
  self.assertEqual(calls,[0]);self.assertEqual(trim.argtypes,[ctypes.c_size_t]);self.assertIs(trim.restype,ctypes.c_int)
  for error in (SimpleNamespace(),OSError('unavailable')):
   with patch('steve.vosk_stt.sys.platform','linux'),patch('steve.vosk_stt.ctypes.CDLL',**({'side_effect':error} if isinstance(error,Exception) else {'return_value':error})):
    self.assertIsNone(_heap_releaser())
