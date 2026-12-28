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
import subprocess
import sys
import threading
import time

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


def passwords():
    return {name: b.new_password(name) for name in b.NAMES}


def random_file(path, count):
    path.write_bytes(secrets.token_bytes(count))
