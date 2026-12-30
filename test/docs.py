"""Check the guides against the program. With --write, first update the SHA-256 values in install.sh."""
import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import b

ROOT = Path(__file__).resolve().parents[1]
# The two guides must say the same, except in these sections. A correction to one is easily forgotten in the other.
DIFFERENT = {
    "README.md": {"How your files are protected", "Step 3. Make the passwords", "Step 5. Set up the online storage",
                  "Step 6. Connect and test", "Step 7. Make the first backup", "Step 8. Prove that you can restore",
                  "Step 9. Keep it working", "Renew the offline copy"},
    "RECOVERY.md": {"Replace the drive", "Damaged backup", "If the online backup is gone", "Lock someone out", "Start a new backup",
                    "The online storage is getting full", "No answer", "Login refused", "Other files are in the way",
                    "Server identity", "SSH keys", "Restore without rrbackup", "Get a safe login", "Make a new password without rrbackup"},
    "BY-HAND.md": {"Step 2. Make the passwords and prepare the drives", "Step 3. Open your backup", "Step 9. Finish, and keep it working", "In place of a command"},
}


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def own_files():
    """Every file of this repository, apart from the installer, which holds the list of the others."""
    names = {str(path.relative_to(ROOT)) for path in ROOT.rglob("*") if path.is_file() or path.is_symlink()}
    return {name for name in names if not name.startswith((".git/", "offline/", "tools/")) and "__pycache__" not in name
            and Path(name).name not in (".DS_Store", "install.sh")}


def check_sums():
    """install.sh holds the SHA-256 of every other file, so that checking it checks them all."""
    path, files = ROOT / "install.sh", own_files()
    if (ROOT / ".git").exists():
        known = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], check=True,
                               capture_output=True, text=True).stdout.split("\0")
        assert files | {"install.sh"} == set(filter(None, known)), "This folder holds files that aren't part of the repository"
    assert not any(re.search(r"\s", name) for name in files), "install.sh can't list a name with a space"
    text = path.read_text()
    listed = "".join(f"{digest(name)} {name}\n" for name in sorted(files))
    new, count = re.subn(r'(?m)^FILES="\n[^"]*"$', f'FILES="\n{listed}"', text)
    assert count == 1, "install.sh must hold one list of files"
    if "--write" in sys.argv:
        path.write_text(new)
    assert path.read_text() == new, "The list of files in install.sh is out of date. Run: python3 test/docs.py --write"


def spellings(value):
    """Ways to enter a SHA-256 from paper, and whether each one must be accepted."""
    wrong = value[:-1] + ("0" if value[-1] != "0" else "1")
    groups = " ".join(value[i:i + 4] for i in range(0, 64, 4))
    return ((value, True), (f"  {value} ", True), (value.upper(), True), (groups, True), (groups.upper(), True),
            (wrong, False), (value[:-1], False), (value + "0", False), (groups[:-5], False), ("", False), ("*", False))


