"""Run the guides' own commands for a Mac that has no rrbackup: one compares a new drive with Second Copy, one makes a password.

The files on Second Copy can be the last ones, so a difference that this command overlooks can cost them. Each case below changes
one thing in a copy of a folder. All but the harmless ones have to be noticed. Everything runs with macOS's own programs."""
import collections
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs
from fixture import b

MAC = sys.platform == "darwin"
NAMES = ("plain.txt", ".hidden", ".TemporaryItems", ".Trashes", ".Spotlight-V100", ".fseventsd", ".DocumentRevisions-V100", " spaces ", "new\nline", "tab\t*?[x]",
         "-rf", "complete", "$(touch x)`id`", "%s%d\\n\\0", "quote'\"", "caf\u00e9", "\u65e5\u672c", "._companion", "\x1b[31mred", "~", "=ls", "#1", "!!")


def fill(root):
    for folder in ("", "Trips", "Trips/inside", "empty", " odd \n"):
        (root / folder).mkdir(exist_ok=True)
        if folder != "empty":
            for name in NAMES:
                (root / folder / name).write_text(f"{folder}/{name}")
    (root / "nothing in it").touch()
    (root / ".DS_Store").write_text("Finder")
    for name, target in (("link", "plain.txt"), ("dangling", "nowhere"), ("absolute", "/etc/hosts"), ("folder link", "Trips"), ("odd link", "a\nb ")):
        (root / name).symlink_to(target)


def swap(path, make):
    """Something else in place of this file, folder or link."""
    shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    make(path)


# What to change on the new drive, or on Second Copy ("one"), and whether that has to be noticed.
def changes():
    def edit(name):
        return lambda one, two: (two / name).write_bytes((two / name).read_bytes()[:-1] + b"X")

    def gone(name):
        return lambda one, two: swap(two / name, lambda path: None)
    for name in NAMES:
        yield f"changed: {name!r}", edit(f"Trips/inside/{name}"), True
        yield f"missing: {name!r}", gone(name), True
        yield f"missing below: {name!r}", gone(f"Trips/{name}"), True
        yield f"only on Second Copy: {name!r}", lambda one, two, name=name: (one / "empty" / name).write_text("x"), True
    for name in ("Trips", "empty", " odd \n", "link", "dangling", "absolute", "folder link", "nothing in it"):
        yield f"missing: {name!r}", gone(name), True
    yield "cut off", lambda one, two: (two / "plain.txt").write_text(""), True
    yield "longer", lambda one, two: (two / "nothing in it").write_text("x"), True
    for name in ("link", "dangling", "absolute", "folder link", "odd link"):
        yield f"{name} leads elsewhere", lambda one, two, name=name: swap(two / name, lambda path: path.symlink_to("Trips/plain.txt")), True
    yield "a link's target only lost its last line break", lambda one, two: (swap(one / "link", lambda path: path.symlink_to("x\n")), swap(two / "link", lambda path: path.symlink_to("x"))), True
    yield "a copy instead of a link", lambda one, two: swap(two / "link", lambda path: path.write_text("/plain.txt")), True
    yield "a folder instead of a link", lambda one, two: swap(two / "folder link", lambda path: shutil.copytree(two / "Trips", path)), True
    yield "a link instead of a file", lambda one, two: swap(two / "plain.txt", lambda path: path.symlink_to("./Trips/../plain copy")) or shutil.copy(one / "plain.txt", two / "plain copy"), True
    yield "a link instead of a folder", lambda one, two: ((two / "Trips").rename(two / "Trips 2"), (two / "Trips").symlink_to("Trips 2")), True
    yield "a folder instead of a file", lambda one, two: swap(two / "plain.txt", Path.mkdir), True
    yield "a file instead of a folder", lambda one, two: swap(two / "empty", Path.touch), True
    yield "a folder named .DS_Store", lambda one, two: ((one / "Trips/.DS_Store").mkdir(), (one / "Trips/.DS_Store/file").touch()), True
    yield "something that is no file", lambda one, two: [os.mkfifo(root / "pipe") for root in (one, two)], True
    if os.geteuid():
        yield "an unreadable folder on Second Copy", lambda one, two: (one / "Trips/inside").chmod(0), True
        yield "an unreadable file on Second Copy", lambda one, two: (one / "plain.txt").chmod(0), True
        yield "an unreadable folder on the new drive", lambda one, two: (two / "Trips/inside").chmod(0), True
        yield "an unreadable file on the new drive", lambda one, two: (two / "plain.txt").chmod(0), True
    yield "nothing", lambda one, two: None, False
    yield "Finder's own file", lambda one, two: (two / ".DS_Store").write_text("other"), False
    yield "Finder's own file is gone", lambda one, two: (two / ".DS_Store").unlink(), False
    yield "macOS's own folders", lambda one, two: [((two / name).unlink(), (two / name).mkdir(), (one / name).unlink()) for name in (".Spotlight-V100", ".fseventsd", ".Trashes")], False
    yield "something new", lambda one, two: (two / "new").touch(), False


