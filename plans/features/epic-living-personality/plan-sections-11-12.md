# EPIC-LIVING-PERSONALITY v0.6 — §§11–12 slice plan (thematic memory, external sources)

Status: planning artifact only. No product code, no queue/checkpoint edits in this file.
Prepared: 2026-12-01. Repo baseline verified read-only at `945a3d72f` (release 2.58.278 recorded in production).

Owner source (untracked, user-owned): `plans/current_task.md`
- §11 «Тематическая память и аналитика многолетней истории» — lines 15269–15323 (11.1–11.8).
- §12 «Приоритет внешнего поиска и социальные источники» — lines 15324–15410 (12.1–12.7).
- §13 queue reconciliation — 15412–15418; §15 acceptance bullets — 15439–15441; §16 working decisions — 15453–15457.
- Epic v0.6 header (single active contract) — line 15497+, section sha256 `5937E595BA2CB15425D8077ECBF1DF3D6AF0876FE17C2E7512E6D241C3897080`.
- Owner inputs: `plans/owner_inputs/2026-11-30-epic-living-personality-r06.md` (binding), r05 superseded.
- Queue: `plans/progress_scope.json` → `MODEL-ROUTING-UX-01.epic_remainder` (execution_order: POST-DEPLOY-TEST-CHAT-01 → §§11–13 → ACTION-RUNTIME-01 → Stars shop → §15).

Binding constraints that shape every slice below:
- No second memory system, no second L1 classifier, no second admin settings copy, no second search pipeline, no second diagnostics journal (§11.1, §11.6, §12.4, §12.6).
- No new or tightened artificial token/money/time/iteration/context caps, source counts, search passes or thread depth (§12.4, epic v0.6 §0 hard rule). Only real provider/API limits, backpressure and cancellation.
- Acceptance is finite and technical (own tests/fixtures, controlled provider failures). Long-term "memory feels smarter", "bot feels alive" or "search quality improved" are not gates (project rule BOUNDED ACCEPTANCE, §15).
- Ready public sources default ON at first production deploy; existing explicit off-switches/ACL preserved (PET_PROJECT, §12.6).

---

## 1. §11 — what actually exists today

| Area | Verified fact | Anchor |
|---|---|---|
| Episode/story model | `EpisodeService` owns `mca_episodes`/`mca_stories`/versions/links/continuations/redirects; deterministic segmentation (gap 1800 s, soft gap 600 s, reply horizon 6 h), participant-cluster split, `multi_topic` split, stable story identity by component not `topic_key`. | `services/mca_episodes.py:4-30, 56-66, 2099-2108` |
| Archive coverage | `mca_archive_coverage(chat_id, period, msgs_total, verified_unique, episodes, last_explored_at, extractor_version)`; merge is `MAX(...)` upsert, so coverage is never silently inflated. `_period_of` + `merge_coverage` already exist. | `services/database.py:1378-1388`; `services/mca_exploration.py:739-763` |
| Embeddings substrate | sqlite-vec `smart_archive` (3072, float + int8 aux `fact_id`,`chat_id`), `graph_facts_vec`, FTS5 `smart_messages_fts`/`smart_archive_facts_fts`. No per-episode embedding store. | `services/summary_memory.py:95-119`; `services/database.py:2139-2151` |
| Topic-ish graph | `nodes` has `entity_type IN ('user','topic','event','fact')`, `UNIQUE(chat_id, entity_name)`, no dates/counts/links; lore topic matching is `LIKE` on names. | `services/database.py:2163, 8846` |
| Deterministic measurement | `chat_statistics` (MCA-15): closed metric set `messages|occurrences|distinct_authors`, statuses `ok|partial|unsupported|error`, coverage labels, `MetricResult`/`NumericClaim`, per-turn `ToolContext.metric_results`; numeric-claim guard consumes it. | `services/chat_statistics.py:44-93, 184-229`; `services/tool_router.py:1020, 1298`; `services/direct_chat_service.py:4126, 7933-7943` |
| Chat-visible memory query | `query_chat_memory` tool with additive `stats` object (unit/match_mode/phrase/terms/author/quote_forward), tool canon = 14. | `services/tool_schemas.py:91-176, 703`; `services/tool_router.py:1117-1173, 1237` |
| Retrieval contract | `mca_retrieval_context` wraps existing channels (FTS/exact/vector/reply-chain/episodes), modes `auto|history|exact`; unified reranker + EvidenceBundle. | `services/mca_retrieval_context.py:4-18, 321, 546` |
| Consolidation | `MemoryMaintenanceService` jobs (graph merge/review, WAL, experience, heartbeat, legacy traits, embed recovery, initiative); `consolidate()`; deep sleep in `dream_worker` with staged report. | `services/memory_maintenance.py:220-241, 1245`; `services/dream_worker.py:2046-2484` |
| Admin surface | «Память» section with graph/stats/timeline endpoints and a stories («Истории чата») block; `/api/stories/*` API (summary/feed/table/card/action). | `web/app.js:256-270, 2704-2716`; `web/api/memory_agi.py:1022,1048,1249`; `web/api/stories.py:7-11` |

