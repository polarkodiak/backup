"""Provoke every refusal in backup.py. This test fails if the program has one that nothing here has ever seen.

Each case starts with a good backup, changes one thing, and names the words that must appear. The programs that
rrbackup starts are simulated, as in model.py."""
import ast
import contextlib
import datetime
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
import unicodedata
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model
import fixture
from fixture import companion
from model import HETZNER, HOSTBRR, b

SOURCE = Path(b.__file__).read_text() if getattr(b, "__file__", None) else (Path(__file__).resolve().parents[1] / "backup.py").read_text()
SEEN = set()
REAL_REQUIRE, REAL_STOP = b.require, b.Stop.__init__


def require(condition, message):
    if not condition:
        SEEN.add(sys._getframe(1).f_lineno)
    REAL_REQUIRE(condition, message)


def stopped(self, *args, **kwargs):
    SEEN.add(sys._getframe(1).f_lineno)
    REAL_STOP(self, *args, **kwargs)


def refusals():
    """The first and last line of everything that can refuse something."""
    for node in ast.walk(ast.parse(SOURCE)):
        name = getattr(getattr(node, "func", None), "id", None)
        if name in ("require", "Stop") and isinstance(node, ast.Call):
            yield node.lineno, node.end_lineno


@contextlib.contextmanager
def case(provider=HETZNER, backups=1):
    """A world with this many good backups. Afterwards nothing may have been called complete or changed in secret."""
    with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as base:
        story = model.Story(1, base)
        w = story.w
        w.provider, w.login = provider, "u123456-sub1" if provider is HETZNER else "abcd1234"
        w.mac = w.macs[0]
        w.online_rows = lambda: b.Box.snapshots(SimpleNamespace(
            restic=lambda *args: w.restic(args[0], *args[1:], *(w.online.rows if args[0] == "snapshots" else ()))[1])).values()
        with model.simulated(w):
            if backups is not None:
                story.act(w.mac, "start")
                for _ in range(backups):
                    story.act(w.mac, "backup", value=w.mac.values[-1])
            w.story = story

            def stops(text, *words, status=1, mac=w.mac, unchanged=True, restored=False, **answers):
                before = story.everything(mac)
                output, code, _ = w.command(mac, text, **dict(dict(value=(w.mac.values or [""])[-1]), **answers))
                for word in words:
                    assert word in output, (text, word, output)
                assert code == status and ("COMPLETE. " in output) == restored and "VERIFIED" not in output, (code, output)
                assert not unchanged or story.everything(mac) == before, (text, output)
                return output
            w.stops = stops
            yield w


def refuses(words, function, *args, **kwargs):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            function(*args, **kwargs)
    except b.Stop as problem:
        assert words in str(problem), (words, problem)
    else:
        raise AssertionError("no refusal: " + words)


def setup():
    for provider in (HETZNER, HOSTBRR):
        with case(provider, None) as w:
            w.stops("start", "Type Hetzner or HostBrr", **{"where": "Dropbox"})
            for login in ("", "u1 2", "../x", "u123456;", "u123456"[:0] + "ü"):
                w.stops("start", "Expected the", login=login)
            for name in ("", ".", "..", "a/b", "a\\b", "Photos*", "Photo?", "[a]", "a\nb"):
                w.stops("start", "exactly as Finder shows it", drive=name)
            w.stops("start", "No drive named", drive="Photo")
            for answer in ("", "new", "yes"):
                w.stops("start", "Nothing was changed", new=answer)
            for text in ("backup", "check", "records", "compare --offline"):
                w.stops(text, "no backup set up")
    with case(HETZNER, None) as w:
        # Another file is in the directory, or a backup that this Mac doesn't know.
        with patch.object(w, "rclone", lambda args, real=w.rclone: (0, b'[{"Name": "x", "Path": "x", "IsDir": false}]', b"")
                          if args[0] == "lsjson" and not args[1].endswith(".ssh") else real(args)):
            w.stops("start", "already holds other files")
        # An entry of which nobody can say what it is. It could be a folder with SSH keys.
        for answer in (b'{}', b'[1]', b'[{"Name": "x", "Path": "x"}]', b'[{"Name": "x", "Path": "x", "IsDir": "true"}]', b'[{"Name": "", "Path": "x", "IsDir": true}]',
                       b'[{"Name": "x", "IsDir": true}]', b'[{"Name": null, "Path": "x", "IsDir": true}]'):
            with patch.object(w, "rclone", lambda args, real=w.rclone: (0, answer, b"") if args[0] == "lsjson" and not args[1].endswith(".ssh") else real(args)):
                w.stops("start", "isn't clear")
        w.online.empty = False
        w.stops("start", "already holds a backup")
        w.online.empty = True
        # The first test fails in every possible way. Setup can be finished later.
        w.online.names = ["x/0", "config"]
        w.stops("start", "STOP", unchanged=False)
        w.stops("backup", "Setup was interrupted")
        for names in (["restic/config"], ["x/0", "x/keys/1"], []):
            w.online.names, w.online.starts = names, b"RCLONE\0\0" * len(names)
            w.stops("start", "not encrypted", unchanged=False)
        w.online.names, w.online.starts = ["x/0"], b"RCLONE\0\1"
        w.stops("start", "STOP", unchanged=False)
        w.online.starts = b"RCLONE\0\0"
        w.meanwhile["restore"] = lambda: [path.write_bytes(b"other") for path in w.mac.root.rglob("Unfinished-*/*") if path.is_file()]
        w.stops("start", "NOT EVERYTHING IS AS IN THE BACKUP", unchanged=False)

        def other_contents():
            """Nothing but the contents shows this change. So setup compares them itself, because it knows what they have to be."""
            for path in [path for path in w.mac.root.rglob("Unfinished-*/*") if path.is_file()]:
                old = path.stat()
                path.write_bytes(bytes(old.st_size))
                os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
        w.meanwhile["restore"] = other_contents
        w.stops("start", "The restored test file differs", unchanged=False)
        w.meanwhile["backup"] = lambda: w.online.damaged.add("x")
        w.stops("start", "STOP", unchanged=False)
        w.online.damaged.clear()
        w.meanwhile["backup"] = lambda: w.online.rows.clear()
        w.stops("start", "STOP", unchanged=False)
        w.unreadable = {""}
        with patch.object(w, "store", lambda args, real=w.store: (3, *real(args)[1:])):
            w.stops("start", "STOP", unchanged=False)
        w.unreadable = set()
        kept, w.online.empty = w.online.repository, True
        w.stops("start", "What setup created online is gone")
        w.online.empty, w.online.repository = False, "e" * 64
        w.stops("start", "different backup than the one setup created")
        w.online.repository = kept
        w.online.add(dict(time="2026-01-01T10:00:00Z", hostname="rrbackup", paths=["/Volumes/Photos"], tags=["drive"]), {})
        w.stops("start", "already holds backups of a drive")
        w.online.rows.clear()
        assert "SETUP COMPLETE" in w.command(w.mac, "start")[0]


def records():
    with case(backups=2) as w:
        path, good, value = w.mac.root / "state.json", (w.mac.root / "state.json").read_bytes(), w.mac.values[-1]
        for text in ("backup", "check"):
            for wrong in ("", "0" * 64, value[:-1], value + "0"):
                w.stops(text, "not the SHA-256", value=wrong)
        w.stops("records", "not the SHA-256", just_saved="0" * 64)
        w.stops("records", "Choose a different one", just_saved=value, records="Photos")
        w.stops("start", "Setup is already complete")
        w.stops("reconnect", "already has a backup set up")
        state = json.loads(good)
        row = state["snapshots"][-1]
        for change in (dict(format=3), dict(format="2"), dict(snapshots={}), dict(uuid=1), dict(login="u1"), dict(source="/tmp/x"), dict(source=str(w.volumes / "..")),
                       dict(source=str(w.volumes)), dict(repository="x"), dict(repository=None), dict(provider="x"), dict(provider=[]), dict(login=None),
                       dict(snapshots=[row, row]), *(dict(snapshots=[dict(row, **odd)]) for odd in (
                           dict(id="A" * 64), dict(id="a" * 63), dict(id=1), dict(kind="x"), dict(time="now"), dict(time="2026-01-01 10:00\n"),
                           dict(unread=-1), dict(unread=True), dict(unread=None), dict(status_id=None), dict(status_id="x"), dict(unread="0")))):
            path.write_text(json.dumps(dict(state, **change)))
            w.stops("backup", "records in", "damaged")
        # The value fits a file that isn't an inventory.
        for text, words in (("[]", "not the SHA-256"), ("{", "not the SHA-256"), ("null", "not the SHA-256"),
                            (json.dumps(dict(state, snapshots=[])), "records are damaged")):
            path.write_bytes(good)
            (w.mac.root / "shown.json").write_text(text)
            w.stops("backup", words, value=b.digest(text.encode()))
        path.write_bytes(good)
        (w.mac.root / "shown.json").write_bytes(good)
        # Other people must not be able to read or replace the records.
        for change, undo in ((lambda: path.chmod(0o644), lambda: path.chmod(0o600)), (lambda: path.chmod(0o620), lambda: path.chmod(0o600))):
            change()
            w.stops("list", "unexpected ownership, permissions or type")
            undo()
        path.rename(path.with_name("real"))
        path.symlink_to("real")
        w.stops("list", "unexpected ownership, permissions or type")
        path.unlink()
        path.mkdir(mode=0o700)
        w.stops("list", "unexpected ownership, permissions or type")
        path.rmdir()
        path.with_name("real").rename(path)
        with patch.object(b.os, "getuid", lambda: 12345):
            refuses("unexpected ownership", b.private, path)
        refuses("unexpected ownership", b.private, path, directory=True)
        # The copy on the stick isn't what was written, or the stick is another one by then.
        write = b.write_private
        with patch.object(b, "write_private", lambda place, data: write(place, data + b"x" * (place.parent.name == "Records"))):
            w.stops("records", "The copy is not right", just_saved=value, unchanged=False)
        shutil.rmtree(w.volumes / "Records")
        (w.volumes / "Records").mkdir()
        w.log.clear()
        drive = w.drives.known["Records"]
        ids, device = drive.uuid, drive.device

        def swapped(place, data):
            write(place, data)
            drive.uuid = "other"
        with patch.object(b, "write_private", swapped):
            w.stops("records", "The copy is not right", just_saved=value, unchanged=False)
        drive.uuid = ids
        # Two volumes on one device get lost together. That is also so while the other one is locked, or not connected in Finder.
        drive.device = w.drives.known["Photos"].device
        w.stops("records", "Both are on the same physical drive", just_saved=value)
        w.drives.known["Photos"].listed["Locked"] = True
        w.stops("records", "Both are on the same physical drive", just_saved=value)
        w.drives.known["Photos"].listed.clear()
        drive.device = device
        w.drives.devices[device]["BusProtocol"] = "Disk Image"
        w.stops("records", "disk image", just_saved=value)
        w.drives.devices[device].clear()
        name, = (w.volumes / "Records").iterdir()
        name.rename(w.base / "elsewhere")
        name.symlink_to(w.base / "elsewhere")
        w.stops("records", "The copy is not right", just_saved=value)
        name.unlink()
        # Without the drive that is backed up, nothing shows that the stick is another device. That is said, not passed over.
        sure, unsure = "It is on another device than your files", "INVENTORY SAVED, BUT NOT COMPARED WITH YOUR DRIVE"

        def saved(*there, lacks=()):
            output, status, _ = w.command(w.mac, "records", just_saved=value)
            assert not status and all(text in output for text in there) and not any(text in output for text in lacks), output
        saved("INVENTORY SAVED as ", sure, lacks=("NOT COMPARED",))
        photos = w.drives.known["Photos"]
        uuid, listed = photos.uuid, w.drives.containers
        photos.uuid = "another drive with the same name"
        saved(unsure, "Photos isn't connected", lacks=(sure,))
        photos.uuid = uuid
        w.source.rename(w.volumes.parent / "away")
        del w.drives.known["Photos"]
        saved(unsure, lacks=(sure,))
        (w.volumes.parent / "away").rename(w.source)
        # It is connected, by this name or another one, but not in the list of macOS that says on which device it is.
        for name in ("Photos", "Renamed"):
            w.drives.known[name] = photos
            if name != "Photos":
                w.source.rename(w.volumes / name)
            with patch.object(w.drives, "containers", lambda: [box for box in listed() if photos.volume not in str(box)]):
                w.stops("records", "doesn't say which device holds this drive", just_saved=value, unchanged=False)
            del w.drives.known[name]
        (w.volumes / "Renamed").rename(w.source)
        # A folder that another computer shares is no drive, so macOS knows nothing about it.
        (w.volumes / "Shared").mkdir()
        saved(unsure, lacks=(sure,))
        w.drives.known["Photos"] = photos
        saved("INVENTORY SAVED as ", sure)


