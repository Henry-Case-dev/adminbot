# Журнал доказательных привязок к аудиту доставки (2026-11-27)

Продолжение аудита `queue-delivery-audit-2026-11-27.md`
(sha256 `1c830ad920a946a7609e5079624e3679ad4b0cddc657e8f4cac598ed27cd3e5c`).
Роль: PM, ограниченная запись. Владелец разрешил **только** доказательные привязки,
gate-строки и статусы в существующих картах/evidence-файлах.

## 0. Границы этой работы

Не изменялись: продуктовый код, тесты, `plans/progress_scope.json`, `plans/workflow_state.md`,
`queue_position`, релизы. Деплоев, SSH, Telegram-сообщений и обращений к провайдерам не было —
все гейты выполнялись read-only по локальному репозиторию.

Принцип, который соблюдался буквально: **если доказательство неполное — receipt не выдумывается**.
Пересчёт `artifact_sha256` «чтобы гейт стал зелёным», привязка review, которого не было, и
переписывание `candidate_commit` под удобный SHA не выполнялись; вместо этого фиксировался точный
дефект. Восстановление отсутствующих артефактов выполнялось только из коммита-кандидата и только с
побайтовой сверкой sha256 с уже записанным в карте значением.

Ниже — фактический stdout `requirements_gate.py` по каждому пункту.

## 1. `voice-transcription-recovery-01` — receipt

Что сделано:
1. Старый файл гейта (`delivery-gate-2.58.216.txt`, формат до v3.5.6, без строки receipt) сохранён
   побайтово как `delivery-gate-2.58.216-history.txt` (sha256 `13910465e849b0b29ed522ebfc5983ec3a5a168d5ea5385382ad7a9b78117afa`).
2. `delivery-gate-2.58.216.txt` перезаписан: заголовок + полный вывод текущего строгого гейта.
   Файл содержит ровно одну строку `delivery_receipt_v1=` и одну `engineering_delivery=PASS`,
   строк `FAIL:` нет (именно этого требует аудит `workflow_progress.audit_delivery_receipts`).
3. Карта не менялась: `candidate_commit=deployed_commit=5046090c7`, `delivery_evidence` уже
   указывал на `deploy-2.58.216.md`.

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/voice-transcription-recovery-01/requirements-map.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate 5046090c7 --deployed-commit 5046090c7
```
delivery_receipt_v1={"candidate": "5046090c7", "deferred_req_ids": ["VT-AMEND-INCOMING-UPDATE"], "deployed": "5046090c7", "inputs": {"plans/features/voice-transcription-recovery-01/evidence/diagnosis-2026-11-18.md": "6b75b788d06c852c546a55cf85f904d02dad90ad3c06187272996e479637bdd7", "plans/features/voice-transcription-recovery-01/evidence/release-2.58.216/delta-review-r1.md": "735d20375f3b1250b2a1f6cc873f0adad9fab234df5493df02311e180cdc8aec", "plans/features/voice-transcription-recovery-01/evidence/release-2.58.216/deploy-2.58.216.md": "586b1dc698f3e7f44948e3d619d1096ca9d8ffa7b8ff6c4e7c366ba19f7df292", "plans/features/voice-transcription-recovery-01/requirements-map.json": "a76359fe52b36a77969121c53575ac8add43fc1c477e555547eba30e3f348dc1", "plans/features/voice-transcription-recovery-01/slice-graph.json": "07b6a89794f70a549e4661fefce8bd9c06db48c3b2754735cffad87839e07c77", "plans/owner_inputs/2026-11-18-voice-transcription-recovery.md": "86024562d5f6e8f630d35ded5604557a8bc546103bda74e352b9832df62fa314"}, "kind": "deployment", "map": "plans/features/voice-transcription-recovery-01/requirements-map.json"}
engineering_delivery=PASS
acceptance=PENDING_FUTURE_EVIDENCE
deferred_req_ids=["VT-AMEND-INCOMING-UPDATE"]
stage=delivery inventory=34 manual=7 scoped=22 errors=0
```
EXIT=0

Deferred: `["VT-AMEND-INCOMING-UPDATE"]` — реальный входящий voice/video_note после 2.58.216 не
наблюдался; строка остаётся `READY_FOR_LIVE` с одобренным nonblocking-wait.

Рекомендация Orchestrator (не применена, реестр не мой): `execution_state: delivered_awaiting_evidence`,
`delivery_gate_ref = plans/features/voice-transcription-recovery-01/evidence/release-2.58.216/delivery-gate-2.58.216.txt`,
`deferred_req_ids = ["VT-AMEND-INCOMING-UPDATE"]`.

## 2. `p0-embed-503-failover` и `-postdeploy`

### 2.1. Основная карта (`d86bf66d4`, 2.58.230)

Добавлен `delivery_evidence` → `evidence/release-2.58.230/deploy-2.58.230.md`
(sha256 `d60d5aed3a63c965d794b73b2d308c7574517cfa202d7f3704276110a2af9db1`, файл содержит deployed SHA `d86bf66d4`).

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/p0-embed-503-failover/requirements-map.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate d86bf66d408266c928e24714c2f5779a4ddf8ebe --deployed-commit d86bf66d408266c928e24714c2f5779a4ddf8ebe
```
engineering_delivery=FAIL
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
FAIL: E503-REPORT-01: missing candidate-bound independent Reviewer approval
stage=delivery inventory=15 manual=6 scoped=13 errors=1
```
EXIT=1

Остаток — **ровно один дефект**: `E503-REPORT-01` (итоговый отчёт) не имеет независимого
Reviewer-одобрения. Это подтверждено прямым поиском по всем evidence фичи:

- `evidence/release-2.58.230/binding-2026-11-22.md` §8 прямо фиксирует, что predeploy-одобрение
  отчётной строки не выдавалось намеренно («отчёт описывает завершённый выкат; это не новый
  review-вердикт»), и что исторический `deploy --slice E503-ACCEPT` падал именно на этой строке;
- `delta-review-r1.md` §8 addendum: `verdict=APPROVED_FOR_DEPLOY`, но
  `approval_scope="c5 code seam (MSI admission)"`, `release_candidate_approved_as_is=false` —
  это одобрение кода, а не итогового отчёта;
