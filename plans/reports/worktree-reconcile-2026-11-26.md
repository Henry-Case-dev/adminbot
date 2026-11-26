# Сверка рабочих деревьев и временных каталогов — 2026-11-26

Операция: плановая lifecycle-гигиена WorkspaceData (не аварийная; свободного места было 131.8 ГБ).
Планировочный корень `C:\Code\Python\adminbot` (master `2314e2ae1`) не изменялся, кроме этого отчёта.
Ни один branch ref не удалён, `--force` не применялся, production/SSH/деплой не затрагивались.

## Метод

1. `git worktree list --porcelain` → 33 записи (main + 32 агентских дерева).
2. Для каждого: branch, HEAD, `git status --porcelain`, `git merge-base --is-ancestor` относительно `master`, `origin/master` и всех `refs/heads/release/*` + `refs/remotes/origin/release/*` (`git for-each-ref --contains`), плюс `git cherry -v <release-tip> <branch>` для patch-эквивалентности.
3. Критерий съёмки: чистое дерево (допускалось удаление только доказанно дублирующих untracked-файлов и кэшей) **и** работа уже вошла в релизную линию (ancestor релизного tip либо все коммиты patch-эквивалентны).
4. Удаление только `git worktree remove <path>` без `--force`; затем `workflow_housekeeping.py unit-close ... --apply`.

Важное уточнение по достижимости: локальный `master` — планировочная/документационная линия и **не** содержит runtime (см. `plans/workflow_state.md`, запись 2026-11-15). Авторитетная продуктовая линия — цепочка `release/*`; её верхушка на момент проверки — `release/mod-acl-m1c-2.58.252` = `b5bb71c7`. Ни одно из деревьев не является потомком `master`/`origin/master` (`master=1` у всех), поэтому достижимость оценивалась по релизной линии.

## Зарегистрированные рабочие деревья (32)

| # | Путь (сокращён) | Branch | HEAD | Вердикт | Причина |
|---|---|---|---|---|---|
| 1 | embed-identity-compat-…-1d939d6c | fix/embed-simplify-2026-11-24 | 87b4c96c | REMOVED | 1 untracked review-файл байт-идентичен и отслеживается в каноне; 2 коммита patch-эквивалентны релизному tip |
| 2 | embed-identity-compat-…-79894eae | feat/model-swap-2026-11-25 | f2a4b642 | REMOVED | полностью чисто; ancestor релизного tip |
| 3 | embed-simplify-2-58-241-…-71fe4a5e | release/embed-simplify-2.58.241 | 3f42cfdd | REMOVED | 1 дублирующий evidence-файл; ancestor релизного tip |
| 4 | exp-e-lag-sched-…-338cdbce | fix/exp-e-lag-sched-2026-11-25 | 70044b58 | REMOVED | дерево без изменений и ignored-файлов; 3 коммита patch-эквивалентны |
| 5 | mod-acl-ux-01-…-75a10b81 | feat/mod-acl-m1c | 681bf976 | RETAINED | защищённая линия m1c; 6 untracked review-файлов |
| 6 | mod-acl-ux-01-…-a833f258 | release/mod-acl-m1b-2.58.251 | ffdc6ead | RETAINED | защищённая линия m1b-release |
| 7 | mod-acl-ux-01-…-ed629f84 | feat/mod-acl-m1b | b070382b | RETAINED | защищённая линия m1b; 1 untracked review-файл |
| 8 | mod-acl-ux-01-…-f68d0448 | release/mod-acl-m1c-2.58.252 | b5bb71c7 | RETAINED | защищённая линия m1c-release (верхушка релизной цепочки) |
| 9 | p0-answer-finalization-… | fix/p0-answer-finalization | 6f8b2dfa | REMOVED | только `.pytest_cache/`; 3 коммита patch-эквивалентны |
| 10 | p0-embed-empty-input-… | fix/p0-embed-empty-input | 8298c79b | REMOVED | полностью чисто; 2 коммита patch-эквивалентны |
| 11 | p0-goal-media-… | fix/p0-goal-media | c0dc8349 | REMOVED | ignored `local_database.db` = 0 байт; 2 эквивалента |
| 12 | p0-media-bind-f2-… | fix/p0-media-bind-f2 | 6b8795d2 | REMOVED | кэши, пустой `backups/`, 0-байтная БД; 1 эквивалент |
| 13 | P0-MEDIA-F1-… | fix/p0-media-phantom-intent | 170f70e3 | REMOVED | кэш + 0-байтная БД; 3 эквивалента |
| 14 | p0-memory-relevance-… | fix/p0-memory-relevance | 39ba8bd4 | REMOVED | полностью чисто; 6 эквивалентов |
| 15 | p0-trigger-force-… | fix/p0-trigger-force | f6d7f4fc | REMOVED | только `.pytest_cache/`; 5 эквивалентов |
| 16 | qngen-p5b-2026-11-24-… | feat/qrng-ibm-p5b-2026-11-24 | 8ac5b927 | REMOVED | 1 неэквивалентный коммит (P5A IBM adapter) проверен по содержимому: `IbmError`, `_default_qiskit_service`, `SETTING_IBM_*`, `qiskit-ibm-runtime==0.52.1` присутствуют в релизном tip |
| 17 | qrng-ibm-p5b-2-58-242-… | release/qrng-ibm-p5b-2.58.242 | b9cc111a | REMOVED | ancestor релизного tip |
| 18 | qrng-ux-… | release/qrng-ux-2.58.244 | 5621bda8 | REMOVED | ancestor релизного tip |
| 19 | release-2-58-246-… | release/2.58.246 | 78abc866 | REMOVED | ancestor; ignored 0-байтная БД |
| 20 | release-model-swap-… | release/model-swap-2.58.245 | e3467ccb | REMOVED | полностью чисто; ancestor |
| 21 | release-p0-2-58-247-… | release/p0-2.58.247 | f2cb38c8 | REMOVED | кэш + 0-байтная БД; ancestor |
| 22 | release-p0-2-58-248-… | release/p0-2.58.248 | b01138b5 | REMOVED | 1 дублирующий evidence-файл + 0-байтная БД; ancestor |
| 23 | unified-reply-…-4b645e38 | release/ur-gb-2.58.250 | a64ecb89 | RETAINED | относится к защищённой линии ur-gb (сборка релиза ur-gb), дерево чистое |
| 24 | unified-reply-…-810d0bf4 | fix/ur-c-clock-2026-11-25 | a200b8c9 | REMOVED | кэши + `var/` со stub-картинками; ancestor |
| 25 | unified-reply-…-b6d998ac | release/ur-f-2.58.249 | af8de2ac | REMOVED | 1 дублирующий evidence-файл; ancestor |
| 26 | unified-reply-ur-28-4-… | feat/ur-28-4-2026-11-25 | c5884b54 | REMOVED | полностью чисто; 9 эквивалентов |
| 27 | ur-c-clock-2-58-240-… | release/unified-reply-ur-c-clock-2.58.240 | 6782710c | REMOVED | кэши; ancestor |
| 28 | ur-f-params-… | feat/ur-f-params | 55cd1b4b | REMOVED | только `.pytest_cache/`; 5 эквивалентов |
| 29 | ur-gb-rows-… | feat/ur-gb-rows | dcbe2bf1 | RETAINED | защищённая линия ur-gb-rows |
| 30 | vmq-onto-01-…-89c834ad | feat/qrng-ux-2026-11-25 | eecfdd14 | REMOVED (регистрация и дерево) | ancestor релизного tip; пустой каталог остался заблокированным — см. «Остатки» |
| 31 | vmq-rc-2-58-243-… | release/vmq-rc-2.58.243 | 10f7c0f5 | REMOVED | дублирующий evidence-файл + кэш; ancestor |
| 32 | vmq-slice-d-base-…-ebe13480 | DETACHED | 2b419aa2 | RETAINED | незакоммиченная работа: изменены `tests/test_memory_period_vector_leg.py`, `tests/test_vmq_mem_period_intent.py`, untracked `tests/test_vmq_mem_slice_d.py`, `tests/fixtures/vmq_slice_d_labeled.json` (в каноне отсутствуют) |

