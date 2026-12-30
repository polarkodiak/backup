# Back up and restore by hand at Hetzner

This page does everything with [restic](https://restic.net/) and [rclone](https://rclone.org/) themselves, from the first backup to getting your files back. You paste each command into Terminal. It needs no rrbackup, and it works even if this repository no longer exists.

**It is the same backup.** These commands use the same passwords, the same storage and the same format as rrbackup. So you can [change between the two](#change-between-this-page-and-rrbackup) at any time, and each of them lists, checks and restores what the other has stored.

**If rrbackup works on your Mac, it is the safer way.** It makes the same backup and checks more by itself. By hand, [you do those checks](#what-you-have-to-check-yourself).

| What you want to do | Steps |
| --- | --- |
| Set up a backup from the beginning | 1 to 9, in this order |
| Back up again | 3, then 5 |
| Check all stored data | 3, then 6 |
| Get files back | 3, then 7. On another Mac, do step 1 first. |
| Renew your offline copy, `Second Copy` | 3, then 7 and 8 |

**How to use the blocks:** copy a whole block, paste it into Terminal and press Return. Do one at a time, and wait for its answer. Many end with a line such as `Stored: yes`. **If it says `NO`, stop there** and read the lines above it. None of these commands deletes a backup or changes an older one.

## Step 1. Get restic and rclone

If rrbackup is installed on this Mac, it brought both along. Go to the next step.

1. Open **Applications > Utilities > Terminal**. In the menu bar choose **Terminal > Secure Keyboard Entry**, so that it has a checkmark.
2. Paste this block. Press Return to download both programs from their publishers. If they can't be downloaded, type the folder on your offline copy that holds the downloads: `/Volumes/Second Copy/tools`, or for example `/Volumes/Second Copy/rrbackup-1a2b3c4d/offline` if you have used rrbackup.

   ```zsh
   get_tools() {
     emulate -L zsh
     local from work=$(mktemp -d)
     read -r "from?Folder with the saved downloads, or press Return to download them: "
     if [[ -n "$from" ]]; then cp "$from/restic.bz2" "$from/rclone.zip" "$work/" || return 1
     else
       curl -q --proto '=https' --tlsv1.2 -fL -o "$work/restic.bz2" https://github.com/restic/restic/releases/download/v0.20.0/restic_0.20.0_darwin_arm64.bz2 &&
         curl -q --proto '=https' --tlsv1.2 -fL -o "$work/rclone.zip" https://downloads.rclone.org/v1.76.1/rclone-v1.76.1-osx-arm64.zip || return 1
     fi
     cd "$work" || return 1
     shasum -a 256 -c <<< $'0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7  restic.bz2\nf8a11796fca19cf93e8f2ea9975c63ce976b48975af3f3ccf734441479eac292  rclone.zip' || return 1
     bunzip2 -k restic.bz2 && unzip -q -j rclone.zip rclone-v1.76.1-osx-arm64/rclone && chmod 755 restic rclone && mkdir -p "$HOME/tools" && mv -f restic rclone restic.bz2 rclone.zip "$HOME/tools/"
   }
   if (get_tools); then echo "Tools ready: yes"; else echo "Tools ready: NO"; fi
   ```

   Wait for `Tools ready: yes`. Both programs are now in the folder `tools` in your home folder, next to the two downloads. These are restic 0.20.0 and rclone 1.76.1, with which this page was tested. The block compares each download with its known SHA-256. If one is different, nothing is installed.

If these versions can no longer be downloaded or no longer work on your Mac, take the newest ones for Mac with Apple silicon from the two websites above. Check them as those websites describe, and put them in that folder, named `restic` and `rclone`.

## Step 2. Make the passwords and prepare the drives

Do this only for a new backup. If you already have the paper sheets, go to the next step. **New passwords can't open an older backup.**

1. Do [step 1](README.md#step-1-secure-the-mac) of the guide. Then take four sheets of paper. Label two of them **Sheet 1: opens my files** and two of them **Sheet 2: logs in to the storage**.
2. Be alone, with no screen sharing, and not in view of a camera. Open a new Terminal window and paste this block. It shows nothing yet.

   ```zsh
   new_password() {
     emulate -L zsh
     local letters=0123456789abcdefghjkmnpqrstvwxyz body= sum byte word one two sheet=1
     [[ "$1" != (Main|Access) ]] || sheet=2
     for byte in $(od -An -v -N 54 -tu1 /dev/urandom); do body+=${letters[byte % 32 + 1]}; done
     sum=$(print -rn -- "$1$body" | shasum -a 256)
     [[ "$sum" =~ '^[0-9a-f]{64} ' ]] && body+=${letters[16#${sum[1,2]} % 32 + 1]}${letters[16#${sum[3,4]} % 32 + 1]}
     word="${1}1$(print -rn -- "$body" | sed 's/..../-&/g')"
     if (( ${#body} != 56 || ${#word} != ${#1} + 71 )); then echo "This Mac could not make a password."; return 1; fi
     while true; do
       printf '\e[?1049h\e[H\e[2J'
       print -r -- "$word"
       read -rs "one?Copy it onto both copies of Sheet $sheet. Then press Return to erase it from the screen." || return 1
       printf '\e[2J\e[?1049l'
       read -rs "one?Type it from the first copy: " || return 1; echo
       read -rs "two?Type it from the other copy: " || return 1; echo
       if [[ "$one" == "$word" && "$two" == "$word" ]]; then echo "$1: both copies are right."; return; fi
       read -rs "one?At least one copy is different. Press Return to see the password again." || return 1; echo
     done
   }
   ```

3. Run this. It shows seven passwords, one after the other. Copy each one by hand onto both copies of the sheet that it names, exactly as shown, with its first word, its capital letter and all hyphens. The letters i, l, o and u are never used after the first hyphen, so `0` is always zero and `1` is always one. Then type it from each copy. You don't see what you type.

   ```zsh
   for NAME in Main Access Crypt Salt Restic Drive Copy; do new_password $NAME || break; done
   ```

   Wait until all seven are right, and close the Terminal window. Add the FileVault recovery key from step 1 of the guide to both copies of Sheet 1. **If you lose both copies of Sheet 1, nobody can open your backup.**

   [Step 3](README.md#step-3-make-the-passwords) of the guide has a table that says what each password is for. **Type each one only where it belongs:** Crypt, Salt and Restic only at the questions in step 3 of this page, Main and Access only there and at Hetzner, and Drive and Copy only in Disk Utility and where macOS asks for a drive's password.
4. Do [step 4](README.md#step-4-encrypt-your-drives) of the guide to encrypt your drives. If it tells you to move to a new drive, compare the two with the block in [step 8](#step-8-compare-the-restored-files-with-your-drive) of this page in place of `rrbackup compare`. Paste it into a new Terminal window. For the copy, type the name of the new drive, and for the originals the name of the old one. Go on after `The same: yes`. It doesn't compare tags, and it doesn't look into the old drive's Trash, so look at those yourself.
5. Do [step 5](README.md#step-5-set-up-the-online-storage) of the guide to get the storage. By hand, you don't need the USB stick `Records`.

## Step 3. Open your backup

Do this at the beginning, every time. It asks for four passwords from your sheets.

1. Open a new Terminal window and start a clean shell. It knows nothing from other programs, and it forgets everything when it ends.

   ```sh
   env -i HOME="$HOME" TERM="$TERM" LANG="$LANG" PATH="/Library/RRBackup/tools:$HOME/tools:/usr/bin:/bin:/usr/sbin:/sbin" zsh -f
   ```

2. Paste this block. Type the sub-account username, for example `u123456-sub1`. Only if [Get a safe login](RECOVERY.md#get-a-safe-login) sent you here, type the main username instead, such as `u123456`. At `New server identity`, only press Return, unless you are here because Hetzner has published a new one.

   ```zsh
   umask 077
   export RCLONE_CONFIG=/dev/null RESTIC_PROGRESS_FPS=1 RESTIC_CACHE_DIR=$(mktemp -d)
   PIN=SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM
   VERIFIED= READY= WRITE= KEYFILE=$(mktemp) ROLE=Access
   read -r "LOGIN?Username: "
   read -r "NEW?New server identity: "
   known() { [[ "$(shasum -a 256 < "$(whence -p "$1")")" == "$2  -" ]]; }
   TOOLS=CHECKED
   { known restic 9263cc41641f056b32a09ac133974bed8359d3310d2f42f9e9e46b19760d80bf && known rclone 51a57a38e5f45fab1ab3e0b90f97674b3d66180719bc89018ace9b99d78761f5; } 2>/dev/null ||
     read -r "TOOLS?This page doesn't know this restic or rclone. If you have checked both as in step 1, type CHECKED: "
   if [[ "$TOOLS" != CHECKED ]]; then echo "Get the two programs as in step 1. Nothing was sent."
   elif [[ "$LOGIN" =~ '^u[0-9]+(-sub[0-9]+)?$' && "$NEW" =~ '^(SHA256:[A-Za-z0-9+/]{43})?$' ]]; then
     SERVER="$LOGIN.your-storagebox.de" PORT=23 PLACE=backup
     [[ "$LOGIN" == *-sub* ]] || ROLE=Main PLACE=mac-drive/backup
     ssh-keyscan -p "$PORT" -t ed25519 "$SERVER" > "$KEYFILE" 2>/dev/null
     [[ -s "$KEYFILE" && "$(ssh-keygen -lf "$KEYFILE" | cut -d ' ' -f 2)" == "${NEW:-$PIN}" ]] && VERIFIED=yes
   else echo "That is not a username or a server identity. Nothing was sent."
   fi
   echo "Server identity verified: ${VERIFIED:-NO, stop here}"
   ```

   Continue only after `Server identity verified: yes`. Otherwise no later block does anything. If it asks for `CHECKED`, type that only if you have downloaded newer versions and checked them yourself. Otherwise press Return and do step 1 again. See [Server identity](RECOVERY.md#server-identity).

3. Paste this block. Type each password exactly as written on paper, with its capital letter and all hyphens. Each one is checked on this Mac first, so a password from the wrong line is refused before anything is sent. After the main username, it asks for **Main** instead of Access. Then it lists Hetzner's snapshots. Press Return for the backup as it is now. If that is gone or damaged, type the name of the newest snapshot from before the problem. With **Main**, you can only restore. The steps that store something do nothing.

   ```zsh
   READY= WRITE= KEYS=
   ask() {
     local p body sum one two letters=0123456789abcdefghjkmnpqrstvwxyz
     while true; do
       read -rs "p?$1 password: " || return 1
       print >&2
       body=${${p#${1}1-}//-/}
       sum=$(print -rn -- "$1${body[1,54]}" | shasum -a 256)
       (( one = 16#${sum[1,2]} % 32 + 1, two = 16#${sum[3,4]} % 32 + 1 ))
       [[ "$p" =~ "^${1}1(-[0-9a-hjkmnp-tv-z]{4}){14}$" && "${body[55,56]}" == "${letters[one]}${letters[two]}" ]] && break
       print "That is not the $1 password, or there is a typing mistake. Nothing was sent. Try again, or press Control-C." >&2
     done
     if [[ "$1" == Restic ]]; then print -rn -- "$p"; else print -rn -- "$p" | rclone obscure -; fi
   }
   if [[ -n "$VERIFIED" ]] && ACCESS=$(ask "$ROLE") && CRYPT=$(ask Crypt) && SALT=$(ask Salt) && INNER=$(ask Restic) && [[ -n "$ACCESS" && -n "$CRYPT" && -n "$SALT" && -n "$INNER" ]]; then
     export RCLONE_CONFIG_STORAGE_TYPE=sftp RCLONE_CONFIG_STORAGE_HOST="$SERVER" RCLONE_CONFIG_STORAGE_PORT="$PORT"
     export RCLONE_CONFIG_STORAGE_USER="$LOGIN" RCLONE_CONFIG_STORAGE_SHELL_TYPE=none RCLONE_CONFIG_STORAGE_CONNECTIONS=8
     export RCLONE_CONFIG_STORAGE_HOST_KEY_ALGORITHMS=ssh-ed25519 RCLONE_CONFIG_STORAGE_KNOWN_HOSTS_FILE="$KEYFILE"
     export RCLONE_CONFIG_SECRET_TYPE=crypt RCLONE_CONFIG_SECRET_REMOTE="storage:$PLACE"
     export RCLONE_CONFIG_STORAGE_PASS="$ACCESS" RCLONE_CONFIG_SECRET_PASSWORD="$CRYPT" RCLONE_CONFIG_SECRET_PASSWORD2="$SALT"
     READY=yes KEYS="can't be read"
     names() { local all; all=$(rclone lsjson "storage:$1") && jq -cae 'if type == "array" and all(.[]; .Name | type == "string") then [.[].Name] else empty end' <<< "$all"; }
     if FOUND=$(names ""); then
       if ! jq -e 'index(".ssh")' <<< "$FOUND" > /dev/null; then KEYS=nothing; [[ "$ROLE" == Main ]] || WRITE=yes
       elif FOUND=$(names .ssh); then
         [[ "$FOUND" == "[]" ]] && KEYS=nothing || KEYS=$FOUND
         jq -e 'any(startswith("authorized_keys")) | not' <<< "$FOUND" > /dev/null && { [[ "$ROLE" == Main ]] || WRITE=yes; }
       fi
     fi
     print -r -- "In the folder for SSH keys: $KEYS"
     if [[ "$ROLE" == Main ]]; then
       ALL=$(names /home/.zfs/snapshot) && jq -r '.[] | select(test("^[A-Za-z0-9][A-Za-z0-9._:+-]*$"))' <<< "$ALL"
       read -r "SNAPSHOT?Snapshot, or press Return for the backup as it is now: "
       if [[ "$SNAPSHOT" =~ '^[A-Za-z0-9][A-Za-z0-9._:+-]*$' ]]; then RCLONE_CONFIG_SECRET_REMOTE="storage:/home/.zfs/snapshot/$SNAPSHOT/$PLACE"
       elif [[ -n "$SNAPSHOT" ]]; then echo "That is not the name of a snapshot."; READY=
       fi
     fi
   fi
   echo "Passwords ready: ${READY:-NO, stop here}"
   ```

   Continue only after `Passwords ready: yes`. Otherwise paste this block again. If the line `In the folder for SSH keys` doesn't end with `nothing`, someone may be able to log in without a password. Then steps 4 and 5 do nothing if the folder holds keys or can't be read. See [SSH keys](RECOVERY.md#ssh-keys). If [Get a safe login](RECOVERY.md#get-a-safe-login) sent you here, turn off **SSH Support** and **External Reachability** again, ask Hetzner to remove the folder `.ssh`, and wait for the answer before you go on.

4. Paste this block. It keeps the Mac awake and gives the later blocks a few commands: `box` runs restic with your storage and your passwords, `drive` checks a drive, and `list` shows your backups.

   ```zsh
   box() {
     print -r -- "$INNER" | restic -r rclone:secret:restic --password-file /dev/stdin -o rclone.connections=8 -o "rclone.args=serve restic --stdio --b2-hard-delete --append-only" "$@"
   }
   about() { diskutil info -plist "/Volumes/$1" | plutil -extract "$2" raw -o - - 2>/dev/null; }
   drive() {
     local id part all
     [[ -n "$1" && "$1" != *-????-????-????-????-* ]] && id=$(about "$1" VolumeUUID) part=$(about "$1" DeviceIdentifier) &&
       [[ "/Volumes/$1" -ef "$(about "$1" MountPoint)" && "$(about "$1" Internal) $(about "$1" FilesystemType) $(about "$1" FileVault)" == "false apfs true" ]] &&
       all=$(diskutil apfs list -plist | plutil -convert json -o - -) &&
       jq -e --arg id "$id" --arg part "$part" '[.Containers[].Volumes[] | select(.APFSVolumeUUID == $id or .DeviceIdentifier == $part)] | length == 1 and
         (.[0] | .APFSVolumeUUID == $id and .DeviceIdentifier == $part and .Encryption == true and .FileVault == true and .Locked == false and .CryptoMigrationOn == false)' <<< "$all" > /dev/null &&
       [[ ${#id} == 36 ]] && print -r -- "$id"
   }
   DEFS='def at: .time | capture("^(?<t>.{19})[.0-9]*(?<z>Z|[+-][0-9]{2}:[0-9]{2})$") | (.t + "Z" | fromdate) -
       (if .z == "Z" then 0 else ((.z[1:3] | tonumber) * 3600 + (.z[4:6] | tonumber) * 60) * (if .z[0:1] == "-" then -1 else 1 end) end);
     def drives: [.[] | select(.tags // [] | index("drive"))] | sort_by(at, .id);'
   SHOW="$DEFS"' . as $all | [.[].id] as $ids | (drives | to_entries[] | (.key + 1) as $n | .value | .id as $id |
     [$all[].tags // [] | sort | join(" ") | capture("^of-" + $id + " status unread-(?<n>[0-9]+)$").n] as $notes |
     "Backup \($n)  \(.time[:10]) \(.time[11:16])  ID \($id[:8])  \(.paths[0])  " +
     (if ($notes | length) != 1 then "NOT CONFIRMED" elif $notes[0] == "0" then "complete" else "INCOMPLETE, \($notes[0]) unread" end)),
     ($all[].tags // [] | .[] | select(startswith("of-")) | .[3:] | select(. as $id | $ids | index($id) | not) | "MISSING: the backup with the ID \(.[:8]) is gone, although the note about it is still there.")'
   list() {
     LIST=
     if [[ -z "$READY" ]]; then echo "The server's identity or a password is not verified"; return 1; fi
     LIST=$(box snapshots --no-lock --json) && jq -r "$SHOW" <<< "$LIST" && return
     LIST=
     echo "The list of backups could not be read"
     return 1
   }
   pick() { jq -r --arg id "$SID" '[.[] | select((.id | startswith($id)) and (.tags // [] | index("drive")))] | select(length == 1 and ($id | length) > 7)[0] | '"$1" <<< "$LIST"; }
   caffeinate -ims -w $$ &!
   ```

This session stays open until you type `exit` or close the window. If Terminal says something about a login or a password that doesn't work, start this step again.

## Step 4. Create the backup

Do this only once, for a new backup.

```zsh
set_up() {
  emulate -L zsh
  local stored mine starts code
  if [[ "$WRITE" != yes ]]; then echo "This session can't change the storage. Look at the answers in step 3."; return 1; fi
  stored=$(rclone lsf -R --files-only "storage:$PLACE" 2>/dev/null)
  code=$?
  if (( code != 0 && code != 3 )); then echo "The storage can't be read."; return 1; fi
  if [[ -n "$stored" ]]; then
    mine=$(rclone lsf -R --files-only secret: 2>/dev/null)
    if [[ "$stored" != *$'\n'* && "$mine" == restic/keys/* ]]; then
      echo "An earlier try was cut off. What it left behind is moved aside."
      rclone moveto "storage:$PLACE" "storage:${PLACE%backup}.unfinished-$(date +%s)" || return 1
      stored=
    elif [[ "$(box snapshots --no-lock --json)" != "[]" ]]; then echo "Something is stored here already. If the command list shows your backups, skip this step."; return 1
    fi
  fi
  if [[ -z "$stored" ]]; then box init --repository-version 2 || return 1; fi
  [[ "$(box cat config --no-lock | jq -r .id)" =~ '^[0-9a-f]{64}$' ]] || return 1
  stored=$(rclone lsf -R --files-only "storage:$PLACE") && starts=$(rclone cat --count 8 "storage:$PLACE" | tr -d '\0') || return 1
  if [[ "/${stored//$'\n'//}/" == */(restic|config|data|index|keys|snapshots|locks)/* || -z "$starts" || -n "${starts//RCLONE/}" || ${#starts} != $(( 6 * ${#${(f)stored}} )) ]]; then
    echo "The second encryption layer is missing. Store nothing here."
    return 1
  fi
  echo "Both encryption layers are there, and the server sees no names."
}
if set_up; then echo "Backup created: yes"; else echo "Backup created: NO"; fi
```

Wait for `Backup created: yes`. The new backup is still empty. If the connection drops, paste the block again.

## Step 5. Back up

Quit all apps that use the drive, and close its windows in Finder. Keep the lid open and the Mac plugged in. **Don't use the drive until the end of this step.**

1. Paste this block and type the name of the drive exactly as Finder shows it. It shows the backups that are stored. Compare the last line with the last one in your paper record: number, date and ID. **If they are different, stop** and see [Backups are missing](RECOVERY.md#backups-are-missing).

   Only one difference is harmless: one more line at the end, marked `NOT CONFIRMED`, with the date of a try of yours that was cut off after `Stored: yes`. Copy that line into your paper record too. Then the two are the same.

   ```zsh
   choose() {
     emulate -L zsh
     local last at reply wanted=SAME
     CHOSEN= SOURCE= HERE= TIME= MADE= BEFORE=
     if [[ "$WRITE" != yes ]]; then echo "This session can't change the storage. Look at the answers in step 3."; return 1; fi
     read -r "NAME?Drive to back up: "
     if [[ "$NAME" == *[][*?\\/]* ]] || ! HERE=$(drive "$NAME"); then echo "That is not the name of an encrypted external drive."; return 1; fi
     list || return 1
     if jq -r "$SHOW" <<< "$LIST" | grep -q '^MISSING: '; then echo "Stop here. See 'Backups are missing' in RECOVERY.md."; return 1; fi
     SOURCE=$(about "$NAME" MountPoint) last=$(jq -r "$DEFS"' drives | last | .paths[0] // ""' <<< "$LIST") at=$(jq "$DEFS"' drives | last | if . then at else 0 end' <<< "$LIST")
     if [[ -n "$last" && ! "$last" -ef "$SOURCE" ]]; then
       print -r -- "Your last backup is from $last. In Finder, give this drive the same name. Then eject it, connect it again and paste this block again."
       return 1
     fi
     if [[ -n "$last" ]]; then SOURCE=$last; read -r "reply?If the last line is the same as in your paper record, type SAME: "
     else wanted=FIRST; read -r "reply?There is no backup here yet. If there is none in your paper record either, type FIRST: "; fi
     [[ "$reply" == "$wanted" ]] || return 1
     if (( at >= $(date +%s) )); then
       echo "This Mac's date and time are earlier than those of the last backup. See 'Wrong date' in RECOVERY.md."
       read -r "reply?If this Mac's date and time are right, type RIGHT: "
       [[ "$reply" == RIGHT ]] || return 1
       TIME=$(jq -rn "$at + 60"' | todate | "\(.[:10]) \(.[11:19])"')
     fi
     BEFORE=$(jq -c 'map(.id)' <<< "$LIST") && CHOSEN=yes
   }
   if choose; then echo "Drive ready: yes"; else echo "Drive ready: NO"; fi
   ```

2. Paste this block. It uploads what is new. The first time can take days. If macOS asks whether Terminal may access files on a removable volume, click **Allow**. If the upload is interrupted, connect everything again and paste the block again: it continues where it stopped. After a restart, begin with step 3.

   ```zsh
   upload() {
     emulate -L zsh
     local place args=(--host rrbackup --one-file-system --tag drive)
     MADE=
     if [[ "$WRITE" != yes || -z "$CHOSEN" || "$(drive "$NAME")" != "$HERE" ]]; then echo "First paste the block above."; return 1; fi
     for place in "$SOURCE"/{.Spotlight-V100,.Trashes,.fseventsd,.TemporaryItems,.DocumentRevisions-V100}; do
       if [[ -L "$place" || ( -e "$place" && ! -d "$place" ) ]]; then continue; fi
       args+=(--exclude "$place")
     done
     case "$(about "$NAME" FilesystemName)" in
       APFS) ;;
       "Case-sensitive APFS") args+=(--tag case-sensitive) ;;
       *) echo "macOS doesn't say whether this drive tells capital letters apart. Paste this block again."; return 1 ;;
     esac
     ARGS=("${args[@]}") LOG=$(mktemp)
     if [[ -n "$TIME" ]]; then args+=(--time "$TIME"); fi
     ( [[ -z "$TIME" ]] || export TZ=UTC; box backup --json "${args[@]}" -- "$SOURCE" 2>&1 ) | jq -cnR --unbuffered 'def gb: . / 100000000 | floor / 10;
       inputs | (fromjson? | objects) // {message_type: "other", text: .} |
       if .message_type == "status" then ("\r\(.percent_done // 0 | . * 100 | floor)%  \(.bytes_done // 0 | gb) of \(.total_bytes // 0 | gb) GB   " | stderr) | empty else . end' > "$LOG"
     CODE=${pipestatus[1]}
     echo
     MADE=$(jq -nr '[inputs | select(.message_type == "summary")] | select(length == 1)[0].snapshot_id // "" | select(test("^[0-9a-f]{64}$"))' "$LOG")
     if [[ "$CODE" == (0|3) && -n "$MADE" ]]; then
       CHOSEN=
       jq -r 'select(.message_type == "summary") | "Files: \(.total_files_processed), of which \(.files_new) are new and \(.files_changed) changed."' "$LOG"
       return
     fi
     MADE=
     jq -r 'select(.message_type != "summary") | .error.message // .message // .text // empty' "$LOG" | tail -n 5
     return 1
   }
   if upload; then echo "Stored: yes, with the ID ${MADE:0:8}"; else echo "Stored: NO"; fi
   ```

   Look at the number of files. If far more are changed than you changed yourself, or if many are gone, see [Unusual changes](RECOVERY.md#unusual-changes).

3. Paste this block. It looks at the whole drive again, to see whether anything could not be read or has changed since. Then it downloads a sample of 1 GB, checks it, and stores a note with the result.

   ```zsh
   finish() {
     emulate -L zsh
     local look=$(mktemp) note=$(mktemp) code count line found folder
     local -a odd
     if [[ "$WRITE" != yes || -z "$MADE" || "$(drive "$NAME")" != "$HERE" ]]; then echo "First paste the block above."; return 1; fi
     echo "Looking at the drive again."
     box backup --dry-run --json --verbose=2 --parent "$MADE" "${ARGS[@]}" -- "$SOURCE" 2>&1 | jq -cnR --arg root "$SOURCE/" 'inputs | (fromjson? | objects) // {} |
       select(.message_type == "summary" or .message_type == "error" or (.message_type == "verbose_status" and .action != "unchanged" and (.item | startswith($root))))' > "$look"
     code=${pipestatus[1]}
     if [[ "$code" != (0|3) || "$(jq -s 'map(select(.message_type == "summary")) | length' "$look")" != 1 || "$(drive "$NAME")" != "$HERE" ]]; then
       echo "The drive could not be looked at again. Paste this block again."
       return 1
     fi
     found=$(jq -cn --arg root "$SOURCE/" 'def folder: endswith("/");
       [inputs | select(.message_type == "verbose_status" or (.message_type == "error" and .during != "scan")) | {item: (.item // "unknown"), what: (.action // "error")}] |
       (map({key: (.item | rtrimstr("/") | split("/")[:-1] | join("/") + "/"), value: true}) | from_entries) as $above |
       {folders: (map(select(.what == "modified" and (.item | folder)).item) | unique),
        changed: (map(select(.what == "error" or (if .what == "modified" and (.item | folder) then .item != $root and ($above[.item] | not) else (.item | endswith("/.DS_Store") | not) end)) |
          .item | rtrimstr("/")) | unique)}' "$LOG" "$look") && UNSURE=$(jq -ce .changed <<< "$found") || return 1
     if [[ "$UNSURE" == "[]" ]]; then
       while IFS= read -r -d '' folder; do
         odd=("$folder"*(DN^/.))
         if (( ${#odd} )); then UNSURE=$(jq -c --arg folder "$folder" '. + [$folder | rtrimstr("/")]' <<< "$UNSURE") || return 1; fi
       done < <(jq --raw-output0 '.folders[]' <<< "$found")
     fi
     count=$(jq length <<< "$UNSURE")
     if (( count == 0 && (CODE == 3 || code == 3) )); then count=1; fi
     echo "Checking the stored backup and downloading a 1 GB sample."
     box check --no-lock --read-data-subset=1G || return 1
     list > /dev/null || return 1
     if ! jq -e --arg note "of-$MADE" 'any(.[].tags // []; index($note))' <<< "$LIST" > /dev/null; then
       echo "The tags of this entry say how many items a backup lacks." > "$note"
       box backup --quiet --host rrbackup --tag status --tag "of-$MADE" --tag "unread-$count" -- "$note" || return 1
     fi
     list > /dev/null || return 1
     if ! jq -e --argjson before "$BEFORE" '$before - map(.id) == []' <<< "$LIST" > /dev/null; then
       echo "A backup that was there before is gone. Stop here. See 'Backups are missing' in RECOVERY.md."
       return 1
     fi
     line=$(jq -r "$SHOW" <<< "$LIST" | grep '^Backup ' | tail -n 1)
     if [[ "$line" != *"  ID ${MADE:0:8}  "* ]]; then echo "The new backup is not the last one in the list. Paste the first block of this step again to see it."; return 1; fi
     print -r -- $'\nWrite this line in your paper record:\n  '"${line%%  /*}"$'\n'
     if [[ "$line" == *"  complete" ]]; then return; fi
     echo "Not everything on the drive is in this backup as it is now. The first of $count:"
     jq -r '.[:20][] | "  " + tojson[1:-1]' <<< "$UNSURE"
     return 1
   }
   if finish; then echo "Complete: yes"; else echo "Complete: NO"; fi
   ```

   `Complete: yes` means that everything this block found on the drive is stored in the same way, apart from the folders of macOS and the other things that the guide lists under [What is not backed up](README.md#what-is-not-backed-up). It can't notice what is changed while it looks, so leave the drive alone until then.

   **After `Complete: NO`** with a list of files: they could not be read, or something changed them. Quit all apps, try to open one of the files in Finder, and do this step again from its first point. That is quick, because only what is new is uploaded. See [Files could not be read](RECOVERY.md#files-could-not-be-read). If it showed another message, paste the last block again.

4. Copy the `Backup` line into your paper record, also after `Complete: NO`. If you won't do another step now, type `exit` and eject the drive.

## Step 6. Check all data

The sample in step 5 is only a small part. This downloads and checks everything that is stored, in ten parts. Do it after the first backup and then every three months. At a real speed of 100 Mbit/s, each terabyte takes about a day.

```zsh
check_all() {
  emulate -L zsh
  local from part before
  read -r "from?Part to begin with, or press Return for all ten: "
  from=${from:-1}
  if [[ "$from" != <1-10> ]]; then echo "Type a number from 1 to 10."; return 1; fi
  list || return 1
  before=$LIST
  for part in {$from..10}; do
    echo "Part $part of 10"
    if ! box check --no-lock --read-data-subset=$part/10; then echo "Part $part failed."; return 1; fi
  done
  list > /dev/null || return 1
  if [[ "$(jq -c 'map(.id) | sort' <<< "$before")" != "$(jq -c 'map(.id) | sort' <<< "$LIST")" ]]; then echo "The list of backups changed meanwhile."; return 1; fi
  if (( from > 1 )); then echo "This run read only part $from to part 10."; fi
}
if check_all; then echo "Data intact: yes"; else echo "Data intact: NO"; fi
```

Compare the last `Backup` line with your paper record. If the connection drops, paste the block again and begin with the part that failed. If the same part fails again, see [Damaged backup](RECOVERY.md#damaged-backup).

## Step 7. Restore files

A restore always goes into a new folder. It never changes existing files or the backup.

1. List your backups:

   ```zsh
   list
   ```

   Each line shows number, date, ID and drive, and whether the backup is `complete`. `INCOMPLETE` means that some files could not be read or had changed, and `NOT CONFIRMED` that nobody knows. Compare with your paper record: a line for a newer backup may be missing here, if someone deleted it.

2. **For everything, skip this point.** To find one file or folder, paste this block. Type the first eight characters of the ID, then a part of the name. Capitals don't matter. Leave out letters with accents, because they can be stored in two ways.

   ```zsh
   find_files() {
     emulate -L zsh
     local text
     FOUND= FOUNDIN=
     if [[ -z "$LIST" ]]; then echo "First run: list"; return 1; fi
     read -r "SID?Backup ID: "
     read -r "text?Part of the name: "
     [[ "$SID" =~ '^[0-9a-f]{8,64}$' ]] && FOUNDIN=$(pick .id)
     if [[ -z "$FOUNDIN" ]]; then echo "The list doesn't show exactly one backup with that ID."; return 1; fi
     box ls --json --no-lock "$FOUNDIN" | jq -c --arg text "$text" --arg root "$(pick '.paths[0]')/" 'select((.struct_type // .message_type) == "node") |
       select((.path | startswith($root)) and (.name | ascii_downcase | contains($text | ascii_downcase))) | .path[($root | length) - 1:]' > "$RESTIC_CACHE_DIR/found"
     if (( pipestatus[1] || pipestatus[2] )); then echo "The backup could not be read."; return 1; fi
     FOUND=$(jq -sc . "$RESTIC_CACHE_DIR/found")
     jq -r 'to_entries[:100][] | "\(.key + 1)  \(.value | tojson[1:-1])"' <<< "$FOUND"
     echo "Found: $(jq length <<< "$FOUND"). At most 100 are shown."
   }
   find_files
   ```

   The number in front of each line is for the next block. To find more, paste this block again with a longer part of the name.

3. Paste this block. Type the first eight characters of the ID, or all of it. Then type the number from the list above, or press Return for everything. Then type the name of the encrypted drive to restore to as it is, without quotation marks. Don't open the new folder before the end.

   ```zsh
   read -r "SID?Backup ID: "
   read -r "NUMBER?Number of the file or folder, or press Return for everything: "
   read -r "TO?Drive to restore to: "
   [[ "$SID" =~ '^[0-9a-f]{8,64}$' ]] || SID=
   [[ "$TO" == *-????-????-????-????-* ]] && TO=
   watch='reduce inputs as $it ({ends: 0, left: 0};
     if $it.message_type == "status" then ("\r\($it.percent_done // 0 | . * 100 | floor)% " | stderr) as $_ | .
     elif $it.message_type == "verbose_status" and $it.action != "restored" then .left += 1 |
       if $it.item | endswith("/.DS_Store") then . else .bad = true | ("\nLeft out, because something else was in its place: \($it.item | tojson)\n" | stderr) as $_ | . end
     elif $it.message_type == "summary" then .ends += 1 | .said = ($it.files_skipped // 0) | ("\rReading the restored files again.\n" | stderr) as $_ | .
     else . end) | if .ends == 1 and .said == .left and .bad != true then "yes" else "no" end'
   FULL=$(pick .id) FROM=$(pick '.paths[0]') WHEN=$(pick '.time[:10] + "-" + .time[11:13] + .time[14:16] + "-" + .id[:8]')
   CAPITALS=$(pick 'if .tags | index("case-sensitive") then "yes" else "no" end')
   SURE= DONE= DRIVE=$(drive "$TO") LINE= INSIDE= KIND=Restored ONLY=()
   if [[ -n "$NUMBER" ]]; then
     KIND=Part
     [[ -n "$FULL" && "$FULL" == "$FOUNDIN" && "$NUMBER" == <1-> ]] && INSIDE=$(jq -r --argjson n "$NUMBER" '.[$n - 1] // ""' <<< "$FOUND")
     ONLY=(--include "$(print -r -- "$INSIDE" | sed 's/[][*?\\]/\\&/g')")
   fi
   SOURCE=$(plutil -extract uuid raw -o - "$HOME/.rrbackup/state.json" 2>/dev/null)
   if [[ -z "$READY" ]]; then echo "The server's identity or a password is not verified"
   elif [[ -z "$FULL" || "$CAPITALS" != (yes|no) ]]; then echo "The list doesn't show exactly one backup with the ID: $SID"
   elif [[ "$KIND" == Part && "$INSIDE" != /* ]]; then echo "The list of files from this backup has no such number: $NUMBER"
   elif (( ${#DRIVE} != 36 )); then echo "Not an encrypted external drive: $TO"
   elif [[ "$DRIVE" == "$SOURCE" ]]; then echo "This is the drive you back up: $TO"
   else
     LINE=$(jq -r "$SHOW" <<< "$LIST" | grep -F "  ID ${FULL:0:8}  ")
     print -r -- "$LINE"
     read -r "SURE?Restore ${${INSIDE:+one part of }:-all of }this backup to $TO, ID $DRIVE. If your originals are not on that drive, type RESTORE: "
   fi
   if [[ "$SURE" == RESTORE && "$(drive "$TO")" == "$DRIVE" ]] && DEST=$(mktemp -d "/Volumes/$TO/Unfinished-$WHEN-XXXXXX"); then
     TEST=
     if touch "$DEST/x"; then
       [[ "$CAPITALS" == yes && -e "$DEST/X" ]] && TEST=capitals || TEST=fine
       rm "$DEST/x" || TEST=
     fi
     if [[ "$TEST" == capitals ]]; then echo "This backup needs a case-sensitive drive"; rmdir "$DEST"
     elif [[ "$TEST" != fine ]]; then echo "This drive could not be tested: $TO"
     else
       FINAL="/Volumes/$TO/$KIND-${DEST##*/Unfinished-}" RESTIC_CACHE_DIR=$(mktemp -d)
       ALL=$(setopt pipefail; box restore "$FULL:$FROM" --no-lock --verify --exclude-xattr com.apple.macl --exclude-xattr com.apple.provenance --overwrite never --target "$DEST" "${ONLY[@]}" --json --verbose=2 | jq -nr "$watch") &&
         [[ "$ALL" == yes && ( -e "$DEST$INSIDE" || -L "$DEST$INSIDE" ) && "$(drive "$TO")" == "$DRIVE" && ! -e "$FINAL" && ! -L "$FINAL" ]] && mv -n "$DEST" "$FINAL" && [[ -d "$FINAL" && ! -e "$DEST" ]] && DONE=yes
     fi
   fi
   echo "Restored and verified: ${DONE:-NO}"
   [[ -z "$DONE" ]] || { echo "Your files are in $FINAL"; echo "This backup is marked: ${LINE##*  }"; }
   ```

   - `The server's identity or a password is not verified`: nothing was restored. Start again at step 3.
   - `The list doesn't show exactly one backup with the ID`: nothing was restored. Paste the block again and type at least eight characters of an ID from the list.
   - `The list of files from this backup has no such number`: nothing was restored. The number has to come from the last list of files, and the ID has to be the same as there.
   - `Not an encrypted external drive`: nothing was restored. Compare the name with the one in Finder, and check in Disk Utility that the drive is external, connected, unlocked and APFS (Encrypted). If it was encrypted only just now, wait until macOS has finished that. Then paste the block again.
   - `This is the drive you back up`: nothing was restored. Use a different drive. This Mac can only tell if it still has rrbackup's records. Otherwise make sure yourself before you type `RESTORE`.
   - `This drive could not be tested`: nothing was restored. Read the message above it. Check that the drive isn't full or read-only, or use another one.
   - `This backup needs a case-sensitive drive`: nothing was restored. [Erase an empty drive](README.md#erase-a-drive-and-encrypt-it) as **APFS (Case-sensitive, Encrypted)** and use that one.
   - `Restored and verified: NO` after files were restored: don't rely on that folder. Its name starts with `Unfinished-`. Read the message above it, check that the drive is still connected and paste the block again. It makes a new folder.
   - `Left out, because something else was in its place`: another app wrote into the folder while it was filled. Quit all other apps and paste the block again.

4. After `Restored and verified: yes`, open the folder shown below it. The name of a folder with only a part of the backup starts with `Part-`. That line only means that what you chose was restored. A link in there can still open an original, see [Links](RECOVERY.md#links). If the last line isn't `This backup is marked: complete`, files may be missing: see [Incomplete backups](RECOVERY.md#incomplete-backups). It also doesn't mean that this is your last backup. Compare its date and ID with your paper record.

5. Leave the clean shell, which forgets the passwords, and close the Terminal window.

   ```sh
   exit
   ```

## Step 8. Compare the restored files with your drive

**A backup counts only once you have restored it.** Do this after the first backup, and each time you renew your offline copy. It needs no password and no internet.

1. For the offline copy, do step 7 for everything, with `Second Copy` as the drive to restore to.
2. Eject `Second Copy`, connect it again and unlock it with the **Copy** password. Also connect the drive you back up. In Disk Utility, choose **View > Show All Devices** and check that the two are different devices. Quit all other apps, and leave both drives alone until the end.
3. Open a new Terminal window and paste this block. For the copy, type `Second Copy/` and the folder's name, for example `Second Copy/Restored-2026-12-25-1530-ab12cd34-x7Kq2p`. For the originals, type the name of your drive.

   ```zsh
   compare_both() {
     emulate -L zsh
     zmodload -F zsh/stat b:zstat || return 1
     local copy name one two item to x y part= whole= files=0 wrong=0 tags=0
     local -a reply
     read -r "copy?Folder or drive with the copy: "
     read -r "name?Drive with the originals: "
     copy=${copy%/} name=${name%/}
     one="/Volumes/$copy" two="/Volumes/$name"
     if [[ "/$copy/$name/" == */(|.|..)/* || "$name" == */* || ! -d "$one" || ! -d "$two" || -L "$one" || -L "$two" ]]; then echo "No such folder or drive. Nothing was compared."; return 1; fi
     if [[ "$copy" != */* ]]; then
       whole=yes reply=("$one"/(Restored|Verified|Part|Unfinished)-*(N))
       if (( ${#reply} )); then echo "This drive holds restored folders. Type the folder's name too. Nothing was compared."; return 1; fi
     fi
     if [[ "${one:t}" == (Unfinished|Part)-* ]]; then echo "That folder doesn't hold a whole backup. Nothing was compared."; return 1; fi
     if [[ "$(zstat +device "$one")" == "$(zstat +device "$two")" ]]; then echo "Both are on the same drive. Nothing was compared."; return 1; fi
     say() { (( ++wrong > 50 )) || print -r -- "$1: ${(V)2}"; }
     managed() {
       local place
       reply=(-path "${(b)1}/.Trashes")
       for place in .Spotlight-V100 .fseventsd .TemporaryItems .DocumentRevisions-V100; do reply+=(-o -path "${(b)1}/$place"); done
       reply=(-type d '(' "${reply[@]}" ')' -prune -o)
     }
     [[ -z "$whole" ]] && reply=() || managed "$one"
     { command find "$one" -mindepth 1 "${reply[@]}" -print0 && printf 'copy\0'; } | while IFS= read -r -d '' item; do
       if [[ "$item" == copy ]]; then part+=copy; continue; fi
       to="$two${item#"$one"}"
       if [[ -L "$item" ]]; then [[ -L "$to" ]] && zstat -LA x +link "$item" && zstat -LA y +link "$to" && [[ "$x" == "$y" ]]
       elif [[ -d "$item" ]]; then [[ -d "$to" && ! -L "$to" ]]
       elif [[ -p "$item" ]]; then [[ -p "$to" && ! -L "$to" ]]
       elif [[ -f "$item" && "${item:t}" == .DS_Store ]]; then true
       elif [[ -f "$item" ]]; then [[ -f "$to" && ! -L "$to" ]] && command cmp -s "$item" "$to" < /dev/null && (( ++files ))
       else false
       fi || say "Different, or only in the copy" "${item#"$one"/}"
     done
     managed "$two"
     { command find "$two" -xdev -mindepth 1 "${reply[@]}" -print0 && printf 'originals\0'; } | while IFS= read -r -d '' item; do
       if [[ "$item" == originals ]]; then part+=originals; continue; fi
       to="$one${item#"$two"}"
       [[ -e "$to" || -L "$to" || -S "$item" || ( -f "$item" && "${item:t}" == .DS_Store ) ]] && continue
       if [[ -n "$whole" && -f "$item" && ! -L "$item" && "${item:t}" == ._?* && -e "${item:h}/${${item:t}#._}" && "$(od -An -tx1 -N 4 "$item" | tr -d ' \n')" == 00051607 ]]; then (( ++tags )); continue; fi
       say "Only on the drive" "${item#"$two"/}"
     done
     if [[ "$part" != copyoriginals ]]; then echo "Not everything could be read."; return 1; fi
     if (( tags )); then echo "Not compared: $tags files whose names start with ._, in which the old drive keeps the tags of the files next to them."; fi
     if (( wrong || ! files )); then echo "$files files are the same, $wrong items are missing or different."; return 1; fi
     if [[ -n "$whole" ]]; then echo "$files files are the same."; return; fi
     if [[ "${one:t}" == Restored-* && ! -e "${one:h}/Verified-${${one:t}#Restored-}" ]] && mv -n "$one" "${one:h}/Verified-${${one:t}#Restored-}"; then copy="${copy:h}/Verified-${${one:t}#Restored-}"; fi
     print -r -- $'Write this line in your paper record:\n  '"${copy:t}  on ${copy:h}  $files files"
   }
   if compare_both; then echo "The same: yes"; else echo "The same: NO"; fi
   ```

   `The same: yes` means that every file and folder is in both places, with the same contents, and that every link leads to the same place. A restored folder now has a name that starts with `Verified-`. This block doesn't compare tags and dates, and it can't notice a change that is made while it runs. Files named `.DS_Store`, where Finder keeps how it shows a folder, don't matter.

   After `The same: NO`, look at the listed files. A file that you changed after the backup is different, and that is fine. For any other file, keep everything and see [The copy is different](RECOVERY.md#the-copy-is-different).

4. Copy the line into your paper record. After a loss, it tells you which folder to use. Then close the Terminal window and eject both drives. Unplug `Second Copy` and keep it in another building if you can. If you need it one day, see [Restore from Second Copy](RECOVERY.md#restore-from-second-copy).

## Step 9. Finish, and keep it working

Do these points once, after the first backup:

1. If your own drive was already encrypted before you started, give it the new password as in point 6 of [step 8](README.md#step-8-prove-that-you-can-restore) of the guide.
2. Wait until the next day. In Hetzner Console under **Snapshots**, check that an automatic snapshot exists. Then rehearse the worst case, in which someone deleted the backup. This is only practice, so leave automatic snapshots on. Do step 3 with the main username and **Main**, and type the name of the newest snapshot. Then do step 7 for one small folder. Restore it to a spare drive, [erased and encrypted](README.md#erase-a-drive-and-encrypt-it) in the same format as your drive. Only if you have none, use `Second Copy`, and afterwards delete only the new folder whose name starts with `Part-`.
3. If you got restic and rclone in step 1, connect `Second Copy` again and copy the folder `tools` from your home folder to it. In Finder, **Go > Home** shows your home folder. Then you can do step 1 even if they can no longer be downloaded. Test that now: paste the block of step 1 and type `/Volumes/Second Copy/tools`. Then eject and unplug `Second Copy`.
4. Do points 9 and 10 of [step 8](README.md#step-8-prove-that-you-can-restore) of the guide. They say where to keep the sheets, and what to do with an old drive. The printouts that you add to each copy of Sheet 2 must include this page.

Then keep it working. Enter this as repeating events in the Calendar app now, with an alert, because nothing else reminds you.

| When | Do this |
| --- | --- |
| After important changes, and at least once a week | Do steps 3 and 5. |
| Every month | In Hetzner Console, check that new automatic snapshots appear and that less than 75% of the space is used. After a `Complete: yes`, create a manual snapshot. Keep at least the three newest manual ones. |
| Every three months | Renew the offline copy: do steps 3, 5, 6, 7 and 8. Then open several files of every kind on the drive you back up. |
| Every year | Rehearse a loss. On another Mac that you trust, use only Sheet 1 and Sheet 2 from **one** of your two buildings, and `Second Copy`. Do steps 1, 3 and 7 there for one small folder, and restore it to a spare drive, [erased and encrypted](README.md#erase-a-drive-and-encrypt-it) in the same format as your drive. If anything is missing or unreadable, correct it on both copies of the sheets. |

Never delete an older folder on `Second Copy` to make space for a new one. Use an additional drive, [erased and encrypted](README.md#erase-a-drive-and-encrypt-it) with the **Copy** password. If anything looks wrong, delete nothing and go to [RECOVERY.md](RECOVERY.md). For its commands, see [In place of a command](#in-place-of-a-command).

## Change between this page and rrbackup

Never run both at the same time, and use only one Mac at a time.

- **From rrbackup to this page:** there is nothing to prepare. Do step 3 and what you need after it.
- **Back to rrbackup on a Mac that has its records:** `rrbackup backup` shows the backups that you made by hand, because its records don't know them yet. Compare each one with your paper record. If all of them are yours, type `MINE`.
- **To rrbackup on any other Mac:** do [step 2](README.md#step-2-install-rrbackup) of the guide. Then run the command below, and type `MATCHES` if its last line is the same as in your paper record. After that, [save your inventory](README.md#save-your-inventory).

  ```sh
  rrbackup reconnect
  ```

### In place of a command

The other pages use the commands of rrbackup. By hand, do this in their place:

| On the other pages | By hand |
| --- | --- |
| `rrbackup passwords` | Paste the first block of step 2 into a new Terminal window. Then run it for each password that you need, for example `new_password Access`. |
| `rrbackup start` | Steps 3 and 4 |
| `rrbackup backup` | Steps 3 and 5 |
| `rrbackup list` | Step 3, then `list` |
| `rrbackup find` and `rrbackup restore` | Steps 3 and 7 |
| `rrbackup check` | Steps 3 and 6 |
| `rrbackup compare` | The block in step 8 |
| `rrbackup rescue` | Step 3 with the main username, **Main** and the name of a snapshot, then step 7 |
| `rrbackup keys` | Step 3, once with the sub-account and once with the main username. Its line `In the folder for SSH keys` shows what is in the folder of that login. Other folders are not looked at, and only rrbackup can turn keys off. By hand, ask Hetzner to remove them. |
| `rrbackup records` and `rrbackup recover` | By hand there is no saved inventory. Compare the list of backups with your paper record, then do step 7. |
| `rrbackup reconnect` | Nothing. This page works on any Mac. |

## What you have to check yourself

These commands store, check and restore the same data as rrbackup. But rrbackup also does this by itself:

- **It knows your backups.** It keeps a list of them on the Mac and proves with a saved value that none is missing or was changed. By hand, only your paper record shows that. So write down every backup, and compare number, date and ID each time.
- **It recognizes your drive by its ID** and refuses another one with the same name. By hand, make sure that the right drive is connected.
- **It looks at the whole drive twice after a backup,** says from what time its result holds, and warns if much more changed than usual. By hand, step 5 looks once, so leave the drive alone until it has finished.
- **It lists what a restore can't bring back as it was,** such as links that still open an original, and compares names, sizes and dates of the restored files with the backup's own list. By hand, restic compares the contents of the files, and step 8 compares them with your drive.
- **It compares tags and dates,** and it checks that `Second Copy` is a different device than your drive. By hand, you look at that yourself.
- **It gives up on damaged data after three tries** and says which file it is. restic itself tries again for up to 15 minutes, with messages that are hard to follow.
