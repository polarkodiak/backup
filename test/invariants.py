"""Fast tests for conditions that depend on timing, or that a test server can't produce."""
import contextlib
import copy
import hashlib
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import APPLE_CONNECTIONS, Drives, b, companion
import model


def row(i, **changes):
    return dict(dict(id=str(i)*64, paths=["/Volumes/Test"], tags=["drive"], hostname="rrbackup", unread=0,
                     status_id=str(i + 5)*64, time=f"2026-01-0{i}T10:00:00Z"), **changes)


A, B, C = map(row, (1, 2, 3))


def rows(*group):
    return {x["id"]: x for x in group}


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class LiveScans(unittest.TestCase):
    def test_changed_parent_while_reading_child(self):
        from meanwhile import case, ready_to_compare, copy as restored
        for destination in (False, True):
            with self.subTest(destination=destination), case(backups=2) as world:
                ready_to_compare(world)
                folder = restored(world)
                target = folder if destination else world.source
                picture, listing = b.picture, os.listdir
                changed = []

                def modify(path):
                    names = listing(path)
                    if path == target / "Trips" and not changed:
                        changed.append(path)
                        if destination:
                            (target / "two.txt").write_text("different contents")
                        else:
                            (target / "late.txt").write_text("new")
                    return names

                def scan(path, top, since=None, before=None):
                    with patch.object(os, "listdir", modify if since is not None else listing):
                        return picture(path, top, since, before)

                with patch.object(b, "picture", scan):
                    output, status, _ = world.command(world.mac, "compare --offline", one="Photos", two=str(folder))
                self.assertTrue(changed and status and folder.exists(), output)
                self.assertIn("CHANGED DURING THE COMPARISON", output)
                self.assertNotIn("OFFLINE COPY COMPARED", output)

    def test_late_addition(self):
        from refusals import case
        with case() as world:
            scan, listing = b.Box.not_stored, os.listdir
            late = world.source / "later.txt"

            def modify(path):
                names = listing(path)
                if path == world.source and not late.exists():
                    late.write_text("added after enumeration")
                return names

            def rescan(*args):
                with patch.object(os, "listdir", modify):
                    return scan(*args)

            with patch.object(b.Box, "not_stored", rescan):
                output, status, _ = world.command(world.mac, "backup", value=world.mac.values[-1])
            self.assertEqual(status, 3, output)
            self.assertIn("INCOMPLETE", output)
            self.assertNotIn("BACKUP SCANNED", output)
            self.assertTrue(world.online.note(world.online.ever[-1])[1])

    def test_failed_reader(self):
        # Put a deadline on the child so even a regression cannot hang the suite.
        box = b.Box(b.PROVIDERS["hostbrr"], dict(PATH="/usr/bin:/bin"), "test")
        for count in (1, 100000):
            script = f"import signal,sys; signal.alarm(5); sys.stdin.read(); print('output line\\n' * {count})"
            with patch.object(box, "command", return_value=[sys.executable, "-c", script]):
                with self.assertRaisesRegex(OSError, "reader failed"):
                    box.watched(["test"], lambda text: None, take=Mock(side_effect=OSError("reader failed")))


