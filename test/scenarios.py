"""Use boxbackup like a person would, through setup, routine backups, mistakes, attacks and lost Macs.

Runs only against made-up files, local storage and, on a Mac, new virtual drives."""
import concurrent.futures
import filecmp
import json
import os
from pathlib import Path
import plistlib
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs
from fixture import MAC, Terminal, TOOLS, b, digest_shown, passwords, random_file

CLI = [sys.executable if not MAC else "/usr/bin/python3", "-E", "-s", str(Path(__file__).with_name("cli.py"))]
class Case:
    def __init__(self, base, volumes):
        self.work = Path(tempfile.mkdtemp(dir=base)).resolve()
        self.home, self.volumes, self.pw = self.work / "home", volumes, passwords()
        self.home.mkdir()
        self.extra, self.saved = {}, {}
        tag = self.work.name[-6:]
        self.store = volumes.make("Case Vault " + tag, case_sensitive=True)
        self.source, self.spare = volumes.make("Family Photos " + tag), volumes.make("Spare " + tag)
        folder = self.source / "Trips"
        folder.mkdir()
        (folder / "Day One.txt").write_text("hello")
        (folder / "IMG [1]*.jpg").write_text("brackets")
        (folder / "café ünï.txt").write_text("accents")
        random_file(self.source / "big.bin", 3_000_000)

    def env(self):
        return dict(HOME=str(self.home), PATH="/usr/bin:/bin:/usr/sbin:/sbin", TERM="xterm", LANG="en_US.UTF-8",
                    TMPDIR=str(self.work), BOXBACKUP=os.environ.get("BOXBACKUP", ""), BOXBACKUP_TOOLS=str(TOOLS),
                    BOXBACKUP_TEST=json.dumps(dict(vault=self.store.name, volumes=str(self.source.parent), **self.extra)))

    def secrets(self, **changed):
        pw = dict(self.pw, **changed)
        return [(f"{name} password: ", pw[name]) for name in ("Crypt", "Salt", "Restic")]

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
        return self.run("start", ("back up: ", self.source.name), ("continue: ", "NEW"),
                        *self.secrets(), has=("SETUP COMPLETE", "Both encryption layers confirmed"))

    def backup(self, *steps, **options):
        options.setdefault("has", "BACKUP COMPLETE")
        return self.run("backup", self.proof(), *self.secrets(), *steps, **options)

    def proof(self):
        return "you saved: ", self.saved[self.home]

    def restored(self, seen):
        return Path(seen.split("Your files are in ")[1].splitlines()[0].strip())

    def stored(self):
        return sum(p.stat().st_size for p in self.store.rglob("*") if p.is_file())

    @property
    def records(self):
        return self.home / ".boxbackup/state.json"

    def state(self):
        return json.loads(self.records.read_text())

    def box(self):
        """A direct connection, for playing the attacker."""
        env = dict(b.base_environment(), HOME=str(self.home), RESTIC_CACHE_DIR=str(self.work / "attacker"))
        def hide(name):
            return b.run([str(TOOLS / "rclone"), "obscure", "-"], env, self.pw[name].encode()).decode().strip()
        env.update(RCLONE_CONFIG_SECRET_TYPE="crypt",
                   RCLONE_CONFIG_SECRET_REMOTE=str(self.store / b.FOLDER / "backup"),
                   RCLONE_CONFIG_SECRET_PASSWORD=hide("Crypt"), RCLONE_CONFIG_SECRET_PASSWORD2=hide("Salt"))
        b.TOOLS = TOOLS
        return b.Box(env, self.pw["Restic"])

    def forget_mac(self):
        """The Mac is lost. A new one has nothing on it."""
        self.home = self.work / ("newmac" + secrets.token_hex(2))
        self.home.mkdir()

    def close(self):
        for drive in (self.source, self.spare, self.store):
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
    c.run("start", status=1, has="already complete")
    c.backup(has=("BACKUP COMPLETE", "Backup 1 ", "a full check is due"))
    (c.source / "Trips/new.txt").write_text("second")
    c.backup(has=("Backup 2 ", "1 new, 0 changed"))
    c.run("list", *c.secrets(), has=("Backup 1 ", "Backup 2 "), lacks="WARNING")
    seen = c.run("restore", *c.secrets(), ("the newest: ", "1"), ALL, ("own disk: ", c.spare.name))
    assert not (c.restored(seen) / "Trips/new.txt").exists()
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    same(c.source, c.restored(seen))
    c.run("compare", ("the originals: ", c.source.name), ("the copy: ", f"{c.spare.name}/{c.restored(seen).name}"),
          has="SAME. All 5 files")
    copy = c.restored(seen) / "Trips/Day One.txt"
    assert attribute(copy) == "blue" and copy.stat().st_mtime == 1e9
    before = c.records.read_bytes()
    c.run("check", *c.secrets(), has=("Part 3 of 3", "FULL CHECK COMPLETE"), lacks="NOTE")
    assert c.records.read_bytes() == before, "check changed the inventory"
    c.backup(has="BACKUP COMPLETE", lacks="a full check is due")


