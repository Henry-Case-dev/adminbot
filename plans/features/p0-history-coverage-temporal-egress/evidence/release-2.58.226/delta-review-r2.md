# Release 2.58.226 - независимый delta-review r2 (REL226-F1 fix)

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "review_id": "REL-2.58.226-R2",
  "reviewed_tip": "1cc019ad55bd26f465353ba97588cfc28ead859b",
  "reviewed_base": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "delta_since_r1": "e7c9a2e66f3bf98d4f31bc0cbf847e8f65754612..1cc019ad55bd26f465353ba97588cfc28ead859b",
  "product_fix": "a7200eba70d32f05c5fd019312dd2165d3ced681",
  "release_fix_commit": "5dd588201c27419d93f9414c66b9aac5557e34b9",
  "reviewed_product_candidate": "4bb7e593c5d4b085290ff7f034f0f1b28b0233bb",
  "reviewed_test_delta": "e26ebc16311f83d4df5ec265ce2933ee19e11440",
  "bump_commit": "bafbd0863d7c8bb157abe3428463eedd9fa0079f",
  "closed": ["REL226-F1"],
  "blocking": [],
  "non_blocking": ["REL226-N5"],
  "parked_unchanged": ["REL226-N1", "REL226-N2", "REL226-N4"],
  "closed_runbook_items": ["REL226-N3"],
  "lineage_ok": true,
  "delta_scope_ok": true,
  "raw_branch_untouched": true,
  "red_confirmed": true,
  "green_confirmed": true,
  "manifest_tip_ok": true,
  "runbook_readonly_contract": true,
  "verified_claim": false,
  "production_access": false,
  "deploy_performed": false
}
```

Дата: 2026-11-21 (+12:00). Роль: независимый Reviewer, повторное ревью ТОЛЬКО исправления `REL226-F1`.
Продукт/тесты/план/леджер не менялись; деплой, SSH, прод-БД и LLM не вызывались.
Предыдущий артефакт: `delta-review-r1.md` (коммит master `83f1237cf`).

## 1. Что проверялось (дельта)

- Tip `1cc019ad5` (`release/p0-hc-2.58.226`, совпадает с `origin`), база/откат `1b7d43333` (2.58.225).
- Фикс: `a7200eba` (`fix/p0-hc-accept`, parent `e26ebc163`) и его релизный cherry-pick `5dd588201`
  (parent `e7c9a2e66`, т.е. ровно поверх r1-tip), плюс docs/evidence `e8ed7f454`, `1cc019ad5`.
- Проверялся только блокер `REL226-F1`, затронутые инварианты и правки runbook/evidence. Полный
  аудит проекта не повторялся.

## 2. Lineage, состав, bump

| Проверка | Команда | Результат |
|---|---|---|
| Tip/remote | `git rev-parse HEAD` / `origin/release/p0-hc-2.58.226` | `1cc019ad5...` = `1cc019ad5...` |
| Merge-коммиты | `git rev-list --merges 1b7d43333..HEAD` | 0 |
| Дельта от r1 | `git diff --name-status e7c9a2e66..HEAD` | 5 docs/evidence + `services/tool_router.py` + `tests/test_evol_reply_context_consumers.py` |
| Продукт дельты | `git diff --name-status e7c9a2e66..HEAD -- services` | только `services/tool_router.py` |
| Размер фикса | `git diff --numstat e7c9a2e66..HEAD -- services` | `16/2` (docstring + speech-ветка) |
| Тест дельты | `git diff --numstat e7c9a2e66..HEAD -- tests` | `45/0` |
| Продукт base..tip | `git diff --numstat 1b7d43333..HEAD -- services config` | 11 сервисов + settings; итого `2466/99`; `tool_router` `791/31` |
| Версия | `APP_VERSION` | `2.58.226` (не менялась фиксом) |
| Cherry-pick == fix branch | blob `a7200eba:services/tool_router.py` vs `5dd588201:...` | одинаковый (`3047b17df...`); patch-id `709c7d73...` совпал |
| Docs-only хвост | `git diff --name-only 5dd588201..HEAD -- services config handlers web tests tools` | пусто |

`5dd588201` содержит ровно `services/tool_router.py` и тест; `e8ed7f454`/`1cc019ad5` - только docs/evidence.
Bump `bafbd0863` и `config/settings.py` не тронуты.

## 3. Код фикса (фактический diff)

`ToolRouter._history_lines` (speech-ветка):

```python
reply_label = None
if reply_ref:
    try:
        reply_label = projection.label_of_item(
            resolve_item_id(tg_message_id=parent_tg)) or None
    except Exception:
        reply_label = None
