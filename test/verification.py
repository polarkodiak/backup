"""Ensure either bad signature, key substitution, manifest change or payload change stops verification."""
import shutil
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as work:
    def verify():
        return subprocess.run(["/bin/sh", "./verify.sh"], cwd=work, capture_output=True).returncode
    for name in ("SHA512SUMS", "SHA512SUMS.ml", "SHA512SUMS.slh", "ml-dsa-87.pem", "slh-dsa-sha2-256s.pem",
                 *(row.split()[1] for row in (root / "SHA512SUMS").read_text().splitlines())):
        shutil.copyfile(root / name, Path(work) / name)
    assert verify() == 0
    for name in ("SHA512SUMS", "SHA512SUMS.ml", "SHA512SUMS.slh", "ml-dsa-87.pem", "slh-dsa-sha2-256s.pem",
                 "backup.py", "emergency.py", "install.sh", "README.md"):
        file = Path(work) / name
        data = file.read_bytes()
        file.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        assert verify() != 0, name
        file.write_bytes(data)
    print("PASS mandatory dual verification and tamper rejection")
