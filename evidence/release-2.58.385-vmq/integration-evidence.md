# VMQ integration into production 2.58.384 base (`release/2.58.385-vmq`)

## Identity

- **Production base:** `02f97bee4434edf73187a90f573c927cec162b73` (2.58.384 evidence HEAD; deployed runtime `38c4ecb0`; includes combined audit 23.12, Action Router addendum, updated owner `AGENTS.md`, R06 2.58.382, VMQ Q-02/Q-03/QAN consumer influence 2.58.384)
- **Reviewed VMQ candidate:** `61376bbcc482e274ecf86bbd5037af282d45440b` (`feature/vmq-onto-01-next`; product `704e394164fc824799d48f92dd6f2f5db5cee46c`; Q-05 dedicated IBM bit pool/claims and Q-06 direct-path purity/replay/source_kind)
- **Merge commit:** `d7dc027f5759df7bcbc46a3835981a2ef4ad3ce0`
- **Tree:** `13cb7f7d4ff098e11f3feb8fc58744bb5645a371` (equals reviewed candidate tree)
- **Branch:** `release/2.58.385-vmq`
- **Scope:** integration only. No version bump, deploy, production writes, real IBM/QPU/paid/network calls, secrets, prompt/personality/Style/settings/PERMsoc changes, or other worktrees.

## Conflicts and semantic resolution

`git merge --no-ff --no-commit 61376bbcc` auto-merged with **no textual conflicts**; the candidate is a direct descendant of the same 2.58.384 base, so the merge tree is identical to the reviewed candidate tree. Staged delta is limited to:

- `services/database.py` — additive migration **v67** `ibm_bit_pool_v67` (owner DDL from `mca_random_source`; no existing table/row rewritten, existing readers preserved);
- `services/mca_random_source.py` — separate `mca_ibm_bit_pool` / `mca_ibm_bit_claims`, atomic full bit-range claims/rollback/recovery/late_to_pool, `source_kind` separation, pool snapshot;
- `services/status_service.py` — additive `source_kind`/`ibm_pool`/provider pool counters pass-through;
- `tests/test_vmq_q05_q06_ibm_pool.py` — new 8-test Q-05/Q-06 suite;
- `tests/test_lp_combined_integration_01.py` — additive v67 expectation update preserving v65/v66 assertions;
- VMQ map/evidence artifacts under `plans/features/vmq-onto-01/`.

Preserved semantic contracts: combined audit 23.12 (addressee/unmute/private/event ingress/directives/moderation/chat_links/Action Router), R06 2.58.382, delivered VMQ Q-02/Q-03/QAN influence and existing provider/status surfaces are unchanged by the candidate. `AGENTS.md`, `config/settings.py`, prompts/personality/Style/PERMsoc and web/UI/JS files are not modified. No second runtime/planner/catalog/payment or example fitting added.

## Combined checks (actual results in merge worktree at `d7dc027f5`)

| Check | Result |
|---|---|
| New Q-05/Q-06 suite `tests/test_vmq_q05_q06_ibm_pool.py` | **8 passed** |
| Focused affected VMQ/QRNG/MCA-10a/status/QND suite (27 files) | **490 passed, 7 failed** — all 7 are pre-existing base baseline classes (p1 migration hardcoded max step 48 ×2, stale status/catalog fixtures ×4, pinned reason-code count ×1); candidate-induced **0** |
| Combined audit 23.12 (10 files incl. rendered `test_chat_links_ui_e2e.py`) | **358 passed** |
| R06 focused 15 files | **614 passed** |
| R06 simulator matrix (`run_r06_sim.py`, 73 IDs) | **231/231 passed, 0 failed** |
| R06 baseline compare (`baseline_compare.py`) | **7 fixed, 0 candidate failures** |
| Smoke (status/QND/R05B/QRNG/shop/selfdiag/P0 prompts; 20 files) | **338 passed** |
| Migration v66→v67 idempotence probe (rewind new tables/book/version to 66, retain existing `mca_random_batches` row) | **ok=true**: version 67 after upgrade, second `initialize()` no-op, one book row `(67, ibm_bit_pool_v67)`, tables `mca_ibm_bit_claims`/`mca_ibm_bit_pool`, legacy batch preserved (`reserved_upto=1`) |
| `tests/test_lp_combined_integration_01.py` + `tests/test_ur_c_sched.py` | **17 passed** (v65/v66/v67 additive migration path verified) |
| JS / node | `node --check web/app.js` OK; 7 focused QRNG/R04-04 JS tests passed |
| Compile / diff | `py_compile` changed modules/test/probe OK; `git diff --cached --check` and `git diff --check` clean |

Pre-existing baseline failures are recorded honestly and reproduce unchanged from the 2.58.384 base; no new failure class was introduced by the merge. R06 matrix/baseline run against controlled simulation/real handlers with external model/clock boundaries simulated only.

## Residual / handoff

- No deploy, production writes, version bump, real Telegram/bot messages, real Stars/paid generation, real IBM/QPU calls or live product LLM executed. No real credentials/secrets accessed.
- No UI/JS files changed in this merge; rendered chat-links suite passed. Visual gate not applicable (pure backend + additive status payload).
- Q-05/Q-06 remain **REVIEW** in the VMQ map pending live/preprod/provider independent evidence and independent review of the delivered release; real IBM credentials/QPU (Q-04/QM-08) remain `blocked_external`; R06 behavioral evaluation remains `blocked_no_product_llm`; `slice-graph.json` remains absent (unchanged).
- This integration commit/evidence is ready for release orchestration/finish by Orchestrator. No deploy/version/finish performed here.
