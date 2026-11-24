# MAC-S7-407 — независимое ревью r2 read-only production-proof 2.58.239

Роль: **Reviewer** (не автор пробы). Дата: 2026-11-24. Режим: read-only. Единственная запись — этот артефакт; карта, proof и продуктовые файлы не менялись. SSH/прод/deploy/LLM не использовались. VERIFIED не заявляется: привязка — Orchestrator/PM после ревью.

```json
{
  "review": "M5C r2 — MAC-S7-407 read-only production proof 2.58.239",
  "verdict": "NEEDS_FIXES",
  "candidate": {
    "proof_md": {"path": "plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-24-407.md", "sha256": "d526a8dfb7ad06f7a7a0e086a1b6d462d305bc54fcf6f79622b019f3a59da215"},
    "proof_json": {"path": "plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-24-407.json", "sha256": "2ac9b6fbd8d127ec71e792cde3ac3240a1a057dbc1aae671b75d5d70e82397e3"},
    "deployed_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
    "release": "2.58.239",
    "probe_window_utc": "2026-11-24T08:33:25Z..2026-11-24T08:33:26Z",
    "hashes_recomputed": true
  },
  "row": {
    "MAC-S7-407": {
      "acceptance": "Причины proposed=0 разобраны по независимым verified основаниям и semantic_reject_reasons; ноль за сутки отделён от all-time.",
      "mapping": "§1 (окна/счётчики) + §2 (all-time причины) + §3 (per-rule grounds); §4 — source-вопрос о кандидатах, не входит в acceptance-предложение",
      "acceptance_covered": true,
      "bindable_as_is": false,
      "bindable_after": "исправление B01 и повторное ревью дельты; новых прод-данных для 407 не требуется"
    }
  },
  "read_only": {
    "credible_from_recorded_commands": true,
    "mode_ro": true,
    "query_only_on": true,
    "statements": "10 SELECT/PRAGMA, 0 write",
    "write_evidence_found": false,
    "personal_content_leak_in_artifact": false,
    "attestation_consistent_with_sql": false,
    "attestation_ref": "M5C-R2-407-B01"
  },
  "blocking": ["M5C-R2-407-B01"],
  "accepted_rfl": ["M5C-R2-407-R01", "M5C-R2-407-R02"],
  "backlog": ["M5C-R2-407-N01", "M5C-R2-407-N02", "M5C-R2-407-N03", "M5C-R2-407-N04", "M5C-R2-407-N05"],
  "verified_claimed_by_proof": false,
  "m5c_closure": "407: исправленный proof + APPROVED r2 + привязка к 6123a1469; M5C целиком: 5 остальных REVIEW-строк закрыты фактами или формальным accepted-RFL, MAC-M5-01 закрыт последним; M6 отдельно и только после M5C"
}
```

## 1. Что проверено независимо

- SHA-256 обоих артефактов пересчитан локально и совпал с заявленным (`d526a8df…`, `2ac9b6fb…`).
- `6123a1469` существует в репозитории, это релизный коммит `chore(release): 2.58.239`, `APP_VERSION = "2.58.239"` в `config/settings.py` этого коммита; `b81ec52aa` (2.58.238) существует.
- `services/mca_experience_jobs.py` побайтно идентичен в `b81ec52aa` и `6123a1469` (blob `23375deff5b…`), т.е. счётчики experience-конвейера на 2.58.239 те же, что на базе прошлой пробы. Файлы из списка PM (`mca_experience.py`, `mca_gates.py`, `chat_params.py`, `memory_maintenance.py`, `web/api/memory_agi.py`, `web/static/app.css`) не менялись. Отдельно: `services/mca_retrieval_context.py` в этом диапазоне изменён (UR-C identity prior), в заявленный «experience-контур» не входит и на счётчики review-job не влияет; формулировку «diff пуст» следует понимать в границах этого списка.
- Ссылки на deployed-код точны: `counter["proposed"]` и `counter["lesson_candidates"]` инкрементируются одним и тем же `batch.get("proposed")` (`mca_experience_jobs.py:2144-2146`); `semantic_candidates` — на `:3017`; `semantic_extracted` — `:2994-2995`; `_resume_incomplete` — `:4338+`; `learning_enabled_for_chat` — `:898`.
- `task_jobs`-prune: метод `TaskStore.prune` существует (`task_supervisor.py:946-961`), но его вызывает только тест `test_task_jobs_finish_and_prune` (`tests/test_mca01_tx_task_supervisor_round1027.py:607,623`). Заявление пробы «prune-caller в deployed-коде отсутствует (только тест)» подтверждено.
- Порог explicit подтверждён: `LESSON_MIN_EXPLICIT_CONFIRMATIONS = 1` (`mca_experience.py:219`), `lesson_min_confirmations` для `explicit` возвращает этот порог (`:550+`). Заявление «contract-default порог = 1» верно, но это только confirmation-порог (см. R02/N05).
- В `mca_lessons` нет колонки rejection-reason (`database.py:1210-1250`); `_note_rejection` пишет только счётчики. «Причина per-lesson не персистится» в узком смысле верно (см. R02 о более широком выводе).

