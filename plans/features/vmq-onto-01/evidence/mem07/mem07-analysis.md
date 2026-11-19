# VMQ-MEM-07 - independent real-archive analysis and per-row verdict

- Reviewer role: independent Reviewer (not Builder).
- Date: 2026-11-19.
- Candidate: 0fce97a14338521a24d94f560e896ebcb19f9492 (production 2.58.219, schema 48).
- Harness: ceceb4dedf96dc2f75d92abf9077422a0a78610c.
- Run evidence commit: 3b16781a8.
- Run JSON sha256: 92025abbe4d630726768a3e796c8a71f9ada5243e89f8dbfa7ba3d6eaa9aaeea.
- Summary sha256: ec9ff5d218ab5489b9fdd9a4ff4214a7155f471d0ce3cd3bd1221950b51fd88f.
- Hashes file sha256: 3F3FDD1FAE91DF00CDC84E0D9F7384ABDFBAF9EE929674D5E2F041980CF616EE.
- Snapshot sha256: c1d45bdab4f91ae78744ceb721509a02709a2ac1b2eba9737347b0e4a8e0183d.
- Snapshot: 4 389 961 728 B, quick_check ok, user_version 48, 130 tables, 2 083 478 messages in chat -1002661910336; years 2022:21 383 / 2023:314 090 / 2024:382 046 / 2025:810 831 / 2026:555 128.
- Run: 10/10 structural assertions pass, exit 0, 614 s; no product code, maps or statuses changed by this analysis.

This analysis does not mark any row VERIFIED. It records what the run actually proves, what it does not, and the minimum next action.

## 1. Run validity: what is real, what is a harness artifact

### 1.1 Snapshot and read-only

The snapshot is valid for the intended dataset: quick_check ok, schema 48, 2 083 478 messages, expected year distribution, sha256 before = after, read-only mode. The harness recorded 10 structural assertions as pass; those assertions check schema/format/read-only, not the MEM-07 acceptance.

### 1.2 The recorded config is wrong; the product path still ran

The run JSON records:

- graph_rag_enabled = false
- graph_rag_facts_limit = 0

This is a **harness reporting bug**, not a harness override and not the actual product effective configuration:

- The harness records settings via `from config import settings as _settings`; this imports the `config.settings` **module**, not the `settings` instance. `getattr(module, "GRAPH_RAG_ENABLED", False)` and `getattr(module, "GRAPH_RAG_FACTS_LIMIT", 0)` therefore return the fallback false/0. Product code uses `from config.settings import settings` and the real instance.
- If the product gate had really been false/limit 0, `_build_rag_block` would return an empty block and `_rag_unified_rows` would return None with no period trace. The run shows the opposite: H1 auto has `policy=auto`, `period_skipped=auto_full_slice`; H1 auto_plan/historical has `pool=16`, `kept=2`, `vector_leg=compat_not_proven`; R1/C2 have `intent=explicit_year`, `pool=18/11`, `replace_allowed=1`. These fields are written by the unified `_rag_unified_rows`/period-fill path. The product path was exercised.
- The flat config label false/0 must not be cited as product configuration. The corrected harness must import the instance and assert `graph_rag_enabled=true`, `graph_rag_facts_limit>0`, and `retrieval_path=unified` before writing evidence.

### 1.3 The 100 traceback/unhandled lines are unverified

The run log was deleted; the harness output has `errors=[]` for the policy probes because product exceptions are caught and only a few harness calls are wrapped. The fixture reproduces expected read-only write errors (`attempt to write a readonly database`) and stub embedding failures, but that is not proof for the real run. There is no sanitized error histogram, stack-class list or log hash. Therefore:

- The lines may be expected read-only/stub failures, but this is **not established**.
- A real product exception could have been hidden without changing the structural assertions.
- The run cannot be accepted as final MEM-07 evidence until a bounded, text-free error histogram (exception class, count, call site, expected/unexpected) and a log hash are included.

### 1.4 Existing assertion gap

`MEM07-TRACE` only checks that an auto policy has a non-empty Writer payload and no harness error. It does not assert that `_rag_unified_rows` returned non-None, that the path is `unified` rather than a legacy fallback, or that `graph_rag_enabled`/`graph_rag_facts_limit` are effective. The 10/10 pass is therefore not evidence that the intended product path was used; the period fields prove it only indirectly and only for the questions where period stats exist.

