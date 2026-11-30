# LP-11-C review r1 — topic consumers (chat tool + admin UI)

- **Verdict: APPROVED_FOR_RELEASE_PREPARATION** (non-blocking follow-up N-2 below; no blocking defects in the LP-11-C contract).
- **Candidate:** `3931cccbf71db841f80825b104a51ed13aa92828` (tree `a38faf732f84b57143c06e1edde3968384f5d609`).
- **Base:** `b08b84d966817eba00a5a8d7780e7f72c52a67c5` (production 2.58.281, LP-11-A in base).
- **Reviewer:** independent read-only review; no product/test edits, no push/deploy/SSH.
- **Worktree:** `.../Worktrees/c742e4de9e92c489/lp-11-c-topic-consumers-c96d7a5fc178-5fda477e`.

## 1. Composition

`git diff --name-status b08b84d96 3931cccb` = exactly 17 paths, all in LP-11-C scope:

```
A plans/features/epic-living-personality/evidence/lp-11-c-candidate.md
M services/memory_topics.py        (+9: jsonable moved into service)
M services/tool_router.py          (+104 topics branch)
M services/tool_schemas.py         (+64/-1 additive `topics` object)
A tests/test_lp11c_topic_consumers.py (487)
A tools/ui_lp11c_topics_e2e.py (590) + tools/_ui_lp11c_topics_e2e.json (246) + 6 PNG
M web/api/memory_topics.py         (+2/-14: use service jsonable)
M web/app.js (+232), web/index.html (+225/-1), web/static/app.css (+78)
```

No changes to prompts, media, model routing, settings, `direct_chat_service.py` (numeric guard) or any unrelated tool. `git diff --check` = 0.

**Hygiene:** committing the 6 `tools/_ui_*.png` + `tools/_ui_lp11c_topics_e2e.json` is acceptable — the base repo already tracks the same artifact class (`tools/_ui_round1027_mca17a.png`, `tools/_ui_mca12_stories_e2e.json`, etc.). Evidence-only would be marginally cleaner but is **not** a defect (non-blocking, note H-1).

## 2. Tool contract (code)

- Additive `topics` object on the existing `query_chat_memory`; `required=["query"]` and `additionalProperties=false` unchanged; **canon counted in the repo = 18 base = 18 candidate** (`TOOL_CALLING_TOOLS`), names byte-identical — the plan's "14" was stale, Builder's "18" is correct. No second tool.
- `services/tool_router.py:2782` routes `topics` before `stats`; `:3235 _query_chat_memory_topics` calls **exactly** `memory_topics.list_topics` (catalog) / `memory_topics.aggregate_topic(include_links=True)` (topic) — same functions as `web/api/memory_topics.py:78/102`.
- Same serializer: both use `memory_topics.jsonable` (`services/memory_topics.py:1330`; web API `:84/:110`).
- `ctx.metric_results.extend(flatten_metric_results(payload))` (`:3288`) feeds the existing numeric guard (`DirectChatService._numeric_contract_from_ctx`); claims are `MetricResult` units `topics|episodes|messages`.
- Honest refusals with `value=null, unit="topics"` (`:3203`): `invalid_arguments`, `invalid_mode`, `invalid_topic`, `topic_not_found`, `invalid_period`, `ambiguous_arguments` (topics+stats), `db_unavailable`, `topics_unavailable`.
- Read-only: no INSERT/UPDATE in the topics path (confirmed by code and by `test_topics_mode_is_read_only`).
- Logging: only `chat_id`/`mode` (`:3284`); no raw message text.
- Chat scope: uses `ctx.chat_id`; foreign chat → `topic_not_found`; HTTP API additionally enforces global admin + `_require_chat_scope`.

## 3. UI (code)

