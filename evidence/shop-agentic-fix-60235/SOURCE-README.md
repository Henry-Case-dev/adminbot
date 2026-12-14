# Source snapshot for independent review

Exact read-only snapshot of the files touched by the preview-copy/schedule fix and the
direct dependencies imported by its regression tests, copied from candidate
`255a8d143cc13b577590b9c6b2e68048c35c23a0` / tree `9cbfeee4714e0618afab65b8c645c86826d53c1a`.

The previous source snapshot was stale (old `services/shop_panel.py` and missing
`promised_run_count`/`REASON_SCHEDULE_INCONSISTENT`/`shop_task_effect`/`shop_service`);
it has been replaced by this exact snapshot. Hashes are in `SOURCE-SHA256SUMS`.
The original evidence manifest remains `SHA256SUMS`.

Expected key hash: `services/shop_panel.py` = `c51ed9d3cbf101b5dafece9928457ecf41a03cc51c373556580aa4bb8a5d3b3a`.
