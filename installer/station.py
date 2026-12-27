"""Use an existing trusted SSH alias. No discovery, login setup or firmware writes."""
import hashlib
import re
import subprocess

FIRMWARE = {"0.369.1.50.4794654278.20261021.133", "0.372.1.21.4818286074.20261030.136"}
ALIASES = {b"yandex,station-lite2", b"yandex,prune-evt2"}

def identify(compatible, firmware, requested):
    if requested not in ("auto", "lite2") or not ALIASES.intersection(compatible.split(b"\0")):
        raise ValueError("Не подтверждена Лайт 2 (YNDX-00028). Запись отменена.")
    if firmware not in FIRMWARE:
        raise ValueError("Для этой версии прошивки нет профиля. Запись отменена.")
    return "lite2"

def ssh(alias, command):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}", alias):
        raise ValueError("Укажите одно имя из своей настройки OpenSSH.")
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-o", "ClearAllForwardings=yes",
            "-o", "ControlMaster=no", "-o", "ControlPath=none", "-o", "ConnectTimeout=6",
            "-o", "ServerAliveInterval=4", "-o", "ServerAliveCountMax=2", alias, command]

def read(alias, cmd):
    p = subprocess.run(ssh(alias, cmd), stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
    if p.returncode or len(p.stdout) > 4096:
        raise ValueError("Проверьте доступ SSH по ключу, известный ключ устройства и права чтения.")
    return p.stdout

def probe(alias, requested):
    dt = read(alias, "cat /proc/device-tree/compatible")
    fw = read(alias, "cat /system/vendor/quasar/version_full").decode("ascii").strip()
    model = identify(dt, fw, requested)
    ready = read(alias, """test "$(cat /proc/asound/card0/pcm1c/sub0/status)" = closed &&
test -r /dev/input/event1 && test -x /usr/bin/arecord && test -x /usr/bin/aplay &&
test -w /tmp && command -v mktemp >/dev/null && command -v sha256sum >/dev/null &&
printf ready || printf busy""")
    if ready != b"ready":
        raise ValueError("Захват занят или нет доступа к аудио/временной папке. Попробуйте режим ПК.")
    return model, fw

def launch(alias, model, binary, expected):
    # Keep the probe and run in separate, pinned sessions. Check identity again
    # inside the upload session before creating a unique, disposable directory.
    _, fw = probe(alias, model)
    if not re.fullmatch("[0-9a-f]{64}", expected) or hashlib.sha256(binary).hexdigest() != expected:
        raise ValueError("Повреждён аудиоклиент.")
    script = r"""set -eu
umask 077
test "$(cat /system/vendor/quasar/version_full)" = 'FW_ID'
tr '\000' '\n' </proc/device-tree/compatible | grep -Eq '^yandex,(station-lite2|prune-evt2)$'
test "$(cat /proc/asound/card0/pcm1c/sub0/status)" = closed
d=$(mktemp -d /tmp/simon-audio.XXXXXXXX)
trap 'rm -f "$d/agent"; rmdir "$d"' EXIT
head -c BYTE_COUNT >"$d/agent"
test "$(sha256sum "$d/agent" | cut -d ' ' -f 1)" = 'DIGEST'
chmod 700 "$d/agent"
"$d/agent" --check
"$d/agent" --stream
""".replace("FW_ID", fw).replace("DIGEST", expected).replace("BYTE_COUNT", str(len(binary)))
    p = subprocess.Popen(ssh(alias, script), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL)
    try:
        p.stdin.write(binary)
        p.stdin.flush()
        return p
    except BaseException:
        p.kill()
        p.wait()
        raise
