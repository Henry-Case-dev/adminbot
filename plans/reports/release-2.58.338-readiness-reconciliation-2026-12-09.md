# Release 2.58.338 — readiness reconciliation (2026-12-09)

Bounded read-only reconciliation for the deployed `2.58.338` corrective. No code, production, Telegram, settings, DB or workflow-task writes; no live checks were re-run; no new fixtures.

## 1. Verdict

**RELEASE-DELIVERABLE** for the already-deployed `2.58.338` engineering artifact. **No confirmed real functional blocker was found.**

This is **not** a full EPIC-LIVING-PERSONALITY DONE claim. The live-only matrix still has environment-limited gaps (section 4), and the workflow statuses are stale (section 9).

## 2. Exact release identity (no redeploy)

| Fact | Value | Source |
| --- | --- | --- |
| Deployed ref | `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2` | `plans/reports/release-2.58.338-delivery-2026-12-09.md` |
| Tree | `6e5c29a47c9ade8cf21c124f2cce65364ac736e6` | local `git rev-parse 9a166dad^{tree}` |
| Version | `2.58.338` | `/healthz` and `config/settings.py` on the ref |
| Origin branch | `refs/heads/release/2.58.338-corrective = 9a166dad…` | `git ls-remote origin` |
| Health (cheap read-only check) | HTTP 200 `{"status":"ok","version":"2.58.338"}` | `https://admin-bot.duckdns.org/healthz` |
| Schema | `PRAGMA user_version=63`, `schema_migrations=(52,63)`, 168 tables, live `quick_check=ok` | deploy report §4/§7 |

The delivery report lives on the separate evidence branch (`baf8acb3c`), not on the deployed code ref; that is intentional and does not change the deployed SHA/tree.

## 3. Real functional blockers

**Confirmed real blockers: none.**

Reasons the previously suspicious items are not blockers:

- **Result-duration mismatch (2.58.337 live FAIL):** fixed by `c19e8106` and live-rechecked on 2.58.338 — natural request 1113 “на 2 часа” → confirmed frozen term 1 ч in poll 1115 → result 1119 says 1 ч, not the raw 2 ч (`acceptance-2.58.338-corrective-live` sc.1; DB `intent.duration_seconds=3600`, `proposal_text` retained as historical only).
- **BOT-CURRENT-STATE live FAIL on 2.58.337:** root cause was a missing `current_state` derivation branch in `direct_execution.derive_simple_steps`, not a model hallucination. `3f73ffcd` adds the branch; 2.58.338 live turn 1120/1121 shows `get_current_state` dispatched and succeeded (`diagnostic_output_validated stage=get_current_state outcome=success`), and the facts match the DB.
- **CS-01/CS-02/CS-03 findings from the earlier state review:** already fixed in `d34ffa56`/`9a166dad` and covered by `tests/test_current_state_awareness_01.py`: participant personality is private to the trusted viewer; the compact state block is passed into the L1 input and Writer; an unavailable obligations store is not reported as empty. The targeted suite passes.
- **2.58.336/337 deployed code:** both are ancestors of `9a166dad` (`git merge-base --is-ancestor` true). Their defects are resolved in 338: 337 result duration by `c19e8106`, 337 shop manual-tier/timeout by `0f359b688`/`defe2fae0` and live PASS in `acceptance-2.58.337-shop`, 336 native pin live PASS.
- **8 known baseline test failures** (`test_direct_l1_l1d_contract` 2, `test_decision_making_round1026` 2, `test_image_context_memory_round1026` 2, `test_mca17c_invariants_round1047` 2): independently reproduced on both `9a166dad` and base `d34ffa56`; only the runtime version text differs (2.58.338 vs 2.58.337). They are stale canon/meta pins, not regressions.

Non-blocking residuals / one unconfirmed candidate (not counted as a release blocker):

