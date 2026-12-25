#!/usr/bin/python3 -I
"""Encrypted backups of one external Mac drive to a Hetzner Storage Box.

Files are encrypted on this Mac twice, by restic and then by rclone, before
anything is sent. Passwords are asked for each time and never saved.
"""
import argparse
import base64
import ctypes
import datetime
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
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import warnings

# Published at https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys
PIN = "SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM"
PORT = 23
ROOT = Path.home() / ".boxbackup"
TOOLS = Path(__file__).resolve().parent / "tools"
VOLUMES = Path("/Volumes")
REPO = "rclone:secret:restic"
# Where Hetzner shows its own read-only snapshots to the main user on port 23.
BOX_SNAPSHOTS = "/home/.zfs/snapshot"
FOLDER = "mac-drive"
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
CHANGED = "Other backups appeared or disappeared at Hetzner meanwhile. To see them: boxbackup list"
MINIMUM = {"restic": (0, 20, 0), "rclone": (1, 76, 1)}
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


def require(condition, message):
    if not condition:
        raise Stop(message)


def shown(text):
    """A file name could hold codes that change what Terminal shows. Make them visible as ?"""
    return re.sub("[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]", "?", str(text))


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
    require(start, f"The {name} password must be one made by boxbackup passwords. It starts with {name}1-")
    body = text[start.end():].translate(str.maketrans("oil", "011"))
    length = RANDOM + CHECKS
    require(len(body) == length, f"That has {len(body)} letters and digits after {name}1- but needs {length}.")
    require(set(body) <= set(ALPHABET) and check_characters(name, body[:RANDOM]) == body[RANDOM:],
            f"There is a typing mistake in the {name} password.")
    return written(name, body)


def ask_password(name):
    while True:
        try:
            return understood(name, getpass.getpass(f"{name} password: "))
        except Stop as problem:
            print(problem, "Try again, or press Control-C to stop.")


def show_passwords():
    """Use the alternate screen, so nothing stays in Terminal's history."""
    require(sys.stdout.isatty(), "Show passwords only in a private Terminal window.")
    print("\033[?1049h\033[H\033[2J", end="")
    try:
        print("Seven new passwords. They are shown once and saved nowhere.\n")
        for name in NAMES:
            print(" ", new_password(name))
        print("\nCopy each one exactly, as the guide explains.")
        print("They can't open a backup that was made with other passwords.\n")
        input("When all seven are stored, press Return to erase this screen. ")
    finally:
        print("\033[2J\033[?1049l", end="", flush=True)
        clear_clipboard()
    print("Password display closed.")


# Files on this Mac ----------------------------------------------------------

def private(path, directory=False):
    info = path.lstat()
    require(not path.is_symlink() and info.st_uid == os.getuid() and not info.st_mode & 0o077
            and (path.is_dir() if directory else path.is_file()),
            f"{path} has unexpected ownership, permissions or type.")


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def valid_evidence(item):
    note, count = item["status_id"], item["unread"]
    return (note is None and count is None) or (
        valid_id(note) and type(count) is int and count >= 0 and item["kind"] == "drive")