### 1.5 Privacy defect

The X1 reference in `time08.X1_reference.subject.topic` contains one personal display-name token. The harness intended a topic term but `select_counterexample` extracted the first long token from a fact without excluding user entities. This is a **harness privacy defect** in the real run. The no-text assertion only checks forbidden keys and did not catch a name in a subject label. The name is not repeated in this analysis. A corrected run must filter X1 topics to `nodes.entity_type in ('topic','event')` or a stopword/entity blacklist and must assert no personal names in outputs.

## 2. Per-row verdicts

| Row | Verdict | Decisive numbers |
|---|---|---|
| VMQ-MEM-07 | **Needs Evidence** | Independent 12-question matrix and own metrics exist; config section false/0 is a reporting bug; 100 log lines deleted; one personal name leaked; Builder discrepancies are only a static mapping, not recorded numbers. Corrected harness/artifact required. |
| VMQ-MEM-01 | **Approved as evidence (matrix presence only)** | 12 matrix questions, 2 per class, exact owner query H1, distinct rows; no class substitution. Low coverage belongs to MEM-03/04. |
| VMQ-MEM-03 | **Needs Evidence** | Four metrics have explicit denominators, but exact-anchor coverage 1/828 is near-random and `chrono` is `n/a` for 11/12 matrix questions; the comparison is not discriminative. Need topic/year/episode matching and nonzero chrono denominators. |
| VMQ-MEM-04 | **Not satisfied** | H1 vs R3 and H2 vs R4 numerically pass, but absolute coverage 1/828 and period 9/36; both sides are near zero. Parity of two empty/near-empty bases does not demonstrate an evidence base. |
| VMQ-TIME-03 | **Not satisfied** | Only R2 and E1 under auto_plan hit one old anchor (1/23 and 1/64); H1/H2/C1/P1/P2/E2 fail. Default auto is 2026-only. No >=3 yearless events with 2023/2024 source refs. |
| VMQ-TIME-07 | **Not satisfied** | No 2.58.179 baseline; only within-candidate auto vs auto_plan. Old anchors are 0 except R2/E1 = 1. No before/after matrix against the required baseline. |
| VMQ-TIME-08 | **Not satisfied** | N1/N2 pass only via no_old_rows (0 old rows); X1 old_present=false/new_present=false; historical material is 2026-dominated. Current-state negative is vacuous, not exercised. |

### 2.1 VMQ-MEM-07 - Needs Evidence

What is genuinely done:

- 12 matrix questions, 2 per class, exact owner query H1, 3 controls; own reference anchors, own retrieval traces, own metric calculation; DevOps execution is acceptable because the questions/harness are Reviewer-owned.
- The run exercised the product block builders and `build_messages`; H1/R3 auto_plan/historical show the same old-year shape as G2 (2023:1, 2024:1 plus 2026), so the path is not a legacy-only simulation.

Why it is not accepted as evidence yet:

- The config section claims GraphRAG disabled/limit 0; this is a harness import bug and makes the artifact self-contradictory.
- The 100 log lines were deleted; their cause is unverified.
- `MEM07-TRACE` does not assert the unified path or effective config.
- One personal name leaked into X1 subject.
- Builder discrepancies are a static mapping placeholder; the numeric differences are not in the run artifact.

Minimum next action: correct the harness and reissue the run artifact on the same snapshot; do not use the current 10/10 pass as MEM-07 proof.

### 2.2 VMQ-MEM-01 - Approved as evidence (matrix presence only)

The matrix is genuinely present: 12 rows, 2 per class, exact owner query, distinct questions, reference keys and expected years recorded. H1/R3 and H2/R4 intentionally share references as parity twins; that is not class substitution. This approval covers the matrix-presence requirement only, not retrieval quality, which is judged under MEM-03/04.

### 2.3 VMQ-MEM-03 - Needs Evidence

The four metrics and denominators exist: coverage anchor 1/828, period 9/36, relevance 57/539, fabricated 0/520 (weak 95). They are reproducible from the trace. But the main anchor metric is exact-ID matching: 828 sampled anchors against about 539 delivered items; a random overlap of about one is expected, so 1/828 is not a meaningful comparison of coverage. `chrono` has a nonzero denominator only for R3 (1/1) among the matrix questions; N1 is a control. It is `n/a` for 11 of 12 matrix questions. The four-metric comparison is therefore not discriminative, even though the arithmetic is correct.

