"""Offline contracts for the opt-in first-frame path; no provider requests."""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tempfile
import unittest

from steve.budget import BudgetLedger
from steve.cloud_speech import BudgetedSpeech
from steve.config import Settings
from steve.core import Audio
from steve.stream import SpeechSession


class StreamingSpeechTests(unittest.TestCase):
    def client(self, root, feed, convert=None, **extra):
        settings=SimpleNamespace(**{**vars(Settings(base_url='https://api.openai.com/v1',allow_remote=True,
            region_supported=True)), 'speech_streaming':True})
        # A trusted injected converter isolates session/ledger tests from native ABI tests.
        (root/'key').write_text('fixture')
        return BudgetedSpeech(BudgetLedger(root/'ledger'),root/'key',settings,
            clock=lambda:datetime(2026,10,29,tzinfo=timezone.utc),
            stream_transport=feed,stream_convert=convert or (lambda source:source),**extra)

    def session(self,tts,play):
        stt=SimpleNamespace(local_only=True,transcribe=lambda a:'Саймон, вопрос')
        llm=SimpleNamespace(reply=lambda text:'Полный ответ')
        session=SpeechSession(stt,lambda:llm,tts,play,followup_seconds=8,post_reply_followup=True)
        session.set_muted(False)
        return session

    def test_first_frame_plays_before_eof_one_request_and_reservation(self):
        with tempfile.TemporaryDirectory() as directory:
            calls=[];played=[];closed=[]
            def feed(*args):
                calls.append(1)
                try:
                    yield bytes(32000)
                    self.assertEqual(len(played),1,'must play before requesting remaining audio')
                    yield bytes(160000)
                finally:closed.append(1)
            client=self.client(Path(directory),feed)
            session=self.session(client,lambda audio:played.append(audio))
            self.assertEqual(session.process(Audio(bytes(320))),'ok')
            self.assertEqual([len(a.pcm) for a in played],[32000,160000])
            self.assertEqual((calls,closed),([1],[1]))
            self.assertEqual(client.ledger.snapshot()['day_requests'],1)
            self.assertEqual(len(session._dialogue),1)

    def test_cancel_closes_feed_keeps_charge_and_does_not_store_dialogue(self):
        with tempfile.TemporaryDirectory() as directory:
            closed=[];reads=[];played=[]
            def feed(*args):
                try:
                    for _ in range(4):reads.append(1);yield bytes(32000)
                finally:closed.append(1)
            client=self.client(Path(directory),feed)
            def play(audio):played.append(audio);session.set_muted(True);session.set_muted(False)
            session=self.session(client,play)
            self.assertEqual(session.process(Audio(bytes(320))),'cancelled')
            self.assertEqual((len(played),len(reads),closed),(1,1,[1]))
            self.assertEqual(session._dialogue,[])
            self.assertGreater(client.ledger.snapshot()['day_micro_usd'],0)

    def test_partial_failure_retains_charge_and_discards_context(self):
        with tempfile.TemporaryDirectory() as directory:
            def feed(*args):
                yield bytes(32000)
                raise RuntimeError('private provider body')
            client=self.client(Path(directory),feed);played=[]
            session=self.session(client,played.append)
            self.assertEqual(session.process(Audio(bytes(320))),'error')
            self.assertEqual(len(played),1)
            self.assertEqual(session._dialogue,[])
            self.assertGreater(client.ledger.snapshot()['day_micro_usd'],0)
            self.assertNotIn('private',repr(session.last_wake_diagnostic))

    def test_thirty_seconds_split_into_seven_bounded_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            # Actual raw cap is checked separately; identity converter requires raw chunks <=16K.
            raw=[bytes(16000)]*60
            client=self.client(Path(directory),lambda *a:iter(raw))
            frames=tuple(client.iter_synthesize_parts('Ответ'))
            self.assertEqual([len(a.pcm) for a in frames],[32000]+[160000]*5+[128000])
            self.assertEqual(sum(len(a.pcm) for a in frames),30*32000)

    def test_overflow_and_odd_final_pcm_are_rejected(self):
        for output in ([bytes(16000)]*61,[b'\0']):
            with self.subTest(length=len(output)),tempfile.TemporaryDirectory() as directory:
                client=self.client(Path(directory),lambda *a:iter(output))
                with self.assertRaises(Exception):tuple(client.iter_synthesize_parts('Ответ'))
                self.assertEqual(client.ledger.snapshot()['day_requests'],1)

    def test_guard_before_send_avoids_key_and_reservation(self):
        with tempfile.TemporaryDirectory() as directory:
            client=self.client(Path(directory),lambda *a:self.fail('network'))
            client.guard=lambda:False
            with self.assertRaises(Exception):tuple(client.iter_synthesize_parts('Ответ'))
            self.assertEqual(client.ledger.snapshot()['day_requests'],0)

    def test_deadline_and_cancel_after_read_never_yield_audio(self):
        for mode in ('deadline','cancel'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as directory:
                now=[0.];active=[True];closed=[]
                def feed(*args):
                    try:
                        if mode=='deadline':now[0]=100.
                        else:active[0]=False
                        yield bytes(32000)
                    finally:closed.append(1)
                client=self.client(Path(directory),feed,monotonic=lambda:now[0]);client.guard=lambda:active[0]
                with self.assertRaises(Exception):next(client.iter_synthesize_parts('Ответ'))
                self.assertEqual(closed,[1])

    def test_streaming_disabled_keeps_old_parts_contract(self):
        class TTS:
            settings=SimpleNamespace(speech_streaming=False)
            def iter_synthesize_parts(self,text):raise AssertionError('opt-in required')
            def synthesize_parts(self,text):return (Audio(bytes(320)),)
        played=[];session=self.session(TTS(),played.append)
        self.assertEqual(session.process(Audio(bytes(320))),'ok')
        self.assertEqual(len(played),1)

    def test_compact_optin_starts_at_half_second_and_never_waits_for_five(self):
        with tempfile.TemporaryDirectory() as directory:
            played=[]
            def feed(*args):
                yield bytes(16000)
                self.assertEqual(len(played),1,'first half second must be sent immediately')
                for _ in range(59):yield bytes(16000)
            client=self.client(Path(directory),feed);client.settings.speech_continuous_frames=True
            session=self.session(client,played.append)
            self.assertEqual(session.process(Audio(bytes(320))),'ok')
            self.assertEqual(len(played),31)
            self.assertEqual([len(played[0].pcm),len(played[-1].pcm)],[16000,16000])
            self.assertTrue(all(len(a.pcm)<=32000 for a in played))
            self.assertEqual(sum(len(a.pcm) for a in played),30*32000)
            self.assertEqual(client.ledger.snapshot()['day_requests'],1)
            self.assertEqual(len(session._dialogue),1)

    def test_compact_cancel_stops_before_next_half_second(self):
        with tempfile.TemporaryDirectory() as directory:
            closed=[];reads=[];played=[]
            def feed(*args):
                try:
                    for _ in range(20):reads.append(1);yield bytes(16000)
                finally:closed.append(1)
            client=self.client(Path(directory),feed);client.settings.speech_continuous_frames=True
            def play(audio):played.append(audio);session.set_muted(True);session.set_muted(False)
            session=self.session(client,play)
            self.assertEqual(session.process(Audio(bytes(320))),'cancelled')
            self.assertEqual((len(played),len(reads),closed),(1,1,[1]))
            self.assertEqual(session._dialogue,[])

    def test_compact_setting_is_explicit_and_requires_streaming(self):
        self.assertFalse(Settings().speech_continuous_frames)
        with self.assertRaises(ValueError):Settings(speech_continuous_frames=True)
        self.assertTrue(Settings(speech_streaming=True,speech_continuous_frames=True).speech_continuous_frames)
        for value in (1,'true',None):
            with self.assertRaises(ValueError):Settings(speech_streaming=True,speech_continuous_frames=value)

class StatefulResamplerTests(unittest.TestCase):
    def test_stateful_conversion_matches_oneshot_across_irregular_boundaries(self):
        import hashlib
        import math
        import struct
        from steve.resample import PinnedSoxr
        candidates=[Path('/opt/homebrew/opt/libsoxr/lib/libsoxr.0.dylib'),
                    Path('/usr/lib/x86_64-linux-gnu/libsoxr.so.0')]
        library=next((p.resolve() for p in candidates if p.exists()),None)
        if library is None:self.skipTest('existing libsoxr unavailable; no download')
        native=PinnedSoxr(library,hashlib.sha256(library.read_bytes()).hexdigest())
        raw=b''.join(struct.pack('<h',int(18000*math.sin(i*.11))) for i in range(48001))
        self.assertTrue(callable(getattr(native,'iter_pcm',None)),'streaming ABI is missing')
        chunks=[raw[i:i+638] for i in range(0,len(raw),638)]
        actual=b''.join(native.iter_pcm(iter(chunks)))
        expected=b''.join(a.pcm for a in native(raw))
        self.assertEqual(actual,expected)
        self.assertEqual(len(actual),len(expected))

class StreamingABIContractTests(unittest.TestCase):
    def test_streaming_entry_point_exists(self):
        from steve.resample import PinnedSoxr
        self.assertTrue(callable(getattr(PinnedSoxr,'iter_pcm',None)), 'stateful conversion missing')

class StreamingTransportTests(unittest.TestCase):
    def test_direct_transport_uses_read1_deadline_and_closes_on_cancel(self):
        from steve.cloud_speech import speech_stream_transport
        from urllib.request import Request
        events=[];active=[True]
        class Socket:
            def settimeout(self,value):events.append(('timeout',value))
        class Response:
            status=200
            def read1(self,size):events.append(('read',size));return b'\0\0'
            def close(self):events.append('response_closed')
        class Connection:
            sock=Socket()
            def __init__(self,host,timeout):events.append(('connect',host,timeout))
            def request(self,*args,**kw):events.append('request')
            def getresponse(self):return Response()
            def close(self):events.append('connection_closed')
        req=Request('https://api.openai.com/v1/audio/speech',data=b'{}')
        with patch('steve.cloud_speech.http.client.HTTPSConnection',Connection):
            source=speech_stream_transport(req,10,lambda:active[0],20,lambda:15)
            self.assertEqual(next(source),b'\0\0')
            active[0]=False
            with self.assertRaises(Exception):next(source)
        self.assertEqual(events.count('request'),1)
        self.assertEqual([e for e in events if isinstance(e,tuple) and e[0]=='read'],[('read',16384)])
        self.assertEqual(events[-2:],['response_closed','connection_closed'])
        self.assertTrue(all(e[1]==5 for e in events if isinstance(e,tuple) and e[0]=='timeout'))

    def test_redirect_never_reads_or_follows_and_closes_response(self):
        from steve.cloud_speech import speech_stream_transport
        from urllib.request import Request
        closed=[]
        class Response:
            status=302
            def read1(self,n):raise AssertionError('redirect body')
            def close(self):closed.append('response')
        class Connection:
            sock=SimpleNamespace(settimeout=lambda timeout:None)
            def __init__(self,*args,**kw):pass
            def request(self,*args,**kw):pass
            def getresponse(self):return Response()
            def close(self):closed.append('connection')
        with patch('steve.cloud_speech.http.client.HTTPSConnection',Connection):
            with self.assertRaises(Exception):
                tuple(speech_stream_transport(Request('https://api.openai.com/v1/audio/speech',data=b'{}'),10,
                    lambda:True,20,lambda:15))
        self.assertEqual(closed,['response','connection'])

class StatefulLifecycleTests(unittest.TestCase):
    def converter(self, fail=False):
        import ctypes as C
        from steve.resample import PinnedSoxr
        events=[]
        class Function:
            def __init__(self,function):self.function=function
            def __call__(self,*args):return self.function(*args)
        def create(rate_in,rate_out,channels,error,io,quality,runtime):
            self.assertEqual((rate_in,rate_out,channels),(24000.,16000.,1))
            events.append('create');return 1
        def process(handle,source,count,consumed,output,capacity,produced):
            events.append('process' if source is not None else 'flush')
            if fail:return b'private native error'
            C.cast(consumed,C.POINTER(C.c_size_t))[0]=count
            size=count*2//3
            C.cast(produced,C.POINTER(C.c_size_t))[0]=size
            for i in range(size):output[i]=123
            return None
        native=PinnedSoxr.__new__(PinnedSoxr)
        native.lib=SimpleNamespace(soxr_create=Function(create),soxr_process=Function(process),
            soxr_delete=Function(lambda handle:events.append('delete')))
        return native,events

    def test_stateful_native_handle_flushes_once_and_is_destroyed(self):
        native,events=self.converter()
        result=b''.join(native.iter_pcm(iter([bytes(6)]*3)))
        self.assertEqual(len(result),12)
        self.assertEqual(events,['create','process','process','process','flush','delete'])

    def test_stateful_native_handle_destroyed_on_generator_close_or_native_error(self):
        native,events=self.converter();source=native.iter_pcm(iter([bytes(6)]*3))
        next(source);source.close()
        self.assertEqual(events,['create','process','delete'])
        native,events=self.converter(fail=True)
        with self.assertRaisesRegex(ValueError,'soxr_conversion_failed'):
            tuple(native.iter_pcm(iter([bytes(6)])))
        self.assertEqual(events,['create','process','delete'])

class StreamingConsumerDeadlineTests(unittest.TestCase):
    client=StreamingSpeechTests.client
    def test_thirty_second_reply_survives_consumer_playback_backpressure(self):
        with tempfile.TemporaryDirectory() as directory:
            now=[0.]
            client=self.client(Path(directory),lambda *args:iter([bytes(16000)]*60),monotonic=lambda:now[0])
            client.settings.timeout=20
            frames=[]
            for frame in client.iter_synthesize_parts('Ответ'):
                frames.append(frame)
                # The transport generator is suspended while the consumer plays.
                now[0]+=len(frame.pcm)/32000
            self.assertEqual(sum(len(a.pcm) for a in frames),30*32000)
            self.assertEqual(now[0],30.)
            self.assertEqual(client.ledger.snapshot()['day_requests'],1)

    def test_network_read_stall_uses_configured_timeout_and_closes(self):
        from steve.cloud_speech import speech_stream_transport
        from urllib.request import Request
        timeouts=[];closed=[]
        class Response:
            status=200
            def read1(self,n):raise TimeoutError('private network details')
            def close(self):closed.append('response')
        class Connection:
            sock=SimpleNamespace(settimeout=timeouts.append)
            def __init__(self,host,timeout):timeouts.append(timeout)
            def request(self,*args,**kw):pass
            def getresponse(self):return Response()
            def close(self):closed.append('connection')
        with patch('steve.cloud_speech.http.client.HTTPSConnection',Connection):
            with self.assertRaises(TimeoutError):
                tuple(speech_stream_transport(Request('https://api.openai.com/v1/audio/speech',data=b'{}'),
                    20,lambda:True,53,lambda:0))
        self.assertTrue(timeouts)
        self.assertTrue(all(value==20 for value in timeouts))
        self.assertEqual(closed,['response','connection'])

    def test_session_accepts_thirty_seconds_of_blocking_playback_and_native_tails(self):
        with tempfile.TemporaryDirectory() as directory:
            now=[0.];played=[]
            client=self.client(Path(directory),lambda *args:iter([bytes(16000)]*60),monotonic=lambda:now[0])
            client.settings.timeout=20
            def play(audio):
                played.append(audio)
                now[0]+=len(audio.pcm)/32000+.4
            session=StreamingSpeechTests.session(self,client,play)
            with patch('steve.stream.time.perf_counter',side_effect=lambda:now[0]):
                self.assertEqual(session.process(Audio(bytes(320))),'ok')
            self.assertEqual(len(played),7)
            self.assertAlmostEqual(now[0],32.8)
            self.assertEqual(len(session._dialogue),1)

    def test_absolute_deadline_still_rejects_slow_drip_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            now=[0.];closed=[]
            def feed(*args):
                try:
                    while True:
                        now[0]+=10.
                        yield bytes(3200)
                finally:closed.append(1)
            client=self.client(Path(directory),feed,monotonic=lambda:now[0]);client.settings.timeout=20
            with self.assertRaises(Exception):tuple(client.iter_synthesize_parts('Ответ'))
            self.assertEqual(now[0],60.)
            self.assertEqual(closed,[1])
            self.assertEqual(client.ledger.snapshot()['day_requests'],1)
