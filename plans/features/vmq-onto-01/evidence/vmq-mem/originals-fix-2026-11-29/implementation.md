# VMQ Memory_Originals → Writer (composer/live-selection) — corrective 2026-11-29

Дефект: независимое ревью VMQ TIME-04 r1 (F1, HIGH) — слой `<Memory_Originals>`
собирается, но не доходит до Writer на composer-пути прямого чата.
Ревью r1 этого фикса (`review-r1.md`, NEEDS_FIXES) добавило F1: доставленный слой
дублировал `<Old_Episode>`; инкремент r2 (эта версия) устраняет дубль.
Ревью r2 (`review-r2.md`, NEEDS_FIXES, F1-R2) обнаружило, что fallback по
`text+timestamp` мог ошибочно подавить две разные строки без Telegram ID;
адресный corrective ниже переводит этот случай на стабильный local ID и
fail-open при отсутствии любой стабильной идентичности.

Сеть/LLM не вызывались. Деплой не выполнялся.

---

## 0. Базовая точка (важно: база задания была неверной)

Задание: worktree `vmq-mem-originals-fix-…`, ветка
`feat/vmq-mem-originals-2026-11-29`, «база/HEAD `a4c654d96` (продуктовые байты =
прод 2.58.275 `8daef97c8`)».

Факт (проверено до любых правок):

```
$ git rev-parse HEAD                -> a4c654d96ac05a8f2350a09a30a164f69732345f
$ git merge-base HEAD 8daef97c8     -> 3193b657cab13c60e5c8d2275b8bba21817ce84b
$ git merge-base --is-ancestor 8daef97c8 HEAD   -> rc=1 (НЕ предок)
$ git rev-list --count 3193b657..8daef97c8      -> 2414
$ git rev-parse a4c654d96:services/direct_chat_service.py -> 71dc16c2b0232990…
$ git rev-parse 8daef97c8:services/direct_chat_service.py -> 393c673f1d2ae22a…
```

`git grep -n "Memory_Originals" a4c654d96 -- "*.py"` → **0 совпадений**:
на этой базе самого слоя оригиналов нет (`_collect_originals`,
`_render_rag_originals`, `_wrap_rag_block` отсутствуют). Ветка была срезана с
`master` (docs-история), а не с продуктовых байтов прода. Фикс на такой базе
физически не мог бы попасть в прод.

Действие: ветка сброшена на вершину `release/2.58.275` — `07eb6302d`, чьи
продуктовые байты равны проду 2.58.275:

```
$ git diff --name-only 8daef97c8 07eb6302d
  (только plans/features/unified-reply/evidence/release-2.58.275/* и
   plans/features/unified-reply/evidence/p0t-reply-01-2026-11-28/review-r2.md)
$ git rev-parse 07eb6302d:services/direct_chat_service.py
  393c673f1d2ae22afac63c95e8dd96a968308554   (= 8daef97c8)
```

Документные коммиты `a4c654d96` (backlog-строка дефекта, workflow_state)
сохранены в `master` как есть и не потеряны. Итоговый tip указан в отчёте.

---

## 1. Корень исходного дефекта (фактический код, прод-байты)

Composer/live-selection путь строит Writer payload заново из фрагментов и
готовый текст блока не читает:

1. `services/direct_chat_service.py` (`_build_rag_block`):
   `originals_rows = list(self._rag_originals)` →
   `originals_text = self._render_rag_originals(originals_rows, projection=…)`
   (строка `<Memory_Originals>` + канонические строки с реальными датой/автором/
   ID); дальше `content = f"{originals_text}\n{content}"` и
   `self._wrap_rag_block(content)` — то есть в САМОМ блоке оригиналы есть.
2. На composer-пути этот блок в payload не используется: `_build_user_content`
   кладёт его в `blocks` и передаёт `_rag_out` как `rag_memory` в
   `_compose_user_content` (`live_selection=True`).
3. `_compose_user_content` строит selection из `rag_memory["rows"]` —
   ТОЛЬКО факты; оригиналов там нет по построению (`_collect_originals` кладёт
   их в `_rag_originals`, `out_memory["rows"]` заполняется только
   `kept`-фактами).
