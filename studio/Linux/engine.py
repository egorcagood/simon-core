"""Local actions and private, short-lived inference for Simon Studio."""
import http.client
import random
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess as sp
import tempfile
from threading import Lock
import time
from urllib.parse import urlsplit

from installer.voice import Conversation, Recognizer, is_stop_command

BASE = Path(__file__).resolve().parent
PROFILE = Path.home()/".config"/"simon-studio-linux"/"profile.json"
KINDS = ("Сайт", "Steam", "Громкость", "Программа")

def normalize(text):
    return " ".join(re.sub(r"[,!?;:.]+", " ", text.casefold().replace("ё","е")).split())

CALCS=("/usr/bin/gnome-calculator","/usr/bin/kcalc","/usr/bin/mate-calc","/usr/bin/galculator","/usr/bin/xcalc")
def calculator():
    return next((n for n in CALCS if os.access(n,os.X_OK)),CALCS[0])

_last={}
def spoken(r):
    if not r.get("shuffle"):return r["reply"] or "Готово."
    group="yt" if r["target"]=="https://www.youtube.com/" else ("calc" if r["target"] in CALCS else "other")
    pool={"yt":["Ютуб открыт. Один ролик, да? Я запомнил.","Открываю Ютуб. Моргнёшь — уже утро.","Ютуб открыт. Увидимся через три часа."],
          "calc":["Калькулятор открыт. Думаю, пальцев бы хватило.","Калькулятор открыт. Считай, пока есть что.","Открыл калькулятор. С тебя проценты."],
          "other":["Готово, кожаный.","Сделано. С тебя кофе.","Готово. Что бы ты без меня делал?"]}[group]
    _last[group]=random.choice([x for x in pool if x!=_last.get(group)])
    return _last[group]

def linked(p,verb):
    from link import COMMANDS
    if verb not in COMMANDS:return None
    for r in p["rules"]:
        names=list(map(normalize,r["phrase"].split(",")))
        if COMMANDS[verb] not in names and not (verb=="WATCH" and "ютуб" in names):continue
        if not r["enabled"]:return None
        if verb in ("MONEY","MATH"):
            if r["kind"]!="Программа" or r["target"] not in CALCS:return None
        elif r["kind"]!="Сайт" or r["target"]!="https://www.youtube.com/":return None
        return action(r["kind"],r["target"]),spoken(r)

def defaults():
    return dict(persona="Ты Саймон, робот в коробке. Отвечай кратко по-русски, с доброй иронией.",
                rules=[dict(phrase="ютуб, открой ютуб", kind="Сайт", target="https://www.youtube.com/", reply="Открываю Ютуб.", enabled=True),
                       dict(phrase="игра", kind="Steam", target="730", reply="Запускаю игру.", enabled=False),
                       dict(phrase="пора деградировать",kind="Сайт",target="https://www.youtube.com/",reply="Открываю Ютуб.",shuffle=True,enabled=True),
                       dict(phrase="пора считать деньги",kind="Программа",target=calculator(),reply="Калькулятор открыт. Думаю, пальцев бы хватило.",enabled=True),
                       dict(phrase="открой калькулятор",kind="Программа",target=calculator(),reply="Калькулятор открыт.",enabled=True)])

def action(kind, target):
    if not target or len(target)>1024 or any(ord(x)<32 for x in target):
        raise ValueError("Проверьте поле действия.")
    if kind=="Сайт":
        url=urlsplit(target)
        if url.scheme=="https" and url.hostname and url.username is None and not re.search(r"[\s\\]",target):
            return ["/usr/bin/xdg-open",target]
    if kind=="Steam" and re.fullmatch(r"[1-9][0-9]{0,9}",target):
        return ["/usr/bin/xdg-open","steam://rungameid/"+target]
    if kind=="Громкость" and re.fullmatch(r"[0-9]{1,3}",target) and int(target)<=100:
        return ["/usr/bin/pactl","set-sink-volume","@DEFAULT_SINK@",str(int(target))+"%"]
    if kind=="Программа" and Path(target).is_absolute():
        return [target]
    raise ValueError("Нужен HTTPS-адрес, номер игры, число 0–100 или полный путь к программе.")

