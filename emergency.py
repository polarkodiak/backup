#!/usr/bin/python3 -I
"""Independent, read-only recovery from the signed offline kit. No installed helper required."""
import bz2
import getpass
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
import zipfile

VAULT_NAME = "Vault"
VOLUMES = Path("/Volumes")
FILES = {
    "restic.bz2": "0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7",
    "rclone.zip": "f8a11796fca19cf93e8f2ea9975c63ce976b48975af3f3ccf734441479eac292",
    "restic": "9263cc41641f056b32a09ac133974bed8359d3310d2f42f9e9e46b19760d80bf",
    "rclone": "51a57a38e5f45fab1ab3e0b90f97674b3d66180719bc89018ace9b99d78761f5",
}


def require(ok, why):
    if not ok:
        raise SystemExit("STOP: " + why)


def hexid(text):
    return isinstance(text, str) and re.fullmatch("[0-9a-f]{64}", text)


def verified(path):
    require(hashlib.sha256(path.read_bytes()).hexdigest() == FILES[path.name], "Unexpected " + path.name)


def unpack(work):
    for name in ("restic.bz2", "rclone.zip"):
        shutil.copyfile(Path(__file__).resolve().parent / "offline" / name, work / name)
        verified(work / name)
    (work / "restic").write_bytes(bz2.decompress((work / "restic.bz2").read_bytes()))
    with zipfile.ZipFile(work / "rclone.zip") as archive:
        (work / "rclone").write_bytes(archive.read("rclone-v1.76.1-osx-arm64/rclone"))
    for name in ("restic", "rclone"):
        verified(work / name)
        (work / name).chmod(0o700)


def volume(path):
    require(path.is_dir() and not path.is_symlink() and os.path.ismount(path), "Expected a mounted drive.")
    info = plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "info", "-plist", str(path)]))
    require(info["MountPoint"] == str(path) and info["Internal"] is False and info["FilesystemType"] == "apfs"
            and info["FileVault"] is True and info.get("Encrypted", True) is True and info["VolumeUUID"]
            and not info.get("EncryptionInProgress") and not info.get("DecryptionInProgress"),
            "Choose a fully encrypted external APFS drive.")
    return info["VolumeUUID"], os.pathconf(path, 11) == 1


def disks(path):
    def info(device):
        return plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "info", "-plist", str(device)]))
    device = info(path)["DeviceIdentifier"]
    tree = plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "apfs", "list", "-plist"]))
    containers = [c for c in tree["Containers"] if any(v["DeviceIdentifier"] == device for v in c["Volumes"])]
    require(len(containers) == 1, "Unknown APFS container.")
    found = {info(p["DeviceIdentifier"])["ParentWholeDisk"] for p in containers[0]["PhysicalStores"]}
    require(found and all(info(d)["VirtualOrPhysical"] == "Physical" for d in found), "Use physical drives.")
    return found


