# Virtual end-to-end evidence

## Deterministic populated stand (real product code)

`virtual_stand.txt`: existing main-branch virtual populated Telegram stand
(`tests/test_virtual_semantic_stand.py`), model transport frozen, all product
intake/pricing/checkout/vote/effect/SQLite code real.

```
3 passed
```

Cases: mute, media_restrict, media_allow. Each reaches a real durable order,
native poll, ballots, moderation effect and delivered order/ledger state.

## Live real product LLM

`live-real-llm/`: existing `scripts/run_virtual_semantic_stand.py` against the
candidate code on the production host, with the real product hot config /
`LLMClient`, isolated SQLite (`DB_PATH` overridden) and virtual Telegram.

```
run=vtsim-20261212T071814Z-virtual-semantic-stand-f81fbc
verdict=PASS checks=45 failed=[]
model=deepseek/deepseek-v4.1-flash-1017-uncensored
```

Cases: «замуть U11 на час» → mute/restricted; «запрети U12 отправлять медиа на
неделю» → media_restrict; «сними запрет медиа с U12» → media_allow. Each
showed the real LLM's typed decision, real confirm, native poll, 3 yes votes,
executed effect and actual virtual Telegram state.

The live harness needed one expectation update to the new canonical confirm
label (`Запустить голосование` for free, `Оплатить N ⭐` for paid). The
harness lives on parent main, not in this base branch; integration must apply
that one-line update.

## Not performed here

Real Telegram / native-browser acceptance: the authorized test Telegram login
is at the QR step, so this Builder run did not perform it. No production
moderation was repeated and no main-chat setting was changed. This is a
separate Reviewer/executor step.
