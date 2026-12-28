# Get your files back from Hetzner

Print this page and keep it with Sheet 2. It refers to the sheets, passwords and steps in the [guide](README.md).

| What happened | Go to |
| --- | --- |
| Files deleted, changed or damaged on the drive | [Restore files](#restore-files) |
| The drive is broken or lost | [Replace the drive](#replace-the-drive) |
| The Mac is broken, lost or stolen | [Use a new Mac](#use-a-new-mac) |
| The online backup was deleted or damaged | [If the online backup is gone](#if-the-online-backup-is-gone) |
| You saved an inventory and want proof that no backup is missing | [Verified recovery](#verified-recovery) |
| The Mac or a sheet was stolen, or someone may know a password | [Lock someone out](#lock-someone-out) |
| rrbackup shows a message | [When something goes wrong](#when-something-goes-wrong) |

**In every case: erase nothing and delete nothing until your files are back and you have opened them.** That includes damaged drives, old copies and snapshots.

A restore always goes into a new folder. It never changes existing files or the backup.

## Restore files

1. If you don't know where the file was, look for it. `*` stands for any text, so `*.jpg` finds every JPEG file. The answer shows the path and which backups contain it.

   ```sh
   rrbackup find
   ```

2. Connect an encrypted drive other than the one you back up. Then run:

   ```sh
   rrbackup restore
   ```

3. Answer its questions:
   - **Where is the backup stored** and **username:** it asks this only on a Mac without records of the backup. Both are on Sheet 2.
   - **Backup number:** one from before the problem. rrbackup offers the newest one, for which you press Return, only if it is `complete` and this Mac's records match the online backup exactly. Otherwise it says why. Compare number, date and ID with your paper record and type the number you want.
   - **Path:** exactly as `rrbackup find` shows it, for example `/Trips/Day One.jpg`. For a whole folder, `/Trips`. Press Return for everything.
   - **Drive to restore to:** its name as in Finder, or `THIS MAC` for the Mac's own disk.
4. Wait for `RESTORE COMPLETE`. It means that this backup was restored without errors, not that it is your last one. The last two lines show which backup it was and the folder with your files. Compare date and ID with your paper record. Open the files before you delete anything else.

   `RESTORED, BUT FILES MAY BE MISSING` means that the files are intact, but there may be others or newer ones. The lines below it say why.

Your paper record is a check by hand. To prove that no backup is missing or was changed, use [Verified recovery](#verified-recovery) instead.

## Replace the drive

1. Take a new, empty drive, not `Second Copy`. Encrypt it as in [Erase a drive and encrypt it](README.md#erase-a-drive-and-encrypt-it), with the **Drive** password. Give it **exactly the same name** as the old one. Never connect both at the same time.
2. Run `rrbackup restore`. Choose the newest `complete` backup from before the problem, as in [Restore files](#restore-files). Press Return for everything. Type the new drive's name.
3. After `RESTORE COMPLETE`, open the drive in Finder. Press **Shift-Command-period** to show hidden files. Open the `Restored-…` folder, press **Command-A**, then **Command-C**. Go back to the top level of the drive and press **Option-Command-V** to move everything there. Delete the empty `Restored-…` folder.
4. Run `rrbackup backup`. It notices that this is a different drive. Type `REPLACED`.

If the old drive was stolen, someone who also finds the Drive password can read it. The online backup stays safe.

## Use a new Mac

You need Sheet 1 and Sheet 2. Nothing from the old Mac is needed, but a saved inventory also proves that no backup is missing.

1. If the old Mac was stolen, do the first part of [Lock someone out](#lock-someone-out) now, from your phone.
2. Do [step 1](README.md#step-1-secure-the-mac) and [step 2](README.md#step-2-install-rrbackup) of the guide. Don't make new passwords yet and **don't run `rrbackup start`**. In step 2, use the `backup-main` folder from `Second Copy` and the installer's SHA-256 from Sheet 2. **Never skip that check,** because another program could have changed the folder since you saved it. If the check fails, or if you don't have both, get the current version from GitHub and its SHA-256 from whoever reviewed it. If you can't get that either, use [Restore without rrbackup](#restore-without-rrbackup).
3. If the old Mac was stolen, do the rest of [Lock someone out](#lock-someone-out).
4. Choose one:
   - **With a saved inventory (best):** follow [Verified recovery](#verified-recovery). It restores your files, and `ADOPT` at the end continues the backup on this Mac.
   - **Without one:** follow [Restore files](#restore-files) to get your files. To continue the backup, connect the drive you back up and run the command below. Compare the last backup it lists with your paper record. Type `MATCHES` only if number, date and ID are the same. If your record is newer or its number is higher, go to [Backups are missing](#backups-are-missing).

   ```sh
   rrbackup reconnect
   ```

## Verified recovery

This restores files and proves that the list of online backups is exactly the one you saved. You need a file from the `Records` stick, such as `Inventory-2026-12-25-1530-ab12cd34.json`, and the `Inventory SHA-256` value that belongs to it. The last part of the file's name is the start of its value.

1. Connect `Records` and an encrypted drive to restore to. Unlock both.
2. In Finder, select the newest inventory file on `Records` and press **Option-Command-C**. Then run:

   ```sh
   rrbackup recover
   ```

3. At `Path of your saved inventory file`, press **Command-V** and Return. Then enter the saved value.
4. Type the passwords. rrbackup compares the list of backups. After `Every backup in the inventory is there, and no others`, the rest is the same as in [Restore files](#restore-files).
5. If this Mac has no records yet, open the restored files, then answer the last question. Type `ADOPT` to continue the backup on this Mac, or press Return to change nothing.

If it says `This inventory does not match the online backup`, look at the list above that message:

- **Backups with no record:** a newer backup was made after you saved this file. If all of them are in your paper record, use `rrbackup restore` for files and `rrbackup reconnect` to continue. If not, see [Unknown backups](#unknown-backups).
- **Backups that are gone:** go to [Backups are missing](#backups-are-missing).

## If the online backup is gone

Hetzner's snapshots are read-only copies of the whole Storage Box. Nobody can change them with the Main or Access password.

**Never use the restore or rollback button in Hetzner Console.** It permanently deletes everything newer than the snapshot you choose, including newer snapshots.

1. In [Hetzner Console](https://console.hetzner.com/) open the Storage Box, then **Snapshots**. **Turn off automatic snapshots.** Existing ones stay, and new ones no longer push out the good ones. Delete no snapshot. Check that **Display snapshot directory** is on.
2. Connect an encrypted drive with enough space. If only `Second Copy` is left, use it only if there is room for a new folder next to the old one. Run:

   ```sh
   rrbackup rescue
   ```

3. Answer its questions:
   - **Storage Box main username:** such as `u123456`, without `-sub1`.
   - **Directory of the sub-account:** press Return for `mac-drive`.
   - **Passwords:** Main, Crypt, Salt and Restic.
   - **Hetzner snapshot:** the newest one from before the problem.
   - **Type OTHER:** only if you are opening an older Storage Box on purpose.
   - The rest is the same as in [Restore files](#restore-files). If it warns that backups are missing, they are newer than this snapshot, or were already gone when it was made. If your paper record has a newer backup, try the snapshots from before and after this one too.
4. Wait for `RESTORE COMPLETE`, or after such a warning for `RESTORED, BUT FILES MAY BE MISSING`. Compare date and ID with your paper record, and open some files.
5. Then [start a new backup](#start-a-new-backup). Keep the old Storage Box until the new backup has passed step 8 of the guide.

## Lock someone out

Do this when your Mac or Sheet 2 was stolen, when someone may know the Access or Main password, or when a backup has disappeared. A new password alone is not enough: someone who had the old one may have added a way in that needs no password.

From a device you trust, such as your phone:

1. Log in at [accounts.hetzner.com](https://accounts.hetzner.com/). Change the password, check that two-factor authentication is on and still yours, and end all other sessions if that is offered. Do the same for the email account you use with Hetzner.
2. In [Hetzner Console](https://console.hetzner.com/) open the Storage Box. Turn off **External Reachability** and **SSH Support**, for the Storage Box and for every sub-account. This blocks new logins from the internet while you do the rest.
3. Under **Snapshots**, check that snapshots from before the problem exist. Delete none. If backups were deleted or damaged, or may have been, turn off automatic snapshots for now.
4. Remove everything you don't recognize: sub-accounts of the Storage Box, members of the project, and API tokens in the project's security settings.

On a Mac you trust, with [rrbackup installed](README.md#step-2-install-rrbackup):

5. Run `rrbackup passwords`. Copy only the new **Main** and **Access** passwords onto both copies of Sheet 2 and cross out the old ones. Ignore the other five. **Your old Crypt, Salt, Restic, Drive and Copy passwords stay valid, and you still need them.**
6. In Hetzner Console, use **Reset Password** for the Storage Box and enter the new Main password. Do the same for the sub-account with the new Access password.
7. Turn on **SSH Support** and **External Reachability** again for the Storage Box and your own sub-account. Leave everything else off.
8. Find SSH keys, which work without any password. Type `Hetzner` and the main username, such as `u123456`. If it lists any, type `DISABLE`. Wait for `NO SSH KEYS`.

   ```sh
   rrbackup keys
   ```

9. Run `rrbackup list` and compare the last line with your paper record. If backups are gone, go to [If the online backup is gone](#if-the-online-backup-is-gone).
10. If you turned off automatic snapshots and nothing is missing, turn them on again. Check the next day that a new one appears.

If something changes again after this, someone may still be connected. Turn off **External Reachability**, ask Hetzner support to end all connections, and [start a new backup](#start-a-new-backup).

If **Sheet 1** or one of the passwords on it may be known, do all of the above. Then also:

- **Crypt, Salt or Restic:** these can't be replaced in an existing backup, because anyone who already copied the data could still open that copy. [Start a new backup](#start-a-new-backup).
- **Drive or Copy:** make a new one with `rrbackup passwords`. In Disk Utility, click the drive's name and choose **File > Change Password**. Correct both copies of Sheet 1. Do this for every drive that has this password: Drive also opens `Records`, and Copy opens every offline copy.
- **The FileVault recovery key:** turn FileVault off and on again to get a new one.

## Start a new backup

Use this after an attack, after damage, or when Crypt, Salt or Restic is no longer secret.

**Don't erase any drive for this.** The drive you back up, `Second Copy` and the old Storage Box all stay as they are until the new backup has proven itself.

1. Check that you have your files: open several of every kind on the drive you back up. If they are damaged or gone, first get them back with [Restore files](#restore-files) or from `Second Copy`.
2. Set this Mac's records of the old backup aside. The new name includes the date and time.

   ```sh
   mv ~/.rrbackup ~/rrbackup-old-$(date +%Y-%m-%d-%H%M%S)
   ```

3. Take four new sheets. Run `rrbackup passwords` and copy the new **Main**, **Access**, **Crypt**, **Salt** and **Restic** onto them, as in [step 3](README.md#step-3-make-the-passwords) of the guide. From the old Sheet 1, copy **Drive**, **Copy** and the FileVault recovery key, because your drives and your Mac keep them. From the old Sheet 2, copy the installer's SHA-256 and what you still need for your account at Hetzner. Mark the old sheets `OLD` with the old username, and keep them.
4. **Skip step 4 of the guide.** Your drives are already encrypted.
5. Do [step 5](README.md#step-5-set-up-the-online-storage) for a **second, new Storage Box**, then [step 6](README.md#step-6-connect-and-test) and [step 7](README.md#step-7-make-the-first-backup).
6. Do [step 8](README.md#step-8-prove-that-you-can-restore) from its second point. If `Second Copy` has no room for another full copy, use an additional empty drive. Never delete the old copy to make room.
7. Check the next day that an automatic snapshot of the new Storage Box exists.
8. Keep the old Storage Box, a manual snapshot in it and the old sheets for as long as you may need older versions of your files. The new backup starts with today's files only. To get files from the old box, run `rrbackup rescue` with the old main username and the old sheets.

## The online storage is getting full

Above 75%, open the Storage Box in Hetzner Console, choose **Rescale** and pick a larger plan. Your data, usernames and passwords stay the same. rrbackup never deletes old backups to make space, because a program that can delete backups can also be misused to delete them.

## When something goes wrong

First run the same command again, unless the message says `DANGER` or that backups are missing. An interruption never harms what is already stored.

| Message | What to do |
| --- | --- |
| `command not found: rrbackup` | Close Terminal and open a new window. If that doesn't help, repeat [step 2](README.md#step-2-install-rrbackup). |
| `invalid active developer path` | A macOS update removed Apple's command line tools. Run `xcode-select --install`. |
| `is missing or unprotected` or `is too old` | Repeat [step 2](README.md#step-2-install-rrbackup), then [update the tools](README.md#update-the-tools). |
| `The server did not answer` | See [No answer](#no-answer). |
| `DANGER: this server is not…` | See [Server identity](#server-identity). |
| `The server refused the login` | See [Login refused](#login-refused). |
| `The folder for the backup already holds other files` | See [Other files are in the way](#other-files-are-in-the-way). |
| `This login also accepts SSH keys` or `This login has a folder for SSH keys that can't be read` | See [SSH keys](#ssh-keys). |
| `These files changed meanwhile` | Someone may be connected right now. [Lock someone out](#lock-someone-out). |
| `Found no backup that these Crypt and Salt passwords open` | You may be using sheets from another backup, or the backup was deleted. Never run `start` for an existing backup. If the sheets are right, see [Backups are missing](#backups-are-missing). |
| `The Restic password does not open this backup` | You may be using Sheet 1 from another backup. |
| `No drive named … is connected and unlocked` | Connect and unlock the drive. Type its name exactly as in Finder. |
| `is not APFS (Encrypted)` | See [step 4](README.md#step-4-encrypt-your-drives). |
| `Operation not permitted` | In **System Settings > Privacy & Security > Files & Folders**, turn on **Removable Volumes** for Terminal. If that is already on, add Terminal under **Privacy & Security > Full Disk Access**. That lets Terminal read everything on the Mac, so turn it off again afterwards. Open a new Terminal window. |
| `disk quota exceeded` | See [The online storage is getting full](#the-online-storage-is-getting-full). |
| `API rate limit exceeded` | GitHub limits how often one internet connection can ask for updates. Wait an hour, then run the update again. |
| `Setup was interrupted` | Run `rrbackup start` again. |
| `What setup created online is gone` | If you didn't delete it yourself, first [lock someone out](#lock-someone-out). Then set this Mac's records aside with the command in [Start a new backup](#start-a-new-backup) and run `rrbackup start` again. Nothing of yours was in it yet. |
| `An access control list on … is unprotected` | Someone changed who may write to rrbackup's folder. Remove the program as in [Remove rrbackup from a Mac](#remove-rrbackup-from-a-mac), but keep the records. Then repeat [step 2](README.md#step-2-install-rrbackup). |
| `That is not the SHA-256 of this Mac's inventory` or `of this file` | See [Inventory does not match](#inventory-does-not-match). |
| `This inventory does not match the online backup` | See [Verified recovery](#verified-recovery). |
| `Other backups appeared or disappeared` | Another Mac may have made a backup at the same time. Your own is stored and recorded. Run `rrbackup list`. If it shows a warning, see [Backups are missing](#backups-are-missing). |
| `is complete was changed or deleted` or `although the notes about them are still there` | See [Backups are missing](#backups-are-missing). |
| `This Mac has no record of some of these backups`, `Stopped because of these backups` or `Some of these are not backups of your drive` | See [Unknown backups](#unknown-backups). |
| `These backups were made from` | The drive needs the same name as before. In Finder, rename it, eject it and connect it again. |
| `the newest backup is not known to be complete` or `NOT CONFIRMED` | See [Incomplete backups](#incomplete-backups). |
| `these backups were made by this Mac but are missing from` or `backups are missing or were changed` | See [Backups are missing](#backups-are-missing). |
| `FILES MAY BE MISSING` | See the section that the lines below it name. |
| `Could not confirm the backup` | The files are stored, but the note that the backup is complete is not. Run `rrbackup backup` again. |
| `The stored data changed during the check` | Another Mac was making a backup, or something else changed the online storage. Wait until no other Mac is backing up and run the check again. If it happens again without another Mac, [lock someone out](#lock-someone-out). |
| `There is no recent interrupted check` | Run `rrbackup check` without `--continue`. |
| `This backup is from a case-sensitive drive` | [Erase an empty drive](README.md#erase-a-drive-and-encrypt-it) as **APFS (Case-sensitive, Encrypted)** and restore to it. |
| `DIFFERENT` | See [The copy is different](#the-copy-is-different). |
| `Both are on the same physical drive`, `One of these is a disk image` or `macOS doesn't say which device holds this drive` | See [Not an offline copy](#not-an-offline-copy). |
| `The drive changed` or `The drive to restore to changed` | The drive was unplugged or replaced while rrbackup was working. Connect the right one and run the command again. |
| `This backup holds no files` | Open the drive in Finder. If your files are gone, don't erase anything. [Restore files](#restore-files) from an earlier backup number. |
| `Your home folder is not on this Mac` | Restore to an encrypted external drive instead of `THIS MAC`. |
| `this Mac reported a problem` | Read the text after `Details`. For `No space left on device`, make space on the Mac's own disk. For `Operation not permitted`, see that row above. |
| `could not clear the clipboard` | If you pasted a password, copy any other text now, so that no other app can read the password. |
| `something unexpected happened` | Update as in [Update the tools](README.md#update-the-tools) and run the command again. Nothing already stored was lost. |
| `already running in another window` | Wait for the other window to finish. |

### No answer

rrbackup got no answer from the server. No password was sent.

1. Check the internet connection and the username.
2. In Hetzner Console, check that **SSH Support** and **External Reachability** are on for both the Storage Box and the sub-account.
3. Some hotel and office networks block port 23. Try another network, for example your phone's hotspot.
4. Look for a known problem on [Hetzner's status page](https://status.hetzner.com/).

### Login refused

The server is the right one, but it didn't accept the username and password.

1. Check the username. rrbackup asks for the sub-account's, such as `u123456-sub1`, except where it says `main username`.
2. Compare the password with both copies of Sheet 2.
3. If it is right on paper, set it again in Hetzner Console with **Reset Password**, exactly as written: **Main** for the Storage Box, **Access** for the sub-account.

### Other files are in the way

The sub-account's directory must hold nothing but the backup, so that no file is ever overwritten. In Hetzner Console, create a new sub-account with a new, empty directory, as in [step 5](README.md#step-5-set-up-the-online-storage). Write its username on Sheet 2, then run `rrbackup start` with it. A backup that is already set up never shows this message.

### Server identity

The server did not prove that it is Hetzner. No password was sent. Someone may be intercepting your connection.

1. Try another network, for example your phone's hotspot. If it works there, don't use the first network for backups.
2. If it fails everywhere, open [Hetzner's list of SSH host keys](https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys) and look at the SHA256 value marked ED25519. rrbackup expects `SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM`.
3. If Hetzner's page shows that same value, don't continue. Ask Hetzner support.
4. If Hetzner has published a new value, rrbackup needs an update. Until then, you can [restore without rrbackup](#restore-without-rrbackup) and compare with the new value.

### Backups are missing

Backups that existed are gone, or your paper record is newer than the newest online backup. rrbackup never deletes backups, so someone or something else did.

The same applies if only a note is gone or changed. With every backup, rrbackup stores a note that says whether it is complete, and it never changes that note.

1. **Leave your drive and `Second Copy` unplugged** until you know that this Mac is safe.
2. [Lock someone out](#lock-someone-out).
3. If you suspect malware on the Mac, erase the Mac and [set it up as a new one](#use-a-new-mac). Erase no other drive.
4. On a Mac you trust, `rrbackup list` shows which backups are left. You can still restore from them. To see whether everything that is left can be read, use the command below. It proves nothing about what is gone, and it works only on a Mac with records of this backup.

   ```sh
   rrbackup check --data-only
   ```

5. Go to [If the online backup is gone](#if-the-online-backup-is-gone).

### Unknown backups

The online backup holds one that this Mac has no record of. Look at the date and time.

- **You made it**, on another Mac or in a backup that was interrupted near the end: run `rrbackup backup` again and type `MINE`. If it is your last backup and it is in your paper record, you only forgot to save its inventory value. Type `MINE` too.
- **You didn't:** someone else has the Access, Crypt, Salt and Restic passwords, or put back an old one. Your own older backups are still there. Follow the steps in [Backups are missing](#backups-are-missing), then [start a new backup](#start-a-new-backup).

If the message is `Some of these are not backups of your drive`, rrbackup didn't make them from this drive. Treat them as made by someone else.

### SSH keys

An SSH key lets someone log in to the online storage without a password, and a new password doesn't change that. This guide never uses one. While one is there, or while the folder for them can't be read, rrbackup doesn't set up or make a backup. Restoring still works.

- **You added it yourself**, for something else: move that use to a different account, then run `rrbackup keys` and type `DISABLE`.
- **It is there at the first setup**, in storage you have only just ordered: run `rrbackup keys` and type `DISABLE`. Then run `rrbackup start` again.
- **The folder can't be read:** someone may have hidden a key there. Ask Hetzner to tell you what is in the folder `.ssh` and to remove it. If you didn't make it yourself, treat it as the next point says.
- **None of these:** someone has had your password. [Lock someone out](#lock-someone-out).

`rrbackup keys` looks in the main directory of the Storage Box and in each directory directly inside it. That covers every sub-account made as the guide says. It looks for files whose names start with `authorized_keys` and leaves all others alone. The keys are renamed, not deleted. Someone who is already connected stays connected, which is why [Lock someone out](#lock-someone-out) has more steps than this.

### Inventory does not match

The value you entered doesn't belong to the records it was compared with. Nothing was changed.

1. Compare it with the last value you saved. Setup and every backup make a new one. For `rrbackup recover`, use the value whose first eight characters are in the file's name.
2. If you didn't save the value of the last backup, or if that backup was interrupted, run `rrbackup backup` and enter the value before it. Only this command accepts it. It lists the last backup and asks whether it is yours. Type `MINE` only if it is in your paper record, or if that backup was interrupted. Then save the new value and use it from now on.
3. If neither works, something else may have changed the records on this Mac. The backup itself is not affected. Set the records aside:

   ```sh
   mv ~/.rrbackup ~/rrbackup-old-$(date +%Y-%m-%d-%H%M%S)
   ```

   Then follow [Verified recovery](#verified-recovery) with your newest saved inventory, and type `ADOPT`. Restoring one small folder is enough.
4. If you find no explanation, suspect malware on this Mac. Go to [Backups are missing](#backups-are-missing).

### Incomplete backups

`rrbackup list` marks every backup:

- **`complete`:** every file could be read, the backup was stored, and a check with a sample of the data passed.
- **`INCOMPLETE, 3 unread`:** 3 files or folders could not be read. Everything else was saved.
- **`NOT CONFIRMED`:** nobody knows. Usually the connection dropped near the end. Its data may be fine, but don't rely on it.

To restore, choose the newest `complete` backup from before the problem. If you need something newer, restore the other one as well, by typing its number. rrbackup then says `RESTORED, BUT FILES MAY BE MISSING`. Look for the missing files in an older backup with `rrbackup find`.

To get a complete backup, see [Files could not be read](#files-could-not-be-read) and run `rrbackup backup` again.

### Files could not be read

The backup was saved, but without the files listed. The full list is in `~/.rrbackup/unread.txt`.

1. Quit apps that use the drive. Try to open one of the listed files in Finder.
2. If the message was `Operation not permitted` or `permission denied`, check the **Operation not permitted** row [above](#when-something-goes-wrong).
3. If the message was `input/output error`, the drive may be failing. Stop using it. [Replace the drive](#replace-the-drive), and get the listed files from an older backup with `rrbackup find`.
4. Run `rrbackup backup` again until it says `BACKUP COMPLETE`.

### The copy is different

`rrbackup compare` found differences. Nothing was changed. Each line shows what differs and where.

| It says | Meaning |
| --- | --- |
| `missing in the copy` | The copy lacks this file or folder. If you added it after the backup, that is expected. Otherwise the copy is not good. |
| `only in the copy` | You deleted, moved or renamed it after the backup, or it was added to the copy. |
| `different contents` | You changed the file after the backup, or one of the two is damaged. Open both. |
| `same contents, different modification date` or `different tags or attributes` | The file itself is identical. Apps and Finder can change these details when you open a file. |
| `a link to a different place` or `a different kind of item` | Look at both in Finder. |
| `can't be read` | See [Files could not be read](#files-could-not-be-read). |

If you can't explain every line, don't rely on this copy and don't delete an older one. Quit apps that use the drive, run `rrbackup backup`, restore again and compare again. For a drive you copied in Finder, copy the missing items again and compare again.

It ignores `.DS_Store` files, the folders macOS manages at the top of a drive, permissions, creation dates, and modification dates that differ by up to two seconds. If the drive with the originals has another format than APFS, it also leaves out files starting with `._` in which macOS keeps tags, and says how many. It compares the tags themselves.

### Not an offline copy

`rrbackup compare --offline` accepts a copy only if it survives the loss of the drive you back up. Nothing was changed.

- **`Both are on the same physical drive`:** they are two parts of one drive and would break or get lost together. Restore to a different drive.
- **`One of these is a disk image`:** a disk image is only a file on some other drive. Restore to a drive of its own.
- **`macOS doesn't say which device holds this drive`:** eject both drives, connect each one directly to the Mac and try again. If the message stays, use another drive.
- **`is not APFS (Encrypted)` or `is not an external drive`:** [erase an empty drive](README.md#erase-a-drive-and-encrypt-it) as described and restore to it.
- **`Give the whole drive for the originals`:** type only the drive's name for the originals, and the drive's name, `/` and the `Restored-…` folder for the copy.

### Damaged backup

Something stored online is no longer what your Mac sent, or is missing.

1. Write down the message and the date. Then read everything again with the command below. If it reaches `DATA CHECKED`, everything stored is intact now, and a bad connection was the likely cause. Run `rrbackup backup` and then `rrbackup check`. If it happens more than once, treat it as damage.

   ```sh
   rrbackup check --data-only
   ```

2. If it fails again, don't delete anything. Your drive and `Second Copy` still have your files.
3. If you need files from the backup, run `rrbackup restore`. It restores everything that isn't damaged and lists the rest. It can try each damaged piece for 15 minutes before it continues. For the rest, see [If the online backup is gone](#if-the-online-backup-is-gone).
4. [Start a new backup](#start-a-new-backup).

### Unusual changes

Much more changed since the last backup than usual. If you added, moved or edited many files, all is well.

If you didn't, ransomware may have changed them, or files may have disappeared from the drive. Don't back up again and don't connect `Second Copy`. Look at the files on the drive. If they are damaged, restore an earlier backup number on a Mac you trust. The older backups are untouched.

### Damaged records on this Mac

The file that lists your backups on this Mac can't be read. The backup itself is not affected. Set the records aside:

```sh
mv ~/.rrbackup ~/rrbackup-old-$(date +%Y-%m-%d-%H%M%S)
```

Then continue as in step 4 of [Use a new Mac](#use-a-new-mac).

## Restore without rrbackup

Your backup uses standard formats. It can be opened with only [restic](https://restic.net/) and [rclone](https://rclone.org/), even if this repository no longer exists. Use this only if `rrbackup restore` can't be used.

You need the paper sheets and an encrypted drive to restore to. In Disk Utility, check that it says APFS (Encrypted).

1. If rrbackup is not installed, download restic and rclone for Mac with Apple silicon from the websites above. Check them as those websites describe. Create a folder named `tools` in your home folder and put the two programs in it, named `restic` and `rclone`.
2. Open Terminal and start a clean shell. It knows nothing from other programs, and it forgets everything when it ends.

   ```sh
   env -i HOME="$HOME" TERM="$TERM" LANG="$LANG" PATH="/Library/RRBackup/tools:$HOME/tools:/usr/bin:/bin:/usr/sbin:/sbin" zsh -f
   ```

3. Paste this whole block. Type the sub-account username, for example `u123456-sub1`.

   ```zsh
   export RCLONE_CONFIG=/dev/null
   PIN=SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM
   VERIFIED= KEYFILE=$(mktemp)
   read -r "LOGIN?Sub-account username: "
   SERVER="$LOGIN.your-storagebox.de" PORT=23 PLACE=backup
   ssh-keyscan -p "$PORT" -t ed25519 "$SERVER" > "$KEYFILE" 2>/dev/null
   [[ "$(ssh-keygen -lf "$KEYFILE" | cut -d ' ' -f 2)" == "$PIN" ]] && VERIFIED=yes
   echo "Server identity verified: ${VERIFIED:-NO, stop here}"
   ```

   Continue only after `Server identity verified: yes`. Otherwise no later block does anything. See [Server identity](#server-identity).

4. Paste this whole block. Type each password exactly as written on paper, with its capital letter and all hyphens.

   ```zsh
   ask() { local p; read -rs "p?$1 password: "; print >&2; print -rn -- "$p" | rclone obscure -; }
   [[ -n "$VERIFIED" ]] && {
     export RCLONE_CONFIG_STORAGE_TYPE=sftp RCLONE_CONFIG_STORAGE_HOST="$SERVER" RCLONE_CONFIG_STORAGE_PORT="$PORT"
     export RCLONE_CONFIG_STORAGE_USER="$LOGIN" RCLONE_CONFIG_STORAGE_SHELL_TYPE=none RCLONE_CONFIG_STORAGE_CONNECTIONS=8
     export RCLONE_CONFIG_STORAGE_HOST_KEY_ALGORITHMS=ssh-ed25519 RCLONE_CONFIG_STORAGE_KNOWN_HOSTS_FILE="$KEYFILE"
     export RCLONE_CONFIG_SECRET_TYPE=crypt RCLONE_CONFIG_SECRET_REMOTE="storage:$PLACE"
     export RCLONE_CONFIG_STORAGE_PASS="$(ask Access)"
     export RCLONE_CONFIG_SECRET_PASSWORD="$(ask Crypt)"
     export RCLONE_CONFIG_SECRET_PASSWORD2="$(ask Salt)"
   }
   ```

5. List the backups. restic asks for the Restic password.

   ```zsh
   [[ -n "$VERIFIED" ]] && restic -r rclone:secret:restic snapshots --no-lock
   ```

   Entries with the tag `drive` are your backups. Compare their IDs with your paper record. A backup is complete if the list also has an entry with the tags `status`, `unread-0` and `of-` followed by that backup's ID.

6. Paste this block. Type the ID, then the backup's path as the list shows it, such as `/Volumes/Family Photos`, and then the name of the drive to restore to. Type names as they are, without quotation marks.

   ```zsh
   read -r "SID?Backup ID: "
   read -r "FROM?Path in the backup: "
   read -r "TO?Drive to restore to: "
   about() { diskutil info -plist "/Volumes/$TO" | plutil -extract "$1" raw -o - - 2>/dev/null; }
   drive() { [[ "/Volumes/$TO" -ef "$(about MountPoint)" && "$(about Internal) $(about FilesystemType) $(about FileVault)" == "false apfs true" ]] && about VolumeUUID; }
   SURE= DONE= DRIVE=$(drive)
   SOURCE=$(plutil -extract uuid raw -o - "$HOME/.rrbackup/state.json" 2>/dev/null)
   if [[ -z "$VERIFIED" ]]; then echo "The server's identity is not verified"
   elif (( ${#DRIVE} != 36 )); then echo "Not an encrypted external drive: $TO"
   elif [[ "$DRIVE" == "$SOURCE" ]]; then echo "This is the drive you back up: $TO"
   else read -r "SURE?Restore to $TO, ID $DRIVE. If your originals are not on that drive, type RESTORE: "; fi
   [[ -n "$VERIFIED" && "$SURE" == RESTORE && -n "$SID" && -n "$FROM" && "$(drive)" == "$DRIVE" ]] && DEST=$(mktemp -d "/Volumes/$TO/Restored-XXXXXXXX") &&
     restic -r rclone:secret:restic restore "$SID:$FROM" --no-lock --verify --exclude-xattr com.apple.macl --exclude-xattr com.apple.provenance --overwrite never --target "$DEST" &&
     [[ "$(drive)" == "$DRIVE" ]] && DONE=yes
   echo "Restored and verified: ${DONE:-NO}"
   ```

   - `The server's identity is not verified`: nothing was restored. Start again at point 3.
   - `Not an encrypted external drive`: nothing was restored. Compare the name with the one in Finder, and check in Disk Utility that the drive is external, connected, unlocked and APFS (Encrypted). Then paste the block again.
   - `This is the drive you back up`: nothing was restored. Use a different drive. This Mac can only tell if it still has its records. Otherwise make sure yourself before you type `RESTORE`.
   - `Restored and verified: NO` after files were restored: don't rely on that folder. Read the message above it, check that the drive is still connected and paste the block again. It makes a new folder.

7. After `Restored and verified: yes`, open the new folder on that drive. Then leave the clean shell, which forgets the passwords, and close the Terminal window.

   ```sh
   exit
   ```

## Remove rrbackup from a Mac

This removes the program. It doesn't touch this Mac's records, your drives or the online backup.

```sh
sudo rm -rf /Library/RRBackup /etc/paths.d/rrbackup
```

Remove the records only if you will never use this backup on this Mac again. [Save your inventory](README.md#save-your-inventory) first, because this can't be undone.

```sh
rm -rf ~/.rrbackup ~/Library/Caches/rrbackup
```
