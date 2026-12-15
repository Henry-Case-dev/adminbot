# RESULT — EPIC-LP-RELEASE-350-VISUAL

- Кандидат: release candidate `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`
  (tree `c885277d53b03e629f66026a45f2de7ae50046b2`), code candidate
  `8046e01ad2fad570649790e4c6afbca259930318` (tree
  `4fb3ff7243f0623f17539c45dd32cf70ed1d3d28`), версия `2.58.350`.
- Ветка/пакет: `evidence/epic-lp-release-350-visual`, только
  `evidence/epic-lp-release-350-visual/**` + doc typo fix в
  `evidence/epic-lp-release-350-01/**`; продуктовый diff отсутствует.
- Проверки (все на combined tree, полный перезапуск): Playwright
  **698/698**, независимый Browser Use **643/643**, Telegram populated group
  **230/230**, Telegram price/moderation panels **103/103**. Итого
  **1674/1674 PASS**, **186 PNG**, **11/11 simulator runs PASS**.
- Combined B1 scope 1–4 подтверждены: цены/owner-free/disabled + media-scope
  subset (Web/Mini App и Telegram), админка (chat image save 200 без
  `resume_pending`, reopen/reload, глобальный 777 с resume), групповой
  checkout (plain L1 и reply-chain pre-L1 exact-once, канонический prompt/
  scope, подтверждение/тариф/preview/result/cancel/expiry/forum, owner-free
  один раз vs member payable), различимые карточки магазина и Writer.
- Дефектов combined-кандидата: не найдено. Зафиксировано одно неблокирующее
  существующее наблюдение копии base 2.58.349 для media_restrict > free_upto
  (см. README); продукт не изменялся.
- Опечатка в `evidence/epic-lp-release-350-01/**` (38-символьный SHA →
  фактический 40-символьный `8046e01ad2fad570649790e4c6afbca259930318`)
  исправлена в 4 документах; обновлены 4 хеш-строки `SHA256SUMS`; фактические
  результаты/логи не изменены.
- Ограничения: локальный стенд и локальная симуляция Telegram; внешние
  Telegram/Stars/LLM границы симулированы; официальный клиент Telegram,
  реальные Stars, live-LLM и production не проверялись.
