# Independent review — P0-FC §5 factcheck acceptance (available model + local Telegram simulation)

Task: `P0-FC-AVAILABLE-MODEL-ACCEPTANCE-2026-12-24` (P0, parent
`P0-R05-FC-ROOT-CAUSE`, owner directive 2026-12-24).

Independent Reviewer verdict: **READY_TO_SHIP**.
Visual-quality verdict: **passed** for the registered scope.

- Base: `d16629d22b11c959b42a088b67f346b787c52219` (includes C1-C2
  `evidence_policy` fix; production 2.58.387 lineage).
- Product fix + regression test commit:
  `7930edd73b6064e105af7c617ef8295fa04dc0db`.
- Final candidate: `9cb846b41e458e244b895262fd5e4e317886e429`
  (branch `p0-fc/available-model-acceptance-2026-12-24`); delta
  `7930edd73..9cb846b41` is evidence-only under
  `evidence/p0-factcheck-acceptance-2026-12-24/`.
- Product/test scope: exactly 3 files changed vs base:
  `services/factcheck_renderer.py`, `services/factcheck_service.py`,
  `tests/test_p0_fc_live_fix9.py` (+95/-7 as reviewed; product fix in
  `factcheck_service.py::merge_claim_coverage` transfers structured
  `semantic_role` incl. forecast fallback by `claim_type` into merged part rows;
  renderer labels `opinion`/`forecast` as non-factual and suppresses the false
  missing-fact footer while keeping honest disclosure for factual parts).
  Prompt/personality/settings/config/PERMsoc paths untouched.
- Evidence identity: `IDENTICAL_SERVICES_AND_TESTS_TREE` between fix commit and
  final candidate; identical blob hashes for all three changed files.
- Regression test
  `test_opinion_and_forecast_parts_are_not_rendered_as_missing_fact_evidence`:
  RED on base (`KeyError: 'semantic_role'`, 1 failed), GREEN on fix (1 passed),
  neutral examples independent of A14 wording; factual disclosure preserved.
- Reviewer independently verified the accessible review bundle
  `evidence/review-source-inputs-p0-fc-acceptance-2026-12-25/` (diffs, exact
  files, evidence, delivered messages), and Orchestrator focused runs:
  `test_p0_fc_live_fix9.py` 15 passed; renderer chunking/media caveat, writer
  inversion/URL and acceptable irony controls 3 passed; Builder focused suite
  486 passed / 2 skipped.

## §5 matrix result

Model: **DeepSeek V4.1 Flash** (`deepseek-flash`), agent-in-the-loop through
the real product `llm.generate` seam (`FileBridgeLLM` replaying recorded real
responses; requests/responses preserved). Real product path:
handlers.factcheck -> run_factcheck -> semantic scope/search/SafeFetcher/
evidence -> Writer/semantic verification/renderer -> real SendMessage/ledger
in isolated virtual Telegram. Simulated external environment only: virtual
Telegram chat/time (fixed 2026-12-21 12:00 UTC), controlled search/fetch
responses backed by 32 public snapshots with SHA256 provenance, and
agent-authored LLM responses.

17/17 scenarios (A1-A14, A2_recheck, H1, H1_reverse) completed, 52/52
properties PASS, 0 FAIL. Key confirmations: customer pressure does not change
verdict (A1/A2/A2_recheck/H1_reverse); A2_recheck performs fresh search
(6 queries, 2 fetches, cache_hit=0, new run_id); dates/roles/units/language/
paraphrase distinctions valid; opinion/forecast (A14) not presented as facts;
no invented URLs/facts; A10/A11/A13 limits and Vision-unavailable limitation
honestly shown. Hidden Reviewer theme H1/H1_reverse appears only in scenario/
public materials, not product code, prompts, settings or tests; no secrets or
private data in evidence.

## Visual-quality review

Registered scope: «Фактчек: итоговые Telegram-сообщения (обычный, медиа/OCR,
смешанный, недоступный, разбитие; проверенные факты/ссылки/ограничения)».
Reviewer inspected all 17 actual Telegram payloads (raw/visible text, HTML
links, ledger) via `delivered_messages.md`:

- ordinary (A1-A4, A7-A9, H1) — PASS: bold verdict, coherent explanation,
  correct links and source/retelling marks, no technical ids/JSON/enums.
- media/OCR (A11) — PASS with documented limitation: caption and CBR HTML
  table checked; Vision unavailable, message and italic note explicitly say
  the image itself was not analyzed / recognition not ready.
- mixed (A5, A6, A12, A13, H1_reverse) — PASS: partial badge and prose separate
  confirmed/refuted parts; A12 residual item honest.
- unavailable (A10/A11) — PASS: not presenting unverified as confirmed,
  search-limit caveat visible.
- splitting — PASS at renderer contract level: all 17 natural messages fit one
  chunk; content preservation, media caveat once, entity-safe chunking covered
  by deterministic `test_renderer_media_caveat_once_and_chunking_preserves_content`
  (3 controls passed). No natural multi-chunk delivered case — documented.
- facts/links/limitations — PASS: no invented URLs/facts; links real; limit
  and Vision caveats visible.

Nonblocking observations: A10 internal insufficient_evidence with correct
delivered text; A11 duplicate Vision caveat (main text + italic note);
A12/H1_reverse partial badge/prose slight overload; repeated same-domain link
labels; no natural multi-chunk case; H1 leak scan coverage only services/tests
while prompts/settings untouched and diff clean; summary names code commit
7930edd while final candidate is 9cb846b (evidence-only delta, binding proven).

## Honest limitations

Vision/OCR unavailable (A11 checked by caption + official HTML table, not
pixels); model is agent model in agent-in-the-loop mode, not production
provider; external search/extraction are controlled public snapshots, not live
network; no live Telegram client or production effects were used (Law 15 makes
these additional, not blocking). No blocking findings.
