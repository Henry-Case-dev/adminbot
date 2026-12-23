# Audit 2.58.385 corrective — M3 (mixed mute/media) and C1–C2 (chart data integrity)

- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-385-M3-C1C2-46684987784a-a573dd87`
- Branch: `feature/audit-385-m3-c1c2`
- Base production: `2.58.385` / `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
- Scope: M3 (`services/moderation_interaction.py` + preview/checkout/executor paths),
  C1–C2 (`services/chart_renderer.py`, chart capability contract/tests), and
  the misleading chart test name/assertions. No deploy/version changes.

## Before / after

### M3 — media restriction during an active full mute

**Before (base SHA probe with real classifier):**

```text
state = muted until now+1h, send permissions all false
media_restrict 1800s -> invalid_repeat target_other_restriction ok=False
media_restrict 3600s -> invalid_repeat target_other_restriction ok=False
media_restrict 7200s -> invalid_repeat target_other_restriction ok=False
```

The classifier rejected every media request before comparing the requested
media term with the mute's real end. Preview/confirm surfaced only the generic
“Не удалось согласовать условия голосования” (or a generic other-restriction
text after mapping), not the concrete absorbed/deferred result. A longer media
restriction (independent remainder after the mute) was never representable.

**After:**

- Classifier (`moderation_interaction.py`):
  - `InteractionDecision.defer_until` is a typed decision fact.
  - Active finite mute + media term fully covered by the mute
    (`target_end <= mute_end`) → `invalid_repeat`,
    `reason=target_other_restriction`, `disclosure.code=fully_covered_by_mute`;
    no sale, no native call, protection against premature text unmute preserved.
  - Active finite mute + media term extending beyond mute → `ok=True`,
    `reapply=False`, `defer_until=mute_end`, `effective_until=target_end`
    (or indefinite), `disclosure.code=deferred_after_mute` with the independent
    remainder. Indefinite media beyond a finite mute is handled the same way.
  - Indefinite mute + media (finite or indefinite) and banned target + media →
    refused (`reapply=False`), no partial permission overwrite.
- Preview/checkout (`shop_moderation_intake.py`):
  - Forward `media_restrict` now runs the same applicability assessment before
    tariff/vote/order; fully absorbed terms are refused before sale with a
    concrete text naming the remaining mute duration and the reason.
  - Longer/indefinite media preview shows the existing mute remainder and the
    independent media duration/terms.
  - Confirm re-assesses forward media before order/invoice creation; if the
    mute grew and absorbed the term in the meantime, confirmation refuses
    before charging.
  - Existing price/tariff/rights contract is unchanged.
- Execution (`shop_vote_lifecycle.py`, `moderation_deferred.py`):
  - Deferred decision creates the existing durable obligation instead of a
    native media call (`reason=deferred_after_mute`), so the active mute's
    text permission is never overwritten.
  - At mute expiry the existing reconciliation/guard runner applies the media
    restriction for the remaining logical end (or indefinite), using refreshed
    live post-mute permissions as the preserved baseline so a later
    `media_allow` restores the truthful state.
  - `_obligation_was_applied` now also recognises the durable runner's
    delivery-confirmed fact, preserving priority-OFF semantics for previously
    deferred obligations.
  - User announcement for deferred-after-mute states it starts after the mute
    ends and does not open text earlier.

**Verified permission/order cases (real lifecycle + StatefulBot fake at Telegram
boundary, SQLite stores, controlled clock):**

1. Mute 1h then photo restriction 2h: no immediate restrict call; mute keeps
   text blocked. At 1h (mute expires), existing reconciliation applies photo
   restriction until 2h with `can_send_messages=True`, `can_send_photos=False`,
   other media allowed. Later `media_allow` restores photo and keeps text.
2. Photo restriction 2h then mute 1h: mute applies until 1h (text blocked);
   at 1h reconciliation restores the remaining photo window to 2h with text
   allowed.