def new_passwords():
    """The guides' command for a new login password. It must make the same kind of password as rrbackup, or none at all."""
    made, letters = set(), collections.Counter()
    for folder, names in (("hetzner", ("Main", "Access")), ("hostbrr", ("Access",))):
        blocks = [body for _, body in docs.blocks((docs.ROOT / folder / "RECOVERY.md").read_text()) if "new_password" in body]
        assert [re.search(r"(?m)^new_password (\w+)$", body)[1] for body in blocks] == list(names)

        def make(count=1, before=""):
            """Instead of a person, a function answers the questions: it types what is on the screen."""
            person = f'read() {{ : ${{(P)${{2%%\\?*}}::=$word}} }}\n{before}\n'
            text = person + "\n".join(blocks) + f"\nfor n in {{1..{count}}}; do " + "; ".join(f"new_password {name}" for name in names) + "; done\n"
            with tempfile.TemporaryDirectory() as home:
                done = subprocess.run(["zsh", "-f"], input=text.encode(), capture_output=True, cwd=home, env=dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=home, LANG="C.UTF-8"))
                assert not list(Path(home).iterdir()), "Making a password leaves a file behind"
            output = done.stdout.decode()
            return re.findall(r"(?m)^(?:\x1b\[\S*[HJlh])*([A-Z]\w+1-\S*)$", output), output, done.stderr.decode()
        passwords, output, errors = make(150)
        assert len(passwords) == 151 * len(names) == output.count("Both copies are right.") and not errors, (len(passwords), output[-500:], errors)
        for number, password in enumerate(passwords):
            assert b.understood(names[number % len(names)], password) == password, password
            letters.update(password.partition("-")[2].replace("-", "")[:b.RANDOM])
        made |= set(passwords)
        # If anything that the command needs is missing or answers wrongly, there is no password. A weak one would look fine.
        for name, does in (("od", "true"), ("od", "false"), ("od", 'command od "$@" | head -n 2'), ("shasum", "true"), ("shasum", "echo x"), ("sed", "true"), ("sed", "cat")):
            passwords, output, _ = make(1, f"{name}() {{ {does}; }}")
            assert not passwords and "Both copies" not in output and "could not make a password" in output, (name, does, output)
    total = sum(letters.values())
    assert len(made) == 151 * 3 and total == len(made) * b.RANDOM and set(letters) == set(b.ALPHABET)
    # Each of the 32 letters comes equally often. This far from the average is less likely than one in a billion.
    assert all(abs(count - total / 32) < 7 * (total / 32) ** .5 for count in letters.values()), letters
    print(f"PASS passwords by hand: {len(made)}, all in the form that rrbackup makes, and none if a program that they need fails")