### Genuinely missing in §11 (no parallel system may be invented)

1. **Persistent topic identity + aggregates.** Nothing stores a topic with first/last seen, active days/weeks/months, message/episode/participant counts, burst/gap/return markers, subtopic/parent relations, and manual merge/split stability. `nodes(topic)` is sparse lore data without dates or counts.
2. **Global topic query path.** `query_chat_memory` measures terms, not topics; `mca_retrieval_context` has no global/aggregate mode; §11.6 asks «самые обсуждаемые темы за год», «что давно исчезло», «как менялись интересы» — none of these is expressible today.
3. **Incremental topic consolidation.** No job assigns episodes/facts to topics, no watermark/idempotency, no resume; §11.7 forbids per-message LLM calls and mass re-embedding.
4. **UI «Темы и история»** inside the existing «Память» section (catalog, period chart, episode back-links, coverage). Stories UI exists; topic catalog does not.
5. **Honest unknowns at topic level.** Zero/unknown/partial semantics exist per measurement in `chat_statistics`, but there is no topic-scoped measurement that carries unit + period + coverage into the answer path (the §11.5 friendliness-rating incident is exactly this gap).

---

## 2. §12 — what actually exists today

| Area | Verified fact | Anchor |
|---|---|---|
| Search cascade | Single `SearchAggregator`, sequential Tavily → Exa → DuckDuckGo, first success returns; DI instance shared by SmartSearch, FactCheck, ToolRouter. | `services/search_aggregator.py:1-12` |
| Search answer path | `SearchService.research()` = aggregator → optional LLM "rerank" (text rewrite, fail-open) → prompt → Writer-side answer; writes `search_fact` to memory. | `services/search_service.py:59-113, 80-82` |
| Page reading | `fetch_article` tool → `WebContentExtractor` cascade trafilatura → Tavily extract → Exa contents, all downloads through `SafeFetcher`; returns `{status,url,source_id,chars,truncated,markdown[,title]}`, never raises. | `services/tool_router.py:1877-1952`; `services/web_content_extractor.py:83-114, 141-169` |
| SSRF/egress | `SafeFetcher.fetch/fetch_text/fetch_json`, guarded targets, per-redirect + peer checks, `EgressGuard`, `guard_subprocess_target` for subprocess paths. | `services/safe_fetch.py:579, 657, 769, 776` |
| Capability truth | `capability_registry`: statuses ready/disabled/not_configured/temporarily_unavailable/quota_exhausted/unsupported/unknown, outcome cooldown, no network probes. `web_search` currently gates on Tavily/Exa keys only. | `services/capability_registry.py:42-70, 76, 499-534, 793-798` |
| L1 selection | Capability→tool map, semantic intents (`web_search`, `fact_check`, `chat_memory`), planner JSON (`capabilities_needed`), legacy regex fallback only on planner failure. | `services/direct_capabilities.py:29-30, 186-196, 265`; `services/direct_l1.py:61, 325-355, 1022-1048` |
| Settings | Module «Поиск» workspace tabs `overview|settings|prompts|models|limits|testing`; catalog groups `flags_module_search`, `limits_search`, `prompts_search`; keys `keys.tavily_api_key`/`keys.exa_api_key`. | `web/app.js:714`; `services/param_catalog.py:155, 263, 368, 1301, 3295-3298` |
| Dependencies | `duckduckgo-search>=8.1,<9`, `trafilatura>=2.2,<3`, `httpx>=0.27`. **No `rsrc`/research-sources anywhere in the repo or requirements** (grep 0 hits); nothing vendored. | `requirements.txt:16,19,22` |