def valid(state):
    """Whether these are records that boxbackup could have written."""
    try:
        rows = state["snapshots"]
        return (state["format"] in (1, 2) and isinstance(rows, list) and isinstance(state["uuid"], str)
                and bool(re.fullmatch("u[0-9]+-sub[0-9]+", state["login"]))
                and Path(state["source"]).parent == VOLUMES and Path(state["source"]).name != ".."
                and (valid_id(state["repository"]) or state["repository"] is None and not rows)
                and (state["format"] == 1 or all(valid_evidence(row) for row in rows))
                and all(valid_id(row["id"]) and row["kind"] in ("drive", "test")
                        and bool(re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}", row["time"])) for row in rows)
                and len({row["id"] for row in rows}) == len(rows))
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def parsed(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return None


def load():
    path = ROOT / "state.json"
    if not os.path.lexists(path):
        return None
    private(path)
    state = parsed(path.read_bytes())
    require(valid(state), f"This Mac's records in {path} are damaged. Your backup is not affected.\n"
                          "See 'Damaged records on this Mac' in RECOVERY.md.")
    return state


def write_private(path, data):
    """Replace a file in one step, so an interruption leaves either the old or the new one."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
        handle.flush()
        # On a Mac only F_FULLFSYNC waits until the disk has really stored it.
        if hasattr(fcntl, "F_FULLFSYNC"):
            fcntl.fcntl(handle.fileno(), fcntl.F_FULLFSYNC)
        else:
            os.fsync(handle.fileno())
    os.replace(handle.name, path)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def ask_digest(prompt):
    return re.sub(r"[\s-]", "", input(prompt)).lower()


def proven_state():
    """The records, once the person's saved value proves that nothing else changed them.

    After an interrupted run the value still fits the copy made when that run began. That copy is used then,
    so whatever the interrupted run added has to be confirmed first."""
    needed_state()
    current, before = ROOT / "state.json", ROOT / "before.json"
    typed = ask_digest("The last Inventory SHA-256 you saved: ")
    raw = current.read_bytes()
    if typed != digest(raw):
        if os.path.lexists(before):
            private(before)
            raw = before.read_bytes()
        require(typed == digest(raw), NOT_CURRENT)
        print("That value is from before the last backup. Continuing from there.")
    state = parsed(raw)
    require(valid(state) and state["snapshots"], "These records are damaged. See 'Inventory does not match' in RECOVERY.md.")
    write_private(before, raw)
    return state


def show_inventory():
    print("Inventory SHA-256:", digest((ROOT / "state.json").read_bytes()))


def needed_state():
    state = load()
    require(state, "This Mac has no backup set up. For a first backup use: boxbackup start\n"
                   "For an existing backup use: boxbackup recover")
    require(state["snapshots"], "Setup was interrupted. Finish it with: boxbackup start")
    return state


def save(state):
    assert valid(state), "invalid records"
    write_private(ROOT / "state.json", json.dumps(state, indent=2).encode() + b"\n")


def describe_volume(path):
    return plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "info", "-plist", str(path)]))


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
    require(info.get("FilesystemType") == "apfs" and info.get("FileVault") is True
            and info.get("Encrypted", True) is True and not info.get("EncryptionInProgress")
            and not info.get("DecryptionInProgress"),
            f"{path.name} is not APFS (Encrypted), or macOS has not finished encrypting it.")
    return info["VolumeUUID"]


def case_sensitive(path):
    """Whether this disk can hold two names that differ only in capitals. 11 is macOS's _PC_CASE_SENSITIVE."""
    return sys.platform == "darwin" and os.pathconf(path, 11) == 1


def ask_volume(prompt):
    name = input(prompt).strip()
    require(name and name not in (".", "..") and name.isprintable() and not set(name) & set("/\\*?[]"),
            "Type the drive's name exactly as Finder shows it. It can't contain / \\ * ? [ or ].")
    path = find_volume(name)
    return path, inspect_volume(path)


def filevault_on():
    result = subprocess.run(["/usr/bin/fdesetup", "status"], capture_output=True)
    return b"FileVault is On." in result.stdout


def stay_awake():
    subprocess.Popen(["/usr/bin/caffeinate", "-ims", "-w", str(os.getpid())])


def clear_clipboard():
    try:
        if subprocess.run(["/usr/bin/pbcopy"], input=b"", check=False).returncode == 0:
            return
    except OSError:
        pass
    print("WARNING: could not clear the clipboard. Copy harmless text now and clear any history.", file=sys.stderr)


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
            f"An access control list on {TOOLS.parent} is unprotected. See 'Remove boxbackup from a Mac' in RECOVERY.md.")


def base_environment():
    return dict(HOME=str(Path.home()), PATH="/usr/bin:/bin", RCLONE_CONFIG="/dev/null",
                TMPDIR=tempfile.gettempdir(), RESTIC_PROGRESS_FPS="0.5",
                RESTIC_CACHE_DIR=str(Path.home() / "Library/Caches/boxbackup"))


def run(command, env, data=b""):
    return subprocess.run(command, env=env, input=data, check=True, capture_output=True).stdout


def tool(name):
    return str(TOOLS / name)


def check_versions(env):
    for name, minimum in MINIMUM.items():
        text = run([tool(name), "version"], env).decode().splitlines()[0]
        found = re.match(name + r" v?(\d+)\.(\d+)\.(\d+)(?:\s|$)", text)
        require(found and tuple(map(int, found.groups())) >= minimum,
                f"{name} is too old ({text}). Run install.sh again.")


def verified_key(scan, pin):
    offered = [line.split() for line in scan.splitlines() if not line.startswith("#")]
    offered = [f[2] for f in offered if len(f) == 3 and f[1] == "ssh-ed25519"]
    require(offered, "Hetzner did not answer. Check the internet connection and the login name, and that\n"
                     "SSH Support and External Reachability are on for the Storage Box and sub-account.")
    for key in offered:
        found = hashlib.sha256(base64.b64decode(key, validate=True)).digest()
        if "SHA256:" + base64.b64encode(found).decode().rstrip("=") == pin:
            return "ssh-ed25519 " + key
    raise Stop("DANGER: this server is not the Hetzner server it claims to be. No password was sent.\n"
               "Try another network. See 'Server identity' in RECOVERY.md.")


def host_name(login):
    return login + ".your-storagebox.de"


def ask_login(main=False):
    kind = ("main username, like u123456", r"u[0-9]+") if main else \
        ("sub-account username, like u123456-sub1", r"u[0-9]+-sub[0-9]+")
    login = input(f"Storage Box {kind[0]}: ").strip()
    require(re.fullmatch(kind[1], login), f"Expected the {kind[0]}.")
    return login


def connect(login, login_only=False, writing=False):
    """Verify the server, then ask for the passwords, then log in."""
    check_tools()
    env = base_environment()
    check_versions(env)
    scan = subprocess.run(["/usr/bin/ssh-keyscan", "-T", "15", "-p", str(PORT), "-t", "ed25519",
                           host_name(login)], env=env, capture_output=True).stdout.decode()
    key = verified_key(scan, PIN)
    print("Server identity verified.")
    first = "Access" if "-sub" in login else "Main"
    try:
        access, *others = [ask_password(name) for name in ((first,) if login_only else (first, "Crypt", "Salt", "Restic"))]
    finally:
        clear_clipboard()

    def obscure(value):
        return run([tool("rclone"), "obscure", "-"], env, value.encode() + b"\n").decode().strip()

    # rclone reads these from its environment only. Nothing is written to disk.
    settings = {
        "HETZNER": dict(type="sftp", host=host_name(login), port=str(PORT), user=login,
                        host_keys=key, host_key_algorithms="ssh-ed25519", shell_type="none",
                        disable_hashcheck="true", **{"pass": obscure(access)}),
    }
    if not login_only:
        crypt, salt, _ = others
        settings["SECRET"] = dict(type="crypt", remote="hetzner:backup", password=obscure(crypt),
                                  password2=obscure(salt), filename_encryption="standard",
                                  directory_name_encryption="true", no_data_encryption="false")
    for remote, options in settings.items():
        for option, value in options.items():
            env[f"RCLONE_CONFIG_{remote}_{option.upper()}"] = value
    box = Box(env, "" if login_only else others[-1])
    try:
        box.top = box.listing("hetzner:")
    except subprocess.CalledProcessError as error:
        raise Stop("Hetzner refused the login. Check the username and the "
                   f"{first} password.\n" + last_line(error))
    if not login_only and any(item["Name"] == ".ssh" for item in box.top):
        keys = box.login_keys()
        if keys is None or keys:
            warning = ("WARNING: SSH authorization is present or could not be checked. "
                       "See 'SSH keys' in RECOVERY.md.")
            require(not writing, warning)
            print(warning, flush=True)
    return box


def last_line(error):
    lines = (error.stderr or b"").decode(errors="replace").strip().splitlines()
    return "Details: " + shown(lines[-1][:300]) if lines else ""


# The backup at Hetzner ------------------------------------------------------

class SnapshotList(dict):
    """Separate data snapshots from the encrypted completion receipts."""
    orphaned = ()


class Box:
    def __init__(self, env, password):
        self.env = env
        self.password = password.encode() + b"\n"
        self.top = []

    def listing(self, place, *options):
        return json.loads(run([tool("rclone"), "lsjson", place, "--retries", "1", "--low-level-retries",
                               "3", *options], self.env))

    def command(self, *args):
        # With --append-only rclone refuses to delete or replace backup data.
        return [tool("restic"), "--repo", REPO, "--password-file", "/dev/stdin",
                "-o", "rclone.program=" + tool("rclone"),
                "-o", "rclone.args=serve restic --stdio --b2-hard-delete --append-only", *args]

    def restic(self, *args):
        return run(self.command(*args), self.env, self.password)

    def visible(self, *args, stop_if_damaged=True):
        """Run restic with its progress shown.

        restic tries a damaged file again for up to 15 minutes, with messages that are hard to follow.
        The outer encryption proves damage at once, so three failures of the same file are enough."""
        process = subprocess.Popen(self.command(*args), env=self.env, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        failures = {}
        try:
            process.stdin.write(self.password)
            process.stdin.close()
            for line in process.stderr:
                text = line.decode(errors="replace")
                damaged = re.search(r"ERROR : (\S+): .*(?:" + DAMAGE + ")", text)
                if damaged:
                    name = damaged[1]
                    failures[name] = failures.get(name, 0) + 1
                    if failures[name] == 1:
                        print(f"\nDAMAGED: {name[:20]}. Trying it again"
                              + ("." if stop_if_damaged else " for up to 15 minutes, then continuing."), flush=True)
                    if failures[name] == 3 and stop_if_damaged:
                        process.kill()
                        break
                elif not (failures and text.startswith("Load(")):
                    print(shown(text.rstrip("\r\n")), file=sys.stderr, flush=True)
            status = process.wait()
        except KeyboardInterrupt:
            process.wait()
            raise
        require(not failures or not stop_if_damaged,
                "Data stored at Hetzner is damaged. See 'Damaged backup' in RECOVERY.md.")
        return status

    def is_empty(self):
        require(not [i for i in self.top if not i["Name"].startswith(".") and i["Name"] != "backup"],
                "This sub-account already holds other files. Create a new one with an empty directory.")
        return not any(item["Name"] == "backup" for item in self.top)

    def login_keys(self, folder=""):
        """Only inspect the documented authorization file, never unrelated SSH files."""
        try:
            found = self.listing(f"hetzner:{folder}.ssh")
        except subprocess.CalledProcessError:
            return None
        keys = [item for item in found if item["Name"] == "authorized_keys"]
        if not keys:
            return []
        if len(keys) != 1 or keys[0].get("IsDir") or keys[0].get("Path") != "authorized_keys":
            return None
        return [folder + ".ssh/authorized_keys"]

    def set_aside_unfinished(self):
        """Setup can be cut off after restic stored its key but before its settings. restic then refuses to
        start there again. Move that away, but only if these passwords show that it is nothing else."""
        if self.is_empty():
            return
        stored = self.listing("hetzner:backup", "-R", "--files-only")
        readable = [item["Path"] for item in self.listing("secret:", "-R", "--files-only")]
        if len(stored) == len(readable) and len(stored) == 1 and re.fullmatch(r"restic/keys/[0-9a-f]{64}", readable[0]):
            run([tool("rclone"), "moveto", "hetzner:backup", "hetzner:.unfinished-" + secrets.token_hex(4)], self.env)
            self.top = self.listing("hetzner:")

    def identity(self):
        try:
            value = json.loads(self.restic("cat", "config", "--no-lock"))["id"]
        except subprocess.CalledProcessError as error:
            if error.returncode == 12:
                raise Stop("The Restic password does not open this backup.")
            if error.returncode == 10:
                raise Stop("Found no backup that these Crypt and Salt passwords open. Check both, and\n"
                           "the username. Do not run start again for an existing backup.")
            raise Stop("Could not open the backup. Nothing was changed.\n" + last_line(error))
        require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "Unexpected answer.")
        return value

    def snapshots(self):
        """The backups by ID. "unread" says how many items each one lacks, or None if nobody confirmed it."""
        rows = json.loads(self.restic("snapshots", "--json", "--no-lock"))
        require(len({row["id"] for row in rows}) == len(rows)
                and all(valid_id(row["id"]) for row in rows),
                "Unexpected list of backups.")
        result, notes = SnapshotList(), {}
        for row in rows:
            note = re.fullmatch("of-([0-9a-f]{64}) status unread-([0-9]+)", " ".join(sorted(row.get("tags") or [])))
            if note:
                notes.setdefault(note[1], []).append((int(note[2]), row["id"]))
            else:
                result[row["id"]] = row
        for row in result.values():
            receipts = notes.pop(row["id"], [])
            row["conflict"] = len(receipts) > 1 or bool(receipts and "drive" not in (row.get("tags") or []))
            row["unread"], row["status_id"] = max(receipts, default=(None, None))
            if row["conflict"] and not row["unread"]:
                row["unread"] = None
        result.orphaned = tuple(notes)
        return result

    def confirm(self, snapshot, unread):
        """Store with the backup, encrypted like it, whether it is complete. Every Mac can then see it."""
        path = ROOT / "status.txt"
        write_private(path, b"The tags of this entry say how many items a backup lacks.\n")
        summary, failed = self.backup(path, "status", "of-" + snapshot, f"unread-{unread}")
        require(not failed, "Could not confirm the backup. Run backup again.")
        return summary["snapshot_id"]

    def backup(self, source, *tags):
        """Back up one folder. Returns restic's summary and the items it could not read."""
        args = ["backup", "--json", "--host", "boxbackup", "--one-file-system"]
        for tag in tags:
            args += ["--tag", tag]
        if "drive" in tags:
            for name in SKIPPED:
                args += ["--exclude", str(source / name)]
        process = subprocess.Popen(self.command(*args, "--", str(source)), env=self.env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        unread, notes, summary = {}, [], None

        def read_errors():
            for line in process.stderr:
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

        reader = threading.Thread(target=read_errors)
        reader.start()
        try:
            process.stdin.write(self.password)
            process.stdin.close()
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
        finally:
            reader.join()
            print("\r\033[K", end="", flush=True)
        if status not in (0, 3) or not summary or not summary.get("snapshot_id"):
            raise Stop("The backup did not finish. Nothing already stored was lost.\n"
                       "Fix the cause, then run the same command again. It continues where it stopped.\n"
                       + "\n".join(map(shown, notes[-3:])))
        if status == 3 and not unread:
            unread["(unknown)"] = "\n".join(notes[-3:])
        return summary, unread

    def restore(self, row, parent, inside=""):
        """Restore into a new folder. Existing files are never touched."""
        target = Path(tempfile.mkdtemp(prefix="Restored-", dir=parent))
        args = ["restore", row["id"] + ":" + row["paths"][0], "--target", str(target), "--no-lock",
                "--verify", "--overwrite", "never"]
        for name in PROTECTED:
            args += ["--exclude-xattr", name]
        if inside:
            args += ["--include", re.sub(r"([*?\[\]\\])", r"\\\1", inside)]
        print("Restoring to", shown(target), flush=True)
        status = self.visible(*args, stop_if_damaged=False)
        found = any(target.iterdir())
        if inside:
            found = os.path.lexists(str(target) + inside)
        require(status == 0, f"The restore did not finish cleanly. Anything restored so far is in\n{shown(target)}\n"
                             "If the internet connection dropped, run it again. Otherwise see\n"
                             "'Damaged backup' in RECOVERY.md.")
        require(found, f"Nothing in this backup matches {inside or 'your choice'}. Capital letters count.\n"
                       "Use boxbackup find to get the exact path.")
        return target


def size(count):
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if count < 1000 or unit == "TB":
            return f"{count:.0f} {unit}" if unit == "bytes" else f"{count:.1f} {unit}"
        count /= 1000


def progress(item):
    text = f"{item.get('percent_done', 0) * 100:.1f}%  {size(item.get('bytes_done', 0))} of " \
           f"{size(item.get('total_bytes', 0))}"
    left = item.get("seconds_remaining")
    if left:
        text += f"  about {left // 3600} h {left % 3600 // 60} min left"
    return text


def moment(row):
    text = re.sub(r"\.\d+", "", row["time"]).replace("Z", "+00:00")
    return datetime.datetime.fromisoformat(text)


def numbered(rows):
    """The drive's backups in date order, counted from 1. The setup test isn't counted."""
    drive = [row for row in rows.values() if "drive" in (row.get("tags") or [])]
    return dict(enumerate(sorted(drive, key=lambda row: (moment(row), row["id"])), 1))


def record(number, row):
    return f"Backup {number}  {moment(row).astimezone():%Y-%m-%d %H:%M}  ID {row['id'][:8]}"


def of_drive(row, source):
    return ([nfc(path) for path in row["paths"]] == [nfc(source)] and row.get("hostname") == "boxbackup"
            and "drive" in (row.get("tags") or []))


def compare(state, rows, unproven=()):
    """Report backups that vanished from, or were added to, Hetzner since this Mac last looked.

    Records that the person's value doesn't prove are good enough for a warning, but not to accept a backup."""
    known = {item["id"] for item in state["snapshots"]}
    recorded = state["snapshots"] + [item for item in unproven if item["id"] not in known]
    missing = [item for item in recorded if item["id"] not in rows]
    if missing:
        print("\nWARNING: these backups were made by this Mac but are gone from Hetzner:")
        for item in missing:
            print(f"  {item['time']}  ID {item['id'][:8]}")
        print("See 'Backups are missing' in RECOVERY.md. You can still restore from the others.\n")
    extra = sorted((row for row in rows.values() if row["id"] not in known), key=moment)
    if extra:
        print("\nHetzner holds backups this Mac has no record of:")
        for row in extra:
            print(f"  {moment(row).astimezone():%Y-%m-%d %H:%M}  ID {row['id'][:8]}  {shown(row['paths'][0])}")
        print("That is normal if you made a backup from another Mac, or if one was interrupted at the very end.")
    return missing, extra


def accept(state, extra):
    """Add backups to the records after the person confirms them."""
    require(all(of_drive(row, state["source"]) for row in extra),
            "Some of these are not backups of your drive. Nothing was changed.\n"
            "See 'Unknown backups' in RECOVERY.md.")
    require(input("Type MINE if you made them, or press Return to stop: ") == "MINE",
            "Stopped. Nothing was changed. See 'Unknown backups' in RECOVERY.md.")
    state["snapshots"] += [entry(row) for row in extra]


def entry(row):
    return dict(id=row["id"], time=f"{moment(row).astimezone():%Y-%m-%d %H:%M}",
                kind="drive" if "drive" in (row.get("tags") or []) else "test",
                status_id=row.get("status_id"), unread=row.get("unread"))


def verify_evidence(state, rows, legacy=False):
    require(not getattr(rows, "orphaned", ()), "A status record has no backup. See 'Backups are missing' in RECOVERY.md.")
    require(not any(row.get("conflict") for row in rows.values()),
            "Conflicting status records. See 'Backups are missing' in RECOVERY.md.")
    if state.get("format") == 1:
        require(legacy, "Older inventory without status IDs. See 'Older inventories' in RECOVERY.md.")
        return
    for saved in state["snapshots"]:
        row = rows.get(saved["id"])
        if row is not None:
            require((saved.get("status_id"), saved.get("unread")) ==
                    (row.get("status_id"), row.get("unread")),
                    "A backup status record changed or disappeared. See 'Backups are missing' in RECOVERY.md.")


def exact_history(state, rows):
    missing, extra = compare(state, rows)
    require(not missing, "Stopped because backups are missing. See 'Backups are missing' in RECOVERY.md.")
    require(not extra, "Unexpected additions. See 'Unknown backups' in RECOVERY.md.")
    verify_evidence(state, rows)


def open_box(state, writing=False):
    box = connect(state["login"], writing=writing)
    require(box.identity() == state["repository"], "This is a different backup than the one set up here.")
    return box, box.snapshots()


# Commands -------------------------------------------------------------------

def start():
    state = load()
    require(not state or not state["snapshots"], "Setup is already complete. Use: boxbackup backup")
    fresh = state is None
    if fresh:
        login = ask_login()
        source, uuid = ask_volume("Name of the drive to back up: ")
        state = dict(format=2, login=login, source=str(source), uuid=uuid, repository=None, snapshots=[])
    print(f"This sets up a new backup of {shown(state['source'])} in {state['login']}.")
    require(input("Type NEW to continue: ") == "NEW", "Stopped. Nothing was changed.")
    box = connect(state["login"], writing=True)
    if not fresh and not state["repository"]:
        box.set_aside_unfinished()
    if box.is_empty():
        require(not state["repository"], "What setup created at Hetzner is gone.\n"
                                         "See 'Start a new backup' in RECOVERY.md.")
        save(state)
        print("Creating the encrypted backup.")
        box.restic("init", "--repository-version", "2")
    else:
        require(not fresh, "This sub-account already holds a backup. To use it: boxbackup reconnect\n"
                           "For a new backup, create a new sub-account with an empty directory.")
    identity = box.identity()
    require(state["repository"] in (None, identity), "This is a different backup than the one setup created.")
    state["repository"] = identity
    require(not numbered(box.snapshots()), "This already holds backups of a drive. Use: boxbackup reconnect")
    save(state)
    test(box)
    state["snapshots"] = [entry(row) for row in box.snapshots().values()]
    save(state)
    print("\nSETUP COMPLETE. A test file was encrypted, uploaded, downloaded and decrypted, and it matched.\n"
          "Your drive is not backed up yet. Next: save the value below, then run boxbackup records")
    show_inventory()


def test(box):
    """Send a random file through the whole process, then look at what Hetzner received."""
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        source = Path(work).resolve() / "test"
        source.mkdir()
        sample = source / "café example.txt"
        sample.write_bytes(secrets.token_bytes(100_000))
        summary, unread = box.backup(source, "test")
        require(not unread, "Could not read the test file.")
        rows = box.snapshots()
        require(summary["snapshot_id"] in rows, "The test backup is not listed.")
        require(box.visible("check", "--no-lock", "--read-data") == 0, "The test backup failed its check.")
        target = box.restore(rows[summary["snapshot_id"]], work)
        require((target / sample.name).read_bytes() == sample.read_bytes(), "The restored test file differs.")
    stored = box.listing("hetzner:backup", "-R", "--files-only")
    names = {part for item in stored for part in item["Path"].split("/")}
    require(stored and not names & {"restic", "config", "data", "index", "keys", "snapshots", "locks"},
            "File names at Hetzner are not encrypted.")
    for item in stored:
        start_of_file = run([tool("rclone"), "cat", "--count", "8", "hetzner:backup/" + item["Path"]], box.env)
        require(start_of_file == b"RCLONE\0\0", "A file at Hetzner is missing the second encryption layer.")
    print(f"Both encryption layers confirmed on all {len(stored)} files at Hetzner.")


def backup():
    state = proven_state()
    source = Path(state["source"])
    uuid = inspect_volume(source)
    if uuid != state["uuid"]:
        print(f"This is not the drive you backed up before, although it is also named {shown(source.name)}.")
        require(input("Type REPLACED if this drive replaces it, or press Return to stop: ") == "REPLACED",
                "Stopped. Nothing was changed.")
    stay_awake()
    box, rows = open_box(state, writing=True)
    missing, extra = compare(state, rows, load()["snapshots"])
    require(not missing, "Stopped before changing anything, because backups are missing.")
    verify_evidence(state, rows, legacy=True)
    if state.get("format") == 1:
        require(input("Older inventory has no trusted status IDs. Review the list with boxbackup list first. "
                      "Type UPGRADE to pin current status records: ") == "UPGRADE", "Stopped.")
        state["snapshots"] = [entry(rows[item["id"]]) for item in state["snapshots"]]
        state["format"] = 2
    if extra:
        accept(state, extra)
    before = numbered(rows)
    if before:
        print("Newest backup so far:", record(max(before), before[max(before)]))
    require(inspect_volume(source) == uuid, "The drive changed. Connect the right one and run backup again.")
    print("Backing up. Keep the drive connected and the lid open.")
    summary, unread = box.backup(source, "drive", *["case-sensitive"] * case_sensitive(source))
    if unread:
        report_unread(unread)
    after = box.snapshots()
    sid, new = summary["snapshot_id"], after.get(summary["snapshot_id"])
    require(new and sid not in rows and of_drive(new, source),
            "The new backup is not listed at Hetzner as expected. Run backup again.")
    # Record it at once, so that this Mac knows it even if the rest is cut off. It counts as complete
    # only when the note about that is stored with it, which is the last thing to happen.
    state["snapshots"].append(entry(new))
    state["uuid"] = uuid
    save(state)
    require(set(after) == set(rows) | {sid}, CHANGED)
    require(summary["total_files_processed"], "This backup holds no files. Look at the drive in Finder.")
    require(inspect_volume(source) == uuid, "The drive changed. Connect the right one and run backup again.")
    print("Checking the stored backup and downloading a 1 GB sample.")
    require(box.visible("check", "--no-lock", "--read-data-subset=1G") == 0,
            "The backup at Hetzner failed its check. See 'Damaged backup' in RECOVERY.md.")
    receipt = box.confirm(sid, len(unread))
    final = box.snapshots()
    require(set(final) == set(after), CHANGED)
    require(final[sid]["unread"] == len(unread) and final[sid].get("status_id") == receipt,
            "Could not confirm the backup. Run backup again.")
    state["snapshots"][-1] = entry(final[sid])
    verify_evidence(state, final)
    save(state)
    number = next(n for n, row in numbered(final).items() if row["id"] == sid)
    print(f"\nFiles: {summary['total_files_processed']:,} ({summary['files_new']:,} new, "
          f"{summary['files_changed']:,} changed). Size: {size(summary['total_bytes_processed'])}. "
          f"Added: {size(summary['data_added'])}.")
    if before:
        warn_if_unusual(before[max(before)].get("summary") or {}, summary)
    checked = last_check()
    if not checked or (datetime.date.today() - checked).days > 90:
        print("REMINDER: a full check is due. Run: boxbackup check")
    show_inventory()
    if unread:
        raise Stop(f"INCOMPLETE. {record(number, new)} was saved without {len(unread):,} item(s) listed above.\n"
                   "See 'Files could not be read' in RECOVERY.md.", 3)
    print(f"\nBACKUP COMPLETE. Write this line in your record:\n  {record(number, new)}")


def warn_if_unusual(old, new):
    """Ransomware rewrites most files, and a failing drive loses them."""
    files, total = old.get("total_files_processed", 0), old.get("total_bytes_processed", 0)
    if new["data_added"] > total / 4 and total > 10 ** 9 or new["total_files_processed"] < files * 3 / 4:
        print("WARNING: much more changed than usual since the last backup. If you didn't do that yourself,\n"
              "see 'Unusual changes' in RECOVERY.md. Your older backups are untouched.")


def report_unread(unread):
    path = ROOT / "unread.txt"
    write_private(path, "".join(f"{shown(item)}\t{shown(reason)}\n" for item, reason in unread.items()).encode())
    print("\nThese items could not be read from the drive:")
    for item in list(unread)[:20]:
        print(" ", shown(item))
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
    state = needed_state()
    box, rows = open_box(state)
    compare(state, rows)
    show(rows)
    print("Compare the last line with your written record. Its number is lower if any backup is missing.")


def find():
    state = load()
    pattern = input("File or folder name. * stands for any text, as in *.jpg: ").strip()
    require(pattern and pattern == shown(pattern), "Type a name to look for.")
    # Only * is special. A space also finds the narrow space in the names of Mac screenshots,
    # and accented letters can be stored in two ways.
    pattern = re.sub(r"([?\[\]\\])", r"\\\1", pattern).replace(" ", "?")
    patterns = {unicodedata.normalize(form, pattern) for form in ("NFC", "NFD")}
    box, rows = open_any(state)
    backups = numbered(rows)
    numbers = {row["id"]: number for number, row in backups.items()}
    places = {}
    for group in json.loads(box.restic("find", "--json", "--no-lock", "--ignore-case", "--", *patterns)) or []:
        number = numbers.get(group["snapshot"])
        for match in group["matches"] if number else []:
            places.setdefault(relative(match["path"], backups[number]), []).append(number)
    require(places, "Nothing found with that name in any backup.")
    for place in sorted(places):
        found = sorted(set(places[place]))
        if found[-1] - found[0] + 1 != len(found):
            print(f"{shown(place)}   (backups " + ", ".join(map(str, found)) + ")")
            continue
        print(f"{shown(place)}   (backup {found[0]}" + (f" to {found[-1]})" if len(found) > 1 else ")"))


def relative(path, row):
    root = row["paths"][0]
    return path[len(root):] if path.startswith(root + "/") else path


def open_any(state):
    """Open the backup with or without this Mac's own records."""
    if state and state["snapshots"]:
        box, rows = open_box(state)
        compare(state, rows)
        return box, rows
    print("This Mac has no records of a backup. That's fine: the passwords are enough.")
    box = connect(ask_login())
    box.identity()
    print("Compare the newest backup below with your written record. If yours is newer, some are missing.")
    return box, box.snapshots()


def restore():
    state = load()
    box, rows = open_any(state)
    choose_and_restore(box, rows, state)


def choose_and_restore(box, rows, state):
    backups = show(rows)
    newest = max(backups)
    if backups[newest]["unread"] == 0:
        answer = input(f"Backup number, or press Return for {newest}, the newest: ").strip() or str(newest)
    else:
        complete = [number for number, row in backups.items() if row["unread"] == 0]
        print("\nWARNING: the newest backup is not known to be complete, so files may be missing from it.")
        print(f"The newest complete one is {max(complete)}." if complete else "None of these is known to be complete.")
        answer = input("Type the backup number you want: ").strip()
    require(answer.isdecimal() and int(answer) in backups, "There is no backup with that number.")
    row = backups[int(answer)]
    require(len(row["paths"]) == 1 and row["paths"][0].startswith("/"), "boxbackup did not make that backup.")
    inside = input("Path to restore, like /Trips/Day One.jpg, or press Return for everything: ")
    inside = relative(inside, row).rstrip("/") if inside.strip() else ""
    require(not inside or inside.startswith("/") and ".." not in inside.split("/"),
            "The path must start with / and be exactly as boxbackup find shows it.")
    place = input("Drive to restore to, or THIS MAC for its own disk: ").strip()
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
    if row["unread"] == 0:
        print("\nRESTORE COMPLETE. Every restored file was compared with the backup.")
    else:
        print(f"\nRESTORED, BUT FILES MAY BE MISSING. That backup is marked {completeness(row)}. Everything in it was\n"
              "restored and compared. See 'Incomplete backups' in RECOVERY.md.")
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
    """Read everything stored at Hetzner. Only a check that did so in one run is called a full check."""
    state = needed_state()
    if not data_only:
        raw = (ROOT / "state.json").read_bytes()
        value = ask_digest("The last Inventory SHA-256 you saved: ")
        require(value == digest(raw), NOT_CURRENT)
        state = parsed(raw)
        require(valid(state) and state["snapshots"], NOT_CURRENT)
    stay_awake()
    box, rows = open_box(state)
    if data_only:
        print("Data-only scan. Backup history is NOT verified.")
        compare(state, rows)
    else:
        exact_history(state, rows)
    path = ROOT / ("diagnostic.json" if data_only else "check.json")
    same = dict(repository=state["repository"], ids=sorted(rows), parts=PARTS,
                inventory=None if data_only else value)
    days = earlier_parts(path, same) if resume else {}
    require(days or not resume, "There is no recent interrupted check of these backups. Use: boxbackup check")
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
        require(status == 0, "This part failed. If the internet connection dropped, run: boxbackup check --continue\n"
                             "Otherwise see 'Damaged backup' in RECOVERY.md.")
        days[part] = datetime.date.today().isoformat()
        write_private(path, json.dumps(dict(same, days=days)).encode())
    if data_only:
        path.unlink()
        print("DATA SCAN FINISHED. History and completeness were not verified. Keep all copies.")
        return
    exact_history(state, box.snapshots())
    require(value == digest((ROOT / "state.json").read_bytes()), NOT_CURRENT)
    if not resume:
        write_private(ROOT / "checked.txt", min(days.values()).encode())
    path.unlink()
    backups = numbered(rows)
    if backups and backups[max(backups)]["unread"] != 0:
        print(f"\nNOTE: the newest backup is marked {completeness(backups[max(backups)])}. A check can't find files that\n"
              "were never saved. See 'Incomplete backups' in RECOVERY.md.")
    if resume:
        print("\nCHECK FINISHED IN SEVERAL RUNS. Each part was intact on the day shown above or read just now.\n"
              "Parts read earlier were not read again. Before you delete any older copy, run: boxbackup check")
    else:
        print("\nFULL CHECK COMPLETE. Everything stored at Hetzner was downloaded in this run and is intact.")


def reconnect():
    require(load() is None, "This Mac already has a backup set up. Use: boxbackup backup")
    login = ask_login()
    source, uuid = ask_volume("Name of the drive to back up from now on: ")
    box = connect(login)
    repository, rows = box.identity(), box.snapshots()
    verify_evidence({"snapshots": []}, rows)
    show(rows)
    other = [row["paths"][0] for row in numbered(rows).values() if not of_drive(row, source)]
    require(not other, f"These backups were made from {shown(other[-1]) if other else ''}. Give this drive that name\n"
                       "in Finder, connect it again and run reconnect again.")
    print("Compare the last line with your written record. Its number is lower if any backup is missing.")
    require(input("Type MATCHES if it is the same, or press Return to stop: ") == "MATCHES",
            "Stopped. Nothing was changed. See 'Backups are missing' in RECOVERY.md.")
    save(dict(format=2, login=login, source=str(source), uuid=uuid, repository=repository,
              snapshots=[entry(row) for row in sorted(rows.values(), key=moment)]))
    print("\nRECONNECTED. Next: save the value below, then run boxbackup records")
    show_inventory()


def rescue():
    print("This restores from one of Hetzner's own read-only snapshots, in case the backup itself was\n"
          "deleted or damaged. It uses the Main password and changes nothing at Hetzner.")
    state, login = load(), ask_login(main=True)
    folder = input(f"Directory of the sub-account, or press Return for {FOLDER}: ").strip() or FOLDER
    require(re.fullmatch(r"[A-Za-z0-9._/-]+", folder) and ".." not in folder.split("/"),
            "That is not a possible directory name.")
    box = connect(login)
    try:
        names = sorted(i["Name"] for i in box.listing("hetzner:" + BOX_SNAPSHOTS, "--dirs-only"))
    except subprocess.CalledProcessError:
        names = []
    require(names, "Found no Hetzner snapshots. In Hetzner Console open the Storage Box, then Snapshots,\n"
                   "and turn on 'Display snapshot directory'.")
    for number, name in enumerate(names, 1):
        print(f"{number:3}  {shown(name)}")
    answer = input("Number of a Hetzner snapshot from before the problem: ").strip()
    require(answer.isdecimal() and 0 < int(answer) <= len(names), "There is no snapshot with that number.")
    place = f"{BOX_SNAPSHOTS}/{names[int(answer) - 1]}/{folder.strip('/')}/backup"
    box.env["RCLONE_CONFIG_SECRET_REMOTE"] = "hetzner:" + place
    if box.identity() != (state or {}).get("repository") and state:
        print("This is not the backup that this Mac uses now, but an older or different one.")
        require(input("Type OTHER if you want that one, or press Return to stop: ") == "OTHER",
                "Stopped. Nothing was changed.")
    choose_and_restore(box, box.snapshots(), state)


def recover():
    """Restore with a saved copy of the records, which proves that no backup was removed or added."""
    path = Path(input("Path of your saved inventory file: ").strip())
    require(path.is_absolute() and path.is_file() and not path.is_symlink(),
            "There is no such file. In Finder select the file, press Option-Command-C and paste the path here.")
    raw = path.read_bytes()
    require(ask_digest("The Inventory SHA-256 you saved with it: ") == digest(raw),
            "That is not the SHA-256 of this file. See 'Inventory does not match' in RECOVERY.md.")
    state = parsed(raw)
    require(valid(state) and state["snapshots"], "That file is not a complete inventory. Use another copy.")
    box, rows = open_box(state)
    require(not any(compare(state, rows)),
            "This inventory does not match what is at Hetzner. See 'Verified recovery' in RECOVERY.md.")
    verify_evidence(state, rows, legacy=True)
    if state["format"] == 1:
        print("Older inventory. Status records cannot be verified against it.")
    print("Every backup in the inventory is there, and no others.")
    choose_and_restore(box, rows, state)
    if not os.path.lexists(ROOT / "state.json"):
        print("\nThis Mac has no records yet. Open the restored files first and see that they are right.")
        if input("Type ADOPT to continue this backup on this Mac, or press Return to finish: ") == "ADOPT":
            fresh = box.snapshots()
            require(set(fresh) == set(rows), CHANGED)
            verify_evidence(state, fresh, legacy=True)
            write_private(ROOT / "state.json", raw)
            print("This Mac now continues the backup. Next: boxbackup check")


def save_records():
    """Copy the inventory to another drive, and prove that the copy and the person's saved value are right."""
    state = needed_state()
    raw = (ROOT / "state.json").read_bytes()
    value = digest(raw)
    require(ask_digest("The Inventory SHA-256 you just saved: ") == value, NOT_CURRENT)
    parent, uuid = ask_volume("Name of the drive for the copy, such as Records: ")
    require(uuid != state["uuid"], "That is the drive you back up. Choose a different one.")
    path = parent / f"Inventory-{datetime.datetime.now():%Y-%m-%d-%H%M}-{secrets.token_hex(3)}-{value[:8]}.json"
    directory = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        def unchanged():
            require(inspect_volume(parent) == uuid and os.path.samestat(os.fstat(directory), parent.stat()),
                    "The records drive changed. Verify it and save again.")
        unchanged()
        fd = os.open(path.name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        with os.fdopen(fd, "w+b") as handle:
            handle.write(raw)
            handle.flush()
            if hasattr(fcntl, "F_FULLFSYNC"):
                fcntl.fcntl(handle.fileno(), fcntl.F_FULLFSYNC)
            else:
                os.fsync(handle.fileno())
            unchanged()
            require(os.path.samestat(path.lstat(), os.fstat(handle.fileno())) and path.read_bytes() == raw,
                    "The copy is not right. Use another drive.")
            unchanged()
    finally:
        os.close(directory)
    print(f"\nINVENTORY SAVED as {path.name} on {shown(parent.name)}. Keep the older ones too.")


def keys():
    """Find and switch off SSH keys. Changing a password does not lock out someone who has added one."""
    login = input("Storage Box username, like u123456: ").strip()
    require(re.fullmatch("u[0-9]+(-sub[0-9]+)?", login), "Expected a Storage Box username.")
    box = connect(login, login_only=True)
    def search():
        top = box.listing("hetzner:")
        places = [("", top)]
        if "-sub" not in login:
            for item in top:
                name = item["Name"]
                if item["IsDir"] and name not in (".ssh", ".zfs"):
                    require(name not in ("", ".", "..") and "/" not in name, "Unexpected directory.")
                    places.append((name + "/", box.listing("hetzner:" + name)))
        found = []
        for folder, items in places:
            if any(item["Name"] == ".ssh" for item in items):
                keys = box.login_keys(folder)
                require(keys is not None, "Cannot check SSH authorization. Ask Hetzner support.")
                found.extend(keys)
        return sorted(found)
    found = search()
    if found:
        print("\nSSH authorization files found:")
        for path in found:
            print(" ", shown(path))
        require(input("Type DISABLE to rename just these authorization files, or press Return to stop: ")
                == "DISABLE", "Stopped. Nothing was changed.")
        require(search() == found, "The authorization file list changed. Stop and contact support.")
        for path in found:
            destination = path.rsplit("/", 1)[0] + "/disabled-" + secrets.token_hex(16)
            run([tool("rclone"), "moveto", "--immutable", "hetzner:" + path,
                 "hetzner:" + destination], box.env)
        require(not search(), "Authorization files remain. Contact Hetzner support.")
    print("NO AUTHORIZATION FILES FOUND in the checked locations. This does not verify active sessions, "
          "deeper accounts or other access. Confirm revocation with Hetzner.")


# Comparing two folders ------------------------------------------------------

def attributes(path):
    """Extended attributes, which hold Finder tags. Python can read them only on Linux, so ask macOS itself."""
    if sys.platform != "darwin":
        return {name: os.getxattr(path, name, follow_symlinks=False)
                for name in os.listxattr(path, follow_symlinks=False)}
    system = ctypes.CDLL(None, use_errno=True)
    system.listxattr.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    system.getxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t,
                                ctypes.c_uint32, ctypes.c_int]
    system.listxattr.restype = system.getxattr.restype = ctypes.c_ssize_t
    file, own = os.fsencode(path), 1  # 1 is XATTR_NOFOLLOW: read a link itself, not what it points to.

    def read(ask):
        """Ask for the length first, then for the data."""
        length = ask(None, 0)
        data = ctypes.create_string_buffer(max(length, 1))
        length = ask(data, length) if length > 0 else length
        if length < 0:
            raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()), str(path))
        return data.raw[:length]
    names = read(lambda data, length: system.listxattr(file, data, length, own)).split(b"\0")
    return {name.decode(errors="replace"): read(lambda data, length: system.getxattr(file, name, data, length, 0, own))
            for name in names if name and name.decode(errors="replace") not in VOLATILE}


