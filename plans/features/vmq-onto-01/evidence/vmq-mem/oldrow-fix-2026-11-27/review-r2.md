# P-OLDROW — точечное ревью r2 после F1/F2 (Reviewer, 2026-11-28)

Кандидат: `77350314752882da1c718e20fa14d5484c42adb2` (`fix/vmq-oldrow`),
родитель `e1c70d58f`; база `9516c912554bb1062f62a63b6689f418c1cb5425`.
Контракт: `selector-rootcause-2026-11-27.md`, sha256
`bcce78bb31cec83f703031270af3a52ec2eb30a9a7421e726e45f0297b2e50fc` — совпал.
Corrective evidence: `corrective-f1-2026-11-27.md`, sha256
`daaffa93bbc6e5c5b12c075668eb4e6ac887fee8ddd9442a7b9a919dc9ce9793` — совпал;
`raw/corrective/MANIFEST.sha256` — 12/12 фактически совпали.

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION.** F1 и F2 закрыты; блокирующих
находок нет. F3/F4 остаются backlog и не переоткрываются.

## 1. Что изменено

`git diff e1c70d58f 773503147` — только `services/direct_chat_service.py`
(+30/−7) и `tests/test_vmq_oldrow_person_delivery.py` (+73/−10);
`services/mca_retrieval_context.py` в corrective не менялся.

F1: для `subject_scope and not replace_allowed` базовый `rows` передаётся в
`_rag_append_period_rows` без trim, capacity = `limit + budget` (`budget` =
`limit//5`); добавлены `base_rows_dropped` и `subject_scope_no_replace`.
Ветка `else` (historical/plan/tiny) сохраняет прежнее замещение хвоста.

F2: `_completed_years()` = `range(current_year-3, current_year)`; сид
`_seed_author_years` и ожидания теста относительны текущего года; добавлен
`test_subject_window_uses_reader_default_window`.

## 2. Фактические прогоны

- `tests/test_vmq_oldrow_person_delivery.py`: **19 passed**.
- Затронутые 11 наборов: **211 passed / 4 failed**; это те же 4
  предсуществующих (проверены по node id на базе ранее):
  1. `test_vmq_mem_slice_b::...::test_quota_is_bounded_by_slots_and_never_adds_current_year`
  2. `test_mem_time_l1_scope::...::test_historical_plan_rebuilds_block_with_plan_scope`
  3. `test_mem_time_l1_scope::...::test_operative_plan_narrows_block`
  4. `test_mem_time_l1_scope::...::test_t16_research_plan_rebuilds_rag_block`
- `test_vmq_mem_slice_d::TestCurrentStatePaths::test_a1p_historical_vs_auto` —
  **1 passed**; состав `2026:8 + 2024:1 + 2023:1` не тронут.
- Дополнительно: `test_direct_chat` + `test_ur_c_3_real_fts` — **171 passed**;
  unified/retrieval-набор — **245 passed** (pytest exit 1 только из-за
  предупреждения `closed 6 leaked aiosqlite connection(s)`, не из-за теста).

## 3. F1 — база не замещается

Независимо воспроизведена фикстура: 10 базовых `8000..8009`, 3 strict 2026 +
2 soft old, `auto`, `subject_scope`, `limit=10`, `period_slots=2`.

| | delivered ids | missing base |
|---|---|---|
| prev `e1c70d58f` (по evidence/ревью r1) | `[8000..8007, 9100, 9201]` | 8008, 8009 |
| fixed `773503147` (мой прогон) | `[8000..8009, 9100, 9201]` | нет |

`base_rows_dropped=0`, `subject_scope_no_replace=1`, `reserved_old=1`,
`replace_allowed=0`, `breadth_used=2`. Длина 12 = 10 base + 2 period slots;
`historical_quota=0`, `multi_year_quota=0`, `per_year`/`limit` не подняты.

F1-REVERT (возврат прежнего trim) независимо убивает
`test_subject_scope_does_not_drop_base_tail` и
`test_auto_person_reaches_old_row_without_replacing_base` — оба теста теперь
проверяют весь базовый префикс, а не только `rows[0]`.

Ветка замещения не тронута: `test_a1p_historical_vs_auto` проходит с
`2026:8 + 2024:1 + 2023:1`; в `historical` `base_rows_dropped=0` на реальном
снимке (base 5/5 сохранён).

## 4. F2 — календарный тест

Сид и ожидание используют `current_year`:
`_completed_years() = range(current-3, current)`. Новый
`test_subject_window_uses_reader_default_window` сравнивает
`_author_window_bounds` с `year_time_bounds(current-3)[0]` и
`year_time_bounds(current-1)[1]`, а при отсутствии субъекта ожидает `None`.
Тест `test_subject_window_is_bounded_and_multi_year` ожидает
`set(_completed_years())`. Жёстких 2023–2025 больше нет.

## 5. Мутации (независимо, 9)

Все 9 убиты:

