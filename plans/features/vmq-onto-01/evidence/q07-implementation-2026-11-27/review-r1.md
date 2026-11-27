# Q-07 (VMQ-Q0) — независимое ревью r1

**Роль:** Reviewer (adversarial, read-only: без правок продукта/тестов, без деплоя, без рестарта, без production-записей).
**Дата:** 2026-11-27.
**Кандидат:** `c7e6e95a397ed65def82a6220059a3c1f23a09d1` (`feat/vmq-q07-field-stats`), база `aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9` (2.58.255).
**Контракт:** `plans/features/vmq-onto-01/evidence/q-07-contract-2026-11-27.md`, sha256 `6beab458aee7ec2357ec710cd08650e35f629e0cc72f2c1cfb796d661c3c0688` (проверен).
**Builder evidence:** `.../q07-implementation-2026-11-27/index.md`, sha256 `a907c20a24fb0fa97470579f372bc4bb4384762c4835a5f00eff2141f3f53999` (проверен); `.../evidence/vmq-q0/null-calibration.json`, sha256 `fedbafc3cf79da2b22a29ca1e27dca408e12e48a5cdd324fd5aeb64a46b1a5d8` (7414 B, проверен).
**Reviewer session:** `ses_de4cd80caffeSVQWsXMoxMgMra`.

## Вердикт

