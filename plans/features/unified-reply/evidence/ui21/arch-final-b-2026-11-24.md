# UR-C cluster B — финальное архитектурное решение (2026-11-24)

- Роль: **Architect** (read-only; продукт/тесты/карты/очередь не менялись).
- Локальное время: **2026-11-24 15:17 +12:00** (2026-11-24 03:17Z).
- Deploy/SSH/прод/LLM не вызывались; live-данные не читались.
- Планировочный master: `d1994066b`. UR-линия: **`8cf500325`** (UI-21 влит; UR-13/UR-23 уже в линии).
- PM-путь: `plans/features/unified-reply/evidence/ui21/next-final-2026-11-24.md`
  (`c49f8a977754d144928d6e47cf1d230bd95381c5bec052064a88bd76a280d75a`).
- Owner-источник: `plans/owner_inputs/2026-11-05-unified-reply.md`
  (`68ef29be4ac838b80ade0507e76c94eb1ec8046fb9b3bca99d293aefc121f25a`), строки 204/215/308/335.
- Более позднее owner-решение по самоповтору:
  `plans/owner_inputs/2026-11-05-remove-legacy-rephrasing-v2.md`
  (`8dc7751c893704b895b4fcfd8475b504e668294e6966688a278ab6e261bb3f22`), R-04/R-05.
- Ревью-артефакты: UI-21 r1 (`e18e3f8d…`), UR-13 r5 (`f4f8d5d2…`), UR-23 r1 (`4f709aab…`).

## 0. Решение кратко

| Строка | Класс | Решение | Owner gate |
|---|---|---|---|
| `UR-21.18` | bounded product fix | Заменить активный резерв Direct на model-aware (capacity), ratio — только fallback; диагностика показывает источник | **нет** |
| `UR-23.6` | finite acceptance, existing evidence | Контроль самоповтора — generation-time (своя история в контексте) + exact/n-грамм наблюдение и локальное снятие хвоста; post-hoc переписывание запрещено поздним owner-решением R-04/R-05 | **нет** |
| `UR-13` | proof-only | Real-SQLite проба `mca_retrieval_context.retrieve` + реальные graph/lore/vector-fallback каналы; PG — companion settings/roles, не memory; literal PG для памяти не требуется | **нет** |
| `UR-13.8` | proof-only | Bounded/LIMIT-инвариант + упражнение `get_smart_window`/`search_long_term` на 20k; literal millions — не acceptance | **нет** |

**Human Gate: нет.** Ни одна строка не требует нового продуктового выбора владельца:
источники 2026-11-05 (ТЗ и поздний corrective) уже задают и механизм, и границы.
Новых гейтов/очередей/эпиков/owner-QA нет. Релиз сам по себе не авторизуется:
UR-A dependency и общие гейты остаются.

```json
{
  "decision_id": "UR-C-B-ARCH-2026-11-24",
  "recorded_at": "2026-11-24",
  "planning_master": "d1994066b",
  "ur_line_base": "8cf500325",
  "pm_final_sha256": "c49f8a977754d144928d6e47cf1d230bd95381c5bec052064a88bd76a280d75a",
  "owner_gate": false,
  "new_gates": 0,
  "new_queue_items": 0,
  "rows": {
    "UR-21.18": {
      "class": "bounded_product_fix",
      "target": "VERIFIED after independent review",
      "owner_gate": false,
      "active_contract": "reserve = max(1024, min(model_max_output, target + 256)); target = configured direct output ceiling (longform_max_output_tokens) or model_max",
      "fallback": "ratio only when model max_output is unknown or resolvers are OFF",
      "files": [
        "services/auto_budget.py",
        "services/model_capacity.py",
        "services/direct_chat_service.py",
        "services/agentic_events.py",
        "services/param_catalog.py",
        "config/settings.py",
        "web/app.js",
        "tests/js/unified_ui21_test.js",
        "tests/test_auto_budget_asap31.py or new tests/test_ur_21_18_reserve.py"
      ],
      "residual": ["URC-B-21.18-NB-01", "URC-B-21.18-NB-02"],
      "rollback": "env DIRECT_RESERVE_MODEL_AWARE_ENABLED=0 (default ON) restores byte-parity ratio"
    },
    "UR-23.6": {
      "class": "finite_acceptance_existing_evidence",
      "target": "VERIFIED after independent review",
      "owner_gate": false,
      "code_change": "none",
      "acceptance_basis": [
        "plans/features/unified-reply/evidence/ur-23/review-r1.md#2",
        "UR-23.8 VERIFIED (own delivered outputs are canonical dialogue data)",
        "owner_inputs/2026-11-05-remove-legacy-rephrasing-v2.md R-04/R-05"
      ],
      "residual": ["URC-B-23.6-NB-01"]
    },
    "UR-13": {
      "class": "proof_only",
      "target": "VERIFIED after independent review",
      "owner_gate": false,
      "files": ["tests/test_ur_13_memory_types_scale.py"],
      "product_diff": "none",
      "residual": []
    },
    "UR-13.8": {
      "class": "proof_only",
      "target": "VERIFIED after independent review",
      "owner_gate": false,
      "files": ["tests/test_ur_13_memory_types_scale.py"],
      "product_diff": "none",
      "residual": ["URC-B-13.8-NB-01"]
    }
  },
  "release_can_start_now": false,
  "gates_waived": 0,
  "owner_qa": false,
  "serialization": "one writer on the UR line after cluster A; 21.18 before/after 23.6 no overlap; 13/13.8 tests-only can land first"
}
```

