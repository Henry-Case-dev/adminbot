# Reused context vs exact-candidate evidence

- `evidence/shop-universal-accept-01/` (old candidate `0b3baf26`, 2.58.350)
  used only as context/pattern for independent deterministic harness; copied
  harness was re-run and re-bound on the exact combined candidate
  (`ddf0d602`/tree `9d50edf6`) with 150/150 checks. Its old real-model results
  and F1 finding are NOT claimed as current-candidate proof; F1 was fixed by
  `SHOP-UNIVERSAL-SELF-CODE-READ-01` and is covered here by deterministic
  own-code checks and 25 self-code tests on the combined candidate. Real-model
  self-code semantic proof remains a provider-blocked gap.
- Slice evidences `evidence/shop-universal-*`, `evidence/p0*`,
  `evidence/prompt-library-inheritance-checkup-*`,
  `evidence/shop-checkout-ux-lifecycle-01`, `evidence/lp-combined-*` are
  referenced as prior context only. Product files differ between those
  candidate commits and the combined candidate (verified by `git diff`), so no
  slice real-model/visual result is silently reused as exact-candidate proof.
- All acceptance proof in this package binds to product candidate
  `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab` / tree
  `9d50edf66abdd96ae37e10f91f348de6c2400a32`; combined visual acceptance is
  being produced separately by the sibling non-author visual executor.
