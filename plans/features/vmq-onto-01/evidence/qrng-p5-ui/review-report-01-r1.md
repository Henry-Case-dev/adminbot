# Review QAN-REC-REPORT-01 r1 — отчёт владельцу §14 (2.58.217)

```json
{
  "verdict": "APPROVED",
  "row": "QAN-REC-REPORT-01",
  "slice": "VMQ-R",
  "map": "plans/features/vmq-onto-01/requirements-map-qrng-recovery-2026-11-17.json",
  "candidate_deployed": "f68e7631dede326995b985bf8c3849d62def1bcb",
  "version": "2.58.217",
  "reviewer_mode": "independent, read-only",
  "artifact": "plans/features/vmq-onto-01/evidence/qrng-recovery/release-2.58.217/owner-report-2.58.217.md",
  "sha256_expected": "ce224bf8023e48beb01d019ca11eb559fdea623932d0f42f507ab6f8183d33c0",
  "sha256_observed": "ce224bf8023e48beb01d019ca11eb559fdea623932d0f42f507ab6f8183d33c0",
  "sha_match": true,
  "points_required": 10,
  "points_present": 10,
  "points_consistent_with_evidence": 10,
  "lizaonair_backend_proof": true,
  "lizaonair_frontend_proof": true,
  "secrets_found": false,
  "fabricated_production_claims": false,
  "blocking_findings": [],
  "nonblocking_findings": ["N1", "N2", "N3", "N4"]
}
```

**Приёмка (цитата из карты):** «Владельцу предоставлен короткий отчёт по десяти пунктам §14 (пропущенные требования, сохранённое, устройство выбора/fallback, состояние IBM/ANU/LfDR, проверенные подключения, расположение ключей, проверка пути ключа, найденные проблемы key delivery/RBAC, подтверждённое в production, внешние неподтверждённые проверки) с отдельным подтверждением, что Lizaonair исключён из backend и frontend.»

## Что проверено независимо

- Файл отчёта, его sha256, карта (строка `QAN-REC-REPORT-01`, 10 source-строк §14) и `deploy-2.58.217.md`.
- Фактическое дерево деплоя `f68e7631d` через `git cat-file`/`git grep` (без checkout): `services/mca_random_source.py`, `services/param_catalog.py`, `services/chat_keys.py`, `services/debug_config.py`, `web/app.js`, `web/index.html`, `tests/test_qrng_p3_selector.py`, `tests/js/qrng_p4_random_ui_test.js`.
- Исполняемый зонд: blob `services/mca_random_source.py` из `f68e7631d` извлечён во временный каталог и импортирован, вызваны `canonical_provider_id` / `normalize_fallback_order` / `entropy_class_for`.

## Таблица десяти пунктов §14

| # | Пункт | Есть? | Согласован с deploy-2.58.217.md? | Доказательство |
|---|---|---|---|---|
| 1 | Пропущенные требования QRNG | Да, п.1 (содержательно) | Да, границы до релиза согласуются | До релиза в `5046090c7` нет `PROVIDER_IDS`/`QRNG_PROVIDERS`/`lfdr` в `services/`/`web/` (git grep, 0 совпадений); аудит `prod-state-2026-11-17.md` существует |
| 2 | Что сохранено | Да, п.2 | Да | Deploy §5: `bot_settings`/`prompt_*`/`chat_profiles` md5 UNCHANGED, PRNG `true`, таймауты 180/360, 1 ANU-ключ не перезаписан; §6: 7 legacy-партий ANU, reserve 635 |
| 3 | Выбор провайдеров и fallback | Да, п.3 | Да | Deploy §6 дословно: реестр 3 id, `primary_provider=ibm_quantum` (raw пуст, `absent`), `effective_provider=anu`, `fallback_order=["anu","lfdr"]`, `effective_order=["ibm_quantum","anu","lfdr"]`, чат-scope → 422 без persist |
| 4 | IBM / ANU / LfDR / Lizaonair | Да, п.4 + отдельный абзац | Да | Deploy §6: IBM `provider_unconfigured`, 0 job'ов; ANU `active`; LfDR GET 200/`length=2`/560 мс. Кнопка LfDR-проверки выключена: `web/app.js` `canCheck: id === 'anu' && this.isGlobalAdmin` + честный `checkReason` для `lfdr`; F-04 в `delta-review-r1.md` §183 |
| 5 | Какие подключения проверены | Да, п.5 | Да | Deploy §6/§10: LfDR live GET; ANU без нового HTTP; IBM только отсутствие подключения |
| 6 | Где ключи и настройки | Да, п.6 | Да | 9 констант `keys.random_*` в `services/mca_random_source.py` (`SETTING_KEY…SETTING_PROVIDER_INFO`); маска `{configured,last4}` — `services/chat_keys.py:80`, `services/debug_config.py:184`; `llm_no_random_keys=true` — deploy §7 |
| 7 | Проверен ли полный путь ключа | Да, п.7, честно | Да | Deploy не содержит live end-to-end по ключу; отчёт прямо оставляет KEY-01 postdeploy-ожиданием (не VERIFIED) |
| 8 | Проблемы key delivery / RBAC | Да, п.8 | Да | Deploy §6/§10: draft-check `deposited=false` только код/тест, live не запускался; cooldown live не проверялся; F-01 — deploy шапка и `delta-review-r1.md`; backlog `BL-QRNG-ACTIVATION-RESERVE` — `plans/backlog.md:684` (текущий master) |
| 9 | Подтверждено в production | Да, п.9 | Да | Deploy §1–§7: `verified_deployed`, schema 48, 2 nullable-колонки, NRestarts 0, reserve 635, 7 партий с fingerprint/NULL=0, чат 422, 0 IBM-job'ов, UI 35/35 на exact deployed bytes, mobile 390/320, page errors 0; инцидент `umask 027`/откат — §2/§10, подан как процедурный |
| 10 | Внешне неподтверждённое | Да, п.10 | Да (с оговоркой N1) | Deploy §10: IBM IAM/CRN/QPU/job, живой ANU-запрос, реальный TMA-клиент, live draft-check/cooldown, повторный рестарт no-op не наблюдался |
| — | Отдельное подтверждение исключения Lizaonair | Да, п.4 и финальный абзац | Да | См. раздел ниже |

