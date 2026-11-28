# Дополнение итогового отчёта — закрытие `E503-REPORT-F1`

- Задача: `p0-embed-503-failover` (ticket `P0-EMBED-503-FAILOVER`), строка **`E503-REPORT-01`**
  (`MAN-E503-45`, slice `E503-ACCEPT`), карта `plans/features/p0-embed-503-failover/requirements-map.json`.
- Основание: независимое пост-деплойное ревью
  `plans/features/p0-embed-503-failover/evidence/review-postdeploy-r1.md`
  (sha256 `486e467054706ef8cd9ec524cdea65923ef20e6c8b35ef94259a00292393f9af`), вердикт
  **Needs Fixes (только документация)**, finding `E503-REPORT-F1`: §5 корректен для выката
  2.58.230, но как финальный отчёт не отражает рецидив 20:34–20:48Z, корректив 2.58.231 и
  закрытие на 2.58.232.
- Роль/полоса: документальная. Продуктовый код, тесты, DDL, деплой, SSH, прод-записи, вызовы
  провайдеров/LLM не затрагивались. Карты (`requirements-map.json`,
  `requirements-map-postdeploy.json`), `plans/progress_scope.json`, `plans/workflow_state.md`,
  `plans/current_task.md` не изменялись (их обновляет Orchestrator).
- Дата оформления: 2026-11-28 (локально +12). Факты инцидента — на `2026-11-22T01:06Z`
  (окно закрытия 2.58.232).

## 1. Что изменено

Единственный изменённый файл:

`plans/features/p0-embed-503-failover/evidence/release-2.58.230/binding-2026-11-22.md`

- добавлен указатель после §5(5) — «Финальное состояние инцидента — §5bis ниже» — чтобы пункты
  (3)/(5) §5 не читались как финальные;
- добавлен раздел **§5bis «Рецидив 20:34–20:48Z, корректив 2.58.231 и закрытие на 2.58.232»**
  с пунктами (a)–(e), каждый с путём источника и его sha256;
- тело §5 ((1)–(5)) и §8 (gate-история) не переписывались: §5 остаётся исторической записью
  выката 2.58.230, §5bis явно замещает его финальные числа.

Вариант «отдельный файл `final-report-2026-11-22.md`» не выбран: строка карты и остальные строки
уже указывают evidence-артефактом именно на этот binding, поэтому §5bis в нём не меняет
`artifact_path` ни одной строки и не создаёт второй «итоговый отчёт».

| Артефакт | Было | Стало |
|---|---|---|
| `evidence/release-2.58.230/binding-2026-11-22.md` | `27e163db8b09e85f0d86b220cccb4253076eef490d03b0ca235bda252b880367` | **`de3a376dba7451303bdf45b3af27ac001be2f00a1adf0e7f74dc701c6f1ac154`** |

## 2. Пункты (a)–(e) и их источники

