"""Opt-in priced speech, sharing the LLM ledger. No automatic retries/fallback.

tts-1 is a temporary adapter (published shutdown 2027-01-06). Its character
tariff permits an input-bound reservation; unbounded audio-token models do not.
We retain the UTF-8-byte upper charge, not an alleged exact provider invoice.
"""
from datetime import datetime,timezone
import json
import http.client
import time
from pathlib import Path
import subprocess
import urllib.request
from .core import Audio
from .providers import ProviderError,NoRedirect

MAX_AUDIO=15*24000*2
MAX_REPLY_AUDIO=30*24000*2


def _speech_transport(req,timeout,limit):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(req,timeout=timeout) as response:
        raw=response.read(limit+1)
    if not raw or len(raw)>limit or len(raw)%2:raise ProviderError('speech_response_limit')
    return raw


def speech_transport(req,timeout):return _speech_transport(req,timeout,MAX_AUDIO)


def speech_parts_transport(req,timeout):return _speech_transport(req,timeout,MAX_REPLY_AUDIO)


def speech_stream_transport(req,timeout,guard,deadline,monotonic=time.monotonic):
    """Direct verified HTTPS, no proxy, redirect, replay or background reader.

    Cancellation is observed before/after each bounded read. A stalled read is
    bounded by the remaining total deadline; cancellation cannot unsend a request.
    """
    connection=None;response=None
    def remaining():
        if guard() is not True:raise ProviderError('speech_cancelled')
        left=deadline-monotonic()
        if left<=0:raise ProviderError('speech_deadline')
        return min(timeout,left)
    try:
        if req.full_url!='https://api.openai.com/v1/audio/speech':
            raise ProviderError('speech_endpoint_required')
        connection=http.client.HTTPSConnection('api.openai.com',timeout=remaining())
        connection.request('POST','/v1/audio/speech',body=req.data,headers=dict(req.header_items()))
        connection.sock.settimeout(remaining())
        socket=connection.sock
        response=connection.getresponse()
        if response.status!=200:raise ProviderError('speech_http_error')
        while True:
            # HTTPResponse may detach connection.sock for Connection: close;
            # retain the verified socket reference while consuming that response.
            socket.settimeout(remaining())
            chunk=response.read1(16384)
            remaining()
            if not chunk:break
            yield chunk
    finally:
        if response is not None:response.close()
        if connection is not None:connection.close()


def resample(raw):
    try:
        p=subprocess.run(['ffmpeg','-v','error','-nostdin','-f','s16le','-ar','24000','-ac','1','-i','pipe:0',
                          '-ar','16000','-ac','1','-f','s16le','pipe:1'],input=raw,stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,check=True,timeout=15)
        return Audio(p.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):raise ProviderError('speech_resample_failed') from None


def resample_parts(raw):
    """One continuous conversion, then <=5s wire frames; never truncate audio."""
    if type(raw) is not bytes or not raw or len(raw)>MAX_REPLY_AUDIO or len(raw)%2:
        raise ProviderError('speech_response_limit')
    try:
        p=subprocess.run(['ffmpeg','-v','error','-nostdin','-f','s16le','-ar','24000','-ac','1','-i','pipe:0',
                          '-ar','16000','-ac','1','-f','s16le','pipe:1'],input=raw,stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,check=True,timeout=15)
        pcm=p.stdout
        if not pcm or len(pcm)>30*32000 or len(pcm)%2:raise ValueError('bounded_PCM_required')
        return tuple(Audio(pcm[i:i+5*32000]) for i in range(0,len(pcm),5*32000))
    except (OSError,ValueError,subprocess.SubprocessError):raise ProviderError('speech_resample_failed') from None


