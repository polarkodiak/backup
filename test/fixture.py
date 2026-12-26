"""Shared test tools and pseudo-terminal driver."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import secrets
import select
import sys
import time

sys.dont_write_bytecode = True
MAC = sys.platform == "darwin"
SOURCE = Path(os.environ.get("BOXBACKUP") or Path(__file__).resolve().parents[1] / "backup.py")
TOOLS = Path(os.environ.get("BOXBACKUP_TOOLS") or SOURCE.resolve().parent / "tools")
loader = importlib.machinery.SourceFileLoader("boxbackup", str(SOURCE))
b = importlib.util.module_from_spec(importlib.util.spec_from_loader("boxbackup", loader))
loader.exec_module(b)


class Terminal:
    """Runs one boxbackup command the way a person does, in a terminal."""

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

    def answer(self, prompt, reply):
        self.expect(prompt)
        # Password prompts flush earlier input, so wait until they have switched echo off.
        time.sleep(.1)
        os.write(self.fd, reply.encode() + b"\n")

    def finish(self, limit=120):
        end = time.time() + limit
        while self.read():
            if time.time() > end:
                raise AssertionError(f"Did not finish:\n{self.seen[-3000:]}")
        self.status = os.waitstatus_to_exitcode(os.waitpid(self.pid, 0)[1])
        os.close(self.fd)
        return self.seen


def digest_shown(seen):
    """The last inventory value on the screen, which is the one to save."""
    values = re.findall(r"Inventory SHA-256: ([0-9a-f]{64})", seen)
    return values[-1] if values else None


def passwords():
    return {name: b.new_password(name) for name in b.NAMES}


def random_file(path, count):
    path.write_bytes(secrets.token_bytes(count))
