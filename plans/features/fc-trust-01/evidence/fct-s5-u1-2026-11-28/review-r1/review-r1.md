# Reviewer R1 — S5 U1 (даты доказательств в Writer payload), FC-TRUST-01

- Дата: 2026-11-28. Reviewer правок не вносил.
- Кандидат: product `a0a34dcd32a3c55004c0f4c1f88cc9b2283391ae`; ветка `feat/fct-s5-u1-writer-dates-2026-11-28`;
  tip `dd75a9e6769e9a86bb7ed0a8511702478421907b` (после product — только evidence).
- База: `9709b14af` (2.58.267); ancestor true. Worktree чистый до/после; мутация восстановлена.
- Контракт: `fct-s5-s6-scoping-2026-11-28/scoping.md` §S5 + D-S5-1.
- Evidence: `.../fct-s5-u1-2026-11-28/implementation.md`
  sha256 `9dcf55276174466e787b6a192dc3108bc0fc1448b7645e03d7cd51b7213357b9` (подтверждён),
  коммит `7828ee4cb` — подтверждён.

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

Блокирующих findings нет: дельта ровно 2 файла, промпты байт-в-байт, даты берутся только из уже
собранного evidence, unknown остаётся отсутствующим, `retrieved_at` не подменяет `published_at`.

## Проверено

1. **Источник дат.** `_writer_dates_payload(evidence, env)` в `_temporal_verbalize` (Writer,
   строка 4608+; вызов — только там): `original_publication` из `original_posted_at` строки с URL,
   иначе из уже установленного `env.original_published_at`; `evidence[]` — `published_at`,
   `original_posted_at`, `claim_period` (существующий `_human_evaluated_period`), `retrieved_at`,
   `timezone`, humanized `date_source`/`date_confidence`. Новых запросов/LLM/LLM-стадий нет.
2. **Unknown.** `_fmt_writer_date(None|""|0|битое)` → `""`; пустой item не добавляется; пустой блок
   → ключа `dates` нет. Подстановки `now()` нет по построению (подтверждено мутацией).
3. **`retrieved_at` ≠ `published_at`.** Отдельный ключ item; `published_at` формируется только из
   `row["published_at"]`; строки без URL пропускаются целиком (и для `original_publication`, и для
   `evidence[]`); формат `ДД.ММ.ГГГГ` (UTC), как существующий `period`.
4. **Технические коды.** В payload попадают только человеческие подписи из `_WRITER_DATE_SOURCE_
   HUMAN`/`_WRITER_DATE_CONFIDENCE_HUMAN`; `unknown`/`date_parse_failed`/неизвестные коды
   отбрасываются (тест: `provider` отсутствует в JSON).
5. **Промпты/формат.** `factcheck_prompts.py` sha256 `4cd1e893d8c5fed8566ed242af1b1c54d90da91d71
   bd6dd7b782f1415dde1bb4` — совпадает с каноном и тестом; `renderer`/`orchestrator`/`handlers`/`web`/
   `config` не тронуты; DDL 0; карты/`progress_scope`/`workflow_state` в diff отсутствуют. Формат
   публикации не менялся (изменён только вход Writer'а).

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `test_fc_trust_s5_writer.py` + `test_fc_trust_render.py` + `test_fc_trust_s4_evidence.py` + `test_fc_trust_verdict.py` | **98 passed** (14.92 s; новый файл = 8) |
| 2 | RED: база `9709b14af` + новый тест | **4 failed, 4 passed** — совпадает с Builder |
| 3 | Негативный контроль: `_fmt_writer_date` возвращает today для unknown | **3 failed** (`test_unknown_dates_add_no_field_and_no_now`, `test_retrieval_date_never_replaces_publication_date`, `test_rows_without_url_do_not_become_publication_dates`), 5 passed; файл восстановлен |
| 4 | Диф продукта `9709b14af..a0a34dcd3` | 2 файла (service +122, новый тест), DDL 0 |

## Findings

### B-1 — BACKLOG_ONLY: `retrieved_at` temporal-строк — время сборки строки, а не открытия документа
`temporal_factcheck.evidence_rows_from_refs` (существующий код S4) ставит `retrieved_at=int(time.time())`
всем строкам, включая snippet-only. `ClaimEvidence.retrieved_at` для неоткрытого сниппета = `None`;
Writer же получает «получено <дата>» и для сниппета. Контракт S5 («retrieved_at не выдаётся за
published_at») не нарушен — поля раздельны, — но семантика «получения» для сниппета мягко вводит в
заблуждение. Уточнить в S5-U2/S6 (пробрасывать `opening_meta`-основание или не давать retrieved_at
для неоткрытых). Не блокирует.

### Наблюдение
`original_publication` берёт `original_posted_at` первой строки с URL; при разнородных оригиналах
(репост + оригинал) выбор зависит от порядка evidence. Для текущего payload достаточно (Writer видит
и даты отдельных доказательств), но при S5-U2 стоит брать дату оригинала предмета, а не первой строки.

## Статусы строк

- **FCT-801 = VERIFIED** — согласен: даты Writer'а детерминированы, unknown отсутствует, промпт-канон
  не изменён.
- **FCT-304 = VERIFIED** — согласен по scoping (детерминированный инвариант чанкования; render-набор
  35 passed, кандидат его не менял).
- **FCT-804 = VERIFIED** — согласен: серверные заголовок/метки/ссылки не тронуты, `reason`/`ev-N` не
  публикуются (render-тесты), повтор тела отсутствует.
- **FCT-802/803/805 = REVIEW** — согласен: проза/живой прогон.

## Ограничения доказательств

- Живой Writer-прогон (LLM) не выполнялся: проверены payload и структурные тесты; поэтому 802/803/805
  остаются REVIEW.
- Telegram-публикация проверена текстовым уровнем; Playwright/Browser Use неприменимы (нет веб-маршрута).
- Широкий набор Builder'а (876) не перепрогонялся; проверены 4 связанных файла, RED на базе, мутация.
- Временный base-worktree создан штатно и удалён без `--force`; worktree кандидата чистый.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`; B-1 — backlog; статусы: 801/304/804 VERIFIED, 802/803/805 REVIEW.