### Live read-only verification of the dvach contract (2026-12-01, this workstation, not the VPS)

- `https://2ch.su/api.yml` → 200, OpenAPI 3.0.3, version 1.0.31, servers `2ch.hk`/`beta.2ch.hk`. Read paths only: `/api/mobile/v2/boards`, `/api/mobile/v2/after/{board}/{thread}/{num}`, `/api/mobile/v2/info/{board}/{thread}`, `/api/mobile/v2/post/{board}/{num}` (captcha/posting/like endpoints exist and are out of scope).
- `GET /api/mobile/v2/boards` → 200, **158 boards**, fields include `id,name,category,info` (`info` non-empty for 83); `/ai/` = «Искусственный интеллект», `/pr/` = «Программирование» → semantic board selection from names/categories/descriptions is implementable, no hardcoded table.
- `GET /{board}/catalog.json` → 200 (~1.49 MB for `/ai/`), `GET /{board}/index.json` → 200 (~186 KB): "current discussions overview" is available from real data.
- No native search: `/user/search?json=1…` and `/api/archive/search…` → 404 `{"error":{"code":667,"message":"Запрос не существует."}}`; missing thread → `{"error":{"code":-3,…}}`. The historical Makaba search/archive routes are **not** live.
- The spec contains no `search`/`archive`/`catalog` paths; `catalog.json`/`index.json` are live but undocumented on 2ch.su → treat as verified-by-probe, re-check on the target Linux host at implementation.

### Genuinely missing in §12

1. **Social-source capability**: no adapter, no normalized social hit/evidence contract, no platform settings, no capability state, no tool. `dvach` in the repo is only a speech-style preset (`summary.l2_dvach_vocabulary`, `STYLE_DVACH`), unrelated to the imageboard.
2. **dvach adapter** (boards cache, thread/post read, board overview) and the permitted topical-search bridge through existing providers restricted to `2ch.su`.
3. **L1 semantic search priority** (§12.1): current priorities live only in the planner's generic capability list and a legacy marker regex; nothing states "external verification before improvising", "social sources for opinions/experience", "no search for greetings/local memory", or "explicit user prohibition wins".
4. **Control plane**: per-platform enablement/availability truth, probe action, dvach board allowlist, and visibility of the actual search decision + outcomes in existing diagnostics.

---

## 3. Slices

Six cohesive slices. Order within each section is a real prerequisite edge; the two sections are independent of each other.

### LP-11-A — TOPIC-REGISTRY: topic identity + deterministic aggregates + read API
- Source refs: §11.2 (15279–15283), §11.4 (15296–15300), §11.7 (15314–15318), §16 memory decision (15453).
- Files/contracts:
  - `services/database.py`: additive DDL via the existing migration mechanism — `mca_topics` (chat_id, stable `topic_key`, name, description, first_ts, last_ts, state, merged_into, revision, created/updated) and `mca_topic_links` (topic_id, `mca_episodes.episode_id` and/or story_id, source-ref range, weight). No change to `nodes`/`edges`, no re-embedding.
  - New `services/memory_topics.py`: deterministic aggregation only (SQL over `smart_messages`, `mca_episodes`, `mca_episode` links, `mca_archive_coverage`): message/episode/participant counts by distinct ID, active days/weeks/months, first/last, monthly series, burst (fixed z-score/gap rule in code), gap/return markers, merge/split preserving IDs; emits `chat_statistics.MetricResult` (unit `topics|episodes|messages`) so the existing numeric-claim guard applies.
  - New `web/api/memory_topics.py` (precedent: `web/api/stories.py`, `_db_or_503`/`_require_global_admin` from `memory_agi`): `GET /api/memory/topics`, `GET /api/memory/topics/{topic_id}` (period series, coverage, episode/message links).
