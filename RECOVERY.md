# Get your files back

Keep a printout with the [guide](README.md). Preserve every disk and every record until you have opened and compared recovered files. Disconnect the source before recovering after an accident. Use a trusted Mac and an empty encrypted physical disk for the restore. Unlock Vault with Sheet 1. Use Crypt, Salt and Restic from Sheet 2. Keep networking off.

**Start with [verified recovery](#verified-recovery)** if you have an inventory and independently kept hash. For a broken Mac see [Use a new Mac](#use-a-new-mac). For a broken Vault see [Damaged backup](#damaged-backup).

## Existing Storage Box backups

This release cannot access a Storage Box. It refuses existing network records. Do not install over a working network setup, discard your old kit, start over in the same account, or enter legacy passwords here. Keep the old trusted Mac and its records offline. The [previous source](https://github.com/polarkodiak/backup/tree/9f8fe2cce8d9fe1573790aa2f7ce1d289a3cc372) documents that incompatible format and classical transport. If only the provider has a copy, recovery requires a separate plan. No live provider path meets this policy today.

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
   - **Backup number:** one from before the problem. Press Return for the newest. If the newest one isn't marked `complete`, see [Incomplete backups](#incomplete-backups).
   - **Path:** exactly as `boxbackup find` shows it, for example `/Trips/Day One.jpg`. For a whole folder, `/Trips`. Press Return for everything.
   - **Drive to restore to:** its name as in Finder, or `THIS MAC` for the Mac's own disk.
4. Wait for `RESTORE COMPLETE`. The last line shows the folder with your files. Open them before you delete anything else.

An ordinary restore can proceed with missing or unexpected history. If you see a warning, preserve the result separately and verify against independent records before trusting it. A fresh restore folder avoids replacing existing files.

## Replace the drive

Restore onto a new physical drive prepared as [case-sensitive encrypted APFS](README.md#erase-a-drive-and-encrypt-it). Use verified recovery. Compare the result with your separate copy and check important files in their apps. Keep the old disk untouched. To continue the same backup, the replacement must have the original volume name and folder layout. Move the recovered contents out of the restore subfolder into the root of the **empty replacement only**. Check hidden files too. Verify the correct drive before typing `REPLACED` at the next backup.

## Use a new Mac

1. Keep the failed Mac and its disks. On another trusted Mac, follow [steps 1 and 2](README.md#step-1-secure-the-mac) with the saved kit and independent fingerprints. Keep the same passwords.
2. Use [verified recovery](#verified-recovery) and select a complete backup. For a test restore, skip adoption.
3. Without an inventory you can still [restore files](#restore-files). Compare with your last paper record and another copy. Missing backups may go undetected.
4. If the inventory is permanently lost and you can independently confirm the history and the original drive name, run the command below to establish new records. Accept `MATCHES` only after checking. Save the new inventory, run a full check and repeat your restore drill. This cannot prove that earlier history was complete.

   ```sh
   boxbackup reconnect
   ```

## Verified recovery

This restores files and proves that the list of backups on Vault is exactly the one you saved. You need a file from the `Records` stick, such as `Inventory-2026-12-25-1530-3abcde-ab12cd34.json`, and the `Inventory SHA-256` value that belongs to it. The last part of the file's name is the start of its value.

1. Connect `Records` and an encrypted drive to restore to. Unlock both.
2. In Finder, select the newest inventory file on `Records` and press **Option-Command-C**. Then run:

   ```sh
   boxbackup recover
   ```

3. At `Path of your saved inventory file`, press **Command-V** and Return. Then enter the saved value.
4. Type the passwords. boxbackup compares the list of backups. After `Every backup in the inventory is there, and no others`, the rest is the same as in [Restore files](#restore-files).
5. If this Mac has no records yet, open the restored files, then answer the last question. Type `ADOPT` to continue the backup on this Mac, or press Return to change nothing.

If the history differs, stop. Try a more recent inventory with its own independent value or see [Backups are missing](#backups-are-missing). The inventory authenticates a list of backups. Run a full check before relying on the entire repository.

## When something goes wrong

- **Operation not permitted**. Allow Terminal access to removable volumes under System Settings, Privacy & Security, Files & Folders. Quit and reopen Terminal. Avoid granting broader access.
- **Wrong Vault drive**. Stop. Check the physical disk and the exact volume name. Disconnect other disks with that name. A matching name alone is insufficient.
- **Wrong passwords**. Use the original sheets. If the Restic password fails or no backup is found, check all three entries. Do not reinitialize Vault.
- **Interrupted**. Reconnect the original disks. Repeat the interrupted step. For a backup, keep the hash from just before that run. For a full check, use the current one.
- **Credentials exposed**. Disconnect the disks, protect old copies and assume that anyone who obtained both the secrets and ciphertext could read them. Make a new backup with independent secrets. Changing the disk password cannot revoke an existing copy.

### Backups are missing

Do not write more data to Vault. Compare `boxbackup list` against several saved inventories. Recover what you can to a separate disk and check the missing files on Second Copy. A disconnected second copy is the safeguard against deletion. Preserve all evidence.

### Unknown backups

An interrupted backup can leave extra snapshots. Use `boxbackup list` to compare times and identifiers. Accept `MINE` only for a known run you can account for. Overlapping use from multiple Macs is unsafe. Stop on any unexplained change.

### Older inventories

Older records without pinned completion IDs cannot prove which snapshots were complete. Keep the originals. Reject any unexplained change. Legacy SSH inventories cannot be upgraded by this version.

### Inventory does not match

The value you entered doesn't belong to the records it was compared with. Nothing was changed.

1. Compare it with the last value you saved. Setup and every backup make a new one. For `boxbackup recover`, use the value whose first eight characters are in the file's name.
2. Only when retrying an interrupted `boxbackup backup` may you enter the previous value. A verification check always needs the current one. boxbackup accepts it, lists the last backup and asks whether it is yours. Type `MINE` only if it is in your paper record, or if that backup was interrupted.
3. If neither works, something else may have changed the records on this Mac. The backup itself is not affected. Set the records aside:

   ```sh
   mv ~/.boxbackup ~/boxbackup-old-$(date +%Y-%m-%d-%H%M%S)
   ```

   Then follow [Verified recovery](#verified-recovery) with your newest saved inventory, and type `ADOPT`. Restoring one small folder is enough.
4. If you find no explanation, suspect malware on this Mac. Go to [Backups are missing](#backups-are-missing).

### Incomplete backups

`boxbackup list` marks every backup:

- **`complete`:** every file could be read, the backup was stored, and a check with a sample of the data passed.
- **`INCOMPLETE, 3 unread`:** 3 files or folders could not be read. Everything else was saved.
- **`NOT CONFIRMED`:** nobody knows. Usually the operation was interrupted near the end. Its data may be fine, but don't rely on it.

To restore, choose the newest `complete` backup from before the problem. If you need something newer, restore the other one as well, by typing its number. boxbackup then says `RESTORED, BUT FILES MAY BE MISSING`. Look for the missing files in an older backup with `boxbackup find`.

To get a complete backup, see [Files could not be read](#files-could-not-be-read) and run `boxbackup backup` again.

### Files could not be read

The backup was saved, but without the files listed. The full list is in `~/.boxbackup/unread.txt`.

1. Quit apps that use the drive. Try to open one of the listed files in Finder.
2. If the message was `Operation not permitted` or `permission denied`, check the **Operation not permitted** row [above](#when-something-goes-wrong).
3. If the message was `input/output error`, the drive may be failing. Stop using it. [Replace the drive](#replace-the-drive), and get the listed files from an older backup with `boxbackup find`.
4. Run `boxbackup backup` again until it says `BACKUP COMPLETE`.

### The copy is different

`boxbackup compare` found differences. Nothing was changed. Each line shows what differs and where.

| It says | Meaning |
| --- | --- |
| `missing in the copy` | The copy lacks this file or folder. If you added it after the backup, that is expected. Otherwise the copy is not good. |
| `only in the copy` | You deleted, moved or renamed it after the backup, or it was added to the copy. |
| `different contents` | You changed the file after the backup, or one of the two is damaged. Open both. |
| `same contents, different modification date` or `different tags or attributes` | The file itself is identical. Apps and Finder can change these details when you open a file. |
| `a link to a different place` or `a different kind of item` | Look at both in Finder. |
| `can't be read` | See [Files could not be read](#files-could-not-be-read). |

If you can't explain every line, don't rely on this copy and don't delete an older one. Quit apps that use the drive, run `boxbackup backup`, restore again and compare again. For a drive you copied in Finder, copy the missing items again and compare again.

It ignores regular `.DS_Store` files, the documented system folders at a true volume root, permissions, creation dates and volatile attributes. File modification times may differ by up to two seconds. A missing file beginning with `._` on a non-Apple volume requires review. It could hold Finder metadata or user data. Preserve the original and retain a separate copy of the raw companion files. Resolve any missing data before relying on a migrated drive. Ordinary folder comparison checks contents only. Use `boxbackup compare --offline` for retirement decisions.

### Damaged backup

Disconnect a disk that appears to be failing. Keep all copies. Prefer Second Copy or a healthy source. If the hardware is sound, use a full check. A successful scan today cannot exclude previous loss.

```sh
boxbackup check
```

When inventory history prevents a full check, a data scan can help diagnose remaining material. It does not prove completeness or freshness.

```sh
boxbackup check --data-only
```

Restore readable files onto another disk. A failed or interrupted restore may leave partial results. Verify them individually. Never repair or prune the only copy. [Start a new backup](#start-a-new-backup) when the source is known good.

### Unusual changes

Much more changed since the last backup than usual. If you added, moved or edited many files, all is well.

If you didn't, ransomware may have changed them, or files may have disappeared from the drive. Don't back up again and don't connect `Second Copy`. Look at the files on the drive. If they are damaged, restore an earlier backup number on a Mac you trust. The older backups are untouched.

### Damaged records on this Mac

Preserve the entire `~/.boxbackup` folder along with all older inventories. Use a clean Mac account and [verified recovery](#verified-recovery). Keep the old account intact until you can open the restored files.

## Start a new backup

Use another trusted Mac account with no existing setup, an empty separate Vault, new records sticks and new sheets. Leave the old Vault disconnected. Follow the [setup guide](README.md). Keep the passwords for any drives still in use. Never erase an existing disk for a fresh start.

## Restore without boxbackup

If the installed helper is unavailable, use the independent emergency reader in the verified kit. It needs the same trusted prerequisites, both offline archives, Vault, a separate empty encrypted case-sensitive destination and preferably a saved inventory with its hash.

1. Verify the ZIP and `verify.sh` against your independent records. Follow [step 2](README.md#step-2-install-boxbackup) through `VERIFIED`. Stay in the verified folder. No installation or administrator password is needed for this reader.
2. Disconnect the original source. Unlock Vault, the records stick and the destination. Run this without sudo.

   ```sh
   /usr/bin/python3 -I ./emergency.py
   ```

3. Paste the full inventory path using Option-Command-C in Finder. Supply the independent SHA-256. If the record is lost, type `SALVAGE` instead. That mode cannot verify history or completeness, and it may show incomplete snapshots.
4. Enter Crypt, Salt and Restic exactly as printed. Copy the full 64-character ID for the wanted backup, type the empty destination name and confirm `RESTORE`. Check the files in the new folder independently. Preserve older copies even if the reader reports success.

## Remove boxbackup from a Mac

Keep the records, the signed kit and a working recovery environment. If you need to remove the program, first verify an independent restore. Ask a trusted Mac administrator to remove only `/Library/BoxBackup` and `/etc/paths.d/boxbackup` after checking those paths. Keep `~/.boxbackup` private.
