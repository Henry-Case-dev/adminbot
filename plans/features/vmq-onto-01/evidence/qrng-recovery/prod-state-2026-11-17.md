# P0 QRNG RECOVERY — read-only state of production (2026-11-17)

**Status: AUDIT ONLY — NOT VERIFIED.** No settings were changed, no paid IBM job was created,
no ANU or Lizaonair request was made. One small public LfDR GET was executed.
Production remains MCA-10a (ANU + local PRNG); IBM/LfDR adapters are absent.

- **Production identity:** `2.58.213` at `34c25d0949f3d29edd6f8230fa27913608719526`
  (`release/mod-acl-w2b2-2.58.213`), deployed `2026-11-17T04:11:13Z`
  (16:11:13 +12), `.deploy/release.json` clean (`dirty_tracked=false`,
  previous `e070c229` / 2.58.212), systemd `admin_bot` active,
  `GET https://admin-bot.duckdns.org/healthz` → `200 {"status":"ok","version":"2.58.213"}`.
- **Audit window:** `2026-11-17T04:56–04:59Z` (16:56–16:59 +12). Server timezone UTC.
- **Method:** read-only SQL against `local_database.db` (`mode=ro`, `query_only=1`),
  read-only `SELECT` against PostgreSQL `bot_settings` / `chat_profiles` / `bot_roles`,
  `journalctl`, production checkout code (`34c25d09`), one public LfDR GET.
  `/api/config` was not fetched over HTTP (Telegram WebApp auth); its contract was
  verified from code + PG.

## 1. Effective source and provider

| Item | Actual value | Where it lives |
|---|---|---|
| `memory.random_source` (global) | `quantum` | PG `bot_settings`, updated 2026-10-05T03:36:40Z |
| Per-chat override of `memory.random_source` | none | `chat_profiles` has 0 rows with random overrides |
| `memory.random_fallback_to_pseudorandom` | `true` | PG `bot_settings` |
| `memory.random_enabled` | row absent → default `true` | code/PG-only default |
| `mca_gates.random_source_enabled()` | **true** | `MCA_RANDOM_SOURCE_ENABLED` unset (default ON) AND hot `memory.random_enabled` default true |
| `MCA_RANDOM_QUANTUM_ENABLED` / `_REFILL_` / `_EXPLORATION_` | unset → true | process env (no random/quantum vars at all) |
| **Effective source** | **`quantum`**, blocker `null` | `RandomSourceService.resolve_effective`: quantum enabled + reserve 996 > 0 |
| **Effective provider** | **`ANU Quantum Numbers`** | hardcoded `AnuBatch.provider = PROVIDER_ANU`; not from settings |
| ANU state | `active`; `last_fallback_reason=null` | `mca_random_state` (`anu`), activated 2026-10-07T14:58:05Z |
| `keys.random_quantum_provider` | **PG row absent**; catalog/Settings default `ANU Quantum Numbers` | informational only; runtime never reads it |
| `keys.random_quantum_endpoint` | PG row absent → default `https://api.quantumnumbers.anu.edu.au` | origin-guard allows only this host |
| `keys.random_quantum_plan` / `batch_length` / `data_type` / timeout / watermark / buffer | rows absent → defaults `Trial` / `1024` / `uint16` / `5s` / `256` / `2048` | code defaults |

`hot_config` is the in-memory `ConfigCache` snapshot over PG; there are no random/quantum
variables in `.env` or the process environment, so all effective random settings are PG-backed
(or code defaults) and are read per call without a restart. The environment only has the
AND-gates, and all are unset → ON.

There is **no provider registry, provider ID selector, provider order or provider fallback
chain**. `memory.random_source` has exactly two select options: `quantum` (label
«Квантовый (ANU)») and `pseudorandom` (local). `keys.random_quantum_provider` is a free-text
informational field; changing it does not change the runtime route. The only external client
is `AnuClient`; the only fallback is `python-random` (`PROVIDER_PRNG`).

## 2. RandomStore counts and provenance