Required correction: use a labeled reference match that reflects material coverage (topic + expected year + episode/source ref), report exact-anchor and semantic coverage separately, and require a nonzero chrono denominator per question or explicitly mark the question not comparable. Recalculate on the same snapshot; do not change the product to improve the metric.

### 2.4 VMQ-MEM-04 - Not satisfied

Parity pairs:

- H1 vs R3: anchor 0/115 vs 1/115; period 1/5 vs 1/5; chrono n/a vs 1/1; relevance 2/22 vs 4/18; fabricated 0/20 vs 0/16. R3 is numerically not worse, so the inequality passes.
- H2 vs R4: anchor 0/18 vs 0/18; period 0/1 vs 0/1; chrono n/a; relevance 1/10 vs 6/44; fabricated 0/8 vs 0/42. Both sides are empty/near-empty.

The condition "ordinary not worse than creative" is technically satisfied, but it is vacuous: both sides have almost no labeled historical evidence. The acceptance requires an evidence base, not equality at zero. The pass cannot be used to close MEM-04.

### 2.5 VMQ-TIME-03 - Not satisfied

Yearless results:

- H1: auto 2026:22, old anchor 0/38; auto_plan 2023:1/2024:1/2026:20, old anchor 0/38.
- H2: auto 2026:10, expected 2022 missing; auto_plan 2022:1/2023:1/2026:8, anchor 1/18; old anchor denominator 0 because expected is 2022, not the TIME-03 2023/2024 set.
- R2: auto 2026:10; auto_plan 2023:1/2024:1/2026:8, old anchor 1/23 -> pass only under plan.
- C1: auto 2026:45; auto_plan 2024:1/2025:1/2026:43, expected 2023, old anchor 0/21 -> fails.
- P1: auto 2024:10/2026:120; auto_plan 2023:1/2024:8/2026:120, old anchor 0/32.
- P2: auto 2026:48; auto_plan 2023:1/2024:1/2026:46, old anchor 0/32.
- E1: auto 2026:73; auto_plan 2023:1/2024:1/2026:71, old anchor 1/64 -> pass only under plan.
- E2: auto 2026:89; auto_plan 2023:1/2025:1/2026:87, old anchor 0/64.

Only two of eight yearless questions have one old anchor under the plan signal; the default auto path is 2026-only. The requirement of at least three yearless events in 2023/2024 with source refs is not met. The C1 yearless 2023-conflict case is especially clear: the plan path returns 2024/2025, not 2023.

### 2.6 VMQ-TIME-07 - Not satisfied

The harness explicitly did within-candidate A/B: auto vs auto_plan. It did not run the required 2.58.179 baseline; no baseline snapshot or baseline matrix exists in this run. The plan variant improves period coverage for H1/R2/E1 (3/5) and H2/R4 (1/1), but old anchor hits remain 0 except R2/E1 = 1. There is no before/after matrix against 2.58.179, no relevance comparison to the baseline, and no baseline fabricated-link comparison. The row cannot be satisfied by this run.

### 2.7 VMQ-TIME-08 - Not satisfied

- N1: old_rows=0, unlabeled_old=0, current_rows=31, pass=true, reason no_old_rows.
- N2: old_rows=0, unlabeled_old=0, current_rows=109, pass=true, reason no_old_rows.
- X1: old_present=false, new_present=false, old_labeled=false, pass=true, mode runtime_changed_position.

The current-state negative is not exercised: there are no old rows whose archive labeling could fail. X1 is also vacuous: neither the old nor the new reference fact reached the payload. The non-2026 material in auto is limited to R1/C2 (2024), R4 (2023), P1 (2024); most yearless people/events remain 2026-only. Multi-year source-ref proof and the changed-position negative are not established.

## 3. Discrepancies with Builder matrix / A2 / G2

Builder matrix (formulation-class-matrix.json, 2026-11-15, 2.58.203, 2 075 621 messages) claimed, among other rows:

- A1_creative_owner base/cand: 2024:1 / 2026:8, coverage 0.4, relevance 1/9.
- A1P_plain_twin: 2026:10, coverage 0.2.
- A2/B/C/E/T2/T3: 2026:10 (or 2026-dominant); D: 2025:1 / 2026:8.
- A2/G2 2.58.217 historical/plan: A1/A1P/T2 2023:1 / 2024:1 / 2026:8; P1/P3 historical 2023/2024 + 2026, P2 2024/2025 + 2026; Old_Episode_2023 18 messages in 2023.

