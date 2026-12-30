#!/usr/bin/python3 -I
"""Encrypted backups of one external Mac drive to a Hetzner Storage Box or a HostBrr Storagebox.

Files are encrypted on this Mac twice, by restic and then by rclone, before
anything is sent. Passwords are asked for each time and never saved.
"""
import argparse
import base64
import ctypes
import datetime
import errno
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unicodedata
import warnings

FOLDER = "mac-drive"
# What differs between the two places that can hold the backup. "folder" is where it is, seen from the login.
PROVIDERS = {
    "hetzner": SimpleNamespace(
        name="Hetzner", port=23, host=lambda login: login + ".your-storagebox.de",
        # Published at https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys
        pin="SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM",
        login="u[0-9]+-sub[0-9]+", example="Storage Box sub-account username, like u123456-sub1",
        # The sub-account sees only its own directory, so that is already the right place. A main login sees it all.
        folder="", main=True, connections=None, settings={}),
    "hostbrr": SimpleNamespace(
        name="HostBrr", port=53211, host=lambda login: "ftpus1.hostypanel.com",
        # HostBrr doesn't publish it. Its support confirmed this one, and the server showed the same, in December 2026.
        pin="SHA256:Z3yqLMaoyaRNdqrIthCF+Uf65JTsbDENBrFOjZdF7yA",
        login="[a-z0-9][a-z0-9_-]{0,31}", example="HostBrr username, like abcd1234",
        # This login also sees the folders of its control panel.
        folder=FOLDER + "/", main=False,
        # HostBrr advises at most 8 connections, blocks an address that opens many, and limits the work for
        # the disks. Pieces of 64 MB instead of 16 MB mean a quarter of the files.
        connections=8, settings={"RESTIC_PACK_SIZE": "64"}),
}
ROOT = Path.home() / ".rrbackup"
TOOLS = Path(__file__).resolve().parent / "tools"
VOLUMES = Path("/Volumes")
REPO = "rclone:secret:restic"
# Where Hetzner shows its own read-only snapshots to the main user on port 23. HostBrr has none.
BOX_SNAPSHOTS = "/home/.zfs/snapshot"
PARTS = 10
# macOS sets these itself and may not let a program restore them. They hold no user data.
PROTECTED = ("com.apple.macl", "com.apple.provenance")
# macOS changes these when a file is only opened, so a comparison ignores them too.
VOLATILE = PROTECTED + ("com.apple.lastuseddate#PS", "com.apple.quarantine")
SKIPPED = (".Spotlight-V100", ".Trashes", ".fseventsd", ".TemporaryItems", ".DocumentRevisions-V100")
# How rclone reports a stored file that is not exactly what this Mac encrypted.
DAMAGE = "failed to authenticate decrypted block|not an encrypted file|too short to be encrypted|truncated block header"
CHANGED_TARGET = "The drive to restore to changed. Run this again."
NOT_CURRENT = ("That is not the SHA-256 of this Mac's inventory. Nothing was changed.\n"
               "See 'Inventory does not match' in RECOVERY.md.")
UNSAID = "Run the command again. If that doesn't help, see 'When something goes wrong' in RECOVERY.md."
NO_ANSWER = "macOS doesn't say everything that rrbackup has to know about the connected drives.\n" + UNSAID
NOT_OFFLINE = "See 'Not an offline copy' in RECOVERY.md."
NO_DEVICE = "macOS doesn't say which device holds this drive. " + NOT_OFFLINE
# The names that macOS has for the ways to connect a real drive. It has others for a disk image or a virtual disk.
CONNECTIONS = ("USB", "PCI-Express", "PCI", "SATA", "ATA", "SAS", "SCSI Parallel Interface", "FireWire",
               "Fibre Channel Interface", "Secure Digital", "Apple Fabric")
CHANGED = "Other backups appeared or disappeared online meanwhile. To see them: rrbackup list"
# The SHA-256 of restic 0.20.0 and rclone 1.76.1 for Macs with Apple silicon. install.sh installs exactly these.
BUILDS = {"restic": "9263cc41641f056b32a09ac133974bed8359d3310d2f42f9e9e46b19760d80bf",
          "rclone": "51a57a38e5f45fab1ab3e0b90f97674b3d66180719bc89018ace9b99d78761f5"}
# No i, l, o or u, so a handwritten password can't be misread.
ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
NAMES = ("Main", "Access", "Crypt", "Salt", "Restic", "Drive", "Copy")
# 54 random characters of 5 bits each are 270 bits, above the 256-bit keys they protect.
RANDOM, CHECKS = 54, 2


class Stop(Exception):
    """A problem explained to the person. The status becomes the exit code."""

    def __init__(self, message, status=1):
        super().__init__(message)
        self.status = status


class Damaged(Stop):
    """The outer encryption proves that something stored online was changed. name is the file in which that is."""

    def __init__(self, name):
        super().__init__("Data in the online backup is damaged. See 'Damaged backup' in RECOVERY.md.")
        self.name = name


def require(condition, message):
    if not condition:
        raise Stop(message)


def shown(text):
    """A file name could hold codes that change what Terminal shows. Make them visible as ?"""
    return re.sub("[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]", "?", str(text))


def spelled(path):
    """The path of a stored file, written so that names with unusual characters can be told apart and typed. A character
    that can't be seen or typed becomes its number, such as \\u202f, and a backslash is doubled."""
    text = "".join("\\\\" if c == "\\" else c if c.isprintable() else f"\\u{ord(c):04x}" if ord(c) < 0x10000
                   else f"\\U{ord(c):08x}" for c in path)
    return text[:-1] + "\\u0020" if text.endswith(" ") else text


def unspelled(text):
    """The path that someone typed the way spelled writes it."""
    code = r"\\(\\|u[0-9a-fA-F]{4}|U0010[0-9a-fA-F]{4}|U000[0-9a-fA-F]{5})"
    require("\\" not in re.sub(code, "", text), "Type a path exactly as rrbackup find shows it. A backslash in a name is doubled there.")
    return re.sub(code, lambda m: "\\" if m[1] == "\\" else chr(int(m[1][1:], 16)), text)


def nfc(text):
    """Accented letters can be stored in two ways. Use one of them to compare names."""
    return unicodedata.normalize("NFC", str(text))


# Passwords ------------------------------------------------------------------

def check_characters(name, body):
    return "".join(ALPHABET[byte % 32] for byte in hashlib.sha256((name + body).encode()).digest()[:CHECKS])


def written(name, body):
    return name + "1-" + "-".join(body[i:i + 4] for i in range(0, len(body), 4))


def new_password(name):
    """Random characters, then two that depend on them and catch all but 1 in 1024 typing mistakes."""
    body = "".join(secrets.choice(ALPHABET) for _ in range(RANDOM))
    return written(name, body + check_characters(name, body))


def understood(name, typed):
    """Return the exact password for something typed from paper or pasted."""
    text = re.sub(r"[\s-]", "", typed).lower()
    for other in NAMES:
        if other != name and re.match(other.lower() + "[1il]", text):
            raise Stop(f"That is the {other} password. This prompt needs {name}.")
    start = re.match(name.lower() + "[1il]", text)
    # Anything else could be weaker than 256 bits, so it is refused.
    require(start, f"The {name} password must be one made by rrbackup passwords. It starts with {name}1-")
    body = text[start.end():].translate(str.maketrans("oil", "011"))
    length = RANDOM + CHECKS
    require(len(body) == length, f"That has {len(body)} letters and digits after {name}1- but needs {length}.")
    require(set(body) <= set(ALPHABET) and check_characters(name, body[:RANDOM]) == body[RANDOM:],
            f"There is a typing mistake in the {name} password.")
    return written(name, body)


def ask(prompt):
    """The answer to any other question. A password typed there by mistake must not get into a path, a name or a login."""
    text = input(prompt)
    plain = re.sub(r"[\s-]", "", text)
    # A name can start like that too, but not with this many letters and digits.
    named = re.match("(" + "|".join(NAMES) + ")[1il]", plain, re.I) and len(re.sub("[^0-9A-Za-z]", "", text)) > RANDOM - 10
    # Without its name, it still has many groups of four. Only an Inventory SHA-256 may be written like that too.
    groups = re.search(r"(?:\b[0-9A-Za-z]{4}[\s-]+){8}", text) and not re.fullmatch("[0-9a-fA-F]+", plain)
    body = plain.lower().translate(str.maketrans("oil", "011"))
    bare = len(body) == RANDOM + CHECKS and any(check_characters(name, body[:RANDOM]) == body[RANDOM:] for name in NAMES)
    require(not named and not groups and not bare, "That looks like a password, but this question is for something else. Nothing was sent.\n"
                                      "Close this Terminal window, because the password is visible in it.")
    return text


def ask_password(name):
    while True:
        try:
            return understood(name, getpass.getpass(f"{name} password: "))
        except Stop as problem:
            print(problem, "Try again, or press Control-C to stop.")


def show_passwords():
    """Use the alternate screen, so nothing stays in Terminal's history."""
    require(sys.stdout.isatty(), "Show passwords only in a private Terminal window.")
    provider = PROVIDERS[ask_provider()]
    print("\033[?1049h\033[H\033[2J", end="")
    try:
        print("These new passwords are shown once and saved nowhere.\n")
        for name in NAMES:
            if name != "Main" or provider.main:
                print(" ", new_password(name))
        print("\nCopy each one exactly, as the guide explains.")
        print("They can't open a backup that was made with other passwords.\n")
        input("When all of them are on paper, press Return to erase this screen. ")
    finally:
        print("\033[2J\033[?1049l", end="", flush=True)
        empty = clear_clipboard()
    print("Passwords erased from the screen" + (", and the clipboard is empty." if empty else "."))


# Files on this Mac ----------------------------------------------------------

def private(path, directory=False):
    info = path.lstat()
    require(not path.is_symlink() and info.st_uid == os.getuid() and not info.st_mode & 0o077
            and (path.is_dir() if directory else path.is_file()),
            f"{path} has unexpected ownership, permissions or type.")


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def provider_of(state):
    """Records from before there was a choice don't name a provider. They are all from Hetzner."""
    return PROVIDERS[state.get("provider", "hetzner")]


def valid_status(item):
    """How many items a backup lacks, with the ID of the note that says so. Without a note, both are None."""
    note, unread = item["status_id"], item["unread"]
    return note is None and unread is None or valid_id(note) and type(unread) is int and unread >= 0


def valid(state):
    """Whether these are records that rrbackup could have written."""
    try:
        rows = state["snapshots"]
        return (state["format"] in (1, 2) and isinstance(rows, list) and isinstance(state["uuid"], str)
                and bool(re.fullmatch(provider_of(state).login, state["login"]))
                and Path(state["source"]).parent == VOLUMES and Path(state["source"]).name != ".."
                and (valid_id(state["repository"]) or state["repository"] is None and not rows)
                and all(valid_id(row["id"]) and row["kind"] in ("drive", "test")
                        and bool(re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}", row["time"])) for row in rows)
                and (state["format"] == 1 or all(map(valid_status, rows)))
                and len({row["id"] for row in rows}) == len(rows))
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def parsed(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return None


def read_records():
    """This Mac's records, and the exact text that they were read from. A file that is looked at twice can be another one the
    second time, so everything in this program that belongs together comes from one look."""
    path = ROOT / "state.json"
    if not os.path.lexists(path):
        return None, None
    private(path)
    raw = path.read_bytes()
    state = parsed(raw)
    require(valid(state), f"This Mac's records in {path} are damaged. Your backup is not affected.\n"
                          "See 'Damaged records on this Mac' in RECOVERY.md.")
    return state, raw


def load():
    return read_records()[0]


def bypass_memory(handle):
    """Read and write the drive itself, not a copy that this Mac keeps in its memory."""
    if hasattr(fcntl, "F_NOCACHE"):
        fcntl.fcntl(handle, fcntl.F_NOCACHE, 1)


def settle(number):
    """Wait until the disk has really stored this file or folder. On a Mac only F_FULLFSYNC does that."""
    if hasattr(fcntl, "F_FULLFSYNC"):
        fcntl.fcntl(number, fcntl.F_FULLFSYNC)
    else:
        os.fsync(number)


def write_private(path, data):
    """Replace a file in one step, so an interruption leaves either the old or the new one."""
    handle = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with handle:
            bypass_memory(handle)
            handle.write(data)
            handle.flush()
            settle(handle.fileno())
        os.replace(handle.name, path)
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise
    # The new name is part of the folder. Without this, a power failure could still bring back the old file.
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        settle(folder)
    finally:
        os.close(folder)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def old_records(path):
    """A list of backups that nothing proves, together with its text. If this isn't one, the state is None. Whatever is
    wrong with it, that must never stop anything."""
    try:
        raw = path.read_bytes() if path.is_file() and not path.is_symlink() else b""
    except OSError:
        raw = b""
    state = parsed(raw)
    return SimpleNamespace(path=path, raw=raw, state=state if valid(state) else None)


def keep(old, raw):
    """If this list of backups knows anything that the new one doesn't, keep a copy under a name of its own. It can be the
    last thing that still knows of a backup that is gone."""
    if old.state and old.state["snapshots"] and not follows(parsed(raw), old.state):
        write_private(ROOT / f"kept-{digest(old.raw)[:16]}.json", old.raw)


def replace_records(name, raw):
    """Write one of this Mac's lists of backups. Nothing that the old one knows gets lost."""
    keep(old_records(ROOT / name), raw)
    write_private(ROOT / name, raw)


def ask_digest(prompt):
    return re.sub(r"[\s-]", "", ask(prompt)).lower()


def proven_state():
    """The records, once the person's saved value proves that nothing else changed them.

    An interrupted run can leave newer records, whose value nobody has seen. The person's value then still fits a copy:
    one with the last value shown, or the one that was used last. Whatever that copy lacks has to be confirmed.
    An interrupted run only adds to the records. If anything else is different, something else changed them."""
    latest, raw = needed_state()
    typed, state = ask_digest("The last Inventory SHA-256 you saved: "), latest
    if typed != digest(raw):
        copies = [ROOT / name for name in ("shown.json", "showing.json", "before.json") if os.path.lexists(ROOT / name)]
        for path in copies:
            private(path)
        raw = next((raw for raw in (path.read_bytes() for path in copies) if typed == digest(raw)), None)
        state = parsed(raw or b"")
        require(raw and follows(latest, state), NOT_CURRENT)
        require(state["snapshots"], "These records are damaged. See 'Inventory does not match' in RECOVERY.md.")
        print("That value is from before the last backup. Continuing from there.")
    replace_records("before.json", raw)
    return json.loads(raw), latest


def follows(latest, state):
    """Whether these records hold everything that the older ones did."""
    entries = {item["id"]: item for item in latest["snapshots"]}

    def kept(item):
        now = entries.get(item["id"], {})
        same = all(now.get(key) == item[key] for key in ("time", "kind"))
        # Records from before there were notes, or from before this one arrived, don't have it yet.
        return same and (item.get("status_id") is None or all(now.get(key) == item[key] for key in ("status_id", "unread")))
    return valid(state) and all(latest.get(key) == state.get(key) for key in ("provider", "login", "source", "repository")) \
        and all(map(kept, state["snapshots"]))


def evidence(repository, *files):
    """All other records of this backup: those on this Mac, those that were set aside, and these files. They are read once,
    here. What they know then stays known, even if their drive is unplugged a moment later.

    Nothing proves them. That is good enough for a warning, but never to accept or replace anything."""
    folders = [ROOT, *sorted(ROOT.parent.glob("rrbackup-old-*"))]
    names = ("state.json", "shown.json", "showing.json", "before.json", "kept-*.json")
    records = [old_records(path) for path in [path for folder in folders for name in names for path in sorted(folder.glob(name))] + list(files)]
    unreadable = [item.path for item in records if not item.state]
    if unreadable:
        print("\nNOTE: these older records can't be read, so they can't show whether a backup is missing:")
        for path in unreadable:
            print(" ", shown(path))
    # Records of any other backup say nothing about this one.
    return [item for item in records if item.state and item.state["repository"] == repository]


def known_backups(records):
    """Every backup that any of these records knows, with the note about it."""
    found = {}
    for state in [item.state for item in records]:
        for item in state["snapshots"]:
            item = dict(dict(status_id=None, unread=None), **item)
            found[item["id"], item["status_id"]] = item
    # A record without a note says nothing more than one with it.
    noted = {sid for sid, note in found if note}
    return [item for (sid, note), item in found.items() if note or sid not in noted]


def show_inventory(raw):
    """raw is what this run has just stored or read. Whatever else could be in the file by now must not get a value."""
    # A run can be cut off right before or after this value appears. With two copies, both this value and the one before
    # it are accepted then.
    replace_records("showing.json", raw)
    print("Inventory SHA-256:", digest(raw), flush=True)
    replace_records("shown.json", raw)


def needed_state():
    state, raw = read_records()
    require(state, "This Mac has no backup set up. For a first backup use: rrbackup start\n"
                   "For an existing backup use: rrbackup recover")
    require(state["snapshots"], "Setup was interrupted. Finish it with: rrbackup start")
    return state, raw


def packed(state):
    assert valid(state), "invalid records"
    return json.dumps(state, indent=2).encode() + b"\n"


def save(state):
    """Store the records, and return their text."""
    raw = packed(state)
    replace_records("state.json", raw)
    return raw


def describe_volume(path):
    return plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "info", "-plist", str(path)]))


