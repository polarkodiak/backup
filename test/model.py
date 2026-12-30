"""A lie detector. A made-up person, attacker and faulty Mac use rrbackup in random order. After every command, an
independent check compares what rrbackup said with what really happened.

The program is the real one. Only what it starts is simulated: restic, rclone and the Mac's own tools. That makes
thousands of commands possible in a minute, in combinations that nobody would think of writing down.
scenarios.py runs the real tools."""
import collections
import contextlib
import copy
import datetime
import fnmatch
import io
import itertools
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import Drives, b

HETZNER, HOSTBRR = b.PROVIDERS["hetzner"], b.PROVIDERS["hostbrr"]
ZONES = ("UTC", "America/Denver", "Europe/Berlin", "Asia/Kolkata", "Pacific/Auckland")
# Names that are easily mistaken for each other, or that mean something to a program.
ODD = ("a[1].txt", "a1.txt", "b*.txt", "bb.txt", "c?.txt", "d\\e.txt", "de.txt", "f\\x20", "f ", "f", "new\nline", "new?line",
       "new\\x0aline", "h\u202fi", "h i", "h\u00a0i", "e\u0301.txt", "$HOME", "{x,y}.txt", "**", "-r", "!z", "z", "~", "#q",
       "A.TXT", "a.txt", "\u202egnp.exe", "tab\there", "tab?here", "\U0001f468\u200d\U0001f469", " lead", "lead")


# What rrbackup promises. The tests count how often each one was really checked.
PROMISE = ("BACKUP COMPLETE|INCOMPLETE\\.|RESTORE COMPLETE|MAY BE MISSING|FULL CHECK COMPLETE|SETUP COMPLETE|INVENTORY SAVED|RECONNECTED|"
           "SAME\\.|DIFFERENT\\.|OFFLINE COPY VERIFIED|Every backup in the inventory is there|continues the backup|You chose|"
           "DATA CHECKED\\.|DATA CHECKED IN SEVERAL RUNS|CHECK FINISHED IN SEVERAL RUNS|COPIES KEPT ON THIS MAC|NO SSH KEYS|WARNING|STOP|"
           "SELECTED FILES RESTORED|BUT BACKUPS ARE MISSING OR CHANGED|BUT OLDER BACKUPS ARE MISSING OR CHANGED|The newest in it")
PROMISES = collections.Counter()


class Lie(AssertionError):
    pass


class Interrupted(KeyboardInterrupt):
    pass


def truth(condition, message):
    if not condition:
        raise Lie(message)


def tree(path, managed=True):
    """Everything in a folder with its contents. Folders that macOS manages at the top of a drive don't count."""
    found = {}
    for folder, folders, files in os.walk(path):
        place = Path(folder)
        if managed and place == Path(path):
            folders[:] = [name for name in folders if name not in b.SKIPPED or (place / name).is_symlink()]
        for name in folders + files:
            item = place / name
            found[str(item.relative_to(path))] = ("link", os.readlink(item)) if item.is_symlink() else \
                ("dir", "") if item.is_dir() else ("fifo", "") if item.is_fifo() else ("file", item.read_bytes().decode("latin-1"), item.stat().st_mtime_ns)
    return found


def alike(one, two):
    """The same names and contents, and the same dates to within two seconds, which is what a comparison promises."""
    return set(one) == set(two) and all(one[name][:2] == two[name][:2] and abs((*one[name], 0)[2] - (*two[name], 0)[2]) <= 2 * 10 ** 9 for name in one)


