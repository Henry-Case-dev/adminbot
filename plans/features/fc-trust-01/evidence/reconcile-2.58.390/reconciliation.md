# FC-TRUST-01 — сверка карты с production 2.58.390 (2026-12-25)

## 1. Идентичность и границы работы

- Product/test candidate: `b5d1dda523413798a09799954b6c2e23e9d7e0a4`. От deployed он отличается только version pin в `config/settings.py` и `tests/test_r04_04_qrng_matrix.py`; продовый diff 2.58.389→2.58.390 затрагивает только файлы FC-TRUST (`factcheck_*`, `temporal_factcheck`, `audit_redaction`, `database`, `web/*`, version/tests/evidence).
- Production 2.58.390: `bad649365e67471ae4e5c03080ac1e919cf7257b`, tree `5ddafa396e4a4a67c1045a4f7dbeabbf5d8967f7`, deploy-ветка `release/2.58.390-final`. Поручение владельца фиксирует GitHub ref `release/2.58.390` = `bad649365`; evidence-only follow-up `69676d2b273f499c3a795a53ac79a9998b2e0b68` (HEAD этой ветки) меняет только отчёты/карту.
- Предыдущий production: `ab2b593493f696f68d4428effcf4dc09876a016c` (2.58.389). База release evidence: `58faeb54c26427776b8c2d4135cf98453d986b98`.
- Ветка сверки: `fc-trust-01-reconcile-2.58.390`. Изменены только карта, evidence и копия поручения владельца. Продуктовый код, промпты, Personality/Style/Expression, настройки, тарифы, PERMsoc, ACL, БД не менялись. Deploy/push не выполнялись, DONE всего эпика не заявляется.
- Поручение владельца 2026-12-25: `plans/owner_inputs/2026-12-25-audit-release-2.58.386-390.md`, sha256 `521a49adccd963b4ca0cef8917453c298e08e9ab747e9836aab4e087d47e864c`.
- Исторический независимый review-r2: `plans/features/fc-trust-01/evidence/fct-s0-s6-evidence-2026-11-29/review-r2.md`, sha256 `d1dba7413952cbc26e9978ea3798beb3d325e06b387333344544a2b03ca03150`.

## 2. Поручение владельца и Law 15

Владелец указал, что карта FC-TRUST сохраняет ожидание внешнего доступа по FCT-223 при `live_required=false`, а FCT-175 и FCT-224 остаются открытыми (FCT-224 — охват регрессии); фиктивный PASS не ставить. Требуется разделить:
1. обязательную проверку по симуляции/локальному прогону, которая фактически выполнена и имеет evidence;
2. уже доставленный код, подтверждённый на 2.58.390;
3. необязательное наблюдение на внешних сервисах (live-провайдеры/Telegram), которое не является блокером по действующей директиве владельца 2026-12-24 (Law 15).

Симуляция/локальный реплей не выдаётся за live: реальные поисковые ключи, живые LLM/vision-провайдеры и авторизованный Telegram в этой среде недоступны. Историческая live-запись 2.58.275 для FCT-175 сохранена как историческая, а не как текущее доказательство.

## 3. Инвентарь карты до и после

Всего строк: `items` 161, `additional_requirements` 47; required-строк 141 (`items` 106, `additional_requirements` 35).

До сверки (required):
- `items`: PENDING 3, READY_FOR_LIVE 9, REVIEW 54, VERIFIED 40
- `additional_requirements`: PENDING 12, READY_FOR_LIVE 1, REVIEW 4, VERIFIED 18
- итого: PENDING 15, READY_FOR_LIVE 10, REVIEW 58, VERIFIED 58
- non-VERIFIED строк: **83**, уникальных req_id: **76**.

После сверки (required):
- `items`: READY_FOR_LIVE 9, REVIEW 53, VERIFIED 44
- `additional_requirements`: PENDING 12, READY_FOR_LIVE 1, REVIEW 2, VERIFIED 20
- итого: PENDING 12, READY_FOR_LIVE 10, REVIEW 55, VERIFIED 64
- non-VERIFIED строк: **77**, уникальных req_id: **74**.

