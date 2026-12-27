"""One live session. Capture, cancellation and audio pacing stay on one thread."""
from functools import partial
import fcntl
import math
import os
import select
import socket
import struct
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from steve.config import Settings
from steve.providers import OpenAIChat
from . import setup, station, voice, studio_link


def provider_for(secret):
    if not secret:
        return None
    return OpenAIChat(Settings(llm="openai", model="gpt-4o-mini", timeout=12,
                      base_url="https://api.openai.com/v1", allow_remote=True,
                      region_supported=True, conversation_style="sarcastic",
                      speech_whole_reply=True, speech_brief_reply=True,
                      max_requests=100, max_output_tokens=100),
                      api_key=secret)


def ready():
    notify = os.environ.get("NOTIFY_SOCKET")
    if notify:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
            client.sendto(b"READY=1", "\0"+notify[1:] if notify.startswith("@") else notify)
    print("Саймон подключён. Скажите «Саймон», затем «Который час?».", flush=True)


def exact(stream, size):
    data = bytearray()
    deadline = time.monotonic()+10
    while len(data)<size:
        left = deadline-time.monotonic()
        if left<=0 or not select.select([stream],[],[],left)[0]:
            raise TimeoutError("Нет кадров звука.")
        chunk = os.read(stream.fileno(),size-len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return bytes(data)


def close_child(p):
    if p.stdin:
        try:
            p.stdin.close()
        except OSError:
            pass
    if not p.stdin:
        p.terminate()
    try:
        p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    if p.stdout:
        p.stdout.close()


class Link:
    def __init__(self, capture, output=None):
        self.capture, self.output = capture, output
        self.sent = False
        self.last_beat = 0

    def read(self):
        if self.output:
            return b"\0"+exact(self.capture.stdout,640)
        return exact(self.capture.stdout,641)

    def write(self, pcm):
        if self.output:
            data = pcm or bytes(3840)
            stream = self.output.stdin
        else:
            stream = self.capture.stdin
            if pcm:
                data = b"P"+pcm
            elif self.sent:
                data = b"E"
            elif time.monotonic()-self.last_beat>1:
                data = b"H"
            else:
                return
            self.sent = bool(pcm)
            self.last_beat = time.monotonic()
        if not select.select([],[stream],[],2)[1]:
            raise TimeoutError("Нет связи с плеером.")
        stream.write(data)
        stream.flush()


@contextmanager
def connect(cfg):
    processes = []
    try:
        if cfg["model"] == "lite2":
            remote = station.launch(cfg["alias"], "lite2", (setup.ROOT/"audio").read_bytes(), cfg["agent"])
            processes.append(remote)
            yield Link(remote)
        elif cfg["model"]=="computer" and cfg["mode"]=="pc":
            common = ["-q","-t","raw","-f","S16_LE","--buffer-time=100000"]
            mic = subprocess.Popen(["arecord",*common,"-c","1","-r","16000"],stdout=subprocess.PIPE)
            processes.append(mic)
            player = subprocess.Popen(["aplay",*common,"-c","2","-r","48000"],stdin=subprocess.PIPE)
            processes.append(player)
            yield Link(mic,player)
        else:
            raise ValueError("Неверный аудиопрофиль.")
    finally:
        for process in reversed(processes):
            close_child(process)


def generate(turn, provider, zone, active, studio_allowed=False):
    if not active():
        return None
    reply = studio_link.answer(turn[1],active) if studio_allowed else None
    if not active():
        return None
    if reply is None:
        reply = voice.answer(turn[1],turn[2],provider,zone)
    if not active():
        return None
    return reply, voice.synth(reply)


CUE = b"".join(struct.pack("<hh", *([int(2000*math.sin(i*math.pi/30))]*2)) for i in range(3840))


def session(link, recognizer, provider, zone, pool):
    s = voice.Conversation()
    pending = None
    sound = memoryview(b"")
    turn = None
    reply = ""
    notified = False
    blocked = False
    guard = 0
    try:
        while True:
            packet = link.read()
            if len(packet)!=641 or packet[0] not in (0,1):
                raise ValueError("Ошибка формата аудио.")
            if packet[0]:
                if not blocked:
                    s.cancel()
                    recognizer.reset()
                    if pending:
                        pending.cancel()
                    pending = turn = None
                    sound = memoryview(b"")
                    blocked = True
                link.write(b"")
                continue
            blocked = False
            if not notified:
                ready()
                notified = True
            now = time.monotonic()
            text = recognizer.feed(packet[1:]) if now>=guard else None
            event = s.hear(text,now) if text else None
            if event == "stop":
                if pending:
                    pending.cancel()
                pending = turn = None
                sound = memoryview(b"")
                recognizer.reset()
                guard = now+0.2
            elif event == "":
                sound = memoryview(CUE)
            elif event is not None:
                turn = event
                def active(ident=turn[0]):
                    return s.busy and s.generation==ident
                pending = pool.submit(partial(generate,studio_allowed=s.studio_allowed),turn,provider,zone,active)
            if pending and pending.done():
                result = pending.result()
                pending = None
                if result and turn and turn[0]==s.generation:
                    reply, audio = result
                    sound = memoryview(audio)
            if sound:
                link.write(bytes(sound[:3840]).ljust(3840,b"\0"))
                sound = sound[3840:]
                if not sound and turn and not pending:
                    s.finish(turn,reply,time.monotonic())
                    turn = None
                    recognizer.reset()
                    guard = time.monotonic()+0.25
            else:
                link.write(b"")
    finally:
        s.cancel()
        if pending:
            pending.cancel()
        recognizer.reset()


def run():
    cfg = setup.config()
    with (setup.ROOT/"private/run.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        setup.verify(setup.ROOT/"libvosk.so",cfg["library"])
        provider = provider_for((setup.ROOT/"private/key").read_text())
        with voice.Recognizer(setup.ROOT) as rec, ThreadPoolExecutor(max_workers=2) as pool:
            failures = 0
            while True:
                started = time.monotonic()
                try:
                    with connect(cfg) as link:
                        session(link,rec,provider,cfg["zone"],pool)
                except (EOFError, BrokenPipeError, TimeoutError):
                    if time.monotonic()-started > 30:
                        failures = 0
                    failures += 1
                    if failures>=3 or cfg["model"]!="lite2":
                        raise
                    print("Связь прервалась. Повторно проверяю устройство.",flush=True)
                    time.sleep(3)
