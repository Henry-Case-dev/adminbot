# Независимая приёмка сборки — release 2.58.292 (image-edit execution + self-diag source-reader)

- **Кандидат:** `5e1fcc12678530c44fb1b17fe5255e82c91c60a7` (tree `7346e45b454cf182c37eecc7fd6cd31a6a2438ef`), ветка `release/2.58.292`.
- **База / откат:** `bfea4f1646adf9f678f3070f08d6b447dafb2aa6` (production 2.58.291), code-only rollback всей сборки.
- **Источники (оба с APPROVED_FOR_RELEASE_PREPARATION):**
  - image-edit: `b1303eefbde98e1f7c167695ee9056149d2bd28f` (tree `6c1ff56be746d867be993107e3cc44f91764ebdc`), review `14814e1d0`;
  - source-reader: `52a54fda9b4cafc5552fe759e14d6283a0727a3c` (tree `6bdc1064da4cc1a2b51d5f8b73d823c449e6c8b4`), review r2 `3bdbea586`.
- **Вердикт: APPROVED_FOR_DEPLOY** (по коду `5e1fcc12…`). Блокирующих findings нет. Этот отчёт — docs-only коммит поверх; он не является частью проверенного кода.
- Live E2E в «Тестовой», identity/health/disk и effective prod-state **не проверялись здесь** — это deploy-stage (список ниже).

## 1. Union двух одобренных наборов — воспроизведено независимо

Все диффы считались мной заново (`git diff`, нормализация тел hunks: заголовки `@@` и строки `index` убраны, остальное сравнивалось побайтово).

| Направление | Файлов | Hunks | Тела hunks |
|---|---|---|---|
| `b1303eefb..be8c565f2 -- services tests` vs `bfea4f164..52a54fda9 -- services tests` | 4 / 4 | **15 / 15** | **идентичны** |
| `52a54fda9..be8c565f2 -- services tests` vs `bfea4f164..b1303eefb -- services tests` | 6 / 6 | **21 / 21** | **идентичны** |

Совпадение пофайловое: `direct_chat_service.py` 9/9, `tool_router.py` 3/3 и 6/6, `test_diagnostic_probes.py` 1/1, `test_selfdiag_corrective_research.py` 2/2, `direct_execution.py` 8/8, `direct_l1.py` 1/1, новый `test_direct_execution_image_edit_derivation.py` 1/1, `test_p0_media_phantom_intent.py` 2/2. Ни один hunk не потерян и не переписан.

Полнота по дереву (не только по `services tests`):
- `git diff --name-status 52a54fda9..be8c565f2` → только 6 файлов кандидата 1 (`D plans/reports/self-diag-source-reader-review-r1.md` + 4 product + новый тест + `test_p0_media_phantom_intent.py`);
- `git diff --name-status b1303eefb..be8c565f2` → только 4 файла кандидата 2.

Blob-идентичность single-source файлов на HEAD: `direct_execution.py` `d92e6e3895ba…`=c1; `direct_l1.py` `10e848dc8e4e…`=c1; `test_direct_execution_image_edit_derivation.py` `aaec19977e86…`=c1; `test_p0_media_phantom_intent.py` `4d4fba183e973…`=c1; `test_diagnostic_probes.py` `b4da5bff61cb…`=c2; `test_selfdiag_corrective_research.py` `ef16b0b37989…`=c2.

Дополнительно проверено, что смешение не создало семантической склейки: hunks кандидатов лежат в **непересекающихся** диапазонах (`direct_chat_service.py`: c1 7097/15744–15778, c2 268/7339/9132/9858–10045/20159/20613; `tool_router.py`: c1 8545–8799, c2 6892–6968), оба набора реально активны в коде HEAD (`register_intake_assets` + `_resolved_media_target_id`; `turn_announced_tools`, восстановление схем, наблюдаемый `L1_CAPABILITY_REJECTED`, flattening аргументов `inspect_runtime`).

## 2. Отклонения от источников

- Кандидат 1 net diff `bfea4f164..b1303eefb`: **6 файлов**, включая `tests/test_p0_media_phantom_intent.py` — соответствует §5 review `14814e1d0`.
- Кандидат 2 продуктовый diff `…-- services tests`: **4 файла** (2 сервиса + 2 теста) — соответствует review r2 `3bdbea586`; пятый файл net diff — сам review-отчёт.
- Review-коммиты `14814e1d0`, `4cc3621e0`, `3bdbea586` меняют **только** `plans/reports/*` (проверено `git diff-tree`), в product-путях их нет.
- Прочего в сборке нет: HEAD отличается от базы ровно на 13 файлов кода/доков + assembly-отчёт.

## 3. Версия 2.58.291 → 2.58.292

