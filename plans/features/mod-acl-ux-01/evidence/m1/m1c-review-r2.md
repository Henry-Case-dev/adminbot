# MOD-ACL-UX-01 · M1-C — независимое ревью r2 (дельта F01/F02)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Дата:** 2026-11-26 14:53 +12:00.
**Кандидат:** `cc7491b355a8edc2f881e41406aee74307d5d44c` (ветка `feat/mod-acl-m1c`, запушена; код-коммит `bd9eb766d`, evidence `cc7491b35`).
**Предыдущий tip:** `a6e55ce706f4ba038a96643a3d548219ac8b9bce` — вердикт r1 `NEEDS_FIXES` (F01/F02).
**База:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` — 2.58.251.
**Роль:** узкая дельта-приёмка корректива F01/F02, read-only по кандидату.

## Вердикт: NEEDS_FIXES

Исправление промпт-маршрутов сделано правильно и доказано: на `a6e55ce70` четыре эндпоинта отдают
200 с текстом при `view_roles: ["moderator"]`, на `cc7491b35` — 403 и без текста; новый pytest-замок
реален (13 тестов на настоящих роутерах, RED 4 / GREEN 13), пин `test_webapp_deps.py` выровнен без
ослабления (обе мутации убивают его). Но **F02 не закрыт полностью**, и **F01 закрыт частично**:

1. **R2-F01 (blocker):** `/api/speech/blocks` и `/api/speech/block/{block_id}` отдают **тот же**
   блок `summary.base.narrator` (`pg_key prompts.summary_narrator_system_prompt`) с полным
   `effective.text` тому же `local_admin`, которому `view_roles` запрещает просмотр: 200 и текст,
   тогда как `/api/prompts/...` уже 403. Это не «другое семейство `speech.*`»: `web/api/speech.py`
   импортирует `services.prompt_registry` и итерирует `pr.all_blocks()`; тот же ресурс, второй ACL
   (`_persona_can_view`), который для промптов запрещён аудитом. README §4.2 («Не покрыто…
   скомпонованный промпт другого семейства») фактически неверен.
2. **R2-F02 (blocker, тот же ресурс):** запись через `/api/speech/block/{id}` в чатовом скоупе
   решается `_persona_can_edit`, а не `edit_roles`: `local_admin` с `edit_roles: []` проходит гейт
   (запрос дошёл до хранилища и вернул 409 двойника, не 403). В рабочем профиле чата это запись
   промпта в обход `can_edit_param`.
3. **R2-F03 (blocker для F01):** замок не покрывает чатовый слой `chat_params.perm_overrides`:
   тест сеет матрицу через `param_permissions` (`conn.perm_rows`), а не через `perm_overrides`.
   Мутация «`chat_param_matrix` игнорирует `chat_root`» **выживает** — все 13 тестов зелёные, хотя
   чатовая матрица при этом перестаёт применяться. Для строки про групповой чат это существенная
   дыра в замке (поведение сейчас корректно — 403/скрытый ключ проверены мной отдельно).

UI-часть (`MAC-S4-171/172`) в этой дельте не менялась: блобы `web/app.js` = `140a0dd6f…`,
`web/index.html` = `6eeeca285…` те же, что в r1; предыдущее доказательство и вердикты сохраняются.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/m1/m1c-review-r2.md",
  "verdict": "NEEDS_FIXES",
  "candidate": "cc7491b355a8edc2f881e41406aee74307d5d44c",
  "product_candidate": "bd9eb766d",
  "previous_tip": "a6e55ce706f4ba038a96643a3d548219ac8b9bce",
  "base": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "base_version": "2.58.251",
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4",
  "reviewed_at": "2026-11-26T14:53:12+12:00",
  "f01_closure": {
    "status": "PARTIAL",
    "closed": "Permanent test exists (13 tests, real routers/services, storage doubles only), RED 4 on a6e55ce70, GREEN 13 on the corrective, deps pin realigned and mutation-killed.",
    "open": "The lock seeds param_permissions (DB layer) only; the chat perm_overrides layer is not covered (mutation M2 survives). The speech surface is not covered."
  },
  "f02_closure": {
    "status": "PARTIAL",
    "closed": "On all four prompt endpoints (versions/source/diff/baseline) the restricted local_admin goes from 200 (source/diff with body) to 403 with no body; /api/config hides the same key in both.",
    "open": "/api/speech/blocks and /api/speech/block/{id} still return the same prompt block text (200, full body) to the same restricted actor; the speech write gate ignores edit_roles in chat scope."
  },
  "per_row": {
    "MAC-S4-171": {
      "verdict": "READY_FOR_LIVE_NOT_VERIFIED",
      "bindable": "READY_FOR_LIVE (unchanged; UI blobs identical to the r1-verified candidate)",
      "note": "No UI delta in this correction; the r1 proof (unit 15, browser 14/14, 4 mutations) applies to the identical blobs."
    },
    "MAC-S4-172": {
      "verdict": "PARTIAL_ROW_STAYS_PENDING",
      "bindable": "PENDING",
      "note": "Unchanged from r1; chat/Telegram and telemetry channels still not covered."
    },
    "MAC-S10-13": {
      "verdict": "NOT_MET_ROW_STAYS_PENDING",
      "bindable": "PENDING; must not be bound",
      "note": "Prompt endpoints fixed, but the same prompt text is still readable and writable through /api/speech/* with a second ACL; the permanent lock also misses the chat perm_overrides layer."
    }
  },
  "findings": {
    "blocking": [
      {
        "id": "M1C-R2-F01",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S10-13",
        "title": "/api/speech/blocks and /api/speech/block/{id} expose the same prompt block text without the view matrix",
        "expected": "A local_admin excluded by the prompt's view_roles cannot read its history/body on any surface (403 or absent), per 'prompts visible strictly by resource ACL, including group chat context'.",
        "actual": "With view_roles=['moderator'], edit_roles=['moderator'] and a persisted chat override: /api/config hides the key; /api/prompts/{key}/versions is 403; but /api/speech/blocks is 200 with effective.text equal to the override, and /api/speech/block/summary.base.narrator is 200 with the same text (source='chat').",
        "repro": "See the script in section 3.2; output: config_has_key False, prompts/versions 403, speech/blocks 200 text True, speech/block 200 text True. Reproduced on both the old tree and the corrective.",
        "disposition": "Guard the speech read endpoints with the same chat_param_matrix + can_view_param (or explicitly reclassify the speech surface with the Orchestrator and adjust the row acceptance; the current 'different family' wording is factually wrong). Do not bind MAC-S10-13 before this."
      },
      {
        "id": "M1C-R2-F02",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S10-13",
        "title": "Speech write in chat scope ignores edit_roles (second write ACL for the same prompt block)",
        "expected": "Changing a chat prompt is governed by edit_roles/can_edit_param on the effective matrix, like activate/baseline/restore.",
        "actual": "post_block calls _can_edit_speech(chat scope) -> _persona_can_edit; with edit_roles=[] a local_admin passes the ACL and reaches write_speech_value (the stand returns 409 from the storage double, not 403). The same pg_key is writable in bypass of the matrix.",
        "repro": "POST /api/speech/block/summary.base.narrator {text, scope:'chat'} with edit_roles=[] -> 409 (storage), not 403; code: web/api/speech.py 360-381, 2829-2855.",
        "disposition": "Apply can_edit_param with the chat matrix in the chat branch of _can_edit_speech, and cover it in the lock; the stand's write persistence limitation must be stated honestly."
      },
      {
        "id": "M1C-R2-F03",
        "class": "IN_SCOPE",
        "severity": "medium",
        "row": "MAC-S10-13 / F01",
        "title": "The new lock does not discriminate the chat perm_overrides layer",
        "expected": "The permanent test locks the chat-scope matrix as assembled from defaults + DB override + chat perm_overrides; a regression ignoring the chat layer must fail.",
        "actual": "The test seeds conn.perm_rows (param_permissions, DB layer) only; mutation M2 (chat_param_matrix ignores chat_root) leaves all 13 tests green. The chat layer behavior itself is correct (403/absent, verified separately).",
        "repro": "Apply the M2 patch to services/access.py on a copy: pytest tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py -> 13 passed.",
        "disposition": "Add a chat perm_overrides case to make_client (chat_params.get_all_chat_params returns perm_overrides) and assert 403 + config hidden; keep the DB-layer case."
      }
    ],
    "backlog": [
      {
        "id": "M1C-R2-F04",
        "class": "BACKLOG_ONLY",
        "title": "single-assembly claim is overstated",
        "impact": "web/api/routes.py still builds effective_matrix inline for /api/config item view_roles/edit_roles metadata (732-735) and for the config write (1025-1027); values are identical, but a future change to chat_param_matrix would not propagate to them.",
        "disposition": "Either route those two call sites through chat_param_matrix or correct the README wording; no behavioral divergence today."
      },
      {
        "id": "M1C-R2-F05",
        "class": "BACKLOG_ONLY",
        "title": "README says /api/speech/* is a different resource family; it is the same prompt registry",
        "impact": "Documentation/scope claim is false (speech.py imports services.prompt_registry and iterates pr.all_blocks()); it hides the R2-F01 path.",
        "disposition": "Correct together with R2-F01."
      },
      {
        "id": "M1C-R2-F06",
        "class": "BACKLOG_ONLY",
        "title": "The chat perm_overrides write path was not exercised on the stand",
        "impact": "PUT param_permissions/chat perm_overrides is 503 in the doubles; the behavior is correct via the direct-seed probe, but the write path has no end-to-end test.",
        "disposition": "Optional: extend the stand with a chat_params write double; not required for this row if R2-F03 is added."
      }
    ]
  },
  "tests": {
    "new_lock": {
      "command": "pytest tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py -q",
      "old_tree_a6e55ce70": "4 failed, 9 passed (versions/source/diff/baseline; source/diff bodies contain the text)",
      "candidate": "13 passed",
      "reproduced_by_reviewer": true
    },
    "touched_set": {
      "files": 13,
      "base_ffdc6eadf": "5 failed, 339 passed",
      "candidate": "5 failed, 339 passed",
      "failure_names_identical": true,
      "old_tip_a6e55ce70": "6 failed (the extra is the stale test_webapp_deps pin, fixed by the corrective)"
    },
    "deps_pin": {
      "file": "tests/test_webapp_deps.py::TestFrontNoContext::test_retry_locks_when_me_missing",
      "candidate": "passes",
      "mutations": "remove the lockAuth call -> fails; drop this.authLocked=true from lockAuth -> fails",
      "verdict": "alignment to the single entry point, not a weakened assertion"
    }
  },
  "base_red": {
    "old_tree": "4 view failures on versions/source/diff/baseline",
    "base_blobs_equal_old": "web/api/routes.py 91b97211, services/access.py 4a3f2afc",
    "prompt_endpoint_matrix_old": {"versions": 200, "source": 200, "diff": 200, "baseline": 200, "config_has_key": false},
    "prompt_endpoint_matrix_new": {"versions": 403, "source": 403, "diff": 403, "baseline": 403, "config_has_key": false}
  },
  "mutations": [
    {"id": "M1", "change": "bypass can_view_param in _prompt_require_view", "killed_by": "4 view tests", "restored": true},
    {"id": "M2", "change": "chat_param_matrix ignores chat perm_overrides", "killed_by": "NOT KILLED (13 passed) -> R2-F03", "restored": true},
    {"id": "P1", "change": "remove the lockAuth call from retryInitData", "killed_by": "test_retry_locks_when_me_missing", "restored": true},
    {"id": "P2", "change": "remove this.authLocked=true from lockAuth", "killed_by": "test_retry_locks_when_me_missing", "restored": true}
  ],
  "probes": {
    "speech_read": "200 with the full chat override text for a local_admin excluded by view_roles (both old and new trees)",
    "speech_write": "ACL gate passes (409 storage, not 403) with edit_roles=[]",
    "chat_perm_overrides": "prompt endpoints 403 and config hidden (correct behavior), but untested by the lock"
  },
  "write_scope_violations": [],
  "deployability": {
    "as_closure_of_f02": "NOT APPROVED (R2-F01/F02)",
    "code_change_alone": "The prompt-endpoint fix is a sound small server-side release; if the Orchestrator separates the speech surface into its own row, it can ship with the gate below and MAC-S10-13 stays PENDING.",
    "postdeploy_gate": [
      "Served services/access.py blob == 3bf957fcc87bf25ecfd2c0a20fa8c8fb74cf3181; served web/api/routes.py blob == 16f5999a78678ebc28c8bb2a13c93647877885c9.",
      "Served /web/app.js == 140a0dd6f85ecccaa43679397b3160d9ec5b478c; served /web/index.html == 6eeeca285ee3f023adb0e1f64f8ecaa40e3355fe modulo __APP_VERSION__.",
      "git diff --name-only ffdc6eadf..<release> -- services web/api is exactly services/access.py + web/api/routes.py; no DDL/config/flags.",
      "Run the new lock on the deployed checkout (13 passed) and the touched shims; healthz 200; version; schema/DDL 0; prompt settings and identity preserved; disk audit + cleanup keep=2.",
      "Read-only real check: a prompt screen still opens for a legitimate default viewer (no access loss); a restricted chat override returns 403 on the prompt endpoints if a reversible matrix/test chat is available, otherwise record the honest not-exercised state.",
      "Rollback to ffdc6eadf."
    ]
  }
}
```

