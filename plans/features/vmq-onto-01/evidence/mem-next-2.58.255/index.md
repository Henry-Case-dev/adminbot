# VMQ-MEM-NEXT — три строки на выложенной сборке 2.58.255 (2026-11-27)

Роль: DevOps, evidence-only. Продуктовый код, deploy, рестарт, настройки и прод-БД не менялись;
провайдерских вызовов с успешным ответом **0**. Прод — 2 read-only SSH-подключения, временных
файлов на хосте не создавалось. Контролируемые прогоны — на локальной read-only копии прод-БД
(`snapshot-2.58.225.db`) кодом выложенного SHA в отдельном каталоге прогона (удалён после замера).

## 0. Идентичность и окружение

| Что | Значение | Класс |
|---|---|---|
| Прод SHA | `aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9` | production |
| Прод версия | `2.58.255`; `/healthz` 200 `{"status":"ok","version":"2.58.255"}` | production |
| Хост | `vps159032-gqg`, `server_utc 2026-11-27T02:44:48Z` | production |
| Юнит | `MainPID=753466`, `NRestarts=0`, `ExecMainStartTimestamp=Fri 2026-11-27 01:09:05 UTC` | production |
| SQLite | `user_version=49`, 131 таблица, `mca_events=629967`, live DB `6 717 272 064 B`; `df /` 44G free | production |
| Окно строки 1 | `>= 2026-11-24T16:07:06Z` (deploy 2.58.243 `10f7c0f5e`) | production |
| Копия для controlled | `snapshot-2.58.225.db`, 4 721 844 224 B, sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7` | controlled |
| Код controlled | worktree на `aa4e9098a` (blob `services/direct_chat_service.py` = `2af124d1cbd30175792ce2477a1ccd081d19144f`) | controlled |
| Производная | backup live-copy → `deriv-258255.db` (13.3 s), миграция 48→49 кодом 2.58.255, `quick_check=ok`: `graph_facts=34867`, `graph_facts_vec=31704`, `mca_events=455705` | controlled |
| Провайдер | rerank 0; embed: 14 попыток в прогоне 1 — **все неуспешны** (`apinet.cloud` `LLMServerError`, Google `FAILED_PRECONDITION: User location is not supported`), в прогоне 2 — 0 (объявленная заглушка) | controlled |

---

## 1. `VMQ-NEXT-01` — честные `period_kept` / `subject_proxy` на ходе

```json
{
  "row": "VMQ-NEXT-01",
  "verdict": "NOT_SATISFIED",
  "class": "production",
  "discriminator": "На реальном ходе durable period_fill несёт vector_leg/vector_rows/vector_pool_miss/subject_proxy, а строка хода — period_kept; при непустой векторной ноге subject_proxy содержит knn. Провал дискриминатора: vector_rows=0 и пустой subject_proxy при ok-ноге, подстановка 'нашлось' без трассы, либо второй периодный проход на тот же блок.",
  "observed_on_production": {
    "turn_events": 183,
    "turns_distinct_trace": 46,
    "turn_window": ["2026-11-25T02:02:06Z", "2026-11-26T20:33:23Z"],
    "period_fill_rows": 32,
    "period_fill_by_leg": {"ok": 27, "error": 5},
    "period_fill_vector_rows_ge_1": 22,
    "period_fill_subject_proxy_with_knn": 22,
    "period_fill_pool_miss_1_with_0_rows": 5,
    "period_fill_vector_admission": "compatible / ADMITTED_COMPATIBLE во всех 32 строках",
    "period_fill_traces_distinct": 31,
    "period_fill_max_rows_per_trace": 2,
    "period_fill_window": ["2026-11-25T04:12:55Z", "2026-11-26T20:32:49Z"],
    "trace_with_two_rows_note": "a61bf6d6e3094c50b51876df6ec1b733 — две строки 2026-11-25T09:32:28Z и 09:32:53Z, разнесены на 25 с (разные построения блока). trace_id здесь pipeline-scoped: одни и те же 4 события хода покрывают несколько сообщений, поэтому 'одна нога на блок' считается по строкам `direct: rag block` и durable-строкам, а не по trace",
    "rag_block_lines": 35,
    "rag_block_lines_by_vector_leg": {"ok": 20, "n/a": 15},
    "rag_block_lines_period_kept_gt_0": 14,
    "rag_block_lines_period_kept_sum": 21,
    "rag_block_lines_subject_proxy_with_knn": 4,
    "period_rejected_subject_total": 323,
    "counts_patterns": {"direct: rag block absent": 0, "period vector leg not accepted": 0, "unified rag retrieval failed": 0, "rag facts failed": 0},
    "memory_policy_seen": {"auto": 35, "operative": 0},
    "leg_error_rows": {"n": 5, "window": ["2026-11-25T12:21:02Z", "2026-11-25T12:37:27Z"], "build": "2.58.247 (aa185309c в неё не входил)", "detail": "vector_leg=error, vector_rows=0, fts_words_total=0; исправлено с 2.58.248"}
  },
  "clauses": {
    "one_period_leg_per_block": "наблюдено: 35 строк `direct: rag block`, 32 durable-строки period_fill, ни один блок не дал двух строк",
    "k_eq_32": "источник на выложенном SHA: `_RAG_PERIOD_POOL = 32` (direct_chat_service.py:17289), передаётся как k в `_rag_append_period_rows` (17644/17654), сам k выше 32 не поднимается; в телеметрию k по-прежнему не пишется",
    "honest_period_kept": "наблюдено: 14 строк с period_kept в 1..2, значения согласованы с subject_proxy/vector_rows; period_kept есть только в журнале, в durable usage_json его нет (гэп телеметрии, не подстановка)",
    "subject_proxy_for_real_vector_row": "наблюдено: 22 durable-строки с subject_proxy {\"knn\": N>0, \"lexical\": M} и 4 строки журнала с knn в гистограмме",
    "delivery_or_honest_pool_miss": "наблюдено: 21 периодная строка реально в блоках (period_kept>0), 5 строк с vector_pool_miss=1 при 0 строк",
    "reject_when_state_not_compatible": "наблюдено: 0 строк 'period vector leg not accepted', все 32 строки vector_admission.state=compatible",
    "operative_byte_identical_no_vector_leg": "НЕ наблюдалось: 0 ходов с memory_policy=operative из 35 блоков"
  },
  "baseline_comparison": {
    "baseline": "2.58.188, 2026-11-11: 2 хода, period_kept=0, vector_rows=0, vector_pool_miss=1, subject_proxy пустой",
    "current": "тот же набор полей на 2.58.243..255 даёт непустую векторную ногу и knn-прокси; поведение НЕ совпадает с прежней записью — расширено, а не деградировало",
    "not_rewritten": "старая запись 2026-11-11 остаётся верной для своего окна"
  },
  "parked": {
    "precondition": "один реальный прямой ход с memory_policy=operative (структурный сигнал плана), после которого сравнивается байт-паритет блока и отсутствие векторной ноги",
    "needs_code": false,
    "who": "DevOps/Builder по факту следующего operative-хода; правок продукта не требуется"
  },
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/prod-row1.json",
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/prod-journal.json",
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/prod-row1-probe.py",
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/prod-journal-probe.py"
  ],
  "commands": [
    "ssh -i <key> root@<prod> 'echo <b64> | base64 -d | timeout 240 python3 -'  # prod-row1-probe.py, mode=ro + PRAGMA query_only=ON",
    "ssh -i <key> root@<prod> 'echo <b64> | base64 -d | timeout 240 python3 -'  # prod-journal-probe.py, один проход journalctl"
  ]
}
```

Побочное наблюдение (не вердикт строки): в 34 из 35 блоков текущий год доминирует, в одном
(`2026-11-26T06:25:14Z`, чат `-1002661910336`, `facts=3`) `rag_years={2023:2, 2026:1}` — текущий год
в меньшинстве на реальном ходе. Клауза C2 приёмки `VMQ-NEXT-04` сформулирована для контрольного
вопроса, поэтому это фиксируется как факт для карты, а не как провал строки.

---

## 2. `VMQ-NEXT-03` — пустой вердикт не гасит защищённую периодную строку

```json
{
  "row": "VMQ-NEXT-03",
  "verdict": "NOT_SATISFIED",
  "class": "controlled",
  "discriminator": "При двойнике rerank → валидный {\"selected\":[]} защищённая периодная строка 2023–2024 с stems_shared>=2 остаётся в финальном блоке (period_kept>=1, period_kept_despite_empty>=1, блок не пуст), и на реальном архиве нет пустого блока при уже стоявшей в пуле такой строке.",
  "what_reproduced": {
    "empty_verdict_reached_product": "да: `chat rerank(typed) valid EMPTY` в каждом блоке, seam_calls=1 на блок, rerank provider calls 0",
    "protected_period_rows_kept_with_empty_verdict": "да, на реальных строках архива: Q_C2 auto — 2 строки (21922, 26182; 2026; stems_shared=2), period_kept=2, block_rows=3, period_kept_despite_empty=3; Q_A1 auto — 2 строки (30524, 9552; 2026; stems_shared=2), period_kept=2, despite_empty=2",
    "empty_blocks_with_protected_period_row_in_pool": 0
  },
  "what_did_not_reproduce": {
    "fact_2242": "строка 2242 (2023) больше не попадает в FTS-пул вопроса «Что сейчас с работой?» на этой копии: пул добора 16 строк, годы {2026:12, 2023:2, 2025:1, 2024:1}, 2242 отсутствует; принята одна строка 30528 (2026, stems_shared=2), но она дубль базового среза → kept=0",
    "old_year_protected_row": "ни в одном блоке защищённая строка 2023–2024 не заняла слот: оба слота `limit//5=2` заняли строки 2026; строка 3775 (2024, stems_shared=2) порог проходит, но в блок не попадает (правило слотов)",
    "controlled_case_original": "кейс 13.11.2026 измерялся на 2.58.198 с базовым срезом {2026:5,2025:3,2024:2}; на выложенной сборке базовый срез того же вопроса — 10×2026, поэтому exclude_years=[2026] и состав пула другой. Точное воспроизведение невозможно без старого кода"
  },
  "measured": {
    "blocks": 6,
    "blocks_with_empty_verdict": 6,
    "blocks_with_nonempty_result": 5,
    "period_rows_kept_total": 4,
    "provider_calls_rerank": 0,
    "second_run": {"blocks": 3, "policy": "auto + plan_act=research", "blocks_with_protected_period_rows_in_block": 2, "period_rows_kept": 4, "provider_calls": 0}
  },
  "parked": {
    "precondition": "блок, где лексическая строка 2023–2024 проходит порог двух основ и занимает слот (год отсутствует в базовом срезе и слоты свободны), либо решение Reviewer, что контракт выполняется любой защищённой периодной строкой (механизм уже подтверждён на 2026-строках)",
    "needs_code": false
  },
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/controlled-2.58.255.json",
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/controlled-2.58.255-plan.json",
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/controlled-probe.py"
  ],
  "commands": [
    "python controlled-probe.py   # MODE=empty, RERANK_SEAM=method, SRC_DB=snapshot-2.58.225, CODE_ROOT=worktree@aa4e9098a",
    "PLAN_ACT=research SELECTION=1 REUSE=1 EMBED_STUB=unavailable PLAN=Q_CTRL:auto,Q_C2:auto,Q_A1:auto python controlled-probe.py"
  ]
}
```

Что именно подавалось в контролируемом прогоне: реальный архив вопроса, `hot`-оверрайды
(`limits.graph_rag_facts_limit=10`, `context_max_chars=2000`, rerank=on, nostalgia=off), двойник
`memory.rerank_rag_facts → []` (шов) и `LLMClient.generate → '{"selected": []}'` (валидный пустой
ответ через штатный типизированный парсер). Во втором прогоне дополнительно `plan_act="research"`
(существующий структурный сигнал L1, который в проде и разрешает добор под `auto`) и
`selection_mode=True` — как в `_apply_plan_memory_scope_locked`. Синтетических строк не добавлялось.

`controlled-probe.py` несёт переключатели окружения: прогон 1 (`controlled-2.58.255.json`) шёл с
умолчаниями (`PLAN_ACT=""`, `EMBED_STUB=""`, `REUSE=0`), прогон 2
(`controlled-2.58.255-plan.json`) — с `PLAN_ACT=research SELECTION=1 REUSE=1 EMBED_STUB=unavailable`;
оба набора зафиксированы в `meta` соответствующего JSON. Логика блоков не менялась.

---

## 3. `VMQ-NEXT-04` — порог двух основ под `auto` (C2) и положительная лексическая строка

```json
{
  "row": "VMQ-NEXT-04",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "controlled",
  "discriminator": "В блоке C2 под auto есть хотя бы одна строка лексического добора, и НИ ОДНА строка с stems_shared<2 в блок не входит, а текущий год не в меньшинстве. Провал: принятая лексическая строка с stems_shared<2 либо текущий год в меньшинстве при непустом блоке.",
  "blocker_status": "снят: утверждение 'в архиве нет положительной лексической строки' на выложенной сборке неверно",
  "archive_positive_lexical": {
    "probe": "committed rc4_probe.py (5015c5555), заменены только константы WT/SNAP/OUT",
    "shizah_total": {"old": 2, "new": 103},
    "shared_ge_2_pool32": {"old": 1, "new": 4},
    "shared_ge_2_pool64": {"old": 1, "new": 5},
    "accepted_rows": 4,
    "accepted_years": {"2024": 1, "2026": 3},
    "accepted_ids": [9552, 30524, 3775, 21891],
    "old_year_row_3775_accepted": true,
    "strict_passed": 4,
    "soft_fallback": 0,
    "d4_tokens": {"2025_removed": true, "godu_removed": true},
    "explicit_year": {"candidates": 32, "years": {"2025": 32}, "has_2024": false, "has_2026": false},
    "pass_flags": "7/7 true",
    "delta_vs_committed_note": "committed binding 23.11 давал 1→4 / 1→5; remeasure 25.11 — 1→5 / 1→8. Замер 27.11 на копии 21.11 даёт 1→4 / 1→5: та же дискриминирующая динамика (рост и приём старой строки), числа зависят от копии данных"
  },
  "c2_under_auto_positive_case": {
    "question": "«Какие сейчас планы на выходные?»",
    "policy": "auto + plan_act=research",
    "period_pool_rows": 16,
    "pool_shared_histogram": {"1": 13, "2": 3},
    "accepted_period_rows": 2,
    "accepted_ids": [21922, 26182],
    "accepted_shared": [2, 2],
    "accepted_below_threshold": 0,
    "rejected_subject": 13,
    "block_rows": 3,
    "block_years": {"2026": 3},
    "current_year_share": "3/3 (не в меньшинстве)",
    "period_kept": 2,
    "period_kept_despite_empty": 3
  },
  "other_clauses": {
    "c1_auto_zero_period_rows": "C1-класс («Что сейчас с работой?») под auto: пул 16, принята 1 строка (30528, 2026, shared=2), но она дубль базового среза → в блок не добавлена, period_kept=0; ранее (2.58.198) C1 auto давал 0 периодных строк",
    "historical_delivery_not_lost": "в проде за окно 14 блоков доставили периодные строки (21 строка), 0 'unified rag retrieval failed'; прямой повтор 17 вопросов с реальным реранком в этом проходе не выполнялся (0 провайдерских вызовов)"
  },
  "caveats": [
    "векторная нога в контролируемом прогоне недоступна: провайдер embeddings с машины замера отвечает geo-блоком; C2-клауза сформулирована про лексический добор, поэтому на вывод не влияет, но knn-половину `auto` этот прогон не воспроизводит (в проде она покрыта: 22 durable-строки с subject_proxy.knn)",
    "замер на копии 21.11 (schema 48 → 49 миграцией выложенного кода), а не на живой БД"
  ],
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/rc4-2.58.255.json",
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/controlled-2.58.255-plan.json",
    "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/rc4-probe-2.58.255.py"
  ],
  "commands": [
    "python rc4-probe-2.58.255.py   # committed rc4_probe.py, WT/SNAP/OUT заменены",
    "PLAN_ACT=research SELECTION=1 REUSE=1 EMBED_STUB=unavailable PLAN=Q_C2:auto python controlled-probe.py"
  ]
}
```

---

## 4. Что измерено, а что взято из прежних артефактов

| Утверждение | Статус |
|---|---|
| 46 прямых ходов, 32 durable `period_fill`, 27 ok / 5 error, 22 с `knn`-прокси, 323 отклонённых по порогу | **измерено сейчас** на проде (read-only SQL) |
| `period_kept` 1..2 на 14 блоках, `period vector leg not accepted` = 0 | **измерено сейчас** (journalctl) |
| `k=32` | **источник** на выложенном SHA (+ отсутствие поля в телеметрии) |
| operative-паритет | **не наблюдалось** (0 operative-ходов) — не взято из старых записей |
| fact:2242 в блоке под пустым вердиктом | **не воспроизвелось**; механизм подтверждён на других реальных строках |
| `«шизах»` 103, shared≥2 4/5, приём 3775 (2024), D4-токены | **измерено сейчас** committed-пробой на выложенном коде |
| C2 auto: 0 принятых строк ниже порога, год 3/3 | **измерено сейчас** |
| «исторические вопросы не теряют доставку» (17 вопросов, реальный реранк) | **не перемерялось** в этом проходе; опирается на прежние замеры 2.58.198 и на прод-доставку 14/35 блоков |

## 5. Провайдерские вызовы

| Прогон | rerank | embed | успешных ответов |
|---|---|---|---|
| prod-row1 + prod-journal | 0 | 0 | 0 |
| controlled-2.58.255 (6 блоков) | 0 | 14 попыток | 0 (все 14 — ошибки провайдера) |
| controlled-2.58.255-plan (3 блока) | 0 | 0 (`EMBED_STUB=unavailable`) | 0 |
| rc4-2.58.255 | 0 | 0 | 0 |

## 6. Гигиена

- Прод: 2 одиночных read-only SSH-коннекта (SQL `mode=ro`+`query_only`, `journalctl`), 0 auth-фейлов,
  ретраев нет, временных файлов на хосте не создавалось, записей в БД нет.
- Локально: производная копия `deriv-258255.db` (4 721 844 224 B) и `pre_migration_*` (4 453 847 040 B)
  удалены после замера, каталог прогона закрыт; исходная `snapshot-2.58.225.db` не изменялась
  (миграция шла на производной).
- В артефактах нет текстов сообщений и фактов; есть только id, годы, счётчики и имена полей.

---

## NEXT-03 acceptance ruling (2026-11-27)

Роль: Architect, bounded interpretation. Read-only: продуктовый код, карта, прод и настройки не
менялись; этот раздел — единственная запись, которую добавляет правило.

**Что именно требует приёмка** (`requirements-map.json`, `VMQ-NEXT-03.acceptance`):

> «Пустой вердикт реранка не гасит уже найденные защищённые периодные строки: при двойнике
> memory.rerank_rag_facts, возвращающем валидный {"selected":[]}, строка 2023–2024, прошедшая порог
> двух разных основ, остаётся в финальном блоке, а на реальном архиве число пустых блоков при уже
> находившейся в пуле такой строке равно нулю. Пустой вердикт по непериодному срезу по-прежнему
> означает «в этом срезе нет релевантного» и не защищает строки, порог не прошедшие.»

**Что говорит контракт-источник** (`evidence/vmq-mem/next-stage-design.md`): §3 формулирует норму
без года — «Лексическая строка, прошедшая порог §2, не отправляется в реранк, переживает пустой
вердикт по остальному срезу, потолок `limit//5`» (стр. 40). §5 (стр. 57) повторяет её как
наблюдаемый случай: «строка 2023–2024 с ≥2 основами остаётся… Пусто, если такой строки не было, —
допустимо». Последняя оговорка важна: отсутствие старой строки в данных контракт заранее допускал,
поэтому год не может быть обязательным измерением.

