"""Run the guides' own commands for a Mac that has no rrbackup, apart from those that need the online storage, which scenarios.py runs:
get restic and rclone, make passwords, compare a new drive with Second Copy, and compare a restored folder with the drive.

The files on Second Copy can be the last ones, so a difference that this command overlooks can cost them. Each case below changes
one thing in a copy of a folder. All but the harmless ones have to be noticed. Everything runs with macOS's own programs."""
import bz2
import collections
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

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


def page(folder, name="BY-HAND.md"):
    return [body for _, body in docs.blocks((docs.ROOT / folder / name).read_text())]


def shell(text, home, **settings):
    return subprocess.run(["zsh", "-f"], input=text.encode(), capture_output=True, cwd=home,
                          env=dict(dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(home), LANG="en_US.UTF-8" if MAC else "C.UTF-8"), **settings))


def new_passwords():
    """The guides' commands for new passwords. They must make the same kind of password as rrbackup, or none at all."""
    made, letters, rounds = set(), collections.Counter(), 40
    for folder, provider in b.PROVIDERS.items():
        names = [name for name in b.NAMES if provider.main or name != "Main"]
        function, = [body for body in page(folder) if "new_password() {" in body]
        everything, = [body for body in page(folder) if body.startswith("for NAME in ")]
        assert everything == f"for NAME in {' '.join(names)}; do new_password $NAME || break; done\n", everything
        # If only the login passwords have to be new, the recovery page names each of them.
        assert [body for body in page(folder, "RECOVERY.md") if "new_password" in body] == [f"new_password {name}\n" for name in names if name in ("Main", "Access")]

        def make(count=1, before="", folder=function):
            """Instead of a person, a function answers the questions: it types what is on the screen."""
            person = f'read() {{ print -r -- "${{2#*\\?}}"; : ${{(P)${{2%%\\?*}}::=$word}} }}\n{before}\n'
            with tempfile.TemporaryDirectory() as home:
                done = shell(person + folder + everything * count, home)
                assert not list(Path(home).iterdir()), "Making a password leaves a file behind"
            output = done.stdout.decode()
            return re.findall(r"(?m)^(?:\x1b\[\S*[HJlh])*([A-Z]\w+1-\S*)\nCopy it onto both copies of Sheet (\d)\.", output), output, done.stderr.decode()
        passwords, output, errors = make(rounds)
        assert len(passwords) == rounds * len(names) == output.count(": both copies are right.") and not errors, (len(passwords), output[-500:], errors)
        for number, (password, sheet) in enumerate(passwords):
            name = names[number % len(names)]
            assert b.understood(name, password) == password and sheet == ("2" if name in ("Main", "Access") else "1"), (password, sheet)
            letters.update(password.partition("-")[2].replace("-", "")[:b.RANDOM])
        made |= {password for password, _ in passwords}
        # If anything that the command needs is missing or answers wrongly, there is no password. A weak one would look fine.
        for name, does in (("od", "true"), ("od", "false"), ("od", 'command od "$@" | head -n 2'), ("shasum", "true"), ("shasum", "echo x"), ("sed", "true"), ("sed", "cat")):
            passwords, output, _ = make(1, f"{name}() {{ {does}; }}")
            assert not passwords and "oth copies" not in output and output.count("could not make a password") == 1, (name, does, output)
    total = sum(letters.values())
    assert len(made) == rounds * (7 + 6) and total == len(made) * b.RANDOM and set(letters) == set(b.ALPHABET)
    # Each of the 32 letters comes equally often. This far from the average is less likely than one in a billion.
    assert all(abs(count - total / 32) < 7 * (total / 32) ** .5 for count in letters.values()), letters
    print(f"PASS passwords by hand: {len(made)}, all in the form that rrbackup makes, and none if a program that they need fails")


