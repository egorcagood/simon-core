"""Private Linux audio choices. No profile edits and no automatic recording."""
import json
import os
import subprocess as sp
import tempfile
from threading import Thread

from soundio import valid_device


DEFAULTS = dict(mode="pc", source="default", sink="default", voice=True, done=False)
MODES = {"pc":"Компьютер или наушники", "lite":"Яндекс Станция Лайт 2",
         "bt":"Другая Bluetooth-колонка"}


def valid(data):
    return (isinstance(data, dict) and data.keys() == DEFAULTS.keys()
            and isinstance(data["mode"], str) and data["mode"] in MODES
            and valid_device(data["source"]) and valid_device(data["sink"])
            and type(data["voice"]) is bool and type(data["done"]) is bool)


def read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if valid(data):
            return data
    except (ValueError, OSError, RecursionError):
        pass
    return DEFAULTS.copy()


def save(path, data):
    if not valid(data):
        raise ValueError("Invalid audio choices")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        try:
            json.dump(data, f)
            f.close()
            os.replace(f.name, path)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)


def selection(options, key):
    return next((i for i, pair in enumerate(options) if pair[0] == key), -1)


_PANELS = {
    "bluetooth": (("/usr/bin/blueman-manager",), ("/usr/bin/gnome-control-center","bluetooth"),
                  ("/usr/bin/systemsettings", "kcm_bluetooth")),
    "audio": (("/usr/bin/pavucontrol",), ("/usr/bin/gnome-control-center","sound"),
              ("/usr/bin/systemsettings", "kcm_pulseaudio")),
}


def open_panel(kind):
    for argv in _PANELS.get(kind, ()):
        if not os.access(argv[0], os.X_OK):
            continue
        try:
            task = sp.Popen(argv, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            Thread(target=task.wait, daemon=True).start()
            return True
        except OSError:
            continue
    return False
