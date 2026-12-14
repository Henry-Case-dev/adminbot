# EPIC-LP-RELEASE-01 validation bundle — Reviewer access

This directory is a self-contained copy of the independent evidence package
`evidence/epic-lp-release-347/` from the release branch, for a read-only
Reviewer without `/scratch` access.

- Code candidate: `7a0694942b888d6afa876ab0eab13f7244017632`
  (tree `4534099541956190bd58813ab6a6f5c97fc91a04`).
- Base: `255a8d143cc13b577590b9c6b2e68048c35c23a0`
  (tree `9cbfeee4714e0618afab65b8c645c86826d53c1a`).
- Production HEAD (read-only SSH): `70a34a62db228831c9209329a904a34441e6eb29`.
- Release evidence commit: `e190000bc0ab459788bec7780d1e787c75f63ad5`
  on `release/2.58.347-lp-fixes` (remote ref verified with `git ls-remote`).
- This bundle is committed on `feat/living-personality-2026-12-11`.

Start with:

1. `IDENTITY-EXEC.md` — raw `rev-parse`, `status`, `diff --name-status`,
   `diff --check`, evidence-only commit and per-fix blob equality.
2. `COMBINED-COMPARE.md` and `logs/combined/compare.json` — independent
   candidate/base combined tests, counts and full failure sets.
3. `PRODUCTION-LINEAGE.md` — 72 product paths from `70a34a62` to the candidate
   and the prior-approval coverage/gaps.
4. `LEGACY-SHORTFALL.md` and `logs/prod-legacy-check.out` — read-only
   production directives check before deploy.
5. `SECRET-SCAN.txt` — no secret values; package contains no `.env`,
   credentials, Telegram session or private key.
6. `SHA256SUMS` — all package entries, verified with `sha256sum -c` from a
   clean checkout. This file is the copied release manifest; the copied
   package is byte-identical to the release evidence package.

Visual acceptance is not claimed. The remaining visual gap is independent
Browser Use on the exact `8b55a0d1` CSS fix and official Telegram
WebView/Mini App; real Telegram/Stars were not used.
