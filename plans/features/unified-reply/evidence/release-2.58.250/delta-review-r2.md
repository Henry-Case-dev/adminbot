# Delta-ревью 2.58.250 (UR-G/UR-B) — r2, после коррекции F1/F2

- **Кандидат:** `release/ur-gb-2.58.250` @ `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba`
  (tree `a77e3a23e`; код-кандидат `6cb4026f6`, build-коммит `a64ecb89b`).
- **Предыдущее ревью:** `9b1071bff` → NEEDS_FIXES (`URGB-DR1-F1`, `URGB-DR1-F2`),
  артефакт `delta-review-r1.md` sha256 `45e04fe8…`.
- **База/откат:** прод 2.58.249 `af8de2ac6e59f4c0b899c0c839f02258a9e02236`.
- **Reviewer session:** `ses_deb565153ffeCOWaX1ipm6hZPs`. Дата: 26.11.2026.
- **Режим:** независимое узкое delta-ревью, read-only; deploy/merge/push/restart не выполнялись.
- **Артефакт:** этот файл (единственный на раунд).

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "deployed_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
  "base_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
  "release": "2.58.250",
  "base_version": "2.58.249",
  "branch": "release/ur-gb-2.58.250",
  "commits_above_base": 8,
  "merges": 0,
  "linear": true,
  "slice": {
    "code_candidate": "6cb4026f6",
    "source_fix": "dcbe2bf18b5697d4b83df58e530bdf3a711f3025",
    "files_checked": 6,
    "files_byte_identical": 6,
    "lost_hunks": 0,
    "previous_reviewed_tip": "9b1071bff"
  },
  "delta_vs_base": {"files": 41, "insertions": 2446, "deletions": 43},
  "f1_closure": {
    "status": "CLOSED",
    "guards": ["_execute_initiative_react: refusal unless reaction_outcome == REACTION_OK",
               "_finish_initiative_react: success only on status==reacted AND REACTION_OK"],
    "branches_verified": ["ok", "forbidden", "rate_limited", "unknown", "unavailable", "message_gone"],
    "false_success_paths_remaining": 0,
    "side_effects_on_refusal": "no delivery manifest event, attempts not incremented"
  },
  "f2_closure": {
    "status": "CLOSED",
    "mechanism": ["_TRACE_OUTCOMES maps error->failed, reacted->success",
                  "emit_context sets _context_emitted only when built is not None",
                  "close() retries with a legal outcome"],
    "failed_send_context": "direct_turn_context:failed persisted",
    "rejected_outcome_behaviour": "no event, flag open, warning logged, retry in close() succeeds",
    "duplicates": "none"
  },
  "bump": {"files": 32, "lines": 35, "changed_since_prev_tip": 0,
           "ddl_changes": 0, "migrations": 0, "new_flags": 0, "settings_fields": 477},
  "derived_artifacts": {"param_catalog_blob": "2ffce87a15d9c817c563dd9567c1b04a278d93e5",
                        "identical_to_base": true, "registry_check": "CHECK OK",
                        "counts": {"registry": 659, "groups": 121, "tab_rules": 23}},
  "manifest": {"dry_run_on_tip": "ok", "version": "2.58.250",
               "deployed_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
               "dirty_tracked": false, "previous_sha": null,
               "rollback_dry_run": "ok (effect=rollback, code-only af8de2ac6)"},
  "tests": {
    "slice": {"passed": 15, "failed": 0, "files": ["test_ur_acceptance_trace.py (7)", "test_ur_search_first.py (8)"]},
    "neighbours_r2": {"passed": 135, "failed": 0},
    "direct_set": {"passed": 602, "failed": 7, "identical_on_base": true},
    "initiative_set": {"passed": 234, "failed": 15, "identical_on_base": true},
    "version_pins_24_files": {"passed": 855, "failed": 5, "identical_on_base": true},
    "evol_subset": {"passed": 368, "failed": 0},
    "node_check": "4/4 rc0", "py_compile": "31/31 rc0", "diff_check": "rc0"
  },
  "base_red": {"on_8929f04cb": {"failed": 3, "passed": 4,
                                "failed_ids": ["test_failed_send_is_not_success_without_delivery",
                                               "test_react_branch_has_own_terminal_stage",
                                               "test_refused_reaction_is_not_delivery_success"]},
               "on_af8de2ac6": {"failed": 5, "passed": 9},
               "matches_builder_claim": true},
  "mutations": {
    "M1_refusal_guard_removed": "KILLED (test_refused_reaction_is_not_delivery_success)",
    "M2_outcome_mapping_removed": "KILLED (test_react_branch_has_own_terminal_stage)",
    "M3_flag_set_before_built": "SURVIVED (invariant unreachable via mapped outcomes; proven by probe P1/P2)",
    "M4_original_F1_defect_restored": "KILLED (test_refused_reaction_is_not_delivery_success)",
    "restored_exactly": true
  },
  "probes": {
    "react_ok": "delivery success channel=react, attempts=1, manifest success (correct)",
    "react_refused_5_codes": "status=silent, stop_reason=code, no manifest, attempts=0, no success in durable buffer",
    "send_failure": "context failed persisted, delivery skipped, payload outcome=failed, no success",
    "l1_silent": "context skipped/silent persisted, writer skipped, delivery skipped, no fabricated stages",
    "f2_p1_offvocabulary": "built None, flag False, close() persisted context:skipped",
    "f2_p2_transient_emit_failure": "built None, flag False, close() retry persisted context:success",
    "f2_p3_no_duplicates": "single context event"
  },
  "blocking_findings": [],
  "nonblocking_findings": ["URGB-DR2-N1", "URGB-DR2-N2", "URGB-DR2-N3", "URGB-DR2-N4"],
  "required_postdeploy": [
    "health/version/identity/schema/DDL/NRestarts",
    "prompt canon unchanged",
    "served bundle pins = 2.58.250",
    "catalog 659/121/23 + Settings 477",
    "embedding untouched",
    "no secrets in logs/manifest",
    "disk audit + cleanup --apply (keep=2)",
    "inspector: initiative sent / failed send / reaction",
    "rollback readiness af8de2ac6"
  ],
  "reviewer_session": "ses_deb565153ffeCOWaX1ipm6hZPs"
}
```

## 1. Линейность и идентичность коррекции

- `git log --merges af8de2ac6..a64ecb89b` — **0 merge**, 8 коммитов, предок
  `9b1071bff` подтверждён (`merge-base --is-ancestor` rc 0), ветка одна.
- `6cb4026f6` — единственный линейный cherry-pick среза `dcbe2bf18`; build-коммит
  `a64ecb89b` меняет только `assembly.md`.
- Побайтовая сверка (`git rev-parse <rev>:<path>`), 6/6 файлов пика:

| файл | blob пика | blob среза |
|---|---|---|
| `services/direct_chat_service.py` | `6434483` | `6434483` |
| `services/turn_trace.py` | `a286142` | `a286142` |
| `tests/test_ur_acceptance_trace.py` | `d8a5c6c` | `d8a5c6c` |
| `plans/.../ur-gb-rows-2026-11-26.md` | `e068642` | `e068642` |
| `plans/.../ur-gb-rows-review-r2.md` | `feee17e` | `feee17e` |
| `plans/.../ur-gb-retention-2026-11-26.json` | `674211f` | `674211f` |

Потерянных ханков нет. `assembly.md` v2: sha256 `41cc142f…` совпадает с заявленным;
счётчики в нём верные (8 коммитов, 41 файл, +2446/−43), sha `delta-review-r1`
процитирован точно.

## 2. F1 — закрыт

Код (`services/direct_chat_service.py`):
- `_execute_initiative_react`: после `react_moai` вставлен явный guard
  `if str(outcome_code or "") != REACTION_OK:` → `note_decision(silent, reason_code=<фактический код>)`,
  WARNING, `return {"status": "silent", "reason_code": …, "reaction_outcome": …}`.
  Возврат происходит **до** `note_delivery_manifest` и `mark_attempt` — побочных
  эффектов «доставлено» нет.
- `_finish_initiative_react`: `success`-delivery только при
  `status == "reacted"` **и** `reaction_outcome == REACTION_OK`; иначе честный
  `_initiative_finish(outcome="silent", reason=<код>)`.
- Оба call-site (`21141`, `21313`-область) переведены на `_finish_initiative_react`;
  старый дублирующий код удалён.

Мой прежний репроducer §8(г) (r1) переигран на новом tip:

| `reaction_outcome` | `status` | `stop_reason` | delivery | manifest | attempts | success в durable |
|---|---|---|---|---|---|---|
| `ok` | reacted | — | success, channel=react | есть | 1 | да (корректно) |
| `forbidden` | silent | forbidden | skipped, reason=forbidden | нет | 0 | нет |
| `rate_limited` | silent | rate_limited | skipped, reason=rate_limited | нет | 0 | нет |
| `unknown` | silent | unknown | skipped, reason=unknown | нет | 0 | нет |
| `unavailable` | silent | unavailable | skipped, reason=unavailable | нет | 0 | нет |
| `message_gone` | silent | message_gone | skipped, reason=message_gone | нет | 0 | нет |

Ложного успеха нет ни на одной ветке; причина сохраняется фактическим кодом;
`initiative_observer` при `silent` больше не эмитит `initiative_reacted:success`
(ветка `elif status == "reacted"` достижима только реальной доставкой).

## 3. F2 — закрыт

- `_TRACE_OUTCOMES` переводит смысловые коды в словарь mca-13
  (`error→failed`, `reacted→success`; остальные — тождественно; неизвестное → `failed`).
- `emit_context` теперь возвращает принятое событие, ставит `_context_emitted`
  **только** при `built is not None`, при отказе пишет WARNING.
- `close()` сохраняет прежнюю логику (`skipped` при stop, иначе `success`) и
  повторяет эмиссию, т.к. флаг остался открытым.

Проверки (реальная эмиссия mca-13, контракт ON, store ON):
- P1: `emit_context(outcome="reacted")` → `built=None`, флаг `False`, в буфере
  пусто; `close()` → событие `direct_turn_context:skipped` персистится, флаг `True`.
- P2: однократный сбой эмиттера → `built=None`, флаг `False`; `close()` повторяет
  и персистит `direct_turn_context:success`.
- P3: повторный `emit_context` не дублирует событие (ровно одно).
- P4: `_initiative_finish(outcome="error")` → модельный `stop_outcome="error"`
  остаётся фактическим, а событие уходит валидным `failed`.
- Сквозной путь сбоя отправки: в durable-буфере есть `direct_turn_context:failed`
  и `direct_turn_delivery:skipped` с payload `outcome=failed`; success нет.

## 4. Усиленные тесты и мутационная проверка

Тесты действительно проверяют принятое событие: `_chain_view` падает при любом
`built is None` в трассе хода; добавлены `built is not None` на путях direct /
initiative / silent; новый кейс отказа реакции и кейс контекста при сбое отправки.

Мутации (по одной, файлы восстанавливались `git checkout --`, blob-равенство
подтверждено, дерево после — чистое):

| мутация | ожидание | результат |
|---|---|---|
| M1 удалён guard отказа в `_execute_initiative_react` | падение | **KILLED**: `test_refused_reaction_is_not_delivery_success` |
| M2 удалён `_TRACE_OUTCOMES` (сырой исход в контекст) | падение | **KILLED**: `test_react_branch_has_own_terminal_stage` |
| M3 `_context_emitted = True` до `built` | падение | **SURVIVED**: 7 passed |
| M4 восстановлен исходный дефект F1 (guard + status-only) | падение | **KILLED**: `test_refused_reaction_is_not_delivery_success` |

M3 — честный survivor: после маппинга недопустимый исход в эти пути не попадает,
поэтому порядок «флаг после `built`» недостижим из acceptance-сценариев. Инвариант
защищает от изменений контракта/временных сбоев и проверен независимо (P1/P2).
Не дефект и не блокер; отмечено как ограничение дискриминации тестов.

## 5. Тесты и base-identical падения

| набор | passed | failed | вывод |
|---|---|---|---|
| slice: `test_ur_acceptance_trace.py` (7) + `test_ur_search_first.py` (8) | 15 | 0 | GREEN |
| соседи r2 (8 файлов) | 135 | 0 | GREEN |
| direct-набор (22 файла) | 602 | 7 | список идентичен базе |
| initiative-набор (9 файлов) | 234 | 15 | список идентичен базе (Compare-Object: 0 различий) |
| 24 pin-файла | 855 | 5 | идентично базе |
| evol-подмножество (10 файлов) | 368 | 0 | GREEN |
| `node --check` 4 изменённых JS | 4/4 | 0 | rc0 |
| `py_compile` 31 `.py` | 31/31 | 0 | rc0 |
| `git diff --check` base..HEAD | — | — | rc0 |

Base-red нового среза воспроизведён подстановкой pre-fix блобов `8929f04cb` в
рабочее дерево (восстановлено, blob-равенство проверено): **3 failed / 4 passed**,
падают ровно `test_failed_send_is_not_success_without_delivery`,
`test_react_branch_has_own_terminal_stage`, `test_refused_reaction_is_not_delivery_success`.
Совпадает с заявлением сборки.

## 6. Bump, производные, manifest

- version wave `86dc25755` не изменился: 32 файла / 35 строк; **0** из этих файлов
  отличаются от `9b1071bff`; пересечения с новыми коммитами нет.
- `services/param_catalog.py` blob `2ffce87a` идентичен базе; `--check` OK;
  REGISTRY 659 / GROUPS 121 / TAB_RULES 23; `Settings` 477; DDL 0, миграций 0,
  новых флагов 0 (`config/settings.py` — 1 строка, версия+release-note).
- Manifest на точном tip: `version=2.58.250`, `deployed_sha=a64ecb89b…`,
  `dirty_tracked=false`, `release_branch=release/ur-gb-2.58.250`.
  `previous_*` локально `null` (в worktree нет `.deploy/release.json`); на проде
  значение фактическое (`af8de2ac6` / 2.58.249). Rollback dry-run — ok, code-only.
- Секретоподобных добавлений в дельте `9b1071bff..a64ecb89b` нет.

## 7. Findings

Блокирующих нет. F1 и F2 закрыты и подтверждены независимо.

- `URGB-DR2-N1` (BACKLOG_ONLY, лог): на реальном L1-silent ходе контекст
  эмитится в `plan_initiative_decision` (`skipped`), а `_initiative_finish`
  затем пишет `[f6] initiative context event not persisted | outcome=silent`,
  хотя событие уже сохранено (`emit_context` вернул `None` из-за флага).
  Данные корректны, это ложная тревога в логе; при post-deploy просмотре логов
  её не следует читать как потерю. Рекомендация: различать «уже эмитировано» и
  «отклонено контрактом».
- `URGB-DR2-N2` (BACKLOG_ONLY, словарь): коды отказа реакции
  (`forbidden`/`rate_limited`/`unknown`/`message_gone`) отсутствуют в
  `mca_events.REASON_CODES` → в событии решения используется штатный
  unmapped-marker + WARN; фактический код сохраняется в трассе доставки
  (`delivery.reason`). Механизм существующий, не дефект кандидата.
- `URGB-DR2-N3` (документация): заявление сборки «byte identity 8/8» для пика
  не воспроизводится как таковое — пик `6cb4026f6` затрагивает 6 файлов и все
  6 идентичны `dcbe2bf18`; остальные 2, вероятно, относятся к ранее проверенным
  продуктовым файлам среза. На вердикт не влияет.
- `URGB-DR2-N4` (ограничение): manifest `previous_sha/previous_version` локально
  недоступны; проверяются DevOps на сервере.

## 8. Обязательные post-deploy проверки

1. **health/version/identity/schema/DDL/NRestarts** — `/healthz` = `2.58.250`;
   identity деплоя = SHA выложенного checkout `a64ecb89b`; schema v48; DDL 0;
   `systemctl show admin_bot -p NRestarts` без роста после рестарта.
2. **Prompt canon** — канонические файлы промптов не менялись; канон грузится,
   сохранённые пользовательские правки целы.
3. **Served bundle pins** — отрендеренный `index.html` отдаёт `?v=2.58.250`;
   литералов `2.58.249` в выдаче нет.
4. **Каталог** — `gen_param_registry_round1025.py --check` OK, REGISTRY 659 /
   GROUPS 121 / TAB_RULES 23, `Settings` 477.
5. **Embedding** — модель/identity/env не менялись, effective-config как 2.58.249.
6. **Секреты** — в логах старта и манифесте нет секретоподобных значений (R17).
7. **Диск** — `python manage.py disk audit`, затем `disk cleanup --apply`
   (deploy-пул keep=2); свободное место зафиксировано; временные артефакты удалены.
8. **Inspector projection** — три реальных инициативных хода видны одной цепочкой
   (`flow=initiative`, L1/tools/контекст):
   - доставленный текст — `delivery success`, реальные `tg_message_ids`;
   - сбой отправки — `context failed`, `delivery skipped` c payload `failed`
     (не пустой ход);
   - реакция — успешная: `delivery success`, `channel=react`;
     отказанная: `silent` + фактический код (`forbidden`/`rate_limited`/…),
     без `delivery success` и без события манифеста доставки.
9. **Готовность отката** — `af8de2ac6` (2.58.249),
   `release_manifest.py --effect rollback`, код-онли.

## 9. Ограничения доказательств

- Всё проверено на локальном кандидате с тестовыми двойниками Telegram-транспорта;
  production effective-state и реальная доставка — postdeploy DevOps.
- Мутация M3 выжила (объяснение в §4); инвариант закрыт независимыми пробами P1/P2.
- Manifest `previous_*` локально `null`.
- Визуальный гейт не применялся: `web/**` в дельте отсутствует.
- Временные probe-скрипты и подменённые pre-fix блобы удалены/восстановлены;
  рабочее дерево релиза и базы после ревью чистое (blob-равенство проверено).
