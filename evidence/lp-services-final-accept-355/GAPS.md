# GAPS — LP-FINAL-ACCEPT-355-RECHECK-01

1. **Live Telegram gateway unavailable:** `gateway_cli --mode local status`
   exit 5, `network_unavailable`/`runner_unreachable`
   (`live/telegram-gateway-status.txt`). Official Telegram client, live
   messages/keyboards, real profile `setMyProfilePhoto`, live Stars/refunds and
   «Тестовая» actions not exercised; no production mutation or owner QA.
2. **Real external image provider not called (§5.1):** image probe and tests
   simulate only external provider/Telegram/Stars boundary; real paid provider
   compatibility/quality and real image bytes are platform/provider gap.
   New paid LLM/image calls this task: **0**.
3. **Exact-2.58.355 real-model/visual re-run not performed:** unchanged
   contract files reuse prior exact-2.58.354 real-model and visual evidence
   (`shop-exec-personality-final-60235` 84/84+11/11,
   `shop-natural-purchase-01` 27/27, combined 8/8+71/71, F-01 6/6+4/4,
   Web/MiniApp 2092/2092, T01 1974/1974, P0D/Law14 241/241). Exact 2.58.355
   changed only `handlers/shop_panel.py` offload and `sqlite_write_gate.py`
   fail-fast; fresh probes 26+10 and focused tests 619+9 cover affected paths.
   Official rendered/client checks remain live/platform gap; no c140/355
   visual re-render was run.
4. **Production PostgreSQL overlay/persona live path:** read-only counts only
   (`bot_settings 589`, `chat_profiles 4/4 with params`,
   `param_permissions 1`, max updated 12:53:14Z); no production PG
   mutation/overlay write path exercised. This is a post-recovery operational
   check, not a functional defect found.
5. **Known test/harness drift, not product defects:**
   - `tests/test_commercial_path_law13_e2e.py::test_b_paid_kick_through_shop_panel`
     — pre-existing stale copy assertion; previously reproduced on 7eecf718.
   - The two old law13 expectations d/k were intentionally changed by
     2.58.354 systemic/hotfix absent-target/deferred contract; replacement
     exact tests passed in prior 2.58.354 package. On 2.58.355 these files are
     unchanged; 158 moderation-focused and 130 affected smoke passed.
   - `tests/test_owner_free_stale_offer_01.py::test_legacy_shop_buy_free_error_texts`
     — pre-existing stale fake-catalog stub; unchanged.
   - `tests/test_round1025_f8_registry.py` 9 known base-identical failures
     (20 passed) due historical catalog/screen-map drift; not introduced or
     weakened by 2.58.355 hotfix.
6. **O-01 LOW residual:** pre-existing 320px active tab partially offscreen in
   horizontally scrollable strip; outside write-gate hotfix and unchanged.
7. **Production mutations:** none by this evidence pass. Backup `integrity_check`
   is the manifest value from the fresh creation at 14:20:32Z; independently
   recomputed full SHA-256/size and manifest status were verified read-only.
   `plans/workflow.db`, AGENTS, product/tests/version and production untouched;
   workflow task not marked; no final approval.
