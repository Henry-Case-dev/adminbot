# TIME-03 natural memory - independent review r1

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, часовой пояс **+12:00** (UTC+12).
Режим: read-only по продукту/тестам/картам; единственная запись - этот артефакт.
Без SSH, без production, без деплоя, без коммита. Строки VMQ/TIME/MEM не повышаются и не помечаются VERIFIED.

```json
{
  "finding": "PF-MEM07-01 / TIME-03 natural memory",
  "verdict": "NEEDS_FIXES",
  "blocking": ["R1-BASE-EVICTION"],
  "candidate": "51da4acf400b419b0a083f5991ceac4bfd154b5f",
  "candidate_branch": "vmq/time03-natural",
  "base": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "base_version": "2.58.219",
  "diff": "18 files, +1609/-318",
  "schema": 48,
  "ddl": 0,
  "new_flags": 0,
  "app_version": "2.58.219",
  "focused_suite": {"files": 14, "collected": 327, "passed": 327, "failed": 0, "builder_report": 325},
  "mutations": {
    "M1_no_research_rebuild": "killed by T16",
    "M2_episode_age_bias": "killed by T13 (2)",
    "M3_restore_exclude_years": "killed by T1b; T12 passed (weak)",
    "M4_slots_plus_one": "killed by A1P + plan quota",
    "M5_profile_without_guard": "killed by T11 + slice_d subject",
    "M6_profile_whole_to_historical": "killed by T11",
    "M7_no_episode_refs": "killed by T15",
    "M8_seen_years_reintroduced": "killed by policy no-year + S5",
    "M9_old_year_first": "killed by period-intent fallback"
  },
  "baseline_provenance": "real code 0fce97a14, independent probe; key S1-S7 values reproduced",
  "full_suite": "independent run not completed at review cutoff; see section 6",
  "residual_limits": [
    "S1-S7 synthetic fixture, not the saved real archive",
    "full-suite 228/32 not independently classified",
    "operative <Old_Episode> selection changes globally (contract 4.1) but is not covered by an operative episode test",
    "auto V=0 ceiling retained; S4 did not test it without the ceiling"
  ]
}
```

## 1. Проверенные объекты

| Объект | Значение |
|---|---|
| Кандидат | `51da4acf4` (`vmq/time03-natural`), 5 коммитов: `c2d9aee05`, `e8be54217`, `69147c1be`, `e7b806c0f`, `51da4acf4` |
| База/деплой | `0fce97a14` (2.58.219), schema 48, DDL 0 |
| Owner direction | `plans/owner_inputs/2026-11-20-time03-natural-memory-owner-direction.md`, sha256 `10cce181...` |
| Architect contract | `plans/features/vmq-onto-01/evidence/mem07/architect-time03-natural-memory.md`, sha `b66e0b50...`, `ARCHITECT_CONTRACT_FROZEN` |
| PM mapping | `34b2496e` |
| Reviewer worktree | `WorkspaceData/worktrees/.../vmq-onto-01-review-time03-b4edbd89d1b3`, detached `51da4acf4` |
| Baseline probe worktree | `WorkspaceData/worktrees/.../vmq-onto-01-review-time03-base-b4edbd89d1b3`, detached `0fce97a14` |
| Mutation worktree | `WorkspaceData/worktrees/.../vmq-onto-01-review-time03-mut-b4edbd89d1b3`, detached `51da4acf4` |

## 2. Команды и результаты

```text
py -m pytest -q -p no:cacheprovider <12 изменённых test-файлов>  -> 300 passed
py -m pytest -q -p no:cacheprovider tests/test_mem_time_asof.py tests/test_vmq_time09_turn_coverage.py -> 27 passed
Итого 14 файлов: 327 collected / 327 passed (Builder: 325)
py -m pytest -q ... tests/test_graphrag_memory.py tests/test_memory_maintenance.py
  tests/test_mca20_temporal_round1044.py tests/test_asap8_v6_p1_d09_memory.py
  tests/test_memory_unified_retrieval.py tests/test_memory_unified_retrieval_06.py -> 309 passed
py -m pytest -q ... tests/test_direct_chat.py tests/test_mca07_retrieval_context_round1027.py
  tests/test_mca04a_provenance_round1027.py -> 270 passed
py -m pytest -q ... tests/test_evol009_memory_diagnostics.py tests/test_memory_communities_retrieval.py
  tests/test_mca22_core_round1027.py tests/test_asap8_v63_b07_temporal_factcheck.py -> 93 passed
git diff 0fce97a14..51da4acf4 --stat -> 18 files, 1609 insertions, 318 deletions
git diff ... -- services/database.py -> только SELECT; CREATE/ALTER/DROP/INSERT/UPDATE/DELETE отсутствуют
APP_VERSION = 2.58.219; новых settings/флагов/DDL нет; apinet/embeddings не менялись
```

