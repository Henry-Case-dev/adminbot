# Delta-review 2.58.244 — QRNG UX UI-08..10 (release gate)

- **Роль:** Reviewer (независимая delta-проверка релиза). Read-only по продукту;
  этот файл — единственная запись. Без деплоя, SSH и коммита.
- **Кандидат:** ветка `release/qrng-ux-2.58.244`, tip
  `5621bda8dd302c19fa7cda29d84c8541c5d2304a`, tracked-дерево чистое.
- **База (production 2.58.243):** `10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6`.
- **Основание:** UX-срез r5 APPROVED_FOR_RELEASE_PREPARATION для product
  `9c6d74023`, evidence `eecfdd148`
  (`plans/features/vmq-onto-01/evidence/qrng-p5-ui/ui08-10-review-r1.md`,
  sha256 `9bb0aaf5…7126d2`, проверен). Builder evidence
  `qrng-p5-ui/ui08-10-2026-11-25.md`; release evidence
  `release-2.58.244/{assembly.md,deploy-checklist-2.58.244.md}`.

```json
{
  "release": "2.58.244",
  "verdict": "APPROVED_FOR_DEPLOY",
  "candidate": {
    "branch": "release/qrng-ux-2.58.244",
    "tip": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "deploy_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "base": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6",
    "version": "2.58.244",
    "tree_clean": true,
    "rollback_code_only": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6"
  },
  "covered_rows": [
    "QAN-REC-UI-08",
    "QAN-REC-UI-09",
    "QAN-REC-UI-10"
  ],
  "mca_random_source_semantics": "CORRECT",
  "caller_audit": "ALL_CALLERS_CONSISTENT",
  "tests": {
    "qrng_set": "285 passed",
    "qrng_p3_selector": "53 passed",
    "block_a_e_js": "80 passed, 1 pre-existing failed (base parity)",
    "tests_js": "135 pass, 3 pre-existing fail (base parity)",
    "js_version_pins": "4 pass, 0 fail",
    "version_guard": "20 passed, 1 pre-existing failed (base parity)"
  },
  "mutation": "KILLED (2 tests, exact effective_order assertions)",
  "manifest_dry_run": "version=2.58.244 previous=10f7c0f5e/2.58.243 dirty=false",
  "lineage": "linear, 12 commits, no merges, base is ancestor",
  "blocking_findings": [],
  "non_blocking_findings": [
    "NB-1 corrupt saved order + absent primary applies normalized subset (may narrow to no reserve)",
    "NB-2 aggregate reserve chip can count providers outside the effective order (pre-existing)",
    "NB-3 assembly/deploy-checklist mention stale absent-mismatch wording"
  ],
  "evidence_limits": [
    "no live /api/status and no production DB read (no SSH by task scope)",
    "visual runtime proof reused from r5 at product tip 9c6d74023; web/ and services/ identical up to tip",
    "mock-DTO Playwright/Browser Use not re-executed; live state is post-deploy"
  ],
  "artifact": "delta-review-r1",
  "deploy_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
  "deploy_branch": "release/qrng-ux-2.58.244",
  "rollback_sha": "10f7c0f5e52cc0eb6efbb88e78e01943d449a3c6"
}
```

## 1. Фокус: `services/mca_random_source.py` (saved-order семантика)

Диф — ровно 2 ханка (25 строк), только расчёт действующего порядка.

`build_effective_order(primary, order, fallback_enabled)` на tip:

- `tail = DEFAULT_FALLBACK_ORDER if order is None else order`;
- `primary is None` → заводской `ibm_quantum` (голова), хвост — явный
  сохранённый порядок (в т.ч. `[]` = «без резерва»);
- `fallback_enabled=False` → только primary;
- дубли и сам primary из хвоста исключаются (без изменений).

`resolve_selection`:

| Состояние primary | `order` | Действующий порядок (tip) | Было (2.58.243) |
|---|---|---|---|
| absent (нет строки) | нет строки | IBM→ANU→LfDR (заводской) | то же |
| absent | сохранён `[LfDR, ANU]` | IBM→LfDR→ANU | IBM→ANU→LfDR (порядок игнорировался) |
| absent | сохранён `[]` | `(IBM,)` — без резерва | IBM→ANU→LfDR |
| set (`anu`/`lfdr`/`ibm_quantum`) | нет строки | primary→ANU→LfDR минус primary | то же |
| set | сохранён | primary + сохранённый хвост | то же |
| requires_resolution (снятый id) | любой | IBM→ANU→LfDR, сохранённый порядок **не** применяется | то же (явный хвост `DEFAULT_FALLBACK_ORDER`) |

