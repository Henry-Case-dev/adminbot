# План релиз-поезда QRNG — 2.58.217 (P1→P2→P3→P4)

| Поле | Значение |
|---|---|
| Автор | PM (привязка карты QAN-REC), 2026-11-18 |
| Целевая версия | **2.58.217** |
| База | **deployed 2.58.216** (`5046090c7`, content `faa2125c7`), база/rollback 2.58.216 = `f20645f13` (2.58.215) |
| Состояние на момент плана | production = **2.58.215** (`f20645f13`); 2.58.216 собран (`release/p0-2.58.216`, tip `5046090c7`) и **не задеплоен** |
| Кандидат карты | `7f0e50ac` (продукт `52662927`), карта: `requirements-map-qrng-recovery-2026-11-17.json` |
| Приёмка | 19 REVIEW / 11 READY_FOR_LIVE / 4 PENDING (3 IBM `blocked_external` + отчёт §14); 0 VERIFIED |
| Секреты | В evidence и в этом плане — только `last4`. Новых ключей/CRN/токенов не требуется. |

> Поезд **не может стартовать раньше** фактического деплоя 2.58.216. Если после деплоя exact SHA окажется другим, базу и `previous_sha` в манифесте переустановить на фактический checkout; карту и этот план перепривязать к тому же SHA.

## 1. Состав (линейная цепочка, без параллельных писателей)

| Шаг | Коммит | Продукт | Что даёт |
|---|---|---|---|
| P1 | `2e4c11cf` | код `40be2117`+`438046d6` (corrective) | schema v48 (две nullable-колонки + идемпотентная миграция, PG no-op), fingerprint-scoped reserve и карантин, проверка черновика без зачисления (`deposited=false`), `config_matches` вместо отпечатка в `/api/status`, RBAC операций провайдера (global admin), cooldown ручных проверок, provenance DTO |
| P2 | `84abc2e5` | код `27591ede`+`dc1528b4` (corrective) | LfDR-адаптер: только `https://lfdr.de/qrng_api/qrng` (`length`,`format=HEX`), strict origin guard, проверка формы/длины/hex, независимый breaker, без ключа |
| P3 | `6cf4c32c` | код `835b2433`; одобренная docs-правка evidence — `81372732` (ребёнок `6cf4c32c`, **не** предок P4) | глобальные `random.primary_provider` (заводской `ibm_quantum`), `random.fallback_enabled`, `random.fallback_order`; bounded failover; заводской PRNG-откат `false` при сохранённом `true`; скрытие трёх selector-ключей в chat-scope; нормализация снятого значения (IBM→ANU→LfDR) |
| P4 | `7f0e50ac` | продукт `52662927` | страница «Модули → Случайность»: 4 блока, настоящий селектор, порядок fallback, ровно 3 карточки, применения, активность, перенос `keys_random`, таймауты последними, честная draft-подсказка |

