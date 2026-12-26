"""Check the installed program on a disposable Mac: protection, drives, passwords and updates."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import Terminal, b
from scenarios import MacVolumes, attribute

if sys.platform != "darwin" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
    sys.exit("This test runs only on GitHub's disposable Macs.")
PLACE = Path("/Library/BoxBackup")


def refuses(text, function, *args):
    try:
        function(*args)
    except b.Stop as problem:
        assert text in str(problem), problem
    else:
        raise AssertionError(f"Expected a refusal: {text}")


def shell(command, **options):
    print("$", command, flush=True)
    return subprocess.run(["/bin/zsh", "-lc", command], check=True, stdout=subprocess.PIPE, text=True, **options).stdout


def installed():
    assert b.TOOLS == PLACE / "tools", b.TOOLS
    b.check_tools()
    b.check_versions(b.base_environment())
    assert shell("command -v boxbackup").strip() == str(PLACE / "boxbackup")
    assert "recover" in shell("boxbackup --help")
    for change, undo in (("chmod g+w", "chmod g-w"), (f"chown {os.getuid()}", "chown root")):
        subprocess.run(f"sudo {change} {PLACE}/tools/rclone", shell=True, check=True)
        refuses("unprotected", b.check_tools)
        subprocess.run(f"sudo {undo} {PLACE}/tools/rclone", shell=True, check=True)
    person = shell("id -un").strip()
    for place in (PLACE, PLACE / "tools", PLACE / "tools/rclone"):
        shell(f"sudo chmod +a 'user:{person} allow write' {place}")
        refuses("access control list", b.check_tools)
        shell(f"sudo chmod -N {place}")
    b.check_tools()
    print("PASS installation and its protection")


def ordinary_use():
    with tempfile.TemporaryDirectory() as home:
        env = dict(HOME=home, PATH="/usr/bin:/bin", TERM="xterm-256color", LANG="en_US.UTF-8")
        terminal = Terminal([str(PLACE / "boxbackup"), "backup"], env)
        seen = terminal.finish()
        assert terminal.status == 1 and "has no backup set up" in seen, seen
        terminal = Terminal([str(PLACE / "boxbackup"), "passwords"], env)
        terminal.expect("press Return to erase")
        os.write(terminal.fd, b"\n")
        seen = terminal.finish()
        assert terminal.status == 0 and seen.index("\033[?1049h") < seen.index("Vault1-") < seen.index("\033[?1049l")
        words = [word for word in seen.split() if "1-" in word and word.count("-") == 14]
        assert len(words) == len(b.NAMES) == 7, words
        for name, word in zip(b.NAMES, words):
            assert b.understood(name, word) == word and len(word) <= 128
            assert any(c.isupper() for c in word) and any(c.islower() for c in word) and any(c.isdigit() for c in word)
        assert not any(p.is_file() and b"1-" in p.read_bytes() for p in Path(home).rglob("*"))
    print("PASS passwords and first use")


def drives():
    with tempfile.TemporaryDirectory() as folder:
        volumes = MacVolumes(Path(folder).resolve())
        try:
            refuses("not APFS (Encrypted)", b.inspect_volume, volumes.plain)
            drive = volumes.make("Lock Test")
            uuid = b.inspect_volume(drive)
            password = volumes.used["Lock Test"]
            subprocess.run(["diskutil", "apfs", "lockVolume", uuid], check=True, stdout=subprocess.DEVNULL)
            refuses("No drive named", b.inspect_volume, drive)
            for attempt, works in ((password[:-1] + ("z" if password[-1] != "z" else "a"), False), (password, True)):
                done = subprocess.run(["diskutil", "apfs", "unlockVolume", uuid, "-stdinpassphrase"],
                                      input=attempt.encode(), capture_output=True)
                assert (done.returncode == 0) == works, done
            assert b.inspect_volume(drive) == uuid
            refuses("No drive named", b.inspect_volume, Path("/Volumes/Nothing Here"))
            # The same accented name, stored in either of the two ways, is found however it is typed.
            for form in ("NFC", "NFD"):
                name = unicodedata.normalize(form, f"Caf\u00e9 {form}")
                made = volumes.make(name)
                for typed in ("NFC", "NFD"):
                    found = b.find_volume(unicodedata.normalize(typed, name))
                    assert b.inspect_volume(found) == b.inspect_volume(made), (form, typed, found)
            refuses("No drive named", b.find_volume, "caf\u00e9 nfc")
            assert b.filevault_on() in (True, False)
        finally:
            volumes.close()
    print("PASS encrypted drives and 270-bit drive passwords")


def foreign_drive():
    """A copy from a drive in another format, like the one that step 4 makes, is compared correctly."""
    with tempfile.TemporaryDirectory() as folder:
        name = "Old " + os.urandom(3).hex()
        image = Path(folder) / "old.dmg"
        subprocess.run(["hdiutil", "create", "-size", "64m", "-fs", "ExFAT", "-volname", name, str(image)],
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["hdiutil", "attach", "-nobrowse", str(image)], check=True, stdout=subprocess.DEVNULL)
        old, new, env = b.VOLUMES / name, Path(folder) / "new", dict(HOME=folder, PATH="/usr/bin:/bin", TERM="xterm")
        try:
            (old / "Trips").mkdir()
            (old / "Trips/caf\u00e9.txt").write_text("hello")
            attribute(old / "Trips/caf\u00e9.txt", "blue")
            assert (old / "Trips/._caf\u00e9.txt").exists(), list((old / "Trips").iterdir())
            shutil.copytree(old, new, ignore=shutil.ignore_patterns("._*", *b.SKIPPED))
            attribute(new / "Trips/caf\u00e9.txt", "blue")

            def compare(status, text):
                terminal = Terminal([str(PLACE / "boxbackup"), "compare"], env)
                terminal.answer("the originals: ", name)
                terminal.answer("the copy: ", str(new.resolve()))
                seen = terminal.finish()
                assert terminal.status == status and text in seen, seen
                return seen
            compare(3, "possible metadata companion missing")
            attribute(new / "Trips/caf\u00e9.txt", "red")
            compare(3, "different tags or attributes: ")
        finally:
            subprocess.run(["hdiutil", "detach", "-force", str(old)], check=False, stdout=subprocess.DEVNULL)
    print("PASS comparison with a drive in another format")


def updates():
    """An unapproved version must stop before either binary gets to run."""
    b.check_versions(b.base_environment())
    saved = b.PINS["rclone"]
    try:
        b.PINS["rclone"] = "0"*64
        refuses("Unexpected rclone", b.check_versions, b.base_environment())
    finally:
        b.PINS["rclone"] = saved
    print("PASS exact version pins")


for test in (installed, ordinary_use, drives, foreign_drive, updates):
    test()
