# UR-28.4 review r2 — corrective B-1/N-1 (DM has no periodic next run)

- Verdict: **APPROVED_FOR_RELEASE_PREPARATION** (B-1 and N-1 closed; N-2 closed)
- Candidate worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\unified-reply-ur-28-4-8f90ccbbf7c0-5f1f9542`
- Branch `feat/ur-28-4-2026-11-25`, HEAD `c5884b544`, code candidate `70ea7d8e7` (evidence commit `c5884b544`)
- Previous candidate `b423fbccf` (reviewed in r1), base/rollback `5621bda8d` (2.58.244)
- Reviewer session `ses_deecbdf17ffenZLZ7AHMZmLis0` (read-only; no product/test/ledger edits kept)
- Row `UR-28.4` in `plans/features/unified-reply/requirements-map.json` (still `PENDING`), slice `UR-C-SCHED`
- Previous review: `ur-28-4-review-r1.md` (sha256 `eb81295e…fc263d`, verdict NEEDS_FIXES, B-1 blocking)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "c5884b544dd73f95c00330ab6962b682b8bdd5d2",
  "code_candidate": "70ea7d8e7",
  "previous_candidate": "b423fbccf",
  "base": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
  "row": "UR-28.4",
  "row_verdict": "VERIFIED_ELIGIBLE",
  "findings_closed": ["B-1", "N-1", "N-2"],
  "findings_open": [],
  "backlog_findings": ["BL-1", "BL-2", "BL-3"],
  "tests": {
    "tests/test_ur_per_chat_schedule.py": "7 passed",
    "per_chat+c_sched+c_clock+summary_scheduler": "73 passed",
    "per_chat+c_sched+c_clock+summary_scheduler+ur_ui_effective_config": "98 passed",
    "tests/test_ur_c_sched.py+test_ur_c_clock.py+test_summary_scheduler.py+test_ur_ui_effective_config.py": "91 passed",
    "tests/test_summary_generator.py": "63 passed, 2 failed (identical on base: 63 passed, 2 failed)",
    "node --check web/app.js": "exit 0"
  },
  "base_red": {
    "where": "detached worktree at b423fbccf + new test file copied unchanged",
    "result": "1 failed, 6 passed",
    "failed": ["test_time_payload_dm_has_no_periodic_next_run"],
    "assertion": "AssertionError: assert '2026-07-15T15:00:00+00:00' is None",
    "note": "test_time_payload_enabled_follows_per_chat_resolver passed on b423fbccf (coverage gap N-1, not a defect)"
  },
  "mutations": {
    "attempted": 4,
    "killed": 4,
    "survived": 0,
    "details": [
      {"id": "M1", "change": "routes.py: schedule[\"enabled\"] = True (ignore per-chat resolver)", "result": "killed", "evidence": "1 failed: test_time_payload_enabled_follows_per_chat_resolver"},
      {"id": "M2", "change": "routes.py: drop the DM early return (fall through to slot math)", "result": "killed", "evidence": "1 failed: test_time_payload_dm_has_no_periodic_next_run"},
      {"id": "M3", "change": "routes.py: DM branch unreachable (if False)", "result": "killed", "evidence": "1 failed: test_time_payload_dm_has_no_periodic_next_run"},
      {"id": "M4", "change": "app.js: dm_no_periodic client branch disabled", "result": "killed", "evidence": "Playwright probe failed on 1440x900 and 390x844: state None != dm_no_periodic, local element True != False, badge wrong"}
    ],
    "restored": true,
    "restore_proof": "git status --porcelain empty and HEAD c5884b544 after every mutation"
  },
  "probes": [
    "real _build_time_state: DM (Europe/Moscow) -> next_run_* null, enabled null, enabled_source dm_no_periodic",
    "real _build_time_state: DM (Asia/Almaty) with explicit flags.summary_enabled=true -> still dm_no_periodic (no invented run)",
    "real _build_time_state: DM as string chat_id '12345' -> dm_no_periodic (int coercion)",
    "real _build_time_state: group chat Asia/Almaty -> 2026-11-25T13:00:00+00:00 / 25.11.2026 18:00",
    "real _build_time_state: group chat with flags.summary_enabled=false -> enabled false, source chat, UI off text without a date",
    "real _build_time_state: global scope (chat_id null) -> summary_schedule null",
    "Playwright real index.html+app.js at 1440x900 and 390x844: dm / group / group_off, 0 failures",
    "Browser Use real Chrome: dm and group at 1418x802 and emulated 390x844, plus DM->group->DM scope switch and global no_chat"
  ],
  "ui_checked_viewports": ["1440x900 (Playwright)", "390x844 (Playwright)", "1418x802 (Browser Use)", "390x844 emulated (Browser Use)"],
  "new_endpoints": [],
  "new_stores": [],
  "new_flags": [],
  "new_settings": [],
  "ddl_new_objects": [],
  "write_scope_violations": [],
  "ur_c_sched_bindable_7_of_7": true,
  "reviewer_session": "ses_deecbdf17ffenZLZ7AHMZmLis0"
}
```

