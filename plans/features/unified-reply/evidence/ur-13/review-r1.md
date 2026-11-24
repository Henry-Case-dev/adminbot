# UR-13 memory types/scale - independent review r1

- Дата: **2026-11-24 12:55 +12:00** (2026-11-24 00:55Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта/`progress_scope.json`/
  `workflow_state.md` не правились; только этот артефакт).
- Кандидат: branch `fix/ur-13-memory-types`, base `b78c28efecff5a1d010278e8bdcfeb8ca11b101a`,
  tip **`08a0e32fb8980615eaf3293b46aefedaa2c380cb`**; worktree чистый,
  tip синхронизирован с origin (`0 0`), push не выполнялся.
- PM plan: `plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md`
  (sha256 `f682e8f2ed5d0873fa6e447c730f6c3eb55a6172c8417863d4497959bda65ffc` = map
  `#ur_13_plan_2026_11_24.decision_sha256`). *В задании путь указан как `.../ur-12/...`;
  фактический файл плана - `ur-13`.*
- Evidence Builder: `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md`.

```json
{
  "review": "UR-13 memory types/scale proof (UR-13/13.1/13.4/13.8/UR-BAN-03)",
  "verdict": "NEEDS_FIXES",
  "candidate": "08a0e32fb8980615eaf3293b46aefedaa2c380cb",
  "base": "b78c28efecff5a1d010278e8bdcfeb8ca11b101a",
  "branch": "fix/ur-13-memory-types",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "plan_ref": "plans/features/unified-reply/evidence/ur-13/next-cluster-2026-11-24.md (f682e8f2)",
  "reviewed_rows": ["UR-13", "UR-13.1", "UR-13.4", "UR-13.8", "UR-BAN-03"],
  "recommended_rows": {
    "UR-13": "PARTIAL",
    "UR-13.1": "VERIFIED",
    "UR-13.4": "REVIEW",
    "UR-13.8": "PARTIAL",
    "UR-BAN-03": "PARTIAL"
  },
  "blockers": ["UR13-R1-B1", "UR13-R1-B2"],
  "nonblocking_findings": ["UR13-R1-NB-01", "UR13-R1-NB-02", "UR13-R1-NB-03"],
  "pre_existing_unattributed": ["tests/test_history_w4_fixes.py 8 failures (stale _render_thread stub, both files unchanged vs base)"],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; on my recommendation only UR-13.1 binds; 4 rows need fix/extra evidence; UR-A dependency remains",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite probes only"
}
```

## 1. Candidate delta (actual)

`git diff --name-status b78c28efe..HEAD` - ровно 3 файла, продукт - 1 файл, +4 строки:

| Файл | Тип | Изменение | sha256 |
|---|---|---|---|
| `services/claim_envelope.py` | M | +4 (-0): `_ROLEPLAY_MARKERS` + ветка в `classify_speech_act` перед `может быть...` | `6d1a05c06b77fc7b8f24e61fbd16530967ff688bcb0b03a772fb13bfa47a9cbd` |
| `tests/test_ur_13_memory_types_scale.py` | A | 187 строк, 5 тестов | `9e79f126ea06320db42649671591c2aa7e3eb280ccab7f5d043f8941255b1b94` |
| `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md` | A | evidence | `7cec377426e9d5fee6ed9215f1ad6ca3ea4bd293461189c5b6a3baa9b7bfc349` |

В diff отсутствуют: `database.py`/DDL/миграции, `mca_retrieval_context.py`, `summary_memory.py`,
`web/**`, `services/param_catalog.py`, `services/mca_random_source.py`, `requirements.txt`,
промпты/пороги/allocator, `requirements-map.json`, `progress_scope.json`, `workflow_state.md`.
Scope соблюдён: продуктовый фикс = только `claim_envelope.py` (разрешён планом §3 при
доказанном дефекте), остальное - тест и evidence.

## 2. Заявленный дефект: RED подтверждён, фикс GREEN

Независимый probe: base-модуль `claim_envelope.py` из `b78c28efe` импортирован рядом с HEAD.

