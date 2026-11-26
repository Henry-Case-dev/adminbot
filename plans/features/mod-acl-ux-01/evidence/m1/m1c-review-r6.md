# MOD-ACL-UX-01 · M1-C — независимое ревью r6 (закрытие R5-F01/F02)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Кандидат:** `681bf976d36997360cb2a1450a4e294984293a1b` (ветка `feat/mod-acl-m1c`, запушена; тест `a94005981`, evidence `681bf976d`).
**Предыдущий tip:** `0a110a17314109b463e58ca77fbeac40ae8f0b98` — r5 `NEEDS_FIXES` (R5-F01/F02).
**База:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` — 2.58.251.
**Дизайн:** `m1c-choke-point-design.md`, sha256 `612dd9efa7a7aed6a4a54df2641b1f302f5f527a0ac5fda094c4e7443fc8afa9` (сверен).

## Вердикт: APPROVED_FOR_RELEASE_PREPARATION

R5-F01 и R5-F02 закрыты. Продуктовый код в этом раунде не менялся (`git diff 0a110a173..681bf976d`
— только тесты и evidence), поэтому принятое в r4/r5 поведение (шесть r3, correlation/snapshot/ring,
fallback) сохраняется. Инвентарь кэшей теперь включает оба сырых источника с поверхностями и
гейтами; мой grep не нашёл других кэшей с текстом промпта/композита. AST-сканер переписан на карту
модуль→члены с разворотом dotted-цепочек; RED старого сканера 11 failed/2 passed, GREEN 13 passed;
мои дополнительные формы `import services as s` и `pr._FACTORY_TEXTS` ловятся. Остаются только
статические пределы (star import/assignment alias) — не реалистичны для этого кода (0 star imports)
и прикрыты поведенческим инвариантом A; не блокер.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/m1/m1c-review-r6.md",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "681bf976d36997360cb2a1450a4e294984293a1b",
  "product_candidate": "same as 0a110a173 (no product code changed this round)",
  "previous_tip": "0a110a17314109b463e58ca77fbeac40ae8f0b98",
  "base": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "base_version": "2.58.251",
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4",
  "reviewed_at": "2026-11-26T19:14:25.428875+12:00",
  "r5_closure": {
    "R5-F01": {"status": "CLOSED", "note": "8.2.1 lists ConfigCache and chat_params._chat_params_cache with storage/surfaces/gates; _FACTORY_TEXTS wording corrected to 'no web consumer + AST'; my grep found no other cache with prompt/composed text; my raw-store surfaces are gated (no current leak)."},
    "R5-F02": {"status": "CLOSED", "note": "AST scanner is a module->members map with dotted Attribute chains; 13-form self-test; RED on the old scanner 11 failed/2 passed, GREEN 13 passed; my forms import services as s and pr._FACTORY_TEXTS are detected."}
  },
  "inventory_completeness": {
    "statement": "Complete for the requested class (caches with prompt or composed text).",
    "added": ["services.hot_config.ConfigCache", "services.chat_params._chat_params_cache", "prompt_registry metadata caches", "_emitted_reasons"],
    "checked_no_prompt_text": ["_provider_calls (inspector + publications ids)", "_manifests (inspector gated)", "_last_layers/_diffs/_turn_refs", "direct_l1._turn_trace (TurnRequest.raw_text only)", "turn_trace._turns (_scrub digests)", "_PROMPT_OP_RESULTS", "_FACTORY_TEXTS (no web consumer, AST)", "_LEARNING_ERROR_DETAILS", "mca_events._pending (codes/digests; style_event_payload excludes rule text)", "direct_chat_service._expression_raw (bool/mode/ts)", "oversight/lore/style bans/source reuse (not prompt instructions)"],
    "missing": []
  },
  "per_row": {
    "MAC-S10-13": {"verdict": "BINDABLE", "bindable": "VERIFIED (with the documented design 8 global boundary and the inspector narrowing recorded)", "note": "Six r3 behaviours + correlation/snapshot/ring closed; cascade inventory complete; only the global /api/config and debug boundaries remain, both documented owner-level product decisions."},
    "MAC-S4-171": {"verdict": "READY_FOR_LIVE_NOT_VERIFIED", "bindable": "READY_FOR_LIVE (UI blobs unchanged from r1)", "note": "web/app.js 140a0dd6f, web/index.html 6eeeca285."},
    "MAC-S4-172": {"verdict": "PARTIAL_ROW_STAYS_PENDING", "bindable": "PENDING", "note": "Unchanged from r1; chat/Telegram and telemetry not covered."}
  },
  "findings": {
    "blocking": [],
    "backlog": [
      {
        "id": "M1C-R6-F01",
        "class": "BACKLOG_ONLY",
        "title": "Static AST limits: star import and assignment alias are not detected",
        "impact": "from services.prompt_text import *; system_scope(...) and pt = services.prompt_text; pt.system_scope(...) pass. The codebase has 0 star imports; the assignment is dataflow, outside the import-form scanner; behavioral invariant A is the backstop.",
        "disposition": "Optional: handle ImportFrom alias.name == '*' by binding forbidden members; document the dataflow limit."
      },
      {
        "id": "M1C-R6-F02",
        "class": "BACKLOG_ONLY",
        "title": "Invariant A still one-method/header-only sweep",
        "impact": "A text-returning POST branch of a mixed route or a route taking chat only from body/path without the header is not swept; templates/files/SSE are captured by resp.content.",
        "disposition": "Extend method and no-header variants if a new route appears."
      },
      {
        "id": "M1C-R6-F03",
        "class": "BACKLOG_ONLY",
        "title": "Global boundary and inspector narrowing remain documented residuals",
        "impact": "Without X-Chat-Id, /api/config and speech global values are visible to any TMA role (design 8); chat persona-editors lose the saved snapshot/ring text (global admin sees). Both accepted for this row.",
        "disposition": "Owner-level product decision; not changed by M1-C."
      }
    ]
  },
  "tests": {
    "lock_and_invariant": {"command": "pytest tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py tests/test_mod_acl_ux_01_m1c_prompt_text_invariant.py -q", "result": "97 passed", "reproduced_by_reviewer": true},
    "ast_redgreen": {"old_scanner": "11 failed / 2 passed", "new_scanner": "13 passed", "reproduced_by_reviewer": true, "method": "r5_ast_redgreen.py on a temp copy of the candidate tree; file restored, sha256 unchanged"},
    "product_diff": "git diff 0a110a173..681bf976d = tests + evidence only; no services/web/app.js/index.html change",
    "regression": "r5 40-file set base = candidate 20 failed/1205 passed, identical; builder's 41-file archival set 22 failed/1096 passed/2 skipped on both; product unchanged this round"
  },
  "base_red": {
    "r5_behaviour": "old 73c38477b correlation/snapshot/ring 200+mark -> candidate 403/200-no-text/200-no-text; six r3 old 200/200/404/409 -> 403",
    "ast": "old scanner misses dotted services.prompt_text/system_scope, services.prompt_registry._effective_prompt_raw, _FACTORY_TEXTS, journal_write_scope -> 11 failed; new 13 passed"
  },
  "probes": {
    "my_ast_forms": {"import services as s; s.prompt_text.system_scope": "caught", "from services import prompt_registry as pr; pr._FACTORY_TEXTS": "caught", "star import": "missed (non-blocking; 0 star imports in repo)", "assignment alias": "missed (non-blocking; dataflow; A backstop)", "set_scope outside allowed": "caught"},
    "inventory_grep": "module-level text/cache patterns over services/** and web/**; no additional cache with prompt/composed text; raw ConfigCache/chat_params listed with gates",
    "factory_texts_rg": "no web match for _FACTORY_TEXTS/_factory_text_raw/_effective_prompt_raw/_factory_text_impl/_effective_prompt_impl",
    "fail_closed": "unchanged from r4 (prompt_text.py a2fe44b2): degraded scope denies"
  },
  "write_scope_violations": [],
  "deployability": {
    "status": "APPROVED_FOR_RELEASE_PREPARATION",
    "postdeploy_gate": [
      "Served blobs (product unchanged since 0a110a173): web/api/speech.py 9579099a..., services/prompt_composer.py fb73d145..., services/prompt_text.py a2fe44b2..., services/prompt_registry.py 0f4ce403..., prompt_release_policy.py b3827421..., chat_params.py 9405cefe..., prompt_factory.py 2db4e47a..., prompt_migrations.py e7288f9b..., prompt_readback.py e19ac860..., capability_registry.py d8e03146..., direct_chat_service.py bd58231a..., mca_authorial_speech.py 0a90221b..., mca_expression.py 5edca886..., style_policy.py d713564f..., web/api/deps.py 77473021..., web/app.py 7e23e45b..., web/api/prompt_access.py f567e6ab..., web/api/routes.py 106d683e..., services/access.py 3bf957fc..., web/app.js 140a0dd6f..., web/index.html 6eeeca285... (mod __APP_VERSION__).",
      "Run the 97-test lock+invariant and the 41/40-file regression set on the deployed checkout; healthz, version, schema/DDL 0, prompt canon/values preserved, disk audit + cleanup keep=2.",
      "Read-only restricted-chat: prompt 403; speech blocks hidden; block/docs 403; try/reset/rollback/meme POST 403; inspector correlation 403; snapshot/ring text empty + text_restricted; global admin sees text.",
      "Rollback to ffdc6eadf."
    ]
  }
}
```