## 1. Общая рамка (что уже доказано и что нельзя переоткрывать)

1. UR-11/UR-C-2: единый allocator и единый stage budget. `CHAT_BUDGET_RESERVE_RATIO`
   остаётся **единственным** output-reserve механизмом (UR-11 arch §1.5), но его
   происхождение — доля окна, а не возможность модели.
2. UI-21: фактический резерв уже показан в инспекторе; ratio помечен техническим, но
   остаётся editable/backend-active. Это `RFL-UI21-1`, а не UI-дефект.
3. UR-23.8 VERIFIED: собственные доставленные реплики попадают в канонический
   `ContextSelection` (включая истёкший TTL `bot_replies`), Summary/Initiative не
   выпадают, authority — `SUPPORTING`; `<style_anchors>`/«подражай» удалены.
4. UR-13.1/13.4 VERIFIED; UR-13/13.8 остались PARTIAL только по proof-объёму.
5. Позднее owner-решение R-04/R-05 (2026-11-05 v2) **запрещает** постфактум
   переписывать завершённый текст из-за сходства с прошлой **другой** репликой
   (скрытый reroll/синонимайзер/jitter). Причину повторов owner прямо велит лечить
   в L1/контексте/истории собственных ответов. Это меняет интерпретацию `UR-23.6`
   и не может быть отменено архитектором.

## 2. `UR-21.18` — model-aware физический резерв в едином capacity

### 2.1. Вердикт

**Bounded product fix.** Не «сузить acceptance до UI» и не owner fork: owner-таблица
`2026-11-05-unified-reply.md:308` прямо требует «Заменить model-aware physical reserve
в едином capacity», а диагностика должна показывать фактический резерв. UI-only
принятие молча ослабило бы обязательную строку.

### 2.2. Что реально в коде (UR-линия `8cf500325`)

- `services/auto_budget.py:159-177` — `_stage_output_reserve`: caller max_tokens →
  stage env → **ratio** (`capacity.output_reserve_tokens(window)`) → floor.
- `services/auto_budget.py:208-298` — `resolve_stage_budget` (единственный stage
  budget) получает из capacity только `(window, source)` (`:235`), теряя
  `max_output_tokens`.
- `services/model_capacity.py:463-519` — уже существует канонический
  `capability_aware_output_reserve` / `reserve_for_capacity`:
  `min(max_output, max(1024, target + margin))`, margin floor `256`; им пользуется
  Summary (`summary_generator`, `summary_l1_clusterizer`).
- `services/direct_chat_service.py:12965-12980` — Direct вызывает
  `resolve_stage_budget` **без** max_output/цели; `output_reserve` приходит из ratio.
- `services/model_capacity.py` NanoGPT adapter уже отдаёт `max_output_tokens`
  (live catalog); OpenRouter/Direct DeepSeek — нет. Прод-модель — nano-gpt
  (`deepseek-v4.1-flash`), т.е. model-aware путь реально активируем.