def same_contents(one, two, done):
    with open(one, "rb") as first, open(two, "rb") as second:
        for handle in (first, second):
            if hasattr(fcntl, "F_NOCACHE"):
                fcntl.fcntl(handle, fcntl.F_NOCACHE, 1)  # Read the drive, not a copy in memory.
        while True:
            data = first.read(1 << 22)
            if data != second.read(1 << 22):
                return False
            done["bytes"] += len(data)
            if time.monotonic() > done["next"]:
                done["next"] = time.monotonic() + 1
                print(f"\r\033[K{done['files']:,} files, {size(done['bytes'])} compared", end="", flush=True)
            if not data:
                done["files"] += 1
                return True


def differences(one, two, done, top=True):
    """Yield everything that differs. This only reads, and it never follows a link."""
    try:
        lists = [set(os.listdir(folder)) for folder in (one, two)]
    except OSError as error:
        yield f"can't be read ({error.strerror})", error.filename or one
        return
    # Exclude only documented item types at a genuine volume root.
    try:
        for folder, names in zip((one, two), lists):
            for name in names & ({".DS_Store"} | (set(SKIPPED) if top else set())):
                mode = (folder / name).lstat().st_mode
                if (name == ".DS_Store" and stat.S_ISREG(mode)) or (name in SKIPPED and stat.S_ISDIR(mode)):
                    names.remove(name)
                    done["skipped"] += 1
    except OSError as error:
        yield f"can't be read ({error.strerror})", error.filename or one
        return
    left, right = lists
    # The same accented name can be stored in two ways.
    twins = {nfc(name): name for name in right - left}
    pairs = [(name, name) for name in left & right]
    for name in left - right:
        if nfc(name) in twins:
            pairs.append((name, twins.pop(nfc(name))))
        elif done["foreign"] and name.startswith("._") and name[2:] in left:
            yield "possible metadata companion missing, needs review", one / name
        else:
            yield "missing in the copy", one / name
    for name in right - left - {other for _, other in pairs}:
        yield "only in the copy", two / name
    for name, other in sorted(pairs):
        first, second = one / name, two / other
        try:
            old, new = first.lstat(), second.lstat()
            if stat.S_IFMT(old.st_mode) != stat.S_IFMT(new.st_mode):
                yield "a different kind of item", first
                continue
            if stat.S_ISLNK(old.st_mode) and os.readlink(first) != os.readlink(second):
                yield "a link to a different place", first
            elif stat.S_ISDIR(old.st_mode):
                yield from differences(first, second, done, False)
            elif stat.S_ISREG(old.st_mode):
                if old.st_size != new.st_size or not same_contents(first, second, done):
                    yield "different contents", first
                    continue
                if abs(old.st_mtime - new.st_mtime) > 2:
                    yield "same contents, different modification date", first
            if attributes(first) != attributes(second):
                yield "same contents, different tags or attributes", first
        except OSError as error:
            yield f"can't be read ({error.strerror})", error.filename or first