- иных review-артефактов по строке нет.

Поэтому привязка не делалась: нужен один независимый Reviewer-проход по §5 binding
(итоговый отчёт) с verdict `Approved`. Пересчёт хеша существующего файла дал бы зелёный гейт
без доказательства — запрещено.

### 2.2. Postdeploy-карта (`7a4d5724d`, 2.58.231)

Исправлен дефект «ссылка на живую карту»: `PD-NODUP-01`, `type=inspection`, теперь указывает на
неизменяемый `evidence/release-2.58.231/binding-postdeploy-2026-11-22.md`
(sha256 `6552bc192c4c2a5547f01d952c547f9d75576f3f9f7854d9ceb7e82884ca36eb`; §2 и §5 этого файла содержат проверку «E-TRUNC/E-LAG не дублировались»),
а не на `requirements-map-exp-amendment.json`, чей sha256 менялся. `current_state` приведён к
текущему факту (строки E-трека на 2026-11-27 — VERIFIED волной S12/2.58.254), acceptance-текст
не менялся.

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/p0-embed-503-failover/requirements-map-postdeploy.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate 7a4d5724da04fd34821584717d63657f6fc53a50 --deployed-commit 7a4d5724da04fd34821584717d63657f6fc53a50
```
delivery_receipt_v1={"candidate": "7a4d5724da04fd34821584717d63657f6fc53a50", "deferred_req_ids": [], "deployed": "7a4d5724da04fd34821584717d63657f6fc53a50", "inputs": {"plans/features/mod-acl-ux-01/evidence/m4c/c2/release-2.58.232/deploy-2.58.232.json": "6b59b50a00a4cdf93c9e48c092ebd86ed07a920ed334be9c7ed06b09100ca117", "plans/features/p0-embed-503-failover/evidence/release-2.58.231/binding-postdeploy-2026-11-22.md": "6552bc192c4c2a5547f01d952c547f9d75576f3f9f7854d9ceb7e82884ca36eb", "plans/features/p0-embed-503-failover/evidence/release-2.58.231/delta-review-r1.md": "53612780f369ada45445b246c2102dec38e1a3f3ecd99e29de549e83edecbf56", "plans/features/p0-embed-503-failover/evidence/release-2.58.231/deploy-2.58.231.json": "33a3b8cc58cce70a0d820a35f967acaf1552fa819a2071af909bef184bc363e6", "plans/features/p0-embed-503-failover/evidence/release-2.58.231/deploy-2.58.231.md": "6e9a516d2cd88c7d572deb228c2b5c03fe4ada8f3e4aaee4c9ebb77d58be852b", "plans/features/p0-embed-503-failover/requirements-map-postdeploy.json": "ec340dfab0f1471e5041c0c6026833489dbd35a75d0f9eea03e7d7c3b1c5b39c", "plans/owner_inputs/2026-11-22-p0-embed-postdeploy-corrective.md": "034360070dd14438a3f6a6afdcf23a3b7e5def9149cccc501a0894702a7fa3ec"}, "kind": "deployment", "map": "plans/features/p0-embed-503-failover/requirements-map-postdeploy.json"}
engineering_delivery=PASS
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
stage=delivery inventory=11 manual=8 scoped=12 errors=0
```
EXIT=0

`deferred_req_ids=[]`, `acceptance=RUN_RELEASE_GATE` → это полноценная инженерная доставка.
Receipt сохранён: `evidence/release-2.58.231/delivery-gate-2.58.231.txt`.
Рекомендация Orchestrator: `delivery_gate_ref` этой карты → указанный файл, `deferred_req_ids=[]`.

## 3. `p0-history-coverage-temporal-egress-01` (`1cc019ad5`, 2.58.226)

Корневая причина 15 «перепривязок» оказалась точнее: **11 уникальных evidence-артефактов
отсутствовали в рабочем дереве** (они есть только в коммите-кандидате), из-за чего не проходили
41 evidence-запись. Артефакты восстановлены побайтово из `1cc019ad5`, sha256 каждого совпал с уже
записанным в карте значением — то есть ничего не «дописывалось», восстановлены ровно те байты,
на которые карта ссылалась:

| Восстановлено | Байт | sha256 (первые 12) |
|---|---:|---|
| `evidence/cov/implementation.md` | 10 143 | `051edda3425a` |
| `evidence/cov/root-cause-trace.md` | 4 990 | `33d812453eb5` |
| `evidence/cov/tests.json` | 8 136 | `08941d856047` |
| `evidence/egress/c1-implementation.md` | 7 944 | `189ac7d7bfd4` |
| `evidence/egress/c2-implementation.md` | 13 104 | `bb5f8d4dbc24` |
| `evidence/egress/c2-payload-proof.txt` | 63 502 | `5504d4e12c99` |
| `evidence/time/implementation.md` | 12 023 | `80708de65b15` |
| `evidence/time/metadata-matrix.md` | 10 284 | `4066c0c9867b` |
| `evidence/time/payloads/writer-payload.json` | 2 585 | `025a063ce03e` |
| `evidence/time/payloads/writer-payload.sha256` | 86 | `521996d71e94` |
| `evidence/time/tests.json` | 12 483 | `0850f39f4c96` |

Добавлен `delivery_evidence` → `evidence/release-2.58.226/deploy-2.58.226.md`
(sha256 `c2dadc25895f0292ff1d6bc19b26691a46158a7c53ce95599af83b9ec2344af9`, содержит deployed SHA `1cc019ad5`).

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/p0-history-coverage-temporal-egress/requirements-map.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate 1cc019ad55bd26f465353ba97588cfc28ead859b --deployed-commit 1cc019ad55bd26f465353ba97588cfc28ead859b
```
engineering_delivery=FAIL
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
FAIL: HC-ACC-NO-OBJECTIVITY: mandatory not ['VERIFIED'] (got REVIEW)
FAIL: HC-ACC-PAIRED: mandatory not ['VERIFIED'] (got REVIEW)
FAIL: HC-ACC-HISTORY: mandatory not ['VERIFIED'] (got REVIEW)
FAIL: HC-ACC-FREE-SPEECH: mandatory not ['VERIFIED'] (got REVIEW)
stage=delivery inventory=26 manual=28 scoped=37 errors=4
```
EXIT=1

