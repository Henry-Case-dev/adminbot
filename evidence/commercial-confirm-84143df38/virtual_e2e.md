# Virtual E2E evidence

## Deterministic populated-chat stand (existing harness)

The existing `tests/test_virtual_semantic_stand.py` from main was run against
candidate `84143df38` on an isolated SQLite DB with the real product Dispatcher,
intake, pricing, checkout, vote lifecycle, moderation effect and ledger. Only
the model transport is frozen (the test explicitly proves the mechanics; it is
not the semantic proof).

Result: **3 passed** (`virtual_stand.txt`). It exercises the full
`user phrase -> intake -> preview -> confirm -> poll -> ballots -> effect ->
order` path for mute, media restriction and media allow.

Note for integration: the existing main-branch harness asserted the retired
card labels (`Подтвердить бесплатно` / `Подтвердить и оплатить`). The candidate
now uses the owner-mandated labels (`Запустить голосование` /
`Оплатить N ⭐`). The harness expectation was updated in the isolated run
directory; the same one-line update is required when this branch is merged
with main (the harness is not part of the deployed 2.58.345 base).

## Real product LLM semantic stand

The existing `scripts/run_virtual_semantic_stand.py` was run on the product
host against the candidate code, with the product hot config and real
`LLMClient`, an isolated SQLite workdir, virtual Telegram state and virtual
Stars. No production chat/DB was written.

Result: **PASS**, 45 checks, 3 semantic cases (mute 1 h, media restriction
7 d, media allow). Run id
`vtsim-20261212T071814Z-virtual-semantic-stand-f81fbc`. Evidence:
`live-real-llm/summary.json`, `semantic_report.json`, `transcript.md`,
`timeline.md`, `events.jsonl`, `run.json`.

The live script's default cases are mute/media. The original incident class
(indefinite permanent ban) is covered by the focused integration tests in
`tests/test_commercial_confirm_law13_01.py`, which use the real intake,
catalog, pricing and checkout code and the production-like tier grid from the
incident.

## Honest gaps

- The real-LLM stand does not include the indefinite-ban phrase; that exact
  class is proven at the intake/service level with the production tier grid.
- Native Telegram/live browser was not run here (owner reports QR auth stage;
  live Telegram is a separate step).
