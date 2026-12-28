# Security design and limits

## Design

| Part | How it works |
| --- | --- |
| Inner encryption | restic: AES-256 in counter mode with Poly1305-AES authentication. The key is random and is itself encrypted with a key derived from the Restic password by scrypt. |
| Outer encryption | rclone crypt: XSalsa20-Poly1305 for contents and AES-256 (EME) for names, with keys derived from the Crypt and Salt passwords by scrypt. |
| Transport | SFTP over SSH, on port 23 at Hetzner and 53211 at HostBrr. The server's ED25519 key must match the value built into rrbackup before it asks for a password. For Hetzner that is the [value Hetzner publishes](https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys). HostBrr doesn't publish one. Its support confirmed the value used here, and the server itself showed the same one, in December 2026. |
| Passwords | 54 random characters from an alphabet of 32, which is 270 bits. Two more characters depend on the others and catch 1023 of 1024 typing mistakes. The rest fail at the login or the decryption. rrbackup refuses anything without this exact form, but it can't tell whether someone made such a text by hand. |
| Passwords in use | Passed to restic through a pipe and to rclone through its environment. Never written to disk or put in a command line. A program running as you, or as administrator, could still read them while rrbackup runs. The clipboard is cleared when the prompts end, also after Control-C. rrbackup can't clear a history that another app keeps. |
| Programs | Exact versions with a known SHA-256, checked against the publishers' signatures when they were added here. They are stored where only an administrator can change them, and rrbackup refuses to connect if the owner, permissions or access control lists no longer ensure that. |
| Deletion | rrbackup runs rclone in append-only mode, so restic can't delete or replace backup data. That protects against mistakes, not against someone with the Access password: the login itself can delete files. Hetzner's snapshots are read-only for every Storage Box login. HostBrr has no snapshots, so there the offline copy has to do this job. |
| Completeness | After each backup, rrbackup checks it with a 1 GB sample and then stores a note with it, encrypted like the rest: how many items could not be read. A backup without that note, or with two, counts as not confirmed. The newest backup is offered as the default to restore only if it is confirmed as complete and the online backup matches this Mac's records exactly. Otherwise the person has to choose. A Mac without records can notice a deleted backup only if the note about it is still there. The paper record is a check by hand: it helps only if every backup was written down and someone compares it, and it says nothing about the notes. `rrbackup recover`, with a saved inventory and its SHA-256, proves the whole list and the notes. |
| Detection | Each Mac keeps a list of its backups, with the ID and content of the note about each one. Every backup and every full check starts by asking for the SHA-256 of that list, so a changed list is refused. Both stop if a backup or its note has disappeared or changed online. If a backup had no note yet when the list was saved, a later one is accepted, because a run can be cut off in between. Only someone with Crypt, Salt and Restic can write a note. A backup asks about any it doesn't know, a full check stops there. |
| Checks | `rrbackup check` first proves that no backup is missing, then reads everything in one run. It downloads in ten parts. restic authenticates everything that it reads, so damage or a change shows when the file that has it is read. The result is true for that moment. What happens to a file later shows only in the next check. rrbackup also compares the names of the stored data files at the beginning and at the end, which detects files that were added or removed meanwhile. restic itself always gives rewritten data a new name. A change under the same name after the file was read is not detected. One long `restic check --read-data` has the same limit, because it also reads every file once. `--continue` finishes an interrupted check, but says so, because parts read earlier can have changed since. `--data-only` reads the data without that proof, and never says that a check is complete. The sample after a backup is chosen at random from everything stored. It doesn't cover every new file. |
| Offline copy | `rrbackup compare --offline` compares every file and also proves that both drives are external and encrypted and have no physical device in common. It refuses disk images. |
| SSH keys | rrbackup never uses them. It doesn't set up or make a backup while the login accepts any, or while the folder for them can't be read. |

To read a file from the online backup, an attacker needs Crypt, Salt **and** Restic, plus the encrypted data. To read a file from a drive, an attacker needs that drive and its one password, Drive or Copy. All five are on Sheet 1 and none is on Sheet 2.

## Who can do what

| Someone has | Read your files | Delete the online backup | Leave nothing online at Hetzner | Leave nothing online at HostBrr |
| --- | --- | --- | --- | --- |
| Control of the provider's systems | No | Yes | Yes | Yes |
| The Access password, or Main at Hetzner | No | Yes | No, snapshots remain | **Yes** |
| Your account at the provider with its second factor | No | Yes | Yes | Yes |
| Sheet 1 only | No, needs the data or a drive too | No | No | No |
| Sheet 1 and one of your drives | **Yes** | No | No | No |
| Sheet 2 only, or Sheet 2 and one of your drives | No | Yes | No, snapshots remain | **Yes** |
| Both sheets | Yes | Yes | No, snapshots remain | **Yes** |
| One of your drives, without Sheet 1 | No | No | No | No |
| Control of your unlocked Mac while you use rrbackup | Yes | Yes | No, snapshots remain | **Yes** |

Nobody in this table can delete `Second Copy` while it is unplugged and locked away. At HostBrr it is the only copy that someone with your storage password can't delete, so its age decides how much you could lose together with the drive.

This is why the guide keeps Sheet 1 away from the drives and from Sheet 2, and keeps one copy of your files unplugged. `Second Copy` has its own password, so knowing the one you type every week doesn't open it.

## Limits

No backup is perfectly secure. This one can't protect against:

- **Malware on your Mac.** It can read the files on a connected drive and watch you type passwords. Encryption can't help there. The unplugged copy, and at Hetzner the snapshots, still protect you against losing files.
- **Losing both copies of Sheet 1** without another copy of its passwords. There is no reset.
- **The provider losing or deleting everything.** You then have the drive and `Second Copy`. Older versions of your files are gone, except those in older offline copies that you kept. A version that came and went between two offline copies is in none of them. Hetzner and HostBrr each keep a Storage Box or Storagebox on one server with RAID, not in several places.
- **What the provider can see.** Your account, IP address, upload times, the total size, and the number and size of the encrypted pieces. Not names or contents.
- **Someone who records the connection today and has a large quantum computer one day.** Hetzner and HostBrr identify their servers with ED25519, and the connection may use a key agreement that such a computer could break. That could reveal the Access password, but not your files: both encryption layers use only symmetric 256-bit keys, for which no such attack is expected to work. The Access password can delete the online backup, which is one more reason for the offline copy.
- **Passwords that rrbackup doesn't make.** Your Mac login, the FileVault recovery key, your account at the provider and your password manager follow their own rules and can be weaker than 256 bits. On a Mac with Apple silicon, the chip limits password guesses.
- **Mistakes in restic, rclone or macOS.** Both tools run on the same Mac. A compromised executable can expose data or credentials despite double encryption.

## What you have to trust

- **This repository.** Someone who controls the GitHub account can change the program and the guides together. That is why step 2 needs the installer's SHA-256 from somewhere else: an auditor or anyone else who has read the program can tell you the value of the `install.sh` they reviewed, by phone or message. The guides show no value, and every version has its own. You write it on Sheet 2, so the copy on `Second Copy` is checked before each installation too. Someone who changes the guide could also remove this step from it, so insist on the value. Protect the GitHub account with two-factor authentication, and keep the copy from step 8. There is no separate signature. With a key kept off GitHub it would protect against the same thing, but you would first have to get that key from somewhere other than GitHub, just like this value.
- **The publishers of restic and rclone.** The installer accepts only the exact files whose SHA-256 is listed here. After that, their own update commands accept newer versions with the publisher's signature. rrbackup then checks who can change the programs and that they are not too old, not their SHA-256.
- **Your saved inventory.** It proves that no backup was removed or added since you saved it, and that nobody changed which ones are marked complete or incomplete. It can't detect that both the file and its value were replaced with older ones, so keep them in different places. `rrbackup reconnect` relies on your paper record of the newest backup only. Its number would be lower if any earlier backup were missing. It also stops if a deleted backup left its note behind.
- **The account at the provider.** Whoever controls it can delete everything there, including Hetzner's snapshots. At Hetzner, `rrbackup keys` finds SSH keys in the main directory and directly inside it, not deeper. At HostBrr it finds those of your one login. It can't see or end connections that are already open. The Access password also opens HostBrr's control panel, where someone could add login keys, FTP accounts and scheduled programs. The recovery page says where to look.

## What was tested

[`test/scenarios.py`](test/scenarios.py) runs the real program through a terminal, as a person would. It covers setup, backups, restores, a lost Mac, a second Mac, a replaced drive, saved and altered inventories, incomplete and unconfirmed backups, deleted notes, a run cut off right after its note was stored, storage rewritten during a check, SSH keys added by someone else, the comparison of two drives, offline copies on the same physical drive, crashes and dropped connections, wrong and mistyped passwords, a false server, deleted and damaged data, and recovery from read-only snapshots. Every scenario that applies to both providers runs once for each. For HostBrr, a test counts the connections: never more than 9 at a time, because one can still be closing while the next opens. HostBrr's support advises up to 8 and against 10. The part for HostBrr was also run by hand against a real OpenSSH server with an ordinary user account. [`test/docs.py`](test/docs.py) checks the documentation against the program, and that the two guides say the same wherever they should. Both pass on Linux with the real restic and rclone and the same Python version that Apple ships.

[The workflow](.github/workflows/test.yml) runs all of this on a Mac with Apple silicon at GitHub, with the real installer, encrypted virtual drives and tool updates. See the [latest results](https://github.com/polarkodiak/backup/actions/workflows/test.yml).

**Not tested here:** a real Hetzner Storage Box, a real HostBrr Storagebox, a physical drive and your own Mac. Step 8 of the guide for [Hetzner](hetzner/README.md#step-8-prove-that-you-can-restore) or [HostBrr](hostbrr/README.md#step-8-prove-that-you-can-restore) tests exactly those. Do it before you rely on this backup.

**Not known about HostBrr:** the exact limits for connections, disk use and the number of files, which its support describes only in general, and whether the menus of its control panel are named as in the guide. rrbackup stores larger pieces there, so that a backup needs about a quarter of the files.
