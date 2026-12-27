"""Bounded opt-in speech PCM leveling, below the installed native peak limiter.

No recordings, provider calls, whole-answer buffering or device volume writes.
"""
from array import array
import math
import sys
from .core import Audio


class SpeechLevel:
    def __init__(self):self.reset()

    def reset(self):self._gain=None

    def process(self,audio):
        if not isinstance(audio,Audio):raise ValueError('bounded_PCM_required')
        data=array('h');data.frombytes(audio.pcm)
        if sys.byteorder!='little':data.byteswap()
        mean=sum(data)/len(data)
        energy=0.;active=0
        for offset in range(0,len(data),160):
            block=data[offset:offset+160]
            power=sum((x-mean)**2 for x in block)
            if power>=50**2*len(block):energy+=power;active+=len(block)
        if not active:
            # No upward gain on silence or quiet noise; remove DC only.
            out=array('h',(max(-3000,min(3000,round(x-mean))) for x in data))
        else:
            target=min(6.,1200/math.sqrt(energy/active))
            before=target if self._gain is None else self._gain
            ramp=min(480,len(data))
            out=array('h')
            for i,x in enumerate(data):
                gain=before+(target-before)*min(i+1,ramp)/ramp
                out.append(round(3000*math.tanh((x-mean)*gain/3000)))
            self._gain=target
        if sys.byteorder!='little':out.byteswap()
        return Audio(out.tobytes())
