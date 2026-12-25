"""Check the installed program on a disposable Mac: protection, drives, passwords and updates."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import Terminal, b
from scenarios import MacVolumes

if sys.platform != "darwin" or os.environ.get("GITHUB_ACTIONS") != "true":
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
    assert "rescue" in shell("boxbackup --help")
    for change, undo in (("chmod g+w", "chmod g-w"), (f"chown {os.getuid()}", "chown root")):
        subprocess.run(f"sudo {change} {PLACE}/tools/rclone", shell=True, check=True)
        refuses("unprotected", b.check_tools)
        subprocess.run(f"sudo {undo} {PLACE}/tools/rclone", shell=True, check=True)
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
        assert terminal.status == 0 and seen.index("\033[?1049h") < seen.index("Main1-") < seen.index("\033[?1049l")
        words = [word for word in seen.split() if "1-" in word and word.count("-") == 14]
        assert len(words) == 6, words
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
            for attempt, works in ((password[:-1] + "z", False), (password, True)):
                done = subprocess.run(["diskutil", "apfs", "unlockVolume", uuid, "-stdinpassphrase"],
                                      input=attempt.encode(), capture_output=True)
                assert (done.returncode == 0) == works, done
            assert b.inspect_volume(drive) == uuid
            refuses("No drive named", b.inspect_volume, Path("/Volumes/Nothing Here"))
            assert b.filevault_on() in (True, False)
        finally:
            volumes.close()
    print("PASS encrypted drives and 270-bit drive passwords")


def updates():
    """Start from old versions and run the guide's own update commands."""
    guide = (Path(__file__).resolve().parents[1] / "README.md").read_text()
    commands = [line.strip() for line in guide.splitlines() if line.strip().startswith("sudo /Library")]
    assert len(commands) == 2, commands
    with tempfile.TemporaryDirectory() as work:
        shell("curl -fsSL https://github.com/restic/restic/releases/download/v0.19.0/restic_0.19.0_darwin_arm64.bz2"
              " | bunzip2 > restic && curl -fsSLO https://downloads.rclone.org/v1.70.0/rclone-v1.70.0-osx-arm64.zip"
              " && unzip -q -j rclone-v1.70.0-osx-arm64.zip rclone-v1.70.0-osx-arm64/rclone"
              f" && sudo install -o root -g wheel -m 755 restic rclone {PLACE}/tools/", cwd=work)
    refuses("too old", b.check_versions, b.base_environment())
    for command in commands:
        # The token only avoids GitHub's limit on anonymous requests from shared machines.
        # restic can use one since version 0.19.
        shell(command.replace("sudo ", "sudo --preserve-env=GITHUB_ACCESS_TOKEN "))
    b.check_tools()
    b.check_versions(b.base_environment())
    print("PASS updates of restic and rclone")


for test in (installed, ordinary_use, drives, updates):
    test()
