# GAPS / honest limits — LP-FINAL-UI-VISUAL-356-01

- **Local isolated surfaces only:** app stand (`web.app.create_app`, real web
  assets/routes/services; external PostgreSQL/Telegram/Stars/LLM boundaries
  simulated) and virtual Telegram simulator/viewer. Не официальный Telegram
  client, не production; live Telegram/Stars, real external image provider,
  production deploy и owner routine QA не выполнялись.
- **Telegram viewer scope:** rendered viewer/simulator сценарий покрывает shop
  home, карточки task/moderation/avatar/image_generation и personality preview.
  Canonical `★` и legacy `⭐` parsing/normalization для intake/avatar/vote/
  outcome подтверждены exact targeted tests (и Builder logs
  `evidence/lp-final-ui-copy-2.58.356`), но отдельные rendered viewer-сценарии
  для этих четырёх сообщений не добавлялись.
- **Old-admin residual:** remaining purely cosmetic/compositional old-admin
  polish is formally deferred/transferred to `EPIC-ADMIN-UI-REDESIGN` by owner
  amendment; `ADMIN-UI-LEGACY-DEBT-01` not claimed DONE. Historical O-01 LOW
  (320px active tab in scrollable strip) outside changed scope and not reopened.
- **Test harness observation:** supplemental Browser Use run needed
  `Page.bringToFront` for JPEG `Image.decode()` in a non-foreground tab; after
  that final supplemental run was 22/22 PASS. This was harness background-tab
  behavior, not a product page/console error; Playwright supplemental passed
  12/12 directly.
- **No mutations/approval:** product/tests/version/workflow/production не
  изменялись; workflow-задача не отмечалась; final approval не выдавалось.
  `SHA256SUMS` покрывает содержимое пакета (кроме самого SHA256SUMS).