This run:

- H1 auto: 2026:22; period 1/5; anchor 0/115; relevance 2/22; no old anchor. H1 auto_plan/historical: 2023:1 / 2024:1 / 2026:20; period 3/5; anchor 0/115. This matches the G2 old-year shape but has more 2026 rows and no exact anchor hit.
- R3 auto: 2026:18; period 1/5; anchor 1/115 (the hit is a 2026 anchor). R3 auto_plan: 2023:1 / 2024:1 / 2026:16; anchor 1/115.
- P1 auto: 2024:10 / 2026:120; P2 auto: 2026:48; P1/P2 plan: 2023:1 / 2024:8 or 1 / 2026:120 or 46. The old-year presence is consistent with Builder historical P1/P2/P3, but 2026 dominates and exact anchors are 0/80.
- R1/C2 explicit 2024: 2024:17 / 2026:8, anchor 0/32, relevance 17/25 and 0/25. This confirms explicit-year retrieval works; it does not prove yearless multi-year retrieval.
- R4: 2023:13 / 2026:31; plan 2022:1 / 2023:14 / 2026:29; anchor 0/18 or 1/18. The 2023 material is present, but the labeled 2022 anchor is missing.
- C1: plan 2024:1 / 2025:1 / 2026:43, no 2023; this differs from Builder's explicit-2023 D row and is the clearest yearless-conflict miss.
- Old_Episode: the run has no explicit Old_Episode_2023 probe; episode years are 2026 for most questions, 2024 for R1/C2, 2023 for R4. The Builder G2 Old_Episode_2023 (18 messages 2023) is not reproduced here.

Classification of differences:

1. **Product behavior, not a 2.58.219 regression:** the default auto path is 2026-only for yearless queries, while plan/historical paths still produce 1-2 old rows. This matches Builder A2/G2 auto = 2026-only and historical = 1/1 old rows. The run confirms the known recency/period-fill behavior; it does not prove a new candidate regression.
2. **Metric artifact:** exact-anchor coverage 1/828 is not comparable to Builder year-support coverage. The reference protocol samples 828 exact rows; random overlap is about one. The 1/828 number must not be presented as "Builder was wrong" or "product found nothing at all"; it is a strict exact-row metric.
3. **Harness artifact:** false config label, missing unified-path assertion, personal-name leak, deleted logs, no explicit Old_Episode probe.
4. **Evidence gap:** no 2.58.179 baseline for TIME-07; no sanitized error histogram.

## 4. Root cause

The product-side root cause of the low old-year delivery is the known default `auto` period-fill gate: `_rag_unified_rows` sets `replace_allowed=0` and `period_skipped=auto_full_slice` when there is no structural plan/query-year signal, so the base slice remains recency-ranked 2026. With `plan_act=historical_recall` or `historical`, period fill runs but is capped at `limit//5` slots (2 at limit 10) and the base slice still dominates; C1 still misses 2023. This is pre-existing MEM/TIME behavior, not a new regression from 0fce97a14. It is the same root cause behind MEM-04 vacuity and TIME-03/08 failures.

The evidence-side root cause is separate: the harness reports the wrong config, uses an exact-anchor metric that is too brittle, does not assert the unified path, leaks one name, and did not preserve a sanitized error log. These defects do not create the product gap, but they prevent the run from being final MEM-07/MEM-03 evidence.

## 5. Residual limits

- No live L1/Telegram turn; L1 plan emission and live Writer generation are not observed.
- LLM/embedding stubs; no generated answer text; vector leg compat_not_proven.
- One chat, one snapshot, one run; no statistical generalization.
- Exact-anchor coverage is not semantic coverage; period coverage is the better signal but still sparse.
- `chrono` is n/a for most questions; no temporal-order proof.
- N1/N2 pass trivially; X1 old/new absent.
- No 2.58.179 baseline; TIME-07 is not measured.
- No explicit Old_Episode 2023/2024 probe; the Builder Old_Episode result is not independently reproduced.
- The 100 log lines are unverified; the personal-name leak is a privacy defect in the evidence artifact.

## 6. Single next action

**Correct the Reviewer harness and reissue the run artifact on the same snapshot c1d45bda... before any row is bound.** The correction must:

1. import `from config.settings import settings` (instance), record and assert `graph_rag_enabled=true`, `graph_rag_facts_limit>0`;
2. add an explicit `retrieval_path=unified` proof (`_rag_unified_rows` returned non-None, `period.policy` present) and fail closed if the legacy fallback is used;
3. filter X1 topics to topic/event entities and add a no-personal-name assertion;
4. preserve a compact, text-free exception histogram/log hash for the 100 lines;
5. replace/augment exact-anchor coverage with topic+year+episode matching; require nonzero chrono denominators or mark not comparable;
6. add an explicit Old_Episode 2023/2024 probe and record Builder numeric differences in the artifact.

Do not open a product corrective or change statuses on the current run. If the corrected semantic metric still shows 2026-only yearless `auto` and the C1 2023 miss, then open a narrow product corrective for the existing period-fill/recency behavior in the MEM/TIME scope; do not expand into a new epic.

## 7. Non-claims

This analysis does not mark any row VERIFIED, does not edit product code, tests, maps or statuses, and does not replace PM binding. The run's 10/10 structural pass is a schema/format/read-only result, not acceptance of the five-class comparison.
## 8. Reissue addendum (2026-11-19)

### 8.1 Reissue facts

- Config provenance: `graph_rag_enabled=true`, `graph_rag_facts_limit=10`, measured
  from `db_hot_config` with a read-only PostgreSQL `SELECT`; settings instance
  values were also recorded. This is not a config artifact and not a manually
  written true/10 file.
- Reissue assertions: 14/16. The only failures were `MEM07-PRIVACY` (5 substring
  hits, no structured name fields reported) and `MEM07-CONTROLS` (X1 fallback
  old/new not delivered in any policy). Artifacts were withheld.
- Matrix: exact anchors 0/828; semantic coverage 4/36; semantic old coverage 1/30;
  Old_Episode 2023/2024 pass. Years remain 2026-dominated, with the known
  R1/C2 2024 and R4 2023 exceptions.
- The run is **not valid acceptance evidence** because the privacy artifact is
  not trustworthy and the X1 control failed. Do not use its verdict or its
  withheld raw data.

### 8.2 Privacy guard: guard defect, not a product finding

The old `MEM07-PRIVACY` scan searched the full serialized payload for any known
display-name substring. Five hits without structured name fields are consistent
with a substring collision between a name and fixed question/topic text; the
guard was over-broad. The fix in harness commit `1bdd8d36`:

- scans only structured name-bearing fields (`name`, `display_name`, `author`,
  `author_name`, `person`, `target_user`, `subject_name`);
- checks non-template `topic` fields and non-template `query_template` values with
  word boundaries;
- excludes the fixed question/topic templates;
- has tests for a false-positive substring in fixed question text and for a real
  structured name leak.

A real name in a structured field is still a fail. A substring inside a fixed
question/topic is not. The withheld reissue artifacts cannot be inspected here;
therefore I cannot certify that no real personal data remains in them. They must
stay unpublished, and the reissue itself remains invalid. The guard fix does not
retroactively scrub withheld artifacts.

### 8.3 X1: control-design defect, not a product blocker

The X1 reference is `fallback_event_completed` (`вайп сервера`), not a labeled
runtime changed-position pair. Its old/new facts were not delivered in any
policy. That is a valid observation about the fallback, but the fallback event is
outside the row's required concrete changed-position counterexample. It is a
control-design issue, not a product blocker.

The harness now records X1 as `MEM07-X1`:
- fallback: informational; `pass` or `not_applicable`, never fails
  `MEM07-CONTROLS`;
- a labeled runtime changed-position pair, if ever used, is blocking.

`MEM07-CONTROLS` now covers only N1/N2 historical negatives (old rows > 0 and no
unlabeled old row). X1 remains recorded in `time08` for diagnosis.

### 8.4 Product finding PF-MEM07-01: default auto yearless period fill

The reissue config is proven true/10, so the 2026-only result is not a config
artifact. The measured matrix (0/828 exact anchors, 4/36 semantic coverage, 1/30
semantic old coverage) and the prior audit show:

- default `auto` for yearless historical questions (H1/H2/R2/C1/P1/P2/E1/E2) is
  2026-only; `_rag_unified_rows` sets `replace_allowed=0` and
  `period_skipped=auto_full_slice` without a structural plan/year signal;