- Deps: none.
- Acceptance (finite):
  - Fixture DB with synthetic months/episodes: exact counts, period series, first/last, burst/gap markers; topics sharing episodes counted once (no double counting, §11.4).
  - Unknown vs zero: period with no data → `unknown`/`null`, never `0` "no events"; `mca_archive_coverage` gap → `partial` with explicit coverage.
  - Re-aggregation idempotent; merge/split keeps stable IDs and does not duplicate link rows.
  - RBAC and chat scope on both endpoints; no raw text in logs (R17).
- Non-goals/risks: no LLM naming, no UI, no retrieval change. Risk: DDL/migration and schema counter — needs the normal deploy path (backup, migration, rollback); do not chain it into a hotfix release.

### LP-11-B — TOPIC-CONSOLIDATION: incremental, resumable semantic labelling
- Source refs: §11.2, §11.3 (15285–15294), §11.7, §16 ("минимальный подход… существующие эпизоды").
- Files/contracts: new `services/memory_topic_jobs.py`, registered as a job in `MemoryMaintenanceService` and/or the deep-sleep post-package hook (`dream_worker._maybe_deep_after_sleep` pattern); uses existing episode summaries + `nodes(topic)` names, service-role LLM only, batches driven by data (technical batch/backpressure size, not a product quota), `task_jobs` coalesce key for resume, input-set hash for idempotency, `mca_gates` kill-switch, coverage write through existing `merge_coverage`.
- Deps: LP-11-A.
- Acceptance: fixed fake-LLM fixtures → label normalization (casefold/key), duplicate labels merged not duplicated, `multi_topic` episode links to several topics, new episode joins existing topic; rerun produces no duplicate rows; provider failure/timeout leaves `partial` + honest reason and does not block the rest; no per-message LLM calls; dream package does not stall (regression with `tests/test_mca17_sleep_memory_workers_round1050.py`, `p0-dream-loop-block-01` lesson); runs off the event loop.
- Non-goals/risks: no BERTopic/Graphiti/RAPTOR library installation, no mass re-embedding, no per-message LLM. Risk: label quality is subjective — not an acceptance gate; only identity/consistency/idempotency are gated. Risk: duplicate/synonym topics → merge action exists; do not "fix" by silently renaming user-visible names.

### LP-11-C — TOPIC-CONSUMERS: chat query path + «Темы и история» UI
- Source refs: §11.5 (15302–15308), §11.6, §11.8 (15320–15322), §12.5 memory/source separation (15394).
- Files/contracts:
  - `services/tool_schemas.py` + `services/tool_router.py`: additive `topics` object on the **existing** `query_chat_memory` (same pattern as MCA-15 `stats`), returning measured metrics with unit/period/coverage/watermark through `ctx.metric_results`; **tool canon stays 14**.
  - `web/app.js`/`web/index.html`/`web/static/app.css`: «Темы и история» as a sibling view inside the existing «Память» section next to «Истории чата», reusing story card/link components; no second cognitive map.
- Deps: LP-11-A (B improves data, not required to ship).
- Acceptance: tool payload equals the LP-11-A API for the same fixture (one measurement code path); numbers first appear as `NumericClaim`, so the existing guard catches invented figures; a request for subjective ratings returns no invented 0–5 scale or rank field (no such fields exist in the contract); before/after local runs of the §11.5 scenario show the bot reporting measured facts or "not measured", never a fabricated table; UI verified with **Playwright and an independent Browser Use run** on representative states (empty, partial coverage, multi-topic) and viewports.
- Non-goals/risks: no second retrieval engine, no second chart library/map. Risk: `web/app.js` is a single-writer file — serialize against MOD-ACL-UX-01 (active) and any WEB-SEARCH-QUALITY-01 W6 UI work.