def apfs_containers():
    return plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "apfs", "list", "-plist"])).get("Containers")


def apfs_volumes(key, value):
    """The entries of macOS's own list that have this value, each with its container. Locked volumes are in it too.
    An entry that doesn't say it could be the one that matters, so then nothing can be concluded from the list."""
    containers = apfs_containers()
    complete = value and isinstance(containers, list) and all(isinstance(container.get("Volumes"), list) for container in containers)
    volumes = [(volume, container) for container in containers for volume in container["Volumes"]] if complete else []
    require(complete and all(isinstance(volume.get(key), str) and volume[key] for volume, _ in volumes), NO_ANSWER)
    return [(volume, container) for volume, container in volumes if volume[key] == value]


def no_drive(name):
    found = ", ".join(sorted(p.name for p in VOLUMES.iterdir())) if VOLUMES.is_dir() else ""
    return Stop(f"No drive named {shown(name)} is connected and unlocked. Found: {shown(found)}")


def find_volume(name):
    """The connected drive with this name, spelled the way macOS stores it."""
    for path in VOLUMES.iterdir() if VOLUMES.is_dir() else ():
        if nfc(path.name) == nfc(name):
            return path
    raise no_drive(name)


def inspect_volume(path):
    """Return the UUID of an unlocked, encrypted, external APFS volume."""
    if path.is_symlink() or not path.is_dir() or not os.path.ismount(path):
        raise no_drive(path.name)
    info = describe_volume(path)
    require(nfc(info.get("MountPoint")) == nfc(path) and info.get("Internal") is False
            and info.get("VolumeUUID"), f"{path.name} is not an external drive.")
    # Each of these has to be there and right. Something that macOS doesn't say must never count as fine.
    wanted = dict(Encryption=True, FileVault=True, Locked=False, CryptoMigrationOn=False)
    listed = [volume for volume, _ in apfs_volumes("DeviceIdentifier", info.get("DeviceIdentifier"))]
    require(info.get("FilesystemType") == "apfs" and info.get("FileVault") is True and len(listed) == 1
            and all(listed[0].get(key) is value for key, value in wanted.items()) and listed[0].get("APFSVolumeUUID") == info["VolumeUUID"],
            f"{path.name} is not APFS (Encrypted), or macOS has not finished encrypting it.")
    return info["VolumeUUID"]


def case_sensitive(path):
    """Whether this disk can hold two names that differ only in capitals. 11 is macOS's _PC_CASE_SENSITIVE."""
    answer = os.pathconf(path, 11) if sys.platform == "darwin" else 0
    require(answer in (0, 1), f"macOS doesn't say whether {shown(path.name)} tells capital letters apart. " + UNSAID)
    return answer == 1


def ask_volume(prompt):
    name = ask(prompt).strip()
    require(name and name not in (".", "..") and name.isprintable() and not set(name) & set("/\\*?[]"),
            "Type the drive's name exactly as Finder shows it. It can't contain / \\ * ? [ or ].")
    path = find_volume(name)
    return path, inspect_volume(path)


def filevault_on():
    """Only if macOS says just that. While it still encrypts, it can say more, such as how far it is."""
    result = subprocess.run(["/usr/bin/fdesetup", "status"], capture_output=True)
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    # A company can add a key of its own. macOS mentions that, and it changes nothing about the encryption.
    return not result.returncode and [line for line in lines if line != b"FileVault master keychain appears to be installed."] \
        == [b"FileVault is On."]


def stay_awake():
    subprocess.Popen(["/usr/bin/caffeinate", "-ims", "-w", str(os.getpid())])


def clear_clipboard():
    """Returns whether that worked."""
    if not subprocess.run(["/usr/bin/pbcopy"], input=b"", check=False).returncode:
        return True
    print("WARNING: could not clear the clipboard. If you pasted a password, copy any other text now.", file=sys.stderr)
    return False


# The connection -------------------------------------------------------------

def check_tools():
    """Only an administrator may be able to change the programs that see the passwords."""
    places = (Path(__file__).resolve(), TOOLS.parent, TOOLS, TOOLS / "restic", TOOLS / "rclone")
    for path in places:
        info = path.lstat() if os.path.lexists(path) else None
        require(info and info.st_uid == 0 and not info.st_mode & 0o022 and not path.is_symlink(),
                f"{path} is missing or unprotected. Run install.sh again.")
    # Access control lists can allow more than the ordinary permissions show.
    listing = subprocess.check_output(["/bin/ls", "-lde", *map(str, places)]).decode(errors="replace")
    require(not re.search(r"^\s*\d+: .* allow ", listing, re.M),
            f"An access control list on {TOOLS.parent} is unprotected. See 'Remove rrbackup from a Mac' in RECOVERY.md.")


def base_environment(cache=None):
    """restic keeps copies of what it needs often. With an empty cache, everything has to come from the online backup."""
    return dict(HOME=str(Path.home()), PATH="/usr/bin:/bin", RCLONE_CONFIG="/dev/null",
                TMPDIR=tempfile.gettempdir(), RESTIC_PROGRESS_FPS="0.5",
                RESTIC_CACHE_DIR=str(cache or Path.home() / "Library/Caches/rrbackup"),
                # Dates must mean the same to restic as to rrbackup.
                **{name: os.environ[name] for name in ("TZ",) if name in os.environ})


def run(command, env, data=b""):
    return subprocess.run(command, env=env, input=data, check=True, capture_output=True).stdout


def tool(name):
    return str(TOOLS / name)


def check_builds():
    """Use only the programs that this version was tested with. A half finished installation doesn't pass this either."""
    for name, expected in BUILDS.items():
        value = hashlib.sha256()
        with open(TOOLS / name, "rb") as handle:
            for data in iter(lambda: handle.read(1 << 22), b""):
                value.update(data)
        require(value.hexdigest() == expected, f"{name} is not the one that belongs to this version of rrbackup. Run install.sh again.")


def verified_key(scan, pin):
    offered = [line.split() for line in scan.splitlines() if not line.startswith("#")]
    offered = [f[2] for f in offered if len(f) == 3 and f[1] == "ssh-ed25519"]
    require(offered, "The server did not answer. Check the internet connection and the username.\n"
                     "See 'No answer' in RECOVERY.md.")
    for key in offered:
        found = hashlib.sha256(base64.b64decode(key, validate=True)).digest()
        if "SHA256:" + base64.b64encode(found).decode().rstrip("=") == pin:
            return "ssh-ed25519 " + key
    raise Stop("DANGER: this server is not the one it claims to be. No password was sent.\n"
               "Try another network. See 'Server identity' in RECOVERY.md.")


def ask_provider():
    typed = ask("Where is the backup stored, Hetzner or HostBrr? ").strip().lower()
    require(typed in PROVIDERS, "Type Hetzner or HostBrr. Nothing was changed.")
    return typed


def ask_login(provider):
    login = ask(f"{provider.example}: ").strip()
    require(re.fullmatch(provider.login, login), f"Expected the {provider.example}.")
    return login


def ask_main_login():
    login = ask("Storage Box main username, like u123456: ").strip()
    require(re.fullmatch("u[0-9]+", login), "Expected the main username, like u123456.")
    return login


def connect(provider, login, first="Access", login_only=False, writing=False, cache=None):
    """Verify the server, then ask for the passwords, then log in."""
    check_tools()
    check_builds()
    env = base_environment(cache)
    scan = subprocess.run(["/usr/bin/ssh-keyscan", "-T", "15", "-p", str(provider.port), "-t", "ed25519",
                           provider.host(login)], env=env, capture_output=True).stdout.decode()
    key = verified_key(scan, provider.pin)
    print("Server identity verified.")
    try:
        access, *others = [ask_password(name) for name in ((first,) if login_only else (first, "Crypt", "Salt", "Restic"))]
    finally:
        clear_clipboard()

    def obscure(value):
        return run([tool("rclone"), "obscure", "-"], env, value.encode() + b"\n").decode().strip()

    # rclone reads these from its environment only. Nothing is written to disk.
    settings = {
        "STORAGE": dict(type="sftp", host=provider.host(login), port=str(provider.port), user=login,
                        host_keys=key, host_key_algorithms="ssh-ed25519", shell_type="none",
                        disable_hashcheck="true", connections=str(provider.connections or 0),
                        **{"pass": obscure(access)}),
    }
    if not login_only:
        crypt, salt, _ = others
        settings["SECRET"] = dict(type="crypt", remote=f"storage:{provider.folder}backup", password=obscure(crypt),
                                  password2=obscure(salt), filename_encryption="standard",
                                  directory_name_encryption="true", no_data_encryption="false")
    for remote, options in settings.items():
        for option, value in options.items():
            env[f"RCLONE_CONFIG_{remote}_{option.upper()}"] = value
    env.update(provider.settings)
    box = Box(provider, env, "" if login_only else others[-1])
    try:
        box.top = box.listing("storage:")
    except subprocess.CalledProcessError as error:
        raise Stop("The server refused the login. Check the username and the "
                   f"{first} password.\n" + last_line(error))
    if not login_only and any(item["Name"] == ".ssh" for item in box.top):
        found = box.login_keys(listed=True)
        warning = ("This login also accepts SSH keys, which rrbackup never uses." if found else
                   "This login has a folder for SSH keys that can't be read, so a key may be hidden there.")
        warning += (" Whoever has such a key can\ndelete the backup, even after you change the password. "
                    "See 'SSH keys' in RECOVERY.md.")
        require(found == [] or not writing, warning + "\nNothing was changed.")
        if found != []:
            print("\nWARNING: " + warning, flush=True)
    return box


def told(line):
    """What restic says in this line of its messages. Together with --json it puts some of them into JSON."""
    text = line.decode(errors="replace")
    try:
        item = json.loads(text)
        return str(item["error"]["message"] if item["message_type"] == "error" else item["message"]) + "\n"
    except (KeyError, TypeError, ValueError):
        return text


def reading(process, stream, take, broken):
    """Give each line of this stream to take, while the caller does something else. If take fails, nobody would read the rest,
    and the program would wait forever. So then that program is ended, and the error goes to broken."""
    def read():
        try:
            for line in stream or ():
                take(line)
        except Exception as error:
            broken.append(error)
            process.kill()
    thread = threading.Thread(target=read)
    thread.start()
    return thread


def understood_all(broken):
    """An answer that wasn't read to its end, or not understood, must never count as one."""
    if broken:
        raise broken[0] if isinstance(broken[0], Stop) else Stop(
            f"restic gave an answer that rrbackup doesn't understand. {UNSAID}\nDetails: {type(broken[0]).__name__} {shown(broken[0])}")


def last_line(error):
    lines = (error.stderr or b"").decode(errors="replace").strip().splitlines()
    return "Details: " + shown(lines[-1][:300]) if lines else ""


# The online backup ----------------------------------------------------------