def backing_up():
    def later(w, *tags, paths=None, host="rrbackup"):
        return w.online.add(dict(time="2026-12-25T13:00:00Z", hostname=host, paths=paths or [str(w.source)], tags=list(tags)), {})

    def drop(w, sid):
        del w.online.rows[sid]
    for answer in ("", "mine", "yes"):
        with case() as w:
            later(w, "drive")
            w.stops("backup", "holds some that this Mac has no record of", "Nothing was changed", mine=answer)
    for answer in ("", "right", "yes"):
        with case() as w:
            w.clock += datetime.timedelta(days=-3)
            w.stops("backup", "this Mac's clock says", "Nothing was changed", right=answer)
    for act, words, unchanged in (
            (lambda w: w.online.rows.pop(w.online.ever[0]), "backups are missing", True),
            (lambda w: drop(w, w.online.notes(w.online.ever[0])[0]), "changed or deleted", True),
            (lambda w: setattr(w.online, "repository", "d" * 64), "different backup than the one set up here", True),
            (lambda w: later(w, "drive", paths=["/Volumes/Other"]), "not backups of your drive", True),
            (lambda w: later(w, "drive", host="x"), "not backups of your drive", True),
            (lambda w: later(w, "x"), "not backups of your drive", True),
            (lambda w: w.swap("Photos"), "Nothing was changed", True),
            (lambda w: w.source.rename(w.source.with_name("Away")), "No drive named", True),
            (lambda w: w.meanwhile.update(cat=lambda: w.swap("Photos")), "The drive changed", True),
            (lambda w: w.meanwhile.update(backup=lambda: w.swap("Photos")), "The drive changed", False),
            (lambda w: w.meanwhile.update(backup=lambda: drop(w, w.online.ever[-1])), "not listed online as expected", False),
            (lambda w: w.meanwhile.update(backup=lambda: w.online.rows[w.online.ever[-1]].update(hostname="x")), "not listed online as expected", False),
            (lambda w: w.meanwhile.update(backup=lambda: later(w, "drive")), "appeared or disappeared online meanwhile", False),
            (lambda w: w.meanwhile.update(check=lambda: later(w, "drive")), "appeared or disappeared online meanwhile", False),
            (lambda w: w.meanwhile.update(check=lambda: w.meanwhile.update(backup=lambda: w.online.rows.popitem())), "Could not confirm the backup", False),
            (lambda w: w.meanwhile.update(check=lambda: w.meanwhile.update(backup=lambda: drop(w, w.online.notes(w.online.ever[0])[0]))),
             "changed or deleted", False),
            (lambda w: w.online.damaged.add("x"), "failed its check", False),
            (lambda w: [shutil.rmtree(w.source), w.source.mkdir()], "holds no files", False)):
        with case() as w:
            act(w)
            w.stops("backup", words, unchanged=unchanged, replaced="", mine="MINE")
    with case() as w:  # The new backup has the ID of an old one.
        with patch.object(w, "store", lambda args, real=w.store: (0, real(args)[1].replace(
                w.online.ever[-1].encode(), w.online.ever[0].encode()), b"")):
            w.stops("backup", "not listed online as expected", unchanged=False)
    with case() as w:  # restic couldn't use the date, so another backup is still the newest.
        w.clock += datetime.timedelta(days=-3)
        with patch.object(b, "later_date", lambda before: None):
            w.stops("backup", "another one has a later date", unchanged=False)
    for status, answer, words in ((1, b"", "did not finish"), (0, b"", "did not finish"), (0, b'{"message_type": "summary"}\n', "did not finish"),
                                  (12, b'{"message_type": "summary", "snapshot_id": "x"}\n', "did not finish")):
        with case() as w, patch.object(w, "store", lambda args: (status, answer, b'{"message_type": "exit_error", "message": "quota"}\n')):
            w.stops("backup", words, "quota")
    # Items that could not be read make a backup incomplete, however restic reports them.
    error = b'{"message_type": "error", "during": "%s", "item": "/x", "error": {"message": "denied"}}\n'
    for stderr, status, count in ((error % b"archival", 3, 1), (b"something\n", 3, 1), (error % b"scan" + b"x\n", 3, 1), (error % b"scan", 0, 0)):
        with case() as w:
            real, calls = w.store, []

            def store(args):
                calls.append(args)
                return (status, real(args)[1], stderr) if len(calls) == 1 else real(args)
            with patch.object(w, "store", store):
                output, code, _ = w.command(w.mac, "backup", value=w.mac.values[-1])
            assert code == (3 if count else 0) and (f"The {count:,} item" in output) == bool(count), output
            assert ("BACKUP COMPLETE" in output) != bool(count) and w.online.note(w.online.ever[-1])[1] == count, output
    # Whatever changed on the drive meanwhile makes a backup incomplete as well. Finder's own files and what was deleted don't.
    def another(w):
        (w.base / "Volumes/Inner").mkdir()
        real = b.Path.lstat
        w.patches.enter_context(patch.object(b.Path, "lstat", lambda self: SimpleNamespace(st_dev=-1, st_mode=0o40755) if self == w.source / "Trips" else real(self)))

    def forbidden(w, name, function):
        real = getattr(b.os, name)

        def act(path, *args, **options):
            if Path(path) == w.source / "Trips":
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **options)
        w.patches.enter_context(patch.object(function[0], function[1], act))
    for change, found in ((lambda w: (w.source / "two.txt").write_text("2"), "two.txt\tchanged while the backup ran"), (lambda w: (w.source / "new").write_text("2"), "new\tchanged"),
                          (lambda w: (w.source / "two.txt").rename(w.source / "Trips/2"), "Trips/2\tchanged"), (lambda w: (w.source / "new").mkdir(), "new\tchanged"),
                          (lambda w: (w.source / "link").symlink_to("two.txt"), "link\tchanged"), (lambda w: (w.source / "Trips/.Trashes").mkdir(), "Trips/.Trashes\tchanged"),
                          (lambda w: forbidden(w, "listdir", (b.os, "listdir")), "Trips\tcan't be read now (Permission denied)"),
                          (lambda w: forbidden(w, "lstat", (b.Path, "lstat")), "Trips\tcan't be read now (Permission denied)"),
                          (another, "Trips\tis another drive that is connected inside this one"), (lambda w: (w.source / "two.txt").unlink(), None),
                          (lambda w: (w.source / ".DS_Store").write_text("x"), None), (lambda w: (w.source / "Trips/.DS_Store").write_text("x"), None),
                          (lambda w: (w.source / ".Trashes/x").write_text("x"), None), (lambda w: (w.source / ".fseventsd").mkdir(), "")):
        with case() as w, contextlib.ExitStack() as w.patches:
            if found == "":
                continue  # restic was told to leave it out before it was there. model.py and mac.py have it from the start.
            w.meanwhile["backup"] = lambda: change(w)
            output, code, _ = w.command(w.mac, "backup", value=w.mac.values[-1])
            w.patches.close()
            assert (code, "BACKUP COMPLETE" in output, "INCOMPLETE. " in output) == ((3, False, True) if found else (0, True, False)), (found, output)
            assert w.online.note(w.online.ever[-1])[1] == (1 if found else 0) and (not found or found in (w.mac.root / "unread.txt").read_text()), output
    with case() as w:  # What restic couldn't read keeps restic's reason, although it isn't in the backup.
        w.unreadable = {"two.txt"}
        output, code, _ = w.command(w.mac, "backup", value=w.mac.values[-1])
        assert code == 3 and (w.mac.root / "unread.txt").read_text() == f"{w.source}/two.txt\tdenied\n", output
        w.unreadable = set()
    with case() as w:  # Older records that can't be read are named, in every command that looks at them, and nothing else is.
        output = w.command(w.mac, "check", value=w.mac.values[-1])[0]
        assert "NOTE" not in output and "FULL CHECK COMPLETE" in output, output
        aside = w.mac.root.with_name("rrbackup-old-2026-12-24-120000")
        aside.mkdir()
        (aside / "state.json").write_text("{")
        for text in ("check", "backup"):
            output = w.command(w.mac, text, value=w.mac.values[-1])[0]
            assert f"NOTE: these older records can't be read, so they can't show whether a backup is missing:\n  {aside}/state.json\n" in output, output
    # One look takes a while. Something can change right after it was looked at, or move to a folder that was.
    for change in (lambda w: (w.source / "two.txt").write_text("2"), lambda w: (w.source / "two.txt").rename(w.source / "Trips/2"), lambda w: (w.source / "Trips/new").write_text("x")):
        with case() as w:
            look, looks = b.Box.different, []

            def different(*args):
                looks.append(look(*args))
                if len(looks) == 1:
                    change(w)
                return dict(looks[-1])
            with patch.object(b.Box, "different", different):
                output, status, _ = w.command(w.mac, "backup", value=w.mac.values[-1])
            assert status == 3 and "INCOMPLETE. " in output and "changed while the backup ran" in output and "BACKUP COMPLETE" not in output, output
            assert len(looks) == 2 and not looks[0], looks
    for answer in (b"{\n", b"5\n", b'{"message_type": "node"}\n', b'{"message_type": "node", "path": "%s/a", "type": "file"}\n'):
        with case() as w, patch.object(w, "listing", lambda *args: (0, answer % os.fsencode(w.source) if b"%s" in answer else answer, b"")):
            w.stops("backup", "doesn't understand", unchanged=False)
    with case() as w:  # Even the note itself must be stored without errors.
        real, calls = w.store, []

        def store(args):
            calls.append(args)
            return (3 if len(calls) == 2 else 0, *real(args)[1:])
        with patch.object(w, "store", store):
            w.stops("backup", "Could not confirm the backup", unchanged=False)
    many = {f"/x/{i}\n": "denied\t" for i in range(25)}
    with tempfile.TemporaryDirectory() as root, patch.object(b, "ROOT", Path(root)), contextlib.redirect_stdout(io.StringIO()) as out:
        b.report_unread(many)
        lines = (Path(root) / "unread.txt").read_text().splitlines()
        assert len(lines) == 25 and "and 5 more" in out.getvalue() and "/x/19" in out.getvalue() and "/x/20" not in out.getvalue(), out.getvalue()
        b.report_unread(dict(list(many.items())[:20]))
        assert out.getvalue().count(" more. The full list") == 1