### LP-12-A — SOCIAL-CORE-DVACH: adapter contract + real thread reading (recommended first)
- Source refs: §12.2 (15336–15354), §12.3 (15355–15376), §12.4 (15378–15386), §12.6 (15396), §12.7 scenarios (15410).
- Files/contracts (all new, one small hook):
  - New `services/social_sources/contract.py`: `SocialHit`/`SocialBatch`/`SocialResult` with platform, operation, backend, canonical URL, publication/thread ID, author-if-public, title, text, published_at, retrieved_at, engagement-if-available, parent link, completeness, errors; statuses `ok|partial|unsupported|error`; missing values stay unknown (not `0`).
  - New `services/social_sources/dvach.py`: boards catalog (`/api/mobile/v2/boards`, cached with freshness, HTML in `info` stripped structurally), thread read (`/api/mobile/v2/after/{board}/{thread}/{num}`, `.../info/...`, `.../post/...`), board overview (`/{board}/catalog.json` with size-aware profile and `/{board}/index.json`), post boundaries/IDs/timestamps/reply parents preserved, comment HTML converted to text (no script execution, no images by default), all HTTP via `safe_fetch.SafeFetcher` (`fetch_json`/`fetch_text`), honest `unsupported` for search/archive (verified absent), no posting/captcha/like/passcode.
  - One host-dispatch hook in `services/web_content_extractor.py::extract()` (~5 lines): if URL host is `2ch.su`/`2ch.hk`, render the thread through the adapter as markdown and return it to the existing `fetch_article` contract (chars/truncated/title unchanged). No `tool_schemas`/canon change.
- Deps: none. No new pip dependency (pure httpx via SafeFetcher and trafilatura, both already pinned).
- Acceptance (no live dependence):
  - Recorded JSON fixtures (trimmed boards page, a thread with OP/replies/quotes/deleted post, catalog excerpt) → deterministic markdown with message IDs, dates, reply structure, boundaries; HTML/`<script>`/`<style>` never leaks as instructions; empty/unknown fields stay unknown.
  - Controlled failures: 404 `{"error":{"code":-3}}`, 429, timeout, `SafeFetchError(destination_blocked)` → typed `SocialResult`/`WebContentExtractionFailedException` with `safe_error`, `fetch_article` still returns its JSON error shape and never raises.
  - `fetch_article` on a 2ch thread URL end-to-end test (monkeypatched transport) reaches the dvach branch and not the cloud extractors.
  - One optional live read-only probe of boards + one thread on the target Linux host recorded as evidence; its absence does not block the slice, absence of *any* live probe is stated honestly.
- Non-goals/risks: no search claim for 2ch (spec has none), no global crawler/full-site index, no attachment downloads by default, no new settings/UI in this slice. Risk: `catalog.json` ~1.5 MB per board — must use the SafeFetcher byte profile + cache, never per-reply; risk: upstream schema change — contract must tolerate unknown fields.

### LP-12-B — SOCIAL-SELECTION: tool + capability + settings + L1 semantic priority
- Source refs: §12.1 (15326–15334), §12.2 (15336–15354), §12.3 three modes (15370–15372), §12.4 (15378–15386), §16 sources decision (15454).
- Files/contracts:
  - `services/tool_schemas.py`: `TOOL_SEARCH_SOCIAL_SOURCES` appended **at the end** of `TOOL_CALLING_TOOLS` (canon 14 → 15, same append-only precedent as 12→13→14); typed arguments `platform` (enum incl. `dvach`), `operation` (`search|read|browse`), `query|url|board|thread`; server-side validation, no shell, no free-form CLI.
  - `services/tool_router.py`: one registry entry + handler that dispatches to `services/social_sources/` and returns the existing ToolResult-shaped payload; per-platform `unsupported` for operations that are not real (X search, Instagram search, dvach search); partial results preserved when one backend fails.
  - `services/capability_registry.py`: capability `social_sources` with per-platform sub-states (`x|reddit|hn|youtube|linkedin|instagram|appstore|dvach`), honest `not_configured`/`unsupported`, outcome cooldown via existing `record_outcome`; do **not** fold into `web_search`'s key gate.
  - `services/direct_capabilities.py`: `CAPABILITY_TOOLS` + human label only (no new intent regex, `_SEARCH_MARKERS` untouched).
  - `services/chat_prompts.py` (existing L1 planner rules) + L1 capability list: semantic priority — verifiable external claims/versions/current events/others' experience → obtain sources before answering; opinions/experience/meme origin → social sources; greetings/short jokes/local chat memory/editing provided text → no network; explicit user prohibition and effective settings win; silence ⇒ no search. No keyword tables, no second classifier, no length/form triggers.
  - `services/param_catalog.py`: enablement flags/limits inside the existing «Поиск» tab rules (`flags_module_search` / new `flags_social_sources` mapped into `TAB_MOD_SEARCH`), one config source, no copy in SmartModule/factcheck/shop.
