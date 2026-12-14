"""Linux boot primitives from tooling/isolation/guest/runner.py for the sealed runtime."""
import shutil
import stat

class Cpio:
    """Linux newc initramfs. Preserve POSIX metadata without extracting onto NTFS."""
    def __init__(self, stream):
        self.stream = stream
        self.ino = 0

    def entry(self, name, mode, size=0, reader=None, uid=0, gid=0, major=0, minor=0):
        name_bytes = name.encode() + b"\0"
        self.ino += 1
        fields = (self.ino, mode, uid, gid, 1, 0, size, 0, 0, major, minor, len(name_bytes), 0)
        header = b"070701" + "".join(f"{n:08x}" for n in fields).encode()
        self.stream.write(header + name_bytes + bytes(-(len(header) + len(name_bytes)) % 4))
        if reader is not None:
            shutil.copyfileobj(reader, self.stream, length=1024 * 1024)
        self.stream.write(bytes(-size % 4))

    def file(self, name, path, mode=0o644):
        with path.open("rb") as stream:
            self.entry(name, stat.S_IFREG | mode, path.stat().st_size, stream)


def emulator(folder, memory):
    qemu = folder / "qemu"
    # TCG's emulated IO-APIC timer failed the Linux boot probe under host load.
    # A single vCPU with the legacy interrupt controller suffices for Rust -j1.
    return [str(qemu / "qemu-system-x86_64.exe"), "-L", str(qemu / "share"), "-nodefaults",
            "-machine", "pc,accel=tcg", "-cpu", "max", "-smp", "1", "-m", str(memory),
            "-display", "none", "-serial", "stdio", "-monitor", "none", "-nic", "none", "-no-reboot",
            "-kernel", str(folder/"kernel"), "-initrd", "initrd", "-append",
            "console=ttyS0 rdinit=/init loglevel=3 panic=1 noapic"]
