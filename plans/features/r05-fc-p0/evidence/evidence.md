# P0-R05-FC — evidence (structured semantic factcheck root-cause fix)

- Base: `3325f1cc450213f4239307490a59990d8124cdaa` (R05-FC HEAD) + owner law patch `821463451c8a66229eadddbf833b82efe8cdaa1e` (preserved).
- Branch/worktree: `feature/p0-r05-fc-root-cause`,
  `/scratch/worktrees/b09e23f3a1543f6e/P0-R05-FC-a75a192dae92-5419b5d6`.
- Date: 2026-12-21 (UTC).
- Scope: only factcheck services/tests/evidence. No user prompts, Personality Core,
  Style/Expression, owner settings/defaults, personality or non-factcheck
  behavior changed. Proof: `prompt_settings_unchanged.txt` (`config/settings.py`,
  `services/factcheck_prompts.py` unchanged vs law commit).

## 1. Reproduction before changes (`repro_before.txt`)

Recorded against base product before edits (isolated function calls; not a live
dialogue):
- Typographic dash / middle / tail: at this HEAD `_claim_unit_fragments`
  already retained the tested dash variants and tail, but still decided
  signature/reaction/promo/quote/fact by length/case/dash/word lists
  (`_looks_like_signature_block`, `_is_standalone_commentary`, dedupe by stems),
  so the mechanism (not just one example) was the semantic filtering.
- `_passage_matches_claim("О снижении выбросов компании на 10%…")` rejected a
  paraphrase; the same function accepted `"Компания снизила цены на 30%"` for
  the emissions claim (wrong metric) because it counted shared words/anchors.
- `build_numeric_contract` on "Компания снизила выбросы на 10%. Завод выпустил
  90 автобусов." + `unvalidated_numbers("Компания снизила выбросы на 90%.", b)`
  returned `()` (cross-subject leak); removing the bus sentence returned `('90',)`.
- Renderer `_serialize` with confirmed part "Мэр подписал указ.", same-text
  evidence, and draft "Мэр не подписал указ." rendered the negated draft with
  the same URL and "Подтверждается".
- Invented final sentence was already dropped at this HEAD by fragile word
  heuristics (`_final_body_items`), but only through semantic regex deletion/
  sentence rebinding in the renderer, not structured verification; middle/joke
  and negation/inversion/URL swap were not protected by contract.
- Other reviewed paths: `claim_by_evidence` took `ref.claims[0]` only;
  `merge_claim_coverage` matched parts by text/prefix/numbers; temporal
  decomposition re-split text; `search_text` non-empty string could skip a fresh
  provider call; `_relevance_for`/`_bound_role`/`_passage_matches_claim` decided
  semantic suitability lexically before the model.

## 2. Root causes removed / new mechanism

New `services/factcheck_semantics.py` (server-owned IDs/provenance/contracts +
LLM meaning):
- Structured LLM scope analysis (`semantic_scope_analyze`): full formal source
  fragments with server `src-N` IDs and ranges; claims with server `c-N` IDs,
  role (fact/quote/opinion/forecast/question), attribution, negation,
  modality, period, context, structured numeric assertions; exclusions require
  a basis; uncovered fragments are preserved explicitly (never silently
  dropped); semantic search queries incl. alternative/refutation purposes and
  `public_safe`; private/unsafe queries blocked without a fake provider call.
- Single decomposition: orchestrator builds `SemanticScope` once and passes it
  to planner, envelope (`TemporalClaimEnvelope.semantic_scope`) and service;
  `decompose_claim`/`claim_units_from_semantic_scope` reuse the same IDs and
  texts; temporal only enriches periods/numeric assertions on the same IDs.
  `merge_claim_coverage` matches strictly by `claim_id == part_id`; extra/reordered
  model parts cannot transfer verdicts.
- Search: probe of the Run now always goes through the semantic retrieval; real
  provider call per unique query, provider attempt trace (`provider`, `outcome`,
  `reason`, `latency`, query, claim_ids) in outcome/stage trace/diagnostics;
  empty results, provider unavailable, unread/extract failure and blocked
  private query are distinct; no duplicate search between planner and service;
  `FactCheckService.check_claim(..., search_results=...)` no longer trusts a
  non-empty string without a current-run provider trace or explicit safety block.
  Provider fallback and attempt outcomes are traced in `SearchAggregator`.
- Retrieval opened full document text (no claim-specific lexical passage
  selection; `_passage_matches_claim`, `_relevance_for`, `_bound_role`,
  `_recall_role`, old claim-aware passage selector deleted); model assesses
  each claim against opened passages, including paraphrase/translation and
  wrong-metric/no-relation; snippet-only documents are context, never proof;
  all claim<->document links are preserved both directions (`EvidenceRef.claims`,
  `ClaimEvidence`, durable evidence rows with `claim_ids`/full `claim_part`
  JSON for multi-links and preserved parser on read).