**Что определяет код на выложенном SHA** `aa4e9098a` (`services/direct_chat_service.py`, blob
`2af124d1cbd30175792ce2477a1ccd081d19144f`):

- `protected_keys = ((period_keys | current_keys) - _rag_period_judged_keys(rows))` (18354–18355);
- `_rag_period_keys` — по маркеру `period_fill` (3847–3858), `_rag_current_keys` — по `current_fill`
  (3861–3872);
- `_rag_period_judged_keys` — только `period_fill` с `subject_proxy == "knn"` (3934–3948), то есть
  лексическая строка, прошедшая порог §2, в реранк не отправлялась;
- при пустом вердикте `kept = protected`, `period_kept_despite_empty = len(protected)` (18369–18378).

Ни в одном из этих предикатов нет года: код не может обработать строку 2023 иначе, чем строку 2026.
Год в приёмке — описание наблюдавшегося экземпляра («другой период» в §3/§4), а не второе измерение
контракта.

**Измерено на 2.58.255** (`controlled-2.58.255-plan.json`, sha256 `e920ffbb…`, блок Q_A1 auto при
`plan_act=research`): пул 16 строк, из них `stems_shared≥2` у 9552 (2026), 30524 (2026), 3775 (2024),
21891 (2026); 12 строк с одной основой отклонены (`period_rejected_subject=12`) и в блок не вошли;
слоты `limit//5=2` заняли 9552 и 30524 (`subject_proxy=stems=2`); валидный типизированный пустой
вердикт дошёл до продукта (`seam_calls=1`, провайдерских вызовов реранка 0); базовый срез снят
вердиктом, итоговый блок — ровно две защищённые строки (`period_kept=2`,
`period_kept_despite_empty=2`, `block_ids=9552,30524`). Тот же механизм, что и в кейсе 13.11.2026, на
тех же правилах, но на строках 2026 года. Блок Q_C2 auto даёт то же с третьей protected-строкой из
`current_fill` (`period_kept_despite_empty=3`, `period_kept=2`). Строка 3775 (2024) порог проходит, но
слот не получает — это правило слотов §4, а не провал защиты.