- Существующий тест `tests/test_auto_budget_asap31.py:59` ожидает `13107` на
  registry-пути (max_output неизвестен) — он **должен остаться зелёным**, это
  доказывает, что fallback не сломан.

### 2.3. Замороженный контракт (что именно считать «model-aware»)

Для стадий `direct.primary` / `direct.fallback` (только они; Summary/intel не меняем):

```text
1) caller max_output_tokens (явный запрос)            -> reserve = max(1024, caller)
2) stage output_reserve_env (Summary L1/L2)           -> без изменений
3) model metadata известен (max_output > 0) и switch ON:
      target  = reserve_target_tokens (>0) ? reserve_target_tokens : model_max
      reserve = max(1024, min(model_max, target + 256))
      source  = "model_capability"
4) model metadata неизвестен / switch OFF:
      reserve = capacity.output_reserve_tokens(window)  # текущая формула
      source  = "ratio_fallback"
      # отдельно: resolver OFF идёт legacy-веткой compute_available_budget,
      # BudgetResult там не строится; DTO-поле = "legacy_ratio"
5) иначе floor 1024, source = "floor"
```

- `reserve_target_tokens` Direct передаёт как `longform_max_output_tokens()`
  (`services/response_extent.py`, default 4096, clamp 16384; `None` = ceiling off →
  target = model_max). Это гарантирует инвариант **reserve ≥ сконфигурированного
  потолка ответа стадии**; `+256` — существующий `RESERVE_SAFETY_MARGIN_FLOOR`.
  Явно полные задачи этот потолок и так передают в `max_tokens`; compact/normal
  короче по плану. Если модель всё же превысит потолок, работает существующий
  `_recover_l2_overflow`, а не новый rewrite-механизм.
- Процентный margin (2%) для Direct **не** применяется: `safe_budget` уже применяет
  safety-множитель ровно один раз (комментарий `auto_budget` §9–§10), второй
  процентный резерв был бы двойной страховкой. Это осознанное решение, а не пропуск.
- `model_max` берётся из `CapacityResult.max_output_tokens`; `effective_window`
  остаётся прежним. Ratio больше не влияет на резерв, когда metadata есть
  (дискриминирующий тест: ratio 0.02 и 0.5 дают одинаковый reserve).
- Если `model_max < 1024`, floor 1024 сохраняется (как сейчас); физический
  overflow честно обрабатывается существующим механизмом.
- Ratio остаётся **только fallback** для провайдеров без max-output metadata
  (OpenRouter, Direct DeepSeek) и для kill-switch-путей. Значение/override
  пользователя не сбрасывается.

### 2.4. Effective activation contract (обязательно к приёмке)

| Параметр | Заводское значение | Где резолвится | Влияние на приёмку |
|---|---|---|---|
| `AUTO_BUDGET_RESOLVER_ENABLED` | **ON** (`config/settings.py`) | env-only | ON — единственный live-путь; OFF — byte-parity legacy |
| `MODEL_CAPACITY_RESOLVER_ENABLED` | **ON** | env-only | OFF → model_max неизвестен → ratio fallback |
| `DIRECT_RESERVE_MODEL_AWARE_ENABLED` (новый) | **ON** | env-only, без UI | OFF → точная прежняя формула (rollback) |
| `limits.chat_budget_reserve_ratio` | сохранённое значение | per-chat/global KV | влияет **только** при `ratio_fallback`/`legacy_ratio` |

Приёмка выполняется в **factory/default effective state** (все три ON, без env
override). Тесты со switch OFF — только доказательство rollback-паритета, не
доказательство прод-поведения. Никаких новых per-chat настроек не вводится.

### 2.5. Наблюдаемость и DTO (аддитивно, read-only)

- `BudgetResult` + `AUTO_CONTEXT_BUDGET`: `output_reserve_source`,
  `model_max_output_tokens`, `reserve_target_tokens`.
- `CONTEXT_CAPACITY` + whitelist `services/agentic_events.py` — те же поля
  (R17-safe: числа/энум).