class Backup(unittest.TestCase):
    def attempt(self, listings, new=B, count=1, checked=0, lost=(), changed=()):
        """Run a backup against made-up answers. Returns what it printed, recorded and confirmed."""
        state = dict(format=2, source="/Volumes/Test", uuid="drive", repository="a" * 64, snapshots=[b.entry(A)])
        box = Mock(lost=lost, unreadable=set(), repository="a" * 64)
        box.confirm.return_value = B["status_id"]
        box.backup.return_value = (dict(snapshot_id=new["id"], total_files_processed=count, files_new=1, files_changed=0,
                                        total_bytes_processed=1, data_added=1), {})
        box.snapshots.side_effect = [rows(*group) for group in listings]
        box.visible.return_value = checked
        box.not_stored.return_value = dict.fromkeys(changed, "changed")
        with patch.object(b, "proven_state", return_value=(state, copy.deepcopy(state))), \
             patch.object(b, "save"), patch.object(b, "report_unread"), patch.object(b, "left_out", return_value=[]), \
             patch.object(b, "inspect_volume", return_value="drive"), patch.object(b, "stay_awake"), \
             patch.object(b, "case_sensitive", return_value=False), patch.object(b, "show_inventory"), \
             patch.object(b, "last_check", return_value=None), \
             patch.object(b, "open_box", return_value=(box, rows(A))), quiet() as output:
            try:
                b.backup()
                stopped = False
            except b.Stop:
                stopped = True
        self.assertEqual(stopped, "BACKUP SCANNED" not in output.getvalue())
        if changed and box.confirm.called:
            box.confirm.assert_called_once_with(new["id"], len(changed))
        return stopped, [x["id"] for x in state["snapshots"]], box.confirm.called

    def test_changed_meanwhile(self):
        """What changed while the backup ran is counted like what could not be read."""
        final = [A, dict(B, unread=2)]
        self.assertEqual(self.attempt([[A, B], final], changed=("/a", "/b")), (True, [A["id"], B["id"]], True))

    def test_good(self):
        self.assertEqual(self.attempt([[A, B], [A, B]]), (False, [A["id"], B["id"]], True))

    def test_odd(self):
        """What restic finished is recorded, but it is never confirmed or called complete if anything is odd."""
        for listings, count, checked in (([[B]], 1, 0), ([[A, B, C]], 1, 0), ([[A, B]], 0, 0), ([[A, B]], 1, 1)):
            self.assertEqual(self.attempt(listings, count=count, checked=checked), (True, [A["id"], B["id"]], False))

    def test_odd_at_the_end(self):
        for last in ([B], [A, B, C], [A, dict(B, unread=None)], [A, dict(B, unread=2)], [A, dict(B, status_id="e"*64)],
                     [dict(A, unread=None, status_id=None), B], [dict(A, status_id="e"*64), B]):
            self.assertEqual(self.attempt([[A, B], last])[:2], (True, [A["id"], B["id"]]))

    def test_lost(self):
        """A note whose backup is gone stops the next backup before anything is stored."""
        self.assertEqual(self.attempt([], lost={C["id"]}), (True, [A["id"]], False))

    def test_someone_elses(self):
        for change in (dict(paths=["/Volumes/Other"]), dict(hostname="other"), dict(tags=["test"]), dict(tags=None)):
            new = dict(B, **change)
            self.assertEqual(self.attempt([[A, new], [A, new]], new=new), (True, [A["id"]], False))