def check_folder(pages):
    """A copy of this folder with anything missing, changed or replaced is noticed before it is needed."""
    with tempfile.TemporaryDirectory() as place:
        kit = Path(place) / "kit"
        text = (ROOT / "install.sh").read_text()
        needed = sorted(own_files())
        for name in needed + ["install.sh"]:
            (kit / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, kit / name)
        # The real archives are large. test/mac.py checks the folder with them.
        (kit / "offline").mkdir()
        for name, file in (("RESTIC", "restic.bz2"), ("RCLONE", "rclone.zip")):
            (kit / "offline" / file).write_text(name)
            text = re.sub(rf"(?m)^SUM_{name}_DOWNLOAD=.*$", f"SUM_{name}_DOWNLOAD={hashlib.sha256(name.encode()).hexdigest()}", text)
            needed.append("offline/" + file)
        (kit / "install.sh").write_text(text)

        def check(*options, folder=kit):
            return subprocess.run(["sh", str(folder / "install.sh"), *options], capture_output=True, text=True)
        assert check("--check").stdout.startswith("FOLDER COMPLETE. ") and not check("--check").returncode, check("--check")
        for wrong in (("--chek",), ("--check", "x"), ("",), ("--replace",)):
            assert "Unknown option" in check(*wrong).stderr and check(*wrong).returncode == 1, wrong
        def try_file(name):
            """Each file gets a copy of the folder for itself, so that several can be tried at the same time."""
            place = Path(tempfile.mkdtemp(dir=kit.parent))
            own = place / "kit"
            shutil.copytree(kit, own)
            path, aside = own / name, place / "aside"
            path.rename(aside)
            changes = {"missing": lambda: None, "changed": lambda: path.write_bytes(aside.read_bytes() + b"x"),
                       "empty": path.touch, "link": lambda: path.symlink_to(aside)}
            for change, act in changes.items():
                act()
                said = "Unexpected link at" if change == "link" else f"STOP: {name} is missing or not the expected file"
                # Every way to run it looks at the folder first. Only --check needs the downloads.
                for options in (("--check",),) + (((), ("--save-downloads",)) if change == "changed" and "offline" not in name else ()):
                    done = check(*options, folder=own)
                    assert done.returncode == 1 and said in done.stderr and "FOLDER COMPLETE" not in done.stdout, (name, change, options, done)
                path.unlink(missing_ok=True)
            return name
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            assert list(pool.map(try_file, needed)) == needed
        # Nothing else may be in it, wherever it is and whatever it is called. Only Finder's own files don't matter.
        for name in ("extra.txt", "hetzner/notes.md", "test/json.py", ".github/x", "offline/restic", "offline-unfinished.abc/restic.bz2", "new/",
                     "backup.py ", "Backup.py.txt", "README", "test/__pycache__/x.pyc", ".git/config", "a\nbackup.py", "sp ace", "*", "hetzner/.DS_Store/"):
            path = kit / name
            (path if name.endswith("/") else path.parent).mkdir(parents=True, exist_ok=True)
            if not name.endswith("/"):
                path.write_text("x")
            for options in (("--check",), (), ("--save-downloads",)):
                done = check(*options)
                assert done.returncode == 1 and "doesn't belong in this folder" in done.stderr and not done.stdout, (name, options, done)
            path.rmdir() if name.endswith("/") else path.unlink()
            while path.parent != kit and not any(path.parent.iterdir()):
                path = path.parent
                path.rmdir()
        for name in (".DS_Store", "hetzner/.DS_Store", "offline/.DS_Store"):
            (kit / name).write_text("x")
        assert not check("--check").returncode, check("--check")
        # What can't be looked at can't be called complete, whether it is a new folder or one that belongs here.
        for name in ("hidden", "test/hidden", "hetzner", "offline", ".github/workflows", "."):
            for mode in (0, 0o100, 0o200, 0o300, 0o400):
                folder = kit / name
                known = folder.exists()
                folder.mkdir(exist_ok=True)
                if name == "hetzner":
                    (folder / "secret").write_text("x")
                folder.chmod(mode)
                try:
                    if os.geteuid() and name != ".":
                        for options in (("--check",), ()):
                            done = check(*options)
                            assert done.returncode == 1 and not done.stdout and "STOP" in done.stderr, (name, oct(mode), done)
                            assert mode != 0o100 or "Not every folder in here can be read" in done.stderr or not known, (name, done)
                    elif os.geteuid():
                        done = subprocess.run(["sh", "install.sh", "--check"], cwd=kit, capture_output=True, text=True) if mode & 0o100 else check("--check")
                        assert done.returncode and not done.stdout, (oct(mode), done)
                finally:
                    folder.chmod(0o755)
                if name == "hetzner":
                    (folder / "secret").unlink()
                if not known:
                    folder.rmdir()
        assert not check("--check").returncode, check("--check")
        for folder in ("test", "hetzner", ".github", "offline"):
            (kit / folder).rename(Path(place) / "elsewhere")
            (kit / folder).symlink_to(Path(place) / "elsewhere")
            assert "Unexpected link" in check("--check").stderr and "Unexpected link" in check().stderr
            (kit / folder).unlink()
            (Path(place) / "elsewhere").rename(kit / folder)
        (kit / "offline").rename(Path(place) / "elsewhere")
        assert check("--check").returncode == 1
        (kit / "offline").symlink_to(Path(place) / "elsewhere")
        assert "Unexpected link" in check("--check").stderr
        (kit / "offline").unlink()
        (Path(place) / "elsewhere").rename(kit / "offline")
        # The command that the guides show for this, on a drive that also holds the kit of another version.
        value = digest(kit / "install.sh")
        kit.rename(kit.with_name("rrbackup-" + value[:8]))
        (Path(place) / "rrbackup-00000000").mkdir()
        for folder in b.PROVIDERS:
            command, = [body for _, body in blocks(pages[f"{folder}/README.md"]) if "install.sh --check" in body]
            for typed, fine in spellings(value):
                done = subprocess.run(["zsh", "-f"], input=f"{command.replace('/Volumes/Second Copy', place)}{typed}\n".encode(),
                                      capture_output=True)
                assert (done.stdout.startswith(b"install.sh: OK\nFOLDER COMPLETE. ") and not done.returncode) == fine, (typed, done)
                assert fine or b"OK" not in done.stdout, (typed, done)