def get_tools():
    """The block that gets restic and rclone takes exactly the files that this page knows, and changes nothing otherwise. The real
    downloads are large. mac.py uses them."""
    block, = {body for folder in b.PROVIDERS for body in page(folder) if "get_tools() {" in body}
    count = 0
    with tempfile.TemporaryDirectory() as place:
        place = Path(place)
        good, wrong = place / "with a space/offline", place / "wrong"
        for folder, words in ((good, b"program"), (wrong, b"another")):
            folder.mkdir(parents=True)
            (folder / "restic.bz2").write_bytes(bz2.compress(words + b" restic"))
            with zipfile.ZipFile(folder / "rclone.zip", "w") as archive:
                archive.writestr("rclone-v1.76.1-osx-arm64/README.txt", "x")
                archive.writestr("rclone-v1.76.1-osx-arm64/rclone", words + b" rclone")
        sums = re.findall(r"[0-9a-f]{64}(?=  r)", block)
        assert len(sums) == 2
        text = block
        for value, name in zip(sums, ("restic.bz2", "rclone.zip")):
            assert f"{value}  {name}" in block
            text = text.replace(value, hashlib.sha256((good / name).read_bytes()).hexdigest())
        # Without the internet: curl only copies, but it notices another address or a missing option.
        def network(files):
            return f"""curl() {{ [[ "$*" == "-q --proto =https --tlsv1.2 -fL -o "*" https://"* ]] || return 9
              case "$8" in https://github.com/restic/restic/releases/download/v0.20.0/restic_0.20.0_darwin_arm64.bz2) cp "{files}/restic.bz2" "$7";;
              https://downloads.rclone.org/v1.76.1/rclone-v1.76.1-osx-arm64.zip) cp "{files}/rclone.zip" "$7";; *) return 9;; esac; }}\n"""
        mixed, half = place / "mixed", place / "half"
        shutil.copytree(good, mixed)
        shutil.copy(wrong / "rclone.zip", mixed)
        shutil.copytree(good, half)
        (half / "rclone.zip").unlink()
        for before in (False, True):
            for typed, files, fine in ((good, wrong, True), ("", good, True), (wrong, good, False), (mixed, good, False), (half, good, False), (place / "nothing", good, False),
                                       ("", wrong, False), ("", mixed, False), ("", half, False)):
                home = Path(tempfile.mkdtemp(dir=place))
                if before:
                    (home / "tools").mkdir()
                    for name in ("restic", "rclone"):
                        (home / "tools" / name).write_text("older")
                output = shell(f"{network(files)}{text}{typed}\n", home).stdout.decode()
                assert output.endswith("Tools ready: yes\n" if fine else "Tools ready: NO\n"), (typed, files, output)
                found = {path.name: path.read_bytes().decode("latin-1") for path in (home / "tools").glob("*")}
                # The downloads stay there too, for the offline copy.
                kept = {name: found.pop(name, None) for name in ("restic.bz2", "rclone.zip")}
                assert all(bool(name) == fine for name in kept.values()), (typed, files)
                assert found == ({name: f"program {name}" for name in ("restic", "rclone")} if fine else dict.fromkeys(("restic", "rclone"), "older") if before else {}), (typed, files, found)
                assert not fine or all(os.access(home / "tools" / name, os.X_OK) for name in found)
                assert [path.name for path in home.iterdir()] == ["tools"] * bool(found)
                if fine:  # A copy of that folder on Second Copy is enough to do it again.
                    shutil.move(home / "tools", home / "on Second Copy")
                    assert shell(f"{network(wrong)}{text}{home}/on Second Copy\n", home).stdout.decode().endswith("Tools ready: yes\n") and (home / "tools/restic").read_text() == "program restic"
                count += 1
    print(f"PASS restic and rclone by hand: {count} ways to get them, right and wrong")


