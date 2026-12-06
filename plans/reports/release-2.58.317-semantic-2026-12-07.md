# Release 2.58.317 — DIRECT-CHAT-SEMANTIC-P0-01 final assembly

- **Date:** 2026-12-07
- **Branch:** `release/2.58.317-semantic`
- **Version:** `2.58.317`
- **Production base (rollback ref):** `60c78ec0ce237c0afae356607d4b79b33e957c6f` (2.58.316)
- **Approved speech candidate:** `f6df83e7fb51979b7c543ea26a2e25b4945812c5`
- **Speech commits:** `9221b13e0` (general adaptive continuation/transport) +
  `f6df83e7f` (queued turn time, feedback RED, end-to-end continuation)
- **Merge commit:** `3a5d8d2658411abda48e3f89e9bfaa409b265297`
- **Version-step commit:** `da15974542104a8c36f691a7ff9e17808b9c5ffd`
- **Final evidence commit:** branch HEAD (final SHA/tree returned in the release handoff)

## Composition

Production `60c78ec0` plus the approved speech sibling `f6df83e7`.
The canonical docs commit `24d91c798` is already part of production
`60c78ec0`; it is not duplicated (`git diff 60c78ec0..HEAD -- AGENTS.md`
is empty). No shop, moderation, cleanup or delivery code is included.

The diff from `60c78ec0` contains only:

- speech/memory execution files: `services/direct_chat_service.py`,
  `services/direct_execution.py`, `services/telegram_markup.py`,
  `services/tool_loop.py`, `services/tool_result.py`,
  `services/tool_router.py`, `services/tool_schemas.py`;
- their tests under `tests/`;
- the five convention version-pin files;
- this evidence file.

Production shop files are byte-identical to `60c78ec0`
(`git diff --stat 60c78ec0..HEAD -- services/shop_* web/api/shop.py
web/app.js web/index.html web/static/app.css` is empty).

## Version pins

`APP_VERSION = "2.58.317"` in exactly 5 files / 9 occurrences:

- `config/settings.py` (1)
- `plans/docs/param-registry-round1025.meta.md` (1)
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

Only version strings changed; `git diff --numstat` for these files is
`1/1, 1/1, 3/3, 3/3, 1/1` (no unrelated edits).

## Tests (assembled tree)

- Speech/direct/egress/tool target set (20 files: `test_direct_chat*`,
  `test_direct_chat_semantic_p0`, `test_asap8_v6_wc_direct_d04`,
  `test_tool_router`, `test_lp11*`, `test_vmq_recent_window`,
  `test_p0_history_depth_round1029`, `test_history_pages`,
  `test_rc_direct_self_correction`, `test_mca11_tool_result_round1028`,
  `test_evol_evidence_routing`, `test_unified_reply_ur_b_search_first`,
  `test_smart_corrective_completion`, `test_agentic_ai_round1020`,
  `test_smart_g_finalize_round1114`, `test_p0_hc_egress_c2`,
  `test_p0_hc_telegram_egress`): **859 passed**.
- C1/C2/E1 critical subset (`test_direct_chat_concurrency`,
  `test_rc_direct_self_correction`, `test_asap8_v6_wc_direct_d04`,
  `test_mca11_tool_result_round1028`): **110 passed**.
- `test_direct_chat.py` + `test_direct_chat_concurrency.py`: **168 passed**
  (FIFO/concurrency unaffected).
- Prompt/pins/speech subset (excluding the environment-blocked
  `test_release_manifest.py` full module): **126 passed, 2 failed** —
  both are known base failures on `9bbdebaf`:
  - `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`;
  - `test_speech_p0_a2_memory.py::TestSelfEchoNotFactual::test_style_anchors_not_broken`.
- Version-pin tests:
  - `tests/test_q07_field_stats.py` → **10 passed**;
  - `tests/test_release_manifest.py::test_app_version_with_utf8_bom_is_read`
    and `::test_missing_app_version_is_refused` → **2 passed**;
  - `import config.settings` → `APP_VERSION == "2.58.317"`.
  - The full `tests/test_release_manifest.py` module cannot run in this
    Windows shell session because its temporary-git subprocesses fail with
    `OSError: [WinError 6] Неверный дескриптор` before executing git. The
    same module passes on the unchanged `60c78ec0` tree
    (`20 passed`); our diff does not touch `tools/release_manifest.py`,
    `services/deploy_identity.py` or that test module.
- Shop quick subset (`test_shop_ux_corrective_01`,
  `test_shop_chat_config_core`, `test_shop_panel`,
  `test_shop_owner_free_privilege_01`, `test_shop_core`,
  `test_shop_durable`, `test_shop_duration_limits`):
  **260 passed, 1 skipped**.
- `py_compile` on every changed Python file → **OK**.
- `git diff --check` → **clean**.
- `git diff --stat 60c78ec0..HEAD -- AGENTS.md` → empty.

No release-specific regression was observed. The known base failures
recorded at `9bbdebaf` remain outside these selections.

## Schema / delivery

No schema, DDL, migration, flag, endpoint or prompt change. No version bump
outside the five pins above. No deploy, SSH, Gateway, live Telegram/Mini App,
Stars or production DB action was performed; live acceptance remains for
the release/Reviewer stage.

## Rollback

Code-only rollback to `60c78ec0ce237c0afae356607d4b79b33e957c6f`
(2.58.316). No data or schema change to revert.
