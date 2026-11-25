# P0 lane A — независимое ревью r1: финализация, программные ответы, публикация «Летописца»

Дата: 2026-11-25. Reviewer session: `ses_dee14b9aaffe02oeiH4Z5kMkFe`.

* Candidate (код): `a613e35699b2a0866c466d4d7860fc7620f6f5a0`
* Candidate tip / evidence commit: `7b936d75c92b7378b7e6cddd47cc5741a5315130`
* Base: `e3467ccb787709650af3f493a88861e60ac51684` (2.58.245)
* Deployed merge target: 2.58.246 `78abc866cc11ffba2ffaea2558080149859ce6ad` — отличается от базы; между `e3467ccb` и `78abc866c` нет изменений в четырёх файлах полосы (`tool_loop.py`, `direct_chat_service.py`, `direct_l1.py`, `checkup_service.py`), поэтому merge-конфликт по этим швам не ожидается. Ветка за 2.58.246 не оценивалась.
* Контракт: `plans/owner_inputs/2026-11-25-p0-intent-memory-answer-quality.md` §2/§4 (sha256 `0d2b3516…`), amendment `plans/owner_inputs/2026-11-25-p0-acceptance-boundaries-amendment.md` (sha256 `02a8e2ce…`), `AGENTS.md` «BOUNDED ACCEPTANCE AND LONG-TERM PRODUCT QUALITY».
* Строки PM: `P0I-GOAL-01/02`, `P0I-LORE-01/02`, `P0I-HARD-01/02`, `P0I-FIN-01`, `P0E-NODUP-01`, `P0E-RECOV-01`, `P0E-STATE-01`; reused `SC-CMP-PARTIAL`, `SC-BUD-PARTIAL`, `R-FAIL.6`, `BGS-04`.

