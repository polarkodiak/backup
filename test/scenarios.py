"""Use boxbackup like a person would, through setup, routine backups, mistakes, attacks and lost Macs.

Runs only against made-up files, a local server and, on a Mac, new virtual drives."""
import concurrent.futures
import filecmp
import hashlib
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
from fixture import MAC, Server, Terminal, TOOLS, b, passwords, random_file

CLI = [sys.executable if not MAC else "/usr/bin/python3", "-E", "-s", str(Path(__file__).with_name("cli.py"))]
LOGIN, MAIN = "u123456-sub1", "u123456"


class Case:
    def __init__(self, base, volumes):
        self.work = Path(tempfile.mkdtemp(dir=base)).resolve()
        self.home, self.volumes, self.pw = self.work / "home", volumes, passwords()
        self.home.mkdir()
        self.store = self.work / "box/home"
        self.server = Server(self.work, LOGIN, self.pw["Access"], self.store / b.FOLDER)
        self.servers = {LOGIN: (self.server.port, self.server.pin)}
        self.extra, self.others = {}, []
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
                    TMPDIR=str(self.work), BOXBACKUP=os.environ.get("BOXBACKUP", ""), BOXBACKUP_TOOLS=str(TOOLS),
                    BOXBACKUP_TEST=json.dumps(dict(servers=self.servers, volumes=str(self.source.parent), **self.extra)))

    def secrets(self, first="Access", **changed):
        pw = dict(self.pw, **changed)
        return [(f"{name} password: ", pw[name]) for name in (first, "Crypt", "Salt", "Restic")]

    def begin(self, command, *steps):
        terminal = Terminal(CLI + command.split(), self.env())
        for prompt, reply in steps:
            terminal.answer(prompt, reply)
        return terminal

    def run(self, command, *steps, status=0, has=(), lacks=()):
        terminal = self.begin(command, *steps)
        seen = terminal.finish()
        assert terminal.status == status, f"{command}: exit {terminal.status}, expected {status}\n{seen[-3000:]}"
        for text in (has,) if isinstance(has, str) else has:
            assert text in seen, f"{command}: {text!r} not in\n{seen[-3000:]}"
        for text in (lacks,) if isinstance(lacks, str) else lacks:
            assert text not in seen, f"{command}: unexpected {text!r} in\n{seen[-3000:]}"
        for value in self.pw.values():
            assert value not in seen, f"{command} showed a password"
        return seen

    def start(self):
        return self.run("start", ("sub1: ", LOGIN), ("back up: ", self.source.name), ("continue: ", "NEW"),
                        *self.secrets(), has=("SETUP COMPLETE", "Both encryption layers confirmed"))

    def backup(self, *steps, **options):
        options.setdefault("has", "BACKUP COMPLETE")
        return self.run("backup", *self.secrets(), *steps, **options)

    def restored(self, seen):
        return Path(seen.split("Your files are in ")[1].splitlines()[0].strip())

    def settle(self):
        """The test server may remember its folders for a second. Wait after changing them directly."""
        time.sleep(1.5)

    def stored(self):
        return sum(p.stat().st_size for p in self.store.rglob("*") if p.is_file())

    def state(self):
        return json.loads((self.home / ".boxbackup/state.json").read_text())

    def box(self):
        """A direct connection, for playing the attacker."""
        env = dict(b.base_environment(), HOME=str(self.home), RESTIC_CACHE_DIR=str(self.work / "attacker"))
        def hide(name):
            return b.run([str(TOOLS / "rclone"), "obscure", "-"], env, self.pw[name].encode()).decode().strip()
        env.update(RCLONE_CONFIG_HETZNER_TYPE="local", RCLONE_CONFIG_SECRET_TYPE="crypt",
                   RCLONE_CONFIG_SECRET_REMOTE=str(self.store / b.FOLDER / "backup"),
                   RCLONE_CONFIG_SECRET_PASSWORD=hide("Crypt"), RCLONE_CONFIG_SECRET_PASSWORD2=hide("Salt"))
        b.TOOLS = TOOLS
        return b.Box(env, self.pw["Restic"])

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
    c.run("start", status=1, has="already complete")
    c.backup(has=("BACKUP COMPLETE", "Backup 1 ", "a full check is due"))
    (c.source / "Trips/new.txt").write_text("second")
    c.backup(has=("Backup 2 ", "1 new, 0 changed"))
    c.run("list", *c.secrets(), has=("Backup 1 ", "Backup 2 "), lacks="WARNING")
    seen = c.run("restore", *c.secrets(), ("the newest: ", "1"), ALL, ("own disk: ", c.spare.name))
    assert not (c.restored(seen) / "Trips/new.txt").exists()
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    same(c.source, c.restored(seen))
    copy = c.restored(seen) / "Trips/Day One.txt"
    assert attribute(copy) == "blue" and copy.stat().st_mtime == 1e9
    c.run("check", *c.secrets(), has=("Part 3 of 3", "FULL CHECK COMPLETE"))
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
    c.run("backup", status=1, has="boxbackup reconnect")
    seen = c.run("restore", ("sub1: ", LOGIN), *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name),
                 has=("passwords are enough", "RESTORE COMPLETE"))
    same(c.source, c.restored(seen))
    c.run("find", ("*.jpg: ", "day*"), ("sub1: ", LOGIN), *c.secrets(), has="/Trips/Day One.txt   (backup 1)")


