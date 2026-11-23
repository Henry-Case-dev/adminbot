# UR-C — следующий bounded кластер после 2b (решение PM, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 03:48 +12:00 (2026-11-23 15:48Z).
Режим: read-only инспекция кода/карты + запись планировочных документов (`requirements-map.json`,
`plans/backlog.md`, этот файл) в master. Продукт, тесты, конфиг, `progress_scope.json` и
`workflow_state.md` не менялись. Deploy/SSH/LLM/прод не вызывались.

Вход: binding UR-C-2b `a5b676d26`; кандидат `d17bf2e51` (APPROVED r3); карта
262 = 167 V / 95 P, UR-C 66 = 24 V / 42 P.

```json
{
  "decision": "ur_c_3_live_proof",
  "recorded_at": "2026-11-24",
  "slice": "UR-C",
  "cluster": "UR-C-3",
  "title": "real-DB live proof: memory leg, mixed-tier order, identity prior, authority matrix, P0 under tight budget",
  "base_candidate": "d17bf2e516c77d2788896b4abc58af50ee0e607f",
  "branch": "fix/ur-c-2-context-selection",
  "rows": ["UR-09.1", "UR-09.6", "UR-11.6", "UR-13.6", "UR-BAN-04"],
  "rows_expected_after_success": {"total": 262, "VERIFIED": 172, "PENDING": 90,
                                   "ur_c_verified": 29, "ur_c_pending": 37},
  "product_change_expected": false,
  "architect_required": false,
  "architect_gate": {"slice": "UR-11", "rows": ["UR-11", "UR-11.1", "UR-11.4", "UR-11.7", "UR-11.8"],
                     "status": "OPEN — Builder не стартует до решения"},
  "blocked_rows_this_round": ["UR-10", "UR-10.0", "UR-10.2", "UR-10.5", "UR-12.1", "UR-12.2",
                              "UR-12.3", "UR-12.4", "UR-12.5", "UR-13", "UR-13.1", "UR-13.4",
                              "UR-13.8", "UR-21.*", "UR-23.6", "UR-23.8", "UR-BAN-03",
                              "UR-09.9", "UR-RES-03"],
  "whole_ur_c": false
}
```

## 1. Из чего выбирали: 42 PENDING UR-C по фактическому состоянию

Проверено по карте **и** по коду кандидата `d17bf2e51` (не по master — в master кода 2b нет).

| Группа | Строк | Фактическое состояние (кандидат `d17bf2e51`) | Почему не сейчас |
|---|---|---|---|
| **Proof-only после 2b** | 5 | memory leg, tiers 2/3/4, authority-классы, identity-prior и P0-правка **уже реализованы**; не хватает candidate-bound доказательств на реальном пути | — это и есть кластер UR-C-3 (включая `UR-11.6`, поэтому UR-11-группа ниже без него) |
| `UR-11` (umbrella, 11.1, 11.4, 11.7, 11.8) | 5 | capacity-резолверы уже вызываются на L2 (`direct_chat_service.py:12657-12724`), но L1 живёт отдельным `_cap_context`, а legacy `CHAT_BUDGET_*_RATIO` / `*_MAX_CHARS` по-прежнему активны (`:14638-14672`, `:16046-16051`, `:18292+`); финальный Writer fallback — `build_l2_fallback_adapter` (`:10913/10993`), NB-02 | **нужен Architect**: единый владелец capacity L1/L2/fail-open + контракт финального Writer fallback + семантика legacy-параметров |
| `UR-10` (10.0, 10.2, 10.5) | 4 | `direct_l1.py` по-прежнему держит `L1_WINDOW_MESSAGES=20` и floor `L1_WINDOW_LINE_CHARS=200`, а `_cap_context` режет L1-пакет своим бюджетом (`direct_l1.py:1679/1698/1750+`); бюджет L1 уже может идти из `resolve_l1_context_budget` | сцеплено с UR-11.1 (кто владеет L1-бюджетом) и меняет активный L1-путь — отдельный инкремент после решения Architect |
| `UR-12.1–12.5` | 5 | триггер конспекта/watermark и `param_catalog` — контракт effective-config; 12.4 — UI | UI/UR-F + Architect (effective-config) |
| `UR-21.*` | 14 | UI инспектора + подписи param_catalog | срез UR-F (Playwright/Web), не Builder UR-C |
| `UR-13`, `13.1`, `13.4`, `13.8`, `BAN-03` | 5 | 13.4: таксономия KIND_* и authority уже есть в composer (`:842-920`); 13.8/BAN-03: bounded reads/пагинация частично (`_RECENT_MESSAGES_PAGE_SIZE=500`, `search_*_fts(limit)`), «миллионы» и физическая пагинация не доказаны | 13.4 требует proof факт-конвейера (joke/roleplay ≠ факт) — другой субстрат; 13.8/BAN-03 — масштаб/пагинация, отдельный инкремент |
| `UR-23.6`, `UR-23.8` | 2 | `pending_reason` устарел («ContextSelection не подключён») — 2b его подключил; остаток — self-repeat/ledger-поведение | нужен re-triage отдельной строкой, не в этом кластере |
| `UR-09.9`, `UR-RES-03` | 2 | 800-кап и `max_tokens=700` **уже сняты** в кандидате (SXR-C2-01, UR-19.1: `direct_chat_service.py:14731+`, `:10841+`); остаток — render-проекции и видимость API/Telegram/антицикл-лимитов в трассе; `pending_reason` строк устарел | нужен re-triage строки отдельно; «право на усечение» — UR-11 (Architect) |

