# Independent review — D1 corrective (VMQ-MEM-07 five-class, class 3)

Reviewer-сессия (independent). Read-only: продукт, тесты, планы, `progress_scope.json` не изменялись.

## 0. Объект ревью (что фактически проверено)

| Поле | Значение |
|---|---|
| Ветка | `fix/vmq-period-fill-loss` |
| Финальный tip (фактически проверен) | `b34cd21d184f28a0442eee21904eb9f8d4f69c11` |
| Tree tip | `f54b02240231e071c0ad2b609c1963590cb3df92` |
| База | `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` (2.58.259) |
| Фикс-коммит | `c92307c2e308ed610cbc2ccdc985a175d44e619c` |
| Evidence-коммиты | `68b1a9802`, `b34cd21d1` (только `plans/`) |
| Изменения кода | `git diff --numstat 1defb4e05..tip`: `services/direct_chat_service.py` **+12/−2**, `tests/test_vmq_mem_slice_d.py` **+67/−0** |
| Хэши файлов на tip | `direct_chat_service.py` = `389AAE2DE05F7721C7086A436AE1F9EC72A1667E24172BE4C3B40933F0CEFCA8`; `test_vmq_mem_slice_d.py` = `B42048BB560C12EC47CCCF9E27D0EC8113CA5690CFC9015FD162EBCA4F173440`; `mca_retrieval_context.py` = `CAECBBA941DE2FB06862D6E281281A50CACAD61D08C7B4F51E64962A9CE917F4` (= база, 0 diff) |
| Состояние worktree | чисто (`git status --porcelain` пуст) |

Проверка идентичности tip относительно проверенного ранее `68b1a9802`:
`git diff c92307c2e..b34cd21d1 -- services tests` — **пусто** (evidence-коммиты код не трогают).

## 1. Требования / источники

* D1 как product finding: `plans/features/vmq-onto-01/evidence/vmq-mem/five-class-2026-11-28/index.md` §5, sha256 `1B2AE3E7209FCFF18A58A0550613F765F0B85185357700369449A82AD3D27EAF` (= `1b2ae3e7…`, совпал).
* Механика подтверждена независимым ревью: `…/review-mem07-r2.md` §4.4/§7, sha256 `07851F1A2B89A8157CED94691766EFF911E4D41C95857AABAC128DF3CA2986DB` (= `07851f1a…`, совпал). Там место дефекта указано как `_rag_append_profile_rows` (строки 18135–18139 в `886d11073`) + `_rag_append_period_rows` (строка 18029) — то есть **в `services/direct_chat_service.py`**, не в `mca_retrieval_context.py`.
* Builder evidence: `…/vmq-mem/d1-period-fill-2026-11-28/` — `index.md` sha256 `4FCD87D18FE675A98324C975C9985A8F290A15F85CD0CAACE2F43AF67F45E853` (= `4fcd87d1…`, совпал), `builder-verification.md` `742F76272BE551FC31BAE7C038DB0174D503D1E0748061192359AF6E042AB65A` (= `742f7627…`, совпал), плюс `red-base-…`, `green-fix-…`, `mutation-a/b/c`, `probe_chain.py` + выходы, `run-vmq/run-unified/run-dcs`, `sha256.txt`.
* Целостность evidence-каталога: все 13 строк `sha256.txt` перепроверил `Get-FileHash` — **13/13 OK**, `make_sha256.py` воспроизводит тот же файл.

## 2. Что я проверил лично (три столпа)

### 2.1 Реализация и вызывающие пути (чтение кода)

`services/direct_chat_service.py:18226–18241` (`DirectChatService._rag_append_profile_rows`):

* `bound` не изменён: `subject_role or authored_by_subject` по `profile_rows` (18226–18227).
* `admissible` считается **до** удаления: фильтр `not _prov.is_self_referential_origin(row.get("origin"))` (18235–18237); `origin` действительно попадает в meta-строки — `_rag_meta_from_record` кладёт `"origin"` (строка 18262), поэтому фильтр не вырожден.
* удаление `period_fill` теперь под условием `allow_replace and bound and admissible` (18238) — прежние два условия сохранены без ослабления.
* в `_rag_append_period_rows` передаётся `admissible` вместо `profile_rows`; внутри этой функции тот же origin-фильтр уже есть (18120) → передача `admissible` эквивалентна по результату, это подстраховка, а не второе изменение семантики.
* база не режется: условие удаляет только строки с `period_fill=True` (18239–18240); `base_rows_dropped`/`subject_scope_no_replace` формируются в другом месте (17785–17803) и не тронуты.
* вызывающие: 17626 (`allow_replace=False`, свободные слоты) и 17861 (`allow_replace=bool(replace_allowed)`, plain/historical). Для 17626 изменение неактивно (guard требует `allow_replace`), для 17861 — целевой D1-путь.
* `_rag_last_rows`/trace-статистика (`period_fill`, `subject_scope_no_replace`, `breadth_used`) не затронуты diff-ом.

