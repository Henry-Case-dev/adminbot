# Independent review evidence — 2.58.379 shop release

- `integration-review/REVIEW.md` — prior independent integration review PASS for
  candidate `4f4681e10866e96722d4fe2eedc99a6e8f23ce49` (tree
  `4f7a28088a17220b979563b9cfd1558936dfca09`), preserving R06 2.58.378
  contract and reviewed shop candidate; includes raw probes/logs.
- `integration-review2/REVIEW.md` — independent targeted recheck PASS for
  release-blocking notice logical-key fix on candidate
  `3be32bd009b2198f513083177e34eeba47c1b709` (tree
  `4b7277fb2095b476bbbff275e8bb0b667f35641f`), parent `4f4681e10`; confirms
  stable `_event_delivery_key`, no `id(obj)` keys, 16/16 key probes, 6/6 P08
  passes, R06 matrix 231/231 in two runs, full shop suite 2437 passed / 2
  documented historical failures, focused R06 26 passed.
- `shop-round4/REVIEW.md` — prior targeted shop round-4 PASS for candidate
  `fa98a45dd86a07bbce0d31e643aa4d51e4a6a998` (parent chain for the shop
  integration).
