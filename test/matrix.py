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
import guide
import refusals
from model import HETZNER, HOSTBRR, b
from refusals import SOURCE, case

TREE = ast.parse(SOURCE)

# Records ----------------------------------------------------------------------------

DONE = re.compile("BACKUP COMPLETE|FULL CHECK COMPLETE|RESTORE COMPLETE|SETUP COMPLETE|FINISHED IN SEVERAL RUNS")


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


# Every command that says something about the backups online, with answers for all that it can ask. There is no other list
# of what is tried below, and nothing is left out: a command that can't work in some situation has to say so.
LOOKING = ("list", "find", "restore", "restore --salvage", "rescue", "recover", "reconnect", "check --data-only", "check", "backup", "backup, stopping")
# These say nothing about them.
NOT_LOOKING = {"passwords", "start", "records", "compare", "keys"}


def every_record():
    """Restoring stays possible. But nothing may be called complete, and no backup may be offered by itself, if any record
    at hand knows more than the online backup shows. And nothing may be said about it if there is no reason.
    Whatever a command does, everything at hand still knows as much afterwards."""
    assert {re.split("[ ,]", text)[0] for text in LOOKING} | NOT_LOOKING == set(b.COMMANDS), "A command is in neither list"
    count, finished = 0, set()
    for tampering, act in TAMPERING.items():
        for place in PLACES:
            for current in ("none", "as online", "everything"):
                if (place == "state.json") != (current == "everything"):
                    continue  # Then this Mac's own records are the ones that know everything.
                with case(backups=3) as w:
                    full = (w.mac.root / "state.json").read_bytes()
                    act(w)
                    here = w.online.there()
                    w.snapshots = {"one": copy.deepcopy(w.online)}
                    # Records that fit what is online now, as someone would have who saved them on an earlier day.
                    state = json.loads(full)
                    fitting = b.packed(dict(state, snapshots=[b.entry(row) for row in w.online_rows()]))
                    shelf = w.volumes / "Records"
                    (shelf / "Inventory-2026-12-01-1200-00000000.json").write_bytes(fitting)
                    file = dict(file=str(shelf / "Inventory-2026-12-01-1200-00000000.json"), with_it=b.digest(fitting), adopt="ADOPT")
                    own = {"none": None, "as online": fitting, "everything": full}[current]
                    for text, value in [(text, value) for text in LOOKING for value in ((fitting, full) if text.startswith(("backup", "check")) else (full,))]:
                        shutil.rmtree(w.mac.root.parent)
                        shutil.rmtree(w.spare)
                        w.spare.mkdir()
                        w.mac.root.mkdir(parents=True, mode=0o700)
                        if own:
                            b.write_private(w.mac.root / "state.json", own)
                        if place == "another inventory":
                            (shelf / "Inventory-2026-12-02-1200-11111111.json").write_bytes(full)
                        else:
                            keeper = w.mac.root.with_name("rrbackup-old-2026-12-24-120000") if place == "set aside" else w.mac.root
                            keeper.mkdir(exist_ok=True, mode=0o700)
                            b.write_private(keeper / ("state.json" if place == "set aside" else place), full)
                        online, facts = copy.deepcopy(w.online), w.mac.facts(state["repository"], shelf if text == "recover" else None)
                        command, _, stopping = text.partition(", ")
                        output, status, _ = w.command(w.mac, command, value=b.digest(value), matches="MATCHES", main="u123456", pattern="two.txt",
                                                      number="1", mine="MINE", anyway="" if stopping else "ANYWAY", **file if text == "recover" else {})
                        where = f"{text}: {tampering} missing, known from {place}, records {current}, value of {'everything' if value == full else 'what is online'}\n{output}"
                        count += 1
                        finished |= set(re.findall("BACKED UP, BUT|DATA CHECKED, BUT|RESTORED, BUT|DATA CHECKED\\.|BACKUP COMPLETE|FULL CHECK COMPLETE|RESTORE COMPLETE|"
                                                   "RECONNECTED|continues the backup", output))
                        known = w.mac.facts(state["repository"])
                        forgotten = {fact for fact in facts if fact not in known and not (text == "recover" and "continues the" not in output)}
                        assert not {fact for fact in forgotten if fact[1] or fact[0] not in {sid for sid, *_ in known}}, "Forgotten: " + where
                        assert "something unexpected" not in output, where
                        # What this command needs before it can say anything about the backups.
                        fits = here == {item["id"]: (item["status_id"], item["unread"]) for item in json.loads(fitting)["snapshots"]}
                        refused = {"backup": not own or b.digest(value) != b.digest(own) and "from before the last backup" not in output,
                                   "check": not own or value != own, "reconnect": bool(own), "recover": not fits}.get(command)
                        if refused:
                            assert status and "STOP" in output and not DONE.search(output) and not w.offered, where
                            assert command == "recover" or "has no backup set up" in output or "already has a backup" in output or "not the SHA-256" in output, where
                        elif tampering == "nothing":
                            assert not status and "WARNING" not in output and ("COMPLETE" in output or command not in ("restore", "backup", "check")), where
                            assert w.offered == (bool(own) and command in ("restore", "restore --salvage", "rescue") or command == "recover"), where
                        elif place != "another inventory" or text == "recover":  # Otherwise nothing on this Mac knows it. SECURITY.md says so.
                            assert "WARNING" in output or "STOP" in output, where
                            assert not DONE.search(output) and "SELECTED FILES" not in output, where
                            assert "continues the backup" not in output or output.index("Other records know") < output.index("continues the"), where
                            assert not w.offered, where
                            assert command not in ("backup", "check") or status, where
                            assert not stopping or "STOP" in output and w.online.rows == online.rows, where
                            assert "RECONNECTED" not in output or output.index("WARNING") < output.index("RECONNECTED"), where
                        w.online = online
    assert len(finished) == 9, f"No combination ends with some of the results: {finished}"
    return f"{count:,} combinations of a command, what disappeared, and what still knows it"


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
            w.drives.known["Photos"].uuid = "another"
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
        if which == "backup, other records":
            older = w.mac.root.with_name("rrbackup-old-2026-12-24-120000")
            older.mkdir(mode=0o700)
            shutil.copy(w.mac.root / "state.json", older / "state.json")
            gone(w, -1)
            raw = b.packed(dict(w.mac.state(), snapshots=[b.entry(row) for row in w.online_rows()]))
            b.write_private(w.mac.root / "state.json", raw)
            answers.update(value=b.digest(raw), anyway="ANYWAY")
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