## 1. Дельта

`git diff a6e55ce70..HEAD` — только `services/access.py` (+18), `web/api/routes.py` (+72/−?),
`tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py` (новый, 312 строк), `tests/test_webapp_deps.py`
(выравнивание пина) и evidence. `web/app.js`/`web/index.html` байт-идентичны r1-кандидату
(`140a0dd6f…`, `6eeeca285…`) — UI-доказательство r1 переиспользуется. Вне разрешённых путей
изменений нет; PNG из `plans/features/evol/audit/evidence/` в коммиты не попали (дерево чистое).

## 2. F01 — замок

`tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py` — 13 тестов, реальные `create_app` + роутеры +
`access_for/effective_matrix/can_view_param/can_edit_param`; двойники — только хранилище и журнал,
как в соседних ACL-наборах. RED на `a6e55ce70` (и на базе: серверные блобы те же) — ровно 4 кейса
просмотра, 9 зелёных; на кандидате 13/13. Это настоящий замок, а не реимплементация.

**Но:** тест задаёт матрицу через `param_permissions` (`conn.perm_rows`), а чатовый слой
`chat_params.perm_overrides` не задаёт. Мутация M2 («`chat_param_matrix` игнорирует `chat_root`»)
**выживает**: 13/13 зелёные. Поведение чатового слоя при этом корректно — я отдельно засеял
`perm_overrides` и получил 403 на `/versions` и отсутствие ключа в `/api/config`; но замок этого не
удерживает. Для строки «включая контекст группового чата» это существенно: регрессия именно
чатового override прошла бы незамеченной.

