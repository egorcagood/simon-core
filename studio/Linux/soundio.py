"""Private, opt-in Linux audio. Called from workers, never the Tk event loop."""
from contextlib import closing, contextmanager
import json
import math
import re
from select import select
import struct
import subprocess as sp
from threading import Event, Lock, Thread
from time import monotonic

from engine import BASE, Recognizer


ERRORS = {
    "mic-missing": "Нет программы записи. Проверьте установку Simon Studio.",
    "mic-open": "Не удалось открыть микрофон. Проверьте доступ и выберите другой вход.",
    "mic-timeout": "Микрофон не передаёт звук. Переподключите его и повторите проверку.",
    "mic-stream": "Запись прервалась. Проверьте подключение микрофона и включите его снова.",
    "mic-silent": "Почти тишина. Включите микрофон, прибавьте уровень входа и скажите несколько слов.",
    "model": "Не загрузилась модель распознавания Vosk. Проверьте установку Simon Studio.",
    "recognizer": "Сбой распознавания Vosk. Попробуйте снова включить микрофон.",
    "tts": "Не удалось создать голос. Проверьте установку русского голоса eSpeak NG.",
    "output": "Не удалось воспроизвести звук. Выберите другой выход в настройках.",
}


class AudioError(OSError):
    def __init__(self, code):
        self.code = code
        super().__init__(ERRORS[code])


def code_for(message):
    return next((k for k, v in ERRORS.items() if message == v), None)


def valid_device(device):
    return isinstance(device, str) and (device in ("default", "alsa") or (
        re.fullmatch(r"pulse:[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,255}", device) is not None
        and not device.endswith(".monitor")))


def _choices(kind):
    choices = {"default": "По умолчанию"}
    try:
        raw = sp.run(["/usr/bin/pactl", "--format=json", "list", kind],
                     stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.DEVNULL, check=True, timeout=2).stdout
        entries = json.loads(raw)
    except (OSError, sp.SubprocessError, ValueError):
        entries = []
    for row in entries if isinstance(entries, list) else ():
        if not isinstance(row, dict):
            continue
        props = row.get("properties") or {}
        key = "pulse:" + str(row.get("name") or "")
        if not valid_device(key) or key in choices or not isinstance(props, dict):
            continue
        if kind == "sources" and (props.get("device.class") == "monitor"
                or row.get("monitor_of_sink") not in (None, "n/a", -1, 4294967295, "4294967295")):
            continue
        name = " ".join(str(row.get("description") or row["name"]).split())[:85]
        label = name
        number = 1
        while label in choices.values() or label == "Через ALSA":
            number += 1
            label = f"{name} ({number})"
        choices[key] = label
    choices["alsa"] = "Через ALSA"
    return list(choices.items())


def devices():
    return _choices("sources"), _choices("sinks")


def _routes(device, recording):
    # A user-selected microphone or speaker must never fall back to another one.
    if not valid_device(device):
        raise AudioError("mic-open" if recording else "output")
    if device != "alsa":
        cmd = (["/usr/bin/parec", "--raw", "--format=s16le", "--rate=16000",
                "--channels=1", "--latency-msec=60", "--process-time-msec=20"]
               if recording else ["/usr/bin/paplay"])
        if device != "default":
            cmd.append("--device=" + device[6:])
        yield cmd
    if device in ("alsa", "default"):
        yield (["/usr/bin/arecord", "-q", "-t", "raw", "-f", "S16_LE", "-c", "1",
                "-r", "16000"] if recording else ["/usr/bin/aplay", "-q"])


@contextmanager
def _child(args, **kw):
    with closing_process_pipes(args, kw) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=.35)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()


@contextmanager
def closing_process_pipes(args, kw):
    proc = sp.Popen(args, stderr=sp.DEVNULL, **kw)
    try:
        yield proc
    finally:
        for pipe in (proc.stdout, proc.stdin):
            if pipe is not None:
                pipe.close()