Сырое сохранённое значение не перезаписывается; `fallback_order_raw/state`
и `primary_setting_raw/state` отдаются в `/api/status` как есть.

### Caller audit (`resolve_selection` / `build_effective_order`)

Полный список потребителей в продукте:

| Caller | Что берёт | Влияние изменения |
|---|---|---|
| `draw_index` (4720) | `mode`, `blocker`, `resolved_primary`; `_quantum_index_draw` идёт по `effective_order` | наследуемый primary теперь уважает сохранённый порядок — целевая семантика; PRNG только при явной настройке |
| `draw_probability` (4760) | то же | то же |
| `_refill_plan/_refill_target` (5543) | `effective_order` | refill идёт по действующему порядку; явный `[]` не пополняет ANU/LfDR (согласовано с «без резерва») |
| `status` (6624) → `/api/status` | все поля резолва + `reserve_remaining` | DTO той же формы; поля честные |
| `build_dream_source` (K1, 6853) | `effective_order` для `reserve_chunk` | chunk берётся из первого провайдера действующего порядка — согласовано |
| `resolve_effective` (4603) | фасад `(mode, blocker)` | без изменений контракта |
| `web/api/routes.py:7436` | только `canonical_provider_id`/`DEFAULT_PRIMARY_PROVIDER` для 422 «primary ∉ order» | не вызывает `build_effective_order`; поведение валидатора не менялось |
| `services/status_service.py:599` | проброс полей снимка | без логики |

Других вызовов `build_effective_order` в продукте нет (только тесты).
Для **заводской** конфигурации (обе строки отсутствуют) порядок и все поля
резолва совпадают с базой — подтверждено пробой (0 diff).

### Независимая adversarial-проба (собственная, существующие tools)

Скрипт на существующих `RandomSourceService`/`RandomStore` в двух деревьях
(tip `5621bda8d` и база `10f7c0f5e`), фейковый clock/http, реальная SQLite:

| Сценарий | База 2.58.243 | Tip 2.58.244 | Оценка |
|---|---|---|---|
| заводская конфигурация | IBM→ANU→LfDR, `deferred` (нет запаса), blocker `provider_unavailable` | идентично | OK (парность) |
| primary=anu сохранён | `(anu,lfdr)` | идентично | OK |
| сохранённый хвост == заводской, primary наследуется | IBM→ANU→LfDR, draw из LfDR | идентично | OK |
| голова сохранённого порядка без запаса (`[lfdr,anu]`, ANU с запасом) | IBM→ANU→LfDR | IBM→**LfDR→ANU**, effective ANU, draw списал ANU 5→4 | OK (целевое) |
| явный `[]`, ANU+LfDR с запасом, PRNG по умолчанию OFF | quantum, draw из ANU, 1 draw-row | `(IBM,)`, `deferred`, индекс None, 0 draw-rows, запасы 5/4 без изменений, 0 HTTP | OK: «без резерва», скрытого PRNG нет |
| явный `[]`, PRNG явно ON | quantum | pseudorandom, quantum-запасы не тронуты | OK (явная ось) |
| primary `anu` → `retired_provider` (снят «на лету») | IBM→ANU→LfDR, сохранённый порядок не применяется, raw сохранён | идентично | OK (EXC-03) |
| повреждённый порядок `[anu, not-a-provider]`, primary наследуется | IBM→ANU→LfDR | IBM→ANU (невалидный id отброшен нормализацией) | NB-1, не блокер |

Reserve/draw-учёт: списания идут по прежнему `reserve_draw` (watermark +
journal в одной транзакции); диф этих путей отсутствует; проба подтверждает
списание только фактически выбранного провайдера и отсутствие строк при
`deferred`. PRNG-значение не выдаётся, если `memory.random_fallback_to_pseudorandom`
не включён (заводское значение `False`).

### Мутация (независимая)

Рантайм-подмена `mca_random_source.build_effective_order` на реализацию
2.58.243 (сохранённый порядок игнорируется при наследуемом primary):