def validate(p):
    seen=set()
    if (not isinstance(p,dict) or not isinstance(p.get("persona"),str)
            or not 1<=len(p["persona"].strip())<=800 or not isinstance(p.get("rules"),list)
            or len(p["rules"])>100):
        raise ValueError("Проверьте описание характера и число команд.")
    for rule in p["rules"]:
        if not isinstance(rule,dict) or not all(isinstance(rule.get(k),str)
                                                 for k in ("phrase","kind","target","reply")):
            raise ValueError("Проверьте поля команды.")
        if type(rule.get("shuffle",False)) is not bool or type(rule.get("enabled")) is not bool or len(rule["reply"])>180:
            raise ValueError("Ответ должен быть короче 181 символа.")
        action(rule["kind"],rule["target"])
        for phrase in rule["phrase"].split(","):
            word=normalize(phrase)
            if not word or len(word)>100 or word in seen or is_stop_command(word) or word.split()[0] in ("саймон","сайман"):
                raise ValueError("Введите уникальную фразу без имени и команды остановки.")
            seen.add(word)
    # Make sure Tk can represent all the saved labels and text.
    json.dumps(p,ensure_ascii=False).encode("utf-8")
    return p

def plan(p,text):
    if re.fullmatch(r"(?:открой|включи|запусти|покажи) (?:юту|ютю|ютуб|ютюб|ютьюб|ютуп|ютюп|ю туб|youtube)",text):
        if not any(text in map(normalize,r["phrase"].split(",")) for r in p["rules"]):return linked(p,"WATCH")
    for rule in p["rules"]:
        if rule["enabled"] and text in map(normalize,rule["phrase"].split(",")):
            return action(rule["kind"],rule["target"]),spoken(rule)

def read(path):
    if not path.exists():
        return defaults()
    return validate(json.loads(path.read_text(encoding="utf8")))

def write(path,p):
    validate(p)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=path.parent,delete=False) as tmp:
        json.dump(p,tmp,ensure_ascii=False)
    os.replace(tmp.name,path)

def terminate(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=1)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()

class Model:
    def __init__(self, root=BASE):
        self.root=root
        self.proc=None
        self.lock=Lock()

    def stop(self):
        with self.lock:
            proc,self.proc=self.proc,None
        terminate(proc)

    @staticmethod
    def request(port,key,path,data=None):
        conn=http.client.HTTPConnection("127.0.0.1",port,timeout=90 if data else 2)
        try:
            conn.request("POST" if data else "GET",path,json.dumps(data).encode() if data else None,
                         {"Authorization":"Bearer "+key,"Content-Type":"application/json"})
            response=conn.getresponse()
            if response.status!=200:
                raise OSError("Model unavailable")
            return json.loads(response.read(65536))
        finally:
            conn.close()

    def reply(self,persona,messages,cancel):
        with self.lock:
            if cancel.is_set():
                return ""
            if self.proc is None or self.proc.poll() is not None:
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1",0))
                    self.port=sock.getsockname()[1]
                self.key=secrets.token_hex(32)
                engine=self.root/"engine"
                self.proc=sp.Popen([str(engine/"llama-server"),"-m",str(self.root/"qwen.gguf"),
                    "--host","127.0.0.1","--port",str(self.port),"--offline","--no-webui",
                    "--parallel","1","--ctx-size","3072","--threads","4","--log-disable","-ngl","0"],
                    stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,cwd=engine,
                    env={"LLAMA_API_KEY":self.key,"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
            proc,key,port=self.proc,self.key,self.port
        for _ in range(300):
            if cancel.is_set():
                return ""
            if proc.poll() is not None:
                raise OSError("Engine exited")
            try:
                self.request(port,key,"/health")
                break
            except (OSError,http.client.HTTPException):
                cancel.wait(.15)
        else:
            raise TimeoutError
        if cancel.is_set() or proc.poll() is not None:
            return ""
        result=self.request(port,key,"/v1/chat/completions",{
            "messages":[{"role":"system","content":persona}]+messages,
            "max_tokens":150,"temperature":0.55})
        return result["choices"][0]["message"]["content"].strip()[:550]
