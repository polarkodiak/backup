#!/bin/sh
# Installs rrbackup, restic and rclone in /Library/RRBackup on a Mac with Apple silicon.
# Only an administrator can change files there, so other programs you run can't replace them.
# Every file in this folder must match a SHA-256 below, and nothing else may be in it. Those of restic and rclone were
# checked against their publishers' signatures.
#
# sh install.sh                    Install.
# sh install.sh --save-downloads   Install, and keep the downloads in a folder named offline.
# sh install.sh --check            Only check that this folder is complete and unchanged. This needs no password.
# sh install.sh --replace          Same as install, for compatibility with older kits.
set -eu
umask 077
unset CDPATH ENV BASH_ENV PERL5OPT PERL5LIB UNZIP UNZIPOPT
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
PLACE=/Library/RRBackup
RESTIC=0.20.0
RCLONE=1.76.1
SUM_RESTIC_DOWNLOAD=0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7
SUM_RCLONE_DOWNLOAD=f8a11796fca19cf93e8f2ea9975c63ce976b48975af3f3ccf734441479eac292
SUM_RESTIC=9263cc41641f056b32a09ac133974bed8359d3310d2f42f9e9e46b19760d80bf
SUM_RCLONE=51a57a38e5f45fab1ab3e0b90f97674b3d66180719bc89018ace9b99d78761f5
FILES="
40f26fb990e85420ff4ce6f8d59322c22cb74e09d3b4ec76a0345581bd56022c .github/workflows/test.yml
ba20602d0f85e8fdd555e616fb7be90286e68775c73310621a8c87a56e1c0714 .gitignore
5d21aff81d10f999944963ec0c277b555faf9771fb722a5565f64df7cb3f696d README.md
a3dc00b75bd04d2ede0894874c2b27bb32b420e72920075e116424fa44d98cfd SECURITY.md
90a67e58e38857f3276ab1af80bd2fb07b6f4b4bf202c2ae4ca96815f4f03b72 backup.py
e53177d655b4dc5aeb973ee71c77298ed58246c899eeceefa47c22478fbec088 hetzner/README.md
614aceccc803aa94c48235cf2fa98306201e59f749d59dbdbc1c3bb5823df589 hetzner/RECOVERY.md
1fc93a6d3d6e1c998349a51db9730f71178d1adba92db085624fd64f55976328 hostbrr/README.md
ac6f923621f7b2d609378077c08f04b5b43532556059374f92f04765ef55cd18 hostbrr/RECOVERY.md
d2ace0b9d6426778de41f32f6dcc0eb38e245e777adfee0e1a9f9f0dfa4b427c test/advisories.py
f908da09f37173e76030d05c5fc93a9fc5194a9e5cdfea11674afdffb2deb965 test/by_hand.py
e1286fd9cc5f47dbb8d42f9c4ed7b85c38311772c51f0ab4d61493397f9a1073 test/cli.py
f206aa51ec1422c6e04f5151922cf919b15363ba96f3614300d8fdcaf51bc6c4 test/docs.py
1013ad7f8e47495c271ce295a68091142b1abdc8284407db4846d67bbf0fced2 test/fixture.py
5ab0faee0f9fbd04608df967f6cd2356753b1a75cbc5b44d2186b7e9cd51e99e test/guide.py
b97d5f0e204ff0ac3834dd3a7b1077b461cb3086965b5227d64aa3bbc5b79fe8 test/invariants.py
cce36fbb6ad7ca602f34d47426b3bb8d65d7ce2f905bc9493891808023ff25fd test/mac.py
53203d3211c093dac7d0afdf118562bacf39a2879519ddc99e20fa5399333249 test/matrix.py
210b8e4db580d815460d34cceeff7e9ef16a8030f8752b3a3cac21b2e50fc7b3 test/meanwhile.py
82f84a31da304dccc57794a34f189d9bb9fb68b3985d4147278f92897b0a1d73 test/model.py
0296d0439d32c549b59578953db48dd59ad2cd2f6f34dae3017e4d15c452e8aa test/refusals.py
331a01484ae688821f37cc6bb846f70c4d0d96343df02846c7c92bb186242843 test/scenarios.py
d443eff0a65ff749c0e90bb3f771c99ea354e44f52dc622725f3a3fb3ebd80d6 test/unsaid.py
"

