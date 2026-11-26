# MOD-ACL-UX-01 · M1-C — независимое ревью r5 (корректива R4)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Дата:** 2026-11-26 (пятый раунд).
**Кандидат:** `0a110a17314109b463e58ca77fbeac40ae8f0b98` (ветка `feat/mod-acl-m1c`, запушена; код `aa80d9654`, evidence `0a110a173`).
**Предыдущий tip:** `73c38477b9787d481e2b81f9bf827064a9c33a21` — r4 `NEEDS_FIXES` (R4-F01/F02/F03).
**База:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` — 2.58.251.
**Дизайн:** `m1c-choke-point-design.md`, sha256 `612dd9efa7a7aed6a4a54df2641b1f302f5f527a0ac5fda094c4e7443fc8afa9` (сверен).

## Вердикт: NEEDS_FIXES

Корректива R4 закрыта: корреляционный инспектор и оба обычных кэш-пути (снимок хода, кольцо провайдера)
больше не отдают текст чатовой роли; fallback композера перебрасывает `PromptTextDenied` и несёт
провенанс базового блока; инвариант A теперь упражняет correlation-режим и убивает снятый гейт.
91 тест зелёный, мои мутации убиты, base-identical наборы совпадают.

Блокирует **инвентарь кэшей** (прямое требование раунда «missing cache = blocker»): в §8.2 нет
двух кэшей, реально содержащих текст промпта, — `services.hot_config.ConfigCache` (значения
`bot_settings`, включая `prompts.*`) и `services.chat_params._chat_params_cache` (чатовые
`overrides` с текстами промптов). Оба — источники §1.9 дизайна, и все их текущие HTTP-поверхности
gated (`/api/config` чат — `can_view_param`; speech/prompts-владельцы — стражи; `/api/config`
глобально — задокументированная граница), т.е. **текущей утечки я не воспроизвёл**; но по правилу
раунда неполный инвентарь блокирует. Дополнительно запись `_FACTORY_TEXTS` («только через стражи,
AST») неточна: AST-тест не ловит `from services.prompt_registry import _FACTORY_TEXTS` /
`pr._FACTORY_TEXTS`.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/m1/m1c-review-r5.md",
  "verdict": "NEEDS_FIXES",
  "candidate": "0a110a17314109b463e58ca77fbeac40ae8f0b98",
  "product_candidate": "aa80d9654",
  "previous_tip": "73c38477b9787d481e2b81f9bf827064a9c33a21",
  "base": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "base_version": "2.58.251",
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4",
  "reviewed_at": "2026-11-26T18:50:09.397143+12:00",
  "r4_closure": {
    "R4-F01": {"status": "CLOSED", "note": "correlation 403 for non-global; plain snapshot/ring text hidden for non-global; global admin still sees text. Reproduced old 200+mark on all three paths -> candidate 403/200-no-text/200-no-text."},
    "R4-F02": {"status": "CLOSED", "note": "compose_prompt re-raises PromptTextDenied before the generic except; PromptPlan.base_block_id feeds the fallback layer (BASE_BLOCK), so guard_manifest denies; mutating the fallback back to channel_canon kills the test."},
    "R4-F03": {"status": "CLOSED (correlation)", "note": "Invariant A now seeds a provider call, passes correlation_id to GET routes and has test_correlation_cache_is_gated_and_not_vacuous; removing the gate fails 4 tests including A. Multi-method/body-source sweep remains a general limitation."}
  },
  "cache_inventory": {
    "status": "BLOCKING_GAP",
    "accurate": [
      "_provider_calls: inspector + initiative_publications (ids only); verified",
      "_manifests: inspector sent; global-admin text, guard_manifest; verified",
      "_last_layers/_diffs/_turn_refs: no web refs; verified",
      "direct_l1._turn_trace: no web caller (get_turn_trace unused in web); verified",
      "turn_trace._turns: mca_events, _scrub text keys/digests; verified",
      "_PROMPT_OP_RESULTS: write result metadata, no prompt body; verified",
      "_LEARNING_ERROR_DETAILS: messages, no prompt text; verified"
    ],
    "missing": [
      "services/hot_config.ConfigCache: bot_settings values including prompts.*; surfaces /api/config (chat gated; global by design), /api/debug/config (action.debug.config), speech/prompts owners (guarded). Present in design 1.9, absent from 8.2.",
      "services/chat_params._chat_params_cache: chat overrides including prompt texts; surfaces /api/config chat (gated), speech/prompts owners (guarded), meme GET/POST (gated). Present in design 1.9, absent from 8.2."
    ],
    "inaccurate": [
      "_FACTORY_TEXTS says 'only through guards, AST', but the AST test does not cover from services.prompt_registry import _FACTORY_TEXTS / pr._FACTORY_TEXTS. Current web does not read it."
    ]
  },
  "per_row": {
    "MAC-S4-171": {"verdict": "READY_FOR_LIVE_NOT_VERIFIED", "bindable": "READY_FOR_LIVE (UI blobs unchanged from r1)", "note": "web/app.js 140a0dd6f, web/index.html 6eeeca285."},
    "MAC-S4-172": {"verdict": "PARTIAL_ROW_STAYS_PENDING", "bindable": "PENDING", "note": "Unchanged from r1; chat/Telegram and telemetry not covered."},
    "MAC-S10-13": {"verdict": "BEHAVIOUR_MET_INVENTORY_PENDING", "bindable": "bindable after R5-F01 is corrected; PENDING in this review", "note": "Six r3 behaviours, correlation, snapshot and ring are closed for chat roles; the global /api/config boundary is the documented design 8; the cache inventory is incomplete."}
  },
  "findings": {
    "blocking": [
      {
        "id": "M1C-R5-F01",
        "class": "IN_SCOPE",
        "severity": "medium",
        "row": "MAC-S10-13",
        "title": "Cache inventory 8.2 omits two caches that contain prompt text; _FACTORY_TEXTS enforcement claim is inaccurate",
        "expected": "Every cache with prompt text is listed with its HTTP surface and gate, or the table is explicitly scoped as derived-only with a pointer to design 1.9; _FACTORY_TEXTS is actually unreachable from web by the AST invariant.",
        "actual": "ConfigCache and chat_params._chat_params_cache are absent; the raw values are the design 1.9 sources and every current display surface is gated (no current leak reproduced), but the table is incomplete. The AST test does not catch the registry alias/dotted import for _FACTORY_TEXTS.",
        "repro": "Compare design 1.9 and 8.2; grep hot_config.ConfigCache and chat_params._chat_params_cache; the AST test's _prompt_text_bindings handles services/services.prompt_text only.",
        "disposition": "Add both raw caches (source + surfaces + gate) to 8.2 or explicitly scope the table as derived-only and point to 1.9; add the registry alias to the AST forbidden set. No product code change if the raw stores remain gated."
      }
    ],
    "backlog": [
      {
        "id": "M1C-R5-F02",
        "class": "BACKLOG_ONLY",
        "title": "AST detector still misses dotted-module forms",
        "impact": "The self-test parameter 'import services.prompt_text; services.prompt_text.journal_write_scope(1)' expects None; the scanner only matches ast.Attribute whose value is a Name in aliases. 'import services; services.prompt_text.system_scope(...)' is also missed. Current web does not use these forms; behavioral invariant A is the backstop.",
        "disposition": "Extend the scanner to dotted attribute chains and add the form as a positive self-test."
      },
      {
        "id": "M1C-R5-F03",
        "class": "BACKLOG_ONLY",
        "title": "Invariant A still sweeps one method per route and header-only chat",
        "impact": "The correlation variant is now covered; a text-returning POST branch of a mixed route or a route taking chat only from the body/path without the header is not. Templates/files/SSE are captured by resp.content.",
        "disposition": "Sweep each method and a no-header variant where applicable."
      },
      {
        "id": "M1C-R5-F04",
        "class": "BACKLOG_ONLY",
        "title": "Deliberate narrowing of the inspector snapshot/ring for chat roles",
        "impact": "Chat persona-editors lose the saved-turn text and correlation mode; the preview (current assembly) remains; the global admin sees everything. No owner-facing break for the owner (global admin); the row's security wins. Restoring partial-rights text needs per-key provenance in the ring/manifest.",
        "disposition": "Accepted for this row; document in the row."
      },
      {
        "id": "M1C-R5-F05",
        "class": "BACKLOG_ONLY",
        "title": "Global boundary remains",
        "impact": "Without X-Chat-Id, /api/config and speech global values are visible to any TMA role (design 8); the invariant sends the header for every route.",
        "disposition": "Owner-level product decision; unchanged by this corrective."
      }
    ]
  },
  "tests": {
    "lock_and_invariant": {"command": "pytest tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py tests/test_mod_acl_ux_01_m1c_prompt_text_invariant.py -q", "result": "91 passed", "reproduced_by_reviewer": true},
    "regression_set": {"files": 40, "base": "20 failed/1205 passed", "candidate": "20 failed/1205 passed", "names_identical": true, "note": "same environmental failures (plans/extra_images absent from the archive)"},
    "write_safety": "unchanged since r4 (58 passed)",
    "skips_xfails": "no skip/xfail in the lock/invariant tests; the only 'skip' string is the invariant docstring 'не skip'"
  },
  "base_red": {
    "old_73c38477b": {"correlation": "200+mark", "snapshot": "200+mark", "ring": "200+mark"},
    "candidate": {"correlation": 403, "snapshot": "200 no text", "ring": "200 no text", "admin": "200 text (lock controls)"},
    "six_r3": {"try": "200+mark -> 403", "reset": "200 -> 403", "rollback": "404 -> 403", "meme_POST": "409 -> 403"}
  },
  "mutations": [
    {"id": "M6", "change": "remove the correlation gate", "killed_by": "2 correlation tests + invariant A no-response/correlation tests (4 failed)", "restored": true},
    {"id": "MP", "change": "fallback layer always channel_canon (drop base_block_id provenance)", "killed_by": "test_genuine_failure_fallback_is_guarded_by_provenance", "restored": true},
    {"id": "M7/M8", "change": "restore fallback swallow / allow_cached_text=True", "killed_by": "builder reports 1/2 failures; not re-run individually", "restored": true}
  ],
  "probes": {
    "correlation_snapshot_ring": "old 200+mark all three -> candidate 403 / 200 no text / 200 no text",
    "admin_control": "global admin still sees snapshot and ring text (lock test)",
    "other_provider_calls_consumer": "initiative_publications._full_text_evidence reads only correlation ids, no text",
    "debug_config": "global RAM cache under action.debug.config; no chat overrides; global boundary",
    "fallback": "PromptTextDenied re-raised; genuine failure fallback layer carries BASE_BLOCK and guard_manifest denies under chat scope",
    "fail_closed": "r4 proof stands (services/prompt_text.py unchanged a2fe44b2: degraded scope denies)"
  },
  "write_scope_violations": [],
  "deployability": {
    "as_closure": "PRODUCT CODE DEPLOYABLE for the row behaviour; the remaining blocker is the cache inventory/evidence (R5-F01) and the AST test gap. Do not bind MAC-S10-13 until the inventory is corrected.",
    "postdeploy_gate": [
      "Served blobs: web/api/speech.py 9579099a..., services/prompt_composer.py fb73d145..., services/prompt_text.py a2fe44b2..., services/prompt_registry.py 0f4ce403..., prompt_release_policy.py b3827421..., chat_params.py 9405cefe..., prompt_factory.py 2db4e47a..., prompt_migrations.py e7288f9b..., prompt_readback.py e19ac860..., capability_registry.py d8e03146..., direct_chat_service.py bd58231a..., mca_authorial_speech.py 0a90221b..., mca_expression.py 5edca886..., style_policy.py d713564f..., web/api/deps.py 77473021..., web/app.py 7e23e45b..., web/api/prompt_access.py f567e6ab..., routes.py 106d683e..., access.py 3bf957fc..., web/app.js 140a0dd6f..., web/index.html 6eeeca285... (mod __APP_VERSION__).",
      "Run the 91-test lock+invariant and the 40-file set on the deployed checkout; healthz, version, schema/DDL 0, prompt canon/values preserved, disk audit + cleanup keep=2.",
      "Read-only restricted-chat: prompt 403; speech blocks hidden; block/docs 403; try/reset/rollback/meme POST 403; inspector correlation 403; inspector snapshot/ring text empty with text_restricted; global admin sees text.",
      "Rollback to ffdc6eadf."
    ]
  }
}
```