def headings(text):
    return [h.strip() for h in re.findall(r"^#+ (.*)$", text, re.M)]


def anchor(heading):
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def blocks(text):
    found = re.findall(r"^( *)```(\w+)\n(.*?)^\1```$", text, re.M | re.S)
    return [(language, re.sub(f"^{space}", "", body, flags=re.M)) for space, language, body in found]


# Programs of macOS that the guides use, among others.
PROGRAMS = {"cmp", "find", "shasum", "jq", "plutil", "diskutil", "ssh-keyscan", "ssh-keygen", "fdesetup", "mktemp", "cut", "od", "curl", "bunzip2", "unzip", "caffeinate", "date"}


def commands_in(page):
    """Every word in the command blocks of this page that isn't only text. But a command can be inside quotation marks too, as in
    "$(ssh-keygen ...)"."""
    def without(text):
        return " ".join(re.findall(r"(?:\$\(|\|).*", text[1] or ""))
    # From left to right, because each kind of quotation mark can be inside the other.
    return {word for _, body in blocks(page) for word in re.findall(r"[a-z][a-z0-9_-]+", re.sub(r"""\"([^"\n]*)"|'[^']*'""", without, body))}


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
    # In a command, $@ and ${NAME[@]} are its arguments.
    assert "@" not in re.sub(r"[\w.]+@[\w.]+|\$@|\$\{\w+\[@\]\}", "", text), f"{name} has an unfilled placeholder"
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
    guide, recovery, hand = (pages[f"{folder}/{name}"] for name in ("README.md", "RECOVERY.md", "BY-HAND.md"))
    assert recovery.count(provider.pin) == hand.count(provider.pin) == 1, f"Two pages for {provider.name} must show the server identity"
    for other in b.PROVIDERS.values():
        assert other is provider or other.pin not in recovery + hand, "A page shows the wrong server identity"
        # Only the link to the other guide may name the other provider.
        assert other is provider or other.name not in recovery + hand + re.sub(r"For \w+, use \[the other guide.*", "", guide)
    # Whoever works by hand finds there what to do in place of each command on the other pages.
    named = re.findall(r"`rrbackup ([a-z]+)`", " ".join(re.findall(r"(?m)^\| (`rrbackup .*?) \|", hand.partition("### In place of a command\n")[2])))
    assert sorted(named) == sorted(set(b.COMMANDS) - (set() if folder == "hetzner" else {"rescue"})), named
    manual, = [body for _, body in blocks(hand) if "ssh-keyscan" in body]
    # Without these, a backup by hand isn't of the same kind as one of rrbackup.
    assert re.findall(r"RESTIC_PACK_SIZE=\S+", hand) == [f"{key}={value}" for key, value in provider.settings.items()], provider.settings
    assert re.search(rf"PORT={provider.port} PLACE={provider.folder}backup$", manual, re.M), "Wrong port or place"
    assert f'SERVER="{provider.host("$LOGIN")}"' in manual.replace("SERVER=ftp", 'SERVER="ftp').replace(".com PORT", '.com" PORT')
    code = (ROOT / "backup.py").read_text()
    for title in re.findall(r"'([A-Z][\w ]+)' in\s+\"?\s*\"?RECOVERY", code):
        assert title in headings(recovery), f"{folder}/RECOVERY.md has no section {title}"
    joined = re.sub(r'"\s*\n\s*f?"', "", code)
    joined = joined.replace("\\n", " ") + (ROOT / "install.sh").read_text()
    outside = ("command not found", "invalid active", "Operation not permitted", "disk quota exceeded",
               "API rate limit exceeded")
    for row in re.findall(r"^\| (`.*?) \|", recovery, re.M):
        for message in re.findall(r"`([^`]+)`", row):
            parts = [part.strip() for part in message.split("…") if part.strip()]
            assert message.startswith(outside) or all(part in joined for part in parts), f"No message says {message}"
    for name in b.SKIPPED:
        assert f"`{name}`" in guide, f"{folder}/README.md does not mention {name}"


