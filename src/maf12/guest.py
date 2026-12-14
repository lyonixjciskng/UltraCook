"""Disposable Linux shell. Only approved byte strings go into RAM, no NIC or host filesystem."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import threading
from .machine import Cpio, emulator

INIT = b"""#!/bin/busybox sh
set -eu
export PATH=/bin
/bin/busybox --install -s /bin
cd /work
set +e
( ulimit -f 128; timeout 12 sh /task </dev/null ) > /out 2>&1
rc=$?
printf '\\n__UC_STATUS__%s\\n' "$rc"
head -c 8192 /out | base64
printf '\\n__UC_NOTES__\\n'
head -c 8192 notes | base64
printf '\\n__UC_END__\\n'
poweroff -f
"""


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def available(base, manifest_sha256):
    try:
        return (os.name == "nt" and base.resolve() == base and digest(base/"assets.json") == manifest_sha256
                and (base/"qemu/qemu-system-x86_64.exe").is_file())
    except OSError:
        return False


def verify(base, manifest_sha256):
    if not available(base, manifest_sha256):
        raise ValueError("unavailable_guest")
    raw = (base/"assets.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest_sha256:
        raise ValueError("guest_drift")
    expected = json.loads(raw)
    if not {"busybox", "kernel", "ld-musl-x86_64.so.1", "qemu/qemu-system-x86_64.exe"} <= set(expected):
        raise ValueError("incomplete_guest")
    # Include adjacent DLLs in the check before spawning the emulator.
    actual = {f.relative_to(base).as_posix() for f in base.rglob("*") if f.is_file() and f != base/"assets.json"}
    if actual != set(expected) or any((base/f).resolve()!=base/f or digest(base/f)!=h for f,h in expected.items()):
        raise ValueError("guest_drift")


def image(base, path, command, files):
    with path.open("wb") as stream:
        archive = Cpio(stream)
        for folder in ("bin","dev","lib","tmp","work"):
            archive.entry(folder,stat.S_IFDIR | 0o755)
        archive.entry("dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
        archive.entry("dev/null", stat.S_IFCHR | 0o666, major=1, minor=3)
        for name in ("bin/busybox","lib/ld-musl-x86_64.so.1"):
            archive.file(name,base/Path(name).name,0o755)
        content={"init":INIT, "task":command.encode(), **{"work/"+k:v.encode() for k,v in files.items()}}
        for name, blob in content.items():
            archive.entry(name,stat.S_IFREG | (0o755 if name=="init" else 0o600),len(blob),io.BytesIO(blob))
        archive.entry("TRAILER!!!",0)


def shell(base, command, files, *, manifest_sha256):
    if (not command.strip() or len(command.encode())>4096 or "\0" in command
            or any(not re.fullmatch("notes|source[0-9]+|goal", k) for k in files)
            or sum(len(s.encode()) for s in files.values())>128000):
        raise ValueError("invalid_guest_inputs")
    verify(base, manifest_sha256)
    env={k:os.environ[k] for k in ("SystemRoot","WINDIR","TEMP","TMP") if k in os.environ}
    env["PATH"]=str(Path(env["SystemRoot"])/"System32")
    with tempfile.TemporaryDirectory(prefix="maf12-") as work:
        image(base, Path(work)/"initrd", command, files)
        with subprocess.Popen(emulator(base,256),cwd=work,env=env,stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW) as child:
            timer=threading.Timer(40,child.kill)
            timer.start()
            try:
                raw=child.stdout.read(65537)
                if len(raw)>65536:child.kill()
                code=child.wait(timeout=5)
            finally:
                timer.cancel()
                if child.poll() is None:child.kill()
    match=re.search(rb"\n__UC_STATUS__(\d+)\n([A-Za-z0-9+/=\n]*)\n__UC_NOTES__\n([A-Za-z0-9+/=\n]*)\n__UC_END__\n",raw.replace(b"\r",b""))
    if code or not match:
        raise ValueError("guest_no_result")
    def field(n):
        return base64.b64decode(match[n].replace(b"\n",b""),validate=True).decode("utf-8","replace")
    return dict(status=int(match[1]),stdout=field(2),notes=field(3))