def _frames(device, cancel, on_start=None):
    """16 kHz, s16le mono. Pipe read boundaries do not match Vosk frames."""
    failure = "mic-missing"
    for args in _routes(device, True):
        if cancel.is_set():
            return
        started = False
        try:
            with _child(args, stdin=sp.DEVNULL, stdout=sp.PIPE, bufsize=0) as proc:
                while not cancel.is_set():
                    frame = bytearray()
                    deadline = monotonic() + 4
                    while len(frame) < 640:
                        if cancel.is_set():
                            return
                        if monotonic() >= deadline:
                            raise AudioError("mic-timeout")
                        if not select([proc.stdout], [], [], .08)[0]:
                            continue
                        if cancel.is_set():
                            return
                        chunk = proc.stdout.read(640-len(frame))
                        if not chunk:
                            raise AudioError("mic-stream" if started else "mic-open")
                        frame.extend(chunk)
                    if cancel.is_set():
                        return
                    if not started:
                        started = True
                        if on_start is not None:
                            on_start(proc)
                    yield bytes(frame)
            return
        except OSError as exc:
            if cancel.is_set():
                return
            if started:
                raise AudioError(exc.code if isinstance(exc, AudioError) else "mic-stream") from None
            if isinstance(exc, AudioError):
                failure = exc.code
            elif not isinstance(exc, FileNotFoundError):
                failure = "mic-open"
    if not cancel.is_set():
        raise AudioError(failure)


