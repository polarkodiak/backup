"""Check the installed program on a disposable Mac: protection, drives and passwords."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import unicodedata
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs
from fixture import APPLE_CONNECTIONS, NO_FORK, Drives, Terminal, b, companion
from scenarios import MacVolumes, attribute

if sys.platform != "darwin" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
    sys.exit("This test runs only on GitHub's disposable Macs.")
PLACE = Path("/Library/RRBackup")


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
    b.check_builds()
    assert shell("command -v rrbackup").strip() == str(PLACE / "rrbackup")
    assert "rescue" in shell("rrbackup --help")
    # The programs of macOS that the guides use directly.
    known = shell("fdesetup help 2>&1 || true")
    assert "changerecovery" in known and "validaterecovery" in known, known
    assert shell("command -v jq").strip() == "/usr/bin/jq" and shell("echo '[1]' | /usr/bin/jq -r '.[0]'") == "1\n"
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


def own_programs():
    """Every program that the guides use is part of macOS itself. python3 and git are not: until someone installs Apple's
    command line tools, those files only open a window that offers to install them. The installer needs python3 and asks."""
    used = set()
    for page in Path(__file__).resolve().parents[1].glob("*/*.md"):
        used |= {word for word in docs.commands_in(page.read_text())
                 if any((Path(folder) / word).is_file() for folder in ("/bin", "/usr/bin", "/sbin", "/usr/sbin"))}
    assert docs.PROGRAMS <= used, used
    for name in sorted(used - {"xcode-select"}):  # This one is there to install the others.
        path = next(Path(folder) / name for folder in ("/bin", "/usr/bin", "/sbin", "/usr/sbin") if (Path(folder) / name).is_file())
        opened = subprocess.run(["otool", "-L", str(path)], capture_output=True, text=True).stdout
        assert "xcselect" not in opened, f"{path} works only with Apple's command line tools"
    assert "xcselect" in subprocess.check_output(["otool", "-L", "/usr/bin/python3"], text=True)  # So this is how to see it.
    print("PASS programs that the guides use:", *sorted(used))


def tags():
    """Finder tags and other attributes belong to a copy, so they change the value that shows whether it is still the same."""
    with tempfile.TemporaryDirectory() as folder:
        one, two = Path(folder).resolve() / "one", Path(folder).resolve() / "two"

        def attribute_of_both(name, value):
            for path in (one, two):
                subprocess.run(["xattr", "-wx", name, value.encode().hex(), str(path / "a.txt")], check=True)

        def compare():
            seen = io.StringIO()
            with patch("builtins.input", side_effect=[str(one), str(two)]), patch.object(b, "stay_awake"), patch.object(b, "ROOT", Path(folder)), \
                 contextlib.redirect_stdout(seen):
                b.compare_folders()
            return re.findall(r"\b[0-9a-f]{64}\b", seen.getvalue())
        for path in (one, two):
            path.mkdir()
            (path / "a.txt").write_text("x")
        values, old = zip(compare())
        for name, value in (("com.apple.metadata:_kMDItemUserTags", "red"), ("com.apple.metadata:_kMDItemUserTags", "blue"),
                            ("com.apple.ResourceFork", "fork"), ("com.apple.ResourceFork", "Fork"), ("mine", "1")):
            attribute_of_both(name, value)
            new, same = compare()
            assert new not in values and (same,) == old, (name, value)
            values += (new,)
            subprocess.run(["xattr", "-wx", name, "00", str(two / "a.txt")], check=True)
            refuses("DIFFERENT", compare)
            attribute_of_both(name, value)
        attribute_of_both("com.apple.quarantine", "0081;00000000;Safari;")  # macOS changes these by itself.
        assert compare()[0] == values[-1]
    print("PASS the value of a copy covers its tags")


def ordinary_use():
    with tempfile.TemporaryDirectory() as home:
        env = dict(HOME=home, PATH="/usr/bin:/bin", TERM="xterm-256color", LANG="en_US.UTF-8")
        terminal = Terminal([str(PLACE / "rrbackup"), "backup"], env)
        seen = terminal.finish()
        assert terminal.status == 1 and "has no backup set up" in seen, seen
        terminal = Terminal([str(PLACE / "rrbackup"), "passwords"], env)
        terminal.answer("or HostBrr? ", "Hetzner")
        terminal.expect("press Return to erase")
        os.write(terminal.fd, b"\n")
        seen = terminal.finish()
        assert terminal.status == 0 and seen.index("\033[?1049h") < seen.index("Main1-") < seen.index("\033[?1049l")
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
            said = subprocess.run(["fdesetup", "status"], capture_output=True, text=True)
            print("FileVault on this Mac:", said)
            assert said.returncode == 0 and re.fullmatch(r"FileVault is O(n|ff)\.\n", said.stdout) and b.filevault_on() == (said.stdout == "FileVault is On.\n"), said
        finally:
            volumes.close()
    print("PASS encrypted drives and 270-bit drive passwords")


def answers():
    """The tests on other computers use fixture.Drives in place of diskutil. A real Mac has to say the same things in the same way."""
    header = Path(shell("xcrun --show-sdk-path").strip()) / "System/Library/Frameworks/IOKit.framework/Headers/storage/IOStorageProtocolCharacteristics.h"
    names = set(re.findall(r'#define kIOPropertyPhysicalInterconnectType\w+\s+"([^"]+)"', header.read_text(errors="replace")))
    print("Apple's names for how a drive is connected:", sorted(names))
    assert names - {"Physical Interconnect"} == APPLE_CONNECTIONS, names  # That one is the name of the property.
    with tempfile.TemporaryDirectory() as folder:
        volumes, like = MacVolumes(Path(folder).resolve()), Drives()
        try:
            drive = volumes.make("Answers")
            like.add("Answers", "")
            (entry, container), = b.apfs_volumes("APFSVolumeUUID", b.describe_volume(drive)["VolumeUUID"])
            whole = container["PhysicalStores"][0]["DeviceIdentifier"]
            pairs = dict(volume=(like.info("/Volumes/Answers"), b.describe_volume(drive)), part=(like.info("disk4s2"), b.describe_volume(whole)),
                         device=(like.info("disk4"), b.describe_volume(b.describe_volume(whole)["ParentWholeDisk"])),
                         container=(like.containers()[0], container), entry=(like.containers()[0]["Volumes"][0], entry))
            wrong = {}
            for what, (ours, real) in pairs.items():
                print(f"What macOS says about a {what}:", {key: value for key, value in real.items() if key != "Volumes"})
                wrong.update({(what, key): (value, real.get(key)) for key, value in ours.items() if type(real.get(key)) is not type(value)})
            wrong.update({("entry", key): (value, entry.get(key)) for key, value in pairs["entry"][0].items()
                          if key not in ("DeviceIdentifier", "APFSVolumeUUID") and entry.get(key) != value})
            wrong.update({(what, "WholeDisk"): real.get("WholeDisk") for what, (ours, real) in pairs.items() if ours.get("WholeDisk") not in (None, real.get("WholeDisk"))})
            # Until macOS has encrypted everything, the drive isn't accepted.
            with open(volumes.plain / "data", "wb") as file:
                for _ in range(96):
                    file.write(os.urandom(1 << 24))
            uuid, seen = b.describe_volume(volumes.plain)["VolumeUUID"], []
            subprocess.run(["diskutil", "apfs", "encryptVolume", uuid, "-user", "disk", "-stdinpassphrase"], input=b.new_password("Drive").encode(), check=True,
                           stdout=subprocess.DEVNULL)
            for _ in range(3000):
                (entry, _), = b.apfs_volumes("APFSVolumeUUID", uuid)
                try:
                    accepted = b.inspect_volume(volumes.plain) == uuid
                except b.Stop:
                    accepted = False
                (after, _), = b.apfs_volumes("APFSVolumeUUID", uuid)
                state = {key: entry.get(key) for key in ("Encryption", "FileVault", "Locked", "CryptoMigrationOn")}
                if state not in seen:
                    seen.append(state)
                assert accepted <= (after["Encryption"] and not after["CryptoMigrationOn"]), (entry, after)
                if accepted:
                    break
                time.sleep(.1)
            print("While macOS encrypts a drive, it says:", *seen, sep="\n  ")
            assert accepted, "macOS didn't finish encrypting the drive"
            assert not wrong, f"macOS answers differently: {wrong}"
        finally:
            volumes.close()
    print("PASS the answers of macOS")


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
            # What macOS really writes there. The other tests imitate it.
            seen, tagged = {}, old / "Trips/caf\u00e9.txt"
            for tag, value in ((None, None), ("com.apple.FinderInfo", "4a504547676f676c" + "00" * 24), ("com.apple.metadata:_kMDItemUserTags", "ff" * 90), ("empty", ""),
                                ("com.apple.ResourceFork", "00" * 300)):
                for place in (old, new) if tag else ():
                    subprocess.run(["xattr", "-wx", tag, value, str(place / "Trips/caf\u00e9.txt")], check=True)
                body = tagged.with_name("._" + tagged.name).read_bytes()
                parts = {kind: body[start:start + length] for kind, start, length in
                         (struct.unpack(">III", body[26 + 12 * number:38 + 12 * number]) for number in range(struct.unpack(">H", body[24:26])[0]))}
                print(f"A companion file after setting {tag}: {len(body)} bytes,", {kind: (len(part), part[:32].hex()) for kind, part in parts.items()}, "attributes:",
                      {key: len(value) for key, value in b.attributes(tagged).items()})
                seen[tag] = parts, b.companion(tagged.with_name("._" + tagged.name), tagged)
            assert all(fine for _, fine in seen.values()), seen
            assert seen[None][0].get(2, NO_FORK) == NO_FORK, seen[None][0][2]

            def compare(status, text):
                terminal = Terminal([str(PLACE / "rrbackup"), "compare"], env)
                terminal.answer("the originals: ", name)
                terminal.answer("the copy: ", str(new.resolve()))
                seen = terminal.finish()
                assert terminal.status == status and text in seen, seen
                return seen

            def by_hand(*words):
                """The block that BY-HAND.md uses for the same thing."""
                block, = [body for _, body in docs.blocks((docs.ROOT / "hetzner/BY-HAND.md").read_text()) if "compare_both() {" in body]
                block = block.replace('one="/Volumes/', f'one="{new.resolve().parent}/')
                done = subprocess.run(["zsh", "-f"], input=f"{block}{new.name}\n{name}\n", capture_output=True, text=True, env=dict(env, LANG="en_US.UTF-8", PATH="/usr/bin:/bin:/usr/sbin:/sbin"))
                assert all(re.search(text, done.stdout) for text in words) and not done.stderr, done
            assert "1 companion file(s)" in compare(0, "SAME. All 1 files")
            by_hand(r"Not compared: \d files", "1 files are the same.\nThe same: yes")
            # A file of one's own can have such a name too.
            for name_of_file in ("note", "._note"):
                (old / "Trips" / name_of_file).write_text("mine")
            shutil.copy2(old / "Trips/note", new / "Trips/note")
            assert "/Trips/._note" in compare(3, "missing in the copy: ")
            by_hand(r"Only on the drive: Trips/\._note\n", "2 files are the same, 1 items are missing or different.\nThe same: NO")
            (old / "Trips/._note").unlink()
            compare(0, "SAME. All 2 files")
            by_hand("2 files are the same.\nThe same: yes")
            # It has macOS's form, but holds more than macOS shows.
            (old / "Trips/._note").write_bytes(companion(more=b"secret"))
            assert "/Trips/._note" in compare(3, "missing in the copy: ")
            (old / "Trips/._note").unlink()
            attribute(new / "Trips/caf\u00e9.txt", "red")
            compare(3, "different tags or attributes: ")
        finally:
            subprocess.run(["hdiutil", "detach", "-force", str(old)], check=False, stdout=subprocess.DEVNULL)
    print("PASS comparison with a drive in another format")


def offline_copy():
    """An offline copy must be on another device. This looks at the devices of real drives and disk images."""
    info = b.describe_volume("disk0")
    print("The Mac's own drive:", {key: info.get(key) for key in ("BusProtocol", "VirtualOrPhysical", "ParentWholeDisk")})
    with tempfile.TemporaryDirectory() as folder:
        images = []
        try:
            for name in ("one", "two"):
                (Path(folder) / name).mkdir()
                images.append(MacVolumes((Path(folder) / name).resolve()))
            tag = os.urandom(3).hex()
            source, same, other = [box.make(f"{name} {tag}") for box, name in
                                   zip((images[0], images[0], images[1]), ("Source", "Same", "Other"))]
            for place in (source, same / "Restored-x", other / "Restored-x"):
                place.mkdir(exist_ok=True)
                (place / "photo.jpg").write_text("x")

            # What this Mac has recorded: the drive, a backup of it, and where that was restored.
            root, sid = Path(folder) / "records", "b" * 64
            root.mkdir(mode=0o700)
            state = dict(format=2, provider="hetzner", login="u1-sub1", source=str(source), uuid=b.inspect_volume(source), repository="a" * 64,
                         snapshots=[dict(id=sid, kind="drive", time="2026-01-01 10:00", status_id="c" * 64, unread=0)])
            (root / "state.json").write_text(json.dumps(state))
            (root / "state.json").chmod(0o600)

            def record(copy):
                with patch.object(b, "ROOT", root):
                    b.remember(copy / "Restored-x", b.inspect_volume(copy), dict(id=sid))

            def compare(copy):
                with patch("builtins.input", side_effect=[source.name, f"{copy.name}/Restored-x"]), patch.object(b, "ROOT", root), \
                     patch.object(b, "stay_awake"), contextlib.redirect_stdout(io.StringIO()) as output:
                    b.compare_folders(offline=True)
                return output.getvalue()
            refuses("disk image", compare, other)
            describe = b.describe_volume

            def as_if_real(item):
                return dict(describe(item), BusProtocol="USB", VirtualOrPhysical="Physical")
            with patch.object(b, "describe_volume", as_if_real):
                assert b.physical_drives(source) == b.physical_drives(same) != b.physical_drives(other)
                refuses("no record that Restored-x is a finished restore", compare, other)
                record(same)
                record(other)
                seen = compare(other)
                assert "different physical drive" in seen and "SAME. All 1 files" in seen and "OFFLINE COPY VERIFIED" in seen
                assert not (other / "Restored-x").exists() and (other / "Verified-x/photo.jpg").is_file()
                refuses("same physical drive", compare, same)
                # Finder's name for it doesn't matter, only this Mac's record of that folder.
                (other / "Verified-x").rename(other / "Restored-x")
                assert "OFFLINE COPY VERIFIED" in compare(other)
        finally:
            for image in images:
                image.close()
    print("PASS offline copies on different devices")


def tools_by_hand():
    """The block in BY-HAND.md gets the same two programs from their publishers, or from the folder that the installer has saved."""
    root = Path(__file__).resolve().parents[1]
    page = (root / "hetzner/BY-HAND.md").read_text()
    block, = [body for _, body in docs.blocks(page) if "get_tools() {" in body]
    for typed in ("", str(root / "offline")):
        with tempfile.TemporaryDirectory() as home:
            done = subprocess.run(["zsh", "-f"], input=f"{block}{typed}\n", capture_output=True, text=True, cwd=home, env=dict(HOME=home, PATH="/usr/bin:/bin:/usr/sbin:/sbin", LANG="en_US.UTF-8"))
            assert done.stdout.endswith("Tools ready: yes\n"), (typed, done)
            for name, value in b.BUILDS.items():
                path = Path(home) / "tools" / name
                assert b.digest(path.read_bytes()) == value and f"{name} " in subprocess.check_output([str(path), "version"], text=True), (typed, name)
            assert sorted(path.name for path in Path(home).glob("*")) == ["tools"], typed
    print("PASS restic and rclone by hand")


def install_again():
    """Whatever is there, installing again brings back exactly the programs that belong together. Until then nothing uses others."""
    root = Path(__file__).resolve().parents[1]

    def install(*options):
        done = subprocess.run(["sh", str(root / "install.sh"), *options], capture_output=True, text=True)
        assert done.returncode == 0, done
        return done.stdout

    def right():
        b.check_tools()
        b.check_builds()
        assert (PLACE / "rrbackup").read_bytes() == (root / "backup.py").read_bytes()
        assert {path.name for path in PLACE.iterdir()} == {"tools", "rrbackup"} and {path.name for path in (PLACE / "tools").iterdir()} == {"restic", "rclone"}
    assert "FOLDER COMPLETE" in install("--check")
    right()
    with tempfile.TemporaryDirectory() as work:
        # Real programs of their publishers, but not the ones that belong to this version.
        shell("curl -fsSL https://github.com/restic/restic/releases/download/v0.19.0/restic_0.19.0_darwin_arm64.bz2"
              " | bunzip2 > restic && curl -fsSLO https://downloads.rclone.org/v1.70.0/rclone-v1.70.0-osx-arm64.zip"
              " && unzip -q -j rclone-v1.70.0-osx-arm64.zip rclone-v1.70.0-osx-arm64/rclone"
              " && echo 'f6c965a0f7f59464614130d79246479d48e2aa6780c34d27df6e48c8ee0308bd  restic' | shasum -a 256 -c"
              " && echo '9e4b332e90ab9e3820d40840ada2758f54830b9b7dd0b8204c29cc497d4e97f0  rclone' | shasum -a 256 -c", cwd=work)
        (Path(work) / "new").write_text("#!/bin/sh\necho 'restic 99.0.1 compiled with go1.99 on darwin/arm64'\n")
        for name, others in (("restic", ("restic", "new")), ("rclone", ("rclone",))):
            for other in others:
                shell(f"sudo install -o root -g wheel -m 755 {other} {PLACE}/tools/{name}", cwd=work)
                refuses(f"{name} is not the one that belongs to this version of rrbackup. Run install.sh again", b.check_builds)
                assert "INSTALLED" in install()
                right()
    # What an installation leaves behind when it is cut off, and what someone could have changed.
    for change in (f"mkdir -p {PLACE}/.stage.old/x", f"rm {PLACE}/tools/restic", f"rm {PLACE}/rrbackup", f"rm -r {PLACE}/tools", f"chmod g+w {PLACE}/tools/rclone",
                   f"chown $USER {PLACE}/tools/restic", f"chmod +a 'everyone allow add_file' {PLACE}/tools", f"chmod +a 'everyone allow write' {PLACE}/tools/rclone"):
        shell("sudo " + change)
        assert "INSTALLED" in install(), change
        right()
    # A folder in the way isn't replaced, and then nothing is called installed.
    shell(f"sudo rm {PLACE}/tools/restic && sudo mkdir {PLACE}/tools/restic")
    done = subprocess.run(["sh", str(root / "install.sh")], capture_output=True, text=True)
    assert done.returncode and "INSTALLED" not in done.stdout, done
    shell(f"sudo rm -r {PLACE}/tools/restic")
    install()
    right()
    print("PASS installing again")


failed = []
for test in (installed, own_programs, tags, ordinary_use, drives, answers, foreign_drive, offline_copy, tools_by_hand, install_again):
    try:
        test()
    except Exception:
        failed.append(test.__name__)
        print(f"FAIL {test.__name__}\n{traceback.format_exc()}", flush=True)
sys.exit(f"Failed: {', '.join(failed)}" if failed else 0)
