#!/bin/sh
# Installs rrbackup, restic and rclone in /Library/RRBackup on a Mac with Apple silicon.
# Only an administrator can change files there, so other programs you run can't replace them.
# Every file in this folder must match a SHA-256 below, and nothing else may be in it. Those of restic and rclone were
# checked against their publishers' signatures.
#
# sh install.sh                    Install.
# sh install.sh --save-downloads   Install, and keep the downloads in a folder named offline.
# sh install.sh --check            Only check that this folder is complete and unchanged. This needs no password.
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
c1ecaf419bb0672ea40265347f23aa736c07246cc85ee0be3d70df958e7b55e9 .github/workflows/test.yml
ba20602d0f85e8fdd555e616fb7be90286e68775c73310621a8c87a56e1c0714 .gitignore
b0ce3a91c0639d35309f54371c9b9df9c7202b2703301b1ac21c44d858f71bfe README.md
cf32ae2fb6e481462e5e874081d8a56966a6682949a5b943b8eabf4b98030e97 SECURITY.md
b28e3f604a54551940887a473c352b771ef2372bb239ade98432406bdef3ff28 backup.py
c11f9c507596c6c5944221cf08e7953ebec49dd65698d143efad45709bf68031 hetzner/BY-HAND.md
e654287902efb1aa609a4e1f6f6cda0730d3c122243c925db55e2d2c93301943 hetzner/README.md
a533a8a16919182975c9770ffd16bb64712dda571ab8244906f3f572aa6bb22c hetzner/RECOVERY.md
7f7111f17a1ba9798c1fb8116ec21d3116436fb45eecc89c7d24a1748d13e622 hostbrr/BY-HAND.md
a2d5570de11933e4cc921d284232930952bc49bc24ca7a53babd77ba0f9d6eb5 hostbrr/README.md
4fcf6063f77b80c7d1958a6e4129fc70e5c680be7761443975e4130e5e461276 hostbrr/RECOVERY.md
f49dd54848af8532b8aa4dbf4c1fbd82fbc7fdf0e027388be85684996aa643e4 test/advisories.py
89bd35b4cc04a3eec0264ff0fb7227d70ff2251ea85b5ea643eb50934cf4d5e6 test/by_hand.py
34c726cbb1bc42df2387546062440add77c34e14d643e8c93e92c406663a2d77 test/cli.py
aab77bd449bca77e43940cdb9eb1e360c62725b200cf11eb5b0ff282a6d056ad test/docs.py
f58edf52482a1045e33f95aaf0eb826dd19ab55e206954259d142244e564ab05 test/fixture.py
e3395c990b0f590b1b8d9841d9b3c9e8a45d86cc07743e65df9bc11289a6c1f2 test/guide.py
66cb456210dad4b09f61c796679be16346a7b8c1420c9751887c0e7fd9b90a52 test/invariants.py
e757f502811c3d21296a0409360d1239e0bbbdb3999a76a0bb9430c902703870 test/mac.py
c291e082431bed282f29381b49b76061120be5fcfae1a2fff4d078fe3797bead test/matrix.py
5c2a71cf7a6d66adc36d11d8e88206846d1c5f4914be203e50cc7ba6526037df test/meanwhile.py
27d89168b05ccfda3461ec431fdafd5e776a98e5fa41d372c53eec3bf1892a5d test/model.py
e5ca0b4370ad0d6c73b0074005586b1414065b09c2619cbd17afb030216bb0ae test/refusals.py
eb27b4e916532b472d60ed6bdd2ed7b377c71a72a582fb0fb8e22ff00cfe4f96 test/scenarios.py
d443eff0a65ff749c0e90bb3f771c99ea354e44f52dc622725f3a3fb3ebd80d6 test/unsaid.py
"

