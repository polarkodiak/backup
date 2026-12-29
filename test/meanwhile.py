"""Change something at any moment. A command runs again and again, and each time one thing changes right before another line of
the program: a file, a drive, the records or the online backup. Whatever changed before the program had finished reading must be
noticed, or what it says in the end must be true all the same.

The other tests change something at moments that somebody thought of. This one tries every line."""
import collections
from concurrent.futures import ProcessPoolExecutor
import contextlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import sys
import time
import traceback
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model
from model import b
from refusals import case

OPENED = []  # Gets what the program opens and which folders it lists, in order, as long as something is in here.


def heard(event, args):
    if OPENED and event in ("open", "os.listdir", "os.scandir") and isinstance(args[0], (str, bytes, os.PathLike)):
        OPENED[0](os.fsdecode(args[0]) if event == "open" else f"look into {os.fsdecode(args[0])};")


sys.addaudithook(heard)


class Steps:
    """Counts the lines that the program runs, and does one thing right before one of them."""

    def __init__(self, at=None, act=None, said=lambda what, answer: answer):
        """said gets every answer of macOS, restic and rclone, and may change it. unsaid.py does that."""
        self.at, self.act, self.said, self.count, self.lines, self.events = at, act, said, 0, [], []

    def note(self, what, already=0):
        self.events.append((self.count - already, what))

    def told(self, what):
        """Another program answers at once. So the answer belongs to the line that asked. Before the next one it is there already."""
        self.note(what, 1)

    def between(self, first, last):
        """Whether the change came after the program had started to look at what it concerns, and before it had finished.
        These are words from what the program opened or started, in its first and in its last look."""
        start = min((count for count, what in self.events if any(word in what for word in first)), default=float("inf")) if first else -1
        end = max((count for count, what in self.events if any(word in what for word in last)), default=0) if last else float("inf")
        return start < self.at <= end

    def trace(self, frame, event, arg):
        if frame.f_code.co_filename != b.__file__:
            return None
        if event == "line":
            self.lines.append(frame.f_lineno)
            if self.count == self.at:
                events = list(self.events)
                self.act()
                self.events = events  # What the change itself opened doesn't count.
            self.count += 1
        return self.trace

    @contextlib.contextmanager
    def watch(self, world):
        real, info, containers = world.program, world.drives.info, world.drives.containers

        def program(command, env):
            """restic's options come before the name of its command. Only that name matters here."""
            words = [Path(command[0]).name, *map(str, command[1:])]
            while words[0] == "restic" and words[1].startswith("-"):
                del words[1:3]
            self.told(" ".join(words))
            result = real(command, env)
            self.told("end of " + " ".join(words))
            return result[0], self.said(" ".join(words[:2]), result[1]), result[2]
        OPENED.append(self.note)
        sys.settrace(self.trace)
        try:
            with patch.object(world, "program", program), \
                 patch.object(world.drives, "info", lambda path: [self.told(f"info {Path(path).name}"), self.said("info", info(path))][1]), \
                 patch.object(world.drives, "containers", lambda: [self.told("containers"), self.said("containers", containers())][1]):
                yield
        finally:
            sys.settrace(None)
            OPENED.clear()


# What can change. Each of these makes one of the promises below untrue. -----------------------------------

def rewrite(path, text, keep_date):
    before = path.stat()
    path.write_text(text)
    if keep_date:
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def change_file(folder):
    return lambda w: rewrite(folder(w) / "two.txt", "TWO", False)


def change_in_secret(folder):
    """The same length and the same date as before."""
    return lambda w: rewrite(folder(w) / "Trips/one.txt", "ONE", True)


def change_back(folder):
    """At the end everything looks as before. But nobody knows what was there while it was read."""
    def act(w):
        rewrite(folder(w) / "two.txt", "TWO", True)
        rewrite(folder(w) / "two.txt", "two", True)
    return act


def add_file(folder):
    return lambda w: (folder(w) / "Trips/new.txt").write_text("new")


