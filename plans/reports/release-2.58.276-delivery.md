# Release 2.58.276 delivery evidence

Date: 2026-11-29
Target: `root@192.255.209.205:/var/www/admin_bot`
Reviewed delivery tip: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
Reviewed release tree: `0ec2011b45385e0c2896f3d0cd8e981fd0f4b289`
Version: `2.58.276`

## Delivery

- The exact reviewed tip was fast-forward pulled from `release/2.58.276` and the service was restarted.
- The production branch name remained `release/2.58.275`; deployed commit and tree match the reviewed delivery tip above.
- Tracked files were clean after pull. The only untracked entry remained the preserved application-owned runtime cache.

## Cache invariant

The cache fingerprint before pull, after pull, and after restart was identical:

`64769:798663:999:987:600:23003:1795935540:1:regular file`

Cache SHA256 before/after: `d45f845dc069bbad7e26e65f981e9322b4f52e68129d619824f1a006bde0ac`.
The 23,003-byte JSON cache was not read, deleted, or modified. Device/inode, owner, mode, size, mtime, hard-link count, and file type were preserved.

## Post-deploy checks

- `admin_bot` was active with `NRestarts=0`.
- Local and public `/healthz` returned `{"status":"ok","version":"2.58.276"}`.
- SQLite `user_version=50`, `quick_check=ok`, and 131 tables before and after; no migrations ran.
- Disk audit reported 43.7 GB free and 56% used before cleanup; `disk cleanup --apply` removed 0 files and 0 bytes with 0 errors; free space remained about 43.7 GB.
- The rollback commit `9923cc41c1b5dc6508400ead94d4fbdec85640a9` is present and an ancestor of the deployed tip. A rollback dry-run was not performed.
- The last-ten-minute service journal error scan returned no entries. Three initial local health connection refusals occurred before the service became healthy on `2.58.276`.

## Effective state and limitations

- The FCT metadata seam reported 7 budget keys: OFF returned `inactive` with reasons, ON returned `active`, and structural page-size/claim-portion keys remained active.
- This confirms the deployed metadata seam, not per-chat database effective values. The pre-restart settings snapshot was taken, but a before/after settings fingerprint comparison was not emitted; per-chat effective production values remain unconfirmed.
- IBM validator bytes were present in production and matched the release evidence identity; IBM credentials, network, QPU, and production fixture execution were not used.
- Deployed file hashes matched the release evidence for the IBM assembly, FCT review, combined predeploy evidence, and combined delta review. Product-file hashes were captured on production; an independent local-to-production product-file hash comparison was not separately run.