## 1. Дельта

`git diff 73c38477b..HEAD`: `web/api/speech.py` (correlation gate, `allow_cached_text`,
`_inspector_exact(allow_text)`, `guard_manifest(manifest)`), `services/prompt_composer.py`
(`except PromptTextDenied: raise`, `PromptPlan.base_block_id`, `_base_block_id`, fallback
provenance), тесты и evidence. `services/prompt_text.py` (a2fe44b2), `access.py` (3bf957fc),
`routes.py` (106d683e), `app.js` (140a0dd6f), `index.html` (6eeeca285) не менялись с r4. Вне
разрешённых путей изменений нет.

## 2. R4-F01 — закрыт

Мой независимый пробник (стенд замка, `INSPECTOR_ROLES`, local_admin):

| путь | 73c38477b | 0a110a173 |
|---|---|---|
| `GET /speech/inspector?correlation_id=` | **200 + MARK** | **403**, MARK нет |
| `GET /speech/inspector` → `sent.system_masked` (снимок хода) | **200 + MARK** | 200, текст пуст, `text_restricted` |
| `GET /speech/inspector` → `exact.system` (кольцо) | **200 + MARK** | 200, текст пуст, `text_restricted` |
| те же у глобального админа | текст | текст (контроль lock) |

`allow_cached_text = ctx.is_global_admin`; `guard_manifest(manifest)` до использования снимка;
correlation-режим 403 для всех не-глобальных; `_inspector_exact` не отдаёт `system`/`messages`
при `allow_text=False`, сохраняя chars/sha/flags/rev. Это закрывает и plain-снимок, и `calls[0]`.