def finding(c):
    trips = c.source / "Trips"
    # Mac screenshots have a narrow space before PM. Accents can be stored as separate characters.
    names = ("Screenshot 2026-12-24 at 3.04.05\u202fPM.png", "re\u0301sume\u0301.txt", "plan [final].txt", "odd\x1b[31m.txt")
    for name in names:
        (trips / name).write_text(name)
    c.start()
    c.backup()
    c.backup()
    c.run("find", ("*.jpg: ", "img*"), *c.secrets(), has="/Trips/IMG [1]*.jpg   (backup 1 to 2)")
    for name, typed in zip(names, ("Screenshot 2026-12-24 at 3.04.05 PM.png", "r\u00e9sum\u00e9.txt", "Plan [final].txt")):
        c.run("find", ("*.jpg: ", typed), *c.secrets(), has=f"/Trips/{name}   (backup 1 to 2)")
    c.run("find", ("*.jpg: ", "odd*"), *c.secrets(), has="/Trips/odd?[31m.txt", lacks="\x1b[31m")
    seen = c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Trips/" + names[0]), ("own disk: ", c.spare.name))
    assert (c.restored(seen) / "Trips" / names[0]).read_text() == names[0]
    c.run("find", ("*.jpg: ", "nothing-like-this"), *c.secrets(), status=1, has="Nothing found")
    for path in ("/Trips/IMG [1]*.jpg", str(c.source / "Trips/café ünï.txt"), "/Trips"):
        seen = c.run("restore", *c.secrets(), NEWEST, ("for everything: ", path), ("own disk: ", c.spare.name),
                     has="RESTORE COMPLETE")
        place = path.replace(str(c.source), "")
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
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Nope"), ("own disk: ", c.spare.name), status=1,
          has="Nothing in this backup matches")
    c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", "Not Connected"), status=1, has="No drive named")
    c.extra["filevault"] = False
    c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", "THIS MAC"), status=1, has="FileVault is off")
    c.extra["filevault"] = True
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", "THIS MAC"))
    assert c.restored(seen).parent == c.home
    same(c.source, c.restored(seen))


def lost_mac(c):
    c.start()
    c.backup()
    c.forget_mac()
    c.run("backup", status=1, has="boxbackup recover")
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name),
                 has=("passwords are enough", "RESTORE COMPLETE"))
    same(c.source, c.restored(seen))
    c.run("find", ("*.jpg: ", "day*"), *c.secrets(), has="/Trips/Day One.txt   (backup 1)")


def new_mac(c):
    c.start()
    c.backup()
    c.forget_mac()
    steps = (("from now on: ", c.source.name), *c.secrets())
    c.run("reconnect", *steps, ("to stop: ", ""), status=1, has="Nothing was changed")
    c.run("reconnect", *steps, ("to stop: ", "MATCHES"), has="RECONNECTED")
    c.backup(has="Backup 2 ")
    c.run("start", status=1, has="already complete")
    c.forget_mac()
    c.run("start", ("back up: ", c.source.name), ("continue: ", "NEW"), *c.secrets(), status=1,
          has="already holds a backup")
    assert not c.records.exists()