- `direct_chat_service`: оба `CONTEXT_CAPACITY`/`record_diagnostics` места
  (`:13765/:13834` и `:14150/:14197` на `8cf500325`) и оба selection-budget DTO
  (`:13403`, `:14454`) получают те же скаляры, что уже прокинут `output_reserve`.
- `/api/config` для `limits.chat_budget_reserve_ratio`: `eff.status="legacy"`,
  `active_consumer="services.auto_budget (fallback)"`, честная причина; значение
  и override сохраняются, запись через API не ломается.
- UI: `UI21_ITEM_UI[...] = {advanced:true, readonly:true}` и честный
  title/description («fallback-доля, только чтение»); инспектор показывает
  источник резерва (см. §5).

### 2.6. Приёмка / доказательства (минимальный набор)

1. **Дискриминирующий unit:** stub NanoGPT catalog с `context_length=131072,
   max_output_tokens=8192`, `reserve_target_tokens=4096` → `output_reserve == 4352`,
   `output_reserve_source=="model_capability"`; изменение ratio (0.02/0.5) резерв
   **не меняет**.
2. **Cap:** `max_output_tokens=2048` → reserve `2048` (не больше физического max).
3. **Fallback:** catalog без max_output → reserve `13107` (ratio), source
   `ratio_fallback`; switch OFF при известном max → `13107`, source
   `ratio_fallback`; resolver OFF (legacy-ветка) → `13107`, DTO-поле
   `legacy_ratio` (точный паритет).
4. **Summary не затронут:** L1/L2 reserves `4000`/`6000` при известном max_output.
5. **Инвариант потолка:** матрица window {16384, 131072, 1048576} × ceiling
   {4096, 16384} → reserve ≥ ceiling (когда model_max ≥ ceiling).
6. **Реальный путь:** тест/харнесс `direct_chat_service._compose_user_content`
   (или существующий direct-композиционный тест) подтверждает, что call site
   передаёт `reserve_target_tokens` и что оба DTO/события несут source/model_max;
   не только unit-заглушка.
7. **UI/js:** capability-строка не содержит «настройка доли»; fallback-строка
   содержит долю; отсутствие полей — «источник не зафиксирован»; input readonly.
8. **Регрессия:** `tests/test_auto_budget_asap31.py`, capacity/stage-D, direct
   context/capacity, UI-21 node+pytest — зелёные; существующие assert'ы не
   ослаблены. `py_compile`/`git diff --check` 0.
9. **Falsification:** если при известном `max_output_tokens` изменение ratio меняет
   reserve, или reserve > model_max, или Summary-reserve изменился — контракт
   нарушен, кандидат не принимается.

### 2.7. Postdeploy (обязательное наблюдение, не row-acceptance)

После релиза — один реальный Direct-ход на прод-модели (агентский, без owner QA):
`AUTO_CONTEXT_BUDGET`/`CONTEXT_CAPACITY` должны показать
`output_reserve_source="model_capability"` и `model_max_output_tokens>0`, reserve —
по формуле; инспектор — тот же источник. Если каталог не отдал max_output —
честно `ratio_fallback` (provider-data limitation), зафиксировать effective state.
Если LLM-ход невозможен (баланс/провайдер) — `not_observed` с причиной; строка
остаётся preprod-verified (`live_required=false`). Мониторинг — существующие
события, без нового дашборда.

### 2.8. Остаточные (nonblocking)

- `URC-B-21.18-NB-01`: провайдер без max-output metadata (OpenRouter/Direct
  DeepSeek) остаётся на ratio fallback — это честная деградация, не дефект;
  расширение каталога — отдельная задача провайдера.
- `URC-B-21.18-NB-02`: `intel.*`/legacy/OFF-пути сохраняют ratio; их перевод на
  model-aware — не scope этой строки.

## 3. `UR-23.6` — самоповтор «по смыслу и локальному контексту»

### 3.1. Вердикт

**VERIFIED-able на существующих доказательствах, без продуктового изменения.**
Позднее owner-решение R-04/R-05 (2026-11-05 v2) прямо запрещает постфактум
переписывать завершённый текст из-за сходства с прошлой **другой** репликой и
велит лечить причину в L1/контексте/истории собственных ответов. Следовательно
«по смыслу» в `UR-23.6` — это **generation-time контроль** (модель видит свою
историю как обычные данные диалога) плюс детерминированное наблюдение/локальное
снятие точного хвоста, а **не** семантический постпроцессор. Требовать
embedding/LLM-слой, который переписывает готовый ответ, нельзя: это нарушило бы
более позднее owner-решение.

