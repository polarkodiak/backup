"""Check the guide against the program. With --write, first update the SHA-256 values."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import b

ROOT = Path(__file__).resolve().parents[1]


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def set_value(name, pattern):
    path, value = ROOT / name, digest("backup.py" if name == "install.sh" else "install.sh")
    text, count = re.subn(pattern, lambda m: m[1] + value + m[2], path.read_text())
    assert count == 1, f"{name} must hold its SHA-256 once"
    if "--write" in sys.argv:
        path.write_text(text)
    assert path.read_text() == text, f"The SHA-256 in {name} is out of date. Run: python3 test/docs.py --write"


def headings(text):
    return [h.strip() for h in re.findall(r"^#+ (.*)$", text, re.M)]


def anchor(heading):
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def blocks(text):
    found = re.findall(r"^( *)```(\w+)\n(.*?)^\1```$", text, re.M | re.S)
    return [(language, re.sub(f"^{space}", "", body, flags=re.M)) for space, language, body in found]


def main():
    set_value("install.sh", r"(?m)(^SUM_BOXBACKUP=)\S+()$")
    set_value("README.md", r'(echo ")\S+(  install\.sh")')
    manifest = ROOT / "SHA512SUMS"
    names = ["README.md", "RECOVERY.md", "SECURITY.md", "backup.py", "emergency.py", "install.sh", "verify.sh"]
    checks = "".join(f"{hashlib.sha512((ROOT / name).read_bytes()).hexdigest()}  {name}\n" for name in names)
    if "--write" in sys.argv:
        manifest.write_text(checks)
    else:
        assert manifest.read_text() == checks
        subprocess.run(["/bin/sh", "./verify.sh"], cwd=ROOT, check=True)
    for name in ("backup.py", "emergency.py", "install.sh"):
        for forbidden in ("ssh-keyscan", "ssh-ed25519", "sftp", "your-storagebox", "selfupdate", "self-update", "curl "):
            assert forbidden not in (ROOT / name).read_text().lower(), (name, forbidden)
    for tool, pin in b.PINS.items():
        assert f"SUM_{tool.upper()}={pin}" in (ROOT / "install.sh").read_text()
        assert pin in (ROOT / "emergency.py").read_text()
    pages = {path.name: path.read_text() for path in ROOT.glob("*.md")}
    for name, text in pages.items():
        assert "@" not in re.sub(r"[\w.]+@[\w.]+", "", text), f"{name} has an unfilled placeholder"
        for url in re.findall(r"\]\(([^)]+)\)", text):
            if "://" in url:
                assert url.startswith("https://"), url
                continue
            path, _, part = url.partition("#")
            assert not path or (ROOT / path).is_file(), f"{name}: missing {url}"
            assert not part or part in map(anchor, headings(pages[path or name])), f"{name}: missing {url}"
        assert text.count("```") == 2 * len(blocks(text)), f"{name}: badly formed command block"
        for language, body in blocks(text):
            assert language in ("sh", "zsh"), language
            subprocess.run(["zsh", "-fn"], input=body.encode(), check=True)
        for command in re.findall(r"boxbackup ([a-z]+)", "\n".join(re.findall(r"`[^`\n]+`", text))
                                  + "\n".join(body for _, body in blocks(text))):
            assert command in b.COMMANDS, f"{name}: there is no command boxbackup {command}"
    code, recovery = (ROOT / "backup.py").read_text(), pages["RECOVERY.md"]
    for value in ("ML-KEM-512", "ML-KEM-768", "ML-KEM-1024", "ML-DSA-87", "SLH-DSA-SHA2-256s"):
        assert value in pages["SECURITY.md"], value
    for title in re.findall(r"'([A-Z][\w ]+)' in\s+\"?\s*\"?RECOVERY", code):
        assert title in headings(recovery), f"RECOVERY.md has no section {title}"
    joined = re.sub(r'"\s*\n\s*f?"', "", code)
    joined = joined.replace("\\n", " ")
    outside = ("command not found", "invalid active", "Operation not permitted", "disk quota exceeded",
               "API rate limit exceeded")
    for row in re.findall(r"^\| (`.*?) \|", recovery, re.M):
        for message in re.findall(r"`([^`]+)`", row):
            parts = [part.strip() for part in message.split("…") if part.strip()]
            assert message.startswith(outside) or all(part in joined for part in parts), f"No message says {message}"
    for name in b.SKIPPED:
        assert f"`{name}`" in pages["README.md"], f"README.md does not mention {name}"
    print("PASS documentation: links, commands, messages, hashes and strict offline policy")


if __name__ == "__main__":
    main()
