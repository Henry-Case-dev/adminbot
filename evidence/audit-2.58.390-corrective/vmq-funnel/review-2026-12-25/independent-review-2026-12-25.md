# Independent review — AUDIT-390-VMQ-FUNNEL (2026-12-25)

Task: `AUDIT-390-VMQ-FUNNEL` (P1, owner audit 2026-12-25 §3).
Reviewed candidate (frozen): `7bc2487c4e1019acb0673bf35f2714f282ed830c`
(product/tests `bf6dcc52951222045422a5db3bff5f913d9e0f93` + evidence; base
production 2.58.390 release evidence
`69676d2b273f499c3a795a53ac79a9998b2e0b68`, product `bad649365`).
Owner source: `plans/owner_inputs/2026-12-25-audit-release-2.58.386-390.md` §3.

Reviewer verdict: **READY_TO_SHIP**, no blocking findings. Independent
non-authoring executor checks retained under `checks/` (S-03 suite 12 passed;
focused batch 185 passed / 1 pre-existing unrelated baseline failure
`test_build_snapshot_contains_random_block` reproduced on base 69676d2b;
status/QRNG 50 passed; probes independently reproduced pre-fix 2/1=2.0 (200%)
-> post-fix 1/1=1.0 with separate inconsistent; cross-chat conflict row
immutability; duplicates/reverse/retention/scope verified).

Fixes: cross-chat `operation_id` conflict returns False before mutating the
existing row (event remains in `mca_events` for its own chat; no phantom run);
global operation identity traced through UUID draw/job/correlation ids;
conversion `persisted_or_published` computed over the accepted run set for
both numerator and denominator (no clamping); additive
`inconsistent.persisted_without_accepted` recomputed after late events;
additive `inconsistent` in disabled/unavailable status shapes. No schema/DDL
change (v68); no protected prompt/personality/Style/Expression/settings/
tariffs/PERMsoc/requirements-map changes.

Nonblocking observations: no separate durable conflict counter after event
retention (warning log only; first row untouched); monotonic OR stage flags
preserved from S-03; legacy `chat_id NULL` rows not created by normal handler;
some minimal degraded `random_source_snapshot` outer shapes unchanged without
`counts`/`inconsistent`. Production deployment is handled by the next release
integration task; verification is synthetic SQLite/production handlers, no
live production/LLM/QRNG.