## 1. Что именно изменилось (scope freeze проверен)

`git diff --name-status b423fbccf..c5884b544`:

```
M plans/features/unified-reply/evidence/ur-28-4-2026-11-25.md
A plans/features/unified-reply/evidence/ur-28-4/ur284-dm-report.json
M tests/test_ur_per_chat_schedule.py
M web/api/routes.py
M web/app.js
M web/index.html
```

Полный диф кода `b423fbccf..70ea7d8e7` — ровно три продуктовых изменения и два теста:

1. `web/api/routes.py::_summary_schedule_state`: после сборки блока `if int(chat_id) > 0`
   (с `try/except` для нетипизированного id) ставит `enabled_source="dm_no_periodic"`
   и возвращает блок **до** резолвера `summary_effective_enabled` и до `next_due_utc`;
   `next_run_utc/next_run_local/enabled` остаются `None` из исходного литерала.
   Шкала слотов, пояс из ChatClock-снапшота и форма блока не менялись.
2. `web/app.js::loadSummarySchedule`: новый статус `dm_no_periodic` берётся **из payload**
   (`schedule.enabled_source === 'dm_no_periodic'`), клиентской эвристики «chat_id > 0» нет;
   проверка стоит после `available === false` и до `enabled === false`.
3. `web/index.html`: в блоке `data-summary-next-run` бейдж получает ветку
   `v-if="summaryScheduleState === 'dm_no_periodic'"` → «Личные сообщения», добавлен
   `v-else-if` текст «периодических сводок в ЛС нет — работает только ручной /summary».
   Готовая ветка `v-else … data-summary-next-run-local` не тронута (байт-в-байт,
   проверено `git diff 736725b20..HEAD -- web/index.html`).
4. `tests/test_ur_per_chat_schedule.py`: `_time_state(now, chat_id=CHAT)` + два теста
   (`test_time_payload_dm_has_no_periodic_next_run`, `test_time_payload_enabled_follows_per_chat_resolver`).
5. Evidence-коммит `c5884b544`: пересчитанные числа, объяснение B-1 RED, коммит UI-пробы и
   компактный машинный результат `ur-28-4/ur284-dm-report.json`.