- **Historical numeric aside (current-state answer):** the 2.58.338 live report caught “06:55 … на два часа” in a historical aside while the confirmed last vote was 1 ч. The current-status claim (“no mute/ban, can write”) matched `getChatMember` before/after; the existing `numeric_claim_guard` flagged the historical mismatch. Single model variation, not reproduced as a current-state data error; no code reopening justified by this evidence alone.
- **Admin-run media-restriction directive:** the 2.58.338 live apply-path investigation observed one misroute to “сообщения какого типа удалять” after “фото”/“все медиа”. It was not applied and was not reproduced; it is outside the 338 delta. Record it as a targeted follow-up risk, not a confirmed 2.58.338 blocker.
- **Moderation poll/preview copy** (“строгое большинство” / open-vote wording): deferred UX-copy residual, not a voting-rule defect (the rule is no quorum; the approval comparison is strictly greater). Non-blocking.

## 4. Classification of acceptance groups

Legend: **LIVE-PASS** = real Telegram evidence; **STAND-PASS** = isolated/recorded test on the actual 9a166dad code; **ENV-LIMITED** = exact owner-side prerequisite missing; **REAL-BLOCKER** = none.

### LIVE-01..18

| ID | Class | Evidence / missing prerequisite |
| --- | --- | --- |
| LIVE-01 | LIVE-PASS | Natural personality request 337 shop sc.4 produced no moderation order; 338 sc.3 read-only current-state question created no order/vote/effect. |
| LIVE-02 | LIVE-PASS | 338 sc.1 natural mute: action/target/tariff/price correct; 337 sc.1 manual 6h preview kept target/action/term. |
| LIVE-03 | LIVE-PASS | 337 sc.1/sc.2: “Тарифа на 2 ч нет”, real 1h/6h/1d/7d choices, manual 6h before 30s, measured 29.49s timeout, cancel before deadline did not resurrect. |
| LIVE-04 | STAND-PASS | Dynamic catalog/tier selection tests; 336 admin save/reopen/inherit/scope live PASS. A live “change tier → next natural request” step was not rerun. |
| LIVE-05 | ENV-LIMITED | Positive applied vote never obtained: chat has 4 members (>3 microgroup), actor is global admin not literal owner, no second voter; stand covers positive execution. |
| LIVE-06 | LIVE-PASS | 336/337/338 no_votes votes: 0/0, rejected, no effect, no payment; one result. |
| LIVE-07 | STAND-PASS | Vote change/retract/duplicate tests; live needs a second authorized voter. |
| LIVE-08 | STAND-PASS | Indefinite/long-term policy and timer tests; 336 opened a 6h vote with native pin. Live indefinite/long close not run. |
| LIVE-09 | ENV-LIMITED | Needs an actual applied finite mute before a repeat/extension; no safe apply path in the 4-member chat. |
| LIVE-10 | ENV-LIMITED | Inverse unmute/unban needs an active effect; early-removal/cleanup cannot be guaranteed safely. |
| LIVE-11 | ENV-LIMITED | Kick/temporary/permanent membership change needs a second non-evidence identity; target 9051401257 holds live evidence. |
| LIVE-12 | ENV-LIMITED | Long delete needs disposable target messages and a controlled active rule; stand covers the rule/filter. |
| LIVE-13 | ENV-LIMITED | Needs an active periodic/standing obligation to stop; no safe production fixture. Stand covers stop/cancel. |
| LIVE-14 | LIVE-PASS | 336 parallel votes A/B both pinned while active; A closed, B remained open/pinned; both ended truthfully no_votes. |
| LIVE-15 | ENV-LIMITED | Ordinary-member paid checkout requires an authorized member session and Stars test authorization; stand covers price/authorization boundaries. |
| LIVE-16 | ENV-LIMITED | Literal owner `5885953495` live session not available; LightBaller `9191771888` is global admin, not owner. 151 isolated owner-free checks recorded PASS. |
| LIVE-17 | ENV-LIMITED | Product/preview/admin UI live PASS on 336/337; private-DM “Мои покупки” order card not reachable via the canonical gateway allowlist. |
| LIVE-18 | ENV-LIMITED | Representative independent external effects (applied mute/ban/kick/delete/periodic) cannot be exercised without one of the prerequisites above; stand matrix covers them. |

