"""Opt-in bounded first-sentence overlap. No speculative calls or filler audio."""
import re
import time
from .core import Audio
from .providers import ProviderError

_ABBREVIATIONS={'руб','коп','г','ул','им','см','др','т','д','п','е','рис','стр'}

def _boundary(text,final=False):
    for match in re.finditer(r'[.!?…]+',text):
        end=match.end()
        if end==len(text) and not final:continue
        if match.group()=='.':
            if match.start() and text[match.start()-1].isdigit() and end<len(text) and text[end].isdigit():continue
            token=re.search(r'(\w+)\.$',text[:end])
            if token and (token.group(1).lower() in _ABBREVIATIONS or (len(token.group(1))==1 and token.group(1).isupper())):continue
        while end<len(text) and text[end] in '\"»”’':end+=1
        prefix=text[:end]
        if prefix.count('(')!=prefix.count(')') or prefix.count('«')!=prefix.count('»'):continue
        if end<len(text) and not text[end].isspace():continue
        if 12<=len(prefix.strip())<=180:return end
    return None


def _prefix_boundary(text):
    for match in re.finditer(r'[,;:]',text):
        end=match.end();prefix=text[:end]
        if end==len(text) or not text[end].isspace():continue
        if not 36<=len(prefix.strip())<=100:continue
        if len(re.findall(r'\w+',prefix))<4:continue
        if prefix.count('(')!=prefix.count(')') or prefix.count('«')!=prefix.count('»'):continue
        if prefix.count('"')%2 or prefix.count('“')!=prefix.count('”'):continue
        return end
    return None


class ReplySegments:
    def __init__(self,chunks,short_prefix=False):
        self.chunks=chunks;self.text='';self.short_prefix=short_prefix
    def __iter__(self):
        text='';sent=0;source=iter(self.chunks)
        try:
            for part in source:
                if type(part) is not str:raise ValueError('text_stream_required')
                text+=part
                if len(text)>600:raise ValueError('speech_text_limit')
                if not sent:
                    end=_boundary(text)
                    prefix=_prefix_boundary(text) if self.short_prefix else None
                    if prefix is not None:end=min(end,prefix) if end is not None else prefix
                    if end is not None:
                        sent=end;yield text[:end].strip()
            if not text.strip():raise ValueError('empty_reply')
            self.text=text.strip()
            rest=text[sent:].strip()
            if rest:yield rest
        finally:
            close=getattr(source,'close',None)
            if close is not None:close()


def run_first_sentence(llm,tts,play,text,history,active,metrics,diagnostic,started,clock=time.perf_counter):
    """One model stream, at most two TTS streams; commit full history at caller."""
    if not callable(getattr(tts,'iter_synthesize_parts',None)):raise ProviderError('streaming_voice_required')
    def check():
        if active() is not True:raise ProviderError('turn_cancelled')
        if clock()-started>60:raise ProviderError('turn_deadline')
    check();compact=getattr(getattr(tts,'settings',None),'speech_continuous_frames',False) is True
    segments=ReplySegments(llm.iter_reply_with_history(text,history),short_prefix=compact);iterator=iter(segments)
    audio=None;duration=0.;frames=segment_count=0
    queued_until=None;gap=0.
    metrics['llm']=metrics['tts']=metrics['play']=0.
    try:
        while True:
            check();at=clock()
            try:phrase=next(iterator)
            except StopIteration:
                metrics['llm']+=(clock()-at)*1000;break
            metrics['llm']+=(clock()-at)*1000;segment_count+=1
            if segment_count>2:raise ProviderError('speech_segment_limit')
            audio=iter(tts.iter_synthesize_parts(phrase))
            try:
                while True:
                    check();at=clock()
                    try:part=next(audio)
                    except StopIteration:
                        metrics['tts']+=(clock()-at)*1000;break
                    metrics['tts']+=(clock()-at)*1000
                    if not isinstance(part,Audio) or not part.pcm or len(part.pcm)>160000:
                        raise ProviderError('bounded_speech_parts_required')
                    frames+=1;duration+=len(part.pcm)/32000
                    if frames>(64 if compact else 9) or duration>30:raise ProviderError('speech_response_limit')
                    check()
                    tails=.4 if compact else .4*(10-frames)
                    if clock()-started+30-duration+len(part.pcm)/32000+tails>60:
                        raise ProviderError('speech_playback_deadline')
                    ready_at=clock()
                    if frames==1:diagnostic['first_audio_ready_ms']=int((ready_at-started)*1000)
                    if queued_until is not None:gap+=max(0.,ready_at-queued_until)
                    queued_until=max(ready_at,queued_until or ready_at)+len(part.pcm)/32000
                    diagnostic['estimated_audio_gap_ms']=int(gap*1000)
                    if segment_count==2 and 'segment2_audio_ready_ms' not in diagnostic:
                        diagnostic['segment2_audio_ready_ms']=int((ready_at-started)*1000)
                    at=clock();play(part);metrics['play']+=(clock()-at)*1000
                    check()
            finally:
                close=getattr(audio,'close',None)
                if close is not None:close()
                audio=None
        check()
        if not frames or not segments.text:raise ProviderError('empty_spoken_reply')
        diagnostic.update(tts_segments=segment_count,reply_parts=frames,tts_audio_ms=int(duration*1000),tts_input_chars=len(segments.text),tts_input_utf8_bytes=len(segments.text.encode()))
        return segments.text,duration
    finally:
        close=getattr(iterator,'close',None)
        if close is not None:close()
