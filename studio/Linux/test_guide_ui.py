"""Exercise the actual Tk wizard with virtual audio backends only."""
from pathlib import Path
import tempfile
from threading import Event
import tkinter as tk
from time import monotonic, sleep
from unittest.mock import patch
import soundio
import start
import setup_state


def wait(w, cond, seconds=4):
    until = monotonic()+seconds
    while monotonic()<until:
        w.update()
        if cond():
            return
        sleep(.015)
    raise AssertionError("Timed out waiting for the UI")


def smoke():
    faults = []
    def new(path):
        w = tk.Tk()
        w.report_callback_exception = lambda typ, value, tb: faults.append(str(value))
        studio = start.Studio(w, path)
        w.geometry("720x530")
        w.update()
        return w, studio, studio.guide

    with tempfile.TemporaryDirectory() as d, patch.object(soundio, "devices") as devices, \
            patch.object(start.sp, "Popen", side_effect=AssertionError("unexpected command")), \
            patch.object(soundio, "speak") as speak, patch.object(soundio, "test_mic") as mic, \
            patch.object(soundio, "test_wake", create=True) as wake:
        devices.return_value = ([("default","По умолчанию"),("pulse:in","Вход")],
                                [("default","По умолчанию"),("pulse:bluez_output.demo","Станция")])
        p = Path(d)/"profile.json"
        w,s,g = new(p)
        assert s.tabs.select() == str(g) and s.off is None
        assert not devices.called and not mic.called
        with patch.object(s.model, "reply", return_value="Привет.") as ask:
            g.test.invoke()
            wait(w,lambda:g.token is None)
            assert ask.called and "ответила" in g.note.get() and not s.session.busy
        assert not devices.called
        g.mode.set("lite")
        g.next.invoke()
        wait(w,lambda:g.token is None)
        assert g.step == 1 and g.next.instate(["disabled"])
        assert g.choose.current()==1 and not speak.called
        devices.return_value[1].pop()
        g.refresh()
        wait(w,lambda:g.token is None)
        assert g.choose.current()==-1 and g.next.instate(["disabled"])
        g.test.invoke()
        assert not speak.called
        devices.return_value[1].append(("pulse:bluez_output.demo","Станция"))
        g.refresh()
        wait(w,lambda:g.token is None)
        g.choose.current(1)
        g.selected()
        g.test.invoke()
        wait(w,lambda:g.token is None)
        assert speak.call_args.args[2] == "pulse:bluez_output.demo"
        g.choose.current(0)
        g.selected()
        assert g.next.instate(["disabled"])
        g.choose.current(1)
        g.selected()
        g.test.invoke()
        wait(w,lambda:g.token is None)
        g.next.invoke()
        wait(w,lambda:g.token is None)
        assert g.step == 2 and not mic.called
        g.choose.current(1)
        g.selected()
        mic.side_effect = soundio.AudioError("mic-silent")
        g.test.invoke()
        wait(w,lambda:g.token is None)
        assert g.next.instate(["disabled"]) and g.issue == "mic-silent"
        g.help()
        assert "микрофон" in g.note.get().lower()
        g.question.insert(0,"Саймон, открой ютуб")
        g.ask()
        wait(w,lambda:g.token is None)
        assert not s.session.busy and not p.exists()
        g.back()
        wait(w,lambda:g.token is None)
        assert g.step==2 and g.choose.current()==1
        mic.side_effect = lambda device,cancel,level: (level(100,300), (100,300))[1]
        g.test.invoke()
        wait(w,lambda:g.token is None)
        assert not g.next.instate(["disabled"])
        g.next.invoke()
        w.update()
        assert g.step == 3 and not wake.called
        wake.side_effect = lambda device,cancel,ready: (ready(), cancel.wait(2))[1]
        g.test.invoke()
        old = g.token
        s.stop()
        g.event(old, ("wake",True))
        assert g.next.instate(["disabled"]) and old.is_set()
        wake.side_effect = lambda device,cancel,ready: (ready(), True)[1]
        g.test.invoke()
        wait(w,lambda:g.token is None)
        g.next.invoke()
        w.update()
        assert s.tabs.select()==str(s.chat) and s.off is None
        assert s.audio["source"]=="pulse:in" and s.audio["sink"]=="pulse:bluez_output.demo"
        assert not s.session.busy and not p.exists()
        s.hear("саймон который час")
        wait(w,lambda:not s.session.busy)
        assert speak.call_args.args[2]=="pulse:bluez_output.demo" and speak.call_args.args[0].startswith("Сейчас")
        for tab in (1,2):
            s.tabs.select(tab)
            w.update()
            page=s.tabs.nametowidget(s.tabs.select())
            for widget in page.winfo_children():
                assert widget.winfo_ismapped(),widget
                assert widget.winfo_height()>=widget.winfo_reqheight()-2,widget
        s.close()
        w,s,g = new(p)
        assert s.tabs.select()==str(s.chat) and s.audio["done"] and s.off is None
        with patch.object(soundio, "listen") as listen:
            s.toggle()
            wait(w,lambda:listen.called)
            assert listen.call_args.args[2]=="pulse:in"
            token = s.off
            s.tabs.select(g)
            wait(w,lambda:token.is_set())
            s.q.put(("heard",token,"саймон открой ютуб"))
            wait(w,lambda:s.q.empty())
            assert not s.session.busy and s.off is None
        g.mode.set("lite")
        g.advance()
        wait(w,lambda:g.token is None)
        assert g.step==1
        g.test.invoke()
        wait(w,lambda:g.token is None)
        g.next.invoke()
        wait(w,lambda:g.token is None)
        assert g.step==2 and g.skip.cget("text")=="Без микрофона"
        g.skip.invoke()
        w.update()
        assert s.voice.get() and s.off is None and s.audio["sink"]=="pulse:bluez_output.demo"
        s.tabs.select(g)
        w.update()
        g.text_only()
        w.update()
        assert not s.voice.get() and not p.exists()
        s.close()
        assert not faults, faults
    print("Guide OK: first run, Bluetooth, silent mic, help, retry, STOP, late events, reopen, text")


if __name__=="__main__":
    smoke()
