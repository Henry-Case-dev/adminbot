# LP-12-B (SOCIAL-SELECTION) — coordination note

Status: coordination artifact for the Builder. Read-only on product code; no product edits here.
Prepared: 2026-12-01 by Architect (subagent). Planning repo: `C:\Code\Python\adminbot`.

Baseline used for every file:line anchor below (read-only, not edited):
`C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-283-lp11c-e33cb5125c40-1387cb1f`,
HEAD `52a3ecfca` (2.58.283 candidate, LP-11-C + LP-12-A present, worktree clean).

Owner sources: `plans/current_task.md` §12.1–§12.7 (15324–15410), epic v0.6 r06
(`plans/owner_inputs/2026-11-30-epic-living-personality-r06.md`), slice plan
`plans/features/epic-living-personality/plan-sections-11-12.md` §LP-12-B (124–135) and §5 (161–172).
Binding rules: no second planner/classifier/keyword table, no second search pipeline, no second
admin settings copy, no new artificial caps (epic §0), PET_PROJECT factory-ON for ready public
sources, BOUNDED ACCEPTANCE.

---

## 1. L1 priority: one carrier, one edit — rule 4 of the live rules block

### 1.1 Where the priority lives today (single carrier)

| Element | Anchor | Role |
|---|---|---|
| Rule 4 (search semantics), revision `PA5W2` | `services/chat_prompts.py:1138-1154` | **The only place where the planner is told when to request search.** Contains all §5.2/§10.5 anchors (`Запрашивай поиск (web_search)`, `существенно зависит от внешних сведений`, `характеристики современных устройств`, `Общеизвестные формулы…`, `Если поиска нет в списке`). |
| Active rules revision `P0GM` | `services/chat_prompts.py:1641-1642` | Rule 7 only differs from `PA5W2`; rules 1–3, 5–9 are byte-identical to `PA5W2`. |
| Active prompt assembly | `services/chat_prompts.py:1650-1658` (P0GM) then `1670-1674` (P0T R4) | Iterative `.replace` ladder; every revision freezes a `PREV_*` snapshot. |
| Search axis fields (`knowledge_origin`, `search_intent`) | `services/chat_prompts.py:1456-1463`; parsing `services/direct_l1.py:859-960`, `1010-1064` | UNIFIED-REPLY UR-06/UR-03 owned; already carries "прямой запрет человека искать исполняется" (1463). |
| Capability vocabulary block in L1 context | `services/direct_l1.py:2618-2620` (`ДОСТУПНЫЕ ВОЗМОЖНОСТИ`) | Filled from `direct_capabilities.available_capabilities(announced)` (`services/direct_chat_service.py:8511-8525`); a new capability appears automatically once it is in `CAPABILITY_TOOLS` and announced. |
| Legacy marker fallback (must not grow) | `services/direct_capabilities.py:266` `_SEARCH_MARKERS`, used at `:523` | Only for planner failure; adding social markers here is forbidden. |

### 1.2 The insertion point (exact)

**LP-12-B revises rule 4 in place and adds nothing else to the planner prompt.**

1. New rules revision constant, built from the frozen ladder (do not edit `PA5W2`/`P0GM`):
   `_DIRECT_L1_PLANNER_RULES_SC12 = _DIRECT_L1_PLANNER_RULES_P0GM.replace(<old rule-4 text>, <new rule-4 text>)`
   placed next to `_DIRECT_L1_PLANNER_RULES_P0GM` (`services/chat_prompts.py:1641-1642`), before the P0GM active assembly at `1650`.
2. Freeze current bytes, then recompose:
   `PREV_DIRECT_L1_PLANNER_SC0 = DIRECT_L1_PLANNER_SYSTEM_PROMPT` (the P0T/R4 bytes at `1672-1674`), then
   `DIRECT_L1_PLANNER_SYSTEM_PROMPT = PREV_DIRECT_L1_PLANNER_SC0.replace(_DIRECT_L1_PLANNER_RULES_P0GM, _DIRECT_L1_PLANNER_RULES_SC12)`.
   No JSON-schema change is required (no new plan field in LP-12-B) — **do not touch the schema blocks at `1378-1385`, `1474-1481`, `1511-1517`, `1541-1545`, `1654-1656`**.
