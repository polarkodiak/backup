"""Maintainer only. Make one release using fresh keys in a private temporary directory.

Run on a trusted signing machine, in a reviewed working tree with OpenSSL 3.5+.
Distribute the printed verifier hash independently. No private key is retained for updates.
"""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if sys.argv[1:] != ["--new-trust-anchor"]:
    sys.exit("Explicit --new-trust-anchor required. Read SECURITY.md first.")
os.umask(0o077)
os.chdir(Path(__file__).resolve().parents[1])
verifier = Path("verify.sh")
script = verifier.read_text()
keys = {"ml": "ML-DSA-87", "slh": "SLH-DSA-SHA2-256s"}
with tempfile.TemporaryDirectory() as folder:
    for name, alg in keys.items():
        private = str(Path(folder) / name)
        public = Path(alg.lower() + ".pem")
        subprocess.run(["openssl", "genpkey", "-algorithm", alg, "-out", private], check=True)
        subprocess.run(["openssl", "pkey", "-in", private, "-pubout", "-out", public], check=True)
        pin = hashlib.sha512(public.read_bytes()).hexdigest()
        script, count = re.subn("^" + name + "=.*$", name + "=" + pin, script, flags=re.M)
        assert count == 1
    verifier.write_text(script)
    subprocess.run([sys.executable, "-I", "test/docs.py", "--write"], check=True)
    for name in keys:
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(Path(folder) / name),
                        "-in", "SHA512SUMS", "-out", "SHA512SUMS." + name], check=True)
subprocess.run(["/bin/sh", "./verify.sh"], check=True)
print("Independent SHA-512 of verify.sh:", hashlib.sha512(verifier.read_bytes()).hexdigest())