def disputed():
    """Records that nothing proves know more than the ones that the person's value proves. They never stop anything for good,
    but nothing is called complete then."""
    def older(w, change):
        """This Mac goes on with records that fit what is online. Those that were set aside know more."""
        aside = w.mac.root.with_name("rrbackup-old-2026-12-24-120000")
        w.mac.root.rename(aside)
        w.mac.root.mkdir(mode=0o700)
        change(w)
        for path in aside.glob("*.json"):
            if path.name != "state.json":
                path.unlink()
        raw = b.packed(dict(json.loads((aside / "state.json").read_text()), snapshots=[b.entry(row) for row in w.online_rows()]))
        b.write_private(w.mac.root / "state.json", raw)
        w.mac.values.append(b.digest(raw))
        return aside

    def deleted(w):
        for sid in w.online.notes(w.online.ever[-1]) + [w.online.ever[-1]]:
            del w.online.rows[sid]
    for change, words in ((deleted, "missing from the online backup"), (lambda w: w.online.rows.pop(w.online.notes(w.online.ever[0])[0]), "changed or deleted")):
        with case(backups=2) as w:
            aside = older(w, change)
            for answer in ("", "anyway", "yes"):
                w.stops("backup", words, "Nothing was changed. See 'Backups are missing'", anyway=answer)
            for text in ("check", "check --continue"):
                if "--continue" in text:
                    w.meanwhile["check"] = lambda: w.online.damaged.add("x")
                    w.stops("check", words, "This part failed", unchanged=False)
                    w.online.damaged.clear()
                output = w.stops(text, words, "DATA CHECKED, BUT BACKUPS ARE MISSING OR CHANGED", status=3, unchanged=False)
                assert ("Only 1 of 2 parts were read just now" in output) == ("--continue" in text) and "FINISHED" not in output, output
                assert not [name for name in ("checked.txt", "check.json") if (w.mac.root / name).exists()]
            w.unreadable = {"two.txt"}
            output, status, _ = w.command(w.mac, "backup", value=w.mac.values[-1], anyway="ANYWAY")
            assert status == 3 and all(text in output for text in (words, "\nINCOMPLETE. Backup ", "Older backups are missing or were changed")), output
            w.unreadable = set()
            output = w.stops("backup", words, "BACKED UP, BUT OLDER BACKUPS ARE MISSING OR CHANGED", status=3, unchanged=False, anyway="ANYWAY")
            sid, number = w.online.ever[-1], len(w.online.drives())
            assert f"Write this line in your record:\n  Backup {number}  " in output and f"ID {sid[:8]}\n" in output, output
            # Another backup's records are no evidence, and neither is anything that isn't a list of backups.
            state = json.loads((aside / "state.json").read_text())
            for other in (dict(state, repository="e" * 64), dict(state, snapshots=[]), dict(state, format=9), [], None, "x"):
                (aside / "state.json").write_text(json.dumps(other))
                output = w.command(w.mac, "backup", value=w.mac.values[-1])[0]
                assert "BACKUP COMPLETE" in output and "WARNING" not in output, output
            (aside / "state.json").write_text("{")
            assert "BACKUP COMPLETE" in w.command(w.mac, "backup", value=w.mac.values[-1])[0]
            (aside / "state.json").unlink()
            (aside / "state.json").mkdir()
            assert "FULL CHECK COMPLETE" in w.command(w.mac, "check", value=w.mac.values[-1])[0]
    # Only records that know more are kept, each once.
    with case(backups=2) as w:
        assert not list(w.mac.root.glob("kept-*"))
        with patch.object(b, "ROOT", w.mac.root):
            full = (w.mac.root / "state.json").read_bytes()
            less = b.packed(dict(json.loads(full), snapshots=json.loads(full)["snapshots"][:-1]))
            for name, count in (("shown.json", 1), ("showing.json", 1), ("shown.json", 1)):
                b.replace_records(name, less)
                b.replace_records(name, full)
                kept = list(w.mac.root.glob("kept-*"))
                assert len(kept) == count and kept[0].read_bytes() == full and (w.mac.root / name).read_bytes() == full
            assert kept[0].stat().st_mode & 0o77 == 0


def checking():
    for act, words in ((lambda w: w.online.rows.pop(w.online.ever[0]), "backups are missing"),
                       (lambda w: w.online.add(dict(time="2026-12-25T13:00:00Z", hostname="x", paths=["/x"], tags=[]), {}), "run: rrbackup backup"),
                       (lambda w: w.online.rows.pop(w.online.notes(w.online.ever[0])[0]), "changed or deleted"),
                       (lambda w: w.meanwhile.update(check=lambda: w.online.rows.pop(w.online.ever[0])), "backups are missing"),
                       (lambda w: w.meanwhile.update(check=lambda: w.online.packs.append("new")), "The stored data changed during the check"),
                       (lambda w: w.online.damaged.add("x"), "This part failed")):
        with case() as w:
            act(w)
            w.stops("check", words, unchanged=False)
            assert not (w.mac.root / "checked.txt").exists()
    for change, fine in ((lambda w: None, True), (lambda w: w.online.packs.append("new"), False), (lambda w: setattr(b, "PARTS", 3), False),
                         (lambda w: [note.write_text(note.read_text().replace(today, old)) for note in [w.mac.root / "check.json"]], False),
                         (lambda w: [note.write_text(note.read_text().replace(today, soon)) for note in [w.mac.root / "check.json"]], False),
                         (lambda w: (w.mac.root / "check.json").write_text("[]"), False), (lambda w: (w.mac.root / "check.json").chmod(0o644), False),
                         (lambda w: (w.mac.root / "check.json").unlink(), False)):
        with case() as w:
            today, old, soon = ((datetime.date.today() + datetime.timedelta(days=days)).isoformat() for days in (0, -31, 1))
            w.stops("check --continue", "no recent interrupted check")
            w.meanwhile["check"] = lambda: w.online.damaged.add("x")  # Between the first part and the second.
            w.stops("check", "This part failed", "rrbackup check --continue", unchanged=False)
            w.online.damaged.clear()
            change(w)
            with patch.object(b, "datetime", datetime):
                if not fine:
                    w.stops("check --continue", "no recent interrupted check")
                    continue
                output = w.command(w.mac, "check --continue", value=w.mac.values[-1])[0]
            assert "CHECK FINISHED IN SEVERAL RUNS" in output and "FULL CHECK COMPLETE" not in output and "Part 1 of 2 was read on" in output, output
    with case() as w:
        output, status, _ = w.command(w.mac, "check --data-only")
        assert not status and "DATA CHECKED" in output and "FULL CHECK" not in output and "doesn't prove" in output
        assert not (w.mac.root / "checked.txt").exists()
        w.online.rows.pop(w.online.ever[0])
        output, status, _ = w.command(w.mac, "check --data-only")
        assert not status and "missing from the online backup" in output and "DATA CHECKED" in output, output
    with case() as w, patch.object(b.Box, "visible", Mock(side_effect=b.Stop("is damaged"))):  # In the very first part, nothing was noted yet.
        w.stops("check", "is damaged", unchanged=False)
    # What was read before damage was found, or before a new check began, doesn't count later.
    for later in ("damage", "a new check"):
        with case() as w:
            w.meanwhile["check"] = lambda: w.online.damaged.add("x")
            w.stops("check", "This part failed", unchanged=False)
            if later == "damage":
                with patch.object(b.Box, "visible", Mock(side_effect=b.Stop("is damaged"))):
                    w.stops("check --continue", "Part 1 of 2 was read on", "is damaged", unchanged=False)
            else:
                w.stops("check", "This part failed", unchanged=False)
            w.online.damaged.clear()
            w.stops("check --continue", "no recent interrupted check")


def restoring():
    with case(backups=2) as w:
        for number in ("0", "3", "x", "-1", "1.0", "\u00b2"):
            w.stops("restore", "no backup with that number", number=number, newest=number)
        for path in ("Trips", "/Trips/../two.txt", "/..", "x"):
            w.stops("restore", "must start with /", path=path)
        for path in ("/Nope", "/two.txt/x", "/TWO.txt", "/two.tx?", "//two.txt", "/./two.txt"):
            w.stops("restore", "Nothing in this backup matches", path=path)
        w.stops("restore", "Leave out", path=str(w.source / "two.txt"))
        w.stops("restore", "exactly as rrbackup find shows it", path="/a\\b")
        for place in ("", ".", "..", "Spare/x", "Spare*", "Spare?", "[Spare]", "a\\b"):
            w.stops("restore", "exactly as Finder shows it", target=place)
        w.stops("restore", "No drive named", target="spare 2")
        w.stops("restore", "That is the drive you back up", target="Photos")
        with patch.object(b, "filevault_on", lambda: False):
            w.stops("restore", "FileVault is off", target="THIS MAC")
        home = w.base / "home"
        home.mkdir()
        with patch.object(b.Path, "home", lambda: home):
            output, status, _ = w.command(w.mac, "restore", target="THIS MAC", newest="")
        assert not status and str(home) in output, output
        # A home folder on another disk. /dev is one on every system, and only a Mac has /Users.
        real = b.Path.stat
        with patch.object(b.sys, "platform", "darwin"), patch.object(b.Path, "home", lambda: Path("/dev")), \
             patch.object(b.Path, "stat", lambda self, **options: real(Path("/") if str(self) == "/Users" else self, **options)):
            w.stops("restore", "not on this Mac's own disk", target="THIS MAC")
        with patch.object(b.shutil, "disk_usage", lambda place: SimpleNamespace(free=1)):
            w.stops("restore", "Not enough space")
            assert not w.command(w.mac, "restore", path="/two.txt", newest="")[1], "one small file needs no space for everything"
        w.meanwhile["ls"] = lambda: w.swap("Spare")
        w.stops("restore", "The drive to restore to changed", unchanged=False)
        assert [path.name[:11] for path in w.spare.iterdir()].count("Unfinished-") == 1
        real, answers = b.inspect_volume, iter(["one", "another"])
        with patch.object(b, "inspect_volume", lambda path: next(answers) if path == w.spare else real(path)):
            w.stops("restore", "The drive to restore to changed")
        w.online.damaged.add("x")
        w.stops("restore", "did not finish cleanly", unchanged=False)
        w.online.damaged.clear()
        # restic ends without an error, but its report is missing, comes twice, isn't a report, or tells of something left out.
        report = b'{"message_type": "summary", "files_restored": 2}'
        for answer in (b"", report * 0 + b"\n", report + b"\n" + report, report[:-1] + b', "files_skipped": 1}',
                       report + b'\n{"message_type": "verbose_status", "action": "unchanged", "item": "/two.txt"}'):
            with patch.object(w, "bring_back", lambda args: (0, answer, b"")):
                w.stops("restore", "doesn't understand" if answer == b"\n" else "did not finish cleanly", newest="", unchanged=False)
        for answer in (b"x", b"5", b"[]", b"{}", b'{"message_type": "verbose_status", "action": "unchanged"}', b'{"message_type": "verbose_status"}', b'{"message_type": "status", "percent_done": "x"}'):
            with patch.object(w, "bring_back", lambda args: (0, answer + b"\n" + report, b"")):
                w.stops("restore", "doesn't understand", newest="", unchanged=False)
        # The report says that all is well, but the folder says otherwise.
        for path, missing in (("", {"/Trips", "/Trips/one.txt", "/two.txt"}), ("/two.txt", {"/two.txt"}), ("/Trips", {"/Trips", "/Trips/one.txt"})):
            with patch.object(w, "bring_back", lambda args: (0, report, b"")):
                output = w.stops("restore", f"{len(missing)} item(s)", "NOT EVERYTHING IS AS IN THE BACKUP", path=path, newest="", unchanged=False)
            assert {line.split("\t")[0] for line in (w.mac.root / "not-restored.txt").read_text().splitlines()} == missing and output.count(": is missing") == len(missing), output
        with patch.object(w, "bring_back", lambda args: (0, report, b"")), patch.object(w, "listing", lambda *args: (0, b"", b"")):
            w.stops("restore", "Nothing was restored", newest="", unchanged=False)
        in_the_way(w)
        for paths in (["/a", "/b"], ["relative"]):
            row = w.online.rows[w.online.ever[-1]]
            kept, row["paths"] = row["paths"], paths
            w.stops("restore", "rrbackup did not make that backup")
            row["paths"] = kept
        w.online.rows[w.online.ever[-1]]["tags"].append("case-sensitive")
        w.stops("restore", "case-sensitive drive")
        with patch.object(b, "case_sensitive", lambda path: True):
            assert not w.command(w.mac, "restore", newest="")[1]
        for pattern in ("", "a\nb", "a\u202eb"):
            w.stops("find", "Type a name to look for", pattern=pattern)
        w.stops("find", "Nothing found", pattern="nothing")
    with case(backups=0) as w:
        for text in ("list", "restore"):
            w.stops(text, "no backups of a drive here yet")