```json
{
  "verdict": "APPROVED_FOR_RELEASE",
  "candidate": "c7e6e95a3",
  "base": "aa4e9098a",
  "contract_sha256": "6beab458aee7ec2357ec710cd08650e35f629e0cc72f2c1cfb796d661c3c0688",
  "blocking": [],
  "backlog_only": [
    {"id": "Q07-BL-01", "class": "BACKLOG_ONLY",
     "where": "services/status_service.py:568-591; web/app.js:16906-16938; web/api/routes.py:4322-4326",
     "what": "scope=restricted отдаёт ready:true с нулевыми счётчиками, UI печатает «Наблюдений 0 · ячеек 0 · карт 0» и «Нет наблюдений в окне», хотя журнал намеренно не читался. Достижимо для любого валидного TMA-юзера без X-Chat-Id и без global-admin. Совпадает с существующей конвенцией recent_draws («Решений… пока нет»), контракт требует только scope=restricted/ref=null, поэтому не блокер; позже — отдельное состояние «нет доступа».",
     "evidence": "мой probe: StatusService.random_source_snapshot(chat_id=None, is_global_admin=False) → field.scope=restricted, maps=0, primary.observations=0, ready=true"},
    {"id": "Q07-BL-02", "class": "BACKLOG_ONLY",
     "where": "services/mca_random_source.py:7169-7240 (null_thresholds), :7301-7314",
     "what": "Порог — одна выборка квантиля на 1000 реплик; из-за целой z-сетки она прыгает на дискретный шаг. M=50,N=500: 3/12 сидов дают 3.8333 вместо сошедшихся 4.1527; M=10,N=100: 2/12 сидов дают 3.6667 (выше полосы T7 3.6). Для таких карт номинальный хвост 1% слегка анти-консервативен. В payload честно отдаются null_sims=1000 и фактический null_quantile; в артефакте есть 20 000-репличный референс. Контракт фиксирует sims=1000, поэтому не блокер; отдельным решением можно поднять sims или отдавать сошедшийся референс.",
     "evidence": "12 сидов на M=50,N=500: [3.8333,3.8333,3.8333,3.8365,4.1527×7,4.1559]; независимый MC 30k реплик → 4.1527"},
    {"id": "Q07-BL-03", "class": "BACKLOG_ONLY",
     "where": "plans/features/vmq-onto-01/evidence/q07-implementation-2026-11-27/index.md:91-96,192-205",
     "what": "Смежный набор описан категориями, а не списком 17 путей; число «251 passed» не воспроизводится дословно. Моя независимая реконструкция даёт 7 failed / 281 passed с ТЕМ ЖЕ набором из 7 node id на кандидате и базе — существо claim подтверждено, точная цифра нет.",
     "evidence": "q07-cand-adjacent.txt / q07-base-adjacent.txt (см. §7)"},
    {"id": "Q07-BL-04", "class": "BACKLOG_ONLY",
     "where": "web/index.html:17344-17348 vs :17395-17401",
     "what": "В одном блоке соседствуют «окно 24 ч» (заголовок механизмов) и «окно 30 дней» (новый абзац). Так предписано контрактом (§6), данные не противоречат, но читаемость можно улучшить подписью «журнал draw · 30 дней».",
     "evidence": "скриншоты §8"},
    {"id": "Q07-BL-05", "class": "BACKLOG_ONLY",
     "where": "services/mca_random_source.py:7278-7281",
     "what": "classify_field(observed=<list>) выравнивает позиционно по порядку переданных cells; shipped-путь всегда передаёт dict, но для будущих вызывающих это неявная ловушка. Не влияет на кандидата.",
     "evidence": "чтение кода; T1 использует dict"},
    {"id": "Q07-BL-06", "class": "BACKLOG_ONLY",
     "where": "master d5bb865cd vs candidate c7e6e95a3",
     "what": "Evidence расщеплено по линиям: index.md/shots/ui-result.json/harness — в master (divergent от прода), null-calibration.json — только в кандидате. При мерже/релизе нужно сохранить обе части по одному пути.",
     "evidence": "git cat-file -e: JSON отсутствует в d5bb865cd, index.md отсутствует в c7e6e95a3"},
    {"id": "Q07-BL-07", "class": "BACKLOG_ONLY",
     "where": "tests/test_mca23_planned_vs_actual.py:42,499",
     "what": "Устаревший дубль пина ROUTES_SHA256_F11 (453e17f8…) не совпадает с реальными байтами и валит test_routes_pin_untouched ОДИНАКОВО на базе и кандидате; канонический пин tests/test_round1025_f8_registry.py:103 (6b5391e5…) совпадает. Пре-существующее, не регрессия.",
     "evidence": "см. §6"},
    {"id": "Q07-BL-08", "class": "BACKLOG_ONLY",
     "where": "services/mca_random_source.py:7354-7380",
     "what": "Строки с purpose ∈ INTERNAL_PURPOSES исключаются в SQL и не попадают в records.skipped_*; машиночитаемый контракт требует счётчиков только для дублей/усечённых/битых строк, поэтому формально ок, но аудируемость исключённых внутренних строк нулевая (в payload нет их числа).",
     "evidence": "field_rows_from_journal SQL; T8"}
  ],
  "checks": {
    "contract_compliance": "PASS",
    "stats_recomputation": "PASS (independent MC: 3.3333 / 4.1527; contract converged 3.33 / 4.15)",
    "artifact_thresholds": "3.3333 (M=10,N=100), 3.8333 (M=50,N=500) reproduced byte-exactly from the shipped function; converged 20k: 3.3333 / 4.1527 reproduced",
    "tests": "10/10 passed in 7.23 s (candidate c7e6e95a3)",
    "mutations": {"M1_per_cell_2_58": "T6 failed (also T7 in my probe variant)", "M2_drop_min_expected": "T4+T5 failed", "M3_non_canonical_cells": "T1 failed"},
    "readonly": "sqlite file + WAL byte-identical before/after field_snapshot; no write_transaction, no provider getters (T9 + my probe)",
    "base_red_parity": "identical: 7 failed / 281 passed, same 7 node ids on c7e6e95a3 and aa4e9098a",
    "write_scope": "exactly 6 paths, +1290/-2, no requirements map/prompts/settings/schema/mca_events/routes",
    "routes_pin": "web/api/routes.py sha256 6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30 — identical on base and candidate; canonical pin matches",
    "endpoint": "additive random.field inside existing /api/status.random; fail-open verified; no new route/poller",
    "ui": "Playwright 6 states × 1440/390 all state_ok, no overflow, mechanisms preserved, field after mechanisms, 0 console errors; Browser Use (real Brave + CDP 390) visually clean; unavailable shows no numbers",
    "parks": "none violates the row's acceptance (type:test, live_required:false)"
  },
  "reviewer_session": "ses_de4cd80caffeSVQWsXMoxMgMra"
}
```

