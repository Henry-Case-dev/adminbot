# Independent recheck — release-blocking shop notice logical-key fix

**Verdict: PASS for engineering release readiness of this fix/integration.** No blocker found.

- Branch: `release/2.58.379-shop`
- Candidate: `3be32bd009b2198f513083177e34eeba47c1b709`
- Tree: `4b7277fb2095b476bbbff275e8bb0b667f35641f`
- Parent: `4f4681e10866e96722d4fe2eedc99a6e8f23ce49` (prior integration review PASS retained)
- Worktree clean; `HEAD == origin/release/2.58.379-shop`; parent and R06 base `607474712601bcf9208727fae4e7fcc2077e234b` are ancestors.
- Changed files vs parent (`4 files`): `handlers/shop_panel.py`, `plans/features/shop-integrate-2.58.379/evidence/README.md`, `tests/test_shop_private_windows_2026_12_23.py`, `tests/test_shop_ui_backend.py`. No prompts, PERMsoc/plugin, settings, version, or unrelated files changed.
- Read-only review: no product edits, deploy, real Telegram/Stars, secrets, paid calls, or fixes. Only this report and raw logs under `evidence/review-source-inputs-shop/integration-review2/` were written.

## 1. Fix inspection

- `handlers/shop_panel.py::_event_delivery_key(target)` replaces object addresses with stable per-event keys:
  - callback-like target: SHA-256 of callback `id` (or `callback_query_id`) truncated to 24 hex with `q` prefix — deterministic, fixed-length, does not expose the raw callback id;
  - otherwise `message_id` → `m<id>`, `ephemeral_message_id` → `e<id>`, `update_id` → `u<id>`;
  - no transport identity → fresh `n<uuid4 hex>` server nonce.
- `_reply` now builds `notice:<chat_id>:<user_id>:<event_key>`; `send_personal_message` uses `legacy:<chat_id>:<user_id>:<logical_suffix or event_key>`, preserving explicit `logical_suffix` grouping while removing `id(target)`.
- No `id(obj)`/memory-address key remains in target shop paths; grep for `id(message|target|event|callback|...)` across `handlers/shop*.py` and `services/shop*.py` is empty. No hardcoded user/chat/message IDs or test-only branches were added; key logic is generic.
- `tests/test_shop_ui_backend.py::fake_message` now returns monotonically unique `message_id` values (701, 702, …). This models the real Telegram invariant that message ids are unique within a chat. All six uses are separate shop command/buy events; no test relied on a fixed `message_id=700` or on duplicate suppression from identical fake ids. The true-duplicate regression remains explicit in `test_shop_private_windows_2026_12_23.py` and in own probes, so no duplicate test was weakened.

## 2. Own probes

- **`probe_keys.log` — 16/16 PASS**:
  - deterministic/unique `m` keys for distinct message ids and same key for same id; deterministic/unique `e` ephemeral keys and `u` update_id keys; two transport-less events get distinct `n` uuid nonces;
  - callback id hash deterministic, 96-bit format `q<24 hex>`, no raw callback id substring, 2000/2000 distinct callback ids unique, `callback_query_id` fallback works;
  - with module `id` forced to a constant 424242, message/nonce keys remain independent; 20 messages passing through object deletion/GC produce 20 distinct keys;
  - actual `shop_service_cancel.cancel_active_service` repeated 3 times for same chat/user produces `notice:...:m2101`, `m2102`, `m2103`, 3 separate private ephemeral deliveries to buyer, 0 public messages, 0 edits, exact honest no-active notice text, no order/invoice;
  - true duplicate same `message_id=2102` reuses the same logical key, creates no second visible message, and edits the existing buyer ephemeral;
  - `send_personal_message` distinct events produce distinct `legacy:...:m...` deliveries and exact texts; duplicate same message id edits without new visible message; explicit `logical_suffix="same-suffix"` still groups updates to one delivery; same `message_id` across different users or different chats stays isolated with correct recipients and no cross-leak.
- **`probe_p08.log` — 6/6 full P08 passes** (variants O/A/B each pass): five normal passes plus one pass with module `id` forced constant; every variant produces 3 notice deliveries with 3 distinct `notice:...:m...` keys and correct texts (no-active / stopped / already stopped). No P08 failures.

## 3. Tests and evidence

- **Full R06 matrix** (`r06_sim_run1.log`, `r06_sim_run2.log`): **73 IDs / 231 runs / 231 PASS / 0 FAIL** in both independent runs. Deterministic.
- **Focused R06** (`pytest_r06_focused.log`): **26 passed**.
- **Full shop suite** (`pytest_shop_full.log`): **2437 passed, 2 failed** — exactly the same documented historical failures (`test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`, `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout`), matching updated README.
- **Relevant shop suites**:
  - private windows + cancel intent (`pytest_private_cancel.log`): **86 passed** (matches README updated private-window + cancel count; private file includes the new repeated-notice regression);
  - UI backend (`pytest_ui_backend.log`): **33 passed**;
  - panel + votes handlers + natural personality group (`pytest_panel_votes_natural.log`): **76 passed**;
  - private/window-float/lifecycle/cancel/UI backend combined run (`pytest_shop_relevant.log`): **150 passed**.
- **Compile/diff/clean**: AST parse of all 3 changed Python files clean; compileall of changed files OK; `node --check web/app.js` OK; `git diff --check 4f4681e..HEAD` clean; `git status` clean; origin ref matches HEAD.
- **README review**: new release-blocker section accurately describes the root cause, `_event_delivery_key` precedence/nonce/hash, `_reply`/`send_personal_message` replacement, test-double uniqueness fixture, 2437/2 full suite, 86 private+cancel, 33 UI backend, 26 focused R06, 231/231 matrix and P08 repeated passes; owner-audit wording was corrected to “semantically matches; timing float differs”, matching observed behavior. Prior integration-review nonblocking caveats (release-manifest timing flake, P0 label omission of `test_p0_prompts_core.py`, version finalization pending, live Telegram/Stars/ephemeral/real-LLM residuals) remain unchanged and nonblocking.