## 2. Строка vs proof

| Условие acceptance | Где в proof | Оценка |
|---|---|---|
| «Причины proposed=0 разобраны по независимым verified основаниям» | §1 (семантика `proposed` = только `_propose_batch`; `proposed=0` ≠ нет кандидатов), §3 (0 правил с уроками без grounds; 16 канонических без уроков; 150 с уроками; распределение `independent_sources`; токены) | Покрыто; оговорка N03 о детализации 80/150 |
| «…и semantic_reject_reasons» | §2: all-time карта причин; `semantic_rejected=1 897` = сумма пяти причин; `lesson_rejections=1 082` = `no_evidence 1 080` + `forbidden_effect 2`; `semantic_write_failures=0` | Покрыто, суммы сходятся |
| «ноль за сутки отделён от all-time» | §1: all-time 294/940 vs 24 ч 0/3; остаток 937/294/2 294/2 292; cutoff и последний job указаны | Покрыто, арифметика сходится |
| Source-вопрос «нет ли кандидатов, готовых к проверке, но не получающих очередь» | §4: один candidate, `confirmation_count=1`, `independent_sources=1`, 13.7 дня | Ответ «да, один» дан; точная причина — R02; в acceptance-предложение не входит |
| Source-вопрос «сколько эпизодов … для каждого существующего канонического правила» | §3: агрегат по 150 + детализация 80 | Покрыто на уровне агрегата; N03 |

Строка выбрана правильно: это MAC-S7-407 (`items[141]`, `source_id L00407`, строка 407), а не соседняя `MAC-S7-408`/`MAC-S7-455`. Цитата acceptance в proof совпадает с картой дословно.

## 3. Арифметика (проверено по JSON)

| Проверка | Ожидание | Факт | Итог |
|---|---|---|---|
| Остаток all-time минус 24 ч | 940−3=937; 2 322−28=2 294; 2 320−28=2 292; 294−0=294 | совпало | OK |
| `lesson_rejections` | 1 080+2=1 082 | 1 082 | OK |
| `semantic_rejected` all-time | 1 035+460+227+154+21=1 897 | 1 897 | OK |
| `semantic_rejected` 24 ч | 26+12+2+9=49; `lesson_rejections` 3 | 49; 3 | OK |
| Статусы уроков | 207+1 953+1=2 161 | 2 161 | OK |
| Origin / type / independent state | 6+867+1 287+1=2 161; 1 206+136+818+1=2 161; 0+756+1 041+359+5=2 161 | 2 161 | OK |
| Active independent | 163+23+21=207 | 207 | OK |
| Oldest-50 | 42 без semantic + 8 с semantic = 50 | 50 | OK |
| 294/940 | 31,3 % | «31 %» | OK |
| `proposed` vs `lesson_candidates` | при одном инкременте должны быть равны | 2 322 vs 2 316 (−6) | объяснимо: ранние payload без ключа `lesson_candidates`; текст «233 включая ранние payload без ключа» неточен (294−233=61 job без числового ключа) → N01 |
| `semantic_parse_invalid` vs `semantic_parse_reasons` | при общей ветке должны быть равны | 76 vs 72 | объяснимо: архивная полоса `:4306` инкрементит invalid без reason; в артефакте не сказано → N02 |
| `semantic_extracted` vs accepted+rejected | accepted+rejected ≤ extracted | 2 658+1 897=4 555 > 4 343 (+212) | объяснимо: архивная полоса `:4310-4316` пишет candidates/rejected без extracted; в артефакте не сказано → N02 |
| 150 правил + 16 без уроков vs 164 шаблона | 150+16=166 ≠ 164 | 164 | объяснимо: ≥2 lesson-`rule_key` неканонические (минимум null-бакет n=4); текст не поясняет → N01 |
| ge1==n в детализации | если 0 уроков без источников, то ge1=n | 79/80; null-бакет: n=4, ge1=1 | 3 из 4 legacy-строк без grounds; агрегат «0 правил с уроками без grounds» по 150 из артефакта не воспроизводим (детализация 80) → N03 |
| Сумма n/tokens top-80 | ≤ 2 161 / ≤ 3 880 | 2 043 / 4 103 (сумма по правилам > union) | согласуется: 4 103 по правилам, 3 880 union |