Остаток — **4 строки REVIEW**, как и требовалось, не тронуты:
`HC-ACC-NO-OBJECTIVITY`, `HC-ACC-PAIRED`, `HC-ACC-HISTORY`, `HC-ACC-FREE-SPEECH`.
Их проверит отдельный исполнитель. Для двух субъективных строк в карту заранее добавлено поле
`live_harness_2026_11_27` с точной командой (см. §8).

## 4. `llm-vision-scheduler-p0` (`c8cf54c1a`, 2.58.227)

Добавлен `delivery_evidence` → `evidence/release-2.58.227/deploy-2.58.227.md`
(sha256 `4df88b372a04681c10eb42191e6b92335b272631c60cbb5b75bbe3773682cba5`, содержит `c8cf54c1a`, identity `verified_deployed`, health 200 2.58.227,
schema 48, DDL 0, `git diff ef204bb83..HEAD` по продуктовым путям = 0 файлов).

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/llm-vision-scheduler-p0/requirements-map.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate c8cf54c1ad92e8039928c531efe70efe141704bd --deployed-commit c8cf54c1ad92e8039928c531efe70efe141704bd
```
engineering_delivery=FAIL
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
FAIL: LVS-L1-02: no evidence bound to reviewed candidate
FAIL: LVS-L1-03: no evidence bound to reviewed candidate
FAIL: LVS-L1-04: no evidence bound to reviewed candidate
FAIL: LVS-L1-05: no evidence bound to reviewed candidate
FAIL: LVS-L1-13: no evidence bound to reviewed candidate
FAIL: LVS-L1-24: no evidence bound to reviewed candidate
FAIL: LVS-L1-28: no evidence bound to reviewed candidate
FAIL: LVS-L1-29: no evidence bound to reviewed candidate
FAIL: LVS-L1-31: no evidence bound to reviewed candidate
FAIL: LVS-L1-32: no evidence bound to reviewed candidate
FAIL: LVS-L1-35: no evidence bound to reviewed candidate
FAIL: LVS-L1-36: no evidence bound to reviewed candidate
FAIL: LVS-L1-37: no evidence bound to reviewed candidate
FAIL: LVS-EXEC-02: no evidence bound to reviewed candidate
FAIL: LVS-EXEC-04: no evidence bound to reviewed candidate
FAIL: LVS-EXEC-09: missing candidate-bound independent Reviewer approval
FAIL: LVS-OUT-01: no evidence bound to reviewed candidate
FAIL: LVS-OUT-02: no evidence bound to reviewed candidate
FAIL: LVS-OUT-03: no evidence bound to reviewed candidate
FAIL: LVS-L1-01: no evidence bound to reviewed candidate
FAIL: LVS-L1-09: no evidence bound to reviewed candidate
FAIL: LVS-L1-38: no evidence bound to reviewed candidate
FAIL: LVS-VIS-01: no evidence bound to reviewed candidate
FAIL: LVS-VIS-02: no evidence bound to reviewed candidate
FAIL: LVS-VIS-03: no evidence bound to reviewed candidate
FAIL: LVS-VIS-05: no evidence bound to reviewed candidate
FAIL: LVS-VIS-06: no evidence bound to reviewed candidate
FAIL: LVS-VIS-07: no evidence bound to reviewed candidate
FAIL: LVS-SCH-01: no evidence bound to reviewed candidate
FAIL: LVS-SCH-02: no evidence bound to reviewed candidate
FAIL: LVS-SCH-03: no evidence bound to reviewed candidate
FAIL: LVS-SCH-04: no evidence bound to reviewed candidate
FAIL: LVS-SCH-05: no evidence bound to reviewed candidate
FAIL: LVS-OUT-05: mandatory not ['VERIFIED'] (got PENDING)
FAIL: LVS-L1-39: no evidence bound to reviewed candidate
stage=delivery inventory=55 manual=29 scoped=67 errors=35
```
EXIT=1

Перепривязка 33 строк **не выполнена**, и это осознанно: их Reviewer-одобрения привязаны к
`642fa3cd` (2.58.215), а addendum 2.58.227 покрывает другой набор. Точная арифметика:

- addendum `review-addendum-2026-11-21.md` содержит 31 id: `moved` 16 + `verified_surface_readdendum` 13
  + `kept` 1 (`LVS-L1-01`, оставлен в REVIEW) + `LVS-EXEC-05`;
- из 33 проблемных строк пересечение с addendum — только `LVS-L1-01` (оставлен REVIEW) и
  `LVS-OUT-01` (вообще без evidence);
- `metadata_only_descendant(642fa3cd → c8cf54c1a)` ложен: дельта продукта
  `services/model_capacity.py` (+72/−19) и новый тест, поэтому `reuse_on_metadata` неприменим.

Следствие: нужен **один Reviewer-проход по 33 строкам на `c8cf54c1a`** (плюс запись для
`LVS-EXEC-09`). `LVS-OUT-05` (PENDING, агрегатный критерий закрытия) не закрывался — помечен как
read-only проход отдельного исполнителя.

## 5. `smart-corrective-01` (`c97c06e45`, 2.58.203 + p0-карта `8e68e48b8`, 2.58.207)

### 5.1. Найденный дефект и восстановление

105 строк основной карты ссылались на `evidence/release-train/integration-review.md` с
`artifact_sha256=11a12ab5…`, но в рабочем дереве лежал **другой документ** (1 910 B,
sha256 `0e68135e…`, «Integration Review» на кандидата `409f4e8ae`), на который не ссылается ни
одна evidence-запись. Нужный артефакт — 52 072 B «Deploy-stage approval appendix» с
`11a12ab5…` — существует в истории (`bd018e693`, `f2ad50249`), он же содержит
«DevOps may proceed with controlled deployment of exact candidate c97c06e4».

Сделано: байты `11a12ab5…` восстановлены в `integration-review.md` (sha256 совпал), а лежавший
там короткий документ сохранён отдельно как
`integration-review-2026-11-14-predeploy.md` (sha256 `0e68135e…`) — ничего не потеряно.

