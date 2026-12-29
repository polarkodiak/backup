"""Look up the known weaknesses in the parts that the installed restic and rclone were really built from.

Go's own scanner reads them from the two programs and asks Go's list of weaknesses. Each one that it finds has to be here, with
the reason why it doesn't matter for this backup. So a new one stops every new version until somebody has looked at it, and one
that is gone has to be deleted here.

restic's own program doesn't say which version it is in a way that the scanner understands. So both are also looked up by name."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

SCANNER = "golang.org/x/vuln/cmd/govulncheck@v1.11.0"
TOOLS = Path(os.environ.get("RRBACKUP_TOOLS", "/Library/RRBackup/tools"))
# restic starts rclone and talks only to it, on the same Mac. rclone talks only to the server whose identity was checked, over
# SSH. Neither uses a web server, a web address or a proxy here.
HARMLESS = {
    "GO-2026-7077": "Only an SFTP server can crash. Here the program is never one.",
    "GO-2026-7052": "Only a web server that passes on requests of others uses too much processor time.",
    "GO-2026-7051": "Only a web address with unusual letters costs time.",
    "GO-2026-7049": "Only a program behind a web proxy could use the wrong connection.",
    "GO-2026-7039": "Only forms that a web server receives can use much memory.",
    "GO-2026-7038": "Only JSON of someone else can use much memory. What restic reads was encrypted by itself, and changes to it are noticed first.",
    "GO-2026-7037": "Only forms and headers that a web server receives can use much memory.",
    "GO-2026-5932": "An old way to check signatures. Only the update commands need one, and they use another."}
EXPECTED = {"restic": set(HARMLESS), "rclone": {"GO-2026-7052", "GO-2026-7051", "GO-2026-5932"}}


def go():
    """GitHub's Macs have several versions, but not where programs are looked for."""
    cached = Path(os.environ.get("RUNNER_TOOL_CACHE", "/nowhere")).glob("go/*/*/bin/go")
    found = shutil.which("go") or max(cached, key=lambda path: [int(part) for part in path.parts[-4].split(".") if part.isdigit()], default=None)
    assert found, "Go is needed for this"
    return str(found)


def patiently(command, **options):
    """Another computer has to answer. Give it three chances."""
    for attempt in range(3):
        done = subprocess.run(command, capture_output=True, text=True, **options)
        if not done.returncode:
            return done.stdout
        time.sleep(10 * attempt)
    raise AssertionError(f"{command[0]}: {done.stderr[-2000:]}")


def objects(text):
    """The scanner writes one JSON object after the other."""
    decoder, place = json.JSONDecoder(), 0
    while text[place:].strip():
        place += len(text[place:]) - len(text[place:].lstrip())
        item, place = decoder.raw_decode(text, place)
        yield item


def known(name, version):
    """What the public list of weaknesses says about this version of restic or rclone itself."""
    question = dict(package=dict(name=f"github.com/{name}/{name}", ecosystem="Go"), version=version)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://api.osv.dev/v1/query", json.dumps(question).encode()), timeout=60) as answer:
                return {item["id"] for item in json.loads(answer.read()).get("vulns", [])}
        except OSError as error:
            problem = error
            time.sleep(10 * attempt)
    raise AssertionError(f"The list of weaknesses doesn't answer: {problem}")


def main():
    installer = (Path(__file__).resolve().parents[1] / "install.sh").read_text()
    assert known("rclone", "1.70.0"), "The list says nothing about an old rclone that had weaknesses. So it can't be asked like this"
    for name in EXPECTED:
        version, = re.findall(rf"(?m)^{name.upper()}=([0-9.]+)$", installer)
        found = known(name, version)
        assert not found, f"{name} {version} itself has known weaknesses: {sorted(found)}. https://osv.dev/list?q={name}"
        print(f"PASS {name} {version} itself has no known weakness")
    with tempfile.TemporaryDirectory() as work:
        folders = dict(GOBIN=work, GOPATH=work + "/go", GOCACHE=work + "/cache", GOFLAGS="-modcacherw", GOTOOLCHAIN="auto")
        patiently([go(), "install", SCANNER], env=dict(os.environ, **folders))
        for name, expected in EXPECTED.items():
            answer = list(objects(patiently([work + "/govulncheck", "-mode=binary", "-format=json", str(TOOLS / name)])))
            read, = [item["config"] for item in answer if "config" in item]
            assert read["scan_mode"] == "binary" and [item for item in answer if "SBOM" in item], f"The scanner didn't read {name}"
            # A weakness counts if the part that has it is in the program, whether or not that place in it is ever used.
            found = {item["finding"]["osv"] for item in answer if "finding" in item}
            for number in sorted(found - expected):
                title = next(item["osv"].get("summary") for item in answer if item.get("osv", {}).get("id") == number)
                print(f"{name} has a weakness that nobody has looked at: {number}, {title}. https://pkg.go.dev/vuln/{number}")
            assert found == expected, f"{name}: new {sorted(found - expected)}, gone {sorted(expected - found)}"
            print(f"PASS known weaknesses of {name}: {len(found)}, and each one was looked at (list of {read.get('db_last_modified', 'today')[:10]})")


if __name__ == "__main__":
    sys.exit(main())