4. `_materialize_selection` пересобирает
   `blocks["rag"] = f"<RAG_Memory>\n{body}\n</RAG_Memory>"` из фактовых
   фрагментов; слой оригиналов фрагментом не был → в Writer payload его нет.

Дополнительно: при нулевых фактах `_build_rag_block` выходил раньше и
`out_memory` вообще не заполнялся — целевой случай (только оригиналы) терял
весь блок памяти, не только слой.

RED-подтверждение на базе (лог `raw/red-base.txt`).

---

## 2. Диффы

### 2.1 `services/direct_context_composer.py` (+42)

* новый `fragment_from_memory_originals(text, *, source_id, first_ts, count,
  role, memory_tier)` (`:2266`) — типизация уже собранного слоя для ЕДИНОГО
  allocator'а: `kind=KIND_CHAT_EVENT`, `role=ROLE_MEMORY`,
  `authority=AUTHORITY_PRIMARY`, `memory_tier=3`, `compressible=False`
  (частичное сжатие разорвало бы парный тег), `source_id` с префиксом
  `originals:` (та же схема, что `supplement:`/`episode:`), пустой текст → None;
* имя добавлено в `__all__`.

### 2.2 `services/direct_chat_service.py`

Доставка слоя:
* `_build_rag_block:18599-18616` — публикует строки слоя в `out_memory`
  (`originals_rows`) ДО веток раннего выхода «фактов нет»; текст в трассу не
  копируется (как `rows`);
* `_compose_user_content:13420-13441` — фильтрует строки против дословного
  слоя payload, рендерит текст владельцем формата (`_render_rag_originals`) и
  передаёт в `_build_l2_selection_candidates` (source_id `originals:<chat_id>`);
* `_build_l2_selection_candidates` — аддитивные kwargs, фрагмент добавляется в
  `memory` перед фактами;
* `_materialize_selection:5288-5320` — отдельная корзина `originals:`; строки
  берутся verbatim, факты как раньше; тело блока = оригиналы + факты, один
  `<RAG_Memory>`; блок строится и при нулевых фактах;
* `_event_blocks` и `_trace_selection_dropped` — слой атрибутируется блоку
  `rag` в существующей трассе (без новых полей).

Дедуп дословных слоёв (r2, F1 ревью r1):
* `_verbatim_message_key:1113` — устойчивый ключ: `tg_message_id`, иначе
  нормализованный текст + реальный `timestamp` (R16);
* `_verbatim_keys:1133`, `_verbatim_keys_of_fragments:1144` — ключи строк
  episode-сборщика и дословных фрагментов live-ноги памяти
  (`collect_memory_fragments` → `<Old_Episode>`);
* `_originals_excluding_keys:1168` — из оригинала остаётся только то, чего нет
  в дословном слое payload;
* `_compose_user_content:13117-13125` — ключи episode-строк published per-turn
  (`self._rag_verbatim_keys`), `:13426-13431` — union с ключами live-ноги и
  фильтр строк оригинала; `_build_user_content:12012` сбрасывает ключи на входе
  хода, `_apply_plan_memory_scope:18901` — после пересборки блока;
* `_build_rag_block:18603-18607` — тот же фильтр для своего блока
  (legacy/plan-пересборка).

Не изменялись: `_PAYLOAD_LIMIT=1800`/обрезка блоков (G5), промпты, канон,
инструкции LLM, retrieval/селектор, темпоральная политика, legacy-путь
(composer OFF).

---

## 3. Решение по F1: какой слой сохраняет вхождение

Выбрано: **вхождение сохраняет episode-слой (`<Old_Episode>`), слой оригиналов
доставляет только не покрытую им речь.**

Почему так:
* episode-строки — это тот же дословный текст с датой/автором/ID, уже бывший в
  базовом payload; для Writer различие «episode vs originals» не смысловое, а
  блоковое, поэтому вторая копия не добавляет информации;
* span-контекст эпизода (соседние реплики) имеет ценность только целиком:
  удаление из него «дубля» дырявит контекст, ради которого слой существует
  (поэтому не выбран обратный вариант);