Все строки (включая non-required/дубликаты): `items` PENDING 55, READY_FOR_LIVE 9, REVIEW 53, VERIFIED 44; `additional_requirements` PENDING 24, READY_FOR_LIVE 1, REVIEW 2, VERIFIED 20.

## 4. Что изменено в карте

- **VERIFIED (+6 строк):** FCT-011 `L00033`–`L00036` и `MAN-FCT-11`; FCT-317 `MAN-FCT-26`. Основание: исторический независимый review-r2 явно дал `APPROVED_FOR_BINDING / VERIFIED` этим строкам на 2.58.275 (review candidate `8f152fb7`, продуктовые байты `8daef97c8`), плюс новые candidate-bound прогоны на продуктовых байтах 2.58.390: FCT-011 probe **3 passed**; FCT-317 focused suite **127 passed** (retrieval/resources/admission/debug_config) и отдельный deterministic probe `probes/probe_fct317_max_symbols.py` **ALL CHECKS PASSED, exit 0**: hot-cache `limits.factcheck_max_symbols=555` и settings fallback `4000` подставляются в system prompt активного `check_claim`, evidence-budget/cooldown остаются отдельными. `tests/test_hot_config.py` в combined прогоне даёт 2 failed на не-JSON моках в structured scope (до legacy assertions) и как доказательство active wiring не используется. Историческое одобрение не переоценивается как live-доказательство.
- **REVIEW (3 строки, бывшие PENDING):** FCT-175 (`L00243`), FCT-223 (`L00282`), FCT-224 (`L00283`) — добавлены candidate-bound доказательства и явное разделение (a)/(b)/(c); статус REVIEW, не VERIFIED, фиктивного PASS нет.
- **REVIEW сохранён (2 строки):** FCT-135 (`L00207`) и FCT-222 (`L00281`) — исторический review-r2 дал VERIFIED на 2.58.275, но текущие candidate-bound прогоны показывают соответственно 176 passed/1 failed (устаревший MagicMock без `first_name`) и 2 failed (намеренно изменённые после 2.58.275 контракты structured basis и R05 renderer). Строки честно остаются REVIEW.
- **READY_FOR_LIVE сохранён (10 строк):** 9 items (FCT-022, FCT-101..106, FCT-701, FCT-176; у FCT-176 `live_required=false`) и `MAN-FCT-24`/FCT-316. Live-наблюдение не выполнялось; для FCT-176 добавлено явное пояснение, что внешнее наблюдение необязательно, live-приёмка не заявлена.
- **PENDING сохранён (12 additional):** MAN-FCT-09, MAN-FCT-10, MAN-FCT-12, MAN-FCT-31, MAN-FCT-35, MAN-FCT-36, MAN-FCT-37, MAN-FCT-42, MAN-FCT-43, MAN-FCT-44, MAN-FCT-45, MAN-FCT-47 — новых независимых/candidate-bound доказательств в этой сверке нет; не повышались.
- **Остальные REVIEW сохранены без повышения:** включая FCT-901/902/903/905 (независимый review 2026-12-25 имеет `READY_TO_SHIP`, но явно оставляет эти строки REVIEW), FCT-113, FCT-192, FCT-211, FCT-136, FCT-503/504/604/802/803/805/220/226 и S7-строки 150–179/169/174. Нового независимого proof для них нет.

## 5. FCT-175 / FCT-223 / FCT-224 — разделение по поручению владельца

