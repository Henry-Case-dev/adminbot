# MOD-ACL-UX-01 · M1-C — независимое ревью r1

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Дата:** 2026-11-26 13:54 +12:00.
**Кандидат:** `a6e55ce706f4ba038a96643a3d548219ac8b9bce` (ветка `feat/mod-acl-m1c`, запушена;
продуктовый коммит `b3d4b95de`, evidence сверху `9cf3dff99` + `a6e55ce70`).
**База:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` — 2.58.251.
**Рабочее дерево:** `WorkspaceData/worktrees/c742e4de9e92c489/mod-acl-ux-01-1e46be007668-75a10b81`.
**Роль:** контрактная приёмка инкремента (bounded acceptance). Без деплоя, merge, push; продукт, тесты и планы не правились — только этот артефакт (не закоммичен).

## Вердикт: NEEDS_FIXES

UI-часть инкремента (`MAC-S4-171`, `MAC-S4-172`) технически состоятельна: оба дефекта
воспроизведены на базе, исправлены, различающий тест и браузерный прогон подтверждены, четыре
мутации убиты. Но инкремент в заявленном виде не принимается из-за `MAC-S10-13`:

1. **F01 (в scope строки):** постоянного замка ACL промптов в групповом чате нет. Проба в
   `plans/features/**/evidence` не исполняется ни одним сьютом и замком не является; тест-файл —
   это не расширение продуктового scope, поэтому аргумент «вне назначенной области записи» не
   отменяет требование acceptance «поведение заперто».
2. **F02 (в scope строки):** независимый контрпример показал, что **просмотр** промпта в чатовом
   скоупе не применяет действующую `view_roles`-матрицу: при `view_roles: ["moderator"]`,
   `edit_roles: ["moderator"]` локальный админ чата получает `403` на активацию (правильно), но
   `200` и **полный текст промпта** на `/api/prompts/revisions/{id}/source` и `200` на `/versions`,
   тогда как `/api/config` тот же ключ ему не отдаёт. Заявление evidence «ACL действительно
   применяется» для просмотра неверно; acceptance строки «промпты видны строго по resource ACL,
   включая контекст группового чата» не выполнен.

Оба факта относятся к `MAC-S10-13`; ни один не вызван UI-правкой кандидата (серверные файлы
байт-идентичны базе), но строка входит в назначенный набор инкремента и не может быть привязана.
Для UI-части путь есть: Orchestrator может выделить коммит `b3d4b95de` в малый UI-релиз (см. §7),
оставив `MAC-S10-13` в PENDING с корректировкой evidence; это решение Orchestrator, а не приёмка
инкремента целиком.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/m1/m1c-review-r1.md",
  "verdict": "NEEDS_FIXES",
  "candidate": "a6e55ce706f4ba038a96643a3d548219ac8b9bce",
  "product_candidate": "b3d4b95de",
  "base": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "base_version": "2.58.251",
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4",
  "reviewed_at": "2026-11-26T13:54:19+12:00",
  "scope": ["MAC-S4-171", "MAC-S4-172", "MAC-S10-13"],
  "per_row": {
    "MAC-S4-171": {
      "verdict": "READY_FOR_LIVE_NOT_VERIFIED",
      "bindable": "READY_FOR_LIVE (live_required=true; preprod live screen outstanding)",
      "note": "Both 401 causes and 403/404/503 are distinguishable in the UI on served candidate bytes at 1440 and 390; base is RED exactly where claimed; four states are locked by the js test and the browser harness. Backend is byte-identical to the base and was locked in M1-B. live_required=true means VERIFIED cannot be bound from a local stub."
    },
    "MAC-S4-172": {
      "verdict": "PARTIAL_ROW_STAYS_PENDING",
      "bindable": "PENDING",
      "note": "The DOM/error channel is now genuinely closed: planted literal present in the raw response is absent from text/HTML/console on the candidate, present on the base; benign control is visible on both. Chat/Telegram output and telemetry are still not covered, so the row acceptance is not met."
    },
    "MAC-S10-13": {
      "verdict": "NOT_MET_ROW_STAYS_PENDING",
      "bindable": "PENDING; must not be bound",
      "note": "Edit side (activation) is enforced and the probe's 5/5 is reproduced; the view side is not governed by the effective view matrix (F02), and no permanent repository lock exists (F01)."
    }
  },
  "findings": {
    "blocking": [
      {
        "id": "M1C-R1-F01",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S10-13",
        "title": "No permanent lock for prompt ACL in a group chat; the evidence probe is not executed by any suite",
        "expected": "The row's behaviour is enforced and demonstrably locked by a repository test (acceptance requires a durable lock; a test-only file is not an expansion of product scope).",
        "actual": "Only plans/features/mod-acl-ux-01/evidence/m1/m1c/probe_prompt_chat_acl.py exists; no tests/test_*.py covers chat-scope prompt view/edit. The builder's stated reason is the assigned write scope; that does not apply to a test-only file.",
        "repro": "git grep -n 'prompt_chat_acl' tests/ -> no permanent test; pytest tests/ does not execute the evidence probe.",
        "disposition": "Add tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py (test-only) covering view and edit, foreign chat and participant isolation, global admin control, and the view_roles-denial case that F02 exposes; then re-review the delta."
      },
      {
        "id": "M1C-R1-F02",
        "class": "IN_SCOPE",
        "severity": "high",
        "row": "MAC-S10-13",
        "title": "Chat-scope prompt view ignores the effective view_roles matrix: the prompt text is returned to a role the matrix excludes",
        "expected": "A local admin excluded from view_roles for a chat prompt cannot read its history/body (403 or absent), as required by 'prompts visible strictly by resource ACL, including group chat context' and MAC-S4-173 'read/change by the resource-based matrix'.",
        "actual": "With view_roles=['moderator'], edit_roles=['moderator'] (a valid normalized matrix, also both-empty): GET /api/config hides the key (False), activation is 403 (correct), but GET /api/prompts/{key}/versions is 200 (1 entry, can_activate=false) and GET /api/prompts/revisions/{rev}/source is 200 with body equal to the full prompt text.",
        "repro": "Probe stand (real routers, real access_for/effective_matrix; only storage doubled). See §4.2 for the exact script; output: config_has_key=false, source=200 body_equals=true, versions=200 can_activate=false, activate=403.",
        "disposition": "Either enforce can_view_param with the effective matrix (db_override + chat perm_overrides) in _prompt_require_view for chat scope, or explicitly record that prompt history is a management surface not governed by view_roles and reconcile the row acceptance/audit wording with the Orchestrator. Until then MAC-S10-13 is not met. Pre-existing on the base, not a candidate regression."
      }
    ],
    "backlog": [
      {
        "id": "M1C-R1-F03",
        "class": "BACKLOG_ONLY",
        "title": "Evidence README overstates prompt ACL enforcement",
        "impact": "README §4 says 'ACL действительно применяется' for view and edit; the independent counterexample disproves the view half. Documentation only once F02 is decided.",
        "disposition": "Correct in the same edit that resolves F02."
      },
      {
        "id": "M1C-R1-F04",
        "class": "BACKLOG_ONLY",
        "title": "probe-prompt-chat-acl.txt is UTF-16LE with BOM",
        "impact": "Git stores it as binary; the evidence is not reviewable in diffs.",
        "disposition": "Use UTF-8 on the next evidence edit."
      },
      {
        "id": "M1C-R1-F05",
        "class": "BACKLOG_ONLY",
        "title": "Mobile roles error state still shows the main pane's 'Выберите роль слева.' under the error card",
        "impact": "Cosmetic contradiction in the same error state; the error card itself is visible, fits 390 (374x170) and has a reachable retry button. Pre-existing mobile layout; the third tab is clipped by the existing scrollable tab strip.",
        "disposition": "Optional polish; not part of the row acceptance."
      },
      {
        "id": "M1C-R1-F06",
        "class": "BACKLOG_ONLY",
        "title": "errText now maps unknown object/array detail (sanitized FastAPI 422 list) to generic 'ошибка сервера'",
        "impact": "Deliberate and safe for MAC-S4-172; loses field-level 422 text that was previously JSON-dumped. No row requires the dump; string detail and code/message/reason stay visible.",
        "disposition": "Keep unless a concrete screen needs field-level 422 text; then add a dedicated formatter."
      },
      {
        "id": "M1C-R1-F07",
        "class": "BACKLOG_ONLY",
        "title": "addLocalAdmin still interpolates e.message raw (would show [object Object])",
        "impact": "Pre-existing, no payload leak, outside the changed surface.",
        "disposition": "Optional consistency cleanup."
      }
    ]
  },
  "tests": {
    "unit_ui_states": {
      "command": "node tests/js/mod_acl_ux_m1c_ui_states_test.js",
      "base": "MOD-ACL-M1C-UI-FAILED (4): A2, A5, B3, B4",
      "candidate": "MOD-ACL-M1C-UI-OK (15 checks)",
      "reproduced_by_reviewer": true
    },
    "browser_e2e": {
      "command": "python tools/ui_mod_acl_m1c_e2e.py [--root <base>]",
      "base": "FAILED (11) of 14 scenario-viewports",
      "candidate": "OK (14/14)",
      "sensitivity_control": "audit_known_fields passes on base and candidate",
      "reproduced_by_reviewer": true
    },
    "js_suite": {
      "files": 140,
      "base": "132 PASS / 8 FAIL",
      "candidate": "133 PASS / 7 FAIL",
      "diff": "exactly one changed line: mod_acl_ux_m1c_ui_states_test.js FAIL->PASS",
      "reproduced_by_reviewer": "evidence files diffed; the 7 pre-existing failures re-run on both worktrees and fail identically"
    },
    "python_touched_shims": {
      "files": 8,
      "candidate": "5 failed, 158 passed",
      "base": "identical 5 failed, 158 passed",
      "failure_names": [
        "test_webapp_evol_w14_states.py::TestUnifiedCheckboxes::test_every_native_checkbox_is_a_design_system_control",
        "test_webapp_js_unit.py::test_js_unit_routing_and_scope_guard",
        "test_webapp_js_unit.py::test_js_unit_round1024_image_key",
        "test_webapp_js_unit.py::test_js_unit_round1025_f7_permsoc_local",
        "test_104_backend_additions.py::test_user_facing_text_updated"
      ],
      "reproduced_by_reviewer": true
    },
    "prompt_acl_probe": {
      "command": "python plans/features/mod-acl-ux-01/evidence/m1/m1c/probe_prompt_chat_acl.py",
      "result": "PROMPT-CHAT-ACL-ENFORCED 5/5",
      "reproduced_by_reviewer": true
    }
  },
  "base_red": {
    "unit": ["A2 (401/missing == 401/invalid)", "A5 (ApiError message 'unauthorized')", "B3 (planted literal in DOM binding)", "B4 (errText serializes unknown object)"],
    "browser": [
      "auth_missing 1440/390: no banner (empty shell)",
      "auth_invalid 1440/390: no banner (empty shell)",
      "audit_secret_detail 1440/390: planted literal in DOM text and HTML",
      "access_403/404/503 390: state text hidden (display:none aside)"
    ],
    "base_failure_sets_identical": true
  },
  "mutations": [
    {"id": "M1", "change": "errText unknown object -> JSON.stringify(m)", "killed_by": "unit B3, B4", "restored": true},
    {"id": "M2", "change": "initDataCause collapses both 401 causes to 'unknown'", "killed_by": "unit A2, A3", "restored": true},
    {"id": "M3", "change": "remove :style='rolesError ? {display:block} : null'", "killed_by": "browser access_403/404/503 at 390 only (3)", "restored": true},
    {"id": "M4", "change": "remove first-load lockAuth banner on !me", "killed_by": "browser auth_missing/auth_invalid at 390 and 1440 (4)", "restored": true}
  ],
  "probes": {
    "prompt_acl_edit": {
      "cases": "5/5 as declared",
      "independent_variants": [
        "edit_roles=[] -> activation 403 (edit gate real)",
        "edit_roles=['local_admin'] -> activation 200 (not an unconditional deny)",
        "no override -> activation 200"
      ]
    },
    "prompt_acl_view": {
      "case": "view_roles=['moderator'], edit_roles=['moderator']; local_admin of the chat",
      "result": "config has key: false; versions 200 (can_activate false); source 200 body==prompt; activate 403",
      "control": "default matrix: config has key: true (138 items); moderators-only: 137 items, key absent"
    }
  },
  "write_scope_violations": [],
  "deployability": {
    "as_submitted": "NOT_APPROVED (F01/F02 on MAC-S10-13)",
    "split_option": "UI-only release from b3d4b95de (web/app.js + web/index.html + tests/js + tools) is independently sound; Orchestrator may prepare it separately with MAC-S10-13 kept PENDING and the S10-13 claim corrected. This is not an approval of the whole increment.",
    "postdeploy_gate": [
      "Served /web/app.js blob == 140a0dd6f85ecccaa43679397b3160d9ec5b478c (sha256 2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6).",
      "Served /web/index.html equals blob 6eeeca285ee3f023adb0e1f64f8ecaa40e3355fe (sha256 97e3734ecac9eab8073104ff588f6d5a4e53782964a5f3357821446e47d1b0a8) modulo the __APP_VERSION__ substitution; no other diff.",
      "Served app.js contains: 'нет данных Telegram (initData)', 'сервер не принял подпись входа', 'Нет данных Telegram'; no 'JSON.stringify(m)' inside errText.",
      "Served index.html contains the roles aside :style error-state binding.",
      "git diff --name-only ffdc6eadf..<release> -- services web/api is empty (no backend change).",
      "healthz 200, version bump, schema/DDL 0, identity and settings/prompt preservation, disk audit + cleanup (keep=2).",
      "Real browser check on the deployed build: 401 banner (both causes) visible, roles 403/404/503 visible at 390 without clipping, no console/network errors.",
      "Rollback to ffdc6eadf."
    ]
  },
  "limitations": [
    "No live Telegram WebView and no production initData: local stub token only.",
    "No real PostgreSQL failure and no real Telegram 401 validation: statuses stubbed at HTTP; bodies copied from deps.py.",
    "No live group chat.",
    "The probe's PUT param_permissions on the stand returns 503 (storage double has no write); the matrix state was seeded directly and is valid per _normalize_perms/test_access, but production settability was not exercised live.",
    "The full 23k pytest suite was not run (frontend-only product diff; the touched Python shims were run on base and candidate)."
  ]
}
```