* дедуп по ключу не меняет текст/порядок/даты оставшихся строк и не требует
  менять episode-сборщик, его капы и трассу;
* в сценарии полного покрытия payload байт-в-байт равен базовому
  (`selection_with_originals` в parity — тот же sha256, что на базе), то есть
  регрессии нет; слой оригиналов проявляется ровно там, где episode-слой
  материал не доставил.

Следствие, зафиксированное как ограничение: при полном покрытии
`<Memory_Originals>` в блоке отсутствует; под сильным давлением бюджета
episode-фрагмент (tier 4) может быть вытеснен раньше оригинала (tier 3), и
тогда сообщение не попадёт ни в один слой — ровно как на базе, где слоя
оригиналов не было (см. §7).

---

## 4. RED/GREEN (test-first)

Новый контрактный набор: `tests/test_vmq_mem_originals_writer_delivery.py`
(8 тестов: реальный `_build_user_content`/`_apply_plan_memory_scope` + реальная
temp-SQLite, синтетика). Год оригиналов относительный
(`ORIGINAL_YEAR = now.year - 1` — всегда внутри окна `author_window` из трёх
завершённых лет), поэтому контракт не протухает, а M2 остаётся различимой.

| # | контракт |
|---|---|
| 1 | composer ON: `<Memory_Originals>` в Writer content, год из `sent_at`, одна копия каждого блока (`count == 1`), покрытая episode-слоем речь не дублируется |
| 2 | composer ON: факты того же среза остаются в ОДНОМ `<RAG_Memory>` перед… (оригиналы перед фактами), покрытые строки не дублируются |
| 3 | composer OFF: legacy-доставка сохранена, selection-аллокатор не исполняется (`allocate_selection` == 0) |
| 4 | негативный контроль: без строк `author_window` слой не рисуется |
| 5 | **F1**: БЕЗ подмены episode-слоя каждое сообщение входит ровно один раз (3, не 6); вторая копия в оригиналы не идёт |
| 6 | **F1**: не покрытая episode-слоем речь доходит слоем оригиналов (с реальной датой), покрытая — нет |
| 7 | **F1/F3**: plan-пересборка `<RAG_Memory>` не возвращает дубль episode-строк (исполнено, не «по коду») |
| 8 | юнит: ключ дедупа — tg-id, иначе нормализованный текст + sent_at |

```
$ pytest tests/test_vmq_mem_originals_writer_delivery.py -q
BASE (product code 07eb6302d)        : 5 failed, 3 passed   exit=1  (raw/red-base.txt)
PREV CANDIDATE (4044ce7b3, без дедупа): 6 failed, 2 passed   exit=1  (raw/red-previous-candidate.txt)
FIX                                  : 8 passed            exit=0  (raw/green-new-suite.txt)
```

На `07eb6302d` падают контракты доставки (слоя нет вовсе); на `4044ce7b3`
дополнительно падают тесты дедупа (6 вхождений вместо 3).

Проверено и то, что тесты не маскируют production-слой: пересечение в реальном
ходе даёт не только `_build_old_episodes`, но и live-нога памяти
(`collect_memory_fragments`), поэтому тесты F1 идут без `_stub_episodes`.

---

## 5. Мутации (raw/mutation-m1.txt, -m2.txt, -m3.txt)

* **M1** — убрать публикацию слоя (`if out_memory is not None and
  originals_rows:` → `if False and …`): **4 failed**, 4 passed, exit=1.
* **M2** — подменить реальный `sent_at` строки на текущее время в
  `_collect_originals`: **2 failed**, 6 passed, exit=1 (строка оригиналов
  получает текущий год).
* **M3** — отключить дедуп (`_originals_excluding_keys`: `blocked = set()`):
  **6 failed**, 2 passed, exit=1 (дубли и счётчики блоков).

После отката мутаций `git hash-object services/direct_chat_service.py`
совпадает с состоянием до мутаций, набор 8 passed.

### 5.1 F1-R2 corrective: identity-safe fallback