class Box:
    def __init__(self, provider, env, password):
        self.provider = provider
        self.env = env
        self.password = password.encode() + b"\n"
        self.top = []
        self.lost, self.unreadable = set(), set()
        self.repository = None

    def listing(self, place, *options):
        found = json.loads(run([tool("rclone"), "lsjson", place, "--retries", "1", "--low-level-retries",
                                "3", *options], self.env))
        # An entry without a name or a kind could be just the one that matters, such as a folder with SSH keys.
        require(isinstance(found, list) and all(
            isinstance(item, dict) and isinstance(item.get("IsDir"), bool)
            and all(isinstance(item.get(key), str) and item[key] for key in ("Name", "Path")) for item in found),
            "The list of files in the online storage isn't clear. " + UNSAID)
        return found

    def command(self, *args):
        limit = ["-o", f"rclone.connections={self.provider.connections}"] if self.provider.connections else []
        # With --append-only rclone refuses to delete or replace backup data.
        return [tool("restic"), "--repo", REPO, "--password-file", "/dev/stdin",
                "-o", "rclone.program=" + tool("rclone"), *limit,
                "-o", "rclone.args=serve restic --stdio --b2-hard-delete --append-only", *args]

    def unlock(self, process):
        """Give restic its password. It can have ended before, for example because of its settings. That is no problem of this
        Mac, and restic's own words say what it is. They are read after this, together with its status."""
        try:
            process.stdin.write(self.password)
            process.stdin.close()
        except BrokenPipeError:
            pass

    def watched(self, args, say, stop_if_damaged=True, take=None):
        """Run restic. Everything that it reports goes to say, and each line of its output to take. Returns its status.

        restic tries a damaged file again for up to 15 minutes, with messages that are hard to follow.
        The outer encryption proves damage at once, so three failures of the same file are enough.
        Without its settings, keys or index, nothing at all can be read, so then it always stops there."""
        process = subprocess.Popen(self.command(*args), env=self.env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE if take else None, stderr=subprocess.PIPE)
        failures, broken = {}, []
        reader = reading(process, process.stdout if take else None, take, broken)
        try:
            self.unlock(process)
            for line in process.stderr:
                text = told(line)
                damaged = re.search(r"ERROR : (\S+): .*(?:" + DAMAGE + ")", text)
                if damaged:
                    name = damaged[1]
                    final = stop_if_damaged or not name.startswith(("data/", "snapshots/"))
                    failures[name] = failures.get(name, 0) + 1
                    if failures[name] == 1:
                        print(f"\nDAMAGED: {name[:20]}. Trying it again"
                              + ("." if final else " for up to 15 minutes, then continuing."), flush=True)
                    if failures[name] == 3 and final:
                        process.kill()
                        process.wait()
                        raise Damaged(name)
                elif not (failures and text.startswith("Load(")):
                    say(text)
            status = process.wait()
        except KeyboardInterrupt:
            process.wait()
            raise
        except BaseException:
            process.kill()
            process.wait()
            raise
        finally:
            reader.join()
        understood_all(broken)
        if failures and stop_if_damaged:
            raise Damaged(next(iter(failures)))
        return status

    def restic(self, *args, take=None):
        """Run restic and return its output, unless take gets each line of it."""
        errors, waiting, output = [], [], []

        def say(text):
            errors.append(text)
            if "retrying after" in text and not waiting:
                waiting.append(text)
                print("The server doesn't answer as it should. Trying again for up to 15 minutes.", flush=True)
        status = self.watched(args, say, take=take or output.append)
        if status:
            raise subprocess.CalledProcessError(status, self.command(*args), b"".join(output), "".join(errors).encode())
        return b"".join(output)

    def visible(self, *args, stop_if_damaged=True, take=None):
        """Run restic with its progress shown, unless take gets each line of its output."""
        def say(text):
            print("\r\033[K" * bool(take) + shown(text.rstrip("\r\n")), file=sys.stderr, flush=True)
        return self.watched(args, say, stop_if_damaged, take)

    def is_empty(self):
        """Whether there is no backup yet. The folder for it must hold nothing else."""
        try:
            found = self.listing("storage:" + self.provider.folder)
        except subprocess.CalledProcessError as error:
            if error.returncode != 3:  # 3 means that there is no such folder.
                raise
            found = []
        require(not [i for i in found if not i["Name"].startswith(".") and i["Name"] != "backup"],
                "The folder for the backup already holds other files. See 'Other files are in the way' in RECOVERY.md.")
        return not any(item["Name"] == "backup" for item in found)

    def login_keys(self, folder="", listed=False):
        """Files with SSH keys that open this login. None means that the folder for them can't be read.
        listed says that the server has just shown such a folder, so it can't be missing."""
        try:
            found = self.listing(f"storage:{folder}.ssh", "--files-only")
        except subprocess.CalledProcessError as error:
            return [] if error.returncode == 3 and not listed else None  # 3 means that there is no such folder.
        # Servers look for authorized_keys and authorized_keys2. Other files there don't open anything.
        return sorted(f"{folder}.ssh/{item['Name']}" for item in found if item["Name"].startswith("authorized_keys"))

    def set_aside_unfinished(self):
        """Setup can be cut off after restic stored its key but before its settings. restic then refuses to
        start there again. Move that away, but only if these passwords show that it is nothing else."""
        if self.is_empty():
            return
        place = "storage:" + self.provider.folder
        stored = self.listing(place + "backup", "-R", "--files-only")
        readable = [item["Path"] for item in self.listing("secret:", "-R", "--files-only")]
        if len(stored) == len(readable) and len(stored) < 2 and all(p.startswith("restic/keys/") for p in readable):
            run([tool("rclone"), "moveto", place + "backup", place + ".unfinished-" + secrets.token_hex(4)], self.env)

    def identity(self):
        try:
            value = json.loads(self.restic("cat", "config", "--no-lock"))["id"]
        except subprocess.CalledProcessError as error:
            if error.returncode == 12:
                raise Stop("The Restic password does not open this backup, or the stored key that it opens is gone.")
            if error.returncode == 10:
                raise Stop("Found no backup that these Crypt and Salt passwords open. Check both, and\n"
                           "the username. Do not run start again for an existing backup.")
            raise Stop("Could not open the backup. Nothing already stored was lost. You can run the command again.\n" + last_line(error))
        require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "Unexpected answer.")
        self.repository = value
        return value

    def snapshots(self):
        """The backups by ID. "unread" says how many items each one lacks, or None if nobody confirmed it.
        "status_id" is the note that says so. Notes whose backup is gone are in self.lost."""
        rows, chosen = None, []
        self.unreadable = set()
        while rows is None:
            try:
                rows = json.loads(self.restic("snapshots", "--json", "--no-lock", *chosen)) if chosen or not self.unreadable else []
            except Damaged as problem:
                # One such entry must not keep anyone from the other backups. So leave it out, and say so.
                kind, _, sid = problem.name.partition("/")
                if kind != "snapshots" or sid in self.unreadable:
                    raise
                self.unreadable.add(sid)
                print(f"WARNING: an entry about a backup is damaged online and can't be read: {sid[:8]}. So that backup, or the\n"
                      "note whether it is complete, counts as missing now. See 'Damaged backup' in RECOVERY.md.", flush=True)
                chosen = sorted(set(self.restic("list", "snapshots", "--no-lock").decode().split()) - self.unreadable)
        require(len({row["id"] for row in rows}) == len(rows) and all(valid_id(row["id"]) for row in rows),
                "Unexpected list of backups.")
        result, notes = {}, {}
        for row in rows:
            note = re.fullmatch("of-([0-9a-f]{64}) status unread-([0-9]+)", " ".join(sorted(row.get("tags") or [])))
            if note:
                notes.setdefault(note[1], []).append((row["id"], int(note[2])))
            else:
                result[row["id"]] = row
        for row in result.values():
            found = notes.pop(row["id"], [])
            # rrbackup writes one note for each backup. If there are several, none of them counts.
            row["status_id"], row["unread"] = found[0] if len(found) == 1 else (None, None)
        self.lost = set(notes)
        return result

    def stored(self):
        """A value that changes if a file with backup data is added or removed. Their names depend on their contents.

        When restic lists files, it deletes its own copies of any that are gone online. Those are what --salvage needs."""
        return digest(" ".join(sorted(self.restic("list", "packs", "--no-lock", "--no-cache").decode().split())).encode())

    def confirm(self, snapshot, unread):
        """Store with the backup, encrypted like it, whether it is complete. Every Mac can then see it.
        Returns the ID of that note."""
        path = ROOT / "status.txt"
        write_private(path, b"The tags of this entry say how many items a backup lacks.\n")
        summary, failed = self.backup(path, "status", "of-" + snapshot, f"unread-{unread}")
        require(not failed, "Could not confirm the backup. Run backup again.")
        return summary["snapshot_id"]

    def backup(self, source, *tags, date=None):
        """Back up one folder. Returns restic's summary and the items it could not read."""
        args = ["backup", "--json", "--host", "rrbackup", "--one-file-system"]
        if date:
            args += ["--time", f"{date.astimezone():%Y-%m-%d %H:%M:%S}"]
        for tag in tags:
            args += ["--tag", tag]
        if "drive" in tags:
            for name in left_out(source):
                args += ["--exclude", str(source / name)]
        process = subprocess.Popen(self.command(*args, "--", str(source)), env=self.env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        unread, notes, summary, broken = {}, [], None, []

        def read_error(line):
            text = line.decode(errors="replace").strip()
            try:
                item = json.loads(text)
                if item["message_type"] == "error":
                    if item.get("during") != "scan":
                        unread[item["item"]] = item["error"]["message"]
                else:
                    notes.append(item.get("message", text))
            except (ValueError, KeyError, TypeError):
                notes.append(text)

        reader = reading(process, process.stderr, read_error, broken)
        try:
            self.unlock(process)
            for line in process.stdout:
                item = json.loads(line)
                if item.get("message_type") == "status":
                    print("\r\033[K" + progress(item), end="", flush=True)
                elif item.get("message_type") == "summary":
                    summary = item
            status = process.wait()
        except KeyboardInterrupt:
            process.wait()
            raise
        except BaseException as error:
            process.kill()
            process.wait()
            if not isinstance(error, (AttributeError, TypeError, ValueError)):
                raise
            broken.append(error)
        finally:
            reader.join()
            print("\r\033[K", end="", flush=True)
        understood_all(broken)
        if status not in (0, 3) or not summary or not summary.get("snapshot_id"):
            raise Stop("The backup did not finish. Nothing already stored was lost.\n"
                       "Fix the cause, then run the same command again. It continues where it stopped.\n"
                       + "\n".join(map(shown, notes[-3:])))
        if status == 3 and not unread:
            unread["(unknown)"] = "\n".join(notes[-3:])
        return summary, unread

    def not_stored(self, row, source, unread):
        """What is on the drive now, but not in this new backup in the same way. Reading a drive takes hours. What was changed,
        added or moved in that time can be missing from the backup, and restic doesn't say so.

        A single look takes a while too, and something can change right after it was looked at, or move to a folder that was.
        So there are two. What is stored as it was at both is stored as it was at one moment, when the second look began.
        Returns that moment too. What changes later can't be in this backup."""
        root, stored = row["paths"][0], set()

        def take(line):
            item = json.loads(line)
            if item.get("struct_type", item.get("message_type")) == "node" and item["path"].startswith(root + "/"):
                stored.add(mark(item["path"][len(root):], item["type"], item.get("size", 0), *map(nanoseconds, (item["mtime"], item["ctime"]))))
        self.restic("ls", "--json", "--no-lock", row["id"], take=take)
        found = self.different(stored, source, unread)
        began = datetime.datetime.now()
        found.update(self.different(stored, source, unread))
        return found, began

    def different(self, stored, source, unread):
        """One look at the whole drive. stored has a value for each item in the backup."""
        found, waiting, skipped, device = {}, [source], left_out(source), source.stat().st_dev
        while waiting:
            folder = waiting.pop()
            try:
                names = sorted(os.listdir(folder))
            except OSError as error:
                found[str(folder)] = f"can't be read now ({error.strerror})"
                continue
            for path in [folder / name for name in names if folder != source or name not in skipped]:
                if str(path) in unread:
                    continue
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    continue  # It is gone, so nothing is missing from the backup.
                except OSError as error:
                    found[str(path)] = f"can't be read now ({error.strerror})"
                    continue
                kind = KINDS.get(stat.S_IFMT(info.st_mode))
                if info.st_dev != device:
                    found[str(path)] = "is another drive that is connected inside this one, so it was left out"
                    continue
                # Finder rewrites .DS_Store files at any time. A socket holds no data, and restic doesn't store it.
                if not kind or path.name == ".DS_Store" and kind == "file":
                    continue
                if mark(str(path)[len(str(source)):], kind, info.st_size, info.st_mtime_ns, info.st_ctime_ns) not in stored:
                    found[str(path)] = "changed while the backup ran"
                if kind == "dir":
                    waiting.append(path)
        return found

    def located(self, row, typed):
        """The exact path in this backup of something typed as rrbackup find shows it, or "" for everything."""
        path = unspelled(typed).rstrip("/")
        if not path:
            return ""
        require(path.startswith("/") and ".." not in path.split("/"),
                "The path must start with / and be exactly as rrbackup find shows it.")
        root = row["paths"][0]
        # Accented letters can be stored in two ways, and nobody can see which one it is.
        forms = list(dict.fromkeys([path] + [unicodedata.normalize(form, path) for form in ("NFC", "NFD")]))
        lines = self.restic("ls", "--json", "--no-lock", row["id"], *(root + form for form in forms)).splitlines()
        stored = {item.get("path"): item for item in map(json.loads, lines)}
        found = [form for form in forms if root + form in stored]
        require(found, f"Nothing in this backup matches {shown(typed)}. Capital letters count.\n"
                       "Use rrbackup find to get the exact path."
                       + f"\nLeave out {shown(root)}. The path starts below the drive's name." * path.startswith(root + "/"))
        item = stored[root + found[0]]
        print("Found: " + {"file": f"a file, {size(item.get('size', 0))}", "dir": "a folder"}.get(item["type"], "a link or special file"))
        return found[0]

    def restore(self, row, parent, inside=""):
        """Restore into a new folder. Existing files are never touched. The name of the folder says that it isn't
        finished until the caller changes it."""
        target = free_name(parent, f"Unfinished-{moment(row):%Y-%m-%d-%H%M}-{row['id'][:8]}")
        target.mkdir(mode=0o700)
        args = ["restore", row["id"] + ":" + row["paths"][0], "--target", str(target), "--no-lock",
                "--verify", "--overwrite", "never", "--json", "--verbose=2"]
        for name in PROTECTED:
            args += ["--exclude-xattr", name]
        if inside:
            args += ["--include", re.sub(r"([*?\[\]\\])", r"\\\1", inside)]
        print(f"Restoring to {shown(target)}\nDon't open this folder until the restore is finished.", flush=True)
        summaries, skipped = [], {}

        def take(line):
            """If something is in the way, restic leaves out what belongs there, and still ends without an error."""
            item = json.loads(line)
            if item["message_type"] == "status":
                print("\r\033[K" + progress(item), end="", flush=True)
            elif item["message_type"] == "verbose_status" and item["action"] != "restored":
                skipped[item["item"]] = "was left out, because something else was in its place"
            elif item["message_type"] == "summary":
                summaries.append(item)
                print("\r\033[KReading the restored files again, to compare them with the backup.", flush=True)
        status = self.visible(*args, stop_if_damaged=False, take=take)
        print("\r\033[K", end="", flush=True)
        require(status == 0 and len(summaries) == 1 and summaries[0].get("files_skipped", 0) == len(skipped),
                f"The restore did not finish cleanly. Anything restored so far is in\n{shown(target)}\n"
                "If the internet connection dropped, run it again. Otherwise see\n"
                "'Damaged backup' in RECOVERY.md.")
        print("Looking for anything that is missing.", flush=True)
        count, problems, links = self.unlike(row, target, inside)
        # Finder writes its own .DS_Store into a folder that is opened. It only says how Finder shows that folder.
        problems.update((place, reason) for place, reason in skipped.items() if not place.endswith("/.DS_Store"))
        if problems:
            path = ROOT / "not-restored.txt"
            write_private(path, "".join(f"{shown(place)}\t{reason}\n" for place, reason in problems.items()).encode())
            raise Stop(f"NOT EVERYTHING IS AS IN THE BACKUP, so don't rely on this restore. {len(problems):,} item(s):\n"
                       + "".join(f"  {shown(place)}: {reason}\n" for place, reason in list(problems.items())[:20])
                       + f"The full list is in {path}\nThe folder is {shown(target)}\n"
                       "Something else changed it. Quit all other apps, don't open the folder, and run the restore again.")
        require(count, f"Nothing was restored. See the messages above. The folder is\n{shown(target)}")
        if links:
            path = ROOT / "links.txt"
            write_private(path, "".join(f"{shown(place)} -> {shown(goal)}\n" for place, goal in links).encode())
            print(f"\nWARNING: {len(links):,} link(s) in this folder lead out of it, so they don't open a restored file. They may open the\n"
                  f"original, or nothing. The full list is in {path}\nSee 'Links' in RECOVERY.md.")
        return target

    def unlike(self, row, target, inside=""):
        """Compare the names, kinds, sizes and dates in this restored folder with the backup's own list. restic has compared the
        contents of the files that it wrote. It says nothing about anything else. Returns how many items the list has, what is
        wrong with which, and every link that leads out of the folder."""
        root, listed, problems, links, goals = row["paths"][0], set(), {}, [], {}
        chosen = ["--no-lock", "--recursive", row["id"], *([root + inside] if inside else [])]

        def take(line):
            item = json.loads(line)
            if item.get("struct_type", item.get("message_type")) != "node" or not item["path"].startswith(root + "/"):
                return
            place = item["path"][len(root):]
            if inside and not (place + "/").startswith(inside + "/"):
                return
            listed.add(short(place))
            # Finder can change or delete such a file at any time.
            finders = place.endswith("/.DS_Store") and item["type"] == "file"
            try:
                info = os.lstat(str(target) + place)
            except OSError as error:
                gone = error.errno in (errno.ENOENT, errno.ENOTDIR)
                if not (gone and finders):
                    problems[place] = "is missing" if gone else f"can't be read ({error.strerror})"
                return
            if KINDS.get(stat.S_IFMT(info.st_mode)) != item["type"]:
                problems[place] = "is another kind of item than in the backup"
            elif item["type"] == "file" and not finders and (info.st_size, info.st_mtime_ns) != (item.get("size", 0), nanoseconds(item["mtime"])):
                problems[place] = "has another size or date than in the backup"
        self.restic("ls", "--json", *chosen, take=take)
        count, waiting = len(listed), [target]
        listed.update(short("/".join(inside.split("/")[:depth])) for depth in range(2, inside.count("/") + 1))
        while waiting:
            folder = waiting.pop()
            try:
                for path in sorted(folder.iterdir()):
                    place, kind = str(path)[len(str(target)):], stat.S_IFMT(path.lstat().st_mode)
                    if short(place) not in listed and not (path.name == ".DS_Store" and kind == stat.S_IFREG):
                        problems[place] = "is not from the backup"
                    if kind == stat.S_IFDIR:
                        waiting.append(path)
                    elif kind == stat.S_IFLNK:
                        goal = goals[place] = os.readlink(path)
                        if (os.path.normpath(os.path.join(os.path.dirname(place[1:]), goal)) + "/").startswith(("/", "../")):
                            links.append((place, goal))
            except OSError as error:
                problems[str(folder)[len(str(target)):] or "/"] = f"can't be read ({error.strerror})"
        if goals:
            # Only the other form of restic's list says where a link leads. A name can hold line breaks, and then takes several lines.
            # If the last character is one, restic doesn't add another.
            waiting = {}
            for place, goal in goals.items():
                text = os.fsencode(f"{root}{place} -> {goal}")
                waiting.setdefault(text[:-1] if text.endswith(b"\n") else text, []).append(place)
            seen, longest, lines = dict.fromkeys(waiting, 0), max(text.count(b"\n") for text in waiting) + 1, []

            def take_links(line):
                lines.append(line.rstrip(b"\n"))
                del lines[:-longest]
                for start in range(len(lines)):
                    text = re.fullmatch(rb"L\S+ +\d+ +\d+ +\d+ \S+ \S+ (.*)", b"\n".join(lines[start:]), re.S)
                    if text and text[1] in seen:
                        seen[text[1]] += 1
            self.restic("ls", "--long", *chosen, take=take_links)
            for text, places in waiting.items():
                if seen[text] < len(places):  # Two links can look the same in that list, if a name has an arrow in it.
                    problems.update({place: "leads somewhere else than in the backup" for place in places if place not in problems})
        return count, problems, links


def renamed(folder, kind):
    """Change the first part of the name of a folder that rrbackup made. It says what the folder holds."""
    place = free_name(folder.parent, kind + folder.name[folder.name.index("-"):])
    os.rename(folder, place)
    return place


def free_name(parent, name):
    """This name, or the same with a number if it is taken."""
    names = (name + (f"-{number}" if number > 1 else "") for number in range(1, 10000))
    return next(parent / other for other in names if not os.path.lexists(parent / other))


# What restic calls each kind of item.
KINDS = {stat.S_IFREG: "file", stat.S_IFDIR: "dir", stat.S_IFLNK: "symlink", stat.S_IFIFO: "fifo", stat.S_IFCHR: "chardev", stat.S_IFBLK: "dev"}


def short(*parts):
    """A short value that differs if any of these does."""
    return hashlib.sha256(json.dumps(parts).encode()).digest()[:16]


def mark(place, kind, length, modified, changed):
    """What shows whether an item is still the same. A folder also gets a new date from a file that doesn't matter."""
    return short(place, kind, *[length, modified, changed] * (kind == "file"), *[modified, changed] * (kind not in ("file", "dir")))


def nanoseconds(text):
    """The exact moment of a date from restic, as macOS counts it."""
    _, dot, rest = text.partition(".")
    return int(moment(dict(time=text)).timestamp()) * 10 ** 9 + (int(re.match("[0-9]+", rest)[0].ljust(9, "0")) if dot else 0)


def left_out(source):
    """The folders on this drive that macOS keeps for itself, such as its search index and the Trash. Only folders belong to
    macOS. A file or link with such a name is the person's own."""
    return [name for name in SKIPPED if not os.path.lexists(source / name) or stat.S_ISDIR((source / name).lstat().st_mode)]


def size(count):
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if count < 1000 or unit == "TB":
            return f"{count:.0f} {unit}" if unit == "bytes" else f"{count:.1f} {unit}"
        count /= 1000


def progress(item):
    """What restic says while it makes a backup, or restores one. Only for a backup it says how long that will still take."""
    part = item.get("percent_done", 0)
    text = f"{part * 100:.1f}%  {size(item.get('bytes_done', item.get('bytes_restored', 0)))} of {size(item.get('total_bytes', 0))}"
    left = item.get("seconds_remaining")
    if "bytes_restored" in item and part > .01:
        left = int(item.get("seconds_elapsed", 0) * (1 - part) / part)
    if left:
        text += f"  about {left // 3600} h {left % 3600 // 60} min left"
    return text


def moment(row):
    text = re.sub(r"\.\d+", "", row["time"]).replace("Z", "+00:00")
    return datetime.datetime.fromisoformat(text)


def date_of(row):
    """The date and time where the backup was made. On a Mac in another time zone they still match the paper record."""
    return f"{moment(row):%Y-%m-%d %H:%M}"


def numbered(rows):
    """The drive's backups in date order, counted from 1. The setup test isn't counted."""
    drive = [row for row in rows.values() if "drive" in (row.get("tags") or [])]
    return dict(enumerate(sorted(drive, key=lambda row: (moment(row), row["id"])), 1))


def record(number, row):
    return f"Backup {number}  {date_of(row)}  ID {row['id'][:8]}"


def of_drive(row, source):
    return ([nfc(path) for path in row["paths"]] == [nfc(source)] and row.get("hostname") == "rrbackup"
            and "drive" in (row.get("tags") or []))


def compare(state, rows, unproven=(), place="the online backup"):
    """Report backups that vanished from, or were added to, the online backup since this Mac last looked.

    Records that the person's value doesn't prove are good enough for a warning, but not to accept a backup."""
    known = {item["id"] for item in state["snapshots"]}
    recorded = {item["id"]: item for item in [*unproven, *state["snapshots"]]}
    missing = sorted((item for sid, item in recorded.items() if sid not in rows), key=lambda item: item["time"])
    if missing:
        print(f"\nWARNING: these backups are on record but are missing from {place}:")
        for item in missing:
            print(f"  {item['time']}  ID {item['id'][:8]}")
        print("See 'Backups are missing' in RECOVERY.md. You can still restore from the others.\n")
    # Without records, every backup would be unknown.
    extra = sorted((row for row in rows.values() if known and row["id"] not in known), key=moment)
    if extra:
        print(f"\n{place[0].upper() + place[1:]} holds some that this Mac has no record of:")
        for row in extra:
            print(f"  {date_of(row)}  ID {row['id'][:8]}  {shown(row['paths'][0])}")
        print("That is normal if you made a backup from another Mac, or if one was interrupted at the very end.")
    return missing, extra


def accept(state, extra):
    """Add backups to the records after the person confirms them."""
    require(all(of_drive(row, state["source"]) for row in extra),
            "Some of these are not backups of your drive. Nothing was changed.\n"
            "See 'Unknown backups' in RECOVERY.md.")
    require(ask("Type MINE if you made them, or press Return to stop: ") == "MINE",
            "Stopped. Nothing was changed. See 'Unknown backups' in RECOVERY.md.")
    state["snapshots"] += [entry(row) for row in extra]


def entry(row):
    return dict(id=row["id"], time=date_of(row),
                kind="drive" if "drive" in (row.get("tags") or []) else "test",
                status_id=row["status_id"], unread=row["unread"])


def noted_later(item, row):
    """Whether a backup got its note after these records were saved. That happens if the run that made it was cut
    off in between, or was still going on another Mac. Nobody can write a note without Crypt, Salt and Restic."""
    return item["status_id"] is None and row["status_id"] is not None


def note_problems(lost, state, rows):
    """Say which notes about a backup's completeness are not the ones in the records, or outlived their backup."""
    found = []
    if lost:
        found.append(f"{len(lost)} backup(s) are gone, although the notes about them are still there.")
    for item in state["snapshots"] if state and state["format"] > 1 else ():
        row = rows.get(item["id"])
        if row and not noted_later(item, row) \
                and (row["status_id"], row["unread"]) != (item["status_id"], item["unread"]):
            found.append(f"The note about whether the backup of {item['time']} is complete was changed or deleted.")
    return found


def same_status(box, state, rows):
    """Stop if a note about a backup's completeness is not the one in the records, or outlived its backup."""
    require(not box.unreadable, "Something in the online backup is damaged. See 'Damaged backup' in RECOVERY.md.")
    for problem in note_problems(box.lost, state, rows):
        raise Stop(problem + "\nSee 'Backups are missing' in RECOVERY.md.")


# Why a restore doesn't offer the newest backup online by itself.
MISSING = ("WARNING: backups are missing or were changed, so your last backup may not be in this list.\n"
           "Compare date and ID with your written record. The numbers can differ from it now.")
UNKNOWN = ("This Mac has no record of some of these backups, so choose one yourself.\n"
           "Compare number, date and ID with your written record.")
LATER = ("This Mac's records don't say yet whether all of these backups are complete, so choose one yourself.\n"
         "Compare number, date and ID with your written record.")
NO_RECORDS = ("This Mac has no records of this backup, so it can't tell whether your last one is in this list.\n"
              "Compare number, date and ID with your written record. If yours is newer, some are missing.")


def doubt(box, state, rows, records=None, **place):
    """Compare the backups online with this Mac's records before a restore. Restoring always stays possible, but
    unless both are exactly the same, the person has to choose a backup. Returns the reason, or None.

    If any other records know a backup that is gone, the person must know that too. records are those that evidence read."""
    others = known_backups(evidence(state["repository"] if state else box.repository) if records is None else records)
    missing, extra = compare(state or dict(snapshots=[]), rows, others, **place)
    problems = note_problems(set(box.lost) - {item["id"] for item in missing}, state, rows)
    problems += [problem for problem in note_problems((), dict(format=2, snapshots=others), rows) if problem not in problems]
    for problem in dict.fromkeys(problems):
        print(f"\nWARNING: {problem}\nSee 'Backups are missing' in RECOVERY.md.")
    if missing or problems or box.unreadable:
        return MISSING
    if not state:
        return NO_RECORDS
    if extra:
        return UNKNOWN
    unsure = state["format"] == 1 or any(noted_later(item, rows[item["id"]]) for item in state["snapshots"])
    return LATER if unsure else None


def same_history(box, state, rows):
    """Stop unless the online backup holds exactly what the records say."""
    missing, extra = compare(state, rows)
    require(not missing, "Stopped because backups are missing. See 'Backups are missing' in RECOVERY.md.")
    require(not extra, "Stopped because of these backups. If you made them, run: rrbackup backup\n"
                       "Otherwise see 'Unknown backups' in RECOVERY.md.")
    same_status(box, state, rows)


def open_box(state, writing=False, cache=None):
    box = connect(provider_of(state), state["login"], writing=writing, cache=cache)
    require(box.identity() == state["repository"], "This is a different backup than the one set up here.")
    return box, box.snapshots()


# Commands -------------------------------------------------------------------

def start():
    state, raw = read_records()
    if state and state["snapshots"]:
        # The value may have been lost, or a run was cut off right before it. These records hold nothing to protect yet.
        require(all(item["kind"] == "test" for item in state["snapshots"]), "Setup is already complete. Use: rrbackup backup")
        print("This Mac is set up. Save the value below, then run rrbackup records")
        show_inventory(raw)
        return
    fresh = state is None
    if fresh:
        name = ask_provider()
        login = ask_login(PROVIDERS[name])
        source, uuid = ask_volume("Name of the drive to back up: ")
        state = dict(format=2, provider=name, login=login, source=str(source), uuid=uuid, repository=None, snapshots=[])
    provider = provider_of(state)
    print(f"This sets up a new backup of {shown(state['source'])} at {provider.name} in {state['login']}.")
    require(ask("Type NEW to continue: ") == "NEW", "Stopped. Nothing was changed.")
    box = connect(provider, state["login"], writing=True)
    if not fresh and not state["repository"]:
        box.set_aside_unfinished()
    if box.is_empty():
        require(not state["repository"], "What setup created online is gone.\n"
                                         "See 'Start a new backup' in RECOVERY.md.")
        save(state)
        print("Creating the encrypted backup.")
        box.restic("init", "--repository-version", "2")
    else:
        require(not fresh, "This login already holds a backup. To use it: rrbackup reconnect\n"
                           "For a new one, see 'Start a new backup' in RECOVERY.md.")
    identity = box.identity()
    require(state["repository"] in (None, identity), "This is a different backup than the one setup created.")
    state["repository"] = identity
    rows = box.snapshots()
    require(not numbered(rows), "This already holds backups of a drive. Use: rrbackup reconnect")
    same_status(box, None, rows)
    save(state)
    test(box)
    state["snapshots"] = [entry(row) for row in box.snapshots().values()]
    raw = save(state)
    print("\nSETUP COMPLETE. A test file was encrypted, uploaded, downloaded and decrypted, and it matched.\n"
          "Your drive is not backed up yet. Next: save the value below, then run rrbackup records")
    show_inventory(raw)


def test(box):
    """Send a random file through the whole process, then look at what the server received."""
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        source = Path(work).resolve() / "test"
        source.mkdir()
        sample = source / "café example.txt"
        sample.write_bytes(secrets.token_bytes(100_000))
        summary, unread = box.backup(source, "test")
        require(not unread, "Could not read the test file.")
        # From now on nothing may come from this Mac's own copies.
        normal, box.env["RESTIC_CACHE_DIR"] = box.env["RESTIC_CACHE_DIR"], str(source.parent / "cache")
        rows = box.snapshots()
        require(summary["snapshot_id"] in rows, "The test backup is not listed.")
        require(box.visible("check", "--no-lock", "--read-data") == 0, "The test backup failed its check.")
        target = box.restore(rows[summary["snapshot_id"]], source.parent)
        require((target / sample.name).read_bytes() == sample.read_bytes(), "The restored test file differs.")
        box.env["RESTIC_CACHE_DIR"] = normal
    place = f"storage:{box.provider.folder}backup"
    stored = box.listing(place, "-R", "--files-only")
    names = {part for item in stored for part in item["Path"].split("/")}
    require(stored and not names & {"restic", "config", "data", "index", "keys", "snapshots", "locks"},
            "File names in the online backup are not encrypted.")
    # One command reads the start of every file, so this needs only a few connections.
    starts = run([tool("rclone"), "cat", "--count", "8", place], box.env)
    require(starts == b"RCLONE\0\0" * len(stored), "A stored file is missing the second encryption layer.")
    print(f"Both encryption layers confirmed on all {len(stored)} stored files.")


def backup():
    # After an interrupted run, the latest records can be newer than those that the person's value proves.
    state, latest = proven_state()
    source = Path(state["source"])
    uuid = inspect_volume(source)
    if uuid != state["uuid"]:
        print(f"This is not the drive you backed up before, although it is also named {shown(source.name)}.")
        require(ask("Type REPLACED if this drive replaces it, or press Return to stop: ") == "REPLACED",
                "Stopped. Nothing was changed.")
    stay_awake()
    box, rows = open_box(state, writing=True)
    missing, extra = compare(state, rows, latest["snapshots"])
    require(not missing, "Stopped before changing anything, because backups are missing.")
    for known in (state, latest):
        same_status(box, known, rows)
    if state["format"] == 1:
        # Older records don't say how complete each backup is. From now on they do.
        state.update(format=2, snapshots=[entry(rows[item["id"]]) for item in state["snapshots"]])
    for item in state["snapshots"]:
        row = rows[item["id"]]
        if noted_later(item, row):
            print(f"The backup of {item['time']} is marked {completeness(row)}. This Mac had not recorded that yet, because the\n"
                  "run that made it was cut off or was still going. It is recorded now.")
            item.update(status_id=row["status_id"], unread=row["unread"])
    # Other records can know of backups that these two don't, for example after someone continued with an older inventory.
    # Nothing proves those records, so the person decides. But then the result can't be called complete.
    doubtful = doubt(box, dict(state, snapshots=state["snapshots"] + [entry(row) for row in extra]), rows) == MISSING
    if doubtful:
        print("Your value doesn't prove those, but other records on this Mac know them. A new backup changes none of the older\n"
              "ones. But find out first what happened to those above.")
        require(ask("Type ANYWAY to back up all the same, or press Return to stop: ") == "ANYWAY",
                "Stopped. Nothing was changed. See 'Backups are missing' in RECOVERY.md.")
    if extra:
        accept(state, extra)
    before = numbered(rows)
    if before:
        print("Newest backup so far:", record(max(before), before[max(before)]))
    date = later_date(before)
    require(inspect_volume(source) == uuid, "The drive changed. Connect the right one and run backup again.")
    skipped = [name for name in left_out(source) if os.path.lexists(source / name)]
    if skipped:
        print("Not in the backup, because macOS keeps them for itself: " + ", ".join(skipped) + " (the Trash is .Trashes)" * (".Trashes" in skipped))
    print("Backing up. Keep the drive connected and the lid open. Don't use this drive until the backup is finished.")
    summary, unread = box.backup(source, "drive", *["case-sensitive"] * case_sensitive(source), date=date)
    after = box.snapshots()
    sid, new = summary["snapshot_id"], after.get(summary["snapshot_id"])
    require(new and sid not in rows and of_drive(new, source),
            "The new backup is not listed online as expected. Run backup again.")
    # Record it at once, so that this Mac knows it even if the rest is cut off. It counts as complete
    # only when the note about that is stored with it, which is the last thing to happen.
    state["snapshots"].append(entry(new))
    state["uuid"] = uuid
    save(state)
    require(set(after) == set(rows) | {sid}, CHANGED)
    require(summary["total_files_processed"], "This backup holds no files. Look at the drive in Finder.")
    print("Looking at the drive again, to see whether anything changed meanwhile.", flush=True)
    changed, began = box.not_stored(new, source, unread)
    unread.update(changed)
    if unread:
        report_unread(unread)
    require(inspect_volume(source) == uuid, "The drive changed. Connect the right one and run backup again.")
    print("Checking the stored backup and downloading a 1 GB sample.")
    require(box.visible("check", "--no-lock", "--read-data-subset=1G") == 0,
            "The online backup failed its check. See 'Damaged backup' in RECOVERY.md.")
    note = box.confirm(sid, len(unread))
    final = box.snapshots()
    require(set(final) == set(after), CHANGED)
    require((final[sid]["status_id"], final[sid]["unread"]) == (note, len(unread)),
            "Could not confirm the backup. Run backup again.")
    state["snapshots"][-1] = entry(final[sid])
    same_status(box, state, final)
    raw = save(state)
    number = max(numbered(final))
    require(numbered(final)[number]["id"] == sid, "The new backup is stored, but another one has a later date.\n"
                                                  "Check this Mac's date and time, then run backup again.")
    print(f"\nFiles: {summary['total_files_processed']:,} ({summary['files_new']:,} new, "
          f"{summary['files_changed']:,} changed). Size: {size(summary['total_bytes_processed'])}. "
          f"Added: {size(summary['data_added'])}.")
    if before:
        warn_if_unusual(before[max(before)].get("summary") or {}, summary)
    checked = last_check()
    if not checked or not 0 <= (datetime.date.today() - checked).days <= 90:
        print("REMINDER: a full check is due. Run: rrbackup check")
    show_inventory(raw)
    older = ("\nOlder backups are missing or were changed, as the warning above says, and this inventory doesn't list them.\n"
             "See 'Backups are missing' in RECOVERY.md.") if doubtful else ""
    if unread:
        raise Stop(f"INCOMPLETE. {record(number, new)} was saved, but not with everything as it is on the drive now.\n"
                   f"The {len(unread):,} item(s) are listed above. See 'Files could not be read' in RECOVERY.md." + older, 3)
    print(f"\nEvery file and folder that rrbackup found in its last look at the drive was stored as it was then. That look began at {began:%H:%M}.\n"
          "What was changed after that, or was there only for a moment, may be missing. A change is in the next backup.")
    if doubtful:
        raise Stop(f"BACKED UP, BUT OLDER BACKUPS ARE MISSING OR CHANGED. Write this line in your record:\n  {record(number, new)}{older}", 3)
    print(f"\nBACKUP COMPLETE. Write this line in your record:\n  {record(number, new)}")


def later_date(before):
    """Backups are numbered by date. So a new one must never get an earlier date than one that is there already."""
    now, newest = datetime.datetime.now(datetime.timezone.utc), max(map(moment, before.values()), default=None)
    if not newest or now > newest:
        return None
    print(f"\nWARNING: this Mac's clock says {now.astimezone():%Y-%m-%d %H:%M}, but the newest backup is from "
          f"{newest.astimezone():%Y-%m-%d %H:%M}.\nSee 'Wrong date' in RECOVERY.md.")
    require(ask("Type RIGHT if this Mac's date and time are right, or press Return to stop: ") == "RIGHT",
            "Stopped. Nothing was changed.")
    date = newest + datetime.timedelta(minutes=1)
    # restic takes a local time. In the hour that repeats when clocks are set back, that could mean the earlier one.
    return date + datetime.timedelta(hours=date.astimezone().fold)


def warn_if_unusual(old, new):
    """Ransomware rewrites most files, and a failing drive loses them."""
    files, total = old.get("total_files_processed", 0), old.get("total_bytes_processed", 0)
    if new["data_added"] > total / 4 and total > 10 ** 9 or new["total_files_processed"] < files * 3 / 4:
        print("WARNING: much more changed than usual since the last backup. If you didn't do that yourself,\n"
              "see 'Unusual changes' in RECOVERY.md. This backup changed none of your older ones.")


def report_unread(unread):
    path = ROOT / "unread.txt"
    write_private(path, "".join(f"{shown(item)}\t{shown(reason)}\n" for item, reason in unread.items()).encode())
    print("\nThese items could not be read from the drive, or changed while the backup ran:")
    for item, reason in list(unread.items())[:20]:
        print(f"  {shown(item)}: {shown(reason)}")
    if len(unread) > 20:
        print(f"  and {len(unread) - 20:,} more. The full list is in {path}")


def completeness(row):
    if row["unread"] is None:
        return "NOT CONFIRMED"
    return f"INCOMPLETE, {row['unread']:,} unread" if row["unread"] else "complete"


def show(rows):
    backups = numbered(rows)
    require(backups, "There are no backups of a drive here yet.")
    for number, row in backups.items():
        summary = row.get("summary") or {}
        print(f"{record(number, row)}  {summary.get('total_files_processed', 0):,} files  "
              f"{size(summary.get('total_bytes_processed', 0))}  {completeness(row)}")
    return backups


def list_backups():
    _, rows, reason = open_any(load())
    show(rows)
    print("\n" + (reason or "Compare the last line with your written record. Its number is lower if any backup is missing."))


def find():
    state = load()
    pattern = ask("File or folder name. * stands for any text, as in *.jpg: ").strip()
    require(pattern and pattern == shown(pattern), "Type a name to look for.")
    # Only * is special. A space also finds the narrow space in the names of Mac screenshots,
    # and accented letters can be stored in two ways.
    pattern = re.sub(r"([?\[\]\\])", r"\\\1", pattern).replace(" ", "?")
    patterns = {unicodedata.normalize(form, pattern) for form in ("NFC", "NFD")}
    box, rows, _ = open_any(state)
    backups = numbered(rows)
    numbers = {row["id"]: number for number, row in backups.items()}
    places = {}
    # If an entry can't be read, restic would stop at it. So name the others.
    chosen = [part for sid in rows for part in ("--snapshot", sid)] if box.unreadable else []
    for group in json.loads(box.restic("find", "--json", "--no-lock", "--ignore-case", *chosen, "--", *patterns)) or []:
        number = numbers.get(group["snapshot"])
        for match in group["matches"] if number else []:
            places.setdefault(relative(match["path"], backups[number]), []).append(number)
    require(places, "Nothing found with that name in any backup.")
    for place in sorted(places):
        found = sorted(set(places[place]))
        if found[-1] - found[0] + 1 != len(found):
            print(f"{spelled(place)}   (backups " + ", ".join(map(str, found)) + ")")
            continue
        print(f"{spelled(place)}   (backup {found[0]}" + (f" to {found[-1]})" if len(found) > 1 else ")"))


def relative(path, row):
    root = row["paths"][0]
    return path[len(root):] if path.startswith(root + "/") else path


def open_any(state, cache=None):
    """Open the backup with or without this Mac's own records. The last value is a reason to doubt the list, or None."""
    if state and state["snapshots"]:
        box, rows = open_box(state, cache=cache)
        return box, rows, doubt(box, state, rows)
    print("This Mac has no records of a backup. That's fine: the passwords are enough.")
    provider = PROVIDERS[ask_provider()]
    box = connect(provider, ask_login(provider), cache=cache)
    box.identity()
    rows = box.snapshots()
    return box, rows, doubt(box, None, rows)


def empty_cache():
    """A new folder for the copies that restic keeps. So a restore succeeds only with what is really stored online."""
    return tempfile.TemporaryDirectory(prefix="rrbackup-")


def restore(salvage=False):
    """salvage also uses what earlier commands kept on this Mac. That can help if something is missing online."""
    state = load()
    with empty_cache() as cache:
        box, rows, reason = open_any(state, None if salvage else cache)
        choose_and_restore(box, rows, state, reason, salvage)


def remember(folder, volume, row):
    """Record that a whole backup was restored into this folder. Its name alone would prove nothing."""
    kept = [item for item in restored_folders() if (item["volume"], item["inode"]) != (volume, folder.stat().st_ino)]
    kept.append(dict(volume=volume, inode=folder.stat().st_ino, name=folder.name, backup=row["id"]))
    write_private(ROOT / "restored.json", json.dumps(kept, indent=2).encode() + b"\n")


def restored_folders():
    path = ROOT / "restored.json"
    found = parsed(path.read_bytes()) if os.path.lexists(path) else []
    return found if isinstance(found, list) and all(isinstance(item, dict) and set(item) == {"volume", "inode", "name", "backup"}
                                                    for item in found) else []


def choose_and_restore(box, rows, state, reason, salvage=False):
    """The newest backup is offered only if it is complete and there is no reason to doubt the list."""
    backups = show(rows)
    newest = max(backups)
    if reason:
        print("\n" + reason)
    if backups[newest]["unread"] == 0 and not reason:
        answer = ask(f"Backup number, or press Return for {newest}, the newest: ").strip() or str(newest)
    else:
        complete = [number for number, row in backups.items() if row["unread"] == 0]
        if backups[newest]["unread"] != 0:
            print("\nWARNING: the newest backup is not known to be complete, so files may be missing from it.")
        print(f"The newest complete one is {max(complete)}." if complete else "None of these is known to be complete.")
        answer = ask("Type the backup number you want: ").strip()
    require(answer.isdecimal() and int(answer) in backups, "There is no backup with that number.")
    row = backups[int(answer)]
    print(f"You chose: {record(int(answer), row)}")
    require(len(row["paths"]) == 1 and row["paths"][0].startswith("/"), "rrbackup did not make that backup.")
    inside = ask("Path to restore, like /Trips/Day One.jpg, or press Return for everything: ")
    inside = box.located(row, inside) if inside.strip() else ""
    place = ask("Drive to restore to, or THIS MAC for its own disk: ").strip()
    uuid = None
    if place == "THIS MAC":
        require(filevault_on(), "FileVault is off, so files would be stored unencrypted. Turn it on first.")
        parent = Path.home()
        if sys.platform == "darwin":
            require(parent.resolve().stat().st_dev == Path("/Users").stat().st_dev,
                    "Your home folder is not on this Mac's own disk. Choose an encrypted external drive.")
    else:
        require(place and not set(place) & set("/\\*?[]") and place not in (".", ".."),
                "Type the drive's name exactly as Finder shows it.")
        parent = find_volume(place)
        uuid = inspect_volume(parent)
        require(not state or uuid != state["uuid"], "That is the drive you back up. Choose a different one.")
    require("case-sensitive" not in row["tags"] or case_sensitive(parent),
            "This backup is from a case-sensitive drive. There, two names may differ only in capitals, and this\n"
            "disk can't hold both. Restore to a drive erased as APFS (Case-sensitive, Encrypted).")
    needed = (row.get("summary") or {}).get("total_bytes_processed", 0)
    free = shutil.disk_usage(parent).free
    require(inside or free > needed, f"Not enough space: {size(needed)} needed, {size(free)} free.")
    stay_awake()
    require(not uuid or inspect_volume(parent) == uuid, CHANGED_TARGET)
    target = box.restore(row, parent, inside)
    require(not uuid or inspect_volume(parent) == uuid, CHANGED_TARGET)
    target = renamed(target, "Part" if inside else "Restored")
    if uuid and not inside:
        remember(target, uuid, row)
    if salvage:
        print("\nRESTORED WITH COPIES KEPT ON THIS MAC. Every restored file was compared with the backup. But parts of it may\n"
              "have come from this Mac, so this doesn't show that everything needed is still online.")
    elif row["unread"] != 0 or reason == MISSING:
        print("\nRESTORED, BUT FILES MAY BE MISSING. Every restored file was compared with the backup.")
    elif inside:
        print("\nSELECTED FILES RESTORED. Each of them came from the online backup and was compared with it. This says nothing\n"
              "about the rest of that backup.")
    else:
        print("\nRESTORE COMPLETE. Everything that this backup holds was restored. It came from the online backup and was compared\n"
              "with it.")
    if row["unread"] != 0:
        print(f"That backup is marked {completeness(row)}. See 'Incomplete backups' in RECOVERY.md.")
    if inside:
        print(f"This folder holds only one part of that backup: {spelled(inside)}")
    if reason == MISSING:
        print("Your last backup may be another one that is gone. See 'Backups are missing' in RECOVERY.md.")
    print(f"Restored from: {record(int(answer), row)}")
    print(f"Your files are in {shown(target)}")


def last_check():
    """The day of the oldest data read by the last finished check. It is only used for a reminder."""
    try:
        return datetime.date.fromisoformat((ROOT / "checked.txt").read_text().strip())
    except (OSError, ValueError):
        return None


def earlier_parts(path, same):
    """The days on which an interrupted check read each part, if they are recent and the backups are the same."""
    try:
        private(path)
        note = json.loads(path.read_text())
        days = {int(part): day for part, day in note["days"].items()}
        ages = [(datetime.date.today() - datetime.date.fromisoformat(day)).days for day in days.values()]
        if all(note[key] == same[key] for key in same) and set(days) <= set(range(1, PARTS + 1)) \
                and all(0 <= age <= 30 for age in ages):
            return days
    except (OSError, Stop, AttributeError, KeyError, TypeError, ValueError):
        pass
    return {}


def check(resume=False, data_only=False):
    """Read all data that the backups online consist of. Only a check that did so in one run is called a full check.
    What an interrupted upload left behind isn't read, because no backup uses it.

    It first proves with the person's saved value that no backup is missing. data_only skips that proof."""
    if data_only:
        print("This looks only at the stored data. It doesn't prove that no backup is missing.")
        stay_awake()
        box, rows, _ = open_any(load())
    else:
        state, raw = needed_state()
        require(ask_digest("The last Inventory SHA-256 you saved: ") == digest(raw), NOT_CURRENT)
        stay_awake()
        box, rows = open_box(state)
        same_history(box, state, rows)
        records = evidence(state["repository"])
        doubtful = doubt(box, state, rows, records) == MISSING
    path = ROOT / ("data.json" if data_only else "check.json")
    same = dict(repository=box.repository, ids=sorted(rows), stored=box.stored(), parts=PARTS)
    days = earlier_parts(path, same) if resume else {}
    earlier = len(days)
    require(days or not resume, "There is no recent interrupted check of these backups. Use: rrbackup check")
    if not resume and os.path.lexists(path):
        path.unlink()
    for part in range(1, PARTS + 1):
        if part in days:
            print(f"Part {part} of {PARTS} was read on {days[part]}.")
            continue
        print(f"\nPart {part} of {PARTS}: downloading and checking.", flush=True)
        try:
            status = box.visible("check", "--no-lock", f"--read-data-subset={part}/{PARTS}")
        except Stop:
            # Proven damage. What was read before must not count towards a later check.
            if os.path.lexists(path):
                path.unlink()
            raise
        require(status == 0, "This part failed. If the internet connection dropped, run: rrbackup check --continue"
                             + " --data-only" * data_only + "\nOtherwise see 'Damaged backup' in RECOVERY.md.")
        days[part] = datetime.date.today().isoformat()
        write_private(path, json.dumps(dict(same, days=days)).encode())
    # Reading everything can take days. So all that was compared before is compared again.
    rows = box.snapshots()
    if not data_only:
        same_history(box, state, rows)
        doubtful = doubtful or doubt(box, state, rows, records) == MISSING
    if box.stored() != same["stored"] or sorted(rows) != same["ids"]:
        path.unlink()
        raise Stop("The stored data changed during the check, so not all of it was read. Make sure that no other Mac\n"
                   "is making a backup. Then run: rrbackup check" + " --data-only" * data_only)
    runs = (f"Only {PARTS - earlier} of {PARTS} parts were read just now. The others were read earlier, the first on {min(days.values())},\n"
            "and may have changed since. To read everything in one run, use: rrbackup check")
    if data_only:
        path.unlink()
        if resume:
            print(f"\nDATA CHECKED IN SEVERAL RUNS. {runs} --data-only")
        else:
            print("\nDATA CHECKED. All data of the backups that are online was downloaded in this run and was intact when\n"
                  "it was read. This doesn't prove that no backup is missing.")
        return
    path.unlink()
    if doubtful:
        raise Stop("DATA CHECKED, BUT BACKUPS ARE MISSING OR CHANGED. All data of the backups that are online was intact when it\n"
                   "was read. But other records on this Mac know more than your value proves, as the warning above says.\n"
                   "See 'Backups are missing' in RECOVERY.md." + f"\n{runs}" * resume, 3)
    write_private(ROOT / "checked.txt", min(days.values()).encode())
    backups = numbered(rows)
    if backups and backups[max(backups)]["unread"] != 0:
        print(f"\nNOTE: the newest backup is marked {completeness(backups[max(backups)])}. A check can't find files that\n"
              "were never saved. See 'Incomplete backups' in RECOVERY.md.")
    if resume:
        print(f"\nCHECK FINISHED IN SEVERAL RUNS. {runs}")
    else:
        print("\nFULL CHECK COMPLETE. All data of the backups was downloaded in this run and was intact when it was\n"
              "read, and no backup in this Mac's records is missing.")


def reconnect():
    state, raw = read_records()
    # A run can be cut off after it stored the records but before it showed their value. This file names such records.
    # They may be made again, but nothing they already know may get lost. Any other records stay as they are.
    mark = ROOT / "unshown.txt"
    unshown = mark.read_text().split() if os.path.lexists(mark) else []
    mine = digest(raw) if state else None
    require(not state or mine in unshown, "This Mac already has a backup set up. Use: rrbackup backup")
    name = ask_provider()
    login = ask_login(PROVIDERS[name])
    source, uuid = ask_volume("Name of the drive to back up from now on: ")
    box = connect(PROVIDERS[name], login)
    repository, rows = box.identity(), box.snapshots()
    show(rows)
    same_status(box, dict(format=2, snapshots=[]), rows)
    if state:
        require(state["repository"] == repository, "This Mac's records are of another backup. See 'Damaged records on this Mac' in RECOVERY.md.")
        require(not compare(state, rows)[0], "Stopped because backups are missing. See 'Backups are missing' in RECOVERY.md.")
        same_status(box, state, rows)
    other = [row["paths"][0] for row in numbered(rows).values() if not of_drive(row, source)]
    require(not other, f"These backups were made from {shown(other[-1]) if other else ''}. Give this drive that name\n"
                       "in Finder, connect it again and run reconnect again.")
    print("\n" + doubt(box, None, rows))
    require(ask("Type MATCHES if the last line is the same as in your record, or press Return to stop: ") == "MATCHES",
            "Stopped. Nothing was changed. See 'Backups are missing' in RECOVERY.md.")
    new = dict(format=2, provider=name, login=login, source=str(source), uuid=uuid, repository=repository,
               snapshots=[entry(row) for row in sorted(rows.values(), key=moment)])
    write_private(mark, "\n".join(filter(None, [mine, digest(packed(new))])).encode())
    raw = save(new)
    print("\nRECONNECTED. Next: save the value below, then run rrbackup records")
    show_inventory(raw)
    mark.unlink()


def rescue():
    with empty_cache() as cache:
        rescue_with(cache)


def rescue_with(cache):
    print("This is only for a backup at Hetzner. HostBrr keeps no snapshots.\n"
          "It restores from one of Hetzner's own read-only snapshots, in case the backup itself was deleted\n"
          "or damaged. It uses the Main password and changes nothing at Hetzner.")
    state, login = load(), ask_main_login()
    folder = ask(f"Directory of the sub-account, or press Return for {FOLDER}: ").strip() or FOLDER
    require(re.fullmatch(r"[A-Za-z0-9._/-]+", folder) and ".." not in folder.split("/"),
            "That is not a possible directory name.")
    box = connect(PROVIDERS["hetzner"], login, first="Main", cache=cache)
    try:
        names = sorted(i["Name"] for i in box.listing("storage:" + BOX_SNAPSHOTS, "--dirs-only"))
    except subprocess.CalledProcessError:
        names = []
    require(names, "Found no Hetzner snapshots. In Hetzner Console open the Storage Box, then Snapshots,\n"
                   "and turn on 'Display snapshot directory'.")
    for number, name in enumerate(names, 1):
        print(f"{number:3}  {shown(name)}")
    answer = ask("Number of a Hetzner snapshot from before the problem: ").strip()
    require(answer.isdecimal() and 0 < int(answer) <= len(names), "There is no snapshot with that number.")
    place = f"{BOX_SNAPSHOTS}/{names[int(answer) - 1]}/{folder.strip('/')}/backup"
    box.env["RCLONE_CONFIG_SECRET_REMOTE"] = "storage:" + place
    same = box.identity() == (state or {}).get("repository")
    if state and not same:
        print("This is not the backup that this Mac uses now, but an older or different one.")
        require(ask("Type OTHER if you want that one, or press Return to stop: ") == "OTHER",
                "Stopped. Nothing was changed.")
    rows = box.snapshots()
    reason = doubt(box, state if same else None, rows, place="this Hetzner snapshot")
    if reason == MISSING:
        print("That is normal if you made those backups after this Hetzner snapshot. If you didn't, try another one.")
    choose_and_restore(box, rows, state, reason)


def recover():
    """Restore with a saved copy of the records, which proves that no backup in it was removed and none was added."""
    path = Path(ask("Path of your saved inventory file: ").strip())
    require(path.is_absolute() and path.is_file() and not path.is_symlink(),
            "There is no such file. In Finder select the file, press Option-Command-C and paste the path here.")
    raw = path.read_bytes()
    require(ask_digest("The Inventory SHA-256 you saved with it: ") == digest(raw),
            "That is not the SHA-256 of this file. See 'Inventory does not match' in RECOVERY.md.")
    state = parsed(raw)
    require(valid(state) and state["snapshots"], "That file is not a complete inventory. Use another copy.")
    with empty_cache() as cache:
        box, rows = open_box(state, cache=cache)
        require(not any(compare(state, rows)),
                "This inventory does not match the online backup. See 'Verified recovery' in RECOVERY.md.")
        same_status(box, state, rows)
        backups = numbered(rows)
        print("Every backup in the inventory is there, and no others. " + (
            f"The newest in it: {record(max(backups), backups[max(backups)])}" if backups else "But none of them is a backup of a drive."))
        later = sum(noted_later(item, rows[item["id"]]) for item in state["snapshots"])
        if later:
            print(f"The note about whether a backup is complete is newer than this inventory for {later} of them, so this doesn't prove it.")
        # An older inventory fits an older state of the online backup. So look at everything else that is at hand.
        records = evidence(state["repository"], *sorted(path.parent.glob("Inventory-*.json")))
        reason = doubt(box, state, rows, records)
        choose_and_restore(box, rows, state, reason)
        if os.path.lexists(ROOT / "state.json"):
            return
        print("\nThis Mac has no records yet. Open the restored files first and see that they are right.")
        if reason == MISSING:
            print("Other records know backups that are gone or were changed, as the warning above says. If any of those is in\n"
                  "your written record, press Return and see 'Backups are missing' in RECOVERY.md.")
        if ask("Type ADOPT to continue this backup on this Mac, or press Return to finish: ") == "ADOPT":
            fresh = box.snapshots()
            require(set(fresh) == set(rows), CHANGED)
            same_status(box, state, fresh)
            require([entry(fresh[sid]) for sid in rows] == list(map(entry, rows.values())), CHANGED)
            # First everything that knows more, as it was read before. If that can't be stored, this Mac doesn't go on with less.
            for other in records:
                keep(other, raw)
            replace_records("state.json", raw)
            print("This Mac now continues the backup. Next: rrbackup check")


def stored_text(path):
    """What the drive itself holds, or None if this isn't a file."""
    if path.is_symlink() or not path.is_file():
        return None
    with open(path, "rb") as handle:
        bypass_memory(handle)
        return handle.read()


def save_records():
    """Copy the inventory to another drive, and prove that the copy and the person's saved value are right."""
    state, raw = needed_state()
    value = digest(raw)
    require(ask_digest("The Inventory SHA-256 you just saved: ") == value, NOT_CURRENT)
    parent, uuid = ask_volume("Name of the drive for the copy, such as Records: ")
    require(uuid != state["uuid"], "That is the drive you back up. Choose a different one.")

    def separate():
        """Whether macOS shows that the copy is on another device than the originals. The drive with those doesn't have to be
        connected, but then nothing shows that."""
        listed = apfs_volumes("APFSVolumeUUID", state["uuid"])
        require(not physical_drives(parent) & devices(listed),
                "Both are on the same physical drive, so they can break or get lost together. " + NOT_OFFLINE)
        for path in VOLUMES.iterdir() if not listed else ():
            try:
                here = os.path.ismount(path) and describe_volume(path).get("VolumeUUID") == state["uuid"]
            except subprocess.CalledProcessError:
                here = False  # macOS says nothing about a shared folder on another computer.
            require(not here, NO_DEVICE)  # It is connected, but not in the list that would say where it is.
        return bool(listed)
    separate()
    path = parent / f"Inventory-{datetime.datetime.now():%Y-%m-%d-%H%M}-{value[:8]}.json"
    if not os.path.lexists(path):
        write_private(path, raw)
    require(stored_text(path) == raw and inspect_volume(parent) == uuid, "The copy is not right. Use another drive.")
    if separate():
        print(f"\nINVENTORY SAVED as {path.name} on {shown(parent.name)}. It is on another device than your files.\n"
              "Keep the older ones too.")
    else:
        print(f"\nINVENTORY SAVED, BUT NOT COMPARED WITH YOUR DRIVE. It is {path.name} on {shown(parent.name)}.\n"
              f"{shown(Path(state['source']).name)} isn't connected, so macOS can't show whether both are on the same device. That is fine if\n"
              f"{shown(parent.name)} is a stick of its own. Keep the older ones too.")


def keys():
    """Find and switch off SSH keys. Changing a password does not lock out someone who has added one."""
    provider, folders = PROVIDERS[ask_provider()], [""]
    login = ask_main_login() if provider.main else ask_login(provider)
    box = connect(provider, login, first="Main" if provider.main else "Access", login_only=True)

    def look():
        """The folders that are there right now and can hold keys, or that hold a folder that can."""
        return sorted(item["Name"] for item in box.listing("storage:") if item["Name"] == ".ssh" or provider.main and item["IsDir"])

    def search():
        """Someone could make a new folder while this looks into the others. So it is finished only if the folders are still
        the same afterwards."""
        for _ in range(5):
            there = look()
            # The main login also sees the directories of the sub-accounts, where their keys are.
            folders[:] = ["", *(name + "/" for name in there if name != ".ssh")]
            found = [box.login_keys(folder, ".ssh" in there and not folder) for folder in folders]
            require(None not in found, f"A folder named .ssh can't be read. Ask {provider.name} support to remove all SSH keys.")
            if look() == there:
                return sum(found, [])
        raise Stop("The folders in the online storage keep changing, so someone may be connected right now.\n"
                   "See 'Lock someone out' in RECOVERY.md.")
    found = search()
    if found:
        print("\nThese files let someone log in with an SSH key:")
        for path in found:
            print(" ", shown(path))
        require(ask("rrbackup never uses SSH keys. Type DISABLE to switch all of these off, or press Return to stop: ")
                == "DISABLE", "Stopped. Nothing was changed.")
        require(search() == found, "These files changed meanwhile, so someone may be connected right now.\n"
                                   "Nothing was changed. See 'SSH keys' in RECOVERY.md.")
        for path in found:
            folder, _, _ = path.partition(".ssh/")
            run([tool("rclone"), "moveto", "--immutable", "storage:" + path,
                 f"storage:{folder}.ssh/disabled-{secrets.token_hex(8)}"], box.env)
        require(not search(), "Some SSH keys are still there. Run this again.")
        print("They were renamed, so nobody can log in with them again. A connection that is already open stays open.")
    print(f"\nNO SSH KEYS found for {login}. These places were searched just now for files whose names start with authorized_keys:")
    for folder in folders:
        print(f"  {shown(folder)}.ssh")
    print("This says nothing about any other place, or about connections that are already open.")


# Comparing two folders ------------------------------------------------------

def attributes(path):
    """Extended attributes, which hold Finder tags. Python can read them only on Linux, so ask macOS itself."""
    if sys.platform != "darwin":
        return {name: os.getxattr(path, name, follow_symlinks=False)
                for name in os.listxattr(path, follow_symlinks=False) if name not in VOLATILE}
    system = ctypes.CDLL(None, use_errno=True)
    system.listxattr.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    system.getxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t,
                                ctypes.c_uint32, ctypes.c_int]
    system.listxattr.restype = system.getxattr.restype = ctypes.c_ssize_t
    file, own = os.fsencode(path), 1  # 1 is XATTR_NOFOLLOW: read a link itself, not what it points to.

    def read(get):
        """Ask for the length first, then for the data."""
        length = get(None, 0)
        data = ctypes.create_string_buffer(max(length, 1))
        length = get(data, length) if length > 0 else length
        if length < 0:
            raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()), str(path))
        return data.raw[:length]
    names = read(lambda data, length: system.listxattr(file, data, length, own)).split(b"\0")
    return {name.decode(errors="replace"): read(lambda data, length: system.getxattr(file, name, data, length, 0, own))
            for name in names if name and name.decode(errors="replace") not in VOLATILE}