def compare_both(shelf, drives):
    """Step 8 of BY-HAND.md: the same differences as below, on either side, and nothing else. A name that says Verified has to be true.
    Whoever moves to a new drive in step 4 compares that whole drive with the old one."""
    block, = {body for folder in b.PROVIDERS for body in page(folder) if "compare_both() {" in body}
    # What is only on the drive counts here too. What only one side can have, and which side that is, decides about the folders of macOS.
    other = {"something new": (True, True), "something that is no file": (False, False), "macOS's own folders": (False, True)}
    tags = bytes.fromhex("0005160700020000") + b"Mac OS X        " + bytes(40)

    def companions(place, name, body):
        return lambda one, two: ((one, two)[place] / f"Trips/{name}").write_bytes(body)
    # Only for a whole drive: in which case a file with such a name holds nothing but the tags of the one next to it.
    more = [("tags of the old drive", companions(1, "._quote'\"", tags), False), ("tags of a file that isn't there", companions(1, "._nobody", tags), True),
            ("a file of one's own", companions(1, "._quote'\"", b"mine"), True), ("tags on the new drive", companions(0, "._quote'\"", tags), True)]

    def attempt(number, what, change, noticed, turned, whole):
        """Each one has drives of its own, so that several can run at the same time."""
        second, volumes = shelf / f"both {number}", drives / f"both {number}"
        for path in (second, volumes):
            path.mkdir()
        (volumes / "Second Copy").symlink_to(second)
        copy, original, count = second / "Restored-2026-12-25-1530-ab12cd34-x7Kq2p", volumes / "Photos", 1
        text = block.replace("/Volumes/", f"{volumes}/")
        if whole:  # Names from before this backup can hold anything.
            copy, original = second / "New [1]*(x)", volumes / "Old ~#^\\[a-z]? (y)|"
            text = text.replace(f'one="{volumes}/', f'one="{second}/')

        def run(copy, name, settings=""):
            done = shell(f"{settings}{text}{copy}\n{name}\n", volumes)
            output = done.stdout.decode()
            assert "\x1b" not in output and output.count("\n") < 56, output
            return "The same: yes\n" in output, output, done.stderr.decode()
        for root in (copy, original):
            root.mkdir()
            fill(root)
        change(*((original, copy) if turned else (copy, original)))
        files = sum(path.is_file() and not path.is_symlink() for path in original.rglob("*")) - 1 if what == "nothing" else 0
        same, output, errors = run(copy.name if whole else f"Second Copy/{copy.name}", original.name)
        assert same != ((noticed, noticed) if whole and "macOS's" in what else other.get(what, (noticed, noticed)))[turned], (what, turned, whole, output)
        assert ("Not compared: 1 files" in output) == (what == "tags of the old drive"), output
        assert not errors or "unreadable" in what, (what, errors)
        verified = second / copy.name.replace("Restored-", "Verified-")
        assert copy.is_dir() and "paper record" not in output if whole else (verified.is_dir(), copy.is_dir()) == (same, not same), (what, output)
        if what == "nothing" and whole:  # Someone forgot to type the folder's name.
            (copy / "Verified-x").mkdir()
            assert "This drive holds restored folders." in run(copy.name, original.name)[1]
        if what == "nothing" and not turned and not whole:
            assert f"\n  {verified.name}  on Second Copy  {files} files\n" in output, output
            # A second time, with someone's own settings, and with a slash at the end.
            settings = "alias find=true cmp=true mv=true; setopt ksh_arrays sh_word_split no_multibyte glob_subst; umask 777\n"
            assert run(f"Second Copy/{verified.name}/", "Photos/", settings)[0] and verified.is_dir()
            # Another folder has the new name already. Then nothing is renamed.
            shutil.copytree(verified, copy, symlinks=True)
            assert run(f"Second Copy/{copy.name}", "Photos")[0] and copy.is_dir() and not (verified / copy.name).exists()
            for kind in ("Unfinished", "Part"):
                verified.rename(second / f"{kind}-x")
                assert "doesn't hold a whole backup" in run(f"Second Copy/{kind}-x", "Photos")[1]
                (second / f"{kind}-x").rename(verified)
            verified.rename(second / "My copy")  # rrbackup and this page didn't make that name, so it stays.
            assert run("Second Copy/My copy", "Photos")[0] and (second / "My copy").is_dir()
            (second / "My copy").rename(verified)
            (second / "alias").symlink_to(verified)
            (volumes / "Photos 2").symlink_to(original)
            for names in (("", "Photos"), (f"Second Copy/{verified.name}", ""), ("Second Copy", "Photos"), (verified.name, "Photos"), ("Second Copy/x", "Photos"), ("Second Copy/alias", "Photos"),
                          (f"Second Copy/{verified.name}", "x"), (f"Second Copy/{verified.name}", "Photos 2"), (f"Second Copy/{verified.name}", "Photos/Trips"), ("Photos/Trips", "Photos"),
                          (f"Second Copy/{verified.name}", "Second Copy"), (f"Second Copy/{verified.name}", "P*"),
                          (f"Second Copy/{verified.name}", ".."), (f"Second Copy/{verified.name}", "."), ("Second Copy/..", "Photos"), ("..", "Photos"), (f"Second Copy/./{verified.name}", "Photos"), ("", "")):
                same, output, _ = run(*names)
                assert not same and "Nothing was compared." in output, (names, output)
                count += 1
        for root in (copy, verified, original):
            for path in [root / "Trips/inside", root / "plain.txt", root / "empty"]:
                if path.exists() and not path.is_symlink():
                    path.chmod(0o700)
        for root in (second, volumes):
            shutil.rmtree(root)
        return count
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        cases = [(*case, turned, whole) for case in changes() for turned in (False, True) for whole in (False, True)] + [(*case, False, True) for case in more]
        cases.append(("a file of that kind that the restored folder lacks", more[0][1], True, False, False))
        for what, change in (("a pipe that the other side lacks", lambda one, two: os.mkfifo(one / "empty/pipe")),
                             ("a pipe that is a file on the other side", lambda one, two: (os.mkfifo(one / "empty/pipe"), (two / "empty/pipe").touch())),
                             ("the same unreadable folder in both", lambda one, two: [(root / "Trips/inside").chmod(0) for root in (one, two)]),
                             ("an unreadable folder that is empty on the other side", lambda one, two: ((one / "empty/file").touch(), (one / "empty").chmod(0))))[:4 if os.geteuid() else 2]:
            cases += [(what, change, True, turned, whole) for turned in (False, True) for whole in (False, True)]
        tried = [pool.submit(attempt, number, *case) for number, case in enumerate(cases)]
        print(f"PASS comparison with the drive by hand: {sum(one.result() for one in tried)} differences and mistakes on either side")