## 1. Дельта

`git diff 0a110a173..681bf976d`: только `tests/test_mod_acl_ux_01_m1c_prompt_text_invariant.py` и
evidence (`choke-point.md` §8.2.1/§8.2.2/§8.4/§8.9, `r5_ast_redgreen.py`, `red-r5-ast.txt`,
README). Продуктовый код (services/web/app.js/index.html) не менялся — поведение r4/r5 сохраняется.

## 2. R5-F02 — AST

Новый сканер: карта `{(модуль): {члены}}` + `_dotted` для любой `Attribute`-цепочки, семантика
`import a.b` → корень `a`, `as`-алиасы, `from ... import member`; `SCOPE_WRITE_ALLOWED` по полному
пути. Самотест 13 форм (11 положительных, 2 отрицательных). Мой прогон `r5_ast_redgreen.py` на
temp-копии кандидата: RED (старый сканер) **11 failed/2 passed**, GREEN **13 passed**; файл
восстановлен, sha256 совпал.

Мои дополнительные формы через новый `_scan_offenders`:
* `import services as s; s.prompt_text.system_scope(...)` — **пойман**
  (`services.prompt_text.system_scope`);
* `from services import prompt_registry as pr; pr._FACTORY_TEXTS` — **пойман**
  (`services.prompt_registry._FACTORY_TEXTS`);
