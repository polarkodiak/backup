"""Shared by the tests: a local SFTP server, and rrbackup pointed at it instead of Hetzner or HostBrr."""
import contextlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import secrets
import select
import socket
import struct
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

sys.dont_write_bytecode = True
MAC = sys.platform == "darwin"
SOURCE = Path(os.environ.get("RRBACKUP") or Path(__file__).resolve().parents[1] / "backup.py")
TOOLS = Path(os.environ.get("RRBACKUP_TOOLS") or SOURCE.resolve().parent / "tools")
loader = importlib.machinery.SourceFileLoader("rrbackup", str(SOURCE))
b = importlib.util.module_from_spec(importlib.util.spec_from_loader("rrbackup", loader))
loader.exec_module(b)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    """rclone's SFTP server, holding what a login sees: a sub-account's directory, or a home folder at HostBrr."""

    def __init__(self, work, user, password, root, extra_env=None):
        self.port, self.root = free_port(), root
        root.mkdir(parents=True, exist_ok=True)
        key = work / f"hostkey-{user}"
        if not key.exists():
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        out = subprocess.check_output(["ssh-keygen", "-lf", str(key)]).decode()
        self.pin = out.split()[1]
        self.command = [str(TOOLS / "rclone"), "serve", "sftp", str(root), "--addr", f"127.0.0.1:{self.port}",
                        "--user", user, "--dir-cache-time", "1s", "--key", str(key)]
        self.env = dict(HOME=str(work), PATH="/usr/bin:/bin", RCLONE_CONFIG="/dev/null", RCLONE_PASS=password)
        self.process = None
        self.up()

    def up(self):
        self.process = subprocess.Popen(self.command, env=self.env, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                return
            except OSError:
                time.sleep(.1)
        raise RuntimeError("The test server did not start")

    def down(self):
        self.process.terminate()
        self.process.wait(timeout=10)


class Terminal:
    """Runs one rrbackup command the way a person does, in a terminal."""

    def __init__(self, command, env):
        import pty
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.execve(command[0], command, env)
        self.seen, self.at, self.status = "", 0, None

    def read(self, wait=.2):
        if not select.select([self.fd], [], [], wait)[0]:
            return True
        try:
            data = os.read(self.fd, 65536)
        except OSError:
            data = b""
        self.seen += data.decode(errors="replace")
        return bool(data)

    def expect(self, text, limit=90):
        end = time.time() + limit
        while text not in self.seen[self.at:]:
            if not self.read() and text not in self.seen[self.at:] or time.time() > end:
                raise AssertionError(f"Expected {text!r}, saw:\n{self.seen[-3000:]}")
        self.at = self.seen.index(text, self.at) + len(text)

    def send(self, data, limit=90):
        """Type or paste. Like Terminal, this goes on reading meanwhile. Otherwise, with a longer text, the shell
        could wait until its output is read while this waits until the shell reads."""
        end = time.time() + limit
        os.set_blocking(self.fd, False)
        try:
            while data:
                self.read(0)
                try:
                    data = data[os.write(self.fd, data[:256]):]
                except BlockingIOError:
                    time.sleep(.01)
                if data and time.time() > end:
                    raise AssertionError(f"Could not send {data[:200]!r}, saw:\n{self.seen[-3000:]}")
        finally:
            os.set_blocking(self.fd, True)

    def answer(self, prompt, reply):
        self.expect(prompt)
        # Password prompts flush earlier input, so wait until they have switched echo off.
        time.sleep(.1)
        self.send(reply.encode() + b"\n")

    def paste(self, body, *replies, result):
        """Paste a command block into a shell, answer its questions and return what follows the result."""
        time.sleep(.5)
        # Terminal sends pasted text like this.
        self.send(b"\x1b[200~" + body.rstrip().encode() + b"\x1b[201~\n")
        # The shell shows the pasted text, questions included, until this says that it runs it. Only then answer.
        self.expect("\x1b[?2004l")
        for prompt, reply in replies:
            self.expect(prompt) if reply is None else self.answer(prompt, reply)
        self.expect(result)
        return self.seen[self.at:]

    def finish(self, limit=300):
        """The limit only finds a program that hangs. A busy test machine can need minutes for a large restore."""
        end = time.time() + limit
        while self.read():
            if time.time() > end:
                raise AssertionError(f"Did not finish:\n{self.seen[-3000:]}")
        while not (done := os.waitpid(self.pid, os.WNOHANG))[0]:
            if time.time() > end:
                raise AssertionError(f"Did not end:\n{self.seen[-3000:]}")
            time.sleep(.02)
        self.status = os.waitstatus_to_exitcode(done[1])
        os.close(self.fd)
        return self.seen


def digest_shown(seen):
    """The last inventory value on the screen, which is the one to save."""
    values = re.findall(r"Inventory SHA-256: ([0-9a-f]{64})", seen)
    return values[-1] if values else None


class Relay:
    """Passes connections on to a server and counts them, because HostBrr allows only a few."""

    def __init__(self, port):
        self.target, self.open, self.peak, self.total = port, 0, 0, 0
        self.lock = threading.Lock()
        self.listener = socket.create_server(("127.0.0.1", 0), backlog=50)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(client,), daemon=True).start()

    def serve(self, client):
        with self.lock:
            self.open, self.total = self.open + 1, self.total + 1
            self.peak = max(self.peak, self.open)
        with client, socket.create_connection(("127.0.0.1", self.target)) as server:
            back = threading.Thread(target=self.copy, args=(server, client), daemon=True)
            back.start()
            self.copy(client, server)
            back.join()
        with self.lock:
            self.open -= 1

    @staticmethod
    def copy(one, two):
        with contextlib.suppress(OSError):
            while data := one.recv(1 << 16):
                two.sendall(data)
        for side in (one, two):
            with contextlib.suppress(OSError):
                side.shutdown(socket.SHUT_RDWR)