def delete_file(folder):
    return lambda w: (folder(w) / "Trips/one.txt").unlink()


def move_file(folder):
    return lambda w: (folder(w) / "zz/moved.txt").rename(folder(w) / "Trips/moved.txt")


def turn_into(folder, kind):
    def act(w):
        path = folder(w) / "two.txt"
        path.unlink()
        path.symlink_to("Trips/one.txt") if kind == "link" else os.mkfifo(path) if kind == "pipe" else path.mkdir()
    return act


def replace_folder(folder):
    """Another folder takes its place, for example because another drive with that name was connected."""
    def act(w):
        place = folder(w)
        place.rename(place.with_name("Away"))
        shutil.copytree(place.with_name("Away"), place)
        (place / "two.txt").write_text("other")
    return act


def occupy(folder, name, text="mine", kind="file"):
    """Something else is there first. If restic then wants to write there, it leaves its own out."""
    def act(w):
        path = folder(w) / name
        path.parent.mkdir(exist_ok=True)
        if not os.path.lexists(path):
            path.symlink_to(text) if kind == "link" else path.mkdir() if kind == "folder" else path.write_text(text)
    return act


def drive_fact(name, **facts):
    return lambda w: w.drives.known[name].listed.update(facts)


def same_device(w):
    w.drives.known["Spare"].device = w.drives.known["Records"].device = w.drives.known["Photos"].device


def lose_backup(w):
    """The attacker deletes the newest backup that was there before, with its note."""
    for sid in [*w.online.notes(w.before[-1]), w.before[-1]]:
        w.online.rows.pop(sid, None)


def lose_note(w):
    for sid in w.online.notes(w.before[0]):
        w.online.rows.pop(sid, None)


def add_backup(w):
    w.online.add(dict(time="2026-12-25T13:00:00Z", hostname="x", paths=["/x"], tags=[]), {})


def add_key(w):
    w.online.ssh["new/"] = ["authorized_keys"]


def add_pack(w):
    w.online.packs.append("new")


def older_records(w):
    """Something on this Mac puts back records of an earlier day."""
    state = json.loads((w.mac.root / "state.json").read_text())
    (w.mac.root / "state.json").write_bytes(b.packed(dict(state, snapshots=state["snapshots"][:-1])))


def unplug(w):
    shutil.rmtree(w.volumes / "Records")
    del w.drives.known["Records"]


# What the commands promise. Each returns why the promise isn't true, or None. ------------------------------

def source(w):
    return w.source


def copy(w):
    return next(path for path in w.spare.iterdir() if path.name != "Away")


def equal(one, two):
    return model.tree(one) == model.tree(two, managed=False)


def backed_up(w, output):
    """What was deleted from the drive meanwhile may still be in the backup. Nothing on the drive may be missing from it."""
    sid = w.online.ever[-1]
    files = {path[len(str(w.source)) + 1:]: item for path, item in w.online.rows[sid]["files"].items()} if sid in w.online.rows else {}
    return records_right(w, output) or model.tree(w.source).items() - files.items() and "something on the drive isn't in the backup" or drive_right(w, "Photos")


def records_right(w, output):
    """The value on the screen belongs to records that say exactly what is online."""
    raw = (w.mac.root / "shown.json").read_bytes()
    known = {item["id"]: (item["status_id"], item["unread"]) for item in json.loads(raw)["snapshots"]}
    return b.digest(raw) not in output and "the value isn't that of the records" or known != w.online.there() and "the records differ from the online backup"


def drive_right(w, name):
    drive, fine = w.drives.known.get(name), dict(Encryption=True, FileVault=True, Locked=False, CryptoMigrationOn=False)
    return (not drive or drive.uuid != w.uuids[name] or any(drive.listed.get(key, value) is not value for key, value in fine.items())) and f"{name} isn't the same drive"


def checked(w, output):
    return w.online.there() != w.there and "the online backup changed" or w.online.packs and "not all of the stored data was read"