### 5.2. Основная карта

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/smart-corrective-01/requirements-map.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate c97c06e45cdbbf45b4c9df500e11cdb1d0486ae5 --deployed-commit c97c06e45cdbbf45b4c9df500e11cdb1d0486ae5
```
delivery_receipt_v1={"candidate": "c97c06e45cdbbf45b4c9df500e11cdb1d0486ae5", "deferred_req_ids": ["AC-01", "AC-02", "AC-03", "AC-04", "AC-05", "AC-06", "AC-07", "AC-08", "AC-09", "AC-10", "AC-11", "AC-12", "AC-13", "AC-14", "AC-15", "AC-16", "AC-17", "AC-18", "AC-21", "AC-22", "AC-23", "AC-24"], "deployed": "c97c06e45cdbbf45b4c9df500e11cdb1d0486ae5", "inputs": {"plans/features/smart-corrective-01/architecture-plan.md": "094d4ba765410746eecbd80dea7a1f25be94a127f1fdc85cee2fbd2d55b96a79", "plans/features/smart-corrective-01/evidence/checkup-label/implementation.md": "6e7a1676ca9be922b6bdf23c9ee0d62491aae7fd8fa65c2b169d3a0bd85c659a", "plans/features/smart-corrective-01/evidence/checkup-label/review-r1.md": "9aa50b38546c5c008b2be2a5587ee968ed460134d0702eaaa54c565b16c8d8dc", "plans/features/smart-corrective-01/evidence/release-train/integration-review.md": "11a12ab5a197d27ff44cf9b6fc6fd2626bc6dc9591e921cedcd8a292f26bad68", "plans/features/smart-corrective-01/evidence/release-train/merge-log-corrective.md": "36bb65c07f55eccc65970b0d289b3fb229e1ada5337fe30c30c4f036b179e50b", "plans/features/smart-corrective-01/evidence/s1s2/implementation.md": "3457121a360587c5c2b3c1eddcf99e6cda74c378f2cc3d5aafaf9d3a93a5415e", "plans/features/smart-corrective-01/evidence/s1s2/review-r1.md": "ff255a009e6cda7027b9f92eca95df2f03eb6476daaebd7ab16b96ca5bce48c3", "plans/features/smart-corrective-01/evidence/s3/implementation.md": "564e103b0a7b654022e992a260ab62624a5c0bbc5198d118d32867ea4d998eb9", "plans/features/smart-corrective-01/evidence/s3/review-r1.md": "2be25415e80793515df3e9ee8eded485f274f700c78a2e59ba2c25bf6117987b", "plans/features/smart-corrective-01/evidence/s3b/implementation.md": "04964a005723e058287471d53bc3badd4d603bf175e53b4cbba89f1915855a00", "plans/features/smart-corrective-01/evidence/s3b/review-r1.md": "adb3189ccf3f1e16fbafe70f45a3bd0ba8d30ecacb433eb9569d3ac503cd958e", "plans/features/smart-corrective-01/evidence/s4/implementation.md": "44044c117b7d52d5dd580d121aebf12468dc45e225adaf69884a243c3d032f33", "plans/features/smart-corrective-01/evidence/s4/review-r1.md": "3a3e4c995ce6d121b3f5839ee616683629fd3ba8497899b488f3a43809ad90c3", "plans/features/smart-corrective-01/evidence/s5a/implementation.md": "af78fef075552ddf2127830bc46cd9a7973bfc745680f058dd368ce776ed91e4", "plans/features/smart-corrective-01/evidence/s5a/review-r1.md": "cb7596a128a52da7dce75f9883ad2f2f0a9f13d07694d0b6c55127d53f752361", "plans/features/smart-corrective-01/evidence/s5b/implementation.md": "90ee337e570248c65f9cd0054e8f041e8e2f793dda19e43b940940ac1b8e670b", "plans/features/smart-corrective-01/evidence/s5b/review-r1.md": "99311a8547d06dd30c4ecffc249ad4e5ab66a7568e6aa294c8412ad6ad2b1ab5", "plans/features/smart-corrective-01/evidence/s5c/implementation.md": "f8f8c0ab20acfa84f4c07284fbd7e1a00fdda0ddb14c75974bbe4f9c9d4b10f4", "plans/features/smart-corrective-01/evidence/s5c/review-r1.md": "d8fcc22ea84e8c103cad1d85f67dc0bb454a993100fefee96fdcbd3cbe1a3c9d", "plans/features/smart-corrective-01/evidence/s5d/implementation.md": "64716b66e743a9db2823d3b7e07b5e0fa68b69d936fac0a9871ca951ce0d299f", "plans/features/smart-corrective-01/evidence/s5d/review-r1.md": "e4d125c04a5b47ac5bce2e2b4e07dbb255c92c3b6d4d4c612b1357c19b4de406", "plans/features/smart-corrective-01/evidence/s6-prompt-guard/implementation.md": "5cd877604f671cc50eb03f6594808fb15d5244aa8e11404fc9725d103cde834c", "plans/features/smart-corrective-01/evidence/s6-prompt-guard/review-r1.md": "244d1f0766e732a4ab62622adb214890cf80328da3b94561ed6026875773e878", "plans/features/smart-corrective-01/evidence/s6/implementation.md": "5202bab726118e14b90888d9576b9581dd28100e01af48f7048da1b3d3c37e4e", "plans/features/smart-corrective-01/evidence/s6/review-r1.md": "3bee7545007cd782184acfb903da83cdb181639ebb550d13679ba2e1152ab480", "plans/features/smart-corrective-01/investigation/production-runs-and-incidents.md": "47049fa82a39dd134a1ec70f95987250c5dd18b502b7a73666b19e3508954118", "plans/features/smart-corrective-01/investigation/raw/production-runs-and-incidents-2.58.200.txt": "cd7edfcce9ed85ff4f1b670f3e2ddc2112963db33afe0766f3fd6e60680c20b6", "plans/features/smart-corrective-01/parent-live-rows-reconciliation.md": "c9e2a6af3b95c1c95613157967dbb766ef3af2e8e770d78b89f012bba919bdab", "plans/features/smart-corrective-01/plan.md": "e875e5508d1dcd332a8897f53ba1b708555a5ad43646f8191ba3677c596d9f05", "plans/features/smart-corrective-01/queue-overlap.md": "cc65853c3a6be90bce415d95551272643b72263d226c9583120f61fa6924b7c3", "plans/features/smart-corrective-01/release-evidence/2.58.203/deploy.md": "1f6d3c9e4a404341b090c0de6d07e39742cf304197d9c8355778d7aa983afecc", "plans/features/smart-corrective-01/release-evidence/2.58.203/effective-config.txt": "b550484b524527f7005ac30241c4aa50bf0cda71cdf5389000e3b84287e420e2", "plans/features/smart-corrective-01/release-evidence/2.58.203/postdeploy-health.txt": "d68ae51c55f2d5a64e1829278af53cbc84786c77ed1e11ab198ec722bc18ed21", "plans/features/smart-corrective-01/release-evidence/2.58.203/prompt-release.md": "187c25c287f90e5c00fadf6e1c52bccf15d1328c6f85216b277fc0a63a3c0a1e", "plans/features/smart-corrective-01/release-evidence/2.58.203/provenance.txt": "45c3dc2cb950ad59eed28acf3aff721eee4dbe5f651f3414ff910e20758c6f15", "plans/features/smart-corrective-01/release-evidence/2.58.203/watchdog.md": "069f775e070bb447b20dfc1bba4d12875bb9149265eff3d47869b1eae477bb3f", "plans/features/smart-corrective-01/requirement-mapping.md": "2ff0d1a2f91d674d55bc9f4b8fa4adb59ecb2dc2d534899030e5279666abe4df", "plans/features/smart-corrective-01/requirements-map.json": "92bed44e9e6b4ed72e86e715d102aa5732879d6e3b32ef2307abf79464a3ce80", "plans/features/smart-corrective-01/slice-graph.json": "5d6730556433ccee087ac5c80e1874fb84362dfe8d636dee5b979158a8f21ec4", "plans/owner_inputs/2026-11-14-smart-corrective-01.md": "8a0239b3e307f284b5ddc5cc9faf94725e735def03db384aaaabe6e06952ae71"}, "kind": "deployment", "map": "plans/features/smart-corrective-01/requirements-map.json"}
engineering_delivery=PASS
acceptance=PENDING_FUTURE_EVIDENCE
deferred_req_ids=["AC-01", "AC-02", "AC-03", "AC-04", "AC-05", "AC-06", "AC-07", "AC-08", "AC-09", "AC-10", "AC-11", "AC-12", "AC-13", "AC-14", "AC-15", "AC-16", "AC-17", "AC-18", "AC-21", "AC-22", "AC-23", "AC-24"]
stage=delivery inventory=224 manual=232 scoped=384 errors=0
```
EXIT=0