Блокирующих findings нет. Ниже — фактическая проверка, а не пересказ Builder evidence.

## 1. Что именно ревьюилось

- Кандидат `c7e6e95a3`: `git diff --stat aa4e9098a..HEAD` → ровно 6 путей, `1290 insertions(+), 2 deletions(-)`; рабочее дерево worktree чистое.
- `services/mca_random_source.py`: `field_snapshot` (`:6846`), `ref = ordered[selected]` (`:6884`), `FIELD_POLICY` (`:7049`), `canonical_cells` (`:7085`), `map_fingerprint` (`:7104`), `_field_row_cells` (`:7116`), `_field_row_selection` (`:7143`), `null_thresholds` (`:7169`), `classify_field` (`:7262`), `field_rows_from_journal` (`:7354`).
- `services/status_service.py`: `_field_block` (`:550`), вызов из `random_source_snapshot` (`:716`), деградация в `unavailable` (`:726-733`), ветка disabled.
- `web/app.js`: `quantumAnalytics` (`:13090-13119`), `_quantumFieldView` (`:16897`). `web/index.html`: `data-quantum-field` (`:17395-17401`) внутри `data-quantum-analytics`, после механизмов.
- `tests/test_q07_field_stats.py` (470 строк), `null-calibration.json` (254 строки).

## 2. Контракт: карта, гейт, таксономия, read-only

Проверено по коду и тестам:

- `cells = tuple(sorted(set(refs)))`; `map_fingerprint` сам сортирует и хеширует `{"v": FIELD_POLICY, "cells": [...]}`, не использует `created_at`/`draw_id`/`chat_id`/порядок строк. Группировка журнала — по fingerprint. T1 гоняет две реальные SQLite-базы (обратный порядок пула, другой `created_at`/`chat_id`, обратная вставка) и требует равенства `primary` целиком; мой прогон подтвердил.
- `selected_id` — индекс в СОХРАНЁННОМ `candidates_json` (`ref = ordered[selected]`, `:6884`); канонизируется только карта. Аналогичных «счётчиков по каноническому индексу» в новом разделе нет (проверил `enumerate`/`[selected]`/`sorted(` по всему разделу).
- `expected_i = N/M`, z и порог считаются только при `min(expected) >= 5`; иначе `insufficient_history` + `anomaly_kind=none`, калибровка не вызывается (T4 monkeypatch-ит `null_thresholds` в `AssertionError`).
- `N = 0` → `no_data`, `none`, `anomaly_score=null`, `null_quantile=null`; `M < 2` → `baseline_uncalibrated`; исключение/`sims=0` в калибровке → `baseline_uncalibrated` (T2/T3).
- `void` возможен только по ячейке из карты (все ячейки прошли гейт `expected>=5`), `observed < expected`; `attractor` — обратный знак; `power` — ≥2 ячеек, направление по сильнейшей; порог из max-statistic. `blind` = `T <= t`.
- Write/провайдеры: `field_rows_from_journal` — один `SELECT` через существующее `store._db.db` (та же схема доступа, что у соседних методов `RandomStore`, `:3309`, `:3540`); `field_snapshot` не вызывает `write_transaction` и `_get_*client`. Мой независимый probe: sha256 файла SQLite И WAL до/после вызова идентичны; повторный вызов даёт идентичный `primary`.
- Влияния на решения нет: единственный потребитель слоя — `status_service._field_block` (grep по `field_snapshot|classify_field|map_fingerprint`).

## 3. Статистическая честность (pillar 2)

Своя независимая реализация (не код кандидата), мультиномиальные выборки, локальный PRNG:

```
M=10 N=100 reps=40000  → linear99 = 3.3333 (nearest 3.3333, p98 3.0000)
M=50 N=500 reps=30000  → linear99 = 4.1527 (nearest 4.1527, p98 3.8333)
```