SITUATIONS = ("start", "backup", "backup, other records", "records", "list, no records", "find", "find, no records", "check", "restore", "restore, no records",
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
                     r"changes no|always|can't open|only from|now continues|is recorded|no backup in|changed none|changes none|on a different|matched|is set up|"
                     r"were renamed|passwords are enough|You can still|ha(?:ve|d) the same|and no others|proves|[Ee]verything was|this backup holds|on another device)\b")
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
    "This backup changed none of your older ones": "model.judge",
    "A new backup changes none of the older ones": "model.judge",
    "BACKUP COMPLETE": "model.judge",
    "NOT CONFIRMED": "refusals.words",
    "You can still restore from the others": "matrix.every_record",
    "the passwords are enough": "matrix.every_record",
    "RESTORE COMPLETE": "model.judge",
    "SELECTED FILES RESTORED": "model.judge",
    "Each of them came from the online backup and was compared with it": "scenarios.damaged",
    "RESTORED WITH COPIES KEPT ON THIS MAC": "model.judge",
    "RESTORED, BUT FILES MAY BE MISSING": "model.judge",
    "came from the online backup and was compared with it": "scenarios.stored_files",
    "Every restored file was compared with the backup": "scenarios.stored_files",
    "DATA CHECKED": "model.judge",
    "CHECK FINISHED IN SEVERAL RUNS": "model.judge",
    "FULL CHECK COMPLETE": "model.judge",
    "DATA CHECKED, BUT BACKUPS ARE MISSING OR CHANGED": "model.judge",
    "other records on this Mac know more than your value proves": "scenarios.older_records",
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
    "had the same names": "meanwhile.the_same",
    "in its last look at the drive was stored as it was then": "meanwhile.backed_up",
    "Everything that this backup holds was restored": "refusals.restoring",
    "It is on another device than your files": "refusals.records",
    "INVENTORY SAVED, BUT NOT COMPARED WITH YOUR DRIVE": "refusals.records",
    "so this doesn't prove it": "refusals.another_mac",
    "CHANGED DURING THE COMPARISON, so it proves nothing": "refusals.comparing",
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
    named_tests(ASSURANCES)
    return f"{len(ASSURANCES)} assurances, each with the test that would show if one weren't true"


