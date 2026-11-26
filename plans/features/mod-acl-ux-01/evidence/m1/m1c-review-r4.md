# MOD-ACL-UX-01 · M1-C — независимое ревью r4 (choke point)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Дата:** 2026-11-26 17:46 +12:00.
**Кандидат:** `73c38477b9787d481e2b81f9bf827064a9c33a21` (ветка `feat/mod-acl-m1c`, запушена; код `25538620e`, evidence `73c38477b`).
**Предыдущий tip:** `55948c27549423b831edcf28f0e244a72fc42acc` — r3 `NEEDS_FIXES` (R3-F01/F02/F03).
**База:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` — 2.58.251.
**Дизайн:** `plans/features/mod-acl-ux-01/evidence/m1/m1c-choke-point-design.md`, sha256 `612dd9efa7a7aed6a4a54df2641b1f302f5f527a0ac5fda094c4e7443fc8afa9` (сверен).
**Роль:** приёмка choke point, read-only по кандидату.

## Вердикт: NEEDS_FIXES

Механизм в основном сделан правильно: стражи стоят внутри владельцев текста, шесть поведений r3 закрыты
(403), fail-closed на сбое сборки scope работает, инвариант A/B невакуумный, мутации убиваются,
20- и 20-файловые наборы base-identical. Но я нашёл **обход choke point через уже материализованный
кэш**: `GET /api/speech/inspector?correlation_id=<id>` отдаёт `exact.system`/`messages[*].text`
из in-memory кольца провайдера. Для `local_admin` с `edit_persona` и запрещающей матрицей на базовый
промпт ответ **200**, и маркер системного промпта присутствует; обычный inspector (preview) при этом
корректно 403. Это ровно класс «cached already-materialised text», который дизайн считал закрытым
через `guard_manifest`/`guard_view`: `_inspector_correlation_payload` этих стражей не вызывает.
Пока путь не закрыт (или correlation-режим не ограничен глобальным админом), `MAC-S10-13` не выполнен.

Дополнительно (не блокирует, но должно быть исправлено до заявления о полноте):
`compose_prompt` ловит `except Exception` вокруг `_compose`, поэтому `PromptTextDenied`, брошенный
внутри `_compose`, превращается в fallback-манифест с `system=plan.base_prompt`; слой fallback имеет
`block_id="channel_canon"`, и `guard_manifest` после fail-open его не видит. Сейчас веб-вызовы
материализуют базу через `effective_prompt` до плана, поэтому текущей утечки нет, но заявление
«отказ ACL нельзя проглотить фолбэком» кодом не обеспечено.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/m1/m1c-review-r4.md",
  "verdict": "NEEDS_FIXES",
  "candidate": "73c38477b9787d481e2b81f9bf827064a9c33a21",
  "product_candidate": "25538620e",
  "previous_tip": "55948c27549423b831edcf28f0e244a72fc42acc",
  "base": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "base_version": "2.58.251",
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4",
  "reviewed_at": "2026-11-26T17:46:13+12:00",
  "r3_closure": {
    "R3-F01": {"status": "CLOSED", "note": "POST /api/speech/try: 403 under the deny matrix; 200+marker for the default viewer and global admin; preview/core/style/expression guards fire before compose."},
    "R3-F02": {"status": "CLOSED", "note": "reset/rollback 403 with edit_roles=[]; 200/not-403 with the default matrix; the write owners guard via guard_edit."},
    "R3-F03": {"status": "CLOSED", "note": "meme POST 403 with edit_roles=[]; GET text source=unavailable; storage not reached (spy in the lock)."}
  },
  "design_fidelity": {
    "status": "PARTIAL",
    "inside_owners": "Guards are in prompt_registry, prompt_composer, prompt_release_policy, chat_params, prompt_factory, style_policy, mca_expression; routes only translate PromptTextDenied to 403.",
    "bypass_found": "GET /api/speech/inspector?correlation_id= returns the cached provider-call system/messages text without any matrix guard (_inspector_correlation_payload/_inspector_exact).",
    "fallback_gap": "compose_prompt's except Exception swallows PromptTextDenied from _compose; the fallback layer block_id=channel_canon is not mapped to the base pg_key, so guard_manifest cannot deny it.",
    "ast_gap": "The AST test catches ImportFrom names only; 'from services import prompt_text; prompt_text.system_scope(...)' would pass."
  },
  "fail_closed": {
    "status": "PASS",
    "probe": "Monkeypatched prompt_access.chat_resources to raise; build_scope returned TextScope(kind=chat, view_keys=empty, edit_keys=empty, degraded=storage_unavailable); guard_view denied with the fail-closed detail.",
    "note": "chat_resources(strict=True) re-raises the storage read errors; get_tma_user sets the degraded scope; the middleware resets it."
  },
  "invariant_quality": {
    "status": "PARTIAL",
    "non_vacuous": "Run B asserts the marker on 10 surfaces (try, blocks, block detail, core, style, expression, inspector preview, meme GET, config chat, prompts source); run A asserted >50 bodies and no marker.",
    "exclusions": "/api/control/* (restart/stop/start, no text) and /api/summary/test/* (requires_global_admin, generated result) are justified as excluded identically.",
    "misses": [
      "Optional-parameter branches: the inspector correlation_id path is not exercised by the sweep; the leak above passes run A.",
      "Multi-method routes: _sweep picks GET if present, so a text-returning POST branch of a mixed route is not swept.",
      "The sweep sends X-Chat-Id for every route, so it does not test the scope source (path/body-only chat without the header resolves to global)."
    ]
  },
  "regression_assessment": {
    "status": "PASS_WITH_NOTES",
    "base_identical": "20-file r3 set: base 9 failed/481 passed, candidate 9/481 identical names. 20-file composer/style/expression/direct set: base 11/724, candidate 11/724 identical (environment-related failures from the archive without plans/extra_images).",
    "runtime": "live-check returns the model reply only (_l2_write_answer under system scope); compose_speech_system/manifest non-empty under a denying scope (lock test 11).",
    "writes": "prompt values still write in chat scope when edit is granted; the r4 tests and the reset default-viewer control pass.",
    "test_change": "tests/test_webapp_access_write_safety.py adds an auth_scope_seen skip for the new build_scope call; assertions unchanged; the recheck scenario still runs and passes."
  },
  "per_row": {
    "MAC-S4-171": {"verdict": "READY_FOR_LIVE_NOT_VERIFIED", "bindable": "READY_FOR_LIVE (UI blobs unchanged from r1)", "note": "web/app.js 140a0dd6f and web/index.html 6eeeca285 are identical to the r1-verified candidate."},
    "MAC-S4-172": {"verdict": "PARTIAL_ROW_STAYS_PENDING", "bindable": "PENDING", "note": "Unchanged from r1; chat/Telegram and telemetry not covered."},
    "MAC-S10-13": {"verdict": "NOT_MET_ROW_STAYS_PENDING", "bindable": "PENDING; must not be bound", "note": "The six r3 behaviours are closed, but the cached inspector correlation path returns the composed prompt to a restricted actor."}
  },
  "findings": {
    "blocking": [
      {
        "id": "M1C-R4-F01",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S10-13",
        "title": "Inspector correlation_id returns the cached provider system prompt without the matrix",
        "expected": "A chat actor with edit_persona but no view_roles for the prompt keys gets 403/no text on every inspector mode, as design §4 claims.",
        "actual": "GET /api/speech/inspector?correlation_id=r4corr returns 200; exact.system and exact.messages[*].text contain the seeded MARK from the provider ring; the preview branch 403s correctly.",
        "repro": "Temp pytest using the lock's make_client with INSPECTOR_ROLES + matrix=VIEW_MODERATOR_ONLY for BASE_KEY, record_provider_call(messages=[{role:system, content:MARK}], correlation_id=r4corr), GET inspector?correlation_id=r4corr -> STATUS 200 MARK True.",
        "disposition": "Guard the correlation payload: either restrict it to global admins, or apply the effective matrix to the prompt keys whose text is in the cached system/messages before returning exact; add the correlation case to the lock/invariant."
      }
    ],
    "backlog": [
      {
        "id": "M1C-R4-F02",
        "class": "BACKLOG_ONLY",
        "title": "compose_prompt swallows PromptTextDenied and the fallback provenance is channel_canon",
        "impact": "A future/indirect guarded call inside _compose becomes a fallback manifest with system=plan.base_prompt; guard_manifest cannot map channel_canon to the base pg_key. Current web callers materialise the base through effective_prompt first, so no current request leak; unit repro: forced _compose failure returns system=MARK and render_layer_texts includes MARK.",
        "disposition": "except prompt_text.PromptTextDenied: raise before except Exception; set the fallback trace block_id to the base registry block (or pass the base pg_key) so guard_manifest denies."
      },
      {
        "id": "M1C-R4-F03",
        "class": "BACKLOG_ONLY",
        "title": "Invariant A does not cover optional-parameter or multi-method branches",
        "impact": "The correlation_id branch and non-GET branches of mixed routes are not swept; the leak above passes the invariant.",
        "disposition": "Add the inspector correlation case and sweep each method (or each query variant that switches code paths)."
      },
      {
        "id": "M1C-R4-F04",
        "class": "BACKLOG_ONLY",
        "title": "AST test is narrower than its claim",
        "impact": "It catches 'from ... import system_scope' but not 'from services import prompt_text; prompt_text.system_scope(...)' or set_scope(SYSTEM) in web. Current web uses none; a future bypass would pass.",
        "disposition": "Scan attribute calls to system_scope on prompt_text and allow set_scope only in deps/app middleware."
      },
      {
        "id": "M1C-R4-F05",
        "class": "BACKLOG_ONLY",
        "title": "Documented global boundary remains",
        "impact": "Without X-Chat-Id, /api/config and /api/speech/* global values are visible to any TMA role (design §8, r3-accepted). A chat viewer can drop the header; the invariant sends the header for every route, so it does not exercise the no-header scope source.",
        "disposition": "Owner-level product decision; not changed by this corrective. Keep it in the row/evidence as a residual."
      }
    ]
  },
  "tests": {
    "lock_and_invariant": {"command": "pytest tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py tests/test_mod_acl_ux_01_m1c_prompt_text_invariant.py -q", "result": "74 passed", "reproduced_by_reviewer": true},
    "r3_set": {"files": 20, "base": "9 failed/481 passed", "candidate": "9 failed/481 passed", "names_identical": true},
    "composer_set": {"files": 20, "base": "11 failed/724 passed", "candidate": "11 failed/724 passed", "names_identical": true, "note": "same environmental failures (plans/extra_images absent from the archive)"},
    "write_safety": {"result": "58 passed", "note": "auth_scope_seen adaptation to build_scope; assertions unchanged"},
    "skips_xfails": "None in the new tests."
  },
  "base_red": {
    "prev_55948c275_six": {"try": "200+mark", "reset": 200, "rollback": 404, "inspector_preview_edit_persona": "200+mark", "meme_POST": 409},
    "candidate_six": {"try": 403, "reset": 403, "rollback": 403, "inspector_preview_edit_persona": 403, "meme_POST": 403},
    "base_lock": "the r3 30-test lock on the base: 13 failed/17 passed (r3 evidence); the r4 additions import prompt_text.py, which is absent on the base, so they were not run there"
  },
  "mutations": [
    {"id": "M2", "change": "chat_param_matrix ignores chat_root/perm_overrides", "killed_by": "3 chat-override tests", "restored": true},
    {"id": "M_manifest", "change": "remove guard_manifest from compose_prompt", "killed_by": "AST owner-function check + compose seam test", "restored": true},
    {"id": "builder single removals", "change": "effective_prompt/write_prompt_values guards", "killed_by": "seam tests per report; not re-run individually", "restored": true},
    {"id": "builder triple removal", "change": "three guards at once", "killed_by": "NOT by run A (reported honestly); run A catches leaks, not removed lines", "restored": true}
  ],
  "probes": {
    "correlation_inspector": {"status": 200, "marker_in_system": true, "marker_in_messages": true, "expected": "403/no text"},
    "fail_closed": {"scope": "chat/degraded, empty keys", "guard": "PromptTextDenied"},
    "six": {"deny": "try 403, detail 403, post 403, reset 403, rollback 403, meme GET unavailable, meme POST 403", "allow": "try 200+marker, block present, detail 200, reset 200, meme POST 409 (ACL passed)", "admin": "try 200, detail 200"},
    "fallback": {"compose_forced_failure": "system contains MARK; render_layer_texts contains MARK (service seam; no current web caller)"}
  },
  "write_scope_violations": [],
  "deployability": {
    "as_closure": "NOT APPROVED (R4-F01)",
    "split_option": "The choke point is a sound improvement for the six r3 behaviours; if the correlation inspector is fixed or restricted to global admins, the rest can ship with the gate below while MAC-S10-13 is bound only after that fix.",
    "postdeploy_gate": [
      "Served blobs: services/prompt_text.py a2fe44b2..., prompt_registry.py 0f4ce403..., prompt_composer.py d024841a..., prompt_release_policy.py b3827421..., chat_params.py 9405cefe..., prompt_factory.py 2db4e47a..., prompt_migrations.py e7288f9b..., prompt_readback.py e19ac860..., capability_registry.py d8e03146..., direct_chat_service.py bd58231a..., mca_authorial_speech.py 0a90221b..., mca_expression.py 5edca886..., style_policy.py d713564f..., web/api/deps.py 77473021..., web/app.py 7e23e45b..., web/api/speech.py 02d52409..., web/api/prompt_access.py f567e6ab..., routes.py 106d683e..., access.py 3bf957fc..., web/app.js 140a0dd6f..., web/index.html 6eeeca285... (mod __APP_VERSION__).",
      "git diff --name-only ffdc6eadf..<release> -- services web/api web/app.py is exactly the files above plus the existing r1-r3 UI/tests; no DDL/flags/config.",
      "Run the 74-test lock+invariant and the two 20-file sets on the deployed checkout; healthz, version, schema/DDL 0, prompt values/canon preserved, disk audit + cleanup keep=2.",
      "Read-only restricted-chat check: prompt 403, speech blocks hidden, block/detail/docs 403, try/reset/rollback/meme POST 403; inspector correlation_id must also be 403 after the fix; default viewer and global admin see content.",
      "Verify the bot's own answer path still composes (one real/non-delivering live-check or the runtime tests) and prompt writes in chat scope work for an editor.",
      "Rollback to ffdc6eadf."
    ]
  }
}
```

