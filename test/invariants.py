"""Fast tests for failure conditions that depend on timing or mixed history."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import b


def row(i):
    return dict(id=str(i)*64, paths=["/Volumes/Test"], tags=["drive"],
                time=f"2026-01-0{i}T10:00:00Z")


A, B, C = map(row, (1, 2, 3))


class Consistency(unittest.TestCase):
    def test_concurrent_changes(self):
        # Every backup that restic finished is recorded, but not called complete if anything is odd.
        for after, count, final in (([B], 1, [B]), ([A, B, C], 1, [A, B, C]),
                                    ([A, B], 0, [A, B]), ([A, B], 1, [B])):
            state = dict(source="/Volumes/Test", uuid="drive", snapshots=[b.entry(A)])
            box = Mock()
            box.backup.return_value = (dict(snapshot_id=B["id"], total_files_processed=count), {})
            box.snapshots.side_effect = [{x["id"]: x for x in group} for group in (after, final)]
            box.visible.return_value = 0
            with patch.object(b, "needed_state", return_value=state), patch.object(b, "save") as save, \
                 patch.object(b, "inspect_volume", return_value="drive"), patch.object(b, "stay_awake"), \
                 patch.object(b, "open_box", return_value=(box, {A["id"]: A})), \
                 contextlib.redirect_stdout(io.StringIO()) as output:
                with self.assertRaises(b.Stop):
                    b.backup()
                save.assert_called_once()
                self.assertEqual([x["id"] for x in state["snapshots"]], [A["id"], B["id"]])
                self.assertNotIn("BACKUP COMPLETE", output.getvalue())

    def test_incomplete_default(self):
        with patch("builtins.input", return_value=""), self.assertRaises(b.Stop):
            b.choose_and_restore(Mock(), {A["id"]: A}, dict(snapshots=[b.entry(A, 1)]))

    def test_gaps(self):
        box = Mock()
        box.restic.return_value = json.dumps([dict(snapshot=r["id"], matches=[dict(path="/Volumes/Test/x")])
                                              for r in (A, C)])
        rows = {x["id"]: x for x in (A, B, C)}
        with patch.object(b, "open_any", return_value=(box, rows)), patch.object(b, "load"), \
             patch("builtins.input", return_value="x"), contextlib.redirect_stdout(io.StringIO()) as out:
            b.find()
        self.assertIn("backups 1, 3", out.getvalue())

    def test_unexpected_answers(self):
        """Someone else's data is never accepted as this drive's backup."""
        state = dict(source="/Volumes/Test", snapshots=[b.entry(A)])
        for strange in (dict(B, paths=["/Volumes/Other"]), dict(B, tags=["test"]), dict(B, tags=None)):
            with patch("builtins.input", return_value="MINE"), patch.object(b, "save") as save, \
                 contextlib.redirect_stdout(io.StringIO()), self.assertRaises(b.Stop):
                b.compare(state, {A["id"]: A, B["id"]: strange}, writing=True)
            save.assert_not_called()

    def test_digest(self):
        with patch("builtins.input", return_value=b.hashlib.sha256(b"original").hexdigest()):
            b.verify_inventory(b"original")
            with self.assertRaises(b.Stop):
                b.verify_inventory(b"changed")


if __name__ == "__main__":
    unittest.main()
