# Findings — 2.58.356 candidate

## Fixed

- **SHOP-AVATAR-OWNER-COPY-01:** removed `Передайте asset_id…` instruction from
  `/api/shop/admin/avatar/upload` note; API still returns `asset_id` and
  `target.asset_id`. Admin editor labels are `Изображение аватара` /
  `Изображение загружено: <filename>`; no `avat_`/`asset_id` shown in primary
  UI. Admin/free footer is `После запуска результат и статус появятся в
  разделе «Покупки».`; paid Stars warning preserved.
- **SHOP-STAR-GLYPH-01:** canonical U+2605 `★` across Telegram panel,
  commercial display, moderation intent/intake, avatar effect, image credits,
  vote lifecycle and web API/UI; legacy U+2B50 `⭐` still accepted/parsed and
  normalized in intake renderer, moderation terms/owner texts, outcome
  reaction money marker and web display. Prices/amounts unchanged.
- **WEB-MEMBER-BOOT-403-TOAST-01:** runtime repro showed no
  `/api/config/keys/status` call, but three false red `Доступ запрещён…`
  toasts from admin-only status loaders (`vision`, `factcheck`, `self-model`)
  plus 403 dossier/activity calls. Root cause fixed: `loadAdjacentVitrines`,
  `loadDossierFeed`/`startDossierFeedPolling` and `vizLoadActivity` are gated
  to global admin; admin activity card hidden for members. Rendered member
  boot now has no admin-only API requests/toasts; admin screens/errors remain.
- **ADMIN-UI-LEGACY-DEBT-01 functional part:** historical dream rows with
  `kind='skipped'`, `status='budget_skip'`, `cluster_id IS NULL` now carry
  additive `skip_origin='legacy_gate_skip'` in `/api/memory/dream/log` and are
  shown as `пропущено: сон был выключен (старая запись)` (not daily limit);
  real `budget_skip` with cluster id remains daily limit; `gate_disabled`
  remains disabled label; DB rows are not rewritten. Filter has separate
  `legacy_gate_skip` option and humanized `ok → успешно`.
- **Retained already-made cosmetic fixes:** panel title/scope constraints and
  close visibility at 1440/1280/390/320; sleep-history filter stacks at 320 px
  with no horizontal page overflow; humanized dream/nostalgia kind/status/chat
  fields with raw diagnostics expanders; unused `oversightDeepReasonLabel`
  removed. These are retained working changes, not reverted.

## Deferred / transferred (owner amendment)

- Remaining purely cosmetic/compositional defects of the old web admin
  (including further old-admin layout/history/raw-secondary polish) are
  transferred to **EPIC-ADMIN-UI-REDESIGN**; no extra audit/polish performed.
- `ADMIN-UI-LEGACY-DEBT-01` is **not claimed DONE** in this package; only its
  functional truthfulness fix is delivered and working cosmetic fixes kept.

## Pre-existing baseline failures (not caused by this candidate)

- Python: `tests/test_owner_free_stale_offer_01.py::test_legacy_shop_buy_free_error_texts`
  fails identically on base `d41a29229` (`Платная покупка временно недоступна.`).
  Earlier broader targeted run also showed 4 other baseline failures
  (`test_commercial_path_law13_e2e` b/d/k, `test_moderation_interaction_live_01`
  bot-mention) identical on base.
- JS full-suite baseline: 19 failures reproduced on base worktree at
  `d41a29229`; targeted affected JS tests all pass on candidate.

## Honest limits

No live Telegram/Stars/provider/official client/production deployment; local
simulation/stand and read-only viewer only. No workflow status/final approval.