## 3. S1-S7: baseline/candidate и провенанс

Независимый probe (не тест Builder) запущен на **реальном коде `0fce97a14`** и на кандидате
с теми же синтетическими данными/настройками, что `tests/test_mem_time_natural_scenarios.py`.
Ключевые baseline-значения фикстуры воспроизведены:

| Сценарий | Baseline `0fce97a14` (реальный код) | Candidate `51da4acf4` |
|---|---|---|
| S1 давний человек без года | `required_recall=0`, `period_rows=0`, base 10 | recall `1`, period 1 (`100`), профиль не прочитан |
| S2 неполная зацепка, direct | `required_recall=0`, `period_rows=0` | recall `1`, period 1 (`200`) |
| S2 episode | 1 эпизод, `first_ts=1688205600`, 3 строки, оба участника | те же значения (запрос message-каналы, без окна) |
| S3 хронология | `required_recall=0`, `period_rows=0`, relevance 0.8 | recall `1`, годы 2022/2024, 2 period |
| S4 текущее состояние | current `1`, old `0`, `old_valid_now=0` | current `1`, old `0`, `breadth_allowed=0` |
| S5 явный год + последовательность | `period_rows=1` (терялась вторая строка того же года), 2026 не в периоде | `period_rows=2` (`501`,`502`), 2026 не в периоде |
| S6 похожие эпизоды | 2 эпизода, `first_ts=1646391600`, correct first `1` | те же значения; регрессии нет |
| S7 нет сведений | base intact `1`, fabricated `0`, period `0`, `vector_leg=compat_not_proven` | те же; fabricated `0` |

Провенанс: baseline-значения **не рукописные** - они воспроизводятся запуском настоящего
`0fce97a14` на тех же данных. Ограничение: fixture не содержит коммитнутого generator-скрипта и
хеша прогона; `S2_direct.relevance=1.0` и `S4.basis_allowed=0` из фикстуры не воспроизводятся
как поля baseline-кода (тестами они не используются), см. R7.

## 4. Соответствие §4 контракта

| Требование §4 | Статус |
|---|---|
| `research` -> bounded post-plan добор | Да: `review=plan_act=="research"`, пересборка в `_apply_plan_memory_scope_locked` |
| `auto+answer` полный срез - база | Да: `breadth_allowed=0`, один вызов (T1) |
| `auto+answer` тонкий/пустой срез - добор | Да (T1b), но см. R1 |
| `operative` RAG-путь байт-паритет | Да: ранний возврат, тот же `("vector",)`, `_rag_period_stats={}` |
| `exclude_years` прямого пути | Удалён: `exclude_years=()`, SQL-фильтр не сужает |
| Годовая квота / old-year-first / `year in seen_years` | Удалены; `historical_quota/multi_year_quota=0`; порядок `-shared,index` |
| `limit//5` - только ресурсный предел | Да: `period_slots`, без выбора года |
| База режется на число принятых строк | Да, но R1: может обнулить весь base при accepted >= base |
| Эпизоды `("exact","lexical")`, `no_age_bias`, окно только явного года | Да |
| Эпизодные refs в EvidenceBundle | Да: `rag_block + episode_block`, тот же cap |
| Профиль `scope="whole"`, guard, без `get_author_message_periods` | Да |
| Нет freshness-множителя в `historical/auto` | Да; `operative` decay байт-паритет |
| `HIST_MIN_SLOTS` удалён | Да; обязательной доли V=0 нет |
| `auto` V=0 ceiling - временная защита | Оставлен (разрешено §4.3; S4 не доказал, что без него можно) |
| Нет нового store/router/embeddings/LLM/DDL/flags/L1 rewrite | Да |
| `apinet` не перестраивается | Да |
| Нет синтетического забывания | Да |
| Чат/ACL scope и SourceRef/Writer | Да: SQL `chat_id`, T17; refs канонические |

Владельческие принципы: нет hardcoded года/квоты/окна/доли старых фактов; выбор по смыслу/доказательствам;
старый confirmed факт не проигрывает только по дате; явный период - целевой фильтр; отсутствие сведений
честное. Единственное смысловое расширение сверх §4.2 - `multi_year` в soft-fallback (R2), не календарное.

