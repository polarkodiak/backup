"""Use rrbackup like a person would, through setup, routine backups, mistakes, attacks and lost Macs.

Runs only against made-up files, a local server and, on a Mac, new virtual drives."""
import concurrent.futures
import filecmp
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs
from fixture import MAC, Relay, Server, Terminal, TOOLS, b, digest_shown, passwords, random_file

CLI = [sys.executable if not MAC else "/usr/bin/python3", "-E", "-s", str(Path(__file__).with_name("cli.py"))]
HETZNER, HOSTBRR = b.PROVIDERS["hetzner"], b.PROVIDERS["hostbrr"]
MAIN = "u123456"


class Case:
    def __init__(self, base, volumes, provider):
        self.work = Path(tempfile.mkdtemp(dir=base)).resolve()
        self.home, self.volumes, self.pw = self.work / "home", volumes, passwords()
        self.home.mkdir()
        self.store = self.work / "box/home"
        self.folder = self.store / b.FOLDER
        self.provider, self.hetzner = provider, provider is HETZNER
        self.user = "u123456-sub1" if self.hetzner else "abcd1234"
        self.login = (("or HostBrr? ", provider.name), (f"like {provider.example.split()[-1]}: ", self.user))
        self.root = self.folder if self.hetzner else self.store
        self.server = Server(self.work, self.user, self.pw["Access"], self.root)
        if not self.hetzner:
            # A new account at HostBrr already has folders of its control panel.
            for name in ("domains/macdrive.example/public_html", "backups", "imap"):
                (self.store / name).mkdir(parents=True)
            (self.store / ".shadow").write_text("x")
        self.servers = {self.user: (self.server.port, self.server.pin)}
        self.extra, self.others, self.saved, self.zone = {}, [], {}, "America/Denver"
        tag = self.work.name[-6:]
        self.source, self.spare = volumes.make("Family Photos " + tag), volumes.make("Spare " + tag)
        folder = self.source / "Trips"
        folder.mkdir()
        (folder / "Day One.txt").write_text("hello")
        (folder / "IMG [1]*.jpg").write_text("brackets")
        (folder / "café ünï.txt").write_text("accents")
        random_file(self.source / "big.bin", 3_000_000)

    def env(self):
        return dict(HOME=str(self.home), PATH="/usr/bin:/bin:/usr/sbin:/sbin", TERM="xterm", LANG="en_US.UTF-8",
                    TZ=self.zone, TMPDIR=str(self.work), RRBACKUP=os.environ.get("RRBACKUP", ""), RRBACKUP_TOOLS=str(TOOLS),
                    RRBACKUP_TEST=json.dumps(dict(servers=self.servers, volumes=str(self.source.parent), **self.extra)))

    def secrets(self, first="Access", **changed):
        pw = dict(self.pw, **changed)
        return [(f"{name} password: ", pw[name]) for name in (first, "Crypt", "Salt", "Restic")]

    def begin(self, command, *steps):
        terminal = Terminal(CLI + command.split(), self.env())
        if command in ("check", "check --continue"):
            terminal.answer(*self.proof())
        for prompt, reply in steps:
            terminal.answer(prompt, reply)
        return terminal

    def finish(self, terminal):
        """Like a careful person, save the last inventory value that each Mac shows."""
        seen = terminal.finish()
        self.saved[self.home] = digest_shown(seen) or self.saved.get(self.home, "0" * 64)
        return seen

    def run(self, command, *steps, status=0, has=(), lacks=()):
        terminal = self.begin(command, *steps)
        seen = self.finish(terminal)
        assert terminal.status == status, f"{command}: exit {terminal.status}, expected {status}\n{seen[-3000:]}"
        for text in (has,) if isinstance(has, str) else has:
            assert text in seen, f"{command}: {text!r} not in\n{seen[-3000:]}"
        for text in (lacks,) if isinstance(lacks, str) else lacks:
            assert text not in seen, f"{command}: unexpected {text!r} in\n{seen[-3000:]}"
        for value in self.pw.values():
            assert value not in seen, f"{command} showed a password"
        return seen

    def start(self):
        return self.run("start", *self.login, ("back up: ", self.source.name), ("continue: ", "NEW"),
                        *self.secrets(), has=("SETUP COMPLETE", "Both encryption layers confirmed"))

    def backup(self, *steps, **options):
        options.setdefault("has", "BACKUP COMPLETE")
        return self.run("backup", self.proof(), *self.secrets(), *steps, **options)

    def proof(self):
        return "you saved: ", self.saved[self.home]

    def restored(self, seen):
        return Path(seen.split("Your files are in ")[1].splitlines()[0].strip())

    def settle(self):
        """The test server may remember its folders for a second. Wait after changing them directly."""
        time.sleep(1.5)

    def stored(self):
        return sum(p.stat().st_size for p in self.store.rglob("*") if p.is_file())

    @property
    def records(self):
        return self.home / ".rrbackup/state.json"

    def state(self):
        return json.loads(self.records.read_text())

    def box(self):
        """A direct connection, for playing the attacker."""
        env = dict(b.base_environment(), HOME=str(self.home), RESTIC_CACHE_DIR=str(self.work / "attacker"))
        def hide(name):
            return b.run([str(TOOLS / "rclone"), "obscure", "-"], env, self.pw[name].encode()).decode().strip()
        env.update(RCLONE_CONFIG_STORAGE_TYPE="local", RCLONE_CONFIG_SECRET_TYPE="crypt",
                   RCLONE_CONFIG_SECRET_REMOTE=str(self.folder / "backup"),
                   RCLONE_CONFIG_SECRET_PASSWORD=hide("Crypt"), RCLONE_CONFIG_SECRET_PASSWORD2=hide("Salt"))
        b.TOOLS = TOOLS
        return b.Box(self.provider, env, self.pw["Restic"])

    def forget_mac(self):
        """The Mac is lost. A new one has nothing on it."""
        self.home = self.work / ("newmac" + secrets.token_hex(2))
        self.home.mkdir()

    def close(self):
        for server in [self.server] + self.others:
            server.down()
        for drive in (self.source, self.spare):
            self.volumes.remove(drive)


def same(one, two):
    result = filecmp.dircmp(one, two, ignore=list(b.SKIPPED) + [".DS_Store"])
    assert not (result.left_only or result.right_only or result.funny_files), (result.left_only, result.right_only)
    _, wrong, errors = filecmp.cmpfiles(one, two, result.common_files, shallow=False)
    assert not wrong and not errors, (wrong, errors)
    for name in result.common_dirs:
        same(Path(one) / name, Path(two) / name)


NEWEST = ("the newest: ", "")
ALL = ("for everything: ", "")


def attribute(path, value=None):
    """Set or read an extended attribute, which is how macOS stores Finder tags."""
    if MAC:
        command = ["xattr", "-w", "com.example.tag", value] if value else ["xattr", "-p", "com.example.tag"]
        return subprocess.run(command + [str(path)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip()
    return os.setxattr(path, "user.tag", value.encode()) if value else os.getxattr(path, "user.tag").decode()


def routine(c):
    attribute(c.source / "Trips/Day One.txt", "blue")
    os.utime(c.source / "Trips/Day One.txt", (1e9, 1e9))
    c.start()
    # Until there is a backup, a value that got lost is shown again.
    value = c.saved[c.home]
    c.run("start", has="Save the value below")
    assert c.saved[c.home] == value
    c.backup(has=("BACKUP COMPLETE", "Backup 1 ", "a full check is due"))
    c.run("start", status=1, has="already complete", lacks="SHA-256:")
    (c.source / "Trips/new.txt").write_text("second")
    c.backup(has=("Backup 2 ", "1 new, 0 changed"))
    c.run("list", *c.secrets(), has=("Backup 1 ", "Backup 2 "), lacks="WARNING")
    seen = c.run("restore", *c.secrets(), ("the newest: ", "1"), ALL, ("own disk: ", c.spare.name))
    assert not (c.restored(seen) / "Trips/new.txt").exists()
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    same(c.source, c.restored(seen))
    c.run("compare", ("the originals: ", c.source.name), ("the copy: ", f"{c.spare.name}/{c.restored(seen).name}"),
          has="SAME. All 5 files", lacks=("different physical drive", "VERIFIED"))
    c.extra["separate"] = True
    offline = ("the originals: ", c.source.name), ("the copy: ", f"{c.spare.name}/{c.restored(seen).name}")
    c.extra = dict(together=True)
    c.run("compare --offline", *offline, status=1, has="Not an offline copy", lacks="SAME")
    c.extra = dict(separate=True)
    folder = c.restored(seen)
    c.run("compare --offline", *offline, has=("The copy is on a different physical drive", "SAME. All 5 files", "OFFLINE COPY VERIFIED"))
    c.extra = {}
    assert not folder.exists()
    copy = folder.with_name(folder.name.replace("Restored-", "Verified-")) / "Trips/Day One.txt"
    assert attribute(copy) == "blue" and copy.stat().st_mtime == 1e9
    before = c.records.read_bytes()
    c.run("check", *c.secrets(), has=("Part 3 of 3", "FULL CHECK COMPLETE"), lacks="NOTE")
    assert c.records.read_bytes() == before, "check changed the inventory"
    c.backup(has="BACKUP COMPLETE", lacks="a full check is due")


def finding(c):
    trips = c.source / "Trips"
    # Mac screenshots have a narrow space before PM. Accents can be stored as separate characters.
    names = ("Screenshot 2026-12-24 at 3.04.05\u202fPM.png", "re\u0301sume\u0301.txt", "plan [final].txt", "odd\x1b[31m.txt",
             "two\nlines.txt", "two?lines.txt", "two\\nlines.txt", "end ", "$(id)`id`'\".txt")
    for name in names:
        (trips / name).write_text(name)
    # The drive holds a copy of its own path, as after copying a whole Mac.
    nested = c.source / str(trips)[1:]
    nested.mkdir(parents=True)
    (nested / "Day One.txt").write_text("nested")
    c.start()
    c.backup()
    c.backup()
    c.run("find", ("*.jpg: ", "img*"), *c.secrets(), has="/Trips/IMG [1]*.jpg   (backup 1 to 2)")
    for name, typed in zip(names, ("Screenshot 2026-12-24 at 3.04.05 PM.png", "r\u00e9sum\u00e9.txt", "Plan [final].txt")):
        c.run("find", ("*.jpg: ", typed), *c.secrets(), has=f"/Trips/{b.spelled(name)}   (backup 1 to 2)")
    c.run("find", ("*.jpg: ", "nothing-like-this"), *c.secrets(), status=1, has="Nothing found")
    # Whatever find shows brings back exactly that file.
    seen = c.run("find", ("*.jpg: ", "*"), *c.secrets(), has="/Trips/odd\\u001b[31m.txt ", lacks="\x1b[31m")
    shown = [line.partition("   (backup")[0] for line in seen.splitlines() if "   (backup" in line]
    # A real drive also has the folders that macOS manages.
    assert len(shown) == len(set(shown)) == sum(path.relative_to(c.source).parts[0] not in b.SKIPPED for path in c.source.rglob("*")), shown
    for text in [text for text in shown if text.startswith("/Trips/") and "IMG" not in text] + [f"{nested}/Day One.txt"[len(str(c.source)):]]:
        assert text in shown, text
        real = b.unspelled(text)
        seen = c.run("restore", *c.secrets(), NEWEST, ("for everything: ", text), ("own disk: ", c.spare.name),
                     has=("Found: a file", "SELECTED FILES RESTORED", "only one part of that backup: " + text), lacks="RESTORE COMPLETE")
        found, folder = [path for path in c.restored(seen).rglob("*") if path.is_file()], c.restored(seen)
        assert folder.name.startswith("Part-"), folder
        assert [str(path)[len(str(folder)):] for path in found] == [real], (found, real)
        assert found[0].read_bytes() == Path(str(c.source) + real).read_bytes()
        shutil.rmtree(folder)
    # A path that starts with the drive isn't taken for one without it.
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", str(c.source / "Trips/new.txt")), status=1,
          has=("Nothing in this backup matches", "Leave out"))
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/trips"), status=1, has="Capital letters count")
    for path in ("/Trips/IMG [1]*.jpg", "/Trips/café ünï.txt", "/Trips/"):
        seen = c.run("restore", *c.secrets(), NEWEST, ("for everything: ", path), ("own disk: ", c.spare.name),
                     has="SELECTED FILES RESTORED", lacks="RESTORE COMPLETE")
        place = path.rstrip("/")
        found = c.restored(seen)
        assert [p.name for p in found.iterdir()] == ["Trips"]
        if place == "/Trips":
            same(c.source / "Trips", found / "Trips")
        else:
            assert (found / place[1:]).read_bytes() == (c.source / place[1:]).read_bytes()
            assert len(list((found / "Trips").iterdir())) == 1


def restore_choices(c):
    c.start()
    c.backup()
    c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.source.name), status=1, has="Choose a different one")
    c.run("restore", *c.secrets(), ("the newest: ", "7"), status=1, has="no backup with that number")
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Trips/../x"), status=1, has="must start with /")
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Nope"), status=1, has="Nothing in this backup matches")
    assert not list(c.spare.iterdir()) or MAC
    c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", "Not Connected"), status=1, has="No drive named")
    c.extra["filevault"] = False
    c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", "THIS MAC"), status=1, has="FileVault is off")
    c.extra["filevault"] = True
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", "THIS MAC"))
    assert c.restored(seen).parent == c.home
    same(c.source, c.restored(seen))