| Строка | (a) Обязательная локальная симуляция/регрессия — фактически выполнена | (b) Доставленный код 2.58.390 | (c) Необязательное внешнее наблюдение | Статус |
|---|---|---|---|---|
| FCT-175 (`L00243`) | Реальный класс `services.search_aggregator.SearchAggregator` и `httpx.MockTransport` по реальным URL провайдеров: `tests/test_search_aggregator.py` + `tests/test_search_source_dates.py` = **54 passed**, exit 0. Ключи TAVILY/EXA отсутствуют (только boolean-проверка, значения не читались). Историческая live-запись 2026-11-29 на 2.58.275 (3/3 живых прогона с реальными ключами) сохранена как историческая. | Подтверждён: `bad649365` = product/test `b5d1dda52` + version/release metadata; файлы SearchAggregator не менялись между 2.58.389 и 2.58.390. | Реальные поисковые ключи/API сейчас недоступны; текущее live-наблюдение не выполнялось и не заявляется как E2E; необязательно по Law 15. | **REVIEW** |
| FCT-223 (`L00282`) | Полная цепочка query→read→proof→verdict→publication на реальном продуктовом пути: 8/8 локальных симуляционных сценариев (`R1–R4` + replay `A1/A14/A2/H1`) `completed`, `errors=[]`; есть run, evidence, claim_trace, SendMessage и durable ledger. Внешние границы (поиск/фетч, Vision, ответы модели) контролируемо симулированы/воспроизведены; материалы синтетические и помечены. | Подтверждён: те же продуктовые байты `b5d1dda52` в `bad649365`. | Живые провайдеры/ключи и авторизованный Telegram недоступны; live E2E и полная live-приёмка не заявляются; необязательно по Law 15. | **REVIEW** |
| FCT-224 (`L00283`) | Широкий регрессионный прогон по смежным доменам фактически выполнен (direct, search, vision, reply/media, commands/admin, style/QRNG, selfdiag, memory/history, PG, summary_memory): результаты, падения и тайм-аут сохранены в raw. Файлы упавших/зависших тестов не изменялись между 2.58.389 и 2.58.390; причины падений отдельно не классифицировались, зелёный PASS по всем смежным подсистемам не заявляется. | Подтверждён: `bad649365` = product/test `b5d1dda52` + version pin и release/map метаданные. | Для FCT-224 внешнее наблюдение не требуется. | **REVIEW** |

## 6. Проверки и фактические результаты

Все pytest-команды выполнялись с `ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1` через `/scratch/r05-venv312/bin/python -m pytest -q -p no:cacheprovider ...` на HEAD `69676d2b` (product candidate `b5d1dda52`, deployed 2.58.390 `bad649365`); новый deterministic probe FCT-317 выполнен на checkout HEAD `ea5cf1b49` (product/test bytes совпадают с candidate). Заголовки raw-логов приведены к единой паре product candidate `b5d1dda52` / deployed `bad649365` (product/test байты совпадают, кроме version pin в `config/settings.py` и `tests/test_r04_04_qrng_matrix.py`; deployed также несёт release/map метаданные); trailing whitespace в raw-логах удалён. Полные stdout-логи — в `plans/features/fc-trust-01/evidence/reconcile-2.58.390/raw/`.

