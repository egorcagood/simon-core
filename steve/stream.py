"""Bounded PCM/status framing and serial speech turns; no device install or loop.

The caller must provide a trusted mute feed and an independently guarded player.
Session cancellation cannot unsend an API request already accepted by a provider.
"""
import re
import struct
import time
import math
import json
from threading import Lock
from .budget import BudgetDenied,BudgetedLLM
from .core import Audio
from .metrics import Metrics
from .commands import volume_step,is_stop_command
from .dialogue import history_messages
from .cloud_speech import BudgetedSpeech
from .music import parse_music_command

HEADER = struct.Struct('!BI')
MAX_PCM = 15 * 32000


def pcm_levels(pcm):
    count=len(pcm)//2;total=energy=peak=0
    if not count:raise ValueError('nonempty_PCM_required')
    for (value,) in struct.iter_unpack('<h',pcm):
        total+=value;energy+=value*value;peak=max(peak,abs(value))
    mean=total/count;power=energy/count
    return {'input_ms':len(pcm)//32,'input_dc':int(mean),
            'input_rms':int(math.sqrt(power)),
            'input_ac_rms':int(math.sqrt(max(0,power-mean*mean))),'input_peak':peak}


class WireError(ValueError):
    pass


def _valid(kind, payload):
    if kind==20:return payload==b'\2'
    if kind in (21,22,23,25):return len(payload)==4 and 0<int.from_bytes(payload,'big')<2**31
    if kind==24:
        return (len(payload)>=5 and 0<int.from_bytes(payload[:4],'big')<2**31
                and payload[4] in (4,5,6,7) and _valid(payload[4],payload[5:]))
    if kind in (1,5):
        return 0 < len(payload) <= MAX_PCM and len(payload)%2==0
    if kind == 2: return payload in (b'\0',b'\1')
    if kind in (3,7,8,9): return not payload
    if kind == 4: return payload in (b'\0',b'\1',b'\2',b'\3',b'\4',b'\5')
    if kind in (10,12):return len(payload)==4 and 0<int.from_bytes(payload,'big')<2**31
    if kind==11:return len(payload)==644 and 0<int.from_bytes(payload[:4],'big')<2**31
    if kind==13:return payload in (b'\1',b'\2')
    if kind == 6: return payload in (b'\1',b'\2')
    return False


def encode_frame(kind: int, payload: bytes) -> bytes:
    if type(kind) is not int or type(payload) is not bytes or not _valid(kind,payload):
        raise WireError('invalid_frame')
    return HEADER.pack(kind,len(payload)) + payload


class FrameReader:
    def __init__(self, source,before_read=None):self.source=source;self.before_read=before_read

    def _exact(self, count):
        parts=bytearray()
        while len(parts)<count:
            if self.before_read is not None:self.before_read()
            chunk=self.source.read(count-len(parts))
            if not chunk: break
            parts.extend(chunk)
        return bytes(parts)

    def read(self):
        header=self._exact(HEADER.size)
        if not header: return None
        if len(header)!=HEADER.size: raise WireError('truncated_header')
        kind,count=HEADER.unpack(header)
        limit=MAX_PCM+5 if kind==24 else (MAX_PCM if kind in (1,5) else (644 if kind==11 else (4 if kind in (10,12,21,22,23,25) else (1 if kind in (2,4,6,13,20) else 0))))
        if kind not in (1,2,3,4,5,6,7,8,9,10,11,12,13,20,21,22,23,24,25) or count>limit: raise WireError('oversized_or_unknown_frame')
        payload=self._exact(count)
        if len(payload)!=count or not _valid(kind,payload): raise WireError('invalid_payload')
        return kind,payload