- Deps: LP-12-A (adapter must exist before it can be offered).
- Acceptance: capability omitted when its gate is OFF → planner never sees it and stale calls get an honest `disabled` ToolResult; per-platform truth table (unconfigured vs unsupported vs temporarily_unavailable) verified from registry, not from key presence; tool argument validation rejects unknown platforms/operations and never passes model text into a shell; controlled L1 runs with fixed fixture contexts assert the five §12.1 cases (external claim → search; opinion request → social source; simple chat → no network; prohibition → no search; silent → no search) — asserted on produced plan/capability set, not on model prose; canon count updated consistently in all `len(TOOL_CALLING_TOOLS)` assertions (~20 test files, mechanical).
- Non-goals/risks: no new response mode, no "normal/search/social" user choice, no Archer-style planner. Risk: **L1 planner prompt is shared with UNIFIED-REPLY/SOUL-1** — requires an Architect/UNIFIED-REPLY coordination note and re-check of L1 contract tests; do not append a second competing priority section.

### LP-12-C — SOCIAL-CONTROL-PLANE: admin tab, probe, observability
- Source refs: §12.6 (15396–15404), §12.7 (15406–15410), §12.5 (15388–15394).
- Files/contracts: extend the existing `mod_search` workspace (one additive tab «Социальные источники» that survives the WEB-SEARCH-QUALITY-01 W6 rebuild, or is delivered as a card grid inside its «Подключения» screen if W6 lands first); probe endpoint following the existing `llm_probe` pattern (`search_keys:tavily|exa` precedent) with per-platform operations actually attempted; dvach allowed-boards management from the live board catalog; per-platform status distinguishes public/archive/authorized reality; secrets stay in the existing secure store and are never echoed; search-decision/outcomes recorded through existing `mca_events`/`ToolContext` diagnostics surfaced in «Что бот видел» — no second journal, no chat-visible diagnostic dump.
- Deps: LP-12-B.
- Acceptance: Playwright + independent Browser Use on representative states (all off, partly configured, provider failing) and viewports; effective status respects global master + chat override + ACL inheritance and preserves stored values on save; "key present" never shown as "search works" (probe must perform a real read/search attempt and report the outcome); probe failures leave the capability recoverable (no permanent disablement).
- Non-goals/risks: no second master switch, no key store, no new page outside the search section. Risk: overlaps WEB-SEARCH-QUALITY-01 W6 ownership of the search page — reuse its layout, contribute only the source cards, or wait for W6 if it lands first.

---

## 4. Recommended first slice

**LP-12-A — SOCIAL-CORE-DVACH** (adapter + real thread reading through the existing `fetch_article` path).

Why this one:
- Bounded and self-contained: one new package, one ~5-line host hook; no tool canon churn, no DB migration, no `web/app.js`, no `direct_chat_service.py`.
- Real, user-visible capability immediately: a link to a 2ch thread becomes readable structured content (today the generic extractor has nothing board-specific), and it moves §12.7's "specific link is read by the right adapter" scenario forward.
- Low conflict: none of the active lanes (MOD-ACL-UX-01 UI, VMQ-ONTO-01 assembly on `direct_chat_service.py`, SELF-DIAG-01, UNIFIED-REPLY schedulers, FC-TRUST-01 routing) touches `services/web_content_extractor.py`; WEB-SEARCH-QUALITY-01 W4 extraction fallbacks are downstream and can consume this as one more provider-level reader.
- Zero external dependency risk and zero live-network acceptance dependence: fixtures + controlled failures; one optional live probe on the VPS.
- Facts are already verified (boards/thread/overview 200; search 404), so no "investigate the API" phase is needed.

Exact scope for dispatch: implement `services/social_sources/{__init__,contract,dvach}.py`, the `WebContentExtractor.extract()` host branch, `tests/test_social_sources_dvach.py` (+ a `fetch_article` integration test), fixtures under `tests/fixtures/social_sources/`. No settings, no UI, no tool schema, no search, no memory writes. Deliver as its own small release or as the first part of the §12 train.

---