| Проверка | Результат | Файл |
|---|---|---|
| Все `tests/test_fc_trust_*.py` | **330 passed, 7 skipped**, exit 0 | `raw/fc_trust_all_2.58.390.txt` |
| FCT-011 `TestFCT011ControlBase` | **3 passed**, exit 0 | `raw/fct011_control_base_2.58.390.txt` |
| FCT-317 clean focused suite (retrieval, resources, admission, debug_config) | **127 passed**, exit 0; покрывает budget/antispam/param registration, сам по себе active max_symbols wiring не проверяет | `raw/fct317_clean_2.58.390.txt` |
| FCT-317 active max_symbols wiring probe | **ALL CHECKS PASSED**, exit 0 — real `check_claim` → structured envelope → Writer system prompt: hot cache `555` и settings fallback `4000`; `{max_symbols}` заменён; search-evidence budgets и cooldown отдельно; legacy SearchAggregator compatibility arg остаётся `2500` и не режет выдачу | `raw/fct317_max_symbols_wiring_2.58.390.txt`, `probes/probe_fct317_max_symbols.py` |
| FCT-317 combined с `tests/test_hot_config.py` | 2 failed / 119 passed, exit 1 — моки `test_hot_config` возвращают не-JSON (`"вердикт"`/`"ок"`) в active structured scope до legacy assertions; падение зафиксировано, как доказательство active wiring не используется | `raw/fct317_limits_antispam_2.58.390.txt` |
| FCT-175 SearchAggregator + source dates | **54 passed**, exit 0; `TAVILY_API_KEY=False`, `EXA_API_KEY=False` | `raw/fct175_search_aggregator_2.58.390.txt` |
| FCT-223 available-model local simulation (R1–R4) + replay (A1/A14/A2/H1) | **8/8 completed, errors=[]**; runs=1, evidence=1–2, claim_trace=true, SendMessage + ledger во всех; в R3 `USD/RUB` есть только в отклонённом/open evidence, не в публичном тексте | `raw/available-model-2.58.390/summary.json`, `run_r1_r4.txt`, `run_replay_p0.txt`, `results/`, `replay-results/` |
| FCT-224 adjacent regression groups | direct 273 passed/2 failed; search 73 passed; vision 25 passed/38 skipped; reply_media 151 passed/5 failed; commands_admin 106 passed; style_qrng 152 passed/3 failed; selfdiag 142 passed; memory_history 96 passed/1 skipped; pg 47 passed; summary_memory timeout в teardown (exit 1) | `raw/fct224_groups_2.58.390.txt` |
| FCT-224 summary_memory отдельный тест / повтор файла | отдельный тест 1 passed; полный файл снова timeout в teardown, exit 1 | `raw/fct224_summary_memory_rerun_2.58.390.txt` |
| FCT-135 focused reply-context suite | **176 passed, 1 failed**, exit 1 — stale `MagicMock` без `first_name` даёт `<MagicMock...>` в `UserResolutionMap` | `raw/fct135_context_regression_2.58.390.txt` |
| FCT-222 `TestFCT222FiveDistinctions` | **2 failed**, exit 1 — требуется структурированный `basis`, R05 renderer больше не печатает «Недостаточно данных для проверки» (начинает с «Разбор.») | `raw/fct222_probe_2.58.390.txt` |
| FCT-113/FCT-192 assertion/relation/corrective/R05/retrieval/S1 | **176 passed**, exit 0 | `raw/fct113_fct192_assertion_relation_2.58.390.txt` |
| Первичный объединённый FCT-224 прогон | прерван timeout в `test_summary_memory.py` (exit 1), заменён группами выше; файл сохранён как честный след | `raw/fct224_adjacent_regression_2.58.390.txt` |

### Наблюдения по падениям FCT-224

`git diff --name-only ab2b5934 bad649365 -- services/direct_chat_service.py services/status_service.py services/media_download.py handlers/youtube.py tests/test_direct_chat.py tests/test_evol_reply_context_consumers.py tests/test_qrng_p1_isolation.py tests/test_youtube_video_media.py tests/test_summary_memory.py services/summary_memory.py` — **пусто**: ни один из падающих/зависших тестов и их файлов не менялся между deployed 2.58.389 и 2.58.390. Продуктовый diff 389→390 затрагивает только `config/settings.py`, `services/audit_redaction.py`, `services/database.py`, `services/factcheck_orchestrator.py`, `services/factcheck_planner.py`, `services/factcheck_service.py`, `services/temporal_factcheck.py`, `web/api/routes.py`, `web/app.js`, `web/index.html`, `web/static/app.css` и соответствующие tests/evidence.

Падения/тайм-аут фактически наблюдались в raw-логах; их файлы не входят в diff 389→390. Отдельная классификация причин падений в этой сверке не выполнялась, поэтому FCT-224 остаётся REVIEW и зелёный PASS не заявляется.

## 7. Пропавшие исторические артефакты в не-VERIFIED строках

Проверка `os.path.exists` по evidence старых non-VERIFIED required-строк выявила **21 отсутствующих путей (96 ссылок)** в текущем HEAD. Эти пути не используются как новые/текущие артефакты и не выдаются за существующие; сохранены только как историческая разметка. Новые evidence-записи указывают только на существующие файлы HEAD и снабжены sha256 (отсутствующих путей среди новых записей нет). Всего по всем 141 required-строкам старые отсутствующие пути: 34 пути / 194 ссылки (без изменений).

