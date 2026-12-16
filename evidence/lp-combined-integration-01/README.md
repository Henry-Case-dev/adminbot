# LP-COMBINED-INTEGRATION-01 — combined integration candidate

Собран в `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-INTEGRATION-01`
на ветке `integration/lp-combined-2026-12-15`. Предыдущий незавершённый шаг
сохранён: staged-пакет shop checkout UX и незакоммиченные изменения не
сбрасывались; конфликты разрешены с сохранением всех approved поведений.
Production deploy/restart, production writes, изменения `AGENTS.md` и
`plans/workflow.db` не выполнялись. Версия интеграционного кандидата —
**2.58.351**; release-ветка `release/2.58.353-lp` поднимает `APP_VERSION`
до **2.58.353** (см. `evidence/lp-combined-release-353-01/`; исторический пакет 2.58.352 — `evidence/lp-combined-release-01/`).

| | |
|---|---|
| Base (production-safe universal assembly) | `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48` |
| Product candidate | **`239d43f84ac2464989c8c8cda3bcade3f0c764ae`** |
| Branch | `integration/lp-combined-2026-12-15` |
| APP_VERSION | **2.58.351** (integration candidate; release `2.58.353` — см. `evidence/lp-combined-release-353-01/`) |
| Schema | global `PRAGMA user_version` **65** (additive `mca_incidents.job_evidence_json`), additive shop schema **56** (`shop_runtime_cursors`, `idx_shop_orders_status_order`) |
| Prompt audit | **401 files / 96 candidates / 94 closed code_source / 2 allowlist / 0 outside registry** |
| Prompt seals | `FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`, `shop-moderation-intent-10`, `shop-moderation-edit-intent-06` |
| Rollback | code-only safe на 2.58.351/v64: старый код не читает nullable `job_evidence_json`; проверено инициализацией и чтением старого кода на v65+shop56 БД |

## Что объединено

- База universal assembly: self-code + residual limits + universal
  agency/scope/media/params уже в `03cfcb3cd`.
- Approved fixes: watchdog `32224d76`, vision `f9e18212`, dream `78cd2c42`,
  latency `a4d992f8`, checkup-tools `72432d01`, sqlite-lock-contention
  `a9bbe52c`, backup single-copy `06f8dca5`.
- P0 release `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7` (2.58.351): P0AB
  `8f6cbc4b`, P0C `cb0d6f3c`, P0D `db2d2f50`, P0E `f9fec154`, P0A evidence
  `d800b063` — merged once.
- Shop checkout UX lifecycle `f4614588` (включая staged evidence).
- Prompt library inheritance/checkup `89b5aebf`.
- Integration follow-ups: audit pin/traversal ceiling `cc2ae440`, contract
  reconciliation and schema test `43a41f060`, LLM fallback-double compatibility
  `d0f11523`, version comment note `239d43f84`.

Подробности конфликтов и решений — `CONFLICTS.md`; полный список файлов —
`CHANGED-FILES.md`; команды/результаты — `TESTS.md`; base-identical падения —
`BASE-FAILURES.md`; пробелы — `GAPS.md`; идентичность — `identity.json`;
контрольные суммы пакета — `SHA256SUMS`.

## Проверки (product candidate `239d43f84`)

Все логи — в `checks/`. Кратко:

- P0AB targeted: **405 passed**; P0/LLM/status/latency/summary focused:
  **331 passed, 2 base-identical failed**; P0D scoped/clean: **491 passed**;
  P0E experience: **222 passed**; P0E vision: **269 passed, 38 skipped**;
  new P0AB/C/D/E: **78 passed** (в составе `vision-sqlite-p0new` /
  `p0-llm-batch`).
- Shop checkout UX + новых фиксов targeted: **129 passed**; broad
  `tests/test_shop*.py`: **2326 passed, 0 failed**.
- Moderation + schema/prompt migrations: **580 passed, 5 base-identical failed**;
  combined schema/expiry/audit: **12 passed** (`prompt-audit`), **2 passed**
  (`schema-combined`), **24 passed** (`sqlite-web-schema`).
- Prompt library/checkup/versioning: **326 passed, 6 base-identical failed,
  1 skipped**; prompt audit **12 passed**; prompt library inheritance **в
  составе targeted/direct-prompt**.
- Backup suite: **429 passed**; watchdog targeted: **231 passed, 2 base-identical
  failed**; dream suite: **349 passed**; vision/sqlite/P0new: **420 passed,
  38 skipped**; checkup tools: **558 passed**; universal/residual/self-code:
  **239 passed**.
- Direct/RLR/prompt/checkup broad: **1130 passed, 15 base-identical failed**.
- JS: **134 passed / 20 failed**, все 20 — подмножество base-identical списка
  P0 (`base-js-tests.txt`), candidate-only JS failures **0**; targeted shop/prompt
  JS markers OK; `node --check web/app.js` OK.
- `compileall` exit 0; import/version/schema/factory smoke OK; `git diff --check`
  (product paths) exit 0.
- Schema migration production-shape v64/shop56 → v65/shop56 + idempotent +
  old 2.58.351 code opens v65 DB OK — `schema-combined.txt`,
  `schema-migration-rollback.txt`.

**Кандидат-специфичных падений нет.** Живой production, реальный Telegram/
Stars/провайдеры не проверялись; подробности и отдельный P0A live vote
follow-up — `GAPS.md`.