### 3.2. Что уже доказано (точные ссылки)

`plans/features/unified-reply/evidence/ur-23/review-r1.md` (§2, кандидат
`c5839366`, review-коммит; `review-r1` sha `4f709aab…`):

- повтор на новом ходе наблюдается, но текст **доставляется как написан**
  (`DuplicateVerdict` без reroll/paraphrase API; в UR-линии `response_freshness.py`
  вообще не содержит regeneration-поля — RLR-04);
- старая шутка в хвосте снимается локально (`_local_repetition_repair`,
  `repaired=True`, без LLM/repair-callback);
- цитата своих слов не снимается (`_QUOTED_RE`, multi-sentence probe);
- директивы подражания нет (`prompt_registry`/`direct_chat_service` не содержат
  `<style_anchors>`/«подражай общей интонации»);
- UR-23.8 VERIFIED: собственные доставленные реплики (включая TTL-истёкшие),
  Summary/Initiative, адресат/дата/correlation — в каноническом `ContextSelection`;
  authority `SUPPORTING`; style-anchor циклов нет.

Этого достаточно для acceptance: контроль «по смыслу» обеспечивается тем, что
L1/L2 видят собственную историю (23.1–23.5/23.8 VERIFIED), а локальный слой
наблюдает/снимает точный повтор, не переписывая готовую речь. Reviewer сам
зафиксировал вариант «принять детерминированный n-грамм как finite-интерпретацию»
(`review-r1` §2/§6).

### 3.3. Что НЕ делать (жёсткие границы)

- Не добавлять reroll/regeneration/синонимайзер/jitter/«второй LLM» на повтор —
  прямой запрет R-04/R-05.
- Не добавлять embedding/семантическую память/новый детектор, который меняет
  доставленный текст. Observation-only сигнал допустим только как backlog и не
  является acceptance.
- Не переоткрывать UR-23.8 и не считать законный одинаковый ответ на два разных
  вопроса дефектом (owner: «для двух разных вопросов одинаковый ответ может быть
  законным»).

### 3.4. Приёмка / доказательства

1. Существующий `tests/test_ur_23_self_repeat.py` (9 passed) +
   `review-r1` §2: exact/local repeat, old-joke tail trim, requested quote,
   no-imitate.
2. UR-23.8 VERIFIED: own messages are canonical dialogue data (не style anchors).
3. Инвариант RLR-04: в `response_freshness`/`direct_chat_service` нет
   `duplicate_guard_retry`/regeneration API; повтор только наблюдается
   (`DIRECT_FINAL_REPEATED_TEXT`), текст не меняется.
4. Falsification: если появится путь, меняющий текст из-за сходства с прошлой
   другой репликой, или исчезнет собственная история из контекста — строка
   нарушена.
5. Отдельного нового кандидата не требуется: доказательства уже candidate-bound
   (`c5839366`, review-r1). PM/Reviewer биндят `VERIFIED` с этой интерпретацией.

### 3.5. Остаточное (backlog, nonblocking)

- `URC-B-23.6-NB-01`: paraphrase без общих content-stem (чистые синонимы) не
  наблюдается лексическим детектором. Это **не** дефект строки: post-hoc
  переписывание запрещено R-05.3. Если нужна наблюдаемость — отдельная
  observation-only задача (без изменения текста), не блокирует UR-C.

## 4. `UR-13` — историческая/долговременная память

### 4.1. Вердикт

**Proof-only.** Реальный SQLite-прогон `mca_retrieval_context.retrieve` +
реальные graph/lore/vector-fallback каналы. Литеральный PG-прогон памяти **не
требуется и не является acceptance**: в текущей архитектуре память — SQLite-only,
PG — companion для settings/roles/admin/usage, а не второй memory-backend.

### 4.2. Доказательство архитектурной границы (не мнение)