* `prompt_text.set_scope(...)` вне deps/app — **пойман**;
* `from services.prompt_text import *; system_scope(...)` — **не пойман** (star-import);
* `pt = services.prompt_text; pt.system_scope(...)` — **не пойман** (dataflow, не import-форма).

Star-import и assignment alias — статические пределы; в репозитории 0 `import *` (проверено), а
assignment — уже dataflow; поведенческий инвариант A остаётся страховкой. Не блокер.

## 3. R5-F01 — инвентарь

§8.2.1 теперь содержит `services.hot_config.ConfigCache` (`bot_settings`, включая `prompts.*`;
поверхности `/api/config` чат — матрица, `/api/debug/config` — capability, speech/prompts-владельцы —
стражи; сам кэш не гейтится by design) и `services.chat_params._chat_params_cache` (chat overrides,
TTL 120 с; поверхности `/api/config` чат, `_chat_overrides` через стражи, meme GET/POST; сервисные
чтения gates/oversight/cover/access без текста). Добавлены metadata-кэши реестра и
`_emitted_reasons`. §8.2.2 перечисляет остальные hit'ы с причинами.

`_FACTORY_TEXTS` исправлена: сегодня защита — отсутствие web-потребителя (`rg` по
`_FACTORY_TEXTS|_factory_text_raw|_effective_prompt_raw|_factory_text_impl|_effective_prompt_impl`
в `web/**` — 0 совпадений) плюс AST после R5-F02; формы `from services.prompt_registry import
_FACTORY_TEXTS`, `pr._FACTORY_TEXTS`, `services.prompt_registry._FACTORY_TEXTS` ловятся.