## 5. Findings

### R1 - IN_SCOPE, High, blocking: тонкий базовый срез может быть полностью вытеснен добором

- Файл: `services/direct_chat_service.py:14934` - `keep = max(0, len(rows) - len(to_append))`.
- Условие: `usable < max(1, limit//2)` (thin), принято `len(to_append) >= len(rows)`.
- Repro (детерминированный, независимый probe):
  base = 2 релевантных текущих факта, period pool = 2 старых строго релевантных факта,
  `limit=10`, `memory_scope="auto"`, `plan_act="research"` или `"answer"`.
  Результат candidate: `[(100, True), (101, True)]` - **оба base-факта исчезли**;
  `breadth_used=2`, `period_skipped=auto_thin_slice`.
  Baseline `0fce97a14` на том же входе: `[(9000, False), (9001, False)]` (base цел; `auto_thin_slice` - ранний выход).
- Ожидаемо: добор заполняет свободное место/хвост, но не уничтожает весь base; при accepted >= base
  хотя бы один base-факт остаётся (или eviction ограничивается доступным хвостом). T1b (base 3,
  accepted 2) уже требует сохранить один base; граница base 2 не покрыта.
- Нарушает: owner direction §1.6 (обратный перекос "старое вытесняет более релевантное новое"),
  contract §3.1.12 (NEXT-02 delivery/relevance не хуже), §3.2/§3.3 (тонкий срез заполняет пробел,
  а не вытесняет текущие строки), §6 S4 (текущее состояние).
- Исправление: локально в `_rag_unified_rows`/`_rag_append_period_rows`; добавить тест
  base=2/accepted=2 (research и thin answer), не меняя T1b/T2b.

### R2 - IN_SCOPE, Low, non-blocking: soft-fallback для `multi_year` шире §4.2

- `services/mca_retrieval_context.py:947` включает `intent.is_multi_year` в условие soft-fallback;
  §4.2/§3.3 называют только `historical`/`review`.
- Поведение сохраняет доставку `historical_recall` (NEXT-02) и не вводит календарный выбор;
  `multi_year` получает только предметный fallback при >=2 строках, без года.
- Рекомендация: Architect/PM фиксирует это как осознанное дополнение (или сужает условие), чтобы
  контракт и код не расходились. Не блокирует release prep, так как нет календарного приоритета.

### R3 - TEST_GAP, Low: T12 не дискриминирует `exclude_years`

- `tests/test_memory_period_vector_leg.py:869`: base-memory возвращает пустой base, поэтому
  `exclude_years=()` верно и при восстановленном `exclude_years=base_years`.
- Мутация M3 (вернуть `exclude_years`) проходит T12; T1b её убивает. Тест T12 следует усилить
  base-строкой 2026, иначе его утверждение о прямом пути вакуумно.

### R4 - TEST_GAP, Low: S1 guard-утверждение вакуумно

- `tests/test_mem_time_natural_scenarios.py:169`: `reads == {"profile": 0}` на full auto+research,
  где `_rag_append_profile_rows` вообще не вызывается (`replace_allowed=0`, `thin=False`).
- Мутация M5 (снять guard) проходит S1; T11 и slice_d ловят. Guard следует проверять на thin/historical
  пути или прямым вызовом `_rag_append_profile_rows`.

### R5 - EVIDENCE, Medium, non-blocking: S6 не проверяет два похожих якоря

- `tests/test_mem_time_natural_scenarios.py:353`: "похожий" эпизод - про посуду, а не второй эпизод
  с той же "синей кружкой"; exact-канал делает выбор тривиальным. Сценарий S6 владельца
  ("несколько похожих эпизодов, выбрать правильный") доказан слабее, чем заявлено.
- Product-код не нарушает; нужен более сильный fixture (два эпизода одного якоря) для приёмки.

### R6 - EVIDENCE, Medium, non-blocking: S4 не проверяет stale-label/ceiling

- `tests/test_mem_time_natural_scenarios.py:276`: old-факт синтетический, а full `auto+answer`
  не запускает добор, поэтому старый факт вообще не попадает в выбор. Тест не проверяет
  `_apply_policy_guarantees`/`(архив, YYYY)` и не доказывает, что ceiling V=0 можно снять.
- Контроль не полностью вакуумный (old-факт существует, `_fact_valid_now=False`), но S4 владельца
  требует реального старого факта и проверки, что он не подан как текущий. Нужен адресный
  probe с `research`/`historical`, где старый факт реально извлекается и маркируется.