Функция кандидата на fingerprint из артефакта:

```
M=10 N=100 fp=d7d3bd805b086c47: t1000=3.3333  t20000=3.3333
M=50 N=500 fp=2fa96fb53afb39a6: t1000=3.8333  t20000=4.1527
M=3  N=20  fp=3e87e2592079c073: t1000=2.6879  t20000=3.0042
```

То есть: сошедшиеся значения воспроизводят контрольную таблицу контракта (3.00 / 3.18 / 3.33 / 3.67 / 4.15), а одиночный прогон на 1000 реплик — одна выборка квантиля. Причина расхождения не «шум вообще», а дискретность: при `M=50,N=500` z-сетка имеет шаг ≈0.32 (3.8333 = obs 22, 4.1527 = obs 23), поэтому 99-й процентиль прыгает на целый шаг. Проверил разброс по 12 разным fingerprint: `[3.8333×3, 3.8365, 4.1527×7, 4.1559]`; для `M=10,N=100`: `[3.3333×8, 3.3367×2, 3.6667×2]`.

**Суждение.** Признание Builder корректно и не вводит в заблуждение: payload отдаёт фактическое число реплик (`null_sims=1000`) и фактический порог (`null_quantile`), артефакт рядом публикует 20 000-репличный референс и прямо пишет, что таблица §3 — сошедшийся квантиль. Материально не выполненных пунктов контракта нет: метод (max-statistic, сид `sha256(fp|N|M|policy)[:16]`, только `random.Random(seed).random()`, линейная интерполяция), `sims=1000`, `alpha=0.99`, `min_expected=5` соблюдены; жёсткая полоса T7 `[3.0,3.6]` для `M=10,N=100` выполнена на реальном fingerprint карты. Остаточный риск (один дискретный шаг вниз ≈ 3.833 вместо 4.153) зафиксирован как Q07-BL-02, не блокер.

## 4. Фальсификация (pillar 3)

Тесты читал целиком; проверял именно дискриминирующие утверждения, не тавтологии:

- T1: равенство `cells/fingerprint/primary` между двумя БД + прямое равенство `canonical_cells(asc) == canonical_cells(reversed+dup)`.
- T6: порог ∈ [3.0,3.6], `max z = t−0.25` лежит в (2.58, t) и обязан дать `blind`; затем `z=+5` обязан дать `attractor` (тест не «всё blind»).
- T7: 200 независимых равномерных прогонов (каждый со своим fingerprint ⇒ свой сид), ≤6 ложных; монотонность по среднему 8 сидов; репро после очистки кэша.
- T8: `rows = used + skipped_unmappable + skipped_malformed + skipped_no_selection`, `N=30`, `cells=5` (синтетические индексы не добавлены).
- T9: 5000 строк, `others=4`, `top_cells≤3`, `write_transaction`/`emit_mca_event`/провайдеры запрещены, p95<0.5 c.
- T10: сбой `field_snapshot` → ровно `{"ready": false, "state": "unavailable"}`, остальные поля `random` совпадают с исправным ответом.

Мутации прогнал сам, без правки репозитория (pytest-плагин из temp, семантика та же, что в `harness/mutate_q07.py`):

```
M1 (порог жёстко 2.58 вместо max-statistic из калибровки): 2 failed
   FAILED ...::test_multiple_comparisons_not_per_cell
   FAILED ...::test_null_baseline_property        (мой вариант плагина подменяет саму калибровку)
M2 (снят гейт expected>=5 через __kwdefaults__):          2 failed
   FAILED ...::test_small_expected_not_anomaly
   FAILED ...::test_void_requires_eligible_cell_with_data
M3 (canonical_cells без сортировки/дедупа):                1 failed
   FAILED ...::test_map_fingerprint_order_independent
```

M1 убивает T6 (главный дискриминатор); T7 в моём варианте падает дополнительно из-за подмены функции калибровки — это не слабость теста. M2/M3 — как заявлено.

## 5. Заявленный дефект `selected_id` и подобное

