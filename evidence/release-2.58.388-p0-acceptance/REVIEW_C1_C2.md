# Independent review — AUDIT-385 C1–C2 natural evidence and evidence-policy fix

Task: `AUDIT-385-C1C2-AVAILABLE-MODEL-2026-12-24` (P0, audit corrective 2026-12-24).
Reviewer verdict: **READY_TO_SHIP** (re-review of exact candidate after review bundle).

- Base / production lineage: `9b40e023b656be90a71430a0c03035b498f3eabd` (2.58.387)
- Tested code commit: `aa2e13eab24f8f1e9f6652adbe1f6f5f6eaf75db`
- Final candidate: `d16629d22b11c959b42a088b67f346b787c52219`
  (branch `audit/2026-12-24-c1c2-available-model`; merge into release
  `6067ca2a3`; delta `aa2e13eab..d16629d22` is 7 evidence docs only;
  `services/` and `tests/` tree identical)
- Review bundle for independent reading:
  `evidence/review-source-inputs-audit-385-c1c2-2026-12-24/` in the main
  worktree (not committed to avoid large duplicate diffs; diffs are in Git).

## What Reviewer verified

- Candidate scope: 14 files changed vs base — `services/evidence_policy.py`,
  one regression test, `tests/support/natural_agent_bridge.py`, and evidence.
  No prompt/personality/settings/PERMsoc/production-config paths changed.
- `services/evidence_policy.py::_evaluate` rule 5b: a plan explicitly declaring
  `knowledge_origin=conversation_only`, `search_intent=not_applicable` with no
  external claims and no declared external read-only capability
  (`source_code`/`web_search`/`fetch_url`) no longer requires web search merely
  because `response_act=answer`. Explicit `search`/`verify`/`recheck` (rule 2),
  claims, planned external reads, `open_world`/`mixed` research and ordinary
  paths keep their required search. No phrase exception, no global disable.
- Regression test
  `test_user_data_chart_with_configured_search_neither_searches_nor_blocks_research`
  uses configured simulated search capability, real `build_semantic_stack` /
  Direct / `ToolRouter` / `render_chart` / `send_media`; asserts no
  `execute_web_search`/`fetch_article`/extractor for user-data chart, real PNG
  delivery, and a research/verify turn still searches. Focused run `2 passed`;
  full module `17 passed`.
- Natural agent-in-the-loop evidence: model `DeepSeek V4.1 Flash`
  (`deepseek-flash`), responses authored from real product prompts and replayed
  through the real product `llm.generate` seam; simulated only external search
  provider/extractor/key presence and virtual Telegram transport. No expected
  answers injected; no scenario IDs in model prompts; no secrets/private data.
- C1 properties: scenario A provenance and changed source value/URL with changed
  artifact/SHA/delivered bytes; B `chart_unit_conflict` without artifact/media/
  PNG; C missing 2022 point preserved as `null/missing`, independent PNG pixel
  check `0` line pixels vs `557` control.
- C2 property: scenario D with `web_search` configured does not call
  search/fetch/extractor and renders user-data bar chart PNG.
- Prior nonblocking trace note resolved: `_TraceRouter` records real
  `ToolRouter.dispatch` calls only; extra `send_media source=reply` /
  `get_recent_history` / `get_current_state` entries are product deterministic
  derivations/automatic steps from L1 `capabilities_needed` and normal
  execution/finalization, not bridge injections.

## Honest limitations

- Available model was the agent model, not a production product-LLM provider.
- External search/extraction and Telegram delivery were simulated; this is not a
  live Telegram or paid provider check.

## Verdict

No blocking findings. `READY_TO_SHIP` for the candidate above; integration and
release remain separate delivery steps.
