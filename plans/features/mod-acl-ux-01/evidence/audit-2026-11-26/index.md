# MOD-ACL-UX-01 — аудит четырёх строк по задеплоенному коду (read-only)

**Назначение.** Доказать или опровергнуть, что строки `MAC-AC-15`, `MAC-S2-90`,
`MAC-S2-109`, `MAC-S17-726`, `MAC-LSN-07` уже удовлетворены на задеплоенном коде,
чтобы Orchestrator мог закрыть их привязкой evidence, а не новой работой.

**Это не ревью и не изменение карты/очереди.** Продуктовый код, тесты, карта,
очередь и чекпойнт не изменялись. Ниже — факты и вердикт по тексту acceptance.

| Поле | Значение |
|---|---|
| База (задеплоенный SHA) | `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba` (2.58.250) |
| Ветка базы | `release/ur-gb-2.58.250` (в `master` не влита; `master` HEAD `bbe3ab63f`) |
| `APP_VERSION` в базе | `2.58.250` (`config/settings.py`) |
| Тип базы | detached worktree, `git status` пуст, `HEAD == a64ecb89` |
| Время аудита | 2026-11-26 11:35 +12:00 (2026-11-25T23:35Z) |
| Окружение | Python 3.12.0 (`.venv`), pytest 9.1.1, playwright 1.62.0, node v24.16.0 |
| Доступ к production | **нет** (SSH/БД/сессия не использовались; live TMA с реальным initData не получалась и не фабриковалась) |

Задеплоенные байты фронта, на которых всё проверялось:

| Файл | Размер | SHA-256 |
|---|---|---|
| `web/app.js` | 2 713 169 | `2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b` |
| `web/static/app.css` | 525 822 | `ba6e02a86f558a5cbf253724e8c73937901ad758fe599f26ba4b309bd1a34126` |
| `web/index.html` | 1 534 272 | `9696ad6ae83a1be1d29dbd6cd6c4100527f90067172613d480bf5ed9335cf051` |

---

## 1. Вердикты по строкам

### MAC-AC-15 — **SATISFIED**

**Acceptance (карта):** «Последний вызов» без данных не оставляет пустой квадрат,
при данных показывает проверенные модель/время/латентность/токены и честно
unknown стоимость.

**Что фактически проверено.** Браузерный e2e `tools/ui_mod_acl_m4b2_status_e2e.py`
на байтах `a64ecb89` (реальные `web/index.html` + `app.js` + `app.css`, `/api/*` —
синтетический стаб, 6 viewport):

```
{"ok": true, "checks": 92, "failures": []}
M4B-B2-STATUS-E2E-OK
```

Значимые поля прогона (`raw/b2-status-e2e-a64ecb89.json`):

| Состояние | Факт |
|---|---|
| без данных | `execState=empty`, `execHeight=96`, соседний «Сон» `sleepHeight=355`; текст: «Последний вызов: нет зарегистрированных LLM-данных. Проверено: 26.11.2026 … Причина: сервер вернул пустой ответ…» |
| с данными | `… · direct_chat · deepseek-v4 · финиш: stop · 812.5 мс · вход 4 000 / выход 600 · стоимость: $0.00174`; вторая строка `ошибка: timeout · — · … · стоимость: нет данных` |
| 503 | `execState=unavailable`, `execHeight=80`: «… сервис аналитики недоступен (HTTP 503) … Это unknown, а не ноль» |
| консоль | `[]` (0 ошибок) |

Дополнительно на тех же байтах: `node tests/js/m4b_lastcall_test.js` →
`MOD-ACL-UX-M4B-B2-LASTCALL-OK`, exit 0. Тест грузит реальный `web/app.js` с
фейковым `Vue.createApp` и вызывает реальный computed `execPreview` (не проверка
строк комментариев): `state=ok/empty/unavailable`, `latency` из `latency_ms`,
`cost='нет данных'` при `price_known=false`, отсутствие `min-height` у
`.exec-preview`, `align-self: start`.

