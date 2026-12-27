"""Opt-in Studio relay. Private Unix socket on the user's own Linux host.
The computer starts an outbound, host-verified SSH session. No TCP listener.
"""
import base64
import fcntl
import os
from pathlib import Path
import re
import secrets
import select
import socket
import sys
import time

ROOT = Path.home()/".local/share/simon-installer/private"
COMMANDS = {"пора считать деньги":"MONEY", "пора деградировать":"RELAX",
            "открой калькулятор":"MATH", "включи калькулятор":"MATH",
            "запусти калькулятор":"MATH"}
FAIL = "Не удалось подтвердить запуск в Саймон Студио."

def intent(text):
    if not isinstance(text,str) or not 1<=len(text)<=90:
        return None
    text=" ".join(text.casefold().strip(" .,!?").split()).removesuffix(" пожалуйста")
    if text in COMMANDS:
        return COMMANDS[text]
    match=re.fullmatch(r"(?:(открой|запусти|включи|покажи) )?(ю ?т(?:у|ю|ью)[бп]|you ?tube|юту|ютю)(?: на компьютере| на компе)?",text)
    if match and (match[1] or match[2] not in ("юту","ютю")):
        return "WATCH"
    return None

def decode_response(data):
    if not data or len(data)>1064:
        return None
    try:
        value=base64.b64decode(data,validate=True).decode("utf8")
    except ValueError:
        return None
    return value if value.strip() and value.isprintable() and len(value)<200 else None

def read_line(fd,deadline,guard=lambda:True):
    data=bytearray()
    while len(data)<1152 and guard():
        left=deadline-time.monotonic()
        if left<=0:
            raise TimeoutError
        if not select.select([fd],[],[],min(.04,left))[0]:
            continue
        ch=os.read(fd,1)
        if not ch:
            raise EOFError
        if ch==b"\n":
            return bytes(data)
        data.extend(ch)
    raise ValueError

def answer(text,guard):
    command=intent(text)
    if not command or not guard() or not (ROOT/"studio.sock").is_socket():
        return None
    with socket.socket(socket.AF_UNIX) as sock:
        try:
            sock.settimeout(.3)
            sock.connect(str(ROOT/"studio.sock"))
            sock.sendall(command.encode()+b"\n")
            if read_line(sock.fileno(),time.monotonic()+2,guard)!=b"OK" or not guard():
                return FAIL if guard() else None
            sock.sendall(b"GO\n")
            result=read_line(sock.fileno(),time.monotonic()+3,guard)
            if not guard():
                return None
            if result.startswith(b"SAY "):
                return decode_response(result[4:]) or FAIL
            return FAIL
        except (EOFError,OSError,ValueError):
            return FAIL if guard() else None

def serve():
    os.umask(0o077)
    if ROOT.is_symlink() or ROOT.stat().st_uid!=os.getuid() or ROOT.stat().st_mode & 0o077:
        raise PermissionError
    path=ROOT/"studio.sock"
    with (ROOT/"studio.lock").open("a") as lock, socket.socket(socket.AF_UNIX) as server:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if path.is_socket():
            path.unlink()
        server.bind(str(path))
        try:
            server.listen(1)
            print("READY studio",flush=True)
            while True:
                if 0 in select.select([0,server],[],[])[0]:
                    return
                client,_=server.accept()
                with client:
                    client.settimeout(.25)
                    try:
                        start=time.monotonic()
                        verb=read_line(client.fileno(),start+.35)
                        if verb not in (b"MATH",b"MONEY",b"WATCH",b"RELAX"):
                            continue
                        tag=secrets.token_hex(16)
                        print("CHECK",tag,flush=True)
                        if read_line(0,start+1.8)!=b"OK "+tag.encode():
                            return
                        client.sendall(b"OK\n")
                        if read_line(client.fileno(),start+2)!=b"GO":
                            continue
                        print(verb.decode("ascii"),tag,flush=True)
                        reply=read_line(0,time.monotonic()+2.9)
                        prefix=b"DONE "+tag.encode()+b" "
                        if reply.startswith(prefix) and decode_response(reply[len(prefix):]):
                            client.sendall(b"SAY "+reply[len(prefix):]+b"\n")
                        else:
                            client.sendall(b"FAIL\n")
                    except (BrokenPipeError,ConnectionResetError,EOFError,ValueError):
                        continue
        finally:
            path.unlink(missing_ok=True)

if __name__=="__main__":
    try:
        serve()
    except (OSError,EOFError,ValueError):
        sys.exit(1)