def in_the_way(w):
    """Something else gets into the folder while restic fills it, or changes something there afterwards. restic leaves out what
    belongs in its place, and ends without an error."""
    (w.source / "empty").touch()
    (w.source / "link").symlink_to("two.txt")
    (w.source / "Trips/inside").mkdir()
    (w.source / "Trips/inside/deep.txt").write_text("deep")
    (w.source / "Trips/.DS_Store").write_text("how Finder shows it")
    (w.source / "out").symlink_to("../elsewhere")
    (w.source / "Trips/odd\nname").symlink_to("two\nlines -> x")
    (w.source / "Trips/odd").symlink_to("name")
    (w.source / "Trips/end").symlink_to("break\n")
    # In restic's list, the first of these two looks like the second would if it led to "y".
    (w.source / "Trips/one").symlink_to("x -> y")
    (w.source / "Trips/one -> x").symlink_to("z")
    (w.source / "Trips/up").symlink_to("../two.txt")
    (w.source / "Trips/original").symlink_to(w.source / "two.txt")
    w.command(w.mac, "backup", value=w.mac.values[-1])
    real, target = w.bring_back, lambda: max(w.spare.glob("Unfinished-*"), key=lambda path: path.stat().st_mtime_ns)

    def put(name, text="mine", kind="file"):
        def act():
            path = target() / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(path):
                shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
            path.mkdir() if kind == "folder" else path.symlink_to(text) if kind == "link" else path.write_text(text)
        return act
    out = "was left out, because something else was in its place"
    changed, extra, other = "has another size or date than in the backup", "is not from the backup", "is another kind of item than in the backup"
    leads = "leads somewhere else than in the backup"
    for before, act, path, wrong in (
            (True, put("two.txt"), "", {"/two.txt": out}), (True, put("two.txt", "two"), "/two.txt", {"/two.txt": out}), (True, put("empty", ""), "", {"/empty": out}),
            (True, put("link", "two.txt", "link"), "", {"/link": out}), (True, put("Trips/inside/deep.txt", "DEEP"), "/Trips", {"/Trips/inside/deep.txt": out}),
            (True, put("new"), "", {"/new": extra}), (True, put("Trips/new", kind="folder"), "/Trips/one.txt", {"/Trips/new": extra}),
            (False, put("two.txt", "TWO"), "", {"/two.txt": changed}), (False, put("two.txt", "longer"), "/two.txt", {"/two.txt": changed}),
            (False, put("empty", "x"), "", {"/empty": changed}), (False, put("link", "two.txt"), "", {"/link": other}), (False, put("two.txt", "x", "link"), "", {"/two.txt": other}),
            (False, put("link", "empty", "link"), "", {"/link": leads}), (False, put("link", "two.txt ", "link"), "/link", {"/link": leads}),
            (False, put("Trips/up", "two.txt", "link"), "/Trips", {"/Trips/up": leads}), (False, put("Trips/odd", "name\nmore", "link"), "", {"/Trips/odd": leads}),
            (False, put("Trips/end", "break\n\n", "link"), "", {"/Trips/end": leads}), (False, put("Trips/one -> x", "y", "link"), "", {"/Trips/one": leads, "/Trips/one -> x": leads}),
            (False, put("Trips/odd\nname", "two\nlines", "link"), "", {b.shown("/Trips/odd\nname"): leads}),
            (False, put("empty", kind="folder"), "", {"/empty": other}), (False, put("Trips/inside"), "", {"/Trips/inside": other, "/Trips/inside/deep.txt": "is missing"}),
            (False, lambda: (target() / "two.txt").unlink(), "", {"/two.txt": "is missing"}), (False, put("Trips/.DS_Store", "x", "link"), "", {"/Trips/.DS_Store": other}),
            (False, lambda: (target() / "Trips/one.txt").rename(target() / "one.txt"), "", {"/Trips/one.txt": "is missing", "/one.txt": extra})):
        def bring_back(args):
            if before:
                act()
            answer = real(args)
            return answer if before else [answer, act()][0]
        with patch.object(w, "bring_back", bring_back):
            output = w.stops("restore", "NOT EVERYTHING IS AS IN THE BACKUP", path=path, newest="", unchanged=False)
        listed = dict(line.split("\t") for line in (w.mac.root / "not-restored.txt").read_text().splitlines())
        assert {name: reason for name, reason in listed.items() if name != "/two.txt" or "/two.txt" in wrong} == wrong, (listed, wrong)
        assert not re.search("RESTORE COMPLETE|FILES RESTORED|COPIES KEPT|Your files are in", output) and all(f"  {name}: {reason}\n" in output for name, reason in wrong.items()), output
        assert target().is_dir() and target().stat().st_ino not in {item["inode"] for item in json.loads((w.mac.root / "restored.json").read_text() if (w.mac.root / "restored.json").exists() else "[]")}
        shutil.rmtree(target())
    # Finder may write its own file into any folder that someone opens, and take it away again. That hurts nobody.
    for before, act in ((True, put(".DS_Store")), (True, put("Trips/.DS_Store")), (False, put("Trips/.DS_Store")), (False, put("Trips/inside/.DS_Store")),
                        (False, lambda: (target() / "Trips/.DS_Store").unlink())):
        def bring_back(args):
            if before:
                act()
            answer = real(args)
            return answer if before else [answer, act()][0]
        with patch.object(w, "bring_back", bring_back):
            output, status, _ = w.command(w.mac, "restore", newest="")
        # These links open the originals, so what someone sees there says nothing about the restored files.
        assert not status and "RESTORE COMPLETE" in output and "WARNING: 2 link(s) in this folder lead out of it" in output, output
        assert set((w.mac.root / "links.txt").read_text().splitlines()) == {"/out -> ../elsewhere", f"/Trips/original -> {w.source}/two.txt"}
    assert "lead out of it" not in w.command(w.mac, "restore", path="/two.txt", newest="")[0]
    with patch.object(w, "bring_back", lambda args: [real(args), (target() / "Trips").chmod(0)][0]):
        if os.geteuid():
            w.stops("restore", "NOT EVERYTHING IS AS IN THE BACKUP", "can't be read (Permission denied)", newest="", unchanged=False)
            (target() / "Trips").chmod(0o700)
    assert [w.command(w.mac, "restore", newest="")[1] for _ in range(2)] == [0, 0]


def reconnected_again():
    """Records that already hold something stay as they are, except those whose value was never shown."""
    def cut_off(w):
        """Reconnect on a new Mac, cut off between storing the records and showing their value."""
        new = model.Mac(w.base, "new" + os.urandom(3).hex())
        with patch.object(b, "show_inventory", Mock(side_effect=KeyboardInterrupt)):
            w.stops("reconnect", "interrupted", mac=new, matches="MATCHES", status=130, unchanged=False)
        assert new.state() and not new.values
        return new
    with case() as w:
        new = cut_off(w)
        w.stops("reconnect", "Nothing was changed", mac=new, matches="")
        w.online.repository, kept = "d" * 64, w.online.repository
        w.stops("reconnect", "records are of another backup", mac=new, matches="MATCHES")
        w.online.repository = kept
        # A backup that the unshown records know is gone, or only its note. Another one hides that at first sight.
        sid, = w.online.ever
        note, = w.online.notes(sid)
        for gone, words in (((sid, note), "Stopped because backups are missing"), ((note,), "changed or deleted")):
            rows = {other: w.online.rows.pop(other) for other in gone}
            w.online.add(dict(time="2026-12-25T13:00:00Z", hostname="rrbackup", paths=[str(w.source)], tags=["drive"]), {})
            w.stops("reconnect", words, mac=new, matches="MATCHES")
            del w.online.rows[w.online.ever.pop()]
            w.online.rows.update(rows)
        assert "RECONNECTED" in w.command(new, "reconnect", matches="MATCHES")[0]
        w.stops("reconnect", "already has a backup set up", mac=new, matches="MATCHES")
    # Whatever else is on this Mac isn't replaced, also not if a file of an earlier reconnect is still there.
    with case() as w:
        new = cut_off(w)
        (new.root / "state.json").write_bytes((w.mac.root / "state.json").read_bytes() + b"\n")
        w.stops("reconnect", "already has a backup set up", mac=new, matches="MATCHES")
        (new.root / "unshown.txt").write_text("")
        w.stops("reconnect", "already has a backup set up", mac=new, matches="MATCHES")
    with case() as w:  # Records that recover has just adopted.
        w.command(w.mac, "records", just_saved=w.mac.values[-1])
        path, = (w.volumes / "Records").iterdir()
        new = model.Mac(w.base, "adopted")
        w.command(new, "recover", file=str(path), with_it=w.mac.values[-1], adopt="ADOPT")
        assert (new.root / "state.json").read_bytes() == path.read_bytes()
        w.stops("reconnect", "already has a backup set up", mac=new, matches="MATCHES")


def another_mac():
    with case() as w:
        new = model.Mac(w.base, "new")
        assert "Backup 1  " in w.command(new, "list")[0] and "DATA CHECKED. " in w.command(new, "check --data-only")[0]
        for answer in ("", "matches", "yes"):
            w.stops("reconnect", "Nothing was changed", mac=new, matches=answer)
        w.stops("reconnect", "These backups were made from", mac=new, drive="Spare")
        value = w.mac.values[-1]
        w.command(w.mac, "records", just_saved=value)
        path, = (w.volumes / "Records").iterdir()
        file = dict(mac=new, file=str(path), with_it=value)
        for wrong in ("", "Records/x", str(path) + "x", str(path.parent)):
            w.stops("recover", "There is no such file", **dict(file, file=wrong))
        link = w.base / "link"
        link.symlink_to(path)
        w.stops("recover", "There is no such file", **dict(file, file=str(link)))
        w.stops("recover", "not the SHA-256 of this file", **dict(file, with_it="0" * 64))
        for text in ("{}", json.dumps(dict(json.loads(path.read_text()), snapshots=[]))):
            other = w.base / "other.json"
            other.write_text(text)
            w.stops("recover", "not a complete inventory", mac=new, file=str(other), with_it=b.digest(text.encode()))
        # The note about a backup was stored after this inventory was saved. So the inventory says nothing about the note.
        older = json.loads(path.read_text())
        next(item for item in older["snapshots"] if item["status_id"]).update(status_id=None, unread=None)
        (w.base / "older.json").write_text(json.dumps(older))
        for text, count in ((path, 0), (w.base / "older.json", 1)):
            output = w.command(new, "recover", file=str(text), with_it=b.digest(text.read_bytes()), adopt="", **({"number": "1"} if count else {}))[0]
            assert "Every backup in the inventory is there" in output and (output.count("is newer than this inventory"), output.count("newer than this inventory for 1 of them")) == (count, count), output
        assert not (new.root / "state.json").exists()
        note = w.online.notes(w.online.ever[0])[0]
        kept = w.online.rows.pop(note)
        w.stops("recover", "changed or deleted", **file)
        w.online.rows[note] = kept
        # Something changes online while the person looks at the restored files.
        w.asked["ADOPT"] = lambda: w.online.rows.pop(note)
        w.stops("recover", "changed or deleted", unchanged=False, restored=True, adopt="ADOPT", **file)
        w.online.rows[note] = kept
        row = w.online.rows[w.online.ever[0]]
        w.asked["ADOPT"] = lambda: row.update(time="2020" + row["time"][4:])
        kept, when = row["time"], None
        w.stops("recover", "appeared or disappeared online meanwhile", unchanged=False, restored=True, adopt="ADOPT", **file)
        row["time"] = kept
        w.asked["ADOPT"] = lambda: w.online.add(dict(time="2027-01-01T10:00:00Z", hostname="x", paths=["/x"], tags=[]), {})
        w.stops("recover", "appeared or disappeared online meanwhile", unchanged=False, restored=True, adopt="ADOPT", **file)
        assert not (new.root / "state.json").exists()
        w.stops("recover", "does not match the online backup", **file)
        w.online.rows.popitem()
        for answer in ("", "adopt"):
            output, status, _ = w.command(new, "recover", adopt=answer, **{key: file[key] for key in ("file", "with_it")})
            assert not status and "WARNING" not in output and "Other records know" not in output, output
            assert not (new.root / "state.json").exists()
        output = w.command(new, "recover", adopt="ADOPT", **{key: file[key] for key in ("file", "with_it")})[0]
        assert "continues the backup" in output and (new.root / "state.json").read_bytes() == path.read_bytes(), output
        assert "BACKUP COMPLETE" in w.command(new, "backup", value=value)[0]
        for sid in w.online.notes(w.online.ever[-1]) + [w.online.ever[-1]]:
            del w.online.rows[sid]
        w.online.ever.pop()
        shutil.rmtree(new.root)
        new.root.mkdir(mode=0o700)
        gone = w.online.rows.pop(w.online.ever[0])
        w.stops("recover", "does not match the online backup", **file)
        w.online.rows[gone["id"]] = dict(gone, tags=["test"])
        w.stops("reconnect", "no backups of a drive here yet", mac=new)
        w.online.rows[gone["id"]] = gone
        w.online.add(dict(time="2026-12-25T13:00:00Z", hostname="rrbackup", paths=[str(w.source)], tags=["status", "of-" + "a" * 64, "unread-0"]), {})
        w.stops("reconnect", "are gone, although the notes about them are still there", mac=new, matches="MATCHES")
        assert not (new.root / "state.json").exists()


