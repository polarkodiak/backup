# Encrypted backup of an external Mac drive

This guide sets up a backup of one external drive in a Hetzner Storage Box. It is for Macs with Apple silicon (M1 or later) and macOS 26 or later.

**Already set up?** Never run the setup again for an existing backup. To continue it on another Mac, see [Use a new Mac](RECOVERY.md#use-a-new-mac). To get a newer boxbackup, see [Update the tools](#update-the-tools).

**Lost a file, a drive or your Mac? Go straight to [RECOVERY.md](RECOVERY.md).**

Do the steps in order and finish each one before starting the next. If you see something different from what a step says, stop and look in [When something goes wrong](RECOVERY.md#when-something-goes-wrong).

## How your files are protected

- **Encrypted twice on your Mac.** restic encrypts your files with AES-256. rclone then encrypts the result again with XSalsa20-Poly1305 and a different 256-bit key. Hetzner receives only unreadable data with unreadable names.
- **Passwords stronger than 256 bits.** boxbackup makes each password from 270 random bits. It refuses any password that it didn't make.
- **Passwords never saved by boxbackup.** It asks for them each time and passes them on in memory only.
- **The server is checked first.** If it can't prove it is Hetzner, no password is sent.
- **Old backups stay.** boxbackup can't delete or replace backup data. If someone with your storage password does, Hetzner's own read-only snapshots can bring it back.

[SECURITY.md](SECURITY.md) explains the design, its limits and what was tested.

## What you need

- Your Mac and the external drive with your files.
- An empty external drive, larger than the space your files use. It becomes your offline copy, `Second Copy`. Everything on it will be erased.
- One more empty external drive, only if yours is not APFS (Encrypted) yet. Look in Disk Utility, as in [step 4](#step-4-encrypt-your-drives). Your files move to it, and your old drive stays untouched.
- A small USB stick for a copy of your backup records. It will be erased.
- Paper, a pen and four envelopes.
- A phone with an authenticator app.
- Time. At an upload speed of 100 Mbit/s, 1 TB takes about a day. You can interrupt it and continue later.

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

3. If Downloads already holds a folder or ZIP named `backup-main` or `boxbackup-main`, move it to the Trash. Then open [this repository's main page](https://github.com/polarkodiak/backup) in your browser. Click **Code**, then **Download ZIP**. In Downloads, double-click the ZIP if there is no folder named `backup-main` yet.

4. Go to that folder. If macOS asks whether Terminal may access Downloads, click **Allow**.

   ```sh
   cd ~/Downloads/backup-main
   ```

5. Check the installer. The answer must be exactly `install.sh: OK`. If it isn't, stop, delete the folder and the ZIP, and download again.

   ```sh
   echo "300b0856c2768eea01e0784525d13230c969960e92ddc3b96c891a8f79b0cb98  install.sh" | shasum -a 256 -c
   ```

6. Install. Type your Mac login password when asked. Nothing appears as you type.

   ```sh
   sh install.sh --save-downloads
   ```

   Wait for `INSTALLED`. The installer downloads restic and rclone from their publishers and compares each one with a known SHA-256 before using it. It keeps both downloads in a new folder named `offline`, so that you can install again without the internet.

7. Close the Terminal window and open a new one. This must show a list of commands:

   ```sh
   boxbackup --help
   ```

## Step 3. Make the passwords

Do this alone, with no screen sharing, and not in view of a camera.

1. Take four sheets of paper. Label two of them **Sheet 1** and two of them **Sheet 2**.
2. Run this. It shows six passwords once.

   ```sh
   boxbackup passwords
   ```

3. Copy each password by hand onto both copies of its sheet:

   | Sheet | Password | What it does |
   | --- | --- | --- |
   | 1 | Crypt | Opens the outer encryption, together with Salt |
   | 1 | Salt | Opens the outer encryption, together with Crypt |
   | 1 | Restic | Opens the inner encryption |
   | 2 | Main | Logs in to the whole Storage Box |
   | 2 | Access | Logs in to this backup only |
   | 2 | Drive | Unlocks your external drives |

   The letters i, l, o and u are never used after the first hyphen. So `0` is always zero and `1` is always one.

4. If you want to paste passwords for everyday backups, also save them in your password manager now. A password manager that syncs is only as strong as its own master password. To stay at 256 bits throughout, use only the paper.
5. Compare every sheet with the screen once more. Then press Return to erase the screen.
6. Add the FileVault recovery key from step 1 to both copies of Sheet 2.

**If you lose both copies of Sheet 1, nobody can open your backup.** Not you, not Hetzner.

## Step 4. Encrypt your drives

**Before you upgrade to macOS 28:** it can't open encrypted drives in the older Mac OS Extended format. It opens that format only when it isn't encrypted ([Apple](https://support.apple.com/en-us/125615)). If yours is encrypted and Mac OS Extended, do this step first.

Open **Disk Utility** and choose **View > Show All Devices**. In the sidebar, click the indented line with the name of the drive that holds your files. Read the format under its name.

### If it says APFS (Encrypted)

1. [Erase the second drive](#erase-a-drive-and-encrypt-it) and name it `Second Copy`.
2. Keep the current password of your own drive for now. You change it in step 8, once other copies of your files exist.

### If it says anything else

Your files are not encrypted, or are in a format boxbackup doesn't accept. Don't erase or convert this drive. Move to a new one:

1. [Erase the second drive](#erase-a-drive-and-encrypt-it). Give it a simple name, such as `Family Photos`. It becomes your main drive.
2. Connect both drives. In Finder, open the old one, show hidden files with **Shift-Command-period**, and press **Command-A**, then **Command-C**. Open the new one and press **Command-V**. Wait until copying finishes.
3. Compare every file on both drives. Replace `OLD` and `NEW` with the names in Finder, and keep the quotation marks. This can take hours.

   ```sh
   diff -rq -x .DS_Store -x .Spotlight-V100 -x .fseventsd -x .Trashes -x .TemporaryItems -x .DocumentRevisions-V100 "/Volumes/OLD" "/Volumes/NEW"
   ```

   If it prints nothing and `%` returns, the contents of all files match. To make sure, run `echo $?` right after it. The answer must be `0`. A line starting with `Only in /Volumes/OLD` names something that wasn't copied. Copy it and compare again. To see names that start with a dot in Finder, press **Shift-Command-period**.

4. Unplug the old drive and keep it untouched until step 8.

### Erase a drive and encrypt it

1. **Unplug every other external drive.** This stops you from erasing the wrong one.
2. In Disk Utility choose **View > Show All Devices**. Under **External**, click the top line of the drive, which usually shows its maker. Check that the capacity is right. **Everything on it will be deleted.**
3. Click **Erase**. Enter a name without any of the characters `/ \ * ? [ ]`.
4. For **Scheme** choose **GUID Partition Map**. For **Format** choose **APFS (Encrypted)**. If the original is case-sensitive, choose **APFS (Case-sensitive, Encrypted)** to preserve distinct names.
5. Enter the **Drive** password from Sheet 2 twice, exactly as written, and click **Choose**. Leave the hint empty.
6. Click **Erase**, then **Done**.
7. Eject the drive, unplug it and connect it again. Unlock it by typing the Drive password from paper. Leave **Remember this password in my keychain** off. If the password is refused, compare both copies of Sheet 2, correct the wrong one and erase the drive again.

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

   Nothing appears while you type a password. Capitals, spaces and hyphens don't matter here. Typing from paper proves that your handwriting works: two extra characters in each password reveal mistakes.

   If a password is refused, compare both copies of the sheet and correct the wrong one. If neither works, press **Control-C** and run `boxbackup passwords` again. Copy only the password you need from the new set and cross out the old one. For Access, also set the new one at Hetzner with **Reset Password** for the sub-account. Then run `boxbackup start` again. This is safe now, because nothing is backed up yet.

4. Wait for `SETUP COMPLETE`. boxbackup has now encrypted a test file, uploaded it, downloaded it, decrypted it and compared it. It has also confirmed both encryption layers on every file at Hetzner. Your own files are not backed up yet. Do [Save your inventory](#save-your-inventory) now.

### Save your inventory

The inventory is this Mac's list of your backups. A saved copy lets you prove later that nobody removed or changed one, even if this Mac is lost. It holds no passwords, but it names your Storage Box and your drive, so don't publish it.

Do this whenever boxbackup shows a line starting with `Inventory SHA-256`:

1. Save the last value shown, 64 characters, in your password manager or in your paper record. Replace the previous one.
2. In Finder press **Shift-Command-G**, enter `~/.boxbackup` and press Return. Copy `state.json` to your USB stick, into a new folder named after the date. Eject the stick and keep it unplugged. The first time, [erase and encrypt it](#erase-a-drive-and-encrypt-it) and name it `Records`.

To use the copy, see [Verified recovery](RECOVERY.md#verified-recovery).

## Step 7. Make the first backup

1. Quit every app that uses the drive, such as Photos. Connect the Mac to power and keep the lid open.
2. Start the backup. At `Inventory SHA-256 from separate record`, enter the value you saved after setup. This proves that nothing changed this Mac's records since then. If macOS asks whether Terminal may access files on a removable volume, click **Allow**.

   ```sh
   boxbackup backup --verify-inventory
   ```

3. Wait for `BACKUP COMPLETE`. Copy the line below it, starting with `Backup 1`, into a paper record. [Save your inventory](#save-your-inventory). If the backup is interrupted, run the same command again. It continues where it stopped. If it then refuses your saved value, see [Inventory does not match](RECOVERY.md#inventory-does-not-match).
4. Download and check everything that is now stored:

   ```sh
   boxbackup check
   ```

5. Wait for `FULL CHECK COMPLETE`, then save your inventory again. If the check is interrupted, run it again. It keeps finished parts.
6. In Hetzner Console, open **Snapshots** and create a manual snapshot. Hetzner never deletes manual snapshots by itself.

## Step 8. Prove that you can restore

A backup counts only once you have restored it.

1. Get `Second Copy` ready:
   - **If your drive was already APFS (Encrypted)**, you made `Second Copy` in step 4.
   - **If you moved your files to a new drive in step 4**, keep the old drive unplugged and untouched. [Erase the other empty drive](#erase-a-drive-and-encrypt-it) and name it `Second Copy`.
2. Connect the drive you back up and `Second Copy`, and unlock both. Restore everything:

   ```sh
   boxbackup restore
   ```

   - Type the passwords from the **second** copy of your sheets.
   - Press Return for the newest backup and Return again for everything.
   - Type `Second Copy` as the drive to restore to.

3. Wait for `RESTORE COMPLETE`. The last line shows the new folder, for example `/Volumes/Second Copy/Restored-ab12cd34`.
4. Compare it with your drive. Replace `NAME` with your drive's name and `Restored-ab12cd34` with your folder's name.

   ```sh
   diff -rq -x .DS_Store -x .Spotlight-V100 -x .fseventsd -x .Trashes -x .TemporaryItems -x .DocumentRevisions-V100 "/Volumes/NAME" "/Volumes/Second Copy/Restored-ab12cd34"
   ```

   If it prints nothing and `echo $?` right after it answers `0`, every file is identical. A line ending in `No such file or directory` is only a link to something that no longer exists. Open a few files, and a photo library if you have one, to see for yourself.

5. If your own drive was already encrypted before you started, give it the new password now. In Disk Utility, click its name and choose **File > Change Password**. Enter the old password, then **Drive** from Sheet 2, exactly as written. Eject the drive, connect it again and unlock it from paper. If that fails, your files are safe on `Second Copy` and at Hetzner.
6. Wait until the next day. In Hetzner Console under **Snapshots**, check that an automatic snapshot exists. Then rehearse the worst case, in which someone deleted the backup:

   ```sh
   boxbackup rescue
   ```

   - Type the main username, such as `u123456`, and press Return for the directory.
   - Type **Main**, Crypt, Salt and Restic from paper.
   - Choose the newest Hetzner snapshot, then the newest backup.
   - For the path, enter one small folder, for example `/Trips`.
   - Restore to `Second Copy` and wait for `RESTORE COMPLETE`.

7. In Finder, copy the `backup-main` folder from Downloads to `Second Copy`, including its `offline` folder, so that you can install boxbackup even without GitHub. Then eject and unplug `Second Copy`. It is now your offline copy. Keep it in another building if you can.
8. Put each sheet in its own envelope. Keep Sheet 1 and Sheet 2 apart, and keep the two copies of each sheet in two different buildings. Add a printout of [RECOVERY.md](RECOVERY.md) to each copy of Sheet 2.

You are done.

## Step 9. Keep it working

| When | Do this |
| --- | --- |
| After important changes, and at least once a week | Connect the drive, quit apps that use it and run `boxbackup backup --verify-inventory`. Enter the last inventory value you saved. Copy the `Backup` line into your record and [save your inventory](#save-your-inventory). |
| Every month | [Update the tools](#update-the-tools). In Hetzner Console, check that new automatic snapshots appear and that less than 75% of the space is used. Create a manual snapshot. When it is listed, delete the previous manual one. |
| Every three months | Run `boxbackup check` and save your inventory. Restore everything to `Second Copy` and compare, as in step 8. If there isn't enough space for a second folder, delete the older `Restored-…` folder first, but only after `FULL CHECK COMPLETE`. |

Weekly matters. boxbackup warns you if a backup has disappeared, but only when you run it. Automatic snapshots are kept for 10 to 40 days, depending on your plan. You need to notice a deletion before they are replaced.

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

To update boxbackup itself, repeat [step 2](#step-2-install-boxbackup) with a new download, then run the commands above. Your records and your backup stay as they are. Don't run `boxbackup start` again.

### What is not backed up

- Top-level folders that macOS manages: `.Spotlight-V100`, `.Trashes`, `.fseventsd`, `.TemporaryItems` and `.DocumentRevisions-V100`.
- Creation dates, the Finder's Locked setting and access control lists. File contents, folders, modification dates and Finder tags are kept.
- Files on other drives, and files that exist only in iCloud or another cloud service.