| Пункт | Содержание в §5bis | Источник (путь + sha256) |
|---|---|---|
| (a) | рецидив 20:34–20:48Z: 40 `embed transport error` (`alias=primary`/`apinet.cloud`, PID `3041591`), ~10 логических операций × 4 попытки (+ операция 20:49:00–11), 5 text-only фактов (37348–37352), 2 FTS-fallback, tick `processed=0`; обе Google-группы spend-parked до `00:05Z`; в окне 18:35–21:35Z — 113 transport error при 1 `embed leg unavailable` и 33 raw-строках `EmbeddingRetriesExhausted`; причина — D1 early-return в `_mark_transport_failure()` | `evidence/postdeploy-2026-11-22.md` §2/§3/§5/§6/§7/§9.1 — `c3ff4ed65c3a60892fb6aeaa3412045dd68ec6051f3c29ab23121be0d42e334e`; `evidence/postdeploy-2026-11-22.json` — `46c9def6b8220ce2c760dc12148376d2b03dfc2080b3207fef91660ae8dfbe60`; `evidence/postdeploy-fix.md` §1 — `8f600023ec6e8afecb373ff40e3ef316d90d55187c799fa3ad654bc4d54f8ab4` |
| (b) | корректив 2.58.231 @ `7a4d5724da04fd34821584717d63657f6fc53a50`: D1 парковка отказавшей ноги при наличии другой *сконфигурированной*, D2 bounded P2-probe spend/daily-парковки (1 попытка, ≥900 s/группу), D3 без спина; live: `primary ×1` → park 60 s → обе Google-ноги 200/50 → +200 векторов, tick #2 без HTTP к Google; RED 11F/8P → GREEN 19/19, мутации M1/M2/M3 убиты | `evidence/release-2.58.231/deploy-2.58.231.md` §1/§6/§7/§8/§9/§14.1/§14.2 — `6e9a516d2cd88c7d572deb228c2b5c03fe4ada8f3e4aaee4c9ebb77d58be852b`; `…/release-2.58.231/deploy-2.58.231.json` — `33a3b8cc58cce70a0d820a35f967acaf1552fa819a2071af909bef184bc363e6`; `evidence/postdeploy-fix.md` §2/§3/§4 — `8f600023…d54f8ab4`; `…/release-2.58.231/binding-postdeploy-2026-11-22.md` §3 — `6552bc192c4c2a5547f01d952c547f9d75576f3f9f7854d9ceb7e82884ca36eb`; ревью: `postdeploy-fix-review-r1.md` — `951368262c217fad0666ac3b577b966dfc23f306a35af0e94d7be20304d62a09`, `release-2.58.231/delta-review-r1.md` — `53612780f369ada45445b246c2102dec38e1a3f3ecd99e29de549e83edecbf56` |
| (c) | закрытие на 2.58.232 @ `462568ed7662cf5786a543bce8ecb6618e073c87`: `graph_facts_vec` 32 164 → **32 364** → **32 364**; eligible missing 4 510 → 4 310 → **4 395**; `vec_max_rowid` 32 842 → 33 042; `EMBED_API_FAILED` 24 h = 0; KNN fact **32 843 rank 1 / distance 0.0**; tick `primary ×1`, `processed=0`, без спина; условия `> 32 014` и `< 4 660` выполнены | `plans/features/mod-acl-ux-01/evidence/m4c/c2/release-2.58.232/deploy-2.58.232.md` §1/§9/§10/§14/§15 — `1a431a49f2621fcf46cd78e04bb1bd1b8fb020fbda9ab81a5bbee73cd5a6259a`; `…/release-2.58.232/deploy-2.58.232.json` — `6b59b50a00a4cdf93c9e48c092ebd86ed07a920ed334be9c7ed06b09100ca117`; `…/release-2.58.231/binding-postdeploy-2026-11-22.md` §12 — `6552bc19…ca36eb` |
| (d) | «failover исправлен» ≠ «apinet работает»: failover исправлен и проверен (1 попытка/операцию, парковка, bounded probe, реальные 200 вектора, KNN rank 1); `apinet` 503 внешний на пробах 21:22Z / 23:06Z / в окне выката 2.58.232; Google 429 `kind=spend` внешний, обе группы `exhausted` до `2026-11-23T00:05Z`, ключи валидны; полный дренаж не заявлен (остаток 4 395) | те же `postdeploy-2026-11-22.md` §8.1, `release-2.58.231/deploy-2.58.231.md` §9/§14.3, `release-2.58.232/deploy-2.58.232.md` §11/§14/§16, `binding-postdeploy-2026-11-22.md` §12 (хеши выше) |
| (e) | что осталось наблюдением, а не блокером: следующий tick после `2026-11-23T00:05Z` и дренаж остатка 4 395; N01 (`BL-EMBED-POSTDEPLOY-R1-N01`), N02 (`…-N02`), `BL-REL231-NB01/02/03`, `BL-E503-GOOGLE-SPEND-429`, `BL-E503-APINET-JOURNAL`; `EXP-E-TRUNC-01`/`EXP-E-LAG-01` остаются PENDING в `smart-execution-reliability-01` и в P0 не входят | `…/release-2.58.231/binding-postdeploy-2026-11-22.md` §5/§8/§12 — `6552bc19…ca36eb`; `release-2.58.232/deploy-2.58.232.md` §14/§16 — `1a431a49…a6259a`; `plans/backlog.md` |