def inventory_recovery(c):
    c.start()
    c.backup()
    c.run("records", ("just saved: ", "0" * 64), status=1, has="not the SHA-256")
    right = ("just saved: ", c.saved[c.home])
    c.run("records", right, ("such as Records: ", c.source.name), status=1, has="Choose a different one")
    c.run("records", right, ("such as Records: ", c.spare.name), has="INVENTORY SAVED")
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
    c.run("reconnect", ("from now on: ", c.spare.name), *c.secrets(), status=1,
          has="Give this drive that name")
    c.run("reconnect", ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"))
    c.backup()
    c.backup()
    c.home = first
    c.backup(("to stop: ", "MINE"), has=("Newest backup so far: Backup 3 ", "Backup 4 ", "BACKUP COMPLETE"))
    c.run("list", *c.secrets(), lacks=("no record of", "NOT CONFIRMED", "INCOMPLETE"))
    c.backup(has="Backup 5 ", lacks="no record of")


def sample_interrupted(c):
    """If the check after an upload is cut off, that backup is known but not called complete."""
    c.start()
    c.backup()
    locked = c.source / "Trips/locked.txt"
    locked.write_text("secret")
    locked.chmod(0)
    terminal = c.begin("backup", c.proof(), *c.secrets())
    terminal.expect("reading a 1 GB sample")
    os.write(terminal.fd, b"\x03")
    c.finish(terminal)
    assert terminal.status == 130 and len(c.state()["snapshots"]) == 3
    assert "locked.txt" in (c.home / ".boxbackup/unread.txt").read_text()
    c.run("list", *c.secrets(), has="NOT CONFIRMED", lacks="no record of")
    c.run("check", status=1, has="not the SHA-256", lacks="password:")
    c.run("restore", *c.secrets(), ("number you want: ", ""), status=1, has="The newest complete one is 1.")
    locked.chmod(0o600)
    # The last saved value is from before that run. Its backup has to be confirmed.
    c.backup(("to stop: ", "MINE"), has=("from before the last backup", "Backup 3 ", "BACKUP COMPLETE"))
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
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Trips"), ("own disk: ", c.spare.name),
          has=("no record of", "RESTORE COMPLETE"))
    c.backup(("to stop: ", ""), status=1, has="Nothing was changed")
    c.backup(("to stop: ", "MINE"), has="Backup 3 ")
    value = c.saved[c.home]
    c.backup(has="Backup 4 ", lacks="no record of")
    # The last value wasn't saved, and that backup was deleted meanwhile. The older value must not hide this.
    gone = c.state()["snapshots"][-1]["id"]
    b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + gone], c.box().env)
    c.saved[c.home] = value
    c.backup(status=1, has=("from before the last backup", "gone from Vault", gone[:8]))


def interrupted(c):
    c.start()
    c.backup()
    random_file(c.source / "large.bin", 400_000_000)
    mine = ()
    for way in ("killed", "control-c"):
        enough = c.stored() + 40_000_000
        terminal = c.begin("backup", c.proof(), *c.secrets(), *mine)
        terminal.expect("Backing up.")
        end = time.time() + 40
        while c.stored() < enough and time.time() < end:
            terminal.read(.02)
        if way == "killed":
            os.killpg(terminal.pid, signal.SIGKILL)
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
    c.run("check --continue", *c.secrets(), has=("Part 1 of 3 was read on", "Part 3 of 3: read", "IN SEVERAL RUNS"),
          lacks=("Part 1 of 3: read", "FULL CHECK COMPLETE"))
    # The connection drops after the last part. Then stored data is damaged.
    terminal = c.begin("check", *c.secrets())
    terminal.expect("Part 3 of 3")
    terminal.expect("no errors were found")
    # Temporarily remove the repository before the final history check.
    (c.store / b.FOLDER).rename(c.store / "unavailable")
    c.finish(terminal)
    (c.store / "unavailable").rename(c.store / b.FOLDER)
    assert terminal.status == 1, terminal.seen[-2000:]
    path = c.home / ".boxbackup/check.json"
    note = path.read_text()
    flip_a_byte(max((p for p in c.store.rglob("*") if p.is_file()), key=lambda p: p.stat().st_size))
    c.run("check --continue", *c.secrets(), has=("IN SEVERAL RUNS", "were not read again"),
          lacks=("FULL CHECK COMPLETE", "reading and checking"))
    # Notes that are too old, impossible or about other backups don't count.
    for old, new in ((str(b.datetime.date.today()), "2020-01-01"), (str(b.datetime.date.today()), "2999-01-01"),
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
    c.forget_mac()
    c.run("restore", *c.secrets(), ("number you want: ", ""), status=1,
          has=("not known to be complete", "The newest complete one is 1."))
    seen = c.run("restore", *c.secrets(), ("number you want: ", "2"), ALL, ("own disk: ", c.spare.name),
                 has=("FILES MAY BE MISSING", "marked INCOMPLETE, 1 unread"), lacks="RESTORE COMPLETE")
    assert not (c.restored(seen) / "Trips/locked.txt").exists()
    assert (c.restored(seen) / "Trips/Day One.txt").read_text() == "hello"
    seen = c.run("restore", *c.secrets(), ("number you want: ", "1"), ALL, ("own disk: ", c.spare.name),
                 has="RESTORE COMPLETE", lacks="MAY BE MISSING")
    assert (c.restored(seen) / "Trips/locked.txt").read_text() == "secret"
    c.run("reconnect", ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"),
          has="INCOMPLETE, 1 unread")
    c.run("restore", *c.secrets(), ("number you want: ", ""), status=1, has="not known to be complete")
    # If the note stored with a backup is deleted, the backup doesn't count as complete either.
    box = c.box()
    for row in json.loads(box.restic("snapshots", "--json", "--no-lock", "--tag", "status")):
        b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + row["id"]], box.env)
    assert c.run("list", *c.secrets()).count("NOT CONFIRMED") == 2
    c.home = first
    locked.chmod(0o600)
    c.backup(status=1, has="status record changed", lacks="BACKUP COMPLETE")
    c.run("check", *c.secrets(), status=1, has="status record changed", lacks="FULL CHECK COMPLETE")
    c.run("restore", *c.secrets(), ("number you want: ", ""), status=1, has="not known to be complete")