### 2.2 RED / GREEN (мой независимый прогон, разные деревья)

| Прогон | Дерево | Результат |
|---|---|---|
| RED | `1defb4e05` + новый тест-файл кандидата | **1 failed, 2 passed** — `test_bot_origin_profile_keeps_accepted_old_period_row`: `AssertionError: принятая строка старшего периода потеряна` (test_vmq_mem_slice_d.py:1046) |
| GREEN | tip `b34cd21d1` | **3 passed** (`bot_origin_profile`, `admissible_profile`, `subject_material_replaces_generic`) |
| Дифференциальный контроль | `1defb4e05` | `test_admissible_profile_replaces_period_row_but_not_base` — **passed на базе** (контроль не является «новым поведением») |

RED-причина ровно та, что заявлена: строка `5567` (2025, `period_fill=True`) исчезает после профильного шага.

### 2.3 Мутации (воспроизведены мной на tip, каждый раз с восстановлением и сверкой хэша)

| # | Мутация | Результат |
|---|---|---|
| a | вернуть прежний порядок: `if allow_replace and bound:` + передача `profile_rows` | **1 failed, 2 passed** — падает `test_bot_origin_profile_keeps_accepted_old_period_row` (тот же assert, строка 1046) |
| b | снять guard `allow_replace`: `if bound and admissible:` | **1 failed, 2 passed** — падает `test_subject_material_replaces_generic_period_row` (`assert generic in out2`, строка 1000), т.е. Slice D («auto не заменяет базовый срез») реально защищён |

После каждой мутации `git checkout -- services/direct_chat_service.py`; итоговый хэш файла снова `389AAE…CFCA8`, `git status` чист.

### 2.4 Риск-контрпримеры (мой собственный probe, не тесты Builder-а)

`probe.py` (stub-БД, прямой вызов `_rag_append_profile_rows`) прогнан **на обоих деревьях**, выводы сравнены:

| Сценарий | База `1defb4e05` | Tip `b34cd21d1` | Вывод |
|---|---|---|---|
| (a) профиль только `bot_direct_reply`, старшей строки нет | 10 базовых | 10 базовых | SAME — прежнее поведение |
| (a2) то же + принятая старшая строка 5567 | 8 (5567 потеряна) | 9 (5567 сохранена) | DIFF — целевой D1-шов |
| (a3) оба профиля (`about`+`subject`) bot-origin + старшая строка | 8 (потеряна) | 9 (сохранена) | DIFF — то же |
| (b) допустимый профиль (`chat_history`) + старшая строка | замена только `period_fill`, база цела | идентично | SAME |
| (c) `allow_replace=False` + допустимый профиль | старшая сохраняется, добавляется 1 | идентично | SAME |
| (c2) `allow_replace=False` + bot-профиль | старшая сохраняется | идентично | SAME |
| (d) два старших периода, `limit=5` (бюджет 1) | 3 базовых + 1 строка | идентично | SAME — квота слотов не изменилась |
| (e) пустой профиль / `None`-профиль / имя-субъекта вне запроса | база + 5567 | идентично | SAME — без падений |
| (f) `allow_replace=False` при полном срезе | early-return, без изменений | идентично | SAME |
| (g) `authored_by_subject`-профиль | старшая сохраняется | идентично | SAME (см. F3) |

Итог: расхождение ровно в двух сценариях, и оба — «строка сохранена вместо потерянной». Направление эффекта монотонное, других поведенческих изменений probe не обнаружил.

### 2.5 Регрессия (мой прогон, 29 модулей = 18 × `test_vmq_*` + перечисленные UR/unified/retrieval)

| Дерево | Результат |
|---|---|
| tip `b34cd21d1` | **653 passed, 1 failed** in 84.8 s |
| `68b1a9802` (код тот же) | 653 passed, 1 failed in 145.3 s |
| `1defb4e05` + новый тест-файл | **652 passed, 2 failed** |

Разница base↔tip ровно один тест — новый D1-тест. Единственный red в обоих деревьях:
`tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year` — `assert 4 <= 2`; идентичен по node id и тексту assert на базе, живёт в `select_period_rows` (`mca_retrieval_context.py`), который не тронут → **предсуществующий, кандидатом не вызван**.

Дополнительно (функция вызывается и другими тестами): `tests/test_mem_time_profile.py` — **13 passed** и на tip, и на базе.

### 2.6 Изоляция