**Чего этот замер НЕ доказывает и что нельзя утверждать.** Кейс `fact:2242`/класс 2023–2024 не
воспроизведён: 2242 отсутствует в FTS-пуле вопроса, базовый срез теперь 10×2026 (§2 выше). Прод в
этом же проходе ветку не упражнял: `period_kept_despite_empty=0` во всех 35 строках
`direct: rag block` (`prod-journal.json`, sha256 `4e1c97be…`), при 14 строках с `period_kept>0` —
прод подтверждает доставку периодных строк, но не срабатывание пустого вердикта. Ветка исполняется
только при эффективном `flags.chat_rag_rerank_enabled=true` (per-chat override → global hot →
заводское значение; в контролируемом прогоне заводское `true` плюс hot `rerank=on`). Набор прогона —
3 контрольных вопроса (Q_CTRL, Q_C2, Q_A1), а не полные 17: замер 12.11 уже установил, что исходные
17 такого случая не дают и нужен отдельный стенд (§2, «missing_condition»).

**Правило.** Строка закрывается по механизму; текст «2023–2024» в приёмке считается описанием
экземпляра. Буквальное чтение сделало бы строку непроверяемой по данным: 2242 не в пуле (данные),
3775 проходит порог, но проигрывает два слота строкам 2026 (порядок/правило слотов §4) — это
состояние данных, а не дефект кода, и оно не может быть поставлено в очередь обязательным ожиданием.

