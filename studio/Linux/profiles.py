"""Reversible, per-user reset. Never remove the application or profile directory."""
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import time

import engine
import setup_state


_AUDIO = "setup-v1.json"
_MANIFEST = "checksums.json"


def _read(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Not a regular settings file")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        return stream.read()


def _write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def _paths(profile):
    return (profile, profile.with_name(_AUDIO))


def _digest(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def latest(profile):
    folder = profile.parent/"backups"
    if folder.is_symlink() or not folder.is_dir():
        return None
    return max((p for p in folder.glob("reset-*") if not p.is_symlink() and p.is_dir()
                and (p/_MANIFEST).is_file()), default=None)


def snapshot(profile, current, tag):
    folder = profile.parent/"backups"
    if profile.parent.is_symlink() or folder.is_symlink():
        raise ValueError("Refusing to follow a configuration link")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    pending = Path(tempfile.mkdtemp(dir=folder,prefix=".saving-"))
    checks = {}
    for path, data in zip(_paths(profile),current):
        if data is not None:
            _write(pending/path.name, data)
        checks[path.name] = _digest(data)
    _write(pending/_MANIFEST, json.dumps(checks).encode())
    if _verified(profile,pending)!=current:
        raise ValueError("Failed to verify backup")
    destination = folder/f"{tag}-{time.time_ns()}-{pending.name[8:]}"
    pending.rename(destination)
    return destination


def _verified(profile, directory):
    checks = json.loads(_read(directory/_MANIFEST) or b"null")
    data = tuple(_read(directory/f.name) for f in _paths(profile))
    if checks != {f.name:_digest(b) for f,b in zip(_paths(profile),data)}:
        raise ValueError("Backup contents changed")
    return data


def _apply(profile, data, tag):
    paths = _paths(profile)
    current = tuple(_read(p) for p in paths)
    copy = snapshot(profile,current,tag)
    if current!=tuple(_read(p) for p in paths):
        raise ValueError("Settings changed during backup")
    first, second = paths
    _write(first, data[0])
    try:
        _write(second, data[1])
    except OSError:
        if current[0] is None:
            first.unlink(missing_ok=True)
        else:
            _write(first,current[0])
        raise
    return copy


def _defaults():
    return (json.dumps(engine.defaults()).encode(),json.dumps(setup_state.DEFAULTS).encode())


def reset(profile):
    return _apply(profile,_defaults(),"reset")


def restore(profile):
    directory = latest(profile)
    if directory is None:
        raise ValueError("No previous settings")
    original = _verified(profile,directory)
    data = tuple(raw if raw is not None else fallback for raw,fallback in zip(original,_defaults()))
    engine.validate(json.loads(data[0].decode("utf-8")))
    if not setup_state.valid(json.loads(data[1].decode("utf-8"))):
        raise ValueError("Invalid audio choices")
    return _apply(profile,data,"before-restore")
