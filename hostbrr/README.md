# Backup of an external Mac drive at HostBrr

This is the complete guide for a backup in a HostBrr Storagebox in the United States. It is for Macs with Apple silicon (M1 or later) and macOS 26 or later. For Hetzner, use [the other guide](../hetzner/README.md).

**Already set up?** Never run the setup again for an existing backup. To continue it on another Mac, see [Use a new Mac](RECOVERY.md#use-a-new-mac). To get a newer rrbackup, see [Update rrbackup](#update-rrbackup).

**Lost a file, a drive or your Mac? Go straight to [RECOVERY.md](RECOVERY.md).**

**Do you want to do it by hand?** [BY-HAND.md](BY-HAND.md) has every command to set up, back up, check and restore with only restic and rclone, without rrbackup. It is the same backup, so you can change between the two at any time.

Do the steps in order and finish each one before starting the next. If you see something different from what a step says, stop and look in [When something goes wrong](RECOVERY.md#when-something-goes-wrong).

## How your files are protected

- **Encrypted twice on your Mac.** restic encrypts your files with AES-256. rclone then encrypts the result again with XSalsa20-Poly1305 and a different 256-bit key. The server receives only unreadable data with unreadable names.
- **Passwords stronger than 256 bits.** rrbackup makes each password from 270 random bits. It refuses anything that doesn't have the exact form of such a password.
- **Passwords never saved by rrbackup.** It asks for them each time and passes them on in memory only.
- **The server is checked first.** If it can't prove that it is the right one, no password is sent.
- **Old backups stay.** rrbackup can't delete or replace backup data. But whoever has your storage password can, and HostBrr keeps no snapshots and can't bring deleted files back. That is why this guide renews your offline copy, `Second Copy`, every month.
- **An incomplete backup says so.** After each backup, rrbackup looks at the whole drive again. If a file could not be read, or if anything changed meanwhile, it says so and stores that with the backup, so any Mac can see it.

[SECURITY.md](../SECURITY.md) explains the design, its limits and what was tested.

## What you need

- Your Mac and the external drive with your files.
- An empty external drive, **at least twice as large** as the space your files use. It becomes your offline copy, `Second Copy`. Everything on it will be erased. A larger one lasts longer: you add a full copy regularly and keep the older ones. When it is full, you need an additional drive. Two of them, used in turn, are better still: see [Use two offline drives](#use-two-offline-drives).
- One more empty external drive, only if yours is not APFS (Encrypted) yet. Look in Disk Utility, as in [step 4](#step-4-encrypt-your-drives). Your files move to it, and your old drive stays untouched.
- A small USB stick for a copy of your backup records. It will be erased. Don't use a part of another drive for this.
- Paper, a pen and four envelopes. A notebook for your backup record.
- A phone with an authenticator app.
- Time. At an upload speed of 100 Mbit/s, 1 TB takes about a day. You can interrupt it and continue later.

## Step 1. Secure the Mac

1. Open **System Settings > General > Software Update** and check for updates. Before upgrading to macOS 28, migrate any encrypted Mac OS Extended drives using [step 4](#step-4-encrypt-your-drives) on a compatible Mac. Then install updates. This guide needs macOS 26 or later.
2. Open **System Settings > Privacy & Security > FileVault**. If it is off, turn it on and choose to create a recovery key instead of using your iCloud account. Write the key on paper. Wait until encryption finishes.
3. Use a long login password that you use nowhere else. rrbackup can't make this one for you. The Mac's own chip limits how fast anyone can guess it.
4. Open **System Settings > General > AirDrop & Handoff** (or **AirDrop & Continuity**) and turn off **Allow Handoff between this Mac and your iCloud devices**. Otherwise a copied password is also sent to your other devices.
5. In the System Settings search field, type `clipboard`. If a clipboard history is on, turn it off. Quit any other app that records the clipboard or the screen.

## Step 2. Install rrbackup

1. Open **Applications > Utilities > Terminal**. In the menu bar choose **Terminal > Secure Keyboard Entry**, so that it has a checkmark. This limits keyboard monitoring. Use a trusted Mac and avoid screen sharing.

   To run a command from this guide, copy it, paste it into Terminal and press Return. Run one at a time. Wait until the line ending in `%` returns before the next one.

2. Install Apple's command line tools. Click **Install**, then **Agree**, and wait for **Done**. If Terminal says they are already installed, carry on.

   ```sh
   xcode-select --install
   ```

3. Get the program:
   - **For the first installation and for every new version:** if Downloads already holds a folder or ZIP named `backup-main`, move it to the Trash. On GitHub, click the name of this repository, **backup**, at the top of the page. It stands right after the owner's name. If you are reading a printed or downloaded guide, ask the person who reviewed the installer for the repository link. Check that the selected branch is `main`. Click the green **Code** button, then **Download ZIP**. In Downloads, double-click the ZIP if there is no folder named `backup-main` yet.
   - **To install the same version again,** for example on a new Mac: don't download it, because a new download can be a newer version with a different SHA-256. If Downloads already holds a folder named `backup-main`, move it to the Trash. Copy the folder `rrbackup-…` from `Second Copy` to Downloads and rename the copy to `backup-main`. If there are several, take the one whose name ends with the first eight characters of the last SHA-256 on Sheet 2. If you haven't done step 8 yet, use the folder that is still in Downloads.

4. Go to that folder. If macOS asks whether Terminal may access Downloads, click **Allow**.

   ```sh
   cd ~/Downloads/backup-main
   ```

5. Check the installer. You need its SHA-256, a value of 64 characters, and it must **not come from GitHub**:
   - **For the first installation and for every new version:** get it from whoever reviewed the program or gave it to you, for example by phone or message. Every version has its own.
   - **To install the same version again:** take it from Sheet 2. If you haven't done step 8 yet, use the value you were given.

   Run this, enter the value and press Return. Spaces and capitals don't matter.

   ```sh
   read -r "SUM?SHA-256 of the installer: "; echo "${SUM// /}  install.sh" | shasum -a 256 -c
   ```

   The answer must be exactly `install.sh: OK`. If it isn't, enter the value once more, in case of a typing mistake. If it still isn't, **install nothing**, delete this folder and ask whoever gave you the value.

   Don't install without this check. This page shows no value, because someone who takes over the GitHub account could change the program and this page together. The value covers the whole folder: `install.sh` holds the SHA-256 of both tools and of every other file here. It stops if one of them is different, or if the folder holds anything else.

6. Install. Type your Mac login password when asked. Nothing appears as you type.

   ```sh
   sh install.sh --save-downloads
   ```

   Wait for `INSTALLED`. The installer downloads restic and rclone from their publishers and compares each one with a known SHA-256 before using it. It keeps both downloads in a new folder named `offline`, so that you can install again without the internet. It always installs exactly the versions that belong to this rrbackup.

7. Close the Terminal window and open a new one. This must show a list of commands:

   ```sh
   rrbackup --help
   ```

## Step 3. Make the passwords

Do this alone, with no screen sharing, and not in view of a camera.

1. Take four sheets of paper. Label two of them **Sheet 1: opens my files** and two of them **Sheet 2: logs in to the storage**.
2. Run this and type `HostBrr`. It shows six passwords once.

   ```sh
   rrbackup passwords
   ```

3. Copy each password by hand onto both copies of its sheet:

   | Sheet | Password | What it does |
   | --- | --- | --- |
   | 1 | Crypt | Opens the outer encryption, together with Salt |
   | 1 | Salt | Opens the outer encryption, together with Crypt |
   | 1 | Restic | Opens the inner encryption |
   | 1 | Drive | Unlocks the drive you back up and the USB stick `Records` |
   | 1 | Copy | Unlocks `Second Copy`, your offline copy |
   | 2 | Access | Logs in to the Storagebox and its control panel |

   The letters i, l, o and u are never used after the first hyphen. So `0` is always zero and `1` is always one.

   **Type each password only where it belongs.** Crypt, Salt and Restic go only into rrbackup. Drive and Copy go only into Disk Utility and into the window in which macOS asks for a drive's password. Only **Access** is for a website, the control panel DirectAdmin. If you ever type a password from Sheet 1 anywhere else, treat it as known to someone else and do the last points of [Lock someone out](RECOVERY.md#lock-someone-out).

4. If you want to paste passwords for everyday backups, also save them in your password manager now, except **Copy**, which you need only once a month. A password manager that syncs is only as strong as its own master password. If nothing weaker than these passwords should stand between anyone and your files, keep them only on paper.
5. Compare every sheet with the screen once more. Then press Return to erase the screen.
6. Add the FileVault recovery key from step 1 to both copies of Sheet 1.

**If you lose both copies of Sheet 1 and have no other copy of its passwords, nobody can open your backup.** Not you, not the company that stores it.

## Step 4. Encrypt your drives

**Before you upgrade to macOS 28:** it can't open encrypted drives in the older Mac OS Extended format. It opens that format only when it isn't encrypted ([Apple](https://support.apple.com/en-us/125615)). If yours is encrypted and Mac OS Extended, do this step first.

Open **Disk Utility** and choose **View > Show All Devices**. In the sidebar, click the indented line with the name of the drive that holds your files. Read the format under its name.

### If it says APFS (Encrypted)

1. [Erase the empty drive](#erase-a-drive-and-encrypt-it) and name it `Second Copy`. Use the **Copy** password.
2. Keep the current password of your own drive for now, and write it on paper. You change it in step 8, once other copies of your files exist.

### If it says anything else

Your files are not encrypted, or are in a format rrbackup doesn't accept. Don't erase or convert this drive. Move to a new one:

1. [Erase an empty drive](#erase-a-drive-and-encrypt-it). Give it a simple name, such as `Family Photos`, and use the **Drive** password. It becomes your main drive.
2. Connect both drives. In Finder, open the old one, show hidden files with **Shift-Command-period**, and press **Command-A**, then **Command-C**. Open the new one and press **Command-V**. Wait until copying finishes.
3. Quit all other apps. Then compare every file on both drives. This can take hours and changes nothing. Leave both drives alone until it is finished, because rrbackup stops if anything on them changes meanwhile.

   ```sh
   rrbackup compare
   ```

   At `Drive or folder with the originals`, type the old drive's name. At `Drive or folder with the copy`, type the new drive's name.

4. Wait for `SAME`. It names the time at which rrbackup began its last look at both drives. What changes after that, it can't notice. If it says `DIFFERENT` or `CHANGED DURING THE COMPARISON`, see [The copy is different](RECOVERY.md#the-copy-is-different). Then read what it lists under `Left out of this comparison`. Files named `.DS_Store` hold only how Finder shows a folder, and the tags in files that start with `._` were compared. Look at anything else in that list yourself, for example at files in the old drive's Trash, before you rely on the new drive.
5. Unplug the old drive. Keep it untouched until you have finished step 8.

### Erase a drive and encrypt it

**Erase only a drive that holds nothing you need.** If it holds the only copy, or the only other copy, of any file, stop and use a different drive. This is also true after an attack, a loss or damage.

1. **If a drive with your files is unlocked and you can't find its password, leave it connected and stop here.** Do [Save an unlocked drive](RECOVERY.md#save-an-unlocked-drive) instead. Otherwise eject and unplug every other external drive, so that you can't erase the wrong one.
2. Open the drive in Finder once more and make sure that you need nothing on it.
3. In Disk Utility choose **View > Show All Devices**. Under **External**, click the top line of the drive, which usually shows its maker. Check that the capacity is right. **Everything on it will be deleted.**
4. Click **Erase**. Enter a name without any of the characters `/ \ * ? [ ]`.
5. For **Scheme** choose **GUID Partition Map**. For **Format** choose **APFS (Encrypted)**. If the drive with your files is case-sensitive, choose **APFS (Case-sensitive, Encrypted)** for the new main drive and for `Second Copy`.
6. Enter the password from Sheet 1 twice, exactly as written, and click **Choose**. For the drive you back up and for `Records`, use **Drive**. For `Second Copy` and any other offline copy, use **Copy**. Leave the hint empty.
7. Click **Erase**, then **Done**.
8. Eject the drive, unplug it and connect it again. Unlock it by typing the password from paper. Leave **Remember this password in my keychain** off. If the password is refused, compare both copies of Sheet 1, correct the wrong one and erase the drive again.

## Step 5. Set up the online storage

HostBrr gives money back only within the first 7 days, and not for payments with cryptocurrency. So finish steps 1 to 4 before you order.

1. Open [hostbrr.com/storageboxes.html](https://hostbrr.com/storageboxes.html) and choose:
   - **Capacity:** at least a third larger than the space your files use now, and more if they grow quickly. You can switch to a larger one at any time.
   - **Billing cycle:** Monthly. Pay for a year only after step 8 has worked.
   - **Location: United States.** The page starts with Germany, and rrbackup can't use that server.
   - Click **Order Now**.
2. **Domain:** the form needs one, but the backup doesn't use it, and you don't have to own it. Make one up that ends in `.example`, with some digits, such as `drive4821.example`. Don't use your name. Click **Continue**. The summary must show `USA` after the size.
3. Create an account. Give it a password of at least 44 uniformly random upper- and lowercase letters and digits, made by your password manager. If HostBrr doesn't accept that length, use the longest it accepts. Pay by card or PayPal.
4. Log in to the [client area](https://my.hostbrr.com/client/login). Click your name at the top right, then **Manage Account**, then the **Authentication** tab. Tick **Enable Two-Factor Authentication** and set up your authenticator app. Write the client area's username on both copies of Sheet 2, and also the secret or recovery code if it shows one.
5. When HostBrr reports that the Storagebox is ready, open its page in the client area. It shows a hostname, a username and a password. **The hostname must be `ftpus1.hostypanel.com`.** If it is another one, stop: rrbackup doesn't know that server and refuses it. Open a ticket and ask HostBrr to move you to `ftpus1.hostypanel.com` or to give your money back.
6. Write the Storagebox username on both copies of Sheet 2.
7. Open the control panel, DirectAdmin, from that page. The address must start with `https://`, and the browser must not show a warning. Log in with the username and password from the page.
8. Change that password in DirectAdmin, not in the client area, which could store the new one and show it on the page. Click your username at the top right, then **Password**. Enter the password from the page, then **Access** from Sheet 2 twice, exactly as written. If it offers to change several passwords, such as those for FTP and the database, choose all of them. Save. If you can't find something in DirectAdmin, type its name in the search field at the top.
9. Log out of DirectAdmin and log in again. Type the username and **Access** from the other copy of Sheet 2. If that works, both copies are right.

Use this Storagebox for nothing else. Install no app such as Nextcloud and put no website on it: a flaw in one of them could let someone delete your backup. Add no SSH keys and no FTP accounts, and never use it over FTP, which can send the password without encryption.

## Step 6. Connect and test

1. Connect the drive with your files and unlock it.
2. Run this once:

   ```sh
   rrbackup start
   ```

3. Answer its questions:

   | It asks | You type |
   | --- | --- |
   | Where is the backup stored | `HostBrr` |
   | HostBrr username | The Storagebox username from Sheet 2 |
   | Name of the drive to back up | Its name exactly as in Finder |
   | Type NEW to continue | `NEW` |
   | Access, Crypt, Salt and Restic password | **Type them from the first copy of your sheets. Don't paste.** |

   Nothing appears while you type a password. Capitals, spaces and hyphens don't matter here. Typing from paper proves that your handwriting works. Two extra characters in each password reveal almost every mistake at once. The rest show up when the login or the test fails.

   If a password is refused, or the server refuses the login, compare both copies of the sheet and correct the wrong one. If neither works, press **Control-C** and run `rrbackup passwords` again. Copy only the password you need from the new set and cross out the old one. For Access, also set the new one in DirectAdmin, as in step 5. Then run `rrbackup start` again. This is safe now, because nothing is backed up yet. After three refused logins in a row, wait an hour, because HostBrr can block your internet address for a while.

4. Wait for `SETUP COMPLETE`. rrbackup has now encrypted a test file, uploaded it, downloaded it, decrypted it and compared it. It has also confirmed both encryption layers on every stored file. Your own files are not backed up yet. [Save your inventory](#save-your-inventory) now. If you lose its value before your first backup, `rrbackup start` shows it again.

### Save your inventory

The inventory is this Mac's list of your backups. Its value, a long number called `Inventory SHA-256`, proves later that nobody changed the list. A saved copy proves that no backup is missing, even if this Mac is lost. Neither holds a password, but the list names your storage login and your drive, so don't publish it.

The first time, and whenever you can't find or open the last one, [erase an empty USB stick and encrypt it](#erase-a-drive-and-encrypt-it). Name it `Records` and use the **Drive** password. If the drive you back up still has an older password, that's fine.

Do this whenever rrbackup shows a line starting with `Inventory SHA-256`:

1. Save the 64 characters with today's date in your password manager, or by hand on paper. Not only on this Mac, and not on `Records`, because then someone could change both together. Keep the older values too.
2. Connect and unlock `Records`. Leave the drive you back up connected too, so that rrbackup can see that they are two separate devices. Then run:

   ```sh
   rrbackup records
   ```

3. Enter the value **from where you saved it**, not from the Terminal window. This proves that you saved it correctly. Type `Records` as the drive.
4. Wait for `INVENTORY SAVED`. Eject the stick and keep it unplugged. If it says `INVENTORY SAVED, BUT NOT COMPARED WITH YOUR DRIVE`, the drive you back up isn't connected. The copy is good, but nothing shows that `Records` is a device of its own. If you have the drive, connect it and run the command again.

To use the copy, see [Verified recovery](RECOVERY.md#verified-recovery).

## Step 7. Make the first backup

1. Quit every app that uses the drive, such as Photos, and don't use the drive until the backup is finished. A file that changes during the backup may be saved half old and half new. rrbackup notices that afterwards and then says `INCOMPLETE` instead of `BACKUP COMPLETE`. Connect the Mac to power and keep the lid open.
2. Start the backup. At `The last Inventory SHA-256 you saved`, enter the value from step 6. If macOS asks whether Terminal may access files on a removable volume, click **Allow**.

   ```sh
   rrbackup backup
   ```

3. Wait for `BACKUP COMPLETE`. Copy the line below it, starting with `Backup 1`, into your paper record. The time in the lines above it says when rrbackup began its last look at the drive. What you change after that is only in the next backup. Then [save your inventory](#save-your-inventory). If the backup is interrupted, run the same command again. It continues where it stopped.
4. Download and check everything that is now stored. At `The last Inventory SHA-256 you saved`, enter the value you saved in point 3. It proves that no backup is missing.

   ```sh
   rrbackup check
   ```

5. Wait for `FULL CHECK COMPLETE`. If the check is interrupted, you can read only the missing parts with the command below. It ends with `CHECK FINISHED IN SEVERAL RUNS`, which is good enough here.

   ```sh
   rrbackup check --continue
   ```

## Step 8. Prove that you can restore

A backup counts only once you have restored it. Until the end of this step, don't erase or change any drive that holds your files.

1. Get `Second Copy` ready:
   - **If your drive was already APFS (Encrypted)**, you made `Second Copy` in step 4.
   - **If you moved your files to a new drive in step 4**, keep the old drive unplugged and untouched. [Erase the other empty drive](#erase-a-drive-and-encrypt-it), name it `Second Copy` and use the **Copy** password.
2. Connect and unlock `Second Copy`. Restore everything:

   ```sh
   rrbackup restore
   ```

   - Type the passwords from the **second** copy of your sheets.
   - Press Return for the newest backup and Return again for everything.
   - Type `Second Copy` as the drive to restore to.

3. Don't open the new folder before the end. Wait for `RESTORE COMPLETE`. rrbackup takes nothing from earlier runs on this Mac for this, so it shows that everything in this backup is really stored online and came back. If it warns about links, see [Links](RECOVERY.md#links). The last line shows the new folder, for example `/Volumes/Second Copy/Restored-2026-12-25-1530-ab12cd34`. Its name holds the date and the ID of the backup. If a restore is interrupted, the name starts with `Unfinished-` instead. Never use such a folder. Run the restore again.
4. Eject `Second Copy`, connect it again and unlock it. Also connect the drive you back up. Quit all other apps and leave both drives alone until the end, because the comparison proves nothing if anything changes meanwhile. Then compare every file:

   ```sh
   rrbackup compare --offline
   ```

   - For the originals, type the name of the drive you back up.
   - For the copy, type `Second Copy/` and the folder's name, for example `Second Copy/Restored-2026-12-25-1530-ab12cd34`.

5. Wait for `OFFLINE COPY VERIFIED`. It means that every file was the same as on your drive when they were compared, that nothing in either place had changed when rrbackup began its last look at both, that the copy is on a different physical drive and that both drives are encrypted. [The copy is different](RECOVERY.md#the-copy-is-different) lists what it doesn't compare. The folder now has a name that starts with `Verified-`.
   - Copy the line below that message into your paper record. After a loss, it tells you which folder to use.
   - Save the value after `Contents SHA-256`, including the `2-` in front, where you save your inventory values, next to the folder's name. If a later comparison shows the same value, the names, contents and tags of all files in this folder are what they are today. It says nothing about dates.
   - If it says `DIFFERENT` or `CHANGED DURING THE COMPARISON`, see [The copy is different](RECOVERY.md#the-copy-is-different). If it stops before comparing, see [Not an offline copy](RECOVERY.md#not-an-offline-copy).
   - Then open some files of every kind on the drive you back up, and a photo library if you have one. They are the same as those in the copy. Don't open any on `Second Copy`: some apps change a file when they open it.
6. If your own drive was already encrypted before you started, give it the new password now. In Disk Utility, click its name and choose **File > Change Password**. Enter the old password, then **Drive** from Sheet 1, exactly as written. Eject the drive, connect it again and unlock it from paper. If that fails, your files are safe on `Second Copy` and in the online backup.
7. Look for SSH keys, with which someone could log in without your password. Type `HostBrr`, the username and **Access**, and wait for `NO SSH KEYS`. That is only about the places it names. It says nothing about DirectAdmin, FTP accounts or connections that are already open.

   ```sh
   rrbackup keys
   ```

8. Prepare for a new Mac, so that you can install rrbackup even without GitHub:
   - In Finder, copy the `backup-main` folder from Downloads to `Second Copy`, including its `offline` folder. Rename the copy to `rrbackup-` and the first eight characters of the installer's SHA-256, for example `rrbackup-1a2b3c4d`.
   - On both copies of Sheet 2, write `Installer`, today's date and the SHA-256 that you used in step 2, in groups of four characters. It isn't secret.
   - Eject `Second Copy`, connect it again and unlock it. Then check the folder with the value on paper:

   ```sh
   read -r "SUM?SHA-256 of the installer: "; SUM=${(L)SUM// /}; (cd "/Volumes/Second Copy/rrbackup-${SUM:0:8}" && echo "$SUM  install.sh" | shasum -a 256 -c && sh install.sh --check)
   ```

   Type the value from Sheet 2. Then run the command again and type it from the other copy of Sheet 2. Both times, the answer must be `install.sh: OK` and then `FOLDER COMPLETE`. If `install.sh` isn't `OK`, or if there is no such folder, compare the paper with the value you used in step 2 and with the folder's name. If another file is missing or changed, copy the folder again.

   Close the Terminal window, because it keeps `Second Copy` in use. Then eject and unplug `Second Copy`. It is now your offline copy. Keep it in another building if you can. A Mac that has never had Apple's command line tools still needs the internet once to get them.
9. Put each sheet in its own envelope and hide or lock them away:
   - Keep the two copies of each sheet in two different buildings.
   - Keep Sheet 1 and Sheet 2 apart.
   - **Never keep Sheet 1 with a drive.** It unlocks the drives, so whoever finds both can read your files.
   - Add a printout of [RECOVERY.md](RECOVERY.md), of [BY-HAND.md](BY-HAND.md) and of this page to each copy of Sheet 2.
10. If you moved your files to a new drive in step 4, the old drive still holds them. Unless it was encrypted, anyone who finds it can read them. Lock it away as an extra copy. Erasing it later doesn't reliably remove every trace, so never sell it or give it away.

You are done.

## Step 9. Keep it working

| When | Do this |
| --- | --- |
| After important changes, and at least once a week | Connect the drive, quit apps that use it and run `rrbackup backup`. Enter the last inventory value you saved. Copy the `Backup` line into your record and [save your inventory](#save-your-inventory). |
| Every month | Look for [a new version of rrbackup](#update-rrbackup). [Renew the offline copy](#renew-the-offline-copy). In DirectAdmin, check that less than 75% of the space is used. |
| Every three months | Run `rrbackup check`, enter the last inventory value you saved and wait for `FULL CHECK COMPLETE`. |
| Every year | [Rehearse a loss](#rehearse-a-loss). |

Enter these as repeating events in the Calendar app now, with an alert. Nothing else reminds you, and rrbackup can't warn you about a backup that you forgot.

**Don't skip the monthly copy.** If someone deletes the online backup, `Second Copy` and your drive are all you have. Whatever is newer than `Second Copy` then exists only on the drive.

Weekly matters too. rrbackup warns you if a backup has disappeared, but only when you run it.

A check and a full restore each download everything. HostBrr includes five times the size of your Storagebox per month, which is enough for both.

Back up from one Mac at a time. If a backup has disappeared or anything looks wrong, delete nothing, neither online nor copies, and go to [RECOVERY.md](RECOVERY.md).

### Renew the offline copy

The older copies stay. Never delete one to make space for a new one.

1. Run `rrbackup backup` and wait for `BACKUP COMPLETE`. Copy the `Backup` line into your record and [save your inventory](#save-your-inventory).
2. Connect and unlock `Second Copy`. If it has too little space for another full copy, stop. Use a larger empty drive, or an additional one, [erased and encrypted](#erase-a-drive-and-encrypt-it) with the **Copy** password.
3. Restore everything and compare it while no other app is open, as in points 2 to 5 of [step 8](#step-8-prove-that-you-can-restore). You need `RESTORE COMPLETE` and then `OFFLINE COPY VERIFIED`. Write down the new line and save the new value.
4. Open several files of every kind on the drive you back up, old ones and new ones. The comparison proves that the copy matches your drive. It can't tell whether the files on your drive are still good.
5. Keep every older `Verified-…` folder, and every `Restored-…` folder that an earlier version of rrbackup made. They hold older versions of your files, and files that you have deleted since. When the drive is full, use an additional one, [erased and encrypted](#erase-a-drive-and-encrypt-it) with the **Copy** password. If you delete an older folder, what existed only there is then only at HostBrr, and nothing brings it back if HostBrr loses it. No step in this guide can tell you whether you still need it.

   A file that you made and deleted again between two offline copies is in neither of them. It is only at HostBrr. If that matters to you, renew the offline copy more often.
6. Eject and unplug the drive.

### Update rrbackup

rrbackup, restic and rclone belong together, and you update them together. **Don't use the update commands of restic and rclone themselves.** rrbackup works only with the exact versions that it was tested with, and refuses any other.

Before a macOS upgrade, read the note at the start of [step 4](#step-4-encrypt-your-drives).

Once a month, open this repository on GitHub and choose **Actions**, then **Test**. Look at the newest run on `main`:

- **It has a green checkmark and is at most two weeks old:** the program passed every test, and nobody has reported a weakness in restic or rclone that wasn't looked at. The tests run every week by themselves.
- **It is red or older:** ask the person who reviewed the program whether you need a new version. Your backup still works. GitHub also stops the weekly tests if nothing in the repository changes for 60 days. Its owner can turn them on again on the same page.

The front page of the repository shows when it was last changed. If that is later than the date next to `Installer` on Sheet 2, get the new version. Repeat [step 2](#step-2-install-rrbackup) with a new download and the SHA-256 of the new version. After that, run the command below. Then restore one small folder with `rrbackup restore` and open a file in it.

```sh
rrbackup list
```

Then repeat point 8 of [step 8](#step-8-prove-that-you-can-restore). The new version gets a folder of its own on `Second Copy`, and its SHA-256 goes below the old one on both copies of Sheet 2. Keep the old folder and the old value until the new folder has passed that check. Only then cross out the old value and delete the old folder, which is named `backup-main` if an earlier version of this guide made it. Your records, your backup and your offline copies stay as they are. Don't run `rrbackup start` again. If a later `rrbackup compare --offline` has no record of a copy that an earlier version made, keep that copy and [renew the offline copy](#renew-the-offline-copy).

### Use two offline drives

Whoever renews the only offline copy has to connect it, and for that time nothing is out of reach of a mistake, malware or a power surge. With two drives, one is always unplugged:

1. [Erase another empty drive](#erase-a-drive-and-encrypt-it) and also name it `Second Copy`, with the **Copy** password. Write `A` on the case of one drive and `B` on the other.
2. Use them in turn: renew A the first time, B the next time. **Never connect both at once,** because the Mac can't tell you which is which.
3. Add `A` or `B` to each line about `Second Copy` in your paper record. Put the folder with the installer on both, as in point 8 of [step 8](#step-8-prove-that-you-can-restore).
4. Keep them in two different buildings, never together with Sheet 1.

**Plan the space.** Each renewal is another full copy. If your files use 1 TB, twelve renewals need 12 TB, half of it on each drive. Order the next drive before one is full.

### Rehearse a loss

Do this once after step 8, and then every year. It shows whether you could start again from nothing.

1. Take another Mac that you trust, with FileVault on, and only these: Sheet 1 and Sheet 2 from **one** of your two buildings, `Second Copy`, `Records` and the last inventory value. Don't look at anything else, as if it were gone. Only if the drive you back up is case-sensitive, also take a spare drive, [erased and encrypted](#erase-a-drive-and-encrypt-it) as **APFS (Case-sensitive, Encrypted)**.
2. Make a new account there, only for this. It has a home folder of its own, so nothing that is already on that Mac is changed. Open **System Settings > Users & Groups** and click **Add User**. For **New User** choose **Administrator**, and name it `Rehearsal`. Log out and log in with it. Do the points up to 6 in this account.
3. Look whether that Mac already has rrbackup, and write down the answer, `yes` or `no`. In Terminal, run:

   ```sh
   [ -e /Library/RRBackup ] && echo yes || echo no
   ```

4. Install rrbackup with the folder on `Second Copy` and the SHA-256 on Sheet 2, as in [step 2](#step-2-install-rrbackup). If it was there already, this replaces only the program.
5. Do [Verified recovery](RECOVERY.md#verified-recovery). At `Path to restore`, type one small folder. As the drive to restore to, type `THIS MAC`. If the drive you back up is case-sensitive, type the name of the spare drive instead. A rehearsal should change nothing on `Second Copy`. At the last question press Return. **Don't type `ADOPT`,** because the backup stays with your own Mac.
6. Open the restored files. If anything was missing, unreadable or unclear, correct it now, on both copies of the sheets. Eject all drives. Only if you wrote down `no`, remove the program:

   ```sh
   sudo rm -rf /Library/RRBackup /etc/paths.d/rrbackup
   ```

7. Log out and log in with the account that was there before. In **System Settings > Users & Groups**, click the **Info** button next to `Rehearsal`, then **Delete User**, and choose **Delete the home folder**. That removes the restored files too. Check the name twice and **delete no other account.** Put everything back.

### What is not backed up

- Top-level folders that macOS manages: `.Spotlight-V100`, `.Trashes`, `.fseventsd`, `.TemporaryItems` and `.DocumentRevisions-V100`. **`.Trashes` is the drive's Trash,** so what is in it is not backed up. rrbackup names each folder that it leaves out. A file or link with one of these names is yours, so it is backed up.
- What a link leads to, if that is on another drive or on the Mac's own disk. A backup and an offline copy hold only the link itself. See [Links](RECOVERY.md#links).
- Creation dates, the Finder's Locked setting and access control lists. File contents, folders, modification dates and Finder tags are kept.
- Files on other drives, files on a drive or disk image that is connected in a folder of this one, and files that exist only in iCloud or another cloud service.
- What a file was at a moment between two backups. Each backup holds the drive as it was during that backup.