## 1. Дельта и границы

`git diff 55948c275..HEAD`: новый `services/prompt_text.py` (217 строк), стражи в
`prompt_registry/composer/release_policy/chat_params/prompt_factory/style_policy/mca_expression`,
проводка `web/api/deps.py`/`web/app.py`/`web/api/speech.py`, новые тесты lock/invariant.
`services/access.py` (3bf957fc), `routes.py` (106d683e), `web/app.js` (140a0dd6f),
`web/index.html` (6eeeca285) не менялись с r3. Вне `services/**`, `web/api/**`, `web/app.py`,
tests, tools, evidence изменений нет. Дерево чистое (только r1–r4-артефакты ревью, untracked).

## 2. R3-F01/F02/F03 — закрыты

Мой независимый прогон шести поверхностей на кандидате (стенд замка, чатовый override базы,
`view_roles/edit_roles=["moderator"]`, local_admin):

| поверхность | DENY | ALLOW (дефолт) | ADMIN |
|---|---|---|---|
| `POST /api/speech/try` | **403** | 200 + MARK | 200 |
| `GET /speech/block/{id}` | **403** | 200 | 200 |
| `POST /speech/block/{id}` | **403** | не 403 (409 сторадж) | — |
| `POST .../reset` | **403** | 200 | — |
| `POST .../rollback` | **403** | — | — |
| `GET /speech/blocks` | 200, строки скрыты | блок есть | блок есть |
| `GET /initiative/meme-settings` | text `unavailable` | текст есть | — |
| `POST /initiative/meme-settings` | **403** | 409 (ACL пройден) | — |