def rescuing():
    with case(backups=2) as w:
        import copy
        w.stops("rescue", "Found no Hetzner snapshots", main="u123456")
        w.stops("rescue", "Expected the main username", main="u123456-sub1")
        w.snapshots = {"one": copy.deepcopy(w.online), "two": copy.deepcopy(w.online)}
        for folder in ("a b", "../x", "a/../b", "$x"):
            w.stops("rescue", "not a possible directory name", main="u123456", folder=folder)
        for number in ("0", "3", "x", "-1"):
            w.stops("rescue", "no snapshot with that number", main="u123456", snapshot=number)
        # The second snapshot is older than the last backup, and the online backup is gone.
        last = w.online.ever[-1]
        for note in w.snapshots["two"].notes(last) + [last]:
            del w.snapshots["two"].rows[note]
        w.snapshots["two"].ever.remove(last)
        w.online.rows.clear()
        output, status, _ = w.command(w.mac, "rescue", main="u123456", snapshot="1", newest="")
        assert not status and "RESTORE COMPLETE" in output and "That is normal if" not in output, output
        output, status, _ = w.command(w.mac, "rescue", main="u123456", snapshot="2", number="1")
        assert not status and "FILES MAY BE MISSING" in output and "That is normal if you made" in output and "RESTORE COMPLETE" not in output, output
        w.snapshots["one"].repository = "f" * 64
        w.stops("rescue", "Nothing was changed", main="u123456", snapshot="1", other="")
        output, status, _ = w.command(w.mac, "rescue", main="u123456", snapshot="1", other="OTHER", number="2")
        assert not status and "This Mac has no records of this backup" in output, output


def ssh_keys():
    for provider, main in ((HETZNER, "u123456"), (HOSTBRR, "abcd1234")):
        steps = dict(main=main, login=main)
        with case(provider) as w:
            assert "NO SSH KEYS" in w.command(w.mac, "keys", **steps)[0]
            for found, words in (([], None), (["config"], None), (["authorized_keys"], "accepts SSH keys"), ("unreadable", "can't be read"),
                                 (None, "can't be read")):
                w.online.ssh = {"": found}
                if words:
                    w.stops("backup", words, "Nothing was changed")
                    assert "WARNING: This login" in w.command(w.mac, "list")[0]
                else:
                    assert not w.command(w.mac, "backup", value=w.mac.values[-1])[1]
                output, status, _ = w.command(w.mac, "keys", disable="", **steps)
                assert ("NO SSH KEYS" in output) == (not status) == (not words), (found, output)
            w.online.ssh = {"": ["authorized_keys", "config"], b.FOLDER + "/": ["authorized_keys2"], "main": 1}
            w.asked["DISABLE"] = lambda: w.online.ssh[""].append("authorized_keys3")
            w.stops("keys", "These files changed meanwhile", disable="DISABLE", **steps)
            with patch.object(w, "rclone", lambda args, real=w.rclone: (0, b"", b"") if args[0] == "moveto" else real(args)):
                w.stops("keys", "Some SSH keys are still there", disable="DISABLE", **steps)
            # Someone makes new folders all the time, or only once while the others are searched.
            if provider.main:
                real, kept = w.rclone, dict(w.online.ssh)
                for times in (1, 100):
                    left = [times]

                    def restless(args):
                        if args[1:2] == [f"storage:{b.FOLDER}/.ssh"] and left[0]:
                            left[0] -= 1
                            w.online.ssh[f"new{left[0]}/"] = ["authorized_keys"]
                        return real(args)
                    with patch.object(w, "rclone", restless):
                        output = w.stops("keys", *["new0/.ssh/authorized_keys", "Nothing was changed"] if times == 1 else ["keep changing"], disable="", **steps)
                    w.online.ssh = dict(kept)
            assert "NO SSH KEYS" in w.command(w.mac, "keys", disable="DISABLE", **steps)[0]
            assert w.online.ssh[""] == ["config"] and w.online.ssh[b.FOLDER + "/"] == ([] if provider.main else ["authorized_keys2"])


def comparing():
    with case() as w:
        def compare(one, two, *words, status=0, offline=True):
            output, code, _ = w.command(w.mac, "compare" + " --offline" * offline, one=one, two=two)
            assert code == status and all(word in output for word in words), output
            assert ("SAME. " in output) == (not status) == ("Contents SHA-256: " in output), output
            assert ("VERIFIED" in output) == (offline and not status), output
            return output.partition("Contents SHA-256: ")[2].strip()
        def restored():
            output = w.command(w.mac, "restore", newest="")[0]
            return Path(output.split("Your files are in ")[1].splitlines()[0])
        copy = restored().rename(w.spare / "Restored-x")
        compare("Photos", "Photos", "two separate folders", status=1, offline=False)
        compare("Photos", "Photos/Trips", "two separate folders", status=1, offline=False)
        compare("Photos/Trips", "Photos", "two separate folders", status=1, offline=False)
        for one, two in (("Photos/Trips", "Spare/Restored-x"), ("Photos", "Photos/Trips/")):
            compare(one, two, status=1)
        for wrong in ("Photos/nope", "Photos/two.txt", "/nope"):
            compare(wrong, "Spare", "There is no folder", status=1, offline=False)
        # Another folder with the same name, whose files even have the same dates. And a difference that is found twice in a row.
        real = b.differences

        def exchanged(one, two, *args):
            Path(two).rename(w.spare / "Away")
            shutil.copytree(w.spare / "Away", two)
            return real(one, two, *args)
        same = SimpleNamespace(folders={}, left_out=[], recent=[], ahead=set())
        with patch.object(b, "picture", lambda *args: same), patch.object(b, "differences", exchanged):
            compare("Photos", "Spare/Restored-x", "CHANGED DURING THE COMPARISON", f"  {copy}\n", status=1, offline=False)
        shutil.rmtree(copy)
        (w.spare / "Away").rename(copy)
        with patch.object(b, "differences", lambda *args: iter([("can't be read", w.source / "a")] * 2 + [("can't be read", w.source / "b")])):
            compare("Photos", "Spare/Restored-x", "Found 2 difference(s)", status=3, offline=False)
        (w.spare / "link").symlink_to("Restored-x")
        compare("Photos", "Spare/link", "There is no folder", status=1, offline=False)
        compare("Nowhere", "Spare", "No drive named", status=1, offline=False)
        (w.spare / "e1").mkdir()
        (w.spare / "e2").mkdir()
        compare("Spare/e1", "Spare/e2", "no files here to compare", status=1, offline=False)
        with patch.object(b.os.path, "ismount", lambda path: Path(path) == w.source or str(path) == "/"):
            compare("Photos", "Spare", "No drive named", status=1, offline=False)
        spare = w.drives.known["Spare"]
        device, spare.device = spare.device, w.drives.known["Photos"].device
        compare("Photos", "Spare/Restored-x", "same physical drive", status=1)
        spare.device = device
        real, uuid = b.differences, spare.uuid
        with patch.object(b, "differences", lambda *args, **options: [w.swap("Spare"), real(*args, **options)][1]):
            compare("Photos", "Spare/Restored-x", "One of the drives changed", status=1)
        spare.uuid = uuid
        with patch.object(b, "describe_volume", lambda place, real=b.describe_volume: {key: value for key, value in real(place).items() if key != "FilesystemType"}):
            compare("Photos", "Spare/Restored-x", "doesn't say which format", status=1, offline=False)
        # Whatever changes before the end, the result isn't worth anything. All other moments and changes are in meanwhile.py.
        for change in (lambda: (w.source / "two.txt").write_text("two"), lambda: (copy / "new").write_text("x"), lambda: (copy.rename(w.spare / "y"), shutil.copytree(w.spare / "y", copy))):
            def slow(one, two, *args):
                yield from real(one, two, *args)
                if one == w.source:  # It also calls itself, for each folder inside.
                    change()
            with patch.object(b, "differences", slow):
                compare("Photos", "Spare/Restored-x", "CHANGED DURING THE COMPARISON", "start the comparison again", status=1, offline=False)
        shutil.rmtree(w.spare / "y")
        (copy / "new").unlink()
        os.utime(w.source / "two.txt", (copy / "two.txt").stat()[7:9])
        rename = b.os.rename
        with patch.object(b.os, "rename", lambda one, two: (rename(one, two), shutil.copytree(two, w.spare / "z"), shutil.rmtree(two), rename(w.spare / "z", two))):
            seen = w.command(w.mac, "compare --offline", one="Photos", two="Spare/" + restored().name)[0]
            assert "The folder with the copy changed" in seen and "VERIFIED" not in seen, seen
        for folder in w.spare.glob("Verified-*"):
            shutil.rmtree(folder)
        # What isn't compared is named, with a list of everything. Nothing is said about nothing.
        for folder in (w.source, copy):
            (folder / ".DS_Store").write_text(str(folder))
        os.mkfifo(w.source / "pipe")
        os.mkfifo(copy / "pipe")
        seen = compare("Photos", "Spare/Restored-x", "2 file(s) named .DS_Store", "1 folder(s) that macOS keeps for itself: .Trashes (the Trash is .Trashes)", "1 special file(s)", offline=False)
        listed = (w.mac.root / "left-out.txt").read_text().splitlines()
        assert set(listed) == {str(path) for path in (w.source / ".DS_Store", copy / ".DS_Store", w.source / ".Trashes", w.source / "pipe")}, listed
        for path in (w.source / ".DS_Store", copy / ".DS_Store", w.source / "pipe", copy / "pipe"):
            path.unlink()
        shutil.rmtree(w.source / ".Trashes")
        assert "Left out" not in w.command(w.mac, "compare", one="Photos", two="Spare/Restored-x")[0]
        (w.source / ".Trashes").mkdir()
        # Only the folder on the other drive gets the name, and only if rrbackup made it.
        compare("Photos", "Spare", "Give the whole drive", status=1)
        for number, name in enumerate(("mine", "Restored-y", "Part-y", "Unfinished-y", None), 1):
            folder = restored()  # Finder's name doesn't matter. What counts is that rrbackup finished this folder.
            after = folder.name.replace("Restored", "Verified") + f"-{number}" * (number > 1)
            folder = folder.rename(folder.with_name(name)) if name else folder
            compare("Photos", "Spare/" + folder.name, "OFFLINE COPY VERIFIED", f"{after}  on Spare", "2 files")
            assert (w.spare / after).is_dir() and not folder.exists()
        # The same again, and then a folder that only looks like one that rrbackup made.
        compare("Photos", "Spare/" + after, "OFFLINE COPY VERIFIED", f"{after}  on Spare")
        for name in ("Restored-2026-12-25-1200-ab12cd34", "Verified-2026-12-25-1200-ab12cd34", "Part-z", "Unfinished-z", "z"):
            shutil.copytree(w.source, w.spare / name, symlinks=True)
            compare("Photos", "Spare/" + name, "no record that " + name + " is a finished restore", status=1)
            assert (w.spare / name).is_dir()
        shutil.move(w.spare / after, w.spare / "z")
        compare("Photos", "Spare/z/" + after, "no record that", status=1)
        # A restore of one part of a backup, one that didn't finish, and one on another Mac are not in the records either.
        for options in (dict(path="/two.txt"), dict(path="/Trips")):
            output = w.command(w.mac, "restore", newest="", **options)[0]
            compare("Photos", output.split("Your files are in ")[1].splitlines()[0], "no record that", status=1)
        w.online.damaged.add("x")
        output = w.command(w.mac, "restore", newest="")[0]
        w.online.damaged.clear()
        compare("Photos", next(line for line in output.splitlines() if line.startswith(str(w.spare))), "no record that", status=1)
        for text in ("[]", "{", "null", "[1]", "[{}]"):
            (w.mac.root / "restored.json").write_text(text)
            compare("Photos", "Spare/Restored-x", "no record that", status=1)
        # Another drive than the one that is backed up, or another one with the same name for the copy.
        copy = restored()
        photos, kept = w.drives.known["Photos"], w.drives.known["Photos"].uuid
        photos.uuid = "another"
        compare("Photos", "Spare/" + copy.name, "not the drive in this Mac's records", status=1)
        photos.uuid, spare.uuid = kept, "another"
        compare("Photos", "Spare/" + copy.name, "no record that", status=1)
        with patch.object(b.os.path, "ismount", lambda path: str(path) == "/"):
            compare(str(w.source), str(w.spare), "No drive named", status=1, offline=False)
        # Each single change to a copy is found, and a value never stands for anything else than what was compared.
        values = {compare("Photos", "Spare/Restored-x", offline=False)}
        one, two = w.source / "one", w.spare / "two"

        def item(folder, name, kind="file", body="x", when=1e9):
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(body) if kind == "link" else path.mkdir() if kind == "dir" else path.write_text(body)
            if kind == "file":
                os.utime(path, (when, when))
        plain = dict(a=dict(), b=dict(kind="link", body="a"), c=dict(kind="dir"), **{"d/e": dict(), "d/caf\u00e9": dict(body="y")})
        changes = [{name: None} for name in plain if name != "d/e"] + [{"n": dict(kind=kind, body="a")} for kind in ("file", "dir", "link")] + [
            {"a": dict(body="X")}, {"a": dict(body="xx")}, {"a": dict(when=1e9 + 3)}, {"a": dict(kind="link", body="b")}, {"a": dict(kind="dir")},
            {"b": dict(kind="link", body="c")}, {"b": dict(body="a")}, {"c": dict()}, {"d/e": dict(body="Z")}, {"d/caf\u00e9": None, "d/cafe": dict(body="y")}]
        for change in [{}] + changes:
            for first, second in ((plain, dict(plain, **change)), (dict(plain, **change), plain), (dict(plain, **change), dict(plain, **change))):
                for folder, items in ((one, first), (two, second)):
                    shutil.rmtree(folder, ignore_errors=True)
                    for name, options in items.items():
                        if options is not None:
                            item(folder, name if folder == one else unicodedata.normalize("NFD", name), **options)
                same = first == second
                value = compare(str(one), str(two), "SAME" if same else "DIFFERENT. Found ", status=0 if same else 3, offline=False)
                if same and "when" not in str(change):
                    assert change == {} or value not in values, change
                    values.add(value)
        # The end of a large file, something that is neither file nor link nor folder, and macOS's own files.
        for folder in (one, two):
            (folder / "large").write_bytes(b"x" * (9 << 20) + bytes([folder == one]))
            os.utime(folder / "large", (1e9, 1e9))
        assert "large" in w.command(w.mac, "compare", one=str(one), two=str(two))[0]
        for folder in (one, two):
            (folder / "large").unlink()
            os.mkfifo(folder / "pipe")
        assert "SAME. " in w.command(w.mac, "compare", one=str(one), two=str(two))[0]
        (two / "pipe").unlink()
        (two / "pipe").write_text("x")
        assert "a different kind of item: " in w.command(w.mac, "compare", one=str(one), two=str(two))[0]
        for folder in (one, two):
            (folder / "pipe").unlink()
        os.mkfifo(one / "._pipe")
        os.mkfifo(two / "._pipe")
        (one / "._a").write_bytes(companion())
        for format, same in (("apfs", False), ("exfat", True)):
            with patch.object(b, "describe_volume", lambda place, real=b.describe_volume: dict(real(place), FilesystemType=format)):
                output, status, _ = w.command(w.mac, "compare", one=str(one), two=str(two))
                assert (status == 0) == same == ("1 companion file(s)" in output), output
        for path in (one / "._pipe", two / "._pipe", one / "._a"):
            path.unlink()
        # Tags, and the names that say what a folder holds.
        with patch.object(b, "attributes", lambda path: {"tag": path.name.encode()}):
            shutil.rmtree(two)
            shutil.copytree(one, two, symlinks=True)
            compare(str(one), str(two), offline=False)
        with patch.object(b, "attributes", lambda path: {"tag": bytes("/one/" in str(path))}):
            compare(str(one), str(two), "different tags or attributes", status=3, offline=False)
        for kind, words in (("Part", "holds only one part"), ("Unfinished", "did not finish")):
            for name in ("one", "two"):
                place = {"one": one, "two": two}
                place[name] = place[name].rename(place[name].with_name(f"{kind}-1"))
                output = w.command(w.mac, "compare", one=str(place["one"]), two=str(place["two"]))[0]
                assert "SAME. " in output and words in output, output
                place[name].rename(place[name].with_name(name))
        for number in range(60):
            (one / f"only {number}").write_text("x")
        w.command(w.mac, "compare", one=str(one), two=str(two))
        output = w.command(w.mac, "compare", one=str(one), two=str(two))[0]
        assert output.count("missing in the copy") == 50 and len((w.mac.root / "differences.txt").read_text().splitlines()) == 60, output


