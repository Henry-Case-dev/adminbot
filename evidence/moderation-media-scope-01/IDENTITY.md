# IDENTITY — MODERATION-MEDIA-SCOPE-01

- Task: MODERATION-MEDIA-SCOPE-01 (Builder), owner remark 2026-12-14:
  moderation not complete while requested media restriction expansion defect
  remains.
- Product base: `817b4d8bf` (deployed product base `1fa059a40`, version
  2.58.348).
- Branch: `fix/moderation-media-scope-2026-12-14`.
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-MEDIA-SCOPE-01`.
- Candidate: the commit containing this evidence directory (see `git log -1`
  on the branch); no version bump, no deployment, no workflow task status
  update in this Builder handoff.
- Python/test environment: `/scratch/venvs/adminbot-sp/bin/python`
  (Python 3.12.16, pytest 9.2.0, aiogram 3.34.0); Playwright/Chromium local
  render for screenshots (`/usr/bin/chromium`), not official Telegram client.
- Date: 2026-12-14.
- Changed product files and SHA-256: `SHA256SUMS`.
- Not exercised: real Telegram client rendering/delivery, real Stars payment,
  live configured LLM after the fix, production deployment, independent review.
  No secrets were read or printed.