def main():
    new_passwords()
    command, = {body for name in ("hetzner", "hostbrr") for _, body in docs.blocks((docs.ROOT / name / "RECOVERY.md").read_text()) if "New drive: " in body}
    count = 0
    # The two have to be on different drives. A Mac gets a small one that exists only in a file.
    with tempfile.TemporaryDirectory() as here, tempfile.TemporaryDirectory(dir=None if MAC else "/dev/shm") as there:
        if MAC:
            subprocess.run(["hdiutil", "create", "-quiet", "-size", "60m", "-fs", "APFS", "-volname", "Second", here + "/disk"], check=True)
            subprocess.run(["hdiutil", "attach", "-quiet", "-nobrowse", "-mountpoint", there, here + "/disk.dmg"], check=True)
        try:
            shelf, drives = Path(there).resolve(), Path(here).resolve() / "Volumes"
            drives.mkdir()

            def run(one, two, settings=""):
                text = command.replace("/Volumes/Second Copy/", f"{shelf}/").replace("/Volumes/", f"{drives}/")
                return subprocess.run(["zsh", "-f"], input=f"{settings}{text}{one}\n{two}\n".encode(), capture_output=True,
                                      env=dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", LANG="en_US.UTF-8" if MAC else "C.UTF-8"), cwd=here)

            def judge(what, done, same):
                output = done.stdout.decode()
                assert ("NO DIFFERENCE in " in output) == (not done.returncode) == same, (what, done)
                assert same or "NOT THE SAME. " in output or "Nothing was compared" in output, (what, done)
                assert not done.stderr or "unreadable" in what, (what, done)
                # Names can't change what Terminal shows, or start a line of their own.
                assert "\x1b" not in output and output.count("\n") <= 51, (what, done)
                return output
            files = 0
            for what, change, noticed in changes():
                one, two = shelf / "Verified-2026-12-25-1530-ab12cd34", drives / "Photos"
                for root in (one, two):
                    root.mkdir()
                    fill(root)
                change(one, two)
                files = files or sum(path.is_file() and not path.is_symlink() for path in one.rglob("*")) - 1
                before = [(str(path), path.lstat().st_mtime_ns) for root in (one, two) for path in sorted(root.rglob("*"))]
                output = judge(what, run(one.name, two.name), not noticed)
                assert before == [(str(path), path.lstat().st_mtime_ns) for root in (one, two) for path in sorted(root.rglob("*"))], what
                if what == "nothing":
                    assert f"NO DIFFERENCE in {files} files. Tags, dates and 1 .DS_Store files were not compared." in output, output
                    # Someone's own settings, and wrong names at both questions.
                    judge(what, run(one.name, two.name, "alias find=true cmp=true rm=true; setopt ksh_arrays sh_word_split no_multibyte glob_subst; umask 777\n"), True)
                    (shelf / "Unfinished-x").mkdir()
                    (shelf / "alias").symlink_to(one)
                    (drives / "Second Copy").symlink_to(shelf)
                    for names in (("", two.name), (one.name, ""), ("", ""), ("x", two.name), (one.name, "x"), ("Unfinished-x", two.name), (one.name + "/plain.txt", two.name),
                                  (one.name, f"Second Copy/{one.name}"), (one.name, "Second Copy/alias"), ("alias", two.name), (one.name, two.name + "/Trips"), (".", two.name), ("*", "*")):
                        judge(names, run(*names), False)
                        count += 1
                    (shelf / "Unfinished-x").rmdir()
                    (shelf / "alias").unlink()
                    (drives / "Second Copy").unlink()
                count += 1
                for root in (one, two):
                    for path in [root / "Trips/inside", root / "plain.txt"]:
                        if path.exists() and not path.is_symlink():
                            path.chmod(0o700)
                    shutil.rmtree(root)
        finally:
            if MAC:
                subprocess.run(["hdiutil", "detach", "-quiet", "-force", there], check=True)
    print(f"PASS comparison by hand: {count} differences and mistakes, tried with the guides' own command")


if __name__ == "__main__":
    main()
