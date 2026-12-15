# IDENTITY — SHOP-UNIVERSAL-MEDIA-EVENTS-01

- Task: SHOP-UNIVERSAL-MEDIA-EVENTS-01 (Builder), review follow-up fixes.
- Branch: `feat/shop-universal-media-events-2026-12-15`.
- Base: `41ba8bf45505bf72ac6a542a345acabc47e50c5d` (product 2.58.350).
- Product candidate (code/tests/script/README): `a0bf98131446f04f14021f5d71ff8764df9a49cc`
  (tree `654e62d0fe66103e99312ab3530800a5bcf39f1f`).
- Evidence HEAD: the commit containing this evidence directory on the branch
  (see `git log -1` / handoff SHA). Builder worktree path is not part of
  evidence identity.
- Python: 3.12.16, aiogram 3.34.0, pytest via
  `/scratch/oc-abvenv312/bin/python`; Chromium `/usr/bin/chromium` for local
  Telegram-style reconstruction.
- Candidate-bound rendered/fixture JSON records commit/tree/base and file
  SHA-256 only; Builder worktree path is not part of evidence identity.
- Changed product files and evidence hashes: `SHA256SUMS` (root `README.md`
  included).
- No deployment, version bump, workflow DB status write, or `AGENTS.md` edit
  in this Builder handoff. No independent review performed.
- No secrets were read or printed. Live real-model semantic check was not
  possible in this container (see `results/real-model-gap.json`).