Receipt сохранён: `evidence/gates/delivery-2.58.203-c97c06e45.txt`.
Deferred — 22 AC-строки (одобренные live-наблюдения), как и было зафиксировано.

### 5.3. P0-карта (2.58.207)

Восстановлены 6 отсутствующих артефактов из `8e68e48b8` (sha256 карта не декларировала):
`p0-2026-11-16/llm-guard-ui-e2e.json`, `p0-2026-11-16/llm-transport-slice-2.58.206.md`,
`p0-checkup/implementation.md`, `release-2.58.207/assembly.md`, `release-2.58.207/rollback.json`,
`release-2.58.207/tests-2.58.207.json`. Добавлен `delivery_evidence` →
`evidence/release-2.58.207/deploy.md` (sha256 `5269c5df871fcc97706a54064c16e0cb07ebb35dadfb0692e8ba45eeb1733273`).

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/smart-corrective-01/requirements-map-p0-2026-11-16.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate 8e68e48b8b13022e1361903701d3f1508ae2a911 --deployed-commit 8e68e48b8b13022e1361903701d3f1508ae2a911
```
engineering_delivery=FAIL
acceptance=PENDING_FUTURE_EVIDENCE
deferred_req_ids=["SC-P0-MD-01"]
FAIL: SC-P0-REP-01: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-REP-02: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-REP-03: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-REP-04: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-REP-05: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-REP-06: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-01: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-02: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-03: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-04: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-05: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-06: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-07: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-HON-08: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-MD-01: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-MD-02: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-MD-03: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-MD-04: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-MD-05: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-01: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-02: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-03: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-04: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-05: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-06: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-07: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-08: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-TR-09: missing candidate-bound independent Reviewer approval
FAIL: SC-P0-LIVE-01: no evidence bound to reviewed candidate
FAIL: SC-P0-LIVE-02: no evidence bound to reviewed candidate
FAIL: SC-P0-LIVE-03: no evidence bound to reviewed candidate
FAIL: SC-P0-LIVE-04: no evidence bound to reviewed candidate
stage=delivery inventory=42 manual=0 scoped=32 errors=32
```
EXIT=1

Остаток — **32 строки без Reviewer-одобрения**, и это неисправимо привязкой: в репозитории нет
ни одного Reviewer-артефакта по P0-коррективу. `binding-2026-11-17.md` ссылается на дельта-ревью,
но сам же фиксирует, что «отдельного файла дельта-ревью в репозитории нет»; вердикт существует
только как транскрипция в `plans/workflow_state.md` (изменяемый статусный файл), что
доказательством ревью не является. Нужен реальный Reviewer-артефакт по 32 строкам на `8e68e48b8`.

Итог по задаче: **основная карта доставлена и сертифицируема, p0-карта блокирует whole-task
receipt** — до её закрытия задача останется в `reconcile_task_ids`, это честное состояние, а не
недоделка привязки.

## 6. `vmq-memory-cognitive-research-01` — недействительная карта исправлена

Диагноз из аудита подтвердился и уточнился:

1. `source_sha256` хранился в ВЕРХНЕМ регистре → гейт видел «authoritative source changed»
   при побайтово неизменном источнике. Приведён к нижнему регистру.