Чего нет (проверено grep'ом добавленных строк): `@router.`, `CREATE TABLE/ALTER TABLE`,
`os.environ`, `Intl.DateTimeFormat`, `toLocaleString`, новых таймеров; новых endpoint/таблиц/
флагов/настроек/миграций и **второго tz-ключа** (`limits.summary_timezone` — прежний слой той же
цепочки). `services/**` в диффе отсутствует вовсе: семантика слота/claim/DST и `_tick` не менялись.

## 2. Тесты (фактика, worktree, PYTHONPATH=worktree, `-p no:cacheprovider`, Python 3.12.0)

| Прогон | Результат |
|---|---|
| `pytest tests/test_ur_per_chat_schedule.py -q` | **7 passed** |
| `pytest tests/test_ur_per_chat_schedule.py tests/test_ur_c_sched.py tests/test_ur_c_clock.py tests/test_summary_scheduler.py -q` | **73 passed** |
| те же + `tests/test_ur_ui_effective_config.py` | **98 passed** |
| `pytest tests/test_ur_c_sched.py tests/test_ur_c_clock.py tests/test_summary_scheduler.py tests/test_ur_ui_effective_config.py -q` | **91 passed** |
| `pytest tests/test_summary_generator.py -q` | **63 passed, 2 failed** |
| `node --check web/app.js` | exit 0 |

Числа Builder'а (7 / 73 / 98 / 63+2) воспроизведены точно — N-2 закрыт. Два падения —
`TestEpic60RunningSummary::test_below_ratio_no_trigger` и
`::test_expired_summary_stays_then_retriggers_on_new_messages`; я прогнал тот же файл в
отдельном worktree на базе `5621bda8d`: **2 failed, 63 passed**, те же два теста → pre-existing,
к изменению отношения не имеют. Утверждение evidence «файлов 65 тестов» верно (63+2).

## 3. B-1: RED на прошлом кандидате (не пересказ, свой прогон)

Отдельный detached worktree на `b423fbccf`, новый тест-файл скопирован без изменений:

```
1 failed, 6 passed
FAILED tests/test_ur_per_chat_schedule.py::test_time_payload_dm_has_no_periodic_next_run
E       AssertionError: assert '2026-07-15T15:00:00+00:00' is None
```

То есть до правки ЛС (`chat_id=12345`) действительно получал заполненный `next_run_utc`
(12:00 UTC слоты 00/06/12/18 в Europe/Moscow) — B-1 воспроизведён независимо, а не принят
на слово. Второй новый тест на `b423fbccf` зелёный: `enabled` всё это время считался верно,
это была дырка покрытия.

## 4. N-1: дискриминация `enabled` доказана мутацией

| id | Мутация | Результат |
|---|---|---|
| M1 | `routes.py: schedule["enabled"] = True` | **killed** — `test_time_payload_enabled_follows_per_chat_resolver` падает (`assert True is False`) |
| M2 | ранний возврат для ЛС удалён | **killed** — падает DM-тест |
| M3 | ветка ЛС недостижима (`if False`) | **killed** — падает DM-тест |
| M4 | `app.js`: клиентская ветка `dm_no_periodic` отключена | **killed** — Playwright, оба вьюпорта: `state None != dm_no_periodic`, `local element True != False`, бейдж «Плановый запуск» |

После каждой мутации `git status --porcelain` пуст, HEAD `c5884b544`.

## 5. Мои независимые counter-examples (реальный `_build_time_state`)

Мгновение `2026-11-25T09:00:00Z`; глобальный legacy-пояс `Europe/Berlin`, заводской `UTC`:

| Область | `timezone` | `next_run_utc` | `next_run_local` | `enabled` / `source` |
|---|---|---|---|---|
| ЛС `12345` (`limits.chat_timezone=Europe/Moscow`) | Europe/Moscow | `null` | `null` | `null` / `dm_no_periodic` |
| ЛС `777001` (Asia/Almaty, явный `flags.summary_enabled=true`) | Asia/Almaty | `null` | `null` | `null` / `dm_no_periodic` |
| ЛС как строка `"12345"` | Europe/Moscow | `null` | `null` | `null` / `dm_no_periodic` |
| Группа `-1001234567890` (Asia/Almaty) | Asia/Almaty | `2026-11-25T13:00:00+00:00` | `25.11.2026 18:00` | `true` / `global` |
| Группа `-1009999999999` (Moscow, `summary_enabled=false`) | Europe/Moscow | `2026-11-25T15:00:00+00:00` | `25.11.2026 18:00` | `false` / `chat` |
| Глобальный скоуп (`chat_id=null`) | — | — | — | `summary_schedule` = `null` |

Важное: ЛС с **явным ON** остаётся `dm_no_periodic` — плательщик не может «включить» периодические
сводки в ЛС, потому что `_tick` (`services/summary_scheduler.py:229-234`) отбрасывает `chat_id > 0`
до резолвера. Это ровно то поведение, которое B-1 требовал отразить честно.
В выключенной группе `next_run_*` остаётся заполненным, но UI рисует `off`-текст **без даты** —
это прежнее (r1-принятое) поведение, правка его не касалась.

## 6. UI-линза 1 — Playwright (реальный `web/index.html` + `web/app.js`)

Статический UI — настоящий; на сетевой границе заглушены только `/api/*` и
`telegram-web-app.js` (существующая матрица `tools/ui_round1025_matrix.py` + `modules` DTO из
`services.module_registry.registry_for_frontend`), но `/api/config/time` собран **реальным**
`_build_time_state` в том же процессе, а не выдуман в стабе. Проверено: запрос уходит именно с
`chat_id` выбранной области (ровно один вызов на область), `localStorage['adminbot.active_chat_id']`
равен области.

| Область | 1440x900 | 390x844 |
|---|---|---|
| ЛС `12345` | `dm_no_periodic`; бейдж «Личные сообщения»; текст «Личные сообщения периодических сводок в ЛС нет — работает только ручной /summary»; элемента `data-summary-next-run-local` **нет**, даты нет | то же; `scrollWidth==innerWidth==390` |
| Группа `-1001234567890` | `ready`; «Плановый запуск 25.11.2026 18:00 · Asia/Almaty · локальное время чата; ручной /summary его не сдвигает» | то же, дата на месте |
| Группа выключенная | `off`; «плановые сводки для этого чата выключены — следующего запуска нет», даты нет | то же |

`ok: true`, `failures: []`; горизонтального скролла нет (`1440/1440`, `390/390`), ошибок консоли и
`pageerror` — 0. Дополнительно: текст, который я сверял, извлечён из самого `web/index.html`
(регэксп по `data-summary-next-run-state="dm_no_periodic"`), то есть проверялась реальная копия,
а не строка из головы.

## 7. UI-линза 2 — Browser Use (независимый рендер)

Тот же реальный статический UI, реальный Chrome 157 через CDP, `/api` — те же серверные payload
(`_build_time_state`), окно 1418x802 и эмуляция 390x844:

- ЛС: «Личные сообщения | периодических сводок в ЛС нет — работает только ручной /summary»,
  даты нет, `scrollWidth 1403 / innerWidth 1418` и `390 / 390`; заголовок области «Owner DM · ЛС».
- Группа: «Плановый запуск 25.11.2026 18:00 · Asia/Almaty · локальное время чата; ручной /summary
  его не сдвигает», заголовок области «Owner Group · ЧАТ».
- Переключение через **реальный** контрол области: ЛС → группа даёт `ready` с датой,
  группа → ЛС снова `dm_no_periodic` без элемента даты — залипшего значения нет.
- Глобальный скоуп: `no_chat` «выберите чат — следующий запуск считается в его поясе», даты нет.
- Иерархия/читаемость в порядке; на 390 текст переносится на две строки, обрезки нет; цвет не
  единственный сигнал (везде текст); горизонтального скролла страницы нет (скроллятся только табы
  модуля — существующее поведение `workspace-tabs--scroll`).

## 8. Находки

### B-1 — ЗАКРЫТА (blocking IN_SCOPE из r1)

Ожидание r1: в ЛС нет «следующего запуска», есть честный источник `dm_no_periodic`, UI не рисует
дату и объясняет причину, групповой чат не меняется, есть дискриминирующий тест, evidence исправлен.
Факт: все шесть пунктов выполнены и проверены независимо (§1–§7). Обе половины правки на месте:
payload (один источник истины) и рендер; клиент не изобретает DM-ветку сам. Тест ловит обе
регрессии (M2/M3) и не проходит на прежнем кандидате (§3). `enabled=None` в ЛС безопасен: payload
`summary_schedule` читает единственный потребитель — `web/app.js`, и он смотрит на `enabled_source`
раньше, чем на `enabled` (проверено grep'ом по `web/`, `services/`).

### N-1 — ЗАКРЫТА

Мутация M1 (константа `True` в `enabled`) теперь убивается новым тестом; вторая половина теста
ловит константу `False` (явный ON-оверрайд). Код резолвера не менялся — закрыта именно дырка покрытия.

### N-2 — ЗАКРЫТА

Числа в `ur-28-4-2026-11-25.md` пересчитаны и совпадают с моими прогонами (7 / 73 / 98 / 63+2),
ошибочное «88 passed» заменено и объяснено; отдельная строка про «файлов 65 тестов» корректна.
Неверных утверждений в evidence и в `ur-28-4/ur284-dm-report.json` не нашёл: машинный отчёт
Builder'а (states, тексты, `localEl`, `scrollW` на 1440x900 и 390x844) совпадает с моими
независимыми прогонами.

### BACKLOG (не блокирует)

- **BL-1** (из r1, без изменений): метка «следующего запуска» не стареет, пока вкладка открыта —
  серверный снимок без обновления по времени. Не входит в приёмку строки.
- **BL-2** (новое, независимое от кандидата): в ЛС над честной строкой остаётся активный
  контрол «Формировать сводки в этом чате» (Наследовать/Включить/Выключить). Контрол
  пре-существующий (не из этого диффа) и создаёт лёгкое смысловое трение с текстом «в ЛС
  периодических сводок нет». Дат/противоречивых значений не показывает → backlog.
- **BL-3** (косметика): в состоянии `off` бейдж по-прежнему «Плановый запуск» рядом с текстом
  «плановые сводки … выключены». Выдуманной даты нет, контракт UR-28.4 не нарушен; вынесено в
  backlog как полировка формулировки.

## 9. Границы доказательства (честно)

- Обе UI-линзы используют **заглушку на сетевой границе**; сам payload считается реальным
  `_build_time_state` в процессе, но транспорт, авторизация и прод-конфигурация не проверялись.
- `_tick` не исполнялся: его DM-скип прочитан в источнике (`summary_scheduler.py:229-234`) и
  покрыт прежними тестами; в этой правке `services/**` не менялись.
- Ни деплоя, ни мержа, ни пуша не было; прод-поведение не подтверждалось; реальный Telegram
  WebView не проверялся (в headless-профиле нет initData — тот же стенд, что и в r1).
- Скриншоты снимались в одноразовом run-каталоге и удалены по housekeeping; в артефакте сохранены
  наблюдаемые строки, вьюпорты и метрики ширины. Машинное подтверждение тех же состояний остаётся
  в закоммиченном `ur-28-4/ur284-dm-report.json`.
- Мутации и пробные скрипты выполнялись вне репозитория (WorkspaceData/runs), после прогона
  worktree чистый, `git status --porcelain` пуст, HEAD `c5884b544`; временные worktree и run-каталог
  закрыты и удалены.

## 10. Может ли UR-C-SCHED быть привязан 7/7

Да. В срезе `UR-C-SCHED` семь строк: шесть уже `VERIFIED`, седьмая — `UR-28.4` (`PENDING`).
Приёмка строки («ручной `/summary` использует чатовую зону; UI отдельно показывает следующий запуск
в локальном времени и не создаёт вторую настройку timezone для саммари») выполнена: чатовая зона
подтверждена (r1 M5 + текущие прогоны), следующий запуск показывается в локальном времени чата и
честно отсутствует там, где планировщик не работает (ЛС, выключенные сводки, глобальный скоуп),
второго tz-ключа нет. `live_required: false` (`live_when: preprod`) — обязательного отложенного
live-доказательства по строке не остаётся, парковать нечего. Обновление ledger'а (status `VERIFIED`,
evidence-ссылка на этот файл и на `ur-28-4-2026-11-25.md`) — за Orchestrator, не за ревьюером.