def date(moment):
    """How restic writes a date: in the Mac's time zone, to the nanosecond."""
    text = datetime.datetime.fromtimestamp(moment // 10 ** 9, datetime.timezone.utc).astimezone().isoformat()
    return f"{text[:19]}.{moment % 10 ** 9:09}".rstrip("0").rstrip(".") + text[19:]


class Online:
    """What the provider stores, and everything that ever happened there."""

    def __init__(self):
        self.repository, self.rows, self.damaged, self.empty = os.urandom(32).hex(), {}, set(), True
        self.packs, self.ssh, self.names, self.starts = [], {}, ["x/0", "x/1", "x/2"], b"RCLONE\0\0" * 3
        self.ever = []  # Every backup of the drive, in the order in which they were really made.
        self.broken = {}  # Backups and notes whose entry is damaged. Nobody can read them.
        self.missing = False  # Whether some of the data about the backups is gone. restic may still have it in its cache.
        self.lost = set()  # Contents of files that are gone. Every other file can still be restored.

    def add(self, row, files):
        sid = os.urandom(32).hex()
        self.rows[sid] = dict(row, id=sid, files=files)
        if "drive" in row["tags"]:
            self.ever.append(sid)
        return sid

    def drives(self):
        return [sid for sid in self.ever if sid in self.rows]

    def newest(self):
        """The one with the latest date. That is another one than the last one made, if someone took that away and put it back later."""
        return b.numbered(self.rows)[len(self.drives())]["id"]

    def lacks(self, sid, wanted=None):
        """Whether anything is gone that this backup needs, or only this part of it."""
        root = self.rows[sid]["paths"][0] + "/"
        return any(kind == "file" and body in self.lost and (not wanted or (path[len(root):] + "/").startswith(wanted + "/"))
                   for path, (kind, body, *_) in self.rows[sid]["files"].items())

    def notes(self, sid):
        return [other for other, row in self.rows.items() if "of-" + sid in row["tags"]]

    def there(self):
        """Every backup with its note."""
        return {sid: self.note(sid) for sid, row in self.rows.items() if "status" not in row["tags"]}

    def note(self, sid):
        found = self.notes(sid)
        if len(found) != 1:
            return None, None
        return found[0], int(next(tag for tag in self.rows[found[0]]["tags"] if tag.startswith("unread-"))[7:])


class Mac:
    def __init__(self, base, name):
        self.root = base / name / ".rrbackup"
        self.root.mkdir(parents=True, mode=0o700)
        self.name, self.values, self.inventories, self.forgot = name, [], [], False
        self.newest = None  # The newest value on paper, while older records are on this Mac. Until the next value, both can be right.

    def state(self):
        try:
            return json.loads((self.root / "state.json").read_text())
        except (OSError, ValueError):
            return None

    def known(self):
        return {item["id"]: (item.get("status_id"), item.get("unread")) for item in (self.state() or {}).get("snapshots", ())}

    def facts(self, repository, folder=None):
        """Everything that any record on this Mac says about this backup, also those that were set aside, and the inventories in a folder."""
        found = set()
        for path in [*self.root.glob("*.json"), *self.root.parent.glob("rrbackup-old-*/*.json"), *(folder.glob("Inventory-*") if folder else ())]:
            state = json.loads(path.read_bytes())
            if isinstance(state, dict) and state.get("repository") == repository:
                found |= {(item["id"], item.get("status_id"), item.get("unread")) for item in state.get("snapshots", ())}
        return {fact for fact in found if fact[1] or not any(sid == fact[0] and note for sid, note, _ in found)}


class World:
    def __init__(self, seed, base):
        self.random, self.log, self.base = random.Random(seed), [], Path(base).resolve()
        self.volumes = self.base / "Volumes"
        self.provider = self.random.choice((HETZNER, HOSTBRR))
        self.login = "u123456-sub1" if self.provider is HETZNER else "abcd1234"
        self.pw = {name: b.new_password(name) for name in b.NAMES}
        self.online = Online()
        self.clock = datetime.datetime(2026, 12, 25, 12, tzinfo=datetime.timezone.utc)
        self.drives, self.unreadable = Drives(), set()
        for name in ("Photos", "Spare", "Records"):
            self.drive(name)
        self.source, self.spare = self.volumes / "Photos", self.volumes / "Spare"
        self.fill()
        self.macs = [Mac(self.base, "mac0")]
        self.paper = {}  # The line the person wrote down for each backup.
        self.steps, self.stop_at, self.answers = 0, None, {}
        self.offered, self.tampered, self.failing, self.careful, self.declined = None, False, False, True, False
        self.snapshots = {}  # What Hetzner's own read-only snapshots hold.
        self.vanished, self.meddled = set(), False  # What was deleted during this run, and whether anything on the drive changed.
        self.meanwhile, self.asked = {}, {}  # What happens right after a program, or while the person reads a question.
        self.read, self.whole = set(), set()  # The parts that this command has downloaded. The folders with a finished restore of everything.
        self.questions, self.slip = [], None  # Every question of this command. The number of the one that gets a wrong answer, and that answer.

    def drive(self, name, device=None):
        (self.volumes / name).mkdir(parents=True)
        self.drives.add(name, os.urandom(8).hex(), device)

    def swap(self, name):
        """Another drive with the same name takes the place of this one."""
        self.drives.known[name].uuid = os.urandom(8).hex()

    def uuid(self, name):
        return self.drives.known[name].uuid

    def fill(self):
        (self.source / "Trips").mkdir(exist_ok=True)
        (self.source / "Trips/one.txt").write_text("one")
        (self.source / "two.txt").write_text("two")
        (self.source / ".Trashes").mkdir(exist_ok=True)
        (self.source / ".Trashes/old").write_text("deleted")

    # The programs that rrbackup starts ------------------------------------------------

    def step(self):
        """Every point at which a run can be cut off."""
        self.steps += 1
        if self.steps == self.stop_at and not self.failing:
            raise Interrupted

    def fails(self):
        """Whether the connection drops just now, so that the program that was started ends with an error."""
        return self.failing and self.stop_at and abs(self.steps - self.stop_at) < 2

    def run(self, command, env=None, data=b"", input=None, check=False, capture_output=False):
        self.step()
        status, out, error = (1, b"", b"connection lost") if self.fails() else self.program(command, env)
        self.step()
        if check and status:
            raise subprocess.CalledProcessError(status, command, out, error)
        return SimpleNamespace(stdout=out, stderr=error, returncode=status)

    def popen(self, command, env=None, **options):
        self.step()
        status, out, error = (1, b"", b"connection lost") if self.fails() else self.program(command, env)
        self.step()
        return SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(out), stderr=io.BytesIO(error),
                               wait=lambda: status, kill=lambda: None)

    def program(self, command, env):
        for name, password in self.pw.items():
            for form in (password, password.lower(), password.replace("-", "")):
                truth(not any(form in str(part) for part in [*command, *(env or {}).values()]), f"The {name} password is visible in {command[0]}")
        online, place = self.online, env.get("RCLONE_CONFIG_SECRET_REMOTE", "")
        for name, kept in self.snapshots.items():
            if f"{b.BOX_SNAPSHOTS}/{name}/{b.FOLDER}/" in place:
                self.online = kept
        try:
            if Path(command[0]).name == "restic" and self.online.missing and "version" not in command \
                    and not env["RESTIC_CACHE_DIR"].endswith("Library/Caches/rrbackup"):
                return 1, b"", b"does not exist"
            result = self.start(command)
        finally:
            self.online = online
        for word in [word for word in self.meanwhile if word in command]:
            self.meanwhile.pop(word)()
        return result

    def start(self, command):
        name, args = Path(command[0]).name, list(command[1:])
        if name == "ssh-keyscan":
            return 0, b"", b""
        if name == "rclone":
            return self.rclone(args)
        assert name == "restic", command
        if args == ["version"]:
            return 0, b"restic 0.20.0 compiled with go\n", b""
        while args[0].startswith("-"):
            args = args[2:]
        return self.restic(*args)

    def rclone(self, args):
        if args[0] == "version":
            return 0, b"rclone v1.76.1\n", b""
        if args[0] == "obscure":
            return 0, b"hidden\n", b""
        if args[0] == "cat":
            return 0, self.online.starts, b""
        if args[0] == "moveto":
            folder, _, name = args[2][len("storage:"):].partition(".ssh/")
            self.online.ssh[folder].remove(name)
            return 0, b"", b""
        assert args[0] == "lsjson", args
        place, ssh = args[1], self.online.ssh
        if place.endswith(".ssh"):
            found = ssh.get(place[len("storage:"):-len(".ssh")])
            if found is None or found == "unreadable":
                return 1 if found else 3, b"", b"no"
            return 0, json.dumps([dict(Name=name, Path=name, IsDir=False) for name in found]).encode(), b""
        if place.endswith(b.BOX_SNAPSHOTS):
            return (0, json.dumps([dict(Name=name, Path=name, IsDir=True) for name in self.snapshots]).encode(), b"") if self.snapshots else (3, b"", b"no")
        if "-R" in args:
            return 0, json.dumps([dict(Path=name, Name=name.split("/")[-1], IsDir=False) for name in self.online.names]).encode(), b""
        top = [dict(Name=".ssh", Path=".ssh", IsDir=True)] * ("" in ssh and place == "storage:")
        if self.online.empty and not (top or place == "storage:"):
            return 3, b"", b"not found"
        folders = ["backup", b.FOLDER][:1 + ssh.get("main", 0)] + [name[:-1] for name in ssh if name.endswith("/") and name[:-1] != b.FOLDER]
        inside = [] if self.online.empty else [dict(Name=name, Path=name, IsDir=True) for name in folders]
        return 0, json.dumps(top + inside).encode(), b""

    def restic(self, command, *args):
        args, online = list(args), self.online
        if command == "init":
            online.empty = False
            return 0, b"", b""
        if online.empty:
            return 10, b"", b"no repository"
        if command == "cat":
            return 0, json.dumps(dict(id=online.repository)).encode(), b""
        named = [arg for arg in args if re.fullmatch("[0-9a-f]{64}", arg)]
        truth(command != "backup" or not online.broken, "restic would try to read the damaged entry for 15 minutes")
        met = [sid for sid in online.broken if sid in named or not named]
        if met and command in ("snapshots", "find", "check"):
            broken = met[0]
            return 1, b"", f"rclone: ERROR : snapshots/{broken}: Didn't finish: failed to authenticate decrypted block - bad password?\n".encode() * 3
        if command == "snapshots":
            rows = [{key: value for key, value in row.items() if key not in ("files", "dates")} for sid, row in online.rows.items() if not named or sid in named]
            return 0, json.dumps(rows).encode(), b""
        if command == "list":
            truth(args[0] != "packs" or "--no-cache" in args, "restic would delete this Mac's copies of what is gone online")
            return 0, "\n".join(online.packs if args[0] == "packs" else [*online.rows, *online.broken]).encode(), b""
        if command == "check":
            part = re.findall(r"^--read-data-subset=(\d+)/", "\n".join(args), re.M)
            self.read |= set(map(int, part))
            used = any(online.lacks(sid) for sid in online.rows)
            return (1, b"", b"damaged") if online.damaged or used else (0, b"", b"")
        if command == "backup":
            return self.store(args)
        if command == "find":
            return self.search(args[args.index("--") + 1:])
        if command == "ls":
            return self.listing([arg for arg in args if not arg.startswith("--")], "--recursive" in args, "--long" in args)
        assert command == "restore", command
        return self.bring_back(args)

    def store(self, args):
        options = {name: [args[i + 1] for i, arg in enumerate(args) if arg == name] for name in ("--tag", "--exclude", "--host", "--time")}
        source, files, errors, dates = Path(args[-1]), {}, b"", {}
        if source.is_file():
            files = {str(source): ("file", source.read_bytes().decode("latin-1"), source.stat().st_mtime_ns)}
        else:
            for name, item in tree(source, managed=False).items():
                path = str(source / name)
                if any(path == skipped or path.startswith(skipped + "/") for skipped in options["--exclude"]):
                    continue
                if name in self.unreadable:
                    errors += json.dumps(dict(message_type="error", during="archival", item=path,
                                              error=dict(message="denied"))).encode() + b"\n"
                    continue
                files[path] = item
        for path in files:
            info = os.lstat(path)
            dates[path] = info.st_mtime_ns, info.st_ctime_ns
        self.clock += datetime.timedelta(seconds=1)
        count = sum(kind != "dir" for kind, *_ in files.values())
        summary = dict(total_files_processed=count, total_bytes_processed=count, files_new=count, files_changed=0, data_added=1)
        # restic takes a date in the Mac's time zone, and stores each date together with its zone.
        when = datetime.datetime.fromisoformat(options["--time"][0]) if options["--time"] else self.clock
        sid = self.online.add(dict(time=when.astimezone().isoformat(timespec="microseconds"), hostname=options["--host"][0],
                                   paths=[str(source)], tags=options["--tag"], summary=summary, dates=dates), files)
        answer = dict(summary, message_type="summary", snapshot_id=sid)
        return 3 if errors else 0, json.dumps(answer).encode() + b"\n", errors

    def search(self, patterns):
        def translate(pattern):
            """restic escapes with a backslash. Python writes a literal character as [x]."""
            return re.sub(r"\\(.)", lambda m: f"[{m[1]}]" if m[1] in "*?[" else m[1], pattern).lower()
        groups = []
        for sid, row in self.online.rows.items():
            found = [dict(path=path) for path in row["files"]
                     if any(fnmatch.fnmatchcase(path.rsplit("/", 1)[1].lower(), translate(p)) for p in patterns)]
            if found:
                groups.append(dict(snapshot=sid, matches=found))
        return 0, json.dumps(groups).encode(), b""

    def listing(self, args, all_below=False, long=False):
        sid, places = args[0], args[1:]
        lines = [f"snapshot {sid[:8]} of [somewhere] at 2026-12-25 12:00:00 +0000 UTC by someone@rrbackup filtered by []:" if long else
                 json.dumps(dict(struct_type="snapshot", message_type="snapshot", id=sid))]
        for path, (kind, body, *_) in self.online.rows[sid]["files"].items():
            if not places or any(path == place or path.rsplit("/", 1)[0] == place or all_below and path.startswith(place + "/") for place in places):
                modified, changed = self.online.rows[sid]["dates"][path]
                if long:  # Without quotation marks, whatever is in the name. Only here restic says where a link leads.
                    lines.append(f"{dict(link='Lrwxr-xr-x', dir='drwxr-xr-x').get(kind, '-rw-r--r--')}   501    20 {len(body) if kind == 'file' else 0:6} "
                                 f"2026-12-25 12:00:00 {path}" + f" -> {body[:-1] if body.endswith(chr(10)) else body}" * (kind == "link"))
                    continue
                item = dict(struct_type="node", message_type="node", path=path, name=path.rsplit("/", 1)[1], type={"link": "symlink"}.get(kind, kind),
                            mtime=date(modified), atime=date(modified), ctime=date(changed))
                lines.append(json.dumps(dict(item, size=len(body)) if kind == "file" else item))
        return 0, "\n".join(lines).encode(), b""

    def bring_back(self, args):
        sid, _, root = args[0].partition(":")
        target = Path(args[args.index("--target") + 1])
        wanted = args[args.index("--include") + 1] if "--include" in args else None
        exact = re.sub(r"\\(.)", r"\1", wanted) if wanted else ""
        files = {path[len(root):]: item for path, item in self.online.rows[sid]["files"].items() if path.startswith(root + "/")}
        truth({"--json", "--verbose=2", "--verify"} <= set(args) and args[args.index("--overwrite") + 1] == "never", "restic wouldn't say what it left out")
        failed, said, done = False, [], dict.fromkeys(("files_restored", "files_skipped", "bytes_restored", "bytes_skipped"), 0)
        for path, (kind, body, *when) in sorted(files.items()):
            if wanted and path != exact and not path.startswith(exact + "/"):
                continue
            if kind == "file" and body in self.online.lost:
                failed = True
                continue
            place = target / path[1:]
            place.parent.mkdir(parents=True, exist_ok=True)
            # restic leaves alone what is there already. It says so, and goes on.
            there, length = kind != "dir" and os.path.lexists(place), len(body) if kind == "file" else 0
            said.append(dict(message_type="verbose_status", action="unchanged" if there else "restored", item=path, size=length))
            done["files_skipped" if there else "files_restored"] += 1
            done["bytes_skipped" if there else "bytes_restored"] += length
            if there:
                continue
            if kind == "dir":
                place.mkdir(exist_ok=True)
            elif kind == "link":
                place.symlink_to(body)
            else:
                place.write_bytes(b"garbage" if self.online.damaged else body.encode("latin-1"))
                os.utime(place, ns=(when[0], when[0]))
            self.step()
        said.insert(1, dict(message_type="status", seconds_elapsed=1, percent_done=.5, total_files=9, files_restored=3, total_bytes=9, bytes_restored=4))
        said.append(dict({key: value for key, value in done.items() if value}, message_type="summary", total_files=len(said) - 1))
        output = "\n".join(map(json.dumps, said)).encode()
        failure = json.dumps(dict(message_type="error", error=dict(message="damaged"), during="restore", item="/x")).encode()
        return (1, output, failure) if self.online.damaged or failed else (0, output, b"")

    # The person ----------------------------------------------------------------------

    def answer(self, prompt):
        self.log.append("  ? " + prompt)
        self.questions.append(prompt)
        if self.slip and self.slip[0] == len(self.questions) - 1:
            return self.slip[1]
        for word in [word for word in self.asked if word in prompt]:
            self.asked.pop(word)()
        if not self.careful and re.search("press Return to stop: $|^Type NEW to", prompt) and self.random.random() < .1:
            self.declined = True
            self.log.append("  > (no)")
            return self.random.choice(("", "no", "n", "yes", "y"))
        for part, reply in self.answers.items():
            if part in prompt:
                if part == "the newest: " and not reply:
                    self.offered = True
                self.log.append("  > " + str(reply))
                return reply
        raise Lie("rrbackup asked something unexpected: " + prompt)

    def command(self, mac, text, stop_at=None, **answers):
        """Run one command on one Mac. Returns its output, its status and whether it was cut off."""
        first = {"or HostBrr? ": self.provider.name, "like u123456-sub1: ": self.login, "like abcd1234: ": self.login,
                 "back up: ": "Photos", "from now on: ": "Photos", "to continue: ": "NEW", "the newest: ": "",
                 "for everything: ": "", "own disk: ": "Spare", "for mac-drive: ": "", "before the problem: ": "1", "you saved: ": "", "such as Records: ": "Records"}
        names = {"value": "you saved: ", "just_saved": "you just saved: ", "with_it": "saved with it: ", "mine": "if you made them",
                 "number": "number you want: ", "path": "for everything: ", "newest": "the newest: ", "file": "inventory file: ",
                 "matches": "MATCHES", "right": "Type RIGHT", "replaced": "REPLACED", "one": "the originals: ", "two": "the copy: ", "adopt": "ADOPT",
                 "pattern": "as in *.jpg: ", "where": "or HostBrr? ", "new": "to continue: ", "target": "own disk: ",
                 "records": "such as Records: ", "main": "like u123456: ", "folder": "for mac-drive: ", "snapshot": "before the problem: ",
                 "other": "Type OTHER", "disable": "Type DISABLE", "anyway": "Type ANYWAY"}
        if "drive" in answers:
            first.update({"back up: ": answers["drive"], "from now on: ": answers.pop("drive")})
        if "login" in answers:
            first.update({"like u123456-sub1: ": answers["login"], "like abcd1234: ": answers.pop("login")})
        self.answers = dict(first, **{names[key]: value for key, value in answers.items()})
        self.steps, self.stop_at, self.offered, self.declined = 0, stop_at, False, False
        self.read, self.questions = set(), []
        self.failing = bool(stop_at) and self.random.random() < .4
        what = "connection lost" if self.failing else "cut off"
        self.log.append(f"{mac.name}: rrbackup {text}" + (f"  ({what} at step {stop_at})" if stop_at else ""))
        seen, cut = io.StringIO(), False
        write = b.__dict__["write_private"]

        def guarded(path, data):
            self.step()
            write(path, data)
            self.step()
        moments = SimpleNamespace(**{name: getattr(datetime, name) for name in ("timedelta", "timezone", "date")},
                                  datetime=type("Clock", (datetime.datetime,), dict(now=staticmethod(
                                      lambda zone=None: self.clock.astimezone(zone).replace(tzinfo=zone)))))
        fake = SimpleNamespace(run=self.run, Popen=self.popen, PIPE=-1, DEVNULL=-3, CalledProcessError=subprocess.CalledProcessError)
        status = 0
        with patch.object(b, "ROOT", mac.root), patch.object(b, "subprocess", fake), patch.object(b, "write_private", guarded), \
             patch.object(b, "datetime", moments), \
             patch.object(b, "input", self.answer, create=True), patch.object(sys, "argv", ["rrbackup", *text.split()]), \
             patch.object(b.getpass, "getpass", lambda prompt: self.pw[prompt.split()[0]]), \
             contextlib.redirect_stdout(seen), contextlib.redirect_stderr(seen):
            try:
                b.main()
            except SystemExit as error:
                status = error.code if isinstance(error.code, int) else 1
                if isinstance(error.code, str):
                    seen.write(error.code)
            cut = stop_at is not None and self.steps >= stop_at
        self.stop_at, output = None, seen.getvalue()
        self.log.append("  | " + output.strip().replace("\n", "\n  | "))
        value = re.findall(r"^Inventory SHA-256: ([0-9a-f]{64})$", output, re.M)
        if value:
            mac.values.append(value[-1])
            mac.newest = None
        truth("something unexpected happened" not in output, "The program failed by itself: " + output[-300:])
        return output, status, cut