Дополнительно: `/api/speech/*` не покрыт (см. §3), хотя отдаёт те же блоки.

## 3. F02 — просмотр

### 3.1 Что закрыто

Матрица «на базе → на кандидате» для `local_admin` с `view_roles: ["moderator"]`,
`edit_roles: ["moderator"]` (я воспроизвёл на деревьях `a6e55ce70` и `cc7491b35`, старый и новый
`routes.py`/`access.py` побайтово):

| endpoint | `a6e55ce70` | `cc7491b35` |
|---|---|---|
| `/api/config` — ключ в items | нет | нет |
| `/api/prompts/{key}/versions` | 200 | **403** |
| `/api/prompts/revisions/{id}/source` | 200, тело = текст | **403**, текста нет |
| `/api/prompts/revisions/diff` | 200, diff с текстом | **403**, текста нет |
| `/api/prompts/{key}/baseline` | 200 | **403** |
| `/activate` | 403 | 403 |

`_prompt_require_view` (`web/api/routes.py:6179-6217`) теперь возвращает `(ctx, matrix)` и вызывает
`can_view_param`; `_prompt_require_edit` использует тот же результат (`6221-6240`); сборка —
`services/access.py:508-523` `chat_param_matrix`. 403 (не 404) соответствует конвенции маршрутов:
запись и чат существуют, запрещён ресурс; detail — `нет права на <pg_key>` (имя ключа, который
запросил сам пользователь; содержимого/служебного состояния нет). Глобальный путь (`chat_id is
None`) не менялся; `view_roles |= edit_roles` сохраняет доступ редактору; глобальный админ проходит
`can_view_param` всегда (тест `TestGlobalAdminUnaffected`). Легитимный просмотрщик не потерял
доступ: для дефолтной матрицы тот же актор видит всё (контроль в тесте + мой прогон). Кастомная
чатовая роль вне `{local_admin, moderator}` по-прежнему отсекается старым чатовым гейтом — это
пре-существующая граница, не регрессия.

