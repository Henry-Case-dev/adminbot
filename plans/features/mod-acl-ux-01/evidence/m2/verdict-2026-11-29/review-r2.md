# Independent review r2 (targeted re-review of F1/F2) — MOD-ACL M2 verdict

Дата: 2026-11-29. Reviewer: independent (subagent). Кандидат: `4d600f0dbac91a31e378ddf8d90a73ec07caf8d2`
(parent `2799864cd`; продукт/база `8daef97c86307327d93a932de9cb2e6f11f1dbb2`, 2.58.275).
`git diff --quiet 8daef97c8 HEAD -- web services` → exit 0; worktree чист. Изменены только
`tools/ui_acl_m2_race_e2e.py` и evidence; продукт не тронут.

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

F1 (слепой E2E) закрыт: оракул теперь различает исправный и сломанный гвард, причём
решает не выборка, а событийные метрики (`configVersion`/`applied`/итоговое состояние).
F2 закрыт по факту; остаётся одна неточность формулировки (N1) без влияния на приёмку.

## F1 — закрыт. Независимые прогоны и мутации

| Проверка (мои прогоны) | Результат |
|---|---|
| `python tools/ui_acl_m2_race_e2e.py --out <scratch>` (3 прогона) | **PASS** ×3: order C→B(403)→A, `configVersion 1→2`, applied=1, rejected=2, epoch 0→3, итог C (`value=false`, title C, `10:00Z`), late=0 |
| `--mutate-scope-guard` (4 прогона) | **FAIL** ×4: `configVersion 1→3`, applied=2, итог A (`value=true`, title A, `09:00Z`), `final_state_matches_new=false` |
| **Своя мутация на диске** (scratch-копия `web/`+`tools/`, `return epoch === this.scopeEpoch;` → `return true;`, флаг не используется) | **FAIL**: applied=2, version 3, итог A, late=45 |
| **Своя мутация catch-гварда** `loadConfig` (только ошибка, success-гвард жив) | **FAIL**: `configErrorStatus=403`, баннер в новом чате, `final_state_matches_new=false` |

Порядок доставки детерминирован событиями (`asyncio.Event`), а не `sleep`:
`response_order` = NEW 200 → MID 403 → SLOW 200; старые ответы ждут доставки нового и
приходят после него. `late_overwrites` больше не единственный оракул. Мутация
`return true` в памяти сервера (`--mutate-scope-guard`) не меняет байты `web/app.js`;
моя дисковая мутация в scratch подтверждает тот же FAIL без опоры на флаг.

Ключевые метрики стабильны: исправный — `configVersion +1 / applied 1 / итог C`;
сломанный — `+2 / applied 2 / итог A`, независимо от сэмплинга.

## Findings

### N1 (non-blocking, точность формулировки) — `late_overwrites` не является стабильной подписью мутации
В одном из моих мутационных прогонов весь переход C→403→A уложился между тиками 5 мс:
`late_overwrites=0`, при этом E2E корректно **FAIL** по `applied=2`, `итог A`,
`final_state_matches_new=false`. В остальных прогонах late = 45–52 (артефакт кандидата: 52).
Следствие: `index.md` §2/§4 («late overwrites = 52») описывает конкретный прогон, а не
инвариант; фразу «мутация → late>0» нельзя считать обязательной. На приёмку не влияет:
PASS требует `late_overwrites == 0`, а FAIL обеспечивают событийные метрики. Рекомендация:
в §2/§4 назвать решающими `applied`/`final_state`, а `late_overwrites` — вспомогательным.

### N2 (non-blocking, семантика) — `rejected` производный, а не измеренный
`rejected = switch_answers - applied`; при мутации он равен 1 только потому, что 403 не
инкрементит `configVersion`, хотя гвард не отклонил ни одного ответа. В отчёте это
подписано как «производный счётчик» — приемлемо; опираться на него как на отдельное
доказательство отклонения не следует (им не является).

### F2 — закрыт
Docstring инструмента и `index.md` §1–§4 соответствуют коду и прогонам: порядок
C→B(403)→A, событийный оракул, in-memory мутация, артефакты и SHA-256 совпадают с
файлами (проверил все 10 хешей и размеры). Прежнее неверное утверждение «A отвечает
позже C» удалено; `review-r1.md` приложен без изменений (UTF-8, содержимое r1 цело).

### F3/F4/F5/F6
* F3: `MAC-S10-20` — тест валиден, но условие карты («реальное событие») не выполнено;
  `index.md` §2/§5/§6 корректно оставляет **PENDING**.
* F4: JS-тест не подключён к раннеру — отмечено в §5.6, соответствует
  предсуществующему F-BAR-05; non-blocking.
* F5: `runs/node-scope-race.txt` — UTF-8 без BOM, маркер
  `MOD-ACL-UX-M2-SCOPE-RACE-OK — 29 проверок` читается. Закрыт.
* F6 (N1 из r1): evidence на продуктовой ветке, merge в planning line и согласование
  `expected_evidence` путей — отмечено в §5.1; non-blocking для тестового инкремента.

## Прогоны (самостоятельно)

| Команда | Результат |
|---|---|
| `node tests/js/mod_acl_ux_m2_scope_race_test.js` | 29 проверок, exit 0 |
| `MOD_ACL_M2_MUTATE_SCOPE_GUARD=1 node …` | RED: поздний B применён (`configVersion: 2`, карточки B) |
| `pytest tests/test_mod_acl_ux_m2_inflight.py -q` | 6 passed |
| `node tests/js/mod_acl_ux_m4_catalog_test.js` | 207 проверок |
| `pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q` | 30 passed |
| Продуктовый дифф / worktree | `8daef97c8..HEAD -- web services` = 0; чисто |

## Рекомендация по статусам (карту не правил)

| Строка | Рекомендация |
|---|---|
| MAC-S10-04 | **VERIFIED** — условие карты («явная строка вердикта ревьюера на этот E2E») выполнено: E2E исполняет точные байты кандидата в реальном Chromium, порядок поздних ответов детерминирован, мутация гварда даёт FAIL, исправный код — PASS; независимо есть node-юнит (29) с мутационным RED. Не прод-наблюдение |
| MAC-S10-20 | **PENDING** — условие «реальное событие» не выполнено; тест подтверждён |
| MAC-M2-01 | **PENDING** — M2 = 49 строк (37 items + 12 additional) = 39 VERIFIED / 10 PENDING, 7 live-required открыты |

## Ограничения

E2E — не прод-наблюдение: локальный сервер, `/api/*` перехвачены, без Telegram-клиента и
сетевого джиттера; побайтовый хеш прод-`app.js` не снимался. Продуктовый UI не менялся →
пара Playwright + Browser Use для визуальных изменений не применяется. Деплой не
выполнялся и не заявляется. Все мутации — только в scratch-копиях; репозиторий чист,
временные артефакты удалены.