| Table / query | Result |
|---|---|
| `mca_random_draws` | **3 861** total |
| draws by source/provider | `quantum` / `ANU Quantum Numbers` — **3 817**; `pseudorandom` / `python-random` — **44** |
| `mca_random_batches` | **7**, all `ANU Quantum Numbers`, `source=quantum`, created 2026-10-07 … 2026-11-16 |
| other providers in batches/draws | **none** (`PROVIDERS_OTHER=[]`; no `liza`, `ibm`, `lfdr` rows) |
| reserve remaining | **996** values (`SUM(length - reserved_upto)`) |
| current batch | `68a631e744ff4662837fa623f9ef7e20`, length 1024, `reserved_upto=28`, `consumed_upto=28`, created 2026-11-16T10:41:50Z |
| buffer max / low watermark | 2048 / 256 (defaults) |
| `mca_random_state` | `scope=anu`, `key_fingerprint=ccc30b640bbc`, `activation_batch_id=37cb1c1e5ff54807b51d215323b2510d`, `activated_at=2026-10-07T14:58:05Z`, `last_fallback_reason=null`, `last_fallback_at=null` |
| `mca_random_quota_state` | `account_key=anu:trial`, `period=2026-11`, `success=4`, `failed=0`, `unknown=0`, `manual_checks=0`, `last_success_at=2026-11-16T10:41:50Z`, `last_reason=null`; local estimate, limit 100 for Trial |
| `task_jobs` (`random.*`) | last refill `84a405ef…` `owner=random.source`, `kind=refill`, `status=completed`, 2026-11-16T10:41:50Z; no queued/running random jobs now |
| `mca_events` component `random` | `random_fallback` 11 (all 2026-10-05…07, last 2026-10-07T08:25:29Z), `random_batch` 6 success (last 2026-11-16T10:41:50Z), `random_uses*` as expected; **no `random_source` warnings/errors in journal for 30 days** |

**Provenance present:** `source`, `provider`, `batch_id`, `created_at`, `purpose`,
`fallback_reason`, `selected_id`, `config_version`, `draw_id`.
**Provenance absent in v27 schema:** a dedicated `entropy_class` (`hardware_quantum` /
`quantum_seeded` / `unavailable`) does not exist; the current code has no entropy-class field.
This is a gap against the new owner contract.

## 3. Last draw / refill / fallback

| Event | UTC | +12 local | Detail |
|---|---|---|---|
| Last draw | 2026-11-17T03:49:40Z | 2026-11-17 15:49:40 | `purpose=sleep_after_consolidation`, `chat_id=null`, `source=quantum`, `provider=ANU Quantum Numbers`, `fallback_reason=null`, `config_version=2.58.212` |
| Last refill / successful batch | 2026-11-16T10:41:50Z | 2026-11-16 22:41:50 | 1024 values; quota success count incremented to 4; task `completed` |
| Startup after 2.58.213 deploy | 2026-11-17T04:11:18Z | 2026-11-17 16:11:18 | `remaining=996` (≥ watermark 256) → **no ANU request, no quota spend** |
| Last pseudorandom draw | 2026-10-07T13:45:28Z | 2026-10-08 01:45:28 | `fallback_reason=provider_unconfigured`, `config_version=2.58.69` |
| Last `random_fallback` event | 2026-10-07T08:25:29Z | 2026-10-07 20:25:29 | transition event; blocker `provider_unconfigured`; all 44 PRNG draws are 2026-10-05…07, before ANU activation |
| Last PRNG use after activation | — | — | none; since 2026-10-07T14:58:05Z all draws are quantum |

Current fallback policy is **still PRNG substitution**: `fallback_setting=true`, and
`resolve_effective`/`build_dream_source` return `python-random` when no quantum reserve is
available and fallback is enabled. It is visible in `/api/status`, but it contradicts the new
owner requirement “no local PRNG as a hidden fallback of quantum entropy” and must be changed
by the implementation, not by this audit.

## 4. Key presence and storage

| Item | Actual |
|---|---|
| ANU key | **present**, 40 chars, mask last4 `Lz5l`, PG `bot_settings.keys.random_quantum_api_key`, updated 2026-10-07T14:58:05Z |
| ENV ANU key | **absent**: `.env` (217 lines) and `/proc/<admin_bot>/environ` contain no `RANDOM|QUANTUM|ANU|IBM|LFDR|LIZA` variable names |
| Runtime key resolution | `_resolve_key()`: hot PG value first, then Settings `RANDOM_QUANTUM_API_KEY` (env, unset) |
| Key fingerprint | `ccc30b640bbc` (`sha256(key)[:12]`, server-only; matches activation record) |
| Storage encryption | no application-level encryption found in `ConfigCache.set` / `pg_db` / `routes`; the key is stored as a JSONB string in `bot_settings`. DB at-rest encryption was **not** verified (infra-level, out of this read-only code audit) |
| IBM credentials | **none** in `.env`, process env, PG `bot_settings`, or code; no `ibm`/`ibmq`/CRN/instance/backend/region keys |
| LfDR credentials | none required/configured; no `lfdr` keys |
| Lizaonair credentials | none; no `liza` keys |

