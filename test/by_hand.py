"""Run the guides' own command that compares a new drive with Second Copy, on a Mac that has no rrbackup.

The files on Second Copy can be the last ones, so a difference that this command overlooks can cost them. Each case below changes
one thing in a copy of a folder. All but the harmless ones have to be noticed. Everything runs with macOS's own programs."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs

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


def main():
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
                    assert f"NO DIFFERENCE in {files} files. Tags and dates were not compared." in output, output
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