```
FAILED test_inherited_primary_honours_saved_fallback_order
  assert ('ibm_quantum','anu','lfdr') == ('ibm_quantum','lfdr','anu')
FAILED test_inherited_primary_explicit_empty_reserve_has_no_fallback
  assert ('ibm_quantum','anu','lfdr') == ('ibm_quantum',)
2 failed
```

Обе новые P3-проверки убивают мутацию именно на утверждении о действующем
порядке (не на setup-ошибке).

## 2. UI: честность состояний (spot-check, без пере-ревью пяти раундов)

- `randomFallbackStateChip` (`web/app.js:33173`): `set` + пусто →
  `сохранено пустым`; `set` + mismatch → `сохранено, не применяется`;
  `absent` + mismatch → `действует заводской порядок` (warn) + note с явным
  «Это расхождение настроек и runtime»; `absent` без mismatch → `по умолчанию`
  и note «Показан заводской порядок из настроек по умолчанию.»
- `randomSavedFallbackValue` возвращает значение только при
  `fallback_order_state == 'set'` → UI не может заявить сохранённое решение
  без реальной строки; DTO-поля `fallback_order_raw/_state`, `effective_order`
  присутствуют в `/api/status` (`mca_random_source.py:6755-6757`,
  `status_service.py:599-602`).
- JS-тесты (`qrng_ui08_main_screen_test.js`, `qrng_ui_state_test.js`) прямо
  утверждают: absent → «по умолчанию»/заводская формулировка, отсутствие
  «сохранено» без строки, пустой сохранённый резерв не выдаётся за заводскую
  цепочку; изменённые ожидания (a2) — ужесточение под новый контракт, не
  ослабление.
- `web/` и `services/` на tip **идентичны** проверенному product-типу
  `9c6d74023` (`git diff 9c6d74023..5621bda8d -- web/ services/` пуст),
  поэтому Playwright 144/144 и Browser Use (1440×900, 390×844) из r5
  относятся к этому кандидату; повторный прогон не требовался.

## 3. Стандартные проверки

| Проверка | Результат |
|---|---|
| Линия | `10f7c0f5e` предок tip; 12 коммитов, merge-коммитов 0; дерево чистое |
| Дельта | 50 файлов `+3558/−411`; `migrations/` 0; `config/` только `settings.py`; `web/api/`, `database.py`, `requirements.txt` не менялись; новых `ClassVar[bool]` 0 |
| Bump `93102d860` | 32 файла `+35/−35`; в 31 файле — только замена версии (4 JS-пина escaped); `settings.py` — 1 строка (`APP_VERSION` + текст релиза) |
| QRNG set | **285 passed** (32.86 s) |
| `test_qrng_p3_selector.py` | **53 passed** (11.10 s) |
| block A..E + JS | **80 passed, 1 failed** — `block_e::test_reason_codes_additive_only`, воспроизведён на базе |
| `tests/js` | **135 pass / 3 fail** — `evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings`, все 3 падают на базе |
| 4 JS version pins | **4 pass / 0 fail** |
| Version guard `-k app_version` | **20 passed / 1 failed** — тест требует `v2.58.244` в шапке README, фактически там `v2.58.174`; падает и на базе (`test_app_version_matches_readme`) |
| `py_compile` изменённых py / `node --check web/app.js` / `git diff --check` | rc 0 / rc 0 / rc 0 |
| Manifest dry-run (чистое дерево, seed production-манифеста, seed удалён) | `version=2.58.244`, `deployed_sha=5621bda8d…`, `previous_sha=10f7c0f5e…`, `previous_version=2.58.243`, `dirty_tracked=false` |

Кандидат к деплою: **`5621bda8dd302c19fa7cda29d84c8541c5d2304a`** (продуктовое
содержимое `web/`,`services/` = `9c6d74023`; bump = 2.58.244; evidence-коммит
меняет только docs).

## 4. Non-blocking findings (BACKLOG_ONLY, не veto)

- **NB-1. Повреждённый сохранённый порядок при наследуемом primary.**
  `fallback_order_state=requires_resolution` + absent primary: применяется
  защитная нормализация, т.е. валидное подмножество; если валидных нет —
  фактически «без резерва» вместо заводской цепочки (на базе была цепочка).
  Repro: probe `order_corrupt_absent_primary`, tip `(ibm_quantum, anu)` vs
  base `(ibm_quantum, anu, lfdr)`; при этом reachable LfDR-запас становится
  недоступен, статус честно `deferred`. Новые записи API 422 отсекают
  невалидные id; состояние видно в «Диагностике». Данные не теряются,
  скрытого PRNG нет.