### 3.2 Что осталось (R2-F01)

`/api/speech/blocks` и `/api/speech/block/{block_id}` — это **тот же** реестр промптов:
`web/api/speech.py:38` импортирует `services.prompt_registry`, `_blocks_rows` (635-655) итерирует
`pr.all_blocks()` и кладёт `effective.text` в ответ; `/speech/blocks` (2782-2804) и
`/speech/block/{id}` (2815-2826) гейтятся только `_can_view` → `_persona_can_view`. Активация
промпта пишет чатовый override (`services/prompt_release_policy.py:2719-2730`
`store.set_chat_override`), который speech читает как `overrides[pg_key]`. Политика релиза в
продакшене активна (`set_release_policy_active(True)` при применении релиза), поэтому persisted
чат-текст является эффективным слоем и не удерживается.

Воспроизведение (из worktree кандидата; стенд пробы, политика релиза включена; вывод проверен):

```python
import importlib.util, os
p = "plans/features/mod-acl-ux-01/evidence/m1/m1c/probe_prompt_chat_acl.py"
s = importlib.util.spec_from_file_location("probe_m1c", p)
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
from services import chat_params as cp
from services import prompt_registry as pr
CHAT_TEXT = "M1C-R2-SPEECH-MARKER: override рассказчика\n"
async def fake_root(chat_id, *a, **kw):
    return {"overrides": {m.PG_KEY: CHAT_TEXT}, "perm_overrides": {}}
cp.get_all_chat_params = fake_root
pr.set_release_policy_active(True)
c = m._client({(m.CHAT_A, m.LOCAL_ADMIN_ID): "local_admin"},
              {m.PG_KEY: {"view_roles": ["moderator"], "edit_roles": ["moderator"]}})
h = m._hdr(m.LOCAL_ADMIN_ID, m.CHAT_A)
print("config", m.PG_KEY in [i["key"] for i in c.get("/api/config", headers=h).json()["items"]])
print("prompts", c.get(f"/api/prompts/{m.PG_KEY}/versions", headers=h).status_code)
b = c.get("/api/speech/blocks", headers=h)
row = [r for r in b.json()["blocks"] if r["block_id"] == m.BLOCK][0]
print("speech/blocks", b.status_code, row["effective"]["text"] == CHAT_TEXT)
d = c.get("/api/speech/block/" + m.BLOCK, headers=h)
print("speech/block", d.status_code, d.json()["effective"]["text"] == CHAT_TEXT)
```

