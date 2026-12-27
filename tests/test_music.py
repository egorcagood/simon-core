import threading
import unittest

from steve.music import MusicController, MusicIntent, Track, parse_music_command


class Player:
    def __init__(self): self.events = []
    def start(self, url, epoch): self.events.append(('start', url, epoch))
    def stop(self): self.events.append(('stop',))
    def pause(self): self.events.append(('pause',))
    def resume(self): self.events.append(('resume',))
    def volume(self, percent): self.events.append(('volume', percent))


class Provider:
    def select(self, intent): return (Track('1'), Track('2'))
    def resolve(self, track): return 'https://storage.mds.yandex.net/music/' + track.id


class MusicTests(unittest.TestCase):
    def controller(self, provider=None):
        p = Player()
        c = MusicController(provider or Provider(), p)
        c.set_muted(False)
        return c, p

    def test_exact_music_intents_and_bounded_queries(self):
        for text in ('включи мою волну', 'Включи мою волну, пожалуйста!'):
            self.assertEqual(parse_music_command(text), MusicIntent('wave'))
        self.assertEqual(parse_music_command('включи Кизару'), MusicIntent('query', 'кизару'))
        self.assertEqual(parse_music_command('включи трек Привет'), MusicIntent('query', 'привет', 'track'))
        self.assertEqual(parse_music_command('включи исполнителя Кизару'), MusicIntent('query', 'кизару', 'artist'))
        for text in ('не включай музыку', 'как включить музыку', 'включи свет', 'что значит стоп',
                     'включи', 'включи ' + 'а' * 201, '[громче]', 'включи https://example.org'):
            self.assertIsNone(parse_music_command(text), text)
        self.assertEqual(parse_music_command('стоп'), MusicIntent('stop'))

    def test_start_uses_bounded_queue_and_stale_EOS_cannot_advance(self):
        c, p = self.controller()
        self.assertEqual(c.select(MusicIntent('wave')), 'playing')
        old = p.events[-1][2]
        c.select(MusicIntent('query', 'кизару'))
        current = p.events[-1][2]
        before = list(p.events)
        self.assertEqual(c.next(old), 'cancelled')
        self.assertEqual(p.events, before)
        self.assertEqual(c.next(current), 'playing')
        self.assertTrue(p.events[-1][1].endswith('/2'))
        # Each playback gets its own generation, including two tracks of one queue.
        self.assertNotEqual(p.events[-1][2], current)
        self.assertEqual(c.next(current), 'cancelled')
        self.assertEqual(c.next(p.events[-1][2]), 'stopped')
        self.assertFalse(c.active)

    def test_late_resolution_never_restarts_after_stop_mute_disconnect_or_replace(self):
        for action in ('stop', 'mute', 'disconnect', 'replace'):
            entered = threading.Event(); release = threading.Event()
            class Slow(Provider):
                def resolve(self, track):
                    if threading.current_thread().name == 'slow-select':
                        entered.set(); release.wait(2)
                    return super().resolve(track)
            c, p = self.controller(Slow()); results = []
            t = threading.Thread(target=lambda:results.append(c.select(MusicIntent('wave'))), name='slow-select')
            t.start(); self.assertTrue(entered.wait(1))
            if action == 'mute': c.set_muted(True)
            elif action == 'replace': c.select(MusicIntent('query', 'новое'))
            else: getattr(c, action)()
            before = list(p.events); release.set(); t.join(2)
            self.assertFalse(t.is_alive()); self.assertEqual(results, ['cancelled'])
            self.assertEqual(p.events, before)

    def test_conversation_pause_resume_and_manual_pause_are_distinct(self):
        c, p = self.controller(); c.select(MusicIntent('wave'))
        c.conversation_started(); self.assertEqual(p.events[-1], ('pause',))
        c.tick(); self.assertEqual(p.events[-1], ('pause',))
        c.conversation_finished(); c.tick(); self.assertEqual(p.events[-1], ('resume',))
        c.pause(); c.conversation_started(); c.conversation_finished(); c.tick()
        self.assertEqual(p.events[-1], ('pause',))
        self.assertEqual(c.resume(), 'playing')
        c.conversation_started(); c.set_muted(True); c.conversation_finished(); c.tick()
        self.assertEqual(p.events[-1], ('stop',)); self.assertFalse(c.active)
        c.set_muted(False); c.tick(); self.assertEqual(p.events[-1], ('stop',))

    def test_failures_and_unknown_mute_never_start_or_raise_provider_secrets(self):
        class Bad(Provider):
            def select(self, intent): raise RuntimeError('SECRET TOKEN')
        c, p = self.controller(Bad())
        self.assertEqual(c.select(MusicIntent('wave')), 'unavailable')
        self.assertFalse(c.active)
        c = MusicController(Provider(), p)
        self.assertEqual(c.select(MusicIntent('wave')), 'blocked')
        class TooMany(Provider):
            def select(self, intent): return tuple(Track(str(i)) for i in range(26))
        c, p = self.controller(TooMany()); self.assertEqual(c.select(MusicIntent('wave')), 'unavailable')
        self.assertFalse(any(e[0] == 'start' for e in p.events))

    def test_player_failure_invalidates_queue_and_volume_is_bounded(self):
        c, p = self.controller(); c.select(MusicIntent('wave'))
        c.set_volume(100); self.assertEqual(p.events[-1], ('volume', 100))
        for bad in (-1, 101, True, 50.5):
            with self.assertRaises(ValueError): c.set_volume(bad)
        p.pause = lambda:(_ for _ in ()).throw(RuntimeError('secret URI'))
        self.assertEqual(c.pause(), 'unavailable'); self.assertFalse(c.active)

    def test_track_identifiers_and_metadata_have_safe_repr(self):
        for bad in ('../1', '', '1;whoami', True):
            with self.assertRaises(ValueError): Track(bad)
        self.assertNotIn('private title', repr(Track('1:2', 'private title')))
        self.assertNotIn('private query', repr(MusicIntent('query', 'private query')))

    def test_provider_iterable_is_consumed_only_to_queue_limit_plus_one(self):
        consumed=[]
        class Oversize(Provider):
            def select(self,intent):
                for i in range(10000):
                    consumed.append(i)
                    yield Track(str(i))
        c,p=self.controller(Oversize())
        self.assertEqual(c.select(MusicIntent('wave')),'unavailable')
        self.assertEqual(len(consumed),26)
