# Post-deploy независимое ревью r1 — строка RMM-07 (release 2.58.262)

- Задача: `p0-row-media-marker-nameerror-01`, строка `RMM-07` (L00020).
- Роль: независимый Reviewer. Только чтение + запись этого артефакта; карты, `progress_scope.json`,
  продуктовый код и тесты не менялись, новых полных прогонов не запускалось.
- Кандидат/выложенный: `c0db22aa957da51ea39e75b24de3e0dbdc8c1509`; релиз **2.58.262**,
  `deployed_at=2026-11-27T19:12:28Z`, restart 19:12:31Z.
- Состояние прода на момент независимой проверки (2026-11-28T08:50:52Z): **2.58.272** @
  `a2195fe3f` (deployed 2026-11-28T08:14:34Z), `https://admin-bot.duckdns.org/healthz` →
  `{"status":"ok","version":"2.58.272"}`.

## Что проверено (файл + sha256)

| Артефакт | sha256 | Роль |
|---|---|---|
| `plans/features/speech-applicability-core-ux-01/evidence/release-2.58.262/deploy-2.58.262.md` | `08664736eee24fcf01863c82f2726a11d580be1831fa1ec0b8a7902f1275b6af` (совпадает с картой) | факт выката и журнальное окно |
| `plans/features/p0-row-media-marker-nameerror-01/evidence/2026-11-28/SHA256SUMS` | `27d4fbe0b7a62695f959513b38e12e34894b2ceaeb7ade4f591e45485de3b551` (совпадает с картой) | манифест среза; пересчёт здесь: **9/9 OK** |
| `plans/features/p0-row-media-marker-nameerror-01/evidence/2026-11-28/review-r1/review-r1.md` | `aba89dff2b6e5cab36f327878f503da20e006c8b7f9a62e3241d41ca073d29db` | slice-review (pre-deploy) — только контекст |
| `plans/features/speech-applicability-core-ux-01/evidence/release-2.58.262/review-r1/review-r1.md` | `7e32d1a06c45ae6e8d87b77de9ba680bb538502f216c94ed4150c6ea74150237` | delta-review `APPROVED_FOR_DEPLOY` (pre-deploy) — только контекст |
| `plans/features/p0-fts-index-integrity-01/evidence/release-2.58.261/postdeploy-2.58.261.md` | `f493aff9ab011cbaa03c8da97357ebd6ae694b876993cf9f9a9f432fef7fb744` (= `source_sha256` карты) | baseline «до» |
| `plans/features/p0-row-media-marker-nameerror-01/requirements-map.json` | `b9e9114917ed686fd269710aa2b14f78c39aced67b453f6fa5dbe831f57bf4d2` | формулировка приёмки строки |

## Заявленный интервал (артефакт деплоя, выдержка)

`deploy-2.58.262.md`, раздел «Journal window (19:12:31 → 19:29:04 UTC, 16.5 min)»:

> 1281 lines; HTTP 5xx = 0; `Traceback` = 0; ERROR = 2 … `row_media_marker` / `NameError` /
> `speech` / `temperatur` / `legacy fail-open` = 0. The 3 `ERROR`/traceback lines seen at
> 19:12:28 belong to the **old** process (PID 1022067).

Честное ограничение самого артефакта: в этом окне `[direct] reply sent` = 0, то есть direct-путь
в 16.5 минутах не исполнялся — «нет ошибки» там частично объясняется «ветка не вызывалась».

## Независимая проверка прода (read-only, один запрос)

2026-11-28T08:50:52Z, один SSH-запрос без записи, без рестарта, без вызовов провайдеров:
`journalctl -u admin_bot --since "2026-11-27 19:12:00"` → **58 528 строк**, охват
`2026-11-27T19:12:03Z → 2026-11-28T08:50:50Z` (внутри окна: 2.58.262, .263, .264, .270, .272).

| Счётчик | Значение |
|---|---|
| `row_media_marker` | **0** |
| `NameError` | **0** |
| `legacy fail-open` | **0** |
| `[direct] reply sent` | **6** |

Lineage: `git merge-base --is-ancestor c0db22aa9 a2195fe3f` → rc=0;
`git diff c0db22aa9 a2195fe3f -- services/direct_chat_service.py services/media_marker.py` —
**пусто**. Значит, в проде всё окно (включая текущий 2.58.272) исполнялся именно ревьюенный
код с импортом `row_media_marker`.

Вывод: отсутствие `NameError` за ~13.6 ч нельзя списать на «ветка не исполнялась» — за окно
прошло 6 реальных direct-ответов. Это снимает главное ограничение 16.5-минутного окна деплоя.

## Baseline «до»

`postdeploy-2.58.261.md`: окно 16:13:46–16:28:46 UTC, 1338 строк, 3 traceback, из них
**2× `NameError: row_media_marker`** в `direct_chat_service.py:19329`, перехвачены
`legacy fail-open`. Дефект был реален и маскировался fail-open'ом.

## Вердикт: **Approved** (строка RMM-07)

- Артефакт выката фиксирует 0 по всем трём счётчикам сразу после рестарта 2.58.262.
- Независимая проверка сегодняшнего производства подтверждает те же нули за весь период жизни
  фикса, при 6 фактических direct-ответах, и байтовую неизменность фикса в 2.58.272.
- Pre-deploy слайс/delta-ревью использованы только как контекст причины и негативного контроля,
  а не как подмена пост-деплойной проверки.

Проверяемая строка и evidence, которые покрыты: `RMM-07` (`deployed c0db22aa9`, release 2.58.262);
не пересматривались повторно `RMM-01..06, 08` (их доказательства не затронуты этим прогоном).

## Ограничения этого ревью

- 6 `[direct] reply sent` нельзя поштучно отнести именно к ветке «медиа-строка без подписи»;
  дискриминирующим доказательством остаётся негативный контроль review-r1 §7 (удаление импорта →
  ровно `NameError` в `direct_chat_service.py:19330`) плюс байтовая идентичность прода.
- Живое Telegram-сообщение с медиа в реальный чат не инжектировалось (и не должно).
- Артефакт намеренно **не** добавлен в замороженный `SHA256SUMS` (9/9), чтобы не менять уже
  проверенный манифест среза.

## BACKLOG_ONLY (не влияет на приёмку RMM-07)

- Наблюдение строки `RMM-07` в карте приводит «за предыдущие 24 ч было 28 записей `NameError`» и
  «14 legacy fail-open». В артефактах 2.58.262 этих чисел нет; документированный baseline —
  2 traceback в 15-минутном окне 2.58.261. На вывод «0 после выката» не влияет, но число 28/14
  следует либо подтвердить источником, либо убрать из наблюдения.