def ask_folder(prompt):
    """A drive's name, a folder on it like Second Copy/Restored-ab12cd34, or a full path."""
    text = input(prompt).strip().rstrip("/")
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


def volume_root(path):
    while not os.path.ismount(path):
        require(path != path.parent, "Cannot identify the mounted volume.")
        path = path.parent
    return path


def physical_disks(volume):
    """Identify the whole devices behind APFS, not just volumes or partitions."""
    device = describe_volume(volume)["DeviceIdentifier"]
    info = plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "apfs", "list", "-plist"]))
    matches = [c for c in info["Containers"] if any(v["DeviceIdentifier"] == device for v in c["Volumes"])]
    require(len(matches) == 1, "Cannot identify this APFS container.")
    disks = set()
    for store in matches[0]["PhysicalStores"]:
        item = describe_volume(store["DeviceIdentifier"])
        whole = item.get("ParentWholeDisk")
        require(whole and describe_volume(whole).get("VirtualOrPhysical") == "Physical",
                "Cannot prove this is a physical disk.")
        disks.add(whole)
    require(disks, "Cannot identify physical storage.")
    return disks


def compare_folders(offline=False):
    print("This compares two drives or folders and changes nothing.")
    one = ask_folder("Drive or folder with the originals: ")
    two = ask_folder("Drive or folder with the copy: ")
    one, two = one.resolve(strict=True), two.resolve(strict=True)
    require(not any(one.samefile(x) for x in (two, *two.parents)) and
            not any(two.samefile(x) for x in one.parents), "Choose two separate folders.")
    drive, target = volume_root(one), volume_root(two)
    original = one.stat(), two.stat()

    def identities():
        ids = inspect_volume(drive), inspect_volume(target)
        require(ids[0] != ids[1] and physical_disks(drive).isdisjoint(physical_disks(target)),
                "Use separate physical drives for the offline copy.")
        return ids
    if offline:
        require(one == drive and two != target, "Compare the original drive with its restored folder.")
        ids = identities()
    foreign = describe_volume(drive).get("FilesystemType") not in ("apfs", "hfs")
    stay_awake()
    done, found = dict(files=0, bytes=0, next=0, skipped=0, foreign=foreign), []
    for problem, path in differences(one, two, done, top=one == drive):
        line = f"{problem}: {shown(path)}"
        if line in found[-1:]:
            continue
        found.append(line)
        if len(found) <= 50:
            print("\r\033[K" + found[-1], flush=True)
    print("\r\033[K", end="")
    require(os.path.samestat(original[0], one.stat()) and os.path.samestat(original[1], two.stat()),
            "Comparison folders changed. Start again.")
    if offline:
        require(identities() == ids, "Comparison disks changed. Start again.")
    print(f"Excluded {done['skipped']} Finder metadata files or system folders. "
          "Permissions and creation dates are excluded. Modification times allow two seconds.")
    if found:
        path = ROOT / "differences.txt"
        write_private(path, "".join(line + "\n" for line in found).encode())
        raise Stop(f"DIFFERENT. Found {len(found):,} difference(s) and {done['files']:,} files with the same contents.\n"
                   f"The full list is in {path}\nSee 'The copy is different' in RECOVERY.md.", 3)
    require(done["files"], "There are no files here to compare.")
    print(f"SAME. All {done['files']:,} files ({size(done['bytes'])}) match under these comparison rules.")