Числа перенесены дословно из перечисленных артефактов, без пересчёта и без подстановки
отсутствующих значений.

## 3. Точность формулировок (осознанные уточнения)

1. **33 `EmbeddingRetriesExhausted`.** В `review-postdeploy-r1.md` это число отнесено к окну
   20:34–20:48Z. По `postdeploy-2026-11-22.md` §2 оно посчитано для окна форензики
   18:35–21:35Z (raw-строки, включая traceback; первая 18:37:04 — старый PID, последняя
   21:09:49 — новый). Отдельного счётчика именно за 20:34–20:48 в evidence нет, поэтому в §5bis
   указано точное окно счётчика, а число операций в окне владельца дано по журналу (40 transport
   error / ~10 логических операций × 4 попытки + операция 20:49:00–11). Значение 33 не
   подставлялось в чужое окно.
2. **Провенанс кода корректива.** `postdeploy-fix.md` описывает fix-кандидат `7171a227d`, а
   deployed 2.58.231 — `7a4d5724d` (content tip `08d213b5f`). Проверено в этом оформлении:
   `git rev-parse <rev>:services/embedding_control_plane.py` = `62f88833382181056f0cac13a91c9d8a2bc7398d`
   на `7171a227d`, `08d213b5f`, `7a4d5724d` и `462568ed7` (`git diff --stat` между ними по этому
   файлу пуст). При этом `git merge-base --is-ancestor 7171a227d 08d213b5f` даёт rc=1, поэтому
   утверждается **только побайтовое совпадение блоба**, а не ancestry.
3. **Числа §5(3) не «исправлены» задним числом.** 31 814 vec / 4 367 missing остаются как факт
   T2 2.58.230; финальные значения и причина их изменения вынесены в §5bis(c) с указанием, что
   дренаж шёл и на процессе 2.58.231 между 23:15Z и 00:47Z (+150), затем 429 в 00:14Z снова
   припарковал группы.

## 4. Влияние на хеши и что должен обновить Orchestrator

Старый sha256 binding `27e163db…880367` встречается в `requirements-map.json` **9 раз**
(строки 172, 276, 381, 530, 569, 618, 683 — evidence других строк; 722 — evidence-запись
`E503-REPORT-01`; 747 — `release.binding_sha256`), а также в историческом
`evidence/review-postdeploy-r1.md:16` (артефакт Reviewer — не редактируется) и в настоящем
дополнении (как «было»).

Из этого следует (проверено фактическим прогоном гейта, read-only):

- `requirements_gate.py check --stage release --candidate d86bf66d4… --deployed-commit d86bf66d4…`
  → `FAIL: E503-REPORT-01: no candidate-bound evidence points to an existing repo artifact`;
  `stage=release inventory=15 manual=6 scoped=13 errors=1`. То есть после изменения binding
  единственная ставшая красной строка — `E503-REPORT-01`: её evidence-запись (строка 722) должна
  получить sha256 `de3a376dba7451303bdf45b3af27ac001be2f00a1adf0e7f74dc701c6f1ac154`.
- `--stage delivery --strict-evidence` → `errors=3`, все по `E503-REPORT-01`
  (`no candidate-bound evidence points to an existing repo artifact` — следствие того же
  расхождения хеша; `missing candidate-bound independent Reviewer approval` и
  `missing candidate-bound implementation evidence` — ожидаемое состояние до независимого
  ре-ревью этого дополнения).