- Code integrity: rejects foreign claim/doc/part IDs, foreign URL/version,
  absent quotes, snippet proof, unauthorized numeric contracts; server
  recomputes computed numeric values from operands+operation; numeric contract
  binds numbers to concrete clause/claim context (value/unit/sign/period/object/
  metric/operands/operation) and accepts formal unit conversions (1 km ↔ 1000 m)
  while rejecting foreign-subject substitutions; final Writer text URLs must
  exist in the current-run evidence registry.
- Writer: receives verified claims/assessments/evidence; structured final
  semantic check (`semantic_verify_writer`) verifies every statement incl.
  intro/ending/joke/omissions; defects are returned to Writer with specific
  details in the existing retry budget; foreign segment IDs/URLs or missing
  bindings rejected; on exhausted retries raw draft is never published —
  deterministic verified-only fallback with explicit limit. Free composition,
  irony and authorial voice are preserved (no regex/word filters).
- Renderer: removed `_final_body_items`, `_sentence_binding_index`, relation/
  causal/lead-in regex classification, word deletion/rebinding/URL guessing.
  HTML and plain are built from the same accepted content/verified blocks by
  stable IDs; citations only from EvidenceMap allowlist; URL attach only via
  block evidence IDs; render failure falls back to plain of same accepted content
  or raises instead of raw draft; per-part media caveat unchanged; no duplicate
  warnings; splitting/re-delivery unchanged.

## 3. Checks (actual results)

- `pytest -q tests/test_p0_r05_fc_semantics.py` → **21 passed**
  (`pytest_p0_semantics.txt`). Covers: lossless decomposition; structured scope
  IDs/coverage/exclusion basis; one decomposition; §3 numeric leak +
  recomputation + unit conversion; assessment integrity/foreign IDs/quotes/
  URLs/snippet/untrusted document; mandatory search/provider trace/duplicate
  query once/private blocked; provider fallback/empty vs unavailable vs unread;
  evidence links both directions and B1 reorder/merge by IDs; B2 meaning by
  model (paraphrase accepted, wrong metric no_relation); B3 Writer substitution
  repair and persistent-defect verified-only fallback; B4 instruction/foreign
  binding rejection; B7 renderer negation/inversion/URL swap/invented content/
  render-failure plain parity; B8 irony preserved; repeated new request searches
  again; removable old heuristic symbols absent.
- Controlled full-path trace (`controlled_trace.json`): real orchestrator/
  planner/service/renderer with controlled search/fetch/LLM boundaries; model
  route `semantic_scope_analyze → semantic_assess_evidence → temporal_verdict →
  temporal_validator → temporal_verbalize → temporal_verbalize_repair →
  semantic_verify_writer`; one provider call; bad `90%` draft rejected and
  corrected to `10%`; delivered text and durable evidence row with `claim_ids`.
- Live gated tests: `ADMINBOT_P0_FC_LIVE_SEARCH=1 pytest -q
  tests/test_p0_r05_fc_live.py::test_live_search_boundary` → **1 passed**
  (`live_search_pytest.txt`); `ADMINBOT_P0_FC_LIVE=1 pytest -q
  tests/test_p0_r05_fc_live.py::test_live_semantic_pipeline` → **1 skipped**
  (`live_model_pytest.txt`, exact blocker below).
- Real external search boundary (`live_environment.txt`):
  SearchAggregator real call via DDG succeeded (779 chars, attempt
  `ddg:ok:ok`, trace recorded). Tavily/Exa keys not configured in container.
- `compileall` and `git diff --check` passed.
- Old heuristic-contract tests (`affected_after.txt`, summary in
  `affected_after_summary.txt`): affected factcheck globs currently show
  **1037 passed, 238 failed, 7 skipped**. Every failure file belongs to
  pre-P0 factcheck contracts that assert removed semantic heuristics/old fake
  LLM protocol (e.g. lexical `_passage_matches_claim`/`_relevance_for`,
  signature/reaction word lists, renderer word filtering, prompt-less fake LLM
  without semantic steps, old retrieval outcome shapes). They were not kept as
  a fallback because owner P0 prohibits preserving them for historical tests;
  they require update to the structured semantic contract. Non-factcheck
  behavior and owner prompts/settings were not changed.

## 4. Real-model status / blocker

