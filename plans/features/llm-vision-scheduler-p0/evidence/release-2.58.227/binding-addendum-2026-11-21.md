# Binding addendum 2.58.227 — применение Reviewer addendum к карте `llm-vision-scheduler-p0`

Роль: **PM** (subagent, линия llm-vision binding). Дата: **2026-11-21, 21:45 +12:00 (09:45 UTC)**.
Режим: read-only по продукту/тестам/деплою; записи — только этот артефакт, `requirements-map.json`,
`plans/backlog.md` и `evidence/release-2.58.227/gates-addendum-2026-11-21.txt`.
`plans/progress_scope.json` и `plans/workflow_state.md` **не редактировались** (это Orchestrator).
SSH, production, БД, LLM/provider и deploy **не выполнялись**.

## 0. Машинная сводка

```json
{
  "artifact": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/binding-addendum-2026-11-21.md",
  "role": "PM binding of Reviewer addendum",
  "date": "2026-11-21",
  "review_artifact": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/review-addendum-2026-11-21.md",
  "review_artifact_sha256": "42a3edd38243bebf4ce916c6eefc3cf5581d1bf8333d9c13c4939a011b0954ff",
  "review_verdict": "ADDENDUM_APPROVED_FOR_CANDIDATE_BINDING",
  "reviewer_session": "ses_e029fd23affe4U0d2mfB65wmdd",
  "candidate_commit": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "deployed_version": "2.58.227",
  "counts_before": {"VERIFIED": 16, "READY_FOR_LIVE": 32, "REVIEW": 17, "PENDING": 2},
  "counts_after": {"VERIFIED": 32, "READY_FOR_LIVE": 33, "REVIEW": 0, "PENDING": 2},
  "rows_review_to_verified": ["LVS-L1-11", "LVS-L1-12", "LVS-L1-14", "LVS-L1-15", "LVS-L1-16", "LVS-L1-17", "LVS-L1-18", "LVS-L1-19", "LVS-L1-20", "LVS-L1-21", "LVS-L1-23", "LVS-L1-25", "LVS-L1-26", "LVS-L1-27", "LVS-L1-33", "LVS-EXEC-05"],
  "rows_addendum_reapproved": ["LVS-L1-06", "LVS-L1-22", "LVS-L1-30", "LVS-L1-34", "LVS-VIS-04", "LVS-EXEC-01", "LVS-EXEC-03", "LVS-EXEC-06", "LVS-EXEC-07", "LVS-EXEC-08", "LVS-BASE-01", "LVS-BASE-02", "LVS-OUT-04"],
  "reclassified": {"LVS-L1-01": "REVIEW -> READY_FOR_LIVE (live_when=postdeploy, agent-owned postrelease_wait; no approval entry)"},
  "gates_measured": {"plan": 0, "review": {"L1": 22, "VIS": 7, "SCH": 6}, "deploy": {"L1": 22, "VIS": 7, "SCH": 6}, "release": {"L1": 22, "VIS": 7, "SCH": 6}},
  "gates_artifact": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/gates-addendum-2026-11-21.txt",
  "findings_registered": ["BL-LVS-RV227-N01", "BL-LVS-RV227-N02", "BL-LVS-RV227-N03"],
  "not_claimed": ["VERIFIED for L1-01", "release", "delivery", "live pass under 402"],
  "executed": ["git show/grep (local objects)", "requirements_gate.py check"],
  "not_executed": ["ssh", "production", "db", "llm/provider", "deploy"]
}
```

## 1. Основание binding

Reviewer addendum от 2026-11-21 (`ADDENDUM_APPROVED_FOR_CANDIDATE_BINDING`) дал per-row
приёмку на deployed `c8cf54c1a`: 16 REVIEW-строк подтверждены, 13 уже-VERIFIED строк
2.58.215-поверхности получили отдельное candidate-bound re-approval для deploy-гейта,
`LVS-L1-01` оставлен без VERIFIED (нужен реальный вызов; провайдер отдаёт `LLM HTTP 402`).

Карта привязана к тому же candidate/deployed SHA; файл addendum **не изменялся** (его sha256
остался `42a3edd3…`), поэтому записи evidence ссылаются на неизменённый артефакт.

## 2. Counts до/после

67 mandatory-строк (38 в `items` + 29 в `additional_requirements`).

| Слайс | Всего | VERIFIED до | VERIFIED после | RFL до | RFL после | REVIEW до | REVIEW после | PENDING |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L1 | 52 | 15 | **30** | 19 | **20** | 16 | **0** | 2 |
| VIS | 9 | 1 | **2** | 7 | 7 | 1 | **0** | 0 |
| SCH | 6 | 0 | 0 | 6 | 6 | 0 | 0 | 0 |
| **Итого** | **67** | **16** | **32** | **32** | **33** | **17** | **0** | **2** |

В `binding_2026_11_21` обновлены `status_counts`/`slice_counts`, добавлен блок
`binding_addendum_2026_11_21` и запись в `history`; в `live_when_corrections` добавлена
коррекция `LVS-L1-01` (preprod → postdeploy).

## 3. Какие строки подняты и на каком доказательстве

### 3.1. REVIEW → VERIFIED (16)

`LVS-L1-11`, `L1-12`, `L1-14`, `L1-15`, `L1-16`, `L1-17`, `L1-18`, `L1-19`, `L1-20`,
`L1-21`, `L1-23`, `L1-25`, `L1-26`, `L1-27`, `L1-33`, `LVS-EXEC-05`.

В каждую строку добавлена запись `type=review`, `verdict=Approved`, `reviewer_role=Reviewer`,
`candidate_commit=c8cf54c1a`, `artifact_sha256=42a3edd3…`, per-row `observation` из §8 addendum.
Прежние записи (2.58.215, candidate `642fa3cd`) сохранены как исторические; они не удалялись
и не переписывались.

Дополнительно в эти 16 строк добавлена запись `type=test` на тот же артефакт: deploy-гейт
требует candidate-bound implementation evidence, а addendum §5 содержит фактические
независимые прогоны на `c8cf54c1a` (R1–R10, включая 49/116/37/15 passed, media 19 / vision
transport 29, probes 8/8). Это тот же приём, что уже применён для `LVS-L1-07/08/10`
(`type=test` → `delta-review-r1.md`); новых прогонов/цифр не изобреталось.

### 3.2. Re-approval уже-VERIFIED (13)

`LVS-L1-06`, `L1-22`, `L1-30`, `L1-34`, `LVS-VIS-04`, `LVS-EXEC-01`, `EXEC-03`, `EXEC-06`,
`EXEC-07`, `EXEC-08`, `LVS-BASE-01`, `BASE-02`, `LVS-OUT-04`.

Добавлена одна запись `type=review`, `verdict=Approved`, `candidate_commit=c8cf54c1a` с
per-row observation §8; статус остался VERIFIED. Именно это снимает прежние 12 L1 + 1 VIS
`missing candidate-bound independent Reviewer approval` на deploy-гейте.

## 4. Судьба `LVS-L1-01`

Решение: **READY_FOR_LIVE**, `live_when=postdeploy`, с честным agent-owned `postrelease_wait`.

Обоснование:
1. Acceptance требует записанного **реального** маршрута до каждого исходящего HTTP-вызова на
   deployed-байтах. Реальный вызов на `2.58.227` невозможен — провайдер отдаёт
   `LLM HTTP 402 insufficient_balance` (внешнее ограничение); recon 2026-11-17 относится к
   `2.58.214` и другой модели (`z-ai/glm-5.3-uncensored`), прод-модель сейчас `deepseek-v4-flash`.
2. `row_semantics` карты определяет READY_FOR_LIVE как postdeploy-only acceptance с
   agent-owned `postrelease_wait`; такой же статус уже используется для `LVS-OUT-01..03`.
   REVIEW маскировал внешнюю природу блокировки (finding N04).
3. Это **не waiver и не pass**: VERIFIED не присваивается, approval-запись для строки не
   добавлялась (Reviewer §8), гейт по строке остаётся красным, `postrelease_wait` прямо
   требует Reviewerverdict после реального вызова. `owner` — DevOps/Reviewer (агенты), не владелец.

## 5. Gates — фактический вывод

Полный построчный вывод, команды и exit codes: `evidence/release-2.58.227/gates-addendum-2026-11-21.txt`.
Тот же глобальный `requirements_gate.py`, тот же candidate, `--repo` = этот checkout.

| Stage | Slice | errors до | errors после | exit |
|---|---|---:|---:|---:|
| plan | — | 0 | **0** | 0 |
| review | L1 | 37 | **22** | 1 |
| review | VIS | 8 | **7** | 1 |
| review | SCH | 6 | **6** | 1 |
| deploy | L1 | 49 | **22** | 1 |
| deploy | VIS | 9 | **7** | 1 |
| deploy | SCH | 6 | **6** | 1 |
| release | L1 | 37 | **22** | 1 |
| release | VIS | 8 | **7** | 1 |
| release | SCH | 6 | **6** | 1 |

Состав остатка (машинно, по файлу):
- review/deploy L1 22 = 19 RFL + `LVS-L1-01` + 2 PENDING (`EXEC-09`, `OUT-05`); approval- и
  implementation-ошибок по VERIFIED-строкам **0**;
- review/deploy VIS 7 = 7 RFL (`VIS-01/02/03/05/06/07`, `OUT-02`);
- review/deploy SCH 6 = 6 RFL (`SCH-01..05`, `OUT-03`);
- release = те же открытые строки (release допускает только VERIFIED) — RELEASE НЕ ЗАЯВЛЯЕТСЯ.

Отличие от проекции Reviewer §6: там deploy L1 = 21; измерено **22**. Лишняя ошибка — это
`LVS-L1-01: no evidence bound to reviewed candidate` (строка сама остаётся открытой из-за 402).
Проекция не учитывала её собственный no-evidence error; строка не форсировалась.

## 6. Что осталось

- **REVIEW — 0.**
- **READY_FOR_LIVE — 33**: 19 прежних L1 + `LVS-L1-01`, 7 VIS, 6 SCH. Все ждут реального
  события на deployed `2.58.227`; 402 блокирует L1-вызов, Vision/SCH ждут реального трафика/события.
- **PENDING — 2**: `LVS-EXEC-09` (cleanup LVS-worktree, действие Orchestrator через
  housekeeping) и `LVS-OUT-05` (агрегатный критерий закрытия задачи).
- **Release/delivery не заявляются**; pass под 402 не выдумывался.

## 7. Findings → backlog

Заведены в `plans/backlog.md` (раздел «LVS 2.58.227 addendum»), без новых гейтов:

- `BL-LVS-RV227-N01` — устаревший `test_build_l1_context_bot_replies_caps_and_limit` (ждёт
  построчный срез 400 символов) против продуктового решения SXR-C3-02 (полный текст, `_cap_context`
  по бюджету). Pre-existing, не кандидатная регрессия; low (test hygiene).
- `BL-LVS-RV227-N02` — `test_llm_guard_is_visible_policy_group` падает: `prov_policy` в
  `web/app.js` стоит **после** `prov_text` (изменение QRNG P4 2.58.216–2.58.226, с комментарием
  «последняя расширенная группа»); сам блок `llm_guard` в кандидате присутствует и не `advanced`.
  Зафиксировано как **возможный UI-дефект видимости/порядка группы политики** и **отдельная
  проверка** (браузер/Playwright: группа видима и доступна после переупорядочивания), а не как
  доказанный дефект. Не гейт, к LVS-L1-15 отношения не имеет.
- `BL-LVS-RV227-N03` — неточные счётчики `binding-2026-11-21.md` §3.2 (для `L1-22` указано
  «test_llm_client … в составе 339», фактически 116; 168 — матрица трёх файлов; состав
  «mandatory 10» не зафиксирован). Docs-only; выводы строк 116/168/49 не меняются; править при
  следующем docs-touch вместе с `BL-REL227-DR-N01`.
- N04 (процесс) закрыт этой переклассификацией `LVS-L1-01`; O01 (HC-COV additive) — наблюдение
  Reviewer, действий не требует.

## 8. Ограничения

1. Не выполнялись SSH, production, БД, реальные LLM/provider-вызовы, deploy; поведение на
   production не измерялось.
2. `LVS-VIS-04`: 38 skipped из-за отсутствия `PIL.Image` в локальном venv — ограничение
   окружения, зафиксировано в addendum.
3. 402 — внешнее ограничение; live-строки остаются без pass.
4. Addendum-артефакт не переписывался; все 29 new entries ссылаются на его неизменённый sha256.
5. `progress_scope.json`/`workflow_state.md` не редактировались; counts в них обновляет Orchestrator.

## 9. Housekeeping

Временные скрипты и извлечения (`app_8cf.js`, inspect/verify-скрипты) создавались в
`C:\Users\main\AppData\Local\Temp\opencode\` и удалены после формирования артефактов.
Продукт, тесты, конфигурация, worktree и production не изменялись.
