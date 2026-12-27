"""Fixed generated musical calibration; no catalogue, TTS, network or files."""
import math,struct
from .core import Audio

def volume_check_audio():
 pcm=bytearray(128000)
 for note,frequency in enumerate((440.,554.365,659.255,880.)):
  for i in range(16000):
   envelope=min(1.,i/320.,(15999-i)/320.)
   value=int(18000*envelope*(math.sin(2*math.pi*frequency*i/16000)+.2*math.sin(4*math.pi*frequency*i/16000)))
   struct.pack_into('<h',pcm,(note*16000+i)*2,value)
 return Audio(bytes(pcm))