def new_mac(c):
    c.start()
    c.backup()
    c.forget_mac()
    steps = (("sub1: ", LOGIN), ("from now on: ", c.source.name), *c.secrets())
    c.run("reconnect", *steps, ("to stop: ", ""), status=1, has="Nothing was changed")
    c.run("reconnect", *steps, ("to stop: ", "MATCHES"), has="RECONNECTED")
    c.backup(has="Backup 2 ")
    c.run("start", status=1, has="already complete")
    c.forget_mac()
    c.run("start", ("sub1: ", LOGIN), ("back up: ", c.source.name), ("continue: ", "NEW"), *c.secrets(), status=1,
          has="already holds a backup")
    assert not (c.home / ".boxbackup/state.json").exists()


def inventory_recovery(c):
    c.start()
    c.backup()
    archive = c.work / "state.json"
    shutil.copy(c.home / ".boxbackup/state.json", archive)
    first = c.home
    c.forget_mac()
    path, digest = ("saved state.json: ", str(archive)), "from separate record: "
    c.run("recover", ("saved state.json: ", str(c.work / "nothing")), status=1, has="There is no such file")
    c.run("recover", path, (digest, "0" * 64), status=1, has="Inventory does not match", lacks="password:")
    right = (digest, hashlib.sha256(archive.read_bytes()).hexdigest().upper())
    steps = (path, right, *c.secrets(), NEWEST, ALL)
    c.run("recover", *steps, ("own disk: ", c.source.name), status=1, has="different one")
    for answer in ("", "ADOPT"):
        assert not (c.home / ".boxbackup/state.json").exists()
        seen = c.run("recover", *steps, ("own disk: ", c.spare.name), ("to finish: ", answer),
                     has=("and no others", "RESTORE COMPLETE"))
        same(c.source, c.restored(seen))
    adopted = c.home / ".boxbackup/state.json"
    assert adopted.read_bytes() == archive.read_bytes()
    c.run("backup --verify-inventory", (digest, "0" * 64), status=1, has="Inventory does not match", lacks="password:")
    seen = c.run("backup --verify-inventory", (digest, hashlib.sha256(adopted.read_bytes()).hexdigest()), *c.secrets(),
                 has=("BACKUP COMPLETE", "Backup 2 "))
    # The last value shown is the one to save.
    assert seen.split("Inventory SHA-256: ")[-1][:64] == hashlib.sha256(adopted.read_bytes()).hexdigest()
    # The saved copy is now one backup behind.
    c.run("recover", path, right, *c.secrets(), status=1, has=("no record of", "Verified recovery"))
    c.home = first