## 3. R4-F02 — закрыт

`compose_prompt` перебрасывает `prompt_text.PromptTextDenied` до `except Exception`;
`_fallback_manifest` берёт `plan.base_block_id` (в `compose_speech_system` и `_preview_manifest`
заполняется из реестра) вместо голого `channel_canon`; `guard_manifest` матчит базовый блок.
Тест `test_genuine_failure_fallback_is_guarded_by_provenance` и мой прогон: под chat-scope fallback
даёт `PromptTextDenied`; вне scope — честный system. Мутация «всегда channel_canon» убила тест.

## 4. Кэши и инвентарь

Проверено по коду: `_provider_calls` (inspector + `initiative_publications._full_text_evidence` —
только correlation id), `_manifests` (inspector sent, gate), `_last_layers/_diffs/_turn_refs`
(нет web), `direct_l1._turn_trace` (`get_turn_trace` не вызывается из web; `_l1_diagnostics`
допускает только числа/bool/ident ≤64 без пробелов), `turn_trace._turns` (`_scrub` text-keys),
`_PROMPT_OP_RESULTS` (metadata записи), `_LEARNING_ERROR_DETAILS` (сообщения). Эти записи точны.

**Блокер R5-F01.** В §8.2 нет `services.hot_config.ConfigCache` (значения `bot_settings`, включая
`prompts.*`) и `services.chat_params._chat_params_cache` (чатовые overrides с текстами промптов).
Оба — источники §1.9 дизайна; их текущие HTTP-поверхности gated (`/api/config` чат — матрица;
speech/prompts-владельцы — стражи; `/api/config` глобально и `/api/debug/config` — задокументированная
глобальная граница). **Текущей утечки я не воспроизвёл**, но по правилу раунда «missing cache =
blocker» инвентарь неполон. Плюс запись `_FACTORY_TEXTS` («только через стражи, AST») неточна:
`from services.prompt_registry import _FACTORY_TEXTS` и `pr._FACTORY_TEXTS` AST-тест не ловит
(`_prompt_text_bindings` знает только `services`/`services.prompt_text`), а текущий web его не читает.