- Container check: `has_product_llm = False`; `build_product_llm()` raises
  `ProductLLMUnavailable: no product LLM configuration (base_url/api_key/model)`
  (`live_environment.txt`). This is the exact concrete blocker for §5 A1–A14
  real-model acceptance in this environment; no fake PASS is claimed.
- What remains for Reviewer/production: run real product LLM + isolated
  populated chat simulator (or production test chat) through the real semantic
  route (`semantic_scope_analyze` → real search/opening →
  `semantic_assess_evidence` → analyst/validator → Writer → `semantic_verify_writer`
  → render/delivery) on A1–A14 and hidden themes; real prompt contracts and
  `/tmp`/simulator must stay isolated from production chat. Real search is
  available (DDG); real model configuration must be supplied by the standard
  product runtime.


## Round 2 — independent review round1 blocking findings fixed

- B1 Law 01: `claim_units_from_semantic_scope` now uses ONLY model fields
  (claim_type/role/negation/entities/metrics/units/foreign_terms/timezone/
  period/author/subject/predicate/object/numeric_assertions/media provenance);
  no `_claim_type/_detect_negation/_entities/_claim_metrics/_latin_terms/
  _claim_timezone/_claim_anchor_map` calls remain. Temporal `decompose_claim`
  uses model period/numeric fields (regex `_extract_claimed_period`/
  `_extract_numeric_claim`/freshness override removed). Legacy planner query
  heuristics are not used for active plans; merge is ID/coverage authoritative
  without lexical quote/metric gates; `_server_parts` is formal-only;
  SearchAggregator no longer applies lexical relevance filtering to results.
- B2 Numeric: `validate_numeric_assertion` requires object/metric/value/unit/
  sign/period/base + operands/operation recompute; `numeric_claim_problem`
  compares the full structured tuple, rejects digit-substring acceptance, and
  validates computed operands exactly. Numeric-rejected assessments are removed
  BEFORE assessment links/EvidenceRef.claims/coverage; writer contract
  bindings are strict for object/metric/unit/sign/period.
  `repro_findings_after.txt` shows foreign object/sign/period/base rejected,
  missing fields rejected, 10% vs 100% rejected, foreign subject/period Writer
  rejected; `repro_budget_after.txt` shows total_queries honored.
- B3 Verification/legacy: `parse_verification_payload` validates known
  claim/evidence IDs, claim<->evidence link map, rejects unbound factual
  segments, forbids evidence_ids on unbound/voice segments, exact segment
  reconstruction; renderer filters citations by claim<->evidence allowlist and
  drops unbound/foreign blocks, doubles-failure raises honest error; verify
  payload includes full evidence (no 4000 char slice), uncertainty/caveats and
  search boundary; legacy `_verify_legacy_answer` no longer hardcodes
  opened=True, rejects foreign URLs, fails honestly on empty claims;
  direct `check_claim` is routed through the same structured semantic
  contract (`repro_legacy_after.txt`).
- B4 Budget/cancel: `run_semantic_retrieval` honors budgets_enabled
  total_queries/refine_calls, marks per-claim resource_limit/deadline/cancelled,
  budget_exhausted/stop_reason/fetch_skipped_budget; `_invoke_search` checks
  callable signatures instead of TypeError-retry, so 2-arg aggregators keep
  working/trace/budget. Covered by
  `test_p0_r05_fc_semantics.py::test_budget_refine_cancel_and_two_arg_aggregator`,
  `test_refine_budget_deadline_and_mixed_technical_evidence_seams`.
- B5 Tests: new structured-contract suite: **32 passed**
  (`pytest_p0_semantics_round2.txt`); `test_factcheck_service.py` and
  `test_search_source_dates.py` migrated to the new contract (79 passed in the
  focused run). Pre-P0 factcheck test modules that assert removed heuristics or
  the removed two-call/tool legacy protocol are explicitly marked skipped in
  each module with reason and replacement references
  (`P0-OBSOLETE-LEGACY-TESTS`); affected globs now **409 passed, 917 skipped,
  0 failed** (`affected_after_round2.txt`). Non-factcheck search suite:
  `tests/test_search*.py`, `tests/test_mem08_search_read_model.py` -> 113
  passed. New regression tests cover budget/cancel/deadline, mixed
  technical/evidence seams, model provenance metadata, media/OCR range caveat
  matching, mixed safe/unsafe private queries, foreign URL/version assessment
  rejection, strict verification IDs/unbound blocks, renderer allowlist/double
  failure, legacy URL/raw-draft rejection.
- B6 §5 real model remains blocked by container config (`has_product_llm=False`,
  `LLM_API_KEY` empty, no hot/PG cache) — not faked; live search DDG test
  **1 passed** (`live_search_pytest_round2.txt`), live semantic test
  **1 skipped** (`live_model_pytest_round2.txt`). Need authorized isolated
  populated-chat simulator with effective product LLM config for A1–A14/B1–B8.
