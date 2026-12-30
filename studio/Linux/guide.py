"""First-run wizard. Tests never enter the conversation or action dispatcher."""
from threading import Event, Thread
import tkinter as tk
from tkinter import ttk

import helpdesk
import profiles
import setup_state
import soundio

MINT, HINT, TEXT, PANEL = "#8cf0ce", "#b1bece", "#f1f4fa", "#202633"
STEPS = ("Где отвечать", "Звук", "Микрофон", "Проверка имени")
ISSUES = ("start", "sound", "mic", "wake")
NEXT = ("Дальше  →", "Слышу, дальше  →", "Дальше  →", "Завершить")


def probe(kind, token, post, device, model, text, issue):
    """No Tk calls from a worker, no user-controlled program names."""
    try:
        if kind == "devices":
            result = soundio.devices()
        elif kind == "sound":
            soundio.speak("Привет! Я Саймон. Раз, два, три. Меня слышно?", token, device)
            result = True
        elif kind == "mic":
            result = soundio.test_mic(device, token, lambda rms, peak: post("level",peak))
        elif kind == "wake":
            result = soundio.test_wake(device, token, lambda: post("ready",None))
        elif kind == "qwen":
            result = bool(model.reply("Ответь одним словом.", [{"role":"user","content":"Скажи привет."}], token))
        elif kind == "help":
            def ask(prompt):
                return model.reply(helpdesk.SYSTEM, [{"role":"user", "content":prompt}], token)
            result = helpdesk.answer(text, issue, ask, token)
        else:
            return
        if not token.is_set():
            post(kind, result)
    except soundio.AudioError as exc:
        post("error",exc.code)
    except Exception:
        post("error", {"mic":"mic-stream", "sound":"output", "devices":"devices",
                       "wake":"recognizer"}.get(kind, "qwen"))