def opened(path):
    """Open a file to read it from the drive. If it was swapped for a link or for something that never ends, that fails."""
    handle = open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK))
    if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
        handle.close()
        raise OSError(errno.EINVAL, "no longer a file", str(path))
    bypass_memory(handle)
    return handle


def same_contents(one, two, done):
    """Compare two files byte for byte. Returns the SHA-256 of both, or None if they differ."""
    value = hashlib.sha256()
    with opened(one) as first, opened(two) as second:
        while True:
            data = first.read(1 << 22)
            if data != second.read(1 << 22):
                return None
            value.update(data)
            done["bytes"] += len(data)
            if time.monotonic() > done["next"]:
                done["next"] = time.monotonic() + 1
                print(f"\r\033[K{done['files']:,} files, {size(done['bytes'])} compared", end="", flush=True)
            if not data:
                done["files"] += 1
                return value.hexdigest()


def mac_only(path, top):
    """Whether macOS manages this item by itself, so that it means nothing if it differs."""
    if path.name == ".DS_Store":  # Finder rewrites these at any time.
        return stat.S_ISREG(path.lstat().st_mode)
    return top and path.name in SKIPPED and stat.S_ISDIR(path.lstat().st_mode)


def companion(path, original):
    """Whether macOS keeps the tags of the original in this file, and shows them all with it. Then this file has nothing that a
    comparison of the original could overlook.

    Such a file (AppleDouble, version 2) starts with a list of its parts. Each has a number, a place and a length. 9 are the
    tags and 2 is what very old programs stored with a file. They follow each other up to the end of the file."""
    length = path.lstat().st_size
    if not stat.S_ISREG(path.lstat().st_mode) or not 26 <= length < 1 << 28:
        return False
    with opened(path) as handle:
        data = handle.read()
    magic, version, count = struct.unpack(">II16xH", data[:26])
    if (magic, version) != (0x00051607, 0x00020000) or count not in (1, 2) or len(data) < 26 + 12 * count:
        return False
    parts, end, inside = [struct.unpack_from(">III", data, 26 + 12 * i) for i in range(count)], 26 + 12 * count, {}
    for kind, start, size_of_part in sorted(parts, key=lambda part: part[1]):
        if kind not in (2, 9) or start != end:
            return False
        end += size_of_part
        part = data[start:end]
        if kind == 9:
            found = tags_in(part, start)
            if found is None:
                return False
            inside.update(found)
        elif part and part != NO_FORK:
            inside["com.apple.ResourceFork"] = part
    known = attributes(original)
    return end == length and len({kind for kind, _, _ in parts}) == count and all(known.get(name) == value for name, value in inside.items())