### V01..V18

All **STAND-PASS** on `9a166dad` except as noted. Evidence: `tests/test_vote_simulation_acceptance.py`, `tests/test_shop_vote_lifecycle.py`, `tests/test_shop_vote_lifecycle_adaptive.py`, `tests/test_shop_vote_policy.py`, `tests/test_shop_vote_result_delivery.py`.

| IDs | Class / note |
| --- | --- |
| V01 | STAND-PASS — approved positive smoke; real execution. |
| V02 | STAND-PASS — majority against → rejected/refund. |
| V03 | STAND-PASS — exact threshold integer rule (strictly greater); raised two-thirds rejects 60%. |
| V04 | STAND-PASS — one vote short → quorum/threshold rejection. |
| V05 | STAND-PASS — high yes share but insufficient eligible turnout/quorum. |
| V06 | STAND-PASS — tie rejected, no execution. |
| V07 | LIVE-PASS + STAND-PASS — 0/0 live in 336/337/338; no effect/payment. |
| V08 | N/A by contract — no abstention option is defined; not a missing implementation. |
| V09 | STAND-PASS — vote change before end follows last update. |
| V10 | STAND-PASS — vote retraction. |
| V11 | STAND-PASS — initial approval changed before end. |
| V12 | LIVE-PASS + STAND-PASS — 336 cancelled vote 1022; 338 preview cancellation; no effect. |
| V13 | STAND-PASS — manual/self close, poll unavailable, closed snapshot. |
| V14 | STAND-PASS — target leaves/rights change during vote fails closed/refunds. |
| V15 | STAND-PASS — native total mismatch → failed with attention, no blind apply. |
| V16 | STAND-PASS — Writer/result delivery failure → factual fallback/retry, no lost tally. |
| V17 | STAND-PASS — restart mid-vote/finalize resumes without second poll/effect. |
| V18 | STAND-PASS — microgroup policy tests; live ≤3 chat unavailable. |

### M01..M30

All **STAND-PASS** on `9a166dad`; no real blocker. Primary evidence: `tests/test_moderation_production_fix.py` (extension/accumulation/concurrency/unmute/manual lift/ban-over-mute/periodic/delete/stop/cancel), `tests/test_shop_vote_periodic_obligation.py`, `tests/test_shop_vote_effects.py`, `tests/test_shop_vote_lifecycle.py`, `tests/test_moderation_durable_slice_corrective.py`, `tests/test_managed_directives_full_sequence_2026_12_04.py`.

| IDs | Class / note |
| --- | --- |
| M01 | STAND-PASS — mute with no active restriction. |
| M02 | STAND-PASS — extension adds to actual remaining. |
| M03 | STAND-PASS — repeated delivery/executor does not double-add. |
| M04 | STAND-PASS — concurrent extensions serialized per resource. |
| M05 | STAND-PASS — old expiry does not remove a later extension. |
| M06 | STAND-PASS — finite/indefinite transition without fake arithmetic. |
| M07 | STAND-PASS — repeated indefinite not sold as a new meaningful repeat. |
| M08 | STAND-PASS — unmute through the commercial path. |
| M09 | STAND-PASS — unmute of a non-muted member refused before native call. |
| M10 | STAND-PASS — temporary ban. |
| M11 | STAND-PASS (code/authority/intent) — permanent ban path exists (`allows_indefinite=True`, authority-bound one native call); no dedicated native indefinite-ban apply probe was recorded. |
| M12 | STAND-PASS — approved temporary-ban extension. |
| M13 | STAND-PASS — repeated indefinite ban. |
| M14 | STAND-PASS — unban a banned member. |
| M15 | STAND-PASS — unban a non-banned member does not kick. |
| M16 | STAND-PASS — ban over active mute. |
| M17 | STAND-PASS — unban preserves an independent restriction. |
| M18 | STAND-PASS — manual admin lift invalidates a stale shop chain. |
| M19 | STAND-PASS — reverse order overrides the previous effect. |
| M20 | STAND-PASS (structural) — a failed/rejected override does not execute and does not mutate the prior effect; no distinct M20-specific probe was recorded. |
| M21 | STAND-PASS — competing votes/targets isolated; no cross-result reuse. |
| M22 | STAND-PASS — target state changes between payment/vote/execution fail closed/refund. |
| M23 | STAND-PASS — logical chain above native Telegram window; executor stays within the real window. |
| M24 | STAND-PASS — expiry during downtime is observed and not re-applied. |
| M25 | STAND-PASS — long delete uses media filter/scope. |
| M26 | STAND-PASS — cancel/natural end stops future deletes. |
| M27 | STAND-PASS — conditional/standing obligation. |
| M28 | STAND-PASS — periodic obligation runner. |
| M29 | STAND-PASS — composite directive sequence. |
| M30 | STAND-PASS — buyer cannot cancel a collectively approved moderation. |

