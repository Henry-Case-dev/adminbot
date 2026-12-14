# SHOP-ACCEPTANCE-01 current — corrected isolated executor

Executor: non-authoring acceptance runner. This directory is the only write
scope; product/tests/source, old evidence, workflow DB, production and real
Telegram/Stars were not modified. This is not an approval and it does not close
the workflow task.

## Candidate binding

- Candidate `5c4d86729ddad27c97e064be6534ef2963542c40`
  (tree `82988a57d60faf7227315c468a7a7b78a4876949`, `APP_VERSION 2.58.347`,
  branch `builder/shop-acceptance-2026-12-14`; base
  `release/2.58.347-lp-fixes`). R4 candidate `1fd2908d…` is an ancestor.
- Harness overlay: `030696fc8eab0a359cfa241ba7996f1ef2b79648` (populated
  virtual Telegram + independent virtual Stars), plus the accepted r5 one-hunk
  catalog-restart handoff. Only `tests/support` is overlaid; product bytes are
  a `git archive` of the candidate.
- Source proof: `results/source-verification.json` — 13,972 product files
  hashed by their Git blob IDs, `mismatch/missing/extra = []`, `result PASS`.
  `results/source-binding.json`, `results/prepare.stdout.txt`.
- Runner identity: `journey_runner_current.py` Git blob
  `a76b08c07c96f91aa9fa51edaa2f4d087fc2a9a2`; `run_current.py`
  `3a761838accb554baa775396adc7628609f256c8`; `prepare_source.py`
  `4823c7689148bb18adb4b089c348c6b307661e9f`; `run_with_product_llm.py`
  `1881e93564b2520fcca4acdb199af63791009116`.

## What was repaired (R4-01/R4-02/R4-03)

The r3 runner was reused as the starting point, but its **assembly** was
repaired, not the product:

- **R4-01:** the real `PersonalityEffect`/`TaskEffect` are registered through
  the product `set_default_effect` seam, the task canceller is registered
  before and after restart, `build_task_effect` gets the production
  `order_reader`, and the compiler/executor keep the same shape across restart.
  The old runner omitted all of this, so the panel cancel fell through to a
  generic order cancel while the directive stayed live.
- **R4-02:** the real planner gets the live `tools_provider` and addressee
  roster (same as `bot.py`); directive `loop`/`tool` steps run through the real
  `ToolRouter` + configured LLM. Event delivery is judged by the actual
  delivered text and durable event rows, not by exact static-text equality.
- **R4-03:** controls read `StopResult.stopped` (there is no `.ok`), and the
  emergency-stop path is checked for actual execution denial before/after
  restart plus ordinary `17+26`.

## Results (candidate-bound, raw JSON in `results/`)

| Scenario | Raw result | What it proves |
|---|---|---|
| S1 four separate riddles | **PASS 9/9** (`s1.json`) | Four distinct riddle messages 1003–1006, separate messages, no combined post/answers/duplicates, order delivered after the fourth. Retains the bounded S1 PASS. |
| S2 interval task + cancel | **PASS 27/27** (`s2.json`) | No message before the first deadline; first delivery; full restart; second at the original schedule without duplicating the first; foreign cancel denied with no state change; author cancel stops order **and** directive (`state=cancelled`); restart **before** the planned third deadline; three repeated ticks produce zero further deliveries; first two preserved. The r3 residual-third-reminder defect did **not** reproduce once the product's own cancel seam was wired. |
| S2 negative control | **PASS 6/6** (`s2neg.json`) | With the cancellation mechanism deliberately unavailable (default effect `None`), the panel does **not** claim “stopped/completed” and does not silently stop the live directive. This proves the new cancel PASS is not a vacuous oracle. |
| S3 event task | **FAIL** (`s3.json`, 35 checks) | Real Planner produced a **dynamic `loop`** plan (“use the new buyer message”), event intake scheduled the author's message, and the loop executed through the real router/LLM. But the delivered response was «Не вижу текста нового сообщения — доступны только ID события…». Product defect **R4-02-EVENT-TEXT-UNAVAILABLE**, see below. Duplicate same update: one event row, one occurrence, replay no effect. Foreign author: no task action. A full restart completed with the directive/virtual state preserved; the post-restart event was not scheduled (quota), so **event recovery remains unverified**. Emergency stop: `stopped=true`, revoked=1, cancelled=1; a new checkout was not enqueued/executed (order `authorized_unpaid`, no directive) and a visible failure was shown — this independently proves denial, not merely “no preview”. The post-stop *event* checks are confounded by the quota (the semantic judge could not run) and are **not** used as independent proof. |
| Pending input, task (real Dispatcher) | **BLOCKED** (`pending-task.json`) | The ordinary no-reply/no-mention Update **does** reach the real pre-L1 `try_pending_session` hook with `reply_to=null` (`p_answer_hook_reached PASS`); the panel does not hijack it; unrelated text and another user are not captured; exactly one draft remains. The model decision `relation=continue` could not run because the configured provider returned 403. |
| Pending input, personality (real Dispatcher) | **BLOCKED** (`pending-personality.json`) | Same: plain Update reaches the real pending hook (`pp_answer_hook_reached PASS`), but L1 did not run (403), so the Core preview/Writer payload could not be exercised. |
| Pending plumbing control | **7 passed / 20 deselected** (`logs/pytest-pending-plumbing.log`) | Existing product tests run the real Dispatcher/Update with a scripted L1 (semantic decision intentionally replaced). They prove the plain-message routing, one-draft continuation, unrelated/foreign isolation and the common consumer. This is plumbing evidence only, not semantic acceptance. |

