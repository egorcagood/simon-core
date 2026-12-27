"""Adapters never download, install, or mutate station state."""
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from threading import Lock
import urllib.request
import wave
from .config import Settings, endpoint_is_local
from .core import Audio, Activation
from .persona import system_prompt


class ProviderError(RuntimeError):
    pass


class MockWake:
    simulated = True
    def detect(self, audio: Audio, activation: Activation) -> bool:
        return activation.simulated and activation.name.casefold() == 'стив' and activation.score >= .8


class MockSTT:
    simulated = True
    def __init__(self, transcript='Столица Британии?'):
        self.transcript = transcript
    def transcribe(self, audio: Audio) -> str:
        return self.transcript


class MockLLM:
    simulated = True
    def reply(self, text: str) -> str:
        return 'Лондон — столица Великобритании. Это тестовый ответ Стива.'


class MockTTS:
    simulated = True
    def synthesize(self, text: str) -> Audio:
        # Audible test tone, deliberately not labeled as synthesized speech.
        return Audio(b''.join(struct.pack('<h',int(1000*math.sin(i*2*math.pi*440/16000)))
                              for i in range(3200)))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProviderError('redirect_refused')


def http_transport(req, timeout: int) -> bytes:
    # Do not route bearer credentials through ambient proxy settings or redirects.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(req,timeout=timeout) as r:
        data=r.read(65537)
    if len(data)>65536:
        raise ProviderError('response_too_large')
    return data


class OpenAIChat:
    simulated = False
    def __init__(self, settings: Settings, transport=http_transport, stream_transport=None, *, api_key=None):
        self.settings=settings
        remote=not endpoint_is_local(settings.base_url)
        if remote and not (settings.allow_remote and settings.region_supported):
            raise ProviderError('remote_or_region_not_authorized')
        if not settings.model.strip():
            raise ProviderError('model_required')
        self._key=os.environ.get('STEVE_LLM_API_KEY','') if api_key is None else api_key
        if remote and not self._key:
            raise ProviderError('api_key_required')
        self._transport=transport
        self._stream_transport=stream_transport
        self._count=0
        self._lock=Lock()
        self.last_usage={}
        self.cancel_guard=lambda:True

    def reply(self, text: str) -> str:
        return self.reply_with_history(text,())

    def iter_reply_with_history(self,text,history=()):
        from .chat_stream import iter_chat
        return iter_chat(self,text,history)

    def reply_with_history(self,text,history):
        from .dialogue import validate_history
        self.last_usage={}
        try:history=validate_history(text,history)
        except ValueError:raise ProviderError('input_limit') from None
        with self._lock:
            if self._count>=self.settings.max_requests:
                raise ProviderError('process_request_limit')
            # Failed requests count too; no automatic retry or hidden fallback.
            self._count+=1
        body={'model':self.settings.model,'messages':[
            {'role':'system','content':system_prompt(self.settings)},
            *history,{'role':'user','content':text}], self.settings.token_parameter:self.settings.max_output_tokens,
            'stream':False,'store':False}
        if self.settings.reasoning_effort:
            body['reasoning_effort']=self.settings.reasoning_effort
        headers={'Content-Type':'application/json'}
        if self._key:
            headers['Authorization']='Bearer '+self._key
        try:
            req=urllib.request.Request(self.settings.base_url.rstrip('/')+'/chat/completions',
                                       data=json.dumps(body).encode(),headers=headers,method='POST')
            if self.cancel_guard() is not True:raise ProviderError('request_cancelled')
            raw=self._transport(req,self.settings.timeout)
            if len(raw)>65536:
                raise ValueError('oversized')
            parsed=json.loads(raw)
            result=parsed['choices'][0]['message']['content']
            if not isinstance(result,str) or not result.strip() or len(result)>4000:
                raise ValueError('invalid output')
            usage=parsed.get('usage',{})
            if isinstance(usage,dict):
                self.last_usage={k:usage[k] for k in ('prompt_tokens','completion_tokens')
                                 if type(usage.get(k)) is int and usage[k]>=0}
            return result
        except Exception:
            raise ProviderError('provider_unavailable') from None


def write_wav(path: Path, audio: Audio) -> None:
    with wave.open(str(path),'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(audio.pcm)


def read_wav(path: Path) -> Audio:
    if path.stat().st_size > 500000:
        raise ProviderError('audio_output_limit')
    with wave.open(str(path),'rb') as w:
        return Audio(w.readframes(240001),w.getframerate(),w.getnchannels(),w.getsampwidth())


def command(args: list[str], timeout=60, input_text: str | None=None) -> str:
    try:
        r=subprocess.run(args,input=input_text,text=True,stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,timeout=timeout,check=True)
        if len(r.stdout)>65536:
            raise ValueError('output_limit')
        return r.stdout
    except (OSError,subprocess.SubprocessError,ValueError):
        raise ProviderError('local_engine_failed') from None


class WhisperSTT:
    simulated = False
    local_only = True
    def __init__(self, model: Path, executable='whisper-cli', threads=4):
        if type(threads) is not int or not 1<=threads<=64:raise ValueError('invalid_whisper_threads')
        if not model.is_file() or not shutil.which(executable):
            raise ProviderError('whisper_executable_and_model_required')
        self.model=str(model.resolve()); self.executable=executable;self.threads=threads
    def transcribe(self, audio: Audio) -> str:
        with tempfile.TemporaryDirectory(prefix='steve-stt-') as d:
            p=Path(d)/'input.wav'; write_wav(p,audio)
            out=Path(d)/'transcript'
            command([self.executable,'-m',self.model,'-f',str(p),'-l','ru','-t',str(self.threads),'-otxt','-of',str(out)])
            result=out.with_suffix('.txt')
            if not result.is_file() or result.stat().st_size>16000:
                raise ProviderError('invalid_transcript')
            return result.read_text().strip()


class MacSayTTS:
    simulated = False
    def __init__(self, voice=''):
        if not shutil.which('say') or not shutil.which('ffmpeg'):
            raise ProviderError('say_and_ffmpeg_required')
        self.voice=voice
    def synthesize(self, text: str) -> Audio:
        with tempfile.TemporaryDirectory(prefix='steve-tts-') as d:
            aiff,output=Path(d)/'speech.aiff',Path(d)/'speech.wav'
            # Input over stdin avoids private text in process arguments.
            command(['say','-o',str(aiff)]+(['-v',self.voice] if self.voice else []),input_text=text)
            command(['ffmpeg','-v','error','-nostdin','-i',str(aiff),
                     '-ar','16000','-ac','1','-c:a','pcm_s16le',str(output)])
            return read_wav(output)


class PiperTTS:
    simulated = False
    def __init__(self, model: Path, executable='piper'):
        if (not model.is_file() or not Path(str(model)+'.json').is_file()
                or not shutil.which(executable) or not shutil.which('ffmpeg')):
            raise ProviderError('piper_executable_model_config_and_ffmpeg_required')
        self.model=str(model.resolve()); self.executable=executable
    def synthesize(self, text: str) -> Audio:
        with tempfile.TemporaryDirectory(prefix='steve-piper-') as d:
            source,output=Path(d)/'source.wav',Path(d)/'output.wav'
            command([self.executable,'--model',self.model,'--output_file',str(source)],input_text=text)
            command(['ffmpeg','-v','error','-nostdin','-i',str(source),
                     '-ar','16000','-ac','1','-c:a','pcm_s16le',str(output)])
            return read_wav(output)


class OpenWakeWord:
    simulated = False
    def __init__(self, model: Path):
        if not model.is_file():
            raise ProviderError('custom_wake_model_required')
        try:
            import numpy as np
            from openwakeword.model import Model
            self._np=np
            self._model=Model(wakeword_models=[str(model)],inference_framework='onnx')
        except Exception:
            raise ProviderError('openwakeword_dependencies_or_model_unavailable') from None
    def detect(self, audio: Audio, activation: Activation) -> bool:
        # Acoustic model alone decides. Never trust caller-supplied scores here.
        self._model.reset()
        pcm=self._np.frombuffer(audio.pcm,dtype='<i2')
        for start in range(0,len(pcm)-1279,1280):
            scores=self._model.predict(pcm[start:start+1280])
            if any(float(v)>=.8 for v in scores.values()):
                return True
        return False