# Words in capital letters that are no result: what the person types, or the start of a warning or an error.
OTHER_CAPITALS = {"ANYWAY", "DISABLE", "MATCHES", "REPLACED", "THIS MAC", "WARNING", "REMINDER", "DANGER", "DAMAGED", "RECOVERY", "STORAGE", "SECRET"}


def every_result():
    """SECURITY.md says what each result means and what it doesn't. A new one needs a line there."""
    text = (Path(__file__).resolve().parents[1] / "SECURITY.md").read_text().partition("## What each result means")[2].partition("\n## ")[0]
    listed = {name for row in re.findall(r"(?m)^\| (`.*?) \|", text) for name in re.findall("`([A-Z ,]+)`", row)}
    installer = (Path(__file__).resolve().parents[1] / "install.sh").read_text()
    known = {word for word in re.findall(r"(?m)^\s*(?:echo|print|printf) \W*?(?:\\n)*([A-Z]{6,}(?: [A-Z]{2,})*)", installer)}
    for node in ast.walk(TREE):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and not re.search(r"RCLONE_|RESTIC_|\\n?\[", node.value):
            known |= {word for word in re.findall(r"(?<![\w/~.-])[A-Z]{2,}(?:,? [A-Z]{2,})*(?![\w-])", node.value) if word in listed or len(word) > 5 and word not in OTHER_CAPITALS}
    assert known == listed, f"Not in the table of SECURITY.md: {known - listed}. No longer said: {listed - known}"
    return f"{len(listed)} results, each with what it doesn't mean"


def named_tests(named):
    """Every test that is named for something exists and runs."""
    here = Path(__file__).resolve().parent
    for words, test in named.items():
        module, _, name = test.partition(".")
        source = (here / (module + ".py")).read_text()
        assert re.search(rf"^ *def {name.rpartition('.')[2]}\(", source, re.M), f"There is no test {test}"
        assert name in {part.__name__ for part in refusals.CASES} | {"case"} or module != "refusals", f"{test} never runs"


# What the guides and SECURITY.md say that something proves, with the test that would fail if it weren't so. Once, a guide said
# that a restore of one folder shows that everything is still online, and no test had looked at that sentence.
CLAIM = re.compile(r"\b(means? that|prove[sn]?(?! nothing)|shows? (that|whether)|is enough|never (deletes|changes|says)|can't (delete|replace)|nobody can|detects|can notice"
                   r"|always goes|every file (is|in|could)|compares every|only (means|proves)|[Nn]othing was (sent|changed|restored))\b")