Фактический вывод:

```text
config False
prompts 403
speech/blocks 200 True
speech/block 200 True
```

То есть тот же актор, тот же `pg_key`, тот же текст: в промпт-маршрутах 403, в speech — 200.
README §4.2 называет это «скомпонованным промптом другого семейства `speech.*`» — это неверно:
возвращается именно блок основного реестра `summary.base.narrator`. Пока поверхность не закрыта
или явно не переклассифицирована с изменением acceptance строки, `MAC-S10-13` не выполнен.

**Запись (R2-F02).** `post_block` (`web/api/speech.py:2829-2855`) проверяет
`_can_edit_speech(..., chat_id=scope[0])`, а та в чатовом скоупе возвращает `_persona_can_edit`
(360-381), не `can_edit_param`. `local_admin` с `edit_roles: []` проходит гейт: запрос дошёл до
`write_speech_value` и вернул 409 двойника хранилища (не 403). В рабочем профиле чата это запись
промпта в обход матрицы; стенд не сохранил значение (двойник), поэтому end-to-end запись не
доказана, но ACL-гейт пройден — это видно по коду и по коду ответа.

## 4. Тесты, мутации, base-identical

* Новый замок: `a6e55ce70` — 4 failed/9 passed (versions/source/diff/baseline; в source/diff тело
  содержит текст), `cc7491b35` — 13 passed. RED на базе эквивалентен: блобы `routes.py`
  (`91b97211…`) и `access.py` (`4a3f2afc…`) на `a6e55ce70` и `ffdc6eadf` совпадают.