Итого 42: 5 proof-only (включая `UR-11.6`) + 5 UR-11 (11.1/11.4/11.7/11.8 + umbrella `UR-11`) + 4 UR-10 + 5 UR-12 + 14 UR-21 + 5 UR-13/BAN-03 + 2 UR-23 + 2 UR-09.9/RES = 42.

### Почему не UR-11 первым (несмотря на предпочтение)

1. **UR-11.1** требует, чтобы `direct_context_composer` был единственным активным allocator
   **для Direct и Initiative**. Сейчас L2 direct/initiative идут через selection, но L1 имеет
   собственный `_cap_context` и собственные window-константы. Закрыть строку без решения о
   L1-бюджете нельзя, а это меняет сквозной контракт стадий.
2. **UR-11.4** требует честной capacity error вместо primary-as-is. Generic adapter exception
   в `llm_client`/`direct_execution.build_l2_fallback_adapter` (NB-02) этому прямо противоречит;
   нужен выбор владельца финального Writer fallback (UR-C ↔ UR-D/UR-11).
3. **UR-11.7/11.8** снимают legacy-доли и ручные квоты; это effective-config и UI-подписи
   (UR-21.04–21.18), то есть второй lane и продуктовое решение о Dynamic-политике.
4. Dispatch-условие «если зависимости/риск оправдывают» не выполняется: Builder упрётся в
   контракт на первой же строке. Правильный следующий шаг для UR-11 — **решение Architect**,
   а не код.

## 2. Выбранный кластер: UR-C-3 — real-DB live proof

**Строки (5):** `UR-09.1`, `UR-09.6`, `UR-11.6`, `UR-13.6`, `UR-BAN-04`.

Все пять — PENDING/PARTIAL, чьи acceptance-свойства уже реализованы в кандидате, но
доказаны только на FakeDB/unit-уровне. Кластер закрывает `URC2-RFL-01` (главный proof gap 2b)
и не меняет контрактов.

### 2.1. Acceptance (наблюдаемый результат, по строкам)

| Строка | Сценарий | Наблюдаемо |
|---|---|---|
| `UR-09.1` | Реальный SQLite (temp file) с историей больше окна: старое сообщение (за пределами `get_window_messages`) является reply-parent/адресатом текущего хода | Live-путь `_compose_user_content` извлекает старую ветку через **реальные** `search_messages_fts`/`search_graph_facts_fts`/`thread_chain`; фрагмент попадает в payload с `source_id=msg:<tg>` и provenance; лимит окна больше не является информационным потолком |
| `UR-09.6` | Конкурирующие кандидаты: exact/lexical/reply (tier 2), graph/vector (3), episode (4); бюджет меньше суммы | При давлении первыми снимаются tier 4 (`memory_tier_4`), затем tier 3 (`memory_tier_3`), tier 2 сохраняется; дубликат по source ID не дублируется в payload; причины в `provenance.dropped` |
| `UR-11.6` | Актуальная правка пользователя + tight budget | Correction и current question переживают давление; не-P0 (summary/episode/foreign memory) снимаются; при физическом переполнении P0 — явные части/`physical_overflow`, без тихой потери правки |
| `UR-13.6` | Два участника: адресат говорит X, другой — семантически ближе X' | Identity-prior (exact subject +150 / foreign −80) удерживает источник адресата первым; чужая реплика не подставляется вместо адресата; `source_ids` это подтверждают |
| `UR-BAN-04` | Один live payload: current/thread, fact, external evidence, bot self-output, summary, episode | Authority по источникам: participant/external — `primary`; bot/чат-событие — `supporting`; summary — `background`; summary и слова бота не занимают primary и не подменяют источники |