def verified(w, output):
    return not equal(w.source, copy(w)) and "the copy differs" or w.changed_back and "something changed" or drive_right(w, "Photos") or drive_right(w, "Spare") \
        or w.drives.known["Photos"].device == w.drives.known["Spare"].device and "both are on one device"


def the_same(w, output):
    return not equal(w.source, copy(w)) and "the copy differs" or w.changed_back and "something changed"


def saved(w, output):
    found = list((w.volumes / "Records").glob("Inventory-*")) if (w.volumes / "Records").exists() else []
    return (len(found) != 1 or b.digest(found[0].read_bytes()) != w.mac.values[-1]) and "that isn't the inventory" or drive_right(w, "Records") \
        or w.drives.known["Records"].device == w.drives.known["Photos"].device and "both are on one device"


def no_keys(w, output):
    return any(w.online.ssh.values()) and "there is a key"


def adopted(w, output):
    """What the other inventory knew must be on this Mac now."""
    return w.facts - w.new.facts(w.online.repository) and "what the other inventory knew is lost"


def restored(w, output):
    """The folder holds what the newest backup holds, and nothing else but Finder's own files."""
    place = output.split("Your files are in ")[1].splitlines()[0]
    files = {path[len(str(w.source)) + 1:]: item for path, item in w.online.rows[w.online.ever[-1]]["files"].items()}
    return {name: item for name, item in model.tree(place, managed=False).items() if not name.endswith(".DS_Store")} != files and "the folder holds something else" \
        or drive_right(w, "Spare")


def restored_part(w, output):
    place = output.split("Your files are in ")[1].splitlines()[0]
    found = {(name, item) for name, item in model.tree(place, managed=False).items() if not name.endswith(".DS_Store")}
    return found != {("Trips", ("dir", "")), ("Trips/one.txt", ("file", "one", (w.source / "Trips/one.txt").stat().st_mtime_ns))} \
        and "the folder holds something else" or drive_right(w, "Spare")


def ready(w):
    (w.source / "zz").mkdir()
    (w.source / "zz/moved.txt").write_text("moved")


def ready_to_compare(w):
    ready(w)
    w.command(w.mac, "backup", value=w.mac.values[-1])
    w.command(w.mac, "restore", newest="")


def ready_to_recover(w):
    """The person has two inventories and takes the older one. It fits, because the newest backup was deleted."""
    w.command(w.mac, "records", just_saved=w.mac.values[-1])
    w.older, w.value = next((w.volumes / "Records").iterdir()), w.mac.values[-1]
    w.command(w.mac, "backup", value=w.mac.values[-1])
    w.command(w.mac, "records", just_saved=w.mac.values[-1])
    newer, = set((w.volumes / "Records").iterdir()) - {w.older}
    newer.rename(newer.with_name("Inventory-newer.json"))
    for sid in [*w.online.notes(w.online.ever[-1]), w.online.ever[-1]]:
        del w.online.rows[sid]
    w.new = model.Mac(w.base, "new")
    w.facts = w.new.facts(w.online.repository, w.volumes / "Records")


HERE, THERE = source, copy
FILES = {f"{name} {act.__name__}{kind}": act(folder, *([kind[1:]] if kind else [])) for name, folder in (("source", HERE), ("copy", THERE))
         for act, kind in ((change_file, ""), (change_in_secret, ""), (change_back, ""), (add_file, ""), (delete_file, ""), (move_file, ""),
                           (turn_into, " link"), (turn_into, " pipe"), (turn_into, " folder"), (replace_folder, ""))}
TAKEN = {f"copy taken {name} {kind}": occupy(THERE, name, text, kind) for name, text, kind in (
    ("two.txt", "TWO", "file"), ("two.txt", "Trips/one.txt", "link"), ("two.txt", "", "folder"), ("Trips/one.txt", "", "file"), ("Trips/.DS_Store", "Finder", "file"),
    ("Trips/.DS_Store", "", "folder"), ("more", "", "folder"))}