# macOS puts this where a very old program would look for more data. It means that there is none.
NO_FORK = (struct.pack(">4I", 256, 256, 0, 30) + b"This resource fork intentionally left blank   ").ljust(256, b"\0") \
    + struct.pack(">4I", 256, 256, 0, 30) + bytes(8) + b"\0\x1c\0\x1e\xff\xff"


def tags_in(part, start):
    """The tags in this part of a companion file, which begins at start, or None if it isn't clear. First come 32 bytes for
    Finder. After two more there can be a list of all others, each with its place in the file, its length and its name."""
    if len(part) < 32:
        return None
    found = {"com.apple.FinderInfo": part[:32]} if any(part[:32]) else {}
    if not any(part[32:]):
        return found
    if len(part) < 70 or part[34:38] != b"ATTR":
        return None
    count, place = struct.unpack_from(">H", part, 68)[0], 70
    for _ in range(count):
        if place + 11 > len(part):
            return None
        first, length, _, letters = struct.unpack_from(">IIHB", part, place)
        name, first = part[place + 11:place + 11 + letters], first - start
        if not name.endswith(b"\0") or first < 0 or first + length > len(part):
            return None
        name = name[:-1].decode(errors="replace")
        if name not in VOLATILE:
            found[name] = part[first:first + length]
        place += (11 + letters + 3) // 4 * 4
    return found


