# VMQ-ONTO-01 D1 bounded assembly evidence (2026-11-30)

## Result

Assembly was a verified no-op for product files. The approved D1 delta was
already present on the current production baseline through commit
`a6f32e22a69a2b532b47bc796c4147be160882b3`, which is an ancestor of baseline
`04b8486f64b98bee5fd20dd767172add2ea4e96c`. No product file was rewritten and
no additional product change was introduced.

This is assembly evidence only. It is not a new product review, deployment
approval, or production verification.

## Identity and ancestry

- Assembly checkout: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-a43b0a38`
- Current baseline / assembly candidate: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
- Baseline parent: `2cc57bd1f7bf5ec7a758deb647496a6db14bf613`
- Approved review base: `1defb4e05fc3ed5cd1566b46af4eac0abd73a814`
- Approved candidate from immutable verdict: `c92307c2e308ed610cbc2ccdc985a175d44e619c`
- Existing equivalent D1 commit: `a6f32e22a69a2b532b47bc796c4147be160882b3`
- `1defb4e05` is an ancestor of `04b8486f64`.
- `a6f32e22a` is an ancestor of `04b8486f64`.
- The user-supplied candidate ending in `...e619a` does not resolve in Git;
  the immutable verdict identifies the valid candidate ending in `...e619c`.

## Exact delta and equivalence

The approved candidate delta from `1defb4e05` contains only:

- `services/direct_chat_service.py`: 12 insertions, 2 deletions.
- `tests/test_vmq_mem_slice_d.py`: 67 insertions.

The existing D1 commit `a6f32e22a` has the same two-file patch-id as the
approved `1defb4e05..c92307c2e` delta:

`e0fc0cac8a883385962caee4784c6414e7e31f4b`

The D1 test file is byte-identical between baseline and approved candidate:

- approved blob: `ad1b67e845bdf80bfe419867500ecfeb1119576f`
- baseline blob: `ad1b67e845bdf80bfe419867500ecfeb1119576f`

The service file differs between baseline and approved candidate because later
baseline work changed unrelated portions of the file. The D1 target hunk is
byte-equivalent in both files, and the approved D1 patch was already absorbed
by `a6f32e22a`.

## Tests on baseline

- `pytest tests/test_vmq_mem_slice_d.py -k "bot_origin_profile or admissible_profile or subject_material_replaces_generic" -q`: **3 passed, 40 deselected**.
- `pytest tests/test_vmq_mem07_oldrow_reservation.py tests/test_vmq_oldrow_person_delivery.py -q`: **30 passed**.
- `pytest tests/test_vmq_time09_turn_coverage.py -q`: **13 passed**.
- `pytest tests/test_vmq_mem_slice_d.py -q`: **43 passed**.

Warnings observed: the repository pytest configuration contains unsupported
`timeout` and `timeout_method` options in this environment; the TIME-09 run
also reported 8 leaked aiosqlite connections at teardown. No test failed.

## Scope and limitations

- No production, SSH, push, media, schema/DDL, settings/flags, provider,
  IBM/QPU, live-chat, or canonical queue/checkpoint operation was performed.
- The immutable reviewer verdict was read but not edited. Its SHA256 remains
  `C5AB1E3906EAE76EB9BD5907839B014F3CD418B05787D9D27F9D25577FCAE6BB`.
- This evidence proves current-baseline presence and focused test behavior;
  it does not claim deployment or a new approval.
