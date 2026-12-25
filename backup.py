#!/usr/bin/python3 -I
"""Encrypted backups of one external Mac drive to a Hetzner Storage Box.

Files are encrypted on this Mac twice, by restic and then by rclone, before
anything is sent. Passwords are asked for each time and never saved.
"""
import argparse
import base64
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
import subprocess
import sys
import tempfile
import threading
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
SKIPPED = (".Spotlight-V100", ".Trashes", ".fseventsd", ".TemporaryItems", ".DocumentRevisions-V100")
# How rclone reports a stored file that is not exactly what this Mac encrypted.
DAMAGE = "failed to authenticate decrypted block|not an encrypted file|too short to be encrypted|truncated block header"
MINIMUM = {"restic": (0, 20, 0), "rclone": (1, 76, 1)}
# No i, l, o or u, so a handwritten password can't be misread.
ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
NAMES = ("Main", "Access", "Crypt", "Salt", "Restic", "Drive")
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


# Passwords ------------------------------------------------------------------

def check_characters(name, body):
    return "".join(ALPHABET[byte % 32] for byte in hashlib.sha256((name + body).encode()).digest()[:CHECKS])


def written(name, body):
    return name + "1-" + "-".join(body[i:i + 4] for i in range(0, len(body), 4))


def new_password(name):
    """Random characters, then two that depend on them and catch typing mistakes."""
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
    print("\033[?1049h\033[H\033[2J", end="")
    try:
        print("Six new passwords. They are shown once and saved nowhere.\n")
        for name in NAMES:
            print(" ", new_password(name))
        print("\nCopy each one exactly, as the guide explains.")
        print("They can't open a backup that was made with other passwords.\n")
        input("When all six are stored, press Return to erase this screen. ")
    finally:
        print("\033[2J\033[?1049l", end="", flush=True)
    print("Passwords erased from the screen.")


# Files on this Mac ----------------------------------------------------------

def private(path, directory=False):
    info = path.lstat()
    require(not path.is_symlink() and info.st_uid == os.getuid() and not info.st_mode & 0o077
            and (path.is_dir() if directory else path.is_file()),
            f"{path} has unexpected ownership, permissions or type.")


def load():
    path = ROOT / "state.json"
    if not os.path.lexists(path):
        return None
    private(path)
    try:
        state = json.loads(path.read_bytes())
    except ValueError:
        state = None
    require(isinstance(state, dict) and state.get("format") == 1
            and all(key in state for key in ("login", "source", "uuid", "repository", "snapshots")),
            f"This Mac's records in {path} are damaged. Your backup is not affected.\n"
            "See 'Damaged records on this Mac' in RECOVERY.md.")
    return state


def needed_state():
    state = load()
    require(state, "This Mac has no backup set up. For a first backup use: boxbackup start\n"
                   "For an existing backup use: boxbackup reconnect")
    require(state["snapshots"], "Setup was interrupted. Finish it with: boxbackup start")
    return state


def save(state):
    path = ROOT / "state.json"
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as handle:
        handle.write(json.dumps(state, indent=2).encode() + b"\n")
        handle.flush()
        # On a Mac only F_FULLFSYNC waits until the disk has really stored it.
        if hasattr(fcntl, "F_FULLFSYNC"):
            fcntl.fcntl(handle.fileno(), fcntl.F_FULLFSYNC)
        else:
            os.fsync(handle.fileno())
    os.replace(handle.name, path)


def describe_volume(path):
    return plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "info", "-plist", str(path)]))


def inspect_volume(path):
    """Return the UUID of an unlocked, encrypted, external APFS volume."""
    found = ", ".join(sorted(p.name for p in VOLUMES.iterdir())) if VOLUMES.is_dir() else ""
    require(path.is_dir() and not path.is_symlink() and os.path.ismount(path),
            f"No drive named {path.name} is connected and unlocked. Found: {found}")
    info = describe_volume(path)
    require(info.get("MountPoint") == str(path) and info.get("Internal") is False
            and info.get("VolumeUUID"), f"{path.name} is not an external drive.")
    require(info.get("FilesystemType") == "apfs" and info.get("FileVault") is True
            and info.get("Encrypted", True) is True and not info.get("EncryptionInProgress")
            and not info.get("DecryptionInProgress"),
            f"{path.name} is not APFS (Encrypted), or macOS has not finished encrypting it.")
    return info["VolumeUUID"]