class BudgetedSpeech:
    simulated=False
    def __init__(self,ledger,keyfile,settings,transport=speech_transport,convert=resample,
                 clock=lambda:datetime.now(timezone.utc),parts_transport=None,parts_convert=resample_parts,
                 stream_transport=speech_stream_transport,stream_convert=None,monotonic=time.monotonic):
        if (settings.base_url!='https://api.openai.com/v1' or settings.allow_remote is not True
                or settings.region_supported is not True):raise ValueError('reviewed_cloud_speech_endpoint_required')
        self.ledger=ledger;self.keyfile=Path(keyfile);self.settings=settings
        self.transport=transport;self.convert=convert;self.guard=lambda:True;self.last_reserved_micro=0
        self.clock=clock
        from .plant_audio import CancellableCall
        self._plant_call=CancellableCall()
        self.last_failure_code=0
        self.stream_transport=stream_transport;self.stream_convert=stream_convert;self.monotonic=monotonic
        self.parts_transport=(speech_parts_transport if transport is speech_transport else transport) if parts_transport is None else parts_transport
        self.parts_convert=parts_convert
        if settings.speech_resampler=='soxr':
            from .resample import PinnedSoxr
            native=PinnedSoxr(Path(settings.soxr_library),settings.soxr_library_sha256)
            self.parts_convert=native;self.convert=native.single
            if self.stream_convert is None:self.stream_convert=native.iter_pcm

    def synthesize(self,text):
        return self._synthesize(text,parts=False)

    def synthesize_parts(self,text):
        return self._synthesize(text,parts=True)

    def synthesize_plant(self,text,guard):
        return self._plant_call.run(lambda:self._synthesize(text,parts=True,guard=guard),guard)

    def iter_synthesize_parts(self,text):
        """Opt-in incremental audio; one reservation, one request, <=30s PCM.

        An emitted prefix cannot be retracted after a later failure. The caller
        must close this iterator on cancellation and commit dialogue only at EOF.
        """
        self.last_failure_code=0
        if getattr(self.settings,'speech_streaming',False) is not True or self.stream_convert is None:
            raise ProviderError('speech_streaming_not_configured')
        if not isinstance(text,str) or not text.strip() or len(text)>600:
            self.last_failure_code=1;raise ProviderError('speech_text_limit')
        if self.clock()>=datetime(2027,1,6,tzinfo=timezone.utc):
            self.last_failure_code=5;raise ProviderError('speech_adapter_retired')
        # A yielded frame may block on consumer playback/socket backpressure.
        # Reserve the whole 30s audio plus seven native 0.4s tails, rather
        # than charging consumer time against the per-network-read timeout.
        # Session additionally enforces its 60s processing/playback envelope.
        # The absolute cap still bounds a drip-fed provider across many reads.
        deadline=self.monotonic()+min(self.settings.timeout+33.,55.)
        def check():
            if self.guard() is not True:raise ProviderError('speech_cancelled')
            if self.monotonic()>=deadline:raise ProviderError('speech_deadline')
        check()
        quote=len(text.encode('utf-8'))*15
        reservation=self.ledger.reserve(quote);self.last_reserved_micro=quote
        source=None;converted=None;bounded=None
        try:
            check()
            key=self.keyfile.read_text().strip()
            if not key:raise ProviderError('speech_key_required')
            body={'model':'tts-1','voice':'onyx','input':text,'response_format':'pcm','speed':1.0}
            req=urllib.request.Request(self.settings.base_url+'/audio/speech',data=json.dumps(body).encode(),
                headers={'Content-Type':'application/json','Authorization':'Bearer '+key},method='POST')
            check()
            source=iter(self.stream_transport(req,self.settings.timeout,self.guard,deadline,self.monotonic))
            def checked_source():
                count=0;pending=b''
                for chunk in source:
                    check()
                    if type(chunk) is not bytes or not chunk:raise ProviderError('speech_response_limit')
                    count+=len(chunk)
                    if count>MAX_REPLY_AUDIO:raise ProviderError('speech_response_limit')
                    chunk=pending+chunk;aligned=len(chunk)//2*2
                    pending=chunk[aligned:]
                    if aligned:yield chunk[:aligned]
                check()
                if not count or pending:raise ProviderError('speech_response_limit')
            bounded=checked_source();converted=iter(self.stream_convert(bounded))
            compact=getattr(self.settings,'speech_continuous_frames',False) is True
            buffer=bytearray();total=0;frame_bytes=16000 if compact else 32000
            for pcm in converted:
                check()
                if type(pcm) is not bytes or not pcm or len(pcm)%2:raise ProviderError('speech_resample_failed')
                total+=len(pcm)
                if total>30*32000:raise ProviderError('speech_response_limit')
                buffer.extend(pcm)
                while len(buffer)>=frame_bytes:
                    check()
                    audio=Audio(bytes(buffer[:frame_bytes]));del buffer[:frame_bytes]
                    yield audio
                    check()
                    frame_bytes=32000 if compact else 5*32000
            check()
            if not total:raise ProviderError('speech_response_limit')
            self.ledger.settle(reservation,quote)
            if buffer:
                check();yield Audio(bytes(buffer))
        except Exception as exc:
            safe={'speech_response_limit':1,'speech_resample_failed':2,'speech_key_required':3,'speech_cancelled':4}
            self.last_failure_code=safe.get(str(exc),5) if isinstance(exc,ProviderError) else 5
            raise ProviderError('speech_unavailable') from None
        finally:
            for iterator in (converted,bounded,source):
                close=getattr(iterator,'close',None)
                if close is not None:close()

    def _synthesize(self,text,parts,guard=None):
        guard=self.guard if guard is None else guard
        self.last_failure_code=0
        if not isinstance(text,str) or not text.strip() or len(text)>600:
            self.last_failure_code=1;raise ProviderError('speech_text_limit')
        if self.clock()>=datetime(2027,1,6,tzinfo=timezone.utc):
            self.last_failure_code=5;raise ProviderError('speech_adapter_retired')
        if guard() is not True:
            self.last_failure_code=4;raise ProviderError('speech_cancelled')
        # Published $15/1M characters. UTF-8 bytes bound Unicode/UTF-16 char
        # counts conservatively. Keep this upper charge even after success.
        quote=len(text.encode('utf-8'))*15
        reservation=self.ledger.reserve(quote);self.last_reserved_micro=quote
        try:
            if guard() is not True:raise ProviderError('speech_cancelled')
            key=self.keyfile.read_text().strip()
            if not key:raise ProviderError('speech_key_required')
            body={'model':'tts-1','voice':'onyx','input':text,'response_format':'pcm','speed':1.0}
            req=urllib.request.Request(self.settings.base_url+'/audio/speech',data=json.dumps(body).encode(),
                                       headers={'Content-Type':'application/json','Authorization':'Bearer '+key},method='POST')
            if guard() is not True:raise ProviderError('speech_cancelled')
            raw=(self.parts_transport if parts else self.transport)(req,self.settings.timeout)
            if type(raw) is not bytes or not raw or len(raw)>(MAX_REPLY_AUDIO if parts else MAX_AUDIO) or len(raw)%2:raise ProviderError('speech_response_limit')
            self.ledger.settle(reservation,quote)
            if guard() is not True:raise ProviderError('speech_cancelled')
            return self.parts_convert(raw) if parts else self.convert(raw)
        except Exception as exc:
            # Fixed numeric categories only; never export arbitrary exception
            # strings, response bodies, headers or provider URLs.
            safe={'speech_response_limit':1,'speech_resample_failed':2,
                  'speech_key_required':3,'speech_cancelled':4}
            self.last_failure_code=(safe.get(str(exc),5) if isinstance(exc,ProviderError) else 5)
            raise ProviderError('speech_unavailable') from None