def in_the_way(c):
    """Something else writes into the new folder while restic fills it. restic then leaves out what belongs there, and still ends
    without an error. That must never be called complete."""
    names = {"file": "Trips/Day One.txt", "empty": "empty", "link": "link"}
    (c.source / "empty").touch()
    (c.source / "link").symlink_to("big.bin")
    (c.source / "Trips/.DS_Store").write_text("how Finder shows it")
    (c.source / "Trips/up").symlink_to("../big.bin")
    c.start()
    c.backup()
    places = []

    def restore(act, *, path="", **options):
        """act gets the new folder as soon as there is one. restic needs longer to begin."""
        ended, before = threading.Event(), set(c.spare.glob("Unfinished-*"))

        def watch():
            while not ended.is_set():
                for place in set(c.spare.glob("Unfinished-*")) - before:
                    places.append(place)
                    return act(place)
        helper = threading.Thread(target=watch)
        helper.start()
        try:
            return c.run("restore", *c.secrets(), NEWEST, ("for everything: ", path), ("own disk: ", c.spare.name), **options)
        finally:
            ended.set()
            helper.join()

    def put(name, make):
        def act(place):
            (place / name).parent.mkdir(exist_ok=True)
            make(place / name)
        return act
    unfinished, left_out = "NOT EVERYTHING IS AS IN THE BACKUP", "was left out, because something else was in its place"
    never = ("RESTORE COMPLETE", "FILES RESTORED", "Your files are in", "KEPT ON THIS MAC")
    for name, make in ((names["file"], lambda path: path.write_text("HELLO")), (names["file"], lambda path: path.write_text("")), (names["empty"], lambda path: path.touch()),
                       (names["link"], lambda path: path.symlink_to("big.bin"))):
        for path in ("", "/" + name):
            seen = restore(put(name, make), path=path, status=1, has=(unfinished, f"/{name}: {left_out}", "not-restored.txt"), lacks=never)
            assert (c.home / ".rrbackup/not-restored.txt").read_text() == f"/{name}\t{left_out}\n" and places[-1].is_dir(), seen
    seen = restore(put("mine.txt", lambda path: path.write_text("x")), status=1, has=(unfinished, "/mine.txt: is not from the backup"), lacks=never)
    # What is in the way is of another kind. restic puts a folder in the place of a file, but not a file in the place of a folder.
    restore(put("big.bin", lambda path: path.mkdir()), status=1, lacks=never)
    same(c.source, c.restored(restore(lambda place: (place / "Trips").write_text("x"), has="RESTORE COMPLETE")))
    # Finder's own files hurt nobody.
    for path in ("", "/Trips"):
        seen = restore(put("Trips/.DS_Store", lambda path: path.write_text("Finder was here")), path=path, has="FILES RESTORED" if path else "RESTORE COMPLETE", lacks="WARNING")
        assert (c.restored(seen) / "Trips/.DS_Store").read_text() == "Finder was here"
    same(c.source, c.restored(restore(lambda place: None, has="RESTORE COMPLETE")))
    # A link with a full path opens the original, not what was restored. That is said, and the copy is still the same as the drive.
    (c.source / "original").symlink_to(c.source / "big.bin")
    (c.source / "Trips/elsewhere").symlink_to("../../nothing here")
    c.backup()
    seen = restore(lambda place: None, has=("WARNING: 2 link(s) in this folder lead out of it", "See 'Links'", "RESTORE COMPLETE"))
    assert set((c.home / ".rrbackup/links.txt").read_text().splitlines()) == {f"/original -> {c.source}/big.bin", "/Trips/elsewhere -> ../../nothing here"}
    c.run("compare", ("originals: ", c.source.name), ("the copy: ", str(c.restored(seen).relative_to(c.spare.parent))), has="SAME. ")


def lost_mac(c):
    c.start()
    c.backup()
    c.forget_mac()
    c.run("backup", status=1, has="rrbackup recover")
    # Without records it can't know which backup was the last one, so it offers none.
    c.run("restore", *c.login, *c.secrets(), ("number you want: ", ""), status=1, lacks=("press Return for 1", "WARNING"),
          has=("passwords are enough", "This Mac has no records of this backup", "no backup with that number"))
    seen = c.run("restore", *c.login, *c.secrets(), ("number you want: ", "1"), ALL, ("own disk: ", c.spare.name),
                 has=("You chose: Backup 1 ", "RESTORE COMPLETE", "Restored from: Backup 1 "))
    assert seen.index("You chose: ") < seen.index("Path to restore") < seen.index("Restoring to ")
    same(c.source, c.restored(seen))
    c.run("find", ("*.jpg: ", "day*"), *c.login, *c.secrets(), has="/Trips/Day One.txt   (backup 1)")


def new_mac(c):
    c.start()
    c.backup()
    c.forget_mac()
    steps = (*c.login, ("from now on: ", c.source.name), *c.secrets())
    c.run("reconnect", *steps, ("to stop: ", ""), status=1, has="Nothing was changed")
    c.run("reconnect", *steps, ("to stop: ", "MATCHES"), has="RECONNECTED")
    c.backup(has="Backup 2 ")
    c.run("start", status=1, has="already complete")
    c.forget_mac()
    c.run("start", *c.login, ("back up: ", c.source.name), ("continue: ", "NEW"), *c.secrets(), status=1,
          has="already holds a backup")
    assert not c.records.exists()


def inventory_recovery(c):
    c.start()
    c.backup()
    c.run("records", ("just saved: ", "0" * 64), status=1, has="not the SHA-256")
    right = ("just saved: ", c.saved[c.home])
    c.run("records", right, ("such as Records: ", c.source.name), status=1, has="Choose a different one")
    # On a Mac, both are on one disk image. On Linux, the test puts both on one device.
    c.extra = dict(together=True)
    c.run("records", right, ("such as Records: ", c.spare.name), status=1, has="Not an offline copy", lacks="SAVED")
    assert not list(c.spare.glob("Inventory-*"))
    c.extra = dict(separate=True)
    c.run("records", right, ("such as Records: ", c.spare.name), has="INVENTORY SAVED")
    c.extra = {}
    archive, = c.spare.glob("Inventory-*.json")
    kept, value = archive.read_bytes(), c.saved[c.home]
    assert kept == c.records.read_bytes()
    c.forget_mac()
    path = ("inventory file: ", str(archive))
    c.run("recover", ("inventory file: ", str(c.work / "nothing")), status=1, has="There is no such file")
    c.run("recover", path, ("with it: ", "0" * 64), status=1, has="Inventory does not match", lacks="password:")
    steps = (path, ("with it: ", value.upper()), *c.secrets(), NEWEST, ALL)
    c.run("recover", *steps, ("own disk: ", c.source.name), status=1, has="different one")
    for answer in ("", "ADOPT"):
        assert not c.records.exists()
        seen = c.run("recover", *steps, ("own disk: ", c.spare.name), ("to finish: ", answer),
                     has=("and no others", "RESTORE COMPLETE"))
        same(c.source, c.restored(seen))
    assert c.records.read_bytes() == kept
    c.saved[c.home] = value
    c.backup(has=("BACKUP COMPLETE", "Backup 2 "))
    # Later this Mac has a new backup elsewhere. The old one can still be opened with its saved inventory.
    kept_now = c.records.read_bytes()
    archive.write_bytes(kept_now)
    c.records.write_text(json.dumps(dict(c.state(), login=c.user[:-1] + "2", repository="a" * 64)))
    newer = c.records.read_bytes()
    c.run("recover", path, ("with it: ", b.digest(kept_now)), *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name),
          has="RESTORE COMPLETE", lacks="ADOPT")
    assert c.records.read_bytes() == newer
    c.records.write_bytes(kept_now)
    archive.write_bytes(kept)
    # The saved copy is now one backup behind.
    c.run("recover", *steps[:-2], status=1, has=("no record of", "Verified recovery"))


def changed_inventory(c):
    """Records that something else changed are never accepted, and never get a new valid value."""
    c.start()
    c.backup()
    c.backup()
    good, value = c.records.read_bytes(), c.saved[c.home]
    state = c.state()
    renamed = [dict(row, time="2020-01-01 10:00") for row in state["snapshots"]]
    for changed in (dict(state, snapshots=state["snapshots"][:-1]), dict(state, snapshots=renamed)):
        c.records.write_text(json.dumps(changed))
        altered = c.records.read_bytes()
        c.run("backup", c.proof(), status=1, has="not the SHA-256", lacks="password:")
        c.run("check", status=1, has="not the SHA-256", lacks="password:")
        c.run("check --data-only", *c.secrets(), has=("doesn't prove", "DATA CHECKED"), lacks="FULL CHECK")
        assert c.records.read_bytes() == altered and c.saved[c.home] == value
        c.run("records", ("just saved: ", value), status=1, has="not the SHA-256")
    c.records.write_bytes(good)
    c.backup(has="Backup 3 ")


def second_mac(c):
    """Two backups from another Mac don't lock out the first one."""
    c.start()
    c.backup()
    first = c.home
    c.forget_mac()
    c.run("reconnect", *c.login, ("from now on: ", c.spare.name), *c.secrets(), status=1,
          has="Give this drive that name")
    c.run("reconnect", *c.login, ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"))
    c.backup()
    c.backup()
    c.home = first
    c.run("check", *c.secrets(), status=1, has=("no record of", "run: rrbackup backup"), lacks="Part 1")
    c.backup(("to stop: ", "MINE"), has=("Newest backup so far: Backup 3 ", "Backup 4 ", "BACKUP COMPLETE"))
    c.run("list", *c.secrets(), lacks=("no record of", "NOT CONFIRMED", "INCOMPLETE"))
    c.backup(has="Backup 5 ", lacks="no record of")


def cut_off(c):
    """A run ends after the note about its backup was stored, but before this Mac has recorded that."""
    c.start()
    c.backup()
    box = c.box()
    name = b.run([str(TOOLS / "rclone"), "backend", "encode", "secret:", "restic/snapshots"], box.env).decode()
    folder = c.folder / "backup" / name.strip().strip('[]" \n')
    before = len(list(folder.iterdir()))
    random_file(c.source / "later.bin", 1_000_000)
    terminal = c.begin("backup", c.proof(), *c.secrets())
    end = time.time() + 60
    while len(list(folder.iterdir())) < before + 2 and time.time() < end:
        terminal.read(.01)
    os.killpg(terminal.pid, signal.SIGKILL)
    c.finish(terminal)
    c.settle()
    assert len(list(folder.iterdir())) == before + 2 and c.state()["snapshots"][-1]["unread"] is None
    # This is how the person continues: with the value on paper, which is from before that run.
    c.backup(("to stop: ", "MINE"), has=("no record of", "Backup 3 ", "BACKUP COMPLETE"))
    c.run("check", *c.secrets(), has="FULL CHECK COMPLETE")

    # The same, but the records already hold the backup without its note, and the person has their value.
    state = c.state()
    state["snapshots"][-1].update(status_id=None, unread=None)
    c.records.write_text(json.dumps(state))
    raw = c.records.read_bytes()
    c.saved[c.home] = b.digest(raw)
    c.run("check", *c.secrets(), has="FULL CHECK COMPLETE", lacks="STOP")
    assert c.records.read_bytes() == raw
    c.backup(has=("is marked complete. This Mac had not recorded that yet", "Backup 4 "), lacks="no record of")
    assert [row["unread"] for row in c.state()["snapshots"]] == [None, 0, 0, 0, 0], c.state()
    c.backup(has="Backup 5 ", lacks="had not recorded")


def rewritten(c):
    """Another program with all passwords changes the stored data during a check. The list of backups stays the same."""
    c.start()
    c.backup()
    box, extra = c.box(), c.work / "extra.bin"
    for command, note in (("check", "check.json"), ("check --data-only", "data.json")):
        random_file(extra, 1_000_000)
        terminal = c.begin(command, *c.secrets())
        terminal.expect("Part 2 of 3")
        os.killpg(terminal.pid, signal.SIGSTOP)
        try:
            before, listed = box.stored(), set(box.snapshots())
            added = json.loads(box.restic("backup", "--json", str(extra)).splitlines()[-1])["snapshot_id"]
            # rrbackup's own connection can't do this, because it is append-only.
            b.run([part.replace(" --append-only", "") for part in box.command("forget", added)], box.env, box.password)
            assert box.stored() != before and set(box.snapshots()) == listed
        finally:
            os.killpg(terminal.pid, signal.SIGCONT)
        seen = c.finish(terminal)
        assert terminal.status == 1 and "The stored data changed during the check" in seen, seen[-2000:]
        assert "Then run: rrbackup " + command in seen and "COMPLETE" not in seen and "DATA CHECKED" not in seen, seen[-2000:]
        assert not (c.home / ".rrbackup" / note).exists() and not (c.home / ".rrbackup/checked.txt").exists()
        c.settle()
    c.run("check", *c.secrets(), has="FULL CHECK COMPLETE")


def sample_interrupted(c):
    """If the check after an upload is cut off, that backup is known but not called complete."""
    c.start()
    c.backup()
    locked = c.source / "Trips/locked.txt"
    locked.write_text("secret")
    locked.chmod(0)
    terminal = c.begin("backup", c.proof(), *c.secrets())
    terminal.expect("downloading a 1 GB sample")
    os.write(terminal.fd, b"\x03")
    c.finish(terminal)
    assert terminal.status == 130 and len(c.state()["snapshots"]) == 3
    assert "locked.txt" in (c.home / ".rrbackup/unread.txt").read_text()
    c.run("list", *c.secrets(), has="NOT CONFIRMED", lacks="no record of")
    c.run("check", status=1, has="not the SHA-256", lacks="password:")
    c.run("restore", *c.secrets(), ("number you want: ", ""), status=1, has="The newest complete one is 1.")
    locked.chmod(0o600)
    # The last saved value is from before that run. Its backup has to be confirmed.
    c.backup(("to stop: ", "MINE"), has=("from before the last backup", "Backup 3 ", "BACKUP COMPLETE"))
    c.run("check", *c.secrets(), has="FULL CHECK COMPLETE", lacks="NOTE")
    c.backup(has="Backup 4 ", lacks=("no record of", "before the last"))


def old_records(c):
    c.start()
    c.backup()
    old, value = c.records.read_bytes(), c.saved[c.home]
    c.backup()
    # The person forgot to save the last value, or put back older records with the value that fits them.
    c.saved[c.home] = value
    c.backup(("to stop: ", ""), status=1, has=("from before the last backup", "Nothing was changed"))
    c.records.write_bytes(old)
    # A backup that this Mac doesn't know is not offered as the newest one either.
    c.run("restore", *c.secrets(), ("number you want: ", ""), status=1, lacks=("press Return for 2", "WARNING"),
          has=("no record of", "choose one yourself", "The newest complete one is 2.", "no backup with that number"))
    c.run("restore", *c.secrets(), ("number you want: ", "2"), ("for everything: ", "/Trips"), ("own disk: ", c.spare.name),
          has=("no record of", "You chose: Backup 2 ", "SELECTED FILES RESTORED", "Restored from: Backup 2 "), lacks="RESTORE COMPLETE")
    c.backup(("to stop: ", ""), status=1, has="Nothing was changed")
    c.backup(("to stop: ", "MINE"), has="Backup 3 ")
    value = c.saved[c.home]
    c.backup(has="Backup 4 ", lacks="no record of")
    # The last value wasn't saved, and that backup was deleted meanwhile. The older value must not hide this.
    gone = c.state()["snapshots"][-1]["id"]
    b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + gone], c.box().env)
    c.settle()
    c.saved[c.home] = value
    c.backup(status=1, has=("from before the last backup", "missing from the online backup", gone[:8]))


