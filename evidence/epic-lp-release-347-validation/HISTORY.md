# HISTORY — сборка 2.58.347

Сборка велась в чистом worktree от `255a8d143cc13b577590b9c6b2e68048c35c23a0`
(tree `9cbfeee4`). Три независимо одобренных fix-коммита влиты
последовательными настоящими merge-коммитами (`--no-ff`), затем один
release-bump. Ни rebase, ни cherry-pick, ни squash: каждый одобренный commit
остаётся родителем merge-коммита в опубликованной истории.

## Граф

```
* 7a0694942 release(2.58.347): combined moderation r3 + shortfall R11 + shop UI; version bump
*   776e634e8 merge(web): shop UI M1-M4 plus 320 admin status clip fix (8b55a0d1 / 262afbad)
|\
| * 8b55a0d18 fix(shop): keep long admin status values inside 320 viewport
| * 1f977c192 fix(shop): mobile nav, admin intake run, scope chip, active truth
*   cc986e870 merge(shop): failed/unknown run must not complete a paid task (95f95842 / c0e8678d)
|\
| * 95f95842e fix(shop): failed/unknown run must not complete a paid task (R11-F1)
*   bc7b45829 merge(moderation): MODERATION-FINAL-ACCEPT-01 r3 (74fcbadc / 43e547f6)
* 74fcbadcf fix(moderation): separate named action from parameter-only card reply
* d08e88532 test(moderation): exercise typed target codes through the foreign-card handoff
* 5eab319cb fix(moderation): keep card action, typed target codes and delivery on foreign-card replies
* be0b06487 fix(moderation): complete natural target, continuation and reverse checkout
```

Точные SHA, parents и trees — `git-identity.txt`.

## Почему последовательные merge, а не один octopus

- Каждый срез получает собственный merge-коммит с явным сообщением и
  ссылкой на точный approved tree; при разборе регрессии видно, какой срез
  пришёл в каком коммите.
- Merge-коммиты сохраняют нетронутыми ветки/commit'ы одобренных fix'ов
  (`74fcbadc`, цепочка `be0b0648…`, `95f95842`, цепочка `1f977c19…`).
- Дерево каждого merge проверено независимо (см. ниже), поэтому
  последовательность не влияет на результат.

## Независимый oracle дерева

Временный index (`GIT_INDEX_FILE`), `git read-tree` базы и применение трёх
патчей `git diff base..fix` через `git apply --cached` дали дерево
`d8e9aff454599d495ff16ac1707f6d7ed1e7a173` — ровно tree merge-3, собранного
git'ом. Совпадение доказывает, что merge не разрешал конфликты «вручную» и не
терял/не добавлял строк: результат равен прямому наложению трёх одобренных
diff'ов на базу.

```
oracle tree = d8e9aff454599d495ff16ac1707f6d7ed1e7a173
merged tree = d8e9aff454599d495ff16ac1707f6d7ed1e7a173
TREE-EQUIVALENT: PASS
```

## Побайтовая сохранность каждого fix'а

Для каждого fix: `git diff <fix> <candidate> -- <пути этого fix>` пуст.

| Fix | Путей | Отличий на candidate |
|---|---|---|
| `74fcbadc` moderation | 8 | 0 |
| `95f95842` shortfall | 3 | 0 |
| `8b55a0d1` shop UI | 7 | 0 |

Пересечений по файлам между срезами нет, поэтому merge чистый по построению;
проверка выше подтверждает это фактически.

## Состав по срезам

| Срез | Что несёт |
|---|---|
| moderation r3 `74fcbadc` | `action_named` (parameter-only reply наследует действие карточки, явно названное другое действие отменяет черновик и уходит в обычный L1/Writer), typed target-коды сохраняют действие карточки, failed handoff отменяет обе половины черновика; seal `shop-moderation-intent-09` `984370f97238`, factory pin `e6ba78788034` |
| shortfall `95f95842` | durable `_runs_attempted` тратит `max_runs`; `_runs_completed` считает только полностью доставленные запуски; failed/unknown последний запуск → `failed` + `refund_attention` (один credit, одна attention-запись), не `delivered`/`stars_paid` |
| shop UI `8b55a0d1` | Mini App 320 нижняя навигация (целые подписи и счётчики), admin free intake через реальный server preview/`admin_bypass`, 320/390 scope chip, allow-list «Активные» без refund/expired, отсутствие срока вне active, `.shop-kv__row` переносит длинный admin-статус на 320 |
| bump `7a06949` | `APP_VERSION 2.58.347` + release note; pin метаданных каталога |

## Проверка неизменности постороннего

`git diff --name-status base..candidate` = 20 путей: 18 путей трёх fix'ов +
`config/settings.py` + `plans/docs/param-registry-round1025.meta.md`
(`changed-files-vs-base.txt`). Других продуктовых изменений нет.
