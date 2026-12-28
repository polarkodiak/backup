"""Every combination, where a hand-written test would only try a few.

- Records: whatever knows a backup that is gone online, every command must say so, whichever way the backup disappeared.
- Passwords: every password, in every form, typed at every question of every command.
- Assurances: everything that the program says to calm someone needs a test that would fail if it weren't true.

The programs that rrbackup starts are simulated, as in model.py."""
import ast
import contextlib
import copy
import datetime
import io
import json
from pathlib import Path
import re
import shutil
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refusals
from model import HETZNER, HOSTBRR, b
from refusals import SOURCE, case

TREE = ast.parse(SOURCE)

# Records ----------------------------------------------------------------------------

DONE = re.compile("BACKUP COMPLETE|FULL CHECK COMPLETE|RESTORE COMPLETE|SETUP COMPLETE")


def gone(w, *which):
    """Delete these backups with their notes. The last one is -1."""
    for sid in [w.online.ever[number] for number in which]:
        for other in (*w.online.notes(sid), sid):
            del w.online.rows[other]


def note_of(w, number, unread=None):
    """Delete the note about a backup, or replace it with another one."""
    sid = w.online.ever[number]
    row = w.online.rows.pop(w.online.notes(sid)[0])
    if unread is not None:
        w.online.add(dict(row, tags=["status", "of-" + sid, f"unread-{unread}"]), {})


def replaced(w):
    """Delete the newest backup and put another one of the same time in its place, so that every number stays the same."""
    row = dict(w.online.rows[w.online.ever[-1]])
    gone(w, -1)
    sid = w.online.add(row, row["files"])
    w.online.add(dict(row, tags=["status", "of-" + sid, "unread-0"]), {})


def broken(w, number, note=False):
    """Damage the entry of a backup, or of the note about it."""
    sid = w.online.ever[number]
    sid = w.online.notes(sid)[0] if note else sid
    w.online.broken[sid] = w.online.rows.pop(sid)


TAMPERING = {
    "nothing": lambda w: None,
    "the newest backup": lambda w: gone(w, -1),
    "the two newest backups": lambda w: gone(w, -1, -2),
    "the oldest backup": lambda w: gone(w, 0),
    "the newest backup without its note": lambda w: w.online.rows.pop(w.online.ever[-1]),
    "the note about the newest backup": lambda w: note_of(w, -1),
    "the note about the oldest backup": lambda w: note_of(w, 0),
    "a note that says something else": lambda w: note_of(w, 0, unread=7),
    "a note for the newest that says something else": lambda w: note_of(w, -1, unread=7),
    "another backup instead of the newest": replaced,
    "the newest backup, whose entry is damaged,": lambda w: broken(w, -1),
    "the oldest backup, whose entry is damaged,": lambda w: broken(w, 0),
    "the note about the newest backup, which is damaged,": lambda w: broken(w, -1, note=True),
}
# Where something can still know the backup that is gone. The first is what this Mac works with.
PLACES = ("state.json", "shown.json", "showing.json", "before.json", "set aside", "another inventory")