## 1. Объём

`git diff --name-only ffdc6eadf..HEAD` — только `web/app.js`, `web/index.html`,
`tests/js/mod_acl_ux_m1c_ui_states_test.js`, `tools/ui_mod_acl_m1c_e2e.py` и evidence.
`git diff --name-only ffdc6eadf..HEAD -- services web/api` **пуст** — серверная часть байт-идентична
выкаченной базе. Продуктовый stat: 91 изменённая строка в `web/app.js`, 10 — в `web/index.html`. Worktree
чистый, tip запушен (`ls-remote` = `a6e55ce70`).

## 2. MAC-S4-171 — 401/403/404/503 в UI

**Прочитано в коде:** `api()` 15330–15344 (тело 401 читается до throw, причина через
`initDataCause`, `ApiError.message` сохраняет серверный `detail`), `lockAuth` 15237–15242
(баннер + снятие индикатора, тот же приём, что в `finally loadConfig` 32331–32339),
`accessErrorTitle/Hint` 34901–34960, баннер `web/index.html:571-576`, `:style` ошибки ролей
`web/index.html:12083-12084`, верхняя 401-карточка 12069–12073.

**Воспроизведено лично:** unit на базе FAILED 4/15 (A2 401/missing ≡ 401/invalid, A5
`unauthorized`, B3/B4 — к строке S4-172), кандидат OK; браузерный harness на базе 11/14, кандидат
14/14. На 390 база не показывает ни один из 403/404/503; кандидат показывает карточку.
Мутации M2 (схлопывание причин 401) убита A2/A3, M3 (снятие `:style`) убита ровно тремя
390-сценариями, M4 (снятие первого баннера) — четырьмя auth-сценариями. Различение не декоративное:
каждый текст проверяется отдельно, положительный контроль (`PLANT` в сыром теле) срабатывает.

