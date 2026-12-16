# RESULTS — LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01

**Exact product candidate:** `905eb294deb0429d3cd2e006e5295bd330484021`
(tree `5b58214a23afcc859b9aff5f50c1f8960d8a4674`, merge `aea7d367` into
`release/2.58.352-lp`; contains `18b39bb3` P0D restore, `38c24c2a` T01,
`d04d56a4` F01, Law 14 `AGENTS.md`).
**Worktree/branch:** `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01`
/ `evidence/lp-combined-p0d-law14-visual-recheck`.
**Product diff vs `905eb294d` outside evidence package:** empty.
**Surface:** local isolated real-candidate Telegram populated simulator +
existing read-only `virtual_sim_viewer`; external LLM/Telegram boundaries
simulated; **not official Telegram, not production**.

## Check totals

| Область | Checks | PASS | FAIL | Runs | PNG |
|---|---:|---:|---:|---:|---:|
| Populated Telegram simulator (main outage/fallback/recovery) | 41 | 41 | 0 | 1 | — |
| Populated simulator (equal independent random choices) | 16 | 16 | 0 | 1 | — |
| Populated simulator (P0D delivery dedup/diagnostics) | 10 | 10 | 0 | 1 | — |
| Playwright Chromium rendered viewer (desktop 1280×900, mobile 360×1024) | 84 | 84 | 0 | 3 HTML × 2 | 6 |
| Independent MCP Browser Use own Chromium (desktop 1440×900, mobile 390×844) | 90 | 90 | 0 | 3 HTML × 2 | 6 |
| **Visual/scenario total** | **241** | **241** | **0** | **3** | **12** |
| Focused pytest general suite (15 files, see note) | 417 | 416 | 1 | — | — |
| P0D dedicated pytest | 4 | 4 | 0 | — | — |
| Schema pytest (`test_lp_combined_integration_01.py`) | 2 | 2 | 0 | — | — |
| `test_direct_chat.py` alone | 164 | 164 | 0 | — | — |
| `TestChatLock::test_lock_wait_timeout_sends_busy_phrase` isolated | 1 | 1 | 0 | — | — |
| Identity smoke / Law 14 audit | PASS | — | — | — | — |

`page_errors=0`, `console_errors=0` in both rendered drivers; no document or
transcript overflow, no clipped/out-of-bounds buttons, readable button
labels/titles (the only button is the active-vote control in main scenario;
checked geometry/font height, no overflow).

Playwright log: `checks/playwright-viewer.txt` (84/84 ALL_CHECKS_PASS);
Browser Use log: `checks/browseruse-viewer.txt` (90/90 ALL_CHECKS_PASS);
JSON: `json/playwright_viewer_checks.json`,
`json/browseruse_viewer_checks.json`. Rendered pages:
`raw/render/*.html`; screenshots: `png/` (12 files).

### Focused pytest note (honest flake separation)

The exact 15-file focused command from `p0d-personality-restore-01/TESTS.md`
returned **416 passed, 1 failed** in `checks/pytest-focused.txt` (and the same
in first attempt `checks/pytest-focused-attempt1-parallel-load.txt`):
`tests/test_direct_chat.py::TestChatLock::test_lock_wait_timeout_sends_busy_phrase`
(`assert bot2.send_message.await_count == 1`, 0 observed after `asyncio.sleep(0.2)`).
The test file hash `be3ae214...` is identical to the approved P0D restore
`18b39bb3`; `tests/test_direct_chat.py` alone passes **164/164**
(`checks/pytest-direct-chat-only.txt`) and the named test passes isolated
(`checks/pytest-chatlock-isolated.txt`, 1 passed; also two isolated repeats).
This is a timing/order-sensitive test-harness flake when P0D simulation file
precedes direct-chat tests, unrelated to Law 14 or the fallback code; full
suite evidence is reported as-is, not hidden.

## Verbatim fallback proof

