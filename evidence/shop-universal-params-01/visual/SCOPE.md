# Visual scope — SHOP-UNIVERSAL-PARAMS-01 (candidate 39191a6c)

Applicable user-facing surfaces:

1. **Web settings → PERMsoc** (`/web/#/permsoc`, chat scope):
   `ParamSpec.permsoc_owner` / `/api/config` metadata drives placement of
   canonical catalog settings in the existing six owner blocks (new
   `flags.slavik_catchall_enabled` appears automatically in «Славик»); any
   unclassified catalog item gets the fallback «Прочие настройки PERMsoc»
   block instead of being dropped. Active search now hides empty owner shells
   and shows the existing `data-empty-search` block with `role="status"` /
   `aria-live="polite"`. Existing card layout, toggles, grouping order and
   technical key line/copy affordance are preserved; no new CSS or component
   system was added.
2. **Web Shop admin → Активные действия** (`/web/#/shop`, actions tab):
   obligation cards now render human target «настройка «...»» (never
   `parameter_override`), recurrence `однократно`/`по условию`, condition end
   `до выполнения условия`, timed end from `obligations_admin`, and a schedule
   line using the existing `shop-list__sub` style. Empty state and existing
   cancel button/dialog remain; no horizontal overflow at 1280/390/320.
3. **Telegram confirmations / visibility / cancel** (text messages in isolated
   virtual chat): authoritative human confirmation fields from the server are
   used by the model; no internal keys/IDs/Unix timestamps/raw seconds/internal
   terms; structured chat-local date/weekday/time; cancel names setting and
   restored state. Plain actionable Russian copy, no decorative chrome.

Unslop/visual pass:
- No decorative chrome, eyebrow labels, numbering, badges, status dots, icons
  or edge stripes were added.
- Copy is plain Russian/English UI labels as appropriate, names concrete
  setting/participant/term/condition and keeps required facts (scope, term,
  condition, cancel/restore consequences) visible at decision time.
- Technical identifiers remain behind existing disclosure/copy affordance;
  no internal identifiers are introduced as primary labels.
- Existing glass/token styles and responsive grid/classes are reused; no new
  layout, CSS system, spacing/motion/contrast rules or interactive controls.

Rendered evidence: Builder ran Playwright Chromium on an isolated real-app
stand at 1280×900, 390×844 and 320×640; `rendered-web-check.json` records
38/38 checks and actual rendered card text. Actual Telegram output snippets are
in `RENDERED.md` from the final real-model batches. Independent non-author
visual verification remains separate.
