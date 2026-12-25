# Fixed candidate round 3 UI render check — 2026-12-25

Candidate worktree read-only: `/scratch/worktrees/b09e23f3a1543f6e/fc-trust-01-resume-2026-12-25-80bb45b902e4-3eccb681`
HEAD `a8147549ef683afa8c1da989d1f6d4737325f9cb`, product `b5d1dda523413798a09799954b6c2e23e9d7e0a4`.

## Method

Copied `checks/fixed/ui/fc_ui_check.py` to `checks/fixed2/ui/fc_ui_check.py` with output dir changed only. Same static candidate server/harness, same synthetic `/api/factcheck/temporal/*` fixtures (including `part_reasons` and `provider_stats.failure_reasons` keys), routes `#/oversight` → «Память и интеллект» and `#/modules/factcheck/overview`, Chromium viewports 1440×900, 390×844, 320×568. Command exit 0. Result `checks/fixed2/ui/ui-render-result.json`; 13 screenshots in `checks/fixed2/ui/`.

## Results

- `console_errors: []`; per-viewport `errors: []`.
- Aggregate rendered text (all 3 viewports) contains **no raw enum keys** for relations/roles/part_reasons/failure_reasons (checked tokens `support, refute, no_relation, context, insufficient_evidence, rate_limit, timeout, provider_timeout, provider_error, contradicts, qualifies, background_only, irrelevant, supports, partial, unknown` → 0 hits; also 0 in empty state):
  - providers: `провайдеры: tavily ×18, controlled_search ×6; отказы: превышен лимит запросов провайдера ×2, провайдер не ответил вовремя ×1`
  - evidence: `доказательства: подтверждает ×8, опровергает ×2, не относится к тезису ×5, контекст ×3 (подтверждает ×7, опровергает ×2, уточняет ×3, только фон ×4, нерелевантно ×2); причины: недостаточно доказательств ×3, не относится к тезису ×1; проверка текста: принято блоков 9, отклонено прогонов 2`
- Pre-wrap preserved: computed `whiteSpace="pre-wrap"` on 1440/390/320; visual lines 14/27/33.
- Trace internal overflow: `scrollWidth==clientWidth`, `overflowX=false` all widths (320: `276/276`, 390: `346/346`, 1440: `628/628`).
- Modal within viewport: 1440 `[384,1056]`, 390 `[0,390]`, 320 `[0,320]`; vertical scroll present; `overflowX=false`.
- Page `doc == win == body` at all 3 widths; empty state honest (`прогонов: 0`, `не измеряется`), no trace block on empty detail.
- Modal badges/trace role/relation labels remain human (`опровергает`, `только фон`, `не относится к тезису`); trace admin diagnostic still contains technical stage/status codes (documented limitation, not aggregate summary).

## Mapper coverage independent probe

Saved `checks/fixed2/js-label-coverage-probe.json`: 24 real backend part-reason/status-detail/outcome codes and 8 provider failure reasons all map to non-raw human labels; unknown codes for both mappings return neutral `другая причина`; aggregate text with unknown/raw codes has no raw leak.

## Artifacts

`checks/fixed2/pytest-focused.txt`, `pytest-js-targeted.txt`, `pytest-webapp-js-full.txt`, `node-check.txt`, `js-fc-trust-labels.txt`, `js-label-coverage-probe.json`, `scope.txt`, `ui-render.md`, `ui/ui-render-result.json`, `ui/fc_ui_check.py`, 13 PNG screenshots.

## Limits

UI rendered against synthetic API fixtures in the real candidate static bundle; not live production backend/Telegram Mini App.