- Owner (`2026-11-05-unified-reply.md:204`): «Оставить текущие SQLite/PostgreSQL,
  `mca_retrieval_context`, FTS, graph/vector facts, `lore_stories` и текущий
  провайдер/модель эмбеддингов. Не перестраивать вектора и не переносить всё в
  другую систему.» Это требование **сохранить текущее**, а не портировать память.
- `services/pg_db.py` DDL: `bot_settings`, `bot_roles`, `bot_admins`,
  `chat_lore_history` (audit настроек, не memory-истории), personas,
  cover_style_*, llm_*, uptime — **нет** `smart_messages`, `smart_messages_fts`,
  `graph_facts`, `lore_stories`, `mca_retrieval_context`.
- `services/database.py` создаёт `smart_messages`, `smart_messages_fts`,
  `graph_facts_fts`, `lore_stories`; `asyncpg`/`psycopg` в `database.py` нет.
- `services/chat_lore_store.py` использует `chat_lore_history` для настроек/аудита
  чата; это не `lore_stories` памяти.
- Вывод: «real PG run памяти» потребовал бы нового порта/перестройки, т.е. ровно
  того, что owner запретил. Если owner когда-то захочет память на PG — это
  отдельный эпик/выбор, не `UR-13`.

### 4.3. Что доказать (минимальный real-SQLite probe)

В `tests/test_ur_13_memory_types_scale.py` (UR-линия):

1. Seed real SQLite: сообщения (включая старое, вне «последних N»), `graph_facts`
   (+ FTS), `lore_stories` (через `upsert_lore_story`).
2. `mca_retrieval_context.retrieve(db, MemoryManager(db, None), RetrievalRequest(...))`
   — реальный вызов (не `callable`/`hasattr`): `status="ok"`, `channels_used`
   содержит реально засеянные каналы (`lexical`/`vector`/`episode`), кандидаты
   имеют `source_id`/`sent_at`, `chat_id` scoped, `top_k` соблюдён.
3. `lore_stories` реально читается (`_episode_candidates`/facade или
   `list_lore_stories`), graph fact реально находится через
   `retrieve_fact_candidates`/`search_graph_facts_fts`.
4. Vector-fallback: `_vec_available=False` + stub только сетевого embedding-edge
   (без сети) → `vector_search` возвращает FTS-хиты старого сообщения, bounded
   `limit`; это доказывает честную деградацию текущего провайдера, а не «callable».
5. Статически: candidate-дельта не трогает `config/`, `requirements.txt`,
   `services/embedding_control_plane.py`, `services/pg_db.py`; второго store/
   provider нет (существующий `test_existing_storage_and_provider_modules_are_preserved`).
6. Falsification: если retrieve не возвращает засеянный старый факт/episode/
   graph-fact или появляется второй store/provider — строка не закрыта.

### 4.4. Остаточные

Нет. PG-residual из `UR-13 r5` переклассифицируется в **NOT_APPLICABLE** с
указанным доказательством; это исправление пере-широкой формулировки карты, а не
ослабление owner-требования. Литеральный PG-прогон памяти — не строка UR-C.

## 5. `UR-13.8` — масштаб/пагинация/физический ресурс

### 5.1. Вердикт

**Proof-only.** Owner (`:215`): «История в миллионы сообщений не загружается
целиком в каждый ответ. Запросы по старым данным идут через существующий retrieval
с пагинацией и ограничением физического ресурса, а не через „последние 200“ как
единственный источник.» Это **поведенческий инвариант bounded-чтения**, а не
бенчмарк на literal millions. 20k seed + структурное LIMIT-доказательство
дискриминирующе: мутация, снимающая LIMIT, падает; добавление миллиона строк не
добавляет discriminating power, но нарушает production-disk/время.

### 5.2. Что доказать (tests-only)

1. На 20k seed: `get_smart_window(chat, since, 500)` возвращает ровно 500 самых
   новых строк окна в ASC-порядке; traced SQL содержит `LIMIT ?` с параметром 500;
   ни один history-read в этом пути не идёт без LIMIT.
2. `MemoryManager(db, None).search_long_term(chat, [старый маркер], 5)` находит
   сообщение **старше** окна последних 2000; traced LIMIT ≤5.
