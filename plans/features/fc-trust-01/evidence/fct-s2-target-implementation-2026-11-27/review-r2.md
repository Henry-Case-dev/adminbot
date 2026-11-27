# FCT-S2-TARGET — независимое ревью r2 (Reviewer, 27.11.2026)

Роль: Reviewer, read-only. Ограниченное повторное ревью корректировки по единственной
блокирующей находке r1 (F1) и по B1. Продуктовый код, тесты, карты, `progress_scope.json` и чужие
evidence-файлы не изменялись; worktree кандидата чист (`git status --porcelain` пуст), правки
выполнялись только в отдельной временной копии вне репозитория. Биндинга, деплоя, рестарта и
обращений к production не было. Создан только этот артефакт.

| | |
|---|---|
| База (deployed) | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` = 2.58.256 |
| Кандидат r1 | `ceda222ce71d233ca0976bc6ff2e74a8c42c814f` (ревью r1: NEEDS_FIXES, F1) |
| **Кандидат r2** | **`70e03c97f0f76d73c9c0203f66583d61cb2bff46`** (`feat/fct-s2-target`) |
| Контракт | sha256 `29a29052015e0df0a5c79c6a6747e8ca8d222ebd30404acb02a55712cdc3167b` |
| Evidence Builder | `index.md` sha256 `83862899c6cb601416d66aeb6bcfcda2b6fd71d87851d3650e5d2bd3416464b6` (пересчитан, совпал) |
| Ревью r1 | `review-r1.md` sha256 `a44bb1d97fd2ba52f591ca60adb5385f45a76f689d077df1a1d2c3dc238d3e90` |
| Сессия Reviewer | `ses_de448b01effeepiP1WqdrPXnGX` |

## 1. Поверхность корректировки

`git diff --stat ceda222ce..70e03c97f` — ровно **2 файла**, `+169/-13`:

```
services/factcheck_service.py   |  73 +++++++++++++++++++++-----   (ClaimPublication._claim_anchor_ids + B1-ветка в resolve_claim_publication)
tests/test_fc_trust_target.py   | 109 ++++++++++++++++++++++++++-   (1 обновлённый + 3 новых теста)
```

Полный набор файлов среза против базы не расширился — те же 6 (`handlers/factcheck.py`,
`services/factcheck_orchestrator.py`, `services/factcheck_service.py`,
`tests/test_fc_trust_target.py`, `tests/fixtures/fc_trust_target/album_claims.json`,
`tests/test_factcheck_handlers.py`). В диффе корректировки нет ни `settings.*`, ни новых
`FACTCHECK_*`/`hot.get`, ни новых импортов продукта (единственный новый импорт — `media_group_buffer`
в тесте).

## 2. F1 — закрытие (чтение кода + свои пробы)

**`ClaimPublication._claim_anchor_ids` (`services/factcheck_service.py:1052-1087`).** Теперь
обходит `segment["member_tg_message_ids"]` каждого сегмента, при пустом списке берёт
`anchor_tg_message_id` сегмента, дедуплицирует, и в конце `return tuple(sorted(anchors))`;
честный fallback на `claim_anchor_tg_message_id` сохранён только при полном отсутствии анкоров.
`_claim_count` (`:1089-1092`) побайтно прежний (1 на сегмент / `len(claim_segments)`), в диффе его
нет.

**Свои наблюдения (не тесты Builder'а), на коде `70e03c97f`:**

| Случай | `claim_count` | `claim_anchor_ids` | сегменты (anchor → members) |
|---|---|---|---|
| §7-контрпример (caption#2 + OCR#1/#3), Reply на 71 | 1 | **`[71,72,73]`** | 71 → (71,72,73) |
| тот же, Reply на 73 | 1 | **`[71,72,73]`**, анкор 71 | 71 → (71,72,73) |
| два разных тезиса, Reply на 72 | 2 | **`[71,72]`** | 72→(72), 71→(71) |
| мой случай A: один тезис на четырёх носителях (caption 72 + OCR 71/73/74), Reply на 74 | 1 | **`[71,72,73,74]`** | 71 → (71,72,73,74) |
| мой случай B: два сегмента — 3 носителя + 1, Reply на 74 | 2 | **`[71,72,73,74]`** | 71→(71,72,73), 74→(74) |

Во всех случаях список по возрастанию (`== sorted(...)`) и без дублей. §7-контрпример теперь
совпадает с контрактом буквально; порядок из TP4/§6 выполняется и при ответе на поздний элемент.

**Ассоциация «сегмент → носители» в плоском списке теряется** (случай B: по `[71,72,73,74]` +
`claim_count=2` нельзя восстановить, что 74 — отдельный тезис). Контракт этого и не требует:
§6 перечисляет `claim_count` и `claim_anchor_ids` (упорядоченные) как отдельные поля, §7 задаёт
значение только для одно-сегментного случая, а привязка «сегмент → носители» живёт в
`ClaimPublication.claim_segments` (§4) и в трассу не выводится ни одной строкой контракта. Поэтому
плоский отсортированный набор — соблюдение контракта; пожелание «маппинг в трассе» уходит в
backlog (B6, для S6/админ-трассы), блокером не является.

## 3. B1 — судьба остатка

Ветка (`services/factcheck_service.py:1385-1419`): если `base` пришёл из same-turn буфера
(`get_media_group_caption`), и собственная сохранённая строка адресата Reply этого текста не
содержит, носитель ищется по durable-строке, несущей ровно этот текст; иначе `base_carrier=None`.

Мои пробы:

- **durable-случай (ответ на 72, caption на 71):** `members=(71,)`, `claim_anchor_ids=[71]`,
  анкор 71, `claim_count=1` — лишнего 72 нет. Тест
  `test_buffered_caption_not_attributed_to_replied_element` это различает (моя мутация X4 его
  убивает).
- **истинно same-turn (durable-строк ещё нет, буфер отдаёт caption):** `claim_segments` честно
  `anchor=null, members=()`, но `claim_anchor_ids` через прежний fallback на
  `claim_anchor_tg_message_id` показывает `[72]` — адрес Reply.

**Суждение.** В этом окне нет ни одной durable-строки альбома, значит нет ни элементов, ни OCR —
публикация деградирована целиком (`album_incomplete`), и приёмка строк (FCT-701 требует
caption#2 + OCR#1/#3, FCT-022/FCT-101 — реальные элементы альбома) этот случай не наблюдает и
обнаружить в нём неверную атрибуцию не может. Остаток ограничен истинно same-turn окном без
durable-строки, где прежний `claim_anchor_tg_message_id` и раньше указывал на адрес Reply; корректировка
его не ухудшила (member-список стал честно пустым). Это не блокер, но зафиксировано как backlog
**B5**: поле `claim_anchor_ids` и `claim_anchor_tg_message_id` в деградированном окне выглядят
увереннее, чем есть; честнее было бы пустое значение, однако это меняет pre-existing семантику
базового анкора и выходит за рамки корректировки F1.

## 4. Мутации — перепроверены мной

Применялись по одной к временной копии `70e03c97f`, прогон `tests/test_fc_trust_target.py`,
файл восстановлен (blob совпал с `70e03c97f`):

| Мутация | Результат | Убитые тесты |
|---|---|---|
| X3 «лишние» анкоры отброшены (`members[:1]`) | KILLED | `test_repeated_thesis_collapses_to_one_segment`, `test_anchor_ids_descending_reply_matches_ascending_contract` |
| X2 `claim_anchor_ids` по убыванию | KILLED | те же + `test_anchor_ids_ascending_for_distinct_theses_late_reply`, `test_distinct_theses_stay_separate` |
| X4 буферный caption атрибутирован адресату Reply | KILLED | `test_buffered_caption_not_attributed_to_replied_element` |
| M4 без дедупа сегментов | KILLED | 3 теста (`repeated`, `descending`, `buffered`) |
| M5 все тезисы слиты | KILLED | `test_distinct_theses_stay_separate`, `test_anchor_ids_ascending_for_distinct_theses_late_reply` |

Выживших среди этих пяти нет. Прежняя выжившая X1 (`hint_resolution` жёстко `"structural"`) не
затрагивалась корректировкой и остаётся backlog B2.

## 5. Scope, флаг, паритет

- Мой AST-разбор всего дифа `c974d3b81..70e03c97f` по `services/factcheck_service.py`:
  `added=381, removed=21`, все строки внутри `ClaimMediaMaterial`, `ClaimPublication`
  (`_claim_anchor_ids`, `_claim_count`, `trace_fields`), `load_claim_media`,
  `resolve_claim_publication` (в т.ч. вложенные `_norm_claim`/`_segment_of`/`_add_member`),
  `emit_target_trace`; **`outside_scope_lines=0`**, `forbidden_symbols_touched=[]`
  (`_check_claim_pipeline`, `FactCheckService`, coverage/verdict/EvidenceMap не тронуты).
- `config/settings.py`, `services/temporal_factcheck.py`, промпты, `services/tool_router.py`,
  схема — вне дифа; новых флагов/эндпоинтов/гейтов нет; заводские defaults не менялись.
- Паритет: правка route-agnostic (`_claim_anchor_ids` — метод публикации, B1-ветка — общий
  резолвер, который handler вызывает один раз), `TestFlagParity` (23 поля, одна резолюция,
  route `handler_v1`/`orchestrator_v2`) зелёный; механика сравнения не менялась.
- `TestSingleIngress` (legacy/temporal/v2) зелёный; одна трасса на вход сохранена.

## 6. Прогоны

| Прогон | Результат |
|---|---|
| `tests/test_fc_trust_target.py` (30 тестов) | **30 passed** |
| 11 смежных наборов | **343 passed**, 0 failed (как на базе и в r1) |
| полный фактчек + срез + registry | **781 passed**, 0 failed (= 778 + 3 новых) |
| RED на базе `c974d3b81` с новым тест-файлом | **20 failed, 10 passed** |

Base-RED 20/10 полностью объясняется тремя добавленными тестами: мой прогон даёт ровно прежние 17
узлов + `test_anchor_ids_descending_reply_matches_ascending_contract`,
`test_anchor_ids_ascending_for_distinct_theses_late_reply`,
`test_buffered_caption_not_attributed_to_replied_element`; список совпал с `raw/mutations_c1.json`
поимённо. Новых base-red узлов в смежных наборах не появилось.

## 7. Остаточный backlog (не блокирует)

- **B5** (новый): в истинно same-turn окне без durable-строк `claim_anchor_ids`/`claim_anchor_tg_message_id`
  показывают адрес Reply при неизвестном носителе (см. §3); рекомендуется честное пустое значение
  при отсутствии members, но это меняет pre-existing анкор и вне рамок F1.
- **B6** (новый): плоский `claim_anchor_ids` не даёт соответствия «сегмент → носители» при
  нескольких сегментах; контракт этого не требует, полезно для S6/админ-трассы.
- **B2** (из r1): не-структурные `hint_resolution` (`topic|tiebreak|ambiguous`) не различаются ни
  одним тестом; в коде продублирован мёртвый fallback `or "structural"`.
- **B3** (из r1): origin `chat`/`channel` не утверждается ни одним тестом.
- **B4** (из r1): RED базы для дедупа/анти-переслияния — attribute-level; различающая способность
  подтверждена мутациями M4/M5.

## 8. Что осталось непроверенным

Effective-значение `flags.factcheck_pipeline_v2` и `MCA_TEMPORAL_FACTCHECK_ENABLED` на production,
живой Telegram update/реальный альбом, hidden-forward, фактический деплой. Строки закрываются
только на выложенном SHA и проверяются агентом после деплоя (не владельцем).

## 9. Команды

```powershell
robocopy <worktree> %TEMP%\opencode\r2_cand /E /XD plans media docs extra_images docker .git .venv .fct_evidence
cmd /c "git -C <worktree> archive c974d3b81 handlers/factcheck.py services/factcheck_orchestrator.py services/factcheck_service.py > r2_base.tar"
cmd /c "tar -xf r2_base.tar -C %TEMP%\opencode\r2_base"

