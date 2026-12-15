# Independent review — SHOP-UNIVERSAL-MEDIA-EVENTS-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8832ce1fffeP71pHEiNoUpTc3` (2026-12-15). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-media-events` at evidence HEAD
> `bd1f6a4f6ce01f1c20a97a3a17007ce74b1e094f`.

## Verdict: APPROVED / READY_TO_SHIP (engineering approval; real-model/live deferred)

**Product candidate:** `a0bf98131446f04f14021f5d71ff8764df9a49cc`
(tree `654e62d0fe66103e99312ab3530800a5bcf39f1f`).
**Evidence HEAD:** `bd1f6a4f6ce01f1c20a97a3a17007ce74b1e094f`.
**Branch:** `feat/shop-universal-media-events-2026-12-15` ·
**Base:** `41ba8bf45505bf72ac6a542a345acabc47e50c5d`.
**Recommended `review_ref`:** `evidence/shop-universal-media-events-01/REVIEW.md`.

## Blocking findings

None. All four prior blockers closed:

- **B1 media clarification by photo:** closed. Formal `parameter=media` persists
  in task clarification error state (`services/shop_panel.py:847-858`,
  `handlers/shop_panel.py:3420-3434`). `_session_awaits_media` +
  `_pending_session_accepts_text` + `pending_input_trigger` +
  `_shop_panel_pending_input` accept bare photo/photo reply same owner/chat/
  topic with/without caption, persist durable public ref, recompile/preview
  once (`handlers/shop_panel.py:1096-1104,1114-1136,1947-1962,2146-2195,
  2198-2238,3330-3354,3437-3505`). Non-media clarifications require text;
  foreign user/chat/topic not consumed. Body uses caption
  (`_message_body_text`, `:1087-1093,2683,2817-2826`), duplicate updates do not
  recompile/take over Writer. Copy truthful (`services/shop_panel.py:2353-2399`).
  Tests `test_shop_media_events_review_fixes.py:169-341` cover bare photo once,
  caption optional/reply, foreign/non-media negatives, copy, L1 caption.
- **B2 explicit media mapping forms:** closed. `_validate_media_spec` validates
  all aliases (`asset_id/media/ref_id/ref/token`) and rejects unsupported/
  conflicting values (`services/managed_directives.py:1166-1243`); unified
  `explicit_reference_value` + resolver honor all aliases, never fall through
  auto-selection (`services/media_references.py:796-867,962-1086`); tests cover
  all forms/multiple candidates/wrong-chat/expired/forged cross-chat rejection
  (`test_shop_media_events_review_fixes.py:344-447`).
- **B3 kind-first media routing:** closed. Explicit `kind` priority before MIME
  for photo/document/animation/sticker/voice/video_note/audio/video; MIME only
  when kind absent; unknown explicit kind honest error; captions omitted for
  sticker/video_note per API, video-note fallback to document on TelegramBadRequest
  (`services/media_send.py:94-183`). Virtual sim models `SendSticker`/
  `SendVideoNote` and normalizes videonote
  (`tests/support/virtual_telegram_sim.py:435-487`); tests 10 kind/MIME combos +
  inference/unsupported/actual bytes/reply/caption (`:450-500`).
- **B4 active panel-draft retention:** closed. Read-only `shop_panel_drafts`
  scan with `superseded=0`, nonterminal stage, `expires_at > now`, row/chat-scoped
  bare asset ids and validated `ar1:` tokens (`services/media_artifacts.py:109-117,585-643`);
  tests active draft protection default keep=500/keep=0/restart and
  other-chat/terminal/cancelled/expired release (`:503-596`); existing
  directive/order/event protections unchanged.

## Non-blocking fixes verified

- `normalize_product_payload` preserves sanitized public `media_refs` and
  rejects malformed/raw values (`services/shop_catalog.py:1672-1708`; tests
  `600-639`).
- Captionless media semantic condition reaches real model with structured media
  facts (`has_media`, kind/MIME/public asset facts; no raw pixels/file_id)
  (`services/managed_directives.py:4183-4227,4254-4284`; test `642-698`).
- `fetch_media` resolves durable saved/context refs via
  `resolve_tool_media_path` and reports honest ambiguity
  (`services/universal_capabilities.py:637-668`; test `701-729`).
- Evidence binds candidate commit/tree/base and file SHA-256 in fixture/render/
  gap JSON; root README and all changed files in SHA256SUMS; real-model gap
  JSON carries `required_later_acceptance` checklist for
  `SHOP-UNIVERSAL-ACCEPT-01`.

## Verification / compatibility

- New review-fix suite **25 passed**; original focused suite **23 passed**;
  targeted 29 files **1086 passed, 0 failed**; broad affected **2685 passed,
  0 failed**. Earlier timing-sensitive lock contention failure preserved and
  clean rerun on same candidate passed all 1086.
- No test weakening found; existing test files unchanged except new suite and
  simulator support; original event-context/prompt audit pins unchanged.
- Prompt audit 396/95/93/2/0; `FACTORY_SET_SHA256_12=487057e586e7` and seals
  unchanged; version remains `2.58.350`; no DDL changes (panel draft
  `_media_refs` uses existing `reply_target_json`).
- Base-identical pre-existing failure `test_expression_isolation_followup.py::
  test_fingerprint_constant_matches_recomputed_registry` remains registry hash
  vs stale pin; not candidate regression. RED-on-base evidence consistent; no
  candidate-only failures observed.

## Visual review

**visual_review verdict: PASSED** on exact candidate
`a0bf98131446f04f14021f5d71ff8764df9a49cc`.
**Scope:** `Telegram: карточка/подтверждение и результат мультимодального или событийного поручения`.

Inspected all six screenshots + `visual-states.json` /
`visual-states-checks.json` / `rendered-checks.json` at 360 and 1024:
- Media clarification card: truthful copy «Пришлите фотографию или напишите,
  какое медиа имеете в виду…», price/payment disclaimer, «Звёзды пока не
  списаны», no confirm/pay button, exact buttons «← Назад», «Изменить»,
  «Отмена».
- Photo-answer confirmation card: exact buttons «Подтвердить и оплатить»,
  «← Назад», «Изменить», «Отмена»; truthful event/term display; confirm present.
- Event result photo: actual PNG bytes, `reply_to_message_id`, exact caption
  «Держи фото», reply notice; no overflow/clipping, readable sizes, no internal
  tokens.
- All pages clearly labelled non-official local Telegram reconstruction with
  candidate prefix; checks all `all_ok: true`. Local emoji fallback documented
  and does not alter captured product strings. No material visual/unsloP defect.

## Honest gaps

- **Real configured product-model semantic run not executed:**
  `results/real-model-gap.json` honestly `UNVERIFIED_PLATFORM_GAP`
  (`has_product_llm` false); no model output fabricated. Deferred to authorized
  `SHOP-UNIVERSAL-ACCEPT-01` executor with real product model per included
  checklist (natural media task, bare-photo/photo-reply clarification, explicit
  ref forms/negatives, event/conditional timing/dedupe, kind-first send, panel
  retention, captionless semantic media, `fetch_media` saved context). Not a
  fake-model substitute.
- **Live Telegram / Stars / official client** not checked; visual evidence is
  local Chromium reconstruction, clearly labelled, not independent Browser Use
  or official Telegram.
- **Independent non-authoring test execution** not run in this read-only
  review; supplied pytest logs are Builder-run on candidate. Intended workflow
  executor should independently re-confirm focused/targeted suites if required
  by deployment gate; no evidence of hidden failures in inspected artifacts.
- Minor non-blocking limitations: media clarification attachment acceptance
  covers photo/image-document (`_extract_image_file_id`); video/voice/video-note/
  audio/document answers to generic media clarification still follow text/caption;
  copy truthful for photo scope. `_validate_media_spec` permits source keyword
  in alias alongside conflicting `source` key (resolver prefers alias; no wrong
  asset fallback observed). Broader multi-kind clarification attachments can be
  covered in `SHOP-UNIVERSAL-ACCEPT-01`. Broad/targeted log warnings contain
  Builder worktree path strings (no secrets/private data observed).

## Plain Russian outcome

Кандидат `a0bf98131446f04f14021f5d71ff8764df9a49cc` **APPROVED /
READY_TO_SHIP** по инженерному ревью. Все четыре прежних блокера (B1–B4) и
неблокирующие доработки закрыты кодом, тестами и обновлённым evidence; новых
зависимостей, DDL, изменения версии или печатей промптов нет; 25/23 новых/
исходных тестов, 1086 targeted и 2685 broad проходят по журналам, единственный
известный сбой expression-isolation идентичен базовому. Визуальное ревью
точного scope `Telegram: карточка/подтверждение и результат мультимодального
или событийного поручения` — **passed**: все 6 рендеров 360/1024 чистые,
копирайт и кнопки достоверны, пометка локальной реконструкции присутствует,
переполнений и внутренних токенов нет. Честные пробелы: реальный прогон с
настроенной моделью (`UNVERIFIED_PLATFORM_GAP`) и живой Telegram/Stars/
официальный клиент не выполнялись — перенести в авторизованный
`SHOP-UNIVERSAL-ACCEPT-01` по приложенному чек-листу; независимое повторное
исполнение тестов отдельным исполнителем в этом read-only ревью не выполнялось.
