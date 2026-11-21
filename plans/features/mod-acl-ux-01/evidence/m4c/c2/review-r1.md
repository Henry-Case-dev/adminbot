{
  "artifact": "MOD-ACL-UX-01 M4C C2 - independent review r1",
  "date": "2026-11-22",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": {
    "branch": "feat/mod-acl-m4c2",
    "tip": "ba8b931213cd4166a389f7d3111af0d786fbf533",
    "base": "d86bf66d408266c928e24714c2f5779a4ddf8ebe",
    "base_version": "2.58.230"
  },
  "contract": "evidence/m4c/c2-contract-2026-11-22.md (922 lines)",
  "covered_ids": [
    "MAC-S8-520",
    "MAC-S8-PREV-01",
    "MAC-S8-523",
    "MAC-S8-505",
    "MAC-S8-522 (read)",
    "MAC-AC-13",
    "BL-M4C-PREVIEW-FAILOPEN"
  ],
  "scope": {
    "changed": "34 files: services/{access,access_errors,access_preview,chat_params,roles}.py; web/api/access.py; web/{app.js,index.html,static/app.css}; new tests/tools; c2 evidence",
    "untouched": "base..tip name-only: web/api/routes.py, web/api/deps.py, services/permissions.py, services/pg_db.py, services/param_catalog.py, services/config_cache.py, config/settings.py absent; route/deps/permissions/pg/catalog/cache blobs identical",
    "write_routes": "9 access_router write decorators before and after; 3 new GET only (test_new_routes_are_get_only)",
    "ddl": "0; schema 48; preview has no INSERT/UPDATE/DELETE/DDL/.execute",
    "second_acl": "none; read-model uses roles.access_for(strict=True), access.*, permissions.requires_permission, chat_params.read_chat_params_strict, access.param_permissions_snapshot; no web imports"
  },
  "checks": [
    {
      "id": "python-c2",
      "command": "pytest tests/test_webapp_access_effective.py -q",
      "result": "101 passed (Reviewer re-run)"
    },
    {
      "id": "python-c1",
      "command": "pytest tests/test_webapp_access_matrix_read.py -q",
      "result": "17 passed (C1 file unchanged)"
    },
    {
      "id": "focused",
      "command": "7-file focused pytest per contract 7.4",
      "result": "287 passed, 1 failed (prompt_field_audit reachable surface); same fail on base d86bf66d4 - pre-existing"
    },
    {
      "id": "node-c2",
      "command": "node tests/js/mod_acl_ux_m4c2_preview_test.js",
      "result": "PASS MOD-ACL-UX-M4C2-PREVIEW-OK"
    },
    {
      "id": "node-c1",
      "command": "node tests/js/mod_acl_ux_m4c1_roles_page_test.js",
      "result": "PASS MOD-ACL-UX-M4C1-ROLES-PAGE-OK"
    },
    {
      "id": "node-sweep",
      "command": "all tests/js/*.js",
      "result": "132 total, 129 pass, 3 fail: evol_cog_scene_test, round1025_ia_routing_test, ur_ui_settings_test; all 3 rc=1 on base (base 131 tests; C2 adds 1 passing test)"
    },
    {
      "id": "pin-guard",
      "command": "24 files containing 2.58.230",
      "result": "856 passed, 4 failed; same four pre-existing node ids; routes.py unchanged, no re-pin"
    },
    {
      "id": "playwright-c2",
      "command": "tools/ui_mod_acl_m4c2_preview_e2e.py (temp port 8822)",
      "result": "PASS 0 failures; preview inside gates; 7 viewports; no h-scroll; no checkboxes"
    },
    {
      "id": "playwright-c1",
      "command": "tools/ui_mod_acl_m4c1_roles_e2e.py (temp port 8831)",
      "result": "PASS 0 failures; C1 IA unchanged"
    },
    {
      "id": "b1-b2-b3",
      "command": "ui_mod_acl_m4b_status_e2e.py; ui_mod_acl_m4b2_status_e2e.py; ui_mod_acl_m4b3_status_e2e.py",
      "result": "B1 138/0; B2 92/0; B3 131/0 (Reviewer re-run)"
    },
    {
      "id": "browser-use",
      "command": "Browser Use real Chrome + TMA_STUB stand; 1440x900, 502x706, 390x844, 320x568",
      "result": "preview inside Фактические гейты; allowed result/layers render; no page h-scroll; run 44; no nested scrollers; no closed data; mobile tab strip clipped is known C1 pre-existing"
    },
    {
      "id": "syntax",
      "command": "py_compile changed Python; node --check web/app.js",
      "result": "rc=0"
    },
    {
      "id": "no-actor-race",
      "command": "Browser Use fresh load at 1280x800, local stand, click gates before /api/admins resolves",
      "result": "aside shows admin назначено: 1, but actor select empty, run disabled and message 'Роль не назначена...' persists after 2s; actor options later contain Audit - premature noActor race"
    }
  ],
  "challenges": [
    {
      "id": "CH-1-stale",
      "risk": "stale in-flight preview",
      "observed": "deferred api probe: selected actor 1313107079, displayed result actor 5885953495, seq=1, loading=false - STALE-RESULT-CONFIRMED",
      "finding": "C2-R1-1"
    },
    {
      "id": "CH-2-key",
      "risk": "key namespace mirror",
      "observed": "moderator GET /api/config non-secret random_quantum_endpoint present/readable; preview denied. Admin GET /api/config hidden random_quantum_provider absent; preview allowed; hidden provider edit preview allowed, actual hidden check 422",
      "finding": "C2-R1-2"
    },
    {
      "id": "CH-3-section",
      "risk": "real guard/consumers",
      "observed": "section.limits evaluate -> requires_permission(limits) + roles/admins consumers; no such route guard in git grep; same for chat_lore",
      "finding": "C2-R1-3"
    },
    {
      "id": "CH-4-mixed",
      "risk": "custom section.access",
      "observed": "custom section.access -> mixed (role allowed, ceiling denied); no role-as-actor path",
      "finding": "passes"
    },
    {
      "id": "CH-5-strict",
      "risk": "503 vs deny",
      "observed": "cold+PG down all GET 503; seeded section/action 200, param/key 503, chat 503; F-C2-1 cold 503, seeded non-global 403, seeded admin 503",
      "finding": "passes"
    },
    {
      "id": "CH-6-noleak",
      "risk": "values/prompts/last4",
      "observed": "101 tests including sentinel no-leak; only role flags/names/timestamps/IDs; no values/prompts/last4",
      "finding": "passes for tested paths"
    },
    {
      "id": "CH-7-noactor",
      "risk": "premature no-actor before assignments load",
      "observed": "fresh 1280x800: admin role assigned 1, preview.noActor=true, actor select empty, message persists; options later include Audit",
      "finding": "C2-R1-7"
    }
  ],
  "backlog": [
    {
      "id": "C2-BL-1",
      "severity": "low",
      "status": "open",
      "source": "C1 visual contract / Browser Use 390x844 and 320x568",
      "observed": "Roles tab strip wider than viewport; third tab Fактические гейты clipped at 390/320. C1 contract already documented tab-strip 378>353 and accepted 3-tab layout. Not caused by C2, not a C2 veto.",
      "disposition": "BACKLOG_ONLY; record once, no C2 scope change"
    }
  ],
  "resolved_prior_findings": [],
  "limitations": [
    "Browser Use and Playwright used local deterministic stand with API stubs/TMA_STUB, not live TMA or production PostgreSQL; visual/layout proof valid for candidate bytes, production semantics not claimed.",
    "Mutation RED/GREEN not independently re-run by Reviewer (requires temporary product edits); evidence file inspected; this is not proof for open findings.",
    "Full node sweep includes new C2 test (base 131; candidate 132); 3 failures are same pre-existing files reproduced on base.",
    "No SSH/deploy/LLM/owner QA; progress_scope.json and workflow_state.md not changed."
  ],
  "addendum_c3": {
    "reviewed_tip": "ece63acacbdc1966615e051381d3d20c42a5d862",
    "parent": "ba8b931213cd4166a389f7d3111af0d786fbf533",
    "base": "d86bf66d408266c928e24714c2f5779a4ddf8ebe",
    "verdict": "NEEDS_FIXES",
    "closed_findings": [
      "C2-R1-1",
      "C2-R1-2",
      "C2-R1-7",
      "C2-R1-4"
    ],
    "open_findings": [
      "C2-R1-3",
      "C2-R1-9"
    ],
    "nonblocking": [
      "C2-R1-10"
    ],
    "backlog": [
      "C2-R1-5",
      "C2-R1-6"
    ],
    "checks": [
      {
        "id": "scope-c3",
        "result": "31 files changed: access_preview.py, app.js, C2 tests/tools/evidence only; routes/deps/permissions/pg_db/param_catalog/config_cache/settings unchanged; routes write count 9; no DDL/new ACL"
      },
      {
        "id": "python",
        "result": "tests/test_webapp_access_effective.py 115 passed (Reviewer re-run)"
      },
      {
        "id": "c1",
        "result": "tests/test_webapp_access_matrix_read.py 17/17"
      },
      {
        "id": "focused",
        "result": "334 passed, 2 failed: prompt_field_audit and hubs_matrix_ui; both pre-existing on base d86bf66d4"
      },
      {
        "id": "node-c2",
        "result": "mod_acl_ux_m4c2_preview_test.js PASS; mod_acl_ux_m4c2_admins_seed_test.js PASS; C1 roles node PASS"
      },
      {
        "id": "node-sweep",
        "result": "133 total, 130 pass, 3 fail (evol_cog_scene, round1025_ia_routing, ur_ui_settings); all 3 rc=1 on base; base 131, c3 adds 2 passing tests"
      },
      {
        "id": "e2e",
        "result": "C2 preview e2e PASS 0 failures incl. in-flight /api/admins 1440/1280; C1 roles e2e PASS 0 failures"
      },
      {
        "id": "b1-b2-b3",
        "result": "B1 138/0; B2 92/0; B3 131/0 (Reviewer re-run)"
      },
      {
        "id": "pin",
        "result": "24 version-pin files: 856 passed, 4 failed - same pre-existing node ids; routes.py unchanged, no re-pin"
      },
      {
        "id": "syntax",
        "result": "py_compile changed Python and node --check web/app.js rc=0"
      },
      {
        "id": "browser-use",
        "result": "real Chrome + TMA_STUB, local C2 stand: 1440/1280/390/320; in-flight admins delay 2.5 s at 1280: no noActor before/after, assigned admin actor present, run enabled; allowed section.access; no page h-scroll; no nested scrollers; 1-col mobile; run 44"
      },
      {
        "id": "actual-key-parity",
        "result": "TestClient actual /api/config: moderator sees non-secret random_quantum_endpoint, not hidden random_quantum_provider; preview now allowed non-secret, denied hidden view+edit; matches"
      },
      {
        "id": "strict-retest",
        "result": "cold/PG down 503, F-C2-1 statuses, no-leak sentinel, custom section.access mixed still pass in 115-test file"
      }
    ],
    "challenges": [
      {
        "id": "CH-c3-1-stale",
        "risk": "late response under new actor/scope",
        "observed": "node preview test with deferred API passes: old effective ignored, loading cleared; late chat admins/overrides ignored by generation",
        "finding": "C2-R1-1 closed"
      },
      {
        "id": "CH-c3-2-key",
        "risk": "key namespace parity",
        "observed": "8 non-secret keys allowed for any auth; hidden key view+edit denied even admin; non-secret edit uses key/provider rules; actual /api/config parity confirmed",
        "finding": "C2-R1-2 closed"
      },
      {
        "id": "CH-c3-3-noactor",
        "risk": "premature no-actor",
        "observed": "fresh 1280 with delayed /api/admins: before response no noActor and run enabled; after response admin actor present and section.access allowed",
        "finding": "C2-R1-7 closed"
      },
      {
        "id": "CH-c3-4-actor-options",
        "risk": "non-admin actor list",
        "observed": "node test: previewRoleActors [] and actor options only self for non-admin; backend unchanged",
        "finding": "C2-R1-4 closed"
      },
      {
        "id": "CH-c3-5-section-coverage",
        "risk": "section layer honesty",
        "observed": "deps.user_has_permission(MODERATOR,'section.limits')=True and deps.can_edit_param(limits.search_max_symbols)=True; preview section.limits now decision=not_applicable with applies_to=ui_visibility and consumers=[]; test oracle changed from coverage to NA. Same for content.",
        "finding": "C2-R1-3 remains open"
      },
      {
        "id": "CH-c3-6-section-access-scope",
        "risk": "section.access scoped preview",
        "observed": "direct evaluate section.access chat_id=-100...: admin -> allowed, custom -> mixed with role+ceiling; contract 4.5 says other section.* in chat not_applicable and old behavior NA; no anti-drift/test for chat section.access",
        "finding": "C2-R1-9"
      },
      {
        "id": "CH-c3-7-cover-consumers",
        "risk": "section.access consumers",
        "observed": "role consumers include GET/POST /api/cover/*; actual POST /api/cover/prompt-limit, GET/POST /api/cover/connections, DELETE assets require_global_admin, not section.access",
        "finding": "C2-R1-10"
      }
    ],
    "findings": [
      {
        "id": "C2-R1-3",
        "severity": "medium",
        "status": "partially_fixed_open",
        "source": "contract 3.2/4.5; services/access_preview.py _section_role_layers; tests _expected_decision and section tests",
        "expected": "Fabricated <requires_permission(section)>/roles consumers removed; non-access section grants stay real coverage (applies_to=coverage, decision based on permissions matcher/deps.user_has_permission and can_edit_param coverage); no route guard invented. Chat section.access stays not_applicable.",
        "actual": "Fabricated guard strings removed, but c3 changed all non-access/chat_lore global sections to ui_visibility/not_applicable and changed the anti-drift oracle from coverage to NA. deps.user_has_permission(MODERATOR,'section.limits')=True and can_edit_param(limits)=True, yet preview section.limits is not_applicable with ui_visibility and no consumers. The old test test_moderator_section_limits_coverage was replaced by visibility-only; assertion weakened against actual deps.",
        "repro": "python direct: deps.user_has_permission(MODERATOR_ID,'section.limits') == True; deps.can_edit_param(...,'limits.search_max_symbols') == True; access_preview evaluate section.limits -> decision not_applicable, layer applies_to ui_visibility, consumers [].",
        "fix": "Restore coverage layer for non-access global sections (no fabricated endpoint guard) and decision allowed/denied from actual permissions matcher; keep UI visibility separate if needed; add anti-drift cases asserting section.limits/content coverage vs deps.can_edit_param and do not weaken old assertions.",
        "same_previous_finding": true,
        "disposition": "IN_SCOPE blocking"
      },
      {
        "id": "C2-R1-9",
        "severity": "medium",
        "status": "open",
        "source": "contract 4.5; access_preview _section_role_layers sid==access before scope branch",
        "expected": "section.access is global-only; in chat/DM scope there is no chat-scoped roles endpoint, so other section.* scope is not_applicable (old behavior; contract 4.5). section.access/chat_lore must remain correct.",
        "actual": "New sid==access branch ignores scope_kind: admin section.access in chat -> allowed; custom section.access in chat -> mixed; DM similarly. No test/anti-drift case covers chat section.access; _expected_decision still returns not_applicable for it if exercised.",
        "repro": "direct evaluate with chat_id=-1001234567890: admin -> allowed (role+ceiling), custom -> mixed; contract 4.5 says other section.* chat not_applicable.",
        "fix": "Gate sid==access handling to global scope; chat/DM return an honest not_applicable/visibility layer. Add anti-drift case for chat section.access.",
        "same_previous_finding": false,
        "disposition": "IN_SCOPE blocking"
      },
      {
        "id": "C2-R1-10",
        "severity": "low",
        "status": "open",
        "source": "section.access role consumers; web/api/cover_styles.py",
        "expected": "Consumers of section.access must list only endpoints actually gated by requires_permission('access'); global-admin-only cover endpoints belong to ceiling/global admin, not the section.access role layer.",
        "actual": "Role consumers include 'GET/POST /api/cover/*'; actual POST /api/cover/prompt-limit (cover_styles.py:1028), GET/POST /api/cover/connections (1137/1149), DELETE /api/cover/assets (809) use requires_global_admin(), not section.access.",
        "repro": "direct evaluate section.access -> role consumers include GET/POST /api/cover/*; inspect cover_styles decorators.",
        "fix": "Use exact access-gated cover list or split global-admin-only cover endpoints into the ceiling layer; add consumer assertion.",
        "same_previous_finding": false,
        "disposition": "IN_SCOPE nonblocking"
      }
    ],
    "rows": {
      "MAC-S8-520": "PENDING (do not VERIFIED): R1-1/2/7 fixed, but R1-3 coverage regression remains",
      "MAC-S8-PREV-01": "PENDING: R1-1/2/7 fixed; R1-3 and R1-9 (section.access scope) remain",
      "MAC-S8-523": "PENDING C3 - unchanged",
      "MAC-S8-505": "PENDING C3 audit - unchanged",
      "MAC-S8-522": "C1 read VERIFIED remains; no downgrade",
      "MAC-AC-13": "VERIFIED - not downgraded",
      "BL-M4C-PREVIEW-FAILOPEN": "strict part remains closed"
    },
    "release": "NEEDS_FIXES - do not prepare/deploy 2.58.232 or mark C2 VERIFIED. Fix C2-R1-3 coverage and C2-R1-9 section.access scope; include C2-R1-10 consumers when touching section.access. Re-run targeted 115/focused/node/e2e/Browser Use and re-review only corrected seams. Live non-global TMA remains RFL, not owner QA; S1/S2/S3 remain C3.",
    "limitations": [
      "Browser Use and Playwright used local stand with deterministic API stubs/TMA_STUB, not live TMA/production DB.",
      "Mutation RED/GREEN not independently re-run by Reviewer; evidence inspected only.",
      "No SSH/deploy/LLM/owner QA; progress_scope.json and workflow_state.md unchanged."
    ]
  },
  "current_candidate": "e20f58204a9ebc377a4c061c475f4edb61777f19",
  "verdict_history": {
    "c2": "NEEDS_FIXES",
    "c3": "NEEDS_FIXES",
    "c4": "APPROVED_FOR_RELEASE_PREPARATION"
  },
  "current_open_blocking": [],
  "historical_note": "blocking/release/rows fields above document c2/c3 history; current c4 verdict is in addendum_c4.",
  "addendum_c4": {
    "reviewed_tip": "e20f58204a9ebc377a4c061c475f4edb61777f19",
    "parent": "ece63acacbdc1966615e051381d3d20c42a5d862",
    "base": "d86bf66d408266c928e24714c2f5779a4ddf8ebe",
    "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
    "closed_findings": [
      "C2-R1-3",
      "C2-R1-9",
      "C2-R1-10"
    ],
    "previously_closed": [
      "C2-R1-1",
      "C2-R1-2",
      "C2-R1-7",
      "C2-R1-4"
    ],
    "backlog": [
      "C2-R1-5",
      "C2-R1-6"
    ],
    "diff": "24 files changed: services/access_preview.py + C2 tests/evidence only; routes.py/deps.py/permissions.py/pg_db.py/param_catalog.py/config_cache.py/settings unchanged; no DDL; no write routes; no new ACL/store",
    "checks": [
      {
        "id": "python",
        "result": "tests/test_webapp_access_effective.py 124 passed (Reviewer re-run)"
      },
      {
        "id": "c1",
        "result": "tests/test_webapp_access_matrix_read.py 17/17"
      },
      {
        "id": "focused",
        "result": "334 passed, 2 failed: prompt_field_audit and hubs_matrix_ui; both pre-existing on base d86bf66d4"
      },
      {
        "id": "node",
        "result": "C2 preview PASS, admins-seed PASS, C1 roles PASS; sweep 133 total / 3 pre-existing fail (evol_cog_scene, round1025_ia_routing, ur_ui_settings; all fail on base)"
      },
      {
        "id": "playwright",
        "result": "C2 preview e2e PASS 0 failures (incl. in-flight admins 1440/1280); C1 roles e2e PASS 0 failures"
      },
      {
        "id": "b1-b2-b3",
        "result": "B1 138/0; B2 92/0; B3 131/0 (Reviewer re-run)"
      },
      {
        "id": "pin",
        "result": "24 version-pin files: 856 passed, 4 failed - same four pre-existing node ids; routes.py unchanged, no re-pin"
      },
      {
        "id": "syntax",
        "result": "py_compile changed Python and node --check web/app.js rc=0"
      },
      {
        "id": "browser-use",
        "result": "real Chrome + TMA_STUB, local stand: 1440/1280/390/320; c4 1280 section.limits coverage visible, no h-scroll, no nested scrollers, run 40; c4 screenshots 1440/1280/390/320 present; no closed data"
      },
      {
        "id": "scope",
        "result": "c4 diff only access_preview/tests/evidence; c3 web bytes reused for visual (app.js/index.html/app.css unchanged); local stand limitation retained"
      }
    ],
    "independent": [
      {
        "id": "R1-3",
        "observed": "deps.user_has_permission(MODERATOR,'section.limits')=True; deps.can_edit_param(MODERATOR,limits.search_max_symbols)=True; preview section.limits -> allowed, role layer applies_to=coverage, matched=section.limits, guard=deps.can_edit_param/can_view_key_value (section coverage), consumers=['POST /api/config']; content local_admin allowed, moderator denied; keys admin allowed, moderator denied; no fabricated requires_permission(section) strings"
      },
      {
        "id": "R1-9",
        "observed": "chat and DM section.access -> not_applicable with scope_capability/guard 'scope: ... chat-scoped section endpoint отсутствует', consumers []; global section.access -> allowed with role+ceiling; anti-drift chat/DM cases pass"
      },
      {
        "id": "R1-10",
        "observed": "section.access role consumers only GET/POST /api/roles, DELETE /api/roles/{name}, POST /api/roles/{name}/rename, GET /api/roles/tree, GET/POST /api/admins, POST /api/admins/remove; no /api/cover; test_section_access_consumers_are_real passes"
      },
      {
        "id": "R1-1/2/7",
        "observed": "previous c3 proof remains applicable: c4 diff does not touch app.js or key branch; 124 tests include stale-generation, key parity, noActor; e2e in-flight admins and Browser Use c4 visual pass"
      }
    ],
    "rows": {
      "MAC-S8-520": "PENDING deploy/live-data binding; C2 code acceptance now passes",
      "MAC-S8-PREV-01": "PENDING deploy/live-data binding; preview blockers closed",
      "MAC-S8-523": "PENDING C3 (recheck/save)",
      "MAC-S8-505": "PENDING C3 (durable audit/who changed)",
      "MAC-S8-522": "C1 read VERIFIED remains; no downgrade",
      "MAC-AC-13": "VERIFIED; not downgraded",
      "BL-M4C-PREVIEW-FAILOPEN": "closed; strict/503 part remains closed"
    },
    "release": "APPROVED_FOR_RELEASE_PREPARATION. C2 engineering acceptance is satisfied; 2.58.232 may be prepared. Do not claim VERIFIED or deploy on this artifact alone: release assembly, version bump, production preflight, deployed-byte binding and live-data checks remain deploy-stage. C3 hardening/audit/revisions/409/recheck stays out of scope; live non-global TMA remains RFL, not owner QA.",
    "limitations": [
      "Browser Use/Playwright used local stand with deterministic API stubs/TMA_STUB, not live TMA/production DB; c4 web bytes equal c3 and c4 visual screenshots were inspected.",
      "Mutation RED/GREEN not independently re-run by Reviewer; c4 evidence 14 failed/50 passed inspected.",
      "No SSH/deploy/LLM/owner QA; progress_scope.json and workflow_state.md unchanged."
    ]
  },
  "blocking_c2_history": [
    {
      "id": "C2-R1-1",
      "severity": "high",
      "status": "open",
      "source": "contract 4.8; web/app.js previewRun/previewOnActorChange/previewOnScopeChange/previewOnRoleChange/previewMarkStale/previewLoadChatOverrides",
      "expected": "Changing actor/scope/resource invalidates in-flight preview and chat override/admin reads; old response never rendered under new selection; stale message or disabled controls.",
      "actual": "Only previewRun increments _seq; selection/input changes do not invalidate in-flight requests and override/admin loaders have no seq guard. Old response populates result/overrides under new actor/scope. Node probe: selected actor 1313107079, shown result actor 5885953495, seq=1.",
      "repro": "Temporary Node probe with real web/app.js and deferred api(): start previewRun as self; set preview.actorValue=1313107079; call previewOnActorChange(); resolve old self response; result.actor.telegram_id is 5885953495.",
      "fix": "Invalidate _seq on every input change (or previewReset), disable controls during loading, guard override/admin loaders by seq+scope; add delayed-response node/e2e test.",
      "same_previous_finding": false,
      "disposition": "IN_SCOPE blocking"
    },
    {
      "id": "C2-R1-2",
      "severity": "high",
      "status": "open",
      "source": "contract 3.3/4.5/4.7/5.9 F-C2-3; services/access_preview.py key branch; web/api/routes.py get_config/post_config_global; param_catalog",
      "expected": "key.* mirrors /api/config: non-secret values readable by any authenticated TMA; hidden keys excluded for all including admin; hidden edits refused 422; provider admin shortcut after hidden check.",
      "actual": "Global key view is hard-coded is_global_admin. Eight non-secret keys (e.g. keys.random_quantum_endpoint) are returned by GET /api/config to a moderator but preview denies. Hidden keys.random_quantum_provider is absent from GET /api/config even for admin, but preview allows; hidden provider edit preview allows while POST /api/config rejects hidden 422. Anti-drift oracle also uses user_is_global_admin for all key views, hiding this gap.",
      "repro": "TestClient seeded cache: GET /api/config as moderator -> 200 endpoint_present=True value readable; access_preview evaluate key.keys.random_quantum_endpoint view -> denied. Admin hidden key GET -> hidden_present=False; evaluate -> allowed; hidden provider edit -> allowed.",
      "fix": "Handle spec.secret/spec.hidden in key view/edit: hidden hard-deny config_surface(hidden_parameter) for all; secret view admin; non-secret view global_config_all; key edit hidden hard-deny then provider/key match. Extend anti-drift with non-secret and hidden key cases.",
      "same_previous_finding": false,
      "disposition": "IN_SCOPE blocking"
    },
    {
      "id": "C2-R1-3",
      "severity": "medium",
      "status": "open",
      "source": "contract 3.2/4.4/4.5/6.3; services/access_preview.py _section_role_layers; routes.py roles/admins",
      "expected": "section.access role: real requires_permission(access) guard and roles/admins consumers; ceiling for matrix/grants. section.chat_lore: no server resource; chat guard chat_admins and /api/chat_lore/* consumers. Other section.*: no direct endpoint guard; coverage explanation only, not fictitious requires_permission(section) + roles/admins consumers.",
      "actual": "Every section gets guard web.api.deps.requires_permission(<sid>) and consumers GET/POST /api/roles, /api/admins. For section.limits/chat_lore/content no such route guard exists (git grep none); false security explanation. section.access role consumers are correct; chat_lore still gets roles/admins consumers.",
      "repro": "Direct evaluate section.limits -> guard requires_permission(limits), consumers roles/admins; git grep requires_permission(limits|chat_lore|content) -> no matches; actual chat_lore path is chat_admins membership.",
      "fix": "Compute guard/consumers/applies_to per section family: access real guard; chat_lore UI visibility + chat_admins consumers; others no direct guard coverage. Add exact metadata tests for section.limits and chat_lore.",
      "same_previous_finding": false,
      "disposition": "IN_SCOPE blocking"
    },
    {
      "id": "C2-R1-7",
      "severity": "high",
      "status": "open",
      "source": "contract 4.8/6.3; web/app.js previewSeedActor/onMounted/loadAdmins",
      "expected": "no-actor only after a successful assignments load proves the selected role has no assigned actors; while /api/admins is loading or errored, do not claim role is unassigned; re-seed after load.",
      "actual": "previewSeedActor treats the initial admins=[] as known (assignmentsKnown = !!this.admins && !this.adminsError) and sets noActor=true before /api/admins resolves. loadAdmins completion does not call previewSeedActor, so the false 'Роль не назначена' persists; run stays disabled. Browser Use fresh load: aside admin назначено: 1, preview.noActor=true, actor select empty, message after 2s; options later contain Audit.",
      "repro": "Open #/access/roles against local stand with delayed /api/admins, click Fактические гейты before the admins response, wait; role admin is assigned (aside показывает назначено: 1), but preview says not assigned and button disabled; changing role/scope is needed to recover.",
      "fix": "Track adminsLoading/adminsLoaded (or admins===null) and only evaluate noActor after success; call previewSeedActor after loadAdmins; guard against stale noActor. Add node/e2e delayed-admins case.",
      "same_previous_finding": false,
      "disposition": "IN_SCOPE blocking"
    }
  ],
  "nonblocking_c2_history": [
    {
      "id": "C2-R1-4",
      "severity": "medium",
      "status": "open",
      "source": "contract 6.3 actor selector: non-admin sees only self",
      "expected": "Non-admin actor select contains only self; manual ID and admins/chat grants only global admin.",
      "actual": "previewActorOptions appends previewRoleActors unconditionally, so a custom section.access non-admin sees admins of selected role as options. Backend returns 403 delegated_requires_global_admin; /api/admins is already readable by section.access roles, so no escalation/new leak, but contract/least-privilege deviation.",
      "fix": "Gate previewRoleActors on isGlobalAdmin; keep only self for non-admin.",
      "same_previous_finding": false,
      "disposition": "IN_SCOPE nonblocking"
    },
    {
      "id": "C2-R1-5",
      "severity": "low",
      "status": "open",
      "source": "contract 6.3 layer source and chat grant added_by/created_at",
      "expected": "Layer card displays layer.source; source block shows chat grant added_by/created_at.",
      "actual": "API returns layer.source and admins endpoint returns added_by/created_at, but HTML renders only label/decision/reason/required/matched/guard/consumers; chatAdmins used only for actor options.",
      "fix": "Render layer.source and chat grant provenance; add node assertion.",
      "same_previous_finding": false,
      "disposition": "IN_SCOPE nonblocking"
    },
    {
      "id": "C2-R1-6",
      "severity": "low",
      "status": "open",
      "source": "contract 4.4/4.5 reason honesty",
      "expected": "A layer that permits chat access for global moderator/custom rank>=2 should not report no_match.",
      "actual": "In _param_key_layers chat view access_reason is global_admin_rank/dm_owner/role_chat/no_match; global moderator without chat grant has chat_channel=True via rank>=2 but reason=no_match. Decision still allowed.",
      "fix": "Map rank>=2 to positive moderator reason when can_access_chat true.",
      "same_previous_finding": false,
      "disposition": "IN_SCOPE nonblocking"
    }
  ],
  "rows_c2_history": {
    "MAC-S8-520": "PENDING (do not VERIFIED): effective core tests/UI pass for covered actors, but key/section/stale findings invalidate acceptance; re-review after fix",
    "MAC-S8-PREV-01": "PENDING: allowed/denied/mixed/no-leak basics pass; path guard/consumers, key semantics and no-actor load need correction",
    "MAC-S8-523": "PENDING C3 - unchanged; no map edit",
    "MAC-S8-505": "PENDING C3 audit - unchanged; no map edit",
    "MAC-S8-522": "C1 read part remains VERIFIED; C2 read evidence does not downgrade; reset is C3",
    "MAC-AC-13": "VERIFIED - not downgraded; preview caveat remains valid but requires corrected C2 evidence",
    "BL-M4C-PREVIEW-FAILOPEN": "strict part closed by C2a after fixes; do not reopen C1 row"
  },
  "release_c2_history": "NEEDS_FIXES - do not deploy or mark C2 VERIFIED. Correct the four blocking findings on the same candidate, re-run targeted Python/node/e2e (101, key non-secret/hidden, stale-delay, no-actor load, C1/C2 e2e, B1/B2/B3) and re-review only changed seams. Production preflight for custom section.access remains deploy-stage; live non-global TMA session is RFL, not owner QA; C3 ACL-hardening/revision/audit stay separate.",
  "security_conclusion_c2_history": "No privilege escalation or write-path addition found: write decorators remain 9, routes.py/deps.py/permissions.py/pg_db.py/param_catalog.py/config_cache.py byte-identical, no DDL/schema change, no second ACL/store, strict reads 503 instead of false deny, delegated preview global-admin-only, DM owner-only, sentinel no-leak tests pass. The blocking findings are correctness/honesty defects of key read-model, section guard/consumers, stale in-flight UI result, and an initial no-actor race, not actual permission/data mutation. C2 remains read-only but is not yet trustworthy as a guard diagnostic.",
  "blocking": [],
  "nonblocking": [],
  "rows": {
    "MAC-S8-520": "PENDING deploy/live-data binding; C2 code acceptance now passes",
    "MAC-S8-PREV-01": "PENDING deploy/live-data binding; preview blockers closed",
    "MAC-S8-523": "PENDING C3 (recheck/save)",
    "MAC-S8-505": "PENDING C3 (durable audit/who changed)",
    "MAC-S8-522": "C1 read VERIFIED remains; no downgrade",
    "MAC-AC-13": "VERIFIED; not downgraded",
    "BL-M4C-PREVIEW-FAILOPEN": "closed; strict/503 part remains closed"
  },
  "release": "APPROVED_FOR_RELEASE_PREPARATION - C2 engineering acceptance satisfied; see addendum_c4. 2.58.232 may be prepared. Release assembly, version bump, production preflight, deployed-byte binding and live-data checks remain deploy-stage; no VERIFIED claim; live non-global TMA is RFL, not owner QA.",
  "security_conclusion": "C2 c4 is read-only and approved for release preparation: no new write route, DDL, second ACL/store or permission weakening; section coverage/chat-scope/consumer corrections are read-model/UI-honesty fixes verified against deps and config behavior. Historical c2/c3 findings remain in *_c2_history and addendum_c3."
}