def picture(folder, top, since=None, before=None):
    """What shows later whether anything in here changed: for each folder in it, one value for the names, sizes and dates of
    all that it holds. Also what a comparison leaves out, and which files changed after the moment since.

    A camera with a wrong time zone gives its files dates in the future. While a comparison runs, that moment can come.
    So dates that were ahead in the picture before don't count as new."""
    seen, waiting = SimpleNamespace(folders={}, left_out=[], recent=[], ahead=set()), [(folder, top)]
    known = before.ahead if before else ()
    while waiting:
        place, first = waiting.pop()
        items = []
        try:
            names = sorted(os.listdir(place))
        except OSError as error:
            names = []
            items.append(error.strerror)  # The comparison itself reports what can't be read.
        for path in [place / name for name in names]:
            try:
                if mac_only(path, first):
                    seen.left_out.append(path)
                    continue
                info = path.lstat()
                if stat.S_ISDIR(info.st_mode):
                    # Its dates change even if Finder only stores there how it shows this folder. So look at its tags.
                    waiting.append((path, False))
                    items.append([path.name, sorted((name, digest(tag)) for name, tag in attributes(path).items())])
                    continue
                items.append([path.name, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns])
                dates, now = {info.st_mtime_ns, info.st_ctime_ns}, time.time()
                seen.ahead.update((str(path), date) for date in dates if date / 1e9 > now + 4)
                if since is not None and any(since <= date / 1e9 <= now + 2 and (str(path), date) not in known for date in dates):
                    seen.recent.append(str(path))
            except OSError as error:
                items.append([path.name, error.strerror])
        seen.folders[str(place)] = digest(json.dumps(items).encode())
    return seen