## Verdict

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "a613e35699b2a0866c466d4d7860fc7620f6f5a0",
  "candidate_tip": "7b936d75c92b7378b7e6cddd47cc5741a5315130",
  "base": "e3467ccb787709650af3f493a88861e60ac51684",
  "merge_target_note": "2.58.246 78abc866c differs from base but has no changes in the four lane files; no merge conflict expected on these seams",
  "rows": {
    "P0I-HARD-01": {"status": "PASS", "note": "mechanism removed, internal diagnostics preserved"},
    "P0I-HARD-02": {"status": "PASS", "note": "model-written partial with working generative path; no fixed narrative blocks introduced"},
    "P0I-FIN-01": {"status": "FAIL", "note": "artifact delivered + empty Writer: no duplicate/stub (good), but the turn is still classified as unanswered for non-image media (F6 follow_up), so state does not reflect delivery"},
    "P0I-LORE-01": {"status": "PASS", "note": "publication only for structure=story / historical_recall; creative/unknown/analysis/no-plan are not permission"},
    "P0I-LORE-02": {"status": "PASS", "note": "nostalgia/lore regression suites pass; no mandatory rephrase added; kill-switch OFF restores legacy"},
    "P0E-RECOV-01": {"status": "PASS", "note": "existing finalize-from-evidence recovery is called; no deterministic text substituted"},
    "P0E-STATE-01": {"status": "PASS_WITH_DOCUMENTED_RESIDUAL", "note": "finalization path returns honest empty state + diagnostics; top-level LLMError notices remain pre-existing (nonblocking residual, see N1)"},
    "P0E-NODUP-01": {"status": "PASS", "note": "no second artifact dispatch; finalize LLM has no tools; delivery is read from envelopes"},
    "P0I-GOAL-01": {"status": "NOT_VERIFIED_BY_THIS_CANDIDATE", "note": "goal retention/replay over memory is another lane; this candidate only removes the lore substitution and the programmatic partial"},
    "P0I-GOAL-02": {"status": "NOT_VERIFIED_BY_THIS_CANDIDATE", "note": "same; no replay of analysis+new-text scenario in this candidate"}
  },
  "blocking": [
    {
      "id": "P0-AQ-FIN-F6-DELIVERED-ARTIFACT",
      "scope": "IN_SCOPE",
      "severity": "major",
      "contract": "P0I-FIN-01 acceptance + owner §4 bullet 'инструмент уже доставил ... отсутствие дополнительного текстового ответа ... не должно приводить к ... ошибочной классификации успешного выполнения'; adjacent P0E-NODUP-01 (one logical turn — one final delivery/message)",
      "file": "services/direct_chat_service.py:7866-7881, :8191-8192, :5646-5670",
      "expected": "turn with the requested artifact already delivered (download_media video/file) and empty Writer is recorded as answered: no unanswered_question follow_up, no later second text",
      "actual": "F6 producer creates a durable unanswered_question follow_up for such a turn when the incoming message contains '?'; the turn is not marked replied because only _image_delivered_this_turn is checked in finally",
      "repro": "temp probe p0probe_f6.py with real DatabaseService, FakeRouter download_media ok, _ScriptedLLM l2='', query 'can you send this video?' -> follow_up_intents=[{origin:'unanswered_question',kind:'follow_up'}], sent_texts=[], react_calls=0. Same run without '?' -> follow_up_intents=[]",
      "base_behavior": "base did not create the follow_up because it sent the now-removed deterministic partial; that partial was itself forbidden by owner §4",
      "disposition": "block current candidate; the artifact branch must close the turn state consistently with the image path (or the finally condition must include media_delivered), and the new test should use a question-mark query"
    }
  ],
  "nonblocking": [
    {"id": "P0-AQ-RES-CHECKUP-NOTE", "scope": "BACKLOG_ONLY", "note": "research_partial_note/research_not_executed_note still append a programmatic note to the admin checkup report; specialised admin diagnostic contract, documented in evidence §5.1"},
    {"id": "P0-AQ-RES-FACTCHECK-FALLBACK", "scope": "BACKLOG_ONLY", "note": "_temporal_fallback_text remains a deterministic factcheck verdict narrative only when the verbalizer is unavailable; specialised factcheck degradation, documented §5.2; closest remaining §4 concern, but pre-existing and not introduced here"},
    {"id": "P0-AQ-RES-ERROR-PHRASES", "scope": "BACKLOG_ONLY", "note": "CHAT_ERROR_PHRASES / CHAT_LLM_DOWN_PHRASES / CHAT_COOLDOWN_PHRASES / CHAT_LOCK_BUSY_PHRASES / DEFAULT_NO_KEY_REPLY remain pre-existing operational notices (not substitutes for a fulfilled request); preserved as existing contracts, documented §5.3"},
    {"id": "P0-AQ-RES-CLARIFY-LEGACY", "scope": "BACKLOG_ONLY", "note": "response_extent.clarification_question fixed question remains on the legacy L1-off / L2-refusal path; functional legacy clarification, not documented in the evidence residual list"},
    {"id": "P0-AQ-RES-EVIDENCE-INPUT", "scope": "BACKLOG_ONLY", "note": "[EVIDENCE] line and evidence-pack status headers reach the Writer as input, not as published text; judged allowed evidence contract; model echo is a content/retrieval concern of another lane"},
    {"id": "P0-AQ-RES-DIRECTIVE-EMPTY-COUNT", "scope": "BACKLOG_ONLY", "note": "_finalize_directive counts STATUS_EMPTY items under 'Результатов с данными' via _usable_evidence; pre-existing internal-state wording that can mislead the Writer; not user-visible by itself"},
    {"id": "P0-AQ-DOC-RESIDUAL-LIST", "scope": "BACKLOG_ONLY", "note": "evidence residual list §5 omits the legacy clarification question and several operational phrase sets; documentation completeness only"}
  ],
  "backlog": [
    {"id": "P0-AQ-TEST-F6-GAP", "scope": "BACKLOG_ONLY", "note": "tests/test_p0_answer_finalization.py uses a query without '?' for the delivered-artifact case, so the F6 state regression is not covered; add a question-mark variant"},
    {"id": "P0-AQ-TEST-SCAN-GAP", "scope": "BACKLOG_ONLY", "note": "test_no_hardcoded_finalization_publisher_left scans removed markers only in tool_loop.py, not in direct_chat_service.py (the direct file is only checked for structured_partial_from_result)"}
  ],
  "tests": {
    "new_file_candidate": "13 passed",
    "new_file_base": "10 failed, 3 passed (exact base-red reproduced; the 3 passes are positive controls: requested story published, model answer with working Writer, analysis already blocked)",
    "affected_suites_candidate": "762 passed, 2 failed",
    "affected_suites_failures": [
      "test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools (18 vs 17 tool schemas; tool_schemas.py not in diff)",
      "test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff (OSError WinError 6 in subprocess.run(git), Windows runner)"
    ],
    "modified_legacy_tests_review": "all nine changes are contract-adapted, not convenience relaxations; no assertion removed without the owner §2/§4 reason; test_smart_p0_checkup now asserts the existing LLMBadResponseError/silence path instead of a programmatic report"
  },
  "base_red": {
    "command": "git checkout e3467ccb7 -- services/{tool_loop,direct_chat_service,direct_l1,checkup_service}.py; pytest tests/test_p0_answer_finalization.py -q; git checkout HEAD -- <same>",
    "result": "10 failed, 3 passed",
    "restored": "git status --porcelain empty, HEAD 7b936d75"
  },
  "mutations": [
    {"id": "M1", "description": "re-introduce a fixed partial string on the empty/finalize path (tool_loop._finish_degraded)", "killed_by": "3 failed: test_tool_loop_marks_delivered_artifact_without_text, test_recovery_writer_called_and_not_treated_as_fulfilment, test_honest_state_and_no_programmatic_text"},
    {"id": "M2", "description": "allow act=creative without structure=story in lore_story_delivery_allowed", "killed_by": "test_not_requested_product_is_context_not_answer[creative-chat]"},
    {"id": "M3", "description": "restore fail-open (return True) for undefined L1 intent", "killed_by": "3 failed: creative-chat, answer-chat, test_unknown_intent_does_not_get_ready_lore_story"},
    {"restore": "all three restored via git checkout HEAD -- <file>; git status --porcelain empty; HEAD 7b936d75"}
  ],
  "probes": [
    {"id": "F6", "result": "candidate: delivered download_media + empty Writer + 'can you send this video?' -> durable unanswered_question follow_up; without '?' -> none; base: deterministic partial text sent, no follow_up", "judgement": "blocking finding"},
    {"id": "base-red", "result": "10 failed / 3 passed on base, exact files restored"},
    {"id": "source-scan", "result": "rg for 'Исследование остановлено', 'Это частичный результат', 'Подтверждённые данные (результаты инструментов)', 'Полные результаты вызовов сохранены' -> not present in services; structured_partial_from_result/TOOL_LOOP_FALLBACK_PHRASE/_finalize_error_text absent"},
    {"id": "suites", "result": "762 passed / 2 known pre-existing failures; new lore gate and nostalgia/lore suites green"}
  ],
  "write_scope_violations": [],
  "reviewer_session": "ses_dee14b9aaffe02oeiH4Z5kMkFe"
}
```

## 1. Что проверено фактически

Прочитаны:

* полный diff `e3467ccb7..a613e3569` по `services/tool_loop.py`, `services/direct_chat_service.py`, `services/direct_l1.py`, `services/checkup_service.py`;
* оставшиеся пути публикации: `_finish_degraded`/`_wrap`/`_finalize_from_evidence`, пустой ответ в `DirectChatService` (включая ветку «артефакт доставлен»), `research_partial_note`/`research_not_executed_note` в чекапе, `_temporal_fallback_text`, `CHAT_ERROR_PHRASES`/`CHAT_LLM_DOWN_PHRASES`/`CHAT_COOLDOWN_PHRASES`/`CHAT_LOCK_BUSY_PHRASES`/`DEFAULT_NO_KEY_REPLY`, `clarification_question`, `_evidence_writer_note`/`build_evidence_pack`;
* вызывающие стороны: `lore_story_override`, `lore_verbatim_allowed`, `media_delivered` (в `response_extent.media_writer_needed` и в degraded-пути), F6-производитель `unanswered_question`, `_complete_resume_intent`, `_mark_turn_text_replied`;
* все девять изменённых legacy-тестов и новый `tests/test_p0_answer_finalization.py`;
* карты требований PM (обе) и reused-строки `SC-CMP-PARTIAL`, `SC-BUD-PARTIAL`, `R-FAIL.6`, `BGS-04`.

Внутренние данные сохранены: `failure_state` (структурный dict без пользовательского текста), `research_state`, envelope-журнал `tool_results`, `tool_trace`, `_log_degraded`, `[EVIDENCE]`-строки как вход Writer'а. Их удаления нет — блокирующего «снесли диагностику» не обнаружено.

## 2. Оставшиеся пути публикации — суждение

| Путь | Что публикует | Суждение |
|---|---|---|
| `tool_loop._finish_degraded` | модель (`_finalize_from_evidence`) → последний текст модели (`partial_text`) → пусто + `delivered_artifact`/`no_generative_path` | PASS: программного текста нет, диагностика сохранена |
| `direct_chat_service` пустой ответ | артефакт доставлен → без текста; иначе 🗿 | PASS по тексту; FAIL по состоянию хода (F6, см. блокер) |
| `research_partial_note` / `research_not_executed_note` | пометка к отчёту чекапа (админ) | специализированный админ-контракт, documented, nonblocking |
| `factcheck._temporal_fallback_text` | детерминированный вердикт фактчека при недоступном вербализаторе | специализированная деградация, documented, nonblocking; ближайший остаточный §4-риск |
| `CHAT_ERROR_PHRASES` и др. | операционные уведомления об отказе/лимите/занятости | pre-existing operational notices, не подмена выполненного запроса; nonblocking residual |
| `DEFAULT_NO_KEY_REPLY` | конфигурационное уведомление (нет ключа) | то же, nonblocking |
| `clarification_question` | фиксированный уточняющий вопрос (legacy L1-off / L2-refusal) | legacy-функциональный вопрос, nonblocking; не указан в residual-списке evidence → backlog |
| `[EVIDENCE]`/статусы evidence pack | вход Writer'а, не публикуемый текст | PASS как контракт доказательности; эхо моделью — контент/retrieval другой полосы |
| `lore_story_override`/`lore_verbatim_allowed` | готовая история только при `structure=story`/`historical_recall` | PASS: гейт закрыт; `creative`/unknown/analysis/no-plan — материал |

## 3. Блокирующее замечание

### P0-AQ-FIN-F6-DELIVERED-ARTIFACT (IN_SCOPE, major)

Контракт: `P0I-FIN-01` — «…не приводит к повторной доставке, публикации технической заглушки и ложной классификации хода как незавершённого исследования; состояние хода отражает фактическую доставку»; owner §4 — «Если инструмент уже самостоятельно доставил пользователю именно запрошенный конечный результат, отсутствие дополнительного текстового ответа от LLM не должно приводить к повторной доставке… или ошибочной классификации успешного выполнения».

Факт: ветка `services/direct_chat_service.py:7866-7881` закрывает ход при `media_delivered(raw)`, но не вызывает `_mark_turn_text_replied`; `finally` (`:8191-8192`) помечает ход отвеченным только для `_image_delivered_this_turn`. F6-производитель (`:5646-5670`) видит сообщение с `?` и создаёт durable `unanswered_question` follow_up, который позже порождает второе текстовое сообщение по уже отвеченному артефактом запросу.

Воспроизведение (независимый probe, реальная `DatabaseService`, `download_media` ok, `_ScriptedLLM l2=""`):

```
query="can you send this video?"  chat=-100900
dispatched=["download_media"] sent_texts=[] react_calls=0
follow_up_intents=[{"origin":"unanswered_question","kind":"follow_up","goal":"can you send this video?"}]