### 2.2. Write scope

- **Новые тесты (основной объём):**
  - `tests/test_ur_c_3_real_fts.py` — реальный `Database` (temp SQLite) + seed; FTS/graph/thread
    каналы; bounded reads; identity-prior. `FakeMemory` допустим как vector-заглушка, но
    exact/lexical/reply обязаны идти через реальные запросы.
  - `tests/test_ur_c_3_live_proof.py` — live `_compose_user_content`: mixed-tier pressure,
    tight-budget correction P0, authority matrix.
- **Продуктовые файлы — только при доказанном дефекте**, минимально:
  `services/mca_retrieval_context.py` (ранжирование/идентичность), `services/direct_chat_service.py`
  (wiring), `services/direct_context_composer.py` (dedup/tier). Без новых порогов, квот,
  промптов и без второго allocator'а.
- **Нельзя трогать:** `services/direct_l1.py`, `services/database.py` (никакого DDL),
  `services/param_catalog.py`, `web/**`, миграции, промпты, `plans/current_task.md`,
  `progress_scope.json`, `workflow_state.md`.

### 2.3. Зависимости и join barriers

- **Base:** `d17bf2e51` (ветка `fix/ur-c-2-context-selection`), один writer. Если Orchestrator
  успеет влить 2b в релизную линию — rebase на merge и новая привязка evidence к новому base;
  старые r3-доказательства не переиспользовать без проверки ancestry.
- **Блокеров у кластера нет:** не требуется Architect, UI, DDL, ACL, prod.
- **Join barrier:** файлы пересекаются с 2b-линией (direct_chat_service/direct_context_composer),
  поэтому параллельный writer в тот же файл запрещён до завершения UR-C-3.
- Release-гейт этим кластером **не разблокируется** полностью: остаются 37 PENDING UR-C и
  зависимость UR-A.

### 2.4. Риски и честные ограничения

| Риск | Мера |
|---|---|
| Реальный Database требует много таблиц/полей в seed | Использовать существующую схему/инициализацию; seed минимальный, только нужные строки; при требовании DDL — **stop** |
| FTS-токенизация/морфология делает тест недетерминированным | Детерминированные запросы/маркеры, фиксированные tg_id/время |
| Identity-prior зависит от скоров и может «пройти случайно» | Дискриминирующий контроль: monkeypatch `apply_identity_prior` в identity → тест обязан упасть |
| Correction P0 живёт как fixed block вне selection | Если живой путь не даёт активировать правку без продуктового вмешательства — **stop** и отчёт, а не подмена payload |
| Real-FTS тест может вскрыть реальный дефект retrieval | Фикс разрешён только в `mca_retrieval_context.py`/`direct_chat_service.py` в рамках acceptance; при смежном контракте — stop |
| «Доказательство ради галочки» | Каждый тест обязан быть falsifiable (мутация/подмена канала валит его), иначе строка остаётся PARTIAL |

### 2.5. Тесты и приёмка

- Новые файлы выше; каждый тест маппится на строку и содержит falsification-проверку
  (monkeypatch канала/приора или удаление FTS-таблицы).
- Регресс: `test_ur_c_2_live_wiring.py` (10), affected 327, 89-линия 89, inspector 59,
  `test_direct_chat.py` 161, `test_history_isolation.py` 21 — остаются зелёными.
- `py_compile`/`git diff --check` = 0; никаких skip/xfail и ослабления существующих assertions.
- Evidence Builder: `plans/features/unified-reply/evidence/ur-c-3/builder-2026-11-24.md` с
  таблицей строка → тест → falsification → результат.

## 3. Architect gate (UR-11) — зафиксирован, не решён PM

`UR-11`-инкремент (`UR-11`, `11.1`, `11.4`, `11.7`, `11.8`) **не отправляется Builder'у** до
решения Architect по четырём вопросам:

1. **Владелец capacity по стадиям.** Кто резолвит окно/резерв для L1, L2, fail-open и
   dedicated slot: `model_capacity` + `direct_context_composer` на всех стадиях, или L1
   сохраняет отдельный stage-budget? Допустим ли L1 `_cap_context` как второй владелец отсечки?