stop() { printf '\nSTOP: %s\n' "$1" >&2; exit 1; }
same() { [ ! -L "$2" ] && [ "$(shasum -a 256 "$2" 2>/dev/null | cut -d ' ' -f 1)" = "$1" ]; }
matches() {
    same "$1" "$2" ||
        stop "$3 is missing or not the expected file. Nothing was installed. Use another copy of this folder, or download it again."
}
option=${1:-}
case "$#$option" in 0 | 1--save-downloads | 1--check) ;; *) stop "Unknown option: $*" ;; esac
here=$(cd "$(dirname "$0")" && pwd -P)
# Look at every name first. A file that isn't on the list could be mistaken for a part of this, or run by accident. Files named
# .DS_Store don't matter. Finder writes them. If find can't look into a folder, it says so in its own words and fails.
{ find "$here" -mindepth 1 ! '(' -name .DS_Store -type f ')' || echo UNREADABLE; } | while IFS= read -r path; do
    [ "$path" != UNREADABLE ] || stop "Not every folder in here can be read, so something could be hidden in it. Nothing was installed. Use another copy of this folder, or download it again."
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
if [ "$option" = "--check" ] || [ -d "$here/offline" ]; then
    matches "$SUM_RESTIC_DOWNLOAD" "$here/offline/restic.bz2" "offline/restic.bz2"
    matches "$SUM_RCLONE_DOWNLOAD" "$here/offline/rclone.zip" "offline/rclone.zip"
fi
if [ "$option" = "--check" ]; then
    echo "FOLDER COMPLETE. It holds the program, restic, rclone, the guides and the tests, all of them unchanged, and nothing else"
    echo "but the files named .DS_Store that Finder may have written."
    exit 0
fi

[ "$(uname -s) $(uname -m)" = "Darwin arm64" ] || stop "This needs a Mac with Apple silicon (M1 or later), in a Terminal that doesn't use Rosetta."
# rclone's own build needs macOS 26.
[ "$(sw_vers -productVersion | cut -d . -f 1)" -ge 26 ] || stop "This needs macOS 26 or later. Update macOS first."
[ "$(id -u)" -ne 0 ] || stop "Run this without sudo. It asks for your Mac password when needed."
xcode-select -p >/dev/null 2>&1 || stop "Apple's command line tools are missing. Run: xcode-select --install"
/usr/bin/python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' || stop "Update macOS and Apple's command line tools."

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
# Verify root-owned copies before switching any executable into use. An installation that was cut off may have left some.
sudo rm -rf "$PLACE"/.stage.*
stage=$(sudo mktemp -d "$PLACE/.stage.XXXXXXXX")
sudo chmod 755 "$stage"
sudo install -o root -g wheel -m 644 "$work/restic" "$work/rclone" "$stage/"
sudo install -o root -g wheel -m 644 "$here/backup.py" "$stage/rrbackup"
matches "$SUM_RESTIC" "$stage/restic" "The staged restic"
matches "$SUM_RCLONE" "$stage/rclone" "The staged rclone"
matches "$SUM_RRBACKUP" "$stage/rrbackup" "The staged rrbackup"
sudo chmod 755 "$stage/restic" "$stage/rclone" "$stage/rrbackup"
# rrbackup works only with these two. If this is cut off in between, it says so and asks to run this again.
sudo mv -f "$stage/restic" "$stage/rclone" "$PLACE/tools/"
sudo mv -f "$stage/rrbackup" "$PLACE/rrbackup"
printf '%s\n' "$PLACE" | sudo tee /etc/paths.d/rrbackup >/dev/null
sudo chmod 644 /etc/paths.d/rrbackup
{ same "$SUM_RESTIC" "$PLACE/tools/restic" && same "$SUM_RCLONE" "$PLACE/tools/rclone" && same "$SUM_RRBACKUP" "$PLACE/rrbackup"; } ||
    stop "The installed programs are not the expected ones. Run this again."
"$PLACE/tools/restic" version
"$PLACE/tools/rclone" version | head -n 1
printf '\nINSTALLED. Close this Terminal window and open a new one.\n'
