# Visual scope — SHOP-UNIVERSAL-PARAMS-01 (candidate 6a361b5)

Registered visual scopes:
- **Админка и веб/Mini App:** каталог параметров и активные поручения —
  человекочитаемые названия, условие завершения и статусы.
- **Telegram:** подтверждения временных изменений параметров, видимость
  активных поручений и отмена.

Applicable user-facing surfaces:

1. **Web settings → PERMsoc** (`/web/#/permsoc`, chat scope):
   canonical catalog metadata (`ParamSpec.permsoc_owner` / `/api/config`)
   places settings into the existing six owner blocks; new
   `flags.slavik_catchall_enabled` appears automatically in «Славик»;
   unclassified catalog items get fallback «Прочие настройки PERMsoc».
   Active search hides empty owner shells and shows existing
   `data-empty-search` with `role="status"` / `aria-live="polite"`. Existing
   card layout/toggles/group order/technical key line preserved; no new CSS or
   component system.
2. **Web Shop admin → Активные действия** (`/web/#/shop`): obligation cards
   render human target «настройка «...»» (never `parameter_override`),
   recurrence `однократно`/`по условию`, condition end `до выполнения условия`,
   timed end from `obligations_admin`, and schedule line using existing
   `shop-list__sub`. Empty state/cancel dialog preserved; no overflow at
   1280/390/320.
3. **Telegram confirmations / visibility / cancel** (text messages in isolated
   virtual chat): authoritative server confirmation fields; no internal keys/
   IDs/Unix timestamps/raw seconds/internal terms; structured chat-local
   date/weekday/time; overlap restore wording reflects actual remaining-holder/
   base state after current change ends (accurate or neutral, never false
   promise); cancel names setting and resulting state. Plain actionable
   Russian copy, no decorative chrome.

Unslop/visual pass:
- No decorative chrome, eyebrow labels, numbering, badges, status dots, icons
  or edge stripes were added.
- Copy keeps required facts (setting, scope, term/condition, overlapping
  behavior, cancel/restore consequences) visible at decision time.
- Technical identifiers remain in diagnostics/copy affordance; no internal
  identifiers are primary labels.
- Existing glass/token styles and responsive grid/classes are reused; no new
  layout, CSS system, spacing/motion/contrast rules or interactive controls.

Rendered evidence: web tree is unchanged from rendered candidate `39191a6c`;
Builder's isolated stand check (`rendered-web-check.json`, 38/38 at
1280×900/390×844/320×640) remains applicable. Actual Telegram output snippets
for the new candidate are in `RENDERED.md`. Prior independent visual evidence
branch HEAD `a2582b13` belongs to the prior candidate; independent non-author
visual recheck on the new candidate remains separate.