stop() { printf '\nSTOP: %s\n' "$1" >&2; exit 1; }
matches() {
    [ -f "$2" ] && [ ! -L "$2" ] && hash=$(shasum -a 256 < "$2") && [ "${hash%% *}" = "$1" ] ||
        stop "$3 is missing or not the expected file. Nothing was installed. Use another copy of this folder, or download it again."
}
option=${1:-}
case "$#$option" in 0 | 1--save-downloads | 1--check | 1--replace) ;; *) stop "Unknown option: $*" ;; esac
here=$(cd "$(dirname "$0")" && pwd -P)
# Use isolated system Python. Directory entries are paths, never newline-delimited records.
# Any traversal or read error stops installation, even when all known files remain readable.
if [ "$(uname -s)" = Darwin ]; then
    xcode-select -p >/dev/null 2>&1 || stop "Apple's command line tools are missing. Run: xcode-select --install"
fi
/usr/bin/python3 -I -S - "$here" "$FILES" <<'PYTHON' || exit 1
import hashlib
import os
import stat
import sys

root, manifest = sys.argv[1:]
expected = {name: value for value, name in (line.split() for line in manifest.splitlines() if line)}
allowed = set(expected) | {"install.sh", "offline/restic.bz2", "offline/rclone.zip"}
directories = {os.path.dirname(name) for name in allowed}
directories.update(os.path.dirname(name) for name in list(directories))


def inspect(folder):
    with os.scandir(os.path.join(root, folder)) as entries:
        for entry in entries:
            name = os.path.join(folder, entry.name)
            mode = entry.stat(follow_symlinks=False).st_mode
            if stat.S_ISLNK(mode):
                sys.exit("STOP: Unexpected link at " + ascii(name))
            if stat.S_ISDIR(mode) and name in directories:
                inspect(name)
            elif not stat.S_ISREG(mode) or name not in allowed and entry.name != ".DS_Store":
                sys.exit("STOP: " + ascii(name) + " doesn't belong in this folder.")


try:
    inspect("")
    for name, value in expected.items():
        try:
            with open(os.path.join(root, name), "rb") as file:
                if hashlib.sha256(file.read()).hexdigest() == value:
                    continue
        except OSError:
            pass
        sys.exit("STOP: " + name + " is missing or not the expected file. Use another copy.")
except OSError as error:
    sys.exit("STOP: Cannot inspect the whole folder. " + ascii(error))
PYTHON
SUM_RRBACKUP=$(printf '%s\n' "$FILES" | sed -n 's/ backup\.py$//p')
if [ "$option" = "--check" ]; then
    matches "$SUM_RESTIC_DOWNLOAD" "$here/offline/restic.bz2" "offline/restic.bz2"
    matches "$SUM_RCLONE_DOWNLOAD" "$here/offline/rclone.zip" "offline/rclone.zip"
    echo "FOLDER COMPLETE. It holds the program, restic, rclone, the guides and the tests, all of them unchanged, and nothing else."
    exit 0
fi

[ "$(uname -s) $(uname -m)" = "Darwin arm64" ] || stop "This needs a Mac with Apple silicon (M1 or later), in a Terminal that doesn't use Rosetta."
# rclone's own build needs macOS 26.
[ "$(sw_vers -productVersion | cut -d . -f 1)" -ge 26 ] || stop "This needs macOS 26 or later. Update macOS first."
[ "$(id -u)" -ne 0 ] || stop "Run this without sudo. It asks for your Mac password when needed."
xcode-select -p >/dev/null 2>&1 || stop "Apple's command line tools are missing. Run: xcode-select --install"
/usr/bin/python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' || stop "Update macOS and Apple's command line tools."

