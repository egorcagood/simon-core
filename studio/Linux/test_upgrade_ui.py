"""Exercise reset and undo on the real Tk widgets with simulated confirmation."""
import tempfile
from pathlib import Path
import tkinter as tk
from unittest.mock import patch
import engine
import profiles
import soundio
import start


def smoke():
    errors = []
    def window():
        w = tk.Tk()
        w.report_callback_exception=lambda t,v,tb:errors.append(str(v))
        w.geometry("720x530")
        return w

    with tempfile.TemporaryDirectory() as d, \
            patch.object(start.messagebox, "askyesno") as approve, \
            patch.object(start.messagebox, "showerror") as warning, \
            patch.object(soundio, "devices",return_value=([("default","По умолчанию")],)*2):
        p = Path(d)/"profile.json"
        previous = dict(engine.defaults(),persona="Мой характер")
        engine.write(p,previous)
        orig = p.read_bytes()
        w = window()
        s = start.open_studio(w,p)
        w.geometry("720x530")
        w.update()
        g = s.guide
        assert s.in_setup and not g.fresh.get() and g.reset_box.winfo_ismapped()
        assert g.reset_box.winfo_rooty()+g.reset_box.winfo_height()<=g.canvas.winfo_rooty()+g.canvas.winfo_height()
        assert p.read_bytes()==orig and not profiles.latest(p)
        approve.return_value=False
        g.reset_box.invoke()
        g.next.invoke()
        w.update()
        assert g.step==0 and approve.called and p.read_bytes()==orig
        assert not profiles.latest(p) and not g.fresh.get()
        approve.return_value=True
        g.mode.set("lite")
        g.reset_box.invoke()
        g.next.invoke()
        w.update()
        assert g.step==1 and g.mode.get()=="lite"
        assert s.p==engine.defaults() and s.off is None
        assert (profiles.latest(p)/"profile.json").read_bytes()==orig
        g.back()
        w.update()
        assert g.restore_button.winfo_ismapped()
        g.restore_button.invoke()
        w.update()
        assert s.p==previous and engine.read(p)==previous
        assert s.bio.get("1.0","end-1c")=="Мой характер" and not g.fresh.get()
        s.tabs.select(s.chat)
        w.update()
        with patch.object(start,"job") as run:
            s.toggle()
            active=s.off
            run.reset_mock()
            s.q.put(("heard",active,(active.epoch,"саймон открой ютуб")))
            s.stop()
            w.after_cancel(s.timer)
            s.poll()
            assert not run.called and active is s.off
            s.q.put(("heard",active,(active.epoch,"саймон который час")))
            w.after_cancel(s.timer)
            s.poll()
            assert run.called
        s.close()
        assert not warning.called
        p.write_bytes(b"{broken")
        w = window()
        approve.return_value=False
        assert start.open_studio(w,p) is None
        assert p.read_bytes()==b"{broken"
        w.destroy()
        w=window()
        approve.return_value=True
        s=start.open_studio(w,p)
        w.update()
        assert s.in_setup and s.off is None and s.p==engine.defaults()
        assert (profiles.latest(p)/"profile.json").read_bytes()==b"{broken"
        s.close()
        assert not errors,errors
    print("Upgrade GUI OK: preserve, cancel, reset, undo, stale STOP, repeat wake, broken profile recovery")


if __name__=="__main__":
    smoke()
