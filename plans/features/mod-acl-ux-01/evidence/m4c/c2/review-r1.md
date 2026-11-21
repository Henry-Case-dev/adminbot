{
  "artifact": "MOD-ACL-UX-01 M4C C2 - independent review r1",
  "date": "2026-11-22",
  "verdict": "NEEDS_FIXES",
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
  "blocking": [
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
  "nonblocking": [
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
  "security_conclusion": "No privilege escalation or write-path addition found: write decorators remain 9, routes.py/deps.py/permissions.py/pg_db.py/param_catalog.py/config_cache.py byte-identical, no DDL/schema change, no second ACL/store, strict reads 503 instead of false deny, delegated preview global-admin-only, DM owner-only, sentinel no-leak tests pass. The blocking findings are correctness/honesty defects of key read-model, section guard/consumers, stale in-flight UI result, and an initial no-actor race, not actual permission/data mutation. C2 remains read-only but is not yet trustworthy as a guard diagnostic.",
  "rows": {
    "MAC-S8-520": "PENDING (do not VERIFIED): effective core tests/UI pass for covered actors, but key/section/stale findings invalidate acceptance; re-review after fix",
    "MAC-S8-PREV-01": "PENDING: allowed/denied/mixed/no-leak basics pass; path guard/consumers, key semantics and no-actor load need correction",
    "MAC-S8-523": "PENDING C3 - unchanged; no map edit",
    "MAC-S8-505": "PENDING C3 audit - unchanged; no map edit",
    "MAC-S8-522": "C1 read part remains VERIFIED; C2 read evidence does not downgrade; reset is C3",
    "MAC-AC-13": "VERIFIED - not downgraded; preview caveat remains valid but requires corrected C2 evidence",
    "BL-M4C-PREVIEW-FAILOPEN": "strict part closed by C2a after fixes; do not reopen C1 row"
  },
  "release": "NEEDS_FIXES - do not deploy or mark C2 VERIFIED. Correct the four blocking findings on the same candidate, re-run targeted Python/node/e2e (101, key non-secret/hidden, stale-delay, no-actor load, C1/C2 e2e, B1/B2/B3) and re-review only changed seams. Production preflight for custom section.access remains deploy-stage; live non-global TMA session is RFL, not owner QA; C3 ACL-hardening/revision/audit stay separate.",
  "limitations": [
    "Browser Use and Playwright used local deterministic stand with API stubs/TMA_STUB, not live TMA or production PostgreSQL; visual/layout proof valid for candidate bytes, production semantics not claimed.",
    "Mutation RED/GREEN not independently re-run by Reviewer (requires temporary product edits); evidence file inspected; this is not proof for open findings.",
    "Full node sweep includes new C2 test (base 131; candidate 132); 3 failures are same pre-existing files reproduced on base.",
    "No SSH/deploy/LLM/owner QA; progress_scope.json and workflow_state.md not changed."
  ]
}