# Every name in Apple's own header for how a device is connected. mac.py compares this with the header.
APPLE_CONNECTIONS = {"ATA", "ATAPI", "Apple Fabric", "Fibre Channel Interface", "FireWire", "PCI", "PCI-Express", "SAS", "SATA", "SCSI Parallel Interface",
                     "Secure Digital", "USB", "Virtual Interface"}


class Drives:
    """What macOS says about drives. mac.py compares these answers with those of a real Mac. Each drive is on a device of its own,
    unless a test puts it on another one's."""

    def __init__(self):
        self.known, self.devices = {}, {}  # The volumes by name, and their devices, such as disk4.

    def add(self, name, uuid, device=None):
        """The volume disk5s1 is in the container disk5, which is on disk4s2, a part of the device disk4."""
        number = 4 + 2 * len(self.known)
        self.known[name] = SimpleNamespace(uuid=uuid, device=device or f"disk{number}", volume=f"disk{number + 1}s1", info={}, listed={})
        self.devices.setdefault(device or f"disk{number}", {})
        return self.known[name]

    def info(self, path):
        """diskutil info -plist, for a volume by its path, or for a device by its name."""
        if isinstance(path, str) and "/" not in path:
            whole = path.partition("s2")[0]
            answer = dict(dict(DeviceIdentifier=path, ParentWholeDisk=whole, WholeDisk=path == whole, BusProtocol="USB", VirtualOrPhysical="Physical",
                               Internal=False), **self.devices[whole])
            if path != whole:
                answer.pop("VirtualOrPhysical", None)  # macOS says this only about a whole device, not about a part or a volume.
            return answer
        drive = self.known.get(Path(path).name)
        if not drive:
            raise subprocess.CalledProcessError(1, ["/usr/sbin/diskutil", "info", "-plist", str(path)], b"", b"Could not find disk")
        return dict(dict(MountPoint=str(path), Internal=False, FilesystemType="apfs", FileVault=True, Encryption=True, Locked=False,
                         DeviceIdentifier=drive.volume, ParentWholeDisk=drive.volume[:-2], VolumeName=Path(path).name, VolumeUUID=drive.uuid,
                         BusProtocol="USB"), **drive.info)

    def containers(self):
        """diskutil apfs list -plist. The volumes on one device are in one container here."""
        found = {}
        for name, drive in self.known.items():
            found.setdefault(drive.device, []).append((drive.volume[:-2], dict(dict(
                DeviceIdentifier=drive.volume, Name=name, APFSVolumeUUID=drive.uuid, Encryption=True, FileVault=True, Locked=False,
                CryptoMigrationOn=False, Roles=[]), **drive.listed)))
        return [dict(ContainerReference=volumes[0][0], PhysicalStores=[dict(DeviceIdentifier=device + "s2")], Volumes=[volume for _, volume in volumes])
                for device, volumes in found.items()]


def passwords():
    return {name: b.new_password(name) for name in b.NAMES}


# What macOS stores in such a file if there is nothing for very old programs. mac.py looks whether it still does.
NO_FORK = struct.pack(">4I", 256, 256, 0, 30) + b"This resource fork intentionally left blank   ".ljust(240, b"\0") + struct.pack(">4I", 256, 256, 0, 30) \
    + struct.pack(">IHBBHHh", 0, 0, 0, 0, 28, 30, -1)


def tag_list(finder=bytes(32), **tags):
    """The part of a companion file with the tags. Where it starts in the file is known only later."""
    def at(start):
        names = [name.replace("__", ".").encode() + b"\0" for name in tags]
        place = 70 + sum((11 + len(name) + 3) // 4 * 4 for name in names)
        entries, bodies = b"", b""
        for name, body in zip(names, tags.values()):
            entries += (struct.pack(">IIHB", start + place + len(bodies), len(body), 0, len(name)) + name).ljust((11 + len(name) + 3) // 4 * 4, b"\0")
            bodies += body
        total = start + place + len(bodies)
        return finder + b"\0\0ATTR" + struct.pack(">IIII12xHH", 0, total, start + place, len(bodies), 0, len(tags)) + entries + bodies
    return at


def companion(*parts, magic=0x00051607, version=0x00020000, count=None, shift=0, more=b""):
    """A file in which macOS keeps tags on a drive that can't store them. Each part has a number and its contents."""
    parts = parts or ((9, tag_list()), (2, NO_FORK))
    place, bodies = 26 + 12 * len(parts), []
    head = struct.pack(">II16xH", magic, version, len(parts) if count is None else count)
    for kind, body in parts:
        bodies.append(body(place) if callable(body) else body)
        head += struct.pack(">III", kind, place + shift, len(bodies[-1]))
        place += len(bodies[-1])
    return head + b"".join(bodies) + more


def random_file(path, count):
    path.write_bytes(secrets.token_bytes(count))
