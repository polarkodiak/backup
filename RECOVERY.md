# Get your files back

Print this page and keep it with Sheet 2. It refers to the sheets, passwords and steps in the [guide](README.md).

| What happened | Go to |
| --- | --- |
| Files deleted, changed or damaged on the drive | [Restore files](#restore-files) |
| The drive is broken or lost | [Replace the drive](#replace-the-drive) |
| The Mac is broken, lost or stolen | [Use a new Mac](#use-a-new-mac) |
| The backup at Hetzner was deleted or damaged | [Restore from Hetzner's snapshots](#restore-from-hetzners-snapshots) |
| You saved an inventory and want proof that no backup is missing | [Verified recovery](#verified-recovery) |
| A password may be known to someone else | [Change passwords](#change-passwords) |
| boxbackup shows a message | [When something goes wrong](#when-something-goes-wrong) |

A restore always goes into a new folder. It never changes existing files or the backup.

## Restore files

1. If you don't know where the file was, look for it. `*` stands for any text, so `*.jpg` finds every JPEG file. The answer shows the path and which backups contain it.

   ```sh
   boxbackup find
   ```

2. Connect an encrypted drive other than the one you back up. Then run:

   ```sh
   boxbackup restore
   ```

3. Answer its questions:
   - **Backup number:** one from before the problem. Press Return for the newest.
   - **Path:** exactly as `boxbackup find` shows it, for example `/Trips/Day One.jpg`. For a whole folder, `/Trips`. Press Return for everything.
   - **Drive to restore to:** its name as in Finder, or `THIS MAC` for the Mac's own disk.
4. Wait for `RESTORE COMPLETE`. The last line shows the folder with your files. Open them before you delete anything else.

## Replace the drive

1. Encrypt the new drive as in [Erase a drive and encrypt it](README.md#erase-a-drive-and-encrypt-it). Give it **exactly the same name** as the old one. Never connect both at the same time.
2. Run `boxbackup restore`. Press Return for the newest backup and Return for everything. Type the new drive's name.
3. After `RESTORE COMPLETE`, open the drive in Finder. Press **Shift-Command-period** to show hidden files. Open the `Restored-…` folder, press **Command-A**, then **Command-C**. Go back to the top level of the drive and press **Option-Command-V** to move everything there. Delete the empty `Restored-…` folder.
4. Run `boxbackup backup`. It notices that this is a different drive. Type `REPLACED`.

## Use a new Mac

You need Sheet 1 and Sheet 2. Nothing from the old Mac is needed. If you saved your inventory, step 4 can also prove that no backup is missing.

1. If the old Mac was stolen, first [change the Access and Main passwords](#change-passwords).
2. Do [step 1](README.md#step-1-secure-the-mac) and [step 2](README.md#step-2-install-boxbackup) of the guide. Don't make new passwords and **don't run `boxbackup start`**. If you can't reach GitHub, use the copy of the `backup-main` folder on `Second Copy`.
3. To get files back, follow [Restore files](#restore-files). It works at once.
4. To continue backing up from this Mac, choose one:
   - **With a saved inventory:** follow [Verified recovery](#verified-recovery) and type `ADOPT` at the end.
   - **Without one:** connect the drive and run the command below. Compare the last backup it lists with your paper record. Type `MATCHES` only if it is the same. If your record is newer, backups are missing. Go to [Backups are missing](#backups-are-missing).

   ```sh
   boxbackup reconnect
   ```

## Verified recovery

This restores files and proves that the list of backups at Hetzner is exactly the one you saved. You need the copy of `state.json` and the `Inventory SHA-256` value saved at the same time ([Save your inventory](README.md#save-your-inventory)).

1. Connect the drive with the copy of `state.json`, and an encrypted drive to restore to.
2. In Finder, select the copy of `state.json` and press **Option-Command-C**. Then run:

   ```sh
   boxbackup recover
   ```

3. At `Path of your saved state.json`, press **Command-V** and Return. Then enter the saved value.
4. Type the passwords. boxbackup compares the list of backups. After `Every backup in the inventory is there, and no others`, the rest is the same as in [Restore files](#restore-files).
5. If this Mac has no records yet, open the restored files, then answer the last question. Type `ADOPT` to continue the backup on this Mac, or press Return to change nothing.

If it says `This inventory does not match what is at Hetzner`, look at the list above that message:

- **Backups with no record:** a newer backup was made after you saved this copy. Use a newer copy. Without one, use `boxbackup restore` for files and `boxbackup reconnect` to continue.
- **Backups that are gone:** go to [Backups are missing](#backups-are-missing).

## Restore from Hetzner's snapshots

Hetzner's snapshots are read-only copies of the whole Storage Box. Nobody can change them with the Main or Access password.

**Never use the restore or rollback button in Hetzner Console.** It permanently deletes everything newer than the snapshot you choose, including newer snapshots.

1. In [Hetzner Console](https://console.hetzner.com/) open the Storage Box, then **Snapshots**. **Turn off automatic snapshots.** Existing ones stay, and new ones no longer push out the good ones. Check that **Display snapshot directory** is on.
2. Connect an encrypted drive with enough space and run:

   ```sh
   boxbackup rescue
   ```

3. Answer its questions:
   - **Storage Box main username:** such as `u123456`, without `-sub1`.
   - **Directory of the sub-account:** press Return for `mac-drive`.
   - **Passwords:** Main, Crypt, Salt and Restic.
   - **Hetzner snapshot:** the newest one from before the problem.
   - The rest is the same as in [Restore files](#restore-files).
4. Wait for `RESTORE COMPLETE` and open some files.
5. Then [start a new backup](#start-a-new-backup). Keep the old Storage Box until the new backup is complete, checked and restored once.

## Change passwords

**Access or Main**, for example after your Mac was stolen. This is quick and doesn't change the backup:

1. Run `boxbackup passwords` on a Mac you trust. Copy only the new **Main** and **Access** passwords onto Sheet 2 and cross out the old ones. Ignore the other four. **Your old Crypt, Salt and Restic passwords stay valid, and you still need them.**
2. In Hetzner Console, use **Reset Password** for the Storage Box and enter the new Main password. Do the same for the sub-account with the new Access password.
3. Check the **Snapshots** page. If backups were deleted, go to [Restore from Hetzner's snapshots](#restore-from-hetzners-snapshots).

**Crypt, Salt or Restic.** These can't be replaced in an existing backup, because anyone who already copied the data could still open that copy. First change Access and Main as above. Then [start a new backup](#start-a-new-backup) with new passwords.

**Drive.** In Disk Utility, select the drive and choose **File > Change Password**.

**Your Hetzner account.** Change it at [accounts.hetzner.com](https://accounts.hetzner.com/), and check that two-factor authentication is still on.

## Start a new backup

Use this after an attack, after damage, or when Crypt, Salt or Restic is no longer secret.

1. Set this Mac's records of the old backup aside. If this says that `boxbackup-old` exists, use another name.

   ```sh
   mv -n ~/.boxbackup ~/boxbackup-old
   ```

2. Follow the guide from [step 3](README.md#step-3-make-the-passwords): new passwords, new sheets and a **second, new Storage Box**. Label the old sheets `OLD` and keep them.
3. Keep the old Storage Box and the old sheets for as long as you may need older versions of your files. The new backup starts with today's files only. To get files from the old box, run `boxbackup rescue` with the old main username and the old sheets. It works as long as the old box has Hetzner snapshots, so keep a manual one there.

## The Storage Box is getting full

Above 75%, open the Storage Box in Hetzner Console, choose **Rescale** and pick a larger plan. Your data, usernames and passwords stay the same. boxbackup never deletes old backups to make space, because a program that can delete backups can also be misused to delete them.

## When something goes wrong

First run the same command again, unless the message says `DANGER` or that backups are missing. An interruption never harms what is already stored.

| Message | What to do |
| --- | --- |
| `command not found: boxbackup` | Close Terminal and open a new window. If that doesn't help, repeat [step 2](README.md#step-2-install-boxbackup). |
| `invalid active developer path` | A macOS update removed Apple's command line tools. Run `xcode-select --install`. |
| `is missing or unprotected` or `is too old` | Repeat [step 2](README.md#step-2-install-boxbackup), then [update the tools](README.md#update-the-tools). |
| `Hetzner did not answer` | Check the internet connection and the username. In Hetzner Console, check that SSH Support and External Reachability are on for both the Storage Box and the sub-account. Some hotel and office networks block port 23, so try another network. |
| `DANGER: this server is not…` | See [Server identity](#server-identity). |
| `Hetzner refused the login` | Check the username. If the Access or Main password is right on paper, set it again at Hetzner with **Reset Password**, exactly as written. |
| `Found no backup that these Crypt and Salt passwords open` | You may be using sheets from another backup, or the backup was deleted. Never run `start` for an existing backup. If the sheets are right, see [Backups are missing](#backups-are-missing). |
| `The Restic password does not open this backup` | You may be using Sheet 1 from another backup. |
| `No drive named … is connected and unlocked` | Connect and unlock the drive. Type its name exactly as in Finder. |
| `is not APFS (Encrypted)` | See [step 4](README.md#step-4-encrypt-your-drives). |
| `Operation not permitted` | In **System Settings > Privacy & Security > Files & Folders**, turn on **Removable Volumes** for Terminal. If that is already on, add Terminal under **Privacy & Security > Full Disk Access**. Then open a new Terminal window. |
| `disk quota exceeded` | See [The Storage Box is getting full](#the-storage-box-is-getting-full). |
| `API rate limit exceeded` | GitHub limits how often one internet connection can ask for updates. Wait an hour, then run the update again. |
| `Setup was interrupted` | Run `boxbackup start` again. |
| `What setup created at Hetzner is gone` | See [Start a new backup](#start-a-new-backup). You can keep the same Storage Box, but create a new sub-account with a new, empty directory. |
| `That is not the SHA-256 of this inventory` | See [Inventory does not match](#inventory-does-not-match). |
| `This inventory does not match what is at Hetzner` | See [Verified recovery](#verified-recovery). |
| `Other backups appeared or disappeared` | Another Mac may have made a backup at the same time. Your own is stored and recorded. Run `boxbackup list`. If it shows a warning, see [Backups are missing](#backups-are-missing). |
| `Some of these are not backups of your drive` | See [Unknown backups](#unknown-backups). |
| `These backups were made from` | The drive needs the same name as before. In Finder, rename it, eject it and connect it again. |
| `The newest backup is or may be missing some files` | Run the command again and type a backup number from the list instead of pressing Return. |
| `The drive changed` or `The drive to restore to changed` | The drive was unplugged or replaced while boxbackup was working. Connect the right one and run the command again. |
| `This backup holds no files` | Open the drive in Finder. If your files are gone, don't erase anything. [Restore files](#restore-files) from an earlier backup number. |
| `Your home folder is not on this Mac` | Restore to an encrypted external drive instead of `THIS MAC`. |
| `this Mac reported a problem` | Read the text after `Details`. For `No space left on device`, make space on the Mac's own disk. For `Operation not permitted`, see that row above. |
| `something unexpected happened` | Update as in [Update the tools](README.md#update-the-tools) and run the command again. Nothing already stored was lost. |
| `already running in another window` | Wait for the other window to finish. |

### Server identity

The server did not prove that it is Hetzner. No password was sent. Someone may be intercepting your connection.

1. Try another network, for example your phone's hotspot. If it works there, don't use the first network for backups.
2. If it fails everywhere, open [Hetzner's list of SSH host keys](https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys) and look at the SHA256 value marked ED25519. boxbackup expects `SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM`.
3. If Hetzner's page shows that same value, don't continue. Ask Hetzner support.
4. If Hetzner has published a new value, boxbackup needs an update. Until then, you can [restore without boxbackup](#restore-without-boxbackup) and compare with the new value.

### Backups are missing

Backups that existed are gone, or your paper record is newer than the newest backup at Hetzner. boxbackup never deletes backups, so someone or something else did.

1. **Leave your drive and `Second Copy` unplugged** until you know that this Mac is safe.
2. In Hetzner Console, turn off automatic snapshots. Existing ones stay.
3. From a device you trust, [change the Main, Access and Hetzner account passwords](#change-passwords).
4. If you suspect malware on the Mac, erase it and [set it up as a new Mac](#use-a-new-mac).
5. [Restore from Hetzner's snapshots](#restore-from-hetzners-snapshots).

### Unknown backups

Hetzner holds a backup that this Mac has no record of. Look at the date and time.

- **You made it**, on another Mac or in a backup that was interrupted at the very end: run `boxbackup backup` again and type `MINE`. `boxbackup list` then shows that older one as `may be INCOMPLETE`, because this Mac can't know whether every file could be read. The new backup holds everything.
- **You didn't:** someone else has the Access, Crypt, Salt and Restic passwords, or put back an old one. Your own older backups are still there. Follow the steps in [Backups are missing](#backups-are-missing), then [start a new backup](#start-a-new-backup).

If the message is `Some of these are not backups of your drive`, boxbackup didn't make them from this drive. Treat them as made by someone else.

### Inventory does not match

The value you entered doesn't belong to the records it was compared with.

1. Compare it with the last value you saved. Setup, every backup and every full check make a new one. For `boxbackup recover`, use the value you saved together with that copy of `state.json`.
2. If the last backup or check was interrupted, you may not have saved its value. Run `boxbackup list`. If it shows no warning, and nothing newer than your paper record except that interrupted backup, run `boxbackup backup` without `--verify-inventory` and save the last value it shows.
3. If nothing explains the difference, something else changed the records on this Mac. Go to [Backups are missing](#backups-are-missing).

### Files could not be read

The backup was saved, but without the files listed. The full list is in `~/.boxbackup/unread.txt`.

1. Quit apps that use the drive. Try to open one of the listed files in Finder.
2. If the message was `Operation not permitted` or `permission denied`, check the **Operation not permitted** row [above](#when-something-goes-wrong).
3. If the message was `input/output error`, the drive may be failing. Stop using it. [Replace the drive](#replace-the-drive), and get the listed files from an older backup with `boxbackup find`.
4. Run `boxbackup backup` again until it says `BACKUP COMPLETE`.

### Damaged backup

Something stored at Hetzner is no longer what your Mac sent, or is missing.

1. Run `boxbackup check` again. It continues with the part that failed. If it now reaches `FULL CHECK COMPLETE`, the connection was the cause.
2. If it fails again, don't delete anything. Your drive and `Second Copy` still have your files.
3. If you need files from the backup, run `boxbackup restore`. It restores everything that isn't damaged and lists the rest. It can try each damaged piece for 15 minutes before it continues. For the rest, [restore from Hetzner's snapshots](#restore-from-hetzners-snapshots).
4. [Start a new backup](#start-a-new-backup).

### Unusual changes

Much more changed since the last backup than usual. If you added, moved or edited many files, all is well.

If you didn't, ransomware may have changed them, or files may have disappeared from the drive. Don't back up again and don't connect `Second Copy`. Look at the files on the drive. If they are damaged, restore an earlier backup number on a Mac you trust. The older backups are untouched.

### Damaged records on this Mac

The file that lists your backups on this Mac can't be read. The backup itself is not affected. Set the file aside and connect again:

```sh
mv -n ~/.boxbackup/state.json ~/.boxbackup/damaged-state.json
```

```sh
boxbackup reconnect
```

## Restore without boxbackup

Your backup uses standard formats. It can be opened with only [restic](https://restic.net/) and [rclone](https://rclone.org/), even if this repository no longer exists. Use this only if `boxbackup restore` can't be used.

1. If restic and rclone are not installed, download both from the websites above.
2. Open Terminal and paste this whole block. Type the sub-account username, for example `u123456-sub1`.

   ```zsh
   export PATH="/Library/BoxBackup/tools:$PATH" RCLONE_CONFIG=/dev/null
   read -r "LOGIN?Sub-account username: "
   KEYFILE=$(mktemp)
   ssh-keyscan -p 23 -t ed25519 "$LOGIN.your-storagebox.de" > "$KEYFILE"
   ssh-keygen -lf "$KEYFILE"
   ```

   **Continue only if** the answer shows exactly one ED25519 key with fingerprint `SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM`.

3. Paste this whole block. Type each password exactly as written on paper, with its capital letter and all hyphens.

   ```zsh
   ask() { local p; read -rs "p?$1 password: "; print >&2; print -rn -- "$p" | rclone obscure -; }
   export RCLONE_CONFIG_HETZNER_TYPE=sftp RCLONE_CONFIG_HETZNER_PORT=23
   export RCLONE_CONFIG_HETZNER_HOST="$LOGIN.your-storagebox.de" RCLONE_CONFIG_HETZNER_USER="$LOGIN"
   export RCLONE_CONFIG_HETZNER_HOST_KEY_ALGORITHMS=ssh-ed25519 RCLONE_CONFIG_HETZNER_KNOWN_HOSTS_FILE="$KEYFILE" RCLONE_CONFIG_HETZNER_SHELL_TYPE=none
   export RCLONE_CONFIG_SECRET_TYPE=crypt RCLONE_CONFIG_SECRET_REMOTE=hetzner:backup
   export RCLONE_CONFIG_HETZNER_PASS="$(ask Access)"
   export RCLONE_CONFIG_SECRET_PASSWORD="$(ask Crypt)"
   export RCLONE_CONFIG_SECRET_PASSWORD2="$(ask Salt)"
   ```

4. List the backups. restic asks for the Restic password.

   ```zsh
   restic -r rclone:secret:restic snapshots --no-lock --tag drive
   ```

5. Choose a backup and compare its 8-character ID with your paper record. Replace `SOURCE` with the name of the backed-up drive in the list, and `TARGET` with the encrypted drive to restore to. Then paste the block and type the ID.

   ```zsh
   read -r "SID?Backup ID: "
   DEST=$(mktemp -d "/Volumes/TARGET/Restored-XXXXXXXX") &&
     restic -r rclone:secret:restic restore "$SID:/Volumes/SOURCE" --no-lock --verify --exclude-xattr com.apple.macl --exclude-xattr com.apple.provenance --overwrite never --target "$DEST"
   ```

6. Close the Terminal window. That ends the session that holds the passwords.

## Remove boxbackup from a Mac

[Save your inventory](README.md#save-your-inventory) first if you may still need this backup. This removes the program and its local records. It doesn't touch your drives or the backup at Hetzner.

```sh
sudo rm -rf /Library/BoxBackup /etc/paths.d/boxbackup
```

```sh
rm -rf ~/.boxbackup ~/Library/Caches/boxbackup
```