def interrupted(c):
    c.start()
    c.backup()
    random_file(c.source / "large.bin", 400_000_000)
    mine = ()
    for way in ("killed", "network", "control-c"):
        enough = c.stored() + 40_000_000
        terminal = c.begin("backup", c.proof(), *c.secrets(), *mine)
        terminal.expect("Backing up.")
        end = time.time() + 40
        while c.stored() < enough and time.time() < end:
            terminal.read(.02)
        if way == "killed":
            os.killpg(terminal.pid, signal.SIGKILL)
        elif way == "network":
            c.server.down()
            time.sleep(2)
            c.server.up()
        else:
            os.write(terminal.fd, b"\x03")
        seen = c.finish(terminal)
        if way == "control-c":
            assert terminal.status == 130 and "interrupted" in seen, seen[-2000:]
        else:
            assert terminal.status != 0 or "BACKUP COMPLETE" in seen, seen[-2000:]
        seen = c.run("list", *c.secrets(), has="Backup 1 ")
        # If the upload had just finished, the next backup asks about it.
        unsaved = b.digest(c.records.read_bytes()) != c.saved[c.home] or "no record of" in seen
        mine = [("to stop: ", "MINE")] * unsaved
        # Make sure there is something left to upload for the next way of interrupting.
        random_file(c.source / "large.bin", 400_000_000)
    seen = c.backup(*mine, has="BACKUP COMPLETE")
    c.run("check", *c.secrets(), has="FULL CHECK COMPLETE")
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    same(c.source, c.restored(seen))


def flip_a_byte(path):
    path.chmod(0o600)
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 1
    path.write_bytes(data)


def interrupted_check(c):
    c.start()
    c.backup()
    c.run("check --continue", *c.secrets(), status=1, has="no recent interrupted check")
    terminal = c.begin("check", *c.secrets())
    terminal.expect("Part 2 of 3")
    os.write(terminal.fd, b"\x03")
    c.finish(terminal)
    assert terminal.status == 130
    c.run("check --continue", *c.secrets(), has=("Part 1 of 3 was read on", "Part 3 of 3: down", "IN SEVERAL RUNS"),
          lacks=("Part 1 of 3: down", "FULL CHECK COMPLETE"))
    # The connection drops after the last part. Then stored data is damaged.
    terminal = c.begin("check", *c.secrets())
    terminal.expect("Part 3 of 3")
    terminal.expect("no errors were found")
    c.server.down()
    c.finish(terminal)
    c.server.up()
    assert terminal.status == 1, terminal.seen[-2000:]
    path = c.home / ".rrbackup/check.json"
    note = path.read_text()
    flip_a_byte(max((p for p in c.store.rglob("*") if p.is_file()), key=lambda p: p.stat().st_size))
    c.settle()
    c.run("check --continue", *c.secrets(), has=("IN SEVERAL RUNS", "Only 0 of 3 parts were read just now", "may have changed since"),
          lacks=("FULL CHECK COMPLETE", "downloading and checking"))
    # Notes that are too old, impossible or about other backups don't count.
    today = json.loads(note)["days"]["1"]  # On the Mac, which can be in another time zone than this test.
    for old, new in ((today, "2020-01-01"), (today, "2999-01-01"),
                     ('"1"', '"0"'), ('"ids": [', '"ids": ["x", ')):
        assert old in note
        path.write_text(note.replace(old, new))
        c.run("check --continue", *c.secrets(), status=1, has="no recent interrupted check")
    # A full check reads everything again, whatever was noted, and forgets the notes when it finds damage.
    path.write_text(note)
    c.run("check", *c.secrets(), status=1, has="DAMAGED: ", lacks="FULL CHECK COMPLETE")
    assert not path.exists()


def unread(c):
    """Every Mac can see that a backup is incomplete, and none restores it without saying so."""
    c.start()
    locked = c.source / "Trips/locked.txt"
    locked.write_text("secret")
    c.backup(has=("BACKUP COMPLETE", "Backup 1 "))
    locked.chmod(0)
    c.backup(status=3, has=("INCOMPLETE", "Trips/locked.txt", "Backup 2 "), lacks="BACKUP COMPLETE")
    first = c.home
    c.run("list", *c.secrets(), has="INCOMPLETE, 1 unread")
    c.run("check", *c.secrets(), has=("NOTE: the newest backup is marked INCOMPLETE", "FULL CHECK COMPLETE"))
    c.forget_mac()
    c.run("restore", *c.login, *c.secrets(), ("number you want: ", ""), status=1,
          has=("not known to be complete", "The newest complete one is 1."))
    seen = c.run("restore", *c.login, *c.secrets(), ("number you want: ", "2"), ALL, ("own disk: ", c.spare.name),
                 has=("FILES MAY BE MISSING", "marked INCOMPLETE, 1 unread"), lacks="RESTORE COMPLETE")
    assert not (c.restored(seen) / "Trips/locked.txt").exists()
    assert (c.restored(seen) / "Trips/Day One.txt").read_text() == "hello"
    seen = c.run("restore", *c.login, *c.secrets(), ("number you want: ", "1"), ALL, ("own disk: ", c.spare.name),
                 has="RESTORE COMPLETE", lacks="MAY BE MISSING")
    assert (c.restored(seen) / "Trips/locked.txt").read_text() == "secret"
    c.run("reconnect", *c.login, ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"),
          has="INCOMPLETE, 1 unread")
    c.run("restore", *c.secrets(), ("number you want: ", ""), status=1, has="not known to be complete",
          lacks="missing or were changed")
    # If the note stored with a backup is deleted, the backup doesn't count as complete either, and the Macs notice.
    box = c.box()
    for row in json.loads(box.restic("snapshots", "--json", "--no-lock", "--tag", "status")):
        b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + row["id"]], box.env)
    c.settle()
    assert c.run("list", *c.secrets()).count("NOT CONFIRMED") == 2
    c.home = first
    locked.chmod(0o600)
    before = c.records.read_bytes()
    for command in ("backup", "check"):
        c.run(command, *[c.proof()] * (command == "backup"), *c.secrets(), status=1,
              has=("complete was changed or deleted", "Backups are missing"), lacks=("no record of", "COMPLETE."))
    assert c.records.read_bytes() == before
    c.run("restore", *c.secrets(), ("number you want: ", "1"), ("for everything: ", "/Trips"), ("own disk: ", c.spare.name),
          has=("complete was changed or deleted", "backups are missing or were changed", "FILES MAY BE MISSING", "marked NOT CONFIRMED"))


def changing(c):
    """Another program goes on writing. Neither a backup nor a comparison may count then, and afterwards both do."""
    c.start()
    log, stop = c.source / "Trips/log.txt", threading.Event()

    def write():
        while not stop.wait(.05):
            with open(log, "a") as file:
                file.write("one more line\n")
    writer = threading.Thread(target=write)
    writer.start()
    try:
        c.backup(status=3, has=("INCOMPLETE", f"{log}: changed while the backup ran", "Files could not be read"), lacks="BACKUP COMPLETE")
        assert str(log) in (c.home / ".rrbackup/unread.txt").read_text()
    finally:
        stop.set()
        writer.join()
    c.backup(has="BACKUP COMPLETE")
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name), has="RESTORE COMPLETE")
    places = ("the originals: ", c.source.name), ("the copy: ", f"{c.spare.name}/{c.restored(seen).name}")
    for act in (lambda: log.write_text("changed"), lambda: (c.restored(seen) / "new").write_text("added"), lambda: (c.source / "Trips").rename(c.source / "Trips 2")):
        terminal = c.begin("compare", *places)
        terminal.expect("until the end.")
        act()
        seen_now = c.finish(terminal)
        assert terminal.status and ("CHANGED DURING THE COMPARISON" in seen_now or "DIFFERENT" in seen_now) and "SAME. " not in seen_now, seen_now


def ssh_keys(c):
    """Someone who had the password has added SSH keys. They are reported and switched off."""
    steps, places = (*c.login, ("Access password: ", c.pw["Access"])), [""]
    if c.hetzner:
        main = Server(c.work, MAIN, c.pw["Main"], c.store)
        c.others.append(main)
        c.servers[MAIN] = (main.port, main.pin)
        steps = (c.login[0], ("u123456: ", MAIN), ("Main password: ", c.pw["Main"]))
        places = ["", b.FOLDER + "/"]
    c.run("keys", *steps, has="NO SSH KEYS", lacks=("Crypt", "DISABLE"))
    # A new account can already have a key.
    (c.root / ".ssh").mkdir(parents=True)
    (c.root / ".ssh/authorized_keys").write_text("ssh-ed25519 AAAA someone")
    c.settle()
    c.run("start", *c.login, ("back up: ", c.source.name), ("continue: ", "NEW"), *c.secrets(), status=1,
          has=("This login also accepts SSH keys", "Nothing was changed"))
    shutil.rmtree(c.root / ".ssh")
    c.settle()
    # A folder that can't be read may hide a key.
    (c.root / ".ssh").mkdir()
    c.settle()
    c.extra["hidden_keys"] = True
    hidden = "folder for SSH keys that can't be read"
    c.run("start", *c.login, ("back up: ", c.source.name), ("continue: ", "NEW"), *c.secrets(), status=1,
          has=(hidden, "Nothing was changed"))
    c.extra = {}
    c.start()
    c.extra["hidden_keys"] = True
    c.backup(status=1, has=(hidden, "Nothing was changed"), lacks="BACKUP COMPLETE")
    c.run("list", *c.secrets(), status=1, has=("WARNING: This login has a " + hidden, "no backups of a drive here yet"))
    c.extra = {}
    shutil.rmtree(c.root / ".ssh")
    c.settle()
    for place in places:
        (c.store / place / ".ssh").mkdir()
        (c.store / place / ".ssh/authorized_keys2").write_text("ssh-ed25519 AAAA someone")
        (c.store / place / ".ssh/config").write_text("something else")
    c.settle()
    c.backup(status=1, has=("This login also accepts SSH keys", "Nothing was changed"), lacks="BACKUP COMPLETE")
    c.run("list", *c.secrets(), status=1, has=("WARNING: This login also accepts SSH keys", "no backups of a drive here yet"))
    shown = [f" {place}.ssh/authorized_keys2" for place in places]
    c.run("keys", *steps, ("to stop: ", ""), status=1, has=(*shown, "Nothing was changed"))
    c.run("keys", *steps, ("to stop: ", "DISABLE"), has=(*shown, "NO SSH KEYS"))
    for place in places:
        kept, name = sorted(p.name for p in (c.store / place / ".ssh").iterdir())
        assert kept == "config" and name.startswith("disabled-"), (kept, name)
    c.settle()
    c.run("keys", *steps, has="NO SSH KEYS", lacks="DISABLE")
    c.backup(has="Backup 1 ", lacks="SSH keys")