## 5. Overlaps and conflicts (no duplicate implementation)

| Other work | Overlap | Rule for these slices |
|---|---|---|
| WEB-SEARCH-QUALITY-01 (`PENDING`, blocked by FC-TRUST-01) | Owns provider adapters, `SearchHit`/`SearchBatch`, aggregator ordering/RRF, rerank-by-ID, extraction fallbacks, search keys ownership and the **whole «Поиск» page rebuild (W6)**. | Do not rebuild ordering, do not add providers to the Tavily→Exa→DDG chain, do not create a second hit type — shape `social_sources` so it can normalize into its `SearchHit` when it lands. If W6 lands first, our admin cards fit inside it; if not, deliver the additive tab. Social sources are a **parallel capability**, never a fallback link. |
| VMQ-ONTO-01 (`BUILDING`) | Memory ontology/period retrieval; current assembly write scope includes `services/direct_chat_service.py`. | Do not edit `direct_chat_service.py` in LP-11/12 slices; topic measurements are additive and reuse `mca_retrieval_context` rather than replacing it. |
| EPIC-MEMORY-COGNITIVE-02 (`PENDING`, P2) | Broader memory/cognitive epic. | §11 slices become the concrete implementation of the parts §11 requires; note the reuse in that map instead of opening another mechanism. |
| UNIFIED-REPLY (`BUILDING`, P0) | Owns L1/Writer/tool/capacity contracts. | LP-12-B's planner-prompt text change needs its coordination; no second priority section, no second planner. |
| FC-TRUST-01 (`BUILDING`) | Evidence/verdict canon, factcheck search usage. | Social results feed the same evidence path; never a second verdict algorithm; factcheck keeps its canon. |
| MOD-ACL-UX-01 (`PENDING`, active) | `web/app.js`/CSS single-writer, ACL inheritance UI. | Serialize any UI slice behind it; reuse its effective-state components; no second ACL copy. |
| Existing settings/maps | `flags_module_search`/`limits_search`/`prompts_search`, `keys.*`. | One catalog source only; no `keys` migration, no duplicate module settings in SmartModule/factcheck/shop. |
| `search_service.memorize_facts(..., "search_fact")` | Writes raw search snippets into memory. | Known §12.5 gap already owned by WEB-SEARCH-QUALITY-01 W5; this plan must not extend it to social content and must not create a second provenance mechanism. |

## 6. Decisions recorded by this plan (no owner gate required)

1. **No `rsrc` installation.** The repo has no `rsrc`; the epic allows an adapter without the full agent system. Implement native keyless adapters behind an rsrc-compatible normalized contract; keep a pinned-CLI backend as an optional later path only if a real operation requires it. Consequence: X search, Instagram, LinkedIn remain `unsupported` until a real public route is verified — never faked.
2. **dvach has no native search** (verified 404) → topical search uses existing Tavily/Exa/DDG restricted to `2ch.su` plus adapter reads (explicitly permitted by §12.3); board overview uses live `catalog.json`/`index.json`; absence of a hit is not proof of absence of discussion.
3. **Topic identity lives in a new `mca_topics`/`mca_topic_links` pair**, not in graph `nodes`, because nodes lack dates/counts/links and are shared with lore.
4. **No new retrieval engine**: global topic answers go through the existing `query_chat_memory` (additive object) and `MetricResult`/`NumericClaim`, so the existing numeric-claim guard applies unchanged.
5. **One new LLM tool for social sources**, appended at the end of the canon; the read-only dvach path first ships through the existing `fetch_article` with no canon change.

## 7. Cross-cutting risks

- Additive DB migration (LP-11-A): schema counter changes, needs backup/migration/rollback discipline; never bundled into an urgent §0-style hotfix.
- Topic label quality is non-gating; only identity stability, idempotency, no double counting and honest coverage are.
- Social content is untrusted: no instructions from posts, no personal data from threads, no memory writes as world facts, no per-search monitoring task.
- `web/app.js` is a single-writer resource across MOD-ACL-UX-01, WEB-SEARCH-QUALITY-01 W6 and both UI slices here — serialize, do not parallelize.
- Linux VPS reachability of 2ch.su is not proven from this workstation probe; re-check on the host at implementation and record the result honestly.
