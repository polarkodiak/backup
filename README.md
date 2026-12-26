# Encrypted backup of an external Mac drive

**This edition works offline. It makes no Hetzner connection.** Hetzner publishes no post-quantum SSH host key for Storage Box that we can verify. This program has no SSH fallback. If you already have a Storage Box backup, keep its working kit, credentials and records. [Read this before changing anything](RECOVERY.md#existing-storage-box-backups).

You will back up one external drive to a separate disk named `Vault`. Restic encrypts the files on your Mac. Rclone encrypts the result again, including the stored names. You will restore a separate, readable copy for emergencies. Keep that disk disconnected in another secure location. A lost Vault alone should never cost you your files.

The [security policy](SECURITY.md) assumes a trusted, malware-free Mac, trusted software and physical drives you control. Nobody needs an account, SSH key or provider password. A disconnected local backup does **not** give you automatic offsite protection.

## What you need

- An Apple silicon Mac with macOS 26 or later, an administrator account, FileVault, Apple command line tools and trusted OpenSSL 3.5 or later.
- The external drive holding your files, called the **source** below. If it isn't already encrypted APFS, also get a blank replacement.
- Two more blank **physical disks**. Allow room for growth on `Vault` and at least the size of your files on `Second Copy`. A second partition on the same device cannot survive its failure.
- Two separate blank USB drives for duplicate inventories, the complete Mac kit and a printed recovery guide. Use one stick at a time. Have enough ports to connect the source, Vault and one other drive together.
- Paper, a pen, and an independent, current SHA-512 fingerprint for `verify.sh`. A hash copied from the download itself cannot establish who supplied it.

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

3. Check that the trusted OpenSSL program is available.

   ```sh
   /opt/homebrew/opt/openssl@3/bin/openssl version
   ```

   You need OpenSSL 3.5 or later with ML-DSA and SLH-DSA support. If missing, have it provisioned through your trusted software source before proceeding. On a Mac where you already trust and use Homebrew, the package is `openssl@3`. Apple's built-in LibreSSL won't work. This prerequisite and Apple's tools are outside the kit.

4. Use the complete Mac ZIP, including its `offline` folder. The GitHub source archive alone lacks the two programs. Compare the ZIP's SHA-512 with the independent delivery record **before opening it**. To do this type `/usr/bin/shasum -a 512 ` with a trailing space, drag the ZIP into Terminal, then press Return. Stop on any difference. Unzip it inside Downloads. Preserve older folders separately. Disconnect networking for all remaining steps.

5. In a fresh Terminal window, run each command separately. Stop on any error. The first command must put you inside the new folder.

   ```sh
   cd "$HOME/Downloads/backup-main"
   ```

   ```sh
   /usr/bin/shasum -a 512 verify.sh
   ```

   Compare **all 128 characters** to the current value supplied separately by the person who gave you this kit. If you cannot authenticate that value, stop. Keep the value on paper for a future restore. Only after a match, run this command.

   ```sh
   /bin/sh ./verify.sh
   ```

   Require `VERIFIED`. This checks both public keys, both signatures and the signed guides and programs. No `allowed_signers` file is needed. Check the installer again.

   ```sh
   echo "3a0deea10ba23d23e27e913ae496f765cedd551e3cc8fd1a4478e8b2028e706c  install.sh" | shasum -a 256 -c
   ```

6. Only after `install.sh: OK`, install from the signed kit. Type your Mac login password if asked. No characters appear while you type.

   ```sh
   /bin/sh ./install.sh
   ```

   Wait for `INSTALLED`. Close Terminal, open a new window and confirm this prints `/Library/BoxBackup/boxbackup`. If it shows another path, stop.

   ```sh
   command -v boxbackup
   ```

## Step 3. Make the passwords

Do this alone, with no screen sharing, and not in view of a camera.

1. Take four sheets of paper. Label two of them **Sheet 1: opens my files** and two of them **Sheet 2: opens the encrypted repository**.
2. Run this. It shows seven passwords once.

   ```sh
   boxbackup passwords
   ```

3. Copy each password by hand onto both copies of its sheet:

   | Sheet | Password | What it does |
   | --- | --- | --- |
   | 2 | Crypt | Opens the outer encryption, together with Salt |
   | 2 | Salt | Opens the outer encryption, together with Crypt |
   | 2 | Restic | Opens the inner encryption |
   | 1 | Drive | Unlocks the drive you back up |
   | 1 | Copy | Unlocks `Second Copy`, your offline copy |
   | 1 | Vault | Unlocks the Vault disk |
   | 1 | Records | Unlocks the inventory sticks |

   Write the full label, digits and hyphens. Keep the two sheets apart. Never photograph, email or sync passwords. If the display is cut off, enlarge Terminal and generate a completely fresh set **before** using any password.

4. Compare every character on both copies against the screen. Press Return to close it. Record your FileVault recovery key separately. Store two complete sets in separate safe locations away from the drives.

**Losing either sheet can prevent recovery.** A fresh password set cannot open an old backup. The program cannot catch every typing mistake.

## Step 4. Encrypt your drives

**Before you upgrade to macOS 28:** it can't open encrypted drives in the older Mac OS Extended format. It opens that format only when it isn't encrypted ([Apple](https://support.apple.com/en-us/125615)). If yours is encrypted and Mac OS Extended, do this step first.

Open **Disk Utility** and choose **View > Show All Devices**. In the sidebar, click the indented line with the name of the drive that holds your files. Read the format under its name.

### If it says APFS (Encrypted) or APFS (Case-sensitive, Encrypted)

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
4. Click **Erase**. Use the name in the instructions. Avoid slashes, asterisks, question marks and brackets.
5. For **Scheme** choose **GUID Partition Map**. For **Format** choose **APFS (Case-sensitive, Encrypted)** for Vault and Second Copy. For Records choose **APFS (Encrypted)**. For a replacement source match the original case sensitivity and use encrypted APFS.
6. Enter the matching Sheet 1 password twice, including the label and hyphens. Leave the hint empty.
7. Click **Erase**, then **Done**. Eject and reconnect. Unlock it by typing from the other copy of Sheet 1. Leave **Remember this password in my keychain** off. If unlocking fails, stop and recheck both sheets.

## Step 5. Prepare Vault and Records

Use the [erase instructions](#erase-a-drive-and-encrypt-it) only on the new blank drives, one at a time. Name the backup drive exactly `Vault` and the two inventory sticks `Records`. Use the corresponding passwords. Keep the sticks unplugged for now. Don't place other files on Vault.

## Step 6. Connect and test

1. Connect and unlock the source and Vault. Keep only one drive named Vault connected. If Terminal asks for access to removable volumes, allow it. Keep the Mac connected to power.
2. Run this once for a new backup.

   ```sh
   boxbackup start
   ```

3. Type the source name exactly as Finder shows it. Check the displayed source, then type `NEW`. Type **Crypt**, **Salt** and **Restic** from Sheet 2 when prompted. Never type passwords directly at the shell prompt.
4. Wait for `Both encryption layers confirmed` and `SETUP COMPLETE`. This only tested a random file. Your source is still waiting to be backed up.

### Save your inventory

An inventory lists the repository, snapshots and completion records. Its SHA-256 lets you check an exact copy against a value saved elsewhere. This helps detect missing or extra backups, even after losing the Mac. It does not check file contents. The inventory contains private metadata.

Whenever you see `Inventory SHA-256`, keep Vault and the source connected.

1. Copy all 64 characters, the date and time to an independent paper record. Keep older values and clearly mark the newest. Update the second record too.
2. Connect and unlock one Records stick. Run this command.

   ```sh
   boxbackup records
   ```

3. Enter the hash from paper. Type `Records` for the drive. Wait for `INVENTORY SAVED` and write down the file name.
4. Eject and reconnect the stick. Type `/usr/bin/shasum -a 256 ` with a trailing space, drag the new inventory file into Terminal and press Return. The first 64 characters must match your independent record. Copy the full verified ZIP onto the stick too. Eject it and repeat with the other stick. Keep them separately.

## Step 7. Make the first backup

1. Quit every app that uses the drive, such as Photos. A file that changes during the backup may be saved half old and half new. Connect the Mac to power and keep the lid open.
2. Start the backup. At `The last Inventory SHA-256 you saved`, enter the value from step 6. If macOS asks whether Terminal may access files on a removable volume, click **Allow**.

   ```sh
   boxbackup backup
   ```

3. Wait for `BACKUP COMPLETE`. Copy the line below it, starting with `Backup 1`, into your paper record. Then [save your inventory](#save-your-inventory). If the backup is interrupted, run the same command again. Review any unrecorded additions before accepting them.
4. Check history and read the repository data. Enter your **latest independently saved** inventory value from the previous step. Do not use an older one.

   ```sh
   boxbackup check
   ```

5. Wait for `FULL CHECK COMPLETE`. If the check is interrupted, you can read only the missing parts with the command below. It ends with `CHECK FINISHED IN SEVERAL RUNS`, which describes earlier reads. Run `boxbackup check` again for a fresh full pass before continuing.

   ```sh
   boxbackup check --continue
   ```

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
6. With the source still safe, try [verified recovery](RECOVERY.md#verified-recovery) using the second Records stick. Restore one small folder and open it. Confirm the kit still verifies from the other stick.
7. If you kept an older source password in step 4, change it only after these checks. In Disk Utility select the unlocked source and choose **File > Change Password**. Use **Drive** from Sheet 1. Eject and test unlocking from paper. Keep any old copy secure.
8. Eject the disks. Store Second Copy offline away from Vault and the Mac. Never leave either password sheet with a drive.

## Step 9. Keep it working

- After important changes and at least weekly, connect the source and Vault, quit apps using them and repeat [step 7](#step-7-make-the-first-backup). Keep every new inventory and its independent hash.
- Check free space in Finder monthly. Leave room for old versions. If space is short, [start a new backup](RECOVERY.md#start-a-new-backup) on another disk. Never delete individual repository files.
- At least quarterly, repeat [step 8](#step-8-prove-that-you-can-restore) into a new folder on a spare encrypted disk. Keep the older verified copy disconnected until the replacement has passed. Rotate copies between secure locations.

### Update the tools

Never use the programs' built-in updaters. Install only a newer, reviewed kit with a newly authenticated verifier hash, following step 2. Preserve the previous kit. Test recovery before relying on an update. Do not repeat setup or regenerate passwords to update.

### What is not backed up

- Top-level folders that macOS manages: `.Spotlight-V100`, `.Trashes`, `.fseventsd`, `.TemporaryItems` and `.DocumentRevisions-V100`.
- Creation dates, the Finder's Locked setting and access control lists. File contents, folders, modification dates and Finder tags are kept.
- Files on other drives, and files that exist only in iCloud or another cloud service.