| Текст | BASE | HEAD |
|---|---|---|
| `представь, что я космонавт` | `assert` / `accepted` | `hypothesis` / `rejected:gated_speech_act:hypothesis` |
| `я как будто космонавт` | `assert` / `accepted` | `hypothesis` / rejected |
| `это ролевая игра, я король` | `assert` / `accepted` | `hypothesis` / rejected |
| `кто я?` | `question` / rejected | `question` / rejected |
| `может быть, я врач` | `hypothesis` / rejected | `hypothesis` / rejected |

RED реальный: base записывал roleplay как personal fact (`assert`/`accepted`). По probe на
base те же входы дают `assert`/`accepted`, т.е. новый тест на base падал бы на
roleplay-строках (сам тест на base не запускался: base-модуль импортирован рядом с HEAD).
Дефект-утверждение Builder подтверждён (pillar 1/3).

## 3. Блокеры

### UR13-R1-B1 (IN_SCOPE, blocker) - маркеры гейтят легитимные first-person утверждения

`_ROLEPLAY_MARKERS = ("представим", "представь", "как будто", "ролев", "отыграем",
"сыграем")` проверяются как подстрока в любом месте текста. Прежние hypothesis-маркеры
(`может быть`, `возможно`, ...) проверяются только `startswith` - новая ветка шире по
построению.

Независимый end-to-end probe (`MemoryManager.remember_user_fact(..., target_user="вася")`,
реальная SQLite-схема, gate default ON):

| Факт (аргумент «запомни») | BASE | HEAD (`remember_user_fact`) |
|---|---|---|
| `я люблю рыбалку` | saved | **saved** |
| `мой любимый цвет синий` | saved | **saved** |
| `я играю в ролевые игры по выходным` | saved | **skipped_gated** |
| `представь себе, я купил машину` | saved | **skipped_gated** |
| `у меня голос как будто простужен` | saved | **skipped_gated** |
| `мы сыграем в шахматы в субботу` | saved | **skipped_gated** |
| `это ролевая игра, я король` | saved (дефект) | skipped_gated (ожидаемо) |
| `представь, что я космонавт` | saved (дефект) | skipped_gated (ожидаемо) |

- **Repro (функция):** `claim_envelope.gate_personal_text_write("я играю в ролевые игры по
  выходным")` -> `("rejected", "gated_speech_act:hypothesis")`; на base -> `("accepted", None)`.
- **Repro (продукт):** `MemoryManager.remember_user_fact(chat, "я играю в ролевые игры по
  выходным", target_user="вася")` -> `skipped_gated`, строка в `graph_facts` не создаётся.
- **User-visible:** `services/direct_chat_service.py:16751-16752` маппит `skipped_gated` ->
  `denied`; `handlers/direct_chat.py:557-560` отвечает фразой из
  `services/smartmodule_phrases.py:463-466` («команды памяти для меня закрыты, это привилегия
  админов» / «запоминать и забывать за тебя я не уполномочен» / «тумблер ... выключен»).
  То есть явная команда «запомни <настоящий факт>» получает неверный отказ.
- **Expected:** только явный roleplay-фрейминг -> `hypothesis`; нормальное утверждение из
  первого лица остаётся `assert`/accepted, в т.ч. через «запомни».
- **Actual:** любое вхождение `представь`/`как будто`/`ролев`/`сыграем` в текст факта
  переводит его в `hypothesis`; gate возвращает `rejected`, факт теряется.
- **Reach:** путь срабатывает для `target_user is not None` (обычный пользователь с включённым
  `memory_commands_user_enabled`; админ/владелец идёт chat-scope и не гейтится). Это ограничивает
  реальную частоту, но код-поведение и контракт функции нарушены.
- **Почему блокер:** тот же компонент и тот же класс поведения, что правит кандидат; это
  доказанная кандидатная регрессия (base accepted -> HEAD rejected) без положительного
  контрольного теста. Контракт `gate_personal_text_write` («rejected для negation/deny и
  gated speech acts; accepted иначе») для утверждений нарушен.
- **Направление фикса (не диктую реализацию):** сузить набор до roleplay-структур
  (`представь, что я` / `как будто я` / `это ролевая игра` / `ролевая игра, я` / `сыграем
  роль`), сохранив отрицание/вопрос/шутку; добавить положительные контроли
  (`я играю в ролевые игры`, `представь, я поймал щуку`) с ожидаемым accepted. Если широкий
  гейт задуман намеренно - нужен явный контракт/решение владельца, а не молчаливая смена
  поведения.

