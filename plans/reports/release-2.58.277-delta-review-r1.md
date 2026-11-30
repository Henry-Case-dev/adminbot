# Release 2.58.277 — independent combined delta review r1

Дата: 2026-12-01
Роль: независимый Reviewer (read-only по продукту; без SSH/deploy/push)
Кандидат: `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376`, tree `bd733ccb8fe57ebfddb4755e59fc2c365213c6d6`
Product assembly tip: `7f916b1486ff1395d48c4742f9ba51114ebc7dcb`, tree `bb26b8187aa9fd91c5954c692586d453490f6108`
База: `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (= production 2.58.276)
Worktree: `...\release-2-58-277-14c3804f5eb4-7c2dce29` (clean, кроме отсутствующего здесь review-файла)

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.**

Ассамблея байт-в-байт совпадает с двумя одобренными дельтами и version-only bump; независимый прогон подтвердил
заявленные числа, RED-поведение новых тестов и то, что 19 падений «грязного» батча вызваны предсуществующим
test-process leak, а не этим дельтом. Блокирующих дефектов контракта, утечек, регрессий и отсутствия
существенных доказательств не найдено.

## 1. Точная ассамблея

`git diff --name-status 30ec9a024 56fcd0a3` — ровно 22 пути, без посторонних product/test/settings путей:

- D4-B: `services/source_reader.py`, `tests/test_source_reader_diagnostic_egress.py`;
- D4-B evidence: `plans/features/self-diag-01/evidence/d4b-2026-11-30/README.md`, `.../binding-d4b-adf6a787c...md`;
- FCT-221: `services/factcheck_planner.py`, `services/factcheck_service.py` + 8 изменённых тестов + новый
  `tests/test_fc_trust_fct221_corrective.py` + `plans/features/fc-trust-01/evidence/fct-221-corrective-2026-12-01/corrective.md`;
- version-only: `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`,
  `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`;
- `plans/reports/release-2.58.277-combined-predeploy-evidence.md`.

Коммиты ассамблеи: `163b0dd13` (D4-B), `72b6752f5` (D4-B evidence), `6f9acf410` (FCT-221 r1),
`717126da7` (FCT-221 r2), `7f916b148` (bump), `56fcd0a3` (evidence). Исходные reviewed-коммиты не являются
ancestor'ами собранной ветки — это ожидаемо для cherry-pick; идентичность подтверждена patch/blob-равенством:

| Проверка | Результат |
| --- | --- |
| `git diff 30ec9a024 adf6a787c -- services/source_reader.py` vs `... 56fcd0a3` | SHA-256 `52CE1E810B6C4A4FE4501B4A208785A62D8E7CF419B2940B0EEB83404D752ED0` (both) |
| `git diff adf6a787c 56fcd0a3 -- services/source_reader.py` | 0 строк |
| `git diff 30ec9a024 56fcd0a3 -- <12 FCT-221 paths>` vs `git diff 30ec9a024 3c222128 -- <same>` | SHA-256 `EAD76676F704D0FC45BA0362721856547D122C5D616880BD85812E95F48B5346` (both) |
| FC1: `30ec9a024..5ee318b6` vs `72b6752f5..6f9acf410` | patch-id `43012b2d775d34cf0efdd5b7f44a9477837d0cc5` (both) |
| FC2: `5ee318b6..3c222128` vs `6f9acf410..717126da7` | patch-id `318cb98d862db44505e2a9dcacd0d38b63967883` (both) |
| `git diff 3c222128 7f916b148 -- <12 paths>` | 0 строк |
| D4-B evidence: `30ec9a024..a1bf3ab8` vs `163b0dd13..72b6752f5` | идентичные патчи |
| blob-идентичность 2 D4-B файлов + 12 FC путей + 2 evidence файлов | совпадает с reviewed-коммитами |

Конфликтных разрешений и дополнительных правок в cherry-pick нет. `git diff --diff-filter=D` пуст —
удалённых тестов/файлов нет.

## 2. Версия

- Runtime probe: `APP_VERSION = 2.58.277`.
- 5 файлов / 9 замен 2.58.276 → 2.58.277: `config/settings.py` 1, meta 1, `test_q07` 3, два UI-tool 3/1;
  `2.58.276` в этих файлах — 0 вхождений.
- В `config/settings.py` изменена ровно одна строка (APP_VERSION); других settings/flag/definition правок нет.

## 3. Независимые прогоны (venv 3.12.0, `-p no:cacheprovider`)

| Прогон | Результат |
| --- | --- |
| `test_source_reader_diagnostic_egress.py` + `test_fc_trust_fct221_corrective.py` | **19 passed** |
| `test_fc_trust_acceptance`, `test_fc_backend_corrective`, `test_fc_trust_relation_binding`, `test_fc_trust_verdict`, `test_fc_trust_s4_reliability` | **118 passed, 7 skipped** |
| `tests/test_factcheck_*.py` (27 файлов) | **621 passed** |
| 6 source-reader/identity suites + egress | **266 passed** |
| Literal combined batch, 50 файлов (27 factcheck + 15 fc_trust + backend + egress + 6 source-reader) | **19 failed, 1242 passed, 7 skipped** |
| Тот же batch без `test_factcheck_renderer_cfg06.py`/`test_factcheck_w6_cfg06.py`, 48 файлов | **1219 passed, 7 skipped** |
| `test_q07_field_stats.py` | **10 passed** |
| `compileall -q services config tests` / `git diff --check` | exit 0 / exit 0 |

19 падений = ровно 11 `test_fc_trust_acceptance.py::test_s7_*` + 8 real-planner тестов нового
`test_fc_trust_fct221_corrective.py`; причина — `build_retrieval_plan -> None` при утёкшем
`settings.FACTCHECK_PIPELINE_V2_ENABLED=False`. Это не дефект дельта:

- оба polluter-файла побайтно не изменены (`git diff` пуст) и по отдельности зелёные: 42 passed (36+6);
- `renderer + fct221` — **8 failed, 39 passed**; `w6 + fct221` — **8 failed, 9 passed**; сам suite отдельно — 11 passed;
- в моём свежем detached-worktree базы `30ec9a024`: `renderer + acceptance` — **11 failed, 37 passed, 7 skipped**,
  `renderer + w6 + acceptance` — **11 failed, 43 passed, 7 skipped**, те же 11 test ID;
- RED новых тестов на базе: D4-B suite — **6 failed, 2 passed**; FCT-221 suite — **10 failed, 1 passed**
  (единственный зелёный — положительный контроль `test_structural_refs_still_back_positive`);
- поллеры возвращают флаг в `False` вместо исходного значения (`test_factcheck_renderer_cfg06.py:632`,
  `test_factcheck_w6_cfg06.py:177/281`); это предсуществующая test-isolation задолженность, отдельный follow-up.

## 4. Проверка продукта и безопасности деплоя

- Продуктовые изменения только в трёх сервисах: `source_reader.py` (единый существующий sanitizer,
  маскирование входов/egress, граница «snippet/line_text — данные», удержание cursor при маскировке пути),
  `factcheck_planner.py` (аддитивное `passage` из `EvidenceRef.support`), `factcheck_service.py`
  (пассаж вместо `note`, raw `search_text` не evidence, synthesized-gate, FC-04.7).
- Единственный production-вызов `SourceReader.run` — `tool_router.py:4484`; второго fetch-слоя/реестра нет.
- Нет DDL/schema/migration, новых флагов/дефолтов, промптов, media, embedding-identity, provider/quota/fallback,
  новых endpoint'ов/routes, изменений canonical queue/checkpoint. Version bump и evidence — единственные
  «служебные» изменения.

## 5. Независимые пробы (вне тестов)

- D4-B: при секрете в пути `path`/`matches[].path` маскируются, `verified/verified_url/source_id` снимаются,
  `snippet` остаётся дословным, вложенный `query` маскируется; при недоступном sanitizer'е — fail-closed
  `[redacted]`; нормальные значения не меняются.
- FCT: цитата, присутствующая только в `note` (при пустом `passage`), привязкой не становится. Замечание:
  explicit positive-часть с direct supports и пустым пассажем остаётся `supported` с пустым
  `relation_binding`; на реальном пути confirmed/refuted имеют `note=""` и `passage=support`, поведение
  эквивалентно базе, поэтому это не регрессия и не блокер (кандидат на будущее ужесточение).
- Evidence-файл точен по commit list, patch hashes, review refs (`ED94F84B…` и `35043157…` совпали с
  фактическими SHA-256; blob-префиксы `e766f627…`/`af016e9b…` верны) и non-claims. Единственная
  неточность формулировки: записанные base-числа `11 failed, 37 passed, 7 skipped` соответствуют
  `renderer + acceptance`; с обоими polluter-файлами получается `43 passed`, что подтверждает тот же вывод.

## 6. Non-blocking наблюдения

- **O1.** Маскировка egress может случайно затронуть машинный `cursor`/`idempotency_key` (совпадение с
  `_PREFIX_RE`), что даёт честный `cursor_invalid`, а не утечку (измерено ранее ~3/20000); не блокер.
- **O2.** Минимальная длина цитаты не задана; остаточный риск гейминга зафиксирован в FCT-221 r2 (O3).
- **O3.** Base-счётчик в predeploy evidence (37 passed) соответствует одному polluter-файлу, не двум;
  существо вывода (11 падений предсуществуют на базе) подтверждено.

## 7. Что НЕ подтверждено

Не выполнялись deploy, SSH, push, restart, production read/write, live Telegram/провайдерные вызовы.
Задеплоенная identity 2.58.277 не проверялась (база = production 2.58.276 по постановке). UI не менялся —
Playwright/Browser Use для этого дельта не требовались.

## 8. Итог

Кандидат `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376` готов к release preparation: состав точный,
reviewed-дельты не переписаны, версия согласована, новые тесты RED→GREEN, 19 падений батча — предсуществующий
test leak, deployment-safety чистая.