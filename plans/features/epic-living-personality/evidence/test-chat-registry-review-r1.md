# POST-DEPLOY-TEST-CHAT-01 — реестр тестового чата: независимое ревью r1

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION**

- Кандидат: `f3a916b56f25abe695b0b88e47065d9d206f49eb` (parent `e07b5955a`, production 2.58.278, ветка `release/2.58.278`).
- Дельта: 3 файла, +93/−0 — `config/test_environment.py` (25), `tests/test_test_environment_registry.py` (58), `AGENTS.md` (+10).
- Ревью независимое, read-only: deploy/SSH/push не выполнялись; продуктовые/тестовые файлы не редактировались, временные пробы удалены.
- Worktree кандидата: `...\worktrees\c742e4de9e92c489\post-deploy-test-chat-01-f1ea5cac13cf-e7691e51`.

## 1. Реестр `config/test_environment.py`

Проверено по факту, не по описанию Builder:

- `TEST_CHAT_ID: int = -1005778012842`, `TEST_CHAT_TYPE = "supergroup"`, `TEST_CHAT_TITLE = "Тестовая"`, `TEST_CHAT_VERIFIED_AT = "2026-12-01"`, `TEST_CHAT_RAW_PEER_ID: int = 5778012842`, путь evidence `plans/features/epic-living-personality/evidence/test-chat-identity-2026-12-01.md`.
- Сверка с evidence-коммитом `ff4585fad`: canonical `chat.id = -1005778012842`, `type = supergroup`, `title = «Тестовая»`, `migrate_to_chat_id` отсутствует, raw `5778012842` и `-5778012842` дают `chat not found` (5471 байт evidence прочитаны; все поля совпадают, дата проверки 2026-12-01).
- Модуль — только данные: нет импортов, нет feature-флагов, нет обхода ACL/оплаты, нет изменения runtime. `config/__init__.py` пустой, поэтому импорт не тянет `config.settings`. `git grep test_environment -- '*.py'` — импортируется только тестом; production-код реестр не использует.
- Значения настроек не менялись (`config/settings.py` в дельте отсутствует, `APP_VERSION` остаётся 2.58.278).

## 2. `tests/test_test_environment_registry.py`

- `pytest tests/test_test_environment_registry.py` → **3 passed in 8.10s** (venv проекта).
- Ассерты содержательные: `type(...) is int` + диапазон signed 64-bit; жёсткая сверка id/type/title/date/raw peer/evidence path; `str(id).startswith("-100")`; отдельная проверка, что raw peer не равен chat id. Подмена канонического id или типа даёт RED.
- RED guard-теста воспроизведён вручную: временный `services/zz_review_probe_hardcode.py` с `TEST_CHAT_ID = -1005778012842` → тест упал с сообщением `offending files: services/zz_review_probe_hardcode.py (contains -1005778012842)`; проба удалена, `git status` чист.
- Честность scope: guard сканирует только `services/`, `handlers/`, `web/`. Проба с тем же id в корневом production-входе `bot.py` → guard **прошёл** (ложноотрицательный результат). См. R1-F2.
- `config/settings.py` не сканируется — приемлемо: фактическая проверка `git grep 5778012842` показывает, что id сейчас нигде в production-коде не нужен (только AGENTS.md, evidence, `plans/progress_scope.json`).

## 3. AGENTS.md

- В дереве кандидата ровно одна секция `## Тестовый Telegram-чат «Тестовая»` (в базе `e07b5955a` — ноль), вставка только в конец файла, ничего не удалено.
- Текст правил 1–5 байт-идентичен варианту в рабочем дереве master; отличается только вводный абзац — кандидат фиксирует подтверждённые id/тип/дату и evidence-ссылку вместо старого «ожидаемого» значения. Существо сохранено: raw peer ID, запрет угадывать тип по названию, один штатный реестр, signed 64-bit int, обновление только по подтверждённой миграции, отсутствие обхода оплаты/прав/emergency stop, изоляция тестовых артефактов, агенты (не владелец) владеют E2E-приёмкой. Секции-дубля внутри дерева кандидата нет.
- **Интеграционный конфликт (R1-F1):** в canonical checkout в рабочем дереве уже лежит некоммитированная секция со старым «ожидаемым» текстом. Симуляция `git merge-file` (base `e07b5955a:AGENTS.md`, ours = рабочий `AGENTS.md`, theirs = `f3a916b56:AGENTS.md`) → exit 1, конфликт в конце файла; наивная union-склейка даёт **две** секции с разными формулировками. Кроме того, AGENTS.md кандидата базируется на более старом blob (`08a8c9822`), где нет секции MEDIA и правок SSH-правил master (`5e34a6a63`), поэтому брать файл целиком нельзя — это откатит master-текст.