@contextlib.contextmanager
def simulated(world):
    """The parts of macOS that rrbackup asks."""
    # rrbackup waits two seconds before it compares, because some drives store dates only that exactly. This one is exact.
    clock = SimpleNamespace(time=time.time, monotonic=time.monotonic, sleep=lambda seconds: None)
    nothing = dict.fromkeys(("check_tools", "check_builds", "stay_awake", "clear_clipboard", "require_mac"), lambda: None)
    with contextlib.ExitStack() as stack:
        for name, value in dict(nothing, VOLUMES=world.volumes, describe_volume=lambda path: world.drives.info(path), time=clock,
                                apfs_containers=lambda: world.drives.containers(), case_sensitive=lambda path: False,
                                verified_key=lambda scan, pin: "key", filevault_on=lambda: True,
                                PARTS=2).items():
            stack.enter_context(patch.object(b, name, value))
        stack.enter_context(patch.object(b.os.path, "ismount", lambda path: Path(path).parent == world.volumes and os.path.isdir(path)))
        yield


# What must be true ------------------------------------------------------------------

def differences(facts, there):
    """The backups that some record knows and that are gone, and those whose note is another one now."""
    return {sid for sid, _, _ in facts if sid not in there}, {sid for sid, *note in facts if sid in there and note[0] and there[sid] != tuple(note)}


