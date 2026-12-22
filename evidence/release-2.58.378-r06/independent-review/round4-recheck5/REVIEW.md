# R06 rev2 — targeted independent recheck 3.5 (factcheck HTML→plain fallback provenance)

**Verdict: PASS for engineering release readiness of the target B4 fix.**

Candidate: `feature/r06-personality-all-replies`, code
`8bd5c8da73d7a66bf1eb27870f9cc730c577e080`, HEAD
`566b41423ed027fc07d9b4f9f3617045c308d815` (base `08a7af46d`).
Read-only candidate/product; artifacts only under
`/workspace/adminbot/evidence/review-source-inputs-r06/round4-recheck5/`.
No edits, deployment, paid calls or secrets were used.

## Confirmed fix — HTML→plain fallback preserves provenance

Independent probes `raw_factcheck_fallback.json`, `raw_fallback5.json`,
`raw_extra5.json`, `raw_probe4.json`:

- **Actual fallback probe** (`probe_recheck5_fallback_exact.py`): rendered
  DeliveryText has `verdict`/`authorial`/`source` segments; HTML send raises
  `TelegramBadRequest`; the single plain fallback delivery is a `DeliveryText`
  with recomputed segments (`verdict` 0–14, `authorial` 16–44, `source` 46–82).
  Delivered text equals `visible_text(rp.text)` exactly, judge input is
  `["Авторский ответ по существу."]`, `leaked_source=false`; degraded plain row
  `Источники:\n1. example.com — пересказ` is excluded.
- **Single source with role-like host**: `role-a.example` is visible in the
  degraded plain source row and still excluded structurally; authorial parts
  only body; segment slices exact and in bounds.
- **Multi-source + notice**: all three degraded source rows and notice are
  visible in delivered plain text, exact visible text preserved, segments are
  `verdict/authorial/source/deterministic_notice`, and judge input contains
  only the authorial body.
- **Multi-panel verdict** (bindings/status + notice): segments
  `verdict/deterministic_status/deterministic_notice` project correctly onto
  the degraded plain text (including role-like source text inside the
  deterministic status line), all excluded; authorial empty as rendered.
- **HTML entities/tags**: fallback segment offsets map correctly across
  escaped markup/entities; authorial paragraph text preserved exactly (apart
  from normal quote/link cleanup in extraction); source excluded.
- **16+ chunks**: 17 entity-safe chunks all failing HTML deliver 17 plain
  chunks, every chunk has projected metadata with valid bounds, delivered texts
  exactly equal `visible_text` of each original chunk, all 17 authorial parts
  remain in order, no source/verdict/role leak.
- **Mixed fail/success chunks**: 17 chunks with alternating HTML success and
  plain fallback; every delivered chunk carries metadata; delivered texts
  exactly match original HTML chunks (success) or `visible_text` (fallback) in
  order; authorial first/last present; no leak.
- **Collector remains structural**: untagged raw degraded source row is treated
  as authorial (no plain-text source heuristic), while the same text with
  structured `kind="source"` is excluded; untagged natural prose/verdict words/
  near-match headings remain preserved; structured negative controls still
  fail formula/judge.
- **Prior structured provenance** confirmed unchanged: sender metadata through
  send/rich/edit/chunked, actual F01/F03/K01 session metadata and authorial-only
  judge input, checkup rich→plain fallback metadata, renderer
  verdict/authorial/source tags, no provenance spoofing from user/model text.

## edit_without_meta observation

The synthetic case where an untagged edit record replaces a previously
metadata-tagged message still retains the old entry delivery kind
(`edit_without_meta`). It is **non-blocking** for actual product paths:
product edits are summary-generator untagged edits, shop/video/progress
untagged edits, and factcheck/checkup do not edit their tagged deliveries.
No actual route edits a metadata-bearing message with untagged text, and
`edit_text_safe` with `DeliveryText` preserves/replaces metadata correctly.
The collector docstring/README could mention this edge more precisely, but it
is not a release blocker.

## Hygiene / prior PASS unchanged

- Worktree clean; branch pushed (`origin/feature/r06-personality-all-replies`
  == HEAD `566b4142...`); base `08a7af46d` ancestor; `git diff --check` clean;
  43 changed Python files compile with 0 errors; PERMsoc 0; owner prompt files
  0; initiative decision files 0; shop private-window/addressee files 0; no
  hardcoded test names/heuristics/reroll loop in product changes.
- `tests/test_r06_personality_all_replies.py`: **26 passed**.
- Independent matrix: **73 IDs / 231 runs / 231 PASS**.
- Independent `behavioral_eval.py`: honest `blocked_no_product_llm`, 72 unique
  samples; new design flags match structured provenance implementation.
- B1/B2 and prior PASS areas remain unchanged.

## Reproduce

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/R06-e7a271ee676b-6b8640db
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /scratch/r05-venv312/bin/python \
  /workspace/adminbot/evidence/review-source-inputs-r06/round4-recheck5/probe_recheck5_fallback.py "$PWD"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /scratch/r05-venv312/bin/python \
  /workspace/adminbot/evidence/review-source-inputs-r06/round4-recheck5/probe_recheck5_fallback_exact.py "$PWD"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /scratch/r05-venv312/bin/python \
  /workspace/adminbot/evidence/review-source-inputs-r06/round4-recheck5/probe_recheck5_extra.py "$PWD"
```

Raw logs: `raw_factcheck_fallback.json`, `raw_fallback5.json`,
`raw_extra5.json`, `raw_probe4.json`, `raw_pytest_r06.txt`,
`behavioral_check/`, `sim_check/`.