- **NB-2. Агрегат «Квантовый запас»** (`app.js:13048`, `act.reserve =
  reserve_remaining`) суммирует запасы всех провайдеров, включая не входящих
  в действующий порядок: при суженном порядке возможен положительный счётчик
  при «нет доступного» в «Сейчас используется». Свойство существовало и до
  релиза (при сохранённом primary), кандидат лишь расширяет достижимость.
  Wording/точность, не ложное заявление о настройке.
- **NB-3. Неточности в evidence.** `assembly.md §9` и `deploy-checklist §4`
  упоминают «Заводской источник выбран»; в коде tip — `действует заводской
  порядок` (warn) + note о расхождении. `assembly.md §7` называет README
  `v2.57.0`, фактически `v2.58.174`. Только документация; продукт и JS-тесты
  согласованы.

## 5. Ограничения доказательств

- Нет live-проверки `/api/status` и чтения production-БД: SSH/деплой вне
  мандата. Все runtime-проверки — локальные на реальной SQLite с фейковым
  HTTP; живые effective-состояния и reserve-значения проверяются post-deploy.
- Визуальный runtime-слой (Playwright + Browser Use) не пере-запускался:
  он выполнен в UI-срезе на product-типе `9c6d74023`, а `web/` на tip
  бинарно идентичен; mock-DTO не доказывает live-backend.
- Производственная сохранённая конфигурация (`random.primary_provider`,
  `random.fallback_order`) не читалась: если на проде есть сохранённый порядок
  без сохранённого primary, действующая цепочка изменится намеренно (owner §5)
  и это первый пункт post-deploy проверки.

## 6. Условие деплоя (что проверить после выката)

1. **SHA/версия/схема:** `git rev-parse HEAD` = `5621bda8d…`;
   `/healthz|/api/health` 200, версия `2.58.244`; schema 48, DDL 0;
   `.deploy/release.json` — `dirty_tracked=false`, `previous=10f7c0f5e…`.
2. **Главный экран «Случайность»** (1440×900 и 390×844): ровно один select
   основного источника, один тумблер авторезерва, одна последовательность
   резервов, 3 строки провайдеров; 4 секции закрыты; секретов/raw на главном
   нет; нет legacy-блоков A/B/C/D и дублей `используется`.
3. **Один порядок:** effective-провайдер назван один раз; в последовательности
   нет дублей и самого primary; состояния `проверено / не проверено /
   недоступен / выключен / нет данных` и «Сейчас используется» согласованы;
   причина fallback атрибутирована фактическому провайдеру.
4. **Saved-order семантика на живом API:** absent primary + сохранённый
   порядок → `effective_order` = IBM + сохранённый хвост; явный `[]` →
   `(ibm_quantum,)`; `requires_resolution` → заводская цепочка, сохранённый
   порядок не применён; raw значения не переписаны. Сравнить с фактическими
   сохранёнными значениями (read-only) и ожиданиями owner §5.
5. **Счётчики/данные:** reserve по IBM/ANU/LfDR и число draw/batch совпадают
   с pre-deploy снимком (без новых списаний релизом); `prng_active=false`,
   пока PRNG явно не включён; PDF/JSON endpoint-формы не изменились:
   `/api/status.random` и `/api/config` (selector) содержат тот же набор
   полей; ошибок/трейсбеков в журнале за окно деплоя нет; диск/retention
   проверены (`manage.py disk audit`).

**Rollback-триггер (немедленно, code-only `10f7c0f5e` + restart):**
- `/api/health` не 200, версия/identity не совпадает с checkout, рестарт-петля;
- ошибки 5xx на `/api/status` или `/api/config` по random-селектору, пропавшие
  поля DTO;
- действующий порядок/статус на экране противоречит сохранённым значениям
  (ложное «сохранено», скрытая заводская подмена, необъяснимый `deferred`
  при доступном запасе в действующем порядке);
- списание/потеря reserve без draw, рост `deferred`/fallback или включение
  PRNG без явной настройки;
- сломанный/пустой экран «Случайность» или JS-ошибки на 1440/390.

DDL/миграций/флагов нет: откат только кода; данные, настройки и схему v48
не откатывать.