def recover(tools):
    env = dict(PATH="/usr/bin:/bin", HOME=str(Path.home()), RCLONE_CONFIG="/dev/null")
    rclone, restic = str(tools / "rclone"), str(tools / "restic")
    name = input("Absolute inventory file path, or SALVAGE without history verification: ").strip()
    records = None
    if name == "SALVAGE":
        print("WARNING: history unverified. Disconnect the source. Use an empty case-sensitive encrypted drive.")
    else:
        path = Path(name)
        require(path.is_absolute() and path.is_file() and not path.is_symlink(), "Check the inventory path.")
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == input("Independent inventory SHA-256: ").strip().lower(),
                "Inventory does not match.")
        records = json.loads(raw)
        require(records["format"] == 2 and hexid(records["repository"]), "Use a current inventory or SALVAGE.")
        require("login" not in records and hexid(records.get("vault")), "SSH disabled. Use a Vault inventory.")
    vault = VOLUMES / VAULT_NAME
    vault_uuid, sensitive = volume(vault)
    require(sensitive and (not records or hashlib.sha256(vault_uuid.encode()).hexdigest() == records["vault"]),
            "Wrong Vault drive.")
    storage = vault / "BoxBackup" / "backup"
    for item in (storage.parent, storage):
        require(item.is_dir() and not item.is_symlink() and item.stat().st_dev == vault.stat().st_dev,
                "Unexpected Vault directory.")
    devices = disks(vault)
    print("Type all passwords exactly as written, including capitals and hyphens.")

    def ask(label):
        text = getpass.getpass(label + " password: ")
        require(text and text.isprintable(), "Invalid password.")
        return text.encode() + b"\n"

    def obscure(label):
        return subprocess.check_output([rclone, "obscure", "-"], input=ask(label), env=env).decode().strip()

    try:
        env.update(RCLONE_CONFIG_SECRET_TYPE="crypt", RCLONE_CONFIG_SECRET_REMOTE=str(storage),
                   RCLONE_CONFIG_SECRET_FILENAME_ENCRYPTION="standard", RCLONE_CONFIG_SECRET_DIRECTORY_NAME_ENCRYPTION="true",
                   RCLONE_CONFIG_SECRET_NO_DATA_ENCRYPTION="false", RCLONE_CONFIG_SECRET_PASSWORD=obscure("Crypt"),
                   RCLONE_CONFIG_SECRET_PASSWORD2=obscure("Salt"))
        password = ask("Restic")
    finally:
        if sys.platform == "darwin" and subprocess.run(["/usr/bin/pbcopy"], input=b"").returncode:
            print("Clear your clipboard manually.")

    def run(*args):
        cmd = [restic, "-r", "rclone:secret:restic", "--no-lock", "--no-cache", "--password-file", "/dev/stdin",
               "-o", "rclone.program=" + rclone, "-o", "rclone.args=serve restic --stdio --append-only"]
        require(volume(vault)[0] == vault_uuid, "Vault changed.")
        result = subprocess.check_output(cmd + list(args), env=env, input=password, stderr=subprocess.PIPE)
        require(volume(vault)[0] == vault_uuid, "Vault changed.")
        return result

    repo = json.loads(run("cat", "config"))["id"]
    require(hexid(repo) and (not records or records["repository"] == repo), "Different repository.")
    rows = json.loads(run("snapshots", "--json"))
    indexed = {row["id"]: row for row in rows}
    require(len(rows) == len(indexed) and all(map(hexid, indexed)), "Invalid history.")
    allowed = set()
    if records:
        expected = set()
        for item in records["snapshots"]:
            sid, note = item["id"], item["status_id"]
            expected.add(sid)
            if note:
                expected.add(note)
                require(note in indexed and sorted(indexed[note]["tags"]) ==
                        ["of-" + sid, "status", "unread-" + str(item["unread"])], "Changed completion record.")
                if item["unread"] == 0 and item["kind"] == "drive":
                    allowed.add(sid)
        require(expected == set(indexed), "Different snapshot history.")
    print("Repository", repo)
    candidates = {}
    for sid, row in indexed.items():
        if "drive" in (row.get("tags") or []) and (not records or sid in allowed):
            candidates[sid] = row
            print(sid, ascii(row["time"]), ascii(row["paths"]))
    require(candidates, "No eligible backups. Use SALVAGE only for intentional partial recovery.")
    sid = input("Full 64-character backup ID: ").strip()
    require(sid in candidates, "Choose an exact listed ID.")
    row = candidates[sid]
    require(len(row["paths"]) == 1 and Path(row["paths"][0]).parent == VOLUMES
            and Path(row["paths"][0]).name != ".." and row["hostname"] == "boxbackup"
            and (not records or row["paths"] == [records["source"]]), "Unexpected source path.")
    name = input("Empty encrypted destination drive name: ").strip()
    require(name.isprintable() and name not in ("", ".", "..") and "/" not in name, "Invalid drive name.")
    parent = VOLUMES / name
    uuid, sensitive = volume(parent)
    require(devices.isdisjoint(disks(parent)), "Choose a different disk from Vault.")
    require(not records or uuid != records["uuid"], "Use a different drive.")
    require(sensitive or (records and "case-sensitive" not in row["tags"]), "Use case-sensitive APFS (Encrypted).")
    require(input("Type RESTORE to recover to " + ascii(name) + ": ") == "RESTORE", "Cancelled.")
    require(volume(parent)[0] == uuid, "Destination changed.")
    target = Path(tempfile.mkdtemp(prefix="Restored-", dir=parent))
    require(volume(parent)[0] == uuid and target.stat().st_dev == parent.stat().st_dev, "Destination changed.")
    print("Restoring to", ascii(str(target)), flush=True)
    run("restore", sid + ":" + row["paths"][0], "--verify", "--overwrite", "never", "--target", str(target),
        "--exclude-xattr", "com.apple.macl", "--exclude-xattr", "com.apple.provenance")
    require(volume(parent)[0] == uuid and any(target.iterdir()), "Check the drive. Restore not confirmed.")
    print("Verified restore finished." if records else "SALVAGE finished. Files may be missing. History unverified.")
    print("Check the files independently. Keep all older copies.")


if __name__ == "__main__":
    require(sys.platform == "darwin" and os.getuid() and sys.stdin.isatty() and sys.stdout.isatty(),
            "Run without sudo in Terminal on your Mac.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            unpack(Path(tmp))
            recover(Path(tmp))
    except (OSError, ValueError, subprocess.CalledProcessError, EOFError, KeyboardInterrupt, KeyError, TypeError):
        sys.exit("STOP: recovery failed or was interrupted. Keep any partial files and all previous copies.")