def test_mic(device, cancel, level=None):
    """Collect levels for three seconds. Only the current frame is held."""
    peak = total = 0
    start = monotonic()
    with closing(_frames(device, cancel)) as frames:
        for count, frame in enumerate(frames, 1):
            values = struct.unpack("<320h", frame)
            power = sum(v*v for v in values)
            high = max(map(abs, values))
            peak = max(peak, high)
            total += power
            if level and count % 5 == 0:
                level(math.isqrt(power//320), high)
            if cancel.is_set():
                return None
            if count == 150:
                rms = math.isqrt(total//48000)
                if peak < 120 or rms < 15:
                    raise AudioError("mic-silent")
                return rms, peak
            if monotonic()-start > 10:
                raise AudioError("mic-timeout")
    return None


def _model():
    try:
        return Recognizer(BASE)
    except Exception:
        raise AudioError("model") from None


def _decode(rec, data):
    try:
        return rec.feed(data)
    except Exception:
        raise AudioError("recognizer") from None


def check_model(cancel):
    if cancel.is_set():
        return False
    with _model() as rec:
        _decode(rec, bytes(640))
    return not cancel.is_set()


_WAKE_SECONDS = 7


class _WakeWindow:
    """Cancel the pipe reader and stop capture even if native Vosk stalls."""
    def __init__(self, cancel):
        self.cancel = cancel
        self.deadline = None
        self.done = Event()
        self.guard = None

    def is_set(self):
        return self.cancel.is_set() or (self.deadline is not None and monotonic() >= self.deadline)

    def start(self, proc):
        self.deadline = monotonic() + _WAKE_SECONDS
        guard = Thread(target=self._watch, args=(proc,), daemon=True)
        try:
            guard.start()
        except RuntimeError:
            raise AudioError("mic-stream") from None
        self.guard = guard

    def _watch(self, proc):
        while not self.done.wait(max(0, min(.08, self.deadline - monotonic()))):
            if self.is_set():
                try:
                    proc.kill()
                except OSError:
                    # The normal child cleanup still checks and reaps it.
                    pass
                return

    def close(self):
        self.done.set()
        if self.guard is not None:
            self.guard.join()


def test_wake(device, cancel, ready=None) -> bool:
    """Report only a standalone name. Never pass speech to the conversation."""
    if cancel.is_set():
        return False
    with _model() as rec, closing(_WakeWindow(cancel)) as stop:
        with closing(_frames(device, stop, stop.start)) as frames:
            for count, frame in enumerate(frames, 1):
                if count == 1 and ready is not None and not stop.is_set():
                    try:
                        ready()
                    except Exception:
                        raise AudioError("mic-stream") from None
                if stop.is_set():
                    return False
                words = _decode(rec, frame)
                if stop.is_set():
                    return False
                if words is not None and not isinstance(words, str):
                    raise AudioError("recognizer")
                if words and words.strip().casefold() in ("саймон", "сайман"):
                    return True
                # Cap buffered audio as well as elapsed time (50 frames/s).
                if count >= _WAKE_SECONDS * 50:
                    return False
    return False


class MicSession(Event):
    """set() ends capture. invalidate() cancels only pre-STOP speech."""
    def __init__(self):
        super().__init__()
        self._epoch = 0
        self._epoch_lock = Lock()

    @property
    def epoch(self):
        with self._epoch_lock:
            return self._epoch

    def invalidate(self):
        with self._epoch_lock:
            self._epoch += 1


def listen(events, off, device="default"):
    if off.is_set():
        return
    try:
        with _model() as rec, closing(_frames(device, off)) as frames:
            session = off if isinstance(off, MicSession) else None
            epoch = session.epoch if session else None
            ready = False
            while not off.is_set():
                # Only this worker may touch Vosk. Never hold a lock across
                # capture or native decoding: Esc must return immediately.
                if session and epoch != session.epoch:
                    epoch = session.epoch
                    try:
                        rec.reset()
                    except Exception:
                        raise AudioError("recognizer") from None
                frame = next(frames, None)
                if frame is None or off.is_set():
                    break
                if session and epoch != session.epoch:
                    continue
                words = _decode(rec, frame)
                if off.is_set():
                    break
                if not ready:
                    events.put(("mic", off, "Скажите «Саймон» или «Саймон, который час?»"))
                    ready = True
                if words and (not session or epoch == session.epoch):
                    # Preserve the original epoch even if STOP races queue.put().
                    events.put(("heard", off, (epoch, words) if session else words))
    except Exception as exc:
        if not off.is_set():
            msg = str(exc) if isinstance(exc, AudioError) else ERRORS["mic-stream"]
            events.put(("mic-error", off, msg))


def _send(args, data, cancel, timeout, capture=False):
    # On Python 3.10–3.13 retrying communicate(None) after a partial stdin
    # write can strand the tail in the parent. Send once and cancel separately.
    if cancel.is_set():
        return
    with _child(args, stdin=sp.PIPE, stdout=sp.PIPE if capture else sp.DEVNULL) as proc:
        done = Event()
        def watch():
            while not done.wait(.025):
                if cancel.is_set():
                    try:
                        proc.terminate()
                        if not done.wait(.2) and proc.poll() is None:
                            proc.kill()
                    except OSError:
                        pass
                    return
        watcher = Thread(target=watch, daemon=True)
        try:
            watcher.start()
        except RuntimeError as exc:
            raise OSError() from exc
        try:
            output, _ = proc.communicate(data, timeout=timeout)
            if cancel.is_set():
                return
            if proc.returncode:
                raise OSError()
            return output
        except sp.TimeoutExpired:
            if not cancel.is_set():
                raise OSError() from None
        finally:
            done.set()
            watcher.join()


def speak(text, cancel, device="default"):
    if cancel.is_set():
        return
    try:
        wav = _send(["/usr/bin/espeak-ng", "-v", "ru", "-s", "155", "--stdout", "--stdin"],
                    text.encode(), cancel, 10, True)
        if cancel.is_set():
            return
        if not wav or not wav.startswith(b"RIFF"):
            raise OSError()
    except OSError:
        raise AudioError("tts") from None
    for args in _routes(device, False):
        if cancel.is_set():
            return
        started = monotonic()
        try:
            _send(args, wav, cancel, 180)
            return
        except OSError:
            # Only retry a startup failure. A late retry can replay speech.
            if monotonic() - started >= .5:
                break
    if not cancel.is_set():
        raise AudioError("output")