Финальный код: `ref = ordered[selected]`, где `ordered` — распарсенный в исходном порядке `candidates_json`; канонизация применяется только к карте. Проверил и арифметически, что класс дефекта действительно различается:

```
correct == ascending: True
buggy   == ascending: False   (top_cells: ep:000 observed 5 vs 30)
```

То есть если маппить по отсортированной карте, T1 падает на `primary` — защита реальна. Исторический факт «T1 поймал дефект до коммита» по одному коммиту не проверяем (нет промежуточного состояния) — это ограничение, а не подтверждение истории; важен финальный инвариант. Других мест, где счётчики индексируются каноническим номером, в разделе нет; `classify_field(observed=list)` — позиционный zip (Q07-BL-05), продуктом не используется.

## 6. Write scope и пины

```
git diff --numstat aa4e9098a..HEAD
254 0  plans/features/vmq-onto-01/evidence/vmq-q0/null-calibration.json
426 0  services/mca_random_source.py
61  0  services/status_service.py
470 0  tests/test_q07_field_stats.py
66  2  web/app.js
13  0  web/index.html
```

Ровно 6 путей; requirements map, prompts/settings/schema/migrations, `mca_events`, `mca_gates`, `web/api/routes.py` не тронуты (grep по diff — пусто).

`ROUTES_SHA256_F11`: реальные байты `web/api/routes.py` = `6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30`; идентичны на базе и кандидате; канонический пин `tests/test_round1025_f8_registry.py:103` совпадает. Устаревший дубль в `tests/test_mca23_planned_vs_actual.py:42` (`453e17f8…`) не совпадает, но `test_routes_pin_untouched` падает ОДИНАКОВО на базе и кандидате (1 failed / 52 passed в обоих прогонах) — пре-существующее (Q07-BL-07).

## 7. Base-red parity

Список 17 файлов восстановлен по категориям артефакта (mca10a a–e + js, mca10b a–d, status_service, status_section_ui_merge, asap8 status ui, evol001_005 status_widgets, webapp parity, webapp deps, asap5 random bootstrap). Один и тот же прогон на кандидате и на `aa4e9098a` (detached worktree, clean):

Кандидат `c7e6e95a3`: `7 failed, 281 passed in 25.90s`.
База `aa4e9098a`:     `7 failed, 281 passed in 29.13s`.
Идентичные node id:

```
tests/test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only
tests/test_status_section_ui_merge_round1019.py::TestStatusSectionMerge::test_mode_version_line_removed
tests/test_evol001_005_status_widgets.py::TestSharedRowSystem::test_four_viewports_share_one_scheme
tests/test_evol001_005_status_widgets.py::TestSharedRowSystem::test_rows_are_whole_clickable_buttons
tests/test_evol001_005_status_widgets.py::TestRealMarkupRowGeometry::test_facts_live_inside_the_single_widget
tests/test_evol001_005_status_widgets.py::TestRealMarkupRowGeometry::test_all_sections_share_one_track_wrapper
tests/test_evol001_005_status_widgets.py::TestRecordModal::test_fields_and_distinct_dates
```

Существо claim («7 base-red, тот же набор, регрессии нет») подтверждено. Точная цифра `251 passed` из артефакта не воспроизводится: список 17 путей не записан, и моя реконструкция содержит на 30 тестов больше (Q07-BL-03, evidence precision — не влияет на продукт).

## 8. Endpoint и UI

Endpoint: `GET /api/status` (без нового маршрута) → `build_snapshot` (`services/status_service.py:1351`) → `random_source_snapshot` → `_field_block`. Ветки `disabled`/`unavailable` тоже несут `field: {ready:false, state:"unavailable"}`; ошибка чтения ловится локально, остальной статус не меняется (T10 + чтение кода).

Playwright (мой прогон харнесса из temp на реальных `index.html`/`app.js` кандидата, stub API, payload-ы сгенерированы самим кандидатом): 6 состояний × 1440/390 — `state_ok=true` для всех, контейнер на месте, `scrollWidth-innerWidth <= 0`, `mechanisms=2`, `field_after_mechanisms=true`, console/pageerror = 0. Тексты:

