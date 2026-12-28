"""Check the guides against the program. With --write, first update the program's SHA-256 in install.sh."""
import hashlib
from pathlib import Path
import re
import shlex
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import b

ROOT = Path(__file__).resolve().parents[1]
# The two guides must say the same, except in these sections. A correction to one is easily forgotten in the other.
DIFFERENT = {
    "README.md": {"How your files are protected", "Step 3. Make the passwords", "Step 5. Set up the online storage",
                  "Step 6. Connect and test", "Step 7. Make the first backup", "Step 8. Prove that you can restore",
                  "Step 9. Keep it working", "Renew the offline copy"},
    "RECOVERY.md": {"If the online backup is gone", "Lock someone out", "Start a new backup",
                    "The online storage is getting full", "No answer", "Login refused", "Other files are in the way",
                    "Server identity", "SSH keys", "Restore without rrbackup"},
}


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def check_program_sum():
    path = ROOT / "install.sh"
    text, count = re.subn(r"(?m)^SUM_RRBACKUP=\S+$", "SUM_RRBACKUP=" + digest("backup.py"), path.read_text())
    assert count == 1, "install.sh must hold the SHA-256 of backup.py once"
    if "--write" in sys.argv:
        path.write_text(text)
    assert path.read_text() == text, "The SHA-256 in install.sh is out of date. Run: python3 test/docs.py --write"


def headings(text):
    return [h.strip() for h in re.findall(r"^#+ (.*)$", text, re.M)]


def anchor(heading):
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def blocks(text):
    found = re.findall(r"^( *)```(\w+)\n(.*?)^\1```$", text, re.M | re.S)
    return [(language, re.sub(f"^{space}", "", body, flags=re.M)) for space, language, body in found]


def sections(text):
    """The text under each heading, and the headings in order. Lines in command blocks aren't headings."""
    result, title, inside = {}, "", False
    for line in text.splitlines():
        inside ^= line.strip().startswith("```")
        if not inside and re.match("#+ ", line):
            title = line.lstrip("# ")
            assert title not in result, f"There are two sections {title}"
        result.setdefault(title, []).append(line)
    return result


def compare_guides():
    for name, different in DIFFERENT.items():
        one, two = (sections((ROOT / folder / name).read_text()) for folder in b.PROVIDERS)
        # The first section is the introduction, which names the provider.
        assert list(one)[1:] == list(two)[1:], f"The sections of the two {name} differ: {set(one) ^ set(two)}"
        for title in list(one)[1:]:
            same = one[title] == two[title]
            assert same != (title in different), f"{name}, {title}: " + (
                "is the same in both, so remove it from DIFFERENT" if same else "says something else in the two guides")


def check_page(name, text, pages):
    folder = (ROOT / name).parent
    assert "@" not in re.sub(r"[\w.]+@[\w.]+", "", text), f"{name} has an unfilled placeholder"
    for url in re.findall(r"\]\(([^)]+)\)", text):
        if "://" in url:
            assert url.startswith("https://"), url
            continue
        path, _, part = url.partition("#")
        target = (folder / path).resolve() if path else ROOT / name
        assert target.exists(), f"{name}: missing {url}"
        assert not part or part in map(anchor, headings(pages[str(target.relative_to(ROOT))])), f"{name}: missing {url}"
    assert text.count("```") == 2 * len(blocks(text)), f"{name}: badly formed command block"
    for language, body in blocks(text):
        assert language in ("sh", "zsh"), language
        subprocess.run(["zsh", "-fn"], input=body.encode(), check=True)
    for command in re.findall(r"rrbackup ([a-z]+)", "\n".join(re.findall(r"`[^`\n]+`", text))
                              + "\n".join(body for _, body in blocks(text))):
        assert command in b.COMMANDS, f"{name}: there is no command rrbackup {command}"


def check_provider(folder, provider, pages):
    guide, recovery = pages[f"{folder}/README.md"], pages[f"{folder}/RECOVERY.md"]
    assert recovery.count(provider.pin) == 2, f"The recovery page for {provider.name} must show the server identity twice"
    for other in b.PROVIDERS.values():
        assert other is provider or other.pin not in recovery, "The recovery page shows the wrong server identity"
        # Only the link to the other guide may name the other provider.
        assert other is provider or other.name not in recovery + re.sub(r"For \w+, use \[the other guide.*", "", guide)
    manual, = [body for _, body in blocks(recovery) if "ssh-keyscan" in body]
    assert re.search(rf"PORT={provider.port} PLACE={provider.folder}backup$", manual, re.M), "Wrong port or place"
    assert f'SERVER="{provider.host("$LOGIN")}"' in manual.replace("SERVER=ftp", 'SERVER="ftp').replace(".com PORT", '.com" PORT')
    code = (ROOT / "backup.py").read_text()
    for title in re.findall(r"'([A-Z][\w ]+)' in\s+\"?\s*\"?RECOVERY", code):
        assert title in headings(recovery), f"{folder}/RECOVERY.md has no section {title}"
    joined = re.sub(r'"\s*\n\s*f?"', "", code)
    joined = joined.replace("\\n", " ")
    outside = ("command not found", "invalid active", "Operation not permitted", "disk quota exceeded",
               "API rate limit exceeded")
    for row in re.findall(r"^\| (`.*?) \|", recovery, re.M):
        for message in re.findall(r"`([^`]+)`", row):
            parts = [part.strip() for part in message.split("…") if part.strip()]
            assert message.startswith(outside) or all(part in joined for part in parts), f"No message says {message}"
    for name in b.SKIPPED:
        assert f"`{name}`" in guide, f"{folder}/README.md does not mention {name}"


def check_installer_step(pages):
    """The guide's check accepts only the right value. The guides show none, because it must not come from GitHub."""
    good = digest("install.sh")
    wrong = good[:-1] + ("0" if good[-1] != "0" else "1")
    groups = " ".join(good[i:i + 4] for i in range(0, 64, 4))
    values = ((good, True), (f"  {good} ", True), (good.upper(), True), (groups, True), (groups.upper(), True),
              (wrong, False), (good[:-1], False), (good + "0", False), (groups[:-5], False), ("", False), ("*", False))
    for folder in b.PROVIDERS:
        for name in ("README.md", "RECOVERY.md"):
            assert not re.search(r"[0-9a-fA-F]{64}", pages[f"{folder}/{name}"]), f"{folder}/{name} shows a SHA-256"
        commands = [body for _, body in blocks(pages[f"{folder}/README.md"]) if "SHA-256 of the installer" in body]
        # Before the installation in step 2, and for the copy and the paper in step 8.
        assert len(commands) == 2 and len(set(commands)) == 1, commands
        for value, fine in values:
            done = subprocess.run(["zsh", "-f"], input=f"cd {shlex.quote(str(ROOT))}\n{commands[0]}{value}\n".encode(),
                                  capture_output=True)
            assert (done.stdout == b"install.sh: OK\n" and not done.returncode) == fine, (folder, value, done)


def main():
    check_program_sum()
    pages = {str(path.relative_to(ROOT)): path.read_text() for path in sorted(ROOT.rglob("*.md"))}
    assert len(pages) == 6, sorted(pages)
    for name, text in pages.items():
        check_page(name, text, pages)
    for folder, provider in b.PROVIDERS.items():
        check_provider(folder, provider, pages)
    compare_guides()
    check_installer_step(pages)
    print("PASS documentation: links, commands, messages, SHA-256 values, server identities and both guides")


if __name__ == "__main__":
    main()
