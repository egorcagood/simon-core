"""Local installation, versioned source allowlist and verified Vosk artifacts."""
import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

SOURCE = Path(__file__).resolve().parents[1]
HOME = Path.home()
ROOT = HOME / ".local/share/simon-installer"
SERVICE = HOME / ".config/systemd/user/simon-core.service"
MARK = "simon-installer-v1"
MODEL = "vosk-model-small-ru-0.22"
RUSSIAN = ("https://alphacephei.com/vosk/models/" + MODEL + ".zip",
           "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4")
WHEELS = {
    "x86_64": ("https://files.pythonhosted.org/packages/fc/ca/83398cfcd557360a3d7b2d732aee1c5f6999f68618d1645f38d53e14c9ff/vosk-0.3.45-py3-none-manylinux_2_12_x86_64.manylinux2010_x86_64.whl",
               "25e025093c4399d7278f543568ed8cc5460ac3a4bf48c23673ace1e25d26619f"),
    "aarch64": ("https://files.pythonhosted.org/packages/a4/23/3130a69fa0bf4f5566a52e415c18cd854bf561547bb6505666a6eb1bb625/vosk-0.3.45-py3-none-manylinux2014_aarch64.whl",
                "54efb47dd890e544e9e20f0316413acec7f8680d04ec095c6140ab4e70262704"),
}

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def verify(path, expected):
    if path.is_symlink() or digest(path) != expected:
        raise ValueError("Контрольная сумма не совпала. Установка остановлена.")

def fetch(pair, dest):
    url, expected = pair
    with urllib.request.urlopen(url, timeout=40) as stream, dest.open("xb") as out:
        if not stream.url.startswith("https://"):
            raise ValueError("Разрешён только HTTPS.")
        while block := stream.read(65536):
            if out.tell() + len(block) > 60_000_000:
                raise ValueError("Слишком большой архив.")
            out.write(block)
    verify(dest, expected)

def extract(archive, dest):
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist()) > 300 or sum(i.file_size for i in z.infolist()) > 140_000_000:
            raise ValueError("Неверный размер модели.")
        for item in z.infolist():
            if item.is_dir():
                continue
            parts = item.filename.split("/")
            if parts[0] != MODEL or any(x in ("", ".", "..") or "\\" in x for x in parts):
                raise ValueError("Неверный путь в архиве.")
            target = dest.joinpath(*parts[1:])
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with z.open(item) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
    if not (dest/"am/final.mdl").is_file():
        raise ValueError("Неполная модель.")

def assets(folder):
    archive = folder / "ru.zip"
    wheel = folder / "vosk.whl"
    fetch(RUSSIAN, archive)
    fetch(WHEELS[platform.machine()], wheel)
    extract(archive, folder/"model")
    with zipfile.ZipFile(wheel) as z:
        (folder/"libvosk.so").write_bytes(z.read("vosk/libvosk.so"))
    archive.unlink()
    wheel.unlink()

def save(folder, cfg, secret):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in [("config.json", json.dumps(cfg)), ("key", secret), ("owner", MARK)]:
        with os.fdopen(os.open(folder/name, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600),"w") as f:
            f.write(data)

def unit(mode):
    if mode == "pc":
        return None
    if mode != "server":
        raise ValueError("Неизвестный режим.")
    return """[Unit]
Description=Simon Core voice host
StartLimitIntervalSec=120
StartLimitBurst=4

[Service]
Type=notify
NotifyAccess=main
TimeoutStartSec=90
ExecStart=/usr/bin/python3 -E -s -B "%h/.local/share/simon-installer/app/simon.py" run
Restart=on-failure
RestartSec=15
UMask=0077
NoNewPrivileges=yes
LimitCORE=0

[Install]
WantedBy=default.target
"""

