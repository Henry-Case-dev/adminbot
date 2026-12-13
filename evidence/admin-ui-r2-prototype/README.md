# Admin UI R2 — Neural Console prototype

Opt-in visual prototype for EPIC-ADMIN-UI-REDESIGN, built on the real Vue 3
admin. One home (`#/`) and one dense settings screen (`#/ai/llm`), all six
effects, four structural frame variants, ASCII micro-components, quality
modes and compatible fallbacks. It is **not** DONE or visual approval; the
independent Reviewer and owner design calibration come next.

- `BASELINE.md` — what the real 2.58.346 admin had before the prototype.
- `DESIGN-NOTES.md` — scene/module design, effects, lifecycle, quality, gaps.
- `IMPLEMENTATION.md` — candidate SHA, changed files, local preview command.
- `EVIDENCE.md` — actual checks/results, screenshots, video, reference
  comparisons, performance limits and PASS/FAIL/gaps.
- `preview/server.py` — local-only preview of the real `web/` frontend with
  representative API fixtures (never deployed).
- `screenshots/`, `video/`, `reference-comparison/`, `baseline/` — evidence.

Quick start:

```bash
python evidence/admin-ui-r2-prototype/preview/server.py --port 8879
# http://127.0.0.1:8879/web/?ui=neural
# http://127.0.0.1:8879/web/?ui=neural#/ai/llm
```
