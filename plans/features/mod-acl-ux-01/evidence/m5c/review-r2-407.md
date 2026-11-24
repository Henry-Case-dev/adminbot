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

## r3 delta re-review — 2026-11-24

Роль: **Reviewer**, read-only. Проверен только дельта-кандидат: `proof-2026-11-24-407.md` `c161f349…`, `proof-2026-11-24-407.json` `6e88b46a…`; предыдущий r2 `34ef4425…`; deployed `6123a1469` / 2.58.239; corrective pass `2026-11-24T09:01:19Z`. Карта, proof, r2-секция и продуктовые файлы не менялись. VERIFIED не заявляется.

```json
{
 "review": "M5C r3 delta — MAC-S7-407 corrective proof",
 "verdict": "NEEDS_FIXES",
 "candidate": {
  "proof_md": {"path": "plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-24-407.md", "sha256": "c161f3490256c5a4c2d7a6db65172cfd8382c80a6c25ae41ccd70fcc2793edb6"},
  "proof_json": {"path": "plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-24-407.json", "sha256": "6e88b46a3a82e13baaf2ee610b33887ce6f82752a7b60b39dc56eabee4fc1ab7"},
  "previous_review_sha256": "34ef442532036ea5f3a8d324a47096154420e2a4c08e74e467167195e3ccdca5",
  "deployed_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
  "release": "2.58.239",
  "first_pass_utc": "2026-11-24T08:33:25Z..08:33:26Z",
  "corrective_pass_utc": "2026-11-24T09:01:19Z"
 },
 "prior_findings": {
  "M5C-R2-407-B01": "FIXED",
  "M5C-R2-407-R01": "RESOLVED",
  "M5C-R2-407-R02": "SUBSTANTIALLY_RESOLVED; md wording defect M5C-R3-407-B01"
 },
 "checks": {
  "b01_literal": true,
  "aggregate_149_1": true,
  "r01_consistent": true,
  "r02_mechanism_derivable": true,
  "headline_numbers_identical": true,
  "silent_drift": false,
  "new_defect": "M5C-R3-407-B01 (md: validate-branch does not increment lesson_rejections — false)"
 },
 "blocking": ["M5C-R3-407-B01"],
 "accepted_rfl": ["M5C-R3-407-R03"],
 "backlog": ["M5C-R3-407-N01", "M5C-R3-407-N02", "M5C-R3-407-N03"],
 "row": {
  "MAC-S7-407": {
   "acceptance_covered": true,
   "bind_now": false,
   "bind_after": "исправить md §4 (R02) на 24h proposed=validated=28; новый md sha; дельта-ревью; без нового SSH/прода",
   "deployed": "6123a1469bbfe1019d0a1ecdb65c383988444655 / 2.58.239"
  }
 },
 "m5c_closure": "407: binding после текстовой правки; M5C целиком: 5 REVIEW (408/451/454/S15-1-07/AC-17) закрыть фактами или formal accepted-RFL + MAC-M5-01; M6 отдельно и только после M5C",
 "verified_claimed": false
}
```

### 1. B01 — FIXED (литерально)

- Уроки читаются явным списком 20 колонок (`lesson_selected_columns`); `recommendation` и `exceptions` в нём отсутствуют; `sql_core[1]` совпадает с этим списком. Ни `SELECT l.*`, ни `SELECT *` в записанном SQL нет.
- `recommendation_selected=false`, `exceptions_selected=false`; `privacy.lesson_columns_not_selected` перечисляет обе колонки; `privacy.printed` — counts/ids/codes/booleans/token sha256[:8]. В артефактах нет текста рекомендаций, `signal_json`-объекта и известных chat id (`-1002661910336`, `-1004482340693`, `5885953495`, `2409611`, `2415180` не встречаются).
- `signal_json` читается отдельным запросом `SELECT rowid,chat_id,signal_json ... LIMIT 500` только в память и не печатается; это прямо заявлено в `privacy.selected_in_memory_not_printed` и md §5. `raw_output_sha256` новый (`128fffe3…`), что согласуется с повторным проходом.
- Остаточная широта (не блокер): тот же feedback-запрос выбирает raw `chat_id`, а jobs-запрос — `payload`; оба не печатаются (chat id — только hash `bb8fd239`, payload — только агрегаты), но в `selected_in_memory_not_printed` перечислен только `signal_json` → N02.