DRIVES = {f"{name} {kind}": act for name in ("Photos", "Spare", "Records") for kind, act in (
    ("swapped", lambda w, name=name: w.drives.known[name].__setattr__("uuid", "another")), ("being decrypted", drive_fact(name, CryptoMigrationOn=True)),
    ("not encrypted", drive_fact(name, Encryption=False, FileVault=False)))}
ONLINE = dict(lose_backup=lose_backup, lose_note=lose_note, add_backup=add_backup)


def only(words, changes):
    return {name: act for name, act in changes.items() if name.startswith(words)}


def restores(w):
    return dict(file=str(w.older), with_it=w.value, adopt="ADOPT", number="1", mac=w.new)


# Each command: how to get ready for it, the answers, its promise, whether that is true, and what can change. With each group of
# changes is the first look at what they concern, and the last one that is needed for the promise. A change in between must be
# noticed. Before the first look a change is harmless, and after the last one it happens after the command.
#
# A look at a whole drive takes a while. What changes after the last one has begun is newer than the promise, which names that
# moment. That one starts when the program lists the first folder for the last time.
DATA, LOOK = ("Volumes/Photos", "Volumes/Spare"), ("Volumes/Photos;",)
SECRET = "copy change_in_secret"
# restic itself reads each file again, when it has written them all. Only then does anyone see a change that keeps size and date.
# After that, the program looks at each item, and then it lists every folder once.
INTO_COPY = ((dict({name: act for name, act in only("copy", FILES).items() if name != SECRET}, **TAKEN), (), ("end of restic ls --json --no-lock --recursive",)),
             ({SECRET: FILES[SECRET]}, (), ("restic restore",)), (only("Spare", DRIVES), ("info Spare",), ("containers",)))
COMMANDS = {
    "backup": (ready, dict(replaced=""), "BACKUP COMPLETE", backed_up, (
        (only("source", FILES), (), LOOK), (only("Photos", DRIVES), (), ("end of restic backup --json --host rrbackup --one-file-system --tag drive",)),
        (ONLINE, (), ("end of restic check",)), (dict(older_records=older_records), (), ("end of restic check",)))),
    "check": (lambda w: None, {}, "FULL CHECK COMPLETE", checked, ((ONLINE, (), ("end of restic check",)), (dict(add_pack=add_pack), ("restic list packs",), ("end of restic check",)))),
    "compare": (ready_to_compare, dict(one="Photos", two=copy), "SAME. ", the_same, ((FILES, (".txt",), LOOK),)),
    "restore": (lambda w: None, dict(newest=""), "RESTORE COMPLETE", restored, INTO_COPY),
    "restore a part": (lambda w: None, dict(newest="", path="/Trips/one.txt"), "SELECTED FILES RESTORED", restored_part, INTO_COPY),
    "compare --offline": (ready_to_compare, dict(one="Photos", two=copy), "OFFLINE COPY VERIFIED", verified, (
        (FILES, (".txt",), LOOK), (dict(same_device=same_device, **only(("Photos", "Spare"), DRIVES)), ("info",), DATA))),
    "records": (lambda w: None, dict(just_saved=None), "INVENTORY SAVED", saved, (
        (dict(only("Records", DRIVES), same_device=same_device), ("info",), ("Volumes/Records/Inventory",)),
        (dict(older_records=older_records, unplug=unplug), (), ("Volumes/Records/Inventory",)))),
    "keys": (lambda w: None, dict(main="u123456", login="u123456", disable="no"), "NO SSH KEYS", no_keys, ((dict(add_key=add_key), (), ("rclone lsjson storage: ",)),)),
    # Once the program has read the other inventory, its drive isn't needed any more.
    "recover": (ready_to_recover, restores, "continues the backup", adopted, ((dict(unplug=unplug), ("Inventory-newer",), ()),)),
}


def names(command):
    return [name for changes, _, _ in COMMANDS[command][4] for name in changes]


