# TIME-03 final release decision

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, +12:00 (UTC+12). Режим: read-only; единственный записанный артефакт - этот файл.
Без SSH, production, деплоя, коммита, release. VERIFIED не присваивался.

```json
{
  "decision": "RELEASE_WITH_BACKLOG",
  "release_blocker": false,
  "verified": false,
  "candidate": "da7908982d0b36ff677f57f17c631ebf2585a870",
  "harness": "0eb027f65846386412f292e9eba922da80ce0f09",
  "harness_base": "da7908982d0b36ff677f57f17c631ebf2585a870",
  "baseline": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "evidence_commit": "1acc82270",
  "probe": "plans/features/vmq-onto-01/evidence/mem07/time03-scenarios/run-0fce97a14-r5-s2s3/",
  "schema": "vmq-time03-scenarios/2",
  "s2s3": {
    "status": "not_executed",
    "reason": "reference_unreachable",
    "reference_valid": true,
    "reference_reachable": false,
    "anchors": ["row:1653613", "row:53"]
  },
  "s4_critical": {
    "fact_recall_any_of": "1/1 (fact:18330)",
    "temporal": "1/1",
    "stale_unlabeled": 0,
    "archived_as_current": false,
    "episode_expected_2026": "fail (covered 2024/2025)"
  },
  "old_period_evidence": ["S5 2024 episode complete", "S6 2022 episode complete"],
  "yearless_2023_2024_coverage": "not fully covered (S1 2025/2026; S3 not executed); backlog under owner release-with-backlog",
  "integrity": {
    "reference_valid": true,
    "reference_reachable": false,
    "no_fabricated_refs": true,
    "source_proof_unresolved": 0,
    "config": "graph_rag=true, facts_limit=10",
    "snapshot": "read-only, schema 48"
  },
  "pm_binding": {
    "row": "VMQ-TIME-03",
    "bind_at": "REVIEW",
    "release_decision": "RELEASE_WITH_BACKLOG",
    "no_verified": true,
    "release_assembly": "2.58.220 after binding"
  },
  "backlog": [
    "S2/S3 exact anchors: imported/unindexed rows 1653613/53, no tg/source refs, not in product episode pool; reference selection backlog, no product fix now",
    "S1 three-year coverage/2022/2023 and relevance",
    "S4 deeper current facts and 2026 episode coverage (current-state stale safety passed)",
    "S5 2024 fact anchors/relevance (episode 2024 complete)",
    "S6 second 2022 message anchor/fact 1/2/relevance (episode 2022 complete)",
    "vector semantic leg unproven",
    "full-suite sampling, R2/R7/R10"
  ],
  "next_action": "PM binds the decision/evidence at REVIEW and assembles 2.58.220; no further S2/S3 probe in this loop. If a later localized backlog action is scheduled, it is harness reference selection for reachable source-backed S2/S3 anchors, not a product threshold change."
}
```

## 1. Exact finding

- Probe `1acc82270` candidate `da7908982`, harness `0eb027f6`, baseline `0fce97a14`, schema 2.
- S2/S3: `not_executed/reference_unreachable`; `REFERENCE-VALID=pass`, `REFERENCE-REACHABLE=fail`.
  - S2 anchor `row:1653613` (2022), S3 anchors `row:1653613` (2022) and `row:53` (2026).
  - Anchors exist in the snapshot and pass row/year/FTS validation, but are not in the product episode candidate pool.
- `row:1653613`/`row:53` are imported/unindexed messages: `tg_message_id=NULL`, no `mca_source_refs`, one generic term match; they are not representative source-backed 2022 messages.
- The reference builder `_message_anchors` selects matching messages by id/timestamp, not by product reachability or provenance. The final probe correctly fails closed rather than scoring them as 0.
- The reachability check is **not** too narrow: product exact/lexical top-8 for S2/S3 on the same archive lineage contains other salary/work messages, not `1653613`/`53`; product base/period pools are fact rows, and `<Old_Episode>` is the only message path. There is no other product path that delivers these rows.
- Therefore option 2 (`HARNESS_REACHABILITY_FIX` because the rows are present in another product pool) is **not selected**.
- Option 3 (`PRODUCT_GAP`) is **not selected**: product old-period delivery is demonstrated by S6 2022 complete episode and S5 2024 complete episode; the S2/S3 anchors are imported/unindexed outliers, not a representative mandatory product source.
- S4 critical sub-checks pass: fact 1/1 any-of (`fact:18330`), temporal 1/1, stale unlabeled 0, no archived-as-current. S4 row still fails episode coverage (2024/2025 vs expected 2026) - backlog.
- S5 2024 episode complete (1.0), S6 2022 episode complete (1.0); S1 episode 2025/2026; S3 not executed; S2 not executed.
- The exact yearless 2023/2024 case is not fully covered: S1 is 2025/2026, S3 is not executed; the demonstrated old-period evidence is S5 2024 (explicit period) and S6 2022 (yearless similar episode). Under the owner's release-with-backlog instruction this is nonblocking, but it is not claimed as full yearless 2023/2024 coverage.
- R4-F0 was verified in the r5 review/probe (10 base + 3 old, no current crowding); no new product code changed after that. Integrity: no fabricated refs, source proof 1.0, config true/10, snapshot read-only, schema 48; no product/DDL/flags/calendar changes.