Итог: удалено 25, сохранено 7.

## Незарегистрированные каталоги на диске (14)

Каталоги без `.git` — остатки ранее снятых деревьев (частично удалённые копии и пустые каталоги).

Проверка уникальности: все 14 493 файла прогнаны через `git hash-object` + `git cat-file --batch-check`.
14 483 блоба присутствуют в локальном object store (содержимое восстановимо из git, ветки сохранены).
Не найдены 10 экземпляров 3 блобов — это stub-файлы рантайм-кэша `var/cover_style_recovery/*_styled.jpg` размером 0–100 байт (не свидетельства).

| Каталог | Файлов | Объём | Вердикт |
|---|---|---|---|
| nostalgia-parent-9f862b0f | 4059 | 246.2 МБ | REMOVED |
| unified-reply-41500c30aca7-0d701a6b | 4900 | 328.0 МБ | REMOVED |
| vmq-onto-01-3689dd92710d-b1 | 2139 | 67.5 МБ | REMOVED |
| RERANK-DEFAULT-fbdc2347e58b-ec6b1663 | 1468 | 48.4 МБ | REMOVED |
| self-diag-01-0ccfa8fbf52b-6c528e0f | 1297 | 39.4 МБ | REMOVED |
| smart-execution-reliability-01-…-dd3d5aa9 | 630 | 22.3 МБ | REMOVED (только stub-кэш не восстановим) |
| mod-acl-m4a-2-58-210-…, qrng-p4-…, smart-corrective-01-…, smart-execution-reliability-01-…-cfc5172f, unified-reply-…-fdfa4344, ur-f-inspector-…-edd55ae9, voice-transcription-recovery-0-… | 0 | 0 | REMOVED (пустые) |

## Временные каталоги intelligence