def attempt(command, name=None, at=None, **options):
    """Run a command once, with or without a change. Returns what is wrong, whether the promise was made, and all steps."""
    prepare, answers, promise, untrue, groups = COMMANDS[command]
    with case(backups=2) as w, patch.object(b, "attributes", lambda path: {}):
        w.changed_back = False
        prepare(w)
        w.before, w.there = list(w.online.ever), w.online.there()
        w.uuids = {drive: known.uuid for drive, known in w.drives.known.items()}
        answers = answers(w) if callable(answers) else {key: str(reply(w)) if callable(reply) else w.mac.values[-1] if reply is None else reply for key, reply in answers.items()}
        mac = answers.pop("mac", w.mac)
        act = {key: act for changes, _, _ in groups for key, act in changes.items()}.get(name)
        done = []

        def change():
            done.append(True)
            try:
                act(w)
                w.changed_back |= "change_back" in name
            except (OSError, StopIteration):
                done.append("impossible")  # What it would change isn't there any more, or not there yet.
        steps = Steps(at, change, **options)
        with steps.watch(w):
            output, status, _ = w.command(mac, command.partition(" a part")[0], **dict(dict(value=w.mac.values[-1], anyway="ANYWAY"), **answers))
        said = promise in output
        if said and not status and len(done) < 2:
            reason = untrue(w, output)
            if reason and (not name or steps.between(*next((first, last) for changes, first, last in groups if name in changes))):
                return f"{promise}, but {reason}", said, steps
        return None, said, steps


def one(job):
    command, name, at = job
    os.environ["TZ"] = "UTC"
    time.tzset()
    try:
        problem, said, steps = attempt(command, name, at)
        return problem and f"{command}: {name} before step {at}, line {steps.lines[at]}: {problem}", said
    except Exception:
        return f"{command}: {name} before step {at}: {traceback.format_exc()}", False


def try_all(groups, function, seconds, chance):
    """Do these groups of jobs until the time is over, one of each group after the other. Returns the problems and three numbers."""
    end, count, promised, problems = time.monotonic() + seconds, 0, 0, collections.Counter()
    for group in groups:
        chance.shuffle(group)
    waiting = [job for place in range(max(map(len, groups))) for job in (group[place] for group in groups if place < len(group))]
    total = len(waiting)
    with ProcessPoolExecutor() as pool:
        while waiting and time.monotonic() < end:
            now, waiting = waiting[:400], waiting[400:]
            for problem, said in pool.map(function, now, chunksize=10):
                count, promised = count + 1, promised + said
                if problem:
                    problems[problem] += 1
    for problem in list(problems)[:int(os.environ.get("SHOW", 20))]:
        print(problem)
    return problems, count, total, promised


def main():
    """meanwhile.py [seconds] [seed]"""
    seconds, chance = float((sys.argv[1:] or [60])[0]), random.Random(int((sys.argv[2:] or [0])[0]))
    jobs = {}
    for command in COMMANDS:
        problem, said, steps = attempt(command)
        assert said and not problem, f"{command} doesn't work even if nothing changes: {problem}"
        # Every line of the program the first time, the last time and once in between.
        places = collections.defaultdict(list)
        for number, line in enumerate(steps.lines):
            places[line].append(number)
        for name in names(command):
            jobs[command, name] = [(command, name, at) for found in places.values() for at in {found[0], found[-1], chance.choice(found)}]
    problems, count, total, promised = try_all(list(jobs.values()), one, seconds, chance)
    kinds = collections.Counter(re.sub(r" before step.*?(?=[A-Z]{3}|continues|Traceback)", ": ", problem.split("\n")[0]) for problem in problems)
    print(f"{'FAIL' if problems else 'PASS'} meanwhile: {count:,} of {total:,} changes at different moments, {len(jobs)} kinds. What the program "
          f"promised was still true in {promised:,}.", *(f"\n  {times}x {kind}" for kind, times in kinds.most_common()))
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
