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
df13baccd8816bcebf1d53338210f09e490416b62d2f37d473140c68bafc7236 .github/workflows/test.yml
ba20602d0f85e8fdd555e616fb7be90286e68775c73310621a8c87a56e1c0714 .gitignore
5d21aff81d10f999944963ec0c277b555faf9771fb722a5565f64df7cb3f696d README.md
77ce2b0454818a0774050aba161edd57560cd2e590282283264c70c5fc58cacc SECURITY.md
26f82be5154d9010189debcf97c1ba950582d2224220f1907b064d4559b05228 backup.py
8285765bc7c34824998649d0f34b8a9497f206502c5bed0ca0b4482e2ede5ab3 hetzner/README.md
4a3e05ceb194d4a2de03c42c39f9b8f4738a744999654b35512f629d10319180 hetzner/RECOVERY.md
50f20d3d86d2ae30506e974b916c90afe12336e2a97b53ac59007617392b9388 hostbrr/README.md
2fe95b6e2875d1c3a2b49068a5659861dc4921ac450b6cd2eaa5d849afb8e69c hostbrr/RECOVERY.md
d2ace0b9d6426778de41f32f6dcc0eb38e245e777adfee0e1a9f9f0dfa4b427c test/advisories.py
a2f4bac5d66f5116a6f33458e313a2fe776a0c06d604f43a2155605feac367f5 test/by_hand.py
e1286fd9cc5f47dbb8d42f9c4ed7b85c38311772c51f0ab4d61493397f9a1073 test/cli.py
c0a31161d10c2fb359ea7469c71b2f15a39dcd8683f18b41e9e6cf4bdc7cde81 test/docs.py
a644bfc16bd70b708f8e0e51576f46a8aa956ab2b07ff64ce5ffc35d2a0e553d test/fixture.py
826fbce305147958465c56fe9db559ed3342c4903956dcf04c21514ca6e1ebdf test/guide.py
6528bcf3a7c5255f25c0ef4269e891f9050d4727237986d85dc4a1368f749917 test/invariants.py
ba2f055c22f4c8e6c4676daa6fa42dd024c3f028c449a1ec54f020caca4ea857 test/mac.py
b1891a7d02291a37d605464326d65cd8116e1b03085bf5ad408da16784188c66 test/matrix.py
1050896c56a08a339e928323aebe7295200a0117af4160500cb5960dcc4084a1 test/meanwhile.py
1a7c3b13410733bea30a77a9675524023de5f8d61fdbabf6e7007a553742ffc9 test/model.py
0a3ede844f6b22495851b77416e3d62f5360870ebcaff839ebc03558409a4e04 test/refusals.py
5bcf1373af3a8cfea7e093725a8101843970e88ba556a81d608d7c56a4ca578b test/scenarios.py
d443eff0a65ff749c0e90bb3f771c99ea354e44f52dc622725f3a3fb3ebd80d6 test/unsaid.py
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