def words():
    """Every hint appears when it is true, and only then."""
    def says(output, *there, lacks=()):
        for text in there:
            assert text in output, (text, output)
        for text in lacks:
            assert text not in output, (text, output)
        return output

    def known(w, name="state.json"):
        return (w.mac.root / name).read_bytes()
    with case(backups=0) as w:
        def backup(**answers):
            w.clock += datetime.timedelta(hours=1)
            return w.command(w.mac, "backup", **dict(dict(value=w.mac.values[-1]), **answers))[0]
        says(w.command(w.mac, "start")[0], "This Mac is set up", w.mac.values[0])
        says(backup(), "BACKUP COMPLETE", "a full check is due", lacks=("Newest backup so far", "WARNING", "not recorded that yet"))
        assert known(w) == known(w, "shown.json") == known(w, "showing.json") and b.digest(known(w, "before.json")) == w.mac.values[0]
        # Cut off right before and right after the value appears: every value that is on paper by then is accepted.
        write, values = b.write_private, w.mac.values
        for name in ("showing.json", "shown.json"):
            def cut(path, data):
                if path.name == name and name == "shown.json":
                    raise KeyboardInterrupt
                write(path, data)
                if path.name == name:
                    raise KeyboardInterrupt
            old, count = values[-1], len(values)
            with patch.object(b, "write_private", cut):
                assert "interrupted" in backup()
            assert (len(values) > count) == (name == "shown.json")
            for value in (old, values[-1]):
                with patch.object(b, "inspect_volume", Mock(side_effect=b.Stop("accepted"))):
                    w.stops("backup", "accepted", value=value, unchanged=False)
            backup(mine="MINE")
        for days, due in ((89, False), (90, False), (91, True)):
            (w.mac.root / "checked.txt").write_text((datetime.date.today() - datetime.timedelta(days=days)).isoformat())
            says(backup(), "Newest backup so far: Backup ", *["a full check is due"] * due, lacks=["a full check is due"] * (not due))
        (w.mac.root / "checked.txt").unlink()
        says(w.command(w.mac, "check", value=w.mac.values[-1])[0], "Part 1 of 2", "Part 2 of 2", "FULL CHECK COMPLETE", lacks=("several", "WARNING", "doesn't prove"))
        w.stops("check --continue", "no recent interrupted check")
        says(backup(), lacks=("a full check is due",))
        # A run that is cut off keeps the last value on paper valid, and what it stored is never forgotten.
        value, stored = w.mac.values[-1], known(w)
        w.online.damaged.add("x")
        w.stops("backup", "failed its check", unchanged=False)
        assert known(w, "shown.json") == stored == known(w, "before.json") != known(w)
        w.online.damaged.clear()
        cut = json.loads(known(w))["snapshots"][-1]
        assert cut["id"] == w.online.ever[-1] and cut["status_id"] is None
        for path in ("shown.json", "showing.json", "before.json"):
            (w.mac.root / path).chmod(0o644)
            w.stops("backup", "unexpected ownership", value=value)
            (w.mac.root / path).chmod(0o600)
        says(backup(mine="MINE"), "from before the last backup", "BACKUP COMPLETE")
        w.stops("backup", "not the SHA-256", value="0" * 64)
        says(w.command(w.mac, "list")[0], "NOT CONFIRMED", "complete", lacks=("WARNING", "INCOMPLETE"))
        # Old records don't say yet which backups are complete, so none is offered.
        state = json.loads(known(w))
        for item in state["snapshots"]:
            del item["status_id"], item["unread"]
        (w.mac.root / "state.json").write_text(json.dumps(dict(state, format=1)))
        says(w.command(w.mac, "restore", number="1")[0], "don't say yet whether all of these backups are complete", "RESTORE COMPLETE")
        says(backup(value=b.digest(known(w))), "BACKUP COMPLETE")
        state = json.loads(known(w))
        assert state["format"] == 2 and [item["unread"] for item in state["snapshots"] if item["kind"] == "drive"].count(None) == 1, state
        # Unreadable files, and what each command then says about them.
        w.unreadable = {"two.txt"}
        says(backup(), "INCOMPLETE. Backup ", "The 1 item(s) are listed above", "could not be read", "two.txt", lacks=("BACKUP COMPLETE", "more. The full"))
        assert "two.txt" in (w.mac.root / "unread.txt").read_text()
        newest = str(max(b.numbered(w.online.rows)))
        says(w.command(w.mac, "check", value=w.mac.values[-1])[0], "FULL CHECK COMPLETE", "INCOMPLETE, 1 unread")
        says(w.command(w.mac, "restore", number=newest)[0], "the newest backup is not known to be complete", f"The newest complete one is {int(newest) - 1}.",
             "RESTORED, BUT FILES MAY BE MISSING", "marked INCOMPLETE, 1 unread", lacks=("RESTORE COMPLETE", "one part", "that is gone"))
        w.unreadable = set()
        says(backup(), "BACKUP COMPLETE", lacks=("could not be read",))
        says(w.command(w.mac, "check --data-only")[0], "doesn't prove that no backup is missing", "DATA CHECKED", lacks=("FULL CHECK",))
        says(w.command(w.mac, "restore", path="/")[0], "RESTORE COMPLETE", "/Restored-", lacks=("one part", "MISSING", "marked", "that is gone"))
        says(w.command(w.mac, "restore", path="/two.txt")[0], "SELECTED FILES RESTORED", "/Part-", "only one part of that backup: /two.txt", lacks=("RESTORE COMPLETE", "MISSING"))
        # The same part comes back, but the rest of that backup is gone. Only a restore of everything can tell.
        w.online.lost.add("one")
        says(w.command(w.mac, "restore", path="/two.txt")[0], "SELECTED FILES RESTORED", "says nothing\nabout the rest", lacks=("RESTORE COMPLETE",))
        w.stops("restore", "did not finish cleanly", newest="", unchanged=False)
        w.stops("check", "This part failed", unchanged=False)
        w.online.lost.clear()
        # A backup is gone. That is said at once, and before any data is read.
        w.source.joinpath("new.txt").write_text("new")
        backup()
        (w.source / "new.txt").unlink()
        backup()
        (w.source / "new.txt").write_text("new")
        backup()
        last = max(b.numbered(w.online.rows))
        says(w.command(w.mac, "find", pattern="new.txt")[0], f"/new.txt   (backups {last - 2}, {last})")
        without = int(newest)  # The one in which this file could not be read.
        listed = ", ".join(str(number) for number in range(1, last + 1) if number != without)
        says(w.command(w.mac, "find", pattern="two.txt")[0], f"/two.txt   (backups {listed})")
        says(w.command(w.mac, "find", pattern="one*")[0], f"/Trips/one.txt   (backup 1 to {last})", lacks=("(backups",))
        del w.online.rows[b.numbered(w.online.rows)[last]["id"]]
        assert "Part 1" not in w.stops("check", "backups are missing")
        says(w.command(w.mac, "restore", number="1")[0], "FILES MAY BE MISSING", "Your last backup may be another one that is gone",
             lacks=("the newest backup is not known to be complete",))
    with case() as w:  # The note about a backup arrived after the records were saved.
        state = json.loads(known(w))
        state["snapshots"][-1].update(status_id=None, unread=None)
        (w.mac.root / "state.json").write_text(json.dumps(state))
        says(w.command(w.mac, "backup", value=b.digest(known(w)))[0], "is marked complete. This Mac had not recorded that yet", "BACKUP COMPLETE")
        assert [item["unread"] for item in json.loads(known(w))["snapshots"] if item["kind"] == "drive"] == [0, 0]
    with case() as w:  # A Mac with records keeps them, whatever recover shows.
        value = w.mac.values[-1]
        w.command(w.mac, "records", just_saved=value)
        path, = (w.volumes / "Records").iterdir()
        w.stops("recover", "There is no such file", file=os.path.relpath(path), with_it=value)
        before = known(w)
        says(w.command(w.mac, "recover", file=str(path), with_it=value)[0], "RESTORE COMPLETE", lacks=("ADOPT", "no records"))
        assert known(w) == before
        # Without the marks of an earlier run, the value of records with backups isn't simply shown again.
        for name in ("shown.json", "showing.json", "before.json"):
            (w.mac.root / name).unlink()
        assert value not in w.stops("start", "Setup is already complete")
        assert value not in w.stops("reconnect", "already has a backup set up", matches="MATCHES")
    old = dict(total_files_processed=1000, total_bytes_processed=10 ** 10)
    for files, added, unusual in ((1000, 0, False), (750, 25 * 10 ** 8, False), (749, 0, True), (1000, 25 * 10 ** 8 + 1, True)):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            b.warn_if_unusual(old, dict(total_files_processed=files, data_added=added))
        assert ("WARNING" in out.getvalue()) == unusual, (files, added, out.getvalue())
    with case() as w:
        with patch.object(b, "warn_if_unusual", Mock(side_effect=b.Stop("compared with the last one"))):
            w.stops("backup", "compared with the last one", unchanged=False)
    assert [b.size(n) for n in (0, 999, 1000, 1_234_567, 5 * 10 ** 12, 5 * 10 ** 15)] == ["0 bytes", "999 bytes", "1.0 KB", "1.2 MB", "5.0 TB", "5000.0 TB"], \
        [b.size(n) for n in (0, 999, 1000, 1_234_567, 5 * 10 ** 12, 5 * 10 ** 15)]
    # Items that restic mentions only while it counts files are not missing from the backup.
    line = '{"message_type": "error", "during": "%s", "item": "/%s", "error": {"message": "denied"}}\n'
    for stderr, items in ((line % ("archival", "a") + line % ("archival", "b"), {"/a", "/b"}), (line % ("scan", "a") + line % ("archival", "b"), {"/b"}),
                          ('{"message_type": "exit_error", "code": 1}\n' + line % ("archival", "b"), {"/b"})):
        process = Mock(stdin=io.BytesIO(), stderr=io.BytesIO(stderr.encode()), wait=lambda: 3, stdout=io.BytesIO(
            b'{"message_type": "status", "percent_done": 0.5}\n{"message_type": "summary", "snapshot_id": "%s"}\n{"message_type": "other"}\n' % (b"a" * 64)))
        with patch.object(b.subprocess, "Popen", lambda *args, **options: process), contextlib.redirect_stdout(io.StringIO()):
            assert set(b.Box(HETZNER, {}, "x").backup(Path("/x"))[1]) == items, stderr
    item, note = dict(id="1", time="t", kind="drive", status_id="s", unread=0), dict(status_id=None, unread=None)
    base = dict(format=2, provider="hetzner", login="u1-sub1", source="/Volumes/X", uuid="1", repository="r")
    with patch.object(b, "valid", lambda state: True):
        def follows(latest, state, **change):
            return b.follows(dict(base, snapshots=latest, **change), dict(base, snapshots=state))
        assert follows([item], [item]) and follows([item], [dict(item, **note)]) and follows([item, dict(item, id="2")], [item]) and follows([item], [])
        assert follows([dict(item, id="2"), item], [item]) and follows([item], [item], uuid="2")
        assert not follows([], [item]) and not follows([dict(item, id="2")], [item])
        for change in (dict(note), dict(status_id="x"), dict(unread=1), dict(time="u"), dict(kind="test")):
            assert not follows([dict(item, **change)], [item]), change
        for key in ("provider", "login", "source", "repository"):
            assert not b.follows(dict(base, snapshots=[item], **{key: "x"}) if key not in base else {**base, "snapshots": [item], key: "x"}, dict(base, snapshots=[item])), key