class Records(unittest.TestCase):
    def test_unexpected_answers(self):
        """Someone else's data is never accepted as this drive's backup."""
        state = dict(source="/Volumes/Test", snapshots=[b.entry(A)])
        for strange in (dict(B, paths=["/Volumes/Other"]), dict(B, tags=["test"]), dict(B, tags=None),
                        dict(B, hostname="other")):
            with patch("builtins.input", return_value="MINE"), quiet(), self.assertRaises(b.Stop):
                _, extra = b.compare(state, rows(A, strange))
                self.assertEqual(extra, [strange])
                b.accept(state, extra)
            self.assertEqual(len(state["snapshots"]), 1)

    def test_order(self):
        """The newest backup is the newest by date, in whatever order this Mac learned of them."""
        self.assertEqual([x["id"][0] for x in b.numbered(rows(C, A, B)).values()], ["1", "2", "3"])
        early, late = row(1, time="2026-01-01T23:30:00-05:00"), row(2, time="2026-01-02T01:00:00Z")
        self.assertEqual([x["id"][0] for x in b.numbered(rows(early, late)).values()], ["2", "1"])

    def test_notes(self):
        """Only an exact note counts. Several for one backup contradict each other, so none of them counts."""
        def listed(*tags):
            box = b.Box(b.PROVIDERS["hetzner"], {}, "")
            notes = [dict(row(5), id=f"{i:064x}", tags=t) for i, t in enumerate(tags)]
            with patch.object(b.Box, "restic", return_value=json.dumps([row(1)] + notes)):
                found = box.snapshots()[A["id"]]
            return found["unread"], found["status_id"], box.lost
        of, none = "of-" + A["id"], (None, None, set())
        self.assertEqual(listed(["status", of, "unread-0"]), (0, "0"*64, set()))
        self.assertEqual(listed(["status", of, "unread-0"], ["status", of, "unread-3"]), none)
        self.assertEqual(listed(["status", "of-" + B["id"], "unread-0"]), (None, None, {B["id"]}))
        for wrong in ([of, "unread-0"], ["status", of], ["status", of, "unread-0", "x"], ["status", "of-1", "unread-0"], None):
            self.assertEqual(listed(wrong), none)

    def test_history(self):
        """Backups that are missing, unknown or have a different note than the one in the records are noticed."""
        state, box = dict(format=2, snapshots=[b.entry(A), b.entry(B)]), Mock(lost=(), unreadable=set())
        with quiet():
            b.same_history(box, state, rows(A, B))
            for odd in ((A,), (A, B, C), (A, dict(B, unread=1)), (A, dict(B, status_id="e"*64)),
                        (A, dict(B, unread=None, status_id=None))):
                self.assertRaises(b.Stop, b.same_history, box, state, rows(*odd))
            self.assertRaises(b.Stop, b.same_history, Mock(lost={"x"}, unreadable=set()), state, rows(A, B))

    def test_default_restore(self):
        for unread in (1, None):
            with patch("builtins.input", return_value=""), quiet(), self.assertRaises(b.Stop):
                b.choose_and_restore(Mock(), rows(A, dict(B, unread=unread)), None, None)

    def test_missing_backups(self):
        """Any difference is noticed when restoring, with and without records, and each problem is shown once."""
        full = dict(format=2, repository="a" * 64, snapshots=[b.entry(A), b.entry(B)])
        no_note = dict(status_id=None, unread=None)
        for state, lost, online, reason in (
                (full, (), (A, B), None), (full, (), (A, B, C), b.UNKNOWN), (None, (), (A,), b.NO_RECORDS),
                (full, (), (A,), b.MISSING), (full, (), (A, C), b.MISSING), (full, {B["id"]}, (A,), b.MISSING),
                (full, {C["id"]}, (A, B), b.MISSING), (None, {B["id"]}, (A,), b.MISSING),
                (full, (), (dict(A, **no_note), B), b.MISSING), (full, (), (A, dict(B, unread=1)), b.MISSING),
                # A note that came later is genuine, but then these records don't prove that it is the first one.
                (dict(full, snapshots=[b.entry(dict(A, **no_note)), b.entry(B)]), (), (A, B), b.LATER),
                (dict(full, format=1, snapshots=[dict(id=x["id"], time="", kind="drive") for x in (A, B)]), (), (A, B), b.LATER)):
            with self.subTest(lost=lost, online=[(x["id"][0], x["unread"]) for x in online]), quiet() as out:
                self.assertIs(b.doubt(Mock(lost=set(lost), unreadable=set()), state, rows(*online)), reason)
                self.assertEqual(out.getvalue().count("WARNING"), reason is b.MISSING)

    def test_newest_only_without_doubt(self):
        """Return chooses the newest backup only if the list online is exactly the one in the records."""
        for reason in (None, b.UNKNOWN, b.LATER, b.NO_RECORDS, b.MISSING):
            with self.subTest(reason=reason), patch("builtins.input", side_effect=["", EOFError]), quiet() as out:
                self.assertRaises(b.Stop if reason else EOFError, b.choose_and_restore, Mock(), rows(A, B), None, reason)
                self.assertEqual("You chose: Backup 2 " in out.getvalue(), not reason)
                self.assertIn(reason or "You chose", out.getvalue())

    def test_names(self):
        """Every name looks different, can be typed, and means only itself."""
        names = ["/" + "".join(pair) for pair in itertools.product(("a", " ", "?", "*", "\\", "\n", "u", "0", "\u202f", "\u202e",
                                                                    "\U0001f600", "\U000e0001", "[", "\x7f", "\ue000"), repeat=3)]
        names += ["/\\x0a", "/\\u000a", "/\\\\u000a", "/\\U0010ffff", "/caf\u00e9", "/cafe\u0301", "/end ", "/end  ", "/end\\ "]
        spelled = list(map(b.spelled, names))
        self.assertEqual(len(set(spelled)), len(set(names)))
        self.assertEqual(list(map(b.unspelled, spelled)), names)
        for text in spelled:
            self.assertEqual((text, text.isprintable()), (text.strip(), True))
        for wrong in ("/a\\b", "/a\\", "/\\u12", "/\\n", "/\\U00110000"):
            self.assertRaises(b.Stop, b.unspelled, wrong)

    def test_gaps(self):
        box = Mock(unreadable=set())
        box.restic.return_value = json.dumps([dict(snapshot=r["id"], matches=[dict(path="/Volumes/Test/x")])
                                              for r in (A, C)])
        with patch.object(b, "open_any", return_value=(box, rows(A, B, C), None)), patch.object(b, "load"), \
             patch("builtins.input", return_value="x"), quiet() as out:
            b.find()
        self.assertIn("backups 1, 3", out.getvalue())


