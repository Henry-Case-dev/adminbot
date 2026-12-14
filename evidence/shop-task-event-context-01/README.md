# SHOP-TASK-EVENT-CONTEXT-01 — event content reaches the task executor

## Candidate binding

- Candidate `14d5d42299333ffb5f12090f35cfe76df85395e5`
  (tree `62241414f4eb93f022f8b32faa89d7b70baef597`, `APP_VERSION 2.58.347`,
  branch `fix/shop-task-event-context-2026-12-14`, base `5c4d86729`).
- Source verification `results/source-verification.json`: 13,973 product files
  hashed against the candidate's Git blob IDs, `mismatch/missing/extra = []`,
  `result PASS`. Test-support overlay same harness commit
  `030696fc8eab0a359cfa241ba7996f1ef2b79648` plus the accepted r5 one-hunk
  virtual Telegram overlay; product bytes are a `git archive` of the candidate.
- Real-semantic runner reused unmodified from evidence commit
  `10af22eb150765484a587d72be3e9fca1a83a493`
  (`evidence/shop-acceptance-current/run_current.py`,
  `journey_runner_current.py`, `run_with_product_llm.py`).

Source snapshot preparation (no product file patched):

```
git archive --format=tar 14d5d4229 | tar -x -C <prepared-candidate-src>
for rel in tests/__init__.py tests/support/virtual_telegram_sim.py   tests/support/virtual_telegram_log.py tests/support/virtual_semantic.py   tests/support/virtual_semantic_scenario.py   tests/support/vote_simulation.py tests/support/grant_clock.py; do
  git show 030696fc8eab0a359cfa241ba7996f1ef2b79648:$rel \
    > <prepared-candidate-src>/$rel
done
git show 10af22eb1:evidence/shop-acceptance-current/overlay/tests/support/virtual_telegram_sim.py \
  > <prepared-candidate-src>/tests/support/virtual_telegram_sim.py
```

`results/source-verification.json` records the independent Git-blob
verification of the prepared tree (`PASS`).

## Root cause and fix

Confirmed defect from `evidence/shop-acceptance-current/`:
`R4-02-EVENT-TEXT-UNAVAILABLE`. The real direct-chat event entry put the new
message text into the event payload, but `managed_directives.notify_event`
stored only `event_key/chat_id/user_id/message_id`; `DirectiveStepContext.event`
projected ids only; `_loop_data_block` fed only ids to the loop/LLM. The real
model then answered that it saw only event ids.

General mechanism fixed (no phrase/regex hardcode, no compensating
postprocessor, no new artificial limit):

- `action_directive_events.content_json` (additive `TEXT NOT NULL DEFAULT '{}'`)
  stores the matched occurrence's whitelisted content/provenance: full text,
  `kind`, `media_kind`, `has_media`, `reply_to_bot`. Unknown caller keys are
  dropped. No logs/audit receive text.
- Migration v64 (`directive_event_content_v64`) adds the column with a
  `PRAGMA table_info` guard; idempotent on fresh/already-v63 DBs, existing rows
  keep `{}` and project ids only. `init_schema` applies the same guard.
- `_next_pending_event` reads the row's content; `_event_projection` exposes
  ids + `event_key` + content/provenance + canonical media marker
  `[медиа: <kind> tg:<message_id>]` in `DirectiveStepContext.event`.
- `_loop_data_block` passes the actual event text and media marker/provenance
  as user-role data to the loop/LLM; caption text and media marker appear
  together, captionless media has the marker and no invented text.
- Existing occurrence identity/dedup, author filter, chat scope, cancel and
  emergency-stop paths are unchanged; foreign-author and unmatched messages
  never insert event rows or content.

## Deterministic verification

Command (candidate source used is the prepared archive above):

```
/scratch/oc-abvenv312/bin/python -m pytest -q \
  tests/test_shop_task_event_context_01.py \
  tests/test_shop_agentic_execution.py \
  tests/test_managed_directives.py \
  tests/test_managed_directives_full_sequence_2026_12_04.py \
  tests/test_shop_task_semantic_delay_r8.py \
  tests/test_direct_chat_handlers.py \
  tests/test_addtr_entry_caption.py \
  tests/test_shop_task_root_fix_r5.py \
  tests/test_shop_task_root_fix_r6.py \
  tests/test_shop_vote_store.py \
  tests/test_mca14_schema_additive_round1027.py \
  tests/test_shop_release_258297.py \
  tests/test_t5150_startup_migrations_round1046.py \
  tests/test_shop_personality_task_effects.py \
  tests/test_shop_task_plan_contract_2026_12_12.py \
  tests/test_shop_pending_input_plain_2026_12_12.py \
  tests/test_direct_chat.py
```