Числа окон между собой не смешаны, «0 за сутки» и «294 all-time» не подменяют друг друга, остаток all-time пересчитывается точно. Обе «лишние» дельты (212 и 4) объясняются одной и той же архивной полосой кода, а не ошибкой суммирования; это надо явно написать в артефакте (N02).

## 4. Read-only аудит

**Credible:** записанный `sql_core` содержит только SELECT/PRAGMA; `PRAGMA query_only=ON` — соединенческий pragma; ни DML, ни DDL, ни `ATTACH`; `mode=ro`; 1 SSH-сессия; окно 08:33:25–08:33:26Z; `settings_writes=0`, `acl_writes=0`, `product_writes=0`, `llm_calls=0`, `telegram=false`, `deploy=false`, `prod_temp_files=0`; оговорка про stat-cache `.git` честная. Ничего не указывает на запись, рестарт или LLM-вызов.

**Независимо не проверяемо отсюда (recorded-only):** фактическое исполнение SQL, `MainPID 3777360`, `NRestarts 0`, `/healthz` 200 в 08:36:07Z, размер БД, `user_version=48`, счётчики 940/294/2 161. Я подтвердил только существование SHA/версии, идентичность experience-контура и точность ссылок на код.

**B01 (blocking):** `method.sql_core[1]` = `SELECT l.* FROM mca_lessons …`; `l.*` включает `recommendation`, `scope_user_id`, `scope_chat_id`. При этом `method.personal_content` говорит «no recommendation/text columns read», а md:17 — «`recommendation` не читался». Это противоречие в privacy-аттестации. В самих артефактах текста рекомендаций нет (скан по длинным числам/идентификаторам/тексту — только counts, job_id, `rk_sha256[:10]`, PID, размер БД; утечки в evidence нет). Но утверждение о методе ложно в том виде, в каком записано.

## 5. Остатки (a) и (b)

**(a) exact id zero-proposed job прошлого окна — accepted-RFL для строки 407.** Acceptance не требует id конкретного job'а прошлого окна: причины proposed=0 разобраны на all-time/per-rule/semantic, а «ноль за сутки» отделён (0/3 vs 294/940). Остаток не оставляет 407 недоказанной. Но это не «недоступность данных»: `sql_core[0]` читает все 940 payload без LIMIT, и счёт 294 требует перебора всех; ограничение — только печать 50 самых старых. Тот же остаток был в proof-2026-11-23 (`§4`, `§12.4`), т.е. повтор. Для полноты среза (next-slice §5 evidence 1) рекомендуется одно bounded read-only окно с уже записанным запросом; в карте остаток должен быть виден как RFL, а не исчезнуть.

**(b) точная причина отказа единственного candidate — accepted-RFL для строки 407.** Причина per-lesson действительно не хранится (`mca_lessons` без rejection-reason; `_note_rejection` — только счётчики), и для acceptance 407 она не нужна. Но формулировка «read-only SQL её не доказывает» шире факта: `_resume_incomplete` для `social_preference`/`user_in_chat` решает через `_preference_evidence` (`:4370+`), а до этого может молча пропустить строку через `learning_enabled_for_chat` (`:4352-4355`), не инкрементя `resume_rejected`. Оба входа читаются read-only (feedback/provenance + effective per-chat learning), поэтому точную причину можно доказать без записи. Дополнительно: §4 назван «готовы к проверке, но не в очереди», хотя все candidate/validated попадают в ротацию EXP-FIX-07; «не в очереди» не доказано, а `confirmation_count`-порог — не операционный гейт этой строки. На acceptance 407 это не влияет, но текст §4 надо исправить (R02/N05).

## 6. Findings

