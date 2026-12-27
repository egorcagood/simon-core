"""Simon Studio for Linux. Microphone input is opt-in on every launch."""
from copy import deepcopy
from queue import Queue, Empty
import subprocess as sp
from threading import Thread, Event
from select import select
from time import monotonic
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from link import listen as listen_link
from engine import (linked, BASE, PROFILE, KINDS, Model, Conversation, Recognizer, action,
                    plan, read, write, normalize, terminate, is_stop_command)

INK, PANEL, TEXT, MINT, HINT = "#12151d","#202633","#f1f4fa","#8cf0ce","#b1bece"

def job(fn,*args):
    Thread(target=fn,args=args,daemon=True).start()

def listen(events,off):
    capture=None
    try:
        with Recognizer(BASE) as rec:
            if off.is_set():
                return
            capture=sp.Popen(["/usr/bin/arecord","-q","-t","raw","-f","S16_LE","-c","1","-r","16000"],
                             stdout=sp.PIPE,stderr=sp.DEVNULL,bufsize=0)
            events.put(("mic",off,"Скажите «Саймон» или «Саймон, который час?»"))
            while not off.is_set():
                if not select([capture.stdout],[],[],.1)[0]:
                    continue
                words=rec.feed(capture.stdout.read(640))
                if words:
                    events.put(("heard",off,words))
    except Exception:
        events.put(("mic-error",off,"Проверьте устройство записи по умолчанию в настройках звука."))
    finally:
        terminate(capture)

def speak(text,cancel):
    audio=sp.run(["/usr/bin/espeak-ng","-v","ru","-s","155","--stdout","--stdin"],
                 input=text.encode(),stdout=sp.PIPE,stderr=sp.DEVNULL,check=True,timeout=10)
    if cancel.is_set():
        return
    player=sp.Popen(["/usr/bin/aplay","-q"],stdin=sp.PIPE,stderr=sp.DEVNULL)
    try:
        chunk=audio.stdout
        while not cancel.is_set():
            try:
                player.communicate(chunk,timeout=.05)
                if player.returncode:
                    raise OSError
                return
            except sp.TimeoutExpired:
                chunk=None
    finally:
        terminate(player)

