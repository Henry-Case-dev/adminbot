# LP-PERSONALITY-OVERRIDE-BEHAVIOR-01 — real-model acceptance

Candidate: `e4cf25fd721807e9c597da7d0e802ab2f4835963` (branch `fix/2.58.364-release`).
Run: `2026-12-17T20:25:55Z`, simulator `vtsim-20261217T202321Z-lp-personality-override-behavior-a8a782`.
Verdict: **PASS** (81/81 checks).

## Environment and method

- Isolated temporary PostgreSQL database created on the production server via
  the product database user, seeded read-only with production `bot_settings`,
  `bot_roles`, `bot_admins` (no production table writes; temp DB dropped by
  the runner in `finally`).
- Populated simulator (`tests/support/virtual_semantic`) with real Dispatcher,
  handlers, shop panel/session, canonical `ChatParamsPersonalityStore` and
  worker; no effective-personality resolver or storage monkeypatching.
- Real configured L1/Writer model (`deepseek/deepseek-v4.1-flash-1017-uncensored`
  via nano-gpt) for every dialogue turn.
- Purchases completed through the real shop flow: plain chat message →
  description → confirmation card → duration → panel confirm → worker effect →
  canonical `shop.personality` overlay.
- Cancellation through the real shop panel active-services button, followed by
  a restored dialogue turn.
- Three contrastive personas (`calm`, `active`, `blunt`), each with three
  neutral dialogue prompts (greeting, annoyance at lateness, hard day), plus
  baseline before and restored dialogue after each cancellation.

## Verified behavior

- Baseline: old permanent rule, Expression layer/contract and style hint present
  in Writer payload; no temporary text (`temp_count_system=0`), L1 profile not
  temporary.
- Active temporary persona: canonical overlay written and readable; resolver
  source `temporary` and text matches stored confirmed description; Writer
  system contains temporary Core exactly once; old permanent rule, Expression,
  Expression final contract, style hint and Speech_Base absent; manifest marks
  `core` temporary and skips `self_model_traits`, `expression`, `humor_craft`,
  `style_policy_hint` with `replaced_by_temporary_personality`; L1 profile has
  temporary source and no old rule.
- Actual replies differ as described (calm restrained/slow, active emotional
  with emoji/questions, blunt caps single sentence); baseline replies include
  old blunt/profane style.
- Cancel: canonical overlay cleared, session not live, resolver returns to
  permanent Core, restored Writer payload again has old rule/Expression/style
  hint and zero temporary text.

## Artifacts

- `report.json` — full structured evidence: checks, stored normalized
  descriptions, payload scans, manifest layers, cancel results, prompts and
  turn replies.
- `viewer-timeline.md` — human-readable simulator timeline of messages, button
  actions, checks and outcomes.
- `viewer-summary.json`, `viewer-run.json` — simulator run metadata.
- Runner: `../scripts/run_acceptance.py`.

Reproduce (on the isolated product server snapshot, never production writes):

```bash
ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
ADMINBOT_VIRTUAL_SIM_ROOT=<viewer-dir> \
PYTHONPATH=<candidate-snapshot> \
/var/www/admin_bot/venv/bin/python \
  evidence/lp-personality-override-behavior-01/scripts/run_acceptance.py \
  --commit e4cf25fd721807e9c597da7d0e802ab2f4835963 \
  --output <report.json> --work-dir <dir>
```