RED предыдущего tip (`55948c275`) из evidence `red-choke-probe.txt` (перепроверен по логике и r3):
try 200+mark, reset 200, rollback 404, inspector preview 200+mark, meme POST 409. Закрытие
подтверждаю.

## 3. Новый обход: кэшированный корреляционный inspector (R4-F01)

`get_inspector` (`web/api/speech.py:4373-4390`) проверяет только `_can_edit_inspector`
(глобальный админ или `edit_persona`); при `correlation_id` `_inspector_payload` делает ранний
`return _inspector_correlation_payload(...)` (`2188-2189`), не вызывая `_preview_manifest`/
`_core_payload`/`guard_manifest`. `_inspector_correlation_payload` (`2120-2170`) берёт запись из
`composer.provider_calls(chat_id=...)` и отдаёт `exact` (`_inspector_exact`, `2041-2072`):
`system = _mask_text(system)` и `messages[*].text = _mask_text(text)`. Это **уже
материализованный** системный промпт реального хода; `_mask_text` маскирует секреты, не текст
промпта. Матрица не проверяется.

Воспроизведение (temp pytest на кандидате, стенд замка):

```python
client = make_client(monkeypatch, matrix=VIEW_MODERATOR_ONLY,
                     matrix_key=BASE_KEY, roles=INSPECTOR_ROLES)
pc.record_provider_call(payload={"probe": 1},
                        messages=[{"role": "system", "content": MARK}],
                        correlation_id="r4corr", chat_id=CHAT_A)
resp = client.get("/api/speech/inspector?correlation_id=r4corr",
                  headers=_hdr(LOCAL_ADMIN, CHAT_A))
# STATUS 200 MARK True
```

