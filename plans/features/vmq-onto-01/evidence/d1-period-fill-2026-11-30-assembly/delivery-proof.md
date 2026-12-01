# VMQ-ONTO-01 D1 candidate-bound delivery proof (2026-11-30)

## Decision

No product deployment was required or performed. The independently approved
candidate is documentation-only relative to its production baseline, and the
approved D1 product delta was already present in production through the
equivalent absorbed commit. Production remains on its existing release
identity; this proof does not claim deployment of candidate `0259a58` and does
not close the VMQ umbrella scope.

## Candidate and approval identity

- Candidate: `0259a58efde22e71a2806135e540d165e13533b6`
- Candidate parent: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
- Candidate tree: `7a84ebb62827470622b0e27987f68cb8c85fe65c`
- Candidate range adds only
  `plans/features/vmq-onto-01/evidence/d1-period-fill-2026-11-30-assembly/assembly-evidence.md`;
  there is no product or test-file delta.
- Independent review verdict: **Approved**; SHA256
  `2439D28D8F5245C336E25022C7B989C33C4B4F9A920CD711FF79E44D31AC848D`.
- Assembly evidence SHA256:
  `33FE18F685610CC5A51C53179DEF7C001942535F828CB189B6D1AE8B2CC2CF61`.
- Approved original D1 candidate: `c92307c2e308ed610cbc2ccdc985a175d44e619c`,
  parent `1defb4e05fc3ed5cd1566b46af4eac0abd73a814`.
- Equivalent absorbed D1 commit:
  `a6f32e22a69a2b532b47bc796c4147be160882b3`; its patch-id matches the approved
  original delta: `e0fc0cac8a883385962caee4784c6414e7e31f4b`.
- The absorbed commit is an ancestor of the reviewed baseline. Both
  `services/direct_chat_service.py` and `tests/test_vmq_mem_slice_d.py` are
  identical between the observed production commit and that baseline.

## Read-only production observation

- Target: `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.
- Observed production HEAD: `30ec9a024c5e80170ae6c2702481c82a9873aaa4`.
- Production tree: `a66a41c09efb6250de9930891f9ba4da9d36c56f`.
- Branch: `release/2.58.275`; tracked worktree clean.
- Reviewed baseline `04b8486f64b98bee5fd20dd767172add2ea4e96c` is an ancestor of
  production HEAD; the production-side ancestry check confirms the equivalent
  D1 commit is present.
- `systemctl is-active admin_bot`: `active`; `NRestarts=0`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP `200`,
  `{"status":"ok","version":"2.58.276"}` (`Cache-Control: no-store`).
- The observed production release is later than the candidate baseline by two
  commits, with no divergence from that baseline.

## Delivery actions and limits

- No SSH write, push, pull, restart, candidate checkout, product mutation,
  media change, schema/DDL change, settings/flag change, live-chat operation,
  or queue/checkpoint edit was performed.
- The remote check was one authorized read-only SSH session; health was checked
  over public HTTPS.
- This is a bounded no-op delivery proof, not a fresh product review or
  production behavior test. It does not re-verify settings or user overrides;
  the candidate changes neither. No schema migration or rollback action was
  applicable.
- The observed production health/version and service identity describe the
  check time only.