### MOD groups

| ID | Class | Evidence / note |
| --- | --- | --- |
| MOD-DYNAMIC-CATALOG | STAND-PASS | Dynamic tier/price/order tests; 336 admin save/reopen live. Live tier-change→next-request not rerun. |
| MOD-SEMANTIC-NO-LEXICAL | STAND-PASS + LIVE-PASS | `test_lexical_intent_removal_2026_12_04.py`, moderation intent tests; natural 337/338 requests routed semantically. |
| MOD-TARGET-IDENTITY | LIVE-PASS | 338 sc.1 DB/visible: buyer/initiator 9191771888, target 9051401257; `test_shop_vote_identity_integration.py` passes. |
| MOD-RECOVERY | STAND-PASS + LIVE-PASS | Durable recovery/cancel tests; 336 cancel/history live preservation 1081/1083/1084; 338 no resurrection. |
| MOD-ABUSE-SPLIT | STAND-PASS | `test_accumulated_impact_raises_the_consequence_class`, `test_vote_plan_input_carries_projected_total_and_current_state`, periodic final-term tests. New votes are quorum-free, so the legacy class-based split path is not the active bypass mechanism. |

## 5. Release-line / component tasks

| Task | Reconciled state |
| --- | --- |
| RELEASE-2.58.336-COMBINED-01 | Delivered `1f77eac`; native pin live PASS; shop manual-tier defect was real but fixed by 337. Superseded by 338. Its own full live matrix remains env-limited. |
| RELEASE-2.58.337-COMBINED-01 | Delivered `d34ffa56`; shop live PASS; result-duration live FAIL fixed by 338 `c19e8106`; current-state live FAIL fixed by 338 `3f73ffcd`. Superseded by 338. |
| RELEASE-2.58.338-CORRECTIVE-01 | Deployed `9a166dad`; engineering ready. Targeted live result/roles/no-effect and current-state dispatch PASS; full acceptance still env-limited. Status in DB is still `REVIEW` — Orchestrator should reconcile, not this report. |
| MODERATION-INTERACTION-CORE-01 | `APPROVED_FOR_INTEGRATION`; result-duration fix live PASS; recorded 25 result / 86 focused / 581 broad / 24 interface pass; independent targeted run 111 passed. |
| MODERATION-INTERACTION-ACCEPT-01 | Targeted live PASS for result/roles/no-effect and current-state; positive applied/owner-direct/periodic/active-remaining still env-limited. |
| SHOP-INTERFACE-LIFECYCLE-01 | Approved; 337 live PASS for nearest-tier/manual 6h/29.49s/cancel; private-DM order card, paid Stars, forum topic, TTL deletion still env-limited. |
| SHOP-OWNER-FREE-PRIVILEGE-01 | 151 isolated checks PASS; literal-owner/member live still env-limited; no fake charge/ledger. |
| LP-VOTING-ENGINE-01 | Approved; V matrix stand PASS; live no_votes/cancel/pin evidence. |
| LP-VOTING-NOTIFY-01 | Native-pin implementation delivered; live native pin/unpin PASS. Its `source_note` still describes the cancelled Rich/expandable-blockquote approach — metadata stale, not a product defect. |
| LP-VOTING-ACCEPT-01 | `PASS_NATIVE_PIN`; device push and ≤3 microgroup remain env-limited. |
| VOTING-PIN-LIFECYCLE-01 | Functionally proven: DB `poll_unpinned` 1014/1022, parallel pins 1029/1040 preserved. Queue status `READY` is stale. |
| BOT-CURRENT-STATE-AWARENESS-01 | Live empty-state dispatch/facts PASS; active-remaining and private-DM overlay env-limited; CS-01/02/03 fixed and tested. |

