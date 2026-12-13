# VIRTUAL-SEMANTIC-01 — P3 target fallback (review F1)

Scope: the target-resolution defect found by independent P3 review
`evidence/virtual-semantic-p3-review/REVIEW.md` (F1). The P3 `media_allow`
filter fix and the reverse-checkout fix are **not** changed here.

## Identity

- Base of the combined candidate: `70a34a62db228831c9209329a904a34441e6eb29`.
- Combined candidate before this fix:
  `8704486a6a768241ccad2bd1050d31ee87e7b709` / tree
  `24c8493b190ebd9b133f7a483f6e9893aaf12f8a` (contains `838b3d52` media
  filter and `2de5d8bb0` reverse checkout).
- Fix commit / final candidate: recorded in `identity.txt`.
- Product files changed: `services/shop_moderation_intent.py`,
  `services/shop_moderation_intake.py`. `handlers/shop_panel.py` is untouched
  (`sha256 46b86564…`, same as fix-2 identity).
- Tests added: `tests/test_virtual_semantic_p3_target_fallback.py`.

## Observed defect (journey14)

Required phrase: «Бот, снова разреши @u6003 отправлять медиа».

Recorded payloads (`evidence/virtual-semantic-p3-fixed/attempts/journey14/llm_raw.json`):

- real L1 `service_params`: `action="unmute"`, `target_username=null`,
  `target_ref="#6003"`, `target_label="Сергей"`, `match_media="media"`;
- specialized intake: `capability="media_allow"`, `target_ref="p20"`,
  `target_username=null`, `target_mention="Сергея"`;
- product: `missing=["target_not_member"]`, «Этот участник сейчас не в чате»,
  no preview, order or invoice — although 6003 was a current member.

Cause:

1. `p20` was *not* a random token: in that populated chat it was a real
   roster handle of a **former** participant. `_explicit_target()` therefore
   accepted it and `verify_target()` truthfully reported that identity absent.
2. The user's literal `@u6003` was dropped by the specialized parse
   (`target_username=null`). `_has_explicit_target()` treated the invented
   ref as target evidence, so the L1 fallback block was skipped entirely.
3. A display-name paraphrase («Сергея») also counted as explicit evidence
   even though it matched no roster identity.

The primary P3 run passed only because its L1/parse happened to return
`target_username=u6003` / `target_ref=p7`; the same phrase was not stable
across realistic L1 outputs.

## Fix (owning mechanisms)

`services/shop_moderation_intent.py`

- `_text_usernames()` reads a formal `@username` token from **this turn's**
  user words (protocol syntax, not a phrase table) and ignores the bot's own
  name and e-mail/URL shapes.
- `_materialize_target()` resolves that token through the same canonical
  directory before a model ref can decide identity (`1a`). A resolved typed
  username wins; an unresolved one yields its honest typed status instead of
  a different (or absent) participant. Message-only capabilities
  (`delete_message`) are excluded: a mentioned name never replaces the
  replied message.
- `parse_intent(..., user_text=...)` receives the current message, not the
  accumulated proposal text, so an old `@username` from a previous turn is
  not re-resolved; a repeated username already known as
  `source_unavailable` is not re-queried.
- `resolve_explicit_target(..., text=...)` exposes the same cross-check to the
  intake's L1 fallback seam.

`services/shop_moderation_intake.py`

- `_has_explicit_target()` now needs a *usable* identity: a ref counts only
  when it is a real roster handle (`reply` only with a real reply), and a
  display-name paraphrase counts only when the roster matches it exactly.
  An invented ref or an inflected mention no longer suppresses the L1 read of
  the same message.
- The L1 fallback passes this turn's words (`body`) to
  `resolve_explicit_target`, so a label-only L1 plan can still resolve the
  username the user typed.

No phrase-to-action table, no new resolver, no new roster or registry:
existing `addressee_resolution`/`participant_directory` data and the existing
L1/parse/checkout wiring are reused.

## Tests and results

`tests/test_virtual_semantic_p3_target_fallback.py` (6 tests):

1. exact journey14 L1/intake payloads + a roster where `p20` is a real former
   member → parsed/resolved target is 6003, `media_allow`;
2. same payloads through the real intake/checkout → reaches the reverse
   precondition (`not_restricted`) with target 6003; no `target_not_member`,
   no order, no invoice;
3. invented non-roster ref (`p99`) falls back to the L1 named target;
4. message-only `delete_message` keeps the replied message reference;
5. repeated typed username after a source outage is not re-queried;
6. truly unknown typed username asks, names no other participant and creates
   no order/invoice.

RED/GREEN on the exact tree (see `red-base.txt`, `green-focused.txt`):

- base `8704486a` without the fix: 4 failed / 2 passed (the four behavioural
  regressions fail; the two guard tests pass on both trees);
- fixed candidate: `82 passed` for the new file plus the existing media /
  reverse suites; `230 passed` for the target resolution, intent, intake,
  edit-panel, open-checkout and moderation-regression suites.

Commands and raw output: `green-focused.txt`, `green-target-suites.txt`,
`red-base.txt`.

Unchanged contracts re-run together: whole-media `media`/`all`/`все`
absorption, P2 `media_restrict` filter behaviour, subset `photo` /
`photo_video` fail-closed, reverse checkout guard.

## Pre-existing, unrelated failures

A broad selection
(`pytest tests/ -k "shop or moderation or addressee or target"`) reports
`20 failed, 2775 passed` (`broad-selection.txt`). The failing files are
asap8 init-reply/speech matrices, router isolation, shop settlement
(free-agreement pricing) and soul observer gates. The same file set run with
the two product files reverted to `8704486a` reports the identical
`31 failed, 64 passed` for that subset, so these failures predate this change
and do not touch the target-resolution contract. The known exception
`test_moderation_durable_slice_corrective::test_executor_never_sends_a_telegram_term_above_the_window`
also fails on `8704486a` (its `_Bot` has no `get_chat_member`), independent of
this fix.

## Not done / remaining gaps

- No deploy, queue change, real Telegram or Stars; the main checkout and
  `handlers/shop_panel.py` were not touched.
- The live P3 re-run and the live `relation=edit` reverse case are left to the
  separate executor; this evidence is virtual/deterministic product-path
  proof, not live acceptance.
- Review F4 (subset `condition_not_applicable` copy) is untouched: it was
  explicitly non-blocking and not part of this assignment.