- ok_blind: «Наблюдений 100 · ячеек 10 · карт 1 | Состояние: норма · порог нулевой модели 3.337 · аномалий 0»
- ok_anomaly: «…| Аномалия: разрежение (void) · сильнейшая ячейка ep:000 | отклонение 7.454 при пороге 3.281 · аномалий за порогом: 1»
- insufficient_history / baseline_uncalibrated / no_data / unavailable — как в контракте, без процентов и «силы».

Browser Use (независимо от Playwright):
- реальный Brave (browse MCP), десктоп 1578 px, состояние ok_anomaly — текст совпал байт-в-байт с payload, 2 механизма, горизонтального переполнения нет (`scrollWidth-innerWidth = -15`); скриншот блока просмотрел лично: иерархия и плотность как у соседних механизмов, обрезки нет;
- отдельный headless Brave по CDP, `Emulation.setDeviceMetricsOverride 390×844`: ok_anomaly — переполнение 0, 2 механизма; `unavailable` — в блоке только «Поле допустимых фокусов · окно 30 дней» и «Поле недоступно — данные журнала не прочитаны», счётчиков нет (`includes('Наблюдений') = false`).

Видимый дефект «число из непрочитанного источника» есть только в `restricted` (Q07-BL-01, §9): нули при намеренно не прочитанном журнале; в базовом `recent_draws` та же конвенция («пока нет»), контракт требует лишь `scope=restricted`/`ref=null`.

## 9. Судьба парков

| Парк из §10 контракта | Вердикт |
| --- | --- |
| реальные attractor/void/power на прод-объёме | acceptance строки `type:test`, `live_required:false`; `no_data`/`insufficient_history` — честный штатный исход; не блокер |
| семантические ячейки (тема×период) | UI-01/§6.5; математика от ключа не зависит; не блокер |
| k из M без возвращения | смоделировано независимыми выборками; консервативно из-за гейта; заявлено; не блокер |
| шум 1000 реплик | подтверждён и количественно измерен (§3); payload честен; Q07-BL-02, не блокер |
| влияние на решения (Q-09/I-05/I-06) | слой не вызывается из решений (grep), только status; не блокер |
| живой прод-рендер | прод не деплоился; рендер проверен на реальных байтах кандидата (Playwright + Browser Use); пост-деплойный пункт §7.4 остаётся обязательным |
| bump версии | релизный шаг, не входит в write scope; ок |

Ни один парк не нарушает acceptance строки.

## 10. Ограничения доказательств

1. Прод не деплоился и не рендерился (не требуется: строка test-type), поэтому «живое» поведение `/api/status` на production-объёме не проверено; пост-деплойная проверка §7.4 остаётся.
2. HTTP-уровень `/api/status` не дёргался: проверены `build_snapshot`-путь по коду и `random_source_snapshot` тестом T10; сериализация блока — обычный dict.
3. UI-харнесс использует stub API; проверены реальные `index.html`/`app.js`, но не реальная авторизация Mini App.
4. Историю «T1 поймал дефект до коммита» одним коммитом подтвердить нельзя; проверен финальный инвариант и дискриминация T1.
5. Мой независимый MC — своя реализация с другими сидами: подтверждает распределение, а не байт-совпадение с кодом кандидата (совпадение с артефактом проверено отдельным вызовом функции).
6. Смежные прогоны и мутации выполнены на этой машине (Python 3.12 venv, SQLite), без прода.

## 11. Гигиена

- Продуктовые/тестовые файлы не менялись; в candidate worktree `git status --porcelain` пуст; в каноническом корне моих изменений нет.
- Временные скрипты, stub-сервер, скриншоты и профиль headless-браузера лежали в `%TEMP%\opencode` и удалены; порты 8877/9222 освобождены; вкладка browse закрыта; чужие артефакты не тронуты.
- Единственный добавленный файл — этот артефакт.
