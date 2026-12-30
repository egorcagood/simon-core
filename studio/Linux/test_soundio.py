"""Audio regression tests with pipes and in-memory PCM only. No real devices."""
import io
import json
from queue import Queue
from subprocess import TimeoutExpired
import sys
from threading import Event, Thread, Timer, get_ident
import unittest
from unittest.mock import patch, Mock, MagicMock

import soundio as audio


def child(data=b""):
    proc = Mock()
    proc.stdout = io.BytesIO(data)
    proc.returncode = 0
    proc.poll.return_value = None
    proc.communicate.return_value = (data, None)
    return proc


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.off = Event()
        self.start = patch.object(audio.sp, "Popen").start()
        self.wait = patch.object(audio, "select", return_value=([1], [], [])).start()
        self.addCleanup(patch.stopall)

    def test_device_names_and_monitors(self):
        source = [
            {"name": "mic.monitor"}, {"name": "sink", "monitor_of_sink": 0},
            {"name": "source", "properties": {"device.class": "monitor"}},
            {"name": "a", "description": "USB", "monitor_of_sink": "n/a"},
            {"name": "b", "description": "USB", "monitor_of_sink": 4294967295},
            {"name": "bad\nname"}, {"name": "a"}]
        sink = [{"name": "bluez_output.studio.1", "description": "Station"}]
        with patch.object(audio.sp, "run", side_effect=[
                Mock(stdout=json.dumps(rows).encode()) for rows in (source, sink)]) as run:
            mics, speakers = audio.devices()
        self.assertEqual(len(run.call_args_list), 2)
        self.assertEqual([x for x, _ in mics], ["default", "pulse:a", "pulse:b", "alsa"])
        self.assertEqual(len({n for _, n in mics}), 4)
        self.assertIn(("pulse:bluez_output.studio.1", "Station"), speakers)

    def test_no_server(self):
        with patch.object(audio.sp, "run", side_effect=OSError):
            for choices in audio.devices():
                self.assertEqual([k for k, _ in choices], ["default", "alsa"])

    def test_invalid_selection(self):
        for bad in (None, {}, "", "pulse:-a", "pulse:$(id)", "pulse:a\n", "pulse:foo.monitor"):
            self.assertFalse(audio.valid_device(bad))
            with self.assertRaises(audio.AudioError):
                audio.test_mic(bad, self.off)
        self.start.assert_not_called()

    def test_short_reads_concatenate_before_recognition(self):
        proc = child()
        proc.stdout.read = Mock(side_effect=[b'a'*80, b'b'*3, b'c'*557, b''])
        self.start.return_value = proc
        rec = MagicMock()
        rec.__enter__.return_value = rec
        rec.feed.return_value = 'стоп'
        events = Queue()
        with patch.object(audio, "Recognizer", return_value=rec):
            audio.listen(events, self.off, "pulse:USB")
        rec.feed.assert_called_once_with(b'a'*80 + b'b'*3 + b'c'*557)
        self.assertIn("--device=USB", self.start.call_args.args[0])
        self.assertEqual(events.get_nowait()[0], "mic")
        self.assertEqual(events.get_nowait(), ("heard", self.off, 'стоп'))
        self.assertEqual(audio.code_for(events.get_nowait()[2]), "mic-stream")
        proc.terminate.assert_called_once()

    def test_stop_marks_queued_words_stale_without_switching_off(self):
        off = audio.MicSession()
        self.start.return_value = child(bytes(640))
        events = Queue()
        with patch.object(audio, "Recognizer") as constructor:
            constructor.return_value.__enter__.return_value.feed.return_value = "саймон открой ютуб"
            audio.listen(events, off, "alsa")
        self.assertEqual(events.get_nowait()[0], "mic")
        old = off.epoch
        off.invalidate()
        off.invalidate()
        self.assertEqual(off.epoch, old + 2)
        self.assertEqual(events.get_nowait(), ("heard", off, (old, "саймон открой ютуб")))
        self.assertFalse(off.is_set())
        off.set()
        self.assertTrue(off.is_set())

    def test_stop_during_decode_resets_in_worker_before_fresh_wake(self):
        off = audio.MicSession()
        events = Queue()
        entered, resume = Event(), Event()
        calls = []
        self.start.return_value = child(b'a'*640 + b'b'*640)
        def decode(frame):
            calls.append(("decode", get_ident()))
            if frame.startswith(b'a'):
                entered.set()
                resume.wait(2)
                return "саймон открой ютуб"
            return "саймон"
        with patch.object(audio, "Recognizer") as constructor:
            rec = constructor.return_value.__enter__.return_value
            rec.feed.side_effect = decode
            rec.reset.side_effect = lambda: calls.append(("reset", get_ident()))
            worker = Thread(target=audio.listen, args=(events, off, "alsa"))
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                off.invalidate()
                rec.reset.assert_not_called()
            finally:
                resume.set()
                worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(calls, [(kind, worker.ident) for kind in ("decode", "reset", "decode")])
        self.assertEqual([v for k, _, v in events.queue if k == "heard"], [(off.epoch, "саймон")])
        self.assertEqual(self.start.call_count, 1)

    def test_stop_mid_frame_discards_partial_input(self):
        off = audio.MicSession()
        events = Queue()
        proc = self.start.return_value = child()
        fragments = iter((b'a'*320, b'b'*320, b'c'*640, b''))
        def read(size):
            data = next(fragments)
            if data.startswith(b'b'):
                off.invalidate()
            return data
        proc.stdout.read = read
        with patch.object(audio, "Recognizer") as constructor:
            rec = constructor.return_value.__enter__.return_value
            rec.feed.return_value = "саймон"
            audio.listen(events, off, "alsa")
        rec.reset.assert_called_once_with()
        rec.feed.assert_called_once_with(b'c'*640)
        self.assertEqual(events.get_nowait()[0], "mic")
        self.assertEqual(events.get_nowait(), ("heard", off, (off.epoch, "саймон")))
        self.assertEqual(self.start.call_count, 1)

    def test_model_and_decoder_errors(self):
        with patch.object(audio, "Recognizer", side_effect=OSError("private name")):
            with self.assertRaises(audio.AudioError) as caught:
                audio.check_model(self.off)
            self.assertEqual(caught.exception.code, "model")
            self.assertNotIn("private", str(caught.exception))
            self.start.assert_not_called()
        rec = MagicMock()
        rec.__enter__.return_value = rec
        rec.feed.side_effect = ValueError()
        self.start.return_value = child(bytes(640))
        events = Queue()
        with patch.object(audio, "Recognizer", return_value=rec):
            audio.listen(events, self.off, "alsa")
        self.assertEqual(audio.code_for(list(events.queue)[-1][2]), "recognizer")
        self.start.return_value.terminate.assert_called_once()

    def test_check_model_without_recording(self):
        with patch.object(audio, "Recognizer") as constructor:
            self.assertTrue(audio.check_model(self.off))
            constructor.return_value.__enter__.return_value.feed.assert_called_once_with(bytes(640))
        self.start.assert_not_called()

    def test_wake_loaded_and_streaming_before_ready_returns_only_boolean(self):
        for wake in ("Саймон", "сайман"):
            proc = child(bytes(640*4))
            proc.stdout.read = Mock(wraps=proc.stdout.read)
            self.start.return_value = proc
            with patch.object(audio, "Recognizer") as constructor:
                recognizer = constructor.return_value.__enter__.return_value
                recognizer.feed.side_effect = ["я саймон", None, wake]
                ready = Mock(side_effect=lambda: self.assertEqual(proc.stdout.read.call_count, 1))
                self.assertIs(audio.test_wake("pulse:mic", self.off, ready), True)
                ready.assert_called_once()
                constructor.return_value.__exit__.assert_called_once()
                self.assertEqual(recognizer.feed.call_count, 3)
            proc.terminate.assert_called_once()

    def test_wake_bounded_ignored_commands_and_confusables(self):
        self.start.return_value = child(bytes(640*351))
        with patch.object(audio, "Recognizer") as constructor:
            rec = constructor.return_value.__enter__.return_value
            rec.feed.side_effect = ["саймон открой браузер", "саймона", "стоп"]+[None]*347+["саймон"]
            self.assertIs(audio.test_wake("alsa", self.off), False)
            self.assertEqual(rec.feed.call_count, 350)
        self.start.return_value.terminate.assert_called_once()

    def test_wake_cancelled_after_ready(self):
        self.start.return_value = child(bytes(640))
        with patch.object(audio, "Recognizer") as constructor:
            self.assertIs(audio.test_wake("alsa", self.off, self.off.set), False)
            constructor.return_value.__enter__.return_value.feed.assert_not_called()
        self.start.return_value.terminate.assert_called_once()

    def test_wake_cancelled_before_start_or_during_decode(self):
        self.off.set()
        with patch.object(audio, "Recognizer") as constructor:
            self.assertIs(audio.test_wake("alsa", self.off), False)
            constructor.assert_not_called()
            self.start.assert_not_called()
            self.off.clear()
            self.start.return_value = child(bytes(640))
            rec = constructor.return_value.__enter__.return_value
            rec.feed.side_effect = lambda frame: self.off.set() or "саймон"
            self.assertIs(audio.test_wake("alsa", self.off), False)
        self.start.return_value.terminate.assert_called_once()

    def test_wake_decoder_failure_is_private(self):
        self.start.return_value = child(bytes(640))
        with patch.object(audio, "Recognizer") as constructor:
            rec = constructor.return_value.__enter__.return_value
            rec.feed.side_effect = ValueError("private phrase")
            with self.assertRaises(audio.AudioError) as caught:
                audio.test_wake("alsa", self.off)
        self.assertEqual(caught.exception.code, "recognizer")
        self.assertNotIn("private", str(caught.exception))
        self.start.return_value.terminate.assert_called_once()

    def test_wake_ready_failure_does_not_expose_callback_details(self):
        self.start.return_value = child(bytes(640))
        with patch.object(audio, "Recognizer") as constructor:
            ready = Mock(side_effect=RuntimeError("private details"))
            with self.assertRaises(audio.AudioError) as caught:
                audio.test_wake("alsa", self.off, ready)
            constructor.return_value.__enter__.return_value.feed.assert_not_called()
        self.assertNotIn("private", str(caught.exception))
        self.start.return_value.terminate.assert_called_once()

    def test_wake_failure_before_ready(self):
        ready = Mock()
        self.start.return_value = child()
        with patch.object(audio, "Recognizer"):
            with self.assertRaises(audio.AudioError) as caught:
                audio.test_wake("alsa", self.off, ready)
        self.assertEqual(caught.exception.code, "mic-open")
        ready.assert_not_called()

    def test_wake_walls_out_on_slow_recognizer(self):
        self.start.return_value = child(bytes(640*2))
        now = [0]
        def delayed(frame):
            now[0] += 7.1
            return "саймон"
        with patch.object(audio, "Recognizer") as constructor, patch.object(audio, "monotonic", lambda: now[0]):
            rec = constructor.return_value.__enter__.return_value
            rec.feed.side_effect = delayed
            self.assertIs(audio.test_wake("alsa", self.off), False)
            self.assertEqual(rec.feed.call_count, 1)
        self.start.return_value.terminate.assert_called_once()

    def test_wake_timeout_during_select_skips_next_pipe_read(self):
        now = [0]
        proc = child(bytes(640*2))
        proc.stdout.read = Mock(wraps=proc.stdout.read)
        self.start.return_value = proc
        def wait(*args):
            now[0] += 3 if not proc.stdout.read.called else .1
            return [1], [], []
        self.wait.side_effect = wait
        with patch.object(audio, "Recognizer") as constructor, patch.object(audio, "monotonic", lambda: now[0]):
            rec = constructor.return_value.__enter__.return_value
            def slow(frame):
                now[0] = 9.95
            rec.feed.side_effect = slow
            self.assertIs(audio.test_wake("alsa", self.off), False)
            rec.feed.assert_called_once()
            self.assertEqual(self.wait.call_count, 2)
            proc.stdout.read.assert_called_once()
        proc.terminate.assert_called_once()

    def test_wake_capture_stops_during_blocked_decode(self):
        stopped = Event()
        proc = child(bytes(640))
        self.start.return_value = proc
        proc.kill.side_effect = stopped.set
        with patch.object(audio, "Recognizer") as constructor, patch.object(audio, "_WAKE_SECONDS", .15):
            rec = constructor.return_value.__enter__.return_value
            rec.feed.side_effect = lambda frame: stopped.wait(2) and "саймон"
            self.assertIs(audio.test_wake("alsa", self.off), False)
        self.assertTrue(stopped.is_set())
        rec.feed.assert_called_once()

    def test_cancel_during_read(self):
        self.start.return_value = child(bytes(640))
        def cancel(*args):
            self.off.set()
            return [], [], []
        self.wait.side_effect = cancel
        self.assertIsNone(audio.test_mic("default", self.off))
        self.start.return_value.terminate.assert_called_once()
        self.assertEqual(self.start.call_count, 1)

    def test_deadline_and_reaping(self):
        proc = child()
        proc.wait.side_effect = [TimeoutExpired("capture", 1), 0]
        self.start.return_value = proc
        self.wait.return_value = ([], [], [])
        with patch.object(audio, "monotonic", side_effect=[0, 0, 5, 10, 15, 20]):
            with self.assertRaises(audio.AudioError) as caught:
                audio.test_mic("pulse:mic", self.off)
        self.assertEqual(caught.exception.code, "mic-timeout")
        proc.kill.assert_called_once()
        self.assertEqual(proc.wait.call_count, 2)

    def test_explicit_mic_never_falls_back(self):
        self.start.return_value = child()
        with self.assertRaises(audio.AudioError) as caught:
            audio.test_mic("pulse:gone", self.off)
        self.assertEqual(caught.exception.code, "mic-open")
        self.assertEqual(self.start.call_count, 1)

    def test_alsa_fallback_and_levels(self):
        proc = child(b'\x00\x04'*48000)
        self.start.side_effect = [child(), proc]
        levels = []
        self.assertEqual(audio.test_mic("default", self.off, lambda r,p:levels.append((r,p))), (1024,1024))
        self.assertEqual(levels[-1], (1024,1024))
        self.assertEqual(self.start.call_args.args[0][0], "/usr/bin/arecord")
        proc.terminate.assert_called_once()

    def test_missing_and_silent(self):
        self.start.side_effect = FileNotFoundError()
        with self.assertRaises(audio.AudioError) as e:
            audio.test_mic("default", self.off)
        self.assertEqual(e.exception.code, "mic-missing")
        self.start.side_effect = None
        self.start.return_value = child(bytes(96000))
        with self.assertRaises(audio.AudioError) as e:
            audio.test_mic("alsa", self.off)
        self.assertEqual(e.exception.code, "mic-silent")

    def test_speech_target_and_stop(self):
        synth, player = child(b'RIFF'+bytes(120)), child()
        self.start.side_effect = [synth, player]
        audio.speak("стоп", self.off, "pulse:sink")
        self.assertIn("--device=sink", self.start.call_args.args[0])
        self.assertEqual(synth.communicate.call_args.args[0], "стоп".encode())
        self.off.set()
        audio.speak("test", self.off)
        self.assertEqual(self.start.call_count, 2)

    def test_stop_during_playback(self):
        synth, player = child(b'RIFF'+bytes(120)), child()
        self.start.side_effect = [synth, player]
        def interrupt(*args, **kwargs):
            self.off.set()
            raise TimeoutExpired("speaker", .05)
        player.communicate.side_effect = interrupt
        audio.speak("отмена", self.off)
        player.terminate.assert_called_once()
        self.assertEqual(self.start.call_count, 2)

    def test_no_fallback_to_unwanted_output(self):
        self.start.side_effect = [child(b'RIFF'+bytes(120)), OSError("private sink name")]
        with self.assertRaises(audio.AudioError) as e:
            audio.speak("test", self.off, "pulse:phones")
        self.assertEqual(e.exception.code, "output")
        self.assertNotIn("private", str(e.exception))
        self.assertEqual(self.start.call_count, 2)

    def test_no_replay_after_late_error(self):
        now = [0]
        def fail(*args, **kwargs):
            now[0] += 3
            raise OSError()
        player = child()
        player.communicate.side_effect = fail
        self.start.side_effect = [child(b'RIFF'+bytes(120)), player, child()]
        with patch.object(audio, "monotonic", lambda:now[0]), self.assertRaises(audio.AudioError):
            audio.speak("test", self.off)
        self.assertEqual(self.start.call_count, 2)

    def test_alsa_speaker_fallback_after_immediate_failure(self):
        self.start.side_effect = [child(b'RIFF'+bytes(120)), FileNotFoundError(), child()]
        audio.speak("test", self.off)
        self.assertEqual(self.start.call_args.args[0][0], "/usr/bin/aplay")