Линейность подтверждена: `34c25d09` → `2e4c11cf` → `84abc2e5` → `6cf4c32c` → `7f0e50ac` (`git merge-base --is-ancestor` на каждом шаге). Каждый шаг уже прошёл независимое ревью (verdict'ы — `evidence/qrng-recovery/review-ledger-2026-11-18.md`).

**Одиннадцать продуктовых файлов** относительно базы `34c25d09`:

```
config/settings.py
services/config_cache.py
services/database.py
services/mca_gates.py
services/mca_random_source.py
services/module_registry.py
services/param_catalog.py
services/status_service.py
web/api/routes.py
web/app.js
web/index.html
```

Плюс тесты (`tests/test_qrng_p{1,2,3}_*.py`, обновлённые пины) и инструменты (`tools/_qrng_p{3,4}_reissue_f8.py`, `tools/ui_qrng_p4_e2e.py`).

## 2. Ожидаемые инварианты и DDL

| Инвариант | Ожидание после сборки | Основание |
|---|---|---|
| SQLite schema | **v48**, ступень `MigrationStep(48, "random_batch_provenance_v48")`, target `user_version` 48 | `services/database.py` (`_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE = 48`) |
| DDL | ровно 2 аддитивные nullable-колонки `mca_random_batches.config_fingerprint` / `external_ref`; ни одного UPDATE/DELETE в миграции | `p1/migration-v48.json`: 47→48, 7 легаси-партий идентичны, старый SQL читает, повтор no-op |
| PG | **DDL 0** (random-таблиц в `pg_db.py` нет; шаг — no-op) | `p1/implementation.md` §3 |
| Пины схемы | 47→**48** (7 файлов; на линии 2.58.216 те же файлы стоят на 47 — после merge обязаны быть 48) | `p1/implementation.md` §2 |
| REGISTRY / GROUPS / TAB_BY_GROUP / TAB_RULES | 648 / 121 / 119 / **23** | P3 §4 (645→648), P4 §1 (TAB_RULES 22→23) |
| Settings | 472 (cooldown — env ClassVar, счётчик полей не менялся) | `p1/implementation.md` §2 |
| Маршруты | Δ `web/api/routes.py` есть, новых маршрутов **0** | `p1/implementation.md` (Δ routes = 0), P3 §4 |
| Версия | `APP_VERSION = "2.58.217"` + changelog «Prior 2.58.216» | bump-волна |

## 3. Сборка поезда (порядок операций)

1. `release/qrng-2.58.217` от **deployed** 2.58.216 (`5046090c7` или фактический checkout SHA). Не от `34c25d09`: база кандидатов устарела на два релиза.
2. Три `--no-ff` merge по порядку: P1 `2e4c11cf` → P2 `84abc2e5` → P3 `6cf4c32c` → P4 `7f0e50ac`. Каждый следующий merge — только после того, как предыдущий разрешён и проверен. **Обязательно:** сразу после P3 влить docs-only `81372732` (E1: точные числа 51/310/1932-28/443-5 и `repro-commands.txt`) — он ребёнок `6cf4c32c`, но не предок `7f0e50ac`, поэтому без отдельного мержа одобренная запись P3 в поезд не попадёт. Продукт он не меняет, повторного код-ревью не требует.
3. **Пересечения с 2.58.216 — шесть продуктовых файлов.** Их нельзя разрешать механически:
   - `config/settings.py` — `APP_VERSION` 2.58.216 против 2.58.213 у кандидата (взять релизную линию, потом bump 2.58.217) + дефолт `RANDOM_FALLBACK_TO_PSEUDORANDOM=False` из P3;
   - `services/module_registry.py` — `ModuleSpec(random).config_tab="mod_random"` из P4 + правки B3;
   - `services/param_catalog.py` — вкладка `mod_random`, `TAB_RULES` 23, три selector-`ParamSpec`, hidden `keys.random_quantum_provider` + правки L1-описаний из 2.58.215;
   - `services/status_service.py` — pass-through QRNG-полей + правки статуса из P0;
   - `web/app.js`, `web/index.html` — P4-страница (29 вкладок) + B3-history/workspace и UI-правки L1/Vision.
4. `services/database.py` конфликтов не даёт (2.58.216 его не менял), но после merge обязателен контроль: ступень 48 присутствует ровно один раз, target 48, книга миграций не переупорядочена.
5. **Дубли, которые нужно снять осознанно:** наша строка `WORKSPACE_TABS.mod_random` дублирует B3 — удалить **нашу** в пользу B3 (F6 в `p4/implementation.md` §5); конфликты `plans/docs/param-registry-round1025.meta.md` и history-теста решать в пользу B3; F8-baseline переэмитить генератором `tools/_qrng_p4_reissue_f8.py` только если счётчики действительно разошлись.
6. Bump **2.58.217**: `APP_VERSION` + meta + пины (включая `tests/test_mca17c_invariants_round1047.py::test_app_version_not_bumped`, где линия 2.58.216 уже стоит на `2.58.216`), changelog «Prior 2.58.216», BOM/CRLF сохранить.
7. Манифест (`tools/release_manifest.py`): `version=2.58.217`, `previous_sha=5046090c7` (фактический deployed SHA 2.58.216), `previous_version=2.58.216`, `dirty_tracked=false`.
8. Независимый delta review собранного кандидата (lineage, отсутствие чужих изменений, инварианты, manifest dry-run, rollback, тестовая матрица) — до деплоя.

## 4. Обязательные проверки на собранном кандидате

| Проверка | Ожидание |
|---|---|
| QRNG focused | P1 29 / P2 63 / P3 51 — все passed |
| random/QND батч | 310 passed |
| mandatory | 386 passed |
| Schema-пины | все на 48; `MigrationStep` 48 / target 48; `DDL=0` для PG |
| JS | 118 passed / 4 pre-existing (`tests/js` те же четыре файла, что на базе) |
| Playwright e2e | 35/35, `cssRules=2143`, `stateFont=12px`, 1280/390/320, `page_errors=[]` |
| Пины вкладок/каталога | tab mapping 40; catalog guards 45/1 (pre-existing dead knob `flags.dig_pre_gate_enabled`) |
| Мутации | UI 12/12, e2e 4/4 (по записи P4), P1 8/8, P2 7+M8, P3 12/12 |
| Evidence P3 vs артефакт | Числа совпадают с `81372732` (51 P3, 310 random/QND, broad **1932/28**, consumer 443/5, `repro-commands.txt`), а не с pre-E1 1949/26 |
| B3-совместимость | страница «История» у `mod_random` рендерится после merge (не падает на `historyIsReady=false`) |
| Версия | `APP_VERSION=2.58.217`, нет hardcoded web-версии, meta совпадает |

## 5. Postdeploy-приёмка (read-only, после деплоя)

Пишется в `evidence/qrng-recovery/postdeploy-2.58.217.md` с exact deployed SHA. Ничего не доказывается заранее; ниже — обязательный минимум.

1. **Identity/schema:** `/healthz` 200, версия 2.58.217, `user_version=48`, две колонки присутствуют (`PRAGMA table_info(mca_random_batches)`), ступень 48 одна.
2. **Реестр провайдеров:** `/api/status` отдаёт ровно `ibm_quantum`, `anu`, `lfdr`; `lizaonair` отсутствует; `ibm_qiskit` не появляется как id; IBM `configured=false` и **не** зелёный.
3. **Селектор:** сохранённое значение владельца не перезаписано деплоем; смена `random.primary_provider` меняет effective route следующего draw (эмуляция без расхода квоты допустима только если не заявляется живой результат).
4. **Reserve/fingerprint:** `provider_reserve`/`quarantined` считаются по действующей конфигурации; партии старого ключа после ротации не расходуются; легаси NULL-партии остаются расходуемыми по strict-правилу.
5. **LfDR live:** один контролируемый GET (`length=2`) через адаптер: 200, `qrn` 4 hex → 2 uint8, без ключа/заголовка, breaker `fails=0`; открытие страницы «Случайность» не порождает запросов.
6. **IBM:** ноль платных job'ов (проверить журнал/счётчик), никаких подписок, `read-only` проверка доступа не реализована до P5 — так и записать.
7. **Draft-key hint ↔ no-deposit (обязательное соответствие):** подсказка на странице говорит «значения не зачисляются в рабочий запас», и проверка черновым ключом реально отдаёт `deposited=false` и **0** новых строк в `mca_random_batches`; расход квоты тестом честно показан. Это ровно то, что P1 изменил в API, а P4 — в тексте; расхождение текста и поведения = дефект.
8. **UI effective state:** сводка показывает основной (настройка) и фактический источник раздельно; PRNG-откат не зелёный и подписан «псевдослучайный откат (не квантовый)»; при выключенном модуле нет заводских значений; на 390/320 одна колонка.
9. **Активность/Статус:** те же данные из существующих журналов; mock не выдаётся за измерение; «Статус»/«Аналитика» читают тот же источник.
10. **Security-каналы:** полные ключи отсутствуют в GET-ответах, логах, телеметрии, exception traces, frontend state, URL, ошибках провайдера; в evidence — только `last4`.
11. **Пины после деплоя:** `disk audit` + `disk cleanup --apply` (keep=2), свободное место, `NRestarts`, настройки владельца (ANU-ключ `last4 Lz5l`, `memory.random_fallback_to_pseudorandom=true`) не перезаписаны.

## 6. Риски

| Риск | Почему реален | Мера |
|---|---|---|
| Merge-конфликты в 6 файлах | P4 и B3 правят `web/app.js`/`web/index.html`/`module_registry.py`; P3/P4 и L1 — `param_catalog.py`; P0/pass-through — `status_service.py` | Разрешать по правилам §3.3–3.5, после каждого merge — прогон пинов вкладок/каталога |
| Дубль `WORKSPACE_TABS.mod_random` | F6 в P4 | Удалить нашу строку в пользу B3, проверить рендер «Истории» |
| Пины версии/схемы | 2.58.216 уже стоит на 47/2.58.216, P1 — на 48/2.58.213 | Bump-волна 2.58.217 + явная проверка `test_mca17c_invariants` (оба ассерта: schema и REGISTRY) |
| Миграция v48 на реальной копии | Доказана на синтетической pre-v48 копии, не на production-файле | Перед деплоем — backup-копия с `integrity_check`/`user_version`, миграция только на копии; на production — штатный старт с контролем `user_version=48` |
| Evidence P3 в дереве кандидата устарел | `7f0e50ac` ответвился от `6cf4c32c` до E1: в нём `tests-p3.json` ещё с 1949/26 и командами-плейсхолдерами, а одобрено 1932/28 + `repro-commands.txt` (`81372732`) | Влить `81372732` в поезд (шаг §3.2) и на delta review сверить числа с артефактом, а не с памятью |
| IBM-строки PENDING | Нет credentials/instance | Не блокируют поезд; отдельный P5; ноль платных job'ов |
| Живой LfDR зависит от внешнего сервиса | Публичный сервис без SLA | Один запрос + breaker; недоступность фиксируется честно, не блокирует остальные строки |
| Отчёт §14 не выпущен | REPORT-01 PENDING | Выпускается после деплоя вместе с postdeploy-evidence |

## 7. Откат

- **Rollback-цель:** deployed **2.58.216** (`5046090c7`), схема на момент отката — фактическая.
- **Код-откат после v48 безопасен:** новые колонки аддитивные и nullable, старый код их не читает и не требует `DROP`; раннер миграций применяет только шаги `version > current`, поэтому при `user_version=48` и книге шагов до 47 ничего не выполняется и данные не сбрасываются.
- **Настройки:** сохранённые `random.primary_provider`/`fallback_*`/`memory.random_fallback_to_pseudorandom` старым кодом не читаются — они просто остаются в PG и не меняют поведение 2.58.216.
- **Данные:** никаких DROP/DELETE/перезаписи истории откат не выполняет; `mca_random_batches` сохраняет и старые, и новые строки.
- **Ограничение:** откат не возвращает «как было» в UI (вкладка «Случайность» исчезнет вместе с кодом) — это ожидаемо и не требует миграции.
- **Запрещено:** ручное удаление WAL/`DROP COLUMN`, `git clean`/`reset` чужой работы, повторный деплой «на всякий случай».

## 8. Что этот план не обещает

- Не обещает `VERIFIED`: после деплоя 11 live-строк закрываются только фактическими проверками §5, IBM — только в P5.
- Не обещает, что живой ANU/LfDR ответ будет получен в момент деплоя: квота и доступность внешних сервисов могут дать честный `unavailable` — это фиксируется как факт, а не как успех.
- Не заменяет независимый delta review собранного кандидата: без него деплой не начинается.