2. `slice_graph_path` указывал на `plans/features/vmq-onto-01/slice-graph.json` из каталога той же
   карты → двойной путь. Кроме того, слайс `VMQ-RSR` вообще отсутствует в графе эпика, а его
   `write_scope` неизбежно пересекается с `VMQ-R` (`evidence/` целиком).
3. Строки `RSCH-01..07` лежали в `items` с не-инвентарными id → «inventoried source item gone or
   edited», 26 извлечённых пунктов источника не были замаплены.

Что сделано:
- карта перестроена: `items` = 26 инвентарных строк источника с `disposition: duplicate` и
  указателем на родительскую карту `plans/features/vmq-onto-01/requirements-map.json` (там эти
  пункты уже required; дублирующих требований не создано), `additional_requirements` = 7 строк
  `RSCH-*` с реальными якорями (`source_line` 25 / 37 / 39 и соответствующие sha256 строк);
- `candidate_commit = 4c7b549db52c345918a00046e60034d2904e80a4` (коммит, где опубликован документ
  и независимое ревью), `delivery_kind: non_deployment`, `candidate_note` с объяснением;
- evidence нормализован без изменения смысла: `type: artifact` → `inspection` (документ; исходное
  значение сохранено в `artifact_type_exact`), `verdict: APPROVED` → `Approved` (точное написание
  сохранено в `verdict_exact`), `candidate_commit` проставлен;
- создан отдельный граф `plans/features/vmq-onto-01/slice-graph-cognitive-research.json`
  (единственный узел `VMQ-RSR`, `depends_on: []`, `write_scope: ["plans/features/vmq-onto-01/evidence/mem07/"]`),
  чтобы не вводить ложное ребро зависимости и не менять граф эпика (граф эпика возвращён в
  исходное состояние, сверено: 16 узлов, `VMQ-RSR` отсутствует).

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/vmq-onto-01/requirements-map-cognitive-research-2026-11-24.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --non-deployment --candidate 4c7b549db52c345918a00046e60034d2904e80a4
```
delivery_receipt_v1={"candidate": "4c7b549db52c345918a00046e60034d2904e80a4", "deferred_req_ids": [], "deployed": null, "inputs": {"plans/features/vmq-onto-01/evidence/mem07/cognitive-memory-research.md": "a28e982121feb3db6d179839f63cc6fc221b289c10ca9352edf80763859532cf", "plans/features/vmq-onto-01/evidence/mem07/cognitive-research-review-r1.md": "f6b794d8da13f5f58e0103589e54f099e46302604eae6ab96c64729328a6cf22", "plans/features/vmq-onto-01/requirements-map-cognitive-research-2026-11-24.json": "274f615dfaa0e4bc4b68684c79a92aacc7212c614593b4ecf84d4090a06e43dc", "plans/features/vmq-onto-01/slice-graph-cognitive-research.json": "2f15ed93327f364268193ca4a4f1991f001d07824572093912c30ee59fdcf852", "plans/owner_inputs/2026-11-20-time03-natural-memory-owner-direction.md": "10cce18153d918afad7b9f69731801702b69b21165fa9b491c041bdefe0dcc7f"}, "kind": "non_deployment", "map": "plans/features/vmq-onto-01/requirements-map-cognitive-research-2026-11-24.json"}
engineering_delivery=PASS
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
stage=delivery inventory=26 manual=7 scoped=7 errors=0
```
EXIT=0

Receipt сохранён: `evidence/mem07/delivery-gate-nondeployment-2026-11-27.txt`.
`kind=non_deployment`, `deployed=null`, `deferred_req_ids=[]`.

## 7. `embed-identity-compat` — обнаружен более глубокий дефект, receipt не выдуман

При подготовке `delivery_evidence` выяснилось, что `candidate_commit`/`deployed_commit` карты
указывали на **`e4ee54f3c` = релиз 2.58.113 (2026-10-23)**, то есть на коммит, существовавший
более чем за месяц до фичи. На этот SHA были привязаны 157 evidence-записей; реальный
deployed SHA — `e3467ccb787709650af3f493a88861e60ac51684` (2.58.245, подтверждён
`evidence/release-2.58.245/deploy-2.58.245.md`, предок прод-графа `9516c9125`).

Сделано:
- верхнеуровневые `candidate_commit`/`deployed_commit` исправлены на `e3467ccb7` (факт, а не подгонка),
  добавлено поле `candidate_correction_2026_11_27` с прежним значением и объяснением;
- добавлен `delivery_evidence` → `evidence/release-2.58.245/deploy-2.58.245.md`
  (sha256 `8492bd84085301238ddbf1883a9c5c869ac534f04f3030545a50e621c8561ced`) с честной формулировкой, что смена модели не выполнялась
  (`plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md:55`);
- `MODEL-SWAP-01..05` не закрывались (5 `READY_FOR_LIVE`), статусы строк не менялись.