def drives():
    """What macOS says about a drive. Anything else than an unlocked, encrypted, external APFS volume is refused. unsaid.py
    leaves out every single answer."""
    path = Path("/Volumes/X")

    def inspect(link=False, folder=True, mounted=True, listed=None, entries=None, **changes):
        drives = fixture.Drives()
        drives.add("Y", "2")
        drive = drives.add("X", "1")
        drive.info, drive.listed = {key: None if value is Ellipsis else value for key, value in changes.items()}, listed or {}
        with patch.object(b.Path, "is_symlink", lambda self: link), patch.object(b.Path, "is_dir", lambda self: folder), \
             patch.object(b.Path, "iterdir", lambda self: iter([])), patch.object(b.os.path, "ismount", lambda place: mounted), \
             patch.object(b, "describe_volume", drives.info), patch.object(b, "apfs_containers", lambda: drives.containers() if entries is None else entries):
            return b.inspect_volume(path)
    # FileVault counts as on only if macOS says just that, and says it without an error.
    fine = "FileVault is On.\n"
    for text, status, on in ((fine, 0, True), (fine + "FileVault master keychain appears to be installed.\n", 0, True), (fine, 1, False), ("", 0, False), ("FileVault is Off.\n", 0, False),
                             (fine + "Encryption in progress: Percent completed = 12.3\n", 0, False), (fine + "Decryption in progress: Percent completed = 12.3\n", 0, False),
                             ("FileVault is On, but needs to be restarted to finish.\n", 0, False), ("FileVault is Off, but will be enabled after the next restart.\n", 0, False),
                             ("Error: FileVault is On.\n", 0, False), (fine + "x\n", 0, False)):
        with patch.object(b.subprocess, "run", lambda command, **options: SimpleNamespace(returncode=status, stdout=text.encode())):
            assert REAL["filevault_on"]() is on, (text, status)
    assert inspect() == "1"
    for change in (dict(link=True), dict(folder=False), dict(mounted=False)):
        refuses("No drive named", inspect, **change)
    for change in (dict(MountPoint="/Volumes/Y"), dict(MountPoint=...), dict(Internal=True), dict(Internal=...), dict(VolumeUUID=...), dict(VolumeUUID="")):
        refuses("not an external drive", inspect, **change)
    for change in (dict(FilesystemType="hfs"), dict(FilesystemType=...), dict(FileVault=False), dict(FileVault=...), dict(FileVault=1), dict(VolumeUUID="2"), dict(entries=[]),
                   dict(DeviceIdentifier="disk9s1"), *(dict(listed={key: value}) for key, values in (("Encryption", (False, None, 1)), ("FileVault", (False, None, 1)),
                   ("Locked", (True, None, 0)), ("CryptoMigrationOn", (True, None, 0)), ("APFSVolumeUUID", ("2", None))) for value in values)):
        refuses("not APFS (Encrypted)", inspect, **change)
    for change in (dict(DeviceIdentifier=...), dict(listed=dict(DeviceIdentifier=None)), dict(entries="x"), dict(entries=[{}]), dict(entries=[dict(Volumes=None)]),
                   dict(entries=[dict(Volumes=[{}])])):
        refuses("doesn't say everything", inspect, **change)
    for platform, answer, needs in (("darwin", 1, True), ("darwin", 0, False), ("darwin", -1, None), ("darwin", None, None), ("linux", 1, False)):
        with patch.object(b, "sys", SimpleNamespace(platform=platform)), patch.object(b.os, "pathconf", lambda path, name: answer):
            assert b.case_sensitive(path) == needs if needs is not None else refuses("tells capital letters apart", b.case_sensitive, path) is None
    for facts, connected, words in ((dict(), True, None), (dict(), False, "doesn't say which device"), (dict(ParentWholeDisk=None), True, "doesn't say which device"),
                                    (dict(BusProtocol="Disk Image"), True, "disk image"), (dict(VirtualOrPhysical="Virtual"), True, "disk image"),
                                    (dict(BusProtocol=""), True, "doesn't say that a drive is a real one"), (dict(VirtualOrPhysical=None), True, "a real one (it says: None, USB)")):
        drives = fixture.Drives()
        drives.add("X", "1")
        drives.devices["disk4"] = facts
        with patch.object(b, "describe_volume", drives.info), patch.object(b, "apfs_containers", lambda: drives.containers() if connected else []):
            assert b.physical_drives(path) == {"disk4"} if not words else refuses(words, b.physical_drives, path) is None