- `plans/features/fc-trust-01/analysis/2026-11-28-s0-trace-and-old-maps.md` — 11 ссылок
- `plans/features/fc-trust-01/evidence/fct-contract-decisions-2026-11-28/decisions.md` — 5 ссылок
- `plans/features/fc-trust-01/evidence/fct-s1-gaps-2026-11-28/implementation.md` — 4 ссылок
- `plans/features/fc-trust-01/evidence/fct-s1-gaps-2026-11-28/review-r2/review-r2.md` — 4 ссылок
- `plans/features/fc-trust-01/evidence/fct-s2-target-implementation-2026-11-27/review-r2.md` — 8 ссылок
- `plans/features/fc-trust-01/evidence/fct-s3-retrieval-remaining-2026-11-28/implementation.md` — 1 ссылок
- `plans/features/fc-trust-01/evidence/fct-s3-retrieval-remaining-2026-11-28/review-r1/review-r1.md` — 1 ссылок
- `plans/features/fc-trust-01/evidence/fct-s4-u2-2026-11-28/implementation.md` — 2 ссылок
- `plans/features/fc-trust-01/evidence/fct-s4-u2-2026-11-28/review-r1/review-r1.md` — 2 ссылок
- `plans/features/fc-trust-01/evidence/fct-s5-u1-2026-11-28/implementation.md` — 3 ссылок
- `plans/features/fc-trust-01/evidence/fct-s5-u1-2026-11-28/review-r1/review-r1.md` — 3 ссылок
- `plans/features/fc-trust-01/evidence/fct-s6-u1-2026-11-28/implementation.md` — 2 ссылок
- `plans/features/fc-trust-01/evidence/fct-s6-u1-2026-11-28/review-r1/review-r1.md` — 2 ссылок
- `plans/features/fc-trust-01/evidence/fct-s6-u2-2026-11-28/implementation.md` — 1 ссылок
- `plans/features/fc-trust-01/evidence/fct-s6-u2-2026-11-28/review-r1/review-r1.md` — 1 ссылок
- `plans/features/fc-trust-01/evidence/fct-s6-u3-2026-11-28/review-r1.md` — 4 ссылок
- `plans/features/fc-trust-01/evidence/fct-s6-u3-2026-11-28/review-r2.md` — 4 ссылок
- `plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct1001-904-adjacent.txt` — 1 ссылок
- `plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/raw/green-fct906-param-coverage.txt` — 1 ссылок
- `plans/features/fc-trust-01/evidence/fct-s7-acceptance-2026-11-28/review-r2.md` — 35 ссылок
- `plans/features/release-test-barriers-2026-11-28/review-r1.md` — 1 ссылок

## 8. Честные остатки и следующий шаг

- Граница «симуляция vs live»: реальные поисковые ключи, живые LLM/vision-провайдеры и авторизованный Telegram в этой среде недоступны; текущие live-наблюдения не выполнялись и не заявляются. Историческая live-запись 2.58.275 по FCT-175 остаётся исторической. По Law 15 это не блокирует независимую работу и не требует ручной проверки владельцем.
- FCT-175/223/224 переведены в REVIEW, не VERIFIED; независимая приёмка/ревью нужны для решения по ним.
- FCT-317 сохранён VERIFIED по historical review-r2 и новому deterministic probe active wiring (`555` hot / `4000` fallback в Writer system prompt, evidence-budget/cooldown отдельно); 2 падения `tests/test_hot_config.py` на не-JSON моках в structured scope остаются видимыми и как доказательство не используются.
- FCT-135/FCT-222 остаются REVIEW из-за текущих падений (устаревшая фикстура / намеренно изменённые контракты); продуктовые изменения в этой сверке не делались.
- 10 READY_FOR_LIVE и 12 PENDING additional-строк остались честно открытыми; FCT-901/902/903/905 оставлены REVIEW согласно независимому review 2026-12-25. Весь эпик не объявляется DONE, релиз не выполнялся.
- Карта обновлена: `deployed_commit=bad649365...`, `deployed_version=2.58.390`, `deployed_tree=5ddafa...`, `deployed_branch=release/2.58.390-final`; добавлены `release_binding` 2.58.390 и `binding_2026_12_25_2_58_390`; история строк сохранена.

