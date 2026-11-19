# TIME-03 natural memory - independent review r2 (focused R1)

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, часовой пояс **+12:00** (UTC+12).
Режим: read-only по продукту/тестам/картам; единственная запись - этот артефакт.
Без SSH, без production, без деплоя, без коммита. Строки VMQ/TIME/MEM не повышаются и не помечаются VERIFIED.

```json
{
  "review": "r2 focused R1 fix",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "65edc92dc9b06b1589e68c98ed51e2fc1a1e4f5c",
  "candidate_parent": "51da4acf400b419b0a083f5991ceac4bfd154b5f",
  "base": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "branch": "vmq/time03-natural",
  "previous_artifact_sha256": "DE16C27EE51A1721A4201C0F6DC45A3271F49E9FC719BC59623E6F7BECB5F009",
  "diff": "2 files, +34/-7: services/direct_chat_service.py, tests/test_vmq_mem_slice_d.py",
  "r1_status": "RESOLVED",
  "r1_code": "remaining = max(0, limit - len(rows)); drop = max(0, len(to_append) - remaining); keep = max(0, len(rows) - drop)",
  "pre_fix_red": "2 params failed: actual [1, 2], expected [8000, 8001, 1, 2]",
  "post_fix_green": "2 params passed; actual [8000, 8001, 1, 2]",
  "targeted": {"r1": 2, "t1b_t2_t2b": 4, "s1_s7": 8, "total_run": 14, "failed": 0},
  "focused_14_files": {"collected": 329, "passed": 329, "failed": 0},
  "contract_delta": "frozen 4.1/T1b thin-base cut wording is superseded by the R1 fix; PM/Architect should record it",
  "residual_limits": [
    "full suite was not rerun in this focused round; previous full run stopped at 61%",
    "S1-S7 still synthetic, not the saved real archive",
    "auto V=0 ceiling and operative <Old_Episode> wording remain as in r1",
    "R2-R11 remain nonblocking as recorded in r1"
  ]
}
```

## 1. Проверенный объект

| Объект | Значение |
|---|---|
| Кандидат | `65edc92dc9b06b1589e68c98ed51e2fc1a1e4f5c` (`vmq/time03-natural`) |
| Родитель/предыдущий кандидат | `51da4acf400b419b0a083f5991ceac4bfd154b5f` |
| База/деплой | `0fce97a14338521a24d94f560e896ebcb19f9492` (2.58.219) |
| Diff R1-фикса | 2 files, +34/-7: `services/direct_chat_service.py`, `tests/test_vmq_mem_slice_d.py` |
| Reviewer worktree | `WorkspaceData/worktrees/.../vmq-onto-01-review-time03-b4edbd89d1b3`, detached `65edc92` |
| Предыдущий акт | `plans/features/vmq-onto-01/evidence/mem07/time03-natural-review-r1.md` (verdict `NEEDS_FIXES`, R1) |

## 2. Код R1

`services/direct_chat_service.py:14936-14938`:

```python
remaining = max(0, int(limit) - len(rows))
drop = max(0, len(to_append) - remaining)
keep = max(0, len(rows) - drop)
trimmed = list(rows[:keep])
```

Проверка:
- тонкий/текущий base (`len(rows) < limit`): `remaining > 0`, `drop=0` при accepted <= remaining; base сохраняется целиком, добор идёт в свободную ёмкость;
- base 3 + accepted 2 при `limit=10`: base 3 + old 2 = 5, `breadth_used=2` (T1b обновлён);
- base 2 + accepted 2 при `limit=10`: base 2 + old 2 = 4 (R1 regression test);
- полный base 10 + accepted 2: `remaining=0`, `drop=2`, `keep=8`, append 2 = 10 (T2/T2b сохранены);
- base 10 + accepted 1: `keep=9`, append 1 = 10; хвостовая строка теряется ровно одна (T2b);
- accepted 0: `drop=0`, base цел (T2b).
- Календарной логики, chat-scope, выбора года, новых каналов/фильтров в диффе нет; меняется только арифметика ёмкости. `exclude_years`/профиль/episode-путь не тронуты.

## 3. Тесты и red/green

```text
# candidate 65edc92
py -m pytest -q ... "test_r1_thin_base_survives_when_accepted_equals_base"  -> 2 passed (research, answer)
py -m pytest -q ... r1(2) + t1b + t2 + t2b(2) + S1-S7(8)                    -> 14 passed
py -m pytest -q ... <14 focused files>                                      -> 329 passed
```

R1 pre-fix red (parent `51da4acf4`, candidate test file copied в одноразовый parent probe):
```text
2 failed: expected [8000, 8001, 1, 2], actual [1, 2]  (research и answer)
```
R1 post-fix green: `[8000, 8001, 1, 2]`, оба base-факта и оба old-факта на месте.

T1b после фикса: `[8000, 8001, 8002, 1, 2]`, `breadth_used=2`; это осознанно новая семантика
«тонкий base не режется, добор занимает свободную ёмкость». T2/T2b подтверждают, что полный
base по-прежнему отдаёт хвостовые слоты.

## 4. Регрессии и owner §1.6

- S4 current-state: проходит; current остаётся, old не подан как текущий.
- S5 explicit period: проходит; целевой год и последовательность не изменились.
- S6 similar episodes: проходит; регрессии нет (ограничение силы S6 из R5 остаётся evidence-замечанием).
- S7 missing evidence: проходит; fabricated refs = 0.
- NEXT-02 deterministic retrieval/delivery (`test_memory_unified_retrieval*`, T17/T18 в focused):
  проходят; фикс только сохраняет base и не уменьшает accepted old rows.
- Owner §1.6: старые строки больше не могут обнулить thin/current base; при полном base
  действует прежний ресурсный хвостовой обмен T2b, не календарный выбор.

## 5. Contract delta

Frozen contract §4.1 (и старый T1b) говорил «базовый срез режется на len(accepted)». R1-фикс
меняет это для тонкого base: резка происходит только когда добавленные строки не помещаются
в `limit`. Это соответствует owner §1.6 и принятому R1, но **текст контракта/T1b нужно
зафиксировать addendum'ом PM/Architect**; это bookkeeping, не новый код-блокер.

## 6. R2-R11

R2-R11 не переоткрывались: новый diff их не меняет. Disposition:
- **R2** (multi_year soft-fallback шире §4.2) - PM/Architect addendum/decision, nonblocking.
- **R3/R4** (T12 vacuous, S1 guard vacuous) - backlog test-gap, nonblocking.
- **R5/R6** (S6 weak, S4 synthetic) - backlog evidence-gap, nonblocking.
- **R7/R8/R11** - backlog/provenance/docs, nonblocking.
- **R9** (real archive not run) - honest evidence limitation; не VERIFIED; park separately.
- **R10** (operative `<Old_Episode>` wording) - Architect wording/test, nonblocking.

## 7. Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.** R1 resolved: thin/current base сохраняется, добор занимает
свободную ёмкость, полный base сохраняет tail-slot поведение; targeted red/green и focused 329/329
подтверждают. VERIFIED не заявляется; реальный архив не прогнан (R9), full suite в этом раунде
не перезапускался (предыдущее ограничение 61%), operative episode/auto ceiling остаются residual.