## 4. Объём и чистота

- `git diff --name-status e07b5955a f3a916b56` — только 3 файла: `M AGENTS.md`, `A config/test_environment.py`, `A tests/test_test_environment_registry.py`. Иных продуктовых/тестовых изменений, удалений и правок настроек нет.
- `git diff --check` → 0; `python -m compileall` по обоим новым файлам → 0; незакоммиченных изменений в worktree после проб нет.

## 5. Отсутствующий evidence-файл

- `plans/features/epic-living-personality/evidence/test-chat-identity-2026-12-01.md` в дереве кандидата отсутствует — корректно: он живёт в planning-коммите `ff4585fad`. Тест сверяет только строку пути и файл не открывает; без файла 3 теста зелёные, ничего не ломается.
- Следствие для поставки: если сборка 2.58.279 не включит `ff4585fad` (или сам evidence-файл), ссылка в AGENTS.md/реестре останется висячей в продуктовом дереве. Это косметика уровня документации, не runtime-дефект (R1-F3).

## Findings

| ID | Severity | Expected | Actual | Impact |
|---|---|---|---|---|
| R1-F1 | integration (non-blocking) | Чистое применение секции AGENTS.md | Конфликт с некоммитированным master-вариантом; union даёт 2 секции; файл целиком откатывает MEDIA/SSH-правки | Требуется ручная склейка при сборке; без неё — противоречивые правила в AGENTS.md |
| R1-F2 | test-scope (non-blocking) | Guard ловит дубль id во всём production-коде | id в `bot.py`/`manage.py`/`SmartModule`/`filters`/`tools` не детектируется (проверено на `bot.py`: тест прошёл) | Нет runtime-влияния; будущий дубль в корневом входе останется незамеченным. Рекомендация: расширить scope либо уточнить docstring |
| R1-F3 | docs (non-blocking) | Ссылка на evidence разрешается в поставке | Файл есть только в planning-коммите | Висячая ссылка в продуктовом дереве, если не включить файл в сборку |

## Интеграция в 2.58.279 — точная инструкция

1. Продуктовые файлы брать из кандидата: `git checkout f3a916b56 -- config/test_environment.py tests/test_test_environment_registry.py`.
2. AGENTS.md **не** применять хунком/файлом целиком (R1-F1). В рабочем дереве master оставить существующие секции MEDIA/SSH/English; в единственной секции `## Тестовый Telegram-чат «Тестовая»` заменить вводный абзац на кандидатский (подтверждённые id/тип/дата + evidence), правила 1–5 не дублировать. После склейки: ровно один заголовок `## Тестовый Telegram-чат`, один raw peer ID, ссылка на evidence.
3. Если planning-коммит `ff4585fad` не попадает в сборку — включить evidence-файл отдельно либо сознательно принять R1-F3.

## Требования при сборке релиза

- Повторно прогнать `pytest tests/test_test_environment_registry.py` на собранном дереве (3 passed) — особенно после добавления кода §§11–12, чтобы guard проверил новые `services/`/`handlers/`/`web/` файлы на дубль id.
- Проверить, что в собранном AGENTS.md ровно одна секция «Тестовая» и сохранены секции MEDIA/SSH master.
- Повторить `git diff --check` и убедиться, что `config/settings.py` не изменён реестром.

## Воспроизведение (фактические команды)

```
python -m pytest tests/test_test_environment_registry.py -q          # 3 passed
# RED: services/zz_review_probe_hardcode.py -> FAILED, offender назван; проба удалена
# scope: id в bot.py -> guard PASSED (R1-F2); bot.py восстановлен побайтно (SHA-256 совпал)
git diff --check e07b5955a f3a916b56                                 # 0
python -m compileall -q config/test_environment.py tests/test_test_environment_registry.py  # 0
```