def second_mac(c):
    """Two backups from another Mac don't lock out the first one."""
    c.start()
    c.backup()
    first = c.home
    c.forget_mac()
    c.run("reconnect", ("sub1: ", LOGIN), ("from now on: ", c.spare.name), *c.secrets(), status=1,
          has="Give this drive that name")
    c.run("reconnect", ("sub1: ", LOGIN), ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"))
    c.backup()
    c.backup()
    c.home = first
    c.backup(("to stop: ", "MINE"), has=("Backup 4 ", "BACKUP COMPLETE"))
    seen = c.run("list", *c.secrets(), lacks="no record of")
    assert seen.count("may be INCOMPLETE") == 2, seen
    c.backup(has="Backup 5 ", lacks="no record of")


def sample_interrupted(c):
    """A finished upload stays recorded, with its unread files, if the check after it is cut off."""
    c.start()
    c.backup()
    locked = c.source / "Trips/locked.txt"
    locked.write_text("secret")
    locked.chmod(0)
    terminal = c.begin("backup", *c.secrets())
    terminal.expect("downloading a 1 GB sample")
    os.write(terminal.fd, b"\x03")
    terminal.finish()
    assert terminal.status == 130 and len(c.state()["snapshots"]) == 3
    c.run("list", *c.secrets(), has="INCOMPLETE, 1 unread", lacks="no record of")
    c.run("restore", *c.secrets(), NEWEST, status=1, has="missing some files")
    locked.chmod(0o600)
    c.backup(has="Backup 3 ", lacks=("no record of", "INCOMPLETE"))


def old_records(c):
    c.start()
    c.backup()
    old = (c.home / ".boxbackup/state.json").read_bytes()
    c.backup()
    (c.home / ".boxbackup/state.json").write_bytes(old)
    c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Trips"), ("own disk: ", c.spare.name),
          has=("no record of", "RESTORE COMPLETE"))
    c.backup(("to stop: ", ""), status=1, has="Nothing was changed")
    c.backup(("to stop: ", "MINE"), has="Backup 3 ")
    c.backup(has="Backup 4 ", lacks="no record of")


def interrupted(c):
    c.start()
    c.backup()
    random_file(c.source / "large.bin", 400_000_000)
    for way in ("killed", "network", "control-c"):
        enough = c.stored() + 40_000_000
        terminal = c.begin("backup", *c.secrets())
        terminal.expect("Backing up.")
        end = time.time() + 40
        while c.stored() < enough and time.time() < end:
            terminal.read(.02)
        if way == "killed":
            os.kill(terminal.pid, signal.SIGKILL)
            subprocess.run(["pkill", "-KILL", "-f", "backup --json.*" + c.source.name])
        elif way == "network":
            c.server.down()
            time.sleep(2)
            c.server.up()
        else:
            os.write(terminal.fd, b"\x03")
        seen = terminal.finish()
        if way == "control-c":
            assert terminal.status == 130 and "interrupted" in seen, seen[-2000:]
        else:
            assert terminal.status != 0 or "BACKUP COMPLETE" in seen, seen[-2000:]
        c.run("list", *c.secrets(), has="Backup 1 ")
        # Make sure there is something left to upload for the next way of interrupting.
        random_file(c.source / "large.bin", 400_000_000)
    seen = c.backup(has="BACKUP COMPLETE")
    c.run("check", *c.secrets(), has="FULL CHECK COMPLETE")
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    same(c.source, c.restored(seen))


def interrupted_check(c):
    c.start()
    c.backup()
    terminal = c.begin("check", *c.secrets())
    terminal.expect("Part 2 of 3")
    os.write(terminal.fd, b"\x03")
    terminal.finish()
    assert terminal.status == 130
    c.run("check", *c.secrets(), has=("Continuing at part 2", "FULL CHECK COMPLETE"), lacks="Part 1 of 3")
    # The connection drops after the last part. Nothing is downloaded a second time.
    terminal = c.begin("check", *c.secrets())
    terminal.expect("Part 3 of 3")
    terminal.expect("no errors were found")
    c.server.down()
    terminal.finish()
    c.server.up()
    assert terminal.status == 1, terminal.seen[-2000:]
    c.run("check", *c.secrets(), has=("Every part was already checked", "FULL CHECK COMPLETE"), lacks="Part 3 of 3")
    # Parts checked long ago don't count.
    path = c.home / ".boxbackup/check.json"
    ids = sorted(item["id"] for item in c.state()["snapshots"])
    path.write_text(json.dumps(dict(repository=c.state()["repository"], ids=ids, parts=3, started="2020-01-01", next=4)))
    c.run("check", *c.secrets(), has=("Part 1 of 3", "FULL CHECK COMPLETE"))