3. `get_recent_messages` paging: max page ≤500, 20000 не передаётся как limit
   (существующий assert сохраняется).
4. Аудит traced-запросов: все `SELECT ... FROM smart_messages` в проверяемых
   путях LIMIT-bounded; возвращённые строки ≤ limit.
5. Falsification: unbounded `SELECT`/чтение всей истории в одном ходе, либо
   `get_smart_window`/`search_long_term` не находят старое — строка не закрыта.

### 5.3. Остаточные

- `URC-B-13.8-NB-01`: literal millions не симулировались; это scale-описание, не
  acceptance. При желании — отдельный нагрузочный профиль вне UR-C, не блокер.

## 6. Visual Preservation Map (только `UR-21.18`)

Текущее отрисованное состояние взято из candidate-bound визуального гейта UI-21
(`evidence/ui21/visual-ui21-2026-11-24.json`, Playwright + Browser Use,
1440/1280/390/320; строки: инспектор «фактически 12 800 токенов · настройка доли
0.1 · доступно контексту 110 000»; лимиты «резерв вывода: 12 800 токенов»).
Новой перестройки UI нет; ниже — два затронутых существующих блока.

```text
BLOCK /direct → Инспектор хода → строка «Резерв вывода» (ur21ReserveLine)
CURRENT PURPOSE: показать фактический output reserve и текущую настройку доли.
USER VALUE: понять, сколько окна занято резервом и почему контекст ограничен.
ACTION: REFINE
MUST PRESERVE: позиция строки в инспекторе; «фактически N токенов»;
  «доступно контексту X»; компактная одна строка; отсутствие новой карточки.
ALLOWED CHANGE: заменить «настройка доли …» на честный источник:
  model_capability → «предел вывода модели (M)»;
  ratio_fallback/legacy_ratio → «fallback-доля …»;
  caller_max_output → «запрошенный предел ответа»;
  нет данных → «источник не зафиксирован (трасса старше версии)».
DATA SOURCE / STATE: turn-diagnostics.selection.budget.output_reserve,
  output_reserve_source, model_max_output_tokens; /api/config ratio — только
  для fallback-строки.
INTERACTION: read-only, без кликов.
RESPONSIVE: перенос строки на 390/320 без горизонтального overflow; числа не
  обрезаются.
WHY: owner требует фактический резерв; ratio не является активной формулой при
  известном max output, и UI не должен это утверждать.
```

```text
BLOCK /direct → Бюджеты (limits_chat_budgets) → поле CHAT_BUDGET_RESERVE_RATIO
CURRENT PURPOSE: редактировать долю окна под резерв ответа.
USER VALUE: экспертный контроль/совместимость со старым значением.
ACTION: REFINE
MUST PRESERVE: advanced-размещение; сохранённое значение и per-chat override;
  действие сброса к global; высота/ритм строки; отсутствие новой настройки.
ALLOWED CHANGE: readonly + бейдж «legacy» (из eff-меты) + честное описание
  «применяется только как fallback, когда провайдер не сообщает предел вывода».
DATA SOURCE / STATE: /api/config item + services/param_catalog.EFFECTIVE_STATUS_META;
  значение не сбрасывается, запись через API не ломается.
INTERACTION: не редактируется; остаётся видимым в «Расширенных»; reset сохраняет
  прежнюю семантику.
RESPONSIVE: та же строка/высота; без overflow на 390/320.
WHY: ratio — fallback, а не активная формула; owner просил заменить его
  model-aware резервом, сохранив значения/совместимость.
```

Что **не** делать: не превращать инспектор в дашборд, не добавлять radial/donut,
не вводить «оценки» резерва, не переставлять существующие строки инспектора.

## 7. Сериализация и порядок работ

1. **Cluster A** (Builder, уже в работе) — `UR-09.9/UR-RES-03/UR-BAN-03/UR-21.11`
   на UR-линии; один writer.
2. **B1 (tests-only, можно первым после A):** `UR-13`, `UR-13.8` — один writer,
   только `tests/test_ur_13_memory_types_scale.py` + evidence. Не блокируется
   продуктовыми решениями; может идти параллельно с B2 только если разные
   worktree и не пересекаются файлы (тесты vs продукт). Безопаснее — тот же
   writer после A.