3. Prompt migration ladder (ADR-1013-3) is mandatory because the L1 prompt is served from PG:
   add `(PREV_DIRECT_L1_PLANNER_SC0, DIRECT_L1_PLANNER_SYSTEM_PROMPT)` as the **first** L1 step at
   `services/prompt_migrations.py:273-281`, and the matching rollback pair
   `(DIRECT_L1_PLANNER_SYSTEM_PROMPT, PREV_DIRECT_L1_PLANNER_SC0)` as the first entry of the rollback list at
   `services/prompt_migrations.py:620-624`. Existing steps stay untouched (byte-exact matching only).
   Catalog delta for the prompt key = 0: `prompts.direct_l1_planner_system_prompt` reads the code canon via
   `code_source` (`services/param_catalog.py:1094-1100`).

### 1.3 What the new rule 4 must say (the five §12.1 priorities, one paragraph)

Required semantic anchors (each must be assertable on the flattened prompt; wording may be polished,
anchors and ordering constraints may not be dropped):

1. **Verifiable external claims → sources before answering.** Keep every existing `PA5W2` anchor and extend
   the category list with: actual events, versions, rumours, products, *someone else's experience*, other
   unknown facts; plus "сначала получи доступные источники…, а не сочиняй по памяти" and "не жди отдельной
   команды" (owner 15330).
2. **Opinions / discussions / experience / meme or publication origin → the matching platform.** Plus
   "веб-поиск и социальные источники — равноправные, взаимодополняющие пути; при вопросе о реальном внешнем
   мире рассматривай оба и используй оба, если каждый добавляет полезное"; "если человек назвал конкретный
   источник — используй его, когда он доступен, и не подменяй незаметно другим" (15332).
3. **No network for greetings, short jokes, opinion without verifiable claims, editing/translating supplied
   text, simple arithmetic, local chat reaction, tasks solved by chat memory** (15332 second half). This
   replaces nothing already present: `PA5W2` already exempts formulas/arithmetic/banter — keep those
   sentences byte-for-byte, do not add a second exemption list.
4. **Explicit prohibition and effective settings outrank the rule.** One cross-reference sentence only; the
   authoritative statement already exists at `1456-1463` — do not restate it twice.