def vault_safety(c):
    c.run("start", ("back up: ", c.store.name), status=1, has="different physical", lacks="password:")
    c.start()
    c.backup()
    c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.store.name), status=1, has="different physical")
    good = c.state()
    c.records.write_text(json.dumps(dict(good, vault="0"*64)))
    c.run("list", status=1, has="Wrong Vault", lacks="password:")
    c.records.write_text(json.dumps(dict(good, login="u1-sub1")))
    c.run("list", status=1, has="SSH is disabled", lacks="password:")
    c.records.write_text(json.dumps(good))
    root = c.store / b.FOLDER
    root.rename(c.store / "original")
    root.symlink_to(c.store / "original")
    c.run("list", status=1, has="Unexpected directory", lacks="password:")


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
    result(has="SAME. All 7 files", lacks="DIFFERENT")
    # The same folders can be given as full paths.
    c.run("compare", ("the originals: ", str(c.source) + "/"), ("the copy: ", str(copy)), has="SAME. ")
    (c.source / "Sibling").mkdir()
    c.run("compare", ("the originals: ", str(c.source / "Trips")),
          ("the copy: ", str(c.source / "Sibling/../Trips")), status=1, has="two separate folders")
    (c.source / "Sibling").rmdir()
    hidden = copy / "Trips/.TemporaryItems"
    hidden.rename(copy / "temp")
    c.run("compare", ("the originals: ", str(c.source / "Trips")), ("the copy: ", str(copy / "Trips")),
          status=3, has="missing in the copy")
    (copy / "temp").rename(hidden)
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
    assert not list(c.spare.glob("Restored-*"))
    c.volumes.remove(c.spare)
    c.spare = c.volumes.make("Case Spare " + c.work.name[-6:], True)
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name), has="RESTORE COMPLETE")
    same(c.source, c.restored(seen))


def attacked(c):
    c.start()
    c.backup()
    random_file(c.source / "later.bin", 1_000_000)
    c.backup(has="Backup 2 ")
    # One backup is deleted.
    box = c.box()
    gone = c.state()["snapshots"][-1]["id"]
    b.run([str(TOOLS / "rclone"), "deletefile", "secret:restic/snapshots/" + gone], box.env)
    before = c.records.read_bytes()
    c.records.write_bytes((c.home / ".boxbackup/before.json").read_bytes())
    c.run("check", status=1, has="not the SHA-256", lacks="password:")
    c.records.write_bytes(before)
    c.backup(status=1, has=("gone from Vault", gone[:8], "Stopped before changing anything"))
    assert c.records.read_bytes() == before
    c.run("list", *c.secrets(), has=("gone from Vault", "Backup 1 "))
    c.run("check", *c.secrets(), status=1, has="backups are missing")
    seen = c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Trips"), ("own disk: ", c.spare.name),
                 has=("gone from Vault", "RESTORE COMPLETE"))
    same(c.source / "Trips", c.restored(seen) / "Trips")


