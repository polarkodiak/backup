#!/bin/sh
# Installs rrbackup, restic and rclone in /Library/RRBackup on a Mac with Apple silicon.
# Only an administrator can change files there, so other programs you run can't replace them.
# Every file in this folder must match a SHA-256 below, and nothing else may be in it. Those of restic and rclone were
# checked against their publishers' signatures.
#
# sh install.sh                    Install.
# sh install.sh --save-downloads   Install, and keep the downloads in a folder named offline.
# sh install.sh --check            Only check that this folder is complete and unchanged. This needs no password.
# sh install.sh --replace          Install, and replace even newer versions of restic and rclone.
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
4ee2a9c8df9f63fbd5acca0c415a11c26ed5603bdd2fe11e8e383368cd1334b8 .github/workflows/test.yml
ba20602d0f85e8fdd555e616fb7be90286e68775c73310621a8c87a56e1c0714 .gitignore
5d21aff81d10f999944963ec0c277b555faf9771fb722a5565f64df7cb3f696d README.md
8c665dc7d9daa48eae6ffbffb2ef1828cf6e9bbab849c2161263c14b9138a072 SECURITY.md
a7b31eb32a51ed74efd2413279fe317dcdf2ee50b881def82dd63fef0d63c6c8 backup.py
cafb9ed48520313cd71a8a5a17732f894af14eb1b28a10072792918e7c1fc9e1 hetzner/README.md
437cb73e10632fa0972a27e633d27652e079b76dd116b5b77e2698cc4c0eb687 hetzner/RECOVERY.md
b08491ef6e9921565f8064c2b0cd5ff3624228a02536aecf30ad948cd453d921 hostbrr/README.md
9ad5554269f6de1e694c5cc5d87420f6ea3b3a2f4890f4caf78c5e63d6276758 hostbrr/RECOVERY.md
46001275394cc48091fa0c880f6caf8e9146531a7bc31443db7f387928fc5e1f test/by_hand.py
e1286fd9cc5f47dbb8d42f9c4ed7b85c38311772c51f0ab4d61493397f9a1073 test/cli.py
a34d51508a60ae2ad153d18690711f93e2581317e0d6b3bd7802e26ec9b7185b test/docs.py
0398d6b27c9c5cb0d5b6d3803c2ef3bb3b864281424227d5361e06d3c00ca102 test/fixture.py
ce50ce8c6b5654bb9de51dd750706ed55df4c6ada28f4a9c2cc067d2cb659f29 test/guide.py
236b8de0912ceb8434d39bbe480ab8161e1fa98886211b1b17407d41759a3165 test/invariants.py
7835f56acbf55eb86c2e7e54b170cf7fdb1db5477e133061d001525e9922a9c5 test/mac.py
beec330175aa023931c50b9cd59b3004aa625f381ece09c6bebda185a6e760ce test/matrix.py
8d3fdb5dfd399710df5352f2943ebed22215e8cf248e801cb84aebdceb8c74d1 test/meanwhile.py
6935b10d18523cfaf2eb1fea53472d18044f0cefb46799aba8c44152b0708f3a test/model.py
990e97467907a247138dfdebfd199fc5924002e7d4e248e7e5601f2c33360aed test/refusals.py
1cdfbc2ff152a0dc1a7d2e0c16e726f48bcc2887db28bdfa2f4a23497c6a76ba test/scenarios.py
fcaeecfe74810f2e7f0b5969a05b3e815c4fad7ab739e1c105ab880eb1343bc9 test/unsaid.py
"

stop() { printf '\nSTOP: %s\n' "$1" >&2; exit 1; }
matches() {
    [ ! -L "$2" ] && [ "$(shasum -a 256 "$2" 2>/dev/null | cut -d ' ' -f 1)" = "$1" ] ||
        stop "$3 is missing or not the expected file. Nothing was installed. Use another copy of this folder, or download it again."
}
option=${1:-}
case "$#$option" in 0 | 1--save-downloads | 1--check | 1--replace) ;; *) stop "Unknown option: $*" ;; esac
here=$(cd "$(dirname "$0")" && pwd -P)
# Look at every name first. A file that isn't on the list could be mistaken for a part of this, or run by accident.
find "$here" -mindepth 1 ! '(' -name .DS_Store -type f ')' | while IFS= read -r path; do
    [ ! -L "$path" ] || stop "Unexpected link at $path."
    name=${path#"$here/"}
    # On the list is a file, or the folder that it is in.
    case "$FILES
" in *" $name
"* | *" $name/"*) continue ;; esac
    case "$name" in install.sh | offline | offline/restic.bz2 | offline/rclone.zip) continue ;; esac
    stop "$name doesn't belong in this folder. Nothing was installed. Use another copy of this folder, or download it again."
done || exit 1
while read -r sum path; do
    [ -z "$sum" ] || matches "$sum" "$here/$path" "$path"
done <<LIST
$FILES
LIST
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

# After an update, the installed restic and rclone can be newer than the ones listed here. Those are kept.
installed() {
    # Start a program only if nobody but an administrator can have changed it.
    for path in "$PLACE" "$PLACE/tools" "$PLACE/tools/$1"; do
        [ -e "$path" ] && [ ! -L "$path" ] && [ "$(stat -f %u "$path")" = 0 ] || return 0
        case $(stat -f %Sp "$path") in ?????w* | ????????w*) return 0 ;; esac
        ! ls -lde "$path" | grep -q ' allow ' || return 0
    done
    "$PLACE/tools/$1" version 2>/dev/null | sed -n '1s/^[a-z]* v*\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)\( .*\)*$/\1/p'
}
newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n' "$1" "$2" | sort -t . -k 1,1n -k 2,2n -k 3,3n | tail -n 1)" = "$1" ]; }
keep=
for tool in "restic $RESTIC" "rclone $RCLONE"; do
    name=${tool% *} listed=${tool#* }
    found=$(installed "$name")
    if [ -n "$found" ] && newer "$found" "$listed" && [ "$option" != "--replace" ]; then
        echo "Keeping $name $found, which is installed already. It is newer than $listed. To replace it: sh install.sh --replace"
        keep="$keep $name"
    fi
done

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
    case "$keep " in *" $name "*) ;; *) sudo mv -f "$stage/$name" "$PLACE/tools/$name" ;; esac
done
sudo mv -f "$stage/rrbackup" "$PLACE/rrbackup"
printf '%s\n' "$PLACE" | sudo tee /etc/paths.d/rrbackup >/dev/null
sudo chmod 644 /etc/paths.d/rrbackup
"$PLACE/tools/restic" version
"$PLACE/tools/rclone" version | head -n 1
printf '\nINSTALLED. Close this Terminal window and open a new one.\n'