def ask_volume(prompt):
    name = input(prompt).strip()
    require(name and name not in (".", "..") and name.isprintable() and not set(name) & set("/\\*?[]"),
            "Type the drive's name exactly as Finder shows it. It can't contain / \\ * ? [ or ].")
    path = VOLUMES / name
    return path, inspect_volume(path)


def filevault_on():
    result = subprocess.run(["/usr/bin/fdesetup", "status"], capture_output=True)
    return b"FileVault is On." in result.stdout


def stay_awake():
    subprocess.Popen(["/usr/bin/caffeinate", "-ims", "-w", str(os.getpid())])


def clear_clipboard():
    subprocess.run(["/usr/bin/pbcopy"], input=b"", check=False)


# The connection -------------------------------------------------------------

def check_tools():
    """Only an administrator may be able to change the programs that see the passwords."""
    for path in (Path(__file__).resolve(), TOOLS.parent, TOOLS, TOOLS / "restic", TOOLS / "rclone"):
        info = path.lstat() if os.path.lexists(path) else None
        require(info and info.st_uid == 0 and not info.st_mode & 0o022 and not path.is_symlink(),
                f"{path} is missing or unprotected. Run install.sh again.")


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
        digest = hashlib.sha256(base64.b64decode(key, validate=True)).digest()
        if "SHA256:" + base64.b64encode(digest).decode().rstrip("=") == pin:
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


def connect(login):
    """Verify the server, then ask for the passwords, then log in."""
    check_tools()
    env = base_environment()
    check_versions(env)
    scan = subprocess.run(["/usr/bin/ssh-keyscan", "-T", "15", "-p", str(PORT), "-t", "ed25519",
                           host_name(login)], env=env, capture_output=True).stdout.decode()
    key = verified_key(scan, PIN)
    print("Server identity verified.")
    access = ask_password("Access" if "-sub" in login else "Main")
    crypt, salt, inner = (ask_password(name) for name in ("Crypt", "Salt", "Restic"))
    clear_clipboard()

    def obscure(value):
        return run([tool("rclone"), "obscure", "-"], env, value.encode() + b"\n").decode().strip()

    # rclone reads these from its environment only. Nothing is written to disk.
    settings = {
        "HETZNER": dict(type="sftp", host=host_name(login), port=str(PORT), user=login,
                        host_keys=key, host_key_algorithms="ssh-ed25519", shell_type="none",
                        disable_hashcheck="true", **{"pass": obscure(access)}),
        "SECRET": dict(type="crypt", remote="hetzner:backup", password=obscure(crypt),
                       password2=obscure(salt), filename_encryption="standard",
                       directory_name_encryption="true", no_data_encryption="false"),
    }
    for remote, options in settings.items():
        for option, value in options.items():
            env[f"RCLONE_CONFIG_{remote}_{option.upper()}"] = value
    box = Box(env, inner)
    try:
        box.top = box.listing("hetzner:")
    except subprocess.CalledProcessError as error:
        raise Stop("Hetzner refused the login. Check the username and the "
                   f"{'Access' if '-sub' in login else 'Main'} password.\n" + last_line(error))
    return box


def last_line(error):
    lines = (error.stderr or b"").decode(errors="replace").strip().splitlines()
    return "Details: " + shown(lines[-1][:300]) if lines else ""


