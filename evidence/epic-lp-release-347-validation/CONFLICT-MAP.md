# CONFLICT-MAP — 2.58.347

## Итог: конфликтов нет

Ни один merge не остановился, ни один файл не разрешался вручную. Причина
структурная: три одобренных среза трогают **непересекающиеся** множества
путей.

| Срез | Пути |
|---|---|
| moderation `74fcbadc` | `bot.py`, `handlers/shop_panel.py`, `services/chat_prompts.py`, `services/prompt_registry.py`, `services/shop_moderation_intake.py`, `services/shop_moderation_intent.py`, `services/shop_panel_store.py`, `tests/test_moderation_final_accept_fix_255a.py` |
| shortfall `95f95842` | `services/managed_directives.py`, `services/shop_execution.py`, `tests/test_shop_task_delivery_state.py` |
| shop UI `8b55a0d1` | `tests/js/shop_ui_test.js`, `tests/test_shop_ui_css_320.py`, `tests/test_shop_ui_rebuild_fix_255a.py`, `tools/ui_voting_timers_admin_e2e.py`, `web/app.js`, `web/index.html`, `web/static/app.css` |

Пересечение множеств пусто (18 уникальных путей, ни одного общего). Вне
срезов остаётся только release-bump (`config/settings.py`,
`plans/docs/param-registry-round1025.meta.md`), который применён **после**
всех merge — он не конкурирует ни с одним fix-файлом.

## Merge по шагам

| Merge | Parents | Конфликты | Результат |
|---|---|---|---|
| `bc7b4582` | `255a8d14` + `74fcbadc` | нет | tree `43e547f6` == tree fix 1 (точное совпадение) |
| `cc986e87` | `bc7b4582` + `95f95842` | нет | tree `bb58e8b0` (база + fix1 + fix2) |
| `776e634e` | `cc986e87` + `8b55a0d1` | нет | tree `d8e9aff4` == независимый patch-oracle |

## Верификация отсутствия потерь

1. **Побайтовая сохранность среза.** `git diff <fix> HEAD -- <пути fix>` = 0
   для всех трёх (см. `HISTORY.md`).
2. **Независимый oracle.** Наложение трёх `git diff base..fix` на индекс базы
   даёт ровно tree merge-3 (`d8e9aff4`).
3. **Отсутствие посторонних изменений.** `changed-files-vs-base.txt` — ровно
   20 путей, из них 18 из срезов и 2 из bump.
4. **Семантика не менялась.** Merge-коммиты не содержат собственных правок:
   их tree собирается git'ом из parents, а oracle доказывает эквивалентность
   прямому наложению diff'ов.

## Замечания, не являющиеся конфликтами

- **Стале-пин factory-набора на базе.** На `255a8d14`
  `FACTORY_SET_SHA256_12 = cc3004e9b28f`, а фактический отпечаток набора —
  `2df213e3f4e7` (расхождение). Одобренный moderation-срез поднимает seal
  `shop.moderation.intent` до `intent-09` и пересчитывает factory pin до
  `e6ba78788034`, который совпадает с фактическим отпечатком на candidate.
  Это **починка** существующего расхождения, а не побочный эффект merge: она
  входит в одобренный commit `74fcbadc` и подтверждена тестами
  (`test_task_plan_prompt_pins_match_registry`: FAIL на базе, PASS на
  candidate).
- **Blank line at EOF** в `tests/test_moderation_final_accept_fix_255a.py`
  (`git diff --check`). Предупреждение присутствует уже в самом одобренном
  коммите `74fcbadc` (`git diff --check 255a8d14 74fcbadc` даёт ту же строку)
  и не вносится сборкой. Файл не правился, чтобы не менять одобренные байты.