### 2. §3 aggregate — CORRECT, «0» явно заменён

- `rules_with_lessons_and_ge1=149`, `rules_with_lessons_and_zero_ge1=1`; `zero_ge1_group` — `rule_key=NULL`, `failure_pattern`, n=2, обе suspended, `independent_sources=NULL`, tokens 0. `canonical_rules_with_lessons_without_grounds=0`; `canonical_templates=164`; `templates_without_any_lesson=16`; detail-таблица содержит NULL social-группу n=4 с ge1=1.
- Арифметика: 2 NULL-группы (social n=4, failure n=2) → 148 канонических групп с уроками + 16 без уроков = 164; 149 с ge1 + 1 без = 150. Сходится.
- Прежнее «0 правил с уроками без grounds» не потеряно: md §1/§3 прямо говорит «149/150 вместо неверного «0»», JSON несёт оба поля (`canonical_...without_grounds=0` и `rules_with_lessons_and_zero_ge1=1`). Correction honest.
- **R03 (accepted-RFL, non-blocking):** 1 неканоническая NULL failure_pattern-группа (2 suspended, NULL sources) без grounds. Она не отменяет объяснение `proposed=0` (канонические правила с уроками — 0 без grounds; группа legacy NULL), но должна быть записана в остатки строки, а не исчезнуть.

### 3. R01 — RESOLVED

- `prev_window`: `2026-11-22T05:39:38Z..2026-11-23T05:39:38Z`, 57 jobs, ровно 1 zero-proposed: `f5b29a8518aa492ca3b039f6a445e7e3`, created `22:08:29Z`, finished `22:09:06Z`, `completed`, `proposed=0`, `lesson_candidates=0`, `semantic_extracted=0`, `semantic_candidates=0`, `lesson_rejections=2` (`no_evidence=2`), `batches=1`.
- `all_zero_ids_created` содержит 294 уникальных id с timestamps; целевой id присутствует, его timestamp = `2026-11-22T22:08:29Z`; max timestamp списка совпадает с ним; min — `2026-10-05T06:11:49Z`. Окно и id согласованы с JSON; прежняя обрезка 50 снята. RESOLVED.

### 4. R02 — mechanism derivable, но md содержит ложную посылку

- Счётчики: `candidate_rows=1`, `validated_rows=0`; 24 ч `resume_rejected=3`, `lesson_rejections=3`, `no_evidence=3`; 24 ч `proposed=28`, `validated=28` — proposal-ветка не дала отказов, значит три `lesson_rejections` пришли из resume-ветки. `learning_enabled_for_chat` silent-skip не инкрементит `resume_rejected`, поэтому три resume-отказа доказывают пройденный гейт. Provenance: newest-500 `owner/participant_correction`, пара `(user_id, token)` отсутствует, `verified_contradictions=0` → `_preference_evidence` None → `_note_rejection("no_evidence")`. Это выводимо из записанных данных, не только заявлено.
- **M5C-R3-407-B01 (blocking, text-only):** md §4 утверждает «validate-ветка не инкрементит `lesson_rejections`». Это неверно: `_validate_and_activate` вызывает `_note_rejection(code, payload)` (`mca_experience_jobs.py:5043`), а `_note_rejection` инкрементит `lesson_rejections`/`lesson_reject_reasons` (`:5055-5066`). Вывод всё равно верен, но через `proposed=validated=28` (в этом окне proposal-отказов не было), а не через ложную посылку. Исправить одну фразу в md; JSON `counter_proof_of_attempt` ложной посылки не содержит и правки не требует.
- Остаток: PG effective learning не прочитан (`asyncpg_missing`, `effective=null`), но пройденный гейт доказан счётчиками; per-lesson причина по-прежнему не персистится, но детерминированная ветка `no_evidence` доказана. Это остаток, не блокер acceptance.

### 5. Числа между проходами

