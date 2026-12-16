# RESULTS — SHOP-UNIVERSAL-ACCEPT-FINAL-353

**Exact candidate:** `7eecf71820609f7858388f5bc44c37f8c6405b0c`
(tree `76e70e9901625b02a0bcf4b5dc9935a7403e8926`, APP_VERSION `2.58.353`,
global schema 65, shop schema 56, factory set `1ade908a92cc`, seal `{}`,
audit `402/96/94/2/0`).

## Exact-candidate результаты

| Проверка | Результат |
|---|---|
| `run_combined_seams.py` | **93/93 PASS** (5 sections) |
| `run_deterministic_acceptance.py` | **150/150 PASS** (4 sections) |
| Independent F-01 HTTP/API probe | **17/17 PASS** |
| P0 vote integrity (`test_p0_vote_integrity_audit_01.py`) | **24 passed** |
| T01 active-vote deadline focused | **4 passed** |
| P0D direct/Law14 focused (6 files) | **316 passed** |
| Law14 specific selector | **10 passed**, 235 deselected |
| F01 prompt focused | **4 passed** |
| F01 prompt/conflict/audit/versioning/readback/migrations/truth | **190 passed** |
| Vote broad (18 files) | **304 passed** |
| Memory archive cap OFF when budgets OFF | **2 passed** |
| Prompt audit/pin | **12 passed**; 402 files / 96 candidates / 94 closed / 2 allowlist / 0 outside |
| Combined schema integration | **2 passed** |
| JS targeted | `node --check web/app.js` OK; prompt reload OK; version card OK; UI state OK; checkout lifecycle/escape/offer OK |
| `compileall` / `git diff --check` | exit 0 / exit 0 |
| Version/import smoke | 2.58.353 declared 2.58.353; migration_max 65; incident_job_evidence 65; shop_schema 56; factory 1ade908a92cc; seal {}; IMPORT_OK |
| Failed tests exact candidate | **0** |

Примечание: Law14-specific selector является подмножеством P0D/direct_chat
файлов; F01 focused 4 и prompt audit 12 входят в 190-file прогон. Все
результаты записаны как исполнялись, без пересчёта.

## F-01 probe (17/17)

Полный JSON — `checks/f01-http-probe.json`: chat V1 save op `op-1` (200, rev1,
event, matching hash); exact retry idempotent (same response/token, no new
revision/event); reload same op `op-1` with V2 → 409 `operation_id_conflict`,
`applied=[]`, server stays V1/rev1/token unchanged, no write/event; new page op
applies V2 (rev2, hash matched, history rev1+rev2, global unchanged, other chat
isolated); restart/reopen persists; restore V1 keeps rev1+rev2; global reused
op with changed payload → 409 and no write while chat override unchanged.

## F-01/prompt reload code identity

`web/app.js` и `web/api/routes.py` (F-01 fix) не менялись относительно
`d04d56a4` (`git diff d04d56a4..7eecf718 -- web/app.js web/api/routes.py`
пуст). `services/prompt_registry.py` не менялся относительно обоих
`ddf0d602`/`d04d56a4`; factory fingerprint/seal неизменны.

## Real-model reuse (0 новых вызовов)

- Combined semantic evidence **8/8, 71/71**, 38 accepted LLM events (65 по
  всем попыткам, 5 failed attempts сохранены) — пакет
  `shop-universal-accept-combined`, привязан к `ddf0d602` (2.58.352).
- F-01 real-model recheck **2/2, 10/10**, 2 accepted LLM events (3 по всем
  попыткам, 2 failed attempts сохранены): `f01_prompt_reload_checkup_real`
  **6/6** (маркер `F01_REAL_RELOAD_V2_OK`, реальный CheckupService system
  начинается с сохранённого V2) + `checkup_saved_prompt_real` **4/4** —
  пакет `shop-universal-accept-f01-recheck`, привязан к `d04d56a4`.
- Эквивалентность и границы — `reuse/prior-evidence-equivalence.md`.

## Visual reuse

- `lp-combined-visual-accept-01` (`ddf0d602`): Web/MiniApp combined 1385/1387
  (2 fail — F-01 finding), Browser Use 208/208; затем F-01 исправлен и
  перепроверен `lp-combined-f01-visual-recheck-01` (`d04d56a4`): Playwright
  921/922 (единственный fail — pre-existing O-01 LOW 320px scrollable tab
  strip), Browser Use 241/241, HTTP 270/270, F-01 server probe 6/6.
- `lp-combined-t01-visual-recheck-01` (`38c24c2a`, T01 fixed): Telegram
  populated simulator/viewer **1974/1974**, 125 PNG.
- `lp-combined-p0d-law14-visual-recheck-01` (`905eb294d`, includes
  T01/F01/P0D restore/Law14): **241/241**, 12 PNG, authorial
  `CHAT_ERROR_PHRASES` exact tuple preserved.
- Кандидат `7eecf718` не меняет `web/`, markup/CSS/JS, direct_chat_service,
  shop_panel или prompt bytes относительно `905eb294d`/`d04d56a4`; меняются
  только vote logic/gate, memory cap OFF, version/docs. Точная перерисовка
  на `7eecf718` не выполнялась (см. `GAPS.md`).

## Live Telegram

`python3 -m tools.telegram_e2e.gateway_cli --mode local status` → exit 5,
`ok=false`, `error.code=network_unavailable`, `details.reason=runner_unreachable`
(`live/telegram-gateway-status.txt/.json`). Live действия не выполнялись,
Stars не тратились, production не изменялся.
