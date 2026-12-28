"""Run rrbackup against the local test server. Everything else is the real program."""
import datetime
import json
import os
from pathlib import Path
from types import SimpleNamespace
import zlib

from fixture import MAC, TOOLS, b

config = json.loads(os.environ["RRBACKUP_TEST"])


real_connect = b.connect


def connect(provider, login, **options):
    provider.port, provider.pin = config["servers"][login]
    provider.host = lambda login: "127.0.0.1"
    return real_connect(provider, login, **options)


b.connect = connect
b.TOOLS = TOOLS
b.PARTS = config.get("parts", 3)
if MAC and config.get("separate"):
    # All drives of these tests are on one disk image. test/mac.py looks at the real devices.
    b.physical_drives = lambda volume: {str(volume)}
if config.get("hidden_keys"):
    # The test server shows a folder without read permission as empty. A real OpenSSH server refuses to list it.
    b.Box.login_keys = lambda box, folder="", listed=False: None
if config.get("clock"):
    # Only rrbackup sees the wrong date. restic keeps using the real one, unless it is told otherwise.
    class Clock(datetime.datetime):
        @classmethod
        def now(cls, zone=None):
            return datetime.datetime.now(zone) + datetime.timedelta(days=config["clock"])
    b.datetime = SimpleNamespace(datetime=Clock, timedelta=datetime.timedelta, timezone=datetime.timezone, date=datetime.date)
if config.get("filevault") is not None:
    b.filevault_on = lambda: config["filevault"]
if not MAC:
    b.VOLUMES = Path(config["volumes"])
    b.check_tools = b.stay_awake = b.clear_clipboard = b.require_mac = lambda: None
    os.path.ismount = lambda path: Path(path).parent == b.VOLUMES and os.path.isdir(path)
    b.case_sensitive = lambda path: path.name.startswith("Case ")

    def device(name):
        """Every drive is a device of its own, unless the test puts all of them on one."""
        return "disk1" if config.get("together") else f"disk{zlib.crc32(name.encode())}"

    def describe_volume(path):
        if isinstance(path, str):
            return dict(ParentWholeDisk=path.partition("s2")[0], VirtualOrPhysical="Physical", BusProtocol="USB")
        return dict(MountPoint=str(path), Internal=False, FilesystemType="apfs", FileVault=True,
                    DeviceIdentifier="volume of " + path.name, VolumeUUID=(path.parent / ("." + path.name)).read_text())
    b.apfs_containers = lambda: [
        dict(Volumes=[dict(DeviceIdentifier="volume of " + p.name)], PhysicalStores=[dict(DeviceIdentifier=device(p.name) + "s2")])
        for p in b.VOLUMES.iterdir() if p.is_dir()]
    b.describe_volume = describe_volume
b.main()
