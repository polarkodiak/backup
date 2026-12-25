# Security design and limits

## Design

| Part | How it works |
| --- | --- |
| Inner encryption | restic: AES-256 in counter mode with Poly1305-AES authentication. The key is random and is itself encrypted with a key derived from the Restic password by scrypt. |
| Outer encryption | rclone crypt: XSalsa20-Poly1305 for contents and AES-256 (EME) for names, with keys derived from the Crypt and Salt passwords by scrypt. |
| Transport | SFTP over SSH on port 23. The server's ED25519 key must match the [value Hetzner publishes](https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys) before boxbackup asks for a password. |
| Passwords | 54 random characters from an alphabet of 32, which is 270 bits. Two more characters depend on the others and catch typing mistakes. boxbackup refuses any password that it didn't make. |
| Passwords in use | Passed to restic through a pipe and to rclone through its environment. Never written to disk or put in a command line. A program running as you, or as administrator, could still read them while boxbackup runs. The clipboard is cleared after the last prompt. |
| Programs | Exact versions with a known SHA-256, checked against the publishers' signatures when they were added here. They are stored where only an administrator can change them, and boxbackup refuses to start if that is no longer so. |
| Deletion | boxbackup runs rclone in append-only mode, so restic can't delete or replace backup data. Hetzner's snapshots are read-only for every Storage Box login. |
| Detection | Each Mac keeps a list of its backups. Before every backup it stops if one has disappeared from Hetzner, and asks about any it doesn't know. `--verify-inventory` also detects a changed list. A full check that was interrupted continues for up to 30 days, so its parts can be read on different days. |

An attacker needs **all three** passwords on Sheet 1 to read a file, plus a way to get the encrypted data.

## Who can do what

| Someone has | Read your files | Delete the current backup | Delete Hetzner's snapshots |
| --- | --- | --- | --- |
| Hetzner, or a copy of the Storage Box | No | Yes | Yes |
| The Access or Main password | No | Yes | No |
| Your Hetzner account with its second factor | No | Yes | Yes |
| Sheet 1 only | No, needs the data too | No | No |
| Both sheets | Yes | Yes | No |
| Control of your unlocked Mac while you use boxbackup | Yes | Yes | No |

This is why the guide keeps the sheets apart and keeps one copy of your files unplugged.

## Limits

No backup is perfectly secure. This one can't protect against:

- **Malware on your Mac.** It can read the files on a connected drive and watch you type passwords. Encryption can't help there. The unplugged copy and Hetzner's snapshots still protect you against losing files.
- **Losing both copies of Sheet 1.** There is no reset.
- **Hetzner losing or deleting everything.** You then have the drive and `Second Copy`.
- **What Hetzner can see.** Your account, IP address, upload times, the total size, and the number and size of the encrypted pieces. Not names or contents.
- **Passwords that boxbackup doesn't make.** Your Mac login, the FileVault recovery key, your Hetzner account and your password manager follow their own rules and can be weaker than 256 bits. On a Mac with Apple silicon, the chip limits password guesses.
- **Mistakes in restic, rclone or macOS.** Both tools run on the same Mac. A compromised executable can expose data or credentials despite double encryption.

## What you have to trust

- **This repository.** The SHA-256 in the guide and the program come from the same place. That detects a damaged or mixed-up download, but not someone who controls the GitHub account and changes both. Protect the account with two-factor authentication, and keep the verified copy from step 8.
- **The publishers of restic and rclone.** The installer accepts only the exact files whose SHA-256 is listed here. After that, their own update commands accept newer versions with the publisher's signature. boxbackup then checks who can change the programs and that they are not too old, not their SHA-256.
- **Your saved inventory.** It proves that no backup was removed or added since you saved it. It can't detect that both the file and its value were replaced with older ones, so keep them in different places. `boxbackup reconnect` relies on your paper record of the newest backup only.

## What was tested

[`test/scenarios.py`](test/scenarios.py) runs the real program through a terminal, as a person would. It covers setup, backups, restores, a lost Mac, a second Mac, a replaced drive, saved inventories, crashes and dropped connections, wrong and mistyped passwords, a false server, deleted and damaged data, and recovery from read-only snapshots. [`test/docs.py`](test/docs.py) checks this documentation against the program. Both pass on Linux with the real restic and rclone and the same Python version that Apple ships.

[The workflow](.github/workflows/test.yml) runs all of this on a Mac with Apple silicon at GitHub, with the real installer, encrypted virtual drives and tool updates. See the [latest results](https://github.com/polarkodiak/backup/actions/workflows/test.yml).

**Not tested here:** a real Hetzner Storage Box, a physical drive and your own Mac. The rehearsals in [step 8](README.md#step-8-prove-that-you-can-restore) test exactly those. Do them before you rely on this backup.
