# LP-FINAL-UI-VISUAL-356-01 — focused rendered acceptance 2.58.356

- **Exact product candidate:** `135279bcc7ec22b7a686698c04dbd5b85b19e530`
  (tree `881975ee5eac5dae9508632a0b6d91a1194f3712`), версия **2.58.356**,
  ветка `fix/2.58.356-lp-final-ui-copy`; база — deployed 2.58.355
  product `04a1bab1a3189611273501ade366fe0a0cafef1f` / ref `d41a292298…`.
- **Evidence HEAD/base:** `40d2772f8add93de251a3a4c3150b514c09ec5e5`
  (version 2.58.356, schema `65/56/55`, factory `1ade908a92cc`, seal `{}`,
  audit `405/96/94/2/0`).
- **Worktree/branch:** `/scratch/worktrees/b09e23f3a1543f6e/LP-FINAL-UI-VISUAL-356`
  / `evidence/lp-final-ui-visual-2.58.356`; product diff vs `40d2772f` вне
  `evidence/` пуст. Добавлен только пакет
  `evidence/lp-final-ui-visual-2.58.356/**`; product/tests/version/workflow/
  production не изменялись.

## Рендер-проверка (Playwright Chromium + независимый MCP Browser Use own Chromium)

| Драйвер | Checks | PASS | FAIL | PNG | Лог/JSON |
|---|---:|---:|---:|---:|---|
| Playwright Chromium web/MiniApp stand | 99 | 99 | 0 | 21 | `checks/playwright.txt`, `json/playwright_checks.json` |
| Independent MCP Browser Use own Chromium web/MiniApp stand | 117 | 117 | 0 | 19 | `checks/browseruse.txt`, `json/browseruse_checks.json` |
| Playwright Chromium Telegram simulator viewer (desktop1440+mobile390) | 18 | 18 | 0 | 2 | `checks/playwright-viewer.txt`, `json/playwright_viewer_checks.json` |
| Local Telegram simulator scenario (real handlers/services/viewer) | 5 | 5 | 0 | — | `checks/telegram-star-sim.txt`, `json/telegram_star_checks.json`, `raw/telegram-render/` |
| Playwright supplemental: JPEG upload success + invalid-file error (1440/390) | 12 | 12 | 0 | 4 | `checks/playwright-supplemental.txt`, `json/playwright_supplemental_checks.json` |
| Browser Use supplemental: JPEG upload success + invalid-file error (1440/390) | 22 | 22 | 0 | 4 | `checks/browseruse-supplemental.txt`, `json/browseruse_supplemental_checks.json` |
| **Всего** | **273** | **273** | **0** | **50** | `checks/rendered-summary.json` |

Page errors: **0**; non-resource console errors: **0** во всех прогонах.

## Покрытие проверенных контрактов

1. **Web/MiniApp/avatar admin copy:** owner/member desktop+mobile во обоих
   драйверах; PNG upload (`avatar-test.png`) + supplemental JPEG upload
   (`avatar-test.jpg`, mime `image/jpeg`) и invalid upload error (`.png` с
   не-изображением); loaded state показывает человекочитаемое
   `Изображение загружено: <filename>`, label `Изображение аватара`, без
   `avat_`/`asset_id`/«Передайте asset_id»/«Изображение для проверки»;
   admin/free footer `После запуска результат и статус появятся в разделе
   «Покупки».`; paid Stars warning member checkout сохранён
   (`Telegram Stars`, `закрытие окна оплаты не считается покупкой`).
2. **Canonical star glyph `★`:** web storefront/карточки/кнопки/цены и
   checkout owner/member во всех viewport без `⭐`; Telegram simulator
   (real shop handlers) home/card_task/card_moderation/card_avatar/
   card_image_generation/personality_preview — `★`, `⭐` отсутствует;
   viewer desktop/mobile — `★` в тексте и кнопках, без forbidden tokens,
   overflow/page/console errors. Legacy `⭐` parsing/normalization и
   отсутствие регрессии сумм/условий подтверждены targeted Python tests и
   Builder exact logs (`TESTS.md` в `evidence/lp-final-ui-copy-2.58.356`).
3. **Ordinary member boot:** member desktop+mobile в обоих драйверах — нет
   `/api/config/keys/status` и admin-only status/activity/dossier запросов,
   нет ложного красного toast «Доступ запрещён…»; storefront/checkout
   работают, admin UI скрыт; admin screens/errors остаются доступны
   (member endpoint 403, admin screens load в main flows).
4. **Admin UI changed contracts:** history prompt panel long chat title +
   «Закрыть» visible/clickable 1440/1280/390/320 в обоих драйверах;
   `#/modules/sleep/history` 320x640 filter stacked/no horizontal/page
   overflow; legacy `budget_skip` cluster_id NULL показывает
   «сон был выключен (старая запись)» vs real daily limit «дневной лимит» и
   `gate_disabled` own status; humanized kind/chat/status/secondary fields,
   raw diagnostics expanders сохранены; desktop/mobile. Cosmetic old-admin
   debt per owner amendment transferred to `EPIC-ADMIN-UI-REDESIGN`, not
   reopened here.

## Fresh targeted tests

- Python: `tests/test_lp_final_ui_copy_356.py` + legacy outcome marker star +
  web conflict canonical star — **6 passed, 0 failed**
  (`checks/targeted-python.txt`).
- JS: `node --check web/app.js` OK; 7 affected JS test files
  (`lp_final_ui_copy_356`, shop offer presentation/UI/duration/checkout offer
  summary, mod ACL history, MCA17C UI) — **все OK, 0 failed**
  (`checks/targeted-js.txt`).

## Честные выводы и границы

- Материальных дефектов в проверенном объёме **не обнаружено**; все
  изменившиеся контракты и критические регрессии прошли в обоих драйверах.
- **GAPS:** локальный изолированный stand/simulator/viewer, не официальный
  Telegram/не production; live Telegram/Stars/real image provider не
  запускались; Telegram viewer сценарий покрывает shop home/cards/personality
  preview, а intake/avatar/vote/outcome canonical `★`/legacy `⭐` проверены
  exact product tests, не отдельными rendered viewer-сценариями; остаточная
  чисто косметическая old-admin компоновка передана в EPIC-ADMIN-UI-REDESIGN
  по решению владельца; O-01 LOW 320px active-tab вне scope и не открывался.
- `evidence/lp-final-ui-copy-2.58.356` Builder-пакет использован как источник
  scripts/форматов; все rendered проверки, counts, JSON/PNG/raw в этом пакете
  получены заново на exact candidate в этом worktree. Скрипты адаптированы
  под новые пути/порты; supplemental скрипты добавлены для JPEG/error.
- Никаких workflow-отметок, final approval, production changes, secrets в
  evidence нет; временные серверы и `/tmp` очищены.