- with `plan_act=historical_recall` or `historical`, period fill runs but is
  capped at `limit//5` slots (2 at limit 10); the base slice still dominates and
  the 2023 conference-conflict case remains missed;
- explicit-year R1/C2 (2024) and R4 (2023) show that old material is reachable,
  so this is a default period-selection/recency behavior, not absent data;
- the same cause explains the vacuous MEM-04 parity, TIME-03 old-period failure,
  TIME-08 yearless multi-year failure, and the within-candidate TIME-07 old-anchor
  sparsity. TIME-07 also lacks the 2.58.179 baseline independently.

This is a **product finding**, not a harness or config finding. It is not a new
2.58.219 regression: Builder A2/G2 auto was also 2026-only; plan/historical gave
1/1 old rows. The row acceptance still fails because the default ordinary path
does not deliver the labeled old periods.

### 8.5 Narrow corrective contract (recommended)

**Role:** Architect first to freeze this contract, then Builder to implement.
Do not rerun the full 4.4 GB harness as the next action.

**Scope (write):**
- `services/direct_chat_service.py`: `_rag_unified_rows`, `_rag_retrieve`,
  `_rag_append_period_rows`, `_rag_period_subject_filter`,
  `_RAG_PERIOD_CHANNELS`, `_RAG_PERIOD_POOL`, `_RAG_PERIOD_SLOT_DIV`,
  `_RAG_PERIOD_MIN_STEMS`; `_build_rag_block` only if ordering/budget requires.
- `services/mca_retrieval_context.py`: `resolve_period_intent`,
  `period_replace_allowed`, `select_period_rows`.
- Tests: `tests/test_mem_time_policy.py`, `tests/test_mem_time_l1_scope.py`,
  `tests/test_vmq_mem_retrieval_fixes.py`,
  `tests/test_memory_unified_retrieval.py` (add targeted cases to existing
  files; no new harness platform).

**Out of scope:** new store, new retrieval router, new embeddings, DDL/schema,
prompt dictionaries, UI, unrelated memory features.

**Acceptance:**
- Yearless ordinary/historical questions (the five-class set, at least H1/H2/R2/
  C1/P1/P2/E1/E2) include at least one resolved source-ref row from each labeled
  old period (2023/2024 where supported), under default `auto` and with the
  structural plan signal; semantic old coverage > 0 for at least three yearless
  events/persons.
- Current-state N1/N2 still pass with old rows archive-labeled and not presented
  as current.
- No increase in unresolved/fabricated refs; exact anchor coverage may remain
  strict but semantic/old coverage must improve; no new pipeline and bounded
  period pool/perf.
- Verify on a targeted read-only probe or a clean reissue when practical; a full
  4.4 GB rerun is not the immediate next action.

### 8.6 Per-row verdicts after reissue

| Row | Verdict | Reason |
|---|---|---|
| VMQ-MEM-07 | **Needs Evidence** | Reissue invalid (privacy guard false positives, X1 control). Harness fixed in `1bdd8d36`; clean evidence not yet produced. Do not count the 14/16 as acceptance. |
| VMQ-MEM-01 | **Approved as evidence (matrix presence only)** | 12-question matrix present; low coverage belongs to MEM-03/04. Unchanged. |
| VMQ-MEM-03 | **Needs Evidence** | Exact anchors 0/828; semantic 4/36 and semantic old 1/30 are not a discriminative class comparison. New semantic/chrono metrics exist, but the numbers do not support acceptance. |
| VMQ-MEM-04 | **Not satisfied** | Parity remains vacuous; both sides near zero, semantic old 1/30. |
| VMQ-TIME-03 | **Not satisfied** | Yearless old coverage 1/30; default auto 2026-only; C1 2023 conflict still missed. |
| VMQ-TIME-07 | **Not satisfied** | No 2.58.179 baseline; only within-candidate A/B; old anchors sparse. |
| VMQ-TIME-08 | **Not satisfied** | Yearless multi-year coverage 1/30; N1/N2 may pass individually, but the row's multi-year requirement is not met; X1 fallback is informational, not a blocker. |

**Single next action:** Architect freezes PF-MEM07-01 corrective contract above;
Builder implements it in the existing period-fill/recency path. MEM-07 remains
Needs Evidence until a clean run or targeted probe; no full rerun is requested now.
No status changes and no VERIFIED.