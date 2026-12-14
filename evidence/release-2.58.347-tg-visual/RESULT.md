# RESULT — RELEASE-TG-VISUAL-347-01

**Кандидат:** `6bc4810a8fa164d9918e99126fc8a754851b3302`, tree
`56cd7ecb35c98f3dc3435561d2e9572242d0a715`; code candidate
`7a0694942b888d6afa876ab0eab13f7244017632`, tree
`4534099541956190bd58813ab6a6f5c97fc91a04`; moderation fix
`74fcbadcfcdce7e44f12365b5391d519288b764e`, tree
`43e547f67eee9dfbaaa246c6c73717255cc95e18`; версия **2.58.347**.

**Вердикт: PASS** для назначенного visual scope: preview/confirm/result
карточки модерации на 360 и 1024, Playwright Chromium + независимый
Browser Use, exact candidate.

## Counts

- 3 карточки (`preview`, `confirm`, `result`) × 2 ширины (360, 1024) = 6
  сценариев на движок.
- 2 движка: Playwright Chromium `160.0.8195.19` + Browser Use local Chrome
  `156.0.8078.129` (CDP, DPR 2) = **12 сценариев**, **12 PNG**.
- 20 assertions на сценарий = **120/120 PW**, **120/120 BU**, всего
  **240/240 PASS**; failed scenarios **0**.
- Overflow/clip: **0**; internal tokens: **0**; hex service IDs: **0**;
  реальные кнопки: все, клики доставлены.

## Что подтверждено

Preview: «Запретить @u6003 отправлять медиа на 2 дня?», 75 ⭐, возврат;
кнопки «Оплатить 75 ⭐» / «Изменить» / «Отмена» — текст и callback сверены с
exact candidate `intake_view` и real-L1 S5.

Confirm: native poll «Запретить Сергей отправлять медиа на 2 дня?»,
«За»/«Против», «Открытое голосование, 60 мин»; «Оплачено: 75 ★», условие
возврата, кнопка «Отменить предложение» — из exact candidate
`ShopVoteLifecycle._send_control`/`moderation.build_question`.

Result: «Голосование прошло: 3 за, 0 против. Действие выполнено…», цель
Сергей (`#6003`), «Запрет медиа», срок 2 дня, окончание
`16.12.2026 11:38 UTC` — из exact candidate `_result_facts` +
`_render_factual_fallback` на фактах real-L1 S5.

Source binding: `identity.json` (commit/tree, 8 UI-файлов byte-identical
`74fcbadc` vs `7a069494`, 86 SHA256 исходного real-L1/visual evidence),
`cards.json` (independent expectations, p2 poll 3600 s). `verification.json` —
PASS (12 per-card JSON, 12 PNG, source hashes, p2 `open_period=3600` и
`duration_seconds=3600`, engines); `sha256sum -c` исходного
`evidence/moderation-fix-d08e-r3/SHA256SUMS` — OK.

## Gaps

- Официальный Telegram-клиент, native poll chrome, реальные Stars/платёж и
  доставка не проверялись; это локальный Chromium-рендер.
- Result — deterministic fallback, не Writer-текст (LLM-зависимый).
- `⭐` → `★` только в локальном HTML из-за отсутствия emoji-шрифта.
- В result видны реальные Telegram identity labels `(#7001)`/`(#6003)`, не
  внутренние service IDs; технических токенов нет.
- Result fallback повторяет tally в двух строках — copy-observation продукта,
  не дефект рендера.

## Русский итог

Visual gap release Reviewer закрыт: на exact candidate `6bc4810a` (2.58.347)
отрисованы preview, confirm и result карточки модерации на 360 и 1024.
Playwright Chromium и независимый Browser Use дали по 6 сценариев и по 6
скриншотов; 240/240 assertions PASS, overflow/клиппинга и внутренних токенов
нет, кнопки реальные и кликаются, цена/срок/цель/эффект совпадают с
независимыми фактами real-L1 S5. Confirm timer исправлен на p2 **3600 s /
60 мин**; p3 600 s не используется. Остаются только явно названные ограничения:
это не официальный Telegram-клиент, result — deterministic fallback, и в
локальном HTML звёздочка заменена на `★` из-за шрифта.
