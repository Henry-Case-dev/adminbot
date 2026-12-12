# VIRTUAL-SEMANTIC-01 — real-LLM semantic acceptance on the virtual populated chat

**Verdict: PASS** (paid and free variants).

- Candidate commit (tests/support/driver): `4d7194319988296ae8f71a4c04677ad859ccb358`
- Product commit on the live host (`/var/www/admin_bot`): `c8465e442149cbce4c296f84bbc2d05045f873b5`
- Model (effective product ConfigCache): provider `nano-gpt.com`, model
  `deepseek/deepseek-v4.1-flash-1017-uncensored`
- Host: production VPS `192.255.209.205`, isolated temp DB under `/tmp`; the
  production checkout was not modified and nothing was sent to real Telegram.

The scenario is the real product path on the restored virtual populated chat:
natural participant message → real aiogram Dispatcher → Direct Chat L1 planner
→ `ShopModerationIntake` → server target/price resolution → real checkout card
→ real `sp:ix` cancel callback → durable session state.  Only Telegram
transport/state, the fresh empty chat history and (in deterministic tests) the
external model response are simulated.  No canned intent, phrase table or
second classifier is used.

## Runs

| Run | Timestamps (UTC) | Price | Checks | Result | Report |
|---|---|---|---|---|---|
| `paid/` | 02:00:22–02:00:46 | 75 ⭐ | 22 / 22 | PASS | `paid/REPORT.md` |
| `free/` | 02:00:49–02:00:58 | 0 ⭐ | 11 / 11 | PASS | `free/REPORT.md` |

Each run directory contains `transcript.json` (participants, actual event
timeline with virtual/recorded times, replies, resulting session/target/term/
price/cancel, checks), `REPORT.md` and a replay in the existing
`virtual_telegram_log` format (`replay/<run_id>/events.jsonl`,
`final_state.json`, `timeline.md`).

### Paid properties (all PASS)

- primary preview exists; target `5005`; term `120 s`; price `75 ⭐`; paid.
- alternative phrasing preview exists; target `6003`; term `600 s`; price `75`.
- ambiguous indeclinable display name («Тони», two real participants) returns
  an honest `target_ambiguous` clarification and creates no order.
- the rendered cancel button cancels the primary session: state `cancelled`,
  `0` orders, `0` invoices, ledger balance `0`.

### Free properties (all PASS)

- same primary phrase with configured price `0`: preview is `free=True`,
  `price_xtr=0`, confirm label is the free one.
- cancel keeps `0` orders, `0` invoices, `0` balance.

## Exact commands (sanitized)

The product `.env` was loaded only inside the remote Python process via
`ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env` (`python-dotenv`); it was
never sourced or echoed by a shell.  Effective model/key/limits were read from
the product `ConfigCache` read path (`_load_all`, no DDL/seeds, no writes).

```bash
# paid
cd /tmp/vsem-run
ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
PYTHONPATH=/tmp/vsem-run:/var/www/admin_bot \
/var/www/admin_bot/venv/bin/python /tmp/vsem-run/run_virtual_semantic.py \
  --evidence-dir /tmp/vsem-run/evidence-paid \
  --commit 4d7194319988296ae8f71a4c04677ad859ccb358 \
  --product-commit c8465e442149cbce4c296f84bbc2d05045f873b5 \
  --product-root /var/www/admin_bot --price 75 --timeout 800

# free
... --evidence-dir /tmp/vsem-run/evidence-free --price 0 \
    --case primary --case cancel --timeout 800
```

## Deterministic engineering check (no keys)

`tests/test_virtual_semantic_harness.py` — 3 passed, 1 live test skipped:

- full scripted-model scenario through the real Dispatcher/L1/intake/panel,
  including target/term/price/free, ambiguity and cancel-without-charge;
- free-price zero-charge variant;
- negative control: an ordinary L1 plan produces a FAIL verdict (the checks are
  not tautological).

Adjacent virtual-stand / vote suites: 84 passed, 1 skipped (no regressions).
The live test `tests/test_virtual_semantic_live.py` is skipped unless
`ADMINBOT_VIRTUAL_SEMANTIC_LIVE=1`.

## Honest notes / residual gaps

- First live attempt used the `.env` LLM key directly and received HTTP 401
  from both primary and fallback providers.  The effective product key lives in
  PostgreSQL `bot_settings`; the driver was corrected to read the product
  `ConfigCache` read path (no writes) and the re-run passed.  The failed
  attempt is not presented as a pass.
- Target cases use `@username` mentions because the product resolves exact
  identity keys (display names/aliases are matched case-insensitively, not
  morphologically).  Inflected display names like «Лёху» are not resolved by
  design; the ambiguity case uses an indeclinable display name («Тони») to
  exercise real ambiguity.
- Cancellation is the real rendered `sp:ix` panel button (the product's preview
  cancel) rather than a natural-language “отмени” phrase; a natural phrase
  cancels an already delivered active service, which this preview scenario does
  not create.  The no-charge property is independently checked via orders,
  invoices and ledger balance.
- The isolated chat starts with an empty memory/history source (fresh temp DB);
  the moderation request is self-contained, so no history is needed for this
  property.
- No secret, `.env` value, cookie or token is contained in this evidence.
