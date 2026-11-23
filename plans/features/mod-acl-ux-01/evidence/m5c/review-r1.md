# M5C - независимое ревью bounded read-only production-proof 2.58.238

Роль: **Reviewer** (независимо от Builder/DevOps). Дата: 2026-11-23 (UTC). Режим: read-only review доказательного отчёта; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED вне этого артефакта.

```json
{
  "review": "M5C read-only production proof 2.58.238",
  "verdict": "APPROVED_FOR_BINDING",
  "proof_commit": "9abd8731a962cd8468000bf6d3e57cce63641f9b",
  "deployed_sha": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "release": "2.58.238",
  "observed_at_utc": {
    "start": "2026-11-23T05:12:17Z",
    "end": "2026-11-23T05:39:38Z",
    "duration_min": 26
  },
  "read_only": true,
  "rows": {
    "VERIFIED": [
      "MAC-S7-404",
      "MAC-S7-405",
      "MAC-S7-406",
      "MAC-S7-452",
      "MAC-S7-453",
      "MAC-S7-455",
      "MAC-S17-729"
    ],
    "REVIEW": [
      "MAC-S7-407",
      "MAC-S7-408",
      "MAC-S7-451",
      "MAC-S7-454",
      "MAC-S15-1-07",
      "MAC-AC-17"
    ],
    "PENDING": [
      "MAC-M5-01"
    ]
  },
  "blocking": [],
  "nonblocking": [
    "M5C-R1-01",
    "M5C-R1-02",
    "M5C-R1-03",
    "M5C-R1-04",
    "M5C-R1-05",
    "M5C-R1-06"
  ],
  "rfl": [
    "OFF/GLOBAL pair not observable without settings writes",
    "restart and candidate write-refusal not tested",
    "no live Writer application recorded (applications=0); route proven only via read-only product render",
    "exact id of the single zero-proposed job not captured; per-rule independent grounds/all-time reasons not quantified",
    "independent_sources distribution not computed; only confirmation_count range",
    "21 llm_unavailable events over 24h external; per-pass cursor-freeze not verified in this window",
    "live CRUD/delivery in a test chat not performed"
  ],
  "m6_gate": {
    "open": false,
    "reason": "slice-graph: M6 depends_on M4C + M5C; M5C has REVIEW/RFL rows and MAC-M5-01 PENDING; M6 only after M5C closure, no accepted-RFL decision present"
  },
  "next_action": "PM/Orchestrator bind 7 VERIFIED rows to proof 9abd8731a; keep 6 REVIEW rows and MAC-M5-01 PENDING; close write-dependent RFL before M6. Reviewer does not deploy."
}
```

## 1. Fidelity / safety

- Proof commit `9abd8731a`; files `proof-2026-11-23.md` (`f3e763c9abbcf8aab9f2edc7f738573eb9145a00040f8926cde4dbaf58be2b68`) и `.json` (`d437af8371e7e0195c8440116c6cf1e3d0c820e51a4ea0d24489f160430236b2`).
- Read-only: `settings_writes=0`, `acl_writes=0`, `product_writes=0`, `telegram=false`, `llm_calls=0`, `deploy=false`, `progress_scope_touched=false`, `workflow_state_touched=false`; 2 SSH (recon + proof), 26 мин.
- Deployed: `b81ec52aa...` / 2.58.238; health 200; 1 `bot.py`, MainPID 3464535, NRestarts 0.
- Effective: GLOBAL `memory.experience_learning_enabled=true`, cadence daily, no per-chat override; scheduler `MemoryMaintenanceService._tick_experience_review` 15:00, last tick 05:39:31Z; LLM keys present, 21 unavailable/24h, 0 in 3 observed jobs.
- Персональный контент/секреты не выгружены: только counts/ids/keys; `personal_content_dumped=false`.

## 2. Cursors / continuity / backlog

3 job: `088d53d0` (307 s, partial: parse_invalid, deferred), `3612cea9` (628 s, partial: budget_exhausted), `c990ef73` (274 s, partial: truncated, deferred); все `status=completed`.