### R7 - PROVENANCE, Low: fixture без generator/хеша; часть полей не из baseline-кода

- `tests/fixtures/time03_s_baseline_0fce97a14.json`: `generator` - "one-off script", скрипт не
  коммитнут; хеша прогона нет. Ключевые S1-S7-значения воспроизведены настоящим `0fce97a14`
  (см. §3), но `S2_direct.relevance=1.0` (реальный baseline даёт 0.0) и `S4.basis_allowed=0`
  не являются полями baseline-кода; тесты их не используют.
- Docstring `tests/test_mem_time_natural_scenarios.py:9-13` называет baseline "моделью
  документированного поведения, а НЕ продуктовым кодом", что противоречит `method` фикстуры.
  Документацию следует привести в соответствие; на приёмку ключевых метрик не влияет.

### R8 - BACKLOG_ONLY, Low: мёртвые настройки freshness/floor

- `GRAPH_HIST_FRESH_TIEBREAK`, `GRAPH_HIST_HORIZON_DAYS`, `GRAPH_HIST_REL_FLOOR` остаются в
  `config/settings.py` и каталоге параметров, но после §4.3 не влияют на `historical/auto`.
  Оператор может считать их действующими. Не блокирует; backlog/docs.

### R9 - RESIDUAL, Medium: S1-S7 не прогнаны на сохранённой реальной истории

- Owner direction §3 требует сравнения baseline/candidate на сохранённой реальной истории
  (snapshot `c1d45bda...` или mode=ro копия). В кандидате - только синтетический fixture;
  реальный архив/векторная нога `compat_not_proven` не проверены. Контракт §6 допускает
  адресный read-only probe; он не выполнен. Это не позволяет объявлять MEM-07/TIME-03 VERIFIED;
  release prep может продолжиться после R1, но evidence должен быть явно parked
  (`delivered_awaiting_evidence`) до чистого реального probe.

### R10 - RESIDUAL, Low: `<Old_Episode>` для `operative` меняется глобально

- `_build_old_episodes` (`direct_chat_service.py:11098`) не зависит от policy: каналы
  `("exact","lexical")` и `no_age_bias=True` применяются и к `operative`; `<Old_Episode>` может
  отличаться от baseline, хотя RAG-срез `operative` паритетен. Контракт §4.1 предписывает это
  изменение, §3.2 называет operative-эпизоды "как сейчас" - формулировка неоднозначна.
  Нужен отдельный operative-episode test/решение Architect; не блокирует TIME-03.

## 6. Full suite

Independent run: `py -m pytest -q -p no:cacheprovider --no-header -rf` на `51da4acf4`,
лог `%TEMP%/time03-review/full-candidate.log`. На review cutoff прогон дошёл до **61%** (встречались F в начале/середине, в т.ч. в файлах
вне диффа) и остановился в длинном UI/E2E-тесте (в окружении нет pytest-timeout:
Unknown config option: timeout, поэтому маркеры не ограничивают зависание); **полный итог
21,810/228/32 независимо не подтверждён**.
Целевые затронутые наборы, запущенные отдельно, дали **0 падений**:
327 focused + 309 memory/graphrag + 270 direct/mca07/mca04 + 93 diagnostics/temporal.
Ни один тест из файлов, затронутых diff, не падал. Builder-числа 228/32 не принимаются как
"pre-existing" без полного списка; это честное ограничение, а не доказательство.

## 7. Вердикт

**NEEDS_FIXES.** Единственный блокирующий код-дефект - **R1** (полное вытеснение тонкого base
при accepted >= base, `direct_chat_service.py:14934`). После локального исправления и адресного
теста base=2/accepted=2 нужен повторный focused-прогон и проверка, что T1b/T2b/S1-S7 не
изменились. R2-R8, R11 - неблокирующие замечания; R9 - обязательное честное ограничение evidence
(реальный архив не прогнан); R10 - residual/contract wording. VERIFIED не заявляется.

### R11 - BACKLOG_ONLY, Low: в старом M4-тесте остаётся year-share ориентир

- `tests/test_mem_time_policy.py:513` (существующий, не добавлен кандидатом) проверяет
  `share_2026 >= 0.8` для текущего вопроса. Это регрессионный guard текущего состояния,
  а не success-метрика TIME-03; S1-S7 и фикстура year-share не используют. Кандидат новых
  year-share критериев не вводит. Если переписывать guard, то на V/valid_now, а не на долю года;
  вне текущего корректива.
