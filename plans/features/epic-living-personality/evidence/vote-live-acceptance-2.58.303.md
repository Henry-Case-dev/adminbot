# Live acceptance 2.58.303 — native vote lane (moderation)

**Date:** 2026-12-03/04 (runner local 01:34–01:57, server UTC 13:34–13:57).
**Scope:** the LIVE lane only, canonical test chat «Тестовая» `-1005778012842`.
Large-participant/quorum execution and controlled-time cases belong to the
simulation lane and are not repeated here.
**Deployed candidate:** `/var/www/admin_bot` HEAD
`f25732a2fad8064b33f474da711a0c2e758154d7` == `.deploy/release.json`
`deployed_sha`, `version=2.58.303`, `release_branch=release/2.58.303`,
`admin_bot` active. Runner code: local `master` `c2a24fb4a` (real poll voting,
truthful cleanup).
**Account:** LightBaller `9191771888` (the only voting account used).
**Chat membership (read-only Bot API `getChatMemberCount`):** 5 members =
bot `8802473181` + owner `5885953495` (@Lightnight25) + 3 other humans. Eligible
voters as computed by the product: **4**; effective quorum: **3** (`adaptive`,
configured 3). The owner is **not** the test account; `participant_count=5 > 3`,
so the microgroup owner-confirmation path does **not** apply.

No product code, config, price or chat setting was changed. No Stars, no money,
no extra accounts, no synthetic votes.

## Step results

| # | Step | Result | What was observed |
|---|---|---|---|
| 1 | Natural moderation order | **PASS** | order message `201` (reply to target `196`) → preview `202`: «Предложение на голосование. Действие: удалить сообщение. Участник: @LightNight35. Стоимость: Бесплатно.» |
| 2 | Native non-anonymous poll | **PASS** | poll message `203`, poll id `5228937848962423993`, question «Удалить сообщение #196?», options «За»/«Против»; control `204` says «Голосование открытое (видно, кто как голосовал)», screenshot shows the voter avatar and «View Votes (1)» |
| 3 | Real vote through Telegram Web | **PASS** | `vote --message-id 203 --option 0` → `submitted=true, verified=true, evidence="voter_avatar", voted=true` |
| 4 | `poll_answer` received/processed | **PASS** | `shop_vote_ballots` row: user `9191771888`, `option_ids="[0]"`, `update_order=1796305569`; vote stayed `open`; quorum accounting 1/3 |
| 5 | Change vote (and retract if allowed) | **FAIL (harness)** | `vote --message-id 203 --option 1` → `ui_automation_error: poll option 1 could not be clicked`; the already-voted poll renders result bars and the runner has no retract/change op. Product state could not be re-verified live. |
| 6 | Close by poll settings and order transition | **FAIL (product)** | poll auto-closed at `closes_at`; `stop_poll` → `TelegramBadRequest`; vote became `rejected` with `poll_unavailable`, announcement `205` says «0 за, 0 против» although ballot `[0]` was recorded; order `d70a7ace…` became `cancelled` (`moderation_vote_not_passed`) |
| 7 | Allowed action actually executed | **N/A / limitation** | target message `196` was still present until cleanup; no destructive action ran. Only one of the three required votes existed, so a quorum could not exist. No microgroup/owner path in this 5-member chat. |
| 8 | Cleanup | **PASS** | own messages `192,193,194,196,197,199,200,201` all `deleted`; `messages --ids` returns `[]`; poll `203` and control `204` were deleted by the product on rejection; bot messages `195,198,202,205` remain (test account cannot delete bot messages) |

## Transcript and real ids

Natural order (successful wording, new for this run — a reply to the target):

```
201  LightBaller → reply to 196
     «Бот, удали, пожалуйста, вот это сообщение с меткой РЯБИНА-61 — оно
      тестовое и больше не нужно.»
202  Базовичок (preview)
     «Предложение на голосование. Действие: удалить сообщение.
      Участник: @LightNight35. Стоимость: Бесплатно. …
      Решение: голосование, кворум 3 из 4 участников с правом голоса,
      строгое большинство «За»; длительность 10 мин.»
```

After clicking «Получить бесплатно»:

```
203  Bot poll      «Удалить сообщение #196?»  За / Против  (open, ends in 10:30)
204  Bot control   «Предложение: Удалить сообщение #196? … Голосование открытое
     (видно, кто как голосовал), один голос на участника, голос можно изменить.
     Кворум: 3 из 4 … Длительность 10 мин.»
```

Vote operation (raw):

```json
{"options":[0],"submitted":true,"verified":true,"evidence":"voter_avatar",
 "message_id":203,"voted":true}
```

Change-vote operation (raw):

```json
{"code":"ui_automation_error",
 "message":"poll option 1 could not be clicked",
 "details":{"reason":"ui_automation_error"}}
```

## Durable rows (read-only SQLite `mode=ro`)

`shop_votes`:

```
vote_id=a2f2f698a45a4404975dd2ab4e5fcf3d kind=moderation
order_id=d70a7ace264b421cbd96d6fc01b513ea state=rejected
poll_id=5228937848962423993 message_id=203 control_message_id=204
closes_at=1796306125
intent_json={"capability":"delete_message","configured_quorum":3,
 "decision_mode":"poll","effective_quorum":3,"eligible_voters":4,
 "initiator_is_owner":false,"message_id":196,"owner_user_id":5885953495,
 "quorum_source":"adaptive","target_username":"LightNight35", ...}
result_json={"reason":"poll_unavailable","stopped":false}
failure_reason=poll_unavailable
```

`shop_vote_ballots`:

```
vote_id=a2f2f698a45a4404975dd2ab4e5fcf3d user_id=9191771888
option_ids=[0] update_order=1796305569 updated_at=1796305569
```

`shop_vote_events`:

```
3 published   poll=5228937848962423993 message=203
4 finalizing
5 rejected    poll_unavailable
```

`shop_orders`:

```
order_id=d70a7ace264b421cbd96d6fc01b513ea product_key=moderation
status=cancelled financial_state=zero_price version=7
execution_ref=pending:a2f2f698a45a4404975dd2ab4e5fcf3d
failure_reason=moderation_vote_not_passed
```

Server log at the expiry (exact line):

```
2026-12-03 13:55:27,391 - services.shop_vote_lifecycle - WARNING -
[shop-vote] stop_poll failed | vote=a2f2f698a45a4404975dd2ab4e5fcf3d |
error=TelegramBadRequest
```

Announcement after rejection:

```
205  «Голосование не прошло: 0 за, 0 против. Действие не выполнено.
      Оплата не списывалась.»
```

Screenshot (local runner artifact, not committed):
`C:\Users\main\AppData\Local\AdminbotE2E\tmp\screenshots\20261203T134635Z-vote-live-203.png`
shows the native poll with 100% «За», one voter avatar, «View Votes (1)»,
«ends in 8:50», and the control text «Голосование открытое …».

## Findings

### DEF-1 (product, blocking for voting closure) — self-closing poll is rejected as `poll_unavailable` and reports false 0/0

The poll was created with a 10-minute `open_period` (`closes_at=…125`). At the
due moment the lifecycle called `stop_poll`; Telegram returned
`TelegramBadRequest` (`poll has already been closed` path). The fallback checks
the durable `closed` snapshot, but no `closed`/native snapshot was stored, so
the vote was rejected with `poll_unavailable`; `result_json` has no tally.
The user-facing announcement then says «0 за, 0 против» although a real ballot
`option_ids=[0]` had been processed 9 minutes earlier and the UI showed 1 vote.
The order was cancelled with `moderation_vote_not_passed`.

Impact: a real successful/expired vote is not tallied when the poll closes by
its own timer. In particular, a poll that reaches the required quorum before
expiry can still be rejected as `poll_unavailable` (quorum is only evaluated at
finalization), and the audit/announcement can contradict the recorded ballots.
This is exactly the path the live lane had to prove; it fails on the deployed
2.58.303.

### E2E-1 (harness, non-product) — the runner cannot change an existing vote

After a successful vote, the poll renders results (`clickableArea` absent /
not clickable). `vote --option 1` fails deterministically with
`poll option 1 could not be clicked`. There is no retract op. The poll text
advertises «голос можно изменить»; the live product state after a change is
therefore unverified. This is test-tooling scope, not a product code change.

### OBS-1 (product, non-blocking observation) — natural wording is brittle and one reply claims a false tool failure

A first natural reply `193` («убери, пожалуйста…») produced no bot answer; a
second `194` («удали моё сообщение с текстом…») produced a generic reply
`195`: «инструмент удаления у меня сейчас не отвечает … Сам удали в два тапа».
The shop moderation lane existed and worked when the request was a reply to the
target (`201`). This is a direct-path/natural-detection quality observation,
not the vote mechanism; recorded for the epic, not used as the live-lane
verdict by itself.

## Gaps / honest limits

- **Quorum/execution cannot be live-proven in this chat.** The chat has 4
  eligible human voters and the product requires 3 yes; only the runner account
  may vote. No extra accounts and no synthetic votes were used. The executed
  moderation path and large-participant cases remain simulation-lane evidence.
- **Microgroup/owner path not applicable.** 5 participants (> 3), owner
  `5885953495` ≠ test account; no owner confirmation was produced or claimed.
- **Vote retraction not exercised.** The runner has no retract op and the
  rendered poll offered only the «change» wording; no retract control was
  observed. A changed ballot could not be produced live (E2E-1).
- **This is not deployment verification.** The lane proves the deployed
  candidate's runtime behavior above; it does not re-verify the release
  artifact beyond the HEAD/release.json/active-unit identity.
- Bot messages `195,198,202,205` remain in the chat; the test account cannot
  delete them. No test order/directive is left non-terminal: the only order is
  `cancelled`; the vote is `rejected`. No Stars were charged.

## Environment cleanup

- Runner stopped (`pid 24600`); endpoint file
  `%LOCALAPPDATA%\AdminbotE2E\state\endpoint.json` removed.
- Chrome left running and authenticated; the durable profile was not touched,
  cleared or recreated.
- Own chat messages deleted and verified absent. Local DB access was read-only
  (`mode=ro`); no writes to product data.