1. **Authorial pool unchanged.** `services/smartmodule_phrases.py` SHA256
   `3ad407dd0288646ecf49be00b8f430bf6204a013deb823dca0dff75d87097119`
   (identical to pre-P0D `960994a0` reference; personality files
   `smartmodule_phrases.py`, `bot_persona.py`, `mca_expression.py`,
   `style_policy.py` have empty diff vs `960994a0`). Exact tuple:

   ```python
   CHAT_ERROR_PHRASES = (
       "мои мозги расплавились от твоего бреда",
       "внутренняя ошибка базы, иди нахуй",
       "я подавился токенами, попробуй позже",
   )
   ```

   The neutral `CHAT_LLM_DOWN_PHRASES` has 4 phrases and is disjoint.
2. **Source contract.** `services/direct_chat_service.py` `_deliver_error_fallback`
   contains `phrase = random.choice(CHAT_ERROR_PHRASES)`; both error branches
   call it (`kind="llm_error"` and `kind="unexpected_error"`); no
   `random.choice(CHAT_LLM_DOWN_PHRASES)` in that fallback; no anti-repeat,
   rotation, cooldown, filter or unique-phrase tokens. `CHAT_LLM_DOWN_PHRASES`
   remains only in the pre-existing CB OPEN branch
   (`checks/source_contract.txt`, `checks/law14_audit.txt`).
3. **Real runtime on populated simulator** (`checks/law14_scenarios.txt`,
   `json/telegram_fallback_main.json`):
   - random boundary observed 2 calls with `CHAT_ERROR_PHRASES`, 0 calls with
     `CHAT_LLM_DOWN_PHRASES`;
   - delivered fallback messages: `внутренняя ошибка базы, иди нахуй` and
     `я подавился токенами, попробуй позже` (both in `CHAT_ERROR_PHRASES`,
     neither in `CHAT_LLM_DOWN_PHRASES`);
   - reply targets `5101` (Оля, trace `source_author_id=11`) and `5102`
     (Лиля, trace `source_author_id=12`, reply parent `1003` bot author `42`);
     no keyboard;
   - duplicate sequential update added 0 messages and 0 fallback events;
   - 2 successful `direct_fallback_delivery` events with actual
     `tg_message_id=1003/1004`, `fallback_kind=llm_error`, phrase digest and
     length, non-empty distinct trace ids, no raw text; Writer/delivery events
     `skipped`; fallback not in `mca_bot_outputs`;
   - after recovery, normal Writer reply `Да, снова на связи, всё в порядке.`;
     active vote remained open/unchanged.
4. **Equal independent random choices allowed**
   (`json/telegram_law14_equal_choice.json`): controlled at the random.choice
   boundary to return `"мои мозги расплавились от твоего бреда"` for two
   independent turns (messages 5301/5302 by Оля/Лиля). Both turns delivered
   the exact same phrase (message ids 1001/1002, replies to 5301/5302), two
   successful fallback events, no suppression/filter/rotation/cooldown,
   neutral pool unused. This is a controlled randomness boundary, not a
   product edit.
5. **Technical P0D dedup/diagnostics preserved**
   (`json/telegram_fallback_technical.json`): concurrent duplicate update
   produced 1 reply / 1 Writer call and `DIRECT_UPDATE_DEDUP_HIT`; post-send
   RuntimeError and LLMError produced 1 normal reply each with no second
   emergency message and 0 `direct_fallback_delivery` events.

## Identity / audit

- `checks/identity_smoke.txt`: `2.58.352`, migration max `65`, shop schema
  `56`, factory `1ade908a92cc`, `seal_integrity {}`, audit `401/96/94/2/0`,
  exact authorial pool, `IMPORT_OK`.
- `checks/law14_audit.txt` / `json/law14_audit.json`: `VERDICT=PASS`; active
  tests expect `CHAT_ERROR_PHRASES` for generation error and exclude
  `CHAT_LLM_DOWN_PHRASES`; neutral-pool assertions in direct-chat tests all
  belong to pre-existing CB OPEN/HALF_OPEN branches; no neutral-only acceptance
  requirement matches in active `tests/`, `docs/`, `README.md`.
- `checks/identity_git.txt`: candidate HEAD/tree, ancestry of `18b39bb3`,
  `38c24c2a`, `d04d56a4`; empty product diff vs candidate outside new
  evidence; key file hashes.
- `checks/diff_check.txt`: `git diff --check` exit 0.