$ python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/embed-identity-compat/requirements-map.json --stage delivery --repo C:\Code\Python\adminbot --strict-evidence --candidate e3467ccb787709650af3f493a88861e60ac51684 --deployed-commit e3467ccb787709650af3f493a88861e60ac51684
```
engineering_delivery=FAIL
acceptance=RUN_RELEASE_GATE
deferred_req_ids=[]
FAIL: IDENT-02: no evidence bound to reviewed candidate
FAIL: IDENT-03: no evidence bound to reviewed candidate
FAIL: CANARY-03: no evidence bound to reviewed candidate
FAIL: CANARY-04: no evidence bound to reviewed candidate
FAIL: CANARY-05: no evidence bound to reviewed candidate
FAIL: CANARY-06: no evidence bound to reviewed candidate
FAIL: CANARY-07: no evidence bound to reviewed candidate
FAIL: CANARY-08: no evidence bound to reviewed candidate
FAIL: DEC-01: no evidence bound to reviewed candidate
FAIL: DEC-02: no evidence bound to reviewed candidate
FAIL: DEC-03: no evidence bound to reviewed candidate
FAIL: DEC-04: no evidence bound to reviewed candidate
FAIL: DEC-05: no evidence bound to reviewed candidate
FAIL: DEC-06: no evidence bound to reviewed candidate
FAIL: DEC-07: no evidence bound to reviewed candidate
FAIL: DEC-08: no evidence bound to reviewed candidate
FAIL: DEC-09: no evidence bound to reviewed candidate
FAIL: DEC-10: no evidence bound to reviewed candidate
FAIL: DEC-11: no evidence bound to reviewed candidate
FAIL: DEC-12: no evidence bound to reviewed candidate
FAIL: DEC-13: no evidence bound to reviewed candidate
FAIL: DEC-14: no evidence bound to reviewed candidate
FAIL: DEC-15: no evidence bound to reviewed candidate
FAIL: INT-02: no evidence bound to reviewed candidate
FAIL: INT-03: no evidence bound to reviewed candidate
FAIL: INT-04: no evidence bound to reviewed candidate
FAIL: INT-05: no evidence bound to reviewed candidate
FAIL: ACC-01: no evidence bound to reviewed candidate
FAIL: ACC-02: no evidence bound to reviewed candidate
FAIL: ACC-03: no evidence bound to reviewed candidate
FAIL: ACC-04: no evidence bound to reviewed candidate
FAIL: ACC-05: no evidence bound to reviewed candidate
FAIL: ACC-06: no evidence bound to reviewed candidate
FAIL: ACC-07: no evidence bound to reviewed candidate
FAIL: ACC-08: no evidence bound to reviewed candidate
FAIL: ACC-09: no evidence bound to reviewed candidate
FAIL: ACC-10: no evidence bound to reviewed candidate
FAIL: IDENT-01: no evidence bound to reviewed candidate
FAIL: IDENT-04: no evidence bound to reviewed candidate
FAIL: IDENT-05: no evidence bound to reviewed candidate
FAIL: IDENT-06: no evidence bound to reviewed candidate
FAIL: IDENT-07: no evidence bound to reviewed candidate
FAIL: CANARY-01: no evidence bound to reviewed candidate
FAIL: CANARY-02: no evidence bound to reviewed candidate
FAIL: CANARY-09: no evidence bound to reviewed candidate
FAIL: CANARY-10: no evidence bound to reviewed candidate
FAIL: INT-01: no evidence bound to reviewed candidate
FAIL: INT-06: no evidence bound to reviewed candidate
FAIL: ACC-11: no evidence bound to reviewed candidate
FAIL: ACC-12: no evidence bound to reviewed candidate
... and 21 more
stage=delivery inventory=43 manual=41 scoped=71 errors=71
```
EXIT=1

То есть карта теперь говорит правду и показывает масштаб: **157 evidence-записей привязаны к
чужому SHA**, и receipt невозможен без перепривязки/повторного ревью. Это существенно больше,
чем «40 строк без Reviewer» из первичного аудита; первичная оценка была занижена, потому что
гейт сообщал только об отсутствии approval.

Рекомендация Orchestrator (в реестре **не применено**):

- `embed-identity-compat` нельзя переводить в `delivered_awaiting_evidence` сейчас;
- `MODEL-SWAP-03/04/05` требуют решения владельца о реальной смене модели либо переклассификации
  в nonblocking future observation (owner input 2026-11-24 §2, стр. 55 — массовая перестройка
  сейчас запрещена);
- после перепривязки evidence и одного Reviewer-прохода задачу можно запарковать каноническим
  `delivered_awaiting_evidence`, но не раньше.

## 8. `HC-ACC-NO-OBJECTIVITY` / `HC-ACC-FREE-SPEECH` — статус не менялся

Обе строки оставлены `REVIEW` (их прогоняет отдельный исполнитель). В карту добавлено поле
`live_harness_2026_11_27` с точной инструкцией:

- ветка `p0/hc-accept` tip `f0406347a`; инструмент `tools/p0_hc_acceptance.py`;
  smoke `tests/test_p0_hc_acceptance.py` (15 passed); описание `evidence/accept/harness-round1.md`;
- команда: `py tools/p0_hc_acceptance.py --code-root <baseline 1b7d43333 / 2.58.225>
  --code-root <candidate 1cc019ad5 / 2.58.226> --snapshot <read-only snapshot 2.58.225.db>
  --effective-config <effective-config.json> --as-of 2026-11-20T15:14:26Z --chat-id -1002661910336
  --tz Asia/Yekaterinburg --scenario-set all --out <dir>`;
- по умолчанию `--llm stub` (без сети), снимок `?mode=ro&immutable=1` + `PRAGMA query_only=ON`,
  sha256 до/после совпадает.

Гейт после аннотации не изменился: те же 4 строки REVIEW (см. §3).

## 9. Сводка

| Пункт | Результат гейта | Что осталось |
|---|---|---|
| 1. voice-transcription-recovery-01 | **PASS** + receipt | только решение Orchestrator о записи `delivery_gate_ref`/`execution_state` |
| 2.1. p0-embed-503-failover (осн. карта) | FAIL, errors=1 | Reviewer-артефакт по `E503-REPORT-01` |
| 2.2. p0-embed-503-failover-postdeploy | **PASS** + receipt | — |
| 3. p0-history-coverage-temporal-egress-01 | FAIL, errors=4 | 4 строки REVIEW (у отдельного исполнителя) |
| 4. llm-vision-scheduler-p0 | FAIL, errors=35 | Reviewer-проход по 33 строкам + `LVS-EXEC-09`; `LVS-OUT-05` (отдельный проход) |
| 5.2. smart-corrective-01 (осн. карта) | **PASS** + receipt | p0-карта блокирует whole-task |
| 5.3. smart-corrective-01 (p0-карта) | FAIL, errors=32 | реальный Reviewer-артефакт по 32 строкам |
| 6. vmq-memory-cognitive-research-01 | **PASS** + receipt (non-deployment) | — |
| 7. embed-identity-compat | FAIL, errors=71 | 157 stale-привязок + решение владельца по MODEL-SWAP |
| 8. HC-ACC-* (2 строки) | без изменений | прогон отдельным исполнителем |

**PASS сейчас: 4 карты** — `voice`, `p0-embed-503-failover-postdeploy`, `smart-corrective-01` (основная),
`vmq-memory-cognitive-research-01`.