def main():
    new_passwords()
    get_tools()
    command, = {body for folder in b.PROVIDERS for body in page(folder, "RECOVERY.md") if "New drive: " in body}
    count = 0
    # The two have to be on different drives. A Mac gets a small one that exists only in a file.
    with tempfile.TemporaryDirectory() as here, tempfile.TemporaryDirectory(dir=None if MAC else "/dev/shm") as there:
        if MAC:
            subprocess.run(["hdiutil", "create", "-quiet", "-size", "60m", "-fs", "APFS", "-volname", "Second", here + "/disk"], check=True)
            subprocess.run(["hdiutil", "attach", "-quiet", "-nobrowse", "-mountpoint", there, here + "/disk.dmg"], check=True)
        try:
            shelf, drives = Path(there).resolve(), Path(here).resolve() / "Volumes"
            drives.mkdir()
            compare_both(shelf, drives)

            def run(one, two, settings=""):
                text = command.replace("/Volumes/Second Copy/", f"{shelf}/").replace("/Volumes/", f"{drives}/")
                return shell(f"{settings}{text}{one}\n{two}\n", here)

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
                    for path in [root / "Trips/inside", root / "plain.txt", root / "empty"]:
                        if path.exists() and not path.is_symlink():
                            path.chmod(0o700)
                    shutil.rmtree(root)
        finally:
            if MAC:
                subprocess.run(["hdiutil", "detach", "-quiet", "-force", there], check=True)
    print(f"PASS comparison by hand: {count} differences and mistakes, tried with the guides' own command")


if __name__ == "__main__":
    main()