**Про записанный блокер «ссылка на трассу».** Текст acceptance этой строки
(карта, `source_line` 630) **не содержит требования ссылки на трассу**; оно
есть в acceptance соседней `MAC-S6-345` («…error, link на полную трассу»).
Но блокер не является механической копией: Reviewer применил критерий D2 к
`MAC-AC-15` явно и трижды —
`evidence/m4b/b2/review-r1.md:17` (`"partial": ["MAC-S6-345", "MAC-AC-15"]`),
`:56`, `:191`, и это повторено в `release-2.58.225/assembly.md:115`,
`postdeploy-runbook-2.58.225.md:61`, `tests-2.58.225.json:200`.
**Вывод:** запись верна по факту (Reviewer так решил), но по тексту acceptance
этой строки критерий D2 к ней не относится — пере-скоупить вердикт строки должен
независимый Reviewer, а не аудит.

**Чего я не проверял.** Live-сессию TMA (недоступна) и повторное чтение
production PG (`latency_ms=None` в записи `type:"live"`). Записи `production` и
`live` ссылаются на `deploy-2.58.225.json`, которого в текущем дереве нет
(см. §4).

---

### MAC-S2-90 — **SATISFIED** (в границах названного в карте факта)

**Acceptance (карта):** «Аварийный kill-switch отображается как `emergency_block`
и не подменяет global master; заводское значение исправной функции — ON.»

**(а) `emergency_block` как отдельная ось и отображение.**
Чистое ядро резолвера `services/chat_params.py::resolve_capability` (без I/O)
исполнено на базе `a64ecb89` (`raw/audit-probe-a64ecb89.json`, блок `B_…`):

| Сценарий | `desired` | `global_value` | `emergency_block` | `effective_runtime` | `reason_code` |
|---|---|---|---|---|---|
| чат не настроен, дефолт ON | true | true | false | **true** | `null` |
| global ON + emergency | true | **true** | true | false | **`emergency_block`** |
| сохранённый CHAT OFF | false | true | false | false | `capability_off` |
| CHAT OFF + emergency | false | true | true | false | `emergency_block` |

`global_value`/`desired` при аварийной оси не перезаписываются — kill-switch не
подменяет master. В отрисованном каталоге (e2e `tools/ui_mod_acl_m4_catalog_e2e.py`,
байты `a64ecb89`, 5 viewport) карточка с `emergency_block=true` показывает
«**Включено, но заблокировано аварийным переключателем сервера**» на всех
разрешениях 1440/1280/768/390/320 (строка найдена в flows всех 5 прогонов; ни
одного падения вида «emergency_block не показан»).

**(б) Заводское значение = ON.** Исполнена реальная деривация каталога
`ConfigCache._synthetic_group_items()` (без PG): 157 синтетических элементов;
`memory.random_enabled`, все шесть `memory.random_uses_*`,
`flags.memory_communities_enabled`, `flags.memory_search_enabled` → **`true`**.
Сохранённый явный OFF не перетирается: при `_settings={"memory.random_enabled":
False}` ключ **не** ре-синтезируется, значение каталога остаётся `false`
(`A_saved_off_preserved`). Рантайм-ось `module_registry._product_requested()`
(пустой hot, `hot_keys_loaded=0`) даёт `true` для 17 из 22 модулей
(`raw/audit-module-defaults-a64ecb89.json`).

**Границы вердикта (важно для формулировки в карте).** Не все модули ON по
умолчанию: `PRODUCT_DEFAULTS` содержит `false` для `flags.vision_enabled`,
`flags.download_enabled`, `memory.nostalgia_enabled`, `memory.dream_enabled`.
dream/nostalgia — consent-фичи (явный OFF допустим по `MAC-S2-109`); vision/
download — прежние продуктовые дефолты. Поэтому вердикт SATISFIED относится к
факту, названному в самой карте (`pending_condition`: «заводское значение
исправной функции ON не проверено»), и к деривации «нет строки → ON, сохранённый
OFF не переписывается». Универсальная формулировка «все завершённые функции ON»
этим прогоном **не** доказана.