class SpeechSession:
    def __init__(self,stt,llm_factory,tts,play,keyword='Саймон',indicate=lambda busy:None,aliases=(),prefix_only=False,recognized=lambda:None,control=None,followup_seconds=0,prompt_question=lambda:None,post_reply_followup=False,close_dialogue=lambda:None,music=None,require_name=False,local_settings=None,voice_reply=None,facts=None,desktop=None,trailing_wake=False,plant=None,guest=None,account_voice=None):
        if getattr(stt,'local_only',False) is not True: raise ValueError('local_STT_required')
        if (type(aliases) is not tuple or len(aliases)>4 or type(prefix_only) is not bool
                or any(not isinstance(word,str) or not word.isalpha() or not 1<=len(word)<=32
                       for word in (keyword,)+aliases)):
            raise ValueError('one_word_keyword_required')
        if type(require_name) is not bool:raise ValueError('explicit_require_name_boolean')
        if type(trailing_wake) is not bool:raise ValueError('explicit_trailing_wake_boolean')
        self.trailing_wake=trailing_wake
        self.local_settings=local_settings
        self.facts=facts
        self.plant=plant
        # Default-off. Production must supply a verified native audio supervisor;
        # GuestPort by itself is only a nonblocking control boundary.
        self.guest=guest
        # Text-in/account-audio-out uses this same capture/player/STOP owner.
        # It never grants a second process access to the speaker audio device.
        if guest is not None and account_voice is not None:raise ValueError("one_guest_route_required")
        self.account_voice=account_voice
        self.account_output=None # set only after continuous-output protocol negotiation
        self._guest_admission=0
        self.desktop=desktop
        self.voice_reply=voice_reply;self.keyword=keyword
        self._require_name=require_name
        self.stt,self.llm_factory,self.tts,self.play=stt,llm_factory,tts,play
        self.indicate=indicate
        self.recognized=recognized
        self.early_recognized=lambda:None
        # Disabled in the installed worker. Requires an echo-safe native player
        # before deployment; injecting a test controller is not device evidence.
        self.music=music
        self.control=control
        if type(followup_seconds) is not int or not 0<=followup_seconds<=15:raise ValueError('bounded_followup_required')
        if type(post_reply_followup) is not bool:raise ValueError('explicit_followup_required')
        self.followup_seconds=followup_seconds;self.prompt_question=prompt_question
        self.post_reply_followup=post_reply_followup;self.close_dialogue=close_dialogue
        self._dialogue=[]
        self._reset_window_locked()
        start=r'^\W*' if prefix_only else r'(?<!\w)'
        self._name=re.compile(start+r'(?:'+'|'.join(re.escape(w.casefold()) for w in (keyword,)+aliases)+r')(?!\w)')
        self._state=Lock();self._turn=Lock()
        self._muted=None;self._connected=True;self._generation=0
        self.last_latency_ms={}
        self.last_wake_diagnostic={}
        self._any_name=re.compile(r'(?<!\w)(?:'+'|'.join(re.escape(w.casefold()) for w in (keyword,)+aliases)+r')(?!\w)')

    @property
    def busy(self):return self._turn.locked()

    def _reset_window_locked(self):
        self._followup_until=self._followup_started=self._pending_prompt_until=0.
        self._control_until=0.
        self._followup_generation=self._pending_prompt_generation=self._utterance_started=None

    def acknowledge_prompt(self):
        accepted=None
        with self._state:
            if (self._connected and self._muted is False and self._pending_prompt_generation==self._generation
                    and time.monotonic()<=self._pending_prompt_until):
                self._followup_generation=self._generation;self._pending_prompt_generation=None
                self._pending_prompt_until=0.
                self._followup_started=time.monotonic();self._followup_until=self._followup_started+self.followup_seconds
                accepted=self._generation
        if (accepted is not None and self.voice_reply is not None
                and not (self.account_voice is not None and self.account_voice.active)):
            self.voice_reply.prewarm(lambda:self._active(accepted))

    def expire_context(self):
        # A guest owns the conversation pause until confirmed release. Checking
        # outside _state preserves the session/guest lock order. Fence that
        # snapshot against a concurrent admission before acting on it below.
        with self._state:guest_admission=self._guest_admission
        if self.guest is not None and self.guest.active:return
        expired=False
        with self._state:
            if guest_admission!=self._guest_admission:return
            now=time.monotonic();onset=self._utterance_started
            capturing=(onset is not None and onset[1]==self._generation==self._followup_generation
                       and self._followup_started<=onset[0]<self._followup_until
                       and 0<=now-onset[0]<=16)
            deadline=max(self._followup_until,self._pending_prompt_until,self._control_until)
            if self._connected and not self.busy and not capturing and now>=deadline:
                self._dialogue.clear()
                # Edge-triggered closure; initial/previously closed idle must not
                # repeatedly invalidate connections or emit old close events.
                if deadline>0:
                    self._generation+=1;self._reset_window_locked()
                    self._require_name=True;expired=True
                if self.music is not None:
                    self.music.conversation_finished()
                    self.music.tick()
        if expired:
            if self.voice_reply is not None:self.voice_reply.invalidate()
            self.close_dialogue()

    def mark_utterance_start(self):
        with self._state:
            if self._connected and self._muted is False:self._utterance_started=(time.monotonic(),self._generation)

    def set_muted(self,muted):
        if type(muted) is not bool: raise ValueError('trusted_boolean_mute_required')
        with self._state:
            if self._muted is not muted:
                self._generation+=1;self._reset_window_locked();self._dialogue.clear()
                if self.followup_seconds and self._muted is not None:self._require_name=True
            self._muted=muted
            if muted and self.account_voice is not None:self.account_voice.close()
        if self.music is not None:self.music.set_muted(muted)
        if self.guest is not None:self.guest.set_muted(muted)
        if muted and self.voice_reply is not None:self.voice_reply.invalidate()

    def disconnect(self):
        with self._state:
            self._connected=False;self._muted=None;self._generation+=1
            if self.account_voice is not None:self.account_voice.close()
            self._reset_window_locked();self._dialogue.clear()
        if self.music is not None:self.music.disconnect()
        if self.guest is not None:self.guest.disconnect()
        if self.voice_reply is not None:self.voice_reply.invalidate()

    def wake_probe_epoch(self):
        with self._state:
            if not self._connected or self._muted is not False or self.busy:return None
            if time.monotonic()<max(self._followup_until,self._pending_prompt_until):return None
            return self._generation

    def confirm_early_wake(self,generation):
        if generation is None or self.wake_probe_epoch()!=generation:return False
        # Visual only. No window/history/require-name change, no tone or paid turn.
        self.early_recognized()
        return self._active(generation)

    def stop(self,expected_generation=None):
        # Control path independent of the turn lock. Old work cannot reopen a
        # prompt or commit history; only a fresh name may start another turn.
        with self._state:
            if not self._connected or (expected_generation is not None and expected_generation!=self._generation):return False
            self._generation+=1;self._reset_window_locked();self._dialogue.clear()
            self._require_name=True
            # AccountVoice.close is local/nonblocking. Revoke in the same
            # state transition, so an old STOP cannot close a fresh entry.
            if self.account_voice is not None:self.account_voice.close()
        if self.music is not None:self.music.stop()
        if self.guest is not None:self.guest.stop()
        if self.voice_reply is not None:self.voice_reply.invalidate()
        self.close_dialogue()
        return True

    def _active(self,generation):
        with self._state:
            return self._connected and self._muted is False and self._generation==generation

    def _prompt(self,generation,playback_seconds=0):
        with self._state:
            if not (self._connected and self._muted is False and self._generation==generation):return False
            self._reset_window_locked();self._pending_prompt_generation=generation
            # Sending PCM to the relay is not physical playback start. The
            # installed player allows up to15s to receive a bounded audio body.
            # Keep this delivery allowance separate from the five-second user
            # window, which still opens only after the actual cue ACK.
            delivery_seconds=15 if playback_seconds>0 else 0
            self._pending_prompt_until=time.monotonic()+playback_seconds+delivery_seconds+5
        self.prompt_question()
        return self._active(generation)

    def _context_request(self,text):
        pairs=list(self._dialogue)
        while pairs:
            value=json.dumps({'recent_dialogue':pairs,'current_question':text},ensure_ascii=False)
            if len(value)<=4000:return value
            pairs.pop(0)
        return text

    def process(self,audio:Audio):
        if not isinstance(audio,Audio):raise ValueError('bounded_PCM_required')
        self.expire_context()  # admission deadline does not depend on heartbeat timing
        if not self._turn.acquire(blocking=False):return 'busy'
        metrics=Metrics();started=time.perf_counter()
        self.last_wake_diagnostic={}
        indicated=False
        try:
            # Never hold the session lock while taking the guest lock: guest
            # admission checks the session cancellation guard in the other order.
            if self.guest is not None and self.guest.active:return 'guest_active'
            with self._state:
                if not self._connected or self._muted is not False:return 'muted_or_disconnected'
                generation=self._generation
                arrival=time.monotonic();onset=self._utterance_started or (arrival,generation)
                self._utterance_started=None
                followup=(self._followup_generation==generation and onset[1]==generation
                          and self._followup_started<=onset[0]<self._followup_until
                          and 0<=arrival-onset[0]<=16)
                if not followup and arrival>max(self._followup_until,self._pending_prompt_until):self._dialogue.clear()
            self.indicate(True);indicated=True
            levels=pcm_levels(audio.pcm)
            with metrics.measure('stt'):
                text=(self.stt.transcribe_in_dialogue(audio) if followup and hasattr(self.stt,'transcribe_in_dialogue')
                      else self.stt.transcribe(audio))
            if not self._active(generation):return 'cancelled'
            if not isinstance(text,str) or len(text)>4000:raise ValueError('transcript_limit')
            words=re.findall(r'\w+',text.casefold())
            # Diagnostic codes identify only this fixed public wake-name list;
            # unknown user words remain code0 and are never logged or accepted.
            candidates=('саймон','сайман','саймона','саймана','саймэн','simon','саймун')
            candidate=next((i+1 for i,name in enumerate(candidates) if words and words[0]==name),0)
            gate=getattr(self.stt,'last_classification',None)
            self.last_wake_diagnostic={**levels,'empty':not bool(words),'word_count':len(words),
                                       'speech_gate_passed':int(gate) if type(gate) is bool else -1,
                                       'dialogue_gate_bypassed':bool(getattr(self.stt,'dialogue_gate_bypassed',False)),
                                       'short_stop_code':getattr(self.stt,'last_short_stop_code',0),
                                       'characters':len(text),'name_anywhere':bool(self._any_name.search(text.casefold())),
                                       'name_at_start':bool(self._name.search(text.casefold())),
                                       'name_candidate_code':candidate,
                                       'followup_at_capture':followup,
                                       'speech_marker':bool(re.fullmatch(r'\s*[\[(].*[\])]\s*',text)),
                                       'trailing_wake':False}
            if not words or self.last_wake_diagnostic['speech_marker']:return 'no_wake'
            match=self._name.search(text.casefold())
            trailing=False
            if match is None and self.trailing_wake:
                folded=text.casefold()
                names=list(self._any_name.finditer(folded))
                if names and not re.search(r'\w',folded[names[-1].end():]):
                    match=names[-1];trailing=True
                    self.last_wake_diagnostic['trailing_wake']=True
            # A final vocative may request a cue only. Earlier room speech is
            # never forwarded as a question or a desktop/volume/music command.
            if trailing and is_stop_command(folded[:match.start()]):
                return 'stopped' if self.stop(generation) else 'cancelled'
            # Exact own-volume intents work outside wake windows unless explicitly stopped.
            remainder='' if trailing else text[match.end():] if match else text
            command=re.sub(r'[^\w]+',' ',remainder.casefold()).strip()
            if command.endswith(' пожалуйста'):command=command[:-11].rstrip()
            stop_intent=is_stop_command(remainder)
            self.last_wake_diagnostic['stop_word_present']=bool(re.search(r'(?<!\w)(?:стоп|замолчи|молчи|хватит|остановись)(?!\w)',remainder.casefold()))
            self.last_wake_diagnostic['stop_intent']=stop_intent
            if stop_intent and (not match or not text[:match.start()].strip(' .,!?')):
                return 'stopped' if self.stop(generation) else 'cancelled'
            music_intent=parse_music_command(remainder) if self.music is not None else None
            direct_music_control=(music_intent is not None and music_intent.action in ('stop','pause','resume','next')
                                  and self.music.active)
            with self._state:
                if not (self._connected and self._muted is False and self._generation==generation):return 'cancelled'
                if self._require_name and not match and not direct_music_control:return 'no_wake'
                if match:self._require_name=False
            step=volume_step(remainder)
            if step is not None and (not match or not text[:match.start()].strip(' .,!?')):
                if not self._active(generation):return 'cancelled'
                if self.control is None:
                    with self._state:self._reset_window_locked();self._require_name=True
                    return 'control_unavailable'
                self.recognized()
                with self._state:
                    self._reset_window_locked()
                    # Keep only the existing direct-volume privilege briefly;
                    # this is not a question window and admits no cue ACK.
                    if self.followup_seconds:self._control_until=time.monotonic()+self.followup_seconds
                self.control(step);return 'control'
            if not match and not (followup and words) and not direct_music_control:return 'no_wake'
            self.recognized()
            remainder='' if trailing else text[match.end():] if match else text
            self.last_wake_diagnostic['account_route_available']=self.account_voice is not None
            if self.account_voice is not None:
                from .guest_mode import guest_command
                intent=guest_command(remainder)
                self.last_wake_diagnostic['account_command']={None:0,'open':1,'close':2}[intent]
                if intent=='close':return 'stopped' if self.stop(generation) else 'cancelled'
                if intent=='open':
                    with self._state:self._reset_window_locked();self._dialogue.clear()
                    if self.voice_reply is not None:self.voice_reply.invalidate()
                    if self.music is not None:self.music.conversation_started()
                    try:
                        compatible=not getattr(self.account_voice,'streaming',False) or callable(self.account_output)
                        ready=compatible and self.account_voice.open(lambda:self._active(generation))
                    except Exception:ready=False
                    if not self._active(generation):
                        self.account_voice.close();return 'cancelled'
                    if not ready:
                        self.account_voice.close();self.stop(generation);return 'account_unavailable'
                    return 'account_ready' if self._prompt(generation) else 'cancelled'
                if self.account_voice.active and re.search(r'\w',remainder):
                    if self.music is not None:self.music.conversation_started()
                    with self._state:self._reset_window_locked();self._dialogue.clear()
                    try:
                        if getattr(self.account_voice,'streaming',False):
                            # Never feed fragments to legacy frame5: it starts
                            # separate players. Only negotiated v3 can stream.
                            if not callable(self.account_output):raise ValueError('account_stream_not_negotiated')
                            outputs=self.account_voice.reply_stream(remainder,lambda:self._active(generation))
                            try:remaining=self.account_output(outputs,lambda:self._active(generation))
                            finally:outputs.close()
                            if not self._active(generation):return 'cancelled'
                            if self.post_reply_followup and not self._prompt(generation,remaining):return 'cancelled'
                            return 'account_reply'
                        with metrics.measure('voice'):
                            outputs=self.account_voice.reply(remainder,lambda:self._active(generation))
                        if not self._active(generation):return 'cancelled'
                        from .plant_audio import phrase_frames
                        outputs=phrase_frames(outputs)
                        duration=sum(len(a.pcm) for a in outputs)/32000
                        if time.perf_counter()-started+duration+.4*len(outputs)>60:
                            raise ValueError('account_playback_deadline')
                        with metrics.measure('play'):
                            for output in outputs:
                                if not self._active(generation):return 'cancelled'
                                self.play(output)
                        if not self._active(generation):return 'cancelled'
                        if self.post_reply_followup and not self._prompt(generation,duration):return 'cancelled'
                        return 'account_reply'
                    except Exception:
                        self.account_voice.close()
                        if not self._active(generation):return 'cancelled'
                        self.stop(generation);return 'account_unavailable'
            if self.guest is not None:
                from .guest_mode import guest_command
                intent=guest_command(remainder)
                if intent is not None:
                    if intent=='close':return 'stopped' if self.stop(generation) else 'cancelled'
                    with self._state:
                        self._guest_admission+=1
                        self._reset_window_locked();self._dialogue.clear();self._require_name=True
                    try:
                        if self.voice_reply is not None:self.voice_reply.invalidate()
                        if self.music is not None:self.music.conversation_started()
                        accepted=self.guest.request_open(lambda:self._active(generation))
                    finally:
                        # Also reject idle snapshots captured inside admission,
                        # before the guest port changed from idle to pausing.
                        with self._state:self._guest_admission+=1
                    if not self._active(generation):
                        self.guest.stop();return 'cancelled'
                    return 'guest_opening' if accepted else 'guest_unavailable'
            if self.music is not None and music_intent is not None:
                if not self._active(generation):return 'cancelled'
                with self._state:self._reset_window_locked();self._dialogue.clear()
                if music_intent.action=='stop':
                    self.music.stop();self.close_dialogue();return 'stopped'
                if music_intent.action in ('wave','query'):
                    result=self.music.select(music_intent)
                else:result=getattr(self.music,music_intent.action)()
                return 'music_'+result if self._active(generation) else 'cancelled'
            if self.music is not None:self.music.conversation_started()
            if match and (trailing or not text[:match.start()].strip(' .,!?')) and not re.search(r'\w',remainder):
                if not self.followup_seconds:return 'wake_only'
                return 'listening' if self._prompt(generation) else 'cancelled'
            with self._state:
                self._reset_window_locked()
                if not followup:self._dialogue.clear()
            if command=='проверка громкости':
                from .signals import volume_check_audio
                with self._state:self._require_name=True
                if not self._active(generation):return 'cancelled'
                self.play(volume_check_audio());return 'sound_check'
            # Whole local transcript keyword decision comes before any key/client access.
            from .local_facts import local_fact,LocalReply
            fact=local_fact(remainder,self.local_settings) if self.local_settings is not None else None
            if fact is None and self.plant is not None:
                with metrics.measure('facts'):
                    fact=self.plant.answer(remainder,guard=lambda:self._active(generation))
                self.last_wake_diagnostic['plant_routed']=fact is not None
                if not self._active(generation):return 'cancelled'
            if fact is None and self.facts is not None:
                with metrics.measure('facts'):
                    fact=self.facts.answer(remainder,history=tuple(self._dialogue),guard=lambda:self._active(generation))
                if not self._active(generation):return 'cancelled'
            from .usage import usage_command
            if fact is None and self.desktop is not None and not usage_command(text,self.keyword):
                with metrics.measure('desktop'):
                    fact=self.desktop.answer(remainder,guard=lambda:self._active(generation))
                if not self._active(generation):return 'cancelled'
            voice_mode=self.voice_reply is not None and fact is None and not usage_command(text,self.keyword)
            fact_reader=getattr(self.voice_reply,'read_text',None) if fact is not None else None
            fact_voice=callable(fact_reader) and not self.last_wake_diagnostic.get('plant_routed',False)
            llm=None if voice_mode or fact_voice else (LocalReply(fact) if fact is not None else self.llm_factory())
            if isinstance(llm,BudgetedLLM):llm.guard=lambda:self._active(generation)
            if not self._active(generation):return 'cancelled'
            history=history_messages(self._dialogue,text)
            self.last_wake_diagnostic['context_pairs']=len(history)//2
            from .usage import usage_command
            first_mode=(isinstance(llm,BudgetedLLM) and getattr(llm.settings,'first_sentence_pipeline',False)
                        and not usage_command(text,llm.settings.assistant_name))
            if voice_mode or fact_voice:
                with metrics.measure('voice'):
                    if fact_voice:
                        from .local_facts import spoken_local_fact
                        reply=fact
                        output=fact_reader(spoken_local_fact(fact),lambda:self._active(generation))
                    else:reply,output=self.voice_reply.reply_with_history(text,history,lambda:self._active(generation))
                if not self._active(generation):return 'cancelled'
                if (type(reply) is not str or not reply.strip() or len(reply)>600
                        or not isinstance(output,Audio) or not output.pcm or len(output.pcm)>MAX_PCM):
                    raise ValueError('bounded_realtime_reply_required')
                duration=len(output.pcm)/32000
                if time.perf_counter()-started+duration+.4>60:raise ValueError('speech_playback_deadline')
                self.last_wake_diagnostic.update(first_audio_ready_ms=int((time.perf_counter()-started)*1000),reply_parts=1,tts_audio_ms=int(duration*1000))
                with metrics.measure('play'):self.play(output)
            elif first_mode:
                from .first_sentence import run_first_sentence
                if isinstance(self.tts,BudgetedSpeech):self.tts.guard=lambda:self._active(generation)
                reply,duration=run_first_sentence(llm,self.tts,self.play,text,history,
                    lambda:self._active(generation),metrics.latencies,self.last_wake_diagnostic,started)
            else:
                with metrics.measure('llm'):
                    reply=(llm.reply_with_history(text,history) if isinstance(llm,BudgetedLLM)
                           else llm.reply(self._context_request(text)))
                if not self._active(generation):return 'cancelled'
                if not isinstance(reply,str) or not reply.strip() or len(reply)>4000:raise ValueError('reply_limit')
                if isinstance(self.tts,BudgetedSpeech):self.tts.guard=lambda:self._active(generation)
                self.last_wake_diagnostic['tts_input_chars']=len(reply)
                self.last_wake_diagnostic['tts_input_utf8_bytes']=len(reply.encode('utf-8'))
                multipart=callable(getattr(self.tts,'synthesize_parts',None))
                plant_audio=self.last_wake_diagnostic.get('plant_routed',False)
                streaming=getattr(getattr(self.tts,'settings',None),'speech_streaming',False) is True and not plant_audio
                if streaming:
                    if not callable(getattr(self.tts,'iter_synthesize_parts',None)):
                        raise ValueError('streaming_speech_required')
                    outputs=self.tts.iter_synthesize_parts(reply)
                    compact=getattr(self.tts.settings,'speech_continuous_frames',False) is True
                    duration=0.;count=0;tts_started=time.perf_counter();play_ms=0.
                    # Reserve the entire worst-case remaining response/tails before
                    # starting: streamed EOF cannot reveal duration in advance.
                    try:
                        for output in outputs:
                            if not self._active(generation):return 'cancelled'
                            if (not isinstance(output,Audio) or len(output.pcm)>5*32000
                                    or count>=(64 if compact else 7) or duration+len(output.pcm)/32000>30):
                                raise ValueError('bounded_speech_parts_required')
                            count+=1;duration+=len(output.pcm)/32000
                            elapsed=time.perf_counter()-started
                            remaining_audio=30-duration+len(output.pcm)/32000
                            tails=.4 if compact else .4*(8-count)
                            if elapsed+remaining_audio+tails>60:raise ValueError('speech_playback_deadline')
                            if count==1:self.last_wake_diagnostic['first_audio_ready_ms']=int(elapsed*1000)
                            before_play=time.perf_counter()
                            self.play(output)
                            play_ms+=(time.perf_counter()-before_play)*1000
                        if not count:raise ValueError('bounded_speech_parts_required')
                        if not self._active(generation):return 'cancelled'
                    finally:
                        close=getattr(outputs,'close',None)
                        if close is not None:close()
                        metrics.latencies['tts']=max(0.,(time.perf_counter()-tts_started)*1000-play_ms)
                        metrics.latencies['play']=play_ms
                    self.last_wake_diagnostic['reply_parts']=count
                    self.last_wake_diagnostic['tts_audio_ms']=int(duration*1000)
                else:
                    with metrics.measure('tts'):
                        if plant_audio and callable(getattr(self.tts,'synthesize_plant',None)):
                            outputs=self.tts.synthesize_plant(reply,lambda:self._active(generation))
                        else:
                            outputs=self.tts.synthesize_parts(reply) if multipart else (self.tts.synthesize(reply),)
                        if (type(outputs) is not tuple or not 1<=len(outputs)<=(6 if multipart else 1)
                                or any(not isinstance(a,Audio) or not a.pcm or len(a.pcm)>(5 if multipart else 15)*32000 for a in outputs)):
                            raise ValueError('bounded_speech_parts_required')
                    if not self._active(generation):return 'cancelled'
                    whole=getattr(getattr(self.tts,'settings',None),'speech_whole_reply',False) is True
                    if plant_audio:
                        from .plant_audio import phrase_frames
                        outputs=phrase_frames(outputs)
                    elif whole and sum(len(a.pcm) for a in outputs)<=MAX_PCM:
                        outputs=(Audio(b''.join(a.pcm for a in outputs)),)
                    duration=sum(len(a.pcm) for a in outputs)/32000
                    if multipart:
                        self.last_wake_diagnostic['reply_parts']=len(outputs)
                        self.last_wake_diagnostic['tts_audio_ms']=int(duration*1000)
                        self.last_wake_diagnostic['first_audio_ready_ms']=int((time.perf_counter()-started)*1000)
                        # Leave headroom for the native75s busy watchdog and wire/tails.
                        if time.perf_counter()-started+duration+.4*len(outputs)>60:
                            raise ValueError('speech_playback_deadline')
                    with metrics.measure('play'):
                        for output in outputs:
                            if not self._active(generation):return 'cancelled'
                            self.play(output)
            if self.post_reply_followup and self.followup_seconds:
                with self._state:
                    if not (self._connected and self._muted is False and self._generation==generation):return 'cancelled'
                    self._dialogue.append({'user':text,'assistant':reply})
                    while len(self._dialogue)>2 or sum(len(p['user'])+len(p['assistant']) for p in self._dialogue)>3000:self._dialogue.pop(0)
                if not self._prompt(generation,duration):return 'cancelled'
            return 'ok'
        except BudgetDenied:
            with self._state:self._reset_window_locked();self._dialogue.clear();self._require_name=True
            return 'budget_denied' if self._active(generation) else 'cancelled'
        except Exception:
            if 'tts' in metrics.latencies:
                code=getattr(self.tts,'last_failure_code',0)
                self.last_wake_diagnostic['tts_failure_code']=code if type(code) is int and 0<=code<=5 else 0
            with self._state:
                self._reset_window_locked();self._dialogue.clear();self._require_name=True
            return 'error' if self._active(generation) else 'cancelled'
        finally:
            metrics.latencies['total']=(time.perf_counter()-started)*1000
            self.last_latency_ms=dict(metrics.latencies)
            try:
                if indicated:self.indicate(False)
            finally:self._turn.release()