Изменён только ключ дословной дедупликации:

* порядок идентичности теперь `tg:<tg_message_id>` → `msg:<smart_messages.id>`;
* fallback по нормализованному `text+timestamp` удалён: эти поля не являются
  идентичностью и могли склеить две отдельные реплики;
* при отсутствии обоих ID `_verbatim_message_key` возвращает `None`, а
  `_verbatim_keys` не добавляет `None` в blocked-set, поэтому фильтр fail-open;
* для composer-фрагмента local ID извлекается из существующего `source_id`
  `row:<smart_messages.id>`. Фрагменты без Telegram/local ID также не блокируют
  оригиналы.

Новые targeted-контракты в `tests/test_vmq_mem_originals_writer_delivery.py`:

* две строки без `tg_message_id` с одинаковыми text+timestamp, но разными
  `smart_messages.id`, сохраняются отдельно: episode-строка с id=31 блокирует
  только id=31, id=32 остаётся в `<Memory_Originals>`;
* строка без обоих стабильных ID возвращает `None` и не блокируется самой собой.

```
FIX r2 corrective: 10 passed, exit=0 (raw/green-r2-f1.txt)
M3 (dedup disabled): 7 failed, 3 passed, exit=1 (raw/mutation-m3-r2.txt)
Focused 17 files: 389 passed, exit=0 (raw/suites-focused-r2.txt)
Parity: exit=0 (raw/parity-fix-r2.txt)
```

M3 остаётся отрицательной проверкой: отключение фильтра ломает как исходные
F1/F2-контракты, так и два новых identity-контракта. Старые base↔fix broad
сравнения r2 сохранены без изменений в `raw/suites-fallback-soul1-base.txt`,
`raw/suites-fallback-soul1-fix.txt`, `raw/suites-memory-base.txt` и
`raw/suites-memory-fix.txt`: соответственно `9 failed, 145 passed` и
`3 failed, 184 passed` на обеих сторонах; адресный F1-R2 corrective не меняет
их классификацию.

---

## 6. Паритет (raw/parity-base.txt, raw/parity-fix.txt)

Harness: `parity_harness.py`, запуск
`PYTHONPATH=. python plans/features/vmq-onto-01/evidence/vmq-mem/originals-fix-2026-11-29/parity_harness.py`
из корня worktree; sha256 финального user-content + счётчики вхождений/блоков:

| сценарий | база (07eb6302d) | фикс |
|---|---|---|
| composer OFF, оригиналы+факт | `056ef5467134f622…a0966e`, stem=3, orig=1 | идентично (sha, stem=3, orig=1) |
| composer ON, ТОЛЬКО факт (нет строк author_window) | `c1f3c73fb3567bdd…a408d76`, stem=0, orig=0 | идентично |
| composer ON, оригиналы полностью покрыты episode-слоем | `ef879e5548ff87ec…6926db`, stem=3, orig=0 | идентично (sha тот же, stem=3, orig=0) |

То есть вне целевого случая байт-паритет точный, а в сценарии полного покрытия
фикс воспроизводит базовый payload байт-в-байт (дубля нет). Слой оригиналов
проявляется только для не покрытой episode-слоем речи — это проверяет тест 6
(с фиксированным бюджетом `_force_budget`, где покрытие episode-слоя уже).

---

## 7. Прогоны существующих наборов

Focused (все зелёные):

```
pytest tests/test_vmq_mem_originals_writer_delivery.py \
       tests/test_direct_context_composer_asap3.py tests/test_ur_c_2_live_wiring.py \
       tests/test_ur_context_selection.py tests/test_p0_memory_relevance_r1.py \
       tests/test_p0_memory_relevance_r2.py tests/test_vmq_oldrow_person_delivery.py \
       tests/test_ur_c_3_real_fts.py tests/test_p0_row_media_marker_live_selection.py \
       tests/test_direct_chat.py tests/test_history_isolation.py \
       tests/test_ur_b_tool_evidence.py tests/test_ur_c_final_a.py \
       tests/test_ur_11_writer_fallback.py tests/test_ur_10_no_pre_truncation.py \
       tests/test_ur_14_bot_output_history.py tests/test_ur_21_18_reserve.py -q
-> 387 passed  exit=0   (raw/suites-focused.txt)
```