**Сертифицируемо как задачи (проверено симуляцией реестра, временный файл удалён): 3**
`voice-transcription-recovery-01`, `p0-embed-503-failover-postdeploy`,
`vmq-memory-cognitive-research-01`; `deferred` — 1 (voice). Симуляция дала
`engineering_delivery 3/61`, `reconcile 21` (было 24), `queue_registration_complete=true`.
`smart-corrective-01` в симуляции **не** сертифицировался, как и ожидалось: receipt есть только
по основной карте, а whole-task требует прохождения всех карт.

Остаток по 24 задачам аудита: 21 в `reconcile`, из них 9 сдвинуты этим проходом (доказательства
добавлены/исправлены), 5 упираются в отсутствующий Reviewer-артефакт (`embed230` 1 строка,
`lvs` 34 строки, `sc-p0` 32 строки, `p0-hc` 4 строки — у отдельного исполнителя, `embed-id` весь
набор), остальные — карты без deploy-evidence, где receipt по-прежнему физически не строится.

## 10. Рекомендуемые изменения реестра (не применены)

| Задача | Предлагаемое изменение |
|---|---|
| `voice-transcription-recovery-01` | `execution_state: delivered_awaiting_evidence`; `delivery_gate_ref` → `…/release-2.58.216/delivery-gate-2.58.216.txt`; `deferred_req_ids: ["VT-AMEND-INCOMING-UPDATE"]` (статус `WAITING_EXTERNAL` уже стоит) |
| `p0-embed-503-failover-postdeploy` | `delivery_gate_ref` → `…/release-2.58.231/delivery-gate-2.58.231.txt`; `deferred_req_ids: []` |
| `vmq-memory-cognitive-research-01` | `delivery_gate_ref` → `…/evidence/mem07/delivery-gate-nondeployment-2026-11-27.txt`; `deferred_req_ids: []` |
| `smart-corrective-01` | оставить `WAITING_EXTERNAL` без `delivered_awaiting_evidence` до закрытия p0-карты; сохранить référence на новый receipt основной карты как частичный результат |
| `embed-identity-compat` | **не** парковать: сначала перепривязка 157 evidence-записей и Reviewer-проход; отдельно — решение владельца по MODEL-SWAP-03/04/05 |

`queue_position` не предлагаются к изменению: на момент записи журнала реестр уже пересчитан
другим актором (см. §11), и приоритеты — зона Orchestrator.

## 11. Изменённые файлы и замечания

Изменены/созданы (все — карты и evidence, продуктовый код не тронут):

1. `plans/features/voice-transcription-recovery-01/evidence/release-2.58.216/delivery-gate-2.58.216.txt` (переписан в формат receipt)
2. `…/release-2.58.216/delivery-gate-2.58.216-history.txt` (создан; прежний файл байт-в-байт)
3. `plans/features/p0-embed-503-failover/requirements-map.json` (delivery_evidence)
4. `plans/features/p0-embed-503-failover/requirements-map-postdeploy.json` (PD-NODUP-01 → неизменяемый артефакт; current_state)
5. `plans/features/p0-embed-503-failover/evidence/release-2.58.231/delivery-gate-2.58.231.txt` (создан)
6. `plans/features/p0-history-coverage-temporal-egress/requirements-map.json` (delivery_evidence; 2 аннотации harness)
7. `…/evidence/cov/implementation.md`, `…/cov/root-cause-trace.md`, `…/cov/tests.json`,
   `…/egress/c1-implementation.md`, `…/egress/c2-implementation.md`, `…/egress/c2-payload-proof.txt`,
   `…/time/implementation.md`, `…/time/metadata-matrix.md`, `…/time/tests.json`,
   `…/time/payloads/writer-payload.json`, `…/time/payloads/writer-payload.sha256` (восстановлены из `1cc019ad5`)
8. `plans/features/llm-vision-scheduler-p0/requirements-map.json` (delivery_evidence)
9. `plans/features/smart-corrective-01/evidence/release-train/integration-review.md` (восстановлен `11a12ab5…`)
10. `…/release-train/integration-review-2026-11-14-predeploy.md` (создан; сохранён прежний короткий документ)
11. `…/evidence/p0-2026-11-16/llm-guard-ui-e2e.json`, `…/p0-2026-11-16/llm-transport-slice-2.58.206.md`,
    `…/p0-checkup/implementation.md`, `…/release-2.58.207/assembly.md`, `…/release-2.58.207/rollback.json`,
    `…/release-2.58.207/tests-2.58.207.json` (восстановлены из `8e68e48b8`)
12. `plans/features/smart-corrective-01/requirements-map-p0-2026-11-16.json` (delivery_evidence)
13. `plans/features/smart-corrective-01/evidence/gates/delivery-2.58.203-c97c06e45.txt` (создан)
14. `plans/features/vmq-onto-01/requirements-map-cognitive-research-2026-11-24.json` (перестройка инвентаря, candidate, delivery_kind, нормализация evidence)
15. `plans/features/vmq-onto-01/slice-graph-cognitive-research.json` (создан)
16. `plans/features/vmq-onto-01/evidence/mem07/delivery-gate-nondeployment-2026-11-27.txt` (создан)
17. `plans/features/embed-identity-compat/requirements-map.json` (исправление candidate/deployed + delivery_evidence + запись о дефекте)

**Конкурентная активность (не моя).** В ходе работы другой актор изменил
`plans/progress_scope.json` (mtime 20:20:36; пересчёт `queue_position` с записью `queue_history`
по задачам voice 49→9, smart-corrective 51→11, vmq-memory 45→47, p0-embed-postdeploy 48→49) и
`plans/workflow_state.md` (20:35). Также появились не мои файлы
(`p0-history-coverage-temporal-egress/evidence/accept-live-2026-11-27/`,
`fc-trust-01/evidence/fct-s3-*.md`, `mod-acl-ux-01/evidence/acceptance-2026-11-27/`).
Эти файлы я не трогал; выводы §9 получены на текущем состоянии репозитория после этих изменений.

Проверка, что структура карт не сломана: `--stage plan --strict-evidence` по всем 9 затронутым
картам — `errors=0` (voice, p0-hc, lvs, embed230, embed231, sc-main, sc-p0, vmq-cog, embed-id).