def check_builds():
    """The program accepts only the two programs that the installer brings, and the way without rrbackup names the same ones."""
    text = (ROOT / "install.sh").read_text()
    versions = {name: re.findall(rf"(?m)^{name.upper()}=([0-9.]+)$", text) for name in b.BUILDS}
    for name, value in b.BUILDS.items():
        assert re.findall(rf"(?m)^SUM_{name.upper()}=(\w+)$", text) == [value], f"backup.py and install.sh name another {name}"
        # The page to do it by hand gets the same files from the same places as the installer.
        link, = re.findall(rf'"(https://[^"]+)"\n', "\n".join(line for line in text.splitlines(True) if "curl" in line and f"/{name}." in line))
        link = link.replace("$RESTIC", versions["restic"][0]).replace("${RESTIC}", versions["restic"][0]).replace("$RCLONE", versions["rclone"][0])
        download, = re.findall(rf"(?m)^SUM_{name.upper()}_DOWNLOAD=(\w+)$", text)
        assert len(list(ROOT.glob("*/BY-HAND.md"))) == len(b.PROVIDERS)
        for page in ROOT.glob("*/BY-HAND.md"):
            words = page.read_text()
            assert words.count(value) == words.count(download) == words.count(link) == 1 and f"{name} {versions[name][0]}" in words, f"{page} names another {name}"


def check_installer_step(pages):
    """The guide's check accepts only the right value. The guides show none, because it must not come from GitHub."""
    for folder in b.PROVIDERS:
        for name in ("README.md", "RECOVERY.md", "BY-HAND.md"):
            shown = set(re.findall(r"[0-9a-fA-F]{64}", pages[f"{folder}/{name}"]))
            downloads = set(re.findall(r"(?m)^SUM_\w+_DOWNLOAD=(\w+)$", (ROOT / "install.sh").read_text()))
            assert shown == (set(b.BUILDS.values()) | downloads if name == "BY-HAND.md" else set()), f"{folder}/{name} shows a SHA-256"
        commands = [body for _, body in blocks(pages[f"{folder}/README.md"]) if "SHA-256 of the installer" in body]
        # Before the installation in step 2, and for the copy in step 8, which check_folder tries.
        assert len(commands) == 2 and "--check" not in commands[0] and "--check" in commands[1], commands
        for value, fine in spellings(digest("install.sh")):
            done = subprocess.run(["zsh", "-f"], input=f"cd {shlex.quote(str(ROOT))}\n{commands[0]}{value}\n".encode(),
                                  capture_output=True)
            assert (done.stdout == b"install.sh: OK\n" and not done.returncode) == fine, (folder, value, done)