## 9. Полная построчная таблица (83 не-VERIFIED required строки до сверки)

| Коллекция | source_id | req_id | slice | Было | Стало | Решение / фактическое основание |
|---|---|---|---|---|---|---|
| items | L00008 | FCT-211 | FCT-S0-CAUSE | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00033 | FCT-011 | FCT-S0-CAUSE | REVIEW | VERIFIED | исторический review-r2 (APPROVED_FOR_BINDING/VERIFIED на 2.58.275) + candidate-bound probe 3 passed на 2.58.390 |
| items | L00034 | FCT-011 | FCT-S0-CAUSE | REVIEW | VERIFIED | исторический review-r2 (APPROVED_FOR_BINDING/VERIFIED на 2.58.275) + candidate-bound probe 3 passed на 2.58.390 |
| items | L00035 | FCT-011 | FCT-S0-CAUSE | REVIEW | VERIFIED | исторический review-r2 (APPROVED_FOR_BINDING/VERIFIED на 2.58.275) + candidate-bound probe 3 passed на 2.58.390 |
| items | L00036 | FCT-011 | FCT-S0-CAUSE | REVIEW | VERIFIED | исторический review-r2 (APPROVED_FOR_BINDING/VERIFIED на 2.58.275) + candidate-bound probe 3 passed на 2.58.390 |
| items | L00042 | FCT-020 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00043 | FCT-021 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00044 | FCT-022 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00092 | FCT-113 | FCT-S1-CONTRACT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00093 | FCT-113 | FCT-S1-CONTRACT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00094 | FCT-113 | FCT-S1-CONTRACT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00095 | FCT-113 | FCT-S1-CONTRACT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00113 | FCT-101 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00114 | FCT-102 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00115 | FCT-103 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00116 | FCT-104 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00117 | FCT-105 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00118 | FCT-106 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00150 | FCT-503 | FCT-S4-EVIDENCE-VERDICT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00151 | FCT-504 | FCT-S4-EVIDENCE-VERDICT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00161 | FCT-604 | FCT-S4-EVIDENCE-VERDICT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00166 | FCT-701 | FCT-S2-TARGET | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| items | L00175 | FCT-802 | FCT-S5-RENDER | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00176 | FCT-803 | FCT-S5-RENDER | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00178 | FCT-805 | FCT-S5-RENDER | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00182 | FCT-901 | FCT-S6-OBSERVABILITY | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00183 | FCT-902 | FCT-S6-OBSERVABILITY | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00184 | FCT-903 | FCT-S6-OBSERVABILITY | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00186 | FCT-905 | FCT-S6-OBSERVABILITY | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00207 | FCT-135 | FCT-S0-CAUSE | REVIEW | REVIEW | исторический review-r2 дал VERIFIED на 2.58.275; текущий focused прогон 176 passed / 1 failed из-за устаревшего MagicMock без first_name; строка не повышена |
| items | L00208 | FCT-136 | FCT-S0-CAUSE | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00218 | FCT-150 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00219 | FCT-151 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00220 | FCT-152 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00221 | FCT-153 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00222 | FCT-154 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00223 | FCT-155 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00224 | FCT-156 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00225 | FCT-157 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00226 | FCT-158 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00227 | FCT-159 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00228 | FCT-160 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00229 | FCT-161 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00230 | FCT-162 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00231 | FCT-163 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00232 | FCT-164 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00233 | FCT-165 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00234 | FCT-166 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00235 | FCT-167 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00236 | FCT-168 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00237 | FCT-169 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00238 | FCT-170 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00239 | FCT-171 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00240 | FCT-172 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00241 | FCT-173 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00242 | FCT-174 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00243 | FCT-175 | FCT-S7-ACCEPT | PENDING | REVIEW | был PENDING; разделение (a) обязательная локальная проверка 54 passed с реальным SearchAggregator/httpx.MockTransport, (b) код доставлен в 2.58.390, (c) внешние ключи/live не проверялись и необязательны по Law 15; не VERIFIED |
| items | L00244 | FCT-176 | FCT-S7-ACCEPT | READY_FOR_LIVE | READY_FOR_LIVE | оставлено READY_FOR_LIVE: детерминированная граница покрыта S7 harness; фактическое наблюдение текста в Telegram не выполнялось и необязательно по Law 15 (live_required=false), live-приёмка не заявлена |
| items | L00245 | FCT-177 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00246 | FCT-178 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00247 | FCT-179 | FCT-S7-ACCEPT | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00279 | FCT-220 | FCT-S8-RELEASE | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| items | L00281 | FCT-222 | FCT-S8-RELEASE | REVIEW | REVIEW | исторический review-r2 дал VERIFIED на 2.58.275; текущий probe 2 failed на намеренно изменённых после 2.58.275 контрактах (structured basis и R05 renderer); строка не повышена |
| items | L00282 | FCT-223 | FCT-S8-RELEASE | PENDING | REVIEW | был PENDING; разделение (a) локальная симуляция 8/8 completed с полной цепочкой и доставкой, (b) код доставлен в 2.58.390, (c) live-провайдеры/Telegram не проверялись и необязательны по Law 15; не VERIFIED |
| items | L00283 | FCT-224 | FCT-S8-RELEASE | PENDING | REVIEW | был PENDING; (a) широкий смежный регрессионный прогон фактически выполнен, падения/тайм-аут зафиксированы в raw (файлы не менялись 389→390; причины отдельно не классифицированы), (b) код доставлен в 2.58.390; зелёный PASS не заявлен |
| items | L00285 | FCT-226 | FCT-S8-RELEASE | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-09 | FCT-001 | FCT-S7-ACCEPT | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-10 | FCT-010 | FCT-S0-CAUSE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-11 | FCT-011 | FCT-S0-CAUSE | REVIEW | VERIFIED | исторический review-r2 (APPROVED_FOR_BINDING/VERIFIED на 2.58.275) + candidate-bound probe 3 passed на 2.58.390 |
| additional_requirements | MAN-FCT-12 | FCT-012 | FCT-S0-CAUSE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-24 | FCT-316 | FCT-S6-OBSERVABILITY | READY_FOR_LIVE | READY_FOR_LIVE | live-наблюдение в этой среде не выполнялось; live_required=true; повышение не выполнялось |
| additional_requirements | MAN-FCT-26 | FCT-317 | FCT-S6-OBSERVABILITY | REVIEW | VERIFIED | исторический review-r2 (APPROVED_FOR_BINDING/VERIFIED на 2.58.275) + candidate-bound focused suite 127 passed + active max_symbols wiring probe ALL CHECKS PASSED (hot 555 / settings fallback 4000 в Writer system prompt, budgets/cooldown отдельно) на 2.58.390 |
| additional_requirements | MAN-FCT-31 | FCT-114 | FCT-S4-EVIDENCE-VERDICT | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-35 | FCT-140 | FCT-S7-ACCEPT | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-36 | FCT-180 | FCT-S7-ACCEPT | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-37 | FCT-190 | FCT-S0-CAUSE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-39 | FCT-192 | FCT-S3-RETRIEVAL | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-41 | FCT-194 | FCT-S6-OBSERVABILITY | REVIEW | REVIEW | новых независимых/candidate-bound доказательств, снимающих открытый статус, в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-42 | FCT-195 | FCT-S8-RELEASE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-43 | FCT-196 | FCT-S8-RELEASE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-44 | FCT-197 | FCT-S8-RELEASE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-45 | FCT-198 | FCT-S8-RELEASE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
| additional_requirements | MAN-FCT-47 | FCT-208 | FCT-S8-RELEASE | PENDING | PENDING | новых candidate-bound/независимых доказательств в этой сверке нет; повышение не выполнялось |
