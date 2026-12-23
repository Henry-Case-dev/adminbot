# VMQ integration into production 2.58.383 base (`release/2.58.384-vmq`)

## Identity

- **Production base:** `49bd97fcea332f11948b9af910ba0f5195e8f4e4` (2.58.383 evidence; deployed runtime `34cbf1fe1`, includes combined audit 23.12, Action Router addendum, updated owner `AGENTS.md`, R06 2.58.382)
- **Reviewed VMQ candidate:** `797786ef802b6d500e7be3f1091fdfd5ea95f9dd` (`feature/vmq-onto-01-continuation`; code `deb5874d3`; includes Q-02/Q-03 truthful fallback/demand events and QAN consumer influence I-01..I-06/Q-09 fixes)
- **Merge commit:** `37b9e0035536aebc9eb18775ace5abe8ccb16421`
- **Tree:** `892cd2358c03e93334a51db038cb3c6033a9c920`
- **Branch:** `release/2.58.384-vmq`
- **Scope:** integration only. No version bump, deploy, production writes, real IBM/QPU/QAN/paid calls, secrets, prompt/personality/Style/settings/PERMsoc changes, or other worktrees.

## Conflicts and semantic resolution

No textual Git conflicts occurred (`git merge --no-ff --no-commit 797786ef8` auto-merged); staged change set is the VMQ product/test/evidence delta over base. Semantic intersections were checked and both sides preserved:

- `services/direct_chat_service.py` — combined audit 23.12 changes (addressee/unmute/private/event ingress/directives/moderation/Action Router seams) remain; VMQ `handle_initiative` influence trace hooks (`baseline`/`chosen`, decision stage, published event only after real send/ledger) merged cleanly. Combined audit **358 passed**, R06 focused **614 passed**, VMQ targeted **131 passed**.
- `services/nostalgia_worker.py`, `services/meme_initiative.py`, `services/mca_exploration.py`, `services/dream_worker.py`, `services/mca_dream_history.py`, `services/mca_episodes.py`, `services/status_service.py` — base combined/R06 state preserved with VMQ consumer-influence and truthful archive persistence changes applied; no duplicate runtime/planner/catalog/payment/provider/event mechanism.
- `AGENTS.md` — unchanged from production base (updated owner architecture principles preserved).
- No web/UI/JS files changed by this merge; combined rendered `test_chat_links_ui_e2e.py` passed in the combined audit run.
- Schema/versions/catalog/prompt boundaries unchanged: `config/settings.py` untouched (still 2.58.383); no schema migration or owner prompt/settings changes.

## Combined checks (actual results on merge commit `37b9e0035`)

| Check | Result |
|---|---|
| VMQ `tests/test_vmq_q1_consumer_influence.py` (incl. no-change/round-3 follow-up) | **14 passed** |
| VMQ Q-02/Q-03 + targeted historical set (9 files: new Q1 file, MCA-10b block a–d, nostalgia direction, status, QND event/publication) | **131 passed** |
| Combined audit 23.12 suite (10 files incl. rendered `test_chat_links_ui_e2e.py`, desktop/mobile) | **358 passed** |
| R06 closure focused suite (15 files) | **614 passed** |
| R06 simulator matrix (`run_r06_sim.py`, 73 IDs) | **231/231 passed, 0 failed** |
| R06 baseline probes (`baseline_compare.py`) | **7 fixed, 0 candidate failures** |
| Tool canon reviewer 21-file set | **854 passed, 6 failed** — same pre-existing baseline failures as production 2.58.383 (3 `Settings 479==478`, 2 download callback, 1 `read_source_code` target claim); candidate-induced **0** |
| Tool canon 27 updated files | **1077 passed, 26 failed** — same 6 baseline + 21 pre-existing extra-file failures recorded on 2.58.383; no canonical count/order/tail assertion failures; candidate-induced **0** |
| P0/R04/R05B/shop/selfdiag/prompt smoke selection (20 files: status, QND, R04-04 QRNG API/matrix, qrng P3/P5/P5b/F01, R05B layout/consumers, shop financial/admin status, selfdiag analytics/AC11, P0 prompts/versioning) | **338 passed, 0 failed** |
| JS / node | `node --check web/app.js` OK; 5 JS tests passed (`admin_ui_r2_corrective_04_cogmap`, `admin_ui_r2_full_migration`, `r04_04_random_ui`, `r05_perf_entry`, `round1037_random_source`) |
| Compile / diff | `py_compile` changed Python modules/tests OK; `git diff --cached --check` and `git diff --check` clean |

Known pre-existing baseline failures are recorded honestly and are identical to those documented for production 2.58.383 (`evidence/release-2.58.383-audit/README.md`); no new failure class was introduced by the merge. R06 matrix and baseline compare ran against controlled simulation/real-route handlers with external model/clock boundaries simulated only.

## Residual / handoff

- No deploy, production writes, version bump, real Telegram/bot messages, real Stars/paid generation, real IBM/QPU calls or live product LLM executed. No real credentials/secrets accessed.
- R06 72-sample behavioral evaluation remains `blocked_no_product_llm` as in 2.58.383.
- VMQ live/preprod consumer evidence (`consumer-*.json`, `same-pool-influence.json`) and real IBM QPU/credentials (Q-04/QM-08) remain external/live residuals; VMQ map rows remain `REVIEW` with counts `14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24 PENDING`; `slice-graph.json` remains absent (unchanged).
- Independent review of VMQ candidate was already PASS; this integration commit is ready for release orchestration/finish. No deploy/version/finish performed here.