**(в) Production effective configuration.** Прод-конфигурация не читалась
(нет доступа). Проверен код, который её обслуживает (заводские дефолты — это код,
а не данные тенанта).

---

### MAC-S2-109 — **SATISFIED**

**Acceptance (карта):** «Политика новых чатов не применяет молча
`gates_opt_in=false` ко всему каталогу и не включает функции, требующие явного
согласия.»

**Факт 1. Что пишется новому чату.** `handlers/chat_lifecycle.py:132-152`
(`ensure_gates_defaults`) в одном патче пишет ровно четыре гейта:
`permsoc=false, dream=false, nostalgia=false, lore_auto=false`;
`gates_opt_in` остаётся дефолтом колонки (`services/pg_db.py:161`,
`BOOLEAN NOT NULL DEFAULT FALSE`).

**Факт 2. Колонка `gates_opt_in` не является veto.** В production-коде она
читается только сводкой/API (`services/oversight.py:60,330,376`,
`web/api/routes.py`) и не участвует в резолве гейтов: `_chat_flag`/
`gates_enabled` читают `chat_params.gates`/`overrides`
(`services/chat_params.py:1205-1228`, `services/feature_gates.py:328-334`).

**Факт 3. Эффективное состояние нового чата.** Резолвер исполнен на корне,
который пишет `ensure_gates_defaults` (`raw/audit-probe-a64ecb89.json`, блок `C_…`):
четыре consent-фичи → `chat_state=off`, `effective_runtime=false`,
`reason_code=capability_off`; любая другая capability без записи →
`chat_state=inherit`, `source=default`, `effective_runtime=true`,
`reason_code=null`. То есть каталог не выключается целиком, а consent-фичи не
включаются автоматически.

**Остаток (не блокирует acceptance-предложение, но фиксируется).** «Отдельно
определить новую политику создания чатов» как **письменное** решение в дереве
отсутствует: в `plan.md`, `design-m3-2026-11-16.md` и других md среза нет
формулировки политики новых чатов (grep `новых чатов|gates_opt_in` по
`plans/features/mod-acl-ux-01/*.md` — 0 совпадений). Поведение корректно; если
Orchestrator читает строку как требование документированного решения, это
docs-only остаток, а не новое поведение.

---

### MAC-S17-726 — **SATISFIED**

**Acceptance (карта):** «Один каталог модулей, один effective resolver на
capability, одна ролевая ACL и существующие storage; параллельных владельцев
истины нет.»

Проверено исполнением и статикой на `a64ecb89`:

1. **Один каталог.** `services/module_registry.py::MODULE_REGISTRY` — 22 записи
   (21 видимая, `factcheck_temporal` hidden). Все `master_param` разрешаются
   ровно в одну запись `param_catalog` (`get_by_pg_key`): пропусков 0,
   дублей `master_param` 0. DTO собирает единственная функция
   `registry_for_frontend()` (`web/api/routes.py:852`), `catalog_order` = 1…21
   без разрывов. Во фронте каталога нет: `web/app.js:812 var WS_MODULES = [];`
   (рантайм-кэш DTO), `MODULE_ICONS`/синонимы — только presentation-map.
2. **Один effective resolver.** `chat_params.resolve_capability` определён один
   раз (`services/chat_params.py:1310`); все поверхности каталога сходятся в
   него: `resolve_param_capability:1528`, `resolve_gate_capability:1570` ←
   `feature_gates.gate_state:296` ← `gates_enabled:328`; сборка состояний
   `web/api/routes.py:581-658` вызывает только эти входы. `tests/
   test_mod_acl_ux_m2_consumers.py` отдельно запрещает вторую копию резолвера.
3. **Одна ролевая ACL.** Единственное хранилище/чтение ролей —
   `services/config_cache.py` (`FROM bot_roles`: :297, :948, :1015, :1023;
   других production-читателей таблицы нет). Решения о правах — канон
   `web/api/deps.py::user_has_permission/user_is_global_admin` (`:240-249`,
   `:230-237`) и матрица `services/access.py`. `web/api/chat_lore.py:172`
   — обёртка, делегирующая в тот же канон (`:160-169`; в M1 убрана вторая
   проверка по имени роли).