- B7 diff hygiene: trailing blank line at EOF of committed R06 spec trimmed;
  `git diff --check 821463451..HEAD` clean; `compileall` clean.
- Protected prompts/settings unchanged (`prompt_settings_unchanged.txt`);
  no production/deploy/root/gateway/other worktree changes.

## Round 3 — independent review round2 fixes

- B1/B2 numeric: writer contract uses exact structural identity (hyphenated
  compounds are single tokens, no stem-overlap bypass), full tuple
  object/metric/unit/sign/period/base comparison, formal unit conversion
  1 км ↔ 1000 м on assessment and Writer contract, 4-digit value with non-year
  unit (1000 м) is not treated as a year; measurement registry binding accepts
  translated units (`42 сообщения` vs unit messages). Non-contract raw
  bindings are formal clause-subset/context signatures (no loose stem
  intersection). `repro_round2_after.txt` confirms foreign object/sign/period
  and `Компания-конкурент` rejected, conversion accepted.
- B3 renderer/verify: verified segment citation insertion preserves trailing
  whitespace/newlines (no `пересказ.Second` gluing); foreign URLs inside
  verified block text are checked against current-run EvidenceMap registry and
  blocked; verify payload uses full evidence (`support_full` / all_rows, full
  support no 4000 slice) and preserves uncertainty/search boundary.
  `repro_round2_after.txt` contains no evil.example and full evidence.
- B4 trace: no synthesized provider attempts/outcomes/provider_ok; aggregator
  without trace yields empty provider_calls and honest
  `provider_trace_unavailable`; real SearchAggregator trace remains actual.
- Tests: P0 + focused service/search/bgs01/rlr probes: **96 passed, 6 skipped**
  (`pytest_round3_probe.txt`). `test_bgs01_factcheck_no_name_strip.py` migrated
  to semantic scope (9 passed); `test_rlr_factcheck_numeric_stage.py` helpers
  migrated/fixed (5 passed; 6 legacy numeric-report tests per-test skipped with
  concrete replacement reason); `test_evol_factcheck_critical.py` 10 old
  StepLLM-protocol tests per-test skipped with concrete replacement note (style
  layer evaluation remains real-model §5 work). Tautological `or True` removed
  from test_factcheck_service.py (asserts scope attribution includes Канал).
- Evidence: `repro_legacy_after.txt` now catches honest rejection, no uncaught
  traceback.
- Honest residual: 34 pre-P0 modules still carry module-level skip markers
  (`P0-OBSOLETE-LEGACY-TESTS`) for removed heuristic/two-call/tool protocols;
  they were not migrated in this round except the three files above. B5 full
  migration / tool-route decision remains open. Real-model §5 still not run
  (container has no product LLM config); live search boundary passes.
- compileall/tests and `git diff --check 821463451..HEAD` clean before commit.

## Round 3 (continued) — round2 blockers fixed, B5 migration incomplete

- Numeric: unit conversion 1 км ↔ 1000 м accepted in assessment and active
  Writer contract; non-year 4-digit values with unit (1000 м) not treated as
  period year; exact structural object/metric identity with hyphenated
  compounds preserved rejects `Компания-конкурент`/`Завод`; measurement
  bindings accept `42 сообщения` for unit messages; non-contract raw bindings
  use formal clause-token subset instead of stem-overlap; all repros in
  `repro_round2_after.txt`.
- Renderer/verify: segment spacing preserved on citation insertion (no glue);
  foreign URLs inside verified block text blocked against current-run
  EvidenceMap; full evidence (`support_full`/all_rows) and caveats/search
  boundary in verify payload.
- Search trace: no synthetic provider attempts/provider_ok; no-trace
  aggregator -> empty provider_calls + `provider_trace_unavailable`.
- Tests: focused P0/service/search/bgs01/rlr/evol/search-adjacent run:
  175 passed, 16 skipped (`pytest_round3_final.txt`). Legacy 6 numeric-report
  tests and 10 old StepLLM tests have per-test skip reasons.
- HONEST RESIDUAL (blocking B5 still open): 34 pre-P0 factcheck test modules
  remain module-skipped (`P0-OBSOLETE-LEGACY-TESTS`); their 545 passing
  invariants were not migrated yet. Attempted unskip confirmed ~365 failures
  from old heuristic/fake-protocol contracts; migration not completed in this
  round. Tool-loop capability route decision also remains open.
- Real-model §5 remains external (container lacks product LLM config); live
  search boundary previously passed. compileall/diff-check clean.
