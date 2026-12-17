# LP-PERSONALITY-OVERRIDE-BEHAVIOR-01 — real-model acceptance

Candidate: `9d58adbf5bfad876ab2284ff365ebf9f06d287fa` (branch `fix/2.58.364-release`; includes the earlier P0 candidate `e4cf25fd7` and the review fixes).
Run: `2026-12-17T20:47:04Z`, simulator `vtsim-20261217T204436Z-lp-personality-override-behavior-f6fe59`.
Verdict: **PASS** (89/89 checks).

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
  temporary source and no old rule; functional AI-disclosure wording is
  preserved (`SELF_MODEL_FALSE_BLOCK`, never the legacy absolute block) in
  baseline, active and restored payloads. Note: the real direct Writer payload
  has no `<Speech_Base>` in baseline either (the functional Writer profile
  suppresses it), so the baseline absence is not a discriminating assertion;
  the real suppression is covered deterministically when that layer exists
  (`test_temporary_core_replaces_conflicting_character_layers`).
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
- Runner: `../scripts/run_acceptance.py` at the evidence commit (the runner in
  product commit `e4cf25fd7` is the earlier revision; final normalized-text,
  manifest lookup and disclosure checks are in the later evidence commit).
- Deterministic regressions at the same product commit:
  `tests/test_lp_personality_override_behavior_01.py` (13 tests), including
  chat-temporary + participant behavior composition, AI-disclosure wording for
  K1 ON/OFF, authorial/fallback and lesson filtering.

Reproduce (on the isolated product server snapshot, never production writes):

```bash
ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
ADMINBOT_VIRTUAL_SIM_ROOT=<viewer-dir> \
PYTHONPATH=<candidate-snapshot> \
/var/www/admin_bot/venv/bin/python \
  evidence/lp-personality-override-behavior-01/scripts/run_acceptance.py \
  --commit 9d58adbf5bfad876ab2284ff365ebf9f06d287fa \
  --output <report.json> --work-dir <dir>
```
