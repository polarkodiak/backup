"""Use disposable drives. Only test code simulates physical disk boundaries."""
import json
import os
from pathlib import Path

from fixture import MAC, TOOLS, b

config = json.loads(os.environ["BOXBACKUP_TEST"])


b.VAULT_NAME = config["vault"]
b.physical_disks = lambda path: {path.name}
b.TOOLS = TOOLS
b.PARTS = config.get("parts", 3)
if config.get("filevault") is not None:
    b.filevault_on = lambda: config["filevault"]
if not MAC:
    b.PINS = {n: b.digest((TOOLS / n).read_bytes()) for n in b.PINS}
    b.VOLUMES = Path(config["volumes"])
    b.check_tools = b.stay_awake = b.clear_clipboard = b.require_mac = lambda: None
    os.path.ismount = lambda path: Path(path).parent == b.VOLUMES and os.path.isdir(path)
    b.case_sensitive = lambda path: path.name.startswith("Case ")

    def describe_volume(path):
        return dict(MountPoint=str(path), Internal=False, FilesystemType="apfs", FileVault=True,
                    VolumeUUID=(path.parent / ("." + path.name)).read_text())
    b.describe_volume = describe_volume
b.main()
