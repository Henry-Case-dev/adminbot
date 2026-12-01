# VMQ-ONTO-01 D1 assembly evidence (2026-11-30)

## Scope

Восстановлено существующее назначение D1 без создания нового candidate и без
изменения scope. Product scope: `services/direct_chat_service.py` и
`tests/test_vmq_mem_slice_d.py`. Review и delivery этим артефактом не
объявляются.

## Exact identity and ancestry

| Item | SHA / value |
|---|---|
| Approved base | `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` |
| Approved candidate | `c92307c2e308ed610cbc2ccdc985a175d44e619c` |
| Candidate parent | `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` |
| Candidate tree | `628594770a0b969284770ea093570ebbb7ac8b3d` |
| Current checkout baseline | `04b8486f64b98bee5fd20dd767172add2ea4e96c` |
| Current tree | `0ec2011b45385e0c2896f3d0cd8e981fd0f4b289` |
| Applied equivalent | `a6f32e22a69a2b532b47bc796c4147be160882b3` |
| Applied equivalent parent | `d9ffea8f4617df1972d571d5c109bc0787627820` |
| Approved base is current ancestor | yes |
| Candidate is current ancestor | no |
| Applied equivalent is current ancestor | yes |

`a6f32e22a69a2b532b47bc796c4147be160882b3` is an explicit cherry-pick of
`c92307c2e308ed610cbc2ccdc985a175d44e619c`. Its product patch has the same
stable patch-id as the approved candidate patch. The D1 change was therefore
already present on the current line; no product edit was repeated.

## Exact D1 delta

The approved candidate delta from its parent is exactly:

```text
 services/direct_chat_service.py | 14 +++++++--
 tests/test_vmq_mem_slice_d.py   | 67 +++++++++++++++++++++++++++++++++++++++++
 2 files changed, 79 insertions(+), 2 deletions(-)
```

The D1 behavior is origin filtering before `period_fill` replacement. A
bot-origin-only profile leaves an already accepted period row intact; an
admissible profile may still replace only `period_fill` rows and does not
replace the base slice.

## Current-line compatibility

The current checkout contains later changes in
`services/direct_chat_service.py` after the D1 cherry-pick. The D1 test file
is unchanged from the cherry-pick and remains byte-identical to the candidate
test blob. No `services/mca_retrieval_context.py` change is part of D1.

The current worktree had two pre-existing untracked files in the older
`d1-period-fill-2026-11-28` evidence directory. They were not modified. The
new assembly directory is the only directory written by this operation.

## Test evidence

Focused current-line run:

```text
py -3.12 -m pytest tests/test_vmq_mem_slice_d.py -k "bot_origin_profile or admissible_profile or subject_material_replaces_generic" -q
3 passed, 40 deselected
```

Adjacent old-row run:

```text
py -3.12 -m pytest tests/test_vmq_mem07_oldrow_reservation.py tests/test_vmq_oldrow_person_delivery.py -q
30 passed
```

Full factual VMQ test set (`tests/test_vmq*.py`):

```text
340 passed, 1 failed
```

The single failure is the known out-of-scope expectation
`tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year`:
`select_period_rows` returns four rows for `slots=2`. It is outside the D1
delta and is recorded as pre-existing in the existing D1 evidence.

All test runs emitted two pytest warnings for unknown `timeout` and
`timeout_method` config options. The full VMQ run also reported eight leaked
aiosqlite connections; no production or live-chat operation was performed.

## Limits

This is assembly evidence only. It does not constitute review, approval,
production delivery, production verification, SSH, or live-chat verification.
The current source file is not byte-identical to the historical candidate
file because later unrelated changes are present on the production line;
the candidate identity is proven by the explicit cherry-pick ancestry and
patch identity, while the candidate test file remains byte-identical.