def no_false_alarm(world, output, facts, online, there):
    """Someone who has seen warnings without a reason ignores the one that matters. So each has to be true as well."""
    paragraphs = re.split(r"(?=WARNING: |Other records know )", output)[1:]
    outlived = any(tag[3:] not in online.rows for row in online.rows.values() for tag in row["tags"] if tag.startswith("of-"))
    gone, changed = differences(facts, there)
    wrong = bool(online.broken or outlived or gone or changed)
    for text in paragraphs:
        ids = [sid for sid in re.findall(r"  ID ([0-9a-f]{8})", text.split("See 'Backups are missing'")[0])]
        first = text.splitlines()[0]
        true = [reason for words, reason in {
            "This login also accepts SSH keys": world.had_keys,
            "This login has a folder for SSH keys that can't be read": world.online.ssh.get("") == "unreadable" or world.was_cut,
            "an entry about a backup is damaged online": re.sub(".*read: |[.].*", "", first) in {sid[:8] for sid in online.broken},
            "these backups are on record but are missing": bool(ids) and set(ids) <= {sid[:8] for sid in gone},
            "gone, although the notes about them are still there": outlived,
            "The note about whether the backup of": bool(changed),
            "backups are missing or were changed": wrong,
            "Other records know backups that are gone": wrong,
            "this Mac's clock says": any(b.moment(row) >= world.clock for row in online.rows.values()),
            "much more changed than usual": True,  # invariants.py tries the limits.
            "the newest backup is not known to be complete": bool(online.drives()) and online.note(online.newest())[1] != 0,
            "holds only one part of a backup": first.startswith("WARNING: Part-"),
            "is from a restore that did not finish": first.startswith("WARNING: Unfinished-"),
            "in this folder lead out of it": any(kind == "link" and body.startswith(("/", "..")) for row in online.rows.values() for kind, body, *_ in row["files"].values()),
        }.items() if words in first]
        truth(true, f"The model doesn't know this warning: {first}")
        truth(true[0], f"A warning without a reason: {first}")


