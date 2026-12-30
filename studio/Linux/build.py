"""Build the amd64 Debian package from pinned inputs. No downloads or install hooks."""
import ast
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
NAME = "SimonStudio-0.1.0-alpha.3-linux-amd64.deb"
PREFIX = "./opt/simon-studio/"
PINS = {
    "qwen.gguf":"6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    "ubuntu.tgz":"c802158d8e14a35c5ea9283627ffef40bcbcb52e5bb67a0584050f3eaa81877e",
    "linux.whl":"25e025093c4399d7278f543568ed8cc5460ac3a4bf48c23673ace1e25d26619f",
    "ru.zip":"961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4",
    "vosk-license.txt":"bb618af833c817ab01c1564bd3ec75ba4b4f9cf30910a4a2168e30a674ee8cc6",
    "qwen-license.txt":"832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e"
}

def digest(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()

def code_files():
    files={name:(HERE/name).read_bytes() for name in ("start.py","engine.py","link.py","profiles.py","setup_state.py","guide.py","helpdesk.py","soundio.py","README.md")}
    # Reuse only the two offline classes. Do not ship network providers, installers or configs.
    source=(REPO/"installer/voice.py").read_text(encoding="utf8")
    classes=[ast.get_source_segment(source,n) for n in ast.parse(source).body
             if isinstance(n,ast.ClassDef) and n.name in ("Conversation","Recognizer")]
    if len(classes)!=2:
        raise ValueError("Voice API changed")
    files["installer/voice.py"]=("from collections import deque\nimport ctypes as c\nimport json\n"
        "from steve.commands import is_stop_command\nfrom steve.dialogue import history_messages\n\n"
        +"\n\n".join(classes)+"\n").encode()
    for name in ("steve/commands.py","steve/dialogue.py"):
        files[name]=(REPO/name).read_bytes()
    for name in ("installer/__init__.py","steve/__init__.py"):
        files[name]=b""
    return files

def payload(folder):
    for name,expected in PINS.items():
        if digest(folder/name)!=expected:
            raise ValueError("Input hash mismatch: "+name)
    files=code_files()
    for name in ("vosk-license.txt","qwen-license.txt"):
        files[name]=(folder/name).read_bytes()
    files["qwen.gguf"]=folder/"qwen.gguf"
    with ZipFile(folder/"linux.whl") as z:
        files["libvosk.so"]=z.read("vosk/libvosk.so")
    with ZipFile(folder/"ru.zip") as z:
        for item in z.infolist():
            if item.is_dir():
                continue
            path=item.filename.removeprefix("vosk-model-small-ru-0.22/")
            if ".." in path or path.startswith("/"):
                raise ValueError(path)
            files["model/"+path]=z.read(item)
    with tarfile.open(folder/"ubuntu.tgz","r:gz") as t:
        for item in t.getmembers():
            name=item.name.removeprefix("llama-b13733/")
            if name in ("LICENSE","llama-server","libllama-server-impl.so","libllama.so.1",
                        "libllama-common.so.1","libggml.so.1","libggml-base.so.1","libmtmd.so.1") or re.fullmatch("libggml-cpu-[a-z0-9]+[.]so",name):
                files["engine/"+name]=t.extractfile(item).read()
    for name in ("engine/llama-server","engine/libllama-server-impl.so","engine/libggml-cpu-x64.so","engine/libggml.so.1","libvosk.so"):
        data=files[name]
        if data[:5]!=b"\x7fELF\x02" or data[18:20]!=b"\x3e\x00":
            raise ValueError(name)
    return {**{PREFIX+n:v for n,v in files.items()},
        "./usr/share/applications/simon-studio.desktop":(HERE/"simon-studio.desktop").read_bytes(),
        "./usr/share/icons/hicolor/scalable/apps/simon-studio.svg":(HERE/"simon-studio.svg").read_bytes()}

def group(path,files):
    total=0
    with tarfile.open(path,"w:gz",format=tarfile.GNU_FORMAT,compresslevel=1) as tar:
        directories=sorted({str(d) for name in files for d in Path(name).parents if str(d)!="."})
        for dirname in directories:
            directory=tarfile.TarInfo("./"+dirname)
            directory.type=tarfile.DIRTYPE
            directory.mode=0o755
            directory.uname=directory.gname="root"
            tar.addfile(directory)
        for name,data in sorted(files.items()):
            member=tarfile.TarInfo(name)
            member.mode=0o755 if name.endswith("/llama-server") else 0o644
            member.uname=member.gname="root"
            member.size=data.stat().st_size if isinstance(data,Path) else len(data)
            total+=(member.size+1023)//1024
            with (data.open("rb") if isinstance(data,Path) else BytesIO(data)) as f:
                tar.addfile(member,f)
    return total

def assemble(folder):
    files=payload(folder)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        d=Path(tmp)
        size=group(d/"data.tar.gz",files)
        control=f"""Package: simon-studio
Version: 0.1.0~alpha3-1
Section: utils
Priority: optional
Architecture: amd64
Maintainer: Simon Studio <studio@users.invalid>
Installed-Size: {size}
Recommends: blueman | gnome-control-center | bluedevil, pavucontrol | gnome-control-center | plasma-pa, openssh-client, gnome-calculator | kcalc | mate-calc | galculator | x11-apps
Depends: python3 (>= 3.10), python3-tk, fonts-dejavu-core, alsa-utils, espeak-ng, xdg-utils, pulseaudio-utils, libgomp1, libgcc-s1, libstdc++6 (>= 12), libssl3t64 | libssl3, libc6 (>= 2.34)
Description: Simon Studio local voice assistant and command editor
 Russian desktop application with offline Qwen inference and Vosk speech recognition.
"""
        group(d/"control.tar.gz",{"./control":control.encode()})
        (d/"debian-binary").write_bytes(b"2.0\n")
        artifact=d/NAME
        with artifact.open("wb") as f:
            f.write(b"!<arch>\n")
            for n in ("debian-binary","control.tar.gz","data.tar.gz"):
                length=(d/n).stat().st_size
                f.write(f"{n+'/':<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{length:<10}" .encode()+b"\x60\n")
                with (d/n).open("rb") as src:
                    shutil.copyfileobj(src,f)
                if length%2:
                    f.write(b"\n")
        with artifact.open("rb") as f:
            if f.read(8)!=b"!<arch>\n":
                raise ValueError("ar header")
            for name in ("debian-binary","control.tar.gz","data.tar.gz"):
                header=f.read(60)
                if header[:16].strip()!=name.encode()+b"/":
                    raise ValueError(name)
                if name=="data.tar.gz":
                    break
                size=int(header[48:58])
                f.seek(size+size%2,1)
            with tarfile.open(fileobj=f,mode="r|gz",bufsize=1024*1024) as t:
                seen=set()
                for item in t:
                    if item.isdir():
                        continue
                    expected=files[item.name]
                    checksum=digest(expected) if isinstance(expected,Path) else sha256(expected).hexdigest()
                    if not item.isfile() or item.name in seen or file_digest(t.extractfile(item),"sha256").hexdigest()!=checksum:
                        raise ValueError(item.name)
                    seen.add(item.name)
                if seen!=set(files):
                    raise ValueError("Incomplete archive")
        sha=digest(artifact)
        artifact.replace(folder/NAME)
        (folder/(NAME+".sha256")).write_text(sha+"  "+NAME+"\n")
        print("Verified",len(files),"files",sha)

if __name__=="__main__":
    assemble(Path(sys.argv[1]).resolve())