## 6. Independent isolated evidence run on 9a166dad

Temporary detached worktree at `9a166dad`; removed after the run. No source changes.

| Command (abridged) | Result |
| --- | --- |
| `pytest tests/test_shop_vote_result_delivery.py tests/test_current_state_awareness_01.py tests/test_shop_admin_free_status_rev50.py tests/test_shop_panel.py -q` | **111 passed** |
| `pytest tests/test_vote_simulation_acceptance.py tests/test_shop_vote_lifecycle.py tests/test_shop_vote_effects.py tests/test_shop_vote_periodic_obligation.py tests/test_moderation_production_fix.py -q` | **114 passed** |
| `pytest tests/test_shop_vote_lifecycle_adaptive.py tests/test_shop_vote_policy.py tests/test_shop_moderation_intent.py tests/test_shop_vote_identity_integration.py tests/test_shop_chat_config_no_unscoped_catalog.py tests/test_lexical_intent_removal_2026_12_04.py tests/test_moderation_interaction_live_220.py tests/test_moderation_durable_slice_corrective.py tests/test_moderation_cancel_history_01.py -q` | **146 passed** |
| `pytest tests/test_mtproto_identity_01.py tests/test_shop_vote_native_notification.py tests/test_shop_vote_pin_gate.py tests/test_shop_cancel_intent.py tests/test_shop_votes_handlers.py -q` | **143 passed** |
| `pytest tests/test_managed_directives_full_sequence_2026_12_04.py tests/test_managed_directives.py -q` | **59 passed** |
| Known baseline node IDs (8) on `9a166dad` | **8 failed**, same node IDs as base |
| Same 8 node IDs on `d34ffa56` | **8 failed**, only version text 2.58.337 vs 2.58.338 |

Total independent targeted: **573 passed**. The 2.58.334 identity `is_bot` defect is covered by `tests/test_mtproto_identity_01.py` (real aiogram `User`/observer/DatabaseService) and was fixed by `3505eccc`; it is not an open 2.58.338 blocker.

## 7. What remains before FULL live acceptance (not engineering delivery)

Each item needs the exact prerequisite below; none is a proven code blocker:

1. **Positive applied moderation effect / extension / inverse / early removal / periodic stop / representative external effect (LIVE-05/08/09/10/11/12/13/18; M live):** literal owner actor `ADMIN_USER_ID=5885953495`, **or** an isolated test chat with ≤3 participants (microgroup owner-confirmation), **or** a target-capable admin execute route. Current “Тестовая” has 4 members and the actor is global admin, not owner; no fake quorum/owner impersonation allowed.
2. **Active restriction + exact remaining time (current-state §9):** an actually applied mute/ban with a known end that can be safely removed; none exists, and applying one needs item 1 without risking an unremovable restriction.
3. **Private “Мои покупки” order card (LIVE-17):** explicitly authorized private-DM target/chat supported by the existing gateway allowlist. Current allowlist is canonical “Тестовая” only; no fabricated `initData`/owner impersonation.
4. **Ordinary-member paid price/checkout (LIVE-15):** an authorized ordinary-member session and an approved Stars test path; current actor is global admin and the catalog is free/admin-bypass.
5. **Literal-owner free privilege (LIVE-16):** the literal owner session; global-admin bypass is not the same identity and must not be presented as owner-free proof.
6. **Receiver device/system push:** observation on a real receiving device; API `pinChatMessage(disable_notification=False)` success is not device-push proof.
7. **≤3-participant microgroup / forum-topic live:** isolated small chat or a real forum topic supported by the gateway; not created.
8. **History-preserving idle TTL deletion:** a disposable chat/window where deletion can be observed without deleting product history.