**Browser Use (независимая линза, отдельный временный Chrome 157 через CDP, не профиль
пользователя):** 390×844, 1440×900, 1280×800.
* `auth_missing` 390/1440: баннер с «нет данных Telegram (initData)», кнопка «Попробовать снова»
  видна и достижима, `app-ready=true`, `aria-busy=false`, обрезки нет.
* `auth_invalid` 390: другой текст («не принял подпись входа»), визуально отличим.
* `roles_403` 390: `aside` `display:block`, 374×170, карточка «Нет доступа» + подсказка +
  «Повторить» видны, `scrollHeight=844` (без вертикального переполнения); тост «Доступ запрещён:
  permission denied» тоже виден. 1440/1280 — обычный desktop, `aside` 280 px.
* Замечание F05: под карточкой остаётся «Выберите роль слева.» из основной панели — косметика.

**Рекомендация:** `READY_FOR_LIVE` (не VERIFIED): `live_required=true`, ожидаемый артефакт — live;
локальный стенд это не заменяет. Остаток — preprod-экран, агентская проверка, не owner QA.

## 3. MAC-S4-172 — payload ответа в DOM/консоль

**Прочитано:** `errText` 34861–34880 (известные `reason`/`code`/`message` и строковый `detail`
сохраняются; неизвестная форма → «ошибка сервера»), `accessErrorPayload` 34883–34891, все вызовы
`errText` (16314/16416/35309/35424/35453/36429/36889/36895 — карточки и тосты), второй `errText`
компонента истории 48396–48420 (он и раньше не делал `JSON.stringify`), биндинги
`accessAudit.error.message` (12365), `localPermOverridesError.message` (12817),
`preview.error.message` (12633) — все получают строку из `accessErrorPayload`. В `web/app.js`
`console.warn` только про DOMPurify без данных; `JSON.stringify` встречается только в телах
запросов. Заявление «единственный реальный путь payload → DOM» подтверждается.

