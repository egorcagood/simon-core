"""Dormant local-only playback interruption candidate; no runtime wiring.

The caller must supply actual native playback-start and cancellation ACKs. Host
tests cannot establish acoustic echo safety. No clips or transcripts are retained.
"""
import re
from threading import Lock, RLock

from .commands import is_stop_command
from .core import Audio


class PlaybackInterruptGate:
    """Coordinate one audible output and one nonqueued local recognition.

    An optional shared output RLock makes the final token check and cancel write
    atomic with other output writes. Lock order is output writer -> session state;
    callbacks must respect that order and must not wait for an ACK while locked.
    STT runs outside the output lock and must supply its own recognizer guard.

    Every attempted cancellation keeps its ACK barrier, including False/None or
    an exception: none proves the native player finished. Only an authoritative
    acknowledge_cancel(token) can release the barrier for another output.
    """

    def __init__(self, stt, cancel, keyword='Саймон', lock=None):
        if getattr(stt, 'local_only', False) is not True:
            raise ValueError('local_STT_required')
        if not isinstance(keyword, str) or not keyword.isalpha() or not 1 <= len(keyword) <= 32:
            raise ValueError('one_word_keyword_required')
        if not callable(cancel):
            raise ValueError('cancel_callback_required')
        self.stt = stt
        self._cancel = cancel
        self._name = re.compile(r'^\s*' + re.escape(keyword) + r'(?!\w)', re.IGNORECASE)
        self._lock = RLock() if lock is None else lock
        self._recognizing = Lock()
        self._muted = None
        self._epoch = 0
        self._last_token = 0
        self._token = None
        self._generation = None
        self._audible = False
        self._pending_cancel = None

    @staticmethod
    def _valid_token(token):
        return type(token) is int and 1 <= token <= 2**31 - 1

    def _clear_output_locked(self):
        self._epoch += 1
        self._token = self._generation = None
        self._audible = False

    def begin_output(self, token, generation):
        if (not self._valid_token(token) or type(generation) is not int or generation < 0):
            return False
        with self._lock:
            if (self._muted is not False or self._pending_cancel is not None
                    or self._token is not None or token <= self._last_token):
                return False
            self._epoch += 1
            self._last_token = self._token = token
            self._generation = generation
            self._audible = False
            return True

    def acknowledge_start(self, token):
        with self._lock:
            if (not self._valid_token(token) or self._muted is not False
                    or token != self._token or self._pending_cancel is not None):
                return False
            self._audible = True
            return True

    def finish_output(self, token):
        with self._lock:
            if (not self._valid_token(token) or token != self._token
                    or self._pending_cancel is not None):
                return False
            self._clear_output_locked()
            return True

    def set_muted(self, muted):
        if type(muted) is not bool:
            raise ValueError('explicit_mute_boolean_required')
        with self._lock:
            self._muted = muted
            if muted:
                # Preserve an outstanding cancellation barrier even across mute.
                self._clear_output_locked()

    def acknowledge_cancel(self, token):
        with self._lock:
            if not self._valid_token(token) or token != self._pending_cancel:
                return False
            self._pending_cancel = None
            if self._token == token:
                self._clear_output_locked()
            return True

    def _active_locked(self, token, epoch):
        return (self._muted is False and self._epoch == epoch and self._token == token
                and self._audible and self._pending_cancel is None)

    def process(self, token, audio):
        """Return only ignored/not_stop/stt_error/cancel_pending/cancel_error.

        Exact True from the cancel callback yields cancel_pending. Every other
        result or exception yields cancel_error; both retain the native ACK
        barrier. Clips and transcripts are never queued, retained or logged.
        """
        if (not self._valid_token(token) or not isinstance(audio, Audio)
                or not self._recognizing.acquire(blocking=False)):
            return 'ignored'
        try:
            with self._lock:
                epoch = self._epoch
                if not self._active_locked(token, epoch):
                    return 'ignored'
                generation = self._generation
            try:
                transcribe = getattr(self.stt, 'transcribe_in_dialogue', None)
                if not callable(transcribe):
                    transcribe = self.stt.transcribe
                text = transcribe(audio)
            except Exception:
                return 'stt_error'
            if not isinstance(text, str) or len(text) > 160:
                stop = False
            else:
                prefix = self._name.match(text)
                stop = is_stop_command(text[prefix.end():] if prefix else text)
            with self._lock:
                if not self._active_locked(token, epoch):
                    return 'ignored'
                if not stop:
                    return 'not_stop'
                # Pre-arm before the callback: it may reenter through the RLock.
                self._pending_cancel = token
                self._audible = False
                self._epoch += 1
                try:
                    accepted = self._cancel(token, generation)
                except Exception:
                    # A write may have succeeded before raising. Require an ACK.
                    return 'cancel_error'
                if accepted is True:
                    return 'cancel_pending'
                # False/None is not authoritative evidence of native completion.
                return 'cancel_error'
        finally:
            self._recognizing.release()