4. **Существующие storage.** Новых таблиц состояния модулей нет (`CREATE TABLE`
   для module/capability/feature_gate — 0 совпадений); состояние живёт в
   `chat_params` JSONB + `bot_settings`.

**Оговорка (не нарушение, но должно быть сказано).** DTO несёт два поля
«эффективности» с разным смыслом: `gate.effective` — мастер-снимок GLOBAL
(env ∧ продуктовый тумблер, `module_registry.effective_gate`), `state.
effective_runtime` — каноническое per-chat состояние. Это разные вопросы, а не
два владельца одной истины; но при закрытии строки формулировку стоит дать
именно так.

---

### MAC-LSN-07 — **UNVERIFIABLE**

**Acceptance (карта):** «После дренажа свежего бэклога (≈2 суток) в payload job
появляется `archive_cursor:<chat_id>` с `{rowid,last_ts,coverage_year}`,
`archive_watermark` перестаёт быть None, `archive_skipped_fresh_backlog`
исчезает, курсор переживает рестарт.»

**Почему «наблюдаемо сейчас» не подтверждается этим аудитом.** Строка не требует
live-сессии TMA — это верно: достаточно read-only чтения payload job в PG. Но
именно production-данных у этого аудита нет (SSH/БД запрещены заданием), а
локальной копии БД в дереве нет (`*.db` отсутствуют, PG-env не задан).

**Что проверено вместо этого (механизм, не наблюдение).** Код на месте:
`services/mca_experience_jobs.py` — `ARCHIVE_CURSOR_PREFIX:228`,
`ARCHIVE_WATERMARK_KEY:230`, запись курсора `:4072,:4306,:4455`, watermark
`:4475-4478`; на базе `a64ecb89` тест
`tests/test_lesson_strategy_contract.py::test_archive_cursor_durable_across_restart`
→ `1 passed`. Это доказывает «курсор переживает рестарт», но **не** доказывает,
что дренаж на production уже произошёл.

**Последнее зафиксированное прод-наблюдение в дереве — отрицательное:**
`plans/features/mod-acl-ux-01/reports/deploy-2.58.172.md:107`: «Архивный курсор —
**ещё не создан**: `archive_rows_scanned 0`, `archive_skipped_fresh_backlog 1`,
`archive_watermark None`». Более новых записанных наблюдений в дереве нет
(grep `archive_cursor|archive_watermark` по `plans/` — 2 совпадения, оба об этом).

**Точная нехватающая предпосылка (одна, конкретная).** Read-only чтение
production PG: payload job `experience` (или вывод `experience_diagnostics`,
поле `watermark`) с `archive_cursor:<chat_id>` ≠ отсутствует и
`archive_watermark != None`, плюс одно наблюдение после рестарта процесса.
Сессия TMA для этого не нужна; нужен доступ к прод-БД, которого у этого
задания нет.

---

## 2. Смежные строки, названные в задании

| Строка | Отношение к аудиту |
|---|---|
| `MAC-S6-345` | Его acceptance **содержит** «ссылка на трассу». Тот же e2e 92/92 даёт все остальные пункты, и `data_trace_gap_honest=true`: страницы полной трассы нет, подписано честно. Блокер D2 к нему относится по праву — эту строку данным аудитом закрывать нельзя. |
| `MAC-S0-11` | Уже `VERIFIED` в карте. Тот же прогон подтверждает его содержание: пустой «Последний вызов» 96 px против «Сон» 355 px, воронка объяснима (6 KPI, `funnels=0`, `noConversion=true`, `explain=true`), досье у живых лент — из B1. |
| `MAC-S0-09` / `MAC-AMD-02` | Обслуживаются тем же фактом, что и (б) `MAC-S2-90`: деривация «нет строки → ON» + «сохранённый OFF не переписывается» (`A_*` в `raw/audit-probe-a64ecb89.json`). Для `MAC-AMD-02` это прямой acceptance; для `MAC-S0-09` — тоже. Оба acceptance ужесточают «не переписывать прежние значения владельца» — проверено. |

