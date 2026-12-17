# Gaps / remaining work

- No deployment was performed (per assignment: no deploy/version/workflow/AGENTS). Production still runs HEAD `960994a0...` and schema v64; migration v65 + new reconcile logic take effect only after the normal release/deploy process.
- Retroactive reconciliation of the 2 truly terminal `paused` lp11b incidents will happen automatically on the first watchdog sweep after deployment; this candidate verified it by replaying the read-only production snapshot on an isolated DB. The 6 incidents linked to `interrupted` jobs without `finished_at` remain open by contract with concrete reasons (parked `worker_lost`/`checkpoint_missing`); closing them would require a real owner recovery/terminal transition, not a fabricated close.
- No historical linked job record was missing in production, so legacy pre-fix pruned links without archived evidence would still classify `inconclusive` with `missing_job_record`; no such open incident exists currently.
- Two pre-existing unrelated test failures remain due to BOM in `services/image_stars_credits.py` (tracked at base; not touched).