3. Photo restriction 1h then mute 2h: photo expires during mute and does not
   reappear after the mute ends.
4. Indefinite photo restriction after finite 1h mute: deferred, then applied
   permanently (`until_date=0`) after mute, with text allowed.
5. Ban target + media: refused with no restrict call.
6. Panel preview: absorbed term refuses before invoice/order; longer term
   previews with the concrete mute + independent remainder text; confirm
   refuses if mute later absorbs the term, again with no invoice/order.

### C1–C2 — chart units, missing points, provenance test

**Before (base SHA probe):**

- `normalize_spec` accepted series with units `RUB` and `kg` and rendered both
  on one numeric axis (`unit` empty, no error).
- `normalize_spec` on `2021=10, 2022=null, 2023=30` returned only `2021` and
  `2023`; the missing year disappeared and the line renderer connected the two
  known neighbors.
- `tests/test_audit_combined_round1_fixes_2026_12_23.py::test_real_toolrouter_search_fetch_chart_send_provenance`
  pre-supplied literal numbers/URLs directly to `render_chart` and changed the
  literal argument; it exercised render/send only, not search/extraction.

**After:**

- `chart_renderer.normalize_spec` resolves one common unit (top-level or
  identical explicit per-series units; case/whitespace normalised only, no
  synonym dictionary) and returns `chart_unit_conflict` for incompatible or
  unproven mixed/empty units before any render. `render_png` defensively
  re-validates a manually constructed spec and raises `ValueError`.
- Missing points (`y: null`, missing `y`/empty string) are preserved as
  `{"x": ..., "y": None, "missing": True}`; the x label remains on the axis,
  line rendering breaks segments at gaps and non-adjacent x categories, bars
  are omitted for missing points, and an all-missing series is refused
  (`chart_points_required`). Invalid non-numeric values are refused with
  `invalid_chart_value` instead of silently dropped.
- `render_chart` tool returns concrete errors for unit conflict / invalid
  values / no numeric points, preserves `missing` in structured output, and
  still accepts explicit user-supplied data without any web search.
- `capability_catalog.render_chart` schema describes the shared-unit rule,
  nullable/missing `y` gaps, and keeps `x` required.
- Renamed the misleading test to
  `test_render_chart_send_media_explicit_data_provenance` with a docstring
  stating it covers explicit render/send data only. Strengthened the real
  research path test
  (`test_real_user_path_search_fetch_chart_delivery_provenance`) to assert the
  changed source URL is carried into the second chart point and that the
  user-supplied data-only chart turn does not invoke search/fetch.

## Tests and checks run

Environment: `/home/node/.venvs/adminbot/bin/python` (Python 3.12.16).

```bash
# New focused regressions (M3 classifier/lifecycle/preview + chart units/gaps/provenance)
pytest -q tests/test_audit_385_m3_c1c2_2026_12_23.py
# -> 10 passed

# Affected existing tests (media scope + chart combined + new file)
pytest -q tests/test_audit_385_m3_c1c2_2026_12_23.py \
  tests/test_moderation_media_scope_01.py \
  -k "not test_panel_generic_media_preview_stays_whole_media" \
  tests/test_audit_combined_round1_fixes_2026_12_23.py::test_real_user_path_search_fetch_chart_delivery_provenance \
  tests/test_audit_combined_round1_fixes_2026_12_23.py::test_render_chart_send_media_explicit_data_provenance \
  tests/test_audit_directives_addendum_2026_12_23.py::test_chart_renderer_is_typed_and_changes_with_data
# -> 66 passed (1 deselected baseline failure, see below)

# Adjacent moderation execution/deferred/event-ingress subset
pytest -q tests/test_moderation_production_fix.py \
  tests/test_audit_combined_round1_fixes_2026_12_23.py \
  -k "test_moderation_production_fix or event_ingress or historical_unban or active_obligation or render_chart or real_user_path_search_fetch_chart"
# -> 49 passed, 7 deselected

python -m py_compile services/chart_renderer.py services/universal_capabilities.py \
  services/capability_catalog.py services/moderation_interaction.py \
  services/moderation_deferred.py services/shop_vote_lifecycle.py \
  services/shop_moderation_intake.py tests/test_audit_385_m3_c1c2_2026_12_23.py \
  tests/test_moderation_media_scope_01.py tests/test_audit_combined_round1_fixes_2026_12_23.py
git diff --check
```