class Comparison(unittest.TestCase):
    def test_macos_files(self):
        """Only what macOS itself manages is left out. Anything else with such a name counts."""
        with tempfile.TemporaryDirectory() as folder:
            one, two = Path(folder) / "one", Path(folder) / "two"
            for place in (one, two):
                place.mkdir()
                (place / "text").write_text("x")
            (one / ".DS_Store").write_text("Finder")
            (one / ".Trashes").mkdir()
            (one / "._text").write_bytes(companion())

            def missing(top=True, foreign=True):
                done = dict(files=0, bytes=0, next=1e20, companions=[], special=[], foreign=foreign, value=hashlib.sha256(),
                            old=hashlib.sha256())
                return {path.name for _, path in b.differences(one, two, done, top)}, len(done["companions"])
            self.assertEqual(missing(), (set(), 1))
            self.assertEqual(missing(top=False), ({".Trashes"}, 1))
            self.assertEqual(missing(foreign=False), ({"._text"}, 0))
            for fine in (companion((9, b"tags")), companion((2, b""))):
                (one / "._text").write_bytes(fine)
                self.assertEqual(missing(), (set(), 1), fine)
            (one / "._text").write_bytes(companion((2, b"fork"), (9, b"tags")))
            self.assertEqual(missing(), ({"._text"}, 0))
            with patch.object(b, "attributes", return_value={"com.apple.ResourceFork": b"fork"}):
                self.assertEqual(missing(), (set(), 1))
            with patch.object(b, "attributes", return_value={"com.apple.ResourceFork": b"else"}):
                self.assertEqual(missing(), ({"._text"}, 0))
            # Whatever isn't exactly such a file could be a person's own, or hold something else as well.
            good = companion()
            for own in (b"", b"my own notes", b"\0\5\x16\7", b"\0\5\x16\7 tags", good + b"x", good[:-1], good[:26], good[:30], companion(magic=0x00051600),
                        companion(version=0x00010000), companion(count=0), companion(count=1), companion(count=3), companion(shift=1), companion(shift=2 ** 31),
                        companion((3, b"x")), companion((9, b"x"), (9, b"y")), companion((9, b"x"), (2, b"y"), (3, b"z")), companion(more=b"secret")):
                (one / "._text").write_bytes(own)
                self.assertEqual(missing(), ({"._text"}, 0), own)
            (one / "._text").unlink()
            (one / "._text").symlink_to("text")
            self.assertEqual(missing(), ({"._text"}, 0))
            (one / "._text").unlink()
            (one / ".DS_Store").unlink()
            (one / ".DS_Store").mkdir()
            (one / ".Trashes").rmdir()
            (one / ".Trashes").write_text("a file")
            self.assertEqual(missing(), ({".DS_Store", ".Trashes"}, 0))

    def test_physical_drives(self):
        """Two volumes on one device, a disk image, and a device that macOS doesn't name are not separate drives."""
        drives = Drives()
        for name, device in (("One", None), ("Same", "disk4"), ("Other", None)):
            drives.add(name, "id of " + name, device)

        def held(name, **facts):
            drives.devices["disk4"] = facts
            with patch.object(b, "describe_volume", drives.info), patch.object(b, "apfs_containers", drives.containers):
                return b.physical_drives(Path("/Volumes") / name)
        self.assertEqual((held("One"), held("Same"), held("Other")), ({"disk4"}, {"disk4"}, {"disk8"}))
        for bus in b.CONNECTIONS:
            for kind in ("Physical", "Unknown"):
                self.assertEqual(held("One", BusProtocol=bus, VirtualOrPhysical=kind), {"disk4"})
        for facts in (dict(BusProtocol="Disk Image"), dict(BusProtocol="Virtual Interface"), dict(BusProtocol=""), dict(BusProtocol=None), dict(BusProtocol="x"),
                      dict(VirtualOrPhysical="Virtual"), dict(VirtualOrPhysical=None), dict(VirtualOrPhysical=""), dict(VirtualOrPhysical="x"),
                      dict(ParentWholeDisk=None), dict(ParentWholeDisk=""), dict(BusProtocol="", VirtualOrPhysical="Unknown")):
            with self.assertRaises(b.Stop, msg=facts):
                held("Same", **facts)

    def test_connections(self):
        """Only a disk image or virtual disk, and a CD drive, are no real drives."""
        self.assertEqual(set(b.CONNECTIONS), APPLE_CONNECTIONS - {"Virtual Interface", "ATAPI"})

    def test_only_files_are_read(self):
        """Something else can take the place of a file after the program has looked at it. Reading a pipe would never end."""
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "file").write_text("1")
            os.mkfifo(folder + "/pipe")
            os.symlink("file", folder + "/link")
            for name in ("pipe", "link", "", "gone"):
                self.assertRaises(OSError, b.opened, Path(folder) / name)
            with b.opened(Path(folder) / "file") as handle:
                self.assertEqual(handle.read(), b"1")

    def test_what_changes_counts(self):
        """A picture of a folder is another one after any change that a comparison looks at, and only then."""
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base) / "folder"

            def fill():
                shutil.rmtree(folder, ignore_errors=True)
                (folder / "in").mkdir(parents=True)
                (folder / "in/a").write_text("a")
                (folder / "link").symlink_to("in/a")
                os.mkfifo(folder / "pipe")
                (folder / ".Trashes").mkdir()

            def date_back(path):
                old = path.stat()
                path.write_text("b")
                os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
            a, inside = folder / "in/a", folder / "in"
            for change, noticed in ((lambda: None, False), (lambda: a.read_text(), False), (lambda: (folder / ".DS_Store").write_text("x"), False),
                                    (lambda: (inside / ".DS_Store").write_text("x"), False), (lambda: (folder / ".Trashes/x").write_text("x"), False),
                                    (lambda: a.write_text("b"), True), (lambda: date_back(a), True), (lambda: a.write_text("a"), True), (lambda: os.utime(a, (1, 1)), True),
                                    (lambda: a.chmod(0o600), True), (lambda: a.unlink(), True), (lambda: a.rename(inside / "b"), True), (lambda: (inside / "b").write_text(""), True),
                                    (lambda: (inside / ".Trashes").mkdir(), True), (lambda: (inside / "new").mkdir(), True), (lambda: inside.rename(folder / "on"), True),
                                    (lambda: (folder / "link").unlink(), True), (lambda: (folder / ".fseventsd").write_text("a file of one's own"), True),
                                    (lambda: ((folder / "link").unlink(), (folder / "link").symlink_to("in/b")), True), (lambda: (a.unlink(), a.mkdir()), True)):
                fill()
                time.sleep(.02)
                began = time.time()
                before = b.picture(folder, True)
                time.sleep(.02)
                change()
                after = b.picture(folder, True, began)
                self.assertEqual(before.folders != after.folders or bool(after.recent), noticed, change.__code__.co_firstlineno)
            # Only the date shows this: a file that was changed twice, on a drive that stores dates only to two seconds.
            fill()
            after = b.picture(folder, True, time.time() - 5)
            self.assertEqual({Path(path).name for path in after.recent}, {"a", "link", "pipe"})
            self.assertEqual([path.name for path in after.left_out], [".Trashes"])
            self.assertEqual(b.picture(folder, True, time.time() + 1).recent, [])
            # A date in the future is no change when that moment comes. But any other date that is new is one.
            (folder / "ahead").write_text("1")
            began, soon = time.time(), int(time.time()) + 3600
            os.utime(folder / "ahead", (soon, soon))
            before = b.picture(folder, True)
            with patch.object(b, "time", SimpleNamespace(time=lambda: soon + 60)):
                self.assertEqual(b.picture(folder, True, began, before).folders, before.folders)
                self.assertNotIn(str(folder / "ahead"), [path for path in b.picture(folder, True, soon - 60, before).recent])
                self.assertIn(str(folder / "ahead"), b.picture(folder, True, soon - 60).recent)
                os.utime(folder / "ahead", (soon + 1, soon + 1))
                self.assertIn(str(folder / "ahead"), b.picture(folder, True, soon - 60, before).recent)

    def test_dates_of_restic(self):
        """Every way in which restic writes a date means the same moment as on the drive."""
        for moment in (0, 1, 999_999_999, 1_600_000_000_123_456_789, 1_600_000_000_100_000_000, -1, -86_400_000_000_001, 4 * 10 ** 18, -2_082_844_800 * 10 ** 9):
            for zone in ("UTC", "America/Denver", "Asia/Kolkata", "Pacific/Apia"):
                with patch.dict(os.environ, TZ=zone):
                    time.tzset()
                    self.assertEqual(b.nanoseconds(model.date(moment)), moment, (moment, zone, model.date(moment)))
            time.tzset()
        self.assertEqual(b.nanoseconds("2026-01-01T00:00:00Z"), 1767225600 * 10 ** 9)
        self.assertEqual(b.nanoseconds("2026-01-01T00:00:00.5Z"), 1767225600 * 10 ** 9 + 5 * 10 ** 8)