query="send this video"          chat=-100901
dispatched=["download_media"] sent_texts=[] react_calls=0
follow_up_intents=[]
```

На базе тот же ход отправлял детерминированный partial (запрещённый §4) и follow_up не создавался. То есть кандидат убрал запрещённый текст, но не закрыл состояние хода для не-картиночного медиа (video/file). Сценарий owner §1A — именно `download_media` с видео.

Ожидаемо: для доставленного артефакта ход считается отвеченным (как в image-ветке), follow_up не создаётся, второго сообщения нет. Требуемая коррекция локальна: пометка хода в ветке артефакта или расширение условия `finally` на `media_delivered`; новый тест должен использовать запрос с `?`.

## 4. Тесты и RED/GREEN

* `tests/test_p0_answer_finalization.py` на кандидате: **13 passed**.
* Тот же файл на базе (после `git checkout e3467ccb7 --` четырёх файлов): **10 failed, 3 passed** — ровно заявленный RED; 3 прошедших — позитивные контроли (запрошенная story публикуется, модельный ответ при рабочем Writer, analysis уже блокировался).
* Затронутые наборы (22 файла из evidence): **762 passed, 2 failed**; оба падения — известный дрейф канона (18 vs 17 схем) и `OSError WinError 6` в Windows-раннере, не связаны с diff.
* Новые тесты дискриминируют: мутации M1–M3 убиты (см. verdict JSON).
* Legacy-тесты: каждое изменение привязано к owner §2/§4; ослаблений «для удобства» не найдено. `test_smart_p0_checkup` теперь проверяет существующий `LLMBadResponseError`/silence-путь вместо программного отчёта — это смена контракта владельцем, а не ослабление.
* Пробел покрытия: delivered-artifact тест использует запрос без `?`, поэтому F6-регрессия не поймана (backlog `P0-AQ-TEST-F6-GAP`).

## 5. Reused rows

* `R-FAIL.6` — PASS: пустой final не подставляет произвольную фразу; исход — silence/честное состояние, причина в `research_state`/телеметрии.
* `SC-BUD-PARTIAL` — частично superseded owner §4: детерминированный partial удалён, но при рабочем generative path частичный результат формирует модель; причина сохраняется. Не дефект кандидата.
* `SC-CMP-PARTIAL` — не затронут; логика продолжения/незавершения не менялась.
* `BGS-04` — не затронут; универсального вето на свободную генерацию не добавлено, контракт трансформаций не менялся.

## 6. Ограничения доказательств

* Live production replay не выполнялся (не требуется для code-level контракта этой полосы; кандидат не деплоился).
* Проверка effective-state production не входит в это ревью.
* Долгосрочное качество ответов не оценивалось (bounded acceptance).
* Два падения затронутого набора приняты как pre-existing по причине/коду и отсутствию затронутых файлов; отдельный base-прогон этих двух тестов не повторялся.
* Временный probe `p0probe_f6.py` и его SQLite созданы под `%TEMP%\opencode`, после сбора результата удаляются; в репозиторий не входят.

## 7. Write scope

Diff кандидата — только `services/*.py`, `tests/*.py` и evidence-файл полосы. Нарушений write scope нет. Во время ревью product-файлы временно переключались на базу для RED и мутаций и восстановлены: `git status --porcelain` пуст, HEAD `7b936d75c92b7378b7e6cddd47cc5741a5315130`.
