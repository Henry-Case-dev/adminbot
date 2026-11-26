# MOD-ACL-UX-01 · M1-C — независимое ревью r3 (дельта R2-F01/F02/F03)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Дата:** 2026-11-26 15:49 +12:00.
**Кандидат:** `55948c27549423b831edcf28f0e244a72fc42acc` (ветка `feat/mod-acl-m1c`, запушена; код-коммит `ac8d73862`, evidence `55948c275`).
**Предыдущий tip:** `cc7491b355a8edc2f881e41406aee74307d5d44c` — вердикт r2 `NEEDS_FIXES` (R2-F01/F02/F03).
**База:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` — 2.58.251.
**Роль:** узкая дельта-приёмка корректива r2, read-only по кандидату.

## Вердикт: NEEDS_FIXES

Поверхности, которые r3 действительно закрыл, закрыты корректно: `/speech/blocks` скрывает строки без
права, `/speech/block/{id}` даёт 403, `POST /speech/block/{id}` режется `edit_roles`, документы
`character.core`/`style.policy`/`character.expression` и витрина мемов на чтение gated, чатовый слой
`perm_overrides` теперь заперт (мутация M2 убита). Но три пути того же ресурса остались без решения
`prompt_access`:

1. **R3-F01 (blocker):** `POST /api/speech/try` возвращает **скомпонованный промпт**: при
   `view_roles: ["moderator"]` для `prompts.direct_chat_verbalizer_system_prompt` тот же
   `local_admin` получает `/api/prompts/.../versions` **403**, а `/api/speech/try` **200**, и текст
   базового промпта лежит в `/current/layer_texts[0]/text` и `/current/system_masked`. Инвентарь
   называет это «ответ модели (не текст промпта)» — неверно: `_preview_manifest` собирает
   `base + core + style + expression` и отдаёт `layer_texts`/`system_masked`.
2. **R3-F02 (blocker):** `POST /speech/block/{id}/reset` и `/rollback` не вызывают
   `_resource_allowed`; `local_admin` с `section.content` и `edit_roles: []` проходит
   `_can_edit_speech`: reset вернул 200, rollback — 404 (ACL пройден, ревизия не найдена), тогда как
   `POST /speech/block/{id}` — 403. README §4.5 утверждает, что reset/rollback gated — неверно.
3. **R3-F03 (blocker, тот же класс):** `POST /api/initiative/meme-settings` пишет `prompt_joke`/
   `prompt_image` через `_write_prompt_items` без матрицы: `local_admin` с `edit_roles: []` для
   `prompts.meme_joke` доходит до записи (409 двойника хранилища, не 403). GET-витрина gated
   корректно; запись — нет.

R2-F03 закрыт: чатовый слой `perm_overrides` покрыт тестами, мутация «`chat_param_matrix` игнорирует
`chat_root`» убита (3 падения). R2-F01/F02 закрыты только на перечисленных gated-путях, не на
try/reset/rollback/meme POST.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/m1/m1c-review-r3.md",
  "verdict": "NEEDS_FIXES",
  "candidate": "55948c27549423b831edcf28f0e244a72fc42acc",
  "product_candidate": "ac8d73862",
  "previous_tip": "cc7491b355a8edc2f881e41406aee74307d5d44c",
  "base": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "base_version": "2.58.251",
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4",
  "reviewed_at": "2026-11-26T15:49:52+12:00",
  "r2_closure": {
    "R2-F01": {
      "status": "PARTIAL",
      "closed": "Speech block list hides restricted rows; block detail 403; documents core/style/expression gated on read; default viewer and global admin unaffected.",
      "open": "POST /api/speech/try still returns the composed prompt with the restricted base/core text (200; /api/prompts is 403)."
    },
    "R2-F02": {
      "status": "PARTIAL",
      "closed": "POST /speech/block/{id} now requires edit_roles (403 with edit_roles=[]), and the document writes/live-check are gated.",
      "open": "POST /speech/block/{id}/reset and /rollback have no matrix check; POST /initiative/meme-settings writes prompt keys without edit_roles."
    },
    "R2-F03": {
      "status": "CLOSED",
      "note": "The lock now seeds chat_params.perm_overrides and both deny/grant cases; mutation 'chat_param_matrix ignores chat_root' fails 3 tests."
    }
  },
  "per_row": {
    "MAC-S4-171": {
      "verdict": "READY_FOR_LIVE_NOT_VERIFIED",
      "bindable": "READY_FOR_LIVE (unchanged; web/app.js 140a0dd6f and web/index.html 6eeeca285 identical to the r1-verified blobs)",
      "note": "No UI delta; the r1 unit/browser/mutation proof applies."
    },
    "MAC-S4-172": {
      "verdict": "PARTIAL_ROW_STAYS_PENDING",
      "bindable": "PENDING",
      "note": "Unchanged from r1; chat/Telegram and telemetry not covered."
    },
    "MAC-S10-13": {
      "verdict": "NOT_MET_ROW_STAYS_PENDING",
      "bindable": "PENDING; must not be bound",
      "note": "The main prompt/speech gates are now correct, but /speech/try leaks the composed prompt, and reset/rollback and the meme POST write bypass the matrix."
    }
  },
  "inventory_judgement": {
    "speech_blocks_detail": "honest: gated and tested",
    "speech_documents": "honest: gated and tested",
    "meme_get": "honest: rows/text hidden, control shows content by default",
    "meme_post": "not honest as 'gated': the response is gated but the prompt write is not checked against edit_roles",
    "speech_try": "NOT honest: returns the composed prompt (base/core/style/expression layer_texts + system_masked), not model output only",
    "speech_overview": "honest: metadata/counts only; probe with a chat marker found no text",
    "speech_inspector": "accepted boundary with condition: privileged _can_edit_inspector (global admin or explicit edit_persona), diagnostic composed payload, documented in README 4.5; if edit_persona can be granted to a chat role whose matrix denies the composed keys, it remains a residual bypass and must be gated or explicitly accepted row-level",
    "config_global": "documented by-design boundary: prompt values are not secrets and /api/config keeps the pre-existing any-role semantics; history is still admin/edit-only",
    "debug_catalog_system": "accepted: separate capability / no texts / system consumers"
  },
  "findings": {
    "blocking": [
      {
        "id": "M1C-R3-F01",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S10-13",
        "title": "POST /api/speech/try returns the composed prompt text; the matrix is not consulted",
        "expected": "A chat viewer excluded by view_roles for the base/core/style/expression prompt keys cannot read their text on any surface (403 or absent).",
        "actual": "With view_roles=['moderator'] for prompts.direct_chat_verbalizer_system_prompt, /api/prompts/.../versions is 403, but /api/speech/try is 200 and the chat override text is present in /current/layer_texts[0]/text and /current/system_masked.",
        "repro": "See section 3.1; status 200, hits in current.layer_texts[0].text and current.system_masked.",
        "disposition": "Gate the preview (base, core, style, expression keys) through prompt_access.resource_access/decide, or redact restricted layer texts; add a lock case."
      },
      {
        "id": "M1C-R3-F02",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S10-13 / MAC-S4-173",
        "title": "Block reset and rollback bypass edit_roles",
        "expected": "reset/rollback of a chat prompt value are governed by edit_roles like POST /speech/block/{id}.",
        "actual": "Both call _can_edit_speech only (persona edit + can_edit_param for global); with edit_roles=[] and section.content the reset returns 200 and rollback 404 (ACL passed), not 403. README 4.5 claims they are gated.",
        "repro": "Section 3.2: reset 200 (no_chat_override/no-op), rollback 404, POST block 403.",
        "disposition": "Call _resource_allowed(edit=True) in both handlers before the write, and add cases to the lock."
      },
      {
        "id": "M1C-R3-F03",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S4-173",
        "title": "Meme settings POST writes prompt_joke/prompt_image without the edit matrix",
        "expected": "Changing a prompts.meme_* value requires edit_roles on the effective chat matrix, like /api/prompts/{key}/activate.",
        "actual": "post_meme_settings checks only chat role access; _write_prompt_items/write_prompt_values has no per-key matrix check. With edit_roles=[] the request reaches the storage write (409 conflict, not 403). The GET showcase is correctly gated.",
        "repro": "Section 3.3: GET source=unavailable/text empty; POST 409 (storage), not 403.",
        "disposition": "Check prompt_access.editable(key) for every prompt item in the POST (and removals) before writing; add a lock case."
      }
    ],
    "backlog": [
      {
        "id": "M1C-R3-F04",
        "class": "BACKLOG_ONLY",
        "title": "The 30-test lock does not cover try/reset/rollback/meme POST",
        "impact": "The lock passes while R3-F01/F02/F03 are present; add cases for those surfaces.",
        "disposition": "Extend the lock with the repaired behavior."
      },
      {
        "id": "M1C-R3-F05",
        "class": "BACKLOG_ONLY",
        "title": "single-assembly claim still has inline effective_matrix calls",
        "impact": "web/api/routes.py 732-735 (/api/config item view_roles/edit_roles) and 1025-1027 (config write) build effective_matrix inline; values match, but a change to chat_param_matrix would not propagate.",
        "disposition": "Route them through chat_param_matrix or correct the claim."
      },
      {
        "id": "M1C-R3-F06",
        "class": "BACKLOG_ONLY",
        "title": "matrix input reads are fail-open",
        "impact": "chat_resources falls back to empty db_overrides/chat_root on read errors; a transient chat_params/db_override failure applies the default matrix, not the denying override. Pre-existing pattern, low probability.",
        "disposition": "Observe; consider failing closed for the prompt/speech view when the override read fails."
      }
    ]
  },
  "tests": {
    "lock": {
      "command": "pytest tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py -q",
      "base_ffdc6eadf": "13 failed, 17 passed",
      "cc7491b35": "8 failed, 22 passed",
      "candidate": "30 passed",
      "reproduced_by_reviewer": true
    },
    "regression_set": {
      "files": 20,
      "base": "9 failed, 481 passed",
      "candidate": "9 failed, 481 passed",
      "failure_names_identical": true,
      "note": "5 known webapp/104 failures + 4 pre-existing test_initiative_speech_layers_chat_overrides failures"
    },
    "deps_pin": "unchanged since r2: passes; r2 mutations P1/P2 still kill it"
  },
  "base_red": {
    "lock": ["4 prompt-view cases", "1 prompt chat-override deny", "4 speech block cases", "3 speech document reads", "1 meme text"],
    "prompt_view_matrix": {"versions": 200, "source": 200, "diff": 200, "baseline": 200, "config_has_key": false},
    "candidate_prompt_view_matrix": {"versions": 403, "source": 403, "diff": 403, "baseline": 403, "config_has_key": false}
  },
  "mutations": [
    {"id": "M2", "change": "chat_param_matrix ignores chat_root/perm_overrides", "killed_by": "3 chat-override tests", "restored": true},
    {"id": "M3", "change": "get_blocks list without the allow filter", "killed_by": "2 block-list tests", "restored": true},
    {"id": "r2 P1/P2", "change": "lockAuth call/assignment removed", "killed_by": "test_webapp_deps pin (unchanged since r2)", "restored": true}
  ],
  "probes": {
    "speech_read_write": {
      "cc7491b35": {"blocks": 200, "block_present": true, "detail": 200, "post": 409, "prompt": 403},
      "candidate": {"blocks": 200, "block_present": false, "detail": 403, "post": 403, "prompt": 403},
      "default_viewer": "block present, text present, detail 200 (both trees)",
      "global_admin": "block present, detail 200 (both trees)"
    },
    "speech_try": "candidate: 200; restricted base marker in current.layer_texts[0].text and current.system_masked; /api/prompts/{base}/versions 403",
    "reset_rollback": "candidate: reset 200 (no-op), rollback 404; POST block 403",
    "meme_post": "candidate: GET prompt text empty/source unavailable; POST 409 (storage), not 403",
    "overview": "candidate: 200, no marker in metadata-only payload",
    "inspector": "candidate: 403 for the seeded local_admin (no edit_persona); privileged-capability boundary"
  },
  "write_scope_violations": [],
  "deployability": {
    "as_closure": "NOT APPROVED (R3-F01/F02/F03)",
    "split_option": "The gated paths are a sound incremental improvement; if the Orchestrator separates /speech/try, reset/rollback and the meme POST write into a corrective, the rest can ship with the gate below while MAC-S10-13 stays PENDING.",
    "postdeploy_gate": [
      "Served web/api/prompt_access.py blob == d366d022cb53ac1cce3d34927f5ca9b72e7e9615; web/api/routes.py == 106d683eed7c0768c7f54710604f50830bdc4ddf; web/api/speech.py == ce704ee1e8e7f8132f035d3efc1a87fe4af38fb9; services/access.py == 3bf957fcc87bf25ecfd2c0a20fa8c8fb74cf3181; web/app.js == 140a0dd6f85ecccaa43679397b3160d9ec5b478c; web/index.html == 6eeeca285ee3f023adb0e1f64f8ecaa40e3355fe modulo __APP_VERSION__.",
      "git diff --name-only ffdc6eadf..<release> -- services web/api is exactly services/access.py + web/api/{prompt_access,routes,speech}.py; no DDL/config/flags.",
      "Run the 30-test lock and the 20-file regression set on the deployed checkout; healthz, version, schema/DDL 0, prompt settings/identity preserved, disk audit + cleanup keep=2.",
      "Read-only restricted-chat check: prompt endpoints 403, /speech/blocks hides the block, /speech/block 403, documents 403; /speech/try and reset/rollback and meme POST must be checked after the corrective (currently not compliant); default viewer and global admin still see content.",
      "Rollback to ffdc6eadf."
    ]
  }
}
```