---

## 3. Регрессия/наблюдение вне четырёх строк (не чинилось)

При прогоне `tools/ui_mod_acl_m4_catalog_e2e.py` на байтах `a64ecb89` получено
**4 падения**, детерминированно в двух независимых прогонах:

```
W2b B2 experience: запросов 3→3 (ожидался 1)
W2b B3 random: рядов чипов 0
```

(`raw/m4a-catalog-e2e-a64ecb89-run1.json`, `…-run2.json`; `experience_one_fetch =
{"before": 3, "after": 3}`, `random_overview.chipsRows = 0`.) Тот же инструмент
записан как `M4A-CATALOG-E2E OK | failures=0` на 2.58.222/2.58.223
(`evidence/m4a/w2c/...`, `evidence/m4a/w3-503-fix/...`).

К четырём строкам аудита это не относится (ни одна не про историю experience/
random), **но** это либо регрессия в задеплоенном 2.58.250, либо устаревшее
ожидание инструмента. Я не выяснял, что именно, и ничего не правил — нужен
отдельный triage. Падения не влияют на вердикты выше: проверки
`emergency_block` и каталога в том же прогоне прошли.

---

## 4. Целостность evidence-ссылок карты (важно для закрытия привязкой)

Карта для `MAC-AC-15` (и `MAC-S6-345`/`MAC-S0-11`) ссылается на файлы, которых в
текущем дереве **нет**:

| Путь из карты | В текущем дереве | Проверка хеша |
|---|---|---|
| `…/release-2.58.225/test-output/deploy-2.58.225-b2-served-e2e.json` (sha `0b359b7a…`) | отсутствует | blob в коммите `8592e4a16` даёт **ровно** `0b359b7a…` (54 782 B) |
| `…/release-2.58.225/deploy-2.58.225.json` (sha `af05df13…`) | отсутствует | blob в `8592e4a16` даёт **ровно** `af05df13…` (15 809 B) |
| `…/release-2.58.225/tests-2.58.225.json` (sha `67180c92…`) | **есть** | совпадает |

То есть записи не выдуманы (хеши сходятся с историей `8592e4a16`), но пути
перестали разрешаться в текущем дереве — вероятно, при последующей уборке
evidence. Для закрытия лучше привязывать **воспроизведённый сегодня прогон**
(`raw/b2-status-e2e-a64ecb89.json`, sha `70af75df…`) и/или хеш+коммит
`8592e4a16`, а не битый путь.

---

## 5. Чего честно не проверено

1. Live-сессия TMA с реальным `initData` — недоступна, не фабриковалась. Все
   UI-выводы получены на задеплоенных байтах с синтетическим API-стабом
   (ограничение самого инструмента зафиксировано в его `limitations`).
2. Production PG/SQLite чтения (`deploy-2.58.225.json`: `latency_ms=None` в
   живых данных) — доступа нет, запись не перепроверялась.
3. Production effective configuration (сохранённые overrides/hot-слой) — не
   читалась; проверен только код дефолтов.
4. `MAC-LSN-07` — см. §1, нехватающая предпосылка указана.
5. Причина 4 падений M4A e2e (§3) не устанавливалась.

---

## 6. Что сделано для проверки: команды

Все команды — из detached worktree на `a64ecb89` (путь далее удалён).

```
node tests/js/m4b_lastcall_test.js
  → MOD-ACL-UX-M4B-B2-LASTCALL-OK            (exit 0)

python tools/ui_mod_acl_m4b2_status_e2e.py
  → {"ok": true, "checks": 92, "failures": []}
  → M4B-B2-STATUS-E2E-OK

python tools/ui_mod_acl_m4_catalog_e2e.py    (2 прогона)
  → M4A-CATALOG-E2E FAIL | failures=4        (одинаково в обоих)

python -m pytest tests/test_mod_acl_ux_m2_resolver.py \
       tests/test_mod_acl_ux_m2_consumers.py \
       tests/test_mod_acl_ux_01_m21_gates.py -q
  → 41 passed

python -m pytest tests/test_lesson_strategy_contract.py -q \
       -k "archive_cursor or watermark"
  → 1 passed, 10 deselected

python probe.py <worktree>            (резолвер/деривация каталога/политика чатов)
python probe_defaults.py <worktree>   (PRODUCT_DEFAULTS + _product_requested)
```