`GET /api/config` contract: secrets are **always** returned as `{configured, last4}` — even for
global admin; non-global roles do not receive `keys.*` secret rows at all. So the ANU card would
show `configured=true, last4="Lz5l"`. `keys_random` non-secret defaults are synthesized from
Settings when the PG row is absent (provider/endpoint/plan/batch/type/timeout/watermark/buffer).

## 5. RBAC facts (production roles)

| Role | Permissions (actual) | Count |
|---|---|---|
| `admin` | `{"wildcard": true}` | 1 |
| `local_admin` | `actions`, `sections` | 0 |
| `moderator` | `actions`, `sections` | 2 |
| `user` | none | — |

`param_permissions` contains only 1 unrelated row (`limits.kostik_reply_probability`); there are
**no explicit random/quantum permission overrides**.

- **Change ANU key/endpoint/plan/etc.** `POST /api/config`, category `keys` → `can_view_key_value`
  = permission `key.<pg_key>`; only `admin.wildcard` qualifies. No moderator/local_admin can edit
  global credentials.
- **Check ANU connection** `POST /api/random/test` → global admin OR
  `key.keys.random_quantum_api_key`; effectively only the owner (`admin.wildcard`).
- **Change `memory.random_source`** per chat: `memory.*` default matrix `view_roles=[moderator,
  local_admin]`, `edit_roles=[local_admin]`; only a chat `local_admin` grant can edit, global path
  only global admin. No `local_admin` exists now; moderators can view but not edit.
- **View key presence** `GET /api/config`: global admin sees `{configured,last4}`; other roles do
  not see the secret row. `GET /api/status` is available to any valid TMA user; recent draws are
  scoped by chat access/global admin.
- Keys are global-only configuration; chat overrides cannot carry API keys.

## 6. API / UI actual behavior

| Surface | Actual behavior |
|---|---|
| `GET /api/config` | Masks `keys.*`; synthesizes absent `keys_random` non-secrets from Settings; `memory.random_enabled` appears true via PG-only default synthesis. Not fetched over HTTP in this audit (TMA auth). |
| `GET /api/status` | Includes `random` block: selected/effective, `quantum_active`, `anu_state`, blocker, key_present, reserve, last batch, draws, last fallback, recent draws (scoped), uses feed. Read-only: `RandomSourceService.status_snapshot()` + `recent_draws()` only; **no network calls**. |
| `POST /api/random/test` | Explicit button only (`checkRandomConnection`). `test_connection(draft_key)`: if draft equals stored key → `activate()` — real ANU fetch, batch insert, activation self-check, state write; if draft differs → `_fetch_batch(draft)` and `insert_batch()` into the **same working `mca_random_batches` reserve** (quota spent; values become available to production draws). No provider change, but reserve contamination is real (owner §7.4 risk). |
| `GET /api/random/state` | **does not exist**; only `/api/random/test` |
| Module `random` (“Случайность”) | registry card exists (`master_param=memory.random_enabled`, `config_tab=mod_sleep`, `settings_groups=memory_random`, `model_slots=keys_random`); no four-block provider page |
| Where `keys_random` lives | config tab **`llm_providers`**, group title «Случайность: подключение ANU»; `memory_random` lives on `mod_sleep`. No IBM/LfDR provider cards, no provider selector, no fallback order UI |
| Page-open QRNG calls | **none**. `/api/config` = cache; `/api/status` random block = DB reads. Only the explicit “Проверить подключение” button calls ANU; bot startup/refill independently calls ANU. No auto `random/test` in `app.js`. |
| UI Lizaonair | absent from select options, group definitions, labels, hints and JS strings |

## 7. External reachability (scope: IBM / ANU / LfDR only)

### LfDR — verified, one small request

From the production host, `2026-11-17 ~04:56Z`:

```text
GET https://lfdr.de/qrng_api/qrng?length=1&format=HEX
HTTP 200 · 0.530 s · 24 bytes
{"length":1,"qrn":"03"}
```

- Public, no API key.
- JSON object with `length` and `qrn`; `qrn` is a hex string (length 1 → 2 hex chars, one byte).
- No adapter, validation, batching or reserve integration exists in production code.

### ANU — configured, not re-probed

- Key present (40 chars, last4 `Lz5l`), endpoint fixed to ANU, plan Trial, quota estimate 4/100
  used in 2026-11.
- Last confirmed successful provider batch: `2026-11-16T10:41:50Z`.
- Per instruction, **no ANU request was made today**; current reachability is not independently
  re-proven, only the last successful fetch + configuration are.