## 1. Дельта и границы

`git diff cc7491b35..HEAD`: `web/api/prompt_access.py` (новый, 155 строк), `web/api/routes.py` (128 строк),
`web/api/speech.py` (88), `tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py` (+240, 30 тестов) и evidence.
`services/access.py` не менялся с r2 (`3bf957fc…`); `web/app.js`/`web/index.html` — те же блобы
(`140a0dd6f…`, `6eeeca285…`), UI-доказательство r1 переиспользуется. Вне разрешённых путей
(`web/api/*`, `services/access.py`, `web/app.js`, `web/index.html`, tests, tools, evidence) изменений
нет. Дерево чистое (только r1/r2/r3-артефакты ревью, untracked).

## 2. R2-F03 — закрыт

`prompt_access.chat_resources` читает `db_overrides` и `chat_root` один раз на запрос;
`ChatResources.matrix` вызывает `services.access.chat_param_matrix`; `visible/editable` — только
`can_view_param`/`can_edit_param`, без ручных сравнений. Тест `TestChatPermOverridesLayer` сеет
именно `chat_params.perm_overrides` (deny и grant-over-DB-deny), плюс speech-кейс
`test_speech_hides_block_on_chat_perm_override`. Моя мутация M2 («`chat_param_matrix` игнорирует
`chat_root`») убила 3 теста — F03 закрыт.

