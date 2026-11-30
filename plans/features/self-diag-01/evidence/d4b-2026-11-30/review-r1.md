# SELF-DIAG-01 · D4-B · независимое ревью r1

**Кандидат:** `adf6a787c2fbc84d687830a9bd7b669d70b3b15b`
**Родитель / база:** `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (= production 2.58.276)
**Evidence tip:** `a1bf3ab80999e732851ae182cbfecba0720102cf` (2 файла evidence, продукт не менялся)
**Вердикт:** **APPROVED_FOR_RELEASE_PREPARATION**
**Ревьюер не деплоил, не делал push/SSH и не менял продукт.**

---

## 1. Что именно проверено (exact candidate)

`git show --stat adf6a787c` → ровно два файла, родитель один:

| Файл | numstat | sha256 в дереве кандидата |
| --- | --- | --- |
| `services/source_reader.py` | `132 7` | `0bebfd4befc49bddbbb4ad9cbd7bc5661b014eddf8116f11c13a003003dbd6cd` |
| `tests/test_source_reader_diagnostic_egress.py` (new, 337 строк) | `337 0` | `fca2e6f4299a35a01e22c5703b3d4c9db4b73040693a230c67bed76233f35104` |

Оба sha256 совпадают с заявленными в `binding-d4b-…md §3`; `132/7` и `337/0` совпадают с §3.
Посторонних продуктовых/тестовых изменений, settings, flag, schema, migration нет.
`a1bf3ab80` добавляет только `evidence/d4b-2026-11-30/README.md` и binding (125 строк).

## 2. Контракт слайса

| Пункт задания | Результат |
| --- | --- |
| Не утекают credentials/secrets в evidence/output диагностического чтения | Выполнено для «секретных значений» в смысле проекта: аргументы, retries, structured messages, source references, stage-трассы (`source_reader.py:2708-2715`, `2373-2458`, `2359`, `2363-2367`, `1004-1006`, `1012-1015`) |
| Переиспользование существующих компонентов, без второго fetch-слоя/реестра/executor | Выполнено: единственный sanitizer `services.evidence_bundle.sanitize_text → services.log_ring.sanitize` (`2373-2388`); провайдеры, `SafeFetcher`, identity и local-first routing не менялись; `run()` остаётся единственной точкой `_run` |
| Поведение для не-диагностических вызывающих сохранено | Выполнено: единственный production-вход в `run()` — модель-инструмент (`tool_router.py:4311`, инстанс `4484`); `handlers/checkup.py:255` и `direct_chat_service.py:7153` используют только `resolve_self_repo_identity`; 444 затронутых существующих теста зелёные |

Граница «данные vs диагностика» реализована: `snippet`/`line_text` — данные исходника и не маскируются (`2395`, `2398-2412`); конфигурационные/credential-файлы по-прежнему отсекаются `path_is_denied` ДО чтения (подтверждено тестом и собственным прогоном, §4.3).

## 3. Собственная проверка кода (не по описанию)

- `services/source_reader.py:2708-2715` — маскирование `url/repo/query/context_query/ref/path/symbol/language` выполняется **до** `parse_source_url`, вызовов провайдера, `_progress_id` и сборки payload. Значения, извлечённые из opaque cursor (`2699-2701`), проходят ту же точку.
- `2430-2458` — egress пересобирает payload рекурсивно; `path`/`matches[].path`/`files[].path` сравниваются с исходными, и при маскировке снимается `verified/verified_url/source_id` (`2415-2428`). Счётчики не меняются: `matches_payload` (`4762-4769`) отдаёт по записи на совпадение, маскировка не удаляет элементы.
- `1003` — `self.detail` остаётся дословным (закрытый тег для `_outcome_for_error`); маскируются только `str(exc)` и `to_payload()`. Логика исходов не ломается — подтверждено собственным прогоном теста и чтением `_outcome_for_error`.
- `3973-4001` — если resume-путь пришлось бы маскировать, курсор не кодируется: `cursor=""`, `remaining=true`, `reason="source_reference_redacted"` (честный отказ вместо утечки).
- `tool_router.py:4538/4592` — сырые аргументы используются только для in-memory сверки reuse-указателя; в evidence сохраняется payload, уже прошедший egress. Обходного канала записи сырых секретов нет.
- `logger.*` в `source_reader.py` (353, 866, 870, 2749, 2998) не печатают аргументов запроса/URL/ответов; stage-трассы идут через `_emit_stage` с маскировкой.

## 4. Выполненные команды и реальные числа

Интерпретатор: `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (3.12.0), cwd = worktree кандидата; `import services.source_reader` подтверждён из worktree.

### 4.1 GREEN на кандидате
```
pytest tests/test_source_reader_diagnostic_egress.py -q
→ 8 passed in 10.67s
pytest tests/test_smart_e_local_first_source.py test_smart_corrective_source_reader.py \
       test_deploy_identity_d4b.py test_deploy_identity.py test_evol_source_reader.py \
       test_smart_c1_source_reader_limits.py -q
→ 258 passed in 15.60s
pytest tests/test_deploy_identity_d4c.py test_diagnostic_probes.py test_evidence_bundle.py \
       test_self_diag_golden.py test_caps_tool_results.py -q
→ 173 passed in 40.40s   (+8 egress = 181, как в binding §4.2)
pytest <14 затронутых suites + новая egress, 16 файлов> -q
→ 2 failed, 540 passed in 29.14s
```