Мой собственный grep (module-level text/cache patterns, `lru_cache`/`OrderedDict`/`deque`, `_cache`/
`_CACHE`, `_TEXTS`/`_PROMPTS`/`_MANIFESTS`, provider/manifests) **не нашёл других кэшей с текстом
промпта/композита**. Спот-проверены: `mca_events._pending` (коды/digests; `style_event_payload` не
пишет текст правил; `turn_trace._pack` scrubs), `direct_chat_service._expression_raw` (bool/mode/ts),
`direct_l1._turn_trace` (`TurnRequest.raw_text` только вход пользователя), `_l1_diagnostics`
(числа/bool/ident ≤64 без пробелов), lore/oversight/style bans/source reuse — не инструкции.
**Инвентарь полон для запрошенного класса.**

## 4. Тесты и base-identical

Lock+invariant — **97 passed** (60 + 37; мой прогон). Продуктовый код не менялся; мой r5 40-файловый
набор base=candidate 20 failed/1205 passed; builder 41-файловый архивный 22 failed/1096 passed/
2 skipped на обоих, списки совпадают; 16 failed/1199 на рабочем дереве (11 известных + 5
`test_direct_fallback_recompose_asap32`). Новых падений нет. Skip/xfail не добавлены; отрицательные
контроли AST не ослаблены.

## 5. Per-row

* `MAC-S10-13` — **BINDABLE (VERIFIED)** с записанными остатками: глобальная граница `/api/config`/
  debug (design §8, owner-level) и сужение inspector snapshot/ring (global admin видит; preview и
  редакторы не затронуты). Шесть r3 + correlation/snapshot/ring закрыты; инвентарь полон.
* `MAC-S4-171` — READY_FOR_LIVE (live_required); UI-блобы r1 без изменений.
* `MAC-S4-172` — PENDING (чат/Telegram и telemetry не покрыты).

## 6. Деплой

Продуктовый код тот же, что в `0a110a173` (r5 признан корректным для поведения; блокировал только
инвентарь). Постдеплой-гейт: blobs из JSON; 97-тестовый lock+invariant и 41/40-файловый набор на
выкаченном checkout; healthz/версия/schema/канон/disk keep=2; read-only restricted-chat: prompt 403,
speech blocks hidden, block/docs 403, try/reset/rollback/meme POST 403, inspector correlation 403,
snapshot/ring text empty + `text_restricted`; global admin видит текст; откат на `ffdc6eadf`.

## 7. Что не проверено

Живой Telegram/прод-сессия; реальные записи `chat_params`/`param_permissions`; полный 23k/84-файловый
набор; реальная роль `edit_persona` в проде (стенд). Star-import/assignment AST-пределы — статический
анализ, не live.

## 8. Гигиена

Temp-копия кандидата и скрипты — в `%TEMP%\opencode\m1c-r6`, удалены; `r5_ast_redgreen.py` работал
по temp-копии, файл восстановлен (sha256 совпал). Рабочий worktree/профиль не затрагивались; в
репозитории добавлен только этот файл (untracked); r1–r5 сохранены.