## 3. R2-F01/F02 — частично

### 3.1 Speech: что закрыто и что осталось (R3-F01)

На `cc7491b35` (старое дерево) и `55948c275` (кандидат) при `view_roles: ["moderator"]`,
`edit_roles: ["moderator"]` для `prompts.summary_narrator_system_prompt` и чатовом override:

| проверка | `cc7491b35` | `55948c275` |
|---|---|---|
| `GET /api/prompts/.../versions` | 403 | 403 |
| `GET /api/speech/blocks` | 200, блок есть | 200, **блока нет** |
| `GET /api/speech/block/{id}` | 200 | **403** |
| `POST /api/speech/block/{id}` | 409 (ACL пройден) | **403** |
| default local_admin: блок/текст | 200/есть | 200/есть (контроль) |
| global admin: блок/деталь | 200/200 | 200/200 (контроль) |

Документы `core/style/expression` на кандидате gated (тест, 6 кейсов), но **`POST /api/speech/try`
не gated**. `_preview_manifest` (`web/api/speech.py:2345-2468`) собирает `base_prompt` +
`core` + `style` + `expression` и возвращает `layer_texts` (с `_mask_text`) и `system_masked`;
`post_try` проверяет только `_can_view` (`4476-4478`). Воспроизведение (кандидат):