### UR13-R1-B2 (IN_SCOPE, blocker) - roleplay-ветка перехватывает joke/retell и гасит humor guard

Ветка `_ROLEPLAY_MARKERS` стоит **до** joke- и retell-проверок. Из-за этого меняется
ответный сигнал MCA-08 (`build_speech_understanding`, тот же `classify_speech_act`):

| Текст | BASE | HEAD |
|---|---|---|
| `я как будто космонавт))` | `joke_candidate`, `humor_risk=True`, `active=True` (рендерится humor-строка) | `hypothesis`, `humor_risk=False`, `active=False` |
| `представь, я король))` | `joke_candidate`, `humor_risk=True`, `active=True` | `hypothesis`, `humor_risk=False`, `active=False` |
| `говорят, как будто я уехал` | `retell` | `hypothesis` |
| `представь, я не приду` | `assert`, `negation=True`, hint `act=assert negation` | `hypothesis`, hint `act=hypothesis negation` |

- **Actual:** для roleplay-шуток (`...))`) исчезает `<Speech_Understanding>` humor-guard
  «Сообщение похоже на шутку... не превращай в биографический факт»
  (`claim_envelope.render_speech_block`, вызывается в `direct_chat_service.py:6426/12068/12940`);
  для `говорят, как будто ...` теряется `retell` (и `evidence_policy.is_attributed_speech`
  перестаёт распознавать такую фразу как чужую речь); меняется L1-hint
  (`direct_chat_service.py:8220-8244` -> `speech_hints` в prompt).
- **Expected:** новый roleplay-акт не должен понижать уже существующие joke/retell-сигналы;
  humor guard для шуток сохраняется (особенно когда цель строки - «шутки/roleplay не
  подтверждают факт»).
- **Почему блокер:** доказанная кандидатная регрессия в общем классификаторе, затрагивающая
  ответный путь всех пользователей (включая владельца), а не только memory-команду.
- **Фикс:** либо проверять roleplay после joke/retell, либо не менять humor_risk/retell для
  текстов, которые уже классифицируются как шутка/пересказ; добавить контроль
  `build_speech_understanding("я как будто космонавт))").humor_risk is True`.

## 4. Что проверено и подтверждено

- **Taxonomy:** `FRAGMENT_KINDS` = 5 (`user_statement/chat_event/bot_statement/
  summary_inference/external_evidence`); `fragment_kind(unknown) -> chat_event`;
  `row_to_fragment` даёт user->`user_statement`/primary, bot->`bot_statement`/supporting;
  `authority_for_kind`: summary->background, external/user->primary. Тест проходит.
- **Gate:** joke/roleplay/question/hypothesis -> `rejected` + `gated_speech_act:*`;
  `bot_statement` finding, `stable_trait_claim_allowed` False. Проверено чтением
  `classify_finding_kind`/`stable_trait_claim_allowed` и прогоном теста.
- **Identity/dedup:** `source_id` `msg:10`/`msg:11`, `speaker_uid` 42/43; два фрагмента с
  одинаковым текстом не сливаются по смыслу; `_dedup_fragments` считает дубль и сохраняет
  первого (`speaker_uid=42`). Замечание по формулировке - NB-03.
- **Scale (реальная SQLite):** 20 000 строк в штатной `smart_messages` (`DatabaseService`,
  `:memory:`); `get_recent_messages(chat, 2000)` вернул ровно 2000 строк (ts 18001..20000),
  instrumented `execute` показал 4 страницы с `LIMIT ? <= 500`, параметра 20000 нет;
  `search_messages_fts` нашёл `id=1` (`timestamp=1`, старше окна 2000). Код
  `database.py:8705-8736` подтверждает keyset-пагинацию `_RECENT_MESSAGES_PAGE_SIZE=500`.
- **Stores/providers:** кандидат не меняет драйверы/БД/эмбеддинги; `embedding_control_plane`
  и др. не тронуты (diff). Тест 5 - только presence-check (NB-01).
- **Конфиг/флаги:** новых флагов/порогов нет; гейт живёт под существующим
  `MCA_CANONICAL_ATTRIBUTION_ENABLED` (default True, проверено
  `mca_gates.canonical_attribution_enabled() == True`).

## 5. Прогоны (фактические, Windows worktree, `-p no:cacheprovider`)

