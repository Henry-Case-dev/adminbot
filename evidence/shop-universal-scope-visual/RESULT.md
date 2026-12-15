# RESULT — SHOP-UNIVERSAL-SCOPE-01 F1 visual re-verification

- **Кандидат:** `91b0a412ed3d2770dcc5226f8896b3d53ada78e5`
  (tree `d8d883d955033ed4153df6a83dd0cf3512bd0d47`, parent `a1223e2e...`;
  evidence HEAD `696d182f...`).
- **Ветка:** `evidence/shop-universal-scope-visual-f1`.
- **Изменения:** только `evidence/shop-universal-scope-visual/**` (пакет
  пересоздан на кандидате `91b0a412`).
- **Итог:** Playwright 497/497 PASS; независимый Browser Use 352/352 PASS +
  8/8 доп. F1 проверок; backend F1 14/14 PASS; 147 PNG; 0 FAIL; 0 findings.

## Вердикт

F1 подтверждён: all-global-only группа `models_main` в области чата
заблокирована с видимым объяснением и `title`; смешанная `memory_random`
разрешает только per-chat подмножество с правдивым пояснением; effective API
показывает `not_per_chat`/deny для global-only параметров и allow для
per-chat; сохранение chat group allow не делает global-only effective allow;
reset/inheritance работает; глобальная область не меняется; реальный
`set_parameter` через task/ToolRouter соблюдает те же правила, включая
отсутствие утечки chat override в global scope для global-admin owner.

Все предыдущие исправления и сценарии перепроверены и прошли. Новых дефектов
не обнаружено.

## Границы

Локальный изолированный стенд; Telegram/Stars/`chat_params`/L1/
`bot_settings` симулированы на границе; не официальный клиент Telegram, без
production/live Telegram/Stars/live LLM; UI 422/403 проверялись на границе
ответа; `scope_invalid` — реальное состояние сервера. Workflow не менялся.