### IBM Quantum — not configured, no job

- No IBM Cloud API key, IAM token, CRN, instance, backend/QPU or region in env/PG/code.
- No IBM adapter in `services/mca_random_source.py`; no job, no IAM discovery, no paid resource
  touched. IBM is therefore **not connected** and cannot be the current primary source.

### Lizaonair — excluded, **not called**

- No request was sent. See §8.

## 8. Lizaonair exclusion status

**Result: fully excluded from the production runtime; no cleanup is required in the running
system.** No source/config/history remnants were found.

| Check | Result |
|---|---|
| Runtime code (`*.py`, `*.js`, `*.html`, `*.json`; excluding venv/tests/plans) for `lizaonair`, `liza_on_air`, `liza-on-air` | **0 matches** |
| `.env` / process env | **0 matching variable names** (values were not printed; no Lizaonair variable exists) |
| PG `bot_settings` keys or values | **0** (`value::text ILIKE '%liza%'` → 0) |
| PG `chat_profiles.chat_params` random overrides | 0 rows with random settings; no Lizaonair value |
| `memory.random_source` stored value | `quantum` (not Lizaonair) |
| Provider order / provider ID setting | **does not exist** in the schema or catalog |
| `keys.random_*` keys | only ANU fields; no Lizaonair-specific keys |
| `mca_random_batches.provider` / `mca_random_draws.provider` | only `ANU Quantum Numbers` and `python-random` |
| `mca_events` / journal | 0 Lizaonair mentions in 30 days; 0 random events with Lizaonair |
| UI select options | `quantum` / `pseudorandom` only; no Lizaonair option |
| Historical documents | owner_inputs/plans may mention Lizaonair; those are not runtime and are not rewritten by this audit |

**Could fallback/effective select Lizaonair? No.**

- `MODES = ("quantum", "pseudorandom")`; `_as_mode()` returns `quantum` for any other string and
  logs a warning. A hypothetical saved `memory.random_source="lizaonair"` would resolve to
  `quantum`, not Lizaonair.
- `POST /api/config` validates the `memory.random_source` select against its options
  (`quantum|pseudorandom`); `lizaonair` would be rejected `422`.
- There is no provider registry/adaptor to call Lizaonair. The only external route is the
  hardcoded ANU client; `keys.random_quantum_endpoint` is origin-guarded to
  `api.quantumnumbers.anu.edu.au`.
- `keys.random_quantum_provider` is free text and could cosmetically store `lizaonair`, but it is
  never read by `RandomSourceService`; the row is currently absent. This is an informational
  field, not a provider selector.
- If ANU is unavailable, the current fallback is `python-random` (when the fallback setting is
  true), never Lizaonair.

## 9. Honest gaps / what still requires credentials or a decision

1. **IBM live path is unproven and unconfigured**: no IBM Cloud API key, IAM/CRN/instance,
   backend or region. No adapter exists. No IAM/instance discovery or QPU job was attempted.
2. **ANU current reachability is not re-probed** (per instruction not to spend quota): last
   confirmed success is 2026-11-16T10:41:50Z; quota estimate 4/100, failures 0.
3. **LfDR is reachable but unimplemented**: one GET proves public reachability/format only; no
   adapter, response validation, batching, quota or provenance integration exists.
4. **`/api/config` response was not fetched live** (Telegram WebApp auth unavailable in this
   read-only audit); masking/`configured` facts are from code + actual PG rows.
5. **Admin UI was not opened in a browser** (avoid TMA auth/session and any accidental calls);
   UI facts are from production checkout templates/JS. Code path shows page-open does not call
   QRNG, but a live browser assertion was not performed.
6. **DB at-rest encryption is not established**: no application-level encryption layer found;
   PostgreSQL disk encryption/keys were not inspected.
7. **No `entropy_class` provenance** in v27 tables; current provenance is
   `source/provider/batch_id/created_at/fallback_reason/config_version`.
8. **PRNG fallback remains active** (`fallback_to_pseudorandom=true`) and is a real behavioral
   deviation from the new owner contract; the last actual PRNG use was before ANU activation
   (2026-10-07), so it is not currently used, but the path exists.
9. **`POST /api/random/test` contamination risk**: a draft-key check inserts the returned batch
   into the working reserve (same `mca_random_batches`); this is not a separate test store.
10. **No Lizaonair work is required in runtime**; only the current contract/docs need the
    explicit exclusion note (owner already supplied it in
    `plans/owner_inputs/2026-11-17-qrng-recovery-lizaonair-exclusion.md`).

## 10. Machine-checkable summary