- Остальные 7 строк, чьи evidence-записи ссылаются на этот же файл (строки 172, 276, 381, 530,
  569, 618, 683), гейт release/delivery **не покраснели**: их записи имеют `type: test/live` и
  хеш не сравнивают. Их `artifact_sha256` — устаревшие метаданные, которые желательно освежить,
  но они не блокируют гейт; `release.binding_sha256` (строка 747) гейтом также не проверяется.
- `row_semantics.report` (строка 759) сейчас утверждает, что строка закрыта «binding §5» — текст
  стоит обновить на «binding §5 + §5bis (финальное состояние)», чтобы карта не расходилась с
  артефактом.
- `evidence/delivery-receipt-2026-11-28.txt` (sha256
  `685c2b5cd397541f98ee8d5ad30caed140de352171bd1962d08d58895c77a412`, сейчас
  `FAIL: E503-REPORT-01: missing candidate-bound independent Reviewer approval`) перевыпускается
  Orchestrator'ом после ре-ревью.

Обновление карты, `release.binding_sha256`, текста `row_semantics.report` и перевыпуск
delivery-receipt — за Orchestrator; по прямым указаниям задания я их не трогал.

## 5. Выполненные проверки (что реально сделано)

- Прочитаны все цитируемые артефакты; sha256 пересчитаны локально `Get-FileHash -Algorithm SHA256`
  и совпали с зафиксированными в binding §7, binding-postdeploy §10 и в `review-postdeploy-r1.md`
  (в т.ч. `postdeploy-2026-11-22.md` = `c3ff4ed6…e334e`, `deploy-2.58.231.md` = `6e9a516d…e852b`,
  `deploy-2.58.232.md` = `1a431a49…a6259a`).
- `git cat-file -t` подтвердил существование коммитов `7a4d5724d` и `462568ed7`; сообщения —
  «docs(release): 2.58.231 assembly…» и «docs(release): 2.58.232 assembly… (M4C C2)».
- Git-сверка блоба `services/embedding_control_plane.py` (см. §3.2).
- Гейты (read-only, `.venv\Scripts\python.exe <OPENCODE_CONFIG>/tools/requirements_gate.py`):
  `--stage release` по `requirements-map.json` → `errors=1`, только `E503-REPORT-01`
  (`no candidate-bound evidence points to an existing repo artifact`); `--stage delivery
  --strict-evidence` → `errors=3`, все по `E503-REPORT-01`. Это подтверждает §4 и показывает,
  что расхождение хеша затрагивает только эту строку.
- `git status --porcelain`: мои изменения — только `binding-2026-11-22.md` (+ этот файл).
  Три чужих незакоммиченных `requirements-map.json` (`p0-admin-cache-toggle-save`,
  `p0-init-meme-ux-diag`, `smart-corrective-01`) существовали до работы и не затрагивались.
- Не запускалось: деплой, SSH, прод-записи, SQL по прод-БД, вызовы провайдеров/LLM, тесты
  продуктового кода (изменений кода нет).

## 6. Оценка по `E503-REPORT-F1`

**По моей оценке finding закрывается содержательно.** Все пять пунктов требуемого дополнения
присутствуют с фактическими числами и ссылками на существующие evidence-артефакты с sha256;
числа соответствуют §12 `binding-postdeploy-2026-11-22.md` и §9/§10/§14 `deploy-2.58.232.md`;
разделение «failover исправлен ≠ apinet работает» сохранено и подкреплено статусом на момент
закрытия; наблюдения отделены от блокеров.

Что остаётся **вне моей компетенции**: строка `E503-REPORT-01` не становится VERIFIED этим
файлом. По `review-postdeploy-r1.md` («Что остаётся», п. 2–3) нужен узкий независимый re-review
дополнения (только текст, ссылки и совпадение чисел), после чего карта и delivery-receipt
пересчитываются Orchestrator'ом. До этого `engineering_delivery=FAIL` по этой строке — корректное
состояние.