COMMANDS = {
    "passwords": (show_passwords, "make the seven passwords (once, before setup)"),
    "start": (start, "set up a new backup and test it (once)"),
    "backup": (backup, "back up the drive"),
    "records": (save_records, "copy this Mac's inventory of backups to another drive"),
    "list": (list_backups, "list the backups stored at Hetzner"),
    "check": (check, "download and check everything stored at Hetzner"),
    "find": (find, "find a file or folder in the backups"),
    "restore": (restore, "restore files, on this or any other Mac"),
    "compare": (compare_folders, "compare every file in two drives or folders"),
    "recover": (recover, "restore with a saved inventory that proves nothing is missing"),
    "reconnect": (reconnect, "continue an existing backup on a new Mac without an inventory"),
    "rescue": (rescue, "restore from Hetzner's own snapshots after deletion or damage"),
    "keys": (keys, "find SSH keys that someone added to the Storage Box"),
}


def require_mac():
    require(sys.platform == "darwin" and sys.stdin.isatty() and sys.stdout.isatty(),
            "Run this in Terminal on your Mac.")
    require(os.getuid() != 0, "Run this without sudo.")


def main():
    parser = argparse.ArgumentParser(
        prog="boxbackup", description="Encrypted backups of an external drive to a Hetzner Storage Box.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="commands:\n" + "\n".join(f"  {name:<11}{text}" for name, (_, text) in COMMANDS.items()))
    parser.add_argument("command", choices=COMMANDS, metavar="command")
    parser.add_argument("--data-only", action="store_true", help="diagnostic check without history verification")
    parser.add_argument("--offline", action="store_true", help="compare on separate encrypted physical drives")
    parser.add_argument("--continue", dest="resume", action="store_true",
                        help="with check: read only the parts that an interrupted check did not finish")
    args = parser.parse_args()
    if args.offline and args.command != "compare":
        parser.error("--offline is for compare only")
    if args.data_only and (args.command != "check" or args.resume):
        parser.error("--data-only requires check without --continue")
    if args.resume and args.command != "check":
        parser.error("--continue is for check only")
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
                raise Stop("boxbackup is already running in another window.")
            if args.offline:
                compare_folders(offline=True)
            elif args.resume or args.data_only:
                check(resume=args.resume, data_only=args.data_only)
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
    except (AssertionError, KeyError, TypeError, ValueError) as error:
        sys.exit("\nSTOP: something unexpected happened. Nothing already stored was lost.\n"
                 f"Details: {type(error).__name__} {shown(error)}")


if __name__ == "__main__":
    main()