**Положительный контроль реален:** в base-прогоне тот же тест ловит `M1C-PLANT-SECRET-7f3a91` в
DOM и HTML (B3, и браузерные 1440/390), т.е. отсутствие на кандидате — не «ничего не отрисовано».
Контроль чувствительности (`M1C-BENIGN-MARKER-2c5d` и `code`) виден и на базе, и на кандидате.
Мутация M1 (`JSON.stringify`) убивает ровно B3/B4.

**Поведение `errText` для неизвестных форм:** санитизированный FastAPI-422 (`web/app.py` 172–187
отдаёт список `{loc,msg,type}`) раньше попадал в тост как JSON-дамп, теперь — «ошибка сервера».
Строковые `detail` и объекты `{code,message,reason}` не изменились, поэтому ничего, что требует
строка, не потеряно (F06 — осознанная полировка). Секреты в строковом `detail` остаются серверной
заботой (M1-B), UI их не дублирует.

**Рекомендация:** PENDING — канал DOM/ошибка закрыт и заперт, но acceptance включает чат/Telegram
и telemetry, они не упражнялись.

## 4. MAC-S10-13 — ACL промптов в групповом чате

### 4.1 Что воспроизведено

`probe_prompt_chat_acl.py` (реальные `web/api/routes.py`, `services.roles.access_for`,
`services.access.effective_matrix/can_edit_param`; двойники — только хранилище) — **5/5**:
`local_admin` с дефолтной матрицей 200/200; с `edit_roles: []` — история 200, активация 403;
участник без гранта 403/403; чужой чат 403/403; глобальный админ 200/200.
Независимо: `edit_roles: ["local_admin"]` даёт активацию 200, `[]` — 403, т.е. 403 в строке 2
действительно создан матрицей, а не безусловным отказом. **Право записи работает.**

