# P0 lane A — независимое ревью r2 (узкая перепроверка после коррекции F6)

Дата: 2026-11-25. Reviewer session: `ses_dedf4de85ffeUf4eBHTfKgZmX6`.

* Candidate (tip): `6f8b2dfad225b370dd44e1cc9835ee673db54609` (ветка `fix/p0-answer-finalization`).
* Предыдущий reviewed tip: `7b936d75c92b7378b7e6cddd47cc5741a5315130`.
* База: `e3467ccb787709650af3f493a88861e60ac51684`.
* Предыдущее ревью: `p0-answer-finalization-review-r1.md` (sha256 `4368773b9a712b160411413c958d754ded0764f8febc61d2ee76eef8e33e87eb` — совпал), блокер `P0-AQ-FIN-F6-DELIVERED-ARTIFACT`.
* Контракт: `plans/owner_inputs/2026-11-25-p0-intent-memory-answer-quality.md` §4 (L246–262, ключевой — L248), map row `P0I-FIN-01` (`p0-intent-memory-mapping-2026-11-25.md:42`), `AGENTS.md` «BOUNDED ACCEPTANCE AND LONG-TERM PRODUCT QUALITY», amendment приёмки 2026-11-25.
* Режим: delta-only перепроверка; доказательства r1 переиспользуются там, где фактический код/контракт не менялись.