python -m pytest tests\test_fc_trust_target.py -q -p no:cacheprovider -rf      # 30 passed / base 20 failed 10 passed
python -m pytest <11 adjacent files> -q -p no:cacheprovider                    # 343 passed
python -m pytest <all *factcheck*.py + slice + registry> -q -p no:cacheprovider # 781 passed
python r2_probe.py ; python r2_probe_b1.py ; python r2_scope.py ; python r2_mut.py
```

## 10. Машиночитаемый блок

```json
{
  "verdict": "APPROVED_FOR_RELEASE",
  "candidate": "70e03c97f",
  "base": "c974d3b81",
  "f1_closure": "RESOLVED",
  "blocking": [],
  "backlog_only": [
    {"finding_id": "B5-anchor-fallback-in-no-durable-row-window", "severity": "low", "note": "same-turn only: claim_anchor_ids falls back to the reply address while segment members are empty; no album material in that window, not observable by row acceptance; honest-empty would change pre-existing anchor semantics"},
    {"finding_id": "B6-flat-anchor-list-loses-segment-mapping", "severity": "info", "note": "flat sorted claim_anchor_ids + claim_count do not map ids to segments; not required by the frozen contract (S6/admin improvement)"},
    {"finding_id": "B2-hint-resolution-non-structural-untested", "severity": "low", "note": "unchanged from r1; X1 mutation survives"},
    {"finding_id": "B3-channel-forward-origin-unasserted", "severity": "low", "note": "unchanged from r1"},
    {"finding_id": "B4-base-red-dedup-attribute-level", "severity": "info", "note": "unchanged from r1"}
  ],
  "checks": {
    "corrective_diff_files": ["services/factcheck_service.py", "tests/test_fc_trust_target.py"],
    "corrective_diff_lines": {"added": 169, "removed": 13},
    "slice_files_vs_base": 6,
    "outside_scope_lines": 0,
    "forbidden_symbols_touched": [],
    "new_flag": false,
    "settings_prompts_tool_ingress_touched": false,
    "claim_count_changed": false,
    "own_anchor_observations": {
      "s7_fixture_reply_71": {"claim_count": 1, "claim_anchor_ids": [71, 72, 73]},
      "s7_fixture_reply_73": {"claim_count": 1, "claim_anchor_ids": [71, 72, 73], "anchor": 71},
      "distinct_theses_reply_72": {"claim_count": 2, "claim_anchor_ids": [71, 72]},
      "four_carriers_reply_74": {"claim_count": 1, "claim_anchor_ids": [71, 72, 73, 74]},
      "three_plus_one_segments_reply_74": {"claim_count": 2, "claim_anchor_ids": [71, 72, 73, 74]}
    },
    "b1": {"durable_row_case": "fixed and tested (members (71,), [71])", "residual": "same-turn without durable rows only; falls back to reply address; not detectable by row acceptance"},
    "tests": {"slice": {"passed": 30, "failed": 0}, "adjacent": {"passed": 343, "failed": 0}, "full_factcheck_set": {"passed": 781, "failed": 0}, "base_red": {"failed": 20, "passed": 10}},
    "base_red_explained_by_added_tests": true,
    "mutations": {"killed": ["X3", "X2", "X4", "M4", "M5"], "survived": [], "note": "X1 from r1 still survives but is out of this corrective's scope (B2)"},
    "flag_parity": {"fields": 23, "unchanged": true, "single_resolution_per_ingress": true},
    "single_target_trace_per_ingress": {"legacy": true, "temporal": true, "v2": true},
    "production_untouched": true,
    "deploy": false
  },
  "rows": {
    "FCT-022": "PASS", "FCT-101": "PASS", "FCT-102": "PASS", "FCT-103": "PASS",
    "FCT-104": "PASS", "FCT-105": "PASS", "FCT-106": "PASS", "FCT-701": "PASS"
  },
  "reviewer_session": "ses_de448b01effeepiP1WqdrPXnGX"
}
```