- 9 headline-пар `identical_checks` совпадают: 940/294/2322; 24 ч 3/0/28; 2320; 2161; 150; 164; 3880; 1082; 1897; 207. `before_24h` + `window_24h` = all-time по всем ключевым суммам (proposed 2294+28, validated 2292+28, lesson_candidates 2288+28, lesson_rejections 1079+3, resume_rejected 1483+3, semantic_* и др.); `reasons.*_sums` и `jobs.*.sums` не имеют value-расхождений (второй набор содержит дополнительные поля).
- Изменения только заявленные: B01 (SQL/attestation), §3 149/1, R01 полный список id, R02 mechanism. 24h cutoff сдвинулся `08:33:26Z → 09:01:19Z`, но набор job'ов не менялся (940, последний `08:23:14Z`), поэтому 3/0/28 те же — это объяснено в md.
- N01 (non-blocking): JSON `deployed` не содержит `db_bytes` и body health (md их сохраняет); `health_http.checked_utc=08:36:07Z` — первый проход, хотя md говорит «наблюдено дважды». Добавить второй deployment-check timestamp или смягчить формулировку.
- N03 (non-blocking): all-time `semantic_selected=95 561` > `semantic_scanned=65 299` (before: 94 188 > 61 969; 24 ч: 1 373 < 3 330) — семантика не объяснена, в выводах не используется; отметить как data-semantics backlog.

### 6. Row status / условие

**MAC-S7-407 acceptance (§1-§3) покрыт**: B01 fixed, R01 resolved, §3 corrected; R03 (1 NULL failure_pattern group) — accepted-RFL. Но пара артефактов содержит ложную фразу R02 в md, поэтому **bind_now=false**: исправить md §4 (заменить «validate-ветка не инкрементит» на «24 ч proposed=validated=28, поэтому proposal-отказов не было»), пересчитать md sha, провести дельта-ревью изменённой фразы. Новый SSH/прод не нужен. После этого Orchestrator/PM может привязать `MAC-S7-407` к proof-паре (`c161f349…`/`6e88b46a…` или новому md sha) и deployed `6123a1469`/2.58.239; R01/R02/R03 фиксируются в evidence/observation строки.
**M5C целиком** этим не закрывается: после binding 407 остаются 5 REVIEW (`MAC-S7-408`, `MAC-S7-451`, `MAC-S7-454`, `MAC-S15-1-07`, `MAC-AC-17`) и `MAC-M5-01` PENDING; M6 остаётся закрытым до M5C. Точное условие M5C: все 21 строки VERIFIED или formal accepted-RFL, `MAC-M5-01` закрыт последним; M6 — отдельный гейт.

### 7. Ограничения r3

SSH/прод не использовались; SQL не переисполнялся; числа 940/294/2322 и provenance-окно — recorded-only. Проверены хеши, SQL/колонки, `privacy`-блок, агрегаты 149/1, 294 id, окно 57/1, счётчики 3/3/3 и 28/28, код `_validate_and_activate`/`_note_rejection`, отсутствие recommendation/signal_json/chat-id в артефактах. VERIFIED не заявляется.

## r4 confirmation — 2026-11-24

Роль: **Reviewer**, read-only. Проверены только исправленный абзац §4 md, `counter_proof_of_attempt.conclusion` JSON, код deployed `6123a1469` и хеши. Proof md `fa7db00a…`, json `b267034d…`; предыдущий r3 `9a447669…`. Карта, proof и r2/r3-секции не менялись.

```json
{
 "review": "M5C r4 confirmation — MAC-S7-407 R02 mechanism text",
 "verdict": "NEEDS_FIXES",
 "candidate": {
  "proof_md_sha256": "fa7db00ae3508d066fd8d1520de1b3aa9fd5aa6ec6837a2350f4893e33d0f8f9",
  "proof_json_sha256": "b267034dfeff2546580d8d3086839454cf9b8092dc954073432dd3e1a337b050",
  "previous_review_sha256": "9a4476695eff48f03b4acbfd29fcbc7325bc540fcea42329bcadfa950a5bdc46",
  "deployed_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
  "release": "2.58.239"
 },
 "checks": {
  "hashes_match": true,
  "other_files_changed": false,
  "corrected_paragraph_matches_code": false,
  "json_conclusion_matches_code": false,
  "prior_r2_r3_accepted_findings_contradicted": false
 },
 "blocking": ["M5C-R4-407-B01"],
 "row": {
  "MAC-S7-407": {
   "acceptance_covered": true,
   "bind_now": false,
   "bind_after": "исправить md §4 и JSON conclusion: _resume_incomplete -> _preference_evidence -> _note_rejection('no_evidence') at services/mca_experience_jobs.py:4428 (resume_rejected :2133), не _validate_and_activate/summary_memory.py:5043; новые hashes; дельта-подтверждение; без нового SSH/прода",
   "deployed": "6123a1469bbfe1019d0a1ecdb65c383988444655 / 2.58.239"
  }
 },
 "m5c_closure": "407: binding после текстовой правки; M5C: 5 REVIEW (408/451/454/S15-1-07/AC-17) + MAC-M5-01; M6 отдельно",
 "verified_claimed": false
}
```