## 5. Инвариант и AST

* A теперь сеет запись кольца и передаёт `correlation_id` во все GET-маршруты; добавлен
  `test_correlation_cache_is_gated_and_not_vacuous`; снятие гейта убивает 4 теста, включая A.
  Прогон B невакуумный (10 поверхностей). Исключения `/api/control/*` и `/api/summary/test/*`
  обоснованы.
* Остаток A: один метод на маршрут (GET при наличии) и заголовок `X-Chat-Id` для всех запросов;
  маршрут, берущий чат только из тела/пути, в проде без заголовка получит `global`.
* AST: 7 форм самопроверки, но 4-я форма (`import services.prompt_text; services.prompt_text.
  journal_write_scope(1)`) ожидает `None` — точечная форма **не ловится**; `import services;
  services.prompt_text...` тоже. Текущий web таких вызовов не содержит; поведенческий A —
  страховка. Это R5-F02, не блокер.

## 6. Сужение inspector

Чатовая роль с `edit_persona` больше не получает текст снимка/кольца и correlation-режим; preview
(текущая сборка) остаётся, глобальный админ видит всё; редакторы характера/стиля/выражения не
затронуты (свои стражи). Для строки это безопасное сужение; owner-путь (глобальный админ) не
сломан. При необходимости вернуть текст роли с частичными правами нужен per-key provenance в
кольце/манифесте, а не ослабление правила.