LIMIT = re.compile(r"\b(nothing|doesn't|can't|didn't|did not|not yet|until|If|To)\b[^.;:]*$")
OUTSIDE = "not about rrbackup: "
CLAIMS = {
    "so restic can't delete or replace backup data": "scenarios.protected",
    "rrbackup can't delete or replace backup data": "scenarios.protected",
    "can notice a deleted backup only if the note about it is still there": "scenarios.attacked",
    "proves the whole list and the notes": "scenarios.changed_inventory",
    "so they never make anything count as complete": "matrix.every_record",
    "`rrbackup check` first proves that no backup is missing": "matrix.every_record",
    "detects files that were added or removed meanwhile": "refusals.checking",
    "never says that a check is complete": "matrix.every_record",
    "`rrbackup compare --offline` compares every file": "model.judge",
    "is the only copy that someone with your storage password can't delete": OUTSIDE + "the drive is unplugged",
    "`sh install.sh --check` proves that a stored copy is complete and unchanged": "docs.check_folder",
    "It proves that no backup was removed or added since you saved it": "scenarios.changed_inventory",
    "It also fails if the program gives an assurance": "matrix.every_assurance",
    "it checks that nothing was changed": "refusals.case",
    "After each backup, rrbackup looks at the whole drive again": "meanwhile.backed_up", "or if anything changed meanwhile, it says so": "scenarios.changing",
    "Typing from paper proves that your handwriting works": "matrix.every_password",
    "proves later that nobody changed the list": "scenarios.changed_inventory",
    "A saved copy proves that no backup is missing": "scenarios.inventory_recovery",
    "This proves that you saved it correctly": "scenarios.inventory_recovery",
    "It proves that no backup is missing": "matrix.every_record",
    "Hetzner never deletes manual snapshots by itself": OUTSIDE + "Hetzner's documentation says so",
    "The comparison proves that the copy matches your drive": "model.judge",
    "the first time is enough": "guide.stories",
    "A restore always goes into a new folder": "model.act",
    "Nothing was changed": "refusals.case",
    "It means that every file was the same as on your drive when they were compared": "meanwhile.verified",
    "It means that the new drive had everything that was in this folder": "meanwhile.the_same",
    "everything was stored as it was on the drive at the end of the backup": "meanwhile.backed_up",
    "For a file it compares name, kind, size and both dates": "refusals.backing_up",
    "means that something was written, added, moved or deleted": "meanwhile.the_same",
    "nobody can read them without Sheet 1": OUTSIDE + "the passwords of the backup are only there",
    "It shows whether you could start again from nothing": OUTSIDE + "a person tries it",
    "It never changes existing files or the backup": "model.act",
    "`SAME` shows that nothing was forgotten": "model.judge",
    "Without a network, nobody can go on controlling this Mac": OUTSIDE + "the Mac has no network",
    "which proves that nobody changed it": "scenarios.changed_inventory",
    "but a saved inventory also proves that no backup is missing": "scenarios.inventory_recovery",
    "this whole backup was restored without errors, and everything for it is still stored online": "model.judge",
    "these files came from the online backup without errors": "scenarios.damaged",
    "`Unfinished-` means that the restore was interrupted": "scenarios.interrupted",
    "The value you saved with it shows whether the folder is still the same": "scenarios.everything_lost",
    "it proves the names and contents, but not the tags": "mac.tags",
    "`NO DIFFERENCE` means that every file in this folder is on the new drive too": "by_hand.main",
    "proves that the list of online backups is exactly the one you saved": "scenarios.changed_inventory",
    "An older file with its own value only proves what existed back then": "scenarios.inventory_recovery",
    "nobody can open the online backup or `Second Copy` any more": "scenarios.wrong_passwords",
    "rrbackup never deletes old backups to make space": "scenarios.protected",
    "rrbackup never deletes backups": "scenarios.protected",
    "a note that says whether it is complete, and it never changes that note": "scenarios.protected",
    "Nothing was sent": "matrix.every_question",
    "The value you entered doesn't belong to the records it was compared with": "refusals.records",
    "Each line shows what differs": "scenarios.comparing",
    "survives the loss of the drive you back up": "refusals.drives",
    "Restoring one small folder is enough": "refusals.another_mac",
    "restoring one small folder is enough": "refusals.another_mac",
    "`INCOMPLETE` means that some files could not be read": "scenarios.hand_commands",
    "nothing was restored": "scenarios.hand_commands",
    "That line only means that what you chose was restored": "scenarios.hand_commands",
    "which is enough for both": OUTSIDE + "HostBrr's offer says so",
    "all data that is online now was intact when it was read": "scenarios.older_records",
    "If it reaches `DATA CHECKED`, all data of your backups was intact": "refusals.checking",
    "yes` means that everything this block found on the drive is stored in the same way": "scenarios.hand_changes",
    "yes` means that every file and folder is in both places": "by_hand.compare_both",
    "proves with a saved value that none is missing or was changed": "matrix.every_record",
    "By hand, only your paper record shows that": "scenarios.hand_trouble",
}


def every_claim():
    """See CLAIMS."""
    root, used, unknown = Path(__file__).resolve().parents[1], set(), []
    for page in sorted(root.rglob("*.md")):
        for text in guide.sentences(page.read_text()):
            for sentence in re.split(r"(?<=[.!?:])\**\s+", "" if text.startswith("RUN ") else re.sub(r"\]\([^)]*\)", "]", text)):
                fitting = {words for words in CLAIMS if words in sentence}
                used |= fitting
                if not fitting and any(not LIMIT.search(sentence[:found.start()]) for found in CLAIM.finditer(sentence)):
                    unknown.append(f"{page.relative_to(root)}: {sentence}")
    assert not unknown, "No test is named for these:\n" + "\n".join(unknown)
    assert used == set(CLAIMS), f"No page says any more: {set(CLAIMS) - used}"
    named_tests({words: test for words, test in CLAIMS.items() if not test.startswith(OUTSIDE)})
    return f"{len(CLAIMS)} things that the guides say something proves, each with its test"


TESTS = (every_record, every_question, every_password, every_assurance, every_result, every_claim)


def main():
    for test in TESTS:
        if not sys.argv[1:] or test.__name__ in sys.argv[1:]:
            print(f"PASS {test.__name__.replace('_', ' ')}: {test()}", flush=True)


if __name__ == "__main__":
    main()