format_speech_item(..., reply_to=reply_label, edited_at=edited_at)
```

- raw `tg:<id>`/uid в speech-строку больше не передаются; `label_of_item` под `try/except`.
- Нет метки родителя (родитель не отрисован в этом ходе/странице) - ребро не печатается, id не
  подставляется; ничего не выдумывается.
- `edited_at`, media-маркер, forward и абсолютное время не изменены; raw-ветка
  (`format_context_item`, `reply_to=reply_ref`) не изменена ни на строку.
- Порядок страницы - ASC (`_history_read_page` и FTS-ветка сортируют по timestamp/id возрастанию),
  поэтому родитель внутри страницы получает метку раньше потомка; проекция живёт весь ход, поэтому
  метка родителя из предыдущей страницы/окна тоже находится.
- SQL/DDL/поля/флаги/второй рендерер не добавлялись.

## 4. Тесты: RED, GREEN, дискриминация

- Новые тесты: `test_recent_history_reply_uses_projected_label` и
  `test_recent_history_reply_outside_projection_not_invented` (в `TestToolResults`); diff `+45/0`,
  skip/xfail не добавлялись, старые assert не ослаблены.
- RED (мой независимый прогон): временный detached worktree на `e26ebc163`, в него положен только
  новый тест-файл, продукт не фиксился: **2 failed** (`assert not _REF_RE.search(payload)`, найден
  `tg:500`). Это доказывает, что тесты дискриминируют, а не тавтологичны. Worktree удалён, дерево
  восстановлено.
- GREEN на tip: `tests/test_evol_reply_context_consumers.py` - **53 passed** (8.27 s; 53 collected,
  было 51); оба новых node ID - **2 passed** (2.83 s).
- Mandatory set (`test_p0_hc_coverage`, `test_p0_hc_temporal`, `test_history_pages`,
  `test_history_segments`, `test_history_isolation`, `test_direct_chat`) - **358 passed, 0 failed**
  (24.40 s); новых падений нет.
- RED/GREEN и counts совпадают с `tests-rel226-f1.txt` (RED 2 failed, GREEN 53/0 и 358/0).

## 5. Независимая проба payload (сверх тестов)

Реальный `ToolRouter`, `SpeechProjection`, строка-родитель `tg:500` + ответ `tg:501`
(`reply_to_id=500`, `reply_to_author_id=9`):

```
SPEECH parent-first:
  [14.11.2023 22:13 UTC | Вася (U1) | M1]: родитель
  [14.11.2023 22:13 UTC | Марина (U2) | M2 | ответ на M1]: ответ
parent label: M1  raw_of("M1"): tg:500
SPEECH child-only:
  [14.11.2023 22:13 UTC | Марина (U1) | M1]: ответ   (ребра нет, id нет)
RAW parent-first:
  [14.11.2023 22:13 UTC | Вася [10] | tg:500]: родитель
  [14.11.2023 22:13 UTC | Марина [20] | tg:501 | ответ на tg:500 (uid 9)]: ответ
```

Проверки: в speech нет `tg:500`, `(uid 9)`, `[10]`; есть `ответ на M1`; `raw_of("M1")=="tg:500"`;
без projection raw-строка байт-идентична прежней; child-only не выдумывает ребро. `PROBE-OK`.

## 6. Manifest и runbook

- Manifest dry-run на tip: exit 0, `deployed_sha=1cc019ad5...`, `version=2.58.226`,
  `dirty_tracked=false`, `previous_* = null` (в локальном worktree нет `.deploy`), `release_branch`
  `release/p0-hc-2.58.226`; `.deploy` не создан, дерево чистое.
- Evidence `manifest-dry-run.json` снят на content tip `5dd588201` и это явно подписано в assembly;
  на production `deployed_sha` будет фактическим checkout SHA (runbook шаг 6).
- Runbook §3.1: живые проверки в чате **запрещены** ("no test chat... no probe message... no reply/edit
  exercise in a real chat"), postdeploy только read-only; добавлены `verified_deployed`, отдельные
  local и public `/healthz`, точное `deployed_sha == rev-parse HEAD`, prompts/profiles digests pre==post;
  откат `1b7d43333` не изменён; VERIFIED из runbook не объявляется.
- N1/N2 остаются в backlog и не заявлены исправленными; N3 закрыт этой правкой; N4 (previous_* только
  из production-манифеста) остаётся ограничением доказательства.
- `HC-ACC-FREE-SPEECH`/`HC-ACC-NO-OBJECTIVITY` остаются `not_executed` (402); VERIFIED нигде не
  заявляется.

## 7. Найденное

### REL226-F1 - CLOSED (подтверждено)

Причина устранена, raw-ветка не тронута, новые тесты дискриминируют, RED/GREEN воспроизведены
независимо, payload-проба подтверждает метку и отсутствие служебных id. Блокеров нет.

### REL226-N5 - nonblocking (точность формулировки runbook)

В §3.1 таблица P0 помечает строки как "round-5 acceptance (identical bytes)". Round-5 acceptance
выполнялся на reviewed candidate `4bb7e593c` (+ `e26ebc163`), а deployed content tip `5dd588201`
содержит ещё и `REL226-F1` fix, поэтому наборы байт не идентичны. Проверено: acceptance-harness
(`f0406347a`) вызывает `_history_lines` 6 раз и **ни разу** с `projection`/`SpeechProjection`, т.е.
все acceptance-пути идут по raw-ветке, которая после фикса байт-идентична; затронутая speech-ветка
покрыта новыми тестами и этой пробой. Следовательно результаты acceptance переносятся по существу,
но формулировку "(identical bytes)" стоит заменить на "acceptance candidate + reviewed REL226-F1
fix; все acceptance-пути после фикса байт-идентичны; изменённая speech-ветка покрыта regression-тестами".
Это docs-only уточнение, не блокер и не требует нового ревью продукта.

## 8. Границы

- Acceptance harness отсутствует в ветке (по дизайну), импортов нет; парный acceptance на новом tip
  не перезапускался. Это компенсировано: (a) узкий дифф проверен здесь, (b) acceptance-пути не
  используют изменённую speech-ветку, (c) новые regression-тесты RED/GREEN.
- Продукт/LLM/SSH/прод-БД не трогались; живой Writer не проверялся (402). VERIFIED не заявляется.
- N1/N2/N4 остаются nonblocking как в r1; N3 закрыт.

## 9. Вердикт

`APPROVED_FOR_DEPLOY`. `REL226-F1` закрыт: фикс `a7200eba` / cherry-pick `5dd588201` точечный,
raw-ветка не изменена, RED/GREEN и payload-проба воспроизведены, mandatory set 358/0, doc/evidence
согласованы с новым tip. Единственное замечание - nonblocking `REL226-N5` (формулировка runbook
"identical bytes"); это docs-only уточнение. Деплой этим артефактом не выполняется.
