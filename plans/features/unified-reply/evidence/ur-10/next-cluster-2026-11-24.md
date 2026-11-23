# UR-C — следующий bounded кластер после UR-11b (решение PM, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 06:06 +12:00 (2026-11-23 18:06Z).
Режим: read-only инспекция карты и кода `7b370e7b4` (base UR-11b) + запись планировочных
документов. Продукт, тесты, конфиг, `progress_scope.json`, `workflow_state.md` не менялись.
Deploy/SSH/LLM/прод не вызывались. **UR-11b Builder работает параллельно — его файлы/ветка
не трогались.**

Вход: UR-11a bound `6f8b2b1a`; карта 262 = 175 V / 87 P, UR-C 66 = 32 V / 34 P,
PARTIAL 4 (`UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5`).

```json
{
  "decision": "ur_10_proof",
  "recorded_at": "2026-11-24",
  "slice": "UR-C",
  "cluster": "UR-10",
  "title": "pre-truncation removal — proof closure of the four remaining PARTIAL rows",
  "rows": ["UR-10", "UR-10.0", "UR-10.2", "UR-10.5"],
  "base_required": "UR-11b candidate tip (currently 7b370e7b4)",
  "dispatch_timing": "strictly after UR-11b candidate; NOT parallel",
  "product_change_expected": false,
  "architect_required": false,
  "counts_unchanged": {"total": 262, "VERIFIED": 175, "PENDING": 87,
                       "ur_c_verified": 32, "ur_c_pending": 34},
  "rows_expected_after_success": {"total": 262, "VERIFIED": 179, "PENDING": 83,
                                   "ur_c_verified": 36, "ur_c_pending": 30,
                                   "ur_c_partial": 0},
  "new_gates": 0,
  "whole_ur_c": false
}
```

## 1. Почему UR-10 и почему proof, а не новая реализация

Architect `628800dd0` §5.3 п.4: «Не dispatch'ить `UR-10.*` как отдельные строки до UR-11a
(они станут provable после net-budget/L1-фикса, но их binding — отдельный срез)». UR-11a
закрыт и связан (`UR-11.1/11.7/11.8` VERIFIED), поэтому условие выполнено: UR-10.* теперь
**provable**, и их binding — именно отдельный срез.

Инспекция `7b370e7b4` показывает, что все четыре строки уже реализованы предыдущими
инкрементами, а остаток — доказательство активного маршрута и отдельности legacy:

| Требование UR-10 | Где реализовано | Что осталось |
|---|---|---|
| `limit.chat_current_question_max_chars` не режет LLM-input | `_render_current_question` больше не применяет cap (SXR-C2-01; `direct_chat_service.py:14765+`); настройка осталась legacy в config/param_catalog | доказать на live-пути, что 800 не режет; настройку/UI не удалять (UR-12/21) |
| `L1_WINDOW_MESSAGES=20`/`L1_WINDOW_LINE_CHARS=200` не режут live L1 | live L1: `preallocated=True`, `line_chars=0`, окно выбирает `allocate_window_projection`; константы работают только в legacy `preallocated=False` и как floor рендера (`direct_l1.py:1679/1698/1750/2528/2727`) | доказать: >20 строк и длинные строки не режутся независимо; legacy-путь отдельно сохранён |
| `render_window_lines(window, 12)` у initiative Writer | initiative L2 использует общий `build_context_selection` (`direct_chat_service.py:19060+`), рендер `max(1,len(rows))`, `line_chars=0` (`:19079+`) | доказать отсутствие 12/200 на live-сайте и наличие selection |
| буквальный срез tool-task | в UR-C-1 срезе закрыт; `partial_scope` строки не числит его остатком | подтвердить отсутствием активного среза на semantic path (inspection) |
| L1-бюджет по реальной модели, dedicated slot/fallback | `resolve_l1_context_budget`: `model_capacity` + `auto_budget "direct.l1"`, минимум бюджета slot-модели и fallback-модели, meta `model_window_fallback` (`direct_l1.py:2157-2263`); call site передаёт `slot.model` + fallback (`direct_chat_service.py:8192-8204`) | доказать meta/budget на live-пути и clamp ≤ available |
| L2 direct/initiative без пред-усечения | direct L2 — 2b selection (UR-09.2 VERIFIED); initiative L2 — selection | доказать оба маршрута candidate-bound |