Broad (ПРЕДСУЩЕСТВУЮЩИЕ падения, идентичные на базе — не от этого фикса):

```
pytest tests/test_direct_fallback_recompose_asap32.py tests/test_auto_budget_asap31.py \
       tests/test_speech_p0_a2_memory.py tests/test_mca07_retrieval_context_round1027.py \
       tests/test_soul1_composer_parity_off.py tests/test_mca08_character_speech.py \
       tests/test_smart_exec_memory_scope.py tests/test_evol_rc_accept_fixes.py -q
BASE : 9 failed, 145 passed  exit=1   (raw/suites-fallback-soul1-base.txt)
FIX  : 9 failed, 145 passed  exit=1   (raw/suites-fallback-soul1-fix.txt)

pytest tests/test_memory_unified_retrieval.py tests/test_memory_unified_retrieval_06.py \
       tests/test_mem_time_asof.py tests/test_mem_time_l1_scope.py tests/test_mem_time_policy.py \
       tests/test_mem_time_profile.py tests/test_unified_reply_ur_b_review_fixes.py \
       tests/test_ur_11_single_owner.py tests/test_ur_acceptance_trace.py -q
BASE : 3 failed, 184 passed  exit=1   (raw/suites-memory-base.txt)
FIX  : 3 failed, 184 passed  exit=1   (raw/suites-memory-fix.txt)
```

Причина падений вне scope: устаревшие двойники `_build_rag_block` с узкой
подписью (без `author_uid`) в `test_mem_time_l1_scope`, дампы/адаптеры
soul1/fallback. Множества падений на базе и фиксе совпадают.

---

## 8. Ограничения / что не проверено

* **F4 (Info, tier).** Фрагмент оригиналов — `ROLE_MEMORY`, `memory_tier=3`
  (класс retrieval-памяти UR-C-2a), `authority=AUTHORITY_PRIMARY`,
  `compressible=False`. В аллокаторе это P2; при давлении бюджета шаг
  `memory_tier_3` снимает более старые фрагменты первыми, поэтому старые
  оригиналы могут уйти раньше более свежих фактов. Floor для слоя НЕ вводился
  (это новая политика вытеснения, отдельное решение); при нормальном бюджете
  (3–12 коротких строк) ограничение не проявляется. Гарантию «оригиналы
  доходят всегда» этот фикс не заявляет.
* **F3 (evidence accuracy).** Утверждение прежней версии evidence «plan-scope
  покрыт прежними тестами» неверно: `tests/test_mem_time_l1_scope.py::
  TestPlanScopeReachesRagBlock` падает и на базе, и на фиксе (3 failed) из-за
  двойника `_build_rag_block` без `author_uid`. Взаимодействие с
  `_apply_plan_memory_scope` в этом инкременте **исполнено** тестом 7 (реальный
  метод, синтетический L1-план): после пересборки дублей нет.
* Живой LLM-путь не проверялся (сеть/LLM запрещены заданием): проверен
  продуктовый код сборки payload и финальный user-content, а не ответ модели.
* Дедуп покрывает дословные message-слои: строки episode-сборщика
  (`episode_stats["rows"]`) и дословные реплики live-ноги памяти
  (`collect_memory_fragments`). HA-supplement (`history_supplement`) — отдельный
  помеченный слой вне-диапазонного материала, в дедуп не входит.
* Дедуп выполняется до аллокации: если episode-фрагмент (tier 4) будет вытеснен
  при давлении, сообщение не вернётся через оригиналы — это не хуже базы (там
  слоя оригиналов не было), но и не гарантия доставки.
* Не менялись `_PAYLOAD_LIMIT=1800` и обрезка блоков (отдельный дефект G5).
* Формат строк оригиналов (`[дата | uid [uid] | tg:ID]: текст`, без имени —
  `_collect_originals` не заполняет `author_name`) — прежнее поведение
  владельца формата; в этом инкременте не менялось.
