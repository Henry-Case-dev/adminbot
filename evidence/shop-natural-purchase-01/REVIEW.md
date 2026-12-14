# Independent review — SHOP-NATURAL-PURCHASE-01 (group active-session continuation conflict)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d895fb2b0ffe22bYPBK8lgf3yH` (2026-12-15). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-personality-group` at evidence HEAD
> `882986963545f0883b0c916e3729ede7d99f97c1`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact product candidate:** `b1fc8d6971a0d41e58214611109a1facfe32abd3`
**Evidence HEAD inspected:** `882986963545f0883b0c916e3729ede7d99f97c1`
**Recommended `review_ref`:** `evidence/shop-natural-purchase-01/REVIEW.md`

**Visual review: passed** on exact candidate `b1fc8d697` for scopes:
- `Telegram: оформление услуги в населённом групповом чате — активная сессия, семантическое продолжение ввода, контрольное подтверждение «Верно?»/Да/Отмена и результат`
- `Telegram: различимые карточки/сообщения магазина и обычного Writer в группе при активной сессии (без перехвата чужой переписки)`

**Status:** local engineering approval with live Telegram check explicitly
deferred as mandatory acceptance; no files modified.

## Product root cause and fix verified

- Production root-cause mechanism matches base code and candidate fix:
  base `574df719d` used raw `message_thread_id` in `_thread_id_of`, returned
  empty `open_checkout_summary` when intake absent, emitted `Срок: 0 с` and
  task-only `описать поручение…`, and only coerced `relation=continue|edit`
  for `task`. Candidate normalizes forum scope via real Telegram markers
  (`handlers/shop_panel.py:5973-6011`), fixes `Message.answer` duplicate
  `message_thread_id` (`:6315-6345`), exposes canonical product prompts and
  explicit `managed_service`/`service_id`/`relation` contract
  (`:511-672`, `:2416-2462`), covers all products in relation coercion
  (`services/direct_chat_service.py:10801-10825`), and moves pre-L1
  continuation after update marker and per-chat slot (`:6946-6990`). Existing
  forum-topic isolation and non-forum reply-chain normalization are consistent
  (`_session_thread_scope_ok`, `_active_session_for_message`).
- Genericness/no hacks: no phrase/character/keyword tables, no test-only
  handlers, no new artificial limits, no deleted/weakened meaningful
  assertions. Edits to `rev14`/`rev20`/`test_shop_pending_input_plain_2026_12_12.py`
  add real forum markers while preserving previous defaults/semantics.
- New regression file `tests/test_shop_natural_personality_group_2026_12_15.py`:
  14 substantive cases; base split 7 failed/7 passed consistent with base code;
  covers plain, reply-chain root, duplicate/concurrent, unrelated same-buyer
  and foreign participant, forum topics, personality_vote, task/moderation,
  avatar photo, two buyers, window expiry/window_lost, image_generation.
- Real-model simulator: script uses real Dispatcher/handlers/L1-Writer/
  panel/order/effect over virtual Telegram stand, read-only product config,
  isolated temp stores, no production writes/secrets in PASS JSON; 27/27
  checks, model `nano-gpt.com / deepseek/deepseek-v4.1-flash-1017-uncensored`.
- Visual fixture: `captured-states.json` and HTML/PNG at 360×1024 and
  1024×768 show exact candidate copy/buttons («Напиши обычным сообщением…»,
  «Меняем личность на эту? … Всё верно?», Да/Изменить/Отмена, ordinary Writer
  reply while draft remains), clearly labelled non-official deterministic
  fixture, no overflow/clipped buttons/internal tokens.

## Evidence packaging fixes verified

- **B1 closed — logs present and consistent:**
  `evidence/shop-natural-purchase-01/checks/` contains tracked `.txt` logs;
  no `.log` references remain. `base-red.txt`: 7 failed, 7 passed (14
  collected; expected base failures; explains temp base test copy).
  `candidate-green.txt`: 14 passed. `shop-moderation-broad.txt`: 5 failed,
  2578 passed. `direct-prompts-broad.txt`: 2 failed, 446 passed.
  `base-identical-failures.txt`: 7 failed — same 5 shop/moderation + 2 prompt
  fingerprint failures listed in README. README paths match actual files;
  `SHA256SUMS` lists 19 evidence files (all present; excludes itself),
  including all 5 logs. Hash recomputation not possible in read-only lane;
  list/path consistency checked.
- **B2 closed — owner directive present:**
  `plans/owner_inputs/2026-12-15-personality-group-checkout-conflict.md`
  added and contains owner’s 2026-12-15 production group checkout directive;
  content matches stated requirement; SHA-256 not recomputed in read-only lane.
- No product/test changes since `b1fc8d697`: spot-checked
  `handlers/shop_panel.py`, `services/direct_chat_service.py`,
  `services/shop_panel.py`, new regression test retain previously reviewed
  implementation/markers/behavior; evidence/docs packaging is only delta.
  Prior visual evidence remains bound to unchanged candidate.
- Non-blocking cleanup closed: real-model JSON now records `product_commit`/
  `candidate_tree` `4f2353529b257e11aa623c5713ce1f27cdbcbed1`, owner
  participant IDs redacted to `owner-redacted`, all 27 check results identical
  PASS; README production IDs redacted. Live Telegram/Stars/outbid honestly
  deferred.

## Blocking findings

None.

## Non-blocking notes / honest gaps

- **Live Telegram check remains mandatory deferred acceptance:** run in
  canonical «Тестовая» via authorized non-authoring executor (plain non-reply
  and reply-chain descriptions, content confirmation/Да, unrelated same-buyer
  text, other participant non-capture, confirm/apply/result; forum-topic
  isolation if available). Full acceptance/DONE must not be claimed until it
  passes; platform/credential gap in current read-only lane, not product
  defect. No real Stars/outbid live proof claimed (outbid covered
  deterministically).
- Evidence reproducibility note: real-model JSON metadata (`candidate_tree`,
  `privacy_redaction`) added outside
  `scripts/run_shop_personality_group_semantic.py`, which only writes
  `product_commit` from CLI; check results/events unchanged.
- Visual fixture limits: local deterministic non-official Telegram render;
  Chromium PNG lacks emoji glyph font (tofu box in fixture only), and
  result/expiry/outbid rendered states not in new fixture. Prior visual pass
  applies to affected waiting/confirm/unrelated states on exact candidate;
  official Telegram rendering remains part of deferred live check.

## Russian outcome

Пробелы evidence закрыты: логи base-red/candidate-green и широких прогонов
лежат в `checks/*.txt`, их итоги совпадают с README, `SHA256SUMS` перечисляет
все 19 файлов, ссылок на игнорируемые `*.log` нет; owner directive добавлена и
по содержанию соответствует распоряжению владельца. Метаданные real-model
исправлены, production-ID отредактированы, результаты проверок не изменены;
продуктовый код и тесты с кандидата `b1fc8d697` не менялись, прежний
visual_review применим к точному кандидату. Блокирующих замечаний нет;
локально кандидат готов к контролируемой доставке, но живая проверка в
«Тестовой» остаётся обязательным отложенным этапом приёмки до полного DONE.