### 1. Факты

- Хеши совпадают с заявленными (`fa7db00a…`, `b267034d…`). В рабочем дереве изменён только этот review-файл; карта и proof не менялись относительно текущего состояния.
- Фактические счётчики не изменились и остаются верными: 1 candidate / 0 validated; 24 ч `resume_rejected=3`, `lesson_rejections=3`, `no_evidence=3` (3/3); 24 ч `proposed=validated=28`; provenance newest-500 без пары `(user_id, token)`, `verified_contradictions=0`.
- Ранее принятые r2/r3-находки (B01 fixed, §3 149/150 + 1 NULL, R01 exact id/window) новыми текстами не опровергаются.

### 2. M5C-R4-407-B01 — исправленный абзац всё ещё неверен

Новый md §4 и JSON `counter_proof_of_attempt.conclusion` утверждают: три отказа пришли из `_validate_and_activate -> _note_rejection("no_evidence")` по адресу `services/summary_memory.py:5043`. Это не соответствует коду:

- `_note_rejection` существует только в `services/mca_experience_jobs.py` (`:4418`, `:4428`, `:5043`, `:5055`); в `services/summary_memory.py` такого символа нет, а `:5043` — это код graphrag memorize (saved/skipped/deduped), не lesson-review.
- Строка — `social_preference`/`user_in_chat`. `_resume_incomplete` (`mca_experience_jobs.py:4338`) берёт preference-ветку: `_preference_evidence` (`:4403`) возвращает `None`, после чего напрямую вызывается `_note_rejection("no_evidence", payload)` (`:4428`); `resume_rejected` инкрементится на `:2133` из возвращённого `rejected`. `_validate_and_activate` здесь не вызывается.
- `_validate_and_activate` — proposal-путь (`:4988`, вызов `:2149`). Как раз `proposed=validated=28` показывает, что в этом окне у него не было отказов; поэтому он не может быть источником трёх `lesson_rejections`. Новый текст использует 28/28 в обратную сторону: это исключение proposal-пути, а не доказательство, что отказ пришёл из него.
- Верный механизм: три попытки дошли до preference-ветки `_resume_incomplete`; `_preference_evidence` вернул `None`; сработал `_note_rejection("no_evidence")` на `:4428`; `resume_rejected=3`; `proposed=validated=28` подтверждает, что proposal-путь отказов не дал. Reason-код `no_evidence` (3/3) и пройденный гейт — верны; неверны путь, файл и строка.

### 3. Row status

`MAC-S7-407` acceptance (§1-§3) по-прежнему покрыт, но evidence-текст содержит ложную атрибуцию в md и JSON, поэтому **bind_now=false**. Нужна только текстовая правка обоих артефактов (без нового SSH/прода), новые хеши и дельта-подтверждение; после этого — bind к `6123a1469`/2.58.239. M5C целиком не закрыт: 5 REVIEW (`408`, `451`, `454`, `S15-1-07`, `AC-17`) + `MAC-M5-01`; M6 закрыт.

### 4. Ограничения r4

SSH/прод не использовались; SQL не переисполнялся; проверены хеши, md §4, JSON conclusion, `summary_memory.py` и `mca_experience_jobs.py` в `6123a1469`, статус файлов. VERIFIED не заявляется.

## r5 confirmation — 2026-11-24

Роль: **Reviewer**, read-only. Проверены исправленные md §4 и JSON `counter_proof_of_attempt.conclusion`, пять cited-строк в `6123a1469`, отсутствие `summary_memory` и хеши. Proof md `da104ed8…`, json `cc9d6539…`; предыдущий r4 `3a1e7940…`. Карта, proof и предыдущие секции не менялись.