`INSPECTOR_ROLES` — local_admin с `edit_persona`; матрица `prompts.direct_chat_verbalizer_system_prompt`
запрещает просмотр; preview-inspector в том же клиенте корректно 403. Маркер лежит в
`exact.system` и `exact.messages[*].text`. Знание `correlation_id` — единственное условие; id
хранится в ring и показывается в обычном inspector, когда доступ разрешён (до ужесточения матрицы),
т.е. роль, у которой доступ был раньше, сохраняет id. Это ровно «cached already-materialised text»
из вопроса ревью; дизайн §4 обещает закрытие inspector-условия через preview/core, но correlation
ветка не покрыта ни кодом, ни тестом, ни инвариантом A (A не передаёт `correlation_id`).

**Блокер.** До закрытия (guard по матрице для ключей из cached system/messages или ограничение
correlation-режима глобальным админом) `MAC-S10-13` не выполнен.

## 4. Дизайн-соответствие и fail-closed

* Стражи действительно внутри владельцев: `factory_text`/`effective_prompt`/`core_selection`/
  `style_policy_view`, `compose_prompt`/`render_layer_texts`, `_guard_revision`,
  `write_prompt_values`/`remove_prompt_override`, `chat_params.set_chat_params`,
  `history_for`, `style_policy.effective_policy_sync`, `build_expression_settings`. Маршруты
  только переводят `PromptTextDenied` в 403; API-контракт для gated-путей — 403. Проверено чтением
  кода и 74 тестами.
* `build_scope` fail-closed: `chat_resources(strict=True)` пробрасывает ошибки чтения
  `db_override_map`/`get_all_chat_params`; `build_scope` ловит их и отдаёт `TextScope(kind=chat,
  view_keys=∅, edit_keys=∅, degraded=storage_unavailable)`. Мой прогон с monkeypatched
  `chat_resources` → degrade + `PromptTextDenied` — PASS.
* **Исключение 1:** correlation inspector (R4-F01).
* **Исключение 2:** `compose_prompt` ловит `except Exception` вокруг `_compose` и не делает
  `except PromptTextDenied: raise`; fallback `_fallback_manifest` кладёт `system=plan.base_prompt`
  со слоем `block_id="channel_canon"`, а `guard_manifest` матчит только `pr.block(...)`; база
  остаётся негейченной. Мой unit-прогон с принудительным падением `_compose`:
  `system_has_marker=True`, `layer_texts_has_marker=True`. Сейчас веб-вызовы (`_preview_manifest`)
  материализуют базу через `effective_prompt` (страж) до плана, поэтому текущей утечки нет; но
  заявление дизайна «ACL-отказ нельзя проглотить фолбэком» кодом не обеспечено, и будущий слой
  внутри `_compose`, вызывающий владельца, будет проглочен.
* **AST:** тест ловит только `ImportFrom` имена; `from services import prompt_text` (уже есть в
  `web/app.py`, `deps.py`, `speech.py`) + `prompt_text.system_scope(...)`/`set_scope(SYSTEM)` не
  ловится. Сейчас таких вызовов в web нет; заявление «web imports no system entry» слабее, чем
  звучит.

## 5. Инвариант A/B

74 теста проходят. Прогон A: `>50` тел, маркера нет; B: маркер на 10 поверхностях (try, blocks,
block detail, core, style, expression, inspector preview, meme GET, config chat, prompts source) —
невакуумность есть. Исключения `/api/control/*` (restart/stop/start, текста нет) и
`/api/summary/test/*` (`requires_global_admin`, результат прогона) обоснованы и одинаковы в A/B.

