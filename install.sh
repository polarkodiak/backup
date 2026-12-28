#!/bin/sh
# Installs rrbackup, restic and rclone in /Library/RRBackup on a Mac with Apple silicon.
# Only an administrator can change files there, so other programs you run can't replace them.
# Every file must match a SHA-256 below. Those of restic and rclone were checked against their publishers' signatures.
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
SUM_RRBACKUP=c1d7f8dc7e469b3d1adf8d4be54bb537b9981bb11dcf245c679745a037b095fb
SUM_README=dfdf88b00972e84c546d11b2364a64a8d55a6d7f8e1be0de35323f25d42438e7
SUM_SECURITY=656221581b00077862eaf3de734146d42917a6730b1236a0efa478c907eb24ae
SUM_HETZNER_README=d65756270c1dd7569f8490249482c9965c96633bb33bc03253ec839b95f8d367
SUM_HETZNER_RECOVERY=38cb2d8c331dd725b12ab4beb342ba10849fc677fb77a52aa2c2505ca58ba4d8
SUM_HOSTBRR_README=50c12668264ed3fdc9bddb0d5601b4184d8f7a9da6cdfcf5ddc830c9d6b05d71
SUM_HOSTBRR_RECOVERY=db1efa2e7c45997964644c795fe18c331a0b37e9820d4821a518bab604ebf9cd

stop() { printf '\nSTOP: %s\n' "$1" >&2; exit 1; }
matches() {
    [ ! -L "$2" ] && [ "$(shasum -a 256 "$2" 2>/dev/null | cut -d ' ' -f 1)" = "$1" ] ||
        stop "$3 is missing or not the expected file. Nothing was installed. Use another copy of this folder, or download it again."
}
option=${1:-}
case "$#$option" in 0 | 1--save-downloads | 1--check | 1--replace) ;; *) stop "Unknown option: $*" ;; esac
here=$(cd "$(dirname "$0")" && pwd -P)
for path in "$here/offline" "$here/hetzner" "$here/hostbrr"; do
    [ ! -L "$path" ] || stop "Unexpected link at $path."
done
while read -r sum path; do
    matches "$sum" "$here/$path" "$path"
done <<FILES
$SUM_RRBACKUP backup.py
$SUM_README README.md
$SUM_SECURITY SECURITY.md
$SUM_HETZNER_README hetzner/README.md
$SUM_HETZNER_RECOVERY hetzner/RECOVERY.md
$SUM_HOSTBRR_README hostbrr/README.md
$SUM_HOSTBRR_RECOVERY hostbrr/RECOVERY.md
FILES
if [ "$option" = "--check" ]; then
    matches "$SUM_RESTIC_DOWNLOAD" "$here/offline/restic.bz2" "offline/restic.bz2"
    matches "$SUM_RCLONE_DOWNLOAD" "$here/offline/rclone.zip" "offline/rclone.zip"
    echo "FOLDER COMPLETE. It holds the program, restic, rclone and the guides, all of them unchanged."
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

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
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
trap 'sudo rm -rf "$stage"; rm -rf "$work"' EXIT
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