def comparing(c):
    """The comparison finds every kind of difference, and nothing else."""
    odd = c.source / "Trips/$HOME `id` !! \"x\""
    odd.mkdir()
    (odd / "caf\u00e9.txt").write_text("one form")
    (c.source / "Trips/.TemporaryItems").mkdir()
    (c.source / "Trips/.TemporaryItems/kept.txt").write_text("not only at the top")
    (c.source / ".TemporaryItems").mkdir(exist_ok=True)
    (c.source / "link").symlink_to("Trips/Day One.txt")
    (c.source / "broken link").symlink_to("nowhere")
    (c.source / "Trips/._not a companion").write_text("x")
    attribute(c.source / "Trips/Day One.txt", "blue")
    copy = c.spare / "copy"
    shutil.copytree(c.source, copy, symlinks=True, ignore=shutil.ignore_patterns(*(set(b.SKIPPED) - {".TemporaryItems"})))
    shutil.rmtree(copy / ".TemporaryItems")
    (copy / "Trips/.DS_Store").write_text("Finder")
    attribute(copy / "Trips/Day One.txt", "blue")
    target = f"{c.spare.name}/copy"

    def result(**expected):
        return c.run("compare", ("the originals: ", c.source.name), ("the copy: ", target), **expected)
    result(has=("SAME. All 7 files", "Nothing in either place changed while they were compared", "Permissions, creation dates, hard links"), lacks="DIFFERENT")
    # The same folders can be given as full paths.
    c.run("compare", ("the originals: ", str(c.source) + "/"), ("the copy: ", str(copy)), has="SAME. ")
    first = copy / "Trips/Day One.txt"
    when = first.stat().st_mtime

    def change(act, undo, *has):
        act()
        result(status=3, has=("DIFFERENT. Found 1 ", *has), lacks="SAME")
        undo()
        os.utime(first, (when, when))
    nested = copy / "Trips/.TemporaryItems/kept.txt"
    change(nested.unlink, lambda: shutil.copy2(c.source / "Trips/.TemporaryItems/kept.txt", nested),
           "missing in the copy: ", ".TemporaryItems/kept.txt")
    change(lambda: (first.write_text("hellO"), os.utime(first, (when, when))), lambda: first.write_text("hello"),
           "different contents: ")
    change(lambda: os.utime(first, (1e9, 1e9)), lambda: None, "different modification date: ")
    change(lambda: attribute(first, "red"), lambda: attribute(first, "blue"), "different tags or attributes: ")
    link = copy / "link"
    change(lambda: (link.unlink(), link.symlink_to("big.bin")), lambda: (link.unlink(), link.symlink_to("Trips/Day One.txt")),
           "a link to a different place: ")
    change(lambda: (link.unlink(), link.write_text("hello")), lambda: (link.unlink(), link.symlink_to("Trips/Day One.txt")),
           "a different kind of item: ")
    change(lambda: (copy / "new").mkdir(), (copy / "new").rmdir, "only in the copy: ")
    if os.getuid():
        change(lambda: first.chmod(0), lambda: first.chmod(0o600), "can't be read ", str(first))
        change(lambda: (copy / "Trips/.TemporaryItems").chmod(0), lambda: (copy / "Trips/.TemporaryItems").chmod(0o700),
               "can't be read ")
    result(has="SAME. ")
    (copy / "Trips/._not a companion").unlink()
    (c.source / "Trips/not a companion").write_text("y")
    shutil.copy2(c.source / "Trips/not a companion", copy / "Trips")
    result(status=3, has="missing in the copy: ")
    c.run("compare", ("the originals: ", c.source.name), ("the copy: ", c.source.name + "/Trips"), status=1,
          has="two separate folders")
    c.run("compare", ("the originals: ", c.source.name + "/Trips"), ("the copy: ", c.spare.name + "/../" + c.source.name + "/Trips"),
          status=1, has="two separate folders")
    # Files copied back from an offline copy to a drive, as RECOVERY.md describes.
    assert (c.source / ".TemporaryItems").is_dir() and not (copy / ".TemporaryItems").exists()
    shutil.move(c.source / "Trips/not a companion", copy / "Trips/aside")
    c.run("compare", ("the originals: ", target), ("the copy: ", c.source.name), status=3, has="missing in the copy: ")
    shutil.move(copy / "Trips/aside", c.source / "Trips/not a companion")
    shutil.move(c.source / "Trips/._not a companion", c.work / "aside")
    c.run("compare", ("the originals: ", target), ("the copy: ", c.source.name), has="SAME. ", lacks="only in the copy")
    shutil.move(c.work / "aside", c.source / "Trips/._not a companion")
    # Two offline copies on one drive.
    older, newer = c.spare / "Restored-older", c.spare / "Restored-newer"
    for folder in (older, newer):
        (folder / "Trips").mkdir(parents=True)
        (folder / "same.txt").write_text("same")
        (folder / "letter.txt").write_text(folder.name)
    (older / "Trips/deleted since.jpg").write_text("only here")
    (newer / "added since.jpg").write_text("only here")
    for folder in (older, newer):
        for path in (folder / "same.txt", folder / "letter.txt", folder / "Trips"):
            os.utime(path, (1e9, 1e9))
    c.run("compare", ("the originals: ", f"{c.spare.name}/{older.name}"), ("the copy: ", f"{c.spare.name}/{newer.name}"),
          status=3, has=("DIFFERENT. Found 3 ", "Trips/deleted since.jpg", "different contents: ", "The full list is in"))
    full = (c.home / ".rrbackup/differences.txt").read_text()
    assert "missing in the copy: " in full and "deleted since.jpg" in full and "letter.txt" in full, full
    # At the top of a drive macOS manages these folders. Anywhere else they are ordinary ones.
    kept = copy / "Trips/.TemporaryItems"
    kept.rename(copy / "aside")
    c.run("compare", ("the originals: ", c.source.name + "/Trips"), ("the copy: ", target + "/Trips"), status=3,
          has=("missing in the copy: ", ".TemporaryItems"))
    (copy / "aside").rename(kept)
    c.extra["separate"] = True
    # Without this Mac's own records, no folder counts as an offline copy.
    c.run("compare --offline", status=1, has="no backup set up", lacks=("the originals: ", "SAME", "VERIFIED"))
    c.extra = {}
    c.run("compare", ("the originals: ", "Not Connected"), status=1, has="No drive named")
    c.run("compare", ("the originals: ", c.source.name), ("the copy: ", c.spare.name + "/nope"), status=1, has="no folder")
    for folder in ("empty", "empty too"):
        (c.spare / folder).mkdir()
    c.run("compare", ("the originals: ", c.spare.name + "/empty"), ("the copy: ", c.spare.name + "/empty too"), status=1,
          has="no files here to compare")


def capitals(c):
    """Names that differ only in capitals are never merged silently."""
    c.volumes.remove(c.source)
    c.source = c.volumes.make("Case " + c.work.name[-6:], True)
    (c.source / "Photo.JPG").write_text("one")
    (c.source / "photo.jpg").write_text("another")
    c.start()
    c.backup()
    c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name), status=1, has="can't hold both")
    assert not list(c.spare.glob("*-*"))
    c.volumes.remove(c.spare)
    c.spare = c.volumes.make("Case Spare " + c.work.name[-6:], True)
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name), has="RESTORE COMPLETE")
    same(c.source, c.restored(seen))


def own_names(c):
    """Only folders with these names belong to macOS. Files and links of one's own are backed up and compared."""
    file, link = c.source / ".TemporaryItems", c.source / ".DocumentRevisions-V100"
    (c.source / ".Trashes").mkdir(exist_ok=True)
    if file.exists():
        file.rmdir()
    file.write_text("mine")
    link.symlink_to("Trips")
    c.start()
    c.backup()
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    copy = c.restored(seen)
    assert (copy / file.name).read_text() == "mine" and os.readlink(copy / link.name) == "Trips"
    assert not (copy / ".Trashes").exists()
    c.run("compare", ("the originals: ", c.source.name), ("the copy: ", f"{c.spare.name}/{copy.name}"), has="SAME. ")
    # If macOS makes the folder later, its contents are left out again.
    file.unlink()
    file.mkdir()
    (file / "x").write_text("x")
    c.backup()
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/.TemporaryItems"), status=1, has="Nothing in this backup matches")


def dates(c):
    """Numbers and dates never change afterwards, whatever the Mac's clock and time zone say."""
    c.start()
    first = c.backup().split("in your record:")[1].strip()
    c.zone = "Pacific/Auckland"
    c.run("list", *c.secrets(), has=first)
    c.extra["clock"] = -400
    c.backup(("to stop: ", ""), status=1, has=("WARNING: this Mac's clock says", "Nothing was changed"))
    second = c.backup(("to stop: ", "RIGHT"), has="Backup 2 ").split("in your record:")[1].strip()
    third = c.backup(("to stop: ", "RIGHT"), has="Backup 3 ").split("in your record:")[1].strip()
    c.extra = {}
    c.zone = "America/Denver"
    seen = c.run("list", *c.secrets(), has=(first, second, third), lacks="WARNING")
    assert seen.index(first) < seen.index(second) < seen.index(third)
    # The last two dates were moved forward, so the clock is behind them for some minutes.
    c.backup(("to stop: ", "RIGHT"), has="Backup 4 ")


def forgotten_evidence(c):
    """Whatever this Mac once knew stops it, even if the person continues with an earlier value."""
    c.start()
    c.backup()
    value = c.saved[c.home]
    c.backup()
    latest, records = c.state()["snapshots"][-1], c.records.read_bytes()
    b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + latest["status_id"]], c.box().env)
    c.settle()
    c.saved[c.home] = value
    c.backup(status=1, has=("from before the last backup", "complete was changed or deleted"))
    assert c.records.read_bytes() == records
    for command in ("list", "check --data-only"):
        c.run(command, *c.secrets(), has=("WARNING: The note about", "changed or deleted"))


def older_records(c):
    """This Mac goes on with an older list of its backups that fits what is online. But another record still knows a newer backup,
    which someone has deleted together with its note. Every command says so, and none says that all is well."""
    c.start()
    c.backup()
    older, value = c.records.read_bytes(), c.saved[c.home]
    (c.source / "Trips/later.txt").write_text("later")
    c.backup(has="Backup 2 ")
    gone, newer = c.state()["snapshots"][-1], c.records.read_bytes()
    for sid in (gone["id"], gone["status_id"]):
        b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + sid], c.box().env)
    c.settle()
    # The guide's command for setting records aside, and then an older copy of them.
    aside = c.home / "rrbackup-old-2026-12-24-120000"
    c.records.parent.rename(aside)
    c.records.parent.mkdir(mode=0o700)
    b.write_private(c.records, older)
    c.saved[c.home] = value
    warning = "missing from the online backup", gone["id"][:8]
    c.backup(("to stop: ", ""), status=1, has=(*warning, "Nothing was changed"))
    assert c.records.read_bytes() == older and len(json.loads(c.box().restic("snapshots", "--json", "--no-lock", "--tag", "drive"))) == 1
    c.run("check", *c.secrets(), status=3, has=(*warning, "DATA CHECKED, BUT BACKUPS ARE MISSING OR CHANGED"), lacks="FULL CHECK COMPLETE")
    c.backup(("to stop: ", "ANYWAY"), status=3, has=(*warning, "BACKED UP, BUT OLDER BACKUPS ARE MISSING OR CHANGED", "Backup 2 "), lacks="BACKUP COMPLETE")
    # The new inventory doesn't make anyone forget it.
    for command, words in (("list", "backups are missing or were changed"), ("check", "DATA CHECKED, BUT")):
        c.run(command, *c.secrets(), status=3 * (command == "check"), has=(*warning, words), lacks="FULL CHECK COMPLETE")
    assert (aside / "state.json").read_bytes() == newer
    # The same if only this Mac's own copy of the last inventory shown knows it, which every backup replaces.
    shutil.rmtree(aside)
    b.write_private(c.records, older)
    b.write_private(c.records.with_name("shown.json"), newer)
    c.saved[c.home] = value
    for sid in [item["id"] for item in json.loads(c.box().restic("snapshots", "--json", "--no-lock")) if item["id"] not in older.decode()]:
        b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + sid], c.box().env)
    c.settle()
    c.backup(("to stop: ", "ANYWAY"), status=3, has=(*warning, "BACKED UP, BUT"), lacks="BACKUP COMPLETE")
    c.run("list", *c.secrets(), has=warning)


