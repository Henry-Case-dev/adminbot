# Shop personality payload/lifecycle fix — evidence

- Base candidate: `1f5e45b60fcf712932cd61c6cc161db4b2fa64ed` / tree
  `162d53851a7c5b275bd96dcb76f36b3447269311`
- Task: `SHOP-EXEC-PERSONALITY-TASK-01`
- Scope: `services/shop_personality_session.py`,
  `services/prompt_composer.py`, focused tests/evidence. No handlers, panel,
  calendar, payments, claims, viewer, queue or release edits.

## Defect fixed

The paid overlay was only proven through `resolve_core_ref`; the final Writer
payload and its provenance were not part of the proof. The reader also treated
an overlay without `expires_at` as active forever, and the composer trace
downgraded `source="temporary"` to `source="code"` because `temporary` was not
in the closed provenance set.

Changes:

- `shop_personality_session.build_override` now requires a finite positive
  expiry and stores `source=temporary` / `origin=shop_purchase`; a missing or
  invalid `expires_at` is never an active temporary personality.
- `prompt_composer.resolve_core_ref` carries chat/order/directive/expiry/
  revision/source/origin into `CoreRef`; `PromptManifest.core_lineage` exposes
  the same values for the exact assembled payload (IDs only, no prompt text).
- `temporary` is a first-class trace source, so the core layer no longer
  reports `source=code`.
- Machine profiles still render no Core and expose no temporary lineage.

## Exact payload evidence

`payload.json` is produced by `probe_payload.py` on this candidate:

```bash
UNIFIED_COMPOSER_ENABLED=1 /scratch/oc-abvenv312/bin/python \
  evidence/shop-exec-personality-payload-r4/probe_payload.py \
  --out evidence/shop-exec-personality-payload-r4/payload.json
```

The probe runs the real `PersonalityEffect`, the real
`prompt_composer.compose_speech_system`, and the real
`DirectChatService._l2_write_answer`; only the model provider is a recording
test client at the same `generate(messages)` boundary. It does not call a paid
model or production.

Observed on the candidate:

| Check | Result |
| --- | --- |
| Overlay written through `chat_params.overrides` | present |
| Purchased text in composer system | exactly once |
| Purchased text in real Writer `messages[system]` | exactly once |
| Conflicting base Core in either payload | absent |
| Core trace source | `temporary` |
| Core lineage | chat/order/directive/expiry/revision/source/origin exact |
| Machine stage purchase/base Core | absent / absent |
| Expired overlay | purchase absent, base Core restored |
| Writer message roles | `system`, `user` |

The raw purchased text is a synthetic probe string, not owner Core or user
data. Full system/user text is not stored; hashes and lengths are in
`payload.json`.

## Tests

```text
tests/test_shop_personality_task_effects.py                         39 passed
16 base suites + personality/task (managed_directives, action_grants,
action_control_api, action_runtime_*, shop_core/durable/enablement/image/
ui_backend/union_grants/web)                                       501 passed
prompt/core/evol suites                                            61 passed
three deploy identity files                                        119 passed
compileall changed modules/tests                                   OK
tests.routes_contract --check                                      OK
```

The four new tests are: paid Core in the composer payload with lineage and no
base conflict; the same purchased Core in real `_l2_write_answer` messages;
missing/invalid overlay expiry is inactive; `build_override` rejects a
non-finite/zero term. The union/durable tests only received the existing
`tests/support/grant_clock.py` fixture so their fixed calendar `NOW` does not
expire grants on the real wall clock.

## Not claimed

- No live Telegram/Stars/TMA/browser/SSH/production action.
- No real paid LLM request. The Writer boundary is the real product message
  assembly and the real client call seam, with a recording client.