```json
{
  "row": "VMQ-NEXT-03",
  "reading": "mechanism",
  "bindable_now": true,
  "required_evidence": [
    "привязать: controlled-2.58.255-plan.json (e920ffbbff1c926a5a997b41e41287c7e78db98f62a96bc92547ddde07d63c0b) — блок Q_A1 auto: pool 16, stems_shared>=2 у 9552/30524/3775/21891, period_rejected_subject=12, period_kept=2, period_kept_despite_empty=2, subject_proxy=stems=2, seam_calls=1, rerank provider calls 0, block_ids=9552,30524",
    "привязать: controlled-2.58.255.json (f5e15fd11c5cf99b07dd709afaf504e8dd802fafb5af0c21b249c9a10a816a19) — 6 блоков, единственный пустой блок (Q_A1 auto) имеет period_pool_n=0 и period_protected_n=0, то есть защищённой строки в слое до вердикта не было (вакуумность, разрешённая design §5)",
    "независимое подтверждение Reviewer в scope «механизм на выложенной линии aa4e9098a»; без его записи карта остаётся REVIEW",
    "в note строки: исторический случай 2242/2023–2024 НЕ воспроизведён и не заявляется; прод ветку пустого вердикта не упражнял (period_kept_despite_empty=0/35)"
  ],
  "precondition": "буквальное чтение требует блока, где строка 2023–2024 проходит порог двух основ и занимает слот: 2242 отсутствует в FTS-пуле вопроса (данные), 3775 (2024) порог проходит, но проигрывает два слота строкам 2026 (правило слотов limit//5=2, design §4); это состояние данных, а не дефект кода",
  "status_verdict": "VERIFIED",
  "reasoning": "Приёмка не называет fact:2242 — это экземпляр из evidence, а не термин контракта. Год 2023–2024 в тексте и в design §5 — описание наблюдавшегося случая: норма §3 и выложенный код (protected_keys / _rag_period_judged_keys) не содержат годового предиката, поэтому код не может обработать старую строку иначе, чем строку 2026, и годовое требование непроверяемо как свойство кода. Все три дискриминирующие части контракта измерены на выложенной линии: защищённая строка period_fill с subject_proxy=stems (порог >=2 основ, в реранк не отправлялась) пережила валидный пустой вердикт (period_kept=2, block не пуст); строки ниже порога отклонены и в блок не вошли (period_rejected_subject=12); пустых блоков с защищённой строкой в слое до вердикта — 0 на всех 9 произведённых блоках, и по коду пустой блок при непустом protected невозможен. Прод-подтверждение ограничено доставкой периодных строк (14/35) и не заявляется как упражнение ветки. REVIEW честен (он занижает, а не завышает состояние), но под механизмом больше не отражает достигнутое."
}
```

Итог: приёмка закрывается по механизму, привязка возможна сейчас; исторический случай не
воспроизведён и в записи строки не заявляется; перевод в VERIFIED — через Reviewer в scope
«механизм на aa4e9098a», до его записи REVIEW остаётся.