3. **B2:** `UR-21.18` — один writer; файлы: `auto_budget.py`,
   `model_capacity.py`, `direct_chat_service.py`, `agentic_events.py`,
   `param_catalog.py`, `config/settings.py`, `web/app.js`, js/py tests.
4. **B3:** `UR-23.6` — **без кода**; только PM/Reviewer binding на существующем
   candidate `c5839366` + review-r1. Не создавать новый кандидат ради строки.
5. Пересечение `direct_chat_service.py`/`web/app.js` с cluster A: B2 стартует
   **после** фиксации cluster A в UR-линии (один writer, без параллельной правки
   одного файла). B1 — tests-only, но тот же test-файл, что и 13.8; один writer.

Evidence каждого инкремента: `plans/features/unified-reply/evidence/ui21/final-b-*.md`
(один компактный артефакт на инкремент; не дублировать отчёты).

## 8. Тесты (минимальная матрица для Builder/Reviewer)

| Строка | Обязательные тесты |
|---|---|
| `UR-21.18` | Новый `tests/test_ur_21_18_reserve.py`: capability vs ratio (дискриминирующий), cap by model_max, fallback, switch OFF, summary parity, ceiling invariant, BudgetResult/event fields. Реальный call-site/DTO тест. `tests/js/unified_ui21_test.js` — source-строка/readonly/absence. Существующие `test_auto_budget_asap31`, capacity/stage-D, direct context/capacity — зелёные |
| `UR-13` | Real-SQLite `retrieve` probe (messages+graph+lore), vector FTS fallback (stub network edge), channel/source_ref/top_k asserts, static store/provider diff |
| `UR-13.8` | 20k seed + `get_smart_window`/`search_long_term` + traced LIMIT audit + old-marker beyond window |
| `UR-23.6` | Существующие `tests/test_ur_23_self_repeat.py` (9) + `review-r1`; новый код не требуется. Reviewer проверяет инвариант RLR-04 (нет reroll/rewrite) |

Общие прогоны — по PM-протоколу (327/89/59/161/21/live 10/UR-C-3 15/UR-11a 12/
UR-11b 15/UR-10 7/UR-12 8/UR-13 8/UR-23 9/UI-21 node+pytest; `py_compile`/
`git diff --check` 0). Assertions не ослаблять; pre-existing `test_history_w4_fixes`
(8 failed, stale `_render_thread`) не атрибутируется, если файл вне diff.

## 9. Влияние на релиз

- После закрытия cluster A + B: UR-C **66/66** (58 V + 8 закрытых), карта
  ориентировочно **209 V / 53 P** (PM пере-биндит; это не новая очередь).
- Релиз **не** стартует от этого решения: остаются `required dependency UR-A`
  (6 ошибок на map-candidate `edd7d4725`), общие гейты и фактический deploy-SHA.
  Гейты не ослабляются, новых не вводится.
- Rollback: `DIRECT_RESERVE_MODEL_AWARE_ENABLED=0` (env-only) возвращает точную
  прежнюю формулу; DDL/миграций нет; значения ratio/override сохраняются.
- Postdeploy: см. §2.7 (model-aware reserve) + существующие события; `UR-23.6`
  не требует новых postdeploy-проверок (поведение generation-time уже покрыто).
- Owner QA не назначается. Реальных owner-вопросов нет.

## 10. Что я проверил и чего не делал

Проверено чтением кода/артефактов на `8cf500325` и master `d1994066b`:
`auto_budget`, `model_capacity`, `direct_chat_service` (call sites/DTO/duplicate
observation), `response_freshness` (RLR-04, observation-only), `style_policy`
(local repair), `param_catalog.EFFECTIVE_STATUS_META`, `pg_db` DDL vs
`database.py` memory DDL, UI-21 `web/app.js`/visual JSON, owner-источники
(2026-11-05 ТЗ и R-04/R-05 corrective), PM final, review-r1/r5.

Не выполнялось: продуктовые/тестовые правки, запуск pytest/node, deploy/SSH,
LLM/embedding-вызовы, live-прод. Числа `4352/13107/8192` — иллюстрации формулы, а
не замеры прода. Этот артефакт — единственное изменение (planning master).