def everything_lost(c):
    """Months of use, then the Mac, the drive and the online backup are lost together. Only Second Copy and the paper are left."""
    c.start()
    second, paper = c.spare, []

    def offline_copy():
        seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", second.name), has="RESTORE COMPLETE")
        c.extra = dict(separate=True)
        seen = c.run("compare --offline", ("the originals: ", c.source.name), ("the copy: ", f"{second.name}/{c.restored(seen).name}"),
                     has="OFFLINE COPY VERIFIED")
        c.extra = {}
        lines = seen.split("Write this line in your record:")[1].strip().splitlines()
        paper.append((lines[0].split("  ")[0], lines[0], seen.split("Contents SHA-256: ")[1].split()[0]))
    c.backup()
    offline_copy()
    (c.source / "Trips/deleted in march.txt").write_text("only for a while")
    (c.source / "Trips/Day One.txt").write_text("changed in february")
    (c.source / ".DS_Store").write_text("Finder")
    c.backup()
    offline_copy()
    # A small restore for practice, and one that was cut off, are on the same drive and newer.
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Trips"), ("own disk: ", second.name), has="SELECTED FILES RESTORED")
    terminal = c.begin("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", second.name))
    terminal.expect("Restoring to")
    os.killpg(terminal.pid, signal.SIGKILL)
    terminal.finish()
    kept = c.work / "what was on the drive"
    shutil.copytree(c.source, kept, symlinks=True, ignore=shutil.ignore_patterns(*b.SKIPPED))
    c.volumes.remove(c.source)
    shutil.rmtree(c.folder)
    c.forget_mac()
    kinds = sorted(path.name.split("-")[0] for path in second.iterdir() if not path.name.startswith("."))
    assert kinds in (["Part", "Unfinished", "Verified", "Verified"], ["Part", "Verified", "Verified"]), kinds
    # What the guide says: the newest folder named Verified that is in the paper record.
    name, line, value = paper[-1]
    assert (second / name).is_dir() and name in line
    # Only here can two copies be made in the same minute. Their names then don't say which one is newer.
    assert name[:24] == max(path.name[:24] for path in second.glob("Verified-*")), name
    c.source = c.volumes.make(c.source.name)
    for item in (second / name).iterdir():
        subprocess.run(["cp", "-a" if not MAC else "-pPR", str(item), str(c.source)], check=True)
    c.run("compare", ("the originals: ", f"{second.name}/{name}"), ("the copy: ", c.source.name), has=("SAME. ", value), lacks="WARNING")
    same(kept, c.source)
    # A Mac without rrbackup has only the guide's own command. The number of files is the one on paper.
    command, = [body for _, body in docs.blocks((Path(__file__).resolve().parents[1] / c.provider.name.lower() / "RECOVERY.md").read_text())
                if "New drive: " in body]
    command = re.sub("/Volumes/(Second Copy/)?", lambda found: f"{second if found[1] else c.source.parent}/", command)
    if not MAC:  # Here both are only folders on one drive.
        command = command.replace("+device", "+inode")
    zsh = Terminal([shutil.which("zsh"), "-f", "-i"], c.env())
    files = line.split(" files")[0].split()[-1].replace(",", "")
    answers = ("Second Copy: ", name), ("New drive: ", c.source.name)
    zsh.paste(command, *answers, result=f"NO DIFFERENCE in {files} files. Tags, dates and ")
    (c.source / "Trips/Day One.txt").rename(c.source / "aside")
    zsh.paste(command, *answers, result="Missing or different: Trips/Day One.txt")
    zsh.expect(f"NOT THE SAME. {int(files) - 1} files are the same, 1 items are missing or different.")
    (c.source / "aside").rename(c.source / "Trips/Day One.txt")
    assert "not found" not in zsh.seen and "NO DIFFERENCE in" not in zsh.paste(command, ("Second Copy: ", name), ("New drive: ", ""), result="Nothing was compared.")
    zsh.send(b"exit\n")
    zsh.finish()
    # Any other folder is noticed, by its name or its value.
    part, = second.glob("Part-*")
    (c.source / "x").mkdir()
    subprocess.run(["cp", "-a" if not MAC else "-pPR", str(part), str(c.source / "x")], check=True)
    c.run("compare", ("the originals: ", f"{second.name}/{part.name}"), ("the copy: ", f"{c.source.name}/x/{part.name}"),
          has=("holds only one part of a backup", "SAME. "), lacks=value)
    older = second / paper[0][0]
    c.run("compare", ("the originals: ", f"{second.name}/{older.name}"), ("the copy: ", c.source.name), status=3, has="DIFFERENT")
    # A file on Second Copy that was changed or damaged since then doesn't fit the paper any more.
    subprocess.run(["rm", "-r", str(c.source / "x")], check=True)
    for folder in (second / name, c.source):
        with open(folder / "big.bin", "r+b") as handle:
            handle.write(b"damaged")
        os.utime(folder / "big.bin", (1e9, 1e9))
    c.run("compare", ("the originals: ", f"{second.name}/{name}"), ("the copy: ", c.source.name), has="SAME. ", lacks=value)


def attacked(c):
    c.start()
    c.backup()
    random_file(c.source / "later.bin", 1_000_000)
    c.backup(has="Backup 2 ")
    # One backup is deleted.
    box = c.box()
    gone = c.state()["snapshots"][-1]["id"]
    b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + gone], box.env)
    c.settle()
    before = c.records.read_bytes()
    c.backup(status=1, has=("missing from the online backup", gone[:8], "Stopped before changing anything"))
    assert c.records.read_bytes() == before
    c.run("list", *c.secrets(), has=("missing from the online backup", "Backup 1 "))
    c.run("check", *c.secrets(), status=1, has="backups are missing", lacks="Part 1")
    c.run("check --data-only", *c.secrets(), has=("missing from the online backup", "DATA CHECKED"), lacks="FULL CHECK")
    # An older backup is not offered as the newest one, and the result says which one it is.
    left = c.state()["snapshots"][-2]["id"][:8]
    rest = ("for everything: ", "/Trips"), ("own disk: ", c.spare.name)

    def restored(*login, warning):
        c.run("restore", *login, *c.secrets(), ("number you want: ", ""), status=1,
              has=(warning, "backups are missing or were changed", "The newest complete one is 1.", "no backup with that number"),
              lacks="press Return for 1")
        seen = c.run("restore", *login, *c.secrets(), ("number you want: ", "1"), *rest, lacks="RESTORE COMPLETE",
                     has=(warning, "RESTORED, BUT FILES MAY BE MISSING", "may be another one that is gone", "Restored from: Backup 1 "))
        assert f"ID {left}" in seen.split("Restored from: ")[1].splitlines()[0]
        same(c.source / "Trips", c.restored(seen) / "Trips")
    restored(warning="missing from the online backup")
    # A new Mac has no records. The note about the deleted backup still gives it away.
    c.forget_mac()
    restored(*c.login, warning="1 backup(s) are gone, although the notes about them are still there")
    c.run("reconnect", *c.login, ("from now on: ", c.source.name), *c.secrets(), status=1,
          has=("1 backup(s) are gone", "Backups are missing"))
    assert not c.records.exists()


def damaged(c):
    c.start()
    c.backup()
    folder = c.folder
    snapshot = c.store / ".zfs/snapshot/2026-12-24T03-00-00"
    shutil.copytree(folder, snapshot / b.FOLDER)
    for path in [snapshot] + list(snapshot.rglob("*")):
        path.chmod(0o500 if path.is_dir() else 0o400)
    random_file(c.source / "later.bin", 6_000_000)
    c.backup(has="Backup 2 ")
    # Stored data is altered.
    pack = max((p for p in folder.rglob("*") if p.is_file()), key=lambda p: p.stat().st_size)
    flip_a_byte(pack)
    c.settle()
    began = time.time()
    c.run("check", *c.secrets(), status=1, has=("DAMAGED: ", "Data in the online backup is damaged"))
    assert time.time() - began < 60, "Damage was reported too slowly"
    c.backup(status=1, has="Data in the online backup is damaged", lacks="Inventory SHA-256:")
    c.run("list", *c.secrets(), has="NOT CONFIRMED")
    # Everything that isn't damaged can still be restored.
    terminal = c.begin("restore", *c.secrets(), ("number you want: ", "3"), ALL, ("own disk: ", c.spare.name))
    terminal.expect("then continuing")
    time.sleep(3)
    os.write(terminal.fd, b"\x03")
    seen = terminal.finish()
    assert terminal.status == 130, seen[-2000:]
    found = Path(seen.split("Restoring to ")[1].splitlines()[0].strip())
    same(c.source / "Trips", found / "Trips")
    assert (found / "big.bin").read_bytes() == (c.source / "big.bin").read_bytes()
    # A stored file is missing.
    pack.unlink()
    c.settle()
    c.run("check --data-only", *c.secrets(), status=1, has=("This part failed", "check --continue --data-only"))
    # A part that doesn't need it still comes back. That says nothing about the rest, and rrbackup must not say more either.
    seen = c.run("restore", *c.secrets(), ("number you want: ", "2"), ("for everything: ", "/Trips"), ("own disk: ", c.spare.name),
                 has=("SELECTED FILES RESTORED", "says nothing"), lacks="RESTORE COMPLETE")
    same(c.source / "Trips", c.restored(seen) / "Trips")
    # Everything is deleted.
    shutil.rmtree(folder / "backup")
    c.settle()
    c.run("restore", *c.secrets(), status=1, has="Found no backup")
    if not c.hetzner:
        return
    # Only Hetzner's own snapshot is left.
    main = Server(c.work, MAIN, c.pw["Main"], c.store.parent)
    c.others.append(main)
    c.servers[MAIN] = (main.port, main.pin)
    before = sorted(str(p) for p in c.store.rglob("*"))
    steps = (("u123456: ", MAIN), ("mac-drive: ", ""), *c.secrets("Main"), ("the problem: ", "1"), NEWEST, ALL,
             ("own disk: ", c.spare.name))
    # The last backup was made after that snapshot. This Mac knows it and says so.
    c.run("rescue", *steps[:7], ("number you want: ", ""), status=1, has="missing from this Hetzner snapshot")
    seen = c.run("rescue", *steps[:7], ("number you want: ", "1"), *steps[8:], lacks="RESTORE COMPLETE",
                 has=("2026-12-24T03-00-00", "That is normal if", "FILES MAY BE MISSING", "Restored from: Backup 1 "))
    # That snapshot was taken before this file existed.
    (c.source / "later.bin").unlink()
    same(c.source, c.restored(seen))
    c.forget_mac()
    steps = (*steps[:7], ("number you want: ", "1"), *steps[8:])
    c.run("rescue", *steps, has=("no records of this backup", "RESTORE COMPLETE"), lacks="an older or different one")
    # Later this Mac has a newer backup elsewhere. The old box can still be opened.
    c.records.write_text(json.dumps(dict(
        format=1, login="u7-sub1", source=str(c.source), uuid="other", repository="a" * 64,
        snapshots=[dict(id="b" * 64, time="2026-01-01 10:00", kind="drive")])))
    c.records.chmod(0o600)
    c.run("rescue", *steps[:7], ("to stop: ", ""), status=1, has=("an older or different one", "Nothing was changed"))
    c.run("rescue", *steps[:7], ("to stop: ", "OTHER"), *steps[7:], has="RESTORE COMPLETE")
    assert before == sorted(str(p) for p in c.store.rglob("*")), "rescue changed something"


