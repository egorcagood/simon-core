"""Build in a clean directory with the pinned offline build inputs."""
from pathlib import Path
import hashlib, os, plistlib, shutil, subprocess as sp, sys, tarfile
src=Path(__file__).resolve().parent
sys.path.insert(0,str(src.parent/"Linux"))
from build import digest, payload, PREFIX
assets=Path(sys.argv[1]).resolve()
app=Path("Simon Studio.app")
app.mkdir()
d=app/"Contents"
r=d/"Resources"
for f in (r,d/"Frameworks",d/"MacOS"):
    f.mkdir(parents=True)
for path,value in payload(assets).items():
    if not path.startswith(PREFIX):continue
    name=path[len(PREFIX):]
    if name not in ("qwen.gguf","vosk-license.txt","qwen-license.txt","engine.py","installer/__init__.py","installer/voice.py","steve/__init__.py","steve/dialogue.py","steve/commands.py") and not name.startswith("model/"):continue
    dst=r/name
    dst.parent.mkdir(parents=True,exist_ok=True)
    if isinstance(value,Path):shutil.copyfile(value,dst)
    else:dst.write_bytes(value)
if digest(assets/"mac.tgz")!="e7a93db6f52dbf89dfb17ea6eafcf74727b31a7fde5b7f3aece06a0ed54e5aa5" or digest(assets/"libvosk.dylib")!="82fdfba0dde392a7dbba70f9c1a17f6e3da27a50444a9f53939508525a1e6fdf":raise ValueError("Unexpected Mac inputs")
shutil.copyfile(assets/"libvosk.dylib",d/"Frameworks/libvosk.dylib")
shutil.copyfile(src/"Studio.icns",r/"Studio.icns")
e=r/"engine"
e.mkdir()
with tarfile.open(assets/"mac.tgz","r:gz") as archive:
    for file in archive:
        name=Path(file.name).name
        if name not in ["llama-server","LICENSE","libllama-server-impl.dylib"] and not (name.endswith(".dylib") and "-impl" not in name):continue
        dst=e/name
        if file.issym() and Path(file.linkname).name==file.linkname:
            dst.symlink_to(file.linkname)
        elif file.isfile():
            dst.write_bytes(archive.extractfile(file).read())
            dst.chmod(0o755)
        else:raise ValueError(name)
for f in e.iterdir():
    if not f.resolve().is_relative_to(e.resolve()) or not f.is_file():raise ValueError(f.name)
for name in ("LICENSE","llama-server","libllama-server-impl.dylib"):
    if not (e/name).is_file():raise ValueError(name)
plistlib.dump(dict(CFBundleDisplayName="Simon Studio",CFBundleName="Simon Studio",CFBundleExecutable="SimonStudio",CFBundleIdentifier="com.github.egorcagood.SimonStudio",CFBundlePackageType="APPL",CFBundleVersion="2",CFBundleShortVersionString="0.1.0",CFBundleIconFile="Studio",LSMinimumSystemVersion="15.0",NSMicrophoneUsageDescription="Саймон распознаёт команды на этом Mac после включения микрофона.",NSHighResolutionCapable=True,NSPrincipalClass="NSApplication"),(d/"Info.plist").open("wb"))
out=Path.cwd().resolve()
sdk=Path("/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk")
opts=["xcrun","swiftc",*(["-sdk",str(sdk)] if sdk.is_dir() else []),"-target","arm64-apple-macosx15.0","-swift-version","5","-module-cache-path",str(out/"cache"),"-file-prefix-map",str(src)+"=/src"]
sp.run(opts+["Link.swift","Check.swift","-o",str(out/"Check")],cwd=src,check=True)
sp.run(["./Check"],check=True)
sp.run(opts+["-parse-as-library","-import-objc-header","Vosk.h",str((d/"Frameworks/libvosk.dylib").resolve()),"Studio.swift","Link.swift","-o",str((d/"MacOS/SimonStudio").resolve())],cwd=src,check=True)
sp.run(["install_name_tool","-change","libvosk.dylib","@executable_path/../Frameworks/libvosk.dylib",str(d/"MacOS/SimonStudio")],check=True)
sp.run(["codesign","-f","-s","-",str(d/"Frameworks/libvosk.dylib")],check=True)
sp.run(["codesign","-f","-s","-",str(app)],check=True)
sp.run(["codesign","--verify","--deep","--strict",str(app)],check=True)
sp.run([str(d/"MacOS/SimonStudio"),"--check"],check=True)