- `git show --stat d5733d652` — **5 файлов / 9 строк** (+9/−9), отдельный version-only коммит, как в 2.58.291 (`4a182289c`).
- Обратная замена `bytes.replace(b"2.58.292", b"2.58.291")` в каждом из 5 файлов даёт blob **побайтово равный** base — подтверждено для всех 5 (`reverse_equal=True`), вхождения 1/1/3/3/1.
- Runtime: `from config.settings import APP_VERSION` → **2.58.292**.
- Исторические упоминания `2.58.291` (`services/*` LIVE-комментарии, tests, evidence, предыдущий assembly) **не переписаны** — проверено `git grep`.
- Прошлый bump переписывал ровно тот же набор (включая docstring «Прод-база» в `test_q07_field_stats.py`) — отклонения от принятой схемы нет.

## 4. Scope и откат

14 файлов в `bfea4f164..HEAD`: 8 source/test + 5 version-only + assembly-отчёт. Нет `prompts/`, `media/`, `requirements*`, `database.py`, `services/migrations/`, `handlers/`, `docker/`, `web/`. DDL (`CREATE/ALTER/DROP`) в диффе `services/` — 0. Откат — deploy `bfea4f164`, схема/данные/настройки/секреты не меняются.

## 5. Тесты — собственные прогоны (venv 3.12)

| Прогон | HEAD | База `bfea4f164` |
|---|---|---|
| target: derivation + selfdiag_corrective + diagnostic_probes | **121 passed, 2 failed** (27.8 c) | те же 2 узла падают (`_Stub._l1_reply_block() got an unexpected keyword argument 'preserve'`, `direct_chat_service.py:9210`) |
| direct-профиль (15 `test_direct*.py`) | **461 passed, 7 failed** | те же 7 node id падают (7 failed) |
| image-профиль (14 `*image*.py`, `--timeout=300`) | **435 passed, 1 failed** (`test_cfg02c_image_isolation::TestSharedCeilingHonesty::test_usage_breakdown_separates_user_and_cover`) | тот же тест падает |
| `test_p0_media_phantom_intent.py` (изменённое ожидание) | **12 passed** | — |
| Oracle: новый файл скопирован на базу | — | **11 failed, 1 passed** (реальный RED, не тавтология) |

`compileall -q services tests web` → exit 0; `python -m tests.routes_contract --check` → `CHECK OK`; `APP_VERSION` импортируется. Наборы падений на базе и кандидате идентичны — новых регрессий сборка не вносит.

## 6. `git diff --check`

Один известный дефект: `tests/test_direct_execution_image_edit_derivation.py:486: new blank line at EOF.` **Решение: допустимо для этого релиза.** Файл побайтово равен blob одобренного кандидата 1 (`aaec19977e86…`); «исправление» изменило бы уже проверенный артефакт ради style-нита без runtime-эффекта. Фиксируется как non-blocking N1.

## 7. Non-blocking наблюдения

- **N1** blank line at EOF в новом тесте (см. §6) — принято сознательно, приоритет blob-равенству с одобренным кандидатом.
- **N2** В дереве релиза нет двух review-отчётов кандидатов (они адресуются SHA `14814e1d0`/`3bdbea586`); так же было в 2.58.291. На проверяемый код не влияет.
- **N3** В assembly-отчёте direct-профиль перечисляет 6 имён при заявленных 7 падениях; седьмое — `test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit` — мной проверено как pre-existing на базе. Неточность перечисления evidence, не дефект кода.

## 8. Deploy-stage (обязательно, не выполнено здесь)

1. **Identity/health/disk:** deploy точного SHA (код `5e1fcc12…`; docs-only коммит этого отчёта допустим только если `git diff 5e1fcc12..<sha> -- . ':(exclude)plans/reports'` пуст), effective `APP_VERSION=2.58.292`, `/healthz` 200, `manage.py disk audit`, свободное место, штатный cleanup.
2. **Live E2E «Тестовая»** (`config/test_environment.py::TEST_CHAT_ID`, `assert_test_chat()` до отправки):
   - (a) фото + caption «отредактируй это изображение: сделай фон синим» → **ровно одно** отредактированное фото; нет SVG, «не удалось скачать», советов про сторонние сервисы; ровно один reserve и один commit (`image_reservation source=edit status=committed`), один артефакт в `bot_output_ledger`/`mca_media_assets`;
   - (b) «посмотри свой код» → `read_source_code` `status=ok/verified` с реальным commit, без `L1_CAPABILITY_REJECTED tool_not_active` для `read_source_code`/`inspect_runtime` и без `unknown_tool_argument`;
   - (c) негатив «отредактируй это изображение» без картинки → честное сообщение, без provider-вызова и отправки;
   - корреляция ledger/receipt, затем удалить только свои сообщения через `tools/telegram_e2e`.
3. **Транспорт:** тестовая сессия должна быть авторизованным durable browser profile (или Telethon, если авторизован); при недоступности — честно фиксировать gap, live-прогон не выдавать за выполненный.