def damaged(c):
    c.start()
    c.backup()
    folder = c.store / b.FOLDER
    random_file(c.source / "later.bin", 6_000_000)
    c.backup(has="Backup 2 ")
    # Stored data is altered.
    pack = max((p for p in folder.rglob("*") if p.is_file()), key=lambda p: p.stat().st_size)
    flip_a_byte(pack)
    began = time.time()
    c.run("check", *c.secrets(), status=1, has=("DAMAGED: ", "Data stored on Vault is damaged"))
    assert time.time() - began < 60, "Damage was reported too slowly"
    c.backup(status=1, has="Data stored on Vault is damaged", lacks="Inventory SHA-256:")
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
    c.run("check --data-only", *c.secrets(), status=1, has="This part failed")
    shutil.rmtree(folder / "backup")
    c.run("restore", *c.secrets(), status=1, has="Found no backup")


def wrong_answers(c):
    first = (("back up: ", c.source.name), ("continue: ", "NEW"))
    c.run("start", ("back up: ", "No Such Drive"), status=1, has="No drive named")
    c.run("start", first[0], ("continue: ", "no"), status=1, has="Nothing was changed")


def typed_from_paper(c):
    good = dict(c.pw)
    first = (("back up: ", c.source.name), ("continue: ", "NEW"))
    # Typed from paper: capitals, no hyphens, o for 0 and l for 1. One wrong character is caught.
    typed = good["Crypt"].upper().replace("-", "").replace("0", "O").replace("CRYPT1", "crypt1").replace("1", "l")
    wrong = good["Salt"][:-1] + ("0" if good["Salt"][-1] != "0" else "2")
    c.run("start", *first, ("Crypt password: ", good["Salt"]),
          ("Crypt password: ", good["Crypt"][:-1]), ("Crypt password: ", "correct horse battery staple long"),
          ("Crypt password: ", typed), ("Salt password: ", wrong), ("Salt password: ", good["Salt"]),
          ("Restic password: ", good["Restic"]),
          has=("That is the Salt password", "but needs 56", "must be one made by boxbackup", "typing mistake in the Salt",
               "SETUP COMPLETE"))
    c.backup()


def wrong_passwords(c):
    c.start()
    c.backup()
    for name, message in (("Crypt", "Found no backup"), ("Salt", "Found no backup"),
                          ("Restic", "Restic password does not open")):
        c.run("restore", *c.secrets(**{name: b.new_password(name)}), status=1, has=message)
    c.backup(has="Backup 2 ")


def damaged_records(c):
    c.start()
    c.backup()
    path, good = c.records, c.state()
    row = good["snapshots"][0]
    broken = [dict(good, **change) for change in (dict(vault="u1"), dict(source="/tmp/x"), dict(uuid=None),
              dict(repository="x"), dict(snapshots=good["snapshots"] * 2), dict(snapshots=[{}]),
              dict(snapshots=[dict(row, time="\x1b[31m")]), dict(snapshots=[dict(row, kind="other")]))]
    for text in ["", "{", '{"format": 1}', "[]", "null", "\u00e9"] + [json.dumps(state) for state in broken]:
        path.write_text(text)
        c.run("backup", status=1, has=("records in", "Your backup is not affected"))
    path.rename(path.with_name("damaged.json"))
    c.run("reconnect", ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"),
          has="RECONNECTED")
    # The other small files are replaced, even if they are links. What a link points to stays as it is.
    outside = c.work / "outside"
    for name in ("check.json", "checked.txt", "status.txt", "before.json"):
        outside.write_text("{")
        (c.home / ".boxbackup" / name).unlink(missing_ok=True)
        (c.home / ".boxbackup" / name).symlink_to(outside)
    c.run("check --continue", *c.secrets(), status=1, has="no recent interrupted check")
    c.run("check", *c.secrets(), has=("Part 1 of 3", "FULL CHECK COMPLETE"))
    c.backup(has="Backup 2 ")
    assert outside.read_text() == "{"
    lock = c.home / ".boxbackup/lock"
    lock.unlink()
    lock.symlink_to(outside)
    c.run("backup", status=1, has="this Mac reported a problem")