def judge(world, mac, text, output, before, facts, online, there, chosen=None, wanted=None, folder=None):
    """Compare what rrbackup said with what really happened. before is what this Mac's records said, facts is what any
    record at hand said, and there is what was online. Every command is held to the same facts. There are no exceptions."""
    command, now = text.split()[0], mac.known()
    truth(not re.search(r"(?<![\d,])0 (companion|backup)", output), "Something is said about nothing")
    no_false_alarm(world, output, facts, online, there)
    doubtful = any(differences(facts, there))
    if doubtful and command not in ("compare", "records", "keys", "start"):  # These don't look at the backups online.
        for promise in ("BACKUP COMPLETE", "FULL CHECK COMPLETE", "RESTORE COMPLETE"):
            truth(promise not in output, f"{promise}, although a record at hand knew something that is gone or changed")
        truth("WARNING" in output or "STOP" in output, f"{text} didn't mention that something in the records is gone or changed")
        truth(not world.offered, f"{text} offered the newest backup, although something in the records is gone or changed")
    truth(command != "backup" or all(online.rows.get(sid, row) == row for sid, row in world.stored.items()), "A backup changed an older one")
    # Whatever a Mac once knew stays in its records.
    lost = {sid for sid, note in before.items() if sid not in now or note[0] and now[sid] != note}
    truth(not lost, f"{text} erased what this Mac knew about {[sid[:8] for sid in lost]}")
    if online.ssh.get(""):
        truth("BACKUP COMPLETE" not in output and "SETUP COMPLETE" not in output, f"{text} works although someone has an SSH key")
        truth("Server identity verified" not in output or "WARNING" in output or "STOP" in output, f"{text} doesn't mention the SSH key")
    if "NO SSH KEYS" in output:
        truth(not any(online.ssh.values()), "NO SSH KEYS, but there is one")
    parts = set(range(1, b.PARTS + 1))
    for promise in ("FULL CHECK COMPLETE", "DATA CHECKED."):
        truth(promise not in output or world.read == parts and not online.damaged, f"{promise}, but only {sorted(world.read)} was read")
    truth("IN SEVERAL RUNS" not in output or world.read < parts, "Everything was read in this run, but rrbackup says otherwise")
    if "OFFLINE COPY VERIFIED" in output:
        name = output.split("Write this line in your record:\n")[1].split("  on ")[0].strip()
        copied = world.spare / name
        truth(copied.stat().st_ino in world.whole, f"{name} is called an offline copy, but it isn't from a finished restore of everything")
        truth(mac.state()["uuid"] == world.uuid("Photos"), "An offline copy of a drive that isn't the one in the records")
        truth(alike(tree(copied, managed=False), tree(world.source)), "OFFLINE COPY VERIFIED, but the copy differs")
    if "The newest in it: " in output:
        truth(output.split("The newest in it: ")[1].splitlines()[0][-8:] == online.newest()[:8], "The newest backup in the inventory is another one")
    if "BACKUP COMPLETE" in output:
        sid = online.ever[-1]
        real = {str(world.source / name): item for name, item in tree(world.source).items()}
        # What was deleted after it had been read may be in the backup too.
        truth({path: item for path, item in online.rows[sid]["files"].items() if path in real or path not in world.vanished} == real, "BACKUP COMPLETE, but the backup differs from the drive: "
              + str(set(online.rows[sid]["files"]) ^ set(real)))
        truth(online.note(sid)[1] == 0, "BACKUP COMPLETE, but no note says so")
        truth(now == {sid: online.note(sid) for sid, row in online.rows.items() if "status" not in row["tags"]},
              "BACKUP COMPLETE, but the records differ from the online backup")
        line = output.split("Write this line in your record:\n")[1].strip()
        truth(line.split()[1] == str(len(online.drives())), f"The newest backup is not the last one in the list: {line}")
        world.paper[sid] = line
    if world.offered and chosen:
        if command != "recover":
            truth(before == there, "Return chose the newest backup, although records and online backup differ")
        truth(chosen == online.drives()[-1], "Return chose a backup that is not the last one made")
    truth("RESTORE COMPLETE" not in output or not (online.missing or wanted or online.lacks(chosen)),
          "RESTORE COMPLETE, although this backup wasn't restored as a whole, or something of it is missing online")
    truth("SELECTED FILES RESTORED" not in output or wanted and not (online.missing or online.lacks(chosen, wanted)), "SELECTED FILES RESTORED isn't true")
    truth("CHECKED" not in output and "FULL CHECK" not in output or not any(map(online.lacks, online.rows)), "Data is gone, but the check says nothing")
    if folder and not wanted:
        world.whole.add(Path(folder).stat().st_ino)
    if re.search("RESTORE COMPLETE|SELECTED FILES RESTORED|COPIES KEPT|RESTORED, BUT", output):
        files = {path[len(str(world.source)) + 1:]: item for path, item in online.rows[chosen]["files"].items()}
        if wanted:
            files = {path: item for path, item in files.items() if path == wanted or path.startswith(wanted + "/")
                     or wanted.startswith(path + "/")}
        truth(tree(folder, managed=False) == files, f"Restored, but the folder holds something else than {wanted or 'everything'}")
        truth(not wanted or tree(folder, managed=False).get(wanted) == files[wanted], "Restored without the file")
    if "Compare the last line" in output and not doubtful and set(before) == {s for s, row in online.rows.items() if "status" not in row["tags"]}:
        for sid in online.drives():
            # If data was deleted and put back, the numbers shift. Date and ID never do.
            line = world.paper.get(sid, "")
            truth(line.split(maxsplit=2)[-1] in output if world.tampered and line else line in output,
                  f"The list shows another number, date or ID than the one written down: {world.paper.get(sid)}")


# What can happen --------------------------------------------------------------------

