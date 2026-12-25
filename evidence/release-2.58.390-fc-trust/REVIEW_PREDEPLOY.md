# Release 2.58.390 FC-TRUST-01 resume — independent predeploy review record

Reviewed candidate (exact deploy target): `bad649365e67471ae4e5c03080ac1e919cf7257b`
(branch `release/2.58.390`, tree `5ddafa396e4a4a67c1045a4f7dbeabbf5d8967f7`).
Production base / rollback: deployed `ab2b593493f696f68d4428effcf4dc09876a016c`
(2.58.389), release base deploy-evidence
`58faeb54c26427776b8c2d4135cf98453d986b98`.
Reviewed candidate products: product/test
`b5d1dda523413798a09799954b6c2e23e9d7e0a4` (on `a8147549e` evidence/map) and
independent round-3 review note `ca35a5cafbc12ee596a5fee8ecd6f4dce740d4f4`; the
release metadata/evidence commit `bad649365` adds only version metadata and
release evidence.

Independent Reviewer session `ses_d5517b584ffeBg0nHMRb5fgSVe`, read-only review
of reviewed candidate `a8147549ef683afa8c1da989d1f6d4737325f9cb` with
independent non-authoring executor checks:
**Verdict: READY_TO_SHIP.** Blocking findings: none.
**Visual-quality:** passed for `admin web UI — temporal factcheck run
detail/aggregate panel and claim trace`.
Record: `plans/features/fc-trust-01/evidence/resume-2026-12-25/review-2026-12-25/independent-review-2026-12-25.md`.

## Confirmed scope

- FC-TRUST-01 resume slice on production 2.58.389 base:
  - FCT-902/trace: durable `claim_trace` anchors in `stage_trace`
    (`target → claim_id → query → candidate → fetched passage → semantic
    relation → evidence_id → part verdict → final verdict → Writer payload
    anchors → delivered text`); digest/sizes/anchors/codes, allowed queries and
    candidate/fetched URLs stored; raw claim (digest/length only), Writer
    payload, rationale/quote and prompts not stored; secret-like values masked
    on write.
  - FCT-901/aggregate: existing summary/UI exposes coverage, providers and
    failure reasons, opened/read pages, accepted/rejected evidence with
    reasons/roles, Writer blocks, latency, actual model usage per stage when
    measured; missing signal stays `null` / not measured.
  - FCT-903/counters: ten counters/shares derived from durable
    run/evidence/event data; real `media_partial` signal from
    `unverified_media`; `entity_collision` honestly `null`.
  - FCT-905/audit redaction: shared `services/audit_redaction.py` reuses
    existing R17 maskers at run/evidence/stage write, full run/evidence API
    read and external search boundary; storage-level secret/private test
    added.
  - UI: compact verification chain and evidence fields in temporal factcheck
    summary/modal; rendered summary wrap/labels/320px trace fixes
    (`4b1e4ac0b`) and humanized aggregate reason labels with neutral fallback
    `другая причина` (`b5d1dda52`).
- No schema/DDL changes (schema remains v68; `services/database.py` change is
  redaction and `stage_trace.extra` only). No owner prompts, Personality
  Core/Style/Expression, settings, tariffs, PERMsoc, AGENTS or version-product
  logic changes; product diff vs 2.58.389 base limited to reviewed FC-TRUST
  files plus version metadata/evidence.

## Independent checks confirmed

- Focused FC-TRUST suite (6 files): **55 passed, 7 skipped, 2 warnings**.
- Targeted JS pytest `-k fc_trust_observability_labels`: **1 passed**.
- `node --check web/app.js`: OK; JS label and temporal UI tests OK
  (`FC-TRUST-OBSERVABILITY-LABELS-OK`, `MCA20-TEMPORAL-UI-OK`).
- Release manifest + R04-04 QRNG matrix tests: **49 passed**.
- Full `tests/test_webapp_js_unit.py`: **12 failed, 45 passed** — unchanged
  documented pre-existing baseline; new FC-TRUST JS test passes.
- Version contract OK; param registry CHECK OK (`768 == REGISTRY`);
  compileall + `git diff --check` OK; protected paths diff vs base 0.
- Label coverage probe: 24 part-reason + 8 provider-failure codes mapped, raw
  leaks none, unknown fallback asserted.
- Playwright render at 1440x900, 390x844, 320x568: 0 console/page errors,
  aggregate 0 raw enum keys, pre-wrap computed, trace
  `scrollWidth == clientWidth` (320: 276/276), modal in viewport.

## Nonblocking observations / honest limitations

- Trace diagnostics mode keeps technical status codes (`verified`, `ok/error`,
  `rate_limited`, `direct/indirect`, stage names) in global-admin diagnostics
  alongside human labels.
- Live providers/keys, live Telegram and full cross-subsystem regression remain
  outside this slice: FCT-175/FCT-223/FCT-224 stay PENDING in the FC-TRUST map;
  FCT-901/902/903/905 remain REVIEW; `entity_collision` stays `null`.
- Pre-existing 12 JS unit baseline failures are unchanged and outside this
  release delta.
- Existing `<material_author>` behavior in prompt R1 noted for backlog.

## Rollback

Code-only rollback target: production 2.58.389
`ab2b593493f696f68d4428effcf4dc09876a016c` (schema unchanged v68, no data
migration/downgrade); previous base 2.58.388
`47aae425097ec22ed9a3a428ad1f891c8c982e87`.