# Always replace the pair with the reviewed builds. Never execute an existing
# tool to decide whether to trust it.
work=$(mktemp -d) saved= stage=
clean() {
    rm -rf "$work"
    [ -z "$saved" ] || rm -rf "$saved"
    [ -z "$stage" ] || sudo rm -rf "$stage"
}
trap clean EXIT
if [ -d "$here/offline" ]; then
    echo "Using the saved downloads."
    cp "$here/offline/restic.bz2" "$here/offline/rclone.zip" "$work/"
else
    echo "Downloading restic $RESTIC and rclone $RCLONE."
    curl -q --proto '=https' --tlsv1.2 -fL -o "$work/restic.bz2" "https://github.com/restic/restic/releases/download/v$RESTIC/restic_${RESTIC}_darwin_arm64.bz2"
    curl -q --proto '=https' --tlsv1.2 -fL -o "$work/rclone.zip" "https://downloads.rclone.org/v$RCLONE/rclone-v$RCLONE-osx-arm64.zip"
fi
matches "$SUM_RESTIC_DOWNLOAD" "$work/restic.bz2" "The restic download"
matches "$SUM_RCLONE_DOWNLOAD" "$work/rclone.zip" "The rclone download"
if [ ! -e "$here/offline" ] && [ "$option" = "--save-downloads" ]; then
    # The folder gets its name only when both files in it are complete.
    saved=$(mktemp -d "$here/offline-unfinished.XXXXXXXX")
    cp "$work/restic.bz2" "$work/rclone.zip" "$saved/"
    mv "$saved" "$here/offline"
    saved=
fi
bunzip2 "$work/restic.bz2"
unzip -q -j "$work/rclone.zip" "rclone-v$RCLONE-osx-arm64/rclone" -d "$work"

echo "Installing in $PLACE. Type your Mac login password if asked. Nothing appears as you type."
for path in "$PLACE" "$PLACE/tools" "$PLACE/tools/restic" "$PLACE/tools/rclone" "$PLACE/rrbackup" /etc/paths.d /etc/paths.d/rrbackup; do
    [ ! -L "$path" ] || stop "Unexpected link at $path."
done
sudo install -d -o root -g wheel -m 755 "$PLACE" "$PLACE/tools"
# An access control list could let someone else write there.
sudo chmod -N "$PLACE" "$PLACE/tools"
# Verify root-owned copies before switching any executable into use.
stage=$(sudo mktemp -d "$PLACE/.stage.XXXXXXXX")
sudo chmod 755 "$stage"
sudo install -o root -g wheel -m 644 "$work/restic" "$work/rclone" "$stage/"
sudo install -o root -g wheel -m 644 "$here/backup.py" "$stage/rrbackup"
matches "$SUM_RESTIC" "$stage/restic" "The staged restic"
matches "$SUM_RCLONE" "$stage/rclone" "The staged rclone"
matches "$SUM_RRBACKUP" "$stage/rrbackup" "The staged rrbackup"
sudo chmod 755 "$stage/restic" "$stage/rclone" "$stage/rrbackup"
for name in restic rclone; do
    sudo mv -f "$stage/$name" "$PLACE/tools/$name"
done
sudo mv -f "$stage/rrbackup" "$PLACE/rrbackup"
printf '%s\n' "$PLACE" | sudo tee /etc/paths.d/rrbackup >/dev/null
sudo chmod 644 /etc/paths.d/rrbackup
matches "$SUM_RESTIC" "$PLACE/tools/restic" restic
matches "$SUM_RCLONE" "$PLACE/tools/rclone" rclone
matches "$SUM_RRBACKUP" "$PLACE/rrbackup" rrbackup
"$PLACE/tools/restic" version
"$PLACE/tools/rclone" version | head -n 1
printf '\nINSTALLED. Close this Terminal window and open a new one.\n'
