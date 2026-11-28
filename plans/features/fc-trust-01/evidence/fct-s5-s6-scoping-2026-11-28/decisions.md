# FC-TRUST S5/S6 dispatch decisions (Orchestrator, 2026-11-28)

Source: `scoping.md` sha256 `e49fbf01355c767a4eab7af7fc8db75235d1ffc0899a724fa9bb6ee4f53e6ccc`.
Base for every unit: the deployed `9709b14af` (2.58.267). These are dispatch decisions, not new acceptance criteria.

- **D-S5-1 — accepted.** S5 may touch `services/factcheck_service.py` for the Writer payload dates (original publication date and the
  actual evidence date); `services/factcheck_prompts.py` stays untouched (Analyst canon bytes are pinned). S5-U1 is the first unit.
- **D-S6-1 — accepted in principle, schema change held.** The S6 scope may include `services/database.py`,
  `services/temporal_factcheck.py`, `services/factcheck_orchestrator.py`, the handler and a migration test. The `correlation_id`
  column is a real schema change (v50): it must be its own release with an explicit migration, rollback note and a post-deploy
  schema check, not bundled with a rendering or aggregation change.
- **D-S6-2 — accepted.** The five missing counters (`snippet_only`, `date_unknown`, `entity_collision`, `media_partial`,
  `verdict_mismatch`) are derived from signals that already exist; no new metric system, no new table, no LLM judge.
- **D-S6-3 — resolved.** The R17 requirement in the owner source is the event surface: events carry ids and stable codes only (R17-safe), while passage/claim texts stay in mca_factcheck_runs visible to global admins. S6 units must keep that split; no new public endpoint exposes texts. The boundary between the private trace and the R17 public surface needs the actual R17
  row text; it will be resolved with a targeted lookup before that unit starts, not guessed now.
- **D-S8-1 — accepted at S8.** Reconciling the old maps against the delivered evidence happens in the release slice, with the
  existing receipts, not by rewriting history.
- **Explicitly not a gate.** "30/30 on real providers" is not required: a deterministic run through the real `run_factcheck` plus
  a live subset is the evidence; the local keys exist, no owner access is needed and no test message goes to a working chat.