The hot/cold relevance checks are a bounded independent heuristic, not a
semantic proof; the raw delivered texts are retained so an independent reader
can judge them. The product finding above rests on the actual text explicitly
saying that only event ids are available, not on the word list.

`results/s3-posthoc-oracle.json` re-evaluates the same raw S3 run with the
corrected `17+26` oracle (the delivered answer is «Сорок три», which the first
oracle wrongly required as the digit `43`). No new model call was made.

## Product defect found (do not fix here)

**R4-02-EVENT-TEXT-UNAVAILABLE (actual plan).** For the accepted natural
request the real Planner produced a `loop` step whose goal is to use the new
buyer message, declaring only `execute_web_search`. The event runtime does not
hand the loop the message text:

- `handlers/direct_chat.py` builds the event payload with `text`, but
  `managed_directives.notify_event` persists only `event_key/chat_id/user_id/
  message_id`;
- `DirectiveStepContext.event` documents “Never event text/media”, and
  `_loop_data_block` feeds only those ids to the `loop` step;
- the real LLM then answered «Не вижу текста нового сообщения — доступны
  только ID события. Пришлите текст…».

Consequence: the preview promises advice based on the new weather/place, but
the actual execution asks the buyer to repeat the text and cannot produce the
two required different relevant outputs; the rain+cold event cannot be
answered by the plan that was actually purchased. The response is at least
honest (no fabricated advice), but it is not the requested result. Whether a
different planner tool choice (e.g. a history-by-id tool) would make this work
is **not** established by this run; the defect is the actual end-to-end result,
not an executor artifact.

## External gaps (not product conclusions)

- The configured semantic provider used by the earlier real runs
  (`apinet.cloud`, `deepseek-v4-flash`) hit **403 insufficient_user_quota**
  after the S3 plan/event1/duplicate portion. Event 2's semantic judge was not
  scheduled (`event_counter` stayed 2; no event row for message 62). The raw
  S3 run is retained with that honest FAIL; it is not attributed to product
  code.
- The product's own production `.env` model key was read read-only in memory
  (no key printed/stored) but the provider returned **401 invalid_api_key**;
  it was not used to weaken or replace the finding.
- Pending-input **semantic** parity remains unverified for the same quota
  reason. The structural routing through the real Dispatcher is proven; the
  product tests (scripted L1) prove the plumbing; the real-model continuation
  and the personality Core in the final Writer payload/lifecycle are **not**
  verified in this run.

## Browser/rendered checks

The corrected paths are Telegram-native (Dispatcher → panel callbacks/text →
durable directive → Telegram send). No web-admin code or web surface is
changed by this executor; the R4 findings and the retained S1/S2 behaviors are
not visual web-admin changes. Therefore no Playwright/Browser Use claim is made
here and none is used as acceptance evidence. A rendered visual approval of
the shop panel/web UI remains a separate requirement if the owner wants it; it
is not substituted by this file.

## Retained old evidence (read-only, unchanged)

- `/workspace/adminbot/evidence/shop-task-combined-independent-review-r4/REVIEW.md`
  SHA256 `ff579613…723a` (the adjudication inputs).
- r3 raw results: `s1.json` `52c2770a…` and `s2.json` `ddf3dbf4…` (the exact
  hashes the R4 review names), `s3_first.json` `1d6d3044…`; runner
  `79457c66…`. These were read, not edited. Their failures and the r4 review
  remain preserved.

## Reproduction

```
python evidence/shop-acceptance-current/prepare_source.py \
  --dest <scratch>/src --repo <worktree> \
  --verify-out <scratch>/verify.json
SHOP_JOURNEY_REPO=<scratch>/src UNIFIED_COMPOSER_ENABLED=1 \
MCA_DISABLE_BACKGROUND=1 XDG_RUNTIME_DIR=/tmp/opencode/xdg \
python evidence/shop-acceptance-current/run_current.py \
  --scenario {s1|s2|s2neg|s3|pending-task|pending-personality} \
  --out <scratch>/out --work <scratch>/work
```

The S1/S2/S2neg runs ran with the same task-effect/cancel assembly recorded
here. Later runner edits only added pending-input hook instrumentation, LLM
error recording, an event-provenance type fix and the `17+26` wording oracle;
none of them executes on the S1/S2 paths. The raw JSON remains the record of
those runs.

The semantic runs used the harness's real configured provider
(`apinet.cloud/deepseek-v4-flash`, recorded in each JSON `model_config`); no
key is present in any artifact. `run_with_product_llm.py` is retained as the
read-only production-config probe; it records only host/model/key length and
was not used to obtain a pass.

## Disposition

- S1 bounded PASS retained and re-bound to the current candidate.
- S2 cancel defect: **not reproduced** with faithful assembly; executor defect
  confirmed fixed, product cancel path PASS.
- S3: product defect **R4-02-EVENT-TEXT-UNAVAILABLE** (FAIL) plus an external
  model-quota gap for event 2.
- Pending-input semantic parity: **blocked**; structural routing and plumbing
  proven, no product acceptance claimed.
- No workflow task state, production, real Telegram/Stars or old artifacts
  changed. Scratch probe is owned by this executor and retained for review
  (`discard-on-close`), not deleted here.