| ID | Killer |
|---|---|
| M1 — убрать R1 | `test_three_strict_plus_two_soft_reserves_exactly_one` |
| **M2-R1** — R1 `>=2` → `>=1` | `test_single_soft_row_does_not_reserve` |
| **F1-REVERT** — вернуть trim | `test_subject_scope_does_not_drop_base_tail` + `test_auto_person_reaches...` |
| M3 — R1 для operative | `test_t6_operative_keeps_only_current_year` |
| M4a — append вместо replace | `test_three_strict...` |
| M5 — атрибутировать безымянные | `test_unattributed_old_row_is_not_attributed` |
| M7 — author_window для current | `test_operative_current_state_has_no_author_window` |
| M8a — снять bound | `test_subject_window_is_bounded_and_multi_year` |
| M8b — снять приоритет originals | `test_originals_put_author_window_first` |

## 6. Реальный снимок (read-only, sha256 до/после совпал)

Снимок `450604f1…a89e`, чат `-1002661910336`; base `9516c9125` и fixed
`773503147` прогнаны на одном снимке. Векторной ноги нет (`memory=None`);
для базового среза использован тот же измерительный override `vector+lexical`,
что и в corrective (продуктовый код не меняется).

| вход | base | fixed |
|---|---|---|
| P1 `auto` «что сейчас» | 7 строк, 2026, `author_window` нет | 7 строк, 2026, `author_window=0`, `reserved_old=0`, base 5/5 |
| P1 `operative` «что сейчас» | 5 строк, 2026 | 5 строк, 2026, base 5/5 |
| A1 `historical` | 7 строк, 2026:7 | 7 строк, **2025:1 + 2026:6**, `reserved_old=1`, base 5/5, `base_rows_dropped=0` |
| P1 `auto` (вопрос о человеке) | 7 строк | 6 строк; base 5/5 сохранён, `base_rows_dropped=0`, `subject_scope_no_replace=1`, `author_window=1` |

Контроль через периодный entrypoint: P1 auto/operative «что сейчас» —
2026-only, `author_window=0`, `reserved_old=0`; P2/P3 то же. Старая строка A1
(2025) доставлена, база не потеряна. `base_rows_dropped=0`.

### Наблюдение (BACKLOG_ONLY, не блокер)

P1 `auto` для вопроса о человеке: base отдаёт 7 строк (5 base + профильные
44445/44443), fixed — 6 (5 base + периодная 32945); базовые 5/5 сохранены.
Это не F1 (базовый хвост не потерян) и воспроизводится ещё на `e1c70d58f`:
ветка `subject_scope` не вызывает `_rag_append_profile_rows` для свободных
слотов. Если владелец требует полного паритета P1 person-auto с базой, это
отдельная задача; в границах F1/F2 не блокирует. F3/F4 не переоткрываются.

## 7. Требования (row-level)

| ID | Вердикт |
|---|---|
| VMQ-TIME-01 | **PASS в границах контракта**: периодный вклад A1 0.20→0.40, P1 0→6 старых сообщений, база не потеряна; базовый top-10 может оставаться 2026 по контракту |
| VMQ-TIME-02 | **PASS для subject-bound своих сообщений**; многолетние факты о третьем лице без `subject_ref_id`/`target_user`/`speaker_author_id` остаются названным остатком |
| VMQ-MEM-07 | **PARTIAL** — `reserve_period_append` сохранён, независимого пятиклассового сравнения по-прежнему нет |
| VMQ-TIME-07 | **PARTIAL** — размеченного эталона реального архива нет, матрица 7 классов не перемерена |
| VMQ-MEM-04 | **НЕ ПЕРЕОТКРЫТ** — corrective не меняет relevance/профильный ранжир |

## 8. Ограничения

1. Векторная нога не исполнена (`memory=None`); базовый срез на снимке читался
   тем же `vector+lexical` override, что и в evidence.
2. Живой L1/Writer payload не наблюдался; `subject_ok` требует буквального
   вхождения имени в запрос, падежные формы не проверялись.
3. Один чат/снимок; multi-chat и второй Writer не проверялись.
4. F1 добавляет периодный вклад сверх `limit` (capacity `limit+budget`) —
   это ровно требуемая corrective ёмкость; downstream-потребители проверены
   наборами (211 + 4 предсуществующих; 171 + 245 дополнительно), но реальный
   полный Writer-payload не наблюдался.
5. UI/Playwright/Browser Use не применимы — серверный retrieval без
   визуального вывода.

## 9. Итог

`APPROVED_FOR_RELEASE_PREPARATION`: F1 (базовый срез сохранён целиком,
`base_rows_dropped=0`), F2 (календарно-независимый тест), A1P/operative без
регресса; 19/19 и 211/4 (те же предсуществующие), 9/9 мутаций убиты.
F3/F4 — backlog; MEM-04 не переоткрыт. Наблюдение по profile-parity P1
person-auto — backlog, не блокер.