def manager(*args):
    subprocess.run(["systemctl","--user",*args], check=True, timeout=120,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def dependencies(mode, station_audio):
    if platform.system() != "Linux" or platform.machine() not in WHEELS:
        raise ValueError("Нужен Linux x86_64 или ARM64.")
    needs = ["espeak-ng"]
    if station_audio:
        needs += ["ssh","arm-linux-gnueabihf-gcc"]
    else:
        if mode != "pc":
            raise ValueError("Для локального аудио выберите ПК.")
        needs += ["arecord","aplay"]
    if mode == "server":
        needs += ["systemctl"]
    missing = [p for p in needs if not shutil.which(p)]
    if missing:
        packages = ["espeak-ng","tzdata","ca-certificates","libatomic1"]
        packages += (["openssh-client","gcc-arm-linux-gnueabihf","libc6-dev-armhf-cross"]
                     if station_audio else ["alsa-utils"])
        print("Не хватает программ — " + ", ".join(missing))
        print("Для Debian/Ubuntu запустите в отдельном терминале и вернитесь сюда:")
        print("sudo apt install " + " ".join(packages))
        if input("После установки нажмите Enter. Для отмены введите 0 › ").strip():
            raise ValueError("Установка отменена.")
        if any(not shutil.which(p) for p in needs):
            raise ValueError("Проверьте зависимости из INSTALL.md.")
    if mode == "server":
        if SERVICE.exists() or SERVICE.is_symlink():
            raise ValueError("Уже есть одноимённая служба. Перезапись запрещена.")
        manager("show-environment")
        subprocess.run(["/usr/bin/python3","-c","import sys;sys.exit(sys.version_info<(3,11))"],
                       check=True)

def copy_app(folder):
    for line in (SOURCE/"installer/files.sha256").read_text().splitlines():
        expected, name = line.split("  ", 1)
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path.suffix not in (".py",".h",".c"):
            raise ValueError("Неверный список файлов.")
        verify(SOURCE/path, expected)
        out = folder/path
        out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(SOURCE/path, out)
        verify(out, expected)

def compile_agent(app, dest):
    subprocess.run(["arm-linux-gnueabihf-gcc","-O2","-static","-s","-Wall","-Wextra",
                    "-Werror","-Wno-unused-function",str(app/"device/simon_audio.c"),
                    "-o",str(dest),"-lm"],check=True,timeout=90)
    with dest.open("rb") as f:
        header=f.read(20)
    if header[:6] != b"\x7fELF\x01\x01" or header[18:] != b"\x28\x00":
        raise ValueError("Ошибка сборки ARM.")
    return digest(dest)

def install(cfg, secret):
    from .voice import Recognizer, synth
    if ROOT.exists() or ROOT.is_symlink():
        raise ValueError("Саймон уже установлен. Сначала проверьте его или удалите через remove.")
    ROOT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as temp:
        folder = Path(temp)
        app = folder/"app"
        copy_app(app)
        if cfg["model"] == "lite2":
            cfg["agent"] = compile_agent(app, folder/"audio")
        assets(folder)
        cfg["library"] = digest(folder/"libvosk.so")
        with Recognizer(folder) as recognizer:
            recognizer.feed(bytes(640))
        synth("Проверка")
        save(folder/"private", cfg, secret)
        folder.rename(ROOT)
    if unit(cfg["mode"]):
        created = False
        try:
            SERVICE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with SERVICE.open("x") as f:
                created = True
                f.write(unit(cfg["mode"]))
            manager("daemon-reload")
            manager("enable","--now",SERVICE.name)
            manager("is-active",SERVICE.name)
        except BaseException:
            if created:
                remove()
            else:
                shutil.rmtree(ROOT)
            raise

def config():
    folder = ROOT/"private"
    for path in (ROOT, folder, folder/"owner", folder/"config.json", folder/"key"):
        if path.is_symlink() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
            raise ValueError("Проверьте владельца и права файлов настроек.")
    if (folder/"owner").read_text() != MARK:
        raise ValueError("Чужая папка установки.")
    return json.loads((folder/"config.json").read_text())

def remove():
    cfg = config()
    if cfg["mode"] == "server" and (SERVICE.exists() or SERVICE.is_symlink()):
        if SERVICE.is_symlink() or SERVICE.read_text()!=unit("server"):
            raise ValueError("Файл службы изменён. Автоматическое удаление запрещено.")
        manager("disable","--now",SERVICE.name)
        SERVICE.unlink()
        manager("daemon-reload")
    shutil.rmtree(ROOT)
