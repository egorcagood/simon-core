"""Guest audio ownership protocol, not a device driver or account client.

One local supervisor must serialize calls and execute returned effects. It must
verify process exit/audio release before acknowledging guest_closed/recovered.
In particular, recover_exclusive is NOT permission to start a second player.
No method opens the network, reads credentials, or changes the running speaker.
"""
import math
import re
import time
from threading import RLock


def guest_command(text):
    """Parse an explicit command AFTER the caller has admitted the wake/window."""
    if not isinstance(text, str) or len(text) > 120:
        return None
    # Quotes/URLs are not commands. Keep complete matching, never substring intent.
    if any(c in text for c in '\"\'«»/\\:;()[]'):
        return None
    value = ' '.join(re.sub(r'[,.!?]', ' ', text.casefold()).split())
    value = re.sub(r'^пожалуйста\s+|\s+пожалуйста$', '', value)
    if re.fullmatch(r'(?:открой|включи|запусти) (?:чат|режим чата)',value):
        return 'open'
    name = r'(?:chatgpt|чат\s+(?:гпт|gpt|джипити|джи\s+пи\s+ти)|чатгпт|чатджипити)'
    if re.fullmatch(r'(?:открой|включи|запусти) (?:режим )?' + name, value):
        return 'open'
    if value in ('верни саймона', 'вернись к саймону') or re.fullmatch(
            r'(?:закрой|выключи) (?:режим )?' + name, value):
        return 'close'
    return None


class GuestMode:
    """Event-driven kernel with acknowledged release and generation fencing.

    `ready=True` must come from a fresh driver preflight including the independent
    recovery guard, account, network, mute and supported audio/STOP adapter.
    This kernel cannot establish these facts itself. Default construction does
    not grant guest access. Audio producers must check allows_guest_audio for
    every block, and clear their buffered PCM on every close effect.
    """
    def __init__(self):
        self.phase = 'simon'
        self.generation = 0
        self._muted = None
        self._deadline = None
        self._last_time = 0.0

    def _time(self, now):
        if (type(now) not in (int, float) or not math.isfinite(now)
                or now < self._last_time):
            raise ValueError('monotonic_time_required')
        self._last_time = now

    def _move(self, phase, now, seconds=None, action=None):
        self.phase = phase
        self._deadline = None if seconds is None else now + seconds
        return () if action is None else ((self.generation, action),)

    def open(self, now, *, ready=False, muted=None):
        self._time(now)
        if type(ready) is not bool or (muted is not None and type(muted) is not bool):
            raise ValueError('trusted_boolean_readiness_required')
        if self.phase != 'simon' or not ready or muted is not False:
            return ()
        self._muted = muted
        self.generation += 1
        return self._move('pausing', now, 10, 'pause_simon')

    def stop(self, now):
        self._time(now)
        if self.phase == 'pausing':
            # Do not race a still-running pause with restore. Its ack/deadline
            # resolves ownership; no guest will be opened afterwards.
            self.phase = 'cancel_pausing'
            return ()
        if self.phase in ('connecting', 'guest'):
            return self._move('closing', now, 10, 'close_guest')
        return ()

    def set_muted(self, muted, now):
        if muted is not None and type(muted) is not bool:
            raise ValueError('trusted_boolean_mute_required')
        self._time(now)
        self._muted = muted
        return self.stop(now) if muted is not False else ()

    def allows_guest_audio(self, generation):
        return (type(generation) is int and generation == self.generation
                and self.phase == 'guest' and self._muted is False)

    def event(self, generation, name, now):
        self._time(now)
        expired = self.tick(now)
        if expired:
            return expired
        if type(generation) is not int or generation != self.generation:
            return ()
        if name == 'simon_paused':
            if self.phase == 'pausing':
                return self._move('connecting', now, 30, 'open_guest')
            if self.phase == 'cancel_pausing':
                return self._move('restoring', now, 10, 'restore_simon')
        if name == 'guest_ready' and self.phase == 'connecting':
            return self._move('guest', now)
        if name == 'guest_failed' and self.phase in ('connecting', 'guest'):
            return self.stop(now)
        if name == 'guest_closed' and self.phase in ('connecting', 'guest', 'closing'):
            return self._move('restoring', now, 10, 'restore_simon')
        if ((name == 'simon_ready' and self.phase == 'restoring') or
                (name == 'recovered' and self.phase == 'recovering')):
            return self._move('simon', now)
        return ()

    def tick(self, now):
        self._time(now)
        if self._deadline is None or now < self._deadline:
            return ()
        if self.phase == 'connecting':
            return self.stop(now)
        if self.phase == 'recovering':
            return self._move('failed', now, action='report_recovery_failed')
        return self._move('recovering', now, 10, 'recover_exclusive')


class GuestPort:
    """Nonblocking session boundary for a future local audio supervisor.

    It queues effects only, never executes shell/network operations. There is no
    production supervisor in this candidate. Readiness is single-use; the driver
    must revalidate its evidence before each new entry. `take_effects` does not
    authorize execution: a driver must also fence stale effects against STOP and
    verify cancellation completion before acknowledging restored ownership.
    """
    def __init__(self, clock=time.monotonic):
        self._mode = GuestMode()
        self._lock = RLock()
        self._clock = clock
        self._effects = []
        self._ready = False
        self._muted = None

    @property
    def active(self):
        with self._lock:
            return self._mode.phase != 'simon'

    def set_ready(self, value):
        if type(value) is not bool:
            raise ValueError('trusted_boolean_readiness_required')
        with self._lock:
            self._ready = value

    def request_open(self, guard):
        with self._lock:
            if guard() is not True:
                return False
            effects = self._mode.open(self._clock(), ready=self._ready, muted=self._muted)
            if not effects:
                return False
            self._ready = False
            self._effects.extend(effects)
            # STOP may invalidate SpeechSession concurrently while admission
            # happens. A queued pause is harmless only if no late open follows.
            if guard() is not True:
                self._effects.extend(self._mode.stop(self._clock()))
                return False
            return True

    def stop(self):
        with self._lock:
            self._ready = False
            self._effects.extend(self._mode.stop(self._clock()))

    def set_muted(self, value):
        with self._lock:
            self._effects.extend(self._mode.set_muted(value, self._clock()))
            self._muted = value
            if value is not False:
                self._ready = False

    def disconnect(self):
        self.set_muted(None)

    def event(self, generation, name):
        with self._lock:
            self._effects.extend(self._mode.event(generation, name, self._clock()))

    def tick(self):
        with self._lock:
            self._effects.extend(self._mode.tick(self._clock()))

    def take_effects(self):
        with self._lock:
            effects = tuple(e for e in self._effects if self.effect_allowed(*e))
            self._effects.clear()
            return effects

    def effect_allowed(self, generation, action):
        with self._lock:
            permitted = {
                'pause_simon': ('pausing', 'cancel_pausing'),
                'open_guest': ('connecting',),
                'close_guest': ('closing',),
                'restore_simon': ('restoring',),
                'recover_exclusive': ('recovering',),
                'report_recovery_failed': ('failed',),
            }
            return (type(generation) is int and generation == self._mode.generation
                    and self._mode.phase in permitted.get(action, ()))

    def allows_guest_audio(self, generation):
        with self._lock:
            return self._mode.allows_guest_audio(generation)