## Verdict

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "6f8b2dfad225b370dd44e1cc9835ee673db54609",
  "previous_tip": "7b936d75c92b7378b7e6cddd47cc5741a5315130",
  "base": "e3467ccb787709650af3f493a88861e60ac51684",
  "delta_identity": {
    "files": ["services/direct_chat_service.py", "tests/test_p0_answer_finalization.py", "plans/features/unified-reply/evidence/p0-answer-finalization-2026-11-25.md"],
    "stat": "3 files changed, 121 insertions(+), 14 deletions(-)",
    "service_change": "one call `self._mark_turn_text_replied(chat_id)` + 6 comment lines inside the existing empty-answer delivered-artifact branch (services/direct_chat_service.py:7866-7875)",
    "new_flag_or_column_or_state_machine": false,
    "second_suppression_rule": false,
    "write_scope_violations": []
  },
  "rows": {
    "P0I-FIN-01": {"status": "PASS", "note": "delivered artifact (image / download_media video-file / generate_image / edit_image envelope) + empty Writer now closes the turn as answered: no follow_up, no second text, no duplicate delivery, no stub; no_generative_path still not marked answered"},
    "P0I-HARD-01": {"status": "PASS", "note": "reused r1 proof; delta adds no programmatic user text"},
    "P0I-HARD-02": {"status": "PASS", "note": "reused r1 proof; delta does not touch finalize/recovery"},
    "P0I-LORE-01": {"status": "PASS", "note": "reused r1 proof; delta does not touch lore gate"},
    "P0I-LORE-02": {"status": "PASS", "note": "reused r1 proof; nostalgia/lore suites green on new tip"},
    "P0E-RECOV-01": {"status": "PASS", "note": "reused r1 proof; recovery path unchanged"},
    "P0E-STATE-01": {"status": "PASS_WITH_DOCUMENTED_RESIDUAL", "note": "unchanged; residual N1 from r1 remains non-blocking"},
    "P0E-NODUP-01": {"status": "PASS", "note": "branch sends nothing; probe sent_text_awaits=0; mark adds a state add, not a delivery"},
    "P0I-GOAL-01": {"status": "NOT_VERIFIED_BY_THIS_CANDIDATE", "note": "goal retention/replay is another lane; delta does not touch it"},
    "P0I-GOAL-02": {"status": "NOT_VERIFIED_BY_THIS_CANDIDATE", "note": "same"}
  },
  "reused_rows": {
    "SC-CMP-PARTIAL": "unchanged (r1)",
    "SC-BUD-PARTIAL": "unchanged (r1)",
    "R-FAIL.6": "unchanged (r1)",
    "BGS-04": "unchanged (r1)"
  },
  "findings": {
    "blocking": [],
    "resolved": [
      {"id": "P0-AQ-FIN-F6-DELIVERED-ARTIFACT", "status": "RESOLVED_ON_NEW_TIP", "proof": "old tip 7b936d75c creates a durable unanswered_question follow_up for '?' + download_media ok + empty Writer; new tip creates none; new test RED on old tip / GREEN on new tip"}
    ],
    "closed": [
      {"id": "P0-AQ-TEST-F6-GAP", "note": "new '?' variant exists and discriminates"}
    ],
    "nonblocking": [
      {"id": "P0-AQ-FIN-F6-ARTIFACT-SCOPE", "scope": "BACKLOG_ONLY", "note": "any successful media envelope closes the turn as answered even when the artifact was not the requested result; identical semantics already existed for images (finally mark) and follows owner §4 L248; refining needs request-intent tracking - out of scope here"},
      {"id": "P0-AQ-RES-CHECKUP-NOTE", "scope": "BACKLOG_ONLY", "note": "carried over from r1, unchanged"},
      {"id": "P0-AQ-RES-FACTCHECK-FALLBACK", "scope": "BACKLOG_ONLY", "note": "carried over from r1, unchanged"},
      {"id": "P0-AQ-RES-ERROR-PHRASES", "scope": "BACKLOG_ONLY", "note": "carried over from r1, unchanged"},
      {"id": "P0-AQ-RES-CLARIFY-LEGACY", "scope": "BACKLOG_ONLY", "note": "carried over from r1, unchanged (now documented in evidence §5)"},
      {"id": "P0-AQ-RES-EVIDENCE-INPUT", "scope": "BACKLOG_ONLY", "note": "carried over from r1, unchanged"},
      {"id": "P0-AQ-RES-DIRECTIVE-EMPTY-COUNT", "scope": "BACKLOG_ONLY", "note": "carried over from r1, unchanged"},
      {"id": "P0-AQ-TEST-SCAN-GAP", "scope": "BACKLOG_ONLY", "note": "carried over from r1, still open"}
    ]
  },
  "tests": {
    "new_file_new_tip": "15 passed (tests/test_p0_answer_finalization.py)",
    "new_file_old_tip_7b936d75c": "1 failed, 14 passed (exactly TestDeliveredArtifact::test_question_mark_artifact_turn_is_answered_no_follow_up)",
    "affected_suites_new_tip": "764 passed, 2 failed (22 files listed in the Builder evidence)",
    "affected_suites_failures": [
      "test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools (18 vs 17 schemas)",
      "test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff (OSError WinError 6 in subprocess.run(git), Windows runner)"
    ],
    "pre_existing_proof_on_base": "same two tests fail identically in the existing base worktree at e3467ccb (2 failed, 3 passed in TestBounds); tool_schemas.py/test file not in delta",
    "py_compile": "services/direct_chat_service.py and tests/test_p0_answer_finalization.py compile"
  },
  "red_proof": {
    "old_tip": "7b936d75c",
    "method": "git archive of 7b936d75c (all tracked paths except plans/), byte-exact copy of the new test file (sha256 079eb61503c4...), run in a throwaway tree",
    "result": "1 failed, 14 passed - only the F6 '?' test fails"
  },
  "mutations": [
    {"id": "M1", "description": "remove the new _mark_turn_text_replied call from the artifact branch", "killed_by": "1 failed (test_question_mark_artifact_turn_is_answered_no_follow_up), 14 passed"},
    {"id": "M2", "description": "disable the F6 producer call site (if chat_id not in replied -> if False)", "killed_by": "1 failed (test_unanswered_turn_still_produces_follow_up), 14 passed"},
    {"restore": "git checkout -- services/direct_chat_service.py; git status --porcelain empty; HEAD 6f8b2dfad"}
  ],
  "probes": [
    {"id": "P-F6-real-db-old", "result": "'?' + download_media ok + empty Writer (real DatabaseService, chat -100900): intents=[{origin:'unanswered_question',kind:'follow_up',goal:'can you send this video?'}], sent_text_awaits=0, react=0; without '?' -> intents=[]", "judgement": "RED on old tip, independently reproduced"},
    {"id": "P-F6-real-db-new", "result": "same scenario on the new tip: intents=[], sent_text_awaits=0, react=0 (both '?' and non-'?')", "judgement": "GREEN, blocker resolved"},
    {"id": "P-F6-negative-control", "result": "new tip, '?' + empty Writer + no artifact (chat -100904): react=1, intents=[{origin:'unanswered_question',goal:'что мы решили по деплою?'}]", "judgement": "F6 still alive end-to-end with a real DB, not only at the spy call site"},
    {"id": "P-artifact-kinds", "result": "attempts to drive generate_image/edit_image through the plan were routed to download_media by the capability mapping, so those kinds were not exercised at runtime; coverage for them rests on the single combined branch condition + unchanged image path", "judgement": "structural proof, documented limitation"}
  ],
  "write_scope_violations": [],
  "reviewer_session": "ses_dedf4de85ffeUf4eBHTfKgZmX6"
}
```

## 1. Что фактически проверено (delta)

Прочитано на новом типе:

* полный diff `7b936d75c..6f8b2dfad` — ровно три файла, одна строка кода: `self._mark_turn_text_replied(chat_id)` в ветке «артефакт доставлен, Writer пуст» (`services/direct_chat_service.py:7866-7888`), плюс комментарий, два новых теста и обновление evidence (§2a, §3, §5).
* `DirectChatService.handle` (`:5646-5670`) — контекст-переменная `_turn_text_replied`, producer вызывается только если `chat_id not in replied`; `_mark_turn_text_replied` (`:5672-5678`) — существующая функция, не новая.
* `_image_delivered_this_turn` (`:5680-5691`), `media_delivered` (`services/tool_loop.py:1486-1507`), `MEDIA_DELIVERY_TOOLS = {download_media, generate_image, edit_image}` (`tool_loop.py:244`), установка `ctx.image_delivered` (`tool_router.py:7699-7715`, `image_generation.py:2313-2331`).
* `finally` (`:8176-8199`) — по-прежнему помечает только image-случай на всех выходах; ветка «артефакт доставлен» делает это раньше и выходит по `return`.
* Ветки `LLMError`/`Exception` (`:8143-8169`) — пометка уже была, не менялась.
* F6 producer (`:20107-20144`) — гейты `intents_env_enabled`, `count_active`/кап, `create_intent(kind='follow_up', origin='unanswered_question', activation_condition='time_due')` не менялись.

Никакого нового флага, колонки, второй правила подавления, постпроцессора или state machine в diff нет.

## 2. Покрытие видов артефактов

Ветка входит при `_image_delivered_this_turn(...)` ИЛИ `isinstance(raw, ToolLoopResult) and media_delivered(raw)`. Пометка стоит внутри этого условия, после входа, поэтому её получает любой доставленный артефакт, который эта ветка вообще обрабатывает:

| Вид | Признак входа | Пометка |
|---|---|---|
| image (пре-гейт/`ctx.image_delivered`) | `_image_delivered_this_turn` | да (новая строка; `finally` дополнительно) |
| `download_media` (video/file) | envelope `status == "ok"` | да |
| `generate_image` | envelope ok и/или `ctx.image_delivered` | да |
| `edit_image` | envelope ok | да |

Пере-доставки нет: ветка ничего не отправляет, только логирует, закрывает resume-intent и выходит.

## 3. F6 не отключён

* Негативный контроль в тестах (`test_unanswered_turn_still_produces_follow_up`) проходит и убивает мутацию M2.
* Мой независимый probe с реальной `DatabaseService`: ход с `?` и пустым Writer'ом без артефакта на новом типе даёт ровно один durable `unanswered_question` follow_up и ровно одну реакцию.
* Ветка `no_generative_path` (артефакта нет) по-прежнему НЕ помечается отвеченной, что соответствует owner §4 L252 «не выдавать такой ход за успешно отвеченный».

## 4. RED/GREEN и числа

* Новый файл на новом типе: **15 passed**.
* Тот же файл на старом типе `7b936d75c` (чистое дерево из `git archive`, побайтовая копия теста, sha256 `079eb615…`): **1 failed, 14 passed** — падает ровно F6 `?`-тест. Заявленные Builder'ом числа подтверждены.
* Затронутые 22 файла на новом типе: **764 passed, 2 failed** (32.33 s); оба падения — те же два известных тест-ID.
* Pre-existing доказано на базе: в существующем worktree `e3467ccb` `TestBounds` даёт те же **2 failed, 3 passed** (18 vs 17 схем; `OSError WinError 6` в `subprocess.run(git)`).
* Мутации M1/M2 убиты по одной релевантной проверке каждая; после восстановления `git status --porcelain` пуст, HEAD `6f8b2dfad`.

## 5. Суждение по строкам

`P0I-FIN-01` («инструмент доставил конечный результат → нет повторной отправки, заглушки и ложного „не завершено"», owner §4 L248) на новом типе выполняется: артефакт доставлен, текст не публикуется, повторной доставки нет, F6 не классифицирует ход как незавершённое исследование, второго сообщения позже не будет. Остальные строки r1 закрыты неизменённым кодом и зелёными наборами; этот diff их не касается.

## 6. Остатки (non-blocking)

* `P0-AQ-FIN-F6-ARTIFACT-SCOPE` (новое наблюдение, BACKLOG_ONLY): «успешный media-envelope» трактуется как ответ хода независимо от того, был ли артефакт именно запрошенным результатом. Для картинок такое поведение существовало и раньше; строка лишь приводит к нему видео/файлы, как требовал r1 и owner §4. Уточнение потребовало бы учёта интента запроса — вне этой полосы.
* Остальные остатки r1 (`CHECKUP-NOTE`, `FACTCHECK-FALLBACK`, `ERROR-PHRASES`, `CLARIFY-LEGACY`, `EVIDENCE-INPUT`, `DIRECTIVE-EMPTY-COUNT`, `TEST-SCAN-GAP`) переносятся без изменений; `P0-AQ-TEST-F6-GAP` закрыт.

## 7. Ограничения доказательств

* Runtime-прогон `generate_image`/`edit_image` через план в probe не удался: capability-маппинг свёл вызов к `download_media`. Покрытие этих видов — структурное (единое условие ветки) плюс неизменённый image-путь и существующие image-тесты; отдельного runtime-доказательства для них нет.
* Долгосрочное качество ответов не оценивалось (bounded acceptance); live production replay не выполнялся, кандидат не деплоился.
* На базе прогонялись только два падающих теста, не весь набор.
* Честная деталь методики: первая копия нового теста на старый тип была сделана через PowerShell-пайплайн и перекодировала кириллицу — прогон дал ложные «2 failed, 13 passed». После побайтовой копии (hash совпал) результат — «1 failed, 14 passed». Первый прогон был артефактом моего инструмента, не дефектом продукта.

## 8. Write scope и уборка

* Diff кандидата — только `services/direct_chat_service.py`, `tests/test_p0_answer_finalization.py`, evidence-файл полосы. Нарушений write scope нет.
* Product-файл временно правился для мутаций M1/M2 и восстановлен побайтово (`git checkout --`), HEAD не менялся.
* Временные деревья старого типа и базы, probe-скрипты и SQLite удалены (470 МБ); чужие worktree после read-only прогонов чисты.