- main: 49 387 -> 51 428 -> 52 050; second: 2 423 434 -> 2 423 888 -> 2 424 674; watermark: 2 428 459 -> 2 428 502 -> 2 428 552. Монотонно.
- `CONTINUITY drops={}` на каждом переходе; малые чаты (`2409611`, `2415180`) не двигались; reset нет.
- Lag: 2 041 784 -> 2 039 402 -> 2 038 591 (-3 193); pending: 4 317 -> 1 920 -> 1 110 (-3 207); oldest_ts=1670419898, возраст ~3.96 г.
- 24 ч: 57 job, 170 batches, throughput 10 517, selected 17 868, extracted 1 043, proposed/validated/activated 381/381/381; catch-up 39; write_failures 0; truncated 94; llm_unavailable 21.
- Рестарт и отказ записи кандидата **не проверялись** - RFL, не выдаётся за pass.

## 3. Funnel / proposed=0

- episodes 4 078; feedback 3 286 (все active): participant_correction 2 679, llm_hypothesis 399, social_reaction 112, owner_correction 96.
- lessons 2 228: suspended 1 818, active 258, superseded 151, candidate 1; scope chat 1 317 / user_in_chat 911; active by chat 212/46; applications 0; templates 157.
- proposed=0: 1 job из 57; `lesson_reject_reasons`: `no_evidence=119`; `semantic_reject_reasons`: `hearsay_or_joke=285`, `low_confidence=139`, `semantic_parse_error=34`, `bad_msg_ref=12`, `dispute=10`.
- **M5C-R1-01 (nonblocking, evidence):** exact id единственного zero-proposed job не выведен; all-time причины заявлены "те же", но в JSON только 24h counts; per-rule independent verified grounds не посчитаны. Поэтому `MAC-S7-407` - REVIEW, не VERIFIED. Ноль за сутки отделён от all-time только качественно.

## 4. Writer / negative

- Код-маршрут: `evidence_bundle.lessons -> render_lessons_block -> Writer system_prompt -> record_applications` (`direct_chat_service.py:3139`).
- Read-only product render на реальных строках: 3 active урока, 490 символов, 3 item, header `<Verified_Lessons>`; candidate **не** попадает в active selection.
- `mca_lesson_applications=0` -> живого Writer-применения нет; маршрут доказан только product render, не live delivery.
- **M5C-R1-02 (nonblocking, RFL):** `MAC-S7-408` остаётся REVIEW: route/negative показаны, live Writer application не наблюдался; массовые LLM/eval не запускались.

## 5. candidate->active / capacity

- За 26 мин: `lesson_candidates=proposed=validated=activated` = 61/52/15, всего **128** активаций; `validated=activated`.
- Все 258 active: `validator_version=mca16-validator-2`, `confirmation_count` 1..784; единственный candidate (`85770c2c...`, user_in_chat, main) имеет 1 источник `message:6311` и остаётся candidate.
- Capacity: 2 активных чата; 170 batches/24h, 10 517 строк (~62/батч), максимум 19 батчей/job; catch-up 39; lag/pending снижаются. Наблюдённая нагрузка выше 2-5k/сутки, но backlog управляем; exact incoming rate отдельно не измерен (nonblocking note).
## 6. По-строчный леджер (14 строк)