Result: `596 passed` (`results/pytest-targeted.log`). New focused suite
`tests/test_shop_task_event_context_01.py`: 12 passed, including real
`direct_chat_handler` text and caption/photo intake, stored row content,
executor context projection, loop/LLM prompt containing actual event text,
duplicate same-update single row/occurrence/effect, foreign-author ignored,
restart recovery, cross-chat scoping, media marker without fake text,
additive migration/old-row compatibility, cancel and emergency-stop denial.
Existing S1/S2/bounded/cancel/emergency suites remain green (no test weakened;
the previous "ids only" assertion was updated to assert stored media
provenance and absence of invented text/log leakage).

## Real-semantic S3 attempt — external blocker (not product failure)

Attempted bounded S3 event runner on the exact candidate with the accepted
scripts:

1. Configured harness provider (`apinet.cloud`, `deepseek-v4-flash`):
   `LLM HTTP 403 | code=insufficient_user_quota`; plan compilation stopped
   before any event stage. Raw: `results/real-s3-apinet.json`.
2. Production provider (`nano-gpt.com`, `deepseek-v4-flash`, obtained
   read-only via the authorized wrapper; no key stored):
   `LLM HTTP 401 | code=invalid_api_key ("Invalid session")`; stopped before
   any event stage. Raw: `results/real-s3-product-provider.json`,
   `results/real-s3-bootstrap.json` (host/model/key length only).

Exact verdict: **`UNVERIFIED: external provider quota/auth unavailable`**.
No claim is made that a real model answered an S3 event based on its content.
The blocker is external credentials/quota; the deterministic tests above prove
the corrected product path, and the visual evidence below is explicitly
labelled as a deterministic fixture. Summary: `results/real-semantic-blockers.json`.

## Visual-quality evidence (`Telegram: сообщение события и ответ поручения по его содержанию`)

Because the real semantic run was blocked, the rendered surface uses a
**clearly labelled deterministic/controlled fixture** that executes the real
product path (`direct_chat_handler` -> `notify_event` -> durable row ->
`DirectiveRunner` -> loop -> `_loop_data_block` -> real sender), replacing only
the external LLM boundary with a fixture that fails closed unless the actual
stored event text is in the loop prompt.

Commands:

```
python evidence/shop-task-event-context-01/run_deterministic_fixture.py \
  --source <prepared-candidate-src> \
  --out <probe>/deterministic
python evidence/shop-task-event-context-01/render_telegram_messages.py \
  --input <probe>/deterministic/deterministic-run.json \
  --out <probe>/rendered
```

Retained results:

- `results/deterministic-run.json` — actual captured event text, stored row
  content, real loop prompt, delivered message and checks (all true).
- `results/telegram-event-reply-360.png` / `.html` — 360×720 rendered output.
- `results/telegram-event-reply-1024.png` / `.html` — 1024×720 rendered output.
- `results/rendered-checks.json` — at both widths: no horizontal overflow,
  exact event/reply text match, bubbles within viewport, no bubble overflow,
  font size 16 px. The page labels the controlled fixture and does not claim
  to be the official Telegram client or a real-model run.

Visual/copy scope: rendered message surfaces only; no product UI copy was
changed by this fix. The fixture label is factual Russian copy; bubbles use
ordinary readable contrast and no decorative chrome.

## Gaps / disposition

- Real semantic S3 event delivery remains unverified solely due to external
  provider quota/auth (403 / 401); no paid call succeeded; no secret printed.
- Official Telegram client rendering was not exercised; rendering is the
  labelled local Telegram-style fixture at 360/1024 px.
- No production, real Telegram/Stars, other worktrees, or workflow DB state
  was changed. Disposable probe source/work directories were cleaned after
  copying the retained evidence above; this directory is the retained
  candidate-bound evidence.
