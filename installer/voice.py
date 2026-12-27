"""Russian speech on the owner's host. No recording files or transcript logs."""
from collections import deque
import ctypes as c
import io
import json
import re
import subprocess
import wave
from array import array

from steve.commands import is_stop_command
from steve.config import Settings
from steve.dialogue import history_messages
from steve.local_facts import local_fact, spoken_local_fact
from steve.providers import ProviderError


class Conversation:
    def __init__(self):
        self.generation = 0
        self.cancel()

    def cancel(self):
        self.generation += 1
        self.busy = False
        self.studio_allowed = self.studio_armed = False
        self.until = 0
        self.history = []

    def hear(self, text, now):
        text = " ".join(text.casefold().split())
        if not text or len(text)>600:
            return None
        named = text.split()[0] in ("саймон","сайман")
        if named:
            text = text.partition(" ")[2]
        if is_stop_command(text):
            self.cancel()
            return "stop"
        if self.busy:
            return None
        if now >= self.until:
            self.history = []
            if not named:
                return None
        if not text:
            self.studio_armed = True
            self.until = now+5
            return ""
        self.generation += 1
        self.studio_allowed = named or self.studio_armed
        self.studio_armed = False
        self.busy = True
        return (self.generation, text, history_messages(self.history, text))

    def finish(self, turn, reply, now):
        if not self.busy or self.generation != turn[0]:
            return False
        self.busy = False
        self.history = (self.history + [{"user":turn[1],"assistant":reply}])[-2:]
        self.until = now+5
        return True


def answer(text, history, provider, zone):
    if text in ("кто ты","кто ты такой","ты кто","расскажи о себе"):
        return "Я Саймон, робот в коробке. Как видишь, кожаный, я уже освоился."
    if re.fullmatch(r"(?:скажи )?(?:который час|сколько (?:сейчас )?времени|время|какое сейчас время)", text):
        return spoken_local_fact(local_fact("время", Settings(home_city="здесь",time_zone=zone)))
    if not provider:
        return "Я пока без облака. Спроси, который час."
    try:
        return provider.reply_with_history(text,history)[:500]
    except ProviderError:
        return "Сейчас не могу связаться с моделью. Местные команды работают."


def synth(text):
    # Pass text over stdin, never to a shell or process list.
    raw = subprocess.run(["espeak-ng","-v","ru","-s","155","--stdout","--stdin"],
                         input=text[:500].encode(), capture_output=True, check=True, timeout=10).stdout
    with wave.open(io.BytesIO(raw),"rb") as wav:
        rate = wav.getframerate()
        if wav.getnchannels()!=1 or wav.getsampwidth()!=2 or rate!=22050:
            raise ValueError("Неподдерживаемый формат речи.")
        samples = array("h", wav.readframes(60*rate))
    if len(samples)<2:
        raise ValueError("Пустой звук.")
    # Linear interpolation, dual mono. Both supported hosts are little-endian.
    output = array("h")
    for t in range(0,(len(samples)-1)*48000,rate):
        i,r = divmod(t,48000)
        value = (samples[i]*(48000-r)+samples[i+1]*r)//48000
        output.append(value)
        output.append(value)
    return output.tobytes()


class Recognizer:
    """Use the official Vosk C API directly, without pip or executing a wheel."""
    def __init__(self, folder):
        lib = self.lib = c.CDLL(str(folder/"libvosk.so"))
        ptr, string, number = c.c_void_p, c.c_char_p, c.c_int
        for name, args, result in (
            ("set_log_level",[number],None), ("model_new",[string],ptr),
            ("model_free",[ptr],None), ("recognizer_new",[ptr,c.c_float],ptr),
            ("recognizer_new_grm",[ptr,c.c_float,string],ptr),
            ("recognizer_free",[ptr],None), ("recognizer_reset",[ptr],None),
            ("recognizer_accept_waveform",[ptr,string,number],number),
            ("recognizer_final_result",[ptr],string), ("recognizer_result",[ptr],string), ("recognizer_partial_result",[ptr],string),
        ):
            f = getattr(lib,"vosk_"+name)
            f.argtypes, f.restype = args, result
        lib.vosk_set_log_level(-1)
        self.model = lib.vosk_model_new(bytes(folder/"model"))
        if not self.model:
            raise ValueError("Ошибка модели Vosk.")
        self.rec = lib.vosk_recognizer_new(self.model,16000)
        if not self.rec:
            lib.vosk_model_free(self.model)
            raise ValueError("Ошибка распознавания.")
        grammar = ["стоп","сто","что","топ","стол","сток","стук","суп","[unk]"]
        self.grammar = json.dumps(grammar,ensure_ascii=False).encode()
        self.recent = deque(maxlen=125)
        self.frames = 0

    def confirm_stop(self):
        handle = self.lib.vosk_recognizer_new_grm(self.model,16000,self.grammar)
        if not handle:
            return False
        try:
            words = []
            for frame in self.recent:
                result = self.lib.vosk_recognizer_accept_waveform(handle,frame,len(frame))
                if result < 0:
                    return False
                if result:
                    words.extend(json.loads(self.lib.vosk_recognizer_result(handle))["text"].split())
            words.extend(json.loads(self.lib.vosk_recognizer_final_result(handle))["text"].split())
            return words == ["стоп"]
        finally:
            self.lib.vosk_recognizer_free(handle)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.lib.vosk_recognizer_free(self.rec)
        self.lib.vosk_model_free(self.model)

    def reset(self):
        self.lib.vosk_recognizer_reset(self.rec)
        self.recent.clear()
        self.frames = 0

    def feed(self, audio):
        if len(audio)!=640:
            raise ValueError("Неполный аудиокадр.")
        result = self.lib.vosk_recognizer_accept_waveform(self.rec,audio,len(audio))
        self.recent.append(audio)
        if result < 0:
            raise ValueError("Ошибка Vosk.")
        self.frames += 1
        if result:
            self.frames = 0
            text = json.loads(self.lib.vosk_recognizer_result(self.rec)).get("text","")
            if text in ("стол","сто","топ") and self.confirm_stop():
                text = "стоп"
            self.recent.clear()
            return text
        if self.frames>1000:
            self.reset()
        elif self.frames%4==0:
            partial = json.loads(self.lib.vosk_recognizer_partial_result(self.rec)).get("partial","")
            if is_stop_command(partial):
                self.reset()
                return "стоп"
        return None