def stored_files(c):
    """Take away, damage or exchange each kind of file that is stored online. This Mac still has its own copies of some of
    them. Nothing may be called complete or intact then."""
    c.start()
    c.backup()
    (c.source / "Trips/later.txt").write_text("later")
    c.backup(has="Backup 2 ")
    box, state = c.box(), c.state()
    first, newest = state["snapshots"][-2:]
    index = {sid: json.loads(box.restic("cat", "index", sid, "--no-lock"))["packs"] for sid in box.restic("list", "index", "--no-lock").decode().split()}
    trees = {row["id"]: row["tree"] for row in json.loads(box.restic("snapshots", "--json", "--no-lock"))}

    def holding(blob):
        """The index and the data file that hold this piece."""
        return next((sid, pack["id"]) for sid, packs in index.items() for pack in packs if any(item["id"] == blob for item in pack["blobs"]))
    place, folders = holding(trees[newest["id"]])
    contents = max((pack for packs in index.values() for pack in packs), key=lambda pack: sum(item["length"] for item in pack["blobs"]))["id"]
    older = holding(trees[first["id"]])[1]
    kinds = {"config": "config", "key": "keys/" + box.restic("list", "keys", "--no-lock").decode().split()[0], "backup": "snapshots/" + newest["id"],
             "note": "snapshots/" + newest["status_id"], "folders": f"data/{folders[:2]}/{folders}",
             "contents": f"data/{contents[:2]}/{contents}", "index": "index/" + place, "older backup": "snapshots/" + first["id"], "older folders": f"data/{older[:2]}/{older}"}
    assert len(set(kinds.values())) == len(kinds), kinds
    names = b.run([str(TOOLS / "rclone"), "cryptdecode", "--reverse", "secret:", *("restic/" + name for name in kinds.values())], box.env)
    stored = {kind: c.folder / "backup" / line.split("\t")[1].strip() for kind, line in zip(kinds, names.decode().splitlines())}
    assert all(path.is_file() for path in stored.values()), names
    helped, big = set(), False

    def attempt(command, *steps):
        """What a command says, and the folder that it restored. It can stop before a question, if it can't open the backup."""
        began, terminal = time.time(), c.begin(command)
        try:
            for prompt, reply in steps:
                terminal.answer(prompt, reply)
        except (AssertionError, OSError):
            pass
        seen = terminal.finish()
        assert big or time.time() - began < 60, f"{command} took {time.time() - began:.0f} s\n{seen[-2000:]}"
        return seen, c.restored(seen) if "Your files are in " in seen else None
    restore = *c.secrets(), ("umber", "2"), ALL, ("own disk: ", c.spare.name)
    for kind, change in [(kind, change) for kind in list(kinds)[:7] for change in ("missing", "damaged")] + [("backup", "exchanged"), ("folders", "exchanged")]:
        path, where = stored[kind], f"{kind} {change}"
        kept = path.read_bytes()
        big = kind in ("folders", "contents")  # restic tries these several times, even if they are gone.
        path.chmod(0o600)
        if change == "missing":
            path.unlink()
        elif change == "damaged":
            flip_a_byte(path)
        else:
            path.write_bytes(stored["older " + kind].read_bytes())
        c.settle()
        seen, _ = attempt("check", *c.secrets())
        assert "STOP" in seen and "FULL CHECK COMPLETE" not in seen, (where, seen[-2000:])
        if not big or change == "exchanged":
            seen, _ = attempt("check --data-only", *c.secrets())
            assert "STOP" in seen and "DATA CHECKED" not in seen or "WARNING" in seen, (where, seen[-2000:])
        if not big or (kind, change) == ("folders", "missing"):  # The others can take 15 minutes. damaged() has one of them.
            seen, folder = attempt("restore", *restore)
            # If only a note or the entry of a backup is gone, the files are all there. But there is a warning.
            assert "RESTORE COMPLETE" not in seen and ("WARNING" in seen and "MAY BE MISSING" in seen if folder else "STOP" in seen), (where, seen[-2000:])
        if kind == "folders" and change == "missing":
            # What this Mac still has can help, also after the commands above, but isn't called complete either.
            seen, folder = attempt("restore --salvage", *restore)
            assert "RESTORE COMPLETE" not in seen and bool(folder) == ("COPIES KEPT ON THIS MAC" in seen), (where, seen[-2000:])
            if folder:
                same(c.source, folder)
                helped.add(kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(kept)
        c.settle()
        for folder in c.spare.glob("*-20*"):
            shutil.rmtree(folder)
    assert "folders" in helped, helped  # These are among the copies that restic keeps.
    # Everything is back. Then all of it is complete again.
    assert "FULL CHECK COMPLETE" in attempt("check", *c.secrets())[0]
    seen, folder = attempt("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    assert "RESTORE COMPLETE. Every restored file came from the online backup" in seen, seen[-2000:]
    same(c.source, folder)


def rehearsal(c):
    """The last part of step 8 for Hetzner, answered as the guide says."""
    c.start()
    c.backup()
    snapshot = c.store / ".zfs/snapshot/2026-12-24T03-00-00"
    shutil.copytree(c.folder, snapshot / b.FOLDER)
    for path in [snapshot] + list(snapshot.rglob("*")):
        path.chmod(0o500 if path.is_dir() else 0o400)
    main = Server(c.work, MAIN, c.pw["Main"], c.store.parent)
    c.others.append(main)
    c.servers[MAIN] = (main.port, main.pin)
    c.extra["filevault"] = True
    seen = c.run("rescue", ("u123456: ", MAIN), ("mac-drive: ", ""), *c.secrets("Main"), ("the problem: ", "1"), NEWEST,
                 ("for everything: ", "/Trips"), ("own disk: ", "THIS MAC"), has=("SELECTED FILES RESTORED", "only one part of that backup: /Trips"),
                 lacks=("WARNING", "no record", "RESTORE COMPLETE"))
    assert c.restored(seen).parent == c.home and c.restored(seen).name.startswith("Part-"), seen
    same(c.source / "Trips", c.restored(seen) / "Trips")


def wrong_answers(c):
    first = (*c.login, ("back up: ", c.source.name), ("continue: ", "NEW"))
    c.run("start", ("or HostBrr? ", "other"), status=1, has="Type Hetzner or HostBrr")
    c.run("start", first[0], (first[1][0], "a b"), status=1, has="Expected the")
    if c.hetzner:
        c.run("start", first[0], (first[1][0], MAIN), status=1, has="Expected the Storage Box sub-account username")
    c.run("start", *first[:2], ("back up: ", "No Such Drive"), status=1, has="No drive named")
    c.run("start", *first[:3], ("continue: ", "no"), status=1, has="Nothing was changed")
    # Another server answers in place of the right one. No password may be asked for.
    right = c.servers[c.user]
    c.servers[c.user] = (right[0], c.provider.pin)
    c.run("start", *first, status=1, has="DANGER", lacks="password:")
    c.servers[c.user] = (1, right[1])
    c.run("start", *first, status=1, has="did not answer", lacks="password:")
    c.servers[c.user] = right
    c.run("start", *first, *c.secrets(Access=b.new_password("Access")), status=1, has="refused the login")


def typed_from_paper(c):
    good = dict(c.pw)
    first = (*c.login, ("back up: ", c.source.name), ("continue: ", "NEW"))
    # Typed from paper: capitals, no hyphens, o for 0 and l for 1. One wrong character is caught.
    typed = good["Crypt"].upper().replace("-", "").replace("0", "O").replace("CRYPT1", "crypt1").replace("1", "l")
    wrong = good["Salt"][:-1] + ("0" if good["Salt"][-1] != "0" else "2")
    c.run("start", *first, ("Access password: ", good["Access"]), ("Crypt password: ", good["Salt"]),
          ("Crypt password: ", good["Crypt"][:-1]), ("Crypt password: ", "correct horse battery staple long"),
          ("Crypt password: ", typed), ("Salt password: ", wrong), ("Salt password: ", good["Salt"]),
          ("Restic password: ", good["Restic"]),
          has=("That is the Salt password", "but needs 56", "must be one made by rrbackup", "typing mistake in the Salt",
               "SETUP COMPLETE"))
    c.backup()


def wrong_passwords(c):
    c.start()
    c.backup()
    for name, message in (("Access", "refused the login"), ("Crypt", "Found no backup"), ("Salt", "Found no backup"),
                          ("Restic", "Restic password does not open")):
        c.run("restore", *c.secrets(**{name: b.new_password(name)}), status=1, has=message)
    c.backup(has="Backup 2 ")


def damaged_records(c):
    c.start()
    c.backup()
    path, good = c.records, c.state()
    row = good["snapshots"][0]
    broken = [dict(good, **change) for change in (dict(login="u 1"), dict(provider="other"), dict(provider=None), dict(provider=[]), dict(source="/tmp/x"), dict(uuid=None),
              dict(repository="x"), dict(snapshots=good["snapshots"] * 2), dict(snapshots=[{}]),
              dict(snapshots=[dict(row, time="\x1b[31m")]), dict(snapshots=[dict(row, kind="other")]), dict(format=3),
              dict(snapshots=[dict(row, unread=0)]), dict(snapshots=[dict(row, status_id="a" * 64)]),
              dict(snapshots=[dict(row, unread=-1, status_id="a" * 64)]),
              dict(snapshots=[{key: row[key] for key in ("id", "time", "kind")}]))]
    for text in ["", "{", '{"format": 1}', "[]", "null", "\u00e9", '{"format": 2, "vault": "a", "snapshots": []}'] + [json.dumps(state) for state in broken]:
        path.write_text(text)
        c.run("backup", status=1, has=("records in", "Your backup is not affected"))
    path.rename(path.with_name("damaged.json"))
    c.run("reconnect", *c.login, ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"),
          has="RECONNECTED")
    # The other small files are replaced, even if they are links. What a link points to stays as it is.
    outside = c.work / "outside"
    for name in ("check.json", "checked.txt", "status.txt", "before.json", "shown.json", "showing.json"):
        outside.write_text("{")
        (c.home / ".rrbackup" / name).unlink(missing_ok=True)
        (c.home / ".rrbackup" / name).symlink_to(outside)
    c.run("check --continue", *c.secrets(), status=1, has="no recent interrupted check")
    c.run("check", *c.secrets(), has=("Part 1 of 3", "FULL CHECK COMPLETE"))
    c.backup(has="Backup 2 ")
    assert outside.read_text() == "{"
    lock = c.home / ".rrbackup/lock"
    lock.unlink()
    lock.symlink_to(outside)
    c.run("backup", status=1, has="this Mac reported a problem")


def guide_shell(case):
    """A shell for the commands that RECOVERY.md prints for a restore without rrbackup, and those commands. Only the server and
    the places are changed."""
    everything = docs.blocks((Path(__file__).resolve().parents[1] / case.provider.name.lower() / "RECOVERY.md").read_text())
    clean, = [body for _, body in everything if body.startswith("env -i")]
    make = [body for _, body in everything if "new_password" in body]
    manual = [body for language, body in everything if language == "zsh" and "New drive: " not in body and body not in make]
    assert len(manual) == 4 and len(make) == 1 + case.hetzner
    # The tests of other computers have other builds of restic and rclone.
    builds = {} if MAC else {value: hashlib.sha256((TOOLS / name).read_bytes()).hexdigest() for name, value in b.BUILDS.items()}
    settings = dict(case.env(), RCLONE_CONFIG_STORAGE_TYPE="local", RESTIC_REPOSITORY="elsewhere", RESTIC_PASSWORD="wrong")
    zsh = Terminal([shutil.which("zsh"), "-f", "-i"], settings)

    def paste(body, *replies, result, server=case.server):
        for old, new in (("/Library/RRBackup/tools", TOOLS), (case.provider.host("$LOGIN"), "127.0.0.1"),
                         (f"PORT={case.provider.port}", f"PORT={server.port}"), *builds.items(), ("/Volumes/", str(case.spare.parent) + "/")):
            body = body.replace(old, str(new))
        return zsh.paste(body, *replies, result=result)
    paste(clean, result="% ")
    if not MAC:
        # What macOS says about a drive. The ID can change while files are restored. ANSWER changes the list of all drives.
        paste('uuid_of() { if [[ -n "$SWAPPED" && -n "$(print -r -- "$1"/Unfinished-*(N))" ]]; then print ${(l:36::0:):-}; else cat "${1:h}/.${1:t}"; fi; }', result="% ")
        paste('diskutil() { local p; [[ $1 == apfs ]] || { print -r -- "$3"; return; }; for p in "' + str(case.spare.parent) + '"/*(/); do '
              'jq -n --arg id "$(uuid_of "$p")" --arg part "part ${p:t}" \'{APFSVolumeUUID: $id, DeviceIdentifier: $part, Encryption: true, FileVault: true, '
              'Locked: false, CryptoMigrationOn: false}\'; done | jq -s "{Containers: [{Volumes: []}, {Volumes: .}]} | ${ANSWER:-.}"; }', result="% ")
        paste('plutil() { local p; [[ $1 != -convert ]] || { cat; return; }; [[ "$6" == - ]] || { sed -n "s/.*\\"$2\\": \\"\\([^\\"]*\\).*/\\1/p" "$6"; return; }; '
              'read -r p; [[ -d "$p" ]] || return 1; case $2 in MountPoint) print -r -- "$p";; Internal) print false;; DeviceIdentifier) print -r -- "part ${p:t}";; '
              'FilesystemType) print apfs;; FileVault) print $ENCRYPTED;; VolumeUUID) uuid_of "$p";; esac; }', result="% ")
        paste("ENCRYPTED=true", result="% ")
    return zsh, paste, manual, make


def safe_login(c):
    """Someone has got the login, and rrbackup can't be installed. The recovery page's own commands make new passwords that only
    the right person knows, and restore the files with them. The old passwords are of no use at any point."""
    c.start()
    c.backup()
    c.forget_mac()
    # The files are also in one of Hetzner's snapshots.
    snapshot = c.store / "home/.zfs/snapshot/2026-12-24T03-00-00"
    if c.hetzner:
        shutil.copytree(c.folder, snapshot / b.FOLDER)
    zsh, paste, manual, make = guide_shell(c)
    word = r"[A-Z][a-z]+1(?:-[0-9a-z]{4}){14}"
    fresh = {}
    for name, body in zip(("Main", "Access") if c.hetzner else ("Access",), make):
        before = len(zsh.seen)
        paste(body, result="erase it from the screen.")
        good = re.findall(word, zsh.seen[before:])[-1]
        assert b.understood(name, good) == good != c.pw[name], good
        zsh.send(b"\n")
        zsh.answer("from the first copy: ", good)
        zsh.answer("from the other copy: ", good[:-1] + ("0" if good[-1] != "0" else "1"))
        zsh.answer("see the password again.", "")
        zsh.answer("erase it from the screen.", "")
        zsh.answer("from the first copy: ", good)
        zsh.answer("from the other copy: ", good)
        zsh.expect("Both copies are right.")
        zsh.expect("% ")
        for part in re.split(r"\x1b\[\?1049h", zsh.seen[before:])[1:]:  # It is only on the screen that is erased.
            assert good not in part.partition("\x1b[?1049l")[2], "A password stays visible"
        assert len(set(re.findall(word, zsh.seen[before:]))) == 1
        fresh[name] = good
    # They are set in the provider's control panel. At Hetzner, only the main login is turned on.
    c.server.down()
    role, user, root = ("Main", MAIN, c.store) if c.hetzner else ("Access", c.user, c.root)
    server = Server(c.work, user, fresh[role], root)
    c.others.append(server)

    def ready(password, result, *more, ssh="nothing"):
        paste(manual[0], ("Username: " if c.hetzner else "username: ", user), ("server identity: ", server.pin), result="verified: yes", server=server)
        steps = [(f"{role} password: ", password), *((f"{name} password: ", c.pw[name]) for name in ("Crypt", "Salt"))]
        paste(manual[1], *steps, (f"for SSH keys: {ssh}", None), *more, result=result, server=server)
        zsh.expect("% ")
    whole = [("backup as it is now: ", "")] if c.hetzner else []
    ready(c.pw[role], "Passwords ready: yes", *whole, ssh="can't be read")  # The old one doesn't work any more.
    (c.root if not c.hetzner else c.store).joinpath(".ssh").mkdir()
    ready(fresh[role], "Passwords ready: yes", *whole)
    (c.root if not c.hetzner else c.store).joinpath(".ssh/authorized_keys").write_text("ssh-ed25519 AAAA someone")
    c.settle()
    ready(fresh[role], "Passwords ready: yes", *whole, ssh='["authorized_keys"]')

    def restored():
        restic, before = ("password for repository: ", c.pw["Restic"]), len(zsh.seen)
        paste(manual[2], restic, result="  complete\r\n")
        chosen, = re.findall(r"  ([0-9a-f]{64})  /.*  complete", zsh.seen[before:])
        paste(manual[3], ("Backup ID: ", chosen), ("Drive to restore to: ", c.spare.name), ("type RESTORE: ", "RESTORE"), restic, result="Restored and verified: yes")
        zsh.expect("marked: complete")
        zsh.expect("% ")
        found, = c.spare.glob("Restored-*")
        same(c.source, found)
        shutil.rmtree(found)
    restored()
    if c.hetzner:  # Now everything but the snapshot is gone.
        shutil.rmtree(c.folder / "backup")
        c.settle()
        ready(fresh[role], "Passwords ready: NO", ("2026-12-24T03-00-00", None), ("backup as it is now: ", "../" + snapshot.name), ssh='["authorized_keys"]')
        ready(fresh[role], "Passwords ready: yes", ("2026-12-24T03-00-00", None), ("backup as it is now: ", snapshot.name), ssh='["authorized_keys"]')
        restored()
    paste("exit", result="% ")
    zsh.send(b"exit\n")
    zsh.finish()


def guide_commands(c):
    """Run the commands that RECOVERY.md prints for a restore without rrbackup, changing only the server and places."""
    (c.source / "Trips/.DS_Store").write_text("how Finder shows it")
    c.start()
    c.backup()
    chosen, when, c.state_of_test = *(c.state()["snapshots"][-1][key] for key in ("id", "time")), c.state()["snapshots"][0]["id"]
    # Backups with unread files, without a note, with two notes, and from a case-sensitive drive.
    box, others = c.box(), []
    for notes, tags in (([2], []), ([], []), ([0, 0], []), ([0], ["case-sensitive"])):
        others.append(box.backup(c.source, "drive", *tags)[0]["snapshot_id"])
        for note in notes:
            with patch.object(b, "ROOT", c.work):
                box.confirm(others[-1], note)
    *others, capital = others
    c.settle()
    records = c.records
    c.forget_mac()
    zsh, paste, manual, _ = guide_shell(c)
    # The server is not the one the page expects. Then none of the later blocks does anything.
    new, name = "server identity: ", "Username: " if c.hetzner else "username: "
    paste(manual[0], (name, c.user), (new, ""), result="verified: NO, stop here")
    before = len(zsh.seen)
    paste(manual[1], result="% ")
    paste(manual[2], result="% ")
    paste(manual[3], ("Backup ID: ", "x"), ("Drive to restore to: ", c.spare.name),
          result="The server's identity or a password is not verified")
    zsh.expect("Restored and verified: NO")
    paste("echo still-here", result="\nstill-here")
    assert not any(f"{word} password: " in zsh.seen[before:] for word in b.NAMES) and "for repository" not in zsh.seen[before:]
    assert not list(c.spare.glob("*-*"))
    # Other versions of restic or rclone are used only if the person has checked them.
    for value in b.BUILDS.values():
        for reply, result in (("", "Nothing was sent."), ("yes", "Nothing was sent."), ("checked", "Nothing was sent."), ("CHECKED", "verified: yes")):
            paste(manual[0].replace(value, "0" * 64), (name, c.user), (new, c.server.pin), ("type CHECKED: ", reply), result=result)
            zsh.expect("% ")
    # The provider has changed its key. Only the exact new value is accepted.
    for wrong in ("yes", "SHA256:", c.provider.pin, c.server.pin[:-1]):
        paste(manual[0], (name, c.user), (new, wrong), result="verified: NO, stop here")
    paste(manual[0], (name, c.user), (new, c.server.pin), result="verified: yes")
    paste(manual[0].replace(c.provider.pin, c.server.pin), (name, c.user), (new, ""), result="verified: yes")
    # Every other password, and every form that isn't exact, is refused at each prompt before anything is sent.
    steps, before = [], len(zsh.seen)
    for wanted in ("Access", "Crypt", "Salt"):
        good = c.pw[wanted]
        wrong = [password for name, password in c.pw.items() if name != wanted]
        wrong += [good.lower(), good[:-1], good + "0", good.replace("-", ""), good.replace("-", " "), good.partition("-")[2], "", "x" * 100, "$(id)",
                  good[:9] + ("2" if good[9] != "2" else "3") + good[10:], good.replace(wanted, "Restic"), good[:-4] + good[-4:].upper() + "I"]
        for typed in wrong:
            steps += [(f"{wanted} password: ", typed), (f"That is not the {wanted} password", None)]
        steps.append((f"{wanted} password: ", good))
    paste(manual[1], *steps, result="Passwords ready: yes")
    zsh.expect("% ")
    assert not any(password[9:30] in zsh.seen[before:] for password in c.pw.values()), "A password is visible"
    restic = ("password for repository: ", c.pw["Restic"])
    before = len(zsh.seen)
    paste(manual[2], restic, result=f"{when}  {chosen}  {c.source}  complete")
    zsh.expect("% ")
    listed = zsh.seen[before:]
    for row, kind in ((others[0], "INCOMPLETE"), (others[1], "NOT CONFIRMED"), (others[2], "NOT CONFIRMED"), (capital, "complete")):
        assert f"{row}  {c.source}  {kind}\r\n" in listed, listed[-3000:]
    assert listed.count(str(c.source)) == 5 and "rrbackup-test" not in listed, listed[-3000:]
    what, sure = (("Backup ID: ", chosen[:8]),), "type RESTORE: "
    if not MAC:
        paste("ENCRYPTED=false", result="% ")

    def nothing(name, *replies, says, sid=chosen):
        paste(manual[3], ("Backup ID: ", sid), ("Drive to restore to: ", name), *replies, result=says)
        zsh.expect("verified: NO")
        paste("echo nothing-asked", result="\nnothing-asked")
        assert not [path for drive in (c.source, c.spare, plain) for path in drive.glob("*-*") if path.name[0] in "RU"]
    # Nothing is restored to a drive that isn't there or isn't encrypted.
    plain = c.volumes.plain if MAC else c.spare
    for name in ("Not Connected", plain.name, c.spare.name + "/inside", ".."):
        nothing(name, says="Not an encrypted external drive: ")
    if not MAC:
        paste("ENCRYPTED=true", result="% ")
        # The list of all drives has to agree. Anything that is missing in it counts as a no.
        for value in ("null", "{}", "{Containers: []}", ".Containers[1].Volumes += .Containers[1].Volumes", *(f"(.Containers[1].Volumes[] | .{key}) = {value}" for key, value in (
                ("Encryption", "false"), ("Encryption", "null"), ("FileVault", "false"), ("Locked", "true"), ("Locked", "null"), ("CryptoMigrationOn", "true"),
                ("CryptoMigrationOn", "null"), ("DeviceIdentifier", "null"), ("APFSVolumeUUID", "null")))):
            paste(f"ANSWER='{value}'", result="% ")
            nothing(c.spare.name, says="Not an encrypted external drive: ")
        paste("ANSWER=", result="% ")
    for wrong in ("", chosen[:7], "0" * 8, c.state_of_test, "x", c.pw["Crypt"], c.pw["Crypt"][7:]):
        shown = wrong if re.fullmatch("[0-9a-f]{8,64}", wrong) else "\r\n"
        nothing(c.spare.name, sid=wrong, says="show exactly one backup with the ID: " + shown)
    for password in (c.pw["Restic"], c.pw["Restic"].lower()):
        nothing(password, says="Not an encrypted external drive: \r\n")
    # Without records the person decides. With them, the drive with the originals is refused.
    for reply in ("", "yes", "restore"):
        nothing(c.source.name, (sure, reply), says="Restored and ")
    (c.home / ".rrbackup").mkdir(mode=0o700)
    shutil.copy2(records, c.home / ".rrbackup/state.json")
    nothing(c.source.name, says="This is the drive you back up: ")
    if not MAC:
        # Another drive takes the place of the chosen one while files are restored.
        paste("SWAPPED=yes", result="% ")
        paste(manual[3], *what, ("Drive to restore to: ", c.spare.name), (sure, "RESTORE"), restic, result="Reading the restored files again.")
        zsh.expect("Restored and verified: NO")
        paste("SWAPPED=", result="% ")
        other, = c.spare.glob("*-*")
        assert other.name.startswith("Unfinished-")
        shutil.rmtree(other)
        # This drive can't hold two names that differ only in capitals.
        paste('touch() { command touch "$1" "${1:h}/X"; }; rm() { command rm "$1" "${1:h}/X"; }', result="% ")
    nothing(c.spare.name, (sure, "RESTORE"), sid=capital, says="This backup needs a case-sensitive drive")
    if not MAC:
        paste("unfunction touch rm", result="% ")
    # Something else gets into the new folder while restic still waits for its password.
    def occupied(act, result, *more):
        for old in c.spare.glob("*-*"):
            shutil.rmtree(old) if old.is_dir() and not old.is_symlink() else old.unlink()
        paste(manual[3], *what, ("Drive to restore to: ", c.spare.name), (sure, "RESTORE"), result=restic[0])
        place, = c.spare.glob("Unfinished-*")
        act(place)
        zsh.send(restic[1].encode() + b"\n")
        for text in (*more, "Restored and verified: " + result):
            zsh.expect(text)
        zsh.expect("% ")
        return place
    left_out = "Left out, because something else was in its place: "
    for name, make in (("big.bin", lambda path: path.write_text("mine")), ("Trips/Day One.txt", lambda path: (path.parent.mkdir(), path.symlink_to("x")))):
        assert occupied(lambda place: make(place / name), "NO", f'{left_out}"/{name}"').is_dir() and not list(c.spare.glob("Restored-*"))
    occupied(lambda place: ((place / "Trips").mkdir(), (place / "Trips/.DS_Store").write_text("Finder was here")), "yes")
    # Its later name is taken.
    for make in (lambda path: path.mkdir(), lambda path: path.write_text("x"), lambda path: path.symlink_to("nowhere")):
        place = occupied(lambda place: make(place.with_name(place.name.replace("Unfinished", "Restored"))), "NO")
        assert place.is_dir() and not list(c.spare.glob("Restored-*/Unfinished-*"))
    for old in c.spare.glob("*-*"):
        shutil.rmtree(old) if old.is_dir() and not old.is_symlink() else old.unlink()
    # Each of these is restored without errors. Only the mark says whether anything was missing from the start.
    for sid, mark in ((others[0], "INCOMPLETE"), (others[1], "NOT CONFIRMED"), (chosen, "complete")):
        for old in c.spare.glob("*-*"):
            shutil.rmtree(old)
        paste(manual[3], ("Backup ID: ", sid[:12]), ("Drive to restore to: ", c.spare.name), (sure, "RESTORE"), restic, result="Reading the restored files again.")
        zsh.expect("Restored and verified: yes")
        zsh.expect("Your files are in ")
        zsh.expect(f"\nThis backup is marked: {mark}\r\n")
        zsh.expect("% ")
    paste("exit", result="% ")
    paste("echo left:$RCLONE_CONFIG_SECRET_TYPE:", result="left::")
    zsh.send(b"exit\n")
    zsh.finish()
    manual, = c.spare.glob("*-*")
    assert manual.name.startswith("Restored-20") and f"-{chosen[:8]}-" in manual.name and str(manual) in zsh.seen
    same(c.source, manual)


def setup_interrupted(c):
    first = (*c.login, ("back up: ", c.source.name), ("continue: ", "NEW"))
    terminal = c.begin("start", *first, *c.secrets())
    terminal.expect("Restoring to")
    os.kill(terminal.pid, signal.SIGKILL)
    terminal.finish()
    c.run("backup", status=1, has="Finish it with: rrbackup start")
    c.run("start", ("continue: ", "NEW"), *c.secrets(), has="SETUP COMPLETE")
    c.backup()
    # Setup is cut off after restic stored its key but before its settings.
    second = c.store / "second"
    c.forget_mac()
    c.server.down()
    c.server = Server(c.work, c.user, c.pw["Access"], second)
    c.servers[c.user] = (c.server.port, c.server.pin)
    second /= c.provider.folder
    terminal = c.begin("start", *first, *c.secrets())
    terminal.expect("Restoring to")
    os.kill(terminal.pid, signal.SIGKILL)
    terminal.finish()
    c.records.write_text(json.dumps(dict(c.state(), repository=None)))
    box = c.box()
    box.env["RCLONE_CONFIG_SECRET_REMOTE"] = str(second / "backup")
    shutil.copytree(second / "backup", c.work / "whole")

    def left(kept):
        shutil.rmtree(second / "backup")
        shutil.copytree(c.work / "whole", second / "backup")
        b.run([str(TOOLS / "rclone"), "delete", "secret:restic", "--filter", "- " + kept], box.env)
        c.settle()
        return [p.name for p in (second / "backup").rglob("*") if p.is_file()]
    # Anything that is not certainly such a leftover stays where it is.
    for kept in ("/config", "/snapshots/**"):
        assert len(left(kept)) == 1
        c.run("start", ("continue: ", "NEW"), *c.secrets(), status=1, lacks="SETUP COMPLETE")
        assert not list(second.glob(".unfinished-*")), kept
    files = left("/keys/**")
    assert len(files) == 1
    c.run("start", ("continue: ", "NEW"), *c.secrets(), has="SETUP COMPLETE")
    aside, = second.glob(".unfinished-*")
    assert [p.name for p in aside.rglob("*") if p.is_file()] == files, "the unfinished backup was not kept"
    c.backup(has="Backup 1 ")


def protected(c):
    """Even with every password, rrbackup's own connection can't delete or replace a backup."""
    c.start()
    c.backup()
    before = {p: p.read_bytes() for p in c.store.rglob("*") if p.is_file()}
    box = c.box()
    for command in (["forget", c.state()["snapshots"][-1]["id"], "--prune"], ["key", "remove", "x"]):
        done = subprocess.run(box.command(*command), env=box.env, input=box.password, capture_output=True)
        print(command[0], "exit", done.returncode, (done.stdout + done.stderr).decode()[-160:].strip())
    after = {p: p.read_bytes() for p in c.store.rglob("*") if p.is_file()}
    assert all(after.get(p) == data for p, data in before.items()), "backup data was changed"
    text = b"".join(before.values())
    assert b"Day One" not in text and b"rrbackup" not in text and c.source.name.encode() not in text
    saved = b"".join(p.read_bytes() for p in c.home.rglob("*") if p.is_file())
    for value in c.pw.values():
        assert value.encode() not in saved, "a password was saved on the Mac"
    assert b"Day One" not in saved, "file names are readable in the cache"


def drive_replaced(c):
    c.start()
    c.backup()
    name = c.source.name
    c.volumes.replace(c)
    assert c.source.name == name
    c.run("backup", c.proof(), ("to stop: ", ""), status=1, has="Nothing was changed")
    c.run("backup", c.proof(), ("to stop: ", "REPLACED"), *c.secrets(), has="Backup 2 ")
    c.backup(has="Backup 3 ", lacks="not the drive")


def few_connections(c):
    """HostBrr advises at most eight connections and blocks an address that opens many. Large pieces need fewer files."""
    relay = Relay(c.server.port)
    c.servers[c.user] = (relay.port, c.server.pin)
    for i in range(300):
        random_file(c.source / f"Trips/{i}.jpg", 40_000)
    random_file(c.source / "large.bin", 200_000_000)
    for step in (c.start, c.backup, c.backup, lambda: c.run("check", *c.secrets(), has="FULL CHECK COMPLETE"),
                 lambda: c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name), has="RESTORE COMPLETE")):
        relay.peak, relay.total = 0, 0
        step()
        print(f"connections: {relay.peak} at a time, {relay.total} in all")
        # One command can still be closing its last connection while the next one opens its first.
        assert relay.peak <= 9 and relay.total <= 45, (relay.peak, relay.total)
    stored = [p for p in c.folder.rglob("*") if p.is_file()]
    assert max(p.stat().st_size for p in stored) > 60_000_000 and len(stored) < 25, len(stored)