class PipeTests(unittest.TestCase):
    def test_cancel_stops_synthetic_recorder_while_decoder_is_busy(self):
        # A real pipe and child process with generated silence and no hardware.
        cmd = [sys.executable, "-c", "import os,time;os.write(1,bytes(640));time.sleep(5)"]
        off = Event()
        children = []
        popen = audio.sp.Popen
        def start(*args, **kwargs):
            children.append(popen(*args, **kwargs))
            return children[-1]
        def blocked(frame):
            off.set()
            children[0].wait(timeout=2)
            return "саймон"
        with patch.object(audio, "_routes", return_value=[cmd]), \
                patch.object(audio.sp, "Popen", side_effect=start), \
                patch.object(audio, "Recognizer") as constructor:
            rec = constructor.return_value.__enter__.return_value
            rec.feed.side_effect = blocked
            self.assertIs(audio.test_wake("alsa", off), False)
        rec.feed.assert_called_once()
        self.assertIsNotNone(children[0].returncode)
        self.assertTrue(children[0].stdout.closed)

    def test_subprocess_retry_does_not_duplicate_input(self):
        cmd = [sys.executable, "-c", "import sys,time;time.sleep(.15);print(len(sys.stdin.buffer.read()))"]
        self.assertEqual(audio._send(cmd, bytes(400000), Event(), 5, True).strip(), b"400000")

    def test_subprocess_cancel_reaps_player(self):
        cmd = [sys.executable, "-c", "import time;time.sleep(5)"]
        off = Event()
        children = []
        popen = audio.sp.Popen
        def start(*args, **kwargs):
            children.append(popen(*args, **kwargs))
            return children[-1]
        timer = Timer(.1, off.set)
        timer.start()
        try:
            with patch.object(audio.sp, "Popen", side_effect=start):
                audio._send(cmd, bytes(400000), off, 2)
        finally:
            timer.cancel()
        self.assertIsNotNone(children[0].returncode)
        self.assertTrue(children[0].stdin.closed)


if __name__ == "__main__":
    unittest.main()