class Connection(unittest.TestCase):
    def test_clipboard_failure(self):
        for status, warned in ((0, False), (1, True)):
            with patch.object(b.subprocess, "run", return_value=Mock(returncode=status)), \
                 contextlib.redirect_stderr(io.StringIO()) as output:
                b.clear_clipboard()
            self.assertEqual("could not clear" in output.getvalue(), warned)

    def test_clipboard(self):
        """It is cleared however the password questions end."""
        for ending in (KeyboardInterrupt, EOFError, b.Stop("x")):
            with patch.object(b, "check_tools"), patch.object(b, "check_versions"), \
                 patch.object(b, "verified_key", return_value="k"), patch.object(b.subprocess, "run", return_value=Mock(stdout=b"")), \
                 patch.object(b, "ask_password", side_effect=["access", ending]), \
                 patch.object(b, "clear_clipboard") as clear, quiet(), self.assertRaises(BaseException):
                b.connect(b.PROVIDERS["hetzner"], "u1-sub1")
            clear.assert_called_once()

    def test_late_note(self):
        """A note that arrives after the records were saved is accepted. A known one can't change or disappear."""
        box = Mock(lost=set(), unreadable=set())
        early, late, partial = row(1, status_id=None, unread=None), A, row(1, unread=3)
        for recorded, online, good in ((early, late, True), (early, partial, True), (early, early, True), (late, late, True),
                                       (late, early, False), (late, partial, False), (partial, late, False),
                                       (late, row(1, status_id="9" * 64), False)):
            state = dict(format=2, snapshots=[b.entry(recorded)])
            with self.subTest(recorded=recorded["unread"], online=online["unread"]):
                if good:
                    b.same_status(box, state, rows(online))
                else:
                    self.assertRaises(b.Stop, b.same_status, box, state, rows(online))

    def test_unreadable_keys(self):
        """A folder that hides SSH keys is not mistaken for one without any."""
        for status, expected in ((3, []), (1, None)):
            with patch.object(b.Box, "listing", side_effect=subprocess.CalledProcessError(status, ["rclone"])):
                self.assertEqual(b.Box(b.PROVIDERS["hetzner"], {}, "").login_keys(), expected)

    def test_access_lists(self):
        info = Mock(st_uid=0, st_mode=0o100755)
        for listing, fine in ((b"-rwxr-xr-x  1 root  wheel  1 Jan  1 10:00 /Library/x\n", True),
                              (b"-rwxr-xr-x+ 1 root  wheel  1 Jan  1 10:00 /Library/x\n 0: group:everyone deny delete\n", True),
                              (b"-rwxr-xr-x+ 1 root  wheel  1 Jan  1 10:00 /Library/x\n 0: user:x allow write\n", False)):
            with patch.object(b.Path, "lstat", return_value=info), patch.object(b.os.path, "lexists", return_value=True), \
                 patch.object(b.Path, "is_symlink", return_value=False), patch.object(b.subprocess, "check_output", return_value=listing), patch.object(b, "check_builds"):
                if fine:
                    b.check_tools()
                else:
                    self.assertRaises(b.Stop, b.check_tools)


if __name__ == "__main__":
    unittest.main()