| Каталог | Содержимое | Вердикт |
|---|---|---|
| `temp/intelligence/adminbot-ccef72c25768` | 6.4 ГБ: `pycache/` 3.7 ГБ, `tmp/` 2.7 ГБ (pytest-tmp, pip-кэши, профили playwright, probe-скриншоты) | RETAINED — это **действующий TMPDIR/TEMP** текущего workflow (`$env:TMP` указывает сюда), свежие записи за минуты до проверки |
| `cache/intelligence/adminbot-ccef72c25768/repo-intel.sqlite3` | 318.7 МБ | RETAINED — живой код-индекс канонического репозитория (перестраиваемый кэш, но используется сейчас) |
| 23 каталога `temp/intelligence/<worktree>-<hash>`, привязанных к снятым деревьям | ~1.69 ГБ (tmp/data-gym-cache, pytest-tmp, пустые lanes/pycache) | REMOVED — владелец удалён, простояли >30 мин |
| `mod-acl-ux-01-…-75a10b81-…`, `mod-acl-ux-01-…-a833f258-…`, `unified-reply-…-4b645e38-…`, 5× `ur-gb-rows-*` | 2.4 ГБ | RETAINED — принадлежат защищённым/живым линиям |
| `basetip-…`, `oldtip-…`, `deploy250-…`, `ur284-redcheck-…`, `vanilla-dream-…` | ~0.36 ГБ | RETAINED — не привязаны к снятым деревьям (вложенные/чужие корни, свежий deploy-scratch) |

## Managed runs (эпик mod-acl-ux-01)

| Run | Содержимое | Вердикт |
|---|---|---|
| `runs/…/probe-64a3cc05db` | 9.5 МБ, 67 файлов: скриншоты w2c/mutation, `m4a-e2e-report.json`, `w2c-6vp*.json` (20.11) | RETAINED — на каталог ссылаются закоммиченные свидетельства `plans/features/mod-acl-ux-01/evidence/m4a/w2c/fix-card-height/review-card-height-r1.md` и `…/release-2.58.222/delta-review-r1.md` |
| `runs/…/probe-7c471c7457` | 2.8 МБ, 22 файла: probe/mutation-данные, скриншоты (20.11) | RETAINED — те же ссылки в закоммиченных свидетельствах; PID-файлы `serve.pid`/`serve_m4a.pid` указывают на уже завершённые процессы (не живы) |

## Результат

- Удалено: **25 зарегистрированных деревьев** + **13 незарегистрированных каталогов** + **23 каталога intelligence-scratch**.
- Освобождено: **25 315 356 672 байт ≈ 23.6 ГиБ** (свободно 131 802 054 656 → 157 117 411 328).
  - деревья: ≈ 20 465 МБ;
  - residue-каталоги: 751.8 МБ;
  - intelligence-scratch: ≈ 1 690 МБ.
- `git worktree list --porcelain`: было 33 записи → стало **8** (main + 7).
- `workflow_housekeeping.py inventory`: было 46 owned-записей → стало **11** (2 run, 2 intelligence-пара, 6 деревьев + 1 неполная регистрация `vmq-onto-01/qrng-ux-2026-11-25`).
- `unit-close --apply` подтвердил `cleanup_complete: true` для 30 закрытых юнитов (25 деревьев + 11 остаточных регистраций − повторы); не закрыт только `vmq-onto-01/qrng-ux-2026-11-25` (retained=1).

### Остатки (заблокированы ОС, не удалены)

- `worktrees/…/vmq-onto-01-3689dd92710d-89c834ad` — запись worktree и содержимое удалены, каталог пуст (0 файлов, 0 байт), но удаление каталога отклонено Windows («используется другим процессом»). Не является worktree `git`; исчезнет при следующей итерации гигиены.
- `temp/intelligence/vmq-onto-01-3689dd92710d-89c834ad-812b4355370c` — остался один 0-байтный `tmp/*.tmp`, удаление каталога также заблокировано; поэтому `unit-close` для юнита `qrng-ux-2026-11-25` сохранил регистрацию (retained=1).

### Сохранено намеренно

- Защищённые линии: `m1c` (`…-75a10b81`), `m1b` (`…-ed629f84`), `m1b-release` (`…-a833f258`), `m1c-release` (`…-f68d0448`), `ur-gb-rows` (`ur-gb-rows-8d5606de2609-f35bd3b8`), а также сборка релиза ur-gb (`unified-reply-…-4b645e38`).
- `vmq-slice-d-base-…` — незакоммиченная работа (detached HEAD `2b419aa2`).
- Действующий TMPDIR и живой код-индекс канонического репозитория.
- Два managed run, на которые ссылаются закоммиченные свидетельства.

### Проверки

- Перед каждым удалением — повторная проверка `git status --porcelain --ignored=matching`; удалялись только `.pytest_cache/`, 0-байтные `local_database.db`, пустой `backups/`, stub-кэш `var/` и untracked evidence-файлы с побайтовым совпадением SHA256 с каноническим репозиторием (все они там отслеживаются git).
- Каждый `git worktree remove` выполнялся без `--force` и вернул `rc=0` (кроме заблокированного каталога), каталог после удаления отсутствует.
- Ветки не удалялись; `plans/**` канонического корня не изменялся, кроме этого отчёта.