class Guide(ttk.Frame):
    def __init__(self, tabs, app):
        super().__init__(tabs, padding=(14, 8))
        self.app = app
        self.step = 0
        self.issue = ""
        self.token = None
        self.phase = ""
        self.in_help = False
        self.mode = tk.StringVar(value=app.audio["mode"])
        self.note = tk.StringVar()
        self.fresh = tk.BooleanVar(value=False)
        self.hint = tk.StringVar()
        self.saved = app.audio.copy()
        self.passed = False
        self.options = []
        self.rows = []
        self.mode.trace_add("write", self.mode_change)
        nav = ttk.Frame(self)
        nav.pack(side="bottom", fill="x", pady=(8,0))
        self.back_button = ttk.Button(nav, text="←  Назад", command=self.back)
        self.back_button.pack(side="left")
        self.skip = ttk.Button(nav, text="Только текст", command=self.skip_step)
        self.skip.pack(side="left",padx=6)
        self.next = ttk.Button(nav, command=self.advance,style="Go.TButton")
        self.next.pack(side="right")
        self.support = ttk.Button(nav,text="Помощь",command=self.help)
        self.support.pack(side="right",padx=6)
        # Keep navigation accessible with larger desktop fonts or a small screen.
        scroll = ttk.Scrollbar(self,orient="vertical")
        canvas = self.canvas = tk.Canvas(self, bg="#12151d", highlightthickness=0, width=1,height=1)
        def yview(a,b):
            if float(a)<=0 and float(b)>=1:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side="right",fill="y",before=canvas)
            scroll.set(a,b)
        canvas.configure(yscrollcommand=yview)
        scroll.configure(command=canvas.yview)
        canvas.pack(fill="both",expand=True)
        self.body = ttk.Frame(canvas, padding=(0, 6, 8, 0))
        slot = canvas.create_window((0,0),window=self.body,anchor="nw")
        def size(e):
            canvas.itemconfigure(slot,width=e.width)
            for label in self.rows:
                label.configure(wraplength=max(200,e.width-25))
        canvas.bind("<Configure>",size)
        self.body.bind("<Configure>",lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        for key, units in (("<Button-4>",-1),("<Button-5>",1)):
            self.bind_wheel(key,units)
        self.draw()

    def bind_wheel(self,key,units):
        def wheel(event):
            if (str(event.widget).startswith(str(self)+".")
                    and not isinstance(event.widget,ttk.Combobox)):
                self.canvas.yview_scroll(units,"units")
        self.app.w.bind(key,wheel,add="+")

    def label(self, msg, color=HINT, font=None, pad=(0,6)):
        kw = {"textvariable":msg} if isinstance(msg,tk.StringVar) else {"text":msg}
        if font:
            kw["font"] = ("DejaVu Sans",font,"bold")
        label = ttk.Label(self.body,foreground=color,justify="left",
                          wraplength=max(590,self.canvas.winfo_width()-25),**kw)
        label.pack(fill="x",pady=pad)
        self.rows.append(label)

    def row(self):
        row = ttk.Frame(self.body)
        row.pack(fill="x",pady=(3,6))
        return row

    def begin(self):
        self.cancel()
        self.issue = ""
        self.fresh.set(False)
        self.saved = self.app.audio.copy()
        self.mode.set(self.saved["mode"])
        self.step = 0
        self.in_help = self.passed = False
        self.draw()

    def mode_change(self,*_):
        if self.saved["mode"] != self.mode.get():
            self.saved.update(mode=self.mode.get(),sink="default")
            self.issue = ""
        self.hint.set("Ответы через динамики компьютера или наушники." if self.mode.get()=="pc"
                      else "Слушает микрофон компьютера. Ответы идут на колонку по Bluetooth.")

    def controls(self):
        busy = self.token is not None
        for widget in self.actions:
            widget.state(["disabled"] if busy else ["!disabled"])
        title = "Сбросить и продолжить" if not self.step and self.fresh.get() else NEXT[self.step]
        self.next.configure(text="Отменить" if busy else ("К настройке" if self.in_help else title))
        self.next.state(["!disabled"] if busy or self.in_help or self.step==0 or self.passed else ["disabled"])
        self.skip.configure(text="Без микрофона" if self.step>=2 else "Только текст")
        self.back_button.state(["!disabled"] if self.in_help or self.step else ["disabled"])
        self.support.state(["disabled"] if self.in_help else ["!disabled"])

    def draw(self):
        self.cancel()
        for child in self.body.winfo_children():
            child.destroy()
        self.canvas.yview_moveto(0)
        self.rows, self.actions = [], []
        self.note.set("")
        if self.in_help:
            self.label("ПОМОЩЬ   /   НА ЭТОМ КОМПЬЮТЕРЕ",MINT,9)
            self.label("Что не получается?",TEXT,17)
            self.label("Опишите проблему своими словами. Qwen поможет выбрать подсказку. Пароли здесь не нужны.")
            row = self.row()
            self.question = ttk.Entry(row)
            self.question.pack(side="left",expand=True,fill="x")
            self.question.bind("<Return>",lambda _:self.ask())
            ask = ttk.Button(row,text="Спросить",style="Go.TButton",command=self.ask)
            ask.pack(side="left",padx=(8,0))
            self.actions.extend([ask,self.question])
            self.question.focus_set()
            row = self.row()
            for title,topic in (("Не слышит","mic"),("Лайт 2","station"),("Bluetooth","bluetooth"),
                                ("Нейросеть","qwen"),("Стоп","stop")):
                button = ttk.Button(row,text=title,command=lambda t=topic:self.note.set(helpdesk.hint(t)))
                button.pack(side="left",padx=(0,6))
                self.actions.append(button)
            self.note.set(helpdesk.hint(self.issue or ("bluetooth" if self.step==1 and self.mode.get()!="pc"
                                                       else ISSUES[self.step])))
        else:
            rail = self.row()
            for i, title in enumerate(STEPS):
                rail.columnconfigure(i,weight=1,uniform="step")
                tk.Frame(rail,bg=MINT if i<=self.step else "#343e50",height=3).grid(row=0,column=i,sticky="ew",padx=(0,5))
                ttk.Label(rail,text=f"{i+1}  {title}",foreground=MINT if i==self.step else HINT,
                          font=("DejaVu Sans",9)).grid(row=1,column=i,sticky="w",pady=(5,3))
            if self.step==0:
                self.label("Где будет отвечать Саймон?",TEXT,17,pad=(8,8))
                self.label("Саймон и Qwen работают на компьютере без подписки и сервера.")
                self.mode_change()
                for key, title in setup_state.MODES.items():
                    b = ttk.Radiobutton(self.body,text=title,variable=self.mode,value=key)
                    b.pack(anchor="w",pady=2)
                    self.actions.append(b)
                self.label(self.hint,TEXT,pad=(5,4))
                self.reset_box = ttk.Checkbutton(self.body,variable=self.fresh,
                    text="Начать заново · удалить прежние настройки Саймона",command=self.controls)
                self.reset_box.pack(anchor="w",pady=(7,3))
                if self.app.path.exists() or self.app.audio_path.exists():
                    self.actions.append(self.reset_box)
                    self.label("Linux заменяет программу сам. Перед сбросом сохраню копию настроек.")
                else:
                    self.reset_box.state(["disabled"])
                    self.label("Linux заменяет программу сам. Прежних настроек нет.")
                row = self.row()
                self.test = ttk.Button(row,text="Проверить Qwen",command=lambda:self.run("qwen"))
                self.test.pack(side="left")
                self.actions.append(self.test)
                self.restore_button = None
                if profiles.latest(self.app.path):
                    self.restore_button = ttk.Button(row,text="Вернуть настройки",command=self.restore)
                    self.restore_button.pack(side="left",padx=8)
                    self.actions.append(self.restore_button)
            elif self.step in (1,2):
                out = self.step == 1
                self.label("Проверим, где слышен голос" if out else "Выберите микрофон компьютера",TEXT,17)
                bt = out and self.mode.get()!="pc"
                if bt:
                    start = ("Скажите «Алиса, включи Bluetooth». Без Wi-Fi на Лайт 2 четыре раза кратко нажмите кнопку микрофонов." if self.mode.get()=="lite"
                             else "Включите режим сопряжения на колонке.")
                    self.label(start+" Подключите колонку в Bluetooth Linux, обновите список и выберите её ниже.")
                elif out:
                    self.label("Выберите динамики или наушники. Убавьте громкость перед проверкой.")
                else:
                    self.label("Нажмите «Проверить» и говорите три секунды. Проверим уровень звука без сохранения записи.")
                row = self.row()
                if bt:
                    self.panel_button(row,"Bluetooth","bluetooth")
                self.panel_button(row,"Настройки звука","audio")
                update = ttk.Button(row,text="Обновить список",command=self.refresh)
                update.pack(side="left")
                self.actions.append(update)
                self.choose = ttk.Combobox(self.body,state="readonly")
                self.choose.pack(fill="x",pady=6,ipady=4)
                self.choose.bind("<<ComboboxSelected>>",lambda _:self.selected())
                self.actions.append(self.choose)
                if not out:
                    self.volume = ttk.Progressbar(self.body,maximum=100,mode="determinate")
                    self.volume.pack(fill="x",pady=4)
                self.button("Проверить звук" if out else "Проверить  ·  3 с","sound" if out else "mic")
                self.refresh()
            else:
                self.label("Узнаёт ли Саймон своё имя?",TEXT,17)
                self.label("Нажмите кнопку. Когда увидите «Говорите», скажите один раз «Саймон» и помолчите. "
                           "На проверку есть семь секунд. Тест не выполняет команды.")
                self.button("Проверить имя", "wake")
                self.label("После завершения откроется «Диалог». Нажмите «Включить микрофон» и скажите "
                           "«Саймон, который час?». Для остановки скажите «Стоп» или нажмите Esc.")
        self.label(self.note,MINT,pad=(6,4))
        self.controls()

    def panel_button(self,row,title,kind):
        def open_it():
            self.issue = "bluetooth" if kind=="bluetooth" else ISSUES[self.step]
            if setup_state.open_panel(kind):
                self.note.set("После выбора устройства нажмите «Обновить список».")
            else:
                self.note.set("Откройте раздел «"+("Bluetooth" if kind=="bluetooth" else "Звук")+
                              "» через меню Linux, затем обновите список.")
        b = ttk.Button(row,text=title,command=open_it)
        b.pack(side="left",padx=(0,6))
        self.actions.append(b)

    def button(self,title,kind):
        self.test = ttk.Button(self.body,text=title,command=lambda:self.run(kind))
        self.test.pack(anchor="w",pady=(4,6))
        self.actions.append(self.test)

    def help(self):
        self.fresh.set(False)
        self.in_help = True
        self.draw()

    def ask(self):
        text = self.question.get().strip()
        if 1<=len(text)<=400:
            self.run("help",text)
        else:
            self.note.set("Напишите короткий вопрос до 400 символов.")

    def refresh(self):
        self.passed = False
        self.options = []
        self.choose.set("")
        self.choose.configure(values=())
        self.run("devices")

    def selected(self):
        index = self.choose.current()
        if 0<=index<len(self.options):
            self.saved["sink" if self.step==1 else "source"] = self.options[index][0]
        self.passed = False
        self.issue = ""
        if self.step==2:
            self.volume.configure(value=0)
        self.note.set("")
        self.controls()

    def run(self,kind,text=""):
        if self.token is not None:
            return
        if kind in ("mic","sound") and self.choose.current()<0:
            self.note.set("Выберите устройство из списка или обновите его.")
            return
        if kind in ("mic","sound","wake"):
            self.passed = False
        self.note.set({"devices":"Обновляю список устройств…", "mic":"Говорите в микрофон…",
                       "sound":"Слушайте пробную фразу…", "wake":"Загружаю распознавание. Пока помолчите…",
                       "qwen":"Загружаю Qwen в память. Первый запуск может занять минуту.",
                       "help":"Ищу подсказку на компьютере…"}[kind])
        self.phase = kind
        token = self.token = Event()
        self.controls()
        queue = self.app.q
        device = self.saved["sink" if kind=="sound" else "source"]
        def post(event,data):
            if not token.is_set():
                queue.put(("guide",token,(event,data)))
        Thread(target=probe,args=(kind,token,post,device,self.app.model,text,self.issue or ISSUES[self.step]),
               daemon=True).start()

    def event(self,token,message):
        if token is not self.token or token.is_set():
            return
        kind, data = message
        if kind=="level":
            self.volume.configure(value=min(100,(data/32768)**0.5*180))
            return
        if kind=="ready":
            self.canvas.after_idle(lambda:self.canvas.yview_moveto(1))
            self.note.set("Говорите сейчас  ·  «Саймон»")
            return
        self.token = None
        if kind=="devices":
            self.options = data[1 if self.step==1 else 0]
            self.choose.configure(values=[label for _,label in self.options])
            device = self.saved["sink" if self.step==1 else "source"]
            self.issue = ""
            i = setup_state.selection(self.options,device)
            suggestion = ""
            if self.step==1 and self.mode.get()!="pc" and device=="default":
                # A suggestion is never paired, played to or persisted on its own.
                bt = [pos for pos,(key,label) in enumerate(self.options)
                      if key.startswith(("pulse:bluez_output.","pulse:bluez_sink."))
                      and (self.mode.get()=="bt" or any(word in label.casefold()
                           for word in ("yandex","яндекс","станция","station")))]
                if len(bt)==1:
                    i = bt[0]
                    self.saved["sink"] = self.options[i][0]
                    suggestion = "Нашёл похожее устройство. Проверьте название и нажмите «Проверить звук»."
                else:
                    self.issue = "bluetooth"
                    self.choose.set("")
                    i = -1
            if i>=0:
                self.choose.current(i)
                self.note.set(suggestion)
            elif self.issue=="bluetooth":
                self.note.set("Выберите колонку из списка. Если её нет, проверьте Bluetooth и обновите список.")
            else:
                self.note.set("Прежнее устройство недоступно. Подключите его или выберите другое.")
        elif kind=="error":
            self.issue = data
            if data=="qwen":
                self.note.set("Qwen не ответила. Закройте тяжёлые программы и повторите тест. Время и команды работают без неё.")
            else:
                self.note.set(soundio.ERRORS.get(data,"Проверка не удалась.")+" Откройте «Помощь».")
        elif kind=="help":
            self.note.set(data or "Остановлено.")
        elif kind=="qwen":
            self.issue = "" if data else "qwen"
            self.note.set("Qwen ответила на тестовый вопрос. Можно продолжать." if data else helpdesk.hint("qwen"))
        else:
            self.passed = bool(data)
            self.issue = "" if data else ISSUES[self.step]
            if kind=="sound":
                self.note.set("Слышите фразу из нужного динамика? Нажмите «Слышу, дальше». Если тихо, проверьте громкость.")
            elif kind=="mic":
                self.note.set("У микрофона есть сигнал. На следующем шаге проверим имя.")
            elif kind=="wake":
                self.note.set("Услышал «Саймон». Микрофон выключен до вашего нажатия." if data
                              else "Имя не распознано. Подойдите ближе к микрофону компьютера и повторите тест.")
        self.controls()
        self.canvas.after_idle(self.show_result)

    def show_result(self):
        if self.winfo_exists() and self.token is None and self.note.get():
            self.canvas.yview_moveto(1)

    def cancel(self):
        if self.token is not None:
            self.token.set()
            self.token = None
            if self.phase in ("qwen","help"):
                self.app.model.stop()
            self.note.set("Проверка остановлена.")
            self.controls()

    def back(self):
        if self.in_help:
            self.in_help = False
        elif self.step:
            self.step -= 1
            self.issue = ""
            self.passed = False
        self.draw()

    def restore(self):
        if self.app.replace_settings(restore=True):
            self.begin()
            self.note.set("Вернул прежние команды, характер и звук. Можно перейти в «Диалог».")

    def apply_choice(self):
        if not self.fresh.get():
            return True
        self.fresh.set(False)
        self.controls()
        if not self.app.replace_settings():
            return False
        self.saved = self.app.audio.copy()
        self.mode_change()
        return True

    def advance(self):
        if self.token is not None:
            self.cancel()
        elif self.in_help:
            self.back()
        elif not self.step or self.passed:
            if self.step==0 and not self.apply_choice():
                return
            if self.step==3:
                self.app.finish_setup(dict(self.saved,voice=True,done=True))
            else:
                self.step += 1
                self.issue = ""
                self.passed = False
                self.draw()

    def skip_step(self):
        if self.step>=2:
            self.cancel()
            self.app.finish_setup(dict(self.saved,voice=True,done=True,source=self.app.audio["source"]),typed=True)
        else:
            self.text_only()

    def text_only(self):
        self.cancel()
        if self.apply_choice():
            self.app.finish_setup(dict(self.app.audio,voice=False,done=True))
