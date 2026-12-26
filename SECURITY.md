# Security design and limits

## Scope

Trust the malware-free local Mac, its OS, hardware, local accounts, random generator, provisioned OpenSSL, command line tools, restic and rclone. Only connect physical devices you control. Treat a storage provider and the network as untrusted. This edition has **no online backup or recovery path**. A local Vault needs a separate offsite copy. Never plug in a device supplied or modified by an untrusted party.

The goal is confidentiality of stored data, detection of changes, independent verification of release artifacts and tested recovery. This is a computational design. It gives no proof of perfect security, availability or a uniform number of security bits across every component. Platform boot, FileVault, APFS, app distribution, tool builds and initial software provisioning remain trust assumptions. This project cannot certify that those layers exclusively use post-quantum cryptography.

## SSH and key exchange policy

[Hetzner's Storage Box host keys](https://docs.hetzner.com/storage/storage-box/general/#ssh-host-keys) list Ed25519, RSA, ECDSA and DSA fingerprints. Its [supported SSH key algorithms](https://docs.hetzner.com/storage/storage-box/general/#supported-ssh-key-algorithms) include hardware-backed client options. None provides a published post-quantum host identity. Changing a client key, port or password cannot upgrade the provider's host signature. [OpenSSH's post-quantum guidance](https://www.openssh.com/pq.html) distinguishes key agreement from authentication.

This release has no SSH client, host-key scan, network fallback or provider password prompt in its backup and recovery code. No key exchange happens. Legacy settings cannot select a remote. The installer takes only local, pinned files. Public CI downloads are outside the deployed workflow.

- If a future transport uses the Kyber family, **only standardized [ML-KEM-1024](https://csrc.nist.gov/pubs/fips/203/final)** is eligible. Treat Kyber-512 and ML-KEM-512 as unsafe for this policy. Reject ML-KEM-768, Kyber-768, draft Kyber variants including draft Kyber-1024, and hybrids containing a disallowed parameter set such as `mlkem768x25519-sha256`. This is a conservative project rule. It makes no claim of a published break.
- ML-KEM is a key encapsulation mechanism. It cannot sign a release or authenticate an SSH host by itself. Neither ML-DSA nor SLH-DSA is Kyber.
- Before adding any live transport, require separately reviewed post-quantum key agreement and server and client authentication, independent provisioning and rotation of host pins, downgrade rejection before credentials or data leave the Mac, and integration tests for backup and both restore paths. Other families require their own review. No live algorithm is currently allowlisted.

## What protects your files

| Layer | Protection and limits |
| --- | --- |
| [restic](https://restic.readthedocs.io/en/stable/100_references.html) | AES-256-CTR and Poly1305-AES. A random repository key is wrapped using a password-derived key. |
| [rclone crypt](https://rclone.org/crypt/) | XSalsa20-Poly1305 for content, AES-256 EME for names and scrypt with separate Crypt and Salt inputs. Names alone do not establish authenticity. Both layers run on one Mac. |
| Passwords | Each uses 54 independent characters drawn from 32 choices, plus a label and two check characters. A valid format cannot prove randomness. Type the generated values from paper. The helpers use pipes and the child environment. Rclone's obscuring step is reversible. |
| Device selection | Encrypted external APFS only. Vault is case sensitive. The saved Vault UUID digest prevents accidental substitution. Device identifiers can be cloned. They are not cryptographic identities. |
| Integrity and freshness | Restic and rclone check data on reads. An externally held current inventory SHA-256 binds repository and snapshot IDs and completion records. Ordinary restore, salvage, resumed scans and data-only checks offer weaker evidence. A rolled-back inventory paired with its old hash can hide newer history. |
| Deletion | Append-only rclone service limits writes by restic. Anyone with filesystem access can still delete or replace ciphertext. A disconnected, independently tested copy in a separate location is essential. |
| Metadata | Disk labels, timing, size and file counts can leak. The Mac stores private inventories, file paths, comparison reports and a cache. A restored Second Copy contains readable files whenever the disk is unlocked. |

## Release and update procedure

1. Obtain the **current** SHA-512 of `verify.sh` and the ZIP independently of the download. A matching file from the same repository cannot authenticate itself. A trusted current record is also needed to detect replay of an older valid release.
2. The verifier pins two public keys. OpenSSL must validate **both** [ML-DSA-87](https://csrc.nist.gov/pubs/fips/204/final) and [SLH-DSA-SHA2-256s](https://csrc.nist.gov/pubs/fips/205/final) over the identical SHA512SUMS bytes before the file checks run. The manifest covers the three guides, verifier, installer, helper and emergency reader. The HTML reading copy and tests are outside that manifest.
3. Signed code pins the exact archives and Apple silicon executables for restic 0.20.0 and rclone 1.76.1 by SHA-256. Both archive checks run before extraction. Both binary checks run before use. Upstream builds and publisher verification are separate supply-chain dependencies. The project signatures do not authenticate the upstream authors.
4. Maintainers must review source, versions and upstream provenance before signing. On a trusted signing system with OpenSSL 3.5+ and zsh, run `python3 -I test/sign.py --new-trust-anchor` only for a reviewed release. It generates per-release keys, removes temporary private key files on exit and prints the new verifier hash. File removal is not guaranteed secure erasure. Use isolated ephemeral storage. One signing environment means two algorithms, not two independent approvers. No persistent publisher identity follows from these keys. Distribute each new fingerprint through an authenticated independent channel.

## Verification

Run `python3 -I test/docs.py`, `python3 -I test/verification.py` and `python3 -I test/invariants.py`. The [Mac workflow](.github/workflows/test.yml) checks the installed program and runs [restore scenarios](test/scenarios.py) on disposable APFS disk images with real restic and rclone. Tests simulate separate physical disks. They do not exercise your hardware, your passwords, disaster logistics or any live provider. Complete the [physical restore drill](README.md#step-8-prove-that-you-can-restore) before relying on the backup.
