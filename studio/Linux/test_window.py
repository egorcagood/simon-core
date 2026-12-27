"""Linux GUI smoke test with no microphone or external app launches."""
import tempfile
from pathlib import Path
from time import monotonic, sleep
import tkinter as tk
from start import Studio

def smoke():
    with tempfile.TemporaryDirectory() as folder:
        profile=Path(folder)/"profile.json"
        w=tk.Tk()
        s=Studio(w,profile)
        w.update()
        assert s.off is None and s.mic.cget("text")=="Включить микрофон"
        assert s.fields["target"].get()=="https://www.youtube.com/"
        s.select(None)
        for key,value in dict(phrase="тише",kind="Громкость",target="30",reply="Тише.").items():
            s.fields[key].set(value)
        s.active.set(True)
        s.save()
        assert s.idx==5 and profile.is_file()
        s.voice.set(False)
        s.hear("саймон")
        s.hear("который час")
        deadline=monotonic()+3
        while s.session.busy and monotonic()<deadline:
            w.update()
            sleep(.01)
        assert "Сейчас " in s.log.get("1.0","end")
        s.hear("стоп")
        assert not s.session.busy and not s.session.history
        s.hear("тише")
        assert not s.session.busy
        s.hear("саймон который час")
        assert s.session.busy
        s.stop()
        s.close()
        w=tk.Tk()
        s=Studio(w,profile)
        w.update()
        assert len(s.p["rules"])==6 and s.off is None
        s.close()
    print("GUI OK: default mute, editor, clock, STOP, reactivation, saved profile, reopen")

if __name__=="__main__":
    smoke()
