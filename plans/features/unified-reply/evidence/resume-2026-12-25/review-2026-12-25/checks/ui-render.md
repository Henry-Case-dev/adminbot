# Unified-reply rendered UI check (independent run)

Worktree read-only; command from evidence README:
`PLAYWRIGHT_BROWSERS_PATH=/tmp/opencode/pw-browsers ADMINBOT_SKIP_DOTENV=1
/scratch/r05-venv312/bin/python tools/ui_urf_visual_e2e.py --out /tmp/opencode/urf-run-independent`

- Exit 0; stdout contains `URF-VISUAL-OK shots: /tmp/opencode/urf-run-independent`
  (`ui/urf-visual-e2e.log`).
- Report: `ui/urf-visual-report-independent.json` (copy), 14/14 probes all
  `ok=true`; desktop 1440x900 + mobile 390x844; `console_errors: []`,
  `console_error_count: 0`; no probe `hScroll=true`.
- Probe keys: time/direct-settings/direct-limits/checkup-limits/modes/inspector/
  inspector3 each at desktop and mobile.
- Structural comparison to committed `evidence-resume/urf-visual-report.json`:
  same 14 probe names, non-volatile diffs 0 (only live clock string differs).
- Evidence values include real rendered text: time editor IANA search/badge/
  offset/scope, no dead keys in direct settings, honest labels, inspector cards
  (L1/tools/Writer/ops/delivery), mode card, no horizontal scroll.
- Saved representative screenshots in `checks/ui/`.

Limit: local static/server-rendered UI with stub API; not production browser/Telegram.
