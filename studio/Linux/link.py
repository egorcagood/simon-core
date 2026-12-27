"""Only fixed, opt-in commands. The SSH peer cannot supply paths or URLs."""
import base64
import re
import subprocess as sp
import time
from threading import Event

COMMANDS={"WATCH":"открой ютуб","RELAX":"пора деградировать",
          "MONEY":"пора считать деньги","MATH":"открой калькулятор"}

def listen(events,off):
    proc=None
    try:
        proc=sp.Popen(["/usr/bin/ssh","-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
            "-o","ClearAllForwardings=yes","-o","ForwardAgent=no","-o","ConnectTimeout=7",
            "-o","ServerAliveInterval=8","-o","ServerAliveCountMax=2","simon-studio",
            "/usr/bin/python3 -I -B .local/share/simon-installer/app/installer/studio_link.py"],
            stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL)
        events.put(("link-proc",off,proc))
        if off.is_set() or proc.stdout.readline(64)!=b"READY studio\n":return
        events.put(("link-ready",off,None))
        while not off.is_set():
            m=re.fullmatch(rb"CHECK ([0-9a-f]{32})\n",proc.stdout.readline(64))
            if not m:return
            tag=m[1]
            deadline=time.monotonic()+1.35
            proc.stdin.write(b"OK "+tag+b"\n");proc.stdin.flush()
            verb,_,check=proc.stdout.readline(64).partition(b" ")
            verb=verb.decode("ascii")
            if check!=tag+b"\n" or verb not in COMMANDS or off.is_set():return
            result=[]
            ready=Event()
            events.put(("link-action",off,(verb,deadline,ready,result)))
            ok=ready.wait(2) and result and not off.is_set()
            response=b"DONE "+tag+b" "+base64.b64encode(result[0].encode()) if ok else b"FAIL "+tag
            proc.stdin.write(response+b"\n");proc.stdin.flush()
    except (OSError,ValueError):
        pass
    finally:
        if proc:
            if proc.poll() is None:proc.terminate()
            try:proc.wait(2)
            except sp.TimeoutExpired:proc.kill();proc.wait()
        events.put(("link-end",off,None))