**Итог:** кластер — test-only proof с условным минимальным фиксом, если тест вскроет реальный
дефект в L1. Новых контрактов, порогов, промптов и второго allocator'а нет.

## 2. Строки и acceptance (наблюдаемый результат)

| Строка | Сценарий | Наблюдаемо |
|---|---|---|
| `UR-10` | Live L1 с окном >20 строк и длинными строками; L2 direct/initiative | Ни одна строка не отброшена из-за `L1_WINDOW_MESSAGES`; длинные строки не режутся на 200; отсечка только по бюджету стадии. L2 payload собран из selection, не из пред-усечённого окна |
| `UR-10.0` | Активный маршрут vs legacy | На активном: полный текст вопроса (например, 3000–5000 символов) без 800-капа; нет фиксированного `max_tokens=700`; initiative render без `12`. Legacy `preallocated=False` по-прежнему применяет старые капы и не влияет на новый путь (compat) |
| `UR-10.2` | `build_l1_context(preallocated=True)` | Принимает уже отобранное окно, полный P0 current/reply (в пределах платформенного 4096), reply-маркеры с id, рассчитанный бюджет; второй semantic cut отсутствует. Длинный reply >4096 остаётся pre-existing NB (UR11A-R1-NB3), в acceptance не входит |
| `UR-10.5` | `resolve_l1_context_budget` на live slot | Бюджет = реальное окно L1-модели через `model_capacity` + `auto_budget direct.l1`; при fallback-модели берётся минимум двух бюджетов (`source=model_window_fallback`), итог ≤ available; dedicated slot виден в meta/call site; не «случайный хвост 20×200» |

## 3. Write scope

- **Новый тест (основной объём):** `tests/test_ur_10_no_pre_truncation.py`.
  - Live L1 harness (`_make_service`/реальный `build_l1_context`), без подмены кода под тестом;
    допустимы FakeMemory/FakeLLM/transport-заглушки.
  - Legacy-ветка `preallocated=False` — отдельные тесты на сохранение 20/200 (compat).
  - `resolve_l1_context_budget` — детерминированно, без сети (локальный резолв/dedicated meta).
  - Initiative L2 — проверка, что окно идёт через selection и рендер без 12/200.
  - Falsification: если вернуть старый cap/`12`/фиксированный `max_tokens` в тестовом окружении
    (monkeypatch только на границе), тест обязан упасть.
- **Условный продуктовый фикс** только при доказанном дефекте:
  `services/direct_l1.py` (legacy/cap-поведение) и **только L1-сайты**
  `services/direct_chat_service.py` (например, `_l1_reply_block`, `build_l1_context` args).
- **Нельзя трогать:** `services/direct_execution.py`, `services/llm_client.py` (scope UR-11b),
  `services/param_catalog.py`, `web/**`, `config/settings.py` (удаление legacy-настройки — UR-12/21),
  `database.py`/DDL, миграции, промпты, пороги, второй allocator; `progress_scope.json`,
  `workflow_state.md`, `plans/current_task.md`.

## 4. Зависимости и serialization

- **Семантические:** UR-C-1 (L1 selected window) + UR-11a (single budget/guard) + 2b (L2
  selection) — все закрыты/связаны. Блокеров нет.
- **Serialization: строго после UR-11b candidate, не параллельно.** Причины:
  1. UR-11b пишет в той же ветке `fix/ur-c-2-context-selection` (один writer на ветку);
  2. UR-11b меняет `direct_chat_service.py` (fallback/Writer-пути) — тот же файл, который
     UR-10 может затронуть на L1-сайтах;
  3. binding UR-10 должен привязываться к tip, включающему UR-11b, иначе два конкурирующих
     кандидата и повторная привязка.
- Если Orchestrator хочет ускорить: допустима **read-only prep lane** (черновик тестов без
  коммита и без правок продукта) от `7b370e7b4`; writer-старт — после фиксации UR-11b candidate.