2. **Финальный L2-Writer fallback.** Обязан ли `direct_execution.build_l2_fallback_adapter`
   пересобирать payload через selection factory, или при adapter exception допустим primary-as-is
   с honest error? Что считается «честной capacity error» и где она наблюдаема (NB-02)?
3. **Legacy-параметры.** `*_MAX_CHARS`, `*_MAX_TOKENS`, `CHAT_BUDGET_*_RATIO` переводятся в
   read-only compat-профили или удаляются после совместимости? Кто владеет отсечкой в
   legacy/fail-open путях, чтобы не было двух последовательных владельцев (UR-11.7/11.8)?
4. **Dynamic-политика.** Замена ручных долей на «приоритет/ценность/ёмкость»: нужен ли
   формальный детерминированный алгоритм ценности (без LLM-судьи) и как он соотносится с
   приоритетами UR-09 (P0/P1/P2/P3)? Это policy-решение, а не деталь реализации.

Без ответов нельзя честно закрыть 11.1/11.4/11.7/11.8; частичное закрытие (только L2) даст
ложный VERIFIED. `UR-11.6` **исключение**: его acceptance (P0 под tight budget) проверяется
на текущем контракте и входит в UR-C-3.

## 4. Блокеры vs RFL

- **Блокеры кластера:** нет.
- **Блокеры релиза (не этого кластера):** 37 PENDING UR-C после успеха; зависимость UR-A;
  UR-11/UR-10/UR-12/UR-21 требуют Architect/UI-решений.
- **RFL, которые кластер может закрыть:** `URC2-RFL-01` (при успехе `UR-09.1`).
- **RFL, остающиеся как есть:** `URC2B-R2-NB-02` (финальный Writer adapter; Architect),
  `URC2B-R2-NB-03` (trace tokens/source_ids), `URC2B-R2-NB-01` (cut-header гигиена),
  `URC2B-R3-NB-01` (raw emergency thread без chain header), mixed-tier/identity на реальных
  каналах — только если UR-C-3 их не закроет.
- **Отдельный re-triage (не RFL-подмена):** `UR-23.6`, `UR-23.8` — устаревший `pending_reason`
  «ContextSelection не подключён»; фактический остаток нужно переформулировать по коду.

## 5. Границы честности

- Это **план**, не доказательство: product diff = 0, тесты PM не запускал.
- Кластер закрывает 5 строк только при независимом ревью и candidate-bound evidence;
  «тесты зелёные» без falsification не считается доказательством.
- Кодовая база для анализа — чекаут `d17bf2e51`; master содержит более старый продукт, поэтому
  master-номера строк для решений не использовались.
- New gates/queues нет; owner QA не назначается; whole UR-C не закрывается.

## 6. Готовый Builder prompt (черновик, отдаёт Orchestrator)

> Роль: Builder. Инкремент **UR-C-3** поверх `d17bf2e51` (ветка
> `fix/ur-c-2-context-selection`), один writer.
> Сделай только five-row proof cluster: `UR-09.1`, `UR-09.6`, `UR-11.6`, `UR-13.6`, `UR-BAN-04`.
> Основной объём — два новых файла `tests/test_ur_c_3_real_fts.py` и
> `tests/test_ur_c_3_live_proof.py`; реальный SQLite Database для FTS/graph/thread, live
> `_compose_user_content` для mixed-tier/tight-budget/authority. Продуктовый код меняй **только**
> при доказанном дефекте и только в `services/mca_retrieval_context.py`,
> `services/direct_chat_service.py`, `services/direct_context_composer.py`; без новых порогов,
> квот, промптов и второго allocator'а. Запрещено: `direct_l1.py`, `database.py`/DDL,
> `param_catalog.py`, `web/**`, миграции, ослабление assertions, owner QA.
> Каждый тест — falsifiable (подмена канала/приора валит тест) и привязан к строке.
> DoD: новые тесты зелёные; live 10, affected 327, 89, inspector 59, direct_chat 161, history 21
> зелёные; `py_compile`/`diff --check` 0; evidence `evidence/ur-c-3/builder-2026-11-24.md`.
> Если для строки нужен DDL, capacity-контракт, таксономия, UI или правка промпта — **stop**
> и отчёт, а не обход. После — независимое ревью, затем PM binding.