`git diff --name-only 1defb4e05..tip`: 17 файлов, из них код/тесты — только `services/direct_chat_service.py` и `tests/test_vmq_mem_slice_d.py`, остальное `plans/features/vmq-onto-01/evidence/…`.
Пусто по: `mca_retrieval_context.py`, `factcheck_planner.py`, `search_aggregator.py`, `direct_execution.py`, `web/**`, `bot.py`, `loop_lag_watchdog.py`.
Версии/пины не тронуты.
`git grep -n MUTATION -- services` на tip — **пусто** (артефактов параллельных мутаций в продукте нет). `git grep MUTATION` по изменённым файлам — пусто.
Параллельная lane: следов в продукте не осталось; обе lane пришли к одному и тому же коду (`389AAE…`), evidence обеих лежит в `plans/` аддитивно.

## 3. Оценка отклонения: правка в `direct_chat_service.py`, а не в `mca_retrieval_context.py`

**Отклонение обосновано, претензий нет.**

1. Независимый источник (review-mem07-r2 §4.4 и §7) сам локализует D1 в `DirectChatService._rag_append_profile_rows` + `_rag_append_period_rows`. Формулировка задания «дефект физически в `mca_retrieval_context.py`» не соответствует ни коду, ни собственному evidence five-class.
2. В `mca_retrieval_context.py` нет операции удаления `period_fill`-строк: `period_fill` там — флаг `RetrievalRequest`, участвующий в FTS/векторном отборе; строки урезает `reserve_period_append` по бюджету слотов (P-OLDROW R1) и он не удаляет уже принятую старшую строку.
3. `git grep` по дереву: `_rag_append_profile_rows`/`_rag_append_period_rows` определены только в `direct_chat_service.py`.
4. Файл `mca_retrieval_context.py` байт-идентичен базе (`CAECBB…`, 0 diff) → VMQ-TIME-01/02 (`select_period_rows`, `period_replace_allowed`) и P-OLDROW-резерв (`reserve_period_append`, `reserved_old`) не меняются по построению. Подтверждено прогоном: `test_vmq_oldrow_person_delivery.py`, `test_vmq_mem07_oldrow_reservation.py` зелёные (входят в 653), а мутация (c) Builder-а показывает, что резерв реально проверяется тестами.
5. Размер правки минимален: одна функция, +12/−2 (7 строк — комментарий с причиной), без новых параметров, без изменения сигнатур и статистики.

## 4. Находки

| id | severity | что | evidence | disposition |
|---|---|---|---|---|
| D1 | IN_SCOPE | потеря принятой `period_fill`-строки при bot-only профиле (`bound=True`) | RED на базе, GREEN на tip, мутации a/b, probe (a2/a3) | **RESOLVED** — исправлено на причине, регрессий нет |
| F2 | BACKLOG_ONLY | остаточная потеря в узком случае: допустимая профильная строка дублирует `id`, уже присутствующий в базовом срезе → старая `period_fill`-строка удаляется, а взамен не добавляется ничего | probe (h): профиль `id=9103` (уже в базе) + `5567` → на выходе `old_kept=false`, 8 строк | не блокирует: не контракт D1, поведение идентично базовому; завести в backlog VMQ-MEM-07 |
| F3 | BACKLOG_ONLY | в `bound` условие `authored_by_subject` практически мертво: `_rag_meta_from_record` не переносит это поле в meta, поэтому bound определяется только `subject_role` | код 18226–18227 vs 18260–18296; probe (g) — поведение как без bound | pre-existing, направление консервативное (меньше замен) и потерь не даёт; backlog |
| F4 | BACKLOG_ONLY (doc) | `index.md` §0 указывает `direct_chat_service.py` (+11/−2), фактически +12/−2 (`git diff --numstat`) | numstat | только текст, вердикт не блокирует |

CRITICAL_OUT_OF_SCOPE — нет.

## 5. Ограничения доказательства

* Фикстура синтетическая, `:memory:` БД; реальный 4,7-ГБ снимок в этом прогоне не перечитывался. «До»-состояние взято из five-class evidence, «после» воспроизведено детерминированной цепочкой продуктовых функций (`probe_chain.py`) и моим независимым probe.
* Векторная нога не исполнялась (нет ключа эмбеддингов) — тот же предел, что и у исходного five-class прогона; измерен FTS/DB-путь.
* Число класса 3 на реальном архиве (`+0 → +2`) этим ревью не перемерялось: это acceptance VMQ-MEM-07, а не данного фикса. Утверждение «фикс даёт +2» я подтверждаю только на уровне механики (строка не теряется), не на уровне прод-метрики.
* Параллельная lane: код сошёлся, дерево на tip чистое, но дубликат Assignment стоит зафенсить (действие Orchestrator, не дефект кода).

## 6. Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.**

Покрытые ID: D1 (IN_SCOPE, resolved). Открытых блокирующих находок нет; F2/F3/F4 — backlog.
