# Delta-ревью 2.58.251 — MOD-ACL-UX-01 M1-B (MAC-S4-174)

- **Рецензент:** independent Reviewer (delta-scope, pre-deploy).
- **Дата:** 26.11.2026.
- **Предмет:** релиз-ветка `release/mod-acl-m1b-2.58.251`, tip
  `ffdc6eadf38b479509b68ba653b6b0b50200774b`.
- **База:** выкаченный `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba` (2.58.250).
- **Что НЕ делалось:** деплой, merge в master, push, restart, SSH на production,
  правки продуктового кода/тестов/плана. Релизное дерево читалось только через
  `git show`/`rev-parse`; тесты запускались в уже существующих worktree.

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "candidate_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "candidate_tree": "587c797e7a289e8228ea126511f47566f913091e",
  "deployed_sha": null,
  "not_deployed_by_reviewer": true,
  "base_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
  "base_version": "2.58.250",
  "release_version": "2.58.251",
  "release_branch": "release/mod-acl-m1b-2.58.251",
  "commits": {
    "count": 4,
    "merges": 0,
    "linear": true,
    "merge_base": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
    "list": [
      "7e0aa831c82f3e1672a1cf4ca38dad61dd3515aa",
      "0d4c99079b0578ab5fce1f739314e0f258468329",
      "1647fe13234f161cfa9e7ea0ce78de3c993e841b",
      "ffdc6eadf38b479509b68ba653b6b0b50200774b"
    ]
  },
  "slice_identity": {
    "slice_tip": "b070382b15844d3d5b2692a83a8cf078860a70f5",
    "slice_tree": "61f6ef2838a591fac6bf705f6766b3351af32de1",
    "pre_bump_head": "0d4c99079b0578ab5fce1f739314e0f258468329",
    "pre_bump_tree": "61f6ef2838a591fac6bf705f6766b3351af32de1",
    "tree_equality": true,
    "slice_files": 13,
    "slice_files_byte_identical": 13,
    "lost_hunks": 0,
    "unexpected_product_code": 0
  },
  "product_delta": {
    "product_files": ["services/chat_access.py"],
    "product_numstat": {"added": 47, "removed": 6},
    "tests_changed": ["tests/test_chat_access.py", "tests/test_mod_acl_ux_01_m1_predicate.py"],
    "web_untouched": true,
    "deps_py_blob": {"tip": "509b387d4", "base": "509b387d4", "identical": true},
    "roles_py_blob": {"tip": "050728939", "base": "050728939", "identical": true},
    "routes_py_blob": {"tip": "91b972111", "base": "91b972111", "identical": true},
    "judgement": "PASS",
    "escalation_beyond_admin_ui": false
  },
  "escalation_probe": {
    "method": "real ConfigCache (__new__ + reload-shaped snapshot: _admins/_roles/_permissions) feeding both predicates on the tip; 20 role-shape rows + owner + 3 fail-closed variants",
    "rows": 20,
    "parity_failures": 0,
    "chat_grants_deps_denies": 0,
    "deps_grants_chat_denies": 0,
    "owner_clause": "pre-existing in base (ADMIN_USER_ID try-block unchanged), documented R6 fallback",
    "fail_closed": "cache=None, get_role() raising, roles() raising -> not global admin / privilege user"
  },
  "bump": {
    "files": 32,
    "insertions": 35,
    "deletions": 35,
    "reversal_byte_identical": 32,
    "reversal_mismatch": 0,
    "non_version_line_changes": 0,
    "bom_preserved": true,
    "crlf": 3665,
    "bare_lf": 0,
    "bare_cr": 0,
    "release_note_carries_250_prior": true,
    "stale_pins_outside_plans": 0
  },
  "derived_artifacts": {
    "param_catalog_py": "2ffce87a15d9 (base == tip)",
    "registry_tsv": "4c1d1ec6f5ff (base == tip)",
    "registry_check": "CHECK OK: 659 == REGISTRY, map complete, R17 clean, TSV/map idempotent",
    "counters": {"REGISTRY": 659, "GROUPS": 121, "TAB_RULES": 23, "Settings_fields": 477},
    "hand_edit": false
  },
  "manifest": {
    "tool": "tools/release_manifest.py --dry-run",
    "version": "2.58.251",
    "sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
    "dirty_tracked": false,
    "previous_sha": null,
    "previous_sha_note": "clean worktree has no .deploy/release.json; on production previous_* will be read from the 2.58.250 manifest (a64ecb89b / 2.58.250)",
    "ddl": 0,
    "migrations": 0,
    "new_flags": 0,
    "rollback": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba (code-only)"
  },
  "tests": {
    "m1b_focused_on_tip": {"passed": 40, "failed": 0},
    "scoped_62_files_on_tip": {"passed": 2304, "failed": 13},
    "scoped_failed_set_matches_evidence": true,
    "version_pin_polygon_on_tip": {"passed": 23, "failed": 0},
    "node_check": {"checked": 5, "rc_zero": 5},
    "registry_check": "ok",
    "not_re_run_in_full": ["855 version-pin set", "361 ACL/RBAC/secret set"]
  },
  "base_red": {
    "base_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
    "base_checkout": "WorkspaceData/worktrees/c742e4de9e92c489/unified-reply-41500c30aca7-4b645e38 (clean, APP_VERSION 2.58.250)",
    "same_13_nodeids": 13,
    "same_13_nodeids_failed": 13,
    "set_diff": [],
    "reproduced_from_evidence": true
  },
  "blocking_findings": [],
  "nonblocking_findings": ["M1B-R1-N01", "M1B-R1-N02", "M1B-R1-N03"],
  "required_postdeploy": [
    "health 200 + версия 2.58.251 в /api/status (и /healthz)",
    "release identity: .deploy/release.json deployed_sha=ffdc6eadf…, version 2.58.251, previous_sha=a64ecb89b…",
    "served services/chat_access.py содержит is_global_admin и делегирует services.roles.is_effective_global_admin_role",
    "blob web/api/deps.py на хосте == 509b387d4 (база), services/roles.py == 050728939",
    "OpenAPI paths и число маршрутов не изменились; новых endpoints нет",
    "схема v48, DDL 0, миграции 0, новых флагов 0",
    "NRestarts=0 после restart; bot state=running",
    "каталог 659/121/23, Settings 477, prompt canon/embedding не тронуты",
    "backup keep=2 (deploy-пул), диск проверен; disk audit/cleanup --apply",
    "rollback-план: a64ecb89b (code-only), release_manifest --effect rollback"
  ],
  "visual_gate": "NOT_APPLICABLE (нет изменений web/, UI, текстов сообщений или рендеринга)",
  "reviewer_session": "ses_dead5b685ffev3YsLzRZHuOxJl"
}
```

## 1. Линейность и идентичность среза

- `git rev-list --count a64ecb89b..ffdc6eadf` = **4**, `--merges` = **0**,
  `merge-base` = `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba`. Каждый коммит
  имеет ровно одного родителя; цепочка 4→3→2→1 линейна. Совпадает с
  четырьмя SHA из постановки.
- `0d4c99079^{tree}` = `b070382b1^{tree}` = `61f6ef2838a591fac6bf705f6766b3351af32de1`:
  pre-bump дерево **побайтно равно** дереву среза. Доказательство сильнее
  «13 файлов совпали»: совпало всё дерево.
- Дополнительно я проверил **все 13** файлов среза по blob-хэшам
  `0d4c99079` ↔ `b070382b1`: 13/13 SAME (`services/chat_access.py`
  `e435fd829d42`, `tests/test_chat_access.py` `39604501e4cf`,
  `tests/test_mod_acl_ux_01_m1_predicate.py` `25cc3e7dc071`, evidence
  `README` `dae364803d83`, `base-same-13` `87ab8a7a349c`, `scoped-files`
  `a805577aff98`, `green-increment` `07bf6449229a`, `red-base-sha`
  `bff8ed09877f`, `scoped-regression` `83ff6b70a5fd`, `red-base-pytest`
  `5ae4c583e6ee`, `full-suite-attempt1` `e4e4ca8c4ccb`,
  `full-suite-attempt2` `bc74a2829aeb`, `scoped-failed` `b8ae0d2c4d6d`).
- Полный diff `b070382b1..ffdc6eadf` — 33 файла: только version-пины
  (31 файл), `config/settings.py` (1 строка) и `assembly.md`. Продуктового
  кода между срезом и представителем релиза **нет**.

## 2. Продуктовая дельта

Один продуктовый файл `services/chat_access.py` (+47/−6). Суть:

- `role_of` разделён на `_role_from(cache, id)` + тонкий `role_of` — снимок
  кэша берётся один раз, поведение `role_of` не изменилось.
- новый `is_global_admin(id)`: `role = cache.get_role(id)`; `None` → False;
  `cache.roles().get(role)`; затем единственный предикат
  `services.roles.is_effective_global_admin_role(role, role_data)` — та же
  функция, которой `web/api/deps.user_is_global_admin` описывает канон.
- `is_admin` = `ADMIN_USER_ID`-фолбэк **или** `is_global_admin`. Строка
  `_ROLE_ADMIN = "admin"` и сравнение `role_of(id) == "admin"` удалены.

### 2.1 Обычный пользователь не меняется

Для роли `user`, custom-роли с конкретными правами, moderator-пресета,
отсутствующей строки роли и отсутствия назначения оба предиката дают
`False`, `privilege` = `user`/`moderator`. Проверено матрицей (таблица в §4)
и неизменёнными базовыми тестами `test_chat_access.py` (существующие
ассерты не тронуты: в diff нет ни одного удалённого `assert`, удалены только
docstring мока и тело `__init__`/`_set`).

### 2.2 Нет эскалации сверх админки

`is_global_admin` — ровно канон `deps.user_is_global_admin`:
`role_type == global_admin` **или** legacy-имя `admin` **или**
`permissions.wildcard`. Ранний `role == "admin"` → True совпадает с
`cache.get_role(tid) == "admin"` в `deps`. Единственное отличие бот-стороны —
`settings.ADMIN_USER_ID`, и оно **предсуществующее**:

```
43: def is_admin(telegram_id):            (a64ecb89b)
45:     try:
46:         if int(telegram_id) == int(settings.ADMIN_USER_ID):
47:             return True
50:     return role_of(telegram_id) == _ROLE_ADMIN
```

Эти строки в diff идут как контекст (без `+`/`-`) — значит на базе владелец
тоже был админом при пустом кэше. Дельта добавляет `True` только тем, кому
`deps` уже даёт глобальную админку: **новой поверхности привилегий нет**.

### 2.3 Fail-closed

- нет кэша → `is_global_admin` False, `is_admin` = только `ADMIN_USER_ID`;
- `get_role` бросает → роль `None` → False, `privilege` = `user`;
- `roles()` бросает → `except` → False (лог WARNING, без падения).

## 3. Стороны не разойдутся

`git diff --stat a64ecb89b ffdc6eadf -- web/` **пуст**, `services/roles.py` и
`services/hot_config.py` — те же blob'ы, что на базе. HTTP-сторона
(`deps.user_is_global_admin`, `user_has_permission`, `_role_type_of_user`)
байт-идентична выкаченной; бот-сторона теперь вызывает ту же
`is_effective_global_admin_role`, а не свою копию правила. Остальные
потребители `chat_access` (`services/direct_chat_service.py:16925,16955` —
`memory`-команды; `services/mca_style_scope.py:429` —
`_has_chat_admin_rights`) не менялись, но получают исправленное решение.

Проверка остаточных legacy-решений: в `services/` и `handlers/` сравнений
`role == "admin"` для привилегий больше нет, кроме `services/roles.py`
(сам канон), `services/chat_access.py` (`moderator`) и
`services/access_preview.py:106`. Последний разобран отдельно в §7 (N04) —
расхождения поведения не даёт. Другие места читают `settings.ADMIN_USER_ID`
как осознанные owner-only правила (`/edit_info`, `/persona list`, summary
admin-only) — это не «расходящийся ACL», а явные ограничения владельца,
существовавшие до релиза.

## 4. Собственный probe эскалации

Собран реальный `ConfigCache` (`__new__`) со снимком формы `reload()`
(`_admins`, `_roles`, `_permissions = {name: Permissions.from_dict(role["permissions"])}`),
прогнаны **обе** функции на одном кэше: `chat_access.is_global_admin`/
`is_admin`/`privilege` и `deps.user_is_global_admin`/`user_has_permission`.

| форма роли | chat admin | deps global | вывод |
|---|---|---|---|
| legacy `admin`, role_type NULL | True | True | паритет |
| `owner_global` с role_type=global_admin | True | True | **исправленный дефект** |
| custom wildcard | True | True | паритет |
| custom `sections=["access"]` | False | False | паритет (`privilege`=user) |
| local_admin / moderator пресеты | False | False | паритет |
| имя `admin`, строки роли нет | True | True | паритет |
| имя `admin`, role_type=`user` | True | True | паритет (deps тоже True) |
| `sections=["*"]` без wildcard | False | False | паритет |
| keys-only / params-only / actions-only | False | False | паритет |
| `permissions: null` | False | False | паритет |
| role_type=global_admin, wildcard=False | True | True | паритет |
| нет назначения / нет роли `user` | False | False | паритет |
| role_type=`""` | False | False | паритет |
| wildcard как строка `"true"` | True | True | паритет |
| role_type=moderator + wildcard | True | True | паритет (оба) |

Итог: 20/20 паритет, **0** случаев «бот даёт админа, админка нет», **0**
обратных. Владелец (`5885953495`) при пустом кэше: бот admin, deps — нет;
это R6-фолбэк базы, а не дельта. Fail-closed варианты: `cache=None` →
`9001` не админ; `get_role` бросает → `user`; `roles()` бросает на
legacy-`admin` → не админ (N01).

## 5. Version wave

- 32 файла, 35+/35−, ни одной строки, кроме пинов: побайтная обратная замена
  `2.58.251 → 2.58.250` воспроизводит blob базы **31/31**; для
  `config/settings.py` (release-note в той же строке) проверено отдельно —
  единственная изменённая строка, а запись базы сохранена как
  `Prior (26.11.2026): 2.58.250 - UR-G/UR-B ...` в префиксе tip-строки.
- `settings.py`: BOM `EF BB BF` сохранён, 3665 CRLF / 0 bare LF / 0 bare CR —
  как на базе.
- Устаревших пинов вне `plans/` нет: `git grep 2.58.250 ffdc6eadf` даёт только
  историческую запись в `settings.py`, docstring теста о базовой сборке и
  evidence/планы.
- `tests/test_webapp_round1026_polygon.py` на tip: **23 passed** (включая
  `APP_VERSION == "2.58.251"`, `Settings` 477, README-пин, zero-DDL).

## 6. Derived-артефакты

`services/param_catalog.py` и `plans/docs/param-registry-round1025.tsv` — те
же blob'ы, что на базе. `tools/gen_param_registry_round1025.py --check` →
`CHECK OK: реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map
идемпотентны`, rc 0; после прогона worktree остался чистым. `meta.md`
изменён ровно на строку `APP_VERSION`. Hand-edit не обнаружен.

## 7. Тесты, base-red и находки

- `tests/test_chat_access.py` + `test_mod_acl_ux_01_m1_predicate.py` на
  представителе: **40 passed**.
- 62-файловый scoped-набор из `scoped-files.txt` на точном tip:
  **2304 passed / 13 failed**; множество `FAILED` **побайтно совпадает** с
  `scoped-failed.txt` (`Compare-Object` → 0 различий).
- Те же 13 node id прогнаны на базе `a64ecb89b` (чистый worktree
  `unified-reply-41500c30aca7-4b645e38`, `APP_VERSION 2.58.250`):
  **13 failed, тот же набор**. То есть блокирующих регрессий нет, а
  «красное» — предсуществующее.
- `node --check` на 4 изменённых JS-тестах и `web/app.js`: 5/5 rc 0.
- Полные наборы «855 version pins» и «361 ACL/RBAC/secret» я **не**
  перезапускал (см. §8); корректность пинов доказана статически (§5) и
  polygon-тестом.

### Находки

**Блокирующих нет.** Три неблокирующие записи (BACKLOG_ONLY):

- **M1B-R1-N01** (низкая, fail-closed). Если `cache.roles()` бросает
  исключение, пользователь с legacy-ролью `admin` теперь получает
  `privilege = "user"` (на базе `is_admin` не звал `roles()` и возвращал
  `True`). Реальный `ConfigCache.roles()` лишь копирует словарь и упасть не
  может, поэтому попадание исключено; поведение соответствует объявленному
  контракту «сбой чтения ролей → не админ». Воспроизведение:
  `_RolesBoom` в probe. Не блокирует.
- **M1B-R1-N02** (низкая, производительность). `is_global_admin` вызывает
  `cache.roles()`, который копирует весь словарь ролей, а `privilege`/`is_moderator`
  зовут `is_admin` повторно — 2 копии на сообщение вместо 0. Микросекунды
  на горячем пути; записать в backlog как возможную оптимизацию (кэш
  per-call снимка), не как дефект.
- **M1B-R1-N03** (косметика evidence). `git diff --check` показывает
  trailing whitespace в трёх evidence-логах среза и `new blank line at EOF`
  в `m1b/README.md`. Файлы побайтно равны `b070382b1` (доказано в §1),
  поэтому это не потерянный хунк, а унаследованный артефакт прогона pytest;
  уже заявлено в assembly как BACKLOG.

Отдельно проверено и **не является находкой** (N04): `services/access_preview.py:106`
(`return role == "admin"`) выглядит как legacy-проверка, но `ctx.is_global_admin`
приходит из `roles.access_for` (`services/roles.py:265` —
`role_type == global_admin or wildcard`), то есть канон уже полный, а
`role == "admin"` — избыточная ветка без изменения поведения.

## 8. Ограничения этого ревью

- Деплоя не было: effective-state, served-блобы на хосте, health/version/
  identity/schema, NRestarts и свободное место — обязательные postdeploy-проверки
  DevOps (§ `required_postdeploy`), а не доказательства, полученные здесь.
- Полные прогоны 855/5 и 361/1 не повторялись; вместо них — точный
  scoped-набор 62 файла на кандидате, тот же набор красных на базе, обратная
  замена пинов 32/32 и polygon-тест.
- Визуальный гейт `NOT_APPLICABLE`: изменений `web/`, разметки, стилей и
  текстов сообщений нет — правка меняет только решение о привилегии, а не
  отрисовку. Живая проверка «глобальный админ с ролью не под именем `admin`
  реально получает права в Mini App/чате» требует реальной identity и остаётся
  необязательным наблюдением агентов после выката, не критерием приёмки.
- Временные probe-скрипты созданы в `%TEMP%\opencode`, удалены сразу после
  прогона; релизный worktree после проверок остался чистым
  (`git status --porcelain` пуст).