```json
{
 "review": "M5C r5 confirmation — MAC-S7-407 R02 mechanism text",
 "verdict": "APPROVED_FOR_BINDING",
 "candidate": {
  "proof_md_sha256": "da104ed8d7ab279f59864eb4b9b9c9b16e335406894bae42422b8a9ecd56970d",
  "proof_json_sha256": "cc9d65394eeacd134843d9c9c32b612e8bb5c609c2b3c4363be53d7beb821d85",
  "previous_review_sha256": "3a1e7940dff8c0bd15e91e0ddbebdae7796a720f6ec419a684015c3f3605c88e",
  "deployed_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
  "release": "2.58.239"
 },
 "checks": {
  "hashes_match": true,
  "cited_lines_exist": {
   "4338": "_resume_incomplete",
   "4471": "_preference_evidence (definition; call :4403)",
   "4428": "_note_rejection('no_evidence', payload)",
   "2133": "resume_rejected increment",
   "5043": "other _note_rejection inside proposal/validate path"
  },
  "summary_memory_refs": 0,
  "validate_cannot_reject_overclaim": false,
  "acceptance_covered": true,
  "prior_findings_contradicted": false
 },
 "row": {
  "MAC-S7-407": {
   "bind": true,
   "status": "VERIFIED-eligible",
   "deployed": "6123a1469bbfe1019d0a1ecdb65c383988444655 / 2.58.239",
   "note": "PM/Orchestrator binds; this review does not bind"
  }
 },
 "m5c_closure": "M5C не закрыт: 5 REVIEW (408/451/454/S15-1-07/AC-17) + MAC-M5-01; M6 после M5C",
 "verified_claimed": false
}
```

### 1. Строки кода

- `4338` — `async def _resume_incomplete(...)`; `4471` — `async def _preference_evidence(...)`; `4428` — `self._note_rejection("no_evidence", payload)` внутри resume-ветки; `2133` — `counters["resume_rejected"] += ...`; `5043` — `self._note_rejection(code, payload)` внутри proposal/validate-пути. Все строки существуют и соответствуют тексту.
- Уточнение без влияния на вывод: `4471` — определение `_preference_evidence`, вызов — `:4403`. Текст цитирует функцию, а не call-site; фактической ошибки нет.

### 2. Механизм и отсутствие overclaim

- Исправленный md §4 и JSON conclusion теперь описывают именно resume-путь: `_resume_incomplete` -> `_preference_evidence` (None) -> `_note_rejection("no_evidence", payload)`; `resume_rejected` — `:2133`.
- `proposal/validate`-путь описан корректно: 24 ч `proposed=validated=28`, его собственный `_note_rejection` на `:5043` к этой строке не применялся. Текст **не** утверждает, что `_validate_and_activate` не может отбраковывать; он утверждает только, что в этом окне отказов не было и к данной строке путь не применялся. Overclaim отсутствует.
- `summary_memory.py` в md и JSON больше не встречается; `_validate_and_activate` как причина отказа не упоминается. JSON conclusion зеркалит исправленную формулировку.
- Acceptance §1-§3 не менялся и остаётся покрытым; числа не изменились; ранее принятые r2/r3-находки (B01 fixed, §3 149/150 + 1 NULL, R01 exact id/window, R02 substance) не опровергнуты.

### 3. Bind recommendation

**APPROVED_FOR_BINDING.** `MAC-S7-407` можно привязать к VERIFIED на deployed `6123a1469` / 2.58.239 по proof-паре `da104ed8…` / `cc9d6539…` и этому ревью. Привязку выполняет PM/Orchestrator, не Reviewer. M5C этим не закрывается: остаются 5 REVIEW (`MAC-S7-408`, `MAC-S7-451`, `MAC-S7-454`, `MAC-S15-1-07`, `MAC-AC-17`) и `MAC-M5-01`; M6 остаётся закрытым до M5C.

### 4. Ограничения r5

SSH/прод не использовались; SQL не переисполнялся; проверены хеши, md §4, JSON conclusion, пять строк `mca_experience_jobs.py`, отсутствие `summary_memory`, статус файлов. VERIFIED не заявляется; binding — за PM/Orchestrator.