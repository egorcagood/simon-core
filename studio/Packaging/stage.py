"""Prepare a clean NSIS payload from a fresh Windows publish and verified upstream files.
Run inside a private build directory containing publish/, packages/ and the assets below.
The program never traverses the user's profile or development tree.
"""
import hashlib
from pathlib import Path
import shutil
import zipfile
import re

source=Path(__file__).resolve().parent
checks={
"win.zip":"0fe30e1333eaf1ffa085372efd5b1830edf431259450a5ce5db07f465c0b0c68",
"qwen.gguf":"6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
"ru.zip":"961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4",
"vosk.whl":"6994ddc68556c7e5730c3b6f6bad13320e3519b13ce3ed2aa25a86724e7c10ac",
"vc_redist.x64.exe":"cc0ff0eb1dc3f5188ae6300faef32bf5beeba4bdd6e8e445a9184072096b713b",
"Apache-2.0.txt":"cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
"GCC-exception.txt":"9d6b43ce4d8de0c878bf16b54d8e7a10d9bd42b75178153e3af6a815bdc90f74",
"GPL-3.0.txt":"8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
"llama-license.txt":"94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d",
"qwen-license.txt":"832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e",
"vosk-license.txt":"bb618af833c817ab01c1564bd3ec75ba4b4f9cf30910a4a2168e30a674ee8cc6",
"winpthread-COPYING.txt":"63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177",
}
def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()
for name,expected in checks.items():
    if sha(name)!=expected:raise SystemExit("Wrong upstream file: "+name)

out=Path("payload")
out.mkdir()
engine=out/"engine"
engine.mkdir()
legal=out/"Licenses"
legal.mkdir()
runtime=set()
for family in ["microsoft.netcore.app","microsoft.windowsdesktop.app"]:
    package=Path("packages")/(family+".runtime.win-x64")/"9.0.20"
    for name in ["LICENSE","LICENSE.TXT","THIRD-PARTY-NOTICES.TXT"]:
        if (package/name).exists():shutil.copyfile(package/name,legal/(family+"-"+name))
    for p in (package/"runtimes/win-x64").rglob("*"):
        if p.suffix.lower() not in (".dll",".exe"):continue
        runtime.add((p.name,sha(p)))
own={"SimonStudio.exe","SimonStudio.dll","Simon.Engine.dll","SimonStudio.deps.json","SimonStudio.runtimeconfig.json"}
for path in Path("publish").rglob("*"):
    if path.is_dir():continue
    rel=path.relative_to("publish")
    if path.is_symlink() or (str(rel) not in own and (path.name,sha(path)) not in runtime):
        raise ValueError("Unexpected publish file: "+str(rel))
    dest=out/rel
    dest.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(path,dest)
for name in own:
    if not (out/name).is_file():raise ValueError(name)
with zipfile.ZipFile("win.zip") as z:
    for name in z.namelist():
        if name in {"llama-server.exe","llama-server-impl.dll","llama-common.dll","llama.dll","ggml.dll","ggml-base.dll","libomp.dll","mtmd.dll","LICENSE-LLVM-OpenMP"} or re.fullmatch(r"ggml-cpu-[a-z0-9-]+\.dll",name):
            (engine/name).write_bytes(z.read(name))
with zipfile.ZipFile("vosk.whl") as z:
    for name in ["libgcc_s_seh-1.dll","libstdc++-6.dll","libvosk.dll","libwinpthread-1.dll"]:
        (out/name).write_bytes(z.read("vosk/"+name))
with zipfile.ZipFile("ru.zip") as z:
    for name in z.namelist():
        if name.endswith("/"):continue
        parts=Path(name).parts
        if parts[0]!="vosk-model-small-ru-0.22" or ".." in parts:raise ValueError("Unsafe model")
        dest=(out/"ru").joinpath(*parts[1:])
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.write_bytes(z.read(name))
for name in checks:
    if name.endswith(".txt"):shutil.copyfile(name,legal/name)
shutil.copyfile("vc_redist.x64.exe",engine/"vc_redist.x64.exe")
shutil.copyfile(source/"Credits.txt",legal/"Credits.txt")
shutil.copyfile(source.parent/"App/Simon.ico","Simon.ico")
shutil.copyfile(source/"Studio.nsi","Studio.nsi")
files=sorted(p.relative_to(out) for p in out.rglob("*") if p.is_file())
dirs=sorted((p.relative_to(out) for p in out.rglob("*") if p.is_dir()),reverse=True)
with open("remove.nsh","w",encoding="utf8") as f:
    for items,command in [(files,"Delete"),(dirs,"RMDir")]:
        for item in items:
            name=str(item).replace("/","\\")
            if "$" in name or '"' in name:raise ValueError("Unsafe path")
            print(command+' "$INSTDIR\\'+name+'"',file=f)
with open("contents.sha256","w") as f:
    for path in files:print(sha(out/path)+"  "+path.as_posix(),file=f)
    print(checks["qwen.gguf"]+"  engine/qwen.gguf",file=f)
print(len(files)+1,"payload files")