### M5C-R2-407-B01 — blocking, IN_SCOPE
- **Где:** `proof-2026-11-24-407.json:56,65`; `proof-2026-11-24-407.md:17`.
- **Воспроизведение:** сравнить `method.sql_core[1]` (`SELECT l.*`) с `method.personal_content` и md:17.
- **Ожидаемо:** заявленный набор колонок совпадает с исполненным SQL; если personal-колонки читались — это сказано прямо, с указанием, что не печаталось/не выгружалось.
- **Фактически:** заявлено «recommendation не читался», запрос читает `recommendation` через `l.*`. Аттестация неверна; в артефакте утечки нет.
- **Исправление:** либо честно переписать аттестацию («selected in-memory, not printed/exported», с судьбой raw output), либо переисполнить per-rule запрос с явным списком колонок (read-only) и записать точную команду; обновить оба файла и хеши; затем повторное ревью только дельты. Продуктовых записей/рестарта/LLM не требуется.

### M5C-R2-407-R01 — accepted-RFL для строки 407, IN_SCOPE
- exact id zero-proposed job прошлого окна не выведен; причина — печать 50 самых старых, а не отсутствие данных. Для acceptance 407 не требуется; для среза — неполный evidence-item 1. Рекомендация: одно read-only окно с запросом из §6 proof; в карте зафиксировать RFL.

### M5C-R2-407-R02 — accepted-RFL для строки 407, IN_SCOPE
- Причина отказа candidate не персистится per-lesson (верно), но выводима read-only через `_preference_evidence`/`learning_enabled_for_chat`; «не в очереди» не доказано. Для acceptance 407 не требуется; исправить формулировку и, если нужен точный ответ, сделать bounded read-only разбор.

### M5C-R2-407-N01 — backlog, low
- 150+16=166 при 164 шаблонах; 294−233=61; «233 включая ранние payload без ключа» неточно; сумма `proposed`−`lesson_candidates`=6 не объяснена. Пояснить в тексте (неканонические rule_key; отсутствующий ключ), иначе PROVEN-пункт выглядит арифметически противоречивым.

### M5C-R2-407-N02 — backlog, low
- 76 parse-invalid vs 72 parse-reasons и 4 555 accepted+rejected vs 4 343 extracted объясняются архивной полосой (`:4306`, `:4310-4316`), но в артефакте не сказано; читатель видит «неровные» суммы. Добавить одну фразу о том, что архивная полоса не инкрементит extracted/reason.

### M5C-R2-407-N03 — backlog, low
- Детализация per-rule 80/150 (2 043/2 161 урок), 5 NULL-`independent_sources`, null-бакет 3/4 без grounds; агрегат «0 правил с уроками без grounds» из артефакта не воспроизводим. Дать aggregate-счётчик `rules_with_ge1=150, rules_with_ge1_zero=0` или полную таблицу.

### M5C-R2-407-N04 — backlog, low
- 24 ч = 3 job против 57 в прошлом окне; «0 из 3» — факт окна, но слабая дневная выборка; падение числа job не объяснено. Достаточно явно назвать это ограничением выборки (не менять вывод о разделении окон).

### M5C-R2-407-N05 — backlog, low
- §4: заголовок «не в очереди» противоречит EXP-FIX-07-ротации и не проверенному `learning_enabled_for_chat`; «порог достигнут» относится только к confirmation-порогу, операционный гейт — `_preference_evidence`. Переформулировать без вывода о потере очереди.

## 7. Условие закрытия

- **MAC-S7-407:** B01 исправлен, оба артефакта пересчитаны по SHA, дельта повторно отревьювана (APPROVED r2). После этого строка может быть привязана Orchestrator/PM к исправленному proof и deployed `6123a1469` / 2.58.239; остатки R01/R02 записываются в evidence/observation строки как RFL. Новых прод-данных для 407 не нужно.
- **M5C целиком:** 21/21 строк либо VERIFIED с evidence, либо формально accepted-RFL уполномоченным решением; сейчас, кроме 407, открыты 5 REVIEW (`MAC-S7-408`, `MAC-S7-451`, `MAC-S7-454`, `MAC-S15-1-07`, `MAC-AC-17`) и `MAC-M5-01` PENDING. Write-dependent строки требуют тестового чата без реальных участников (owner-only ресурс, next-slice §4) или formal accepted-RFL; `MAC-M5-01` закрывается последним. M6 открывается только после M5C и остаётся отдельным гейтом.
- Этот срез сам по себе M5C не закрывает; он закрывает только write-независимую часть 407.

## 8. Ограничения ревью

SSH/прод не использовались; SQL не переисполнялся; счётчики 940/294/2 161 и health/PID/NRestarts — recorded-only. Проверены хеши, git-объекты/версия, experience-контур, ссылки на код, схема, пороги, prune-caller и арифметика артефакта. Карта, proof и продуктовые файлы не менялись; VERIFIED не заявляется.