"""Local, bounded WebRTC speech presence gate; NOT a keyword recognizer.

Native library is explicitly hash-pinned by deployment. No transcript/audio logs,
cloud transport, fallback or shared VAD history between clips.
"""
import ctypes
import hashlib
from pathlib import Path
import re
import math
import struct
from .core import Audio


def normalize_dialogue_audio(audio):
    """Bounded gain only; no denoising/AEC or recovery of lost input detail."""
    if not isinstance(audio,Audio):raise ValueError('bounded_PCM_required')
    count=len(audio.pcm)//2;total=energy=peak=0
    for (value,) in struct.iter_unpack('<h',audio.pcm):
        total+=value;energy+=value*value;peak=max(peak,abs(value))
    mean=total/count;rms=math.sqrt(max(0,energy/count-mean*mean))
    if rms<8 or rms>=600:return audio
    gain=min(32.,600/rms,24000/(peak+abs(mean) or 1))
    if gain<=1:return audio
    output=bytearray(len(audio.pcm))
    for offset,(value,) in enumerate(struct.iter_unpack('<h',audio.pcm)):
        struct.pack_into('<h',output,offset*2,int((value-mean)*gain))
    return Audio(bytes(output))


class FvadClassifier:
    def __init__(self,path:Path,sha256:str):
        path=Path(path)
        if (not isinstance(sha256,str) or not re.fullmatch('[0-9a-f]{64}',sha256)
                or path.is_symlink() or not path.is_file() or path.stat().st_size>2_000_000
                or hashlib.sha256(path.read_bytes()).hexdigest()!=sha256):
            raise ValueError('unverified_speech_gate_library')
        self.lib=ctypes.CDLL(str(path.resolve()))
        self.lib.fvad_new.argtypes=[];self.lib.fvad_new.restype=ctypes.c_void_p
        self.lib.fvad_free.argtypes=[ctypes.c_void_p];self.lib.fvad_free.restype=None
        self.lib.fvad_set_sample_rate.argtypes=[ctypes.c_void_p,ctypes.c_int];self.lib.fvad_set_sample_rate.restype=ctypes.c_int
        self.lib.fvad_set_mode.argtypes=[ctypes.c_void_p,ctypes.c_int];self.lib.fvad_set_mode.restype=ctypes.c_int
        self.lib.fvad_process.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_int16),ctypes.c_size_t];self.lib.fvad_process.restype=ctypes.c_int

    def __call__(self,audio:Audio)->bool:
        if not isinstance(audio,Audio) or audio.sample_rate!=16000 or audio.channels!=1 or len(audio.pcm)>480000:
            raise ValueError('bounded_mono_16k_required')
        handle=self.lib.fvad_new()
        if not handle:raise ValueError('speech_gate_unavailable')
        try:
            if self.lib.fvad_set_sample_rate(handle,16000) or self.lib.fvad_set_mode(handle,1):
                raise ValueError('speech_gate_configuration')
            run=0
            for offset in range(0,len(audio.pcm)-639,640):
                frame=(ctypes.c_int16*320).from_buffer_copy(audio.pcm[offset:offset+640])
                decision=self.lib.fvad_process(handle,frame,320)
                if decision not in (0,1):raise ValueError('speech_gate_failed')
                run=run+1 if decision else 0
                if run>=8:return True  # >=160ms consecutive speech, not an impulse
            return False
        finally:self.lib.fvad_free(handle)


class SpeechFilteredSTT:
    local_only=True
    def __init__(self,stt,classify,normalize_dialogue=False,short_stop=False,normalize_idle=False):
        if getattr(stt,'local_only',False) is not True or not callable(classify):raise ValueError('local_speech_gate_required')
        if type(normalize_dialogue) is not bool:raise ValueError('explicit_normalization_boolean_required')
        if type(short_stop) is not bool:raise ValueError('explicit_short_stop_boolean_required')
        if type(normalize_idle) is not bool:raise ValueError('explicit_idle_normalization_boolean')
        self.normalize_idle=normalize_idle
        self.short_stop=short_stop
        self.last_short_stop_code=0
        self.stt,self.classify=stt,classify;self.last_classification=None;self.dialogue_gate_bypassed=False
        self.normalize_dialogue=normalize_dialogue
    def transcribe_in_dialogue(self,audio):
        self.last_classification=None;self.dialogue_gate_bypassed=True
        self.last_short_stop_code=0
        audio=normalize_dialogue_audio(audio) if self.normalize_dialogue else audio
        text=self.stt.transcribe(audio)
        if self.short_stop:
            if len(audio.pcm)>89600:self.last_short_stop_code=4
            elif not isinstance(text,str) or len(text.strip())>4 or len(text.split())>1:self.last_short_stop_code=5
            elif text.strip()=='стоп':self.last_short_stop_code=3
            elif not callable(getattr(self.stt,'short_stop',None)):self.last_short_stop_code=7
            else:
                self.last_short_stop_code=1
                try:
                    if self.stt.short_stop(audio) is True:
                        self.last_short_stop_code=2;return 'стоп'
                except Exception:self.last_short_stop_code=6  # Preserve the general transcript.
        return text
    def transcribe(self,audio):
        self.last_classification=None;self.dialogue_gate_bypassed=False
        self.last_short_stop_code=0
        decision=self.classify(audio)
        if type(decision) is not bool:raise ValueError('unknown_speech_gate_result')
        self.last_classification=decision
        if not decision:return ''
        conditioned=normalize_dialogue_audio(audio) if self.normalize_idle else audio
        return self.stt.transcribe(conditioned)