def differences(one, two, done, top=True, inside=""):
    """Yield everything that differs. This only reads, and it never follows a link.

    What is the same goes into done["value"], one SHA-256 for all names, contents, tags and other attributes. It shows
    later whether a copy is still what it was. It is shown with a 2 in front. If what it covers ever changes, that number has
    to change too. done["old"] is the value that earlier versions made, without attributes."""
    try:
        left, right = [{name for name in os.listdir(folder) if not mac_only(folder / name, top)} for folder in (one, two)]
    except OSError as error:
        yield f"can't be read ({error.strerror})", error.filename or one
        return
    # The same accented name can be stored in two ways.
    twins = {nfc(name): name for name in right - left}
    pairs = [(name, name) for name in left & right]
    for name in left - right:
        try:
            if nfc(name) in twins:
                pairs.append((name, twins.pop(nfc(name))))
            elif done["foreign"] and name.startswith("._") and name[2:] in left and companion(one / name, one / name[2:]):
                done["companions"].append(one / name)
            else:
                yield "missing in the copy", one / name
        except OSError as error:
            yield f"can't be read ({error.strerror})", error.filename or one / name
    for name in right - left - {other for _, other in pairs}:
        yield "only in the copy", two / name
    for name, other in sorted(pairs, key=lambda pair: nfc(pair[0])):
        first, second, contents = one / name, two / other, ""
        place = inside + "/" + nfc(name)
        try:
            old, new = first.lstat(), second.lstat()
            if stat.S_IFMT(old.st_mode) != stat.S_IFMT(new.st_mode):
                yield "a different kind of item", first
                continue
            if stat.S_ISLNK(old.st_mode):
                contents = os.readlink(first)
                if contents != os.readlink(second):
                    yield "a link to a different place", first
            elif stat.S_ISDIR(old.st_mode):
                yield from differences(first, second, done, False, place)
            elif stat.S_ISREG(old.st_mode):
                contents = same_contents(first, second, done) if old.st_size == new.st_size else None
                if not contents:
                    yield "different contents", first
                    continue
                if abs(old.st_mtime - new.st_mtime) > 2:
                    yield "same contents, different modification date", first
            else:
                done["special"].append(first)
            tags = attributes(first)
            if tags != attributes(second):
                yield "same contents, different tags or attributes", first
            item = [stat.S_IFMT(old.st_mode), place, contents]
            done["old"].update(json.dumps(item).encode())
            done["value"].update(json.dumps([*item, sorted((name, digest(tag)) for name, tag in tags.items())]).encode())
        except OSError as error:
            yield f"can't be read ({error.strerror})", error.filename or first