```python
# стенд пробы; чатовый override базового промпта, матрица чата запрещает просмотр
BASE = "prompts.direct_chat_verbalizer_system_prompt"
# ... fake chat_params.get_all_chat_params -> {"overrides": {BASE: "M1C-R3-TRY-MARKER"}}
c = m._client({(m.CHAT_A, m.LOCAL_ADMIN_ID): "local_admin"},
              {BASE: {"view_roles": ["moderator"], "edit_roles": ["moderator"]}})
c.get(f"/api/prompts/{BASE}/versions", headers=h)   # 403
r = c.post("/api/speech/try", json={"text": "привет"}, headers=h)   # 200
# r.json()["current"]["layer_texts"][0]["text"] содержит MARK
# r.json()["current"]["system_masked"] содержит MARK + режим
```

Инвентарь §4.5 называет это «ответ модели (не текст промпта)» — это неверно: ответ содержит
скомпонованный системный промпт. Это тот же класс, что R2-F01, и он не закрыт.

### 3.2 Reset/rollback (R3-F02)

`post_block_reset` (`speech.py:2961-3045`) и `post_block_rollback` (`3048-3145`) проверяют только
`_can_edit_speech`; `_resource_allowed` в них нет. С `local_admin` (section.content) и
`edit_roles: []`:

* `POST /api/speech/block/{id}` → **403** (новый гейт);
* `POST /api/speech/block/{id}/reset` → **200** (no_chat_override; гейт ACL пройден);
* `POST /api/speech/block/{id}/rollback` → **404** (ревизия не найдена; ACL пройден).

С реальным чатовым override reset удалит его, rollback запишет текст — в обход `edit_roles`.
README §4.5 (строка 266) утверждает, что reset/rollback gated; это неверно.

### 3.3 Meme POST (R3-F03)

`GET /api/initiative/meme-settings` на кандидате корректно скрывает текст:
`prompts.image.source == "unavailable"`, `text == ""`, `template.text == ""` (тест и мой прогон).
`POST /api/initiative/meme-settings` (`routes.py:7643-7830`) после ролевого гейта пишет
`prompt_items` через `_write_prompt_items` → `prompt_policy.write_prompt_values`; матрица
`edit_roles` для `prompts.meme_joke`/`prompts.meme_image` не проверяется. С `edit_roles: []`
запрос дошёл до записи и вернул 409 двойника хранилища, не 403. Запись промпта в обход
`can_edit_param`.

## 4. Инвентарь «без гейта»

* **`/speech/try`** — не honest (R3-F01), это блокер.
* **`/speech/inspector`** — принимаю как **осознанную границу с условием**: это диагностическая
  поверхность `_can_edit_inspector` (глобальный админ или явное `edit_persona`), отдающая
  скомпонованный payload, а не per-key историю; она зафиксирована в README §4.5. Условие: если
  `edit_persona` может быть выдан чатовой роли, чья матрица запрещает входящие в payload ключи, это
  остаётся остаточным обходом; тогда inspector надо гейтить матрицей или явно принять на уровне
  строки. Для засеянного `local_admin` inspector вернул 403 — обычному speech-viewer он недоступен.