def guide_commands(c):
    """Exercise independent offline recovery, with real restic and rclone against the fixture."""
    import importlib.util
    import io
    from unittest.mock import patch
    spec = importlib.util.spec_from_file_location("emergency", Path(__file__).resolve().parents[1] / "emergency.py")
    em = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(em)
    c.start()
    c.backup()
    em.VOLUMES = c.source.parent
    em.VAULT_NAME = c.store.name
    em.disks = lambda path: {path.name}
    vault_uuid = b.inspect_volume(c.store) if MAC else (c.store.parent / ("." + c.store.name)).read_text()
    em.volume = lambda path: ({c.source: c.state()["uuid"], c.store: vault_uuid}.get(path, "spare"), True)
    sid = c.state()["snapshots"][-1]["id"]
    answers = [str(c.records), c.saved[c.home]]
    def attempt(inputs, success=None):
        replies = iter(inputs)
        def ask(prompt):
            return next(replies)
        def secret(prompt):
            return c.pw[prompt.split()[0]]
        log = io.StringIO()
        def show(*args, **kwargs):
            print(*args, file=log, **kwargs)
        with patch.object(em, "input", ask, create=True), patch.object(em.getpass, "getpass", secret), \
                patch.object(em, "print", show, create=True):
            try:
                em.recover(TOOLS)
            except SystemExit as error:
                assert success is None and "STOP" in str(error), error
                return
            assert success and success in log.getvalue()
    attempt([str(c.records), "0"*64])
    attempt(answers + [sid, c.store.name])
    attempt(answers + [sid[:8]])
    attempt(answers + [sid, "../other"])
    attempt(answers + [sid, c.source.name])
    attempt(answers + [sid, c.spare.name, "RESTORE"], "Verified restore finished")
    attempt(["SALVAGE", sid, c.spare.name, "RESTORE"], "History unverified")
    copies = list(c.spare.glob("Restored-*"))
    assert len(copies) == 2
    for copy in copies:
        same(c.source, copy)


def setup_interrupted(c):
    first = (("back up: ", c.source.name), ("continue: ", "NEW"))
    terminal = c.begin("start", *first, *c.secrets())
    terminal.expect("Restoring to")
    os.kill(terminal.pid, signal.SIGKILL)
    terminal.finish()
    c.run("backup", status=1, has="Finish it with: boxbackup start")
    c.run("start", ("continue: ", "NEW"), *c.secrets(), has="SETUP COMPLETE")
    c.backup()
    # Setup is cut off after restic stored its key but before its settings.
    second = c.store / b.FOLDER
    c.forget_mac()
    second.rename(c.store / "first")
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
    """Even with every password, boxbackup's own connection can't delete or replace a backup."""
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
    assert b"Day One" not in text and b"boxbackup" not in text and c.source.name.encode() not in text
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


class FakeVolumes:
    def __init__(self, base):
        self.base = base / "Volumes"
        self.base.mkdir()

    def make(self, name, case_sensitive=False):
        path = self.base / name
        path.mkdir()
        (self.base / ("." + name)).write_text(secrets.token_hex(8))
        return path

    def replace(self, case):
        (self.base / ("." + case.source.name)).write_text(secrets.token_hex(8))

    def remove(self, drive):
        pass

    def close(self):
        pass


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
SCENARIOS = (interrupted, setup_interrupted, comparing, changed_inventory, inventory_recovery, unread, second_mac,
             sample_interrupted, interrupted_check, routine, vault_safety, new_mac, wrong_passwords, attacked, finding,
             damaged, old_records, restore_choices, capitals, lost_mac, drive_replaced, damaged_records,
             typed_from_paper, wrong_answers, protected, guide_commands)


def attempt(scenario, base, volumes):
    began, case, problem = time.time(), None, None
    try:
        case = Case(base, volumes)
        scenario(case)
    except BaseException:
        problem = traceback.format_exc()
    try:
        if case:
            case.close()
    except Exception:
        problem = (problem or "") + traceback.format_exc()
    return scenario.__name__, problem, time.time() - began


def main():
    if MAC and os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("On a Mac this test runs only on GitHub's disposable machines.")
    chosen = [s for s in SCENARIOS if not sys.argv[1:] or s.__name__ in sys.argv[1:]]
    failed = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else \
            tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        volumes = (MacVolumes if MAC else FakeVolumes)(base)
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                for done in concurrent.futures.as_completed([pool.submit(attempt, s, base, volumes) for s in chosen]):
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
