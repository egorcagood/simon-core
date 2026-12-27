"""Local keyword baseline and bounded energy VAD; not a trained Steve KWS model."""
from collections import deque
import math
import re
import struct
from .core import Audio,Activation


class LocalKeywordWake:
    def __init__(self,recognizer,keyword='Стив'):
        if getattr(recognizer,'local_only',False) is not True:
            raise ValueError('wake_recognizer_must_be_local')
        if not isinstance(keyword,str) or not keyword.isalpha() or len(keyword)>32:raise ValueError('one_word_keyword')
        self.keyword=keyword
        self.recognizer=recognizer
        self.simulated=recognizer.simulated
    def detect(self,audio:Audio,activation:Activation)->bool:
        text=self.recognizer.transcribe(audio)
        return re.search(r'(?<!\w)'+re.escape(self.keyword.casefold())+r'(?!\w)',text.casefold()) is not None


class UtteranceBuffer:
    """20 ms s16le frames -> bounded clip, pre-roll, trailing silence and cooldown.

    This baseline segments utterances before local STT keyword spotting. It does not
    provide echo cancellation, neural VAD, or streaming inference on the station.
    """
    def __init__(self,frame_ms=20,pre_roll_ms=300,silence_ms=500,max_ms=15000,cooldown_ms=500,threshold=500):
        if (frame_ms not in (10,20,40) or not frame_ms<=max_ms<=15000
                or not 0<=pre_roll_ms<max_ms or silence_ms<frame_ms
                or pre_roll_ms//frame_ms>=max_ms//frame_ms
                or cooldown_ms<0 or threshold<=0):raise ValueError('invalid_vad_limits')
        self.frame_bytes=frame_ms*32;self.pre_frames=pre_roll_ms//frame_ms
        self.silence_frames=max(1,silence_ms//frame_ms);self.max_frames=max_ms//frame_ms
        self.cooldown_frames=cooldown_ms//frame_ms;self.threshold=threshold
        self._pre=deque(maxlen=self.pre_frames);self._frames=[];self._silence=0;self._cooldown=0

    @property
    def buffered_bytes(self):return sum(map(len,self._pre))+sum(map(len,self._frames))

    def reset(self):self._pre.clear();self._frames.clear();self._silence=0

    def feed(self,frame:bytes,muted=False)->Audio|None:
        if type(frame) is not bytes or len(frame)!=self.frame_bytes:raise ValueError('invalid_pcm_frame')
        if muted:
            self.reset();self._cooldown=self.cooldown_frames;return None
        if self._cooldown:
            self._cooldown-=1;return None
        samples=struct.unpack('<'+'h'*(len(frame)//2),frame)
        rms=math.sqrt(sum(x*x for x in samples)/len(samples))
        voiced=rms>=self.threshold
        if not self._frames:
            if not voiced:self._pre.append(frame);return None
            self._frames=list(self._pre);self._pre.clear()
        self._frames.append(frame)
        self._silence=0 if voiced else self._silence+1
        if self._silence>=self.silence_frames or len(self._frames)>=self.max_frames:
            audio=Audio(b''.join(self._frames[:self.max_frames]))
            self.reset();self._cooldown=self.cooldown_frames
            return audio
        return None