- Sibling card inside the existing memory tab: `web/index.html:7539` (`currentTab.id === 'memory_rag'`, sibling of episode/story blocks), card at `:7541`.
- Renders `list_topics` order directly: `v-for="t in memoryTopics.topics"` (`web/index.html:7626`); `loadMemoryTopics` (`web/app.js:20944`) stores the API payload unchanged — no client re-sort, no second engine.
- Reuses existing components: `openTopicEpisode` → `loadEpisodeFeed`/`openEpisodeCard`; `openStoriesCard`; existing `card/badge/btn-ghost/spinner/fmtStoryDate`.
- No second chart library/map: monthly series is CSS bars (`.topics-series__bar`, app.css additively).
- Honest wording: empty `«Темы ещё не зарегистрированы … чисел нет, и это не ноль»`, unknown period `«… состояние неизвестно, это не «ноль тем»»`, partial `«покрытие: частичное»`; no fabricated 0–5 scale (test asserts no rating/rank/score fields).
- Period filter + topic back-links; chat switch calls `resetMemoryTopics` in the `activeChatId` watcher (`web/app.js:21042`, invoked at `:16243`).

## 4. Tests / static checks (reproduced by Reviewer)

| Command | Result |
|---|---|
| `pytest tests/test_lp11c_topic_consumers.py -q` | **13 passed** |
| focused: `test_lp11a_memory_topics.py test_lp11c_topic_consumers.py test_tool_schemas.py test_tool_router.py test_mca15_chat_statistics_round1028.py test_webapp_api.py test_routes_contract_barriers.py` | **397 passed** |
| `python -m tests.routes_contract --check` | **CHECK OK** (routes.py unchanged) |
| `python -m compileall -q` (7 py files) | **0** |
| `node --check web/app.js` | **0** |
| `git diff --check b08b84d96 3931cccb` | **0** |
| base worktree `b08b84d96`: `test_webapp_evol_w10_sections.py test_webapp_hubs_matrix_ui.py` | **8 failed / 59 passed** |
| candidate: same two files | **8 failed / 59 passed**, identical test names |

The 8 UI failures are pre-existing and identical on base (MOD-ACL/W10 legacy tests). Temporary base worktree created at `Temp/opencode/lp11c-base-check` and removed with `git worktree remove` afterwards (worktree list no longer contains it).