# The backup at Hetzner ------------------------------------------------------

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
        rows = json.loads(self.restic("snapshots", "--json", "--no-lock"))
        result = {row["id"]: row for row in rows}
        require(len(result) == len(rows) and all(re.fullmatch("[0-9a-f]{64}", i) for i in result),
                "Unexpected list of backups.")
        return result

    def backup(self, source, tag):
        """Back up one folder. Returns restic's summary and the items it could not read."""
        args = ["backup", "--json", "--host", "boxbackup", "--tag", tag, "--one-file-system"]
        if tag == "drive":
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
        print("Restoring to", target, flush=True)
        status = self.visible(*args, stop_if_damaged=False)
        found = any(target.iterdir())
        if inside:
            found = os.path.lexists(str(target) + inside)
        require(status == 0, f"The restore did not finish cleanly. Anything restored so far is in\n{target}\n"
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
    return dict(enumerate(sorted(drive, key=moment), 1))


def record(number, row):
    return f"Backup {number}  {moment(row).astimezone():%Y-%m-%d %H:%M}  ID {row['id'][:8]}"


def compare(state, rows, writing):
    """Report backups that vanished from, or were added to, Hetzner since this Mac last looked."""
    known = [item["id"] for item in state["snapshots"]]
    missing = [item for item in state["snapshots"] if item["id"] not in rows]
    if missing:
        print("\nWARNING: these backups were made by this Mac but are gone from Hetzner:")
        for item in missing:
            print(f"  {item['time']}  ID {item['id'][:8]}")
        require(not writing, "Stopped before changing anything. See 'Backups are missing' in RECOVERY.md.")
        print("See 'Backups are missing' in RECOVERY.md. You can still restore from the others.\n")
    extra = [row for row in rows.values() if row["id"] not in known]
    if extra:
        print("\nHetzner holds backups this Mac has no record of:")
        for row in sorted(extra, key=moment):
            print(f"  {moment(row).astimezone():%Y-%m-%d %H:%M}  ID {row['id'][:8]}  {shown(row['paths'][0])}")
        print("Only someone with all four passwords can add one. It is normal after an interrupted\n"
              "backup, or a backup made from another Mac.")
        if writing:
            require(input("Type MINE if you made them, or press Return to stop: ") == "MINE",
                    "Stopped. Nothing was changed. See 'Unknown backups' in RECOVERY.md.")
            state["snapshots"] += [entry(row) for row in sorted(extra, key=moment)]
            save(state)


def entry(row, unread=None):
    return dict(id=row["id"], time=f"{moment(row).astimezone():%Y-%m-%d %H:%M}",
                kind="drive" if "drive" in (row.get("tags") or []) else "test", unread=unread)


def open_box(state):
    box = connect(state["login"])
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
        state = dict(format=1, login=login, source=str(source), uuid=uuid, repository=None,
                     snapshots=[], checked=None)
    print(f"This sets up a new backup of {state['source']} in {state['login']}.")
    require(input("Type NEW to continue: ") == "NEW", "Stopped. Nothing was changed.")
    box = connect(state["login"])
    if box.is_empty():
        save(state)
        print("Creating the encrypted backup.")
        box.restic("init", "--repository-version", "2")
    else:
        require(not fresh, "This sub-account already holds a backup. To use it: boxbackup reconnect\n"
                           "For a new backup, create a new sub-account with an empty directory.")
    state["repository"] = box.identity()
    require(not numbered(box.snapshots()), "This already holds backups of a drive. Use: boxbackup reconnect")
    save(state)
    test(box)
    state["snapshots"] = [entry(row) for row in box.snapshots().values()]
    save(state)
    print("\nSETUP COMPLETE. A test file was encrypted, uploaded, downloaded and decrypted, and it matched.\n"
          "Your drive is not backed up yet. Next: boxbackup backup")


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
    state = needed_state()
    source = Path(state["source"])
    uuid = inspect_volume(source)
    if uuid != state["uuid"]:
        print(f"This is not the drive you backed up before, although it is also named {source.name}.")
        require(input("Type REPLACED if this drive replaces it, or press Return to stop: ") == "REPLACED",
                "Stopped. Nothing was changed.")
    drive = [item for item in state["snapshots"] if item["kind"] == "drive"]
    if drive:
        print(f"Newest backup recorded on this Mac: {drive[-1]['time']}  ID {drive[-1]['id'][:8]}")
    stay_awake()
    box, rows = open_box(state)
    compare(state, rows, writing=True)
    before = list(numbered(rows).values())
    print("Backing up. Keep the drive connected and the lid open.")
    summary, unread = box.backup(source, "drive")
    after = box.snapshots()
    require(summary["snapshot_id"] in after, "The new backup is not listed at Hetzner. Run backup again.")
    new = after[summary["snapshot_id"]]
    state["snapshots"].append(entry(new, len(unread)))
    require(inspect_volume(source) == uuid, "The drive changed during the backup. Run backup again.")
    state["uuid"] = uuid
    save(state)
    compare(state, after, writing=False)
    print("Checking the stored backup and downloading a 1 GB sample.")
    require(box.visible("check", "--no-lock", "--read-data-subset=1G") == 0,
            "The backup at Hetzner failed its check. See 'Damaged backup' in RECOVERY.md.")
    number = max(numbered(after))
    print(f"\nFiles: {summary['total_files_processed']:,} ({summary['files_new']:,} new, "
          f"{summary['files_changed']:,} changed). Size: {size(summary['total_bytes_processed'])}. "
          f"Added: {size(summary['data_added'])}.")
    if before:
        warn_if_unusual(before[-1].get("summary") or {}, summary)
    checked = state.get("checked")
    if not checked or (datetime.date.today() - datetime.date.fromisoformat(checked)).days > 90:
        print("REMINDER: a full check is due. Run: boxbackup check")
    if unread:
        report_unread(unread)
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
    path.write_text("".join(f"{shown(item)}\t{shown(reason)}\n" for item, reason in unread.items()))
    print("\nThese items could not be read from the drive:")
    for item in list(unread)[:20]:
        print(" ", shown(item))
    if len(unread) > 20:
        print(f"  and {len(unread) - 20:,} more. The full list is in {path}")


def show(rows, state=None):
    notes = {item["id"]: item.get("unread") for item in (state or {}).get("snapshots", [])}
    backups = numbered(rows)
    require(backups, "There are no backups of a drive here yet.")
    for number, row in backups.items():
        summary = row.get("summary") or {}
        print(f"{record(number, row)}  {summary.get('total_files_processed', 0):,} files  "
              f"{size(summary.get('total_bytes_processed', 0))}"
              + (f"  INCOMPLETE, {notes[row['id']]:,} unread" if notes.get(row["id"]) else ""))
    return backups


def list_backups():
    state = needed_state()
    box, rows = open_box(state)
    compare(state, rows, writing=False)
    show(rows, state)
    print("Compare the last line with your written record.")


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
        found = sorted(places[place])
        print(f"{shown(place)}   (backup {found[0]}" + (f" to {found[-1]})" if len(found) > 1 else ")"))


def relative(path, row):
    root = row["paths"][0]
    return path[len(root):] if path.startswith(root + "/") else path


def open_any(state):
    """Open the backup with or without this Mac's own records."""
    if state and state["snapshots"]:
        box, rows = open_box(state)
        compare(state, rows, writing=False)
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
    backups = show(rows, state)
    answer = input(f"Backup number, or press Return for {max(backups)}, the newest: ").strip()
    require(not answer or answer.isdecimal() and int(answer) in backups, "There is no backup with that number.")
    row = backups[int(answer) if answer else max(backups)]
    inside = input("Path to restore, like /Trips/Day One.jpg, or press Return for everything: ")
    inside = relative(inside, row).rstrip("/") if inside.strip() else ""
    require(not inside or inside.startswith("/") and ".." not in inside.split("/"),
            "The path must start with / and be exactly as boxbackup find shows it.")
    answer = input("Drive to restore to, or THIS MAC for its own disk: ").strip()
    if answer == "THIS MAC":
        require(filevault_on(), "FileVault is off, so files would be stored unencrypted. Turn it on first.")
        parent = Path.home()
    else:
        require(answer and not set(answer) & set("/\\*?[]") and answer not in (".", ".."),
                "Type the drive's name exactly as Finder shows it.")
        parent = VOLUMES / answer
        uuid = inspect_volume(parent)
        require(not state or uuid != state["uuid"], "That is the drive you back up. Choose a different one.")
    needed = (row.get("summary") or {}).get("total_bytes_processed", 0)
    free = shutil.disk_usage(parent).free
    require(inside or free > needed, f"Not enough space: {size(needed)} needed, {size(free)} free.")
    stay_awake()
    target = box.restore(row, parent, inside)
    print(f"\nRESTORE COMPLETE. Every restored file was compared with the backup.\nYour files are in {target}")


def check():
    state = needed_state()
    stay_awake()
    box, rows = open_box(state)
    compare(state, rows, writing=False)
    # Remember finished parts, so an interrupted check of a large backup can continue.
    path, ids, first = ROOT / "check.json", sorted(rows), 1
    try:
        saved = json.loads(path.read_text())
        if saved["ids"] == ids and saved["parts"] == PARTS and saved["next"] in range(2, PARTS + 1):
            first = saved["next"]
            print(f"Continuing at part {first} of {PARTS}.")
    except (OSError, ValueError, KeyError, TypeError):
        pass  # No usable note, so check everything from the start.
    for part in range(first, PARTS + 1):
        print(f"\nPart {part} of {PARTS}: downloading and checking.", flush=True)
        require(box.visible("check", "--no-lock", f"--read-data-subset={part}/{PARTS}") == 0,
                "This part failed. If the internet connection dropped, run the check again. Otherwise see\n"
                "'Damaged backup' in RECOVERY.md.")
        path.write_text(json.dumps(dict(ids=ids, parts=PARTS, next=part + 1)))
    require(not {item["id"] for item in state["snapshots"]} - set(rows),
            "What is stored is intact, but backups are missing. See 'Backups are missing' in RECOVERY.md.")
    state["checked"] = datetime.date.today().isoformat()
    save(state)
    path.unlink()
    print("\nFULL CHECK COMPLETE. Everything stored at Hetzner was downloaded and is intact.")


def reconnect():
    require(load() is None, "This Mac already has a backup set up. Use: boxbackup backup")
    login = ask_login()
    source, uuid = ask_volume("Name of the drive to back up from now on: ")
    box = connect(login)
    repository, rows = box.identity(), box.snapshots()
    show(rows)
    print("Compare the last line with your written record.")
    require(input("Type MATCHES if it is the same, or press Return to stop: ") == "MATCHES",
            "Stopped. Nothing was changed. See 'Backups are missing' in RECOVERY.md.")
    save(dict(format=1, login=login, source=str(source), uuid=uuid, repository=repository,
              snapshots=[entry(row) for row in sorted(rows.values(), key=moment)], checked=None))
    print("\nRECONNECTED. Next: boxbackup backup")


def rescue():
    print("This restores from one of Hetzner's own read-only snapshots, in case the backup itself was\n"
          "deleted or damaged. It uses the Main password and changes nothing at Hetzner.")
    login = ask_login(main=True)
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
        print(f"{number:3}  {name}")
    answer = input("Number of a Hetzner snapshot from before the problem: ").strip()
    require(answer.isdecimal() and 0 < int(answer) <= len(names), "There is no snapshot with that number.")
    place = f"{BOX_SNAPSHOTS}/{names[int(answer) - 1]}/{folder.strip('/')}/backup"
    box.env["RCLONE_CONFIG_SECRET_REMOTE"] = "hetzner:" + place
    box.identity()
    choose_and_restore(box, box.snapshots(), load())


COMMANDS = {
    "passwords": (show_passwords, "make the six passwords (once, before setup)"),
    "start": (start, "set up a new backup and test it (once)"),
    "backup": (backup, "back up the drive"),
    "list": (list_backups, "list the backups stored at Hetzner"),
    "find": (find, "find a file or folder in the backups"),
    "restore": (restore, "restore files, on this or any other Mac"),
    "check": (check, "download and check everything stored at Hetzner"),
    "reconnect": (reconnect, "continue an existing backup on a new Mac"),
    "rescue": (rescue, "restore from Hetzner's own snapshots after deletion or damage"),
}


def require_mac():
    require(sys.platform == "darwin" and sys.stdin.isatty(), "Run this in Terminal on your Mac.")
    require(os.getuid() != 0, "Run this without sudo.")


def main():
    parser = argparse.ArgumentParser(
        prog="boxbackup", description="Encrypted backups of an external drive to a Hetzner Storage Box.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="commands:\n" + "\n".join(f"  {name:<11}{text}" for name, (_, text) in COMMANDS.items()))
    parser.add_argument("command", choices=COMMANDS, metavar="command")
    command = parser.parse_args().command
    try:
        require_mac()
        warnings.simplefilter("error", getpass.GetPassWarning)
        os.umask(0o077)
        ROOT.mkdir(mode=0o700, exist_ok=True)
        private(ROOT, directory=True)
        with (ROOT / "lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Stop("boxbackup is already running in another window.")
            COMMANDS[command][0]()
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


if __name__ == "__main__":
    main()