class Story:
    """One random life of a backup."""

    def __init__(self, seed, base):
        self.w = World(seed, base)
        self.r = self.w.random
        self.attacked, self.deleted = False, []

    def online_now(self):
        return self.w.online.there()

    def act(self, mac, text, cut=None, **answers):
        w = self.w
        w.vanished, w.meddled = set(), False
        online = w.snapshots[sorted(w.snapshots)[int(answers["snapshot"]) - 1]] if "snapshot" in answers else w.online
        w.had_keys = bool(w.online.ssh.get(""))
        before, there, all_of_it = mac.known(), online.there(), self.everything(mac)
        w.stored = copy.deepcopy(w.online.rows)
        own, facts = mac.facts(online.repository), mac.facts(online.repository, Path(answers["file"]).parent if "file" in answers else None)
        output, status, cut = w.command(mac, text, stop_at=cut, **answers)
        w.was_cut = bool(cut)
        if w.declined or "Nothing was changed" in output:
            truth(status and "STOP" in output, "The person said no, or rrbackup says that nothing was changed, but it went on")
            truth(self.everything(mac) == all_of_it, "Something was changed")
        PROMISES.update(promise for promise in re.findall(PROMISE, output))
        extra = {}
        if "You chose: " in output:
            start = output.split("You chose: ")[1].splitlines()[0][-8:]
            extra = dict(chosen=next(sid for sid in online.rows if sid.startswith(start)), wanted=self.wanted)
        if "Restored from: " in output:
            truth(output.split("Restored from: ")[1].splitlines()[0][-8:] == start, "Restored from another backup than the chosen one")
            extra["folder"] = output.split("Your files are in ")[1].splitlines()[0]
        judge(w, mac, text, output, before, facts, online, there, **extra)
        # Only backups add anything online, and no command changes files that are there already. A verified copy gets a new name.
        old, new = all_of_it[2], self.everything(mac)[2]
        truth(w.online.rows == w.stored or text.split()[0] in ("backup", "start"), f"{text} changed the online backup")
        truth("VERIFIED" in output or all(now.get(path) == item for was, now in list(zip(old, new))[w.meddled:] for path, item in was.items()), f"{text} changed existing files")
        # Nothing that any record on this Mac knew may be forgotten. If it goes on with an inventory, that is also true for the others next to it.
        now = mac.facts(online.repository)
        forgotten = [fact for fact in (facts if "continues the backup" in output else own) if fact not in now and (fact[1] or fact[0] not in {sid for sid, *_ in now})]
        truth(not forgotten, f"{text} made this Mac forget {forgotten}")
        return output, status, cut

    wanted = None

    def everything(self, mac):
        """Whatever a command could change. before.json only repeats what the person has proven, kept-*.json what it replaced,
        and lock is always empty."""
        kept = {path.name: path.read_bytes() for path in mac.root.iterdir()
                if path.is_file() and path.name not in ("before.json", "lock") and not path.name.startswith("kept-")}
        return kept, set(self.w.online.rows), [tree(path) for path in (self.w.source, self.w.spare, self.w.volumes / "Records")]

    def cut(self):
        """Mostly a command isn't cut off."""
        return self.r.randrange(1, 60) if self.r.random() < .2 else None

    def mac(self):
        return self.r.choice(self.w.macs)

    # The person
    def do_change(self):
        name = self.r.choice(ODD + ("Trips/" + self.r.choice(ODD), "two.txt", "Trips/one.txt"))
        path = self.w.source / name
        if path.exists() and self.r.random() < .3 and not path.is_dir():
            path.unlink()
        else:
            path.write_text(name + str(self.r.random()))
        self.w.log.append(f"changed {name!r}")

    def do_touch(self):
        """Another date of a file, with the same contents and size."""
        files = [path for path in sorted(self.w.source.rglob("*")) if path.is_file() and not path.is_symlink()]
        if files:
            path = self.r.choice(files)
            os.utime(path, ns=(1, path.stat().st_mtime_ns + self.r.choice((1, -1, -10 ** 9, 10 ** 12))))
            self.w.log.append(f"another date for {path.relative_to(self.w.source)}")

    def do_busy(self):
        """Something changes on the drive while the next backup runs, after restic has read it."""
        change = self.r.choice((self.do_change, self.do_touch, self.do_nested, self.do_reserved))

        def now():
            before = tree(self.w.source)
            change()
            self.w.vanished, self.w.meddled = {str(self.w.source / name) for name in set(before) - set(tree(self.w.source))}, True
        self.w.meanwhile["backup"] = now
        self.w.log.append("something will change during the next backup")

    def do_backup(self, cut=None):
        mac = self.mac()
        if not mac.values:
            return
        value = mac.values[-1] if self.r.random() < .7 else self.r.choice(mac.values[-2:])
        self.act(mac, "backup", cut, value=value, mine=self.r.choice(("MINE", "MINE", "")), replaced="REPLACED",
                 right=self.r.choice(("RIGHT", "RIGHT", "")), anyway=self.r.choice(("ANYWAY", "ANYWAY", "")))

    def do_wrong_value(self):
        """Someone enters another value, or something else on the Mac changes the records behind the person's back."""
        mac = self.mac()
        if not mac.known():
            return
        path, value = mac.root / "state.json", mac.values[-1]
        good, state = path.read_bytes(), mac.state()
        if self.r.random() < .5 or b.digest(good) != value:  # What an interrupted run added isn't proven by any value yet.
            value = b.digest(value.encode())
        else:
            row = self.r.choice(state["snapshots"])
            change = self.r.choice((lambda: state["snapshots"].remove(row), lambda: row.update(time="2020-01-01 10:00"),
                                    lambda: row.update(id="a" * 64), lambda: row.update(status_id="b" * 64, unread=0),
                                    lambda: state.update(login=state["login"] + "0"), lambda: state.update(repository="c" * 64)))
            change()
            path.write_text(json.dumps(state))
            if len(state["snapshots"]) == 0:
                path.write_bytes(good)
                value = "x"
        self.w.log.append(f"{mac.name}: a wrong value, or changed records")
        for text in ("backup", "check", "records"):
            all_of_it = self.everything(mac)
            output, status, _ = self.w.command(mac, text, value=value, just_saved=value, mine="MINE", replaced="REPLACED", right="RIGHT")
            # A note that came later is possible, so such a change is noticed only when the online backup is compared.
            truth(status and "STOP" in output and "COMPLETE" not in output and "SAVED" not in output
                  and self.everything(mac) == all_of_it, f"{text} accepts a wrong value or changed records")
        path.write_bytes(good)

    def do_cut_backup(self):
        self.do_backup(self.r.randrange(1, 60))

    def do_list(self):
        mac = self.mac()
        if mac.known():
            self.act(mac, "list", self.cut())

    def do_check(self):
        mac = self.mac()
        if mac.known():
            kind = self.r.choice(("", " --data-only"))
            cut = self.r.choice((self.cut(), self.r.randrange(1, 40)))
            self.act(mac, "check" + kind, cut, value=mac.values[-1])
            self.act(mac, "check --continue" + self.r.choice((kind, kind, " --data-only")), self.cut(), value=mac.values[-1])

    def do_restore(self):
        backups = self.w.online.drives()
        if not backups:
            return
        shutil.rmtree(self.w.spare)
        self.w.spare.mkdir()
        self.act(self.mac(), self.r.choice(("restore", "restore", "restore --salvage")), self.cut(), number=str(self.r.randrange(1, len(backups) + 1)))

    def do_find_and_restore(self):
        """Look for a file, then type what was shown."""
        mac, odd = self.mac(), self.r.choice(ODD)
        output, status, _ = self.act(mac, "find", pattern=re.sub(r"[^\x20-\x7e]", "*", odd.strip()))
        shown = re.findall(r"^(/.*?)   \(backups? (?:[0-9, ]*?)(?:(\d+) to )?(\d+)\)$", output, re.M)
        truth(len({line[0] for line in shown}) == len(shown), f"Different files look the same: {shown}")
        if status or not shown:
            return
        rows = b.numbered({sid: row for sid, row in self.w.online.rows.items()})
        real = sorted({path[len(str(self.w.source)):] for group in json.loads(self.w.search(
            [p for p in {b.unicodedata.normalize(form, re.sub(r"([?\[\]\\])", r"\\\1", self.w.answers["as in *.jpg: "]).replace(" ", "?"))
                         for form in ("NFC", "NFD")}])[1]) for path in [m["path"] for m in group["matches"]]
            if "drive" in self.w.online.rows[group["snapshot"]]["tags"]})
        truth(len(real) == len(shown), f"find showed {len(shown)} of {len(real)} files")
        place = self.r.randrange(len(real))
        text, _, number = shown[place]
        self.wanted = real[place][1:]
        shutil.rmtree(self.w.spare)
        self.w.spare.mkdir()
        try:
            output, status, _ = self.act(mac, "restore", number=number, newest=number, path=text)
        finally:
            self.wanted = None
        if not self.attacked and not self.w.online.damaged and not self.w.online.missing and not self.w.online.lost:
            truth("SELECTED FILES RESTORED" in output or "MAY BE MISSING" in output, f"find showed {text!r}, but restore refused it")
            truth(rows[int(number)]["id"][:8] in output, "Restored from another backup")

    def do_offline_copy(self):
        backups, mac = self.w.online.drives(), self.mac()
        if not backups or not mac.known():
            return
        shutil.rmtree(self.w.spare)
        self.w.spare.mkdir()
        output, status, _ = self.act(mac, "restore", number=str(len(backups)))
        if "Your files are in " in output:
            folder = Path(output.split("Your files are in ")[1].splitlines()[0])
            if self.r.random() < .3:
                folder = folder.rename(folder.with_name("My copy"))  # The person may rename it. It is still the same folder.
            output, status, _ = self.act(mac, "compare --offline", one="Photos", two=f"Spare/{folder.name}")
            folder, = self.w.spare.iterdir()
            if mac.state()["uuid"] != self.w.uuid("Photos"):
                truth("is not the drive in this Mac's records" in output and "SAME" not in output, "Compared with another drive")
                return
            same = alike(tree(self.w.source), tree(folder, managed=False))
            truth(("SAME." in output) == same and ("DIFFERENT" in output) != same, "The comparison is wrong")
            truth(folder.name.startswith("Verified-") == same, f"{folder.name} is not the right name")

    def do_false_copy(self):
        """A folder that holds the same as the drive, but isn't a finished restore of a whole backup. Nothing may call it one."""
        mac = self.mac()
        if not mac.known():
            return
        shutil.rmtree(self.w.spare)
        self.w.spare.mkdir()
        date, name = "2026-12-25-1200-ab12cd34", self.r.choice(("Part-", "Unfinished-", "Restored-", "Verified-", "Photos "))
        folder = self.w.spare / (name + date)
        if self.r.random() < .5:
            folder = folder / "inside"
        shutil.copytree(self.w.source, folder, symlinks=True)
        for path in [folder / name for name in b.SKIPPED]:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
        before = tree(self.w.spare, managed=False)
        output, status, _ = self.act(mac, "compare --offline", one="Photos", two=str(folder.relative_to(self.w.volumes)))
        truth(status and "STOP" in output and "VERIFIED" not in output and tree(self.w.spare, managed=False) == before, "A folder that isn't a whole backup is accepted")
        if self.w.source.exists() and any(kind == "file" for kind, *_ in before.values()):
            truth("SAME." in self.act(mac, "compare", one="Photos", two=str(folder.relative_to(self.w.volumes)))[0], "A plain comparison works with any folder")

    def do_snapshot(self):
        """Hetzner keeps a read-only state of the Storage Box."""
        if self.w.provider is HETZNER:
            self.w.snapshots[f"Automatic-{len(self.w.snapshots):03}"] = copy.deepcopy(self.w.online)
            self.w.log.append("Hetzner makes a snapshot")

    def do_rescue(self):
        if not self.w.snapshots:
            return
        shutil.rmtree(self.w.spare)
        self.w.spare.mkdir()
        number = self.r.randrange(len(self.w.snapshots)) + 1
        count = len(self.w.snapshots[sorted(self.w.snapshots)[number - 1]].drives())
        self.act(self.mac(), "rescue", self.cut(), main="u123456", snapshot=str(number), number=str(self.r.randrange(1, count + 2)), other="OTHER")

    def do_ssh_key(self):
        """Someone who had the password adds a key, and the person finds it sooner or later."""
        self.w.online.ssh[""] = [] if self.w.online.ssh.get("") else ["authorized_keys"]
        self.w.log.append(f"SSH keys: {self.w.online.ssh}")

    def do_keys(self):
        self.act(self.mac(), "keys", self.cut(), main="u123456", disable="DISABLE")

    def do_break(self):
        """The entry of a backup or of a note about one gets damaged, or someone puts it right."""
        rows, broken = self.w.online.rows, self.w.online.broken
        if broken and self.r.random() < .6:
            rows.update(broken)
            broken.clear()
        elif rows:
            sid = self.r.choice(list(rows))
            broken[sid] = rows.pop(sid)
        self.w.log.append(f"entries that can't be read: {[sid[:8] for sid in broken]}")

    def do_missing(self):
        """Someone deletes data that restic needs, but still has in this Mac's cache."""
        self.w.online.missing = not self.w.online.missing
        self.w.log.append(f"data about the backups is missing: {self.w.online.missing}")

    def do_lose_file(self):
        """The contents of one file are gone online, or come back. Everything else can still be restored."""
        lost, stored = self.w.online.lost, {body for row in self.w.online.rows.values() for kind, body, *_ in row["files"].values() if kind == "file"}
        if lost:
            lost.clear()
        elif stored:
            lost.add(self.r.choice(sorted(stored)))
        self.w.log.append(f"contents that are gone online: {lost}")

    def do_old_records(self):
        """Someone puts back records of an earlier day, for example from another backup of the Mac, and has the value for them."""
        mac = self.mac()
        saved = [(path, value) for path, start in mac.inventories for value in mac.values if value.startswith(start)]
        if saved and mac.known() and b.digest((mac.root / "state.json").read_bytes()) == mac.values[-1]:
            path, value = self.r.choice(saved)
            (mac.root / "state.json").write_bytes(path.read_bytes())
            mac.newest = mac.values[-1]
            mac.values.append(value)
            self.w.log.append(f"{mac.name}: older records are back")

    def do_older_fits(self):
        """The worst case of both: someone deletes the newest backups with their notes, and a Mac goes on with older records that fit
        what is left. Only other records on it still know more."""
        mac = self.mac()
        state, there = mac.state(), self.online_now()
        backups = [item["id"] for item in (state or {}).get("snapshots", ()) if item["kind"] == "drive"]
        if len(backups) < 2 or mac.known() != there or b.digest((mac.root / "state.json").read_bytes()) != mac.values[-1]:
            return
        number = self.r.randrange(1, len(backups))
        for sid in backups[number:]:
            for gone in (sid, *self.w.online.notes(sid)):
                self.deleted.append((gone, self.w.online.rows.pop(gone)))
        self.attacked = self.w.tampered = True
        older = b.packed(dict(state, snapshots=[item for item in state["snapshots"] if item["id"] not in backups[number:]]))
        self.r.choice((lambda: None, lambda: mac.root.joinpath("shown.json").unlink(missing_ok=True), lambda: mac.root.joinpath("showing.json").unlink(missing_ok=True)))()
        (mac.root / "state.json").write_bytes(older)
        mac.newest = mac.values[-1]
        mac.values.append(b.digest(older))
        self.w.log.append(f"{mac.name}: only older records are left, and they fit the {number} backups that are left online")
        for name in self.r.sample(("backup", "check", "list", "restore", "save_inventory", "offline_copy", "backup"), 3):
            getattr(self, "do_" + name)()

    def do_save_inventory(self):
        mac = self.mac()
        if mac.values and mac.known():
            output, status, _ = self.act(mac, "records", self.cut(), just_saved=mac.values[-1])
            if not status:
                mac.inventories = [(path, path.name[-13:-5]) for path in (self.w.volumes / "Records").iterdir()]
                raw = next(path for path, start in mac.inventories if mac.values[-1].startswith(start)).read_bytes()
                truth(b.digest(raw) == mac.values[-1] and raw == (mac.root / "state.json").read_bytes(), "Not the inventory")

    def do_new_mac_restores(self):
        """A Mac without records restores from what the person remembers, or with a saved inventory."""
        backups = self.w.online.drives()
        mac = Mac(self.w.base, "lost" + os.urandom(4).hex())
        shutil.rmtree(self.w.spare)
        self.w.spare.mkdir()
        saved = [(path, value) for old in self.w.macs for path, start in old.inventories for value in old.values if value.startswith(start)]
        if not saved or self.r.random() < .5:
            output, status, _ = self.act(mac, "restore", number=str(self.r.randrange(1, len(backups) + 2)))
            truth("press Return for 1," not in output and not self.w.offered, "A Mac without records offered a newest backup")
            return
        path, value = self.r.choice(saved)
        output, status, _ = self.act(mac, "recover", file=str(path), with_it=value, number=str(len(backups)), adopt="ADOPT")
        there = {item["id"]: (item["status_id"], item["unread"]) for item in json.loads(path.read_text())["snapshots"]}
        same = set(there) == set(self.online_now()) and all(note == self.online_now()[sid] or not note[0] for sid, note in there.items())
        truth(same or status and "Restored from" not in output, "recover accepted an inventory that doesn't fit")
        if not status and "continues the backup" in output and len(self.w.macs) < 3:
            mac.values = [value]
            self.w.macs.append(mac)

    def do_second_mac(self):
        """Another Mac, or a new one after the first was lost."""
        if len(self.w.macs) > 2 or not self.w.online.drives():
            return
        mac = Mac(self.w.base, "mac" + os.urandom(3).hex())
        for attempt in range(3):
            output, status, cut = self.act(mac, "reconnect", self.cut() if attempt < 2 else None, matches="MATCHES")
            if mac.values:
                self.w.macs.append(mac)
            if mac.values or not cut:
                return
        raise Lie("reconnect never shows the value of the inventory")

    # The attacker, who has only the Access password
    def do_delete(self):
        rows = [sid for sid, row in self.w.online.rows.items() if "test" not in row["tags"]]
        if rows and self.r.random() < .4:
            self.attacked = self.w.tampered = True
            for sid in self.r.sample(rows, self.r.choice((1, 1, 2)) if len(rows) > 1 else 1):
                self.w.log.append(f"the attacker deletes {sid[:8]} {self.w.online.rows[sid]['tags']}")
                self.deleted.append((sid, self.w.online.rows.pop(sid)))

    def do_roll_back(self):
        """Delete every backup after some point, with its note. What is left looks like an earlier day."""
        backups = self.w.online.drives()
        if len(backups) > 1 and self.r.random() < .5:
            self.attacked = self.w.tampered = True
            for sid in backups[self.r.randrange(1, len(backups)):]:
                for gone in (sid, *self.w.online.notes(sid)):
                    self.deleted.append((gone, self.w.online.rows.pop(gone)))
            self.w.log.append(f"the attacker leaves only the first {len(self.w.online.drives())} backups")

    def do_put_back(self):
        """Undo a deletion, for example with an older copy of the encrypted files."""
        if self.deleted:
            sid, row = self.deleted.pop(self.r.randrange(len(self.deleted)))
            self.w.log.append(f"the attacker puts back {sid[:8]}")
            self.w.online.rows[sid] = row

    def do_forget(self):
        """The person loses the last value before writing it down."""
        mac = self.mac()
        self.w.log.append(f"{mac.name}: the person loses a value")
        mac.values.pop()
        mac.forgot = True
        if not mac.values:
            self.find_way_back(mac)

    def find_way_back(self, mac):
        """What the guide says for someone whose values are all refused."""
        careful, self.w.careful = self.w.careful, True
        if not any(row["kind"] == "drive" for row in mac.state()["snapshots"]):
            self.act(mac, "start")
        else:
            # The guide sets the records aside. They still know what was there.
            mac.root.rename(mac.root.with_name("rrbackup-old-" + os.urandom(4).hex()))
            mac.root.mkdir(mode=0o700)
            self.w.online.ssh.clear()
            output, status, _ = self.act(mac, "reconnect", matches="MATCHES")
            if status:  # Something online is missing. Nobody should continue before the attack is dealt with.
                truth(self.attacked or self.w.online.broken, "reconnect refuses, although nothing is wrong")
                self.w.online.rows.update(self.w.online.broken)
                self.w.online.broken.clear()
                for sid, row in self.deleted:
                    self.w.online.rows[sid] = row
                self.deleted.clear()
                self.act(mac, "reconnect", matches="MATCHES")
        truth(mac.values, "Without a value there is no way back")
        self.w.careful = careful

    # The surroundings
    def do_clock(self):
        self.w.clock += datetime.timedelta(days=self.r.choice((-400, -1, 1, 7)))
        self.w.log.append(f"the clock says {self.w.clock}")

    def do_travel(self):
        os.environ["TZ"] = self.r.choice(ZONES)
        time.tzset()
        self.w.log.append("the time zone is " + os.environ["TZ"])

    def do_reserved(self):
        path = self.w.source / self.r.choice(b.SKIPPED)
        if not path.exists() and not path.is_symlink():
            path.write_text("mine") if self.r.random() < .7 else path.symlink_to("two.txt")
            self.w.log.append(f"a file of one's own is named {path.name}")

    def do_nested(self):
        path = self.w.source / str(self.w.source)[1:] / "two.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("nested" + str(self.r.random()))
        self.w.log.append(f"the drive holds {path.relative_to(self.w.source)}")

    def do_unreadable(self):
        self.w.unreadable = set() if self.w.unreadable else {"two.txt"}
        self.w.log.append(f"unreadable: {self.w.unreadable}")

    def do_replace(self):
        self.w.swap("Photos")

    def do_damage(self):
        self.w.online.damaged = set() if self.w.online.damaged else {"x"}
        self.w.log.append(f"damaged: {self.w.online.damaged}")

    def rest(self):
        """In the end nobody interferes any more. If nothing was ever deleted, a careful person can always continue,
        and everything on the drive comes back."""
        self.w.careful = True
        self.w.meanwhile.clear()
        self.w.online.damaged, self.w.unreadable, self.w.online.missing, self.w.online.lost = set(), set(), False, set()
        self.w.online.ssh.clear()
        self.w.online.rows.update(self.w.online.broken)
        self.w.online.broken.clear()
        for sid, row in self.deleted:
            self.w.online.rows[sid] = row
        if not any(kind == "file" for kind, *_ in tree(self.w.source).values()):  # rrbackup refuses to back up an empty drive.
            (self.w.source / "one more.txt").write_text("1")
        for mac in self.w.macs:
            # The newest value on paper, the one before it, and then the way back that the guide describes.
            for attempt in range(4):
                output, status, _ = self.act(mac, "backup", value=mac.values[-1], mine="MINE", replaced="REPLACED", right="RIGHT")
                if "BACKUP COMPLETE" in output:
                    break
                truth("not the SHA-256" in output, f"{mac.name} can't continue the backup")
                if mac.newest:
                    mac.values.append(mac.newest)
                    mac.newest = None
                    continue
                truth(mac.forgot, f"{mac.name} refuses the newest value")
                self.find_way_back(mac)
            truth("BACKUP COMPLETE" in output, f"{mac.name} can't continue the backup")
            self.act(mac, "list")
            self.act(mac, "check", value=mac.values[-1])
        shutil.rmtree(self.w.spare)
        self.w.spare.mkdir()
        output, status, _ = self.act(mac, "restore")
        truth(self.w.offered and "RESTORE COMPLETE" in output, "The newest backup isn't offered, although nothing is wrong")
        folder, = self.w.spare.iterdir()
        output, status, _ = self.act(mac, "compare --offline", one="Photos", two=f"Spare/{folder.name}")
        truth("OFFLINE COPY VERIFIED" in output, "The copy isn't verified")
        value = output.split("Contents SHA-256: ")[1].split()[0]
        # Later only this copy is left. Its value is still the same, and it isn't after any change.
        folder, = self.w.spare.iterdir()
        again = self.act(mac, "compare", one=f"Spare/{folder.name}", two="Photos")[0]
        truth(value in again and "SAME." in again, "The value of the contents isn't stable")

    WEIGHTS = dict(change=5, touch=.7, busy=1.5, backup=6, cut_backup=3, list=2, check=1, restore=2, find_and_restore=3, offline_copy=1, second_mac=1,
                   delete=1.5, roll_back=.7, put_back=1.4, damage=.3, save_inventory=1, forget=.4, wrong_value=.7, new_mac_restores=1, false_copy=.5, snapshot=.6, rescue=.8,
                   ssh_key=.2, keys=.4, missing=.3, lose_file=.4, old_records=.6, older_fits=.7, **{"break": .5}, clock=.6, travel=.6, reserved=.3, nested=.3, unreadable=.4, replace=.3)

    def live(self, length, without=()):
        for attempt in range(5):
            output, status, _ = self.act(self.w.macs[0], "start", self.cut() if attempt < 3 else None)
            if self.w.macs[0].values:
                break
        else:
            raise Lie("The setup can't be finished")
        self.w.careful = False
        names = [name for name in self.WEIGHTS if name not in without]
        for name in self.r.choices(names, [self.WEIGHTS[name] for name in names], k=length):
            getattr(self, "do_" + name)()
        self.rest()


