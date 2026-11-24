# UR-C — следующий bounded кластер после UR-13 (решение PM, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 14:00 +12:00 (2026-11-24 02:00Z).
Режим: read-only инспекция карты и кода `1851389d5` + запись планировочных документов.
Продукт/тесты не менялись. Deploy/SSH/LLM/прод не вызывались. QRNG UI-07 идёт в web-ветке —
не трогался.

Вход: UR-13 bound `dbede0c86`; UR main `fix/ur-c-2-context-selection` ff → `1851389d5`; карта
262 = 186 V / 76 P; UR-C 66 = 43 V / 23 P; PARTIAL 4 (`UR-12.1`, `UR-13`, `UR-13.8`,
`UR-BAN-03`).

```json
{
  "decision": "ur_23_self_repeat_ledger",
  "recorded_at": "2026-11-24",
  "slice": "UR-C",
  "cluster": "UR-23",
  "title": "self-repeat/ledger authority — 23.6 + umbrella 23.8 proof",
  "rows": ["UR-23.6", "UR-23.8"],
  "base_required": "1851389d5 (UR main после ff)",
  "dispatch_timing": "now; one writer на UR-ветке; QRNG UI-07 в web-ветке не пересекается",
  "product_change_expected": "none; при доказанном дефекте — style_policy/prompt_registry/ledger read-path",
  "architect_required": false,
  "counts_unchanged": {"total": 262, "VERIFIED": 186, "PENDING": 76,
                       "ur_c_verified": 43, "ur_c_pending": 23},
  "rows_expected_after_success": {"total": 262, "VERIFIED": 188, "PENDING": 74,
                                   "ur_c_verified": 45, "ur_c_pending": 21},
  "new_gates": 0,
  "whole_ur_c": false
}
```

## 1. Почему UR-23 и почему сейчас

Оставшиеся 23 P: `UR-21.*` (14) + `UR-12.1/12.4` (2) — UI/web (ждёт QRNG UI-07);
`UR-13/13.8/BAN-03` (3) — PARTIAL, требуют real retrieve/scale/PG (отдельный follow-up);
`UR-RES-03`/`UR-09.9` (2) — trace-видимость лимитов не подтверждена; `UR-23.6`/`23.8` (2).

UR-23 — единственный оставшийся не-UI блок, где **основа уже VERIFIED**: `UR-23.1` (ledger
источник истины), `23.2` (read-path chronology/speaker), `23.3` (reply-граф и «вчера ты
сказал»), `23.4` (полнота send-paths), `23.5` (authority bot_statement ≠ world fact), `23.7`
(scoped/старые записи), `UR-09.5` (self-output как факт диалога). Осталось: `23.6` (самоповтор
по смыслу) и umbrella `23.8`.

## 2. Строки и acceptance

| Строка | Сценарий | Наблюдаемо |
|---|---|---|
| `UR-23.6` | Повтор/цитата/имитация | Повторный ответ допустим при изменившемся контексте; зацикливание на старой шутке подавляется (`style_policy.detect_repetition`/repair); цитата своих слов по прямой просьбе разрешена; директивы «подражай себе/стилю» в активных промптах нет |
| `UR-23.8` | Umbrella-приёмка UR-23 | Собственный ответ после TTL извлекается из ledger (read-path, не кэш); вчерашняя цитата верна по дате/адресату; Summary/Initiative не выпадают из истории; старый самообман не становится фактом (authority); новых style-anchor циклов нет |

**Границы:** «после TTL» проверяется существующим ledger read-path (не новая TTL-логика);
если для 23.8 нужен новый ledger-контракт/схема — stop, не выдумывать. Live/прод-поведение не
заявляется; proof — preprod.

## 3. Write scope

- **Новый тест:** `tests/test_ur_23_self_repeat.py` — repetition/loop/quote cases, ledger
  TTL/date/addressee, summary/initiative inclusion, authority.
- Переиспользовать существующие `tests/test_soul1_style_repetition.py`,
  `test_ur_bot_output_history.py`, `test_history_isolation.py`, `test_ur_b_*` — не дублировать.
- **Условный фикс:** `services/style_policy.py` (repetition/repair), `services/prompt_registry.py`
  (удаление imitate-директивы, если ещё есть), `services/bot_output_ledger.py` только read-path.
- **Нельзя:** DDL/схема/миграции, `web/**`, `param_catalog.py`, `mca_random_source.py`,
  `requirements.txt`, промпты-ослабления/пороги, второй allocator; `progress_scope.json`,
  `workflow_state.md`.

## 4. Зависимости и serialization

- `UR-23.1-23.5/23.7` VERIFIED; `UR-09.5` VERIFIED. Новых контрактов нет; Architect не нужен.
- **QRNG UI-07** (`web/app.js`, `index.html`) — другой worktree, пересечения нет.
- UR main уже на `1851389d5`; UR-23 — один writer на этой линии (или отдельный worktree от
  `1851389d5`, затем ff). Planning-файлы — один writer.
- **UR-21 UI** (14 строк) + `UR-12.1/12.4` ждут освобождения `web/app.js` после QRNG UI-07;
  их scope: `UR-21.02–21.18` + UI-часть 12.1/12.4, Playwright/BU visual gate, backend не менять.

## 5. Риски

| Риск | Мера |
|---|---|
| «Зацикливание» определяется только точным повтором | Проверять semantic/local-context кейсы; не расширять бесконечно (finite acceptance) |
| 23.8 umbrella собирается из старых доказательств | Явно ссылаться на VERIFIED 23.1-23.5/23.7/09.5, не переоткрывать |
| TTL-семантика требует новой схемы | Только существующий ledger read-path; иначе stop/PARTIAL |
| Ослабление assertions ради зелёного | Запрещено; при дефекте — минимальный фикс style_policy |
| Пересечение с QRNG UI-07 | web не трогать; один writer на UR-ветке |

## 6. RFL / блокеры

- Блокеров нет; при ledger-контракте — stop.
- RFL: `UR13-R5-NB-01..04`, `UR12-R1-NB-01..03`, `UR11*`, `UR10-R1-NB-01..04`,
  `URC2B-R2-NB-02/03`, `URC3-*` — без изменений.
- Release-гейт остаётся красным: 21 PENDING UR-C после успеха + dependency UR-A.
- Новых гейтов/очередей/owner QA нет; whole UR-C не закрывается.

## 7. Builder prompt (черновик)

> Роль: Builder. UR-23 **self-repeat/ledger**: строки `UR-23.6`, `UR-23.8`, base `1851389d5`,
> один writer. Новый `tests/test_ur_23_self_repeat.py`: повтор при изменившемся контексте
> допустим; loop на старой шутке подавляется; цитата по прямой просьбе разрешена; imitate-
> директивы нет; ledger read-path после TTL, дата/адресат «вчера», Summary/Initiative не
> выпадают; старый самообман не факт; новых style-anchor циклов нет.
> Продуктовый фикс — только при доказанном дефекте (`style_policy.py`, `prompt_registry.py`,
> `bot_output_ledger.py` read-path). Запрещено: DDL/схема, web, param_catalog, mca_random_source,
> requirements, промпты-ослабления, второй allocator, owner QA.
> DoD: новые тесты + 327/89/59/161/21/live 10/UR-C-3 15/UR-11a 12/UR-11b 15/UR-10 7/UR-12 8/
> UR-13 8 зелёные; `py_compile`/`diff --check` 0; evidence `evidence/ur-23/builder-2026-11-24.md`.
> Если нужен новый ledger-контракт/DDL/UI — stop и отчёт.
