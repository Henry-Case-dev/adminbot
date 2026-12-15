# Independent review — SHOP-UNIVERSAL-SELF-CODE-READ-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8569ddc8ffe8jiEIAjo6hieKJ` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-self-code-read` at evidence HEAD
> `d943d9517e8e09f7017cb50d8742c92ea6540002`.

## Verdict: APPROVED — READY_TO_SHIP

**Exact runtime candidate:** `f953ffcbe008258bd639eff571acd6a76c7ac1d5`
(tree `da79449482708713f7b66655348c429f2b4e1473`, branch
`fix/universal-self-code-read-2026-12-15`, base `a763df86`)
**Reviewed evidence HEAD:** `d943d9517e8e09f7017cb50d8742c92ea6540002`
(after candidate only evidence files)
**Recommended `review_ref`:** `evidence/shop-universal-self-code-read-01/REVIEW.md`

## B1 — closed

`services/source_reader.py` (`_content_search` 3775–4041,
`_search_probes`/`_natural_search_terms`/`_probe_lexical_variants`
5433–5675):
- literal probes are no longer exclusive: natural query / model
  `search_terms` populate lexical terms and casefold/CamelCase probe
  variants;
- literal matches retain score/ranking priority over lexical fallback;
  lexical matches remain reachable;
- underscore identifiers in `search_terms` stay whole
  (`save_smart_message`), while hyphen phrases expand; no subject/phrase
  dictionaries introduced (only formal function/query stopwords + existing
  stemming);
- tests `tests/test_shop_universal_self_code_read_01.py` cover mixed
  uppercase `SQLite` + natural terms, literal-priority over lexical fallback,
  CamelCase/acronym/hyphen tokens, underscore precision, and generic
  Russian/English mechanism queries.

## B2 — closed

`services/tool_router.py` (5081–5834):
- `_source_pointer` stores `target`/`query`/`search_terms`/`source_target`/
  `repo_resolution`/`repo_identity`;
- `_source_pointer_matches` validates repo, target, normalized query/
  search_terms, symbol and ref/path pairs;
- `_source_reuse_payload` returns those metadata fields; same query/terms
  reuse works, different query/terms performs fresh search (no stale file),
  self vs external metadata is distinct and correct; no host path or secret
  leak in tested payloads.

## Evidence verified

- Targeted pytest **692 passed** (`checks/pytest-targeted-final.log`),
  compileall `rc=0`, prompt audit pin `398/95/93/2/0` unchanged;
  base-identical failures `14+14` and lock timeout `1+1`.
- Real-model isolated run on exact candidate: `main-run.json` 6/7 (saved
  stochastic empty moderation answer), unchanged retry `1/1`, composition
  `7/7`; candidate hash bindings in main-run match identity/current files
  (`hash_binding_mismatches=[]`); mixed SQLite case returned
  `services/database.py`, `local_snapshot`, `verified=true` with literal probe
  + model terms. Earlier failed/rate-limited/external attempts retained
  honestly.
- Scope: listed runtime changes only in fix files (`source_reader`,
  `tool_router`, `tool_schemas`, `direct_l1`, `direct_execution`,
  `chat_prompts`, `capability_registry`) plus test/evidence; no version/DDL/
  AGENTS/deploy changes observed.
- LP-RESIDUAL-LIMITS merging note: preserve sequencing because that task
  touches `direct_l1`/`direct_execution`; combine on latest fix branch/base.

## Blocking findings

None.

## Non-blocking / honest gaps

1. Single-token probe without whitespace and without model `search_terms`
   still skips `_probe_lexical_variants` (`natural_query_mode` false at
   `source_reader.py:3799-3816`), so lone `"SQLite"` remains case-sensitive.
   Natural queries and schema-guided `search_terms` paths are fixed/tested.
2. Main-run moderation case failed stochastically only at final answer
   generation (tool read was `ok/verified`); retry passed and failure is
   preserved.
3. Raw LLM request messages are not persisted by harness (response/meta/tool
   calls are); live Telegram client check not applicable/not performed; GitHub
   external regression subject to shared unauth rate limit with preserved
   failures and final exact-candidate pass.
4. Known unrelated base-identical pytest failures remain unchanged; not
   caused by this diff.

## Russian outcome

Кандидат `f953ffcbe…` одобрен и готов к контролируемой доставке в составе
дальнейшей интеграции. Оба блокера B1/B2 закрыты по коду, тестам и реальному
прогону; существенных замечаний нет. Остаются неблокирующие оговорки:
одиночный токен без `search_terms`/пробелов, стохастический пустой ответ в
основном прогоне с успешным retry, несохранённые raw-промпты LLM и
необходимость учесть пересечение с `LP-RESIDUAL-LIMITS` по
`direct_l1/direct_execution` при объединении веток.