* **`/speech/overview`** — honest: только состояния/счётчики; проба с маркером в чатовом override
  не нашла текста в ответе (2471 байт, маркера нет).
* **`/api/initiative/meme-settings`** — GET honest (текст скрыт), POST — нет: ответ gated, запись
  нет (R3-F03).
* **`/api/config` глобально** — задокументированная by-design граница (значения промптов не
  секреты; секреты — только admin), поведение не менялось; глобальная история закрыта `decide`.
* **`/api/debug/*`, `catalog`, системные потребители** — приняты: отдельные capability/метаданные/
  сборка бота, не пользовательские чтения.

## 5. Тесты, мутации, base-identical

* Замок: `ffdc6eadf` — 13 failed/17 passed; `cc7491b35` — 8 failed/22 passed (ровно новые speech/
  meme-кейсы); кандидат — 30 passed. RED проверен мной на трёх деревьях (`git archive`, блобы
  `routes.py` `91b97211…`/`16f5999a7…`/`106d683ee…`, `access.py` `4a3f2afcc…`/`3bf957fcc…`,
  `speech.py` `31a40eec3…`/`ce704ee1e…`).
* Мой 20-файловый набор (prompt/ACL/MOD-ACL/UI/speech/meme): база — 9 failed/481 passed; кандидат —
  те же 9/481, имена совпадают. Из них 5 известных webapp/104 и 4 пре-существующих
  `test_initiative_speech_layers_chat_overrides`; новых падений нет.
* Мутации: M2 (`chat_param_matrix` игнорирует `chat_root`) — 3 падения
  (`test_chat_override_denies`, `test_chat_override_can_grant_over_db_deny`,
  `test_speech_hides_block_on_chat_perm_override`); M3 (список блоков без фильтра) — 2 падения.
  Обе восстановлены побайтово (хеши совпали). Пин `test_webapp_deps.py` не менялся с r2; r2-мутации
  P1/P2 по-прежнему его убивают.
* Skip/xfail в замке нет; ослабленных утверждений в диффе нет.

## 6. Деплой

Как закрытие R2-F01/F02 — **нет** (R3-F01/F02/F03). Если Orchestrator выделит try/reset/rollback/
meme POST в отдельный корректирующий шаг, остальное — корректный инкрементальный релиз с гейтом:

* served blobs: `web/api/prompt_access.py` `d366d022…`, `routes.py` `106d683e…`, `speech.py`
  `ce704ee1…`, `services/access.py` `3bf957fc…`, `web/app.js` `140a0dd6f…`, `web/index.html`
  `6eeeca285…` (с подстановкой `__APP_VERSION__`); вне этих файлов серверных изменений нет, DDL/
  флагов/конфига нет;
* на выкаченном checkout — 30-тестовый замок и 20-файловый набор; healthz, версия, schema/DDL 0,
  сохранность настроек/промптов и identity, disk audit/cleanup keep=2;
* read-only: restricted chat — prompt 403, speech/blocks без строки, speech/block 403, документы 403;
  **плюс** проверка, что `/speech/try` не содержит restricted text (сейчас содержит — гейт должен
  падать), reset/rollback и meme POST режутся (сейчас нет); default viewer и global admin видят
  контент;
* откат — `ffdc6eadf`.

## 7. Что не проверено

Живой Telegram-клиент/групповой чат и продовая сессия; реальные записи chat_params/param_permissions
(двойники дают 409/503); полный 23k pytest и 84-файловый UI/config-набор не перепрогонялись (проверен
20-файловый набор; UI-блобы не менялись). Inspector с ролью, реально имеющей `edit_persona`, не
упражнялся — только проверено, что обычному local_admin он 403.

## 8. Гигиена

Временные деревья `ffdc6eadf`/`cc7491b35`/`55948c275` и скрипты — в `%TEMP%\opencode\m1c-r3`,
удалены после проверки; рабочие worktree и профиль пользователя не затрагивались. В репозитории
добавлен только этот файл (untracked); r1/r2-артефакты сохранены.
