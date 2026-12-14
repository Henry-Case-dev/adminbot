# RELEASE-TG-VISUAL-347-01 — Telegram-карточки модерации

Дата: 2026-12-14. Роль: non-author visual executor. Продукт, очередь,
release-worktree, production, Telegram/Stars не изменялись; evidence только
в этом каталоге.

## Identity

| Что | Значение |
|---|---|
| Кандидат | `6bc4810a8fa164d9918e99126fc8a754851b3302` |
| Tree кандидата | `56cd7ecb35c98f3dc3435561d2e9572242d0a715` |
| Code candidate | `7a0694942b888d6afa876ab0eab13f7244017632` |
| Tree code candidate | `4534099541956190bd58813ab6a6f5c97fc91a04` |
| Moderation fix | `74fcbadcfcdce7e44f12365b5391d519288b764e` |
| Tree moderation fix | `43e547f67eee9dfbaaa246c6c73717255cc95e18` |
| База | `255a8d143cc13b577590b9c6b2e68048c35c23a0` |
| Версия | `2.58.347` (`APP_VERSION`) |
| Worktree кандидата | чистый exact-candidate checkout; identity пересчитан в `identity.json` |

Проверено: `git rev-parse` HEAD/tree, дерево `7a069494`, дерево `74fcbadc`,
`git diff-tree -r --name-only 6bc4810a` (только `evidence/`), чистота
кандидата, `APP_VERSION=2.58.347`. Восемь UI-файлов модерации на `74fcbadc` и
`7a069494` **байт-идентичны** (`identity.json` → `ui_file_binding`): intent,
intake, panel, vote lifecycle, votes, telegram markup, оба handler-файла.
Поэтому real-L1 данные точного moderation fix применимы к exact candidate:
изменился только version bump и evidence.

## Карточки

Одна связная история: цель `@u6003` / Сергей, запрет медиа на **2 дня**,
цена **75 ⭐**, голосование **3 за / 0 против**, эффект **applied**, окончание
**16.12.2026 11:38 UTC**. Источник — real-L1 `S5 p2` из
`evidence/moderation-fix-d08e-r3/real-l1/s5-run/reverse_report.json`
(product `74fcbadc`, real product handlers; UI-код байт-идентичен exact
candidate). S2 остаётся в source binding как ранее проверенная карточка
владельца; для трёх стадий выбран S5 p2, потому что в S2 нет оплаты и
result, и preview/confirm/result были бы из разных сроков.

| stage | Что показывает | Источник текста/кнопок |
|---|---|---|
| `preview` | карточка предложения: «Запретить @u6003 отправлять медиа на 2 дня?», 75 ⭐, возврат; кнопки «Оплатить 75 ⭐» / «Изменить» / «Отмена» | real-L1 S5 p2 reply + exact candidate `services.shop_panel.intake_view` (текст и кнопки сверены с captured reply byte-for-byte) |
| `confirm` | native poll «Запретить Сергей отправлять медиа на 2 дня?» + «За»/«Против» + «Открытое голосование, 60 мин»; платёжное подтверждение «Оплачено: 75 ★ / Одобрено… возврат» и кнопка «Отменить предложение» | real-L1 S5 p2 facts; exact candidate `ShopVoteLifecycle._send_control`, `moderation.build_question`; poll options/timer из фактического `send_poll` контракта |
| `result` | итог: «Голосование прошло: 3 за, 0 против. Действие выполнено…», цель, срок 2 дн., окончание, эффект | real-L1 S5 p2 facts; exact candidate `ShopVoteLifecycle._result_facts` + `_render_factual_fallback` + `telegram_markup.render_telegram_html` |

`confirm` — это два реальных сообщения одного этапа (native poll + связанное
подтверждение оплаты), как их отправляет кандидат. `result` — реальный
deterministic fallback-путь результата; обычный Writer-текст зависит от
модели и в этот локальный рендер не подставлялся.

## Проверки

| Движок | Браузер | Артефакты |
|---|---|---|
| Playwright (Python, Chromium) | Chromium `160.0.8195.19`, headless, отдельный browser context на ширину | `pw/*.png` (6), `pw/*.json` (6), `pw/checks.json` |
| Browser Use (local Chrome via CDP) | Chrome `156.0.8078.129`, headless, независимый browser/profile, DPR 2 | `bu/*.png` (6), `bu/*.json` (6), `bu/checks.json` |

Ширины: **360** и **1024** CSS px; высота 900. Итого **6 сценариев** на
движок, **12** сценариев и **12** PNG. В каждом сценарии **20 assertions**:
viewport, document/body overflow, overflow nodes, видимость и внутренний
overflow bubbles, реальные `<button>` (tag/type/disabled/visible), отсутствие
clip, совпадение labels и actions, отсутствие внутренних токенов, отсутствие
hex service ID, наличие ожидаемых фактов, contrast текста/кнопок, размер
шрифта, доставка кликов и совпадение кликнутых labels. Итого **240/240
assertions PASS**, failed scenarios **0**.

Ключевые результаты:

- `overflow=false` для всех 6 сценариев; `overflowNodes=[]`; ни одна кнопка не
  обрезана; все кнопки — реальные `<button type="button">`, клики доставлены.
- Внутренние токены: `fingerprint`, `capability`, `target_user_id`,
  `media_restrict`, `callback_data`, JSON braces, hex service ID — **0 hits**.
- Цена/срок/цель/эффект присутствуют и совпадают с независимыми фактами S5:
  75 ⭐, 2 дня, `@u6003`/Сергей, 3/0, applied, until `1797421139`.
- Poll timer confirm — **p2 3600 s / 60 мин**, не p3:
  `events.jsonl` p2 `open_period=3600` и
  `vote_policy_snapshot.poll.duration_seconds=3600`; p3 600 s в рендер не
  попадает. `verification.json` сравнивает footer/`open_period` с p2, а не с
  тем же render-значением.
- Contrast: текст `13.33`, кнопки `10.86`; font-size 15 px.
- Скриншоты PW: 360×900 / 1024×900. BU: 720×1800 / 2048×1800 (DPR 2, CSS
  viewport тот же 360/1024). Файлы BU не совпадают с PW по байтам и размерам —
  это отдельный движок/профиль, не копия PW.

## Source binding

`identity.json` содержит:

- точные commit/tree кандидата, code candidate, moderation fix и базы;
- `ui_file_binding`: git blob + SHA256 каждого moderation UI-файла на
  `74fcbadc` и `7a069494`, все `same=true`;
- `source_evidence_sha256`: 86 файлов существующего
  `evidence/moderation-fix-d08e-r3` (README, source, real-L1, visual
  HTML/PNG/report) с SHA256 и размером. Локальная проверка `sha256sum -c` этого каталога — OK;
- `cards.json` → `source_binding` и `independent_expectations` (75, 172800,
  6003, 3/0, applied, until 1797421139, vote/order IDs, p2 poll 3600 s);
  `source_binding.p2_events`/`p2_poll_id` указывают точный источник таймера,
  `p3_poll_seconds_not_used=600` фиксирует, что p3 не использован.

`html/*.html` содержат только карточки; exact product callback data лежит в
`data-callback` (не видимый текст) и продублирован в `cards.json`.

## Integrity

`verification.json` пересчитывает независимо: commit/tree кандидата и code
candidate, `APP_VERSION=2.58.347`, byte-идентичность 8 UI-файлов, 86 SHA256
исходного real-L1/visual evidence, p2 `open_period=3600` из events и
`duration_seconds=3600` из quote, 12 per-card JSON, 12 PNG, отсутствие
overflow/token hits и различие байтов PW/BU. `SHA256SUMS` покрывает все файлы
этого каталога. `logs/secret-scan.log` — path-only secret scan, `CLEAN`
(0 findings; значения не печатались).

## Воспроизведение

```bash
# exact candidate checkout (read-only import)
CANDIDATE_WORKTREE=/path/to/exact-6bc4810a \
PYTHONDONTWRITEBYTECODE=1 /scratch/oc-abvenv312/bin/python \
  evidence/release-2.58.347-tg-visual/scripts/build_cards.py

# Playwright (Chromium)
PYTHONDONTWRITEBYTECODE=1 /scratch/oc-abvenv312/bin/python \
  evidence/release-2.58.347-tg-visual/scripts/run_pw.py

# Browser Use: serve html/ on 127.0.0.1:47831, then in browser_exec:
exec(open('/workspace/adminbot/evidence/release-2.58.347-tg-visual/scripts/run_bu.py').read())

# Integrity
python3 evidence/release-2.58.347-tg-visual/scripts/verify_evidence.py
```

`build_cards.py` не пишет в candidate worktree (проверяет `git status` до и
после импорта); временный HTTP-сервер останавливается в `run_pw.py`/после BU.

## Gaps / честные ограничения

1. **Не официальный Telegram-клиент.** Это локальный Chromium-рендер
   Telegram-подобной поверхности; native poll chrome, официальный клиент,
   реальные Stars/платёж и доставка не проверялись. Закрыт именно visual gap
   «PW + независимый Browser Use на exact candidate», а не live Telegram.
2. **Result — deterministic fallback**, не Writer-текст. Обычный Writer-ответ
   зависит от модели; он не подставлялся, чтобы не выдавать canned-текст за
   exact candidate.
3. **Glyph substitution.** В контейнере нет emoji-шрифта, поэтому `⭐` в
   локальном HTML заменён на `★`; captured product text/buttons и
   `cards.json` сохраняют реальный `⭐`. В `confirm` продукт сам использует
   `★`.
4. **Числовые Telegram identity labels.** В result видны `(#7001)` и
   `(#6003)` — это реальные identity labels продукта (инициатор/покупатель/
   цель), не internal service IDs. Технические hex/order/session/fingerprint
   токены отсутствуют.
5. **Result fallback повторяет tally** «3 за, 0 против» в lead и в строке
   «Голосование». Это текст продукта, не добавление рендера; отмечено как
   non-blocking copy observation.
6. **Synthetic facts.** Участники/чат/голоса — из real-L1 S5; реальные
   Telegram-пользователи и Stars не затрагивались.
