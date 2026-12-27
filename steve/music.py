"""Opt-in music state owner. No network, credentials, audio or background loop.

Player calls must be short/nonblocking. The transport must authenticate events;
echo-safe capture is required before connecting this to an actual loudspeaker.
"""
from dataclasses import dataclass, field
from itertools import islice
import re
from threading import RLock
from urllib.parse import urlsplit


def media_url(value):
    """Only Yandex music CDN HTTPS endpoints, never arbitrary LAN/file URLs."""
    if not isinstance(value, str) or len(value) > 4096 or any(ord(c) <= 32 for c in value):
        raise ValueError('invalid_media_url')
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ''
        allowed = (host == 'storage.mds.yandex.net' or
                   host.endswith('.storage.yandex.net') or
                   host.endswith('.music.yandex.net'))
        if (parsed.scheme != 'https' or not allowed or parsed.username is not None or
                parsed.password is not None or parsed.port not in (None, 443) or
                parsed.fragment or not parsed.path.startswith('/') or '\\' in value):
            raise ValueError('invalid_media_url')
    except ValueError:
        raise ValueError('invalid_media_url') from None
    return value


@dataclass(frozen=True)
class MusicIntent:
    action: str
    query: str = field(default='', repr=False)
    kind: str = 'all'

    def __post_init__(self):
        if (self.action not in ('wave', 'query', 'stop', 'pause', 'resume', 'next') or
                self.kind not in ('all', 'artist', 'track') or not isinstance(self.query, str) or
                (self.action == 'query' and (not 1 <= len(self.query) <= 200 or
                 not re.fullmatch(r"[\w \-'’]+", self.query))) or
                (self.action != 'query' and self.query)):
            raise ValueError('invalid_music_intent')


@dataclass(frozen=True)
class Track:
    id: str
    title: str = field(default='', repr=False)

    def __post_init__(self):
        if (not isinstance(self.id, str) or not re.fullmatch(r'\d{1,20}(?::\d{1,20})?', self.id)
                or not isinstance(self.title, str) or len(self.title) > 300):
            raise ValueError('invalid_track')


def parse_music_command(text):
    if not isinstance(text, str) or len(text) > 240 or any(c in text for c in '[]():/\\'):
        return None
    command = re.sub(r'[^\w\s\-\'’]', ' ', text.casefold())
    command = ' '.join(command.split())
    if command.startswith('пожалуйста '): command = command[11:]
    if command.endswith(' пожалуйста'): command = command[:-11]
    actions = {'стоп': 'stop', 'останови музыку': 'stop', 'выключи музыку': 'stop',
               'пауза': 'pause', 'поставь музыку на паузу': 'pause',
               'продолжи': 'resume', 'продолжи музыку': 'resume',
               'следующий': 'next', 'следующий трек': 'next', 'переключи трек': 'next'}
    if command in actions: return MusicIntent(actions[command])
    if command in ('включи мою волну', 'включи музыку', 'поставь мою волну'):
        return MusicIntent('wave')
    match = re.fullmatch(r'(?:включи|поставь) (?:(трек|песню|исполнителя) )?(.+)', command)
    if not match: return None
    qualifier, query = match.groups()
    # Selection is wake-gated by the caller; do not hijack obvious device intents.
    if query in ('свет', 'свет в комнате', 'лампу', 'таймер', 'будильник', 'звук', 'микрофон'):
        return None
    kind = {'трек': 'track', 'песню': 'track', 'исполнителя': 'artist'}.get(qualifier, 'all')
    try: return MusicIntent('query', query, kind)
    except ValueError: return None


