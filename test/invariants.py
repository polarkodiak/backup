"""Fast tests for conditions that depend on timing, or that a test server can't produce."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import b


def row(i, **changes):
    return dict(dict(id=str(i)*64, paths=["/Volumes/Test"], tags=["drive"], hostname="boxbackup", unread=0,
                     time=f"2026-01-0{i}T10:00:00Z"), **changes)


A, B, C = map(row, (1, 2, 3))


def rows(*group):
    return {x["id"]: x for x in group}


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class Backup(unittest.TestCase):
    def attempt(self, listings, new=B, count=1, checked=0):
        """Run a backup against made-up answers. Returns what it printed, recorded and confirmed."""
        state = dict(source="/Volumes/Test", uuid="drive", snapshots=[b.entry(A)])
        box = Mock()
        box.backup.return_value = (dict(snapshot_id=new["id"], total_files_processed=count, files_new=1, files_changed=0,
                                        total_bytes_processed=1, data_added=1), {})
        box.snapshots.side_effect = [rows(*group) for group in listings]
        box.visible.return_value = checked
        box.confirm.return_value = None
        with patch.object(b, "proven_state", return_value=state), patch.object(b, "load", return_value=state), \
             patch.object(b, "save"), patch.object(b, "separate"), \
             patch.object(b, "inspect_volume", return_value="drive"), patch.object(b, "stay_awake"), \
             patch.object(b, "case_sensitive", return_value=False), patch.object(b, "show_inventory"), \
             patch.object(b, "last_check", return_value=None), \
             patch.object(b, "open_box", return_value=(box, rows(A))), quiet() as output:
            try:
                b.backup()
                stopped = False
            except b.Stop:
                stopped = True
        self.assertEqual(stopped, "BACKUP COMPLETE" not in output.getvalue())
        return stopped, [x["id"] for x in state["snapshots"]], box.confirm.called

    def test_good(self):
        self.assertEqual(self.attempt([[A, B], [A, B]]), (False, [A["id"], B["id"]], True))

    def test_odd(self):
        """What restic finished is recorded, but it is never confirmed or called complete if anything is odd."""
        for listings, count, checked in (([[B]], 1, 0), ([[A, B, C]], 1, 0), ([[A, B]], 0, 0), ([[A, B]], 1, 1)):
            self.assertEqual(self.attempt(listings, count=count, checked=checked), (True, [A["id"], B["id"]], False))

    def test_odd_at_the_end(self):
        for last in ([B], [A, B, C], [A, dict(B, unread=None)], [A, dict(B, unread=2)]):
            self.assertEqual(self.attempt([[A, B], last])[:2], (True, [A["id"], B["id"]]))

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
        """Only an exact note counts, and of two different ones the worse counts."""
        def listed(*tags):
            box = b.Box({}, "")
            notes = [dict(row(5), id=f"{i:064x}", tags=t) for i, t in enumerate(tags)]
            with patch.object(b.Box, "restic", return_value=json.dumps([row(1)] + notes)):
                return box.snapshots()[A["id"]]["unread"]
        of = "of-" + A["id"]
        self.assertEqual(listed(["status", of, "unread-0"]), 0)
        self.assertEqual(listed(["status", of, "unread-0"], ["status", of, "unread-3"]), 3)
        for wrong in ([of, "unread-0"], ["status", of], ["status", of, "unread-0", "x"], ["status", "of-1", "unread-0"], None):
            self.assertIsNone(listed(wrong))

    def test_default_restore(self):
        for unread in (1, None):
            with patch("builtins.input", return_value=""), quiet(), self.assertRaises(b.Stop):
                b.choose_and_restore(Mock(), rows(A, dict(B, unread=unread)), None)

    def test_gaps(self):
        box = Mock()
        box.restic.return_value = json.dumps([dict(snapshot=r["id"], matches=[dict(path="/Volumes/Test/x")])
                                              for r in (A, C)])
        with patch.object(b, "open_any", return_value=(box, rows(A, B, C))), patch.object(b, "load"), \
             patch("builtins.input", return_value="x"), quiet() as out:
            b.find()
        self.assertIn("backups 1, 3", out.getvalue())


class Connection(unittest.TestCase):
    def test_clipboard(self):
        """It is cleared however the password questions end."""
        for ending in (KeyboardInterrupt, EOFError, b.Stop("x")):
            with patch.object(b, "check_tools"), patch.object(b, "check_versions"), \
                 patch.object(b, "check_vault", return_value=b.Path.cwd()), \
                 patch.object(b, "ask_password", side_effect=["crypt", ending]), \
                 patch.object(b, "clear_clipboard") as clear, quiet(), self.assertRaises(ending if isinstance(ending, type) else b.Stop):
                b.connect("0"*64)
            clear.assert_called_once()

    def test_no_transport_fallback(self):
        with patch.object(b, "ask_password") as ask, patch.object(b.subprocess, "run") as run:
            for value in ("u1-sub1", "ssh-ed25519", "mlkem768x25519-sha256", "ML-KEM-512", "ML-KEM-1024"):
                self.assertRaises(b.Stop, b.connect, value)
            ask.assert_not_called()
            run.assert_not_called()

    def test_same_physical_disk(self):
        with patch.object(b, "physical_disks", return_value={"disk1"}):
            self.assertRaises(b.Stop, b.separate, b.Path("/Volumes/Other"))

    def test_access_lists(self):
        info = Mock(st_uid=0, st_mode=0o100755)
        for listing, fine in ((b"-rwxr-xr-x  1 root  wheel  1 Jan  1 10:00 /Library/x\n", True),
                              (b"-rwxr-xr-x+ 1 root  wheel  1 Jan  1 10:00 /Library/x\n 0: group:everyone deny delete\n", True),
                              (b"-rwxr-xr-x+ 1 root  wheel  1 Jan  1 10:00 /Library/x\n 0: user:x allow write\n", False)):
            with patch.object(b.Path, "lstat", return_value=info), patch.object(b.os.path, "lexists", return_value=True), \
                 patch.object(b.Path, "is_symlink", return_value=False), patch.object(b.subprocess, "check_output", return_value=listing):
                if fine:
                    b.check_tools()
                else:
                    self.assertRaises(b.Stop, b.check_tools)


class ReleaseSafety(unittest.TestCase):
    def test_clipboard_failure(self):
        with patch.object(b.subprocess, "run", return_value=Mock(returncode=1)), \
                contextlib.redirect_stderr(io.StringIO()) as log:
            b.clear_clipboard()
        self.assertIn("could not clear", log.getvalue())

    def test_sidecars_and_hidden_directories(self):
        with b.tempfile.TemporaryDirectory() as folder:
            a, z = Path(folder) / "a", Path(folder) / "z"
            a.mkdir()
            z.mkdir()
            (a / ".DS_Store").mkdir()
            (a / ".DS_Store/document").write_text("kept")
            (a / "._text").write_text("not metadata")
            for target in (a, z):
                (target / "text").write_text("data")
            done = dict(files=0, bytes=0, next=1e20, skipped=0, foreign=True)
            self.assertEqual({path.name for _, path in b.differences(a, z, done)}, {".DS_Store", "._text"})

    def test_physical_disks(self):
        tree = dict(Containers=[dict(Volumes=[dict(DeviceIdentifier="disk6s1")],
                                    PhysicalStores=[dict(DeviceIdentifier="disk5s2")])])
        info = [dict(DeviceIdentifier="disk6s1"), dict(ParentWholeDisk="disk5"), dict(VirtualOrPhysical="Physical")]
        with patch.object(b, "describe_volume", side_effect=info), \
                patch.object(b.subprocess, "check_output", return_value=b.plistlib.dumps(tree)):
            self.assertEqual(b.physical_disks("/Volumes/Test"), {"disk5"})

    def test_records_drive_change(self):
        with b.tempfile.TemporaryDirectory() as folder, patch.object(b, "ROOT", Path(folder)), \
                patch.object(b, "needed_state", return_value={"uuid": "original", "vault": "a"*64, "source": "/Volumes/Absent"}), \
                patch.object(b, "check_vault"), patch.object(b, "separate"), \
                patch.object(b, "ask_volume", return_value=(Path(folder), "expected")), \
                patch.object(b, "ask_digest", return_value=b.digest(b"records")), \
                patch.object(b, "inspect_volume", side_effect=["expected", "different"]), quiet() as out:
            (Path(folder) / "state.json").write_bytes(b"records")
            with self.assertRaises(b.Stop):
                b.save_records()
            self.assertNotIn("INVENTORY SAVED", out.getvalue())

    def test_evidence(self):
        drive = dict(A, status_id="d"*64)
        state = dict(format=2, snapshots=[b.entry(drive)])
        b.exact_history(state, rows(drive))
        for altered in (dict(drive, unread=None), dict(drive, status_id="e"*64), dict(drive, conflict=True)):
            with self.assertRaises(b.Stop):
                b.exact_history(state, rows(altered))


if __name__ == "__main__":
    unittest.main()