def every_record():
    """Restoring stays possible. But nothing may be called complete, and no backup may be offered by itself, if any record
    at hand knows more than the online backup shows. And nothing may be said about it if there is no reason."""
    count = 0
    for tampering, act in TAMPERING.items():
        for place in PLACES:
            for current in ("none", "as online"):
                if place == "state.json" and current != "none":
                    continue
                with case(backups=3) as w:
                    full, value = (w.mac.root / "state.json").read_bytes(), w.mac.values[-1]
                    act(w)
                    here = w.online.there()
                    w.snapshots = {"one": copy.deepcopy(w.online)}
                    # Records that fit what is online now, as someone would have who saved them on an earlier day.
                    state = json.loads(full)
                    fitting = b.packed(dict(state, snapshots=[b.entry(row) for row in w.online_rows()]))
                    shelf = w.volumes / "Records"
                    (shelf / "Inventory-2026-12-01-1200-00000000.json").write_bytes(fitting)
                    file = dict(file=str(shelf / "Inventory-2026-12-01-1200-00000000.json"), with_it=b.digest(fitting), adopt="ADOPT")
                    for text in ("list", "find", "restore", "restore --salvage", "rescue", "recover", "reconnect", "check --data-only", "backup", "check"):
                        shutil.rmtree(w.mac.root.parent)
                        shutil.rmtree(w.spare)
                        w.spare.mkdir()
                        w.mac.root.mkdir(parents=True, mode=0o700)
                        if current == "as online" or place == "state.json":
                            (w.mac.root / "state.json").write_bytes(full if place == "state.json" else fitting)
                        if place == "another inventory":
                            (shelf / "Inventory-2026-12-02-1200-11111111.json").write_bytes(full)
                        else:
                            keeper = w.mac.root.with_name("rrbackup-old-2026-12-24-120000") if place == "set aside" else w.mac.root
                            keeper.mkdir(exist_ok=True, mode=0o700)
                            (keeper / ("state.json" if place == "set aside" else place)).write_bytes(full)
                        needs = place == "state.json" or current != "none"
                        if text in ("backup", "check") and (place != "state.json" or not needs):
                            continue  # These go by the records that the person's value proves, and stop at any difference.
                        if text == "reconnect" and needs or place == "another inventory" and text != "recover":
                            continue
                        if text == "recover" and here != {item["id"]: (item["status_id"], item["unread"]) for item in json.loads(fitting)["snapshots"]}:
                            continue
                        online = copy.deepcopy(w.online)
                        output, status, _ = w.command(w.mac, text, value=value, matches="MATCHES", main="u123456", pattern="two.txt",
                                                      number="1", **file if text == "recover" else {})
                        where = f"{text}: {tampering} missing, known from {place}, records {current}\n{output}"
                        count += 1
                        if tampering == "nothing":
                            assert not status and "WARNING" not in output and ("COMPLETE" in output or text not in ("restore", "backup", "check")), where
                            assert w.offered == (needs and text in ("restore", "restore --salvage", "rescue") or text == "recover"), where
                        else:
                            assert "WARNING" in output or "STOP" in output, where
                            assert not DONE.search(output), where
                            assert "continues the backup" not in output or output.index("Other records know") < output.index("continues the"), where
                            assert not w.offered, where
                            assert text not in ("backup", "check") or status and "STOP" in output, where
                            assert "RECONNECTED" not in output or output.index("WARNING") < output.index("RECONNECTED"), where
                        w.online = online
    return f"{count} combinations of a command, what disappeared, and what still knows it"


# Passwords --------------------------------------------------------------------------

def forms(password):
    """How a password can look when someone types or pastes it at the wrong place."""
    name, body = password.split("1-", 1)
    return (password, password.lower(), password.replace("-", ""), password.replace("-", " "), password.upper(), "  " + password + " ",
            body, body.replace("-", " "), body.replace("-", ""), body.replace("-", "").upper(), body.replace("0", "o").replace("1", "l"),
            password[:-1], password[:-6], password[:30] + password[31:], name + "l-" + body,
            # Without its name and with a mistake, only the groups of four show what it is.
            body[:-1] + ("2" if body[-1] != "2" else "3"), body[:-3], body.replace("-", " ")[:-6])


def questions(w, text, **answers):
    """How many questions this command asks, and what each of them is."""
    w.slip = None
    w.command(w.mac, text, **answers)
    return list(w.questions)


def prepared(which):
    """A situation in which a command asks as much as possible, and the answers."""
    with case(HOSTBRR if which == "keys at HostBrr" else HETZNER, None if which == "start" else 2) as w:
        value = w.mac.values[-1] if w.mac.values else ""
        text, answers = which.partition(" at ")[0].partition(",")[0], dict(value=value, just_saved=value, main="u123456", matches="MATCHES",
                                                                                        pattern="two.txt", number="1")
        if which == "backup":
            w.ids["Photos"] = "another"
            w.clock -= datetime.timedelta(days=3)
            row = w.online.rows[w.online.ever[-1]]
            w.online.add(dict(row, time="2026-12-25T13:00:00Z"), {})
            answers.update(replaced="REPLACED", mine="MINE", right="RIGHT")
        if which.endswith(", no records") or text in ("recover", "reconnect"):
            raw = (w.mac.root / "state.json").read_bytes()
            path = w.volumes / "Records/Inventory-2026-12-25-1200-00000000.json"
            path.write_bytes(raw)
            answers.update(file=str(path), with_it=value, adopt="ADOPT")
            shutil.rmtree(w.mac.root)
            w.mac.root.mkdir(mode=0o700)
        if which == "restore, newest not complete":
            w.online.rows.pop(w.online.notes(w.online.ever[-1])[0])
        if text == "rescue":
            w.snapshots = {"one": copy.deepcopy(w.online)}
            w.snapshots["one"].repository = "f" * 64
            answers.update(other="OTHER")
        if text == "keys":
            w.online.ssh = {"": ["authorized_keys"]}
            answers.update(disable="", login=w.login)
        if text.startswith("compare"):
            shutil.copytree(w.source, w.spare / "copy", symlinks=True)
            answers.update(one="Photos", two="Spare/copy")
        yield w, text, answers