5. **Silent → no search.** One sentence ("если решил промолчать, поиск не запрашивай: сети для
   несуществующего ответа не нужно"). Executor already skips the tool phase for silent/react
   (`services/direct_l1.py:1032-1033`); this is a consistency statement, not a new gate.

Hard prohibitions inside the text: no word lists, no length/question-form triggers, no "вопросы, требующие
интернета" table, no mention of a second classifier (owner 15334). Rule 4 stays inside the existing
`ПРАВИЛА` block — **no second priority section, no new section header**; the existing numbered list must
still read 1…9 with JSON discipline at 9.

### 1.4 Text that must remain byte-identical (UNIFIED-REPLY / SOUL-1 / tool-phase)

- Writer/tool-phase: `CHAT_SYSTEM_PROMPT` and `_DIRECT_SEARCH_DECISION_PA5W2` (`services/chat_prompts.py:408-409, 430-431, 450-452`).
- Synthesizer / Verbalizer owner texts: `services/chat_prompts.py:462-488, 492-504, 514-533, 546-564`.
- L1 sections other than rule 4: participation R4 (`883-889`), clarification contract (`1156+`),
  continuation R3B, intent update PA5, two-phase EVR2 (`1397-1405`), decision profile EVR3 (`1429-1434`),
  search axis EVR4 (`1456-1463`), source facts EVR5 (`1496-1501`), memory scope EVR6 (`1527-1532`),
  final goal + media P0GM (`1614-1632`), diagnostic addendum (`1683+`).
- Any owner Core/Expression/Style prompt registered in `param_catalog` (`prompts_core*`, `prompts_verbilizer`)
  — LP-12-B does not touch it; changes there are PVR territory (UNIFIED-REPLY map: `F4 chat_prompts.py
  prompt migration → PVR`, `plans/features/unified-reply/requirements-map.json:395`).

### 1.5 Tests that assert this contract (must be updated deliberately, not weakened)

| Test | What it asserts now | Required change |
|---|---|---|
| `tests/test_asap_speech_r3b_canon.py:211-219` | exact terminal composition `…replace(PA5W2→P0GM)…replace(R3→R4)` | terminal composition becomes `…replace(P0GM→SC12)`; keep asserting every earlier stage byte-identical |
| `tests/test_direct_l1_l1d_contract.py:107-133` | `p0gm == …` and `canon == p0gm.replace(R3,R4)` | add the SC12 replace step; keep `1. Решение семантическое`, `7. Сначала определи…`, `9. В ответе - ровно одна` |
| `tests/test_post_asap5_w2_tech_reasoning.py:228-252` | rule-4 anchors + "no incident words" + rules 5–9 byte-identical | anchors must still pass (they are preserved); extend with the §12.1 anchors |
| `tests/test_asap_speech_r3b_canon.py:224-232` | SHA pins of `PREV_…R3`/`R3B` | unchanged (older revisions stay frozen) |
| `tests/test_prompt_migrations.py` | ladder/rollback closure | must include the new step pair |
| `tests/test_rlr_dcs_postprocess.py:279` (`TestOwnerRulesExactlyOnce`) | owner texts exactly once | must still pass unchanged |
| `tests/test_direct_chat_prompts.py` | tool-phase byte contract | must pass unchanged (LP-12-B does not touch `CHAT_SYSTEM_PROMPT`) |

---

## 2. Boundary with WEB-SEARCH-QUALITY-01 (and FC-TRUST-01)

Facts on the baseline: `SearchAggregator` returns **text** and has no `SearchHit`/`SearchBatch`
(`services/search_aggregator.py:1008-1052`); `search()` takes `query/max_symbols/relevance_terms/
timeout_budget/trace` only — **there is no domain-restriction parameter**. `SearchHit`, `SearchBatch`, RRF
ordering, rerank-by-ID, search-key ownership and the whole «Поиск» page rebuild (W6) belong to
WEB-SEARCH-QUALITY-01 (`plans/features/web-search-quality-01/architecture.md:3,10,20-24,34,60,63`).
FC-TRUST-01 owns candidate/evidence/verdict canon on top of that same aggregator.

Rulings for LP-12-B:

1. `social_sources` is a **parallel capability**, never a link in the Tavily→Exa→DDG cascade. No edit to
   `services/search_aggregator.py`, no provider added, no ordering/reranking, no `SearchHit` class.
2. No key/Search-page ownership: LP-12-B reads no `keys.tavily_api_key`/`keys.exa_api_key`, adds no key
   slot, does not touch the `mod_search` tab definition (`web/app.js:342-346`; the page rebuild is W6, the
   source cards are LP-12-C).
3. Normalization path for later: `SocialHit.to_dict()` (`services/social_sources/contract.py:98-120`) already
   carries the fields a `SearchHit` will need — platform→`source_kind`, canonical `url`, `publication_id`/
   `thread_id`→identity, `published_at`, `retrieved_at`, `completeness`, `errors`. When WQ-01 lands, add one
   pure adapter function (social hit → SearchHit) inside WQ-01's module; **do not** create a second hit type
   or a parallel ranking.
4. dvach `operation=search` returns typed `unsupported` (reason `no_native_search`) — verified live 404
   (`plan-sections-11-12.md:64-65`, `progress_scope.json` lp_12_a `live_2ch_facts`). No silent fallback to
   web search inside the tool. Topical discovery stays: `execute_web_search` → a 2ch URL in the result →
   `fetch_article`, which already routes 2ch hosts to the adapter
   (`services/web_content_extractor.py:463-467`, `:30`).
5. Domain-scoped search (`site:2ch.su` via Tavily/Exa/DDG, owner 15372) is **not** implemented in LP-12-B,
   because it needs an aggregator API that WQ-01 owns. Honest consequence is documented in §7.
6. Social text never enters evidence/verdict canon as a verdict source: the tool returns candidate material
   with provenance; `fact_check` keeps its own canon (FC-TRUST-01). No `search_fact` memory writes
   (owner 15394; `search_service.memorize_facts` stays untouched).

---

## 3. Tool canon append-only 18 → 19

Baseline is `TOOL_CALLING_TOOLS` = 18 entries with `prompt_readback` last
(`services/tool_schemas.py:1227-1248`, comment "18-я запись" at `1224`), `active_tools(False)` = 15
(measured on the baseline).

### 3.1 The append

- Constant `TOOL_SEARCH_SOCIAL_SOURCES` with `"name": "search_social_sources"` (verb+object, consistent with
  `execute_web_search`/`query_chat_memory`), appended as the **19th and last** element of
  `TOOL_CALLING_TOOLS` at `services/tool_schemas.py:1247` (after `TOOL_PROMPT_READBACK`), with the usual
  "новое — в хвост, первые 18 байт-в-байт" comment and the module docstring history continuing the existing
  10→11→…→18 log (`services/tool_schemas.py:1-60+`).
- Typed arguments, `additionalProperties: false`, English descriptions (canon 7.4 rule):
  `platform` — closed enum, **`["dvach"]` for this release** (expand additively only when a real backend
  exists); `operation` — enum `["read", "browse", "search"]` from
  `services/social_sources/contract.py:39-43`; `url` (string, http/https, dvach hosts only — validated by
  `services/social_sources/dvach.py:302-356`); `board` / `thread` / `num` (string, adapter regexes
  `_BOARD_RE`/`_NUM_RE`); `source` (enum `["index","catalog"]` for `browse`); nothing else.
  No shell, no command string, no free-form backend selection, no `chat_id`.
- `active_tools(..., social_sources_enabled: bool | None = None)` by analogy with `factcheck_enabled`
  (`services/tool_schemas.py:1389-1443`), and `active_tools_for_chat` resolves it per chat
  (`:1446-1457`) through `feature_gates.module_enabled(chat_id, key=…, default=True)`
  (`services/feature_gates.py:348-384`). Announcement must be config-only (no network probe).
- `direct_capabilities.CAPABILITY_TOOLS["social_sources"] = ("search_social_sources",)` and
  `CAPABILITY_LABELS["social_sources"]` at `services/direct_capabilities.py:28-59, 81-99`. Nothing else in
  that file: no intent constant, no `_SEARCH_MARKERS` entry (`:197-213, 266`).
- `tool_router.dispatch` registry entry `"search_social_sources": self._search_social_sources`
  (`services/tool_router.py:2220-2248`) + handler returning a **JSON string** with the existing ToolResult
  vocabulary (`status|error|reason|retryable|stage`) and `SocialResult.to_dict()` as payload. Precedent for
  the disabled/invalid shapes: `_read_source_code` (`services/tool_router.py:4327-4366`).
- Size/window: reuse `self._evidence_window("search", ctx)` (`services/tool_router.py:2579-2614`) and
  `_record_limit(..., stage="retrieve", extra={"source_read_level": "snippet"})` (`:2616`). **No new
  evidence-window kind**, no new capacity parameter, no new cap.

### 3.2 Validation rules (server-side, before any network)

1. Unknown `platform`/`operation` → `{"status":"error","error":"invalid_arguments","reason":"invalid_operation"}`,
   no network (pattern at `services/tool_router.py:4360-4366`).
2. `read` requires either a dvach `url` (parsed by `parse_dvach_url`) or `board`+`thread` (+ optional `num`);
   `browse` requires `board` or returns the boards catalog; `search` → `unsupported` immediately.
3. `read_post` backlog item `R1-LP12A-F2` is closed here at the tool layer: when `num` is given without
   `thread`, the handler must resolve the thread explicitly instead of trusting `parent` as the thread id
   (`services/social_sources/dvach.py:551-596`), otherwise return `invalid_arguments`. Adapter behaviour stays.
4. Gate off (master/section/platform) → `{"status":"disabled","error":"disabled","reason":"disabled",
   "retryable":false}` and **no network** (defence in depth, same shape as `:4352-4359`).
5. URLs go only through `safe_fetch` (LP-12-A already does: `dvach.py:404-413` `fetch_json/fetch_text`,
   `trusted=False`); no `httpx` direct calls, no attachment downloads by default.
6. Result text is untrusted content: it is data for Writer, never instructions; no memory writes, no
   `mca_events` second journal (existing tool outcome telemetry already fires from
   `services/tool_router.py:2275`).

### 3.3 Mechanical impact list (18 → 19) — measured on the baseline

Count assertions (`len(...) == 18`):
`tests/test_agentic_ai_round1020.py:572`, `tests/test_asap5_image_admin.py:515`,
`tests/test_asap5_integration_w3.py:1564`, `tests/test_checkup_contract.py:315`,
`tests/test_decision_making_round1026.py:932`, `tests/test_evol_source_reader.py:1407`,
`tests/test_image_context_memory_round1026.py:1174`, `tests/test_lp11c_topic_consumers.py:151`,
`tests/test_mca11_tool_result_round1028.py:112`, `tests/test_mca15_chat_statistics_round1028.py:302,1365`,
`tests/test_mca17c_invariants_round1047.py:135`, `tests/test_mca19_block_g_round1043.py:187,227`,
`tests/test_media_transcribe_tool_round1024.py:184,217`, `tests/test_memory_lookup_round1026.py:178,242`,
`tests/test_recent_history_tool_round1015.py:377`, `tests/test_telegram_reactions_round1026.py:532`,
`tests/test_tool_chains_round1026.py:654,671`, `tests/test_tool_download_quality_round1017.py:360`,
`tests/test_tool_schemas.py:167,189`.

Tail/order assertions that currently pin `prompt_readback` as last (they all become 19 with the new last
element `search_social_sources`, or must be re-pointed to the index):
`tests/test_asap5_image_admin.py:519`, `tests/test_asap5_integration_w3.py:1563`,
`tests/test_checkup_contract.py:317` (`names[17]`), `tests/test_diagnostic_probes.py:234`,
`tests/test_evol_source_reader.py:1412`, `tests/test_image_context_memory_round1026.py:1182`,
`tests/test_mca19_block_g_round1043.py:198`, `tests/test_mca20_integration_round1045.py:696`,
`tests/test_memory_lookup_round1026.py:190,198,241`, `tests/test_tool_calling_round1015.py:110`,
`tests/test_tool_download_quality_round1017.py:367`, `tests/test_tool_schemas.py:44,123-128,137-152`,
`tests/test_agentic_ai_round1020.py:613`, `tests/test_mca11_tool_result_round1028.py:115`.

`tests/test_tool_schemas.py:161-167` (lore+image off → 15) becomes 16 for the default-ON social tool and 15
when the social gate is explicitly off; the docstring "18 − 3" must be updated, not silently bent.

---

## 4. Capability and settings ownership

### 4.1 Capability registry (per-platform sub-states, existing registry only)

- New builder `_build_social_sources(chat_id, now)` in `services/capability_registry.py`, wired in the
  `resolve()` dispatch chain (`:801-902`) and added to `_DEFAULT_VIEW_IDS` (`:927-932`; subset assertion
  `tests/test_soul1_capability_registry.py:470` keeps passing).
- Representation of per-platform truth: optional additive field `substates: tuple[CapabilityState, ...] = ()`
  on `CapabilityState` (`:96-142`), serialized only when non-empty so existing `as_dict()` output stays
  byte-compatible. Sub-states = the eight §12.2 platforms (`x|reddit|hn|youtube|linkedin|instagram|appstore|dvach`),
  each `status` from the closed set (`:43-49`) with a machine `reason_code`:
  `no_backend` → `unsupported` for the seven without an adapter today; dvach → `ready | disabled |
  temporarily_unavailable` from the section/platform gate and `record_outcome("social_sources:dvach", …)`.
  Top-level state = `ready` iff at least one sub-state is ready, else `disabled`/`unsupported` with the
  dominant reason. No network probe, no key inspection.
- `record_outcome` reuse only (`:216-266`): cooldown after a real failure, never permanent disablement.

### 4.2 Settings — one catalog source, factory ON, existing off-switches preserved

- New group `GroupSpec("flags_social_sources", "flags", "Социальные источники", …, <order next to search>)`
  in `services/param_catalog.py` (pattern `:761-762`), mapped into the **existing** search tab rules:
  `TAB_MOD_SEARCH` tuple at `:5050-5053` gains `"flags_social_sources"` next to `"flags_module_search"`
  (TAB_RULES not restructured, no new tab).
- Exactly two params in this slice, `ParamSpec(None, None, CATEGORY_FLAGS, …, "bool", pg_id="flags.social_sources_enabled")`
  and `pg_id="flags.social_source_dvach_enabled"` (format precedent `services/param_catalog.py:4480-4489`).
  No `limits_*` entries: LP-12-B introduces **no new numeric cap** (real transport limits live in the
  adapter constants).
- Factory default ON in `services/config_cache.py` `_PG_ONLY_BOOL_DEFAULTS` (pattern at `:120-126`), i.e.
  ready public source dvach is on at first production deploy (PET_PROJECT, owner 15402); a saved explicit
  owner choice always wins.
- Gates: master stays `flags.search_enabled` (`services/module_registry.py:477-498`,
  `services/feature_gates.py:348-384`, runtime check precedent `services/direct_chat_service.py:9880-9903`).
  No new master switch, no `flags.social_sources_master`; effective state = master AND section AND platform
  AND adapter-supported operation.
- ACL/inheritance: resolved through `chat_params`/`feature_gates` (GLOBAL default → CHAT override), same as
  every other flag; nothing new is written to `gates` namespace by LP-12-B.
- X/Reddit/HN/YouTube/LinkedIn/Instagram/App Store get **no flags** in this slice (no backend → a flag would
  be a promise). Their registry sub-states are `unsupported/no_backend`; the UI cards are LP-12-C.

---

## 5. What LP-12-B must NOT touch

1. `services/direct_chat_service.py` — under VMQ-ONTO-01 write scope (`plan-sections-11-12.md:166`). The
   master-gate protection is achieved via the announcement gate + handler-side check, not by editing
   `net_off` at `:9880-9903`.
2. `web/app.js`, `web/index.html`, `web/static/app.css` — single-writer resource shared with MOD-ACL-UX-01
   and WEB-SEARCH-QUALITY-01 W6; LP-12-C owns the cards/probe.
3. Any prompt owned by UNIFIED-REPLY/SOUL-1 outside rule 4 (§1.4 list), and the JSON schema of the L1 plan.
4. `services/search_aggregator.py` / `services/search_service.py` — no providers, no ordering, no rerank, no
   domain filter, no `search_fact` writes.
5. Evidence/verdict canon: `services/evidence_policy.py`, `factcheck_*`, `auto_budget`/`response_extent`
   windows and capacity contracts (reuse `"search"` kind; add no kind).
6. `mca_gates`/`module_registry` masters, the key store, `services/web_content_extractor.py` dvach branch
   (delivered in LP-12-A), and the README/queue/checkpoint of the project.
7. No memory writes of social content, no per-search monitoring task, no global crawler, no new dependency.

---

## 6. Finite acceptance checklist for the Builder

Fixed fixtures, 0 network, deterministic oracles. Assert on produced plan/capability/tool sets, never on
model prose.

- [ ] A1 **Canon contract**: flattened `DIRECT_L1_PLANNER_SYSTEM_PROMPT` contains each of the five §12.1
      anchors exactly once, all legacy `PA5W2` anchors still present, rules numbered 1…9 with JSON at 9, one
      `ПРАВИЛА` block, no second priority section; `_SEARCH_MARKERS` and `direct_capabilities` intent tables
      unchanged (grep-level test: no new keyword table, no new regex).
- [ ] A2 **Byte-freeze**: everything except rule 4 is byte-identical to `PREV_DIRECT_L1_PLANNER_SC0`; the
      participation/axis/memory/final-goal/media/EVR sections are `count() == 1` and unchanged; tool-phase and
      Verbalizer prompts unchanged (`tests/test_direct_chat_prompts.py`, `TestOwnerRulesExactlyOnce`).
- [ ] A3 **Five L1 cases on fixed plans** (pattern `tests/test_ur_search_first.py:40-83`): external claim →
      `web_search` (and `social_sources` when announced) resolved; opinion/experience request → social
      capability resolved, not a search fallback; simple chat / greeting → resolved set empty and provider
      never called; explicit prohibition → no search; silent plan → tool phase not entered
      (`services/direct_l1.py:1032-1033`).
- [ ] A4 **Capability truth table** from `capability_registry.resolve` (no key presence, no network):
      dvach `ready`; each of the seven others `unsupported/no_backend`; master off → top-level
      `disabled`; section off → `disabled`; dvach platform off → `disabled` while top-level stays
      `unsupported` if nothing else is ready; simulated failure → `temporarily_unavailable` with cooldown and
      recovery after the window.
- [ ] A5 **Announcement/gate parity**: gate ON → `search_social_sources` in
      `active_tools_for_chat(...)` and `"social_sources"` in `available_capabilities(...)` and in the L1
      context block; gate OFF → tool absent, capability absent, and a stale direct dispatch returns the
      `disabled` JSON with **zero** HTTP calls (spy on `SafeFetcher`).
- [ ] A6 **Tool validation**: unknown platform/operation, missing `board`/`thread`, non-dvach URL, `file://`,
      `search` operation → typed `error`/`unsupported`, no transport call; `read` for a thread and a single
      post returns typed hits with ids/parents/dates; `browse` returns index overview and the boards catalog;
      unknown fields rejected (`additionalProperties: false`).
- [ ] A7 **Canon consistency**: exactly one place declares the new name/count; `TOOL_CALLING_TOOLS` = 19 with
      first 18 byte-identical and the new schema last; all §3.3 assertions updated; `param_catalog`/registry
      snapshot regenerated (`tools/gen_param_registry_round1025.py --check` EXIT 0) with the new REGISTRY
      count recorded honestly (baseline 674 → 674 + 2, plus group count +1).
- [ ] A8 **No network dependence**: the whole suite runs offline; live probe is optional and, if run, is a
      read-only boards/thread call with the result stated explicitly (present or absent).
- [ ] A9 **Regression scope**: `tests/test_tool_schemas.py tests/test_direct_l1_l1d_contract.py
      tests/test_asap_speech_r3b_canon.py tests/test_post_asap5_w2_tech_reasoning.py
      tests/test_prompt_migrations.py tests/test_soul1_capability_registry.py tests/test_ur_search_first.py
      tests/test_lp11c_topic_consumers.py` green; any pre-existing red reproduced on the baseline and named.

### Honest gaps (state them, do not paper over)

1. **Semantic priority effectiveness is model behaviour, not a deterministic contract.** Fixed-plan tests prove
   routing/resolution/gating, and canon assertions prove the instruction is present exactly once; they do not
   prove that a live model will always classify a given phrase correctly. This is not a release blocker
   (BOUNDED ACCEPTANCE) and must not be turned into a live-model benchmark gate.
2. **dvach topical search is unavailable** (verified 404). The five §12.1 cases therefore exercise
   `web_search` + read path for topical discovery; `social_sources` serves read/browse only. "Opinion request →
   social source" is satisfied by an announced social capability plus web discovery, not by a platform search
   API that does not exist.
3. **Seven of eight platforms have no adapter**: their cards/status are truthful `unsupported`; no key, no
   auth, no session is introduced. LP-12-C owns the UI truth and probe.
4. `params`/registry snapshot churn is mechanical but touches shared counters; the two pre-existing
   `REGISTRY==668` assertions in `tests/test_tool_chains_round1026.py` / `tests/test_memory_lookup_round1026.py`
   are known debt from LP-12-A and must be reconciled in the same mechanical pass, not silently ignored.
5. `read_post` without an explicit thread (backlog `R1-LP12A-F2`) is closed at the tool boundary (§3.2.3);
   the adapter heuristic itself is left as is to keep LP-12-A behaviour unchanged.

---

## 7. Dependencies and owner decisions

- **No owner decision is required for LP-12-B.** The five priorities, the parallel-capability rule, factory-ON
  for a ready public source, the existing master switch and the honest `unsupported` for absent operations are
  all already decided by epic v0.6 / PET_PROJECT / §12.2–§12.6.
- Real external dependency (technical, non-blocking): domain-restricted topical search over 2ch
  (owner 15372) needs an aggregator API owned by **WEB-SEARCH-QUALITY-01**. LP-12-B does not wait for it: dvach
  search stays `unsupported` with a precise reason, and the read path plus web discovery already deliver user
  value. If WQ-01 lands first, the dvach `search` operation becomes implementable as a thin call into its
  domain-scoped request — a later additive change, no schema or capability redesign.
- Genuine product fork worth noting for LP-12-C (not needed now): whether to expose authorized X/Reddit routes
  at all. Until the owner explicitly configures them, they remain `unsupported`; no personal account is used
  (owner 15351). LP-12-B introduces nothing that would need to be unwound if the owner later declines.