def ask_folder(prompt):
    """A drive's name, a folder on it like Second Copy/Restored-ab12cd34, or a full path."""
    text = ask(prompt).strip().rstrip("/")
    if text.startswith(str(VOLUMES) + "/"):
        text = text[len(str(VOLUMES)) + 1:]
    path = Path(text)
    if not path.is_absolute():
        name, _, inside = text.partition("/")
        drive = find_volume(name)
        if not os.path.ismount(drive):
            raise no_drive(name)
        path = drive / inside
    require(path.is_dir() and not path.is_symlink(), f"There is no folder {shown(path)}.")
    return path


def volume_of(path):
    while not os.path.ismount(path):
        path = path.parent
    return path


def devices(volumes):
    """The devices that really hold these APFS volumes."""
    stores = [store.get("DeviceIdentifier") for _, container in volumes for store in container.get("PhysicalStores") or [{}]]
    drives = {describe_volume(store).get("ParentWholeDisk") if store else None for store in stores}
    require(None not in drives and "" not in drives, NO_DEVICE)
    return drives


def physical_drives(volume):
    """The devices that hold the volume that is connected here. Two volumes can share one, and a disk image is only a file."""
    drives = devices(apfs_volumes("DeviceIdentifier", describe_volume(volume).get("DeviceIdentifier")))
    require(drives, NO_DEVICE)
    for info in map(describe_volume, drives):
        kind, bus = info.get("VirtualOrPhysical"), info.get("BusProtocol")
        require(bus != "Disk Image" and kind != "Virtual", "One of these is a disk image, not a drive of its own. " + NOT_OFFLINE)
        # macOS often calls a real drive Unknown. Then only how it is connected shows that it is one.
        require(kind in ("Physical", "Unknown") and bus in CONNECTIONS, f"macOS doesn't say that a drive is a real one (it says: {shown(kind)}, "
                f"{shown(bus)}). " + NOT_OFFLINE)
    return drives


def offline_copy(one, two):
    """Prove that this copy survives the loss of the original drive, and return the two encrypted volumes."""
    first, second = volume_of(one), volume_of(two)
    require(one == first and two != second, "Give the whole drive for the originals, and the Restored folder on the\n"
                                            "other drive for the copy.")
    volumes = inspect_volume(first), inspect_volume(second)
    require(not physical_drives(first) & physical_drives(second),
            "Both are on the same physical drive, so they can break or get lost together. " + NOT_OFFLINE)
    return volumes


def compare_folders(offline=False):
    print("This compares two drives or folders and changes no file."
          + " If both are the same, the folder with the copy\ngets a name that says so." * offline)
    state = needed_state()[0] if offline else None
    one = ask_folder("Drive or folder with the originals: ").resolve()
    two = ask_folder("Drive or folder with the copy: ").resolve()
    require(not any(one.samefile(path) for path in (two, *two.parents))
            and not any(two.samefile(path) for path in one.parents), "Choose two separate folders.")
    volumes = offline_copy(one, two) if offline else None
    if offline:
        require(volumes[0] == state["uuid"], f"{shown(one.name)} is not the drive in this Mac's records. " + NOT_OFFLINE)
        whole = [item for item in restored_folders() if (item["volume"], item["inode"]) == (volumes[1], two.stat().st_ino)]
        require(whole and two.parent == volume_of(two), f"This Mac has no record that {shown(two.name)} is a finished restore of a whole backup.\n"
                + NOT_OFFLINE)
    # As long as these are open, neither drive can be swapped for another one without being noticed.
    handles = [os.open(path, os.O_RDONLY | os.O_DIRECTORY) for path in (one, two)]
    try:
        compare_open(one, two, handles, volumes, offline and whole[-1]["name"])
    finally:
        for handle in handles:
            os.close(handle)


def compare_open(one, two, handles, volumes, made):
    """Compare two folders that are open. volumes and made, the name of the restored folder, are only for an offline copy."""
    drive = volume_of(one)
    kind = describe_volume(drive).get("FilesystemType")
    require(kind, f"macOS doesn't say which format {shown(drive.name)} has. " + UNSAID)
    stay_awake()
    # Some formats store dates only to two seconds. After this pause, every later change gets a later date.
    began = time.time()
    time.sleep(2)
    print("Looking at both, to notice any change until the end.", flush=True)
    # Either side can be a whole drive, for example when files were copied back from an offline copy to a new drive.
    top = one == drive or two == volume_of(two)
    before = [picture(path, top) for path in (one, two)]
    # Other formats than Apple's can't store tags, so macOS keeps them in companion files whose names start with ._
    done, found = dict(files=0, bytes=0, next=0, companions=[], special=[], foreign=kind not in ("apfs", "hfs"),
                       value=hashlib.sha256(), old=hashlib.sha256()), []
    for path in (one, two):
        for kind, meaning in (("Part", "holds only one part of a backup"), ("Unfinished", "is from a restore that did not finish")):
            if path.name.startswith(kind + "-"):
                print(f"\nWARNING: {shown(path.name)} {meaning}. Even if both are the same, neither may be complete.")
    for problem, path in differences(one, two, done, top):
        line = f"{problem}: {shown(path)}"
        if line in found[-1:]:
            continue  # On a Mac, neither the contents nor the tags of a protected folder can be read.
        found.append(line)
        if len(found) <= 50:
            print("\r\033[K" + found[-1], flush=True)
    print("\r\033[K", end="")
    after = [picture(path, top, began, old) for path, old in zip((one, two), before)]
    # That look took a while too. So there is another one, and what was the same in both was so at the moment between them.
    moment_between = datetime.datetime.now()
    last = [picture(path, top) for path in (one, two)]
    changed = sorted({path for looks in (zip(before, after), zip(after, last)) for old, new in looks for path in {**old.folders, **new.folders}
                      if old.folders.get(path) != new.folders.get(path)} | {path for new in after for path in new.recent})
    for path, handle in zip((one, two), handles):
        if not os.path.lexists(path) or not os.path.samestat(os.stat(path), os.fstat(handle)):
            changed.append(str(path))
    if changed:
        raise Stop(f"CHANGED DURING THE COMPARISON, so it proves nothing. In {len(changed):,} place(s) something was changed, added or\n"
                   "removed meanwhile:\n" + "".join(f"  {shown(path)}\n" for path in changed[:20])
                   + "Quit all other apps, leave both drives alone, and start the comparison again.")
    if found:
        path = ROOT / "differences.txt"
        write_private(path, "".join(line + "\n" for line in found).encode())
        raise Stop(f"DIFFERENT. Found {len(found):,} difference(s) and {done['files']:,} files with the same contents.\n"
                   f"The full list is in {path}\nSee 'The copy is different' in RECOVERY.md.", 3)
    require(done["files"], "There are no files here to compare.")
    if made:
        require(offline_copy(one, two) == volumes, "One of the drives changed. Start the comparison again.")
        print("The copy is on a different physical drive, and both drives are encrypted.")
    report_left_out([path for new in after for path in new.left_out], done)
    print(f"SAME. All {done['files']:,} files ({size(done['bytes'])}) had the same names, contents and tags, and the same modification\n"
          f"dates to within two seconds, at {moment_between:%H:%M}, when rrbackup began its last look at both. It can't notice what changes\n"
          "after that, or what was there only for a moment. Permissions, creation dates, hard links and the dates of folders and links were not compared.")
    if made:
        # From now on its name says that this folder was the same as the whole drive at one moment.
        if not two.name.startswith("Verified-"):
            place = free_name(two.parent, "Verified" + made[made.index("-"):])
            os.rename(two, place)
            two = place
        require(os.path.samestat(os.stat(two), os.fstat(handles[1])), "The folder with the copy changed. Start the comparison again.")
        copy = volume_of(two)
        print(f"\nOFFLINE COPY VERIFIED. Write this line in your record:\n  {shown(two.relative_to(copy))}  on {shown(copy.name)}"
              f"  {done['files']:,} files  {size(done['bytes'])}\nand save the value below like that of your inventory.")
    print("Contents SHA-256: 2-" + done["value"].hexdigest())
    print("A value without 2- in front is from an earlier version of rrbackup. It has to be the same as the one above without\n"
          f"its 2-, or as this one, which covers names and contents but no tags: {done['old'].hexdigest()}")


def report_left_out(own, done):
    """Name everything that the result doesn't cover."""
    views, folders = [path for path in own if path.name == ".DS_Store"], [path for path in own if path.name != ".DS_Store"]
    parts = [(views, "file(s) named .DS_Store, where Finder keeps how it shows a folder"),
             (folders, "folder(s) that macOS keeps for itself: " + ", ".join(sorted({path.name for path in folders}))
              + " (the Trash is .Trashes)" * any(path.name == ".Trashes" for path in folders)),
             (done["companions"], "companion file(s) in the originals, whose names start with ._ and where macOS keeps tags\n"
              "  on this kind of drive. The tags themselves were compared"),
             (done["special"], "special file(s) that hold no data of their own. Only their names and kinds were compared")]
    path = ROOT / "left-out.txt"
    write_private(path, "".join(f"{shown(item)}\n" for items, _ in parts for item in items).encode())
    if any(items for items, _ in parts):
        print("Left out of this comparison:")
        for items, meaning in parts:
            if items:
                print(f"  {len(items):,} {meaning}.")
        print(f"The full list is in {path}")


COMMANDS = {
    "passwords": (show_passwords, "make the passwords (once, before setup)"),
    "start": (start, "set up a new backup and test it (once)"),
    "backup": (backup, "back up the drive"),
    "records": (save_records, "copy this Mac's inventory of backups to another drive"),
    "list": (list_backups, "list the backups stored online"),
    "check": (check, "download and check all data of the backups"),
    "find": (find, "find a file or folder in the backups"),
    "restore": (restore, "restore files, on this or any other Mac"),
    "compare": (compare_folders, "compare every file in two drives or folders"),
    "recover": (recover, "restore with a saved inventory that proves nothing is missing"),
    "reconnect": (reconnect, "continue an existing backup on a new Mac without an inventory"),
    "rescue": (rescue, "only Hetzner: restore from its own snapshots after deletion or damage"),
    "keys": (keys, "find SSH keys that someone added to the online storage"),
}


def require_mac():
    require(sys.platform == "darwin" and sys.stdin.isatty() and sys.stdout.isatty(),
            "Run this in Terminal on your Mac.")
    require(os.getuid() != 0, "Run this without sudo.")


def main():
    parser = argparse.ArgumentParser(
        prog="rrbackup",
        description="Encrypted backups of an external drive to a Hetzner Storage Box or a HostBrr Storagebox.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="commands:\n" + "\n".join(f"  {name:<11}{text}" for name, (_, text) in COMMANDS.items()))
    parser.add_argument("command", choices=COMMANDS, metavar="command")
    parser.add_argument("--continue", dest="resume", action="store_true",
                        help="with check: read only the parts that an interrupted check did not finish")
    parser.add_argument("--data-only", action="store_true",
                        help="with check: read the stored data, even if backups are missing or you have no inventory value")
    parser.add_argument("--salvage", action="store_true",
                        help="with restore: also use copies that this Mac kept, if something is missing online")
    parser.add_argument("--offline", action="store_true",
                        help="with compare: also prove that the copy is on another physical, encrypted drive")
    args = parser.parse_args()
    if (args.resume or args.data_only) and args.command != "check":
        parser.error("--continue and --data-only are for check only")
    if args.salvage and args.command != "restore":
        parser.error("--salvage is for restore only")
    if args.offline and args.command != "compare":
        parser.error("--offline is for compare only")
    try:
        require_mac()
        warnings.simplefilter("error", getpass.GetPassWarning)
        os.umask(0o077)
        ROOT.mkdir(mode=0o700, exist_ok=True)
        private(ROOT, directory=True)
        with os.fdopen(os.open(ROOT / "lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Stop("rrbackup is already running in another window.")
            if args.command == "check":
                check(args.resume, args.data_only)
            elif args.command == "compare":
                compare_folders(args.offline)
            elif args.command == "restore":
                restore(args.salvage)
            else:
                COMMANDS[args.command][0]()
    except Stop as problem:
        print(f"\nSTOP: {problem}" if problem.status == 1 else f"\n{problem}", file=sys.stderr)
        sys.exit(problem.status)
    except (KeyboardInterrupt, EOFError):
        print("\nSTOP: interrupted. Nothing already stored was lost. You can run the command again.",
              file=sys.stderr)
        sys.exit(130)
    except subprocess.CalledProcessError as error:
        print(f"\nSTOP: {Path(error.cmd[0]).name} failed. You can run the command again.\n{last_line(error)}",
              file=sys.stderr)
        sys.exit(1)
    except OSError as error:
        sys.exit(f"\nSTOP: this Mac reported a problem. Nothing already stored was lost.\nDetails: {shown(error)}")
    except Exception as error:  # Whatever else goes wrong, nothing after it has run, and nothing is called complete.
        sys.exit("\nSTOP: something unexpected happened. Nothing already stored was lost.\n"
                 f"Details: {type(error).__name__} {shown(error)}")


if __name__ == "__main__":
    main()