### 4.2 Независимый RED (свой worktree базы, не прогон Builder'а)
Создан отдельный worktree `WorkspaceData/worktrees/d4b-review-base-30ec9a024` (detached `30ec9a024`, `git status` чист), в него скопирован **только** новый тестовый файл:
```
pytest tests/test_source_reader_diagnostic_egress.py -q
→ 6 failed, 2 passed in 10.65s
```
Те же 6 падают по существу контракта (маскирование query/path/ref, маскированная ссылка на совпадение, удержанный курсор, detail в сообщении исключения); 2 зелёных — стражи `path_is_denied` (SD1-D2-25/D4-13) и pinned identity (SD1-D4-07). Совпадает с заявлением коммита и binding §4.1.

### 4.3 Собственные пробы (вне тестов)
- Реальный `SourceReader.run` на синтетическом дереве: файл `services/leaky.py` с маркером-секретом → `snippet` содержит маркер дословно, **метаданные — нет**, `path`/`verified` не подменены. Граница «данные vs диагностика» работает как задокументировано.
- Запрос `"marker <secret>"` → `payload["query"] == "marker ***"`, в метаданных секрета нет.
- `_sanitize_diagnostic_text` на нормальных входах (`https://github.com/psf/requests/blob/main/src/requests/sessions.py`, `src/requests/sessions.py`, `orchestrator`, `services/source_reader.py`, `ledger.reconcile.marker`) — **без изменений**.
- Маскируются: `postgresql://u:p@h/db → postgresql://***@h/db`, `Authorization: Bearer … → … ***`. `x?access_token=abc123` — **не маскируется** (см. N2).
- Opaque cursor: на 20 000 случайных base64url-токенах длиной 420 символов маскировка задела **3** (`_PREFIX_RE`, `log_ring.py:35`) — см. N1.

### 4.4 Механика
```
python -m compileall -q services/source_reader.py tests/test_source_reader_diagnostic_egress.py → exit 0
git diff --check 30ec9a024 adf6a787c → exit 0
git diff --numstat 30ec9a024 adf6a787c → 132 7 services/source_reader.py; 337 0 tests/…
```

### 4.5 Базовая линия (не блокирует)
`tests/test_selfdiag_corrective_research.py` — 2 падения, **идентичные на базе** `30ec9a024`:
`TypeError: _l1_reply_block() got an unexpected keyword argument 'preserve'`
(`services/direct_chat_service.py:9157` против устаревшего stub в тесте). На базе: `2 failed, 26 passed`; на кандидате — те же два теста и та же причина. К `source_reader` отношения нет; не трогалось.

## 5. Замечания

Блокирующих дефектов контракта, утечек секретов, регрессий нормального чтения или отсутствия существенных доказательств **не найдено**.

**N1 (non-blocking, реальный дефект нового пути).** Сплошная маскировка egress применяется и к машинным токенам: `continuation.cursor`/`continuation.next_arguments.cursor` (`source_reader.py:3983-4001`, маска на `2430-2458`) и `idempotency_key` (`2772`). Cursor строится из уже маскированных входов, поэтому маскировать его нечего, но при случайном совпадении с шаблоном `_PREFIX_RE` (`log_ring.py:35`) токен портится и при возврате даёт честный `cursor_invalid` — потеря продолжения, не утечка. Измерено: 3/20000 (~0.015%) на 420-символьных base64url. Рекомендация: исключить листья `cursor`/`idempotency_key` из egress-маски (они производные от уже санитизированных значений).

**N2 (наблюдение, не нарушение).** Общие `?access_token=`/`?token=` значения не маскируются: sanitizer проекта знает literal-секреты каталога, bearer, `sk-/gsk-/or-/tvly-`, URI-credential. Требование SD1-D2-29 говорит о «секретных значениях»; binding §5 честно сужает гарантию до configured secret values. Расширение правил — изменение общего `log_ring`, а не этого слайса.

**N3 (наблюдение, унаследовано).** `_PREFIX_RE` содержит префикс `or` (OpenRouter), поэтому легитимные имена вида `or-defaults.yaml → or-***.yaml` маскируются (проверено). В этом репозитории маловероятно; правило не введено этим кандидатом.

**N4 (пробел тестов, non-blocking).** Новая сюита не фиксирует границу «snippet дословен»: будущий рефакторинг, который начнёт маскировать `snippet`, оставит все 8 тестов зелёными, но сломает точность чтения и инвариант «snippet — точная подстрока». Также нет прямых тестов на маскирование `url`, `context_query`, `symbol`, `language` (в коде они маскируются, `2708-2715`). Нормальное поведение чтения покрыто существующими 440+ тестами.

## 6. Что этим ревью НЕ подтверждено

Не VERIFIED, не deployed. Кандидат не проверялся на production, live-поведение диагностических ответов не оценивалось. `SD1-D4-09`, `SD1-AC-03`, `SD1-AC-17` остаются live/D4-C; `SD1-D2-29b` (preview/caching) остаётся D6 — как и заявлено в binding §5.

## 7. Чистота

Временный worktree базы и probe-скрипты в `%TEMP%` удалены после проверки; в репозиторий и на production временные артефакты не создавались.