| Строка | Рекомендация | Доказательство / почему |
|---|---|---|
| `MAC-S7-404` | **VERIFIED** | deployed `b81ec52aa`/2.58.238, health 200, 1 process/NRestarts 0; GLOBAL true, cadence daily, no per-chat override; scheduler job/interval, last tick; LLM keys/21 unavailable. Production read-only, сильнее preprod. |
| `MAC-S7-405` | **VERIFIED** | 3 job: status/timestamps/reasons/counters; main/second/watermark монотонны; lag/pending; 24h counts. |
| `MAC-S7-406` | **VERIFIED** | counts episodes/feedback/lessons/applications по статусам/scope; applications=0; templates 157. |
| `MAC-S7-407` | **REVIEW** | `no_evidence=119` и semantic reasons есть, но exact zero-proposed job id, all-time counts и per-rule independent grounds не показаны (M5C-R1-01). |
| `MAC-S7-408` | **REVIEW** | route/render 3/490/header и negative candidate exclusion есть; `applications=0` -> live Writer application не наблюдался (M5C-R1-02/RFL). |
| `MAC-S7-451` | **REVIEW** | 3 job подряд без reset, `CONTINUITY drops={}`, pending/lag снижаются; restart и write refusal не проверялись (M5C-R1-03/RFL). |
| `MAC-S7-452` | **VERIFIED** | 2 чата, 170 batches/24h, 10 517 строк, catch-up 39, lag/pending снижаются; observed load выше 2-5k, exact incoming не отделён (nonblocking note). |
| `MAC-S7-453` | **VERIFIED** | 128 активаций/26 мин; все 258 active validator/confirmation>=1; single-source candidate остаётся candidate. |
| `MAC-S7-454` | **REVIEW** | GLOBAL ON/no override наблюдались; OFF/GLOBAL pair и env stop не проверялись (M5C-R1-04/RFL). |
| `MAC-S7-455` | **VERIFIED** | 1/57 zero-proposed, reasons, oldest ~3.96 г.; все 3 job completed + partial; completed не скрывает partial. |
| `MAC-S15-1-07` | **REVIEW** | read-only, no personal content; live CRUD/delivery не выполнялись (M5C-R1-05/RFL). |
| `MAC-S17-729` | **VERIFIED** (already) | Owner decision 2026-11-09, sha256 `e1101272...`, contract FROZEN; native question не перезадавался. |
| `MAC-AC-17` | **REVIEW** | checkpoint/pending/backlog/hot-ON/candidate->retrieval/production zeros подтверждены; write failure, restart и live Writer/OFF - RFL (M5C-R1-06). |
| `MAC-M5-01` | **PENDING** | M5B REVIEW/RFL и M5C REVIEW/RFL не закрыты; whole-M5 не DONE. |

## 7. Nonblocking / RFL

- **M5C-R1-01:** `MAC-S7-407` - zero-proposed job id, all-time counts, per-rule independent grounds не показаны.
- **M5C-R1-02:** `MAC-S7-408` - live Writer application не наблюдался (`applications=0`); route только read-only render.
- **M5C-R1-03:** `MAC-S7-451` - restart и candidate write-refusal не тестировались.
- **M5C-R1-04:** `MAC-S7-454` - OFF/GLOBAL pair и env stop не проверялись.
- **M5C-R1-05:** `MAC-S15-1-07` - live CRUD/delivery в тестовом чате не выполнялись.
- **M5C-R1-06:** `MAC-AC-17` - write failure/restart/live Writer/OFF pair остаются RFL; aggregate не VERIFIED.
- **RFL:** exact zero-proposed job id; independent_sources distribution; per-pass 21 llm_unavailable cursor-freeze; live CRUD/delivery; 2-5k incoming rate not separately measured.
- Нет блокирующих дефектов в самом proof; safety/read-only соблюдены, персональный контент не выгружен.

## 8. M6 gate

Slice graph: `M6 depends_on ['M4C','M5C']`; `join: M6 после M4C и M5C`. M5C имеет 6 REVIEW/RFL строк и `MAC-M5-01` PENDING; `MAC-EXP-08` (M5B) REVIEW/RFL. **M6 открывать нельзя** - только после закрытия M5C (или формального accepted-RFL решения, которого нет). Strict: M6 не открывается на M5C REVIEW/RFL.

## 9. Команды и evidence

```powershell
git show -s --format='%H %T %s' 9abd8731a
git show 9abd8731a -- plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-23.md
git show 9abd8731a -- plans/features/mod-acl-ux-01/evidence/m5c/proof-2026-11-23.json
python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/mod-acl-ux-01/requirements-map.json --stage plan
```

- Proof commit `9abd8731a962cd8468000bf6d3e57cce63641f9b`, tree `cd5f8503afdf446767a923f8beeaa54ab53e97f1`.
- `proof-2026-11-23.md` 10 857 B, sha256 `f3e763c9abbcf8aab9f2edc7f738573eb9145a00040f8926cde4dbaf58be2b68`; `.json` 5 832 B, sha256 `d437af8371e7e0195c8440116c6cf1e3d0c820e51a4ea0d24489f160430236b2`.
- Deployed `b81ec52aa4834896c8e901269e69058612ae81bf` / 2.58.238.
- Plan gate read-only: `inventory=279 manual=102 scoped=0 errors=0` (не меняет карту).