### 4.2 Независимый контрпример (F02)

`_prompt_require_view` (`web/api/routes.py` 6161–6187) для `chat_id != None` проверяет
`can_access_chat` и `ctx.role_chat in (local_admin, moderator)`; `effective_matrix`/`can_view_param`
там не вызываются. `_prompt_require_edit` (6190–6217) матрицу вызывает — поэтому активация режется,
а чтение нет. При этом `GET /api/config` (routes 706–721) тот же ключ по `can_view_param` **скрывает**.
Один и тот же пользователь и ключ: в конфиге ключа нет, а текст промпта доступен.

Воспроизведение (из worktree кандидата, `.venv/Scripts/python.exe`, стенд пробы; результат
проверен ревьюером):

```python
import importlib.util
p = "plans/features/mod-acl-ux-01/evidence/m1/m1c/probe_prompt_chat_acl.py"
s = importlib.util.spec_from_file_location("probe_m1c", p)
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
c = m._client({(m.CHAT_A, m.LOCAL_ADMIN_ID): "local_admin"},
              {m.PG_KEY: {"view_roles": ["moderator"], "edit_roles": ["moderator"]}})
h = m._hdr(m.LOCAL_ADMIN_ID, m.CHAT_A)
rev = m._revision_id(c, m.FACTORY, m.CHAT_A)
print("config_has_key:", m.PG_KEY in [i["key"] for i in c.get("/api/config", headers=h).json()["items"]])
src = c.get(f"/api/prompts/revisions/{rev}/source", headers=h)
print("source:", src.status_code, src.json().get("body") == m.FACTORY)
ver = c.get(f"/api/prompts/{m.PG_KEY}/versions", headers=h)
print("versions:", ver.status_code, ver.json().get("can_activate"))
print("activate:", c.post(f"/api/prompts/{m.PG_KEY}/activate",
                          json={"revision_id": rev}, headers=h).status_code)
```

Фактический вывод:

```text
config_has_key: False
source: 200 True
versions: 200 False
activate: 403
```

`view_roles: []` + `edit_roles: []` даёт то же: `source 200`, тело равно промпту; `versions 200`,
`can_activate=false`; `activate 403`. Контроль: с дефолтной матрицей тот же local_admin видит этот ключ в
`/api/config` (138 items, ключ есть), с moderators-only — 137 и ключа нет; значит скрытие вызвано именно
override, а не hidden-флагом или секретностью. Оба состояния матрицы валидны (`_normalize_perms`,
`services/access.py` 427–464; `tests/test_access.py` фиксирует оба пустых списка). `PUT
param_permissions` на стенде упирается в 503 двойника хранилища, поэтому состояние матрицы
засеяно напрямую; продуктовый путь записи матрицы не упражнялся.

Это не регрессия кандидата (серверный код байт-идентичен базе), но это прямое расхождение с
acceptance строки и внутренней согласованностью с `/api/config`. Пока поведение или текст
контракта не приведены в соответствие, `MAC-S10-13` привязывать нельзя. Если команда считает
историю промптов «management surface» вне `view_roles`, это надо явно записать в строке и в
аудите, а не оставлять как «ACL применяется».

### 4.3 Постоянный замок (F01)

Проба — воспроизводимый evidence, но не замок: она лежит в `plans/features/**/evidence`, не
исполняется ни `pytest`, ни `tests/js/**`. Аргумент «файл Python-теста вне назначенной области
записи» не работает для тест-файла: `tests/` — не расширение продуктового scope. Acceptance
строки требует, чтобы поведение было заперто; кроме того, перенос пробы «как есть» запер бы
только edit-часть и пропустил F02. Нужен постоянный тест с view-кейсом; пока его нет, строка
остаётся PENDING. Если назначенная область записи действительно исключала `tests/`, Orchestrator
должен расширить её, а не принимать пробу как эквивалент.

## 5. Числа (лично)

| Прогон | База `ffdc6eadf` | Кандидат |
|---|---|---|
| Unit UI-состояний, 15 проверок | FAILED (4): A2, A5, B3, B4 | **OK** |
| Браузер, 7 сценариев × 1440/390 = 14 | FAILED (11) | **OK 14/14** |
| `tests/js/**`, 140 файлов | 132 PASS / 8 FAIL | 133 PASS / 7 FAIL, diff ровно 1 строка |
| Python затронутые швы (8 файлов) | 5 failed / 158 passed | те же 5 / 158 |
| Проба prompt ACL | — | 5/5 |

Base-RED браузера: `auth_missing`/`auth_invalid` (1440+390 — пустая оболочка), `audit_secret_detail`
(1440+390 — литерал в DOM и HTML), `access_403/404/503` (390 — подпись скрыта). `audit_known_fields`
проходит и на базе — контроль чувствительности реален. Мутации: M1→B3/B4, M2→A2/A3, M3→ровно 3
сценария 390, M4→4 auth-сценария; всё восстановлено, мутации жили только в копиях во временном
каталоге.

## 6. Base-identical и честные границы

Наборы падений Python и JS на базе и кандидате совпадают по именам; полный `tests/js` отличается
одной строкой (новый тест). Не проверено: живой Telegram WebView и продовый initData, реальный
отказ PostgreSQL и реальная Telegram-валидация 401, живой групповой чат, полный 23k pytest,
запись `param_permissions` через API на стенде (двойник хранилища даёт 503), реальное устройство.

## 7. Деплой (условно)

Как есть — не к выпуску: F01/F02 относятся к `MAC-S10-13`. Если Orchestrator выделит UI-коммит
`b3d4b95de` в отдельный малый релиз, UI-часть независимо состоятельна; постдеплой-гейт:

* served `app.js` = блоб `140a0dd6f` (sha256 `2ee040c4…`), served `index.html` = блоб `6eeeca285`
  (sha256 `97e3734e…`) с заменой `__APP_VERSION__` на версию релиза и **без других отличий**;
* в served `app.js` есть три новых 401-текста, в `errText` нет `JSON.stringify(m)`; в served
  `index.html` есть `:style="rolesError ? { display: 'block' } : null"`;
* `git diff --name-only ffdc6eadf..<release> -- services web/api` пуст — бэкенд не менялся;
* healthz 200, version, schema/DDL 0, identity и сохранность настроек/промптов, `disk audit` +
  `disk cleanup --apply` (keep=2) по правилу проекта;
* реальный браузер: баннеры 401 (обе причины) и карточки 403/404/503 на 390 без обрезки, консоль
  без ошибок; откат — `ffdc6eadf`.

## 8. Гигиена

Временные серверы стенда (8861–8863), отдельный Chrome с CDP и каталог
`%TEMP%\opencode\m1c-review` (оверлеи базы/кандидата, мутанты, скриншоты Browser Use) удалены
после проверки; профиль пользователя и рабочие worktree не затрагивались. В репозитории изменён
только этот файл (untracked, не закоммичен). Worktree кандидата и базы остались чистыми.