def occupied(c):
    """A backup never goes into a folder that holds something else."""
    c.folder.mkdir(exist_ok=True)
    (c.folder / "other.txt").write_text("x")
    c.settle()
    steps = (*c.login, ("back up: ", c.source.name), ("continue: ", "NEW"), *c.secrets())
    c.run("start", *steps, status=1, has=("already holds other files", "Other files are in the way"))
    assert [p.name for p in c.folder.iterdir()] == ["other.txt"] and not c.records.exists()
    (c.folder / "other.txt").unlink()
    c.settle()
    c.start()


def earlier_version(c):
    """Records that don't name a provider yet, or don't say yet how complete each backup is, continue to work."""
    c.start()
    c.backup()
    for older in (False, True):
        state = c.state()
        state.pop("provider", None)
        if older:
            state["format"] = 1
            for row in state["snapshots"]:
                del row["status_id"], row["unread"]
        c.records.write_text(json.dumps(state))
        c.saved[c.home] = b.digest(c.records.read_bytes())
        c.run("list", *c.secrets(), has="Backup 1 ", lacks="WARNING")
        c.run("check", *c.secrets(), has="FULL CHECK COMPLETE")
        c.backup(lacks="no record of")
        assert "provider" not in c.state() and c.state()["format"] == 2
        assert [row["unread"] for row in c.state()["snapshots"]] == [None] + [0] * len(state["snapshots"]), c.state()