Чего инвариант не ловит (и что я использовал):
* **optional-parameter branch:** `/api/speech/inspector` с `correlation_id` — тот же путь, другой
  код; A не передаёт параметр, утечка проходит.
* **multi-method:** `_sweep` берёт `GET`, если он есть, и не проверяет POST-ветку смешанного
  маршрута.
* **источник чата:** A шлёт `X-Chat-Id` всегда; маршрут, берущий чат только из пути/тела, в A
  получает chat-scope и проверяется, но в проде без заголовка `_chat_scope_id` даёт `global` —
  задокументированный остаток §8/§9 дизайна, не проверяемый A.

Маркер в шаблонном/файловом/SSE-ответе A, скорее всего, поймает: `TestClient.request` материализует
тело/поток, и проверка идёт по `resp.content`. Пропуск — именно варианты параметров/методов, не
тип ответа.

## 6. Регрессия

* 20-файловый набор r3: base 9 failed/481 passed, кандидат те же 9/481 (имена совпадают; 5 известных
  webapp/104 + 4 пре-существующих initiative).
* 20-файловый composer/style/expression/direct/prompt-набор: base 11/724, кандидат 11/724, имена
  совпадают (падения-environment: в архиве нет `plans/`/`extra_images`; на обоих деревьях
  одинаково).
* `tests/test_webapp_access_write_safety.py` — 58 passed. Правка теста (`auth_scope_seen`)
  компенсирует новый auth-time вызов `build_scope`; утверждения не ослаблены, сценарий recheck
  по-прежнему выполняется.
* Рантайм: live-check отдаёт только `reply` модели (`_l2_write_answer` под `system_scope`);
  `compose_speech_system`/манифест не пусты под запрещающим scope (lock test 11). Запись промптов
  в чате работает при праве edit; reset/reset default-viewer — не 403.
* Новых падений в проверенных наборах нет; полный 23k/84-файловый набор не перепрогонялся (в
  отчёте builder 2101/56 base-identical; выборочно подтверждено).

## 7. Мутации

* M2 (`chat_param_matrix` игнорирует `chat_root`) — 3 падения (chat override deny/grant,
  speech hide) — убита; восстановлена побайтово.
* M_manifest (убрать `guard_manifest` из `compose_prompt`) — 2 падения (AST owner-function +
  compose seam) — убита; восстановлена побайтово.
* Одиночные удаления `effective_prompt`/`write_prompt_values` из отчёта builder не перепроверял
  отдельно; «три стража сразу» выживает в A — builder сообщает честно, и это ожидаемо: A ловит
  утечку, а не удалённую строку; слоистые стражи маскируют одиночные удаления, их ловят seam-тесты.

## 8. Деплой

Как закрытие — **нет** (R4-F01). Choke point — корректное улучшение шести поведений; если
correlation inspector закрыть (guard или global-admin-only), остальное можно выпускать с гейтом:

* served blobs из JSON (§deployability); вне списка серверных изменений нет; DDL/флагов/конфига нет;
* на выкаченном checkout — 74-тестовый lock+invariant и два 20-файловых набора; healthz, версия,
  schema/DDL 0, сохранность prompt-значений/канона, disk audit + cleanup keep=2;
* read-only restricted-chat: prompt 403, speech blocks hidden, block/docs 403, try/reset/rollback/
  meme POST 403, **inspector correlation_id 403** (после фикса); default viewer/global admin видят
  контент; рантайм-ответ бота собирается (live-check/тесты);
* откат — `ffdc6eadf`.

## 9. Что не проверено

Живой Telegram-клиент/прод-сессия; реальные записи `chat_params`/`param_permissions` (двойники);
полный 23k/84-файловый набор; inspector с реальной ролью `edit_persona` в проде (проверен стенд);
сценарий «id корреляции известен только из ранее разрешённого inspector» — модель угрозы, не
live-проверка.

## 10. Гигиена

Временные деревья/скрипты — в `%TEMP%\opencode\m1c-r4`, удалены; рабочие worktree/профиль не
затрагивались. В репозитории добавлен только этот файл (untracked); r1–r3 сохранены.
