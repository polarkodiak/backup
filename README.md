# Encrypted backup of an external Mac drive

rrbackup backs up one external drive to online storage. Your files are encrypted twice on your Mac before they leave it, using independent randomly generated passwords. It is for Macs with Apple silicon (M1 or later) and macOS 26 or later.

**Before you trust a copy**, close apps that write to the drive. Keep the originals and a disconnected copy. A live scan can miss a change. Restore to a spare encrypted drive and compare again after reconnecting it. Older folders named `Verified-…` still work. New comparisons use `Compared-…`.

It works with two providers. **Choose one and follow only its guide.** Each guide is complete, from securing the Mac to getting your files back.

| | Hetzner | HostBrr |
| --- | --- | --- |
| **Set up and use it** | **[Guide for Hetzner](hetzner/README.md)** | **[Guide for HostBrr](hostbrr/README.md)** |
| **Get files back, or solve a problem** | [Recovery for Hetzner](hetzner/RECOVERY.md) | [Recovery for HostBrr](hostbrr/RECOVERY.md) |
| Product | [Storage Box](https://www.hetzner.com/storage/storage-box/) | [Storagebox](https://hostbrr.com/storageboxes.html) |
| Where the data is | Germany or Finland | Utah, United States |
| Largest size | 20 TB | 16 TB |
| If someone deletes the online backup | Hetzner's read-only snapshots can bring it back | It is gone. You have your drive and your offline copy, `Second Copy` |
| How often to renew the offline copy | Every three months | Every month |
| Speed from the United States | Slower, because of the distance | Faster |

If you are not sure, choose Hetzner. Its snapshots protect the online backup even from someone who has your storage password. With HostBrr, that protection comes only from the offline copy, so choose it only if you will really renew that copy every month.

**Already set up?** Stay with the guide you started with. rrbackup knows one backup per user account on a Mac. A move to the other provider is a new backup that starts with today's files. The section "Start a new backup" on the recovery page explains it. Keep the old one until the new one has proven itself.

## What is in this repository

| File | What it is |
| --- | --- |
| [`hetzner`](hetzner) and [`hostbrr`](hostbrr) | The guide and the recovery page for each provider |
| [`SECURITY.md`](SECURITY.md) | The design, its limits, who can do what, and what was tested |
| [`backup.py`](backup.py) | The program, the same one for both providers |
| [`install.sh`](install.sh) | The installer. It accepts only files with a known SHA-256 |
| [`test`](test) | The tests, which run for both providers |

In December 2026 this repository briefly held an offline edition, which backs up only to a second drive at home. The program was called boxbackup then. You can find that edition in the repository history at commit `6ba7ba6c730088be27b12e3c3338d8cf91c48ae4`.
