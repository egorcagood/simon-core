"""DORMANT incremental wake canary. Not a trained KWS or live device adapter.

Partial grammar text has no calibrated confidence. Real echo/negative/human
acceptance is mandatory before wiring this into microphone/control transport.
No provider, transcript logging, audio buffering or background threads here.
"""
from contextlib import contextmanager
import ctypes
import json
import time
from .providers import ProviderError


class StreamingWakeGate:
    def __init__(self,decoder,active=lambda:True):
        self.decoder=decoder;self.active=active;self.frames=0;self.closed=False
        self.candidate=None;self.since=0
    def close(self):
        if not self.closed:
            self.closed=True;self.candidate=None;self.decoder.close()
    def feed(self,frame):
        if self.closed:return False
        try:
            if self.active() is not True or type(frame) is not bytes or len(frame)!=640:
                self.close();return False
            self.frames+=1;text=self.decoder.feed(frame)
            if self.active() is not True:
                self.close();return False
            if text is not None:
                if text not in ('саймон','сайман'):self.candidate=None
                elif text!=self.candidate:self.candidate=text;self.since=self.frames
                elif self.frames>=16 and self.frames-self.since>=5:
                    self.close();return True
            if self.frames>=150:self.close()
        except Exception:self.close()
        return False


class _NativeDecoder:
    def __init__(self,owner,handle,clock):
        self.owner=owner;self.handle=handle;self.frames=0;self.clock=clock;self.deadline=clock()+3
    def close(self):
        if self.handle is not None:
            handle,self.handle=self.handle,None
            self.owner._lib.vosk_recognizer_free(handle)
    def feed(self,frame):
        if self.handle is None or self.clock()>=self.deadline:raise ProviderError('wake_decoder_closed')
        if type(frame) is not bytes or len(frame)!=640 or self.frames>=150:raise ProviderError('wake_frame_bound')
        self.frames+=1;lib=self.owner._lib
        status=lib.vosk_recognizer_accept_waveform(self.handle,frame,len(frame))
        if status not in (0,1):raise ProviderError('wake_decoder_failed')
        if not status and self.frames%5:return None
        raw=(lib.vosk_recognizer_result(self.handle) if status else lib.vosk_recognizer_partial_result(self.handle))
        try:
            if type(raw) is not bytes or len(raw)>16000:raise ValueError()
            doc=json.loads(raw)
            if type(doc) is not dict:raise ValueError()
            text=doc.get('text' if status else 'partial')
            if type(text) is not str or len(text)>160:raise ValueError()
        except (ValueError,TypeError):raise ProviderError('wake_decoder_result_invalid') from None
        if self.clock()>=self.deadline:raise ProviderError('wake_decoder_deadline')
        return text.strip()


@contextmanager
def native_wake_decoder(owner,clock=time.monotonic):
    """Lease one already pinned Vosk model for <=3s of bounded canary audio.

    Hold the existing owner's lock until context exit: no shared decoder, model
    free or concurrent ASR. Caller must exit the context on cancellation/timeout.
    This lease is for bounded offline canaries, not an unattended idle listener.
    """
    if not owner._lock.acquire(blocking=False):raise ProviderError('wake_decoder_busy')
    decoder=None;handle=None
    try:
        if owner._model is None:raise ProviderError('vosk_closed')
        lib=owner._lib;ptr=ctypes.c_void_p
        for name,args,result in [('vosk_recognizer_new_grm',[ptr,ctypes.c_float,ctypes.c_char_p],ptr),
                                 ('vosk_recognizer_partial_result',[ptr],ctypes.c_char_p)]:
            fn=getattr(lib,name);fn.argtypes=args;fn.restype=result
        grammar=json.dumps(['саймон','сайман','сам','сами','с вами','салют','[unk]'],ensure_ascii=False).encode()
        handle=lib.vosk_recognizer_new_grm(owner._model,16000.,grammar)
        if not handle:raise ProviderError('wake_decoder_unavailable')
        decoder=_NativeDecoder(owner,handle,clock);handle=None
        yield decoder
    finally:
        try:
            if decoder is not None:decoder.close()
            elif handle is not None:owner._lib.vosk_recognizer_free(handle)
        finally:
            try:owner._release_heap()
            finally:owner._lock.release()