- `UR-C-CLOCK`, UI и `param_catalog` в кластере не участвуют. DDL/ACL нет.

## 5. Риски и честные ограничения

| Риск | Мера |
|---|---|
| «Доказать» через monkeypatch кода под тестом | Подменять только внешние зависимости; сам `build_l1_context`/live-сайт — реальный |
| Принять legacy-константы за живой cap (или наоборот) | Отдельные тесты для `preallocated=True/False`; acceptance проверяет active route |
| 800-настройка осталась в config/param_catalog | Это legacy/UR-21; UR-10 доказывает только отсутствие cap на semantic path, не удаление настройки |
| Reply >4096 pre-clip (UR11A-R1-NB3) | вне acceptance UR-10.2; отмечается как pre-existing NB, не расширяем |
| Тест вскроет реальный дефект | Минимальный фикс только в `direct_l1.py`/L1-сайтах; при необходимости менять конфиг/UI/Writer — **stop** и отчёт |
| Два writer'а на ветке | Жёсткое правило: старт после коммита UR-11b |

## 6. Блокеры vs RFL

- **Блокеры кластера:** только serialization с UR-11b (не семантический).
- **RFL/backlog, не блокеры:** `UR11-RFL-01` (L1 — отдельная проекция; UR-04.3),
  `UR11-RFL-02/03/05`, `UR11A-R1-NB2/3/4`, `URC2B-R2-NB-02/03`, `URC3-*` — без изменений.
- **Release-гейт** остаётся красным: 30 PENDING UR-C после успеха + dependency UR-A.
- Новых гейтов/очередей нет; owner QA не назначается; whole UR-C не закрывается.

## 7. Альтернативы (почему не сейчас)

| Кластер | Строк | Причина отказа сейчас |
|---|---|---|
| `UR-12.*` + `UR-21.*` | 5 + 14 | effective-config/UI: `param_catalog.py`/`web/**` — отдельный writer UR-F/Playwright; `CHAT_CONTEXT_FILL_RATIO` removal — контракт настроек |
| `UR-13/13.1/13.4/13.8` + `BAN-03` | 5 | 13.4 — proof факт-конвейера (joke/roleplay ≠ факт), 13.8/BAN-03 — масштаб/пагинация; продуктовые изменения, отдельный intake |
| `UR-23.6/23.8` | 2 | `pending_reason` устарел после 2b; нужен re-triage и, вероятно, поведение self-repeat/ledger |
| `UR-RES-03`/`UR-09.9` | 2 | частично покрыты UR-11a (единый owner) и снятием 800/max700; возможен малый re-triage, но UR-10 закрывает 4 PARTIAL и все partial-строки сразу |

## 8. Готовый Builder prompt (черновик)

> Роль: Builder. Инкремент **UR-10 proof** строго после UR-11b candidate (base = UR-11b tip;
> сейчас `7b370e7b4`, ветка `fix/ur-c-2-context-selection`), один writer.
> Сделай test-only закрытие `UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5`: новый
> `tests/test_ur_10_no_pre_truncation.py` с live L1 (>20 строк, длинные строки), legacy
> `preallocated=False`, initiative L2 selection/рендер без 12/200, `resolve_l1_context_budget`
> (минимум slot/fallback, ≤ available), отсутствие 800/700 на semantic path. Каждый тест
> falsifiable; без подмены кода под тестом. Продукт меняй только при доказанном дефекте и
> только в `services/direct_l1.py`/L1-сайтах `direct_chat_service.py`. Запрещено:
> `direct_execution.py`, `llm_client.py`, `param_catalog.py`, `web/**`, `config/settings.py`,
> DDL, промпты/пороги, второй allocator, owner QA.
> DoD: новые тесты зелёные; 327/89/59/161/21/live 10/UR-C-3 15/UR-11a 12 зелёные;
> `py_compile`/`diff --check` 0; evidence `evidence/ur-10/builder-2026-11-24.md`.
> Если фикс требует конфиг/UI/Writer-контракта — **stop** и отчёт.