class Studio:
    def __init__(self,w,profile=PROFILE):
        self.w,self.path,self.p=w,profile,read(profile)
        self.session,self.model,self.q=Conversation(),Model(),Queue()
        self.off,self.cancel=None,Event()
        w.title("Simon Studio   ·   Linux   /   α 02")
        w.geometry("890x590")
        w.minsize(720,505)
        w.configure(bg=INK)
        w.option_add("*Font","{DejaVu Sans} 10")
        style=ttk.Style(w)
        style.theme_use("clam")
        style.configure(".",background=INK,foreground=TEXT,borderwidth=0)
        style.configure("TButton",background=PANEL,padding=(13,9))
        style.map("TButton",background=[("active","#384258")])
        style.configure("Go.TButton",background=MINT,foreground=INK)
        style.map("Go.TButton",background=[("active","#baffea")])
        style.configure("TNotebook.Tab",padding=(16,10),background=INK,foreground=HINT)
        style.map("TNotebook.Tab",background=[("selected",PANEL)],foreground=[("selected",MINT)])
        style.configure("TEntry",fieldbackground=PANEL,insertcolor=TEXT,padding=9)
        style.configure("TCheckbutton",indicatorbackground=PANEL)
        style.map("TCheckbutton",background=[("active",PANEL)],indicatorbackground=[("selected",MINT)])
        style.map("TCombobox",fieldbackground=[("readonly",PANEL)],foreground=[("readonly",TEXT)])
        top=ttk.Frame(w)
        top.pack(fill="x",padx=22,pady=16)
        ttk.Label(top,text="Simon Studio",font=("DejaVu Sans",19,"bold")).pack(side="left")
        self.mic=ttk.Button(top,text="Включить микрофон",command=self.toggle)
        self.mic.pack(side="right")
        ttk.Button(top,text="Стоп  ·  Esc",command=self.stop).pack(side="right",padx=8)
        self.status=tk.StringVar(value="Микрофон выключен. Попробуйте написать «Который час?»")
        ttk.Label(w,textvariable=self.status,foreground=MINT).pack(side="bottom",anchor="w",padx=24,pady=14)
        tabs=ttk.Notebook(w)
        tabs.pack(expand=True,fill="both",padx=22)
        chat,edit,settings=[ttk.Frame(tabs,padding=12) for _ in range(3)]
        for page,title in zip((chat,edit,settings),("Диалог","Команды","Характер и голос")):
            tabs.add(page,text=title)
        send=ttk.Frame(chat)
        send.pack(side="bottom",fill="x",pady=(12,0))
        self.entry=ttk.Entry(send)
        self.entry.pack(side="left",expand=True,fill="x")
        self.entry.bind("<Return>",self.send)
        ttk.Button(send,text="Отправить",style="Go.TButton",command=self.send).pack(side="right",padx=(8,0))
        self.log=tk.Text(chat,bg=PANEL,fg=TEXT,borderwidth=0,wrap="word",padx=20,pady=16,height=6,state="disabled")
        self.log.tag_configure("name",foreground=MINT)
        self.log.pack(fill="both",expand=True)
        self.line("Саймон","Я робот в коробке. Время и команды работают сразу. Для первого свободного вопроса мне понадобится немного времени на загрузку модели.")
        self.idx=None
        left=ttk.Frame(edit)
        left.pack(side="left",fill="y",padx=(0,18))
        ttk.Button(left,text="+  Новая команда",command=lambda:self.select(None)).pack(fill="x",pady=(0,8))
        self.lst=tk.Listbox(left,width=22,bg=PANEL,fg=TEXT,selectbackground=MINT,selectforeground=INK,
                            borderwidth=0,highlightthickness=0,exportselection=False)
        self.lst.pack(expand=True,fill="both")
        self.lst.bind("<<ListboxSelect>>",lambda e:self.select(self.lst.curselection()[0]) if self.lst.curselection() else None)
        form=ttk.Frame(edit)
        form.pack(side="left",fill="both",expand=True)
        self.fields={}
        for key,title in (("phrase","Фразы через запятую, без «Саймон»"),("kind","Действие"),
                          ("target","HTTPS-адрес, номер игры Steam, громкость 0–100 или путь"),
                          ("reply","Что ответить после запуска")):
            ttk.Label(form,text=title,foreground=HINT).pack(anchor="w",pady=(7,4))
            row=ttk.Frame(form)
            row.pack(fill="x")
            var=self.fields[key]=tk.StringVar()
            if key=="kind":
                field=ttk.Combobox(row,textvariable=var,state="readonly",values=KINDS)
            else:
                field=ttk.Entry(row,textvariable=var)
            field.pack(side="left",fill="x",expand=True)
            if key=="target":
                ttk.Button(row,text="Файл…",command=self.choose).pack(side="right")
        self.shuffle=tk.BooleanVar()
        ttk.Checkbutton(form,text="Случайная реплика вместо своей",variable=self.shuffle).pack(anchor="w")
        self.active=tk.BooleanVar()
        ttk.Checkbutton(form,text="Команда включена",variable=self.active).pack(anchor="w",pady=4)
        ttk.Button(form,text="Сохранить",style="Go.TButton",command=self.save).pack(side="left",anchor="n")
        ttk.Button(form,text="Удалить",command=self.remove).pack(side="right",anchor="n")
        self.reload()
        self.link_off=self.link_proc=None
        self.link_button=ttk.Button(settings,text="Подключить свой сервер",command=self.link_toggle)
        self.link_button.pack(anchor="w")
        ttk.Label(settings,text="SSH-профиль simon-studio. С сервера доступны только YouTube и Калькулятор.",foreground=HINT).pack(anchor="w",pady=6)
        self.voice=tk.BooleanVar(value=True)
        ttk.Checkbutton(settings,text="Озвучивать ответы  ·  eSpeak NG, русский",variable=self.voice).pack(anchor="w")
        ttk.Label(settings,text="Характер для свободного разговора с Qwen",foreground=HINT).pack(anchor="w",pady=(24,8))
        self.bio=tk.Text(settings,bg=PANEL,fg=TEXT,insertbackground=TEXT,wrap="word",height=6,padx=12,pady=12,bd=0)
        self.bio.insert("1.0",self.p["persona"])
        self.bio.pack(fill="x")
        ttk.Button(settings,text="Сохранить характер",command=self.persona).pack(anchor="w",pady=12)
        ttk.Label(settings,text="Работает на этом компьютере. Микрофон включается вручную.\nКоманду может произнести любой человек рядом. Esc останавливает ответ.",foreground=HINT).pack(anchor="w")
        w.bind("<Escape>",lambda e:self.stop())
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.timer=w.after(40,self.poll)
        self.entry.focus_set()

    def reload(self):
        self.lst.delete(0,"end")
        for r in self.p["rules"]:
            self.lst.insert("end",("  ●  " if r["enabled"] else "  ○  ")+r["phrase"].split(",")[0])
        self.select(0 if self.p["rules"] else None)

    def select(self,i):
        self.idx=i
        self.lst.selection_clear(0,"end")
        if i is not None:
            self.lst.selection_set(i)
        rule=self.p["rules"][i] if i is not None else {"kind":"Сайт"}
        for k,v in self.fields.items():
            v.set(rule.get(k,""))
        self.shuffle.set(rule.get("shuffle",False))
        self.active.set(rule.get("enabled",False))

    def choose(self):
        name=filedialog.askopenfilename(title="Выберите исполняемый файл")
        if name:
            self.fields["target"].set(name)
            self.fields["kind"].set("Программа")

    def commit(self,p):
        try:
            write(self.path,p)
        except (ValueError,OSError) as e:
            messagebox.showerror("Не удалось сохранить",str(e))
            return
        self.p=p
        self.status.set("Сохранено на этом компьютере.")
        return True

    def persona(self):
        if self.commit(dict(self.p,persona=self.bio.get("1.0","end").strip())):
            self.stop()

    def save(self):
        p=deepcopy(self.p)
        r={k:v.get().strip() for k,v in self.fields.items()}
        r["enabled"]=self.active.get()
        r["shuffle"]=self.shuffle.get()
        index=self.idx
        if index is None:
            index=len(p["rules"])
            p["rules"].append(r)
        else:
            p["rules"][index]=r
        if self.commit(p):
            self.reload()
            self.select(index)

    def remove(self):
        if self.idx is not None and messagebox.askyesno("Команды","Удалить эту команду?"):
            p=deepcopy(self.p)
            del p["rules"][self.idx]
            if self.commit(p):
                self.reload()

    def line(self,name,value):
        self.log.configure(state="normal")
        self.log.insert("end",name+"    ","name")
        self.log.insert("end",value+"\n\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def toggle(self):
        if self.off:
            self.off.set()
            self.off=None
            self.mic.configure(text="Включить микрофон")
            self.stop()
        else:
            self.off=Event()
            self.status.set("Загружаю распознавание речи…")
            self.mic.configure(text="Выключить микрофон")
            job(listen,self.q,self.off)

    def stop(self):
        self.armed=0
        self.cancel.set()
        self.session.cancel()
        self.model.stop()
        self.status.set("Жду «Саймон»." if self.off else "Микрофон выключен.")

    def link_toggle(self):
        if self.link_off:
            self.link_off.set()
            self.link_off=None
            if self.link_proc and self.link_proc.poll() is None:self.link_proc.terminate()
            self.link_proc=None
            self.link_button.configure(text="Подключить свой сервер")
        else:
            self.link_off=Event()
            self.link_button.configure(text="Подключение…  ·  Отмена")
            job(listen_link,self.q,self.link_off)

    def link_event(self,kind,key,value):
        if key is not self.link_off:
            if kind=="link-proc" and value.poll() is None:value.terminate()
            return
        if kind=="link-proc":self.link_proc=value
        elif kind=="link-ready":self.link_button.configure(text="Сервер на связи  ·  Отключить")
        elif kind=="link-end":
            self.link_toggle()
            self.status.set("Связь закрыта. Проверьте SSH-профиль simon-studio.")
        elif kind=="link-action":
            verb,deadline,ready,result=value
            try:
                plan_for_link=linked(self.p,verb)
                if plan_for_link and monotonic()<deadline and self.link_proc and self.link_proc.poll() is None:
                    argv,reply=plan_for_link
                    sp.Popen(argv,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
                    result.append(reply)
                    self.line("Саймон",reply)
            except (ValueError,OSError):self.status.set("Не удалось запустить приложение.")
            finally:ready.set()

    def close(self):
        if self.link_off:self.link_toggle()
        self.w.after_cancel(self.timer)
        if self.off:
            self.off.set()
        self.stop()
        self.w.destroy()

    def send(self,event=None):
        text=self.entry.get().strip()
        if text and (not self.session.busy or is_stop_command(normalize(text).removeprefix("саймон "))):
            self.entry.delete(0,"end")
            self.hear(text,True)

    def hear(self,text,typed=False):
        words=normalize(text)
        if not words or len(text)>600:
            self.status.set("Введите короткий вопрос до 600 символов.")
            return
        named=words.split()[0] in ("саймон","сайман")
        if typed and not named:
            words="саймон "+words
        armed=typed or named or getattr(self,"armed",0)>monotonic()
        turn=self.session.hear(words,monotonic())
        if turn is None:
            return
        self.armed=0
        if turn=="stop":
            self.stop()
            return
        if turn=="":
            self.armed=monotonic()+5
            self.status.set("Слушаю  ·  5 секунд")
            self.w.bell()
            return
        self.line("Вы",text)
        self.cancel=Event()
        self.status.set("Готовлю ответ…")
        selected=plan(self.p,turn[1]) if armed else None
        job(self.respond,turn,selected,self.p["persona"],self.voice.get(),self.cancel)

    def respond(self,turn,selected,persona,voice,cancel):
        try:
            if cancel.is_set():
                return
            if selected:
                argv,reply=selected
                proc=sp.Popen(argv,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
                job(proc.wait)
            elif turn[1] in ("который час","время","сколько времени","сколько сейчас времени"):
                reply=datetime.now().strftime("Сейчас %H:%M.")
            else:
                messages=list(turn[2])+[dict(role="user",content=turn[1])]
                reply=self.model.reply(persona,messages,cancel) or "Попробуйте спросить ещё раз."
        except Exception:
            reply="Не удалось запустить действие. Проверьте путь." if selected else "Не удалось получить ответ Qwen. Проверьте доступную память и совместимость процессора."
        if cancel.is_set():
            return
        self.q.put(("reply",turn,reply))
        try:
            if voice:
                speak(reply,cancel)
            status="Готово"
        except Exception:
            status="Нет звука. Проверьте устройство вывода."
        self.q.put(("done",turn,(reply,status)))

    def poll(self):
        try:
            while True:
                kind,key,value=self.q.get_nowait()
                if kind.startswith("link-"):
                    self.link_event(kind,key,value)
                elif kind in ("heard","mic","mic-error"):
                    if self.off is not key:
                        continue
                    if kind=="heard":
                        self.hear(value)
                    else:
                        if kind=="mic-error":
                            self.toggle()
                        self.status.set(value)
                elif key[0]==self.session.generation:
                    if kind=="reply":
                        self.line("Саймон",value)
                    elif self.session.finish(key,value[0],monotonic()):
                        self.status.set(value[1]+("  ·  Микрофон включён" if self.off else "  ·  Микрофон выключен"))
        except Empty:
            pass
        if getattr(self,"armed",0) and self.armed<monotonic():
            self.armed=0
            self.status.set("Жду «Саймон»." if self.off else "Микрофон выключен.")
        self.timer=self.w.after(40,self.poll)

if __name__=="__main__":
    root=tk.Tk()
    try:
        Studio(root)
    except (OSError,ValueError,TypeError,AttributeError,KeyError):
        messagebox.showerror("Simon Studio","Ошибка профиля. Сохраните копию и переименуйте файл "+str(PROFILE))
        root.destroy()
    else:
        root.mainloop()
