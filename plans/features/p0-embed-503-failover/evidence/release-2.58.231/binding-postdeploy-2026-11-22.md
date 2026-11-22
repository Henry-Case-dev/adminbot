# Binding postdeploy 2.58.231 — P0-EMBED-503-FAILOVER corrective

- Задача: `p0-embed-503-failover` (P0). Owner input:
  `plans/owner_inputs/2026-11-22-p0-embed-postdeploy-corrective.md`
  (sha256 `034360070dd14438a3f6a6afdcf23a3b7e5def9149cccc501a0894702a7fa3ec`).
- Карта: `plans/features/p0-embed-503-failover/requirements-map-postdeploy.json`
  (`openworkflow-coverage-v1`, `strict_evidence: true`; 11 inventory + 8 manual = 19 записей,
  12 обязательных строк / 12 уникальных `req_id`, 7 context).
- Релиз: **2.58.231**, branch `release/p0-embed-postdeploy-2.58.231`,
  deployed SHA `7a4d5724da04fd34821584717d63657f6fc53a50`, content tip `08d213b5f`,
  base/rollback `d86bf66d4` (2.58.230). Schema 48, DDL 0, identity `verified_deployed`,
  health 200 local+public, NRestarts 0.
- Дата: 2026-11-22 (локально +12:00; deploy-окно `22:39Z–23:15:54Z` 2026-11-21 UTC).
  Хост `vps159032-gqg` / `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- Это PM-запись привязки. Продукт, тесты, `plans/progress_scope.json`,
  `plans/workflow_state.md` и `plans/current_task.md` не менялись; deploy/SSH/LLM/DB в этой
  работе не выполнялись — использованы уже снятые deployed-факты.

- **2026-11-22 addendum:** `PD-BACKFILL-01` → **VERIFIED** по close-check на deployed
  `2.58.232` @ `462568ed7` (vec 32 364 > 32 014, missing 4 395 < 4 660, без спина/новых
  503-серий, journal re-embedded +200); внешняя граница Google 429 задокументирована.
  Подробности и гейты — §12. Остальные 11 строк без изменений.

## 1. Счёт

| Показатель | Значение |
|---|---:|
| Записей карты | 19 (11 inventory + 8 manual) |
| Обязательных строк | 12 |
| Уникальных `req_id` | 12 |
| VERIFIED | **11** |
| READY_FOR_LIVE | **1** (`PD-BACKFILL-01`) |
| REVIEW | 0 |
| PENDING | 0 |
| Context (симптомы/премиса) | 7 |
| Блокирующих product-дефектов | 0 |

«VERIFIED» здесь — контракт строки закрыт на deployed `7a4d5724d` или на candidate-bound
независимом ревью exact tip. `READY_FOR_LIVE` — только пассивное postrelease-наблюдение с
`postrelease_wait`, не product defect. Полный self-heal spend-429 и непрерывный backfill после
`00:05Z` не заявляются (см. §5).

## 2. Строки карты

| `req_id` | Статус | Чем закрыто | Ограничение формулировки |
|---|---|---|---|
| `PD-PROV-01` | VERIFIED | deploy §1: HEAD=checkout=manifest `7a4d5724d`, PID 3094919, start `22:53:48Z`, NRestarts 0, identity `verified_deployed`; forensic §1/§2: окно 20:34–20:48Z — PID 3041591 deployed 2.58.230, старые строки 18:36–18:38Z — старый PID, первый новый 18:39:38Z | Ошибки созданы deployed-кодом, не старым/вторым процессом |
| `PD-SEQ-01` | VERIFIED | forensic §3/§5/§6: 9 операций, primary ×4 с backoff 1/2/4 s; deploy §6/§9/§14.1: после фикса primary ×1 → park → fb1 200/50 → 429 → fb2 200/50 → 429; тики #1/#2 — primary ×1, 0 Google-вызовов при cooldown | Ключи/тексты не логировались |
| `PD-D1-01` | VERIFIED | fix §1/§2.1/§3/§4: D1 закрыт, RED на базе 11F/8P, GREEN 19/19, мутация M1 убита; fix review §2/§4; deploy §6/§14.1/§14.2: ровно 1 primary-попытка на операцию | Второй breaker не создан; budget=4 не менялся |
| `PD-FALLBACK-01` | VERIFIED | forensic §4–§6: обе Google-группы были spend-parked до `00:05Z`, primary 503, early-return оставлял его healthy; deploy §2/§6/§9: обе группы восстановлены ровно одной P2-пробой каждая, fb1/fb2 200/3072/MSI `e540`, записано 200 векторов | Причина — внешний 429, не сломанный fallback/ключи/конфиг |
| `PD-NOTOUCH-01` | VERIFIED | delta review §1/§3: product-diff только service+test+version; MSI suite 10/10; web/handlers/migrations/database/prompts/routes пусто; deploy §1/§4/§5: schema 48/DDL 0, digests pre==post | Модель/индексы/настройки/ключи не менялись |
| `PD-PROD-SMOKE-01` | VERIFIED | deploy §6/§8/§9/§14.3: реальный fallback 200/50 ×2 → +200 векторов; fact `32493` → KNN rank 1 distance 0.0; backlog 4 860→4 660, recent-24h 1 454 без изменений; 0 записей через primary | Production DB, не temp SQLite; текст/ключи не печатались |
| `PD-BACKFILL-01` | **READY_FOR_LIVE** | deploy §7/§14.3/§14.5 и json `followup_1`: после +200 счётчики стабильны, обе группы parked до `00:05Z`, тик #2 без Google-вызова; ожидаемый self-heal в `00:05Z` не наблюдался | Один passive read-only чек после `00:10Z`; до него VERIFIED не заявляется |
| `PD-DEGRADED-01` | VERIFIED | deploy §6/§14.1/§14.2: 1 primary-попытка, park 60 s, 0 Google при credential cooldown, `deferred processed=0`, `EmbeddingRetriesExhausted` — существующий терминал; fix §2.3/§3/§4: D3 no-spin | Спина/дублей/новых 503-серий нет |
| `PD-INTAKE-01` | VERIFIED | fix header/§6: узкий scope; delta review §1/§3: exact candidate, новых флагов/эндпоинтов/UI нет; deploy §1/§4: product-diff 0 | P0 не переоткрыт, новый эпик/очередь не созданы |
| `PD-NODUP-01` | VERIFIED | read-only plan gate amendment-карты: `inventory=15 manual=2 scoped=0 errors=0`; `EXP-E-TRUNC-01`/`EXP-E-LAG-01` (+DOD-B/STAMP) остаются PENDING; delta review §1: Experience вне релиза | В backlog только dedup-указатель; новых строк нет |
| `PD-BOUNDARY-01` | VERIFIED | deploy §12/§14.5: apinet 503 и Google 429 — внешние; fallback/векторизация работают; delta review §7/§8: N01/поведение после `00:05Z` честно не заявлены | «Отсутствие векторизации» не объявлено VERIFIED; непрерывность вынесена в `PD-BACKFILL-01` |
| `PD-SCOPE-01` | VERIFIED | fix header/§6: минимальный фикс; delta review §1/§8: независимое ревью exact tip `7a4d5724d`, production smoke оставлен postdeploy; deploy §1/§5: агентский smoke, QA владельцу не передан | C2 не прерван, многодневный эпик не создан |

## 3. D1 / D2 / D3 — что именно закрыто

**D1 — early-return оставлял отказавший primary без cooldown.** На базе `d86bf66d4`
`_mark_transport_failure()` проверял текущую пригодность альтернатив; при spend-parked Google
обеих групп `primary` оставался `healthy`, и каждая логическая операция тратила 4 попытки
(forensic: 113 transport errors при **1** `embed leg unavailable`, 33 `EmbeddingRetriesExhausted`).
Фикс: при наличии другой **сконфигурированной** ноги 5xx/timeout паркует отказавший credential
на 60 s и исключает его для операции; реально единственная нога сохраняет bounded retry.
Live 2.58.231: ровно одна primary-попытка на операцию, повторных серий 503 нет. RED на базе
11F/8P, GREEN 19/19, мутация M1 убита. Второй breaker не создан.

**D2 — spend/daily parking переживал фактическое восстановление квоты.** 18:39:43/49 Google
вернул 429 `kind=spend` без Retry-After; обе группы припаркованы до `2026-11-22T00:05Z`, хотя в
21:22 те же ключи отвечали 200/3072/MSI `e540`. Фикс: bounded P2-repair проба — ровно одна
попытка на spend/daily-parked группу не чаще 900 s, только для P2, с существующим
`set_group_state(healthy, "probe_ok")`. Live 2.58.231: **ровно одна** проба на каждую группу,
обе вернули 200/50, fallback записал **200** векторов; после 100 элементов Google снова вернул
429 (внешний spend/frequency), группы снова parked. Ключи не «сожжены»: одиночный probe в 23:06
дал 200.

**D3 — спин без прогресса.** Старая ветка «нет usable credential» могла ждать здоровую
`pool[0]`-группу и крутить цикл без HTTP. Фикс: выбирается минимальная реально заблокированная
группа; при всех здоровых группах — `EmbeddingNoUsableCredential`. Live 2.58.231: при активном
credential cooldown — 0 HTTP к Google, честный `EmbeddingRetriesExhausted`, `processed=0`, без
спина; счётчики стабильны.

## 4. Production smoke (реальные прод-данные)

| Проверка | Факт |
|---|---|
| Реальный fallback | `fallback_1` 200/50 items, `fallback_2` 200/50 items; live probe 23:06 — оба 200/3072/L2 1.0/MSI `e540d4ad890e121d` |
| Запись вектора | `graph_facts_vec` 31 814 → **32 014** (+200), eligible missing 4 860 → **4 660**, recent-24h 1 454 без изменений, `vec_max_rowid` 32 492 → 32 692 |
| Semantic KNN | fact `32493` (rowid > T0 max), re-embed через `fallback_1` 200/3072/MSI `e540`; production `sqlite-vec MATCH k=5`: rank 1, **distance 0.0** |
| Через primary | 0 записей; primary 503 остаётся внешним |
| Гигиена | Текст факта и ключи не печатались; production DB read-only; temp-БД не использовалась |

Это ядро owner-пункта 6 закрыто. Отдельно: непрерывность backfill после внешнего 429 — §5.

## 5. Внешняя граница и пассивное наблюдение

- **apinet HTTP 503** — внешний факт, «починен» не заявляется. Одиночные probe 22:53/23:06
  дали 503; продукт корректно паркует ногу и не штурмует её.
- **Google 429 `kind=spend`** — внешний spend/frequency-лимит. `Retry-After` отсутствовал,
  `next_allowed_at=00:05Z` — существующая kind-эвристика; ключи валидны (одиночный probe 200).
  Это не дефект fallback и не повод выключать функцию.
- **N01 (non-blocking):** в том же процессе после spend-429 проба не обходит credential
  cooldown; восстановление после инцидента опиралось на рестарт. Универсальный self-heal не
  заявляется.
- **N02 (non-blocking):** multi-key на одну группу live не проверялся; в проде один ключ на
  Google-группу.
- **Непрерывный backfill после `00:05Z`** в окне выката не наблюдался. Оценка кода: в `00:05Z`
  одновременно истекают group window и credential cooldown, `group_blocked()` авто-восстанавливает
  группу, следующий maintenance-tick идёт в Google напрямую. Это ожидание, а не наблюдение.
  Поэтому строка `PD-BACKFILL-01` — `READY_FOR_LIVE`, не VERIFIED.

**Точное условие закрытия:** один read-only чек после `2026-11-22T00:10:00Z`:
`graph_facts_vec > 32 014`, eligible missing `< 4 660`, отсутствие спина/новых серий 503,
журнал показывает fallback served/re-embedded; без рестарта, правок настроек, массовых вызовов
и LLM. Если 429 сохраняется — честная внешняя деградация, не VERIFIED. Это agent-owned
наблюдение, не QA владельца.

## 6. Disposition

**REVIEW (не VERIFIED).** 11 из 12 обязательных строк закрыты на deployed `7a4d5724d`;
единственная открытая строка — `PD-BACKFILL-01` (`READY_FOR_LIVE`), пассивное наблюдение
непрерывности backfill после внешнего 429. Продуктовый дефект не обнаружен: fallback работает,
повторного исчерпания retry нет, векторизация реально восстановлена (+200 строк, KNN). Но
история корректива начиналась с ложного VERIFIED при живом 503, а owner прямо запрещает
объявлять VERIFIED при отсутствии восстановления векторизации. Поэтому непрерывность после
`00:05Z` не подменяется код-рассуждением: до одного дешёвого read-only чека — REVIEW.

Это не `WAITING_EXTERNAL` всей задачи: внешний 429/503 не блокирует выпуск исправления; открыт
ровно один пассивный факт. После чека строка переводится в VERIFIED, и release-гейт
пересчитывается.

## 7. Гейты (точный вывод, без форсирования)

Команда: `.venv\Scripts\python.exe <OPENCODE_CONFIG>/tools/requirements_gate.py check
--map plans/features/p0-embed-503-failover/requirements-map-postdeploy.json ... --repo .`
(глобальный `python` в среде — Windows alias, поэтому использован venv проекта).

| Команда | Вывод | Код |
|---|---|---|
| `--stage plan` | `stage=plan inventory=11 manual=8 scoped=0 errors=0` | 0 |
| `--stage review --slice PD-DIAG --candidate 7a4d5724d` | `stage=review inventory=11 manual=8 scoped=3 errors=0` | 0 |
| `--stage review --slice PD-FIX --candidate 7a4d5724d` | `stage=review inventory=11 manual=8 scoped=3 errors=0` | 0 |
| `--stage review --slice PD-PROD --candidate 7a4d5724d` | `FAIL: PD-BACKFILL-01: missing candidate-bound independent Reviewer approval`; `stage=review inventory=11 manual=8 scoped=6 errors=1` | 1 |
| `--stage deploy --candidate 7a4d5724d` | `FAIL: PD-BACKFILL-01: missing candidate-bound independent Reviewer approval`; `stage=deploy inventory=11 manual=8 scoped=12 errors=1` | 1 |
| `--stage release --candidate 7a4d5724d --deployed-commit 7a4d5724d` | `FAIL: PD-BACKFILL-01: mandatory not ['VERIFIED'] (got READY_FOR_LIVE)`; `stage=release inventory=11 manual=8 scoped=12 errors=1` | 1 |

Единственная причина красноты review/deploy — отсутствие `approved_postrelease_wait` от
Reviewer для пассивного наблюдения; release — статус `READY_FOR_LIVE`. Это честное состояние
ожидания, а не ошибка привязки: все остальные 11 строк проходят, артефакты/хеши/кандидат
совпадают. Фиктивного одобрения будущего наблюдения не добавлялось.

Read-only план-гейт amendment-карты E-трека (для `PD-NODUP-01`):
`stage=plan inventory=15 manual=2 scoped=0 errors=0` (код 0).

## 8. Backlog (dedup, non-blocking)

Зарегистрированы в `plans/backlog.md`, раздел «P0 EMBED-503-FAILOVER, release 2.58.231
postdeploy corrective»:

| ID | Класс | Суть |
|---|---|---|
| `BL-EMBED-POSTDEPLOY-R1-N01` | low, limitation | same-process spend-429: проба не обходит credential cooldown; не универсальный self-heal; инцидент покрыт рестартом |
| `BL-EMBED-POSTDEPLOY-R1-N02` | low, hardening | второй healthy credential той же группы может быть пропущен; в проде один ключ на группу |
| `BL-REL231-NB01` | trivial, evidence accuracy | `git diff --check base..HEAD` rc=2 из-за trailing whitespace в committed `test-output/*.txt`; content tip rc=0, продукта не касается |
| `BL-REL231-NB02` | low, observation | probe-троттлинг per-group 900 s: следующий P2 может проверить вторую parked-группу; спама нет |
| `BL-REL231-NB03` | low, observation | слот пробы отмечается до `scheduler.acquire`; при concurrency-busy окно расходуется без HTTP |
| `BL-E503-GOOGLE-SPEND-429` | external | Google 429 `kind=spend` после 100 элементов, Retry-After нет, оценка `00:05Z`; ключи валидны; не product defect |

`BL-E503-APINET-JOURNAL` дополнен фактом 2.58.231: apinet 503 остаётся внешним, причина пустого
журнала не подтверждена. E-TRUNC/E-LAG **не дублировались**: остаются `EXP-E-TRUNC-01`/
`EXP-E-LAG-01` (+DOD-B/STAMP) в amendment-карте `smart-execution-reliability-01` со статусом
PENDING; в backlog — существующий dedup-указатель `BL-E503-EXP-AMENDMENTS`.

## 9. Disposition и следующий слот

- **Строки:** 11 VERIFIED / 1 READY_FOR_LIVE / 0 REVIEW / 0 PENDING.
- **Задача:** REVIEW — ожидает один пассивный read-only чек после `00:10Z`; статус и
  `plans/progress_scope.json` обновляет Orchestrator, этот артефакт их не переписывает.
- **Следующий слот:** **M4C C2 release** (`mod-acl-ux-01`) — независимая зависимость-готовая
  работа; corrective 2.58.231 её не затрагивает (write scope не пересекается, UI/DDL не менялись).
  Пассивное наблюдение не занимает execution slot и не блокирует C2.
- **Не делать:** повторный деплой, рестарт, ручную правку `embedding_quota_state`, массовый
  backfill, смену модели/ключей/настроек, новый эпик/очередь.

## 10. Доказательная база

| Артефакт | Путь | SHA-256 |
|---|---|---|
| Deploy 2.58.231 (md) | `plans/features/p0-embed-503-failover/evidence/release-2.58.231/deploy-2.58.231.md` | `6e9a516d2cd88c7d572deb228c2b5c03fe4ada8f3e4aaee4c9ebb77d58be852b` |
| Deploy 2.58.231 (json) | `plans/features/p0-embed-503-failover/evidence/release-2.58.231/deploy-2.58.231.json` | `33a3b8cc58cce70a0d820a35f967acaf1552fa819a2071af909bef184bc363e6` |
| Delta-review 2.58.231 | `plans/features/p0-embed-503-failover/evidence/release-2.58.231/delta-review-r1.md` | `53612780f369ada45445b246c2102dec38e1a3f3ecd99e29de549e83edecbf56` |
| Postdeploy forensic 2.58.230 | `plans/features/p0-embed-503-failover/evidence/postdeploy-2026-11-22.md` | `c3ff4ed65c3a60892fb6aeaa3412045dd68ec6051f3c29ab23121be0d42e334e` |
| Postdeploy fix (D1/D2/D3) | `plans/features/p0-embed-503-failover/evidence/postdeploy-fix.md` | `8f600023ec6e8afecb373ff40e3ef316d90d55187c799fa3ad654bc4d54f8ab4` |
| Fix review r1 | `plans/features/p0-embed-503-failover/evidence/postdeploy-fix-review-r1.md` | `951368262c217fad0666ac3b577b966dfc23f306a35af0e94d7be20304d62a09` |
| E-трек amendments (PENDING) | `plans/features/smart-execution-reliability-01/requirements-map-exp-amendment.json` | `95521e1d0bbd5267a2107522b867d3bd68d3f322aeda16c3534fe17c14ea1647` |

## 11. Границы этой записи

- Не выполнялись: деплой, SSH, прод-записи, вызовы провайдеров/LLM, изменения ключей, настроек,
  `embedding_quota_state`, индексов и БД; правка `plans/progress_scope.json`,
  `plans/workflow_state.md`, `plans/current_task.md`, продуктового кода и тестов.
- Изменены только: `requirements-map-postdeploy.json`, этот артефакт и раздел backlog.
- `integrity_check` полной копии backup в 2.58.231 не выполнялся (`quick_check=ok`); на выкат
  не влияет (DDL 0, БД релизом не менялась).
- `schema_migrations` rows=37 при max=48 — историческая таблица; инвариант
  max=user_version=48 и отсутствие DDL подтверждены.
- Окно наблюдения — `22:53:48–23:15:54Z`; дальнейшие тики и поведение после `00:05Z` — фоновая
  эксплуатация, не гейт. Один read-only чек после `00:10Z` — точное условие закрытия
  `PD-BACKFILL-01`.

## 12. Addendum 2026-11-22 — PD-BACKFILL-01 закрыт (VERIFIED)

- **Основание:** deploy 2.58.232 @ `462568ed7662cf5786a543bce8ecb6618e073c87`
  (master `bca203981`), §9/§14 и JSON `embedding` T0/T1/T2. Проверка выполнена на
  deployed-байтах, содержащих корректирующий код 2.58.231: `git diff --name-only
  7a4d5724d 462568ed7 -- services config` = только `services/access*.py`,
  `services/chat_params.py`, `services/roles.py`, `config/settings.py`; embedding-файлы
  не менялись.
- **Close condition выполнен:**
  - `graph_facts_vec` 32 164 (T0 00:47:44Z) → **32 364** (T1 00:56:50Z) → **32 364**
    (T2 01:03:01Z); threshold `> 32 014` — да.
  - eligible missing 4 510 → 4 310 → **4 395**; threshold `< 4 660` — да (+85 новых
    eligible фактов за окно объясняют рост от T1).
  - Спина нет: maintenance-tick 01:02:26Z — ровно **1** primary-попытка (apinet 503,
    park 60 s), Google-группы отсечены credential cooldown/429, `processed=0`,
    `EmbeddingRetriesExhausted`; `EMBED_API_FAILED` 24h = 0; новых 503-серий нет.
  - Journal 00:52–01:03: 2 transport error, 2 leg parked, 2 rate limit,
    2 group probe recovered, 1 `re-embedded 200 facts` (00:52:52Z), 0 Traceback.
  - KNN по сохранённому вектору: fact `32843` rank 1, distance 0.0.
- **Почему не REVIEW при сохраняющемся 429.** После cooldown 00:05Z дренаж реально
  произошёл: предыдущий процесс 2.58.231 записал +150 (T0 уже 32 164/4 510 против
  32 014/4 660 в §4), затем внешний 429 в 00:14Z снова припарковал группы; после рестарта
  2.58.232 bounded probe (D2) восстановил обе группы и записал ещё +200. То есть это не
  случай «429 без восстановления», а восстановление с повторным внешним лимитом.
- **Внешняя граница (не VERIFIED-часть):** Google 429 `kind=spend` сохраняется,
  `next_allowed_at=2026-11-23T00:05Z` (обе группы `exhausted`); остаток **4 395** в этом
  окне не дренирован и вручную не форсировался; apinet 503 внешний. Полный/непрерывный
  self-heal и отсутствие векторизации не заявляются и не опровергаются.
- **Гейты (точный вывод):**

| Команда | Вывод | rc |
|---|---|---|
| `--stage plan` | `stage=plan inventory=11 manual=8 scoped=0 errors=0` | 0 |
| `--stage review --slice PD-PROD --candidate 7a4d5724d…` | `stage=review inventory=11 manual=8 scoped=6 errors=0` | 0 |
| `--stage deploy --candidate 7a4d5724d…` | `stage=deploy inventory=11 manual=8 scoped=12 errors=0` | 0 |
| `--stage release --candidate 7a4d5724d… --deployed-commit 7a4d5724d…` | `stage=release inventory=11 manual=8 scoped=12 errors=0` | 0 |

  Карта: `requirements-map-postdeploy.json` → `binding_postdeploy_close_2026_11_22`,
  `gate_status.postdeploy_close_2_58_232_gates_2026_11_22`; строка `PD-BACKFILL-01`
  = VERIFIED, 5 evidence-записей (добавлена `production` на deploy 2.58.232).
- **Счёт:** 12 обязательных строк → **12 VERIFIED / 0 RFL / 0 REVIEW / 0 PENDING**;
  задача `p0-embed-503-failover-postdeploy` переходит REVIEW → **VERIFIED**;
  `plans/progress_scope.json` и `workflow_state.md` обновляет Orchestrator.
- **Backlog без изменений:** `BL-EMBED-POSTDEPLOY-R1-N01/N02`, `BL-REL231-NB01/02/03`,
  `BL-E503-GOOGLE-SPEND-429` остаются non-blocking; E-TRUNC/E-LAG не дублируются
  (`BL-E503-EXP-AMENDMENTS`). Новых эпиков/очередей нет.