class MusicController:
    """Bounded queue; provider lookups can be cancelled by another thread.

    SpeechSession owns the eight-second listening window. It calls
    conversation_finished only after that window has closed, then tick resumes.
    No automatic resume after mute/disconnect/stop or a manual pause.
    """
    def __init__(self, provider, player):
        self.provider, self.player = provider, player
        self._lock = RLock()
        self._epoch = 0
        self._muted = None
        self._connected = True
        self._queue = ()
        self._loading = False
        self._playing = self._manual_pause = self._conversation = False

    @property
    def active(self):
        with self._lock: return self._loading or bool(self._queue)

    def _allowed(self): return self._connected and self._muted is False

    def _clear(self):
        self._epoch += 1
        self._queue = ()
        self._loading = self._playing = self._manual_pause = self._conversation = False
        try: self.player.stop()
        except Exception: pass  # fixed status only; do not expose player/provider URIs

    def stop(self):
        with self._lock:
            self._clear()
            return 'stopped'

    def set_muted(self, value):
        if type(value) is not bool: raise ValueError('trusted_boolean_mute_required')
        with self._lock:
            if value and self._muted is not True: self._clear()
            self._muted = value

    def disconnect(self):
        with self._lock:
            self._connected = False
            self._muted = None
            self._clear()

    def _commit(self, epoch, queue):
        # Called outside lock: only the fixed status is public on any error.
        try:
            url = media_url(self.provider.resolve(queue[0]))
            with self._lock:
                if epoch != self._epoch or not self._allowed(): return 'cancelled'
                self._queue = queue
                self._loading = False
                self.player.start(url, epoch)
                self._playing = True
                if self._manual_pause or self._conversation:
                    self.player.pause()
                    self._playing = False
                return 'playing' if self._playing else 'paused'
        except Exception:
            with self._lock:
                if epoch != self._epoch: return 'cancelled'
                self._clear()
            return 'unavailable'

    def select(self, intent):
        if not isinstance(intent, MusicIntent) or intent.action not in ('wave', 'query'):
            raise ValueError('selection_intent_required')
        with self._lock:
            if not self._allowed(): return 'blocked'
            self._clear()
            epoch = self._epoch
            self._loading = True
        try:
            queue = tuple(islice(self.provider.select(intent), 26))
            if not 1 <= len(queue) <= 25 or any(not isinstance(t, Track) for t in queue):
                raise ValueError('bounded_track_queue_required')
        except Exception:
            with self._lock:
                if epoch != self._epoch: return 'cancelled'
                self._clear()
            return 'unavailable'
        with self._lock:
            if epoch != self._epoch or not self._allowed(): return 'cancelled'
        return self._commit(epoch, queue)

    def next(self, epoch=None):
        with self._lock:
            if epoch is not None and epoch != self._epoch: return 'cancelled'
            if not self._allowed(): return 'blocked'
            if len(self._queue) < 2: return self.stop()
            queue = self._queue[1:]
            self._epoch += 1
            epoch = self._epoch
            self._loading = True
            self._playing = False
            try: self.player.stop()
            except Exception:
                self._clear()
                return 'unavailable'
        return self._commit(epoch, queue)

    def _playback_action(self, action):
        if not self._allowed(): return 'blocked'
        if not self._queue or self._loading: return 'inactive'
        try:
            getattr(self.player, action)()
            self._playing = action == 'resume'
            return 'playing' if self._playing else 'paused'
        except Exception:
            self._clear()
            return 'unavailable'

    def pause(self):
        with self._lock:
            self._manual_pause = True
            return self._playback_action('pause')

    def resume(self):
        with self._lock:
            self._manual_pause = False
            # Explicit continue also closes the music pause for a conversation.
            self._conversation = False
            return self._playback_action('resume')

    def conversation_started(self):
        with self._lock:
            self._conversation = True
            if self._playing: return self._playback_action('pause')
            return 'inactive'

    def conversation_finished(self):
        with self._lock: self._conversation = False

    def tick(self):
        with self._lock:
            if (self._queue and not self._loading and not self._playing and
                    not self._conversation and not self._manual_pause and self._allowed()):
                return self._playback_action('resume')
            return 'idle'

    def set_volume(self, percent):
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError('bounded_digital_volume_required')
        with self._lock:
            try: self.player.volume(percent)
            except Exception:
                self._clear()
                return 'unavailable'
        return 'volume'