Observed pre-existing baseline failures (reproduced on base with those changes
temporarily stashed; not touched by this scope):

- `tests/test_moderation_media_scope_01.py::test_panel_generic_media_preview_stays_whole_media`
  (expects `запретить медиа`, base resolves generic empty filter as `замутить`).
- `tests/test_moderation_interaction_live_01.py` 8 existing failures
  (lock/target/date fixture issues, identical on base).
- `tests/test_moderation_admin_rights_01.py::test_media_allow_intake_timer_quote_poll_and_execution`
  and `tests/test_moderation_authority_priority_01.py::test_default_on_restores_ban_after_external_admin_unban`
  also reproduce on base.

## Why prior acceptance (2.58.383 round1–4) missed these

- **M3:** The prior media-scope tests proved only that a media restriction
  must not overwrite an active mute (`test_subset_restriction_never_overwrites_a_mute`,
  equal/fully-covered case). They never compared the requested media term with
  the mute end, never exercised both expiry orders, never tested a longer media
  independent remainder, and never checked the preview/confirm refusal before
  sale. The classifier guard was accepted as “protection” without probing the
  boundary where the new term extends beyond the mute.
- **C1–C2:** The chart acceptance tests exercised one homogeneous series and
  changed only numeric y values; they did not test incompatible units (rubles
  vs kg), missing/null intermediate points, or gap segmentation. The test
  named `test_real_toolrouter_search_fetch_chart_send_provenance` actually
  pre-fed numbers/URLs to `render_chart` and mutated arguments, so its name
  claimed a search/extraction path it did not execute. The acceptance report
  also explicitly listed live Telegram/product-model/TMA checks as not run
  (see `evidence/release-2.58.383-audit/DEPLOY_FINAL.md` pending/gaps), so the
  evidence covered renderer/delivery mechanics rather than end-to-end research
  value provenance and negative data cases. The separate natural-path test was
  not extended to assert source propagation on the changed chart or the
  absence of fake search for user-supplied data.

## Adjacent chart/search paths inspected

- `services/universal_capabilities.py::render_chart`: sole production caller
  of `chart_renderer.normalize_spec`/`render_png`; errors now propagate typed
  reasons and no render occurs on rejected specs.
- `services/capability_catalog.py::render_chart` declaration is the single
  tool schema/description.
- `services/tool_router.py` search/fetch handlers (`execute_web_search`,
  `fetch_article`) remain the retrieval path; `render_chart` itself performs no
  network access and works from explicit user data.
- `services/direct_l1.py` search-axis/plan behavior was not changed; the
  existing real-path test now asserts data-only chart turns do not fabricate
  search/fetch calls.
- No other production `chart_renderer` caller exists.

## Residual / limits

- Telegram permission behavior is verified with the existing real lifecycle,
  SQLite stores, effect journal and stateful Telegram fake; real Telegram API
  calls were not made (per no-external-effect scope).
- Deferred activation at mute expiry uses the existing durable guard and
  periodic reconciliation runner; as the owner matrix notes, a technical
  window at the boundary exists if the bot/scheduler is down or idle, and the
  preview now states the actual remainder rather than promising an impossible
  simultaneous state.
- Chart rendering now refuses incompatible units rather than implementing
  multi-axis panels; this is the allowed honest refusal path. No unsupported
  scale conversion is guessed.
- Owner input file `plans/owner_inputs/2026-12-23-audit-2.58.385-corrective.md`
  was present untracked in the worktree and left untouched/uncommitted by this
  scope.
