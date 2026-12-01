# VMQ-ONTO-01 D1 closure (2026-12-03)

## What is delivered

D1 fixes loss of an already accepted `period_fill` row when the profile slice
contains only bot-origin material: the origin filter now runs before the
`period_fill` replacement decision, so a bot-origin-only profile leaves the
accepted period row intact while an admissible profile may still replace only
`period_fill` rows and never the base slice.

- Approved product candidate: `c92307c2e308ed610cbc2ccdc985a175d44e619c`
  (parent/base `1defb4e05fc3ed5cd1566b46af4eac0abd73a814`, 2.58.259).
- Product delta: `services/direct_chat_service.py` (+12/-2) and
  `tests/test_vmq_mem_slice_d.py` (+67); no schema, settings, flags, prompts,
  media, provider or retrieval-selector change.
- Stable patch-id: `e0fc0cac8a883385962caee4784c6414e7e31f4b`.
- Equivalent absorbed commit: `a6f32e22a69a2b532b47bc796c4147be160882b3`
  (explicit cherry-pick, same patch-id), an ancestor of the 2.58.291
  production identity `bfea4f1646adf9f678f3070f08d6b447dafb2aa6`.
- On `bfea4f164` the filter-before-replacement shape is present
  (`admissible = [row for row in profile_rows if not
  is_self_referential_origin(row.get("origin"))]`; replacement only when
  `allow_replace and bound and admissible`).

## Review and tests

- Scoped D1 independent verdict: **Approved** for `c92307c2e` against
  `1defb4e05` (`reviewer-verdict-2026-11-30.md`, SHA256
  `C5AB1E3906EAE76EB9BD5907839B014F3CD418B05787D9D27F9D25577FCAE6BB`).
  It is a D1 review, not epic closure and not deployment approval.
- Assembly independent review: **Approved** for the documentation-only
  assembly candidate `0259a58efde22e71a2806135e540d165e13533b6`
  (`independent-review.md`). Assembly commit `0259a58ef` adds only
  `assembly-evidence.md`; it is not an ancestor of `bfea4f164` (separate
  documentation line), and its product content is the already-absorbed D1
  delta in `a6f32e22a`.
- Focused and adjacent runs on the assembly baseline: 3 passed (focused D1),
  30 passed (old-row reservation/delivery), 13 passed (TIME-09 coverage),
  43 passed (full `test_vmq_mem_slice_d.py`). The full VMQ set reported
  340 passed / 1 pre-existing out-of-scope failure
  (`test_quota_is_bounded_by_slots_and_never_adds_current_year`).
- Independent verification and the original review artifacts are included in
  this bundle (`independent-verification-2026-11-30.md`,
  `reviewer-verdict-2026-11-30.md`).

## Release identity

- Production identity for this bookkeeping: `bfea4f164` / **2.58.291**
  (release/2.58.291 line). D1 is present there through `a6f32e22a`; no new
  product deployment was required or performed by this task.
- `delivery-proof.md` records the earlier read-only production observation
  (2.58.276, `30ec9a024`) that already contained the absorbed D1 commit and
  reported the service active with HTTP 200. That observation describes the
  check time only.

## Artifact identity

`SHA256SUMS.txt` covers every evidence file in this directory except itself
(real hashes, no placeholders). The assembly review was issued with the assembly-evidence
hash unresolved; this bundle resolves it to
`33FE18F685610CC5A51C53179DEF7C001942535F828CB189B6D1AE8B2CC2CF61`.
Consequently `independent-review.md` is no longer byte-identical to the
artifact approved under SHA256 `2439D28D...848D`; its final SHA256 is
`CC751759579E6AE26281C3CABCA25B2235FE9A105A36ABE047C564E328279513`
(`reviewer-artifact-sha256.txt` records both identities). The canonical
queue still references the pre-resolution hash; that is a bookkeeping
follow-up outside this task's write scope.

## Map effect

- `VMQ-MEM-07` stays **VERIFIED** (its owned-run acceptance was already
  recorded on `c0db22aa9`). This bundle adds the D1 code/review/deployment
  binding and corrects the map's global deployed identity to
  `bfea4f164` / 2.58.291.
- No other row status was changed. The D1 evidence does not prove closure of
  any other row.

## Remaining open in the epic

- 73 required rows total (72 `additional_requirements` + `VMQ-A-01` in
  `items`): 28 VERIFIED, 7 REVIEW, 7 READY_FOR_LIVE, 31 PENDING.
- Open REVIEW: V-01..V-04, VMQ-MEM-01, VMQ-TIME-04, VMQ-TIME-05.
- Open READY_FOR_LIVE: O-04, VMQ-TIME-01/02/03/07/09, VMQ-NEXT-01.
- Next product slice after bookkeeping: VMQ-Q0 (QM rows); Q1/O/U remain
  blocked by the owner IBM key/CRN.
- Non-blocking residuals stay as recorded in the map: vector-leg
  `compat_not_proven`, L1/Writer not observed live, MEM07 backlog findings.
- The map's `next_executable` block is still the 2026-11-11/12 VMQ-MEM-NEXT
  record and is stale relative to the queue; not rewritten here.
