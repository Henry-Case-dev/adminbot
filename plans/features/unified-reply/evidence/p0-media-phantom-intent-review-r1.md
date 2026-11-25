# P0 — MEDIA BINDING F1: независимое ревью r1 (contract-level)

Date: 2026-11-26. Reviewer session `ses_dececa958ffeYkuRMuNNRDvaDD`.
Lane: `P0-MEDIA-F1` (`fix/p0-media-phantom-intent`) — исправление подтверждённой причины C1.
Контракт: `plans/owner_inputs/2026-11-26-p0-direct-trigger-l1-media.md` (sha256 `528eac7f41c79373676df80f4b4dc32ddf7d4fb9d3ccf3debe9b2f731a2275b2`), §4.
Строка: `plans/features/smart-module-semantic-routing/requirements-map-p0-trigger-2026-11-26.json` → `P0T-MEDIA-01`.
Причина: `plans/features/unified-reply/evidence/p0-media-binding-diagnosis-2026-11-26.md` (C1).
Границы: `AGENTS.md` — BOUNDED ACCEPTANCE (2026-11-25); оценивался только F1-срез строки, не общее качество медиаповедения.
Проверено независимо: диф, реальные вызывающие места, реальные утверждения тестов, собственные counterexample-пробы, 3 мутации.

## Verdict

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "170f70e3f41940b76e11796cf2f89a40a554800e",
  "candidate_code": "e07fd5c3211f81376d392faf780121db7966a423",
  "candidate_tree": "80bd7c664062f50f906a4f9fc0acf6c6e7837109",
  "evidence_tree": "cbac82170cc8d8b843dbd58dfc92310510268cf6",
  "base": "4e5374536e45bcf97e9aa8544d68493fa2cbe6e0",
  "deployed_ancestor": "f2cb38c8412506261504b4000f7a7a53be143851",
  "branch": "fix/p0-media-phantom-intent",
  "pushed_tip": "170f70e3f41940b76e11796cf2f89a40a554800e",
  "reviewer_session": "ses_dececa958ffeYkuRMuNNRDvaDD",
  "rows": {
    "P0T-MEDIA-01": "PASS_F1_SLICE (row remains PENDING until F1 + F2 combined proof; F2 reviewed in its own lane; reply-target part belongs to P0T-REPLY-01)",
    "P0R-MEDIA-01": "NOT_JUDGED_IN_THIS_SLICE (no regression evidence found)",
    "P0R-MEDIA-02": "NOT_JUDGED_IN_THIS_SLICE (no regression evidence found)",
    "SMR-INV-22": "NOT_JUDGED_IN_THIS_SLICE (C2 part remains with F2)",
    "BGS-ANC-11": "NOT_LOCATED in the maps read (honest: not judged)"
  },
  "tests": {
    "new_file_candidate": "12 passed (tests/test_p0_media_phantom_intent.py)",
    "new_file_base": "5 failed, 7 passed (same 5 names as builder reported)",
    "adjacent_parity_set": "candidate 412 passed / base 412 passed (0 failed on both sides, identical file set)",
    "adjacent_set_files": "test_evol_vision_sync_core, test_evol_vision_sync_wave2, test_native_reply_media_context_round1024, test_p1_semantic_routing_demotions, test_p0_vision_fix_core, test_rc_target_media_evidence, test_p0_meme_image_only, test_p0_goal_media_2026_11_25, test_direct_chat"
  },
  "base_red": "5 failed / 7 passed: test_forwarded_audio_creates_no_phantom_intent, test_forwarded_audio_is_not_answered_with_unrelated_photo, test_voice_and_pdf_create_no_intent, test_video_without_preview_has_no_visual_asset, test_reply_to_audio_is_not_own_image_media — reproduced independently by swapping only services/direct_chat_service.py to the 4e5374536 blob (hash 553194ce8)",
  "mutations": [
    "M1 restore `message_media_type(...) is not None` for own/reply -> 5 failed / 7 passed (the same 5 phantom-intent tests): KILLED",
    "M2 predicate OR `message.audio is not None` (over-inclusive audio) -> 2 failed (test_forwarded_audio_creates_no_phantom_intent, test_forwarded_audio_is_not_answered_with_unrelated_photo) / 10 passed: KILLED",
    "M3 predicate = `message.photo` only (under-inclusive) -> 4 failed (test_visual_media_stays_media_dependent[sticker|image_document|animation|video_preview]) / 8 passed: KILLED",
    "restore after every mutation: blob dc1583af10bc837543d696565ff0e73fd8f60044 == HEAD:services/direct_chat_service.py, `git status --porcelain` empty, HEAD 170f70e3f"
  ],
  "probes": {
    "own_probe_A_incident_3_forwarded_tracks_1_photo": "candidate: readiness None x3, intents 0, one photo (intake+enqueue+ready) -> 0 deliveries, resumed 0, repeat sweep 0; base: readiness ('missing', True) x3, intents 3, deliveries [(9001,9500),(9002,9500)], resumed 2 — incident observable reproduced on base and removed on candidate",
    "own_probe_B_genuine_request_then_photo": "candidate == base: 1 intent (trigger 9800), photo 9801 linked, exactly 1 delivery (9800,9801), repeated sweep 0",
    "own_probe_C_voice_pdf_audio": "candidate: all None, 0 intents; base: ('missing', True) x3, 3 intents",
    "own_probe_D_visual_parity": "candidate and base identical: photo/sticker/image_document/animation/video_preview -> ('missing', True) + 1 intent each; video_without_preview -> base ('missing', True), candidate None; reply_to_photo -> ('missing', True) both; reply_to_audio/reply_to_pdf -> base ('missing', True)+1 intent, candidate None+0",
    "own_probe_E_keep_01": "forwarded track still rendered: `<Current_Question>` stripped text == full caption and marker `[медиа: audio tg:9001]` present — byte-identical on base and candidate",
    "own_probe_R_residual": "forwarded audio with a caption literally containing `что на фото` -> 1 intent on both base and candidate (identical; documented residual, untouched text branch)"
  },
  "findings": [],
  "non_blocking_observations": [
    "OBS-1 BACKLOG_ONLY / cross-lane: non-image media whose caption literally contains a vision-intent phrase (`что на фото`, `разбери скрин`, …) still registers an intent through the untouched text branch — measured identical on base and candidate. Not a regression and not a phantom of the media-type predicate; it is the provenance question of P0T-OWN-01/P0T-PROV-01 (owner input §2), outside F1.",
    "OBS-2 DOCUMENTED BOUNDARY: video without a preview now has no visual asset, so the turn stops being media-dependent. No recognition capability is lost (there is no raster to analyse) and the video stays in context; recorded by test_video_without_preview_has_no_visual_asset.",
    "OBS-3 COSMETIC: `_prepare_turn_media_evidence` now imports `mca_vision` twice in the same function (added import at 15439 and the pre-existing one at 15463 inside the text branch). Harmless; not worth a corrective in this slice.",
    "OBS-4 INFORMATIONAL: F1 does not fix C2 (one photo bound to two intents, foreign-author binding). Row P0T-MEDIA-01 therefore stays PENDING until the F2 lane result is integrated; F2 has its own review.",
    "OBS-5 INFORMATIONAL pre-existing: a visual own-media turn still registers a pending intent while the same message can later claim it (base parity). Belongs to the C2/consumer lane, not introduced here."
  ],
  "write_scope_violations": [],
  "proof_limitations": [
    "No production trace, log or DB was read (lane rule): the exact incident sequence, message ids and per-chat effective flags stay unconfirmed. The mechanism is reproduced locally against the same seams.",
    "No Telegram network: probes use aiogram model objects and temporary SQLite databases; no real LLM/Vision call.",
    "UI/visual layer untouched -> Playwright and Browser Use are not applicable.",
    "Adjacent parity was reproduced on the file set named by the builder (412 tests each side); other suites were not run.",
    "Mutation testing was performed inside the shared candidate worktree and fully restored (blob hash + clean porcelain + HEAD verified); nothing was committed, merged, pushed or deployed by the reviewer."
  ]
}
```

## 1. Кандидат и диф

- Код: `e07fd5c3211f81376d392faf780121db7966a423` (`services/direct_chat_service.py` +10/−2, `tests/test_p0_media_phantom_intent.py` новый). Evidence-коммит `170f70e3f` добавляет только `plans/features/unified-reply/evidence/p0-media-phantom-intent-2026-11-26.md` (139 строк).
- Изменение ровно одно — в `DirectChatService._prepare_turn_media_evidence` (`:15432-15442`):

```python
from services import mca_vision as _mv
own_media = bool(_mv.extract_image_assets(message))
reply_media = (bool(_mv.extract_image_assets(reply))
               if reply is not None else False)
```

- Ничего другого: нет TTL/кулдаунов/гейтов/новых флагов; текстовая ветка «просьба → фото позже» (`:15454-15486`) не тронута; `allow_adjacent` (`:15496-15497`) и `prepare_media_evidence` получают те же булевы значения, что и раньше, просто вычисленные по визуальному предикату.
- Не тронуты (проверено по дифу и по коду): рендер окна истории, `_render_current_question`, `_resolve_earlier_image_markers` (по-прежнему `message_media_type` на `:15312`), маркеры собственного/reply-медиа (`:15211`, `:15217`), якорь доставки `reply_to_message_id`, инициатива/Observer, `message_media_type` для tool-context (`:6970`).
- Зависимость от непроверенной trigger/force-линии: её нет. Строки `own_media = message_media_type(message) is not None` / `reply_media = …` существуют в том же виде в развёрнутом `f2cb38c84` (`:15406-15407`), предикат transport-side, символы provenance/force не используются. Единственный вызывающий — `:5829`; оба потребителя (`:5992`, `:6933`) корректно обрабатывают `None`, а `MediaReadiness.evidence_block` для `ASSOC_MISSING` возвращает пустую строку, поэтому на базе аудиоход и не получал медиа-блок в payload — возврат `None` payload-эквивалентен.

## 2. Семантика предиката (проверено чтением и пробами)

`mca_vision.extract_image_assets` (`services/mca_vision.py:1944-2028`) — ровно тот предикат, что пишет канонический реестр (`register_intake_assets`): photo (крупнейший вариант), документ с `mime image/*`, стикер (статический и анимированный + preview), animation (+ preview), превью `video`/`video_note`. Для `audio`, `voice`, не-image документа — пустой список. Обложка трека активом не считается (`_append_preview_candidate` смотрит `thumbnail`/`thumb` у video/animation/sticker, не у audio).

Следствие: не-визуальное медиа перестаёт быть «зависимым от картинки»; визуальное — паритетно базе. Пере- и недо-сужения не найдено: проба D даёт одинаковый результат на базе и кандидате для photo/sticker/image-документа/animation/превью видео и reply-на-фото, а собственные тесты падают при обоих искажениях предиката (M2/M3).

## 3. Тесты и RED

- Кандидат: `pytest tests/test_p0_media_phantom_intent.py` → **12 passed** (собственный прогон, `adminbot/.venv`, `PYTHONPATH` = корень worktree).
- База `4e5374536`: тот же файл → **5 failed, 7 passed**, имена точно совпадают с заявленными (RED воспроизведён подменой только `services/direct_chat_service.py` на blob `553194ce8`; после прогона файл восстановлен).
- Смежные наборы (9 файлов) — **412 passed на кандидате и 412 passed на базе**, 0 падений на обеих сторонах.
- Утверждения тестов реальные (реальная БД `DatabaseService`, реальные `register_intake_assets`/`enqueue_intake_jobs`/`resume_deferred_requests`), без моков, подменяющих проверяемое поведение; каждый тест падает при соответствующей мутации.

## 4. Собственные counterexample-пробы (не тесты билдера)

Сценарии: (A) 3 пересланных трека с `forward_origin` и рекламной подписью «Нажми чтобы найти песню / Скидочный бот», затем одно постороннее фото; (B) собственная текстовая просьба «бот, разбери скрин сейчас» → фото; (C) voice с подписью, PDF с подписью, аудио без подписи; (D) photo/sticker/image-документ/animation/видео с превью/видео без превью + reply-кейсы; (E) сохранность пересланного материала в контексте; (R) остаток с vision-словом в подписи.

Результаты (подробно в JSON выше):
- A: база — 3 фантомных намерения и 2 доставки описания одного фото на два разных трека; кандидат — `None` ×3, 0 намерений, 0 доставок, повторный sweep 0. Наблюдаемый production-дефект воспроизведён на базе и устранён на кандидате.
- B: идентично базе — 1 намерение, 1 доставка, повторный sweep 0 (функция «просьба → фото позже» сохранена).
- C: кандидат — `None`, 0 намерений; база — `('missing', True)`, 3 намерения.
- D: визуальные типы и reply-на-фото — байт-в-байт паритет с базой; reply-на-аудио/PDF и видео без превью — намерение больше не создаётся (заявленная граница).
- E (P0T-KEEP-01): пересланный трек по-прежнему присутствует в контексте — `<Current_Question>` содержит полный текст подписи и маркер `[медиа: audio tg:9001]`, идентично базе; история окна и `_context_row_line` не менялись.
- R: подпись «смотри, что на фото» на пересланном аудио создаёт намерение и на базе, и на кандидате — поведение не изменилось (см. OBS-1).

## 5. Мутации

| Мутация | Результат | Итог |
|---|---|---|
| M1: вернуть `message_media_type(...) is not None` | 5 failed / 7 passed (те же 5 имён) | KILLED |
| M2: `own_media or message.audio is not None` | 2 failed (оба forwarded-audio теста) / 10 passed | KILLED |
| M3: `own_media = bool(message.photo)` | 4 failed (sticker, image_document, animation, video_preview) / 8 passed | KILLED |

После каждой мутации и после всех прогонов: `git status --porcelain` пуст, blob `services/direct_chat_service.py` = `dc1583af10bc…` (= `HEAD:services/direct_chat_service.py`), HEAD = `170f70e3f`. Рабочее дерево кандидата не изменено, ничего не закоммичено/запушено/задеплоено ревьюером.

## 6. Вывод по строке

F1 выполняет свою часть контракта §4: описание изображения больше не привязывается к аудиозаписи через «медиа-зависимость» не-визуального медиа, фантомные durable-намерения не создаются, «просьба → фото позже» и паритет визуальных медиа сохранены, пересланный материал остаётся в контексте, TTL/кулдауны/гейты не вводились. Блокирующих находок нет.

Строка `P0T-MEDIA-01` остаётся PENDING до объединённого доказательства F1 + F2 (C2: одно фото на два намерения, чужой автор) и части reply-target (`P0T-REPLY-01`); это состояние строки, а не дефект данного кандидата. Остатки (OBS-1…OBS-5) нон-блокирующие и не требуют правок в этом срезе.

## 7. Очистка

Временные SQLite-базы проб создавались в `%TEMP%\opencode` и удалены в `finally`; в worktree кандидата новых файлов нет; единственный записанный артефакт — этот отчёт в основном плановом checkout. Production не затрагивался.