# Everything that can get lost, or known to someone else, with the section that must say what to do and the words for it.
LOSSES = {
    "Access is known": ("Lock someone out", "**Access** password"), "Crypt, Salt or Restic is known": ("Lock someone out", "**Crypt, Salt or Restic:**"),
    "Drive or Copy is known": ("Lock someone out", "**Drive or Copy,**"),
    "the FileVault key is known": ("Lock someone out", "fdesetup changerecovery -personal"),
    "the account's password is known": ("Lock someone out", "hange the password"),
    "the second factor is known": ("Lock someone out", "If the phone or Sheet 2 was stolen or lost,"),
    "someone has an SSH key": ("Lock someone out", "`NO SSH KEYS`"), "a lost phone or Mac held passwords": ("Lock someone out", "**Passwords that were saved on a lost phone or Mac,**"),
    "a password from Sheet 1 went to the wrong place": ("Lock someone out", "**A password from Sheet 1 that you typed"),
    "a drive is unlocked but its password is lost": ("Save an unlocked drive", "**leave the drive exactly as it is.**"),
    "such a drive is on a Mac that may hold malware": ("Save an unlocked drive from an unsafe Mac", "**Keep this Mac off every network until the end.**"),
    "the Mac may hold malware": ("The Mac may not be safe", "don't erase it"),
    "Second Copy is lost": ("Replace Second Copy or Records", "**`Second Copy`:**"),
    "Records is lost": ("Replace Second Copy or Records", "**`Records`:**"),
    "one copy of a sheet is lost": ("A sheet or your phone is lost", "**One copy of Sheet 1 or Sheet 2:**"),
    "Sheet 1 is lost": ("A sheet or your phone is lost", "**Both copies of Sheet 1:**"),
    "Sheet 2 is lost": ("A sheet or your phone is lost", "**Both copies of Sheet 2:**"),
    "the phone is lost": ("A sheet or your phone is lost", "**The phone with the authenticator app:**"),
    "the inventory's value is lost": ("Inventory does not match", "If you didn't save the value of the last backup"),
    "the first value is lost": ("Inventory does not match", "`rrbackup start`. It shows the value again"),
    "the saved inventory is lost": ("Inventory does not match", "If you have no saved inventory"),
    "the paper record is lost": ("Use a new Mac", "If your record is lost too"), "the Mac is lost": ("Use a new Mac", "`rrbackup-…`"),
    "the new Mac has another FileVault key": ("Use a new Mac", "new Mac's FileVault recovery key"),
    "the drive is lost": ("Replace the drive", "`REPLACED`"), "the online backup is gone": ("If the online backup is gone", "(#start-a-new-backup)"),
    "only Second Copy is left": ("Restore from Second Copy", "`Contents SHA-256`"),
    "GitHub is gone": ("Use a new Mac", "from `Second Copy`"), "rrbackup is gone": ("Restore without rrbackup", "even if this repository no longer exists"),
    "the server has a new key": ("Server identity", "`New server identity`"), "the clock is wrong": ("Wrong date", "Date & Time"),
}


def check_losses(pages):
    for folder, provider in b.PROVIDERS.items():
        text = {title: "\n".join(lines) for title, lines in sections(pages[f"{folder}/RECOVERY.md"]).items()}
        for loss, (title, words) in {**LOSSES, **({"Main is known": ("Lock someone out", "new Main password")} if provider.main else {})}.items():
            assert words in text[title], f"{folder}/RECOVERY.md, {title}: nothing about this case: {loss}"
        # The first table leads to every section that is a way back, and names every kind of loss.
        for title in {title for title, _ in LOSSES.values()} - {title for title in text if "### " + title in pages[f"{folder}/RECOVERY.md"]}:
            assert f"(#{anchor(title)})" in text["Get your files back from " + provider.name] or title == "Restore without rrbackup", title


# Where a guide may delete something, and what. Once, the yearly rehearsal removed the records of a Mac that also had its own backup.
DELETIONS = {("README.md", "Rehearse a loss"): ["sudo rm -rf /Library/RRBackup /etc/paths.d/rrbackup"],
             ("RECOVERY.md", "Remove rrbackup from a Mac"): ["sudo rm -rf /Library/RRBackup /etc/paths.d/rrbackup", "rm -rf ~/.rrbackup ~/Library/Caches/rrbackup"]}


