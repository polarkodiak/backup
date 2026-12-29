# Get your files back from Hetzner

Print this page and the [guide](README.md), and keep both with Sheet 2. This page refers to the sheets, passwords and steps in the guide.

**In every case: erase nothing and delete nothing until your files are back and you have opened them.** That includes damaged drives, old copies, snapshots and the Mac itself.

**If more than one row fits, do them from top to bottom.** Do nothing twice: if several rows or links lead to the same section or point, the first time is enough. But if you find out something new on the way, for example that the Mac may hold malware, start again at the top and do what fits once more.

| What happened | Go to |
| --- | --- |
| A drive with your files is unlocked right now, but you can't find its password | [Save an unlocked drive](#save-an-unlocked-drive) |
| There is no internet connection, and you need your files now | [Restore from Second Copy](#restore-from-second-copy). Do the other rows when the internet is back. |
| The Mac may hold malware, or something changed that you can't explain | [The Mac may not be safe](#the-mac-may-not-be-safe) |
| The Mac is broken, lost or stolen | [Use a new Mac](#use-a-new-mac) |
| You can't find a sheet, your paper record, or the phone with the authenticator app | [A sheet or your phone is lost](#a-sheet-or-your-phone-is-lost) |
| Someone may know a password, something was stolen, or a backup has disappeared and you don't know why | [Lock someone out](#lock-someone-out) |
| The drive is broken or lost | [Replace the drive](#replace-the-drive) |
| The online backup was deleted or damaged | [If the online backup is gone](#if-the-online-backup-is-gone) |
| You can't find the last `Inventory SHA-256` | [Inventory does not match](#inventory-does-not-match) |
| `Second Copy` or `Records` is broken or lost | [Replace Second Copy or Records](#replace-second-copy-or-records) |
| Files were deleted, changed or damaged on the drive | [Restore files](#restore-files) |
| You need a file that exists only on `Second Copy` | [Restore from Second Copy](#restore-from-second-copy) |
| You saved an inventory and want proof that no backup is missing | [Verified recovery](#verified-recovery) |
| rrbackup shows a message | [When something goes wrong](#when-something-goes-wrong) |

A restore always goes into a new folder. It never changes existing files or the backup.

## Save an unlocked drive

Use this if a drive with your files is connected and unlocked, but you can't find its password anywhere: not on paper and not in your password manager. The files may be readable only there, and only until this drive is ejected or the Mac restarts.

1. **If this Mac may hold malware, turn off its Wi-Fi and Bluetooth and unplug its network cable now.** Leave Bluetooth on only if its only keyboard or mouse needs it. In every case, **leave the drive exactly as it is.** Don't eject or unplug it, and don't change or erase it. Don't restart, shut down or log out of the Mac, don't close its lid and don't install updates. Connect the Mac to power. Then run the command below, which keeps the Mac awake, and leave its Terminal window open.

   ```sh
   caffeinate -ims
   ```

2. **If this Mac may hold malware,** do [Save an unlocked drive from an unsafe Mac](#save-an-unlocked-drive-from-an-unsafe-mac) instead of the next points.
3. Get an empty drive with enough space. If you have none, buy one. Everything can wait until then.
4. In a second Terminal window, run `rrbackup passwords`. Take two sheets of paper and copy **Drive** from it by hand onto both. Label them **Sheet 1**, with today's date. You can add the other passwords later. If rrbackup isn't installed on this Mac, install it first, as in [step 2](README.md#step-2-install-rrbackup) of the guide.
5. Encrypt the empty drive:
   - **If you have another Mac that you trust,** unplug every other drive from that one and do points 2 to 8 of [Erase a drive and encrypt it](README.md#erase-a-drive-and-encrypt-it) there, with the new **Drive** password.
   - **If you have only this Mac,** open Disk Utility before you connect the empty drive and choose **View > Show All Devices**. Under **External**, click the top line of the drive with your files. Write down what it says next to **Device**, for example `disk4`. Only this tells two drives of the same kind apart, and it stays the same while the drive is connected. Then connect the empty drive and do points 2 to 7 of [Erase a drive and encrypt it](README.md#erase-a-drive-and-encrypt-it). **Skip its first point, because it would unplug the drive with your files.** Before you click **Erase**, check that **Device** is a different one for the selected line. If it isn't, or if you can't find it, erase nothing and use another Mac.
6. Test the new password before you copy anything. Eject **only the new drive**, connect it again and unlock it by typing the password from paper. Then do the same with the other sheet.
7. In Finder, open the drive with your files, show hidden files with **Shift-Command-period**, press **Command-A**, then **Command-C**. Open the new drive and press **Command-V**. Wait until copying finishes.
8. Compare both. For the originals, type the name of the old drive. For the copy, type the name of the new one. Wait for `SAME`.

   ```sh
   rrbackup compare
   ```

9. Eject **only the new drive**, connect it again, unlock it from paper and open some files on it. The new drive is now your drive with a known password. If you have another empty drive, do points 5 to 9 with that one too, while you still can.
10. Only now may the old drive be ejected. Don't erase it until a new backup has passed step 8 of the guide. Then go back to the table above and do the row for the lost sheet.

### Save an unlocked drive from an unsafe Mac

Use this only if the first two points of [Save an unlocked drive](#save-an-unlocked-drive) sent you here. A program on this Mac may see everything you type, and read and change everything you connect. So this Mac gets only one empty drive, and only a password that opens nothing else.

1. **Keep this Mac off every network until the end.** Leave the window with the command from before open, and don't touch the drive with your files. Connect neither `Second Copy` nor `Records` nor any other drive to it, and **type none of your passwords there**. All of this can wait for days. If you know someone with experience in such cases, ask them first.
2. Get two empty drives with enough space and another Mac that you trust, a new or a borrowed one. If there is no internet connection, wait until it is back. Then do points 2 and 3 of [Use a new Mac](#use-a-new-mac) on that Mac. If you can't install rrbackup there, change nothing on the unsafe Mac and get help first.
3. On the Mac you trust, run `rrbackup passwords`. Take two sheets of paper and copy **Drive** from it by hand onto both. Label them **Sheet 1**, with today's date. You can add the other passwords later.
4. Run it there again, because each time it makes new passwords. Copy only its **Drive** onto a separate piece of paper and write `temporary` next to it.
5. On the Mac you trust, encrypt one empty drive after the other. Each time, unplug every other drive from that Mac and do points 2 to 8 of [Erase a drive and encrypt it](README.md#erase-a-drive-and-encrypt-it). Name the first one `Rescue` and use the **temporary** password. Give the second one the name of the drive with your files and use the new **Drive** password from Sheet 1. If the drive with your files is case-sensitive, both have to be. Unlock the second one also by typing the password from the other sheet. Then eject both.
6. Connect only `Rescue` to the unsafe Mac and unlock it there with the **temporary** password.
7. On the unsafe Mac, open the drive with your files in Finder, show hidden files with **Shift-Command-period**, press **Command-A**, then **Command-C**. Open `Rescue` and press **Command-V**. Wait until copying finishes. If rrbackup is installed there, run the command below, which asks for no password. For the originals, type the name of the drive with your files, and for the copy `Rescue`. `SAME` shows that nothing was forgotten until rrbackup began its last look at both drives. It can't show what malware may have changed.

   ```sh
   rrbackup compare
   ```

8. Eject **only `Rescue`** and connect it to the Mac you trust, together with the second drive. Copy everything from `Rescue` to the second drive in the same way. Run `rrbackup compare` there too, with `Rescue` for the originals and the second drive for the copy, and wait for `SAME`.
9. Open files of every kind on the second drive, old ones and new ones. Open only documents, pictures, music and videos. **Start no program that comes from the old drive.** If something is missing or damaged, repeat the points from 6 on while you still can.
10. Only now may the old drive be ejected. Then shut the unsafe Mac down. The second drive is now your drive with a known password. Erase neither the old drive nor `Rescue` nor the unsafe Mac until a new backup has passed step 8 of the guide. **Use the temporary password for nothing but `Rescue`,** because the unsafe Mac knows it.
11. Go back to the table at the top and do what fits, starting with the first row.

## The Mac may not be safe

1. **Turn off this Mac's Wi-Fi and Bluetooth and unplug its network cable now.** Leave Bluetooth on only if its only keyboard or mouse needs it. Without a network, nobody can go on controlling this Mac from outside. Stop using it, but don't erase it. It may hold things that exist nowhere else: its own files, its list of your backups and copies of parts of the backup. Eject and unplug every drive, unless you can't find a drive's password. In that case, first do [Save an unlocked drive](#save-an-unlocked-drive). Then shut the Mac down.
2. Type no password on it any more. Treat every password that you typed or pasted there as known to someone else. Usually that is **Access**, **Crypt**, **Salt**, **Restic**, **Drive** and **Copy**, your account where the backup is stored, and everything in a password manager on it.
3. Continue on another Mac that you trust, a new or a borrowed one, as in [Use a new Mac](#use-a-new-mac). Copy no program to it from the old one.
4. Erase the old Mac only when all of this is true: your files are back and you have opened them on the other Mac, the new backup has passed step 8 of the guide, and you have saved everything that exists only on the old Mac. For that last part, get help from someone with experience. Copy only documents and pictures, no programs, to an empty drive that you use for nothing else. If `Records` is missing the last inventory, also copy the file `~/.rrbackup/state.json` from the old Mac. `rrbackup recover` accepts it only with the value you saved, which proves that nobody changed it.

## Use a new Mac

Nothing from the old Mac is needed, but a saved inventory also proves that no backup is missing.

1. If the old Mac was stolen or may not be safe, or if you can't find Sheet 2, do points 1 to 5 of [Lock someone out](#lock-someone-out) now, from your phone or another device you trust.
2. Do [step 1](README.md#step-1-secure-the-mac) and [step 2](README.md#step-2-install-rrbackup) of the guide. Don't make new passwords yet and **don't run `rrbackup start`**. In step 2, use the folder `rrbackup-…` from `Second Copy` and the installer's SHA-256 from Sheet 2, as described there. **Never skip that check,** because another program could have changed the folder since you saved it. If the check fails, or if you don't have both, get the current version from GitHub and its SHA-256 from whoever reviewed it. If you can't get that either, use [Restore without rrbackup](#restore-without-rrbackup).
3. Write the new Mac's FileVault recovery key on both copies of Sheet 1, or on paper until you have new sheets. Write `old Mac` next to the old key and keep it for as long as the old Mac may hold something you need.
4. If the old Mac was stolen or may not be safe, or if you can't find Sheet 2, do the rest of [Lock someone out](#lock-someone-out).
5. Continue the backup on this Mac. Do the first of these that fits:
   - **You have already started a new backup on this Mac,** because [Lock someone out](#lock-someone-out) ended with it: you are done here. Skip the next point.
   - **You can't find Sheet 1, the online backup is gone, or someone may know Crypt, Salt or Restic:** this backup can't be continued. Skip the next point. Go back to the table at the top and do the next row that fits, which ends with a new backup.
   - **The drive is broken or lost too:** do points 1 to 3 of [Replace the drive](#replace-the-drive). Then come back and do the next one that fits.
   - **You have a saved inventory and its value (best):** follow [Verified recovery](#verified-recovery). If you have your files already, restoring one small folder is enough. `ADOPT` at the end continues the backup on this Mac.
   - **You have none:** connect the drive you back up and run the command below. Compare the last backup it lists with your paper record. Type `MATCHES` only if number, date and ID are the same. If your record is newer or its number is higher, go to [Backups are missing](#backups-are-missing). If your record is lost too, nothing can prove that this was your last backup. Compare its date with what you remember, and look in it for the newest files you know of.

   ```sh
   rrbackup reconnect
   ```

6. Now this Mac knows the backup. If rrbackup showed a new value, [save your inventory](README.md#save-your-inventory). Then run `rrbackup backup`, copy the `Backup` line into your record and save the inventory again. If the drive is a new one, type `REPLACED` when it asks.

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
   - **Path:** exactly as `rrbackup find` shows it, for example `/Trips/Day One.jpg`. For a whole folder, `/Trips`. Leave out the drive's name. Press Return for everything. If a name has a character that can't be seen or typed, `find` shows its number instead, such as `\u202f`, and it doubles a backslash. Copy all of that too.
   - **Drive to restore to:** its name as in Finder, or `THIS MAC` for the Mac's own disk.
4. Don't open the new folder before the end. Wait for the result:
   - **`RESTORE COMPLETE`,** if you pressed Return for everything: this whole backup was restored without errors, and everything for it is still stored online. It doesn't mean that this is your last backup.
   - **`NOT EVERYTHING IS AS IN THE BACKUP`:** see [the table](#when-something-goes-wrong). Don't use that folder.
   - **`SELECTED FILES RESTORED`,** if you entered a path: these files came from the online backup without errors. It says nothing about the rest of that backup.
   - **`RESTORED, BUT FILES MAY BE MISSING`:** the files are intact, but there may be others or newer ones. The lines below it say why.

   The last two lines show which backup it was and the folder with your files. Compare date and ID with your paper record. Open the files before you delete anything else.

   The folder's name says what is in it: `Restored-` for the whole backup, `Part-` for only the path you entered. `Unfinished-` means that the restore was interrupted, or that something in it isn't as in the backup, so don't use that folder.

5. Copy the files you need from that folder back to the drive you back up. Then run `rrbackup backup` and [save your inventory](README.md#save-your-inventory).

Your paper record is a check by hand. To prove that no backup is missing or was changed, use [Verified recovery](#verified-recovery) instead.

## Replace the drive

1. Take a new, empty drive, not `Second Copy`. Encrypt it as in [Erase a drive and encrypt it](README.md#erase-a-drive-and-encrypt-it), with the **Drive** password. If someone may know that password, use a new one, as in the last point of [Lock someone out](#lock-someone-out). Give the drive **exactly the same name** as the old one. Never connect both at the same time.
2. Get your files onto it. Use the first of these that works:
   - **From the online backup:** run `rrbackup restore`. Choose the newest `complete` backup from before the problem, as in [Restore files](#restore-files). Press Return for everything. Type the new drive's name.
   - **If that is gone or damaged, from Hetzner's snapshots:** do points 1 to 4 of [If the online backup is gone](#if-the-online-backup-is-gone).
   - **If nothing is left online, or without Sheet 2 and access to your account:** do points 3 to 6 of [Restore from Second Copy](#restore-from-second-copy), then skip the next point.
3. After the restore, open the drive in Finder. Press **Shift-Command-period** to show hidden files. Open the `Restored-…` folder, press **Command-A**, then **Command-C**. Go back to the top level of the drive and press **Option-Command-V** to move everything there. Open the `Restored-…` folder once more. Delete it only if it is empty, also with hidden files shown.
4. Go on with the backup. Do the first of these that fits:
   - **The online backup is gone, or someone may know Crypt, Salt or Restic:** [start a new backup](#start-a-new-backup).
   - **This is a new Mac that has no records yet:** do points 5 and 6 of [Use a new Mac](#use-a-new-mac).
   - **Anything else:** if you can't find the last `Inventory SHA-256` you saved, first do [Inventory does not match](#inventory-does-not-match). Then run `rrbackup backup`. It notices that this is a different drive. Type `REPLACED`. After `BACKUP COMPLETE`, copy the `Backup` line into your record and [save your inventory](README.md#save-your-inventory).

If the old drive was stolen, someone who also finds the Drive password can read it. The online backup stays safe.

## Restore from Second Copy

You need `Second Copy`, Sheet 1 for the **Copy** password and a Mac that you trust. You don't need the internet or a storage login, and not even rrbackup.

`Second Copy` holds one folder for each time you renewed it. **Only your paper record shows which of them were compared with your whole drive:** its line names the folder and how many files are in it. The value you saved with it shows whether the folder is still the same.

A name alone proves nothing. rrbackup gives a folder a name that starts with `Verified-` after such a comparison, `Part-` if it holds only some of your files, and `Unfinished-` if the restore was interrupted. But anyone can rename a folder, and an earlier version of rrbackup named all of them `Restored-…`, or gave the name `Verified-` also to a folder of the other two kinds.

1. **If nothing else is left of your files, connect `Second Copy` to no Mac that may not be safe.** Any Mac with macOS 26 or later can read it, also a new or a borrowed one.
2. Take a new, empty drive, not `Second Copy`. [Erase and encrypt it](README.md#erase-a-drive-and-encrypt-it) with the **Drive** password, and give it exactly the same name as the drive you lost.
3. Connect `Second Copy` and unlock it with the **Copy** password. Choose the folder in the last line about `Second Copy` in your paper record. **Without that line, nothing shows which folder is complete.** Then begin with the newest one that starts with `Verified-`, whose date is in its name. Look for what is missing in the other folders, compare with what you remember and with any other place that has some of your files, and keep every folder.
4. In Finder, click that folder on `Second Copy` once, press **Command-O** to open it and show hidden files with **Shift-Command-period**. Press **Command-A**, then **Command-C**. Open the new drive and press **Command-V**. **Copy, never move,** and open or change no file on `Second Copy`.
5. Compare the two:
   - **If rrbackup is installed on this Mac,** run the command below. For the originals, type `Second Copy/` and the folder's name. For the copy, type the new drive's name.

     ```sh
     rrbackup compare
     ```

     Wait for `SAME`. It means that the new drive had everything that was in this folder when the two were compared. After `CHANGED DURING THE COMPARISON`, quit all other apps and run it again. Then compare the number of files with your paper record, and the value after `Contents SHA-256` with the one you saved for this folder:
     - **It is the same, with `2-` in front:** the names, contents and tags of all files are what they were that day.
     - **Yours has no `2-` in front:** it is from an earlier version of rrbackup. The last lines of the answer say what it has to be the same as. If that is the value in the very last line, it proves the names and contents, but not the tags.
     - **It is different:** something on `Second Copy` was changed or damaged since then. Keep everything, and look for good versions of your files in the older folders and in the online backup.
     - **You have no saved value or no line on paper:** nothing proves that this folder is complete and unchanged. Look into the others too, as in point 3.

   - **If it isn't,** paste this whole block, which works on every Mac. Type the folder's name, then the new drive's name. `NO DIFFERENCE` means that every file in this folder is on the new drive too, with the same contents. Compare the number of files with your paper record. This block doesn't look at tags or dates, it can't notice changes that are made while it runs, and it can't tell whether `Second Copy` itself was changed. Files named `.DS_Store`, where Finder keeps how it shows a folder, are only counted. So write `not compared yet` in your record and do the point above as soon as rrbackup is installed. After `NOT THE SAME`, copy what it lists once more and paste the block again.

     ```zsh
     same_files() {
       emulate -L zsh
       zmodload -F zsh/stat b:zstat || return 1
       local one="/Volumes/Second Copy/$1" two="/Volumes/$2" item to x y all= files=0 wrong=0 views=0
       if [[ -z "$1" || -z "$2" || ! -d "$one" || ! -d "$two" ]]; then echo "No such folder or drive. Nothing was compared."; return 1; fi
       if [[ "$(zstat +device "$one")" == "$(zstat +device "$two")" ]]; then echo "Both are on the same drive. Nothing was compared."; return 1; fi
       { command find "$one" -mindepth 1 -print0 && printf 'complete\0'; } | while IFS= read -r -d '' item; do
         if [[ "$item" == complete ]]; then all=yes; continue; fi
         to="$two${item#"$one"}"
         if [[ -L "$item" ]]; then [[ -L "$to" ]] && zstat -LA x +link "$item" && zstat -LA y +link "$to" && [[ "$x" == "$y" ]]
         elif [[ -d "$item" ]]; then [[ -d "$to" && ! -L "$to" ]]
         elif [[ -f "$item" && "${item:t}" == .DS_Store ]]; then (( ++views ))
         elif [[ -f "$item" ]]; then [[ -f "$to" && ! -L "$to" ]] && command cmp -s "$item" "$to" < /dev/null && (( ++files ))
         else false
         fi || { (( ++wrong > 50 )) || print -r -- "Missing or different: ${(V)item#"$one"/}"; }
       done
       if [[ "$all" == yes && $wrong == 0 && $files != 0 ]]; then echo "NO DIFFERENCE in $files files. Tags, dates and $views .DS_Store files were not compared."
       else echo "NOT THE SAME. $files files are the same, $wrong items are missing or different.${${all:- Not everything on Second Copy could be read.}#yes}"; return 1; fi
     }
     read -r "ONE?Folder on Second Copy: "; read -r "TWO?New drive: "; same_files "$ONE" "$TWO"
     ```

6. Eject and unplug `Second Copy`. Then open some files on the new drive.
7. You have your files again. When you have the internet, go back to the table at the top and do the next row that fits. In [Replace the drive](#replace-the-drive), only the last point is left then.

## Verified recovery

This restores files and proves that the list of online backups is exactly the one you saved. You need a file from the `Records` stick, such as `Inventory-2026-12-25-1530-ab12cd34.json`, and the `Inventory SHA-256` value that belongs to it. The last part of the file's name is the start of its value.

**Start with the value, not with the file.** Take the last value you saved, then look for the file whose name ends with its first eight characters. An older file with its own value only proves what existed back then. If you have to use an older one, compare the newest backup in it with the last line of your paper record.

1. Connect `Records` and an encrypted drive to restore to. Unlock both.
2. In Finder, select that file on `Records` and press **Option-Command-C**. Then run:

   ```sh
   rrbackup recover
   ```

3. At `Path of your saved inventory file`, press **Command-V** and Return. Then enter the saved value.
4. Type the passwords. rrbackup compares the list of backups. After `Every backup in the inventory is there, and no others`, it also looks at other records on this Mac and next to the file. If one of them knows a backup that is gone, it warns you and doesn't offer the newest one by itself. The rest is the same as in [Restore files](#restore-files).
5. If this Mac has no records yet, open the restored files, then answer the last question. Type `ADOPT` to continue the backup on this Mac, or press Return to change nothing.

If it says `This inventory does not match the online backup`, look at the list above that message:

- **Backups with no record:** a newer backup was made after you saved this file. If all of them are in your paper record, use `rrbackup restore` for files and `rrbackup reconnect` to continue. If not, see [Unknown backups](#unknown-backups).
- **Backups that are missing:** go to [Backups are missing](#backups-are-missing).

## If the online backup is gone

Hetzner's snapshots are read-only copies of the whole Storage Box. Nobody can change them with the Main or Access password.

**Never use the restore or rollback button in Hetzner Console.** It permanently deletes everything newer than the snapshot you choose, including newer snapshots.

1. In [Hetzner Console](https://console.hetzner.com/) open the Storage Box, then **Snapshots**. **Turn off automatic snapshots.** Existing ones stay, and new ones no longer push out the good ones. Delete no snapshot. Check that **Display snapshot directory** is on.
2. If your drive is fine and you need no older versions of your files, skip to point 5. Otherwise connect an encrypted drive with enough space. If your drive is broken or lost, that is the new one from point 1 of [Replace the drive](#replace-the-drive). Run:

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
4. Wait for `RESTORE COMPLETE`, or for `SELECTED FILES RESTORED` if you entered a path. After such a warning, it is `RESTORED, BUT FILES MAY BE MISSING`. Compare date and ID with your paper record, and open some files. If no snapshot has what you need, use [Restore from Second Copy](#restore-from-second-copy).
5. If someone may have deleted the backup, do [Lock someone out](#lock-someone-out). If you know why it is gone, for example because you deleted it yourself, you can skip that.
6. If your drive is broken or lost, finish [Replace the drive](#replace-the-drive). Then [start a new backup](#start-a-new-backup). Keep the old Storage Box until the new backup has passed step 8 of the guide.

## Lock someone out

Do this when your Mac or Sheet 2 was stolen or can't be found, when someone may know the Access or Main password, or when a backup has disappeared. A new password alone is not enough: someone who had the old one may have added a way in that needs no password.

From a device you trust, such as your phone or a borrowed computer:

1. Log in at [accounts.hetzner.com](https://accounts.hetzner.com/). If you don't have the phone any more, use the recovery key from Sheet 2. If you have neither, ask Hetzner, who sends a new key only by regular mail. Do the other points of this list as soon as you can log in. Change the password, and end all other sessions if that is offered. Do the same for the email account you use with Hetzner.
2. Check that two-factor authentication is on and still yours. **If the phone or Sheet 2 was stolen or lost,** someone may have the old secret or recovery key. So turn two-factor authentication off and on again under **Settings > Two-factor authentication**, and set it up with the phone you have now. Never enter an old secret in a new phone, because the lost phone would go on working. Write the new recovery key on both copies of Sheet 2 and cross out the old one. If Hetzner shows the old key or none, ask Hetzner support for a new one. Then log out and test the new code.
3. In [Hetzner Console](https://console.hetzner.com/) open the Storage Box. Turn off **External Reachability** and **SSH Support**, for the Storage Box and for every sub-account. This blocks new logins from the internet while you do the rest. It doesn't end a connection that is already open, and it doesn't stop someone who has a server inside Hetzner's own network.
4. Under **Snapshots**, check that snapshots from before the problem exist. Delete none. If backups were deleted or damaged, or may have been, turn off automatic snapshots for now.
5. Remove everything you don't recognize: sub-accounts of the Storage Box, members of the project, and API tokens in the project's security settings.

On a Mac you trust, with [rrbackup installed](README.md#step-2-install-rrbackup). If you have none, first do points 2 and 3 of [Use a new Mac](#use-a-new-mac):

6. Run `rrbackup passwords`. If rrbackup can't be installed, do [Restore without rrbackup](#restore-without-rrbackup) instead of the next points. Copy only the new **Main** and **Access** passwords onto both copies of Sheet 2 and cross out the old ones. If Sheet 2 is lost, take two new sheets and add the usernames from Hetzner Console. Ignore the other five. **Your old Crypt, Salt, Restic, Drive and Copy passwords stay valid, and you still need them.**
7. In Hetzner Console, use **Reset Password** for the Storage Box and enter the new Main password. Do the same for the sub-account with the new Access password.
8. Write to Hetzner support. Say that someone may have had access to this Storage Box, and ask Hetzner to end every open connection to it and to its sub-accounts, and to remove every SSH key from them. Never send a password. **Leave everything off until Hetzner confirms that this is done.** If Hetzner can't do it or doesn't answer, delete nothing, leave everything off and [start a new backup](#start-a-new-backup) in a new Storage Box.
9. Turn on **SSH Support** and **External Reachability** again, but **only for the Storage Box itself**, not for a sub-account. Then find SSH keys, which work without any password. Type `Hetzner` and the main username, such as `u123456`.

   ```sh
   rrbackup keys
   ```

   If the first answer is `NO SSH KEYS`, go on with the next point. If it lists any, type `DISABLE`. Someone may have logged in with one of them at that moment, so turn both off again and repeat points 8 and 9, until the first answer is `NO SSH KEYS`.
10. Turn on **SSH Support** and **External Reachability** for your own sub-account. Leave everything else off.
11. If you still have Sheet 1, run `rrbackup list` and compare the last line with your paper record. If backups are gone, go to [If the online backup is gone](#if-the-online-backup-is-gone).
12. If you turned off automatic snapshots and nothing is missing, turn them on again. Check the next day that a new one appears.
13. Think about what else someone may know now. Do every one of these that fits:
   - **Drive or Copy,** for example because Sheet 1 can't be found: make new ones with `rrbackup passwords` and write them on both copies of Sheet 1. For each drive that you can still unlock, open Disk Utility, click the drive's name and choose **File > Change Password**. Eject the drive, connect it again and unlock it from paper before you cross out the old password. Drive also opens `Records`, and Copy opens every offline copy.
   - **The Mac's FileVault recovery key:** make a new one with the command below. Type your Mac login password when asked, then your username on the Mac and the same password. Write the new key on both copies of Sheet 1, next to the old one.

     ```sh
     sudo fdesetup changerecovery -personal
     ```

     Then check it. Type the new key from paper, with its hyphens. Only after the answer `true`, cross out the old key.

     ```sh
     sudo fdesetup validaterecovery
     ```

     If one of the two commands doesn't work, **leave FileVault on**. Compare the key with your handwriting and try again. On a Mac that an employer or a school manages, ask them. Until the check says `true`, keep both keys.
   - **Crypt, Salt or Restic:** these can't be replaced in an existing backup, because anyone who already copied the data could still open that copy. [Start a new backup](#start-a-new-backup).
   - **Passwords that were saved on a lost phone or Mac,** for example in a password manager: if someone could unlock it, everything in there is known. Change the password of the password manager, then do every point here that fits. Lock the lost device from another one, but don't erase it if it may hold the only copy of a password.
   - **A password from Sheet 1 that you typed at a login of the provider, on a website or in a chat:** one of Crypt, Salt and Restic alone opens nothing, but treat it as known and do the point above for it.

If something changes again after this, someone may still be connected. Turn off **External Reachability**, ask Hetzner support to end all connections, and [start a new backup](#start-a-new-backup).

## A sheet or your phone is lost

**Treat a lost sheet or phone like a stolen one,** because you can't know who has it, unless you are sure that it was destroyed, for example in a fire. If a drive with your files is still unlocked and you can't find its password, first do [Save an unlocked drive](#save-an-unlocked-drive).

- **One copy of Sheet 1 or Sheet 2:** copy the other one by hand and compare both. Then do [Lock someone out](#lock-someone-out), write what changes on both copies, and put the new one in the other building.
- **Both copies of Sheet 1:** nobody can open the online backup or `Second Copy` any more, unless you have the passwords somewhere else, such as in your password manager. If you do, write new sheets now and do [Lock someone out](#lock-someone-out). If you don't, your files exist only on a drive that is unlocked or that has a password you know. Leave it so until this is finished. Do [Lock someone out](#lock-someone-out), which ends with a new backup. The old `Second Copy` and `Records` can't be opened again. Use other empty drives for both, and don't erase the old ones until the new backup has passed step 8 of the guide.
- **Both copies of Sheet 2:** nothing is lost for good. [Lock someone out](#lock-someone-out) gives you new passwords and tells you where the usernames are. Get the installer's SHA-256 from whoever reviewed it.
- **The phone with the authenticator app:** do points 1 and 2 of [Lock someone out](#lock-someone-out). That gives you a new second factor and makes the old one useless. If passwords were saved on the phone, do the rest too. When you only change to a new phone, do the same two points, then delete the entry in the app on the old phone.
- **Your paper record:** it isn't secret. Run `rrbackup list` on the Mac that makes the backups and copy its last line into a new one. If it warns you about anything, stop and follow the warning. Add the names of the folders on `Second Copy` that start with `Verified-`.

## Replace Second Copy or Records

First do the rows above this one in the table that fit. They may already have made what you need.

- **`Second Copy`:** take an empty drive, at least twice as large as the space your files use. [Erase and encrypt it](README.md#erase-a-drive-and-encrypt-it) with the **Copy** password and name it `Second Copy`. Do [Renew the offline copy](README.md#renew-the-offline-copy), then point 8 of [step 8](README.md#step-8-prove-that-you-can-restore). Older versions of your files that existed only on the lost one are gone. If it was stolen, whoever also finds the Copy password can read it, so also do the point about **Drive or Copy** in [Lock someone out](#lock-someone-out).
- **`Records`:** take an empty USB stick. [Erase and encrypt it](README.md#erase-a-drive-and-encrypt-it) with the **Drive** password and name it `Records`. Then run `rrbackup records` and enter the last value you saved. The lost stick names your storage login and your drive, but it holds no password and it is encrypted.

## Start a new backup

Use this after an attack, after damage, or when Crypt, Salt or Restic is lost or no longer secret.

If someone may know one of your passwords, or if you don't know why the old backup was deleted or damaged, first do [Lock someone out](#lock-someone-out). If the old backup was deleted or damaged, also turn off automatic snapshots of the old Storage Box in Hetzner Console, so that new ones don't push out the good ones.

**Don't erase any drive for this.** The drive you back up, `Second Copy` and the old Storage Box all stay as they are until the new backup has proven itself.

1. Check that you have your files: open several of every kind on the drive you back up. If the drive is broken or gone, first do points 1 to 3 of [Replace the drive](#replace-the-drive). If only some files are damaged or gone, first do points 1 to 4 of [Restore files](#restore-files), or points 1 to 4 of [If the online backup is gone](#if-the-online-backup-is-gone) if there is nothing to restore from. Then copy them to the drive.
2. Set this Mac's records of the old backup aside, if it has any. The new name includes the date and time.

   ```sh
   [ ! -e ~/.rrbackup ] || mv ~/.rrbackup ~/rrbackup-old-$(date +%Y-%m-%d-%H%M%S)
   ```

3. Take four new sheets. Run `rrbackup passwords` and copy the new **Main**, **Access**, **Crypt**, **Salt** and **Restic** onto them, as in [step 3](README.md#step-3-make-the-passwords) of the guide. For **Drive**, **Copy** and the FileVault recovery key, copy those that your drives and your Mac use now. If you have lost one of these, take the new one from the same set, for the drives that you encrypt from now on. Copy the installer's SHA-256 and what you still need for your account at Hetzner. If you still have the old sheets, mark them `OLD` with the old username, and keep them.
4. **Skip step 4 of the guide.** The drive you back up is already encrypted.
5. Do [step 5](README.md#step-5-set-up-the-online-storage) for a **second, new Storage Box**, then [step 6](README.md#step-6-connect-and-test) and [step 7](README.md#step-7-make-the-first-backup). If you can't open the old `Records` any more, use another empty stick.
6. Do [step 8](README.md#step-8-prove-that-you-can-restore) from its second point. If you can't open `Second Copy` any more, or if it has no room for another full copy, use an additional empty drive, [erased and encrypted](README.md#erase-a-drive-and-encrypt-it) with the **Copy** password. Never delete the old copy to make room.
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
| `is missing or unprotected` or `is not the one that belongs to this version` | Repeat [step 2](README.md#step-2-install-rrbackup). rrbackup works only with the restic and rclone that its installer brings. Don't update them by themselves. |
| `The server did not answer` | See [No answer](#no-answer). |
| `DANGER: this server is not…` | See [Server identity](#server-identity). |
| `The server refused the login` | See [Login refused](#login-refused). |
| `The folder for the backup already holds other files` | See [Other files are in the way](#other-files-are-in-the-way). |
| `This login also accepts SSH keys` or `This login has a folder for SSH keys that can't be read` | See [SSH keys](#ssh-keys). |
| `These files changed meanwhile` or `The folders in the online storage keep changing` | Someone may be connected right now. [Lock someone out](#lock-someone-out). |
| `Found no backup that these Crypt and Salt passwords open` | You may be using sheets from another backup, or the backup was deleted. Never run `start` for an existing backup. If the sheets are right, see [Backups are missing](#backups-are-missing). |
| `The Restic password does not open this backup` | You may be using Sheet 1 from another backup. If it is the right sheet, the key that is stored online is gone or damaged: see [Damaged backup](#damaged-backup). |
| `Nothing in this backup matches` or `Type a path exactly as rrbackup find shows it` | Run `rrbackup find` and copy the path it shows, without the drive's name. Capital letters count. |
| `this Mac's clock says` or `another one has a later date` | See [Wrong date](#wrong-date). |
| `No drive named … is connected and unlocked` | Connect and unlock the drive. Type its name exactly as in Finder. |
| `is not APFS (Encrypted)` | See [step 4](README.md#step-4-encrypt-your-drives). |
| `Operation not permitted` | In **System Settings > Privacy & Security > Files & Folders**, turn on **Removable Volumes** for Terminal. If that is already on, add Terminal under **Privacy & Security > Full Disk Access**. That lets Terminal read everything on the Mac, so turn it off again afterwards. Open a new Terminal window. |
| `The installed programs are not the expected ones` | Run `sh install.sh` once more. If that doesn't help, remove the program as in [Remove rrbackup from a Mac](#remove-rrbackup-from-a-mac), but keep the records. Then repeat [step 2](README.md#step-2-install-rrbackup). |
| `disk quota exceeded` | See [The online storage is getting full](#the-online-storage-is-getting-full). |
| `is missing or not the expected file`, `doesn't belong in this folder`, `Not every folder in here can be read` or `Unexpected link at` | The folder with the installer is damaged, incomplete or changed, or something was added to it. Install nothing from it. Use the one on `Second Copy`, or download it again and check it as in [step 2](README.md#step-2-install-rrbackup). |
| `Setup was interrupted` | Run `rrbackup start` again. |
| `What setup created online is gone` | If you didn't delete it yourself, first [lock someone out](#lock-someone-out). Then set this Mac's records aside with the command in [Start a new backup](#start-a-new-backup) and run `rrbackup start` again. Nothing of yours was in it yet. |
| `An access control list on … is unprotected` | Someone changed who may write to rrbackup's folder. Remove the program as in [Remove rrbackup from a Mac](#remove-rrbackup-from-a-mac), but keep the records. Then repeat [step 2](README.md#step-2-install-rrbackup). |
| `That is not the SHA-256 of this Mac's inventory` or `of this file` | See [Inventory does not match](#inventory-does-not-match). |
| `This inventory does not match the online backup` | See [Verified recovery](#verified-recovery). |
| `Other backups appeared or disappeared` | Another Mac may have made a backup at the same time. Your own is stored and recorded. Run `rrbackup list`. If it shows a warning, see [Backups are missing](#backups-are-missing). |
| `is complete was changed or deleted` or `although the notes about them are still there` | See [Backups are missing](#backups-are-missing). |
| `This Mac has no record of some of these backups`, `Stopped because of these backups` or `Some of these are not backups of your drive` | See [Unknown backups](#unknown-backups). |
| `These backups were made from` | The drive needs the same name as before. In Finder, rename it and run the command again. If that doesn't help and you have the drive's password on paper, eject the drive, connect it again and try once more. |
| `the newest backup is not known to be complete` or `NOT CONFIRMED` | See [Incomplete backups](#incomplete-backups). |
| `was saved, but not with everything as it is on the drive now` | See [Files could not be read](#files-could-not-be-read). |
| `these older records can't be read` | See [Damaged records on this Mac](#damaged-records-on-this-mac). |
| `these backups are on record but are missing from` or `backups are missing or were changed` | See [Backups are missing](#backups-are-missing). |
| `FILES MAY BE MISSING` | See the section that the lines below it name. |
| `BACKED UP, BUT OLDER BACKUPS ARE MISSING OR CHANGED` or `DATA CHECKED, BUT BACKUPS ARE MISSING OR CHANGED` | The new backup is stored, or all data that is online now was intact when it was read. But another record on this Mac knows a backup that is gone or was changed. See [Backups are missing](#backups-are-missing). |
| `restic gave an answer that…` | Run the command again. If this comes during a backup, files may be stored already, but nothing shows whether all of them are. If it stays, repeat [step 2](README.md#step-2-install-rrbackup). |
| `NOT EVERYTHING IS AS IN THE BACKUP` or `was left out, because something else was in its place` | Something else on this Mac wrote into the new folder, or changed something there, before the restore was finished. Don't use that folder. The list shows which files are concerned, and the full list is in `~/.rrbackup/not-restored.txt`. Quit all other apps, don't open the new folder, and run the restore again. It makes another folder. |
| `in this folder lead out of it` | See [Links](#links). |
| `INVENTORY SAVED, BUT NOT COMPARED WITH YOUR DRIVE` | The copy is good, but the drive you back up isn't connected. If you have it, connect it and run `rrbackup records` again. If it is lost, look at `Records` yourself: it has to be a USB stick of its own, not a part of another drive. |
| `Could not confirm the backup` | The files are stored, but the note that the backup is complete is not. Run `rrbackup backup` again. |
| `The stored data changed during the check` | Another Mac was making a backup, or something else changed the online storage. Wait until no other Mac is backing up and run the check again. If it happens again without another Mac, [lock someone out](#lock-someone-out). |
| `There is no recent interrupted check` | Run `rrbackup check` without `--continue`. |
| `This backup is from a case-sensitive drive` | [Erase an empty drive](README.md#erase-a-drive-and-encrypt-it) as **APFS (Case-sensitive, Encrypted)** and restore to it. |
| `DIFFERENT` | See [The copy is different](#the-copy-is-different). |
| `CHANGED DURING THE COMPARISON`, `One of the drives changed` or `The folder with the copy changed` | Something changed before the comparison was finished, so it proves nothing. The list shows where. Quit all other apps, leave both drives alone and run the command again. |
| `The list of files in the online storage isn't clear` | Run the command again. If it stays, look for a new version as in [Update rrbackup](README.md#update-rrbackup). Until then, nothing that this command would have shown is certain. |
| `macOS doesn't say everything`, `macOS doesn't say whether` or `macOS doesn't say which format` | Run the command again. If that doesn't help, restart this Mac. But if a drive is unlocked whose password you can't find, first do [Save an unlocked drive](#save-an-unlocked-drive). |
| `is not the drive in this Mac's records` or `This Mac has no record that` | See [Not an offline copy](#not-an-offline-copy). |
| `CHECK FINISHED IN SEVERAL RUNS` or `DATA CHECKED IN SEVERAL RUNS` | Some parts were read on an earlier day and may have changed since. After a sign of damage, run the check again without `--continue`. |
| `DAMAGED`, `Something in the online backup is damaged` or `an entry about a backup is damaged` | See [Damaged backup](#damaged-backup). |
| `The server doesn't answer as it should` | Check the internet connection. If the server answers again within 15 minutes, rrbackup goes on by itself. You can also press Control-C and run the command again. Nothing already stored is lost. |
| `RESTORED WITH COPIES KEPT ON THIS MAC` | Your files are intact, but something may be missing online. See [Damaged backup](#damaged-backup). |
| `That looks like a password, but this question is for something else` | You typed a password where a name or a number belongs. Nothing was sent. Close that Terminal window, because it shows the password, and run the command again. |
| `This Mac's records are of another backup` | See [Damaged records on this Mac](#damaged-records-on-this-mac). |
| `Both are on the same physical drive`, `One of these is a disk image`, `macOS doesn't say which device holds this drive` or `macOS doesn't say that a drive is a real one` | See [Not an offline copy](#not-an-offline-copy). |
| `The drive changed` or `The drive to restore to changed` | The drive was unplugged or replaced while rrbackup was working. Connect the right one and run the command again. |
| `This backup holds no files` | Open the drive in Finder. If your files are gone, don't erase anything. [Restore files](#restore-files) from an earlier backup number. |
| `Your home folder is not on this Mac` | Restore to an encrypted external drive instead of `THIS MAC`. |
| `this Mac reported a problem` | Read the text after `Details`. For `No space left on device`, make space on the Mac's own disk. For `Operation not permitted`, see that row above. |
| `could not clear the clipboard` | If you pasted a password, copy any other text now, so that no other app can read the password. |
| `something unexpected happened` | Run the command again. If it stays, look for a new version as in [Update rrbackup](README.md#update-rrbackup). Nothing already stored was lost. |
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
4. If Hetzner has published a new value, rrbackup needs an update. Until then, you can [restore without rrbackup](#restore-without-rrbackup). At `New server identity`, type the new value, starting with `SHA256:`.

### Wrong date

Backups are numbered by date. This Mac's date is before the date of the newest backup, so one of the two is wrong.

1. Press Return, so that nothing changes. Open **System Settings > General > Date & Time**, turn on **Set time and date automatically** and check the time zone. Run `rrbackup backup` again.
2. If the Mac's date was right all along, the newest backup was made while a Mac had a later date. Check in your paper record that this backup is yours. Then run `rrbackup backup` again and type `RIGHT`. The new backup gets a date one minute after the newest one, so that the numbers stay in order. Write the line down as it is shown. rrbackup asks again until the real date has caught up.
3. If the newest backup isn't yours, see [Unknown backups](#unknown-backups).

### Backups are missing

Backups that existed are gone, or your paper record is newer than the newest online backup. rrbackup never deletes backups, so someone or something else did.

The same applies if only a note is gone or changed. With every backup, rrbackup stores a note that says whether it is complete, and it never changes that note.

1. **Leave `Second Copy` unplugged** until you know that this Mac is safe. Eject and unplug your drive too, unless you can't find its password.
2. If you suspect malware on this Mac, or if you find no other explanation, do [The Mac may not be safe](#the-mac-may-not-be-safe) instead of the next points. Don't erase the Mac.
3. [Lock someone out](#lock-someone-out).
4. On a Mac you trust, `rrbackup list` shows which backups are left. You can still restore from them. To see whether everything that is left can be read, use the command below. It proves nothing about what is gone.

   ```sh
   rrbackup check --data-only
   ```

5. Go to [If the online backup is gone](#if-the-online-backup-is-gone).

If only other records on this Mac know the missing backup, for example some that you set aside, `rrbackup backup` asks what to do. Press Return and do the points above. Type `ANYWAY` only if you know why that backup is gone, for example because you deleted it yourself. rrbackup then stores a new backup, but it says `BACKED UP, BUT OLDER BACKUPS ARE MISSING OR CHANGED` instead of `BACKUP COMPLETE`. As long as those records are on this Mac, it will say so every time. A [new backup](#start-a-new-backup) ends that.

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

`rrbackup keys` looks in the main directory of the Storage Box and in each directory directly inside it. That covers every sub-account made as the guide says. It looks for files whose names start with `authorized_keys` and leaves all others alone. The keys are renamed, not deleted. Someone who is already connected stays connected, which is why [Lock someone out](#lock-someone-out) has more steps than this. `NO SSH KEYS` also says nothing about passwords that someone knows, about Hetzner Console, or about deeper folders.

### Inventory does not match

The value you entered doesn't belong to the records it was compared with. Nothing was changed.

1. Compare it with the last value you saved. Setup and every backup make a new one. If you have not made a backup of your drive yet, run `rrbackup start`. It shows the value again. For `rrbackup recover`, use the value whose first eight characters are in the file's name.
2. If you didn't save the value of the last backup, or if that backup was interrupted, run `rrbackup backup` and enter the value before it. Only this command accepts it. It lists the last backup and asks whether it is yours. Type `MINE` only if it is in your paper record, or if that backup was interrupted. Then [save your inventory](README.md#save-your-inventory) and use the new value from now on.
3. If neither works, something else may have changed the records on this Mac. The backup itself is not affected. Set the records aside:

   ```sh
   [ ! -e ~/.rrbackup ] || mv ~/.rrbackup ~/rrbackup-old-$(date +%Y-%m-%d-%H%M%S)
   ```

   Then follow [Verified recovery](#verified-recovery) with your newest saved inventory, and type `ADOPT`. Restoring one small folder is enough. If you have no saved inventory, use `rrbackup reconnect` as in [Use a new Mac](#use-a-new-mac), point 5. Both also look at the records you set aside and warn you if those know a backup that is gone.
4. If you find no explanation, suspect malware on this Mac. Go to [The Mac may not be safe](#the-mac-may-not-be-safe).

### Incomplete backups

`rrbackup list` marks every backup:

- **`complete`:** every file could be read, everything was stored as it was on the drive at the end of the backup, and a check with a sample of the data passed.
- **`INCOMPLETE, 3 unread`:** 3 files or folders could not be read, or changed while the backup ran. Everything else was saved.
- **`NOT CONFIRMED`:** nobody knows. Usually the connection dropped near the end. Its data may be fine, but don't rely on it.

To restore, choose the newest `complete` backup from before the problem. If you need something newer, restore the other one as well, by typing its number. rrbackup then says `RESTORED, BUT FILES MAY BE MISSING`. Look for the missing files in an older backup with `rrbackup find`.

To get a complete backup, see [Files could not be read](#files-could-not-be-read) and run `rrbackup backup` again.

### Files could not be read

The backup was saved, but not with everything as it is on the drive now. Each listed file or folder could not be read, or was changed, added or moved while the backup ran. The full list is in `~/.rrbackup/unread.txt`, with the reason after each.

1. Quit all apps that use the drive, and wait until nothing is copied to it any more. If every line says `changed while the backup ran`, go to point 5. A line that says `is another drive that is connected inside this one` is about a disk image or another drive that an app has connected in that folder. Quit that app. Its files are not in this backup.
2. Try to open one of the listed files in Finder.
3. If the message was `Operation not permitted` or `permission denied`, check the **Operation not permitted** row [above](#when-something-goes-wrong).
4. If the message was `input/output error`, the drive may be failing. Stop using it. [Replace the drive](#replace-the-drive), and get the listed files from an older backup with `rrbackup find`.
5. Run `rrbackup backup` again until it says `BACKUP COMPLETE`. Then [save your inventory](README.md#save-your-inventory).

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

If it warns that a folder `holds only one part of a backup` or `is from a restore that did not finish`, the comparison can still say `SAME`. Then both lack the same files.

If you can't explain every line, don't rely on this copy and don't delete an older one. Quit apps that use the drive, run `rrbackup backup`, restore again and compare again. For a drive you copied in Finder, copy the missing items again and compare again.

**`CHANGED DURING THE COMPARISON`** means that something was written, added, moved or deleted in one of the two places before the comparison was finished. Then even files that looked the same may differ now. Quit all other apps, leave both drives alone and compare again.

**It can't notice what changes after its last look.** That look at both places takes a while, and the answer names the time when it began. So leave both drives alone until the command is finished.

**What it doesn't compare:** permissions, creation dates, the dates of folders and links, modification dates that differ by up to two seconds, and whether two names belong to the same file (hard links). It names everything that it leaves out under `Left out of this comparison`: files named `.DS_Store`, the folders that macOS manages at the top of a drive, among them the Trash, and the contents of special files such as pipes. If the drive with the originals has another format than APFS, it also leaves out files starting with `._` in which macOS keeps tags, but only if macOS shows everything that is in them as tags of the file next to it. It compares the tags themselves. The full list is in `~/.rrbackup/left-out.txt`.

### Links

A link is an item that leads to a file or folder in another place, such as a symbolic link. A backup, a restored folder and an offline copy hold only the link itself, not what it leads to.

- **A link that leads to another place on the same drive** in the form of a full path, such as `/Volumes/Family Photos/Trips`, still leads there after a restore. So if you open it in a restored folder, you see the file on your drive, not the restored one. Don't use it to check a restore, and don't change anything through it. If the drive is gone, it opens nothing until the files are back on a drive with the same name.
- **A link that leads to another drive or to the Mac's own disk:** what it leads to was never in this backup. If you need it, copy it onto the drive you back up.

After a restore, rrbackup counts the links that lead out of the restored folder. The full list is in `~/.rrbackup/links.txt`, with the place each one leads to. An alias made in Finder works in a similar way, but it is an ordinary file, so rrbackup can't recognize and count it. Nothing is wrong with the backup, and all files that it holds were restored.

### Not an offline copy

`rrbackup compare --offline` accepts a copy only if it is a whole backup and survives the loss of the drive you back up. Nothing was changed.

- **`Both are on the same physical drive`:** they are two parts of one drive and would break or get lost together. Restore to a different drive. If `rrbackup records` says this, make `Records` on a USB stick of its own.
- **`One of these is a disk image`:** a disk image is only a file on some other drive. Restore to a drive of its own.
- **`macOS doesn't say which device holds this drive` or `macOS doesn't say that a drive is a real one`:** eject both drives, connect each one directly to the Mac, not through a hub, and try again. If the message stays, use another drive.
- **`is not the drive in this Mac's records`:** for the originals, type the name of the drive you back up. If you have replaced it, run `rrbackup backup` first and type `REPLACED`.
- **`This Mac has no record that`:** the folder is only a part, comes from a restore that didn't finish, or was restored on another Mac or by an earlier version of rrbackup. Run `rrbackup restore`, press Return for everything, and compare the new folder. Keep the old one. `rrbackup compare` without `--offline` still compares any two folders.
- **`is not APFS (Encrypted)` or `is not an external drive`:** [erase an empty drive](README.md#erase-a-drive-and-encrypt-it) as described and restore to it.
- **`Give the whole drive for the originals`:** type only the drive's name for the originals, and the drive's name, `/` and the `Restored-…` folder for the copy.

### Damaged backup

Something stored online is no longer what your Mac sent, or is missing. If it is only the entry about one backup, or the note whether that one is complete, rrbackup leaves it out and says so. You can still list the others and restore from them.

1. Write down the message and the date. Then read everything again with the command below, **without `--continue`**. If it reaches `DATA CHECKED`, all data of your backups was intact when it was read this time. That doesn't explain the first message: it can have been a bad connection, or something that was damaged and put right again. Run `rrbackup backup` and then `rrbackup check`. If anything like this happens again, treat it as damage.

   ```sh
   rrbackup check --data-only
   ```

2. If it fails again, don't delete anything. Your drive and `Second Copy` still have your files. In Hetzner Console, open the Storage Box, then **Snapshots**, and turn off automatic snapshots. Otherwise new ones of the damaged data push out the good ones.
3. If you need files from the backup, run `rrbackup restore`. It restores everything that isn't damaged and lists the rest. It can try each damaged piece for 15 minutes before it continues.
4. If that restores less than you need, try the command below on the Mac that made the backups. It also uses copies of parts of the backup that this Mac kept from earlier commands. So never delete the folder `~/Library/Caches/rrbackup` to solve a problem.

   ```sh
   rrbackup restore --salvage
   ```

   For the rest, see [If the online backup is gone](#if-the-online-backup-is-gone).
5. If you don't know what caused it, first do [Lock someone out](#lock-someone-out), because someone may have changed the data on purpose. Then [start a new backup](#start-a-new-backup).

### Unusual changes

Much more changed since the last backup than usual. If you added, moved or edited many files, all is well.

If you didn't, ransomware may have changed them, or files may have disappeared from the drive. Don't back up again and don't connect `Second Copy`. Look at the files on the drive. If they are damaged, do [The Mac may not be safe](#the-mac-may-not-be-safe), then restore an earlier backup number on a Mac you trust. The older backups are untouched.

### Damaged records on this Mac

The file that lists your backups on this Mac can't be read. The backup itself is not affected. Set the records aside:

```sh
[ ! -e ~/.rrbackup ] || mv ~/.rrbackup ~/rrbackup-old-$(date +%Y-%m-%d-%H%M%S)
```

Then continue as in point 5 of [Use a new Mac](#use-a-new-mac). It also looks at the records you set aside, as far as they can be read.

**`NOTE: these older records can't be read`** is about something else: copies from earlier runs, records that you set aside, or other inventories next to the file you use. This Mac's current records are fine. But one of those copies could have known a backup that is gone now, and rrbackup can't tell. Compare every line of `rrbackup list` with your paper record, with number, date and ID. If one is missing, see [Backups are missing](#backups-are-missing). If all are there, all is well. The note stays for as long as those files do. Don't delete them, because an expert may still be able to read them.

## Restore without rrbackup

Your backup uses standard formats. It can be opened with only [restic](https://restic.net/) and [rclone](https://rclone.org/), even if this repository no longer exists. Use this only if `rrbackup restore` can't be used.

You need the paper sheets and an encrypted drive to restore to. In Disk Utility, check that it says APFS (Encrypted).

**If you have done the first points of [Lock someone out](#lock-someone-out),** the storage can't be reached now. **Never turn on a login whose password someone else may know, not even for a short time.** They could delete the backup while you restore it. First do [Get a safe login](#get-a-safe-login).

1. If rrbackup is not installed, download restic 0.20.0 and rclone 1.76.1 for Mac with Apple silicon from the websites above. They belong to this page, which knows them. If they no longer work on your Mac, take the newest versions and check them as those websites describe. Create a folder named `tools` in your home folder and put the two programs in it, named `restic` and `rclone`.
2. Open Terminal and start a clean shell. It knows nothing from other programs, and it forgets everything when it ends.

   ```sh
   env -i HOME="$HOME" TERM="$TERM" LANG="$LANG" PATH="/Library/RRBackup/tools:$HOME/tools:/usr/bin:/bin:/usr/sbin:/sbin" zsh -f
   ```

3. Paste this whole block. Type the sub-account username, for example `u123456-sub1`. If [Get a safe login](#get-a-safe-login) sent you here, type the main username instead, such as `u123456`. At `New server identity`, only press Return, unless you are here because Hetzner has published a new one.

   ```zsh
   umask 077
   export RCLONE_CONFIG=/dev/null RESTIC_PROGRESS_FPS=1 RESTIC_CACHE_DIR=$(mktemp -d)
   PIN=SHA256:XqONwb1S0zuj5A1CDxpOSuD2hnAArV1A3wKY7Z3sdgM
   VERIFIED= READY= KEYFILE=$(mktemp) ROLE=Access
   read -r "LOGIN?Username: "
   read -r "NEW?New server identity: "
   known() { [[ "$(shasum -a 256 < "$(whence -p "$1")")" == "$2  -" ]]; }
   TOOLS=CHECKED
   { known restic 9263cc41641f056b32a09ac133974bed8359d3310d2f42f9e9e46b19760d80bf && known rclone 51a57a38e5f45fab1ab3e0b90f97674b3d66180719bc89018ace9b99d78761f5; } 2>/dev/null ||
     read -r "TOOLS?This page doesn't know this restic or rclone. If you have checked both as in point 1, type CHECKED: "
   if [[ "$TOOLS" != CHECKED ]]; then echo "Get the two programs as in point 1. Nothing was sent."
   elif [[ "$LOGIN" =~ '^u[0-9]+(-sub[0-9]+)?$' && "$NEW" =~ '^(SHA256:[A-Za-z0-9+/]{43})?$' ]]; then
     SERVER="$LOGIN.your-storagebox.de" PORT=23 PLACE=backup
     [[ "$LOGIN" == *-sub* ]] || ROLE=Main PLACE=mac-drive/backup
     ssh-keyscan -p "$PORT" -t ed25519 "$SERVER" > "$KEYFILE" 2>/dev/null
     [[ -s "$KEYFILE" && "$(ssh-keygen -lf "$KEYFILE" | cut -d ' ' -f 2)" == "${NEW:-$PIN}" ]] && VERIFIED=yes
   else echo "That is not a username or a server identity. Nothing was sent."
   fi
   echo "Server identity verified: ${VERIFIED:-NO, stop here}"
   ```

   Continue only after `Server identity verified: yes`. Otherwise no later block does anything. If it asks for `CHECKED`, type that only if you have downloaded newer versions and checked them yourself. Otherwise press Return and do point 1 again. See [Server identity](#server-identity).

4. Paste this whole block. Type each password exactly as written on paper, with its capital letter and all hyphens. Each one is checked on this Mac first, so a password from the wrong line is refused before anything is sent. After the main username, it asks for **Main** instead of Access. Then it lists Hetzner's snapshots. Press Return for the backup as it is now. If that is gone or damaged, type the name of the newest snapshot from before the problem.

   ```zsh
   READY= KEYS=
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
     print -rn -- "$p" | rclone obscure -
   }
   if [[ -n "$VERIFIED" ]] && ACCESS=$(ask "$ROLE") && CRYPT=$(ask Crypt) && SALT=$(ask Salt) && [[ -n "$ACCESS" && -n "$CRYPT" && -n "$SALT" ]]; then
     export RCLONE_CONFIG_STORAGE_TYPE=sftp RCLONE_CONFIG_STORAGE_HOST="$SERVER" RCLONE_CONFIG_STORAGE_PORT="$PORT"
     export RCLONE_CONFIG_STORAGE_USER="$LOGIN" RCLONE_CONFIG_STORAGE_SHELL_TYPE=none RCLONE_CONFIG_STORAGE_CONNECTIONS=8
     export RCLONE_CONFIG_STORAGE_HOST_KEY_ALGORITHMS=ssh-ed25519 RCLONE_CONFIG_STORAGE_KNOWN_HOSTS_FILE="$KEYFILE"
     export RCLONE_CONFIG_SECRET_TYPE=crypt RCLONE_CONFIG_SECRET_REMOTE="storage:$PLACE"
     export RCLONE_CONFIG_STORAGE_PASS="$ACCESS" RCLONE_CONFIG_SECRET_PASSWORD="$CRYPT" RCLONE_CONFIG_SECRET_PASSWORD2="$SALT"
     READY=yes KEYS="can't be read"
     names() { local all; all=$(rclone lsjson "storage:$1") && jq -cae 'if type == "array" and all(.[]; .Name | type == "string") then [.[].Name] else empty end' <<< "$all"; }
     if FOUND=$(names ""); then
       if ! jq -e 'index(".ssh")' <<< "$FOUND" > /dev/null; then KEYS=nothing
       elif FOUND=$(names .ssh); then [[ "$FOUND" == "[]" ]] && KEYS=nothing || KEYS=$FOUND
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

   Continue only after `Passwords ready: yes`. Otherwise paste this block again. If the line `In the folder for SSH keys` doesn't end with `nothing`, someone may be able to log in without a password. If [Get a safe login](#get-a-safe-login) sent you here, turn off **SSH Support** and **External Reachability** again, ask Hetzner to remove the folder `.ssh`, and wait for the answer before you go on.

5. List the backups. restic asks for the Restic password.

   ```zsh
   LIST= SHOW='. as $all | .[] | select(.tags // [] | index("drive")) | .id as $id |
     [$all[].tags // [] | sort | join(" ") | select(test("^of-" + $id + " status unread-[0-9]+$"))] as $notes |
     "\(.time[:10]) \(.time[11:16])  \($id)  \(.paths[0])  " +
     (if ($notes | length) != 1 then "NOT CONFIRMED" elif $notes[0] | endswith(" unread-0") then "complete" else "INCOMPLETE" end)'
   [[ -n "$READY" ]] && LIST=$(restic -r rclone:secret:restic snapshots --no-lock --json) && jq -r "$SHOW" <<< "$LIST"
   ```

   Each line shows the date, the ID, the drive, and whether the backup is `complete`. `INCOMPLETE` means that some files could not be read, and `NOT CONFIRMED` that nobody knows. Compare dates and IDs with your paper record: a line for a newer backup may be missing here, if someone deleted it. If restic reports a login or a password that doesn't work, start again at point 4.

6. Paste this block. Type the first eight characters of the ID, or all of it. Then type the name of the drive to restore to as it is, without quotation marks. Don't open the new folder before the end.

   ```zsh
   read -r "SID?Backup ID: "
   read -r "TO?Drive to restore to: "
   [[ "$SID" =~ '^[0-9a-f]{8,64}$' ]] || SID=
   [[ "$TO" == *-????-????-????-????-* ]] && TO=
   pick() { jq -r --arg id "$SID" '[.[] | select((.id | startswith($id)) and (.tags // [] | index("drive")))] | select(length == 1 and ($id | length) > 7)[0] | '"$1" <<< "$LIST"; }
   about() { diskutil info -plist "/Volumes/$TO" | plutil -extract "$1" raw -o - - 2>/dev/null; }
   drive() {
     local id=$(about VolumeUUID) part=$(about DeviceIdentifier) all
     [[ "/Volumes/$TO" -ef "$(about MountPoint)" && "$(about Internal) $(about FilesystemType) $(about FileVault)" == "false apfs true" ]] &&
       all=$(diskutil apfs list -plist | plutil -convert json -o - -) &&
       jq -e --arg id "$id" --arg part "$part" '[.Containers[].Volumes[] | select(.APFSVolumeUUID == $id or .DeviceIdentifier == $part)] | length == 1 and
         (.[0] | .APFSVolumeUUID == $id and .DeviceIdentifier == $part and .Encryption == true and .FileVault == true and .Locked == false and .CryptoMigrationOn == false)' <<< "$all" > /dev/null &&
       print -r -- "$id"
   }
   watch='reduce inputs as $it ({ends: 0, left: 0};
     if $it.message_type == "status" then ("\r\($it.percent_done // 0 | . * 100 | floor)% " | stderr) as $_ | .
     elif $it.message_type == "verbose_status" and $it.action != "restored" then .left += 1 |
       if $it.item | endswith("/.DS_Store") then . else .bad = true | ("\nLeft out, because something else was in its place: \($it.item | tojson)\n" | stderr) as $_ | . end
     elif $it.message_type == "summary" then .ends += 1 | .said = ($it.files_skipped // 0) | ("\rReading the restored files again.\n" | stderr) as $_ | .
     else . end) | if .ends == 1 and .said == .left and .bad != true then "yes" else "no" end'
   FULL=$(pick .id) FROM=$(pick '.paths[0]') NAME=$(pick '.time[:10] + "-" + .time[11:13] + .time[14:16] + "-" + .id[:8]')
   CAPITALS=$(pick 'if .tags | index("case-sensitive") then "yes" else "no" end')
   SURE= DONE= DRIVE=$(drive) LINE=
   SOURCE=$(plutil -extract uuid raw -o - "$HOME/.rrbackup/state.json" 2>/dev/null)
   if [[ -z "$READY" ]]; then echo "The server's identity or a password is not verified"
   elif [[ -z "$FULL" || "$CAPITALS" != (yes|no) ]]; then echo "The list doesn't show exactly one backup with the ID: $SID"
   elif (( ${#DRIVE} != 36 )); then echo "Not an encrypted external drive: $TO"
   elif [[ "$DRIVE" == "$SOURCE" ]]; then echo "This is the drive you back up: $TO"
   else
     LINE=$(jq -r "$SHOW" <<< "$LIST" | grep -F "$FULL")
     print -r -- "$LINE"
     read -r "SURE?Restore this backup to $TO, ID $DRIVE. If your originals are not on that drive, type RESTORE: "
   fi
   if [[ "$SURE" == RESTORE && "$(drive)" == "$DRIVE" ]] && DEST=$(mktemp -d "/Volumes/$TO/Unfinished-$NAME-XXXXXX"); then
     TEST=
     if touch "$DEST/x"; then
       [[ "$CAPITALS" == yes && -e "$DEST/X" ]] && TEST=capitals || TEST=fine
       rm "$DEST/x" || TEST=
     fi
     if [[ "$TEST" == capitals ]]; then echo "This backup needs a case-sensitive drive"; rmdir "$DEST"
     elif [[ "$TEST" != fine ]]; then echo "This drive could not be tested: $TO"
     else
       FINAL="/Volumes/$TO/Restored-${DEST##*/Unfinished-}"
       ALL=$(setopt pipefail; restic -r rclone:secret:restic restore "$FULL:$FROM" --no-lock --verify --exclude-xattr com.apple.macl --exclude-xattr com.apple.provenance --overwrite never --target "$DEST" --json --verbose=2 | jq -nr "$watch") &&
         [[ "$ALL" == yes && "$(drive)" == "$DRIVE" && ! -e "$FINAL" && ! -L "$FINAL" ]] && mv -n "$DEST" "$FINAL" && [[ -d "$FINAL" && ! -e "$DEST" ]] && DONE=yes
     fi
   fi
   echo "Restored and verified: ${DONE:-NO}"
   [[ -z "$DONE" ]] || { echo "Your files are in $FINAL"; echo "This backup is marked: ${LINE##*  }"; }
   ```

   - `The server's identity or a password is not verified`: nothing was restored. Start again at point 3.
   - `The list doesn't show exactly one backup with the ID`: nothing was restored. Paste the block again and type at least eight characters of an ID from the list.
   - `Not an encrypted external drive`: nothing was restored. Compare the name with the one in Finder, and check in Disk Utility that the drive is external, connected, unlocked and APFS (Encrypted). If it was encrypted only just now, wait until macOS has finished that. Then paste the block again.
   - `This is the drive you back up`: nothing was restored. Use a different drive. This Mac can only tell if it still has its records. Otherwise make sure yourself before you type `RESTORE`.
   - `This drive could not be tested`: nothing was restored. Read the message above it. Check that the drive isn't full or read-only, or use another one.
   - `This backup needs a case-sensitive drive`: nothing was restored. [Erase an empty drive](README.md#erase-a-drive-and-encrypt-it) as **APFS (Case-sensitive, Encrypted)** and use that one.
   - `Restored and verified: NO` after files were restored: don't rely on that folder. Its name starts with `Unfinished-`. Read the message above it, check that the drive is still connected and paste the block again. It makes a new folder.
   - `Left out, because something else was in its place`: another app wrote into the folder while it was filled. Quit all other apps and paste the block again.

7. After `Restored and verified: yes`, open the folder shown below it. That line only means that everything in this backup was restored. A link in there can still open an original, see [Links](#links). If the last line isn't `This backup is marked: complete`, files may be missing: see [Incomplete backups](#incomplete-backups). It also doesn't mean that this is your last backup. Compare its date and ID with your paper record. Then leave the clean shell, which forgets the passwords, and close the Terminal window.

   ```sh
   exit
   ```

### Get a safe login

Use this only after points 1 to 5 of [Lock someone out](#lock-someone-out), and only if rrbackup can't be installed.

1. In Hetzner Console, check that **SSH Support** and **External Reachability** are still off, for the Storage Box and for every sub-account, and that a snapshot from before the problem exists.
2. Do [Make a new password without rrbackup](#make-a-new-password-without-rrbackup) and cross out the old **Main** and **Access** on both copies of Sheet 2. **Crypt, Salt and Restic stay as they are,** and you still need them.
3. Do points 7 and 8 of [Lock someone out](#lock-someone-out). They set the new passwords and ask Hetzner to end all open connections. If Hetzner can't do it or doesn't answer, leave everything off and use [Restore from Second Copy](#restore-from-second-copy) if you can. Go on here only if nothing else has your files. Nobody can change the snapshots with a password or an SSH key.
4. Turn on **SSH Support** and **External Reachability**, but **only for the Storage Box itself**, not for a sub-account.
5. Go back to point 1 of [Restore without rrbackup](#restore-without-rrbackup). Use the main username and the new **Main** there.
6. As soon as your files are back, turn off **SSH Support** and **External Reachability** again. When you can install rrbackup again, do the rest of [Lock someone out](#lock-someone-out). You don't need other new passwords, unless someone may know these too.

### Make a new password without rrbackup

This makes login passwords of the same kind and strength as `rrbackup passwords`. Use it only if rrbackup can't be installed, on a Mac you trust, alone and not in view of a camera. The new password is only on the screen until you press Return, so write it down first.

1. Open a new Terminal window and paste this whole block. It shows the new **Main** password.

   ```zsh
   new_password() {
     emulate -L zsh
     local letters=0123456789abcdefghjkmnpqrstvwxyz body= sum byte word one two
     for byte in $(od -An -v -N 54 -tu1 /dev/urandom); do body+=${letters[byte % 32 + 1]}; done
     sum=$(print -rn -- "$1$body" | shasum -a 256)
     [[ "$sum" =~ '^[0-9a-f]{64} ' ]] && body+=${letters[16#${sum[1,2]} % 32 + 1]}${letters[16#${sum[3,4]} % 32 + 1]}
     word="${1}1$(print -rn -- "$body" | sed 's/..../-&/g')"
     if (( ${#body} != 56 || ${#word} != ${#1} + 71 )); then echo "This Mac could not make a password."; return 1; fi
     while true; do
       printf '\e[?1049h\e[H\e[2J'
       print -r -- "$word"
       read -rs "one?Copy it onto both copies of Sheet 2. Then press Return to erase it from the screen." || return 1
       printf '\e[2J\e[?1049l'
       read -rs "one?Type it from the first copy: " || return 1; echo
       read -rs "two?Type it from the other copy: " || return 1; echo
       if [[ "$one" == "$word" && "$two" == "$word" ]]; then echo "Both copies are right."; return; fi
       read -rs "one?At least one copy is different. Press Return to see the password again." || return 1; echo
     done
   }
   new_password Main
   ```

2. Wait for `Both copies are right`. Then run this for the new **Access** password and wait for the same answer:

   ```zsh
   new_password Access
   ```

3. Close the Terminal window.

## Remove rrbackup from a Mac

This removes the program. It doesn't touch this Mac's records, your drives or the online backup.

```sh
sudo rm -rf /Library/RRBackup /etc/paths.d/rrbackup
```

Remove the records only if you will never use this backup on this Mac again. First open your files on another drive or Mac and [save your inventory](README.md#save-your-inventory), because this can't be undone.

```sh
rm -rf ~/.rrbackup ~/Library/Caches/rrbackup
```