def connection():
    """The tools, the server and the answers of restic."""
    tools = Path("/Library/RRBackup/tools")
    fine = dict(st_uid=0, st_mode=0o40755)
    for change, listing, words in ((dict(), "", None), (dict(st_uid=501), "", "unprotected"), (dict(st_mode=0o40775), "", "unprotected"),
                                   (dict(st_mode=0o40757), "", "unprotected"), (dict(), " 0: user:x allow write", "access control list"), (None, "", "unprotected")):
        for spoiled in ("restic", "rclone", "tools", "RRBackup", "link") if words == "unprotected" else ("",):
            def lstat(self):
                return SimpleNamespace(**dict(fine, **(change or {}) if self.name == spoiled else {}))
            with patch.object(b, "TOOLS", tools), patch.object(b, "Path", lambda text: tools.parent / "rrbackup"), \
                 patch.object(b.os.path, "lexists", lambda path: change is not None or path.name != spoiled), \
                 patch.object(type(tools), "lstat", lstat), patch.object(type(tools), "resolve", lambda self: self), \
                 patch.object(type(tools), "is_symlink", lambda self: spoiled == "link"), \
                 patch.object(b.subprocess, "check_output", lambda command: listing.encode()):
                if words and not (spoiled == "link" and change is None):
                    refuses(words, REAL["check_tools"])
                elif not words:
                    REAL["check_tools"]()
    # Only the exact programs that belong to this version, whatever they say about themselves.
    with tempfile.TemporaryDirectory() as folder:
        good = dict(restic=b"r" * (9 << 20), rclone=b"c")
        with patch.object(b, "TOOLS", Path(folder)), patch.object(b, "BUILDS", {name: b.digest(body) for name, body in good.items()}):
            for name in (None, *good):
                for body in (b"", b"c", good["restic"][:-1], good["restic"] + b"r", good["restic"][:-1] + b"x"):
                    for other, right in good.items():
                        (Path(folder) / other).write_bytes(body if other == name else right)
                    if name and body != good[name]:
                        refuses(f"{name} is not the one that belongs to this version", REAL["check_builds"])
                    else:
                        REAL["check_builds"]()
    assert set(b.BUILDS) == {"restic", "rclone"} and all(map(b.valid_id, b.BUILDS.values()))
    unread_answers()
    key = "AAAAC3NzaC1lZDI1NTE5AAAAIJ"
    import base64
    import hashlib
    pin = "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(key + "==")).digest()).decode().rstrip("=")
    for scan, words in ((f"host ssh-ed25519 {key}==", None), (f"# x\nhost ssh-ed25519 AAAA\nhost ssh-ed25519 {key}==", None), ("", "did not answer"), ("# only", "did not answer"),
                        (f"host ssh-rsa {key}==", "did not answer"), ("host ssh-ed25519 AAAA", "DANGER")):
        assert REAL["verified_key"](scan, pin) == f"ssh-ed25519 {key}==" if not words else refuses(words, REAL["verified_key"], scan, pin) is None
    # Nothing is asked, and nothing is sent, before the tools and the server are verified.
    for broken in ("check_tools", "check_builds", "verified_key"):
        with case() as w, patch.object(b, broken, Mock(side_effect=b.Stop("broken"))), \
             patch.object(b, "ask_password", Mock(side_effect=AssertionError("asked for a password"))):
            w.stops("backup", "broken")
    with case() as w, patch.object(w, "rclone", lambda args, real=w.rclone: (1, b"", b"denied") if args[0] == "lsjson" else real(args)):
        w.stops("backup", "refused the login", "denied")
    with case() as w:
        for status, words in ((12, "Restic password does not open"), (10, "Found no backup"), (1, "Could not open the backup")):
            with patch.object(w, "restic", lambda command, *args: (status, b"", b"why")):
                w.stops("list", words)
        for odd in ("x", 5, None, "A" * 64):
            with patch.object(w.online, "repository", odd):
                w.stops("list", "Unexpected answer")
        row = next(iter(w.online.rows.values()))
        with patch.object(w.online, "rows", {"a": row, "b": row}):
            w.stops("list", "Unexpected list")
        with patch.object(w.online, "rows", {"a": dict(row, id="latest")}):
            w.stops("list", "Unexpected list")
    # Three failures of the same stored file prove damage. A restore continues with what it can do without that file.
    for name in ("data/ab/abcd", "snapshots/abcd", "index/abcd", "keys/abcd", "config"):
        text = f"rclone: 2026/12/28 09:22:33 ERROR : {name}: Didn't finish writing GET request (wrote 0/9 bytes): failed to authenticate decrypted block - bad password?\n"
        for lines, ever in ((text * 2 + "Load(<x>) again\nfine\n", True), (text * 3, True), (text, True), ("Load(<data>) failed, retrying after 1s\nother\n", False)):
            for command in ("check", "restore", "list"):
                process = Mock(stderr=io.BytesIO(lines.encode()), stdin=io.BytesIO(), stdout=io.BytesIO(b"answer"), wait=lambda: 0)
                box = b.Box(HETZNER, {}, "x")
                with patch.object(b.subprocess, "Popen", lambda *args, **options: process), contextlib.redirect_stderr(io.StringIO()) as shown, \
                     contextlib.redirect_stdout(shown):
                    final = command != "restore" or not name.startswith(("data/", "snapshots/"))
                    act = box.restic if command == "list" else lambda *args: box.visible(*args, stop_if_damaged=command != "restore")
                    if ever and (command != "restore" or final and lines == text * 3):
                        try:
                            act(command)
                        except b.Damaged as problem:
                            assert problem.name == name and "is damaged" in str(problem)
                        else:
                            raise AssertionError(f"{command} goes on although {name} is damaged")
                    else:
                        assert act(command) == (b"answer" if command == "list" else 0)
                assert process.kill.called == (lines == text * 3 and final) and "ERROR" not in shown.getvalue(), (name, command, lines)
                assert shown.getvalue().count("DAMAGED: ") == ever and "Load(<x>)" not in shown.getvalue(), shown.getvalue()
                assert ("DAMAGED: " + name[:20] in shown.getvalue()) == ever and ("for up to 15 minutes, then continuing" in shown.getvalue()) == (ever and not final)
                assert ("Trying again for up to 15 minutes" in shown.getvalue()) == (not ever and command == "list"), shown.getvalue()
    # Only one entry is damaged. All others can still be used, and nothing says that all is well.
    for number, others in ((0, "2"), (1, "1")):
        with case(backups=2) as w:
            sid = w.online.ever[number]
            w.online.broken[sid] = w.online.rows.pop(sid)
            for text in ("backup", "check"):
                w.stops(text, "is damaged online and can't be read: " + sid[:8], "STOP")
            assert "WARNING: an entry about" in w.command(w.mac, "find", pattern="two.txt")[0]
            new = model.Mac(w.base, "new")
            for mac in (w.mac, new):
                output = w.command(mac, "restore", number="1")[0]
                assert "FILES MAY BE MISSING" in output and not w.offered and "WARNING: backups are missing or were changed" in output, output
            w.stops("reconnect", "Something in the online backup is damaged", mac=new, matches="MATCHES")
            # Nothing starts anew in storage that holds something damaged, even if nothing else is left there.
            kept = dict(w.online.rows)
            w.online.rows.clear()
            other = model.Mac(w.base, "other")
            other.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            state = dict(w.mac.state(), snapshots=[])
            (other.root / "state.json").write_text(json.dumps(state))
            (other.root / "state.json").chmod(0o600)
            w.stops("start", "Something in the online backup is damaged", mac=other)
            w.online.rows.update(kept)
            # Whatever else can't be read concerns all of them.
            real = w.restic
            with patch.object(w, "restic", lambda command, *args: real(command, *args) if command == "cat" else
                              (1, b"", b"ERROR : index/ab: failed to authenticate decrypted block\n" * 3)):
                assert "an entry about" not in w.stops("list", "Data in the online backup is damaged")
            w.online.rows.clear()
            w.stops("list", "no backups of a drive here yet", "can't be read")
    with case() as w:
        b_lock = open(w.mac.root / "lock", "w")
        b.fcntl.flock(b_lock, b.fcntl.LOCK_EX)
        w.stops("list", "already running in another window")
        b_lock.close()
    with contextlib.redirect_stderr(io.StringIO()):
        for platform, inside, outside, user, words in (("linux", True, True, 501, "Terminal on your Mac"), ("darwin", False, True, 501, "Terminal on your Mac"),
                                                       ("darwin", True, False, 501, "Terminal on your Mac"), ("darwin", True, True, 0, "without sudo")):
            with patch.object(b, "sys", SimpleNamespace(platform=platform, stdin=Mock(isatty=lambda: inside), stdout=Mock(isatty=lambda: outside))), \
                 patch.object(b.os, "getuid", lambda: user):
                refuses(words, REAL["require_mac"])


def unread_answers():
    """If rrbackup can't go on with what restic writes, restic must not wait forever, and nothing may count as done."""
    with tempfile.TemporaryDirectory() as folder:
        place = Path(folder)
        line, much = '{"message_type": "status"}', "while :; do printf '%s\\n' \"$0 a long line, so that the pipe is full soon\"; done"
        with patch.object(b, "TOOLS", place), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            box = b.Box(HETZNER, dict(PATH="/usr/bin:/bin"), "x")

            def refuse(item):
                raise ValueError("odd")

            def stop(item):
                raise b.Stop("enough")
            for script, act, words in ((much, lambda: box.visible("restore", take=refuse), "doesn't understand"), (much, lambda: box.restic("ls", take=stop), "enough"),
                                       (f"echo '{line}'; exec 1>&-; {much} >&2", lambda: box.watched(["x"], refuse, take=str), "odd"),
                                       (much, lambda: box.backup(place), "doesn't understand"), ("echo 5; exec sleep 60", lambda: box.backup(place), "doesn't understand")):
                (place / "restic").write_text(f"#!/bin/sh\n{script}\n")
                (place / "restic").chmod(0o700)
                began = time.monotonic()
                try:
                    act()
                except (b.Stop, ValueError) as problem:
                    assert words in str(problem), problem
                else:
                    raise AssertionError(f"goes on after an answer that can't be read: {script}")
                assert time.monotonic() - began < 20, "restic was left waiting"
            # restic ends before it has read its password. Then its own words count, not that nobody took the password.
            (place / "restic").write_text("#!/bin/sh\necho 'Fatal: my own words' >&2\nexit 1\n")
            real, printed = b.reading, io.StringIO()
            with patch.object(b, "reading", lambda process, *rest: (process.wait(), real(process, *rest))[1]), contextlib.redirect_stderr(printed):
                try:
                    box.restic("ls")
                except b.subprocess.CalledProcessError as problem:
                    assert problem.returncode == 1 and b"my own words" in problem.stderr, problem.stderr
                else:
                    raise AssertionError("restic ended with an error, and nobody noticed")
                assert box.visible("restore", take=refuse) == 1 and "my own words" in printed.getvalue(), printed.getvalue()
                refuses("my own words", lambda: box.backup(place))
    # With --json, restic puts its own messages into JSON. rclone doesn't.
    for text, said in (('{"message_type":"error","error":{"message":"denied"},"during":"restore","item":"/a"}\n', "denied\n"), ("plain\n", "plain\n"), ("5\n", "5\n"),
                       ('{"message_type":"exit_error","code":1,"message":"Fatal"}\n', "Fatal\n"), ('{"message_type":"error"}\n', '{"message_type":"error"}\n'), ("[]\n", "[]\n")):
        assert b.told(text.encode()) == said, text


def passwords():
    good = b.new_password("Crypt")
    assert b.understood("Crypt", good.lower().replace("-", " ").replace("0", "o").replace("1", "l")) == good
    other = "0" if good[-1] != "0" else "2"
    for typed, words in ((b.new_password("Salt"), "That is the Salt password"), ("Restic1-abc", "That is the Restic password"), ("hunter2", "must be one made by"),
                         ("", "must be one made by"), (good[:-1], "but needs 56"), (good + "0", "but needs 56"), (good[:-1] + other, "typing mistake"),
                         (good[:-1] + "u", "typing mistake"), (good[:12] + "\u00e9" + good[13:], "typing mistake")):
        refuses(words, b.understood, "Crypt", typed)
    with patch.object(b.sys, "stdout", io.StringIO()):
        refuses("private Terminal window", b.show_passwords)
    with patch.object(b, "input", lambda prompt: good, create=True):  # matrix.py tries every form at every question.
        refuses("That looks like a password", b.ask, "?")
    # The passwords are erased in any case. That the clipboard is empty is said only if it is.
    for status, end in ((None, KeyboardInterrupt), (0, None), (1, None)):
        screen = io.StringIO()
        screen.isatty = lambda: True
        answers = iter(["Hetzner", end or ""])

        def answer(prompt):
            reply = next(answers)
            if reply is KeyboardInterrupt:
                raise reply
            return reply
        with patch.object(b.subprocess, "run", lambda *args, **options: SimpleNamespace(returncode=status or 0)), patch.object(b.sys, "stdout", screen), \
             patch.object(b.sys, "stderr", screen), patch.object(b, "input", answer, create=True):
            if end:
                try:
                    b.show_passwords()
                except KeyboardInterrupt:
                    assert screen.getvalue().endswith("\033[2J\033[?1049l"), repr(screen.getvalue()[-60:])
                    continue
                raise AssertionError("Control-C had no effect")
            b.show_passwords()
        seen = screen.getvalue().split("\033[2J\033[?1049l")
        assert len(seen) == 2 and all(f"{name}1-" in seen[0] and f"{name}1-" not in seen[1] for name in b.NAMES), seen[1]
        assert ("the clipboard is empty" in seen[1]) == (status == 0) == ("could not clear the clipboard" not in seen[1]), seen[1]


REAL = {name: getattr(b, name) for name in ("check_tools", "check_builds", "verified_key", "require_mac", "filevault_on")}
CASES = (setup, records, backing_up, disputed, checking, restoring, reconnected_again, another_mac, rescuing, ssh_keys, comparing, words, drives, connection, passwords)


def main():
    with patch.object(b, "require", require), patch.object(b.Stop, "__init__", stopped):
        for part in CASES:
            if not sys.argv[1:] or part.__name__ in sys.argv[1:]:
                part()
    lines = SOURCE.splitlines()
    never = sorted({first for first, last in refusals() if not SEEN & set(range(first, last + 1))} - {next(
        i for i, line in enumerate(lines, 1) if "raise Stop(message)" in line)})
    total = len(set(refusals()))
    if sys.argv[1:]:
        return
    assert not never, "Nothing provokes these refusals:\n" + "\n".join(f"{line}: {lines[line - 1].strip()}" for line in never)
    print(f"PASS refusals: {total} places in the program refuse something, and each one was provoked")


if __name__ == "__main__":
    main()