Сырые результаты — в `raw/` рядом с этим файлом.

---

## 7. Машиночитаемый блок

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/audit-2026-11-26/index.md",
  "kind": "read_only_audit",
  "epic": "MOD-ACL-UX-01",
  "base": {
    "deployed_commit": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
    "version": "2.58.250",
    "branch": "release/ur-gb-2.58.250",
    "worktree_clean": true
  },
  "audited_at_local": "2026-11-26T11:35:38+12:00",
  "audited_at_utc": "2026-11-25T23:35:38Z",
  "environment": {
    "python": "3.12.0",
    "pytest": "9.1.1",
    "playwright": "1.62.0",
    "node": "v24.16.0",
    "production_access": false,
    "live_tma_session": false
  },
  "deployed_bytes": {
    "web/app.js": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "web/static/app.css": "ba6e02a86f558a5cbf253724e8c73937901ad758fe599f26ba4b309bd1a34126",
    "web/index.html": "9696ad6ae83a1be1d29dbd6cd6c4100527f90067172613d480bf5ed9335cf051"
  },
  "rows": [
    {
      "row": "MAC-AC-15",
      "verdict": "SATISFIED",
      "basis": "row acceptance text (no trace-link clause)",
      "proof": [
        "tools/ui_mod_acl_m4b2_status_e2e.py on a64ecb89: 92 checks, 0 failures, console []",
        "raw/b2-status-e2e-a64ecb89.json (sha256 70af75df7ad0da9bc50f9449bdb3c41fc53073767d3381ff4df1e764f9804c7f)",
        "node tests/js/m4b_lastcall_test.js: MOD-ACL-UX-M4B-B2-LASTCALL-OK",
        "empty state execHeight 96 vs sleep 355; ok state model/time/latency/tokens/cost; 503 honest unknown"
      ],
      "recorded_blocker": "trace link (D2)",
      "blocker_applies_to_row_text": false,
      "blocker_origin": "Reviewer applied MAC-S6-345 criterion to MAC-AC-15 explicitly (review-r1:17,56,191), not a clerical copy",
      "missing_precondition": "live TMA session (unobtainable) and production PG re-read (no access)"
    },
    {
      "row": "MAC-S2-90",
      "verdict": "SATISFIED",
      "basis": "named fact in the map (factory default ON) + emergency_block axis",
      "proof": [
        "resolve_capability: emergency_block -> effective_runtime false, reason_code emergency_block, global_value/desired preserved true",
        "rendered catalog (5 viewports): 'Включено, но заблокировано аварийным переключателем сервера'",
        "ConfigCache synthetic defaults: memory.random_enabled + 6 random_uses_* + memory_communities/search = true (157 synthetic items)",
        "saved OFF not re-synthesized: effective catalog value false"
      ],
      "unproven_generalisation": "PRODUCT_DEFAULTS still false for vision, download, dream, nostalgia (dream/nostalgia are consent-gated)",
      "missing_precondition": "production effective configuration (no access)"
    },
    {
      "row": "MAC-S2-109",
      "verdict": "SATISFIED",
      "basis": "new-chat effective state",
      "proof": [
        "handlers/chat_lifecycle.py:132-152 writes only permsoc/dream/nostalgia/lore_auto = false, single patch",
        "gates_opt_in column read only by oversight/API; not used by gate resolution",
        "resolve on the written root: consent features off/capability_off; other capability inherit+default+effective true"
      ],
      "residual": "no written new-chat policy decision exists in plan/design docs (grep 0 matches); docs-only residual if the row demands one"
    },
    {
      "row": "MAC-S17-726",
      "verdict": "SATISFIED",
      "basis": "structural audit of deployed code",
      "proof": [
        "MODULE_REGISTRY 22 specs, 21 visible, catalog_order 1..21 contiguous",
        "every master_param resolves to exactly one param_catalog ParamSpec (0 missing, 0 duplicates)",
        "single resolve_capability definition; all catalog/API paths funnel through it",
        "FROM bot_roles only in services/config_cache.py; ACL canon deps.user_has_permission",
        "no new module/capability state tables (CREATE TABLE matches 0)"
      ],
      "caveat": "DTO carries gate.effective (global master snapshot) and state.effective_runtime (per-chat canonical) by design"
    },
    {
      "row": "MAC-LSN-07",
      "verdict": "UNVERIFIABLE",
      "basis": "requires production data, not a TMA session",
      "mechanism_verified": [
        "services/mca_experience_jobs.py ARCHIVE_CURSOR_PREFIX/ARCHIVE_WATERMARK_KEY present",
        "tests/test_lesson_strategy_contract.py::test_archive_cursor_durable_across_restart passed"
      ],
      "last_recorded_production_observation": "deploy-2.58.172.md:107 - cursor not yet created, watermark None",
      "missing_precondition": "read-only production PG read of the experience payload job showing archive_cursor:<chat_id> and archive_watermark != None, plus one post-restart observation"
    }
  ],
  "adjacent_rows": {
    "MAC-S6-345": "NOT closed by this audit - its acceptance text does require the trace link",
    "MAC-S0-11": "already VERIFIED; same 92-check run supports its content",
    "MAC-S0-09": "same factory-default/never-overwrite fact as MAC-S2-90(b)",
    "MAC-AMD-02": "same factory-default/never-overwrite fact as MAC-S2-90(b)"
  },
  "evidence_integrity": {
    "missing_artifact_paths": [
      "evidence/m4b/b2/release-2.58.225/test-output/deploy-2.58.225-b2-served-e2e.json",
      "evidence/m4b/b2/release-2.58.225/deploy-2.58.225.json"
    ],
    "hashes_match_commit": "8592e4a16",
    "note": "records are genuine but paths no longer resolve in the current tree"
  },
  "new_observation_out_of_scope": {
    "tool": "tools/ui_mod_acl_m4_catalog_e2e.py",
    "result": "deterministic 4 failures on a64ecb89 (2 runs)",
    "failures": [
      "W2b B2 experience: запросов 3→3 (ожидался 1)",
      "W2b B3 random: рядов чипов 0"
    ],
    "action_taken": "none (out of scope, no triage)"
  },
  "not_verified": [
    "live TMA session with real initData",
    "production PG/SQLite reads",
    "production effective (non-default) configuration",
    "MAC-LSN-07 live payload state",
    "cause of the 4 M4A e2e failures"
  ]
}
```

---

## 8. Гигиена и что осталось

- Detached worktree на `a64ecb89` создан через `workflow_housekeeping.py
  worktree-path` + `register-worktree` и **удалён** после аудита
  (`git worktree remove`, без `--force`, дерево было чистым); временные
  скрипты (`probe.py`, `probe_defaults.py`, `validate.py`) жили вне
  репозитория и удалены.
- Удалён рабочий scratch прогона
  (`WorkspaceData/temp/intelligence/mod-acl-ux-01-1e46be007668-8e7c13ba569f/`,
  41 МБ `pytest-of-main`/`data-gym-cache`; владение подтверждено полем `repo`
  в `.opencode-workflow-scratch.json`); `unit-close --apply` →
  `removed=1; retained=0; cleanup_complete=true`.
- **Оставлено намеренно:** этот файл и `raw/` (5 компактных JSON = 278 КБ) —
  это и есть доказательства; скриншоты Playwright (~3 МБ PNG) не копировались,
  потому что проверяемые значения (высоты, тексты, отсутствие overflow) уже
  лежат в JSON-отчётах.
- Продуктовый код, тесты, карта `requirements-map.json`, очередь и
  `workflow_state.md` не изменялись; коммитов не создавалось.
- Один повторный прогон M4A e2e сделан специально, чтобы отличить флейк от
  детерминированного результата (§3).
