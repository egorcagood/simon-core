"""One bounded voice turn, with replaceable ports and privacy gates."""
from dataclasses import dataclass, field
from threading import Event, Lock
from typing import Protocol
import math
import time
from .metrics import Metrics


@dataclass(frozen=True)
class Audio:
    pcm: bytes
    sample_rate: int = 16000
    channels: int = 1
    sample_width: int = 2

    def __post_init__(self):
        if (type(self.pcm) is not bytes or not self.pcm or len(self.pcm) % 2
                or len(self.pcm) > 15 * 32000
                or (self.sample_rate, self.channels, self.sample_width) != (16000, 1, 2)):
            raise ValueError('expected 0 < audio <= 15 s, PCM s16le mono 16000 Hz')


@dataclass(frozen=True)
class Activation:
    trigger: str = 'wake'
    name: str = ''
    score: float = 0.0
    simulated: bool = False

    def __post_init__(self):
        if (self.trigger not in ('wake', 'button') or type(self.name) is not str
                or len(self.name) > 64 or type(self.simulated) is not bool
                or type(self.score) not in (float, int) or not math.isfinite(self.score)
                or not 0 <= self.score <= 1):
            raise ValueError('invalid activation')


class Wake(Protocol):
    simulated: bool
    def detect(self, audio: Audio, activation: Activation) -> bool: ...


class STT(Protocol):
    simulated: bool
    def transcribe(self, audio: Audio) -> str: ...


class LLM(Protocol):
    simulated: bool
    def reply(self, text: str) -> str: ...


class TTS(Protocol):
    simulated: bool
    def synthesize(self, text: str) -> Audio: ...


class Device(Protocol):
    simulated: bool
    muted: bool
    def indicate(self, state: str) -> None: ...
    def play(self, audio: Audio) -> None: ...


@dataclass
class MockDevice:
    simulated: bool = field(default=True, init=False)
    muted: bool = False
    retain_audio: bool = True
    states: list[str] = field(default_factory=lambda: ['idle'])
    played: list[Audio] = field(default_factory=list)

    def indicate(self, state: str) -> None:
        self.states.append(state)
        del self.states[:-128]

    def play(self, audio: Audio) -> None:
        if self.retain_audio:
            self.played[:]=[audio]


@dataclass(frozen=True)
class Result:
    status: str
    simulation: bool
    reply: str = ''
    audio: Audio | None = None


class Busy(RuntimeError):
    pass


class Assistant:
    def __init__(self, device: Device, wake: Wake, stt: STT, llm: LLM, tts: TTS, metrics=None):
        self.device, self.wake, self.stt, self.llm, self.tts = device, wake, stt, llm, tts
        self._cancel = Event()
        self._lock = Lock()
        self.metrics=metrics if metrics is not None else Metrics()

    def cancel(self) -> None:
        self._cancel.set()

    def _blocked(self) -> str:
        if self.device.muted:
            return 'muted'
        return 'cancelled' if self._cancel.is_set() else ''

    def run(self, audio: Audio, activation: Activation = Activation()) -> Result:
        if not self._lock.acquire(blocking=False):
            raise Busy('turn_busy')
        self.metrics.reset()
        started=time.perf_counter()
        status='error'
        simulation = any(p.simulated for p in (self.device,self.wake,self.stt,self.llm,self.tts))
        self._cancel.clear()
        active = False
        try:
            if self.device.muted:
                status='muted'
                return Result('muted', simulation)
            with self.metrics.measure('wake'):
                detected=activation.trigger=='button' or self.wake.detect(audio, activation)
            if not detected:
                status='no_wake'
                return Result(status, simulation)
            if block := self._blocked():
                status=block
                return Result(block, simulation)
            active = True
            self.device.indicate('listening')
            with self.metrics.measure('stt'):
                text = self.stt.transcribe(audio).strip()
            if block := self._blocked():
                status=block
                return Result(block, simulation)
            if not text:
                status='empty'
                return Result('empty', simulation)
            if len(text) > 4000:
                raise ValueError('transcript_too_long')
            self.device.indicate('thinking')
            with self.metrics.measure('llm'):
                reply = self.llm.reply(text).strip()
            if block := self._blocked():
                status=block
                return Result(block, simulation)
            if not reply or len(reply) > 4000:
                raise ValueError('invalid_reply')
            with self.metrics.measure('tts'):
                output = self.tts.synthesize(reply)
            if block := self._blocked():
                status=block
                return Result(block, simulation)
            self.device.indicate('speaking')
            with self.metrics.measure('play'):
                self.device.play(output)
            status='ok'
            return Result('ok', simulation, reply, output)
        except Exception:
            # Never expose prompts, response bodies, paths or credentials in runtime errors.
            active = True
            self.device.indicate('error')
            return Result('error', simulation)
        finally:
            self.metrics.latencies['total']=(time.perf_counter()-started)*1000
            self.metrics.status=status
            try:
                if active:
                    self.device.indicate('idle')
            finally:
                self._lock.release()