* Мой набор из 13 файлов (prompt/ACL/MOD-ACL/UI-швы): база — 5 failed/339 passed; кандидат — те же
  5/339, имена совпадают. На старом tip `a6e55ce70` — 6 failed: дополнительный
  `test_webapp_deps.py::TestFrontNoContext::test_retry_locks_when_me_missing`, который корректирующий
  коммит чинит выравниванием пина. Это не регрессия, а исправление сломанного UI-коммитом пина.
* Мутации: M1 (bypass matrix) → 4 view-теста падают; M2 (ignore chat perm_overrides) → **13 passed,
  выжила** (R2-F03); P1 (убрать вызов `lockAuth` в retry) → пин падает; P2 (убрать
  `this.authLocked=true` из `lockAuth`) → пин падает. Всё восстановлено (ход-хеши совпали).
* Пин `tests/test_webapp_deps.py` — не ослаблен: он по-прежнему требует вызов единой точки в
  retry и оба присваивания в помощнике; обе поведенческие мутации его убивают. Это легитимное
  выравнивание под уже принятый `lockAuth`.

## 5. Деплой

Как закрытие F02 — **нет** (R2-F01/F02). Само исправление промпт-маршрутов — корректный малый
серверный релиз; если Orchestrator выделит speech-поверхность в отдельную строку и оставит
MAC-S10-13 в PENDING, релиз возможен с гейтом:

* served `services/access.py` = `3bf957fc…`, `web/api/routes.py` = `16f5999a…`; `web/app.js` =
  `140a0dd6f…`, `web/index.html` = `6eeeca285…` (с подстановкой `__APP_VERSION__`); вне этих файлов
  серверных изменений нет (`git diff --name-only ffdc6eadf..<release> -- services web/api` — ровно
  два файла), DDL/флагов/конфига нет;
* на выкаченном checkout прогнать новый замок (13 passed) и затронутые швы; healthz, версия,
  schema/DDL 0, сохранность настроек/промптов и identity, `disk audit` + `disk cleanup --apply`
  (keep=2);
* read-only живая проверка: дефолтный просмотрщик по-прежнему открывает промпт (нет потери
  доступа), а ограниченный чатовый override даёт 403 на промпт-маршрутах — если есть обратимый
  тестовый чат/запись; иначе честно зафиксировать «не упражнялось»;
* откат — `ffdc6eadf`.

## 6. Что не проверено

Живой Telegram-клиент/групповой чат и продовая сессия; реальная запись `param_permissions`/
`perm_overrides` (двойники дают 503/409); полный 23k pytest; 84-файловый UI/config-набор не
перепрогонялся (проверен 13-файловый набор + UI-блобы не менялись). Speech-поверхность проверена
через реальные роутеры и реальный RBAC на стенде, не на живом чате.

## 7. Гигиена

Временные деревья `ffdc6eadf`/`a6e55ce70`/`cc7491b35` и скрипты — в
`%TEMP%\opencode\m1c-r2`, удалены после проверки; рабочие worktree и профиль пользователя не
затрагивались. В репозитории изменён только этот файл (untracked); предыдущий r1-артефакт сохранён.