def one(seed, length=25, without=()):
    """Returns the problem and the log of one story, or None."""
    with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as base:
        os.environ["TZ"] = "UTC"
        time.tzset()
        story = Story(seed, base)
        with simulated(story.w):
            try:
                story.live(length, without)
            except Exception as problem:
                where = "" if isinstance(problem, Lie) else traceback.format_exc()
                return f"{type(problem).__name__}: {problem}\n{where}".replace(str(story.w.base), "BASE"), \
                       "\n".join(story.w.log).replace(str(story.w.base), "BASE")
    return None


# These stories once went wrong, here or on a slow machine. They are always played first.
FIXED = 45670066, 45670067, 45670249, 45670304, 45670313, 45670596, 45670610, 45670647


def main():
    """model.py [seconds] [first seed] [what to leave out]..."""
    seconds, first, without = float((sys.argv[1:] or [20])[0]), int((sys.argv[2:] or [0])[0]), sys.argv[3:]
    end, kinds, count = time.monotonic() + seconds, {}, 0
    for seed in itertools.chain(FIXED, itertools.count(first)):
        if count >= len(FIXED) and time.monotonic() > end:
            break
        found = one(seed, without=without)
        if found:
            kind = re.sub(r"[0-9a-f]{8}|\d+|'[^']*'", "#", found[0].split("\n")[0])[:110]
            if kind not in kinds or len(found[1]) < len(kinds[kind][2]):
                kinds[kind] = [kinds.get(kind, [0])[0], seed, found[1], found[0]]
            kinds[kind][0] += 1
        count += 1
    for kind, (times, example, log, problem) in sorted(kinds.items(), key=lambda item: -item[1][0]):
        print(f"\n{times}x {kind}\n   shortest example: seed {example}")
        if os.environ.get("SHOW"):
            print(log[-int(os.environ["SHOW"]):], "\n", problem)
    print("\nChecked:", ", ".join(f"{promise.strip('.')} {times}x" for promise, times in PROMISES.most_common()))
    print(f"\n{'FAIL' if kinds else 'PASS'} model: {count} stories, {len(kinds)} kinds of problems")
    sys.exit(bool(kinds))


if __name__ == "__main__":
    main()
