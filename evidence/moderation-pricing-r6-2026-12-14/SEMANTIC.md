# Semantic natural-input scenario status

Status: **UNVERIFIED (honest external blocker)**.

What was attempted/checked (no secrets read or printed):

1. Local container product LLM configuration:
   `tests.support.virtual_semantic.has_product_llm()` returned `False`.
   `product_llm_config()` has `base_url` and `model` defaults but no `api_key`.
   `load_product_config_cache()` reported `[pg_db] POSTGRES_DSN пуст —
   PostgreSQL недоступен` (no effective hot settings). No
   `ADMINBOT_SEMANTIC_ENV_FILE` is set and the worktree has no `.env`.
2. Authorized VPS pattern: one short SSH attempt using the provided
   deploy credentials failed authentication with the non-secret error
   `Permission denied, please try again.` It was not retried (AGENTS §7
   fail2ban/cooldown rule). No production command, test or deployment ran.
3. Therefore the natural-language L1/Writer scenario with the real product
   model could not be executed in this container/session. No model result was
   faked or substituted.

Scope of the evidence actually obtained: real panel handler, real
`ShopModerationIntake`, real durable `ShopVoteStore`/SQLite state and real
L1 `relation=edit|continue` routing through `execute_service_request` are
exercised; only the external model JSON (L1/edit intent fixture) and Telegram
transport are simulated. This proves the deterministic provenance/state
contract and the regression tests, not real-model natural-language behaviour.