def unread(c):
    c.start()
    locked = c.source / "Trips/locked.txt"
    locked.write_text("secret")
    locked.chmod(0)
    c.backup(status=3, has=("INCOMPLETE", "Trips/locked.txt", "Backup 1 "))
    c.run("list", *c.secrets(), has="INCOMPLETE, 1 unread")
    locked.chmod(0o600)
    c.backup(has=("BACKUP COMPLETE", "Backup 2 "), lacks="no record of")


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
    c.backup(status=1, has=("gone from Hetzner", gone[:8], "Stopped before changing anything"))
    c.run("list", *c.secrets(), has=("gone from Hetzner", "Backup 1 "))
    c.run("check", *c.secrets(), status=1, has="backups are missing")
    seen = c.run("restore", *c.secrets(), NEWEST, ("for everything: ", "/Trips"), ("own disk: ", c.spare.name),
                 has=("gone from Hetzner", "RESTORE COMPLETE"))
    same(c.source / "Trips", c.restored(seen) / "Trips")


def damaged(c):
    c.start()
    c.backup()
    folder = c.store / b.FOLDER
    snapshot = c.store / ".zfs/snapshot/2026-12-24T03-00-00"
    shutil.copytree(folder, snapshot / b.FOLDER)
    for path in [snapshot] + list(snapshot.rglob("*")):
        path.chmod(0o500 if path.is_dir() else 0o400)
    random_file(c.source / "later.bin", 6_000_000)
    c.backup(has="Backup 2 ")
    # Stored data is altered.
    pack = max((p for p in folder.rglob("*") if p.is_file()), key=lambda p: p.stat().st_size)
    pack.chmod(0o600)
    data = bytearray(pack.read_bytes())
    data[len(data) // 2] ^= 1
    pack.write_bytes(data)
    c.settle()
    began = time.time()
    c.run("check", *c.secrets(), status=1, has=("DAMAGED: ", "Data stored at Hetzner is damaged"))
    assert time.time() - began < 60, "Damage was reported too slowly"
    c.backup(status=1, has="Data stored at Hetzner is damaged")
    # Everything that isn't damaged can still be restored.
    terminal = c.begin("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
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
    c.run("check", *c.secrets(), status=1, has="This part failed")
    # Everything is deleted. Only Hetzner's own snapshot is left.
    shutil.rmtree(folder / "backup")
    c.settle()
    c.run("restore", *c.secrets(), status=1, has="Found no backup")
    main = Server(c.work, MAIN, c.pw["Main"], c.store.parent)
    c.others.append(main)
    c.servers[MAIN] = (main.port, main.pin)
    before = sorted(str(p) for p in c.store.rglob("*"))
    steps = (("u123456: ", MAIN), ("mac-drive: ", ""), *c.secrets("Main"), ("the problem: ", "1"), NEWEST, ALL,
             ("own disk: ", c.spare.name))
    seen = c.run("rescue", *steps, has=("2026-12-24T03-00-00", "RESTORE COMPLETE"))
    # That snapshot was taken before this file existed.
    (c.source / "later.bin").unlink()
    same(c.source, c.restored(seen))
    c.forget_mac()
    c.run("rescue", *steps, has="RESTORE COMPLETE", lacks="an older or different one")
    # Later this Mac has a newer backup elsewhere. The old box can still be opened.
    records = c.home / ".boxbackup/state.json"
    records.write_text(json.dumps(dict(
        format=1, login="u7-sub1", source=str(c.source), uuid="other", repository="a" * 64, checked=None,
        snapshots=[dict(id="b" * 64, time="", kind="drive")])))
    records.chmod(0o600)
    c.run("rescue", *steps, has=("an older or different one", "RESTORE COMPLETE"))
    assert before == sorted(str(p) for p in c.store.rglob("*")), "rescue changed something"


def wrong_answers(c):
    first = (("sub1: ", LOGIN), ("back up: ", c.source.name), ("continue: ", "NEW"))
    c.run("start", ("sub1: ", "u123456"), status=1, has="Expected the sub-account username")
    c.run("start", first[0], ("back up: ", "No Such Drive"), status=1, has="No drive named")
    c.run("start", *first[:2], ("continue: ", "no"), status=1, has="Nothing was changed")
    # Another server answers in place of Hetzner. No password may be asked for.
    right = c.servers[LOGIN]
    c.servers[LOGIN] = (right[0], b.PIN)
    c.run("start", *first, status=1, has="DANGER", lacks="password:")
    c.servers[LOGIN] = (1, right[1])
    c.run("start", *first, status=1, has="did not answer", lacks="password:")
    c.servers[LOGIN] = right
    c.run("start", *first, *c.secrets(Access=b.new_password("Access")), status=1, has="refused the login")


def typed_from_paper(c):
    good = dict(c.pw)
    first = (("sub1: ", LOGIN), ("back up: ", c.source.name), ("continue: ", "NEW"))
    # Typed from paper: capitals, no hyphens, o for 0 and l for 1. One wrong character is caught.
    typed = good["Crypt"].upper().replace("-", "").replace("0", "O").replace("CRYPT1", "crypt1").replace("1", "l")
    wrong = good["Salt"][:-1] + ("0" if good["Salt"][-1] != "0" else "2")
    c.run("start", *first, ("Access password: ", good["Access"]), ("Crypt password: ", good["Salt"]),
          ("Crypt password: ", good["Crypt"][:-1]), ("Crypt password: ", "correct horse battery staple long"),
          ("Crypt password: ", typed), ("Salt password: ", wrong), ("Salt password: ", good["Salt"]),
          ("Restic password: ", good["Restic"]),
          has=("That is the Salt password", "but needs 56", "must be one made by boxbackup", "typing mistake in the Salt",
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
    path = c.home / ".boxbackup/state.json"
    good = c.state()
    broken = [dict(good, **change) for change in (dict(checked="soon"), dict(login="u1"), dict(source="/tmp/x"),
              dict(repository="x"), dict(snapshots=good["snapshots"] * 2), dict(snapshots=[{}]))]
    for text in ["", "{", '{"format": 1}', "[]", "null", "\u00e9"] + [json.dumps(state) for state in broken]:
        path.write_text(text)
        c.run("backup", status=1, has=("records in", "Your backup is not affected"))
    path.rename(path.with_name("damaged.json"))
    c.run("reconnect", ("sub1: ", LOGIN), ("from now on: ", c.source.name), *c.secrets(), ("to stop: ", "MATCHES"),
          has="RECONNECTED")
    (c.home / ".boxbackup/check.json").write_text("{")
    c.run("check", *c.secrets(), has=("Part 1 of 3", "FULL CHECK COMPLETE"))


def guide_commands(c):
    """Run the commands printed in the guide, changing only names, places and the server."""
    pages = Path(__file__).resolve().parents[1]
    c.start()
    c.backup()
    seen = c.run("restore", *c.secrets(), NEWEST, ALL, ("own disk: ", c.spare.name))
    compare = [body for _, body in docs.blocks((pages / "README.md").read_text()) if body.startswith("diff")][-1]
    for old, new in (("/Volumes/NAME", c.source), ("/Volumes/Second Copy/Restored-ab12cd34", c.restored(seen))):
        assert old in compare
        compare = compare.replace(old, str(new))

    def differences():
        return subprocess.run(["zsh", "-fc", compare], capture_output=True, text=True, env=dict(os.environ, LC_ALL="C"))
    done = differences()
    assert (done.returncode, done.stdout, done.stderr) == (0, "", ""), done
    changed = c.restored(seen) / "Trips/Day One.txt"
    changed.write_text("other")
    assert "differ" in differences().stdout
    changed.unlink()
    assert "Only in" in differences().stdout

    recovery = (pages / "RECOVERY.md").read_text()
    manual = [body for language, body in docs.blocks(recovery) if language == "zsh"]
    assert len(manual) == 4
    chosen_id = c.state()["snapshots"][-1]["id"][:8]
    c.forget_mac()
    zsh = Terminal([shutil.which("zsh"), "-f", "-i"], c.env())
    answers = [[("username: ", LOGIN)], [(f"{n} password: ", c.pw[n]) for n in ("Access", "Crypt", "Salt")],
               [("password for repository: ", c.pw["Restic"])], [("Backup ID: ", chosen_id), ("password for repository: ", c.pw["Restic"])]]
    results = (c.server.pin, "", chosen_id, "Summary: Restored")
    for body, replies, result in zip(manual, answers, results):
        for old, new in (("/Library/BoxBackup/tools", TOOLS), ("$LOGIN.your-storagebox.de", "127.0.0.1"),
                         ("-p 23", f"-p {c.server.port}"), ("PORT=23", f"PORT={c.server.port}"),
                         ("/Volumes/SOURCE", c.source), ("/Volumes/TARGET", c.spare)):
            body = body.replace(old, str(new))
        time.sleep(.5)
        # Terminal sends pasted text like this.
        os.write(zsh.fd, b"\x1b[200~" + body.rstrip().encode() + b"\x1b[201~\n")
        for prompt, reply in replies:
            zsh.answer(prompt, reply)
        zsh.expect(result)
    time.sleep(.5)
    os.write(zsh.fd, b"exit\n")
    zsh.finish()
    manual, = [p for p in c.spare.glob("Restored-*") if p != c.restored(seen)]
    same(c.source, manual)


def setup_interrupted(c):
    first = (("sub1: ", LOGIN), ("back up: ", c.source.name), ("continue: ", "NEW"))
    terminal = c.begin("start", *first, *c.secrets())
    terminal.expect("Restoring to")
    os.kill(terminal.pid, signal.SIGKILL)
    terminal.finish()
    c.run("backup", status=1, has="Finish it with: boxbackup start")
    c.run("start", ("continue: ", "NEW"), *c.secrets(), has="SETUP COMPLETE")
    c.backup()
    # Setup is cut off after restic stored its key but before its settings.
    second = c.store / "second"
    c.forget_mac()
    c.server.down()
    c.server = Server(c.work, LOGIN, c.pw["Access"], second)
    c.servers[LOGIN] = (c.server.port, c.server.pin)
    terminal = c.begin("start", *first, *c.secrets())
    terminal.expect("Restoring to")
    os.kill(terminal.pid, signal.SIGKILL)
    terminal.finish()
    records = c.home / ".boxbackup/state.json"
    records.write_text(json.dumps(dict(c.state(), repository=None)))
    files = sorted((p for p in (second / "backup").rglob("*") if p.is_file()), key=lambda p: p.stat().st_mtime)
    for path in files[1:]:
        path.unlink()
    c.settle()
    c.run("start", ("continue: ", "NEW"), *c.secrets(), has="SETUP COMPLETE")
    aside, = second.glob(".unfinished-*")
    assert [p.name for p in aside.rglob("*") if p.is_file()] == [files[0].name], "the unfinished backup was not kept"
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
    c.run("backup", ("to stop: ", ""), status=1, has="Nothing was changed")
    c.run("backup", ("to stop: ", "REPLACED"), *c.secrets(), has="Backup 2 ")
    c.backup(has="Backup 3 ", lacks="not the drive")


class FakeVolumes:
    def __init__(self, base):
        self.base = base / "Volumes"
        self.base.mkdir()

    def make(self, name):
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

    def make(self, name):
        password = b.new_password("Drive")
        subprocess.run(["diskutil", "apfs", "addVolume", self.container, "APFS", name, "-stdinpassphrase"],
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
SCENARIOS = (interrupted, setup_interrupted, inventory_recovery, second_mac, sample_interrupted, routine, new_mac,
             wrong_passwords, attacked, finding, damaged, old_records, restore_choices,
             lost_mac, drive_replaced, unread, interrupted_check, typed_from_paper, wrong_answers,
             damaged_records, protected, guide_commands)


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
