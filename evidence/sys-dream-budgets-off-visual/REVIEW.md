# Independent review — SYS-DREAM-BUDGETS-OFF-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84adc614ffegexTtZqINgEeUe` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-sys-dream` at evidence HEAD
> `50749202be25f7f3568e6eda8113f6475661413f`.

## Verdict: READY_TO_SHIP / APPROVED

**Exact product candidate:** `9c8c3b0cef549394ef7dd810a56a2fd282f51055`
(tree `16e9257973cf46e34ffc24223c849de3a4bc19ac`, base
`03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`)
**Reviewed evidence HEAD:** `50749202be25f7f3568e6eda8113f6475661413f`
(candidate evidence `4bd2402764cdf12a5be5836222e14d537a2fbb90` + independent
visual package `evidence/sys-dream-budgets-off-visual/**`; product files
unchanged after candidate)
**Recommended `review_ref`:** `evidence/sys-dream-budgets-off-visual/REVIEW.md`

## Verified by code and evidence

1. **Previous blockers closed.**
   - `services/dream_prompts.py`: `parse_bridge_answer`/`parse_distill_answer`
     `max_items=None` returns all valid items; no hidden `[:8]`/`[:4]`.
     `_DREAM_MAX_BELIEFS=2` and `_DREAM_MAX_USER_FACTS=25` only with effective
     budgets ON (`services/dream_worker.py:1456-1468,1538-1539`).
   - Cluster: full `source_ids`/fingerprint/audit preserved; test 30 facts
     `evidence [1,30]` verifies completeness
     (`tests/test_sys_dream_budgets_off_01.py:840-874`).
   - Deep packet `source_ids` not clipped to 50, OFF `limit=None`, test 60 facts.
   - `measurements[:20]` removed; traits read confirmed+tentative via
     `get_self_reply_facts`/`load_self_facts`.
   - Per-chat effective budgets: `_cap_candidate_chats_by_budget`, deep auto
     single-success and manual cascade ON-only; OFF chats not dropped when
     global ON (`dream_worker.py:231-249,1954-1966,2120-2144`, tests
     `974-1061`).
   - CLI `consolidate`: OFF chat ignores `max_paradigms`/`deep_sleep_top_k`,
     uses explicit `limit`; ON keeps caps
     (`services/memory_maintenance.py:1950-1990`).
   - `worker_budget.consume`/`global_degradation_allows` chat-aware, usage
     written via `record_consumption` at OFF (`services/worker_budget.py:350-460`);
     lore/nostalgia/initiative/memory_maintenance/enrich_history get chat-aware
     bypass.
   - Feature gate writes `skipped/gate_disabled` before `run/ok`, manual stays
     `gate_override`; diagnostics splits `dream_budget_skipped`,
     `dream_gate_disabled_skips`, `dream_legacy_gate_skips`
     (`services/memory_diagnostics.py:738-775`). Owner gates/flags unchanged.

2. **Visual package.**
   - Independent Playwright 867/868 and Browser Use 617/618 (1526 checks),
     56 PNG, 40/40 label methods, 0 page/console errors, all stand responses
     200. Both single FAILs are same residual F-01.
   - `gate_disabled` renders «сон выключен для этого чата» in
     card/feeds/overview/journal/filter without enum in primary text;
     `budget_skip` stays truthful and distinct; 15 statuses + unknown not
     broken.
   - `visual_review: {candidate: "9c8c3b0cef549394ef7dd810a56a2fd282f51055",
     verdict: "passed", review_ref:
     "evidence/sys-dream-budgets-off-visual/REVIEW.md", scopes:
     ["Админка: диагностика сна и памяти — человекочитаемый статус пропуска
     «сон выключен для этого чата» и связанные состояния"]}`.

3. **Tests/evidence/hygiene.**
   - 32 new tests; evidence 349 passed incl populated simulator 1; JS harness
     and compileall changed files OK; pre-existing untouched
     `services/shop_moderation_intent.py` syntax not masked.
   - No secrets/private data in reviewed evidence; accidental Builder
     credentials output not in repo/evidence (security separate). Version,
     AGENTS, deploy/production unchanged.

## Blocking findings

None.

## Nonblocking findings / residuals

- **F-01 (pre-existing):** 320×640 `#/modules/sleep/history` long
  `#module-history-filter` wider than card (352 vs 304 px; scrollW 368/clientW
  302), clipped right. Base `web/index.html`/`app.css` unchanged; long
  `cluster_deferred` label existed at base. Register separately for shared
  `.module-history__filter .input`.
- **O-1 (pre-existing/non-blocking):** historical `skipped/budget_skip` rows
  with `cluster_id IS NULL` show «пропущено: дневной лимит» in UI, not new
  `gate_disabled`; backend diagnostics distinguish `dream_legacy_gate_skips`.
  Candidate does not relabel history or rewrite old rows; separate UI/diagnostic
  improvement.
- **O-2/O-3 (pre-existing):** raw `kind`/chat id/`ok` in secondary elements;
  `oversightDeepReasonLabel` unused by current template, tested direct call.
- **Legacy fallback observation:** `services/dream_worker.py:202-213` raw SQL
  fallback lacks `created_at >= since_ts` and with `ORDER BY id ASC LIMIT` may
  return old facts for non-standard legacy port; production `DatabaseService`
  uses `get_self_reply_facts` with `since_ts`/statuses confirmed+tentative. Not
  blocking; follow-up recommended for raw-SQL window.
- Raw pytest logs not attached as separate file (summary tests.md + SHA256SUMS)
  acceptable.

## Russian outcome

Кандидат `9c8c3b0c` соответствует §4 и прошлым блокерам; скрытые ограничения
сняты/перенесены в ON-кап, per-chat OFF работает, диагностика и подписи сна
корректны, визуальная проверка пройдена; остаточные F-01/O-1/O-2/O-3 старые и
не блокируют эту задачу.
