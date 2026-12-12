# Test evidence

Environment: `/home/node/.venvs/adminbot`, candidate `84143df38`.

## Focused regression file

```
pytest -q tests/test_commercial_confirm_law13_01.py
10 passed
```

Covers:

- production incident class: natural indefinite ban → typed intent → preview →
  confirm → order (not «Условия изменились»);
- indefinite confirm uses the same offer/fingerprint as the preview;
- time passage (`active_restriction_seconds` 3600 → 60) leaves the fingerprint
  stable; crossing a free_upto price boundary changes it;
- `ban`/`temp_ban`/`permanent_ban` and `None`/`0`/absent term canonicalize to
  one fingerprint;
- a real price change changes the fingerprint; old button refused, refreshed
  card shows the new price, new button succeeds, no double charge;
- foreign confirm is `not_owner` with a distinct message, no order;
- confirm after 2 minutes within TTL succeeds;
- free by chat config and free by admin privilege confirm without an invoice;
- canonical card labels/buttons and single «Изменить».

## Relevant suites

```
pytest -q tests -k "shop or moderation or commercial"
1 failed, 1940 passed, 25311 deselected
```

The single failure is
`tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`.
It fails identically on the untouched deployed worktree `release-2-58-345`
(`d9cb8afbd`) because its fake bot lacks `get_chat_member`; it is a
pre-existing test-fixture issue, not caused by this candidate.

Additional focused run:

```
pytest -q tests/test_commercial_confirm_law13_01.py \
  tests/test_commercial_path_law13_e2e.py tests/test_shop_panel.py \
  tests/test_shop_editable_preview_2026_12_04.py \
  tests/test_shop_moderation_intake.py
166 passed
```