class FakeVolumes:
    """Folders in place of drives. Like real drives, they are on another device than the home folder, if there is one."""

    def __init__(self, base):
        other = Path("/dev/shm")
        apart = other.is_dir() and os.access(other, os.W_OK) and other.stat().st_dev != base.stat().st_dev
        self.outer = Path(tempfile.mkdtemp(dir=other if apart else base)).resolve()
        self.base = self.outer / "Volumes"
        self.base.mkdir()

    def make(self, name, case_sensitive=False):
        path = self.base / name
        path.mkdir()
        (self.base / ("." + name)).write_text(str(uuid.uuid4()).upper())
        return path

    def replace(self, case):
        (self.base / ("." + case.source.name)).write_text(str(uuid.uuid4()).upper())

    def remove(self, drive):
        shutil.rmtree(drive, ignore_errors=True)

    def close(self):
        shutil.rmtree(self.outer, ignore_errors=True)


class MacVolumes:
    """Real APFS (Encrypted) volumes on a new disk image that is deleted afterwards."""

    def __init__(self, base):
        self.image = base / "drives.sparseimage"
        subprocess.run(["hdiutil", "create", "-size", "12g", "-type", "SPARSE", "-fs", "APFS",
                        "-volname", "First " + secrets.token_hex(3), str(self.image)], check=True, stdout=subprocess.DEVNULL)
        data = subprocess.check_output(["hdiutil", "attach", "-nobrowse", "-plist", str(self.image)])
        first, = [e for e in plistlib.loads(data)["system-entities"] if e.get("mount-point")]
        self.plain = Path(first["mount-point"])
        self.container = plistlib.loads(subprocess.check_output(
            ["diskutil", "info", "-plist", first["dev-entry"]]))["APFSContainerReference"]
        self.disk = first["dev-entry"]
        self.used = {}
        self.uuids = {}

    def make(self, name, case_sensitive=False):
        password, kind = b.new_password("Drive"), "Case-sensitive APFS" if case_sensitive else "APFS"
        subprocess.run(["diskutil", "apfs", "addVolume", self.container, kind, name, "-stdinpassphrase"],
                       input=password.encode(), check=True, stdout=subprocess.DEVNULL)
        drive = b.find_volume(name)
        info = b.describe_volume(drive)
        assert info["APFSContainerReference"] == self.container
        # A UUID always means this volume. macOS can give its name or device number to another one.
        self.uuids[drive.name] = info["VolumeUUID"]
        self.used[name] = password
        return drive

    def replace(self, case):
        name, kept = case.source.name, case.work / "kept"
        shutil.copytree(case.source, kept, ignore=shutil.ignore_patterns(*b.SKIPPED))
        self.remove(case.source)
        self.make(name)
        shutil.copytree(kept, case.source, dirs_exist_ok=True)

    def remove(self, drive):
        """macOS allows only a limited number of volumes at a time."""
        uuid = self.uuids[drive.name]
        assert b.describe_volume(uuid)["APFSContainerReference"] == self.container
        for _ in range(8):
            done = subprocess.run(["diskutil", "apfs", "deleteVolume", uuid], capture_output=True, text=True)
            # diskutil can report an error although the volume is gone.
            if not done.returncode or subprocess.run(["diskutil", "info", uuid], capture_output=True).returncode:
                return
            time.sleep(1)
        print(f"Could not remove {drive}: {done.stdout}{done.stderr}", flush=True)

    def close(self):
        subprocess.run(["hdiutil", "detach", "-force", self.disk], check=False, stdout=subprocess.DEVNULL)


# The slowest come first, so they overlap with the rest.
SCENARIOS = (stored_files, interrupted, setup_interrupted, comparing, changed_inventory, inventory_recovery, unread, second_mac,
             sample_interrupted, interrupted_check, routine, changing, ssh_keys, new_mac, wrong_passwords, attacked, finding,
             damaged, old_records, restore_choices, in_the_way, capitals, lost_mac, drive_replaced, damaged_records,
             typed_from_paper, wrong_answers, protected, guide_commands, few_connections, occupied, earlier_version,
             cut_off, rewritten, rehearsal, own_names, safe_login, dates, forgotten_evidence, older_records, everything_lost)
ONLY = {stored_files: HETZNER, few_connections: HOSTBRR, earlier_version: HETZNER, rehearsal: HETZNER}


def attempt(scenario, provider, base, volumes):
    began, case, problem = time.time(), None, None
    try:
        case = Case(base, volumes, provider)
        scenario(case)
    except BaseException:
        problem = traceback.format_exc()
    try:
        if case:
            case.close()
    except Exception:
        problem = (problem or "") + traceback.format_exc()
    return f"{scenario.__name__}/{provider.name}", problem, time.time() - began


def main():
    written = {name for name, item in globals().items() if getattr(getattr(item, "__code__", None), "co_varnames", ())[:1] == ("c",)}
    assert written == {scenario.__name__ for scenario in SCENARIOS}, "A scenario is not in the list, so it would never run"
    if MAC and os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("On a Mac this test runs only on GitHub's disposable machines.")
    chosen = [(s, p) for s in SCENARIOS for p in b.PROVIDERS.values() if s not in ONLY or ONLY[s] is p]
    chosen = [(s, p) for s, p in chosen if not sys.argv[1:] or {s.__name__, f"{s.__name__}/{p.name}"} & set(sys.argv[1:])]
    failed = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else \
            tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        volumes = (MacVolumes if MAC else FakeVolumes)(base)
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                for done in concurrent.futures.as_completed([pool.submit(attempt, *c, base, volumes) for c in chosen]):
                    name, problem, seconds = done.result()
                    failed += bool(problem)
                    print(f"{'FAIL' if problem else 'PASS'}  {name}  {seconds:.0f} s", flush=True)
                    if problem:
                        print(problem, flush=True)
        finally:
            volumes.close()
            subprocess.run(["chmod", "-R", "u+rwX", folder], stderr=subprocess.DEVNULL)
    print(f"\n{len(chosen) - failed} of {len(chosen)} scenarios passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