SITUATIONS = ("start", "backup", "records", "list, no records", "find", "find, no records", "check", "restore", "restore, no records",
              "restore, newest not complete", "recover", "reconnect", "rescue", "keys", "keys at HostBrr", "compare", "compare --offline")


def asking():
    """The line of every question in the program."""
    return {node.lineno for node in ast.walk(TREE) if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "ask"}


def everything(w):
    """All files and names on this Mac, the drives, and what is online."""
    found = {str(path): path.read_bytes() if path.is_file() and not path.is_symlink() else b"" for path in w.base.rglob("*")}
    return {path: data for path, data in found.items() if not path.endswith(("/lock", "/before.json"))}, set(w.online.rows)


def every_question():
    """No password may get into a file, a name, a command or an answer, whichever question it is typed at."""
    reached, count, real = set(), 0, b.ask

    def ask(prompt):
        reached.add(sys._getframe(1).f_lineno)
        return real(prompt)
    with patch.object(b, "ask", ask):
        for which in SITUATIONS:
            for w, text, answers in prepared(which):
                kept = {path: path.read_bytes() for path in w.mac.root.iterdir() if path.is_file()}
                asked = questions(w, text, **answers)
                for number, prompt in enumerate(asked):
                    for name, password in w.pw.items():
                        for form in forms(password):
                            shutil.rmtree(w.mac.root)
                            w.mac.root.mkdir(mode=0o700)
                            for path, data in kept.items():
                                b.write_private(path, data)
                            before, w.slip = everything(w), (number, form)
                            output, status, _ = w.command(w.mac, text, **answers)
                            where = f"{which}: {name} password as {form!r} at {prompt!r}\n{output}"
                            count += 1
                            after = everything(w)
                            for seen in [output, *after[0], *(data.decode("latin-1") for data in after[0].values())]:
                                plain = re.sub(r"[\s-]", "", seen).lower()
                                assert password[7:].replace("-", "")[:30] not in plain and form.strip()[8:30] not in seen, where
                            # What was found out or restored before that question may stay.
                            early = "ADOPT" in prompt or "MATCHES" in prompt or text == "keys" or number and which == "start"
                            assert status and "That looks like a password" in output and "Close this Terminal window" in output, where
                            assert early or after == before, where
                w.slip = None
    missing = asking() - reached
    lines = SOURCE.splitlines()
    assert not missing, "No password was tried at:\n" + "\n".join(f"{line}: {lines[line - 1].strip()}" for line in sorted(missing))
    # What may look a little like a password, but is an answer.
    for text in ("a" * 64, "0123 4567 " * 8, " ".join(["12ab"] * 16), "Main1 Street 5", "Restic1-notes.txt", "Copy1 of the photos from the trip.jpg",
                 "/Trips/Day One.jpg", "Photos of 2024 from Rome with Anna.zip", "Inventory-2026-12-25-1200-0a1b2c3d.json", "MATCHES", "",
                 "This File Has Many Very Long Word Name Here.txt"[:44], "Drive1", "a" * 56, "IMG_" + "0" * 52):
        with patch.object(b, "input", lambda prompt: text, create=True):
            assert b.ask("?") == text, text
    return f"{count:,} passwords typed at {len(reached)} questions"


def every_password():
    """Each password prompt takes only its own password, tells which one was typed, and never shows it."""
    count = 0
    for wanted in b.NAMES:
        good = b.new_password(wanted)
        for other in b.NAMES:
            wrong = b.new_password(other)
            typed = iter([wrong, wrong.split("1-", 1)[1], wrong[:-1] + ("0" if wrong[-1] != "0" else "2"), "", good.lower()])
            with patch.object(b.getpass, "getpass", lambda prompt: next(typed)), contextlib.redirect_stdout(io.StringIO()) as seen:
                result = b.ask_password(wanted)
            if other == wanted:
                assert result == wrong and not seen.getvalue(), (wanted, seen.getvalue())
                continue
            said = seen.getvalue().splitlines()
            assert result == good and len(said) == 4 and wrong[8:20] not in seen.getvalue(), said
            assert said[0].startswith(f"That is the {other} password. This prompt needs {wanted}.") and "made by rrbackup passwords" in said[1], said
            count += 1
    return f"{count} passwords typed at the prompt for another one"


# Assurances -------------------------------------------------------------------------

# Words that calm someone. A sentence with one of these must be listed below, together with the test that would fail if the
# sentence weren't true. So nobody can add such a sentence, or change one, without thinking about how it is tested.
CALMING = re.compile(r"\b(COMPLETE|COMPLETE\.|VERIFIED|CHECKED|FINISHED|SAME|SAVED|RESTORED|RECONNECTED|NO SSH KEYS|verified|[Cc]onfirmed|untouched|"
                     r"not affected|Nothing (?:was (?!restored)|already)|No password was|is empty|erased from|came from|intact|is there|(?:was|were) compared|"
                     r"changes no|always|can't open|only from|now continues|is recorded|no backup in|on a different|matched|is set up|"
                     r"were renamed|passwords are enough|You can still|have the same|and no others|proves)\b")
