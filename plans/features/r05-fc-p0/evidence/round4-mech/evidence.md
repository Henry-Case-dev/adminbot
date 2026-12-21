# P0-FC-ROUND4-MECH — blocking mechanism fixes

- Branch: `feature/p0-fc-round4-mech`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-ROUND4-MECH-db7f1fbaa8d6-cc68e6f4`
- Base: `9c7d61e8efcdbcd7c4b6ca1ef230a8baf8aaec08` (round3 reviewed identity)
- Candidate: this commit on top of base. No deploy/finish; scope is the
  assigned mechanical P0 round4 blocking fixes only.
- Prompts/personality/settings/AGENTS unchanged (see
  `prompts_settings_unchanged.txt`).

## 1. Active Writer numeric contract redesigned (round3 B1)

Root cause removed: lexical token/stem/contiguous phrase matching
(`_contract_binding_matches`, `_number_is_bound`, `_numeric_scope_tokens`,
`_identity_tokens`, `_numeric_clause_signature`) no longer decides semantic
numeric association in the active Writer path.

- **Model owns semantic correspondence.** `WRITER_VERIFY_SYSTEM`
  (`services/factcheck_semantics.py`) now receives server-owned
  `number_mentions` (`nm-N` with raw/value/unit) and structured
  `numeric_assertions` with stable `assertion_id` (`c1:a0`). The verifier
  returns structured `numeric_bindings` per mention for translation,
  paraphrase, object/metric/unit/period/count association, and references
  current-run claim/evidence/measurement/period records by ID.
- **Code strictly verifies structure and integrity.**
  `factcheck_semantics.validate_writer_numeric_attestation` validates every
  mention binding without comparing surface words/stems:
  - required mention coverage (when structured numeric contracts exist or
    bindings are supplied), duplicate/unknown mention IDs rejected;
  - formal value/unit matching against the writer mention, including unit
    conversion (`1 км ↔ 1000 м`);
  - `assertion` kind: full structured tuple equality
    (object/metric/value/unit/sign/period/base), server-side operation
    recomputation, operands/operation equality against the verified assertion;
  - `measurement` kind: current-run measurement ID/value/unit/scope match;
  - `period` kind: value must be present in the referenced structured
    claim/evidence period/date/base fields (own-period year accepted,
    foreign year rejected);
  - `source_number` kind: value/unit must exist in referenced server-owned
    claim/evidence text (e.g. bare `1000 автомобилей`); contracted values
    cannot bypass full assertion tuple checks;
  - foreign claim/evidence IDs and unlinked evidence references rejected.
- **Active path** (`FactCheckService._temporal_verbalize`): pre-verifier
  lexical `unvalidated_numbers` gate removed. Numeric mismatches are
  produced from the structured attestation validator inside the existing
  semantic verify/repair loop; valid Writer text does not trigger repair or
  `verified_only`. When repair is exhausted, raw draft is still rejected to
  verified-only fallback.
- **Helper contract**: `unvalidated_numbers` is now a formal value/unit
  provenance check only (no semantic object/metric/sign/period decision by
  words). Unit canonicalization covers Russian/English/currency/metric
  aliases and `_UNIT_HINT_RE` ordering was fixed so `году` is `year` not
  grams, `минут` etc. are not truncated to single-letter units.
  Measurement bindings now reject wrong currencies/units
  (`42 доллара`, `42 километра`, `42% акций` not equal to `42 messages`).
- Tests: `tests/test_p0_r05_fc_round4_numeric.py` (19 tests) covers active
  positive simple/own-period/translation/paraphrase/bare-count variants,
  repair, structured negative object/metric/sign/period/value/unit cases,
  validator tuple/operation/foreign-ID checks, measurement unit/metric/scope
  checks, and B2 payload. Existing direct tests updated to the new
  formal/semantic split.

## 2. Full verification evidence payload (round3 B2)

- `FactCheckService._temporal_verbalize` now passes `evidence_rows=verify_ev_rows`
  (where `verify_ev_rows = verification_evidence or evidence`, and
  `check_claim_envelope` supplies `delivery.all_rows`) to the semantic
  verifier, instead of only delivered/truncated `evidence`.
- Verified in active path with 2 rows packed at `budget_chars=400`: one
  delivered/truncated row (`TAIL_ONE`) plus remainder row
  (`SECOND_SUPPORT_TAIL`) both present in verifier payload, with caveats and
  search boundary; evidence IDs match current-run allowlist.
- Legacy `_verify_legacy_answer` also uses full `EvidenceRef.support` where
  available and applies the same numeric attestation validator.

## 3. Non-blocking findings checked

- **Dead legacy regex helpers removed** from `services/factcheck_planner.py`:
  `_NUMERIC_PHRASE_RE`, `_CAPITALIZED_RE`, `_ABBR_RE`, `_QUOTED_RE`,
  `_NEGATION_TOKEN_RE`, `_VERB_LIKE_RE`, `_STARTS_PREDICATE_RE`,
  `_ADJECTIVE_LIKE_RE`, `_AGE_RE`, `_PERIOD_PHRASE_RE`, `_QUALIFIER_RE`,
  `_SIGNATURE_DASH_RE`, `_SIGNATURE_ASK_RE`, `_PROMO_RE`, `_URL_ONLY_RE`,
  `_YEAR_ONLY_RE`, `_LATIN_TOKEN_RE`, `_LATIN_STOPWORDS`,
  `_RELATIVE_TIMEFRAME_RE`, `_DATE_DOTTED_RE`, `_DATE_ISO_RE`,
  `_RU_MONTH_FORMS`/`_RU_MONTH_ALT`/`_RU_DATE_RE`, `_REGION_AFTER_PREP_RE`,
  `_AGE_TOKEN_RE`, `_LEGAL_RE`, `_STATISTIC_RE`, `_CAUSAL_TEXT_RE`,
  `_OPINION_RE`, `_QUOTE_MARK_RE`, `_SPEECH_VERB_RE`, `_DECLARATIVE_RE`,
  `_ATTRIBUTION_RE`, `_SUMMARY_RE` (all zero active call sites).
- **Basis top/part inconsistency**: documented explicitly in
  `merge_claim_coverage` — model-supplied basis* conclusion/parts are
  preserved per owner FC-04.7 / F8/F9 (existing tests
  `test_contradiction_explained_not_uncertain`,
  `test_principle_vs_unverified_spec_separated` require this); coverage still
  contributes IDs/status metadata. No silent rewrite of model analytical
  conclusion.
- **SearchAggregator budget attempt row**: budget exhaustion before provider
  invocation no longer appends a fake provider attempt. It records
  `trace.budget_skips=[{provider, reason:"budget"}]` with empty `attempts`
  and no provider call; planner treats this as product deadline
  (`per_claim_deadline`/`global_deadline_hit`) rather than provider
  timeouts/failures. Verified by `repro_round4_mech.py`.
- **Pre-existing active semantic regex classifiers**: `temporal_factcheck`
  explicit mode resolver, `factcheck_attribution` local attribution tool and
  `factcheck_suitability` deterministic gate pre-date P0. Added explicit
  Law 01 owner-contract citations:
  - MCA-20 spec D7 / requirements-map MCA20-R2
    (`plans/archive/features/mca-20-temporal-factcheck/spec.md`,
    `requirements-map.md:137`) for explicit requested_mode markers;
  - CFG-06 build plan W2 and W4/06G.3
    (`plans/features/cfg/cfg-06-build-plan.md:49-52,61-63,98`) for the
    deterministic suitability gate and local attribution tool.
  Scope limited to pre-verdict routing/admission; factual verdict/claim
  meaning remains model-owned. Migrating these approved deterministic
  contracts to model-driven classification is not done in this mechanical
  round (residual; see below).

## Verification

- `repro_round4_mech.py` output: `repro_round4_mech.txt` (active positive
  variants accepted without repair; negatives rejected; measurement wrong
  units rejected; B2 tail/caveats present; budget trace separate; dead
  regexes absent).
- Affected factcheck 56-module glob (excluding live):
  `pytest_affected_factcheck.txt` → **1231 passed, 23 skipped**.
- Focused round4 + numeric + adjacent search/role suite:
  `pytest_focused_round4.txt` → **142 passed, 6 skipped**.
- `compileall -q -f services tests` → exit 0 (`compileall.txt`).
- `git diff --check` → exit 0 (`diff_check.txt`).
- `prompts_settings_unchanged.txt` → empty diff for
  `config/settings.py services/factcheck_prompts.py prompts AGENTS.md`.

## Residual / out of scope

1. P0 §5 real-model acceptance remains NOT RUN here (no product LLM config
   in this container); round3 B4 remains open for Orchestrator/Reviewer.
2. Pre-existing active deterministic regex classifiers in
   `temporal_factcheck.resolve_requested_mode`/`is_referential_claim`,
   `factcheck_attribution.detect_attribution_claim`, and
   `factcheck_suitability` remain (pre-date P0, existing owner contracts
   cited above; not migrated to model in this mechanical round). Their
   semantic scope is admission/explicit-mode/attribution lookup, not numeric
   binding or verdict content. If strict Law 01 requires model ownership here
   too, that is a separate approved-contract change.
3. No deploy/finish performed; no production/root/other-worktree/gateway
   changes.

## Post-review correction (round4 independent review)

Later independent review found residual gaps in the active numeric/critique
mechanisms not covered by these probes: prefix currency symbols (`$`, `€`),
`₽`, percentage points, unknown units, dates followed by unit-like words,
negative sign normalization, pure-critique verified blocks, and context-doc
masking of provider failure. They are fixed in `feature/p0-fc-round6`
(`evidence/round6/evidence.md`).
