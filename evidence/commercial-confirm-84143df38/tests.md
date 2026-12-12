# Test evidence — candidate 84143df38

Commands run with `/home/node/.venvs/adminbot/bin/python -m pytest`.

## Focused confirmation tests (new)

`tests/test_commercial_confirm_law13_01.py` — **10 passed**

Covers:
- owner incident class: indefinite ban preview → confirm uses the same
  indefinite offer/tier/fingerprint (no false `preview_changed`);
- panel card text/buttons and fingerprint carried by the confirm callback;
- time passage / decaying live restriction seconds does not change the
  material fingerprint;
- free-upto boundary crossing still changes it (real price change);
- `ban` / `temp_ban` / `permanent_ban` and `None` / `0` / absent duration
  canonicalize to one fingerprint;
- a real tariff price change changes the fingerprint and requires refresh;
- foreign confirm is a distinct ownership answer, not changed conditions;
- old button after a real price change: no order/charge, refreshed card shows
  the actual price, new fingerprint confirms successfully;
- confirm after two minutes of user reading still succeeds;
- free by chat configuration and free by verified admin privilege both
  confirm without invoice.

## Focused regression batch

`tests/test_commercial_confirm_law13_01.py tests/test_commercial_path_law13_e2e.py
tests/test_shop_panel.py tests/test_shop_editable_preview_2026_12_04.py
tests/test_shop_moderation_intake.py` — **166 passed**

## Broad commercial/moderation suite

`pytest -q tests -k "shop or moderation or commercial"` —
**1940 passed, 1 failed** (`tests/test_moderation_durable_slice_corrective.py::
test_executor_never_sends_a_telegram_term_above_the_window`).

That failure is pre-existing: the same test fails at the base deployed commit
`d9cb8afbd` in `release-2-58-345` worktree with the same
`target_unavailable` (the fake bot has no `get_chat_member`). It is unrelated
to this fix. Full log: `broad_suite.log`.

## Virtual stand

Deterministic populated-chat stand (existing harness from main; real product
code, frozen model transport): **3 passed**. See `virtual_stand.txt`.
Real product LLM stand (existing script, real configured model): **PASS, 45
checks**, run `vtsim-20261212T071814Z-virtual-semantic-stand-f81fbc`.
See `live-real-llm/`.

## Not performed

Native Telegram / live browser acceptance was not run in this Builder step
(owner reports the native tab is at QR/authorization stage; the assignment
keeps live Telegram separate). No moderation was performed on the real
main-chat member.