`C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

| Набор | Результат |
|---|---|
| `tests/test_ur_13_memory_types_scale.py` | **5 passed** (3.47s) |
| `test_ur_13_memory_types_scale` + `test_mca22_core_round1027` + `test_mca22_truthset_round1027` + `test_mca08_character_speech` + `test_memory_commands` + `test_graphrag_memory` + `test_direct_context_composer_asap3` + UR-10/11a/11b/12 | **468 passed** (34.36s) |
| Affected 327 (`test_ur_turn_engine`, `test_er08_limits_context`, `test_p0b_current_question_priority`, `test_asap2_boundary_marker`, `test_direct_l1_l1d_contract`, `test_evol_evidence_window`, `test_ur_context_selection`, `test_ur_bot_output_history`) | **327 passed** (15.96s) |
| 89 (`test_asap7_direct_l1`, `test_ur_b_live_wiring`, `test_ur_d_writer`, `test_ur_e_speech`) | **89 passed** (9.33s) |
| 241 (`test_ur_f_inspector_step1`, `test_direct_chat`, `test_history_isolation`) | **241 passed** (23.10s) |
| `tests/test_mca08_character_speech.py` | **50 passed** (4.52s) |
| UR-C-3/11a/11b/10/live (`test_ur_c_3_live_proof`, `test_ur_11_single_owner`, `test_ur_11_writer_fallback`, `test_ur_10_no_pre_truncation`, `test_ur_c_2_live_wiring`) | **50 passed** (8.16s) - композиция не совпала с заявленными 60 (NB-02) |
| `py_compile` (`claim_envelope.py`, новый тест) | rc=0 |
| `git diff --check b78c28efe..HEAD` | rc=0 |

Существующие тесты не менялись; ослабления assertions в diff нет (только +4 строки продукта
и новый файл). Заявленные Builder 327/89/241/50 воспроизведены точно; 468 - мой
расширенный набор; «330»/«170» и «60» не воспроизводимы без списка модулей (NB-02).

**Pre-existing, не атрибутируется кандидату:** `tests/test_history_w4_fixes.py` - 8 failed,
27 passed. Причина: локальный stub `_Svc._render_thread(self, chain, suffix_map, limit,
trigger_message_id=None, truncate=True)` (`tests/test_history_w4_fixes.py:668`) не принимает
`projection`/`emit_quote`/`out_lines`, а `services/direct_chat_service.py:11907` их передаёт
(`TypeError`). И тест, и `direct_chat_service.py` отсутствуют в diff кандидата, т.е. файлы
байт-идентичны base - падение pre-existing. Base-прогон отдельно не повторял (структурное
доказательство по diff + сигнатуре; заявление Builder о base-репродукции согласуется).

## 6. Строки (рекомендация; карту не правлю)

- **UR-13 - PARTIAL.** Acceptance перечисляет SQLite/PostgreSQL, `mca_retrieval_context`,
  FTS, graph/vector facts, `lore_stories`, провайдер эмбеддингов. Кандидат реально доказывает
  SQLite + FTS-запрос; `mca_retrieval_context.retrieve`, graph/vector, `lore_stories`
  проверены только `callable`/`hasattr` (NB-01), PG не прогонялся (честное ограничение плана).
  Для VERIFIED нужно либо явно переиспользовать уже VERIFIED evidence UR-C-3/UR-13.2/13.3/13.6
  по этим механизмам, либо добавить минимальный real-SQLite probe `retrieve`/lore.
- **UR-13.1 - VERIFIED (static/diff).** Кандидат не вводит нового хранилища/провайдера/модели
  эмбеддингов, не меняет `config`/`requirements.txt`/индексацию; diff - только
  `claim_envelope.py` + тест + evidence. Это ровно «оставить как есть». Привязывать на
  исправленном tip (после B1/B2 diff останется тем же по scope).
- **UR-13.4 - REVIEW.** Типы разведены, joke/roleplay/question/hypothesis гейтятся; но
  B1 делает гейт шире контракта, а положительный контроль «настоящий факт сохраняется»
  в новом тесте отсутствует; taxonomy-часть частично тавтологична (NB-01). После фикса B1/B2
  + positive-controls - кандидат на VERIFIED (с переиспользованием taxonomy-evidence UR-C-2/3).
- **UR-13.8 - PARTIAL.** Доказаны `get_recent_messages` (4x<=500, ровно 2000 строк) и FTS
  старше окна; `get_smart_window`/`search_long_term` (названы в плане §2) не упражнялись.
  Literal «миллионы» не симулируются - это принятое ограничение плана; PG - release-gate.
  Для VERIFIED: либо 1-2 assertions на `get_smart_window`/`search_long_term` LIMIT, либо
  явное переиспользование UR-12.5/UR-11 evidence.
- **UR-BAN-03 - PARTIAL.** Доказано «нет расширения лимитов» (diff) и bounded-чтение одного
  канала; «решают provenance/целостность/релевантность» в этом кандидате не упражнялось
  (это UR-11/UR-12/UR-09, уже VERIFIED). Для VERIFIED нужно явно сослаться на эти строки
  в binding или добавить один relevance/provenance probe. **Whole UR-C не закрыт**;
  release gate остаётся RED; после связывания только UR-13.1 счётчики не достигают 189/73.

## 7. Nonblocking findings

- **UR13-R1-NB-01 (test strength, BACKLOG_ONLY).** В новом тесте есть тавтологичные
  проверки: `len({4 константы}) == 4`; `"embedding" in embedding_control_plane.__name__`;
  `fragment_kind("joke"/"roleplay") == chat_event` проверяет только fallback, не реальный
  producer. Это не ломает доказательство (реальный proof - diff + существующие UR-C тесты),
  но не усиливает его. Рекомендация: в следующем тесте проверять producer-путь
  (`build_context_selection` с summary/external фрагментами -> authority), а не имена.
- **UR13-R1-NB-02 (evidence reproducibility, BACKLOG_ONLY).** Builder приводит агрегаты
  330/327/89/241/60/50/170 без списков модулей/команд. Я воспроизвёл 327/89/241/50 точно,
  «60» не совпало (мой набор дал 50), «330»/«170» не проверяемы без состава. Рекомендация:
  в evidence фиксировать точные команды/списки модулей.
- **UR13-R1-NB-03 (evidence wording, BACKLOG_ONLY).** Заявление «dedup по source_id» неточно:
  `_dedup_fragments` (`direct_context_composer.py:1826-1830`) использует
  `(tg_message_id, part_index)`, когда tg-id есть; в тесте оба фрагмента имеют
  `tg_message_id=10`, т.е. слияние идёт по tg-id, а не по `source_id`. Семантика
  (дубль не теряет identity) проверена верно; поправить формулировку в следующем evidence.

## 8. Ограничения и RFL

- **Не проверялось (честно):** PostgreSQL (план: release-gate), literal millions (принятое
  ограничение), `mca_retrieval_context.retrieve`/lore/graph/vector в этом кандидате,
  production/deploy/SSH/LLM (не вызывались), visual gate (UI не менялся - не применим).
- Тест 4 вставляет FTS-строку вручную (`INSERT INTO smart_messages_fts`) после raw-seed:
  это доказывает query-layer retrieval старой строки, но не реальный ingest-путь; UR-C-3/09.1
  уже покрывают real-FTS, поэтому это ограничение, не дефект.
- Наблюдение (pre-existing, не атрибутируется): `personal_fact_gated` с reason
  `gated_speech_act:hypothesis` эмитит `mca_event unmapped reason_code`
  (`unmapped:<sha8>`) - кода в `services/mca_events.py` нет; base гейтил hypothesis тем же
  reason, кандидат лишь увеличивает частоту (снимается фиксом B1).
- RFL без изменений: `UR12-R1-NB-01..03`, `UR11A-R1-NB3`, `UR11-RFL-01/02/03/05`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. Новых гейтов/DDL/флагов/порогов/
  allocator/LLM нет; owner QA не назначался.
- В больших батчах наблюдалось `closed N leaked aiosqlite connection(s)` (39/7); отдельный
  прогон нового теста предупреждения не дал, новый тест закрывает соединение в `finally`.
  Источник предупреждения в этом ревью не изолирован (test hygiene, не функциональный дефект).

## 9. Очистка

Temp probes `C:\Users\main\AppData\Local\Temp\opencode\ur13-probe\{probe.py,probe_mm.py,
probe_speech.py,claim_envelope_base.py}` удалены после прогона. В репозитории создан только
этот артефакт; продукт/тесты/карта/`progress_scope.json`/`workflow_state.md` не менялись.