**Independent adversarial probe** (different fixture: 3 topics, months 2025-02/2025-07, 3 participants, 4 episodes, 6 messages):
- tool catalog JSON == `memory_topics.jsonable(list_topics)` (after `generated_at` strip) → `True`; totals `{topics:3, episodes:4, messages:6, participants:3}` (not the committed fixture's 2/5/9/3).
- foreign chat + numeric topic id from own chat → `topic_not_found`, `value=null`.
- period `2019-01` (no corpus) → `period_status=unknown`, `totals.topics=null`.
- invented `999 сообщений` rejected (`numeric_claim_mismatch`); measured `6 сообщений` accepted.

## 5. Independent visual inspection (Browser Use `tools["browse"]`, real local harness)

Server: candidate worktree static `web/index.html|app.js|app.css` + stub API on ephemeral port `127.0.0.1:64058` (server stopped, port freed; tab closed). Desktop 1280×800, mobile 390×844 (emulated), reduced motion. Screenshots (independent, local, not committed):

- `C:\Users\main\AppData\Local\Temp\opencode\lp11c-review-r1\desktop_multi_view2.png` — multi: header `«Темы и память»`, `в каталоге: 4`, `покрытие: полное`, period filter, totals `тем 4 · эпизодов 5 · сообщений 9`, 4 rows (Еда и готовка / Работа / bezymyannaya / Пустая), 6 bars, `всплеск: 1`, `пауза 2022-01→2023-01`, `возврат 2023-01`; no horizontal overflow.
- `desktop_multi_detail.png` — detail expands in place (`#/memory/rag` unchanged), back-links `эпизод e-1`, `эпизод e-2`, `история st-1`, technical block (topic_id/key/revision/metric_id/refs).
- `desktop_partial.png` — `покрытие: частичное`, 2 topics, totals `тем 2 · эпизодов 3 · сообщений 8`, pause/return marks.
- `desktop_empty.png` — `в каталоге: 0`, `покрытие: неизвестно`, `«Темы ещё не зарегистрированы … чисел нет, и это не ноль»`, no totals row.
- `desktop_unknown_period.png` — period 2019-01: `«За период «за 2019-01» нет ни сообщений, ни данных покрытия — состояние неизвестно, это не «ноль тем»»`, 0 topics, no totals.
- `mobile_multi_view.png` / `mobile_multi_detail.png` — 390px: stacked rows, bars, badges, back-links readable, no horizontal overflow (`docOverflow=false`).
- `mobile_empty.png` — honest empty text, no overflow.

Judgment: layout hierarchy, labels, badges, period filter, back-links, unknown/partial/empty wording are correct and not misleading; mobile wraps without overflow; deliberate existing design preserved. The floating purple/blue icons at the right edge are the Browser Use extension overlay, not app UI.

## 6. N-2 (ordering of job-created topics) — answer

**(1) Does the UI re-sort?** No. The UI renders the `list_topics` order as returned: `web/index.html:7626` `v-for="t in memoryTopics.topics"`; `loadMemoryTopics` (`web/app.js:20944`) stores the payload unchanged. The SQL order is `services/memory_topics.py:1231-1234`: `ORDER BY COALESCE(last_ts, 0) DESC, topic_id ASC`.

**(2) Is the order wrong/misleading on 3+ job-created topics?** Yes, demonstrated with actual code. `upsert_topic` inserts `first_ts=NULL, last_ts=NULL` (`services/memory_topics.py:332`); `link_episode` updates only `revision/updated_at`, not the span (`:445-448`); the producer `memory_topic_jobs.apply_batch` (LP-11-B worktree `services/memory_topic_jobs.py:452-481`) calls `upsert_topic` (`:463`) and `link_episode` (`:474`) but **never** calls `reaggregate_topic`. Fixture (create `z_old`→`a_new`→`m_mid`, link old/new/mid episodes): DB spans all `NULL`; `list_topics` order = `[z_old, a_new, m_mid]` (creation order), while the per-topic computed `window.last_ts` are 2024-01-05 / 2025-12-20 / 2025-06-10, so recency order is `[a_new, m_mid, z_old]`. After `reaggregate_topic` on each topic the order becomes `[a_new, m_mid, z_old]`. The payload's displayed dates are computed correctly; only the catalogue order is creation order.

**(3) Classification:** **non-blocking follow-up** for LP-11-C. The ordering is LP-11-A `list_topics` behavior (already in base 2.58.281) combined with the LP-11-B producer not refreshing spans; LP-11-C only consumes the API order. It is not a defect in the LP-11-C diff, and displayed data is correct. Minimal fix (owner: LP-11-B producer): after linking in `apply_batch`, call `memory_topics.reaggregate_topic(db, chat_id, topic_key)` for each touched topic (the actual function name; the plan calls it `refresh_topic_span`). This keeps the existing SQL `ORDER BY last_ts DESC` correct and pagination-consistent. A consumer-side sort by computed `window.last_ts` is possible but must happen before LIMIT/OFFSET, otherwise pages are inconsistent; producer refresh is preferred. **Release note:** if 2.58.282 ships LP-11-B and LP-11-C together, land this producer fix (or the consumer pre-pagination sort) before production, otherwise the catalogue shows creation order.

## 7. Non-blocking findings

- **N-2** (above): job-created topic order = creation order until LP-11-B refreshes spans. Non-blocking for LP-11-C; fix in LP-11-B producer.
- **H-1**: 6 PNG + 1 JSON committed under `tools/`; matches existing precedent, acceptable; evidence-only would be marginally cleaner.
- **C-1 (cosmetic)**: unknown-period text reads `«За период «за 2019-01» …»` (double "за"): `memoryTopicsPeriodLabel()` returns `за 2019-01` and the template prepends `За период`. Cosmetic only.
- **C-2 (observation)**: the `Пустая` topic shows measured `эпизодов: 0 · сообщений: 0` with `покрытие: неизвестно`; these are real zeros for that registered topic's link set, and the coverage badge is honest. Not a fabricated zero; no action required.

## 8. Honest gaps

- Visual proof is from the deterministic stub harness (real `index.html`/`app.js`/`app.css`), not production data; production rendering not asserted.
- The LP-11-B producer was inspected read-only in its own worktree, not deployed.
- No push/deploy/SSH performed (out of scope for this review).
