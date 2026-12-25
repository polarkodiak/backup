#!/bin/sh
# Installs boxbackup, restic and rclone in /Library/BoxBackup on a Mac with Apple silicon.
# Only an administrator can change files there, so other programs you run can't replace them.
# Every file must match a SHA-256 below, which was checked against its publisher's signature.
set -eu
umask 022
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
PLACE=/Library/BoxBackup
RESTIC=0.20.0
RCLONE=1.76.1
SUM_RESTIC_DOWNLOAD=0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7
SUM_RCLONE_DOWNLOAD=f8a11796fca19cf93e8f2ea9975c63ce976b48975af3f3ccf734441479eac292
SUM_RESTIC=9263cc41641f056b32a09ac133974bed8359d3310d2f42f9e9e46b19760d80bf
SUM_RCLONE=51a57a38e5f45fab1ab3e0b90f97674b3d66180719bc89018ace9b99d78761f5
SUM_BOXBACKUP=1608b0311d03ab75667e32f565cccdc8a706b7b06c389bcd19f06f33ed80431d

stop() { printf '\nSTOP: %s\n' "$1" >&2; exit 1; }
matches() { [ "$(shasum -a 256 "$2" | cut -d ' ' -f 1)" = "$1" ] || stop "$3 is not the expected file. Nothing was started. Download this guide again."; }

[ "$(uname -s) $(uname -m)" = "Darwin arm64" ] || stop "This needs a Mac with Apple silicon (M1 or later), in a Terminal that doesn't use Rosetta."
# rclone's own build needs macOS 26.
[ "$(sw_vers -productVersion | cut -d . -f 1)" -ge 26 ] || stop "This needs macOS 26 or later. Update macOS first."
[ "$(id -u)" -ne 0 ] || stop "Run this without sudo. It asks for your Mac password when needed."
xcode-select -p >/dev/null 2>&1 || stop "Apple's command line tools are missing. Run: xcode-select --install"
/usr/bin/python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' || stop "Update macOS and Apple's command line tools."

here=$(cd "$(dirname "$0")" && pwd -P)
matches "$SUM_BOXBACKUP" "$here/backup.py" "backup.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
echo "Downloading restic $RESTIC and rclone $RCLONE."
curl --proto '=https' --tlsv1.2 -fL -o "$work/restic.bz2" "https://github.com/restic/restic/releases/download/v$RESTIC/restic_${RESTIC}_darwin_arm64.bz2"
curl --proto '=https' --tlsv1.2 -fL -o "$work/rclone.zip" "https://downloads.rclone.org/v$RCLONE/rclone-v$RCLONE-osx-arm64.zip"
matches "$SUM_RESTIC_DOWNLOAD" "$work/restic.bz2" "The restic download"
matches "$SUM_RCLONE_DOWNLOAD" "$work/rclone.zip" "The rclone download"
bunzip2 "$work/restic.bz2"
unzip -q -j "$work/rclone.zip" "rclone-v$RCLONE-osx-arm64/rclone" -d "$work"

echo "Installing in $PLACE. Type your Mac login password if asked. Nothing appears as you type."
[ ! -L "$PLACE" ] || stop "$PLACE is a link. Remove it first."
sudo install -d -o root -g wheel -m 755 "$PLACE" "$PLACE/tools"
sudo install -o root -g wheel -m 755 "$work/restic" "$work/rclone" "$PLACE/tools/"
sudo install -o root -g wheel -m 755 "$here/backup.py" "$PLACE/boxbackup"
# Check again now that nothing else can change them.
matches "$SUM_RESTIC" "$PLACE/tools/restic" "The installed restic"
matches "$SUM_RCLONE" "$PLACE/tools/rclone" "The installed rclone"
matches "$SUM_BOXBACKUP" "$PLACE/boxbackup" "The installed boxbackup"
printf '%s\n' "$PLACE" | sudo tee /etc/paths.d/boxbackup >/dev/null
sudo chmod 644 /etc/paths.d/boxbackup
"$PLACE/tools/restic" version
"$PLACE/tools/rclone" version | head -n 1
printf '\nINSTALLED. Close this Terminal window and open a new one.\n'
