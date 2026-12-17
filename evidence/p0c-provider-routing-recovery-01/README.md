# P0C-PROVIDER-ROUTING-RECOVERY-01 evidence

Compact evidence for provider routing recovery on branch `fix/p0c-provider-routing-2026-12-16`.

- `config-summary.json` — sanitized read-only production PG/env provider config (no secrets).
- `route-resolution.json` — candidate capability validation applied to sanitized production effective values: effective answers/service chains and rejected legacy APINet chat reserve.
- `production-log-evidence.json` — sanitized production log timeline: incident routes (OpenRouter 429, NanoGPT 402 4608-token reserve, APINet 403 quota misclassified auth), continued old-runtime APINet chat use, post-top-up NanoGPT recovery (L1/Writer/semantic background), legacy backlog storm observation.
- `root-cause.md` — actual route findings, root causes, fixes, contract observations, residual gaps.
- `tests.json` — commands/results including baseline-confirmed unrelated failures.
- Candidate code commits: `f6f885ac7530232268e97eddcff7037b5a1b7f10` (F1/F2/F3 follow-up 1), follow-up 2 `5cba24c79104959e22ee6c0572eb35c30c82172e` (status/health F1); base `4e3eee74...`, prior `a34eefb9...`; branch `fix/p0c-provider-routing-2026-12-16`; no production writes/deploy/version/AGENTS changes.