ASSURANCES = {
    "Nothing was changed": "model.Story.act",
    "Nothing already stored was lost": "model.Story.act",
    "Nothing was sent": "matrix.every_question",
    "No password was sent": "refusals.connection",
    "Your backup is not affected": "refusals.records",
    "They can't open a backup that was made with other passwords": "scenarios.wrong_passwords",
    "Passwords erased from the screen": "refusals.passwords",
    "and the clipboard is empty": "refusals.passwords",
    "Server identity verified": "refusals.connection",
    "Both encryption layers confirmed": "refusals.setup",
    "SETUP COMPLETE": "refusals.setup",
    "it matched": "refusals.setup",
    "This Mac is set up": "refusals.words",
    "It is recorded now": "refusals.words",
    "Your older backups are untouched": "model.judge",
    "BACKUP COMPLETE": "model.judge",
    "NOT CONFIRMED": "refusals.words",
    "You can still restore from the others": "matrix.every_record",
    "the passwords are enough": "matrix.every_record",
    "RESTORE COMPLETE": "model.judge",
    "RESTORED WITH COPIES KEPT ON THIS MAC": "model.judge",
    "RESTORED, BUT FILES MAY BE MISSING": "model.judge",
    "came from the online backup and was compared with it": "scenarios.stored_files",
    "Every restored file was compared with the backup": "scenarios.stored_files",
    "DATA CHECKED": "model.judge",
    "CHECK FINISHED IN SEVERAL RUNS": "model.judge",
    "FULL CHECK COMPLETE": "model.judge",
    "was intact": "scenarios.stored_files",
    "no backup in this Mac's records is missing": "model.judge",
    "It doesn't prove that no backup": "refusals.words",
    "This doesn't prove that no backup": "refusals.words",
    "RECONNECTED": "refusals.reconnected_again",
    "Every backup in the inventory is there, and no others": "matrix.every_record",
    "This Mac now continues the backup": "refusals.another_mac",
    "INVENTORY SAVED": "refusals.records",
    "They were renamed": "refusals.ssh_keys",
    "NO SSH KEYS": "model.judge",
    "changes no file": "refusals.comparing",
    "were compared": "refusals.comparing",
    "were not compared": "refusals.comparing",
    "SAME.": "refusals.comparing",
    "have the same names": "refusals.comparing",
    "on a different physical drive": "refusals.comparing",
    "OFFLINE COPY VERIFIED": "model.judge",
    "changes nothing at Hetzner": "scenarios.attacked",
    "a saved inventory that proves nothing is missing": "matrix.every_record",
}


def every_assurance():
    """See ASSURANCES."""
    explaining = {id(node.value) for node in ast.walk(TREE) if isinstance(node, ast.Expr)}
    parts = {id(part) for node in ast.walk(TREE) if isinstance(node, ast.JoinedStr) for part in node.values}
    texts = []
    for node in ast.walk(TREE):
        if isinstance(node, ast.JoinedStr):
            texts.append("".join(part.value if isinstance(part, ast.Constant) else "#" for part in node.values))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in explaining | parts:
            texts.append(node.value)
    used, unknown = set(), []
    for text in texts:
        for sentence in re.split(r"(?<=[.:!?])\s+|\n\n", " ".join(text.split())):
            fitting = {words for words in ASSURANCES if words in sentence}
            used |= fitting
            if CALMING.search(sentence) and not fitting:
                unknown.append(sentence)
    assert not unknown, "No test is named for these:\n" + "\n".join(unknown)
    assert used == set(ASSURANCES), f"The program no longer says: {set(ASSURANCES) - used}"
    here = Path(__file__).resolve().parent
    for words, test in ASSURANCES.items():
        module, _, name = test.partition(".")
        source = (here / (module + ".py")).read_text()
        assert re.search(rf"^ *def {name.rpartition('.')[2]}\(", source, re.M), f"There is no test {test}"
        assert name in {part.__name__ for part in refusals.CASES} or module != "refusals", f"{test} never runs"
    return f"{len(ASSURANCES)} assurances, each with the test that would show if one weren't true"


TESTS = (every_record, every_question, every_password, every_assurance)


def main():
    for test in TESTS:
        if not sys.argv[1:] or test.__name__ in sys.argv[1:]:
            print(f"PASS {test.__name__.replace('_', ' ')}: {test()}", flush=True)


if __name__ == "__main__":
    main()