def check_deletions(pages):
    for folder in b.PROVIDERS:
        for name in ("README.md", "RECOVERY.md", "BY-HAND.md"):
            for title, lines in sections(pages[f"{folder}/{name}"]).items():
                text = "\n".join(lines)
                # Inside the blocks for a restore without rrbackup, it only removes what the same block has just made.
                found = [line.strip() for _, body in blocks(text) for line in body.splitlines() if re.search(r"\brm(dir)?\b", line) and "$DEST" not in line]
                assert found == DELETIONS.get((name, title), []), f"{folder}/{name}, {title} deletes something: {found}"
                assert not re.search(r"[Ee]mpty (it|the Trash)|and empty", text), f"{folder}/{name}, {title} empties the Trash, which can hold something else"
                if "(RECOVERY.md#remove-rrbackup-from-a-mac)" in text or "(#remove-rrbackup-from-a-mac)" in text:
                    assert "keep the records" in text, f"{folder}/{name}, {title} removes the records as well"
        # A rehearsal never touches what that Mac already has. So it begins with an account of its own, and ends with deleting only that.
        text = "\n".join(sections(pages[f"{folder}/README.md"])["Rehearse a loss"])
        order = ["**Administrator**, and name it `Rehearsal`", "Log out and log in with it", "echo yes || echo no", "Install rrbackup", "Verified recovery", "**Don't type `ADOPT`,**",
                 "Only if you wrote down `no`, remove the program", "Log out and log in with the account that was there before", "next to `Rehearsal`", "**delete no other account.**"]
        assert [text.index(words) for words in order] == sorted(text.index(words) for words in order), f"{folder}: the rehearsal is in another order"


def check_tests():
    """A test that nobody runs finds nothing. So the workflow or another test uses every test file, and every function in it is used."""
    folder = Path(__file__).resolve().parent
    code = {path.name: path.read_text() for path in sorted(folder.glob("*.py"))}
    workflow = (ROOT / ".github/workflows/test.yml").read_text()
    for name, text in code.items():
        helper = "__main__" not in text and any(f"import {name[:-3]}" in other or f"from {name[:-3]} " in other or f'"{name}"' in other
                     for place, other in code.items() if place not in (name, "docs.py"))
        assert helper or f"/usr/bin/python3 test/{name}" in workflow, f"Nothing runs test/{name}"
        tree = ast.parse(text)
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        for other in code.values():
            found = ast.parse(other)
            used |= {node.attr for node in ast.walk(found) if isinstance(node, ast.Attribute)}
            used |= {item.name for node in ast.walk(found) if isinstance(node, ast.ImportFrom) for item in node.names}
        functions = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
        assert len(functions) == len(set(functions)), f"test/{name} has two functions with the same name"
        used |= {node.name for node in tree.body if isinstance(node, ast.FunctionDef) and node.decorator_list}
        assert set(functions) <= used, f"test/{name}: nothing uses {sorted(set(functions) - used)}"
    assert "continue-on-error" not in workflow, "The workflow ignores failures"


def main():
    check_sums()
    check_tests()
    pages = {str(path.relative_to(ROOT)): path.read_text() for path in sorted(ROOT.rglob("*.md"))}
    assert len(pages) == 8, sorted(pages)
    check_folder(pages)
    for name, text in pages.items():
        check_page(name, text, pages)
    for folder, provider in b.PROVIDERS.items():
        check_provider(folder, provider, pages)
    compare_guides()
    check_losses(pages)
    check_installer_step(pages)
    check_builds()
    check_deletions(pages)
    words = commands_in("\n".join(pages.values()))
    assert PROGRAMS <= words and not words & {"doesn", "know"}, f"commands and texts were mixed up: {PROGRAMS - words} {sorted(words)}"
    print("PASS documentation: links, commands, messages, SHA-256 values, server identities and both guides")


if __name__ == "__main__":
    main()