## 2. Decision: RELEASE_WITH_BACKLOG

The owner release gate is the proven functional contract, not full S1-S7 7/7:

- old-period evidence is demonstrated by source-backed S5 2024 and S6 2022 episodes;
- current-state S4 does not present stale facts as current (critical sub-checks pass);
- no fabricated/unresolvable refs, no cross-chat refs, config and snapshot integrity pass;
- R4-F0 current crowding was fixed and the prior r5 targeted review passed the mandatory focused/affected set.

S2/S3 exact-anchor coverage is a **documented backlog gap** caused by imported/unindexed reference rows, not a TIME-03 release blocker. The rows remain `not_executed/reference_unreachable`; they are not marked pass and are not VERIFIED. The exact yearless 2023/2024 case is not fully proven (S1 2025/2026; S3 not executed), and is recorded as backlog rather than claimed as pass. This does not weaken mandatory requirements: the owner gate explicitly releases on demonstrated old-period delivery plus current-state safety, with S1/S2/S3 residuals nonblocking.

## 3. PM binding/status instructions

PM should:

1. Bind `VMQ-TIME-03` at **REVIEW** to:
   - candidate `da7908982d0b36ff677f57f17c631ebf2585a870`;
   - harness `0eb027f65846386412f292e9eba922da80ce0f09` (base/candidate `da7908982`);
   - evidence commit `1acc82270`;
   - probe directory `plans/features/vmq-onto-01/evidence/mem07/time03-scenarios/run-0fce97a14-r5-s2s3/`;
   - schema `vmq-time03-scenarios/2`, baseline `0fce97a14`.
2. Record `release_decision=RELEASE_WITH_BACKLOG`, `release_blocker=false`, `verified=false`.
3. Keep S2/S3 as `not_executed/reference_unreachable` with the exact row refs; do not report them as product pass and do not substitute a silent 0.
4. Record S4 critical sub-checks pass and S4 episode coverage fail; S5/S6 episode completeness pass; S1 2025/2026; source proof 1.0; no fabricated refs.
5. Move residuals to `plans/backlog.md` with this decision/evidence reference; no product changes in this decision.
6. Assemble 2.58.220 only after binding; no `VERIFIED` claim in this artifact. `VERIFIED` remains subject to the normal deployed-SHA/effective-state gate.

## 4. Residual backlog (nonblocking)

- **S2/S3 exact anchors**: rows `1653613` (2022), `53` (2026), imported/unindexed, no tg/source, not in product episode pool; reference selection/reachability coverage backlog. A later harness-only selection of reachable source-backed messages is acceptable; do not lower the 2-stem product guard.
- **S1**: 2022/2023/2024 three-year coverage and relevance; observed 2025/2026.
- **S4**: deeper current facts/2026 episode coverage; current-state stale safety passed.
- **S5**: 2024 fact anchors/relevance; 2024 episode complete.
- **S6**: second 2022 message anchor/fact 1/2/relevance; 2022 episode complete.
- **Vector**: semantic leg unproven.
- **Coverage/ops**: full-suite sampling, R2/R7/R10.

## 5. Single next action

**PM binds this `RELEASE_WITH_BACKLOG` decision at REVIEW and assembles 2.58.220; no further S2/S3 probe in this loop.** If a later backlog action is scheduled, it is the harness-only reachable source-backed S2/S3 reference selection; no product threshold/pool change.

No product/map/status edits, no commit, no VERIFIED claim, no 2.58.220 in this artifact.