## Lizaonair: backend и frontend в дереве `f68e7631d`

**Backend.**
- `services/mca_random_source.py:202-205` — `PROVIDER_ID_IBM/ANU/LFDR` и `PROVIDER_IDS = (ibm_quantum, anu, lfdr)`; `:225` `PROVIDERS` ровно 3 записи; `:240` `_PROVIDER_ALIASES` без lizaonair; `:307` `canonical_provider_id` возвращает `""` для неизвестного.
- `services/param_catalog.py:3912` — `select_options=("ibm_quantum","anu","lfdr")`; `:4960` — ошибка «неизвестный провайдер», путь сохранения → 422.
- Тест дерева: `tests/test_qrng_p3_selector.py` — `validate_value_rule(PRIMARY,"lizaonair")` даёт ошибку, `POST /api/config` с `"lizaonair"` → 422 (`test_global_unknown_provider_is_422`), порядок `["lizaonair"]` → 422.
- Исполняемый зонд на blob из `f68e7631d`: `PROVIDER_IDS=('ibm_quantum','anu','lfdr')`, `canonical_provider_id('lizaonair')=''`, `('LIZAONAIR')=''`, `entropy_class_for('lizaonair')=None`, `normalize_fallback_order(['lizaonair','anu'])=['anu']`, `'lizaonair' in PROVIDERS=False`.
- В blob'ах `mca_random_source.py`/`status_service`/`routes` нет отправной точки lizaonair; единственное упоминание в backend — комментарий `services/param_catalog.py:4919` («Lizaonair-класс»), не id/адаптер/ветка.

**Frontend.**
- `web/app.js:89` — закрытый список `QRNG_PROVIDERS = ['ibm_quantum','anu','lfdr']`; `web/index.html:7301` — карточки по этим id.
- В blob'ах `web/app.js` и `web/index.html` из `f68e7631d`: `lizaonair` = **0** вхождений.
- Связь с реально отданным ассетом: sha256 `web/app.js` из дерева = `94901feb2f289231b84cf59d0c7ff1fac63af33726ed741d89e18bf37bca2e9f` — совпадает с серверным байтом в deploy §7; тест `tests/js/qrng_p4_random_ui_test.js:262-263` утверждает отсутствие lizaonair в бандле, e2e — `lizaonair_absent=true`.

**Вывод:** заявление отчёта «исключён из backend и frontend» кодом подтверждено; формулировка «0 вхождений в DTO/бандле/HTML» точна (комментарий в каталоге не относится к DTO/бандлу/HTML).

## sha256

| Проверка | Значение |
|---|---|
| Ожидаемый (карта, evidence[0].artifact_sha256) | `ce224bf8023e48beb01d019ca11eb559fdea623932d0f42f507ab6f8183d33c0` |
| Фактический файла | `ce224bf8023e48beb01d019ca11eb559fdea623932d0f42f507ab6f8183d33c0` |
| Итог | MATCH |

## Секреты и фабрикации

- Скан отчёта: 0 совпадений по шаблонам `…{32,}`, `sk-`, `api_key=`, `token=`, `password=`, `BEGIN … PRIVATE`; 40/64-hex токенов нет (SHA приведены сокращённо).
- Production-утверждения п.9 сопоставлены с deploy §1–§7 поимённо; расхождений не найдено. Неподтверждённое явно помечено неподтверждённым (п.7, п.10).

## Неблокирующие замечания

- **N1.** Шапка отчёта называет `deploy-2.58.217.md` единственным источником фактов, но ссылки на F-04 (п.4) и F-01/backlog (п.8) приходят из `delta-review-r1.md` и `plans/backlog.md`; формулировка п.10 про «полный аудит каналов утечки (environment-источники, exception traces, тексты ошибок провайдеров)» дословно отсутствует в §10 deploy и в `limitations.md`. Это более консервативное перечисление непроверенного (не фабрикация), но шапку стоит уточнить: «deploy §1–§10 + delta-review/backlog для F-01/F-04».
- **N2.** «POST с `lizaonair` отклоняется 422» подтверждено кодом и тестом дерева; живой POST именно с `lizaonair` в §6 не наблюдался (live 422 — для chat-scope). Точнее пометить «по коду/тесту».
- **N3.** П.9 `reserve_remaining=635` соответствует §6; стартовый лог §4 показывает `remaining=636` (до первого draw). Не противоречие, но для владельца лучше не смешивать эти числа.
- **N4.** `BL-QRNG-ACTIVATION-RESERVE` есть в `plans/backlog.md:684` текущего master; в дереве `f68e7631d` записи бэклога нет (добавлена позже). Ссылка отчёта корректна для текущего состояния проекта, не для дерева деплоя.

## Вердикт

**APPROVED.** Приёмка `QAN-REC-REPORT-01` выполнена: короткий отчёт владельцу существует, содержит все десять пунктов §14 содержательно и согласованно с deploy-evidence, включает отдельное подтверждение исключения Lizaonair, подтверждённое фактическим кодом backend и frontend на `f68e7631d`; sha256 совпал; секретов и фабрикованных production-утверждений нет. Блокирующих находок 0; N1–N4 не влияют на приёмку и остаются необязательными улучшениями.