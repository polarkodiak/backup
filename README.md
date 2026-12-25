# Encrypted backup of an external Mac drive

This guide sets up a backup of one external drive in a Hetzner Storage Box. It is for Macs with Apple silicon (M1 or later) and macOS 26 or later.

**Already set up?** Never run the setup again for an existing backup. To continue it on another Mac, see [Use a new Mac](RECOVERY.md#use-a-new-mac). To get a newer boxbackup, see [Update the tools](#update-the-tools).

**Lost a file, a drive or your Mac? Go straight to [RECOVERY.md](RECOVERY.md).**

Do the steps in order and finish each one before starting the next. If you see something different from what a step says, stop and look in [When something goes wrong](RECOVERY.md#when-something-goes-wrong).

## How your files are protected

- **Encrypted twice on your Mac.** restic encrypts your files with AES-256. rclone then encrypts the result again with XSalsa20-Poly1305 and a different 256-bit key. Hetzner receives only unreadable data with unreadable names.
- **Independent random passwords.** boxbackup makes each password from 270 random bits. It refuses anything that doesn't have the exact form of such a password.
- **Passwords never saved by boxbackup.** It asks for them each time and passes them on in memory only.
- **The server is checked first.** If it can't prove it is Hetzner, no password is sent.
- **Old backups stay.** boxbackup can't delete or replace backup data. If someone with your storage password does, Hetzner's own read-only snapshots can bring it back.
- **An incomplete backup says so.** Whether every file could be read is stored with each backup, so any Mac can see it.

[SECURITY.md](SECURITY.md) explains the design, its limits and what was tested.

## What you need

- Your Mac and the external drive with your files.
- An empty external drive, **at least twice as large** as the space your files use. It becomes your offline copy, `Second Copy`. Everything on it will be erased. It needs twice the space because you never delete the old copy before a new one next to it has proven itself.
- One more empty external drive, only if yours is not APFS (Encrypted) yet. Look in Disk Utility, as in [step 4](#step-4-encrypt-your-drives). Your files move to it, and your old drive stays untouched.
- Two small USB sticks for a copy of your backup records. Use them one at a time. Each will be erased.
- Paper, a pen and four envelopes. A notebook for your backup record.
- A phone with an authenticator app.
- Time. At an upload speed of 100 Mbit/s, 1 TB takes about a day. You can interrupt it and continue later.

For maximum resilience also reserve another encrypted drive for rotation. Keep one generation disconnected while refreshing the other.

## Step 1. Secure the Mac

1. Open **System Settings > General > Software Update** and check for updates. Before upgrading to macOS 28, migrate any encrypted Mac OS Extended drives using [step 4](#step-4-encrypt-your-drives) on a compatible Mac. Then install updates. This guide needs macOS 26 or later.
2. Open **System Settings > Privacy & Security > FileVault**. If it is off, turn it on and choose to create a recovery key instead of using your iCloud account. Write the key on paper. Wait until encryption finishes.
3. Use a long login password that you use nowhere else. boxbackup can't make this one for you. The Mac's own chip limits how fast anyone can guess it.
4. Open **System Settings > General > AirDrop & Handoff** (or **AirDrop & Continuity**) and turn off **Allow Handoff between this Mac and your iCloud devices**. Otherwise a copied password is also sent to your other devices.
5. In the System Settings search field, type `clipboard`. If a clipboard history is on, turn it off. Quit any other app that records the clipboard or the screen.

## Step 2. Install boxbackup

1. Open **Applications > Utilities > Terminal**. In the menu bar choose **Terminal > Secure Keyboard Entry**, so that it has a checkmark. This limits keyboard monitoring. Use a trusted Mac and avoid screen sharing.

   To run a command from this guide, copy it, paste it into Terminal and press Return. Run one at a time. Wait until the line ending in `%` returns before the next one.

2. Install Apple's command line tools. Click **Install**, then **Agree**, and wait for **Done**. If Terminal says they are already installed, carry on.

   ```sh
   xcode-select --install
   ```

3. Use the signed **backup-main** folder from the release kit. Keep older verified kits. Move any old folder out of Downloads before extracting the new ZIP. A plain source ZIP needs internet access for the first install. Obtain the SHA-256 of **allowed_signers** and the release name from your independent release record. If you have neither, stop. A hash copied from this repository alone cannot authenticate it.
4. Open the extracted folder in Terminal and display the signer's file hash.

   ```sh
   cd ~/Downloads/backup-main
   /usr/bin/shasum -a 256 allowed_signers
   ```

   Compare all 64 characters with the external record. Stop on any mismatch. After a match, verify the signature and every listed file. Use the verification commands from your trusted release record. They are repeated here for convenience.

   ```sh
   /usr/bin/ssh-keygen -Y verify -f ./allowed_signers -I release -n boxbackup -s SHA256SUMS.sig < SHA256SUMS && /usr/bin/shasum -a 256 -c SHA256SUMS
   ```

   Require a good signature for release and **OK** for every file. These checks also apply when installing from offline media. Save the signer's hash outside this Mac and outside the kit. This release uses a one-time key. Every future signer needs independent confirmation.

5. Check the installer. The answer must be exactly `install.sh: OK`. If it isn't, stop, delete the folder and the ZIP, and download again. This detects a damaged download. If someone you trust, such as an auditor, gave you the installer's SHA-256 separately, it must also be the same as the one in this command.

   ```sh
   echo "262f8533ae76b58367e33901844953d782dc45517e216be6f45b7455a650f57f  install.sh" | shasum -a 256 -c
   ```

6. Install. Type your Mac login password when asked. Nothing appears as you type.

   ```sh
   /bin/sh ./install.sh --save-downloads
   ```

   Wait for `INSTALLED`. The installer downloads restic and rclone from their publishers and compares each one with a known SHA-256 before using it. It keeps both downloads in a new folder named `offline`, so that you can install again without the internet.

7. Close the Terminal window and open a new one. This must show a list of commands:

   ```sh
   command -v boxbackup
   /Library/BoxBackup/boxbackup --help
   ```

The first answer must be exactly `/Library/BoxBackup/boxbackup`. Stop if it differs. Use this full path in place of `boxbackup` for all commands if uncertain.

## Step 3. Make the passwords

Do this alone, with no screen sharing, and not in view of a camera.

1. Take four sheets of paper. Label two of them **Sheet 1: opens my files** and two of them **Sheet 2: logs in to Hetzner**.
2. Run this. It shows seven passwords once.

   ```sh
   boxbackup passwords
   ```

3. Copy each password by hand onto both copies of its sheet:

   | Sheet | Password | What it does |
   | --- | --- | --- |
   | 1 | Crypt | Opens the outer encryption, together with Salt |
   | 1 | Salt | Opens the outer encryption, together with Crypt |
   | 1 | Restic | Opens the inner encryption |
   | 1 | Drive | Unlocks the drive you back up and the USB stick `Records` |
   | 1 | Copy | Unlocks `Second Copy`, your offline copy |
   | 2 | Main | Logs in to the whole Storage Box |
   | 2 | Access | Logs in to this backup only |

   The letters i, l, o and u are never used after the first hyphen. So `0` is always zero and `1` is always one.

4. If you want to paste passwords for everyday backups, also save them in your password manager now, except **Copy**, which you need only every three months. A password manager that syncs is only as strong as its own master password. For maximum isolation keep decryption passwords on paper in separate secure locations. Password length alone cannot guarantee a security level.
5. Compare every sheet with the screen once more. Then press Return to erase the screen.
6. Add the FileVault recovery key from step 1 to both copies of Sheet 1.

**If you lose both copies of Sheet 1 and have no other copy of its passwords, nobody can open your backup.** Not you, not Hetzner.

## Step 4. Encrypt your drives

**Before you upgrade to macOS 28:** it can't open encrypted drives in the older Mac OS Extended format. It opens that format only when it isn't encrypted ([Apple](https://support.apple.com/en-us/125615)). If yours is encrypted and Mac OS Extended, do this step first.

Open **Disk Utility** and choose **View > Show All Devices**. In the sidebar, click the indented line with the name of the drive that holds your files. Read the format under its name.

### If it says APFS (Encrypted)

1. [Erase the empty drive](#erase-a-drive-and-encrypt-it) and name it `Second Copy`. Use the **Copy** password.
2. Keep the current password of your own drive for now. You change it in step 8, once other copies of your files exist.

### If it says anything else

Your files are not encrypted, or are in a format boxbackup doesn't accept. Don't erase or convert this drive. Move to a new one:

1. [Erase an empty drive](#erase-a-drive-and-encrypt-it). Give it a simple name, such as `Family Photos`, and use the **Drive** password. It becomes your main drive.
2. Connect both drives. In Finder, open the old one, show hidden files with **Shift-Command-period**, and press **Command-A**, then **Command-C**. Open the new one and press **Command-V**. Wait until copying finishes.
3. Compare every file on both drives. This can take hours and changes nothing.

   ```sh
   boxbackup compare
   ```

   At `Drive or folder with the originals`, type the old drive's name. At `Drive or folder with the copy`, type the new drive's name.

4. Wait for `SAME`. If it says `DIFFERENT`, see [The copy is different](RECOVERY.md#the-copy-is-different).
5. Unplug the old drive. Keep it untouched until you have finished step 8.

### Erase a drive and encrypt it

**Erase only a drive that holds nothing you need.** If it holds the only copy, or the only other copy, of any file, stop and use a different drive. This is also true after an attack, a loss or damage.

1. **Unplug every other external drive.** This stops you from erasing the wrong one.
2. Open the drive in Finder once more and make sure that you need nothing on it.
3. In Disk Utility choose **View > Show All Devices**. Under **External**, click the top line of the drive, which usually shows its maker. Check that the capacity is right. **Everything on it will be deleted.**
4. Click **Erase**. Enter a name without any of the characters `/ \ * ? [ ]`.
5. For **Scheme** choose **GUID Partition Map**. For **Format** choose **APFS (Encrypted)**. If the drive with your files is case-sensitive, choose **APFS (Case-sensitive, Encrypted)** for the new main drive and for `Second Copy`.
6. Enter the password from Sheet 1 twice, exactly as written, and click **Choose**. For the drive you back up and for `Records`, use **Drive**. For `Second Copy` and any other offline copy, use **Copy**. Leave the hint empty.
7. Click **Erase**, then **Done**.
8. Eject the drive, unplug it and connect it again. Unlock it by typing the password from paper. Leave **Remember this password in my keychain** off. If the password is refused, compare both copies of Sheet 1, correct the wrong one and erase the drive again.

## Step 5. Set up the Storage Box

1. Open [accounts.hetzner.com](https://accounts.hetzner.com/) and create an account or log in. Give it a password of at least 44 uniformly random upper- and lowercase letters and digits, made by your password manager. If Hetzner doesn't accept that length, use the longest it accepts.
2. Open **Settings > Two-factor authentication** and click **Enable 2-FA**. Write the recovery key and your customer number on both copies of Sheet 2. Then set up your authenticator app. If you lose this recovery key, Hetzner sends a new one only by regular mail.
3. Open [console.hetzner.com](https://console.hetzner.com/), then your project. Choose **Storage Boxes > Create Storage Box**:
   - **Location:** the closest one.
   - **Type:** at least twice the space your files use now. BX11 has 1 TB, BX21 has 5 TB, BX31 has 10 TB and BX41 has 20 TB.
   - **Access:** no SSH key. For the password, enter **Main** from Sheet 2 exactly as written.
   - **Additional settings:** turn on **SSH Support** and **External Reachability**. Leave everything else off.
   - Check the price, then click **Create & Buy now**.
4. Write the username, such as `u123456`, on both copies of Sheet 2.
5. Open the new Storage Box and go to its sub-accounts. Create one:
   - **Directory:** `mac-drive`. It must be new and used for nothing else.
   - **Password:** **Access** from Sheet 2 exactly as written.
   - Turn on **SSH Support** and **External Reachability**. Leave **read-only** and everything else off.
6. Write the sub-account's username, such as `u123456-sub1`, on both copies of Sheet 2.
7. Open **Snapshots** in the upper menu bar. Turn on automatic snapshots, **daily**, with the highest number of slots your plan offers. Turn on **Display snapshot directory**.
8. If the Storage Box offers protection against deletion, turn it on.

Never use the Storage Box over FTP. It would send the password without encryption, and Hetzner can't turn FTP off.

## Step 6. Connect and test

1. Connect the drive with your files and unlock it.
2. Run this once:

   ```sh
   boxbackup start
   ```

3. Answer its questions:

   | It asks | You type |
   | --- | --- |
   | Storage Box sub-account username | The assigned sub-account, for example `u123456-sub1` |
   | Name of the drive to back up | Its name exactly as in Finder |
   | Type NEW to continue | `NEW` |
   | Access, Crypt, Salt and Restic password | **Type them from the first copy of your sheets. Don't paste.** |

   Nothing appears while you type a password. Capitals, spaces and hyphens don't matter here. Typing from paper proves that your handwriting works. Two extra characters in each password reveal almost every mistake at once. The rest show up when the login or the test fails.

   If a password is refused, or Hetzner refuses the login, compare both copies of the sheet and correct the wrong one. If neither works, press **Control-C**. If initialization has already begun, keep all original secrets and see [recovery](RECOVERY.md). Only before initialization, run `boxbackup passwords` again. Copy only the password you need from the new set and cross out the old one. For Access, also set the new one at Hetzner with **Reset Password** for the sub-account. Then run `boxbackup start` again. This is safe now, because nothing is backed up yet.

4. Wait for `SETUP COMPLETE`. boxbackup has now encrypted a test file, uploaded it, downloaded it, decrypted it and compared it. It has also confirmed both encryption layers on every file at Hetzner. Your own files are not backed up yet. [Save your inventory](#save-your-inventory) now.

### Save your inventory

The inventory is this Mac's list of your backups. Its value, a long number called `Inventory SHA-256`, proves later that nobody changed the list. A saved copy proves that no backup is missing, even if this Mac is lost. Neither holds a password, but the list names your Storage Box and your drive, so don't publish it.

Only for a brand-new blank stick, [erase the USB stick and encrypt it](#erase-a-drive-and-encrypt-it). Name it `Records` and use the **Drive** password. If the drive you back up still has an older password, that's fine.

Do this whenever boxbackup shows a line starting with `Inventory SHA-256`:

1. Save the 64 characters with today's date in your password manager, or by hand on paper. Not only on this Mac. Keep the older values too. Mark the newest verified value clearly and record the time and the matching file name.
2. Connect and unlock `Records`. Then run:

   ```sh
   boxbackup records
   ```

3. Enter the value **from where you saved it**, not from the Terminal window. This proves that you saved it correctly. Type `Records` as the drive.
4. Wait for `INVENTORY SAVED`. Eject it, reconnect it and check the saved file. In Terminal type `/usr/bin/shasum -a 256 ` with a trailing space, drag the saved file from Finder onto Terminal, and press Return. The first 64 characters must match your independent value. Eject the stick and keep it unplugged. Repeat on a second encrypted stick kept elsewhere, preparing that blank stick the same way. Never erase a stick with existing inventories.

To use the copy, see [Verified recovery](RECOVERY.md#verified-recovery).

## Step 7. Make the first backup

1. Quit every app that uses the drive, such as Photos. A file that changes during the backup may be saved half old and half new. Connect the Mac to power and keep the lid open.
2. Start the backup. At `The last Inventory SHA-256 you saved`, enter the value from step 6. If macOS asks whether Terminal may access files on a removable volume, click **Allow**.

   ```sh
   boxbackup backup
   ```

3. Wait for `BACKUP COMPLETE`. Copy the line below it, starting with `Backup 1`, into your paper record. Then [save your inventory](#save-your-inventory). If the backup is interrupted, run the same command again. It continues where it stopped.
4. Check history and download the repository data. Enter your **latest independently saved** inventory value from the previous step. Do not use an older one.

   ```sh
   boxbackup check
   ```

5. Wait for `FULL CHECK COMPLETE`. If the check is interrupted, you can read only the missing parts with the command below. It ends with `CHECK FINISHED IN SEVERAL RUNS`, which describes earlier reads. Run `boxbackup check` again for a fresh full pass before continuing.

   ```sh
   boxbackup check --continue
   ```

6. In Hetzner Console, open **Snapshots** and create a manual snapshot. Hetzner never deletes manual snapshots by itself.

## Step 8. Prove that you can restore

A backup counts only once you have restored it. Until the end of this step, don't erase or change any drive that holds your files.

1. Get `Second Copy` ready:
   - **If your drive was already APFS (Encrypted)**, you made `Second Copy` in step 4.
   - **If you moved your files to a new drive in step 4**, keep the old drive unplugged and untouched. [Erase the other empty drive](#erase-a-drive-and-encrypt-it), name it `Second Copy` and use the **Copy** password.
2. Connect and unlock `Second Copy`. Restore everything:

   ```sh
   boxbackup restore
   ```

   - Type the passwords from the **second** copy of your sheets.
   - Press Return for the newest backup and Return again for everything.
   - Type `Second Copy` as the drive to restore to.

3. Wait for `RESTORE COMPLETE`. The last line shows the new folder, for example `/Volumes/Second Copy/Restored-ab12cd34`.
4. Eject `Second Copy`, connect it again and unlock it. Also connect the drive you back up. Then compare every file on separate physical drives:

   ```sh
   boxbackup compare --offline
   ```

   - For the originals, type the name of the drive you back up.
   - For the copy, type `Second Copy/` and the folder's name, for example `Second Copy/Restored-ab12cd34`.

5. Wait for `SAME`. Review the exclusions shown. If the physical backing cannot be identified, stop and keep all copies. Never substitute an ordinary folder comparison for this check. If it says `DIFFERENT`, see [The copy is different](RECOVERY.md#the-copy-is-different). Then open some files of every kind in the new folder, and a photo library if you have one.
6. If your own drive was already encrypted before you started, give it the new password now. In Disk Utility, click its name and choose **File > Change Password**. Enter the old password, then **Drive** from Sheet 1, exactly as written. Eject the drive, connect it again and unlock it from paper. If that fails, your files are safe on `Second Copy` and at Hetzner.
7. Wait until the next day. In Hetzner Console under **Snapshots**, check that an automatic snapshot exists. Then rehearse the worst case, in which someone deleted the backup. This is only practice, so leave automatic snapshots on.

   ```sh
   boxbackup rescue
   ```

   - Type the main username, such as `u123456`, and press Return for the directory.
   - Type **Main**, Crypt, Salt and Restic from paper.
   - Choose the newest Hetzner snapshot, then the newest backup.
   - For the path, enter one small folder, for example `/Trips`.
   - Restore to `Second Copy` and wait for `RESTORE COMPLETE`.

8. In Finder, copy the `backup-main` folder from Downloads to `Second Copy`, including its `offline` folder, so that you can install boxbackup even without GitHub. A Mac that has never had Apple's command line tools still needs the internet once to get them. Then eject and unplug `Second Copy`. It is now your offline copy. Keep it in another building if you can.
9. Put each sheet in its own envelope and hide or lock them away:
   - Keep the two copies of each sheet in two different buildings.
   - Keep Sheet 1 and Sheet 2 apart.
   - **Never keep Sheet 1 with a drive.** It unlocks the drives, so whoever finds both can read your files.
   - Add a printout of [RECOVERY.md](RECOVERY.md) to each copy of Sheet 2.
10. If you moved your files to a new drive in step 4, the old drive still holds them. Unless it was encrypted, anyone who finds it can read them. Lock it away as an extra copy. Erasing it later doesn't reliably remove every trace, so never sell it or give it away.

You are done.

## Step 9. Keep it working

| When | Do this |
| --- | --- |
| After important changes, and at least once a week | Connect the drive, quit apps that use it and run `boxbackup backup`. Enter the last inventory value you saved. Copy the `Backup` line into your record and [save your inventory](#save-your-inventory). |
| Every month | [Update the tools](#update-the-tools). In Hetzner Console, check that new automatic snapshots appear and that less than 75% of the space is used. After a `BACKUP COMPLETE`, create a manual snapshot. Keep at least the three newest manual ones. |
| Every three months | [Renew the offline copy](#renew-the-offline-copy). |

Weekly matters. boxbackup warns you if a backup has disappeared, but only when you run it. Automatic snapshots are kept for 10 to 40 days, depending on your plan. You need to notice a deletion before they are replaced.

Back up from one Mac at a time. If a backup has disappeared or anything looks wrong, delete nothing, neither snapshots nor copies, and go to [RECOVERY.md](RECOVERY.md).

### Renew the offline copy

The old copy stays until the new one has proven itself. Never delete it first, even if space is short.

1. Run `boxbackup backup` and wait for `BACKUP COMPLETE`.
2. Run `boxbackup check` with the newest independent inventory value and wait for `FULL CHECK COMPLETE`. `CHECK FINISHED IN SEVERAL RUNS` is not enough here, because parts read earlier may have changed since.
3. Connect and unlock `Second Copy`. If it has too little space for another full copy, stop. Use a larger empty drive, or an additional one, [erased and encrypted](#erase-a-drive-and-encrypt-it) with the **Copy** password.
4. Restore everything and compare it, as in points 2 to 5 of [step 8](#step-8-prove-that-you-can-restore). You need `RESTORE COMPLETE` and then `SAME`.
5. Open several files of every kind in the new folder, old ones and new ones. `SAME` means that the copy matches your drive. It can't tell whether the files on your drive are still good.
6. Keep another verified generation unplugged on a separate physical drive. Only now delete the oldest `Restored-…` folder, and only if you need the space.
7. Eject and unplug the drive.

### Update the tools

Before a macOS upgrade, read the note at the start of [step 4](#step-4-encrypt-your-drives). Then update restic and rclone. Run these one at a time. Both programs verify the publisher's signature before they replace themselves.

```sh
sudo /Library/BoxBackup/tools/restic self-update
```

```sh
sudo /Library/BoxBackup/tools/rclone selfupdate
```

```sh
boxbackup list
```

Keep your last working kit and its fingerprint. Do not accept an older or unverified release. To update boxbackup itself, repeat [step 2](#step-2-install-boxbackup) with a new download. That also puts back the restic and rclone versions listed in the installer, so run the commands above afterwards. Your records and your backup stay as they are. Don't run `boxbackup start` again.

### What is not backed up

- Top-level folders that macOS manages: `.Spotlight-V100`, `.Trashes`, `.fseventsd`, `.TemporaryItems` and `.DocumentRevisions-V100`.
- Creation dates, the Finder's Locked setting and access control lists. File contents, folders, modification dates and Finder tags are kept.
- Files on other drives, and files that exist only in iCloud or another cloud service.