```json
{
  "audit": {
    "at_utc": "2026-11-17T04:56:00Z",
    "local_offset": "+12:00",
    "read_only": true,
    "writes": 0,
    "anu_requests": 0,
    "ibm_jobs": 0,
    "lizaonair_requests": 0,
    "lfdr_requests": 1,
    "verdict": "not_verified_audit_only"
  },
  "production": {
    "version": "2.58.213",
    "sha": "34c25d0949f3d29edd6f8230fa27913608719526",
    "branch": "release/mod-acl-w2b2-2.58.213",
    "deployed_at_utc": "2026-11-17T04:11:13Z",
    "service_active": true,
    "healthz": {"http": 200, "version": "2.58.213"},
    "dirty_tracked": false
  },
  "effective": {
    "selected_source": "quantum",
    "effective_source": "quantum",
    "provider": "ANU Quantum Numbers",
    "blocker": null,
    "gates": {
      "mca_random_source_enabled": true,
      "mca_random_quantum_enabled": true,
      "mca_random_refill_enabled": true,
      "mca_random_exploration_enabled": true
    },
    "setting_origin": {
      "memory.random_source": "PG",
      "memory.random_fallback_to_pseudorandom": "PG",
      "memory.random_enabled": "absent -> default true",
      "memory.random_source_overrides": 0,
      "env_random_vars": 0
    }
  },
  "store": {
    "draws_total": 3861,
    "draws_by_source": {"quantum": 3817, "pseudorandom": 44},
    "providers_seen": ["ANU Quantum Numbers", "python-random"],
    "batches": 7,
    "batch_providers": {"ANU Quantum Numbers": 7},
    "reserve_remaining": 996,
    "buffer_max": 2048,
    "low_watermark": 256,
    "last_batch": {
      "batch_id": "68a631e744ff4662837fa623f9ef7e20",
      "length": 1024,
      "reserved_upto": 28,
      "consumed_upto": 28,
      "created_at_utc": "2026-11-16T10:41:50Z"
    },
    "quota": {
      "account_key": "anu:trial",
      "period": "2026-11",
      "success": 4,
      "failed": 0,
      "unknown": 0,
      "manual_checks": 0,
      "limit_trial": 100,
      "estimate": true,
      "last_success_at_utc": "2026-11-16T10:41:50Z"
    },
    "state": {
      "activated_at_utc": "2026-10-07T14:58:05Z",
      "last_fallback_reason": null,
      "key_fingerprint_prefix": "ccc30b640bbc"
    }
  },
  "last": {
    "draw_utc": "2026-11-17T03:49:40Z",
    "draw_source": "quantum",
    "draw_purpose": "sleep_after_consolidation",
    "refill_utc": "2026-11-16T10:41:50Z",
    "prng_draw_utc": "2026-10-07T13:45:28Z",
    "prng_reason": "provider_unconfigured",
    "fallback_event_utc": "2026-10-07T08:25:29Z",
    "fallback_since_activation": false
  },
  "key": {
    "anu_key_present": true,
    "anu_key_len": 40,
    "anu_key_last4": "Lz5l",
    "anu_key_store": "PG bot_settings.value (JSONB string)",
    "anu_key_env": false,
    "app_level_encryption": false,
    "db_at_rest_encryption": "not_verified"
  },
  "rbac": {
    "admin_wildcard": 1,
    "moderators": 2,
    "local_admins": 0,
    "random_param_permission_rows": 0,
    "change_credentials": "global_admin_only",
    "run_random_test": "global_admin_or_key.keys.random_quantum_api_key",
    "edit_memory_random_source": "global_admin_or_chat_local_admin",
    "view_secret_row": "global_admin_only"
  },
  "external": {
    "lfdr": {
      "http": 200,
      "latency_s": 0.530,
      "bytes": 24,
      "body": "{\"length\":1,\"qrn\":\"03\"}",
      "auth_required": false,
      "probe_count": 1
    },
    "anu": {
      "key_present": true,
      "last_success_utc": "2026-11-16T10:41:50Z",
      "probed_today": false
    },
    "ibm": {
      "configured": false,
      "api_key": false,
      "crn": false,
      "instance": false,
      "backend": false,
      "adapter": false,
      "job_created": false
    }
  },
  "lizaonair_exclusion": {
    "runtime_code_matches": 0,
    "env_matches": 0,
    "pg_matches": 0,
    "draws_or_batches": 0,
    "events_or_journal": 0,
    "ui_options": 0,
    "stored_source": "quantum",
    "fallback_can_select": false,
    "action_required_in_runtime": false
  }
}
```