## 7. Регрессия и base-identical

91 тест lock+invariant passed. Мой 40-файловый набор (prompt/ACL/UI/speech/composer/style/direct):
база 20 failed/1205 passed, кандидат 20/1205, имена совпадают (падения-environment: в архиве нет
`plans/`/`extra_images`). `test_webapp_access_write_safety` не менялся с r4 (58 passed). Новых
падений нет; полный 23k/84-файловый набор не перепрогонялся.

## 8. Мутации

M6 (снять correlation-гейт) — 4 падения, включая A; MP (fallback всегда `channel_canon`) — 1
падение (provenance-тест); обе восстановлены побайтово. M7 (вернуть проглатывание) и M8
(`allow_cached_text=True`) из отчёта builder не перепроверял отдельно; M6/MP достаточно.

## 9. Деплой

Продуктовый код корректен для поведения строки; **не привязывать MAC-S10-13** до исправления
R5-F01 (инвентарь) и желательно R5-F02 (AST). Постдеплой-гейт: blobs из JSON, 91-тестовый lock и
40-файловый набор на выкаченном checkout, health/schema/канон/disk keep=2, read-only
restricted-chat: prompt 403, speech blocks hidden, block/docs 403, try/reset/rollback/meme POST 403,
inspector correlation 403, snapshot/ring text empty + `text_restricted`, global admin видит текст;
откат на `ffdc6eadf`.

## 10. Что не проверено

Живой Telegram/прод-сессия; реальные записи `chat_params`/`param_permissions`; полный 23k/84-файловый
набор; реальная роль `edit_persona` в проде (стенд); модель угрозы «id корреляции известен из
ранее разрешённого inspector» — для correlation-режима теперь неактуальна (403).

## 11. Гигиена

Временные деревья/скрипты — в `%TEMP%\opencode\m1c-r5`, удалены; рабочие worktree/профиль не
затрагивались. В репозитории добавлен только этот файл (untracked); r1–r4 сохранены.