These are **owner-side prerequisites or environment limitations**, not reasons to reopen working 2.58.338 components. The owner source (`2026-12-07-moderation-complete.md` §21) authorizes the programmatic stand when identities/permissions are objectively insufficient; that is why the stand results above are classified as STAND-PASS, not as live PASS.

## 8. Intermediate releases 336/337

Yes, **336 and 337 are fully superseded by 338 at the code/defect level**:

- `1f77eac` (336) and `d34ffa56` (337) are both ancestors of `9a166dad`.
- 337’s result-duration defect is fixed by `c19e8106` and live PASS on 338.
- 337’s shop manual-tier/timeout defect is fixed in 337 itself (`0f359b688`/`defe2fae0`) and live PASS.
- 336’s native pin is live PASS and its identity `is_bot` fix (`3505eccc`) remains in 338.

They can be reconciled as **delivered/superseded** rather than left `READY_TO_SHIP`. That reconciliation does **not** mean their full acceptance matrices are DONE; the env-limited live items in section 7 remain open for the epic.

## 9. Discrepancies found (queue/metadata, not product blockers)

- `RELEASE-2.58.336-COMBINED-01` and `RELEASE-2.58.337-COMBINED-01` are still `READY_TO_SHIP` although deployed and superseded.
- `RELEASE-2.58.338-CORRECTIVE-01` is still `REVIEW` although deployed and targeted-live PASS.
- `VOTING-PIN-LIFECYCLE-01` is still `READY` although its unpin/parallel-pin behavior is proven live and in DB.
- `BOT-CURRENT-STATE-AWARENESS-01` still carries the old CS-01/02/03 findings in its payload although the code fixes are in `d34ffa56` and tests pass.
- `LP-VOTING-NOTIFY-01` still has a stale `source_note`/acceptance wording for Rich/expandable-blockquote; the later `2026-12-09-voting-notification-simplification.md` cancels that approach and mandates native pin only. No code change is needed.
- `LP-VOTING-ACCEPT-01` acceptance prose still mentions Rich/mentions; the actual implemented contract is native pin only.

These are for the Orchestrator to reconcile; this report intentionally does not write to `workflow_tasks`.

## 10. Russian outcome

Релиз **2.58.338** (`9a166dad`, tree `6e5c29a4`, health 200, schema 63) технически доставлен и не имеет подтверждённого реального функционального блокера. Три целевых исправления подтверждены: результат модерации больше не берёт срок из исходной просьбы (live 1119: 1 ч вместо 2 ч), статус бесплатного заказа отделён от цены, а `get_current_state` реально исполняется через существующий router (live 1120/1121, `mca_events` success). Изолированный прогон на точном коммите: **573 теста PASS**; 8 известных падений идентичны базовому `d34ffa56` и являются устаревшими meta-pin, не регрессией. Реальных блокеров релиза нет.

Полная живая приёмка эпика ещё не закрыта: не хватает буквального владельца или чата ≤3 участников/второго голосующего для положительного применённого эффекта, продления, снятия и активного остатка; приватного DM для карточки «Мои покупки»; обычного участника и разрешённого Stars-контура для платного сценария; наблюдения push на устройстве; forum/topic и одноразового чата для TTL. Это ограничения среды/полномочий, а не доказанные дефекты кода. 336 и 337 полностью перекрыты 338 по коду и дефектам и могут быть свернуты как delivered/superseded, но их полные матрицы приёмки не становятся DONE. Статусы `REVIEW`/`READY_TO_SHIP`/`READY` в очереди устарели — их должен согласовать Orchestrator.




