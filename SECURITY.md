# Security design and limits

## Design

| Part | How it works |
| --- | --- |
| Inner encryption | restic: AES-256 in counter mode with Poly1305-AES authentication. The key is random and is itself encrypted with a key derived from the Restic password by scrypt. |
| Outer encryption | rclone crypt: XSalsa20-Poly1305 for contents and AES-256 (EME) for names, with keys derived from the Crypt and Salt passwords by scrypt. |
| Transport | SFTP over SSH on port 23. The server's ED25519 key must match the [value Hetzner publishes](https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys) before boxbackup asks for a password. |
| Passwords | 54 random characters from an alphabet of 32, which is 270 bits. Two more characters depend on the others and detect most random transcription errors. They cannot guarantee that an entry is correct, especially during initialization. boxbackup refuses anything without this exact form, but it can't tell whether someone made such a text by hand. |
| Passwords in use | Passed to restic through a pipe and to rclone through its environment. Never written to disk or put in a command line. A program running as you, or as administrator, could still read them while boxbackup runs. Clipboard clearing is attempted when the prompts end, also after Control-C. boxbackup can't clear a history that another app keeps. |
| Programs | Exact versions with a known SHA-256, checked against the publishers' signatures when they were added here. They are stored where only an administrator can change them, and boxbackup refuses to connect if the owner, permissions or access control lists no longer ensure that. |
| Deletion | boxbackup runs rclone in append-only mode, so restic can't delete or replace backup data. That protects against mistakes, not against someone with the Access password: the login itself can delete files. Hetzner's snapshots are read-only for every Storage Box login. |
| Completeness | After each backup, boxbackup checks it with a 1 GB sample and then stores a note with it, encrypted like the rest: how many items could not be read. A backup without that note counts as not confirmed. Only a backup confirmed as complete is offered as the default to restore. |
| Detection | Each Mac keeps a list of its backups. Every backup starts by asking for the SHA-256 of that list, so a changed list is refused, and stops if a backup has disappeared from Hetzner. It asks about any it doesn't know. |
| Checks | `boxbackup check` reads everything in one run. `--continue` finishes an interrupted check, but says so, because parts read earlier can have changed since. The sample after a backup is chosen at random from everything stored. It doesn't cover every new file. |

To read a file from Hetzner, an attacker needs Crypt, Salt **and** Restic, plus the encrypted data. To read a file from a drive, an attacker needs that drive and its one password, Drive or Copy. All five are on Sheet 1 and none is on Sheet 2.

## Who can do what

| Someone has | Read your files | Delete the current backup | Delete Hetzner's snapshots |
| --- | --- | --- | --- |
| Hetzner, or a copy of the Storage Box | No | Yes | Yes |
| The Access or Main password | No | Yes | No |
| Your Hetzner account with its second factor | No | Yes | Yes |
| Sheet 1 only | No, needs the data or a drive too | No | No |
| Sheet 1 and one of your drives | **Yes** | No | No |
| Sheet 2 only, or Sheet 2 and one of your drives | No | Yes | No |
| Both sheets | Yes | Yes | No |
| One of your drives, without Sheet 1 | No | No | No |
| Control of your unlocked Mac while you use boxbackup | Yes | Yes | No |

This is why the guide keeps Sheet 1 away from the drives and from Sheet 2, and keeps one copy of your files unplugged. `Second Copy` has its own password, so knowing the one you type every week doesn't open it.

## Limits

No backup is perfectly secure. This one can't protect against:

- **Malware on your Mac.** It can read the files on a connected drive and watch you type passwords. Encryption can't help there. The unplugged copy and Hetzner's snapshots still protect you against losing files.
- **Losing both copies of Sheet 1** without another copy of its passwords. There is no reset.
- **Hetzner losing or deleting everything.** You then have the drive and `Second Copy`.
- **What Hetzner can see.** Your account, IP address, upload times, the total size, and the number and size of the encrypted pieces. Not names or contents.
- **Passwords that boxbackup doesn't make.** Your Mac login, the FileVault recovery key, your Hetzner account and your password manager follow their own rules and can be weaker than 256 bits. On a Mac with Apple silicon, the chip limits password guesses.
- **Mistakes in restic, rclone or macOS.** Both tools run on the same Mac. A compromised executable can expose data or credentials despite double encryption.

## What you have to trust

- **Release authenticity.** A signed SHA256SUMS covers the installer, helper, emergency program, documentation and offline download hashes. Verify the hash of allowed_signers against a record independent of GitHub before executing downloaded files. The signing key is generated once outside CI and discarded. A new release requires an independently authenticated new signer. A key bundled with untrusted files cannot establish trust by itself. Use hardware-backed MFA, require reviewed changes and passing checks on main, and restrict administrative bypass.
- **The publishers of restic and rclone.** The installer accepts only the exact files whose SHA-256 is listed here. After that, their own update commands accept newer versions with the publisher's signature. boxbackup then checks who can change the programs and that they are not too old, not their SHA-256.
- **Your saved inventory.** It proves that no backup was removed or added since you saved it. It can't detect that both the file and its value were replaced with older ones, so keep them in different places. `boxbackup reconnect` relies on your paper record of the newest backup only. Reconnecting cannot prove the complete history. Version 2 records include each expected completion note and unread count. A data-only scan cannot verify history. Keep the newest inventory value separately and never rely on an older matching pair as proof of freshness.
- **The account at Hetzner.** Whoever controls it can delete everything there, including snapshots. `boxbackup keys` inspects authorization files in the main directory and one level below. It cannot attest to session termination or other access methods.

## What was tested

[`test/scenarios.py`](test/scenarios.py) runs the real program through a terminal, as a person would. It covers setup, backups, restores, a lost Mac, a second Mac, a replaced drive, saved and altered inventories, incomplete and unconfirmed backups, SSH keys added by someone else, the comparison of two drives, crashes and dropped connections, wrong and mistyped passwords, a false server, deleted and damaged data, and recovery from read-only snapshots. [`test/docs.py`](test/docs.py) checks this documentation against the program. Both pass on Linux with the real restic and rclone and the same Python version that Apple ships.

[The workflow](.github/workflows/test.yml) runs all of this on a Mac with Apple silicon at GitHub, with the real installer, encrypted virtual drives and tool updates. See the [latest results](https://github.com/polarkodiak/backup/actions/workflows/test.yml).

**Not tested here:** a real Hetzner Storage Box, a physical drive and your own Mac. The rehearsals in [step 8](README.md#step-8-prove-that-you-can-restore) test exactly those. Do them before you rely on this backup.
