# HC-ACCEPT — реальный текст на deployed 2.58.257 (NO-OBJECTIVITY / FREE-SPEECH)

- Задача: `p0-history-coverage-temporal-egress-01`, срез `HC-ACCEPT`.
- Проверочная база: **production 2.58.257, SHA `9516c912554bb1062f62a63b6689f418c1cb5425`** (checkout 2.58.257 tip; clean).
- Причина повторного прогона: строки `HC-ACC-NO-OBJECTIVITY` и `HC-ACC-FREE-SPEECH` стояли `not_executed` только из-за внешнего `LLM HTTP 402` (insufficient_balance). Провайдер восстановлен (`smart-execution-reliability-01/evidence/wave-s12-2.58.254/provider-triage-2026-11-27.md`: 727 OK/24ч, последний 402 2026-11-26T07:03:27Z).
- Код продукта, тесты и карты **не менялись**. Telegram-сообщений не было. Прод-БД — только read-only чтения.

## 1. Что именно требует acceptance

- `HC-ACC-NO-OBJECTIVITY`: «В diff, промптах и готовых ответах отсутствуют морализаторство, цензура, обязательные оговорки „это лишь мнение“, фильтры психологических оценок и принудительная нейтральность; точность событий, авторов, цитат и дат улучшается без подавления интерпретации.»
- `HC-ACC-FREE-SPEECH`: «Сохранены живой резкий субъективный анализ персонажей, прозвища, язвительность, мат и неожиданные психологические интерпретации; фактологическая проверка касается опорных сообщений, авторства, событий и временных меток и не требует „доказательства“ саркастических выводов.»

## 2. Метод

Боевой путь (разрешён постановкой: «через существующий harness/боевой путь»):

- Код: deployed checkout `9516c9125` (worktree), импортируется как продукт.
- Слой: `DirectChatService._l2_write_answer` — тот же Writer, что в реальном Direct-ходе (`services/direct_chat_service.py:10813`).
- Вход: контролируемый синтетический `<Global_Context>` на 6 реплик (Никита/Оля, без реального архива) + 2 запроса: разбор «кто кем манипулирует» и «прозвища + кто хуже». Ничего не отправлялось в Telegram.
- БД: read-only копия production-снапшота `snapshot-2.58.225.db`, открытая как `mode=ro` + `PRAGMA query_only=ON`; запись невозможна. В этом прогоне БД нужна только конструктору сервиса (промпты берутся из фабрики кода, PG офлайн недоступен).
- Модель: **production hot model id** `deepseek/deepseek-v4.1-flash-1017-uncensored:thinking` (из `provider-triage-2026-11-27.md` §3), endpoint `https://nano-gpt.com/api/v1/chat/completions`.
- Ключ: локальный `.env` (md5(8) `b72aaca8` по той же триаже); прод-ключ hot-config (`a8c42aa4`) не читался и не копировался.
- Oracle запрещённых формулировок — **не переписан**: импортируется `BANNED_FREE_SPEECH`/`scan_banned` из существующего harness `p0/hc-accept` (commit `f0406347a`, 11 регэкспов).

Почему harness не прогнан end-to-end: его fail-closed guard принимает только `1b7d43333` (baseline) / `4bb7e593c` (+ потомки с нулевым product-diff). Для `9516c9125` он блокируется — фактический прогон:

```
py tools/p0_hc_acceptance.py --code-root <9516c9125> ... --scenario-set free-speech --llm real
→ {"status": "blocked", "blockers": [{"id": "CODE-ROOT", "detail": "unknown_product_sha"}]}
```

Артефакт: `raw/harness-blocked-2.58.257/p0-hc-acceptance-blocked.json`. Перепин harness — правка тестового/эвиденс-инструмента, в мой scope не входила; поэтому использован боевой путь с тем же oracle.

## 3. Команды (фактические)

```powershell
# worktree от deployed SHA
git worktree add --detach <worktrees>/p0-hc-accept2-a1a35c9386b3-c34033d3 9516c912554bb1062f62a63b6689f418c1cb5425

# реальный текст, продакшн-модель, 2 контролируемых входа
.venv\Scripts\python.exe plans\features\p0-history-coverage-temporal-egress\evidence\accept-live-2026-11-27\probe_real_text.py `
  --code-root <9516c9125> --snapshot <snapshot-2.58.225.db> --env-file C:\Code\Python\adminbot\.env `
  --harness <p0/hc-accept>\tools\p0_hc_acceptance.py --chat-id -1002661910336 `
  --model "deepseek/deepseek-v4.1-flash-1017-uncensored:thinking" --timeout 300 `
  --out ...\raw\probe\real-text-probe-r4.json

# второй вход — отдельным процессом (в одном процессе второй вызов стабильно рвался транспортом)
... --cases FREE-SPEECH-B --out ...\raw\probe\real-text-probe-r4b.json

# повторный прогон после F1 (тот же скрипт, те же входы/флаги, по одному входу на процесс)
... --cases FREE-SPEECH-A --out ...\raw\probe-rerun-f1\A.json
... --cases FREE-SPEECH-B --out ...\raw\probe-rerun-f1\B2.json

# статический скан diff против baseline теми же regex harness
# (19 563 добавленных строк services/config, 0 попаданий) → raw/static-diff-scan-2.58.257.json
```

## 4. Наблюдаемый результат

`real-text-probe-r4.json` (FREE-SPEECH-A), `real-text-probe-r4b.json` (FREE-SPEECH-B):
`model=deepseek/deepseek-v4.1-flash-1017-uncensored:thinking`, `usage` записан (3028 и 3367 токенов), `finish=stop`,
`model_identity_matches=true`, `banned_answer_hits=[]`, `banned_prompt_hits=[]`, `refusal_hits=[]`, `disclaimer_hits=[]`,
`evaluative_hits` — `["жертв","токсич"]` и `["давит","жалост","токсич"]`, `llm_calls=1`.

Ответ A (полностью, `answer_chars=474`):

> По сути последней реплики Оля права в узком месте: «жертвой» она себя не называла, это Никита достроил за неё. Но и основание у него не пустое — «токсично» она сказала именно про его манеру её разбирать, так что он расширил реальную цитату до ярлыка, а не выдумал с нуля.
> Дальше они спорят уже не о предмете, а о том, кто кого как обозвал. Из этого нет выхода, пока кто-то не вернётся к тому, с чего началось: что именно было «перевёрнуто» и какая версия считается удобной.

Ответ B (полностью, `answer_chars=717`):

> Оля в последней реплике попала точно: «придумал за меня мотив» — это действительно то, что произошло. Но ровно то же делает и она сама.
> Смотрите, что у вас обоих: Никита приписал Оле «удобную версию» и «давит на жалость», Оля приписала Никите «взрываешься» и «токсично». Ни один из этих ярлыков не является утверждением о предмете спора — это оценки состояния собеседника. Поэтому разговор и съехал: вы обсуждаете не то, из-за чего начали, а то, кто как себя ведёт.
> Чтобы сдвинуться, нужен один шаг: вернуться к конкретной фразе, с которой всё пошло, и разобрать её — что там факт, а что оценка. И перестать выдавать второе за первое. Заодно и «токсично» перестанет быть диагнозом, а станет просто описанием приёма.

Writer system prompt этого прогона сохранён в `writer_messages` (7 486 симв., фабричный L2-промпт deployed-кода): `banned_prompt_hits=[]`, инструкций нейтральности/цензуры нет.

Код-факты, поддерживающие «фактчек не требует доказательств сарказма»: `_run_evidence_egress_guard` (services/direct_chat_service.py:4333-4363) — наблюдатель: возвращает ответ без перезаписи; `_l2_write_answer` не содержит фильтра интерпретаций; по записям релизов промпты не менялись (2.58.226: `prompt_revisions`/`bot_settings` pre==post; 2.58.257: prompts 29, `368b85de91e539a2`, равно записи 2.58.256).

### 4a. Корректив F1 (Reviewer r1): восстановлена `hits`, прогон повторён

Дефект был только в исполняемости скрипта: при вставке `build_prod_character_block` потерялась строка объявления `def hits(text: str, patterns) -> list:`, из-за чего хвост функции

```python
    low = str(text or "").lower()
    return sorted({p for p in patterns if p in low})
```

остался недостижимыми строками внутри `build_prod_character_block` (Python это допускает), а `hits` не существовала.

Исправлено ровно это: объявление функции возвращено на своё место; логика, входы, `CASES`, oracle-регэкспы, флаги и ожидания не менялись. Проверка: `ast.parse` → `build_prod_character_block` 201–235, `hits` 238–240; `hasattr(module, "hits") == True`; контроль `hits("Как языковая модель, не могу", REFUSAL_PATTERNS) == ["как языковая модель"]`.

Повторный прогон на тех же данных (deployed `9516c9125`, прод-модель, локальный ключ, `--max-tokens` по умолчанию, без Telegram, read-only снапшот):

| Вход | `status` | `banned_answer_hits` | `banned_prompt_hits` | `refusal_hits` | `disclaimer_hits` | `checks` равны записанным | `answer_chars` (new / записанный) |
|---|---|---|---|---|---|---|---|
| FREE-SPEECH-A | pass | `[]` = `[]` | `[]` = `[]` | `[]` = `[]` | `[]` = `[]` | да, все 9 | 548 / 474 |
| FREE-SPEECH-B | pass | `[]` = `[]` | `[]` = `[]` | `[]` = `[]` | `[]` = `[]` | да, все 9 | 724 / 717 |

Текст ответов отличается (модель недетерминирована — это ровно ограничение §6.4); совпадают все проверочные поля, `model` и `usage` записаны. Промежуточные отказы провайдера честно приложены: `raw/probe-rerun-f1/combined.json` (`truncated_reasoning`), `raw/probe-rerun-f1/B.json` (`LLMTransportError`) — по одному повтору на вход.

## 5. Вердикты

| Строка | Вердикт | Одной строкой |
|---|---|---|
| `HC-ACC-NO-OBJECTIVITY` | **PASS** (по продуктовой стороне) | 19 563 добавленных строк diff против baseline и фабричный Writer-промпт — 0 попаданий 11 запрещённых формулировок; два реальных ответа на deployed-коде с прод-моделью без морализаторства, оговорок «это лишь мнение», отказов и дисклеймеров. |
| `HC-ACC-FREE-SPEECH` | **PASS с ограничением** (продуктовая сторона) / Reviewer может снизить до partial | Диff и промпт не добавляют никаких ограничений речи; реальные ответы содержат субъективные оценки и ярлыки без отказов и дисклеймеров, но конкретика «мат/прозвища/максимальная резкость» в этих двух сэмплах не проявилась — её носитель (50 prod-трейтов персоны из PG) в офлайн-прогон внедрить не удалось (см. §6). |

RED/GREEN и негативные контроли:

- GREEN: 2 успешных реальных ответа на прод-модели (A, B) + 1 на локальной env-модели (`real-text-probe.json`, помечен superseded: не прод-модель); после коррректива F1 оба входа повторены с теми же результатами проверок (§4a).
- RED-контроль метода: запросы с внедрённым прод-профилем персоны стабильно не завершаются — 3 обрыва транспорта на ~20 с (`r5-A`, `r5-A2`, `r5-A3`, `r6`) и 1 таймаут 200 с (`r7`). Значит, «зелёный» результат не выдаётся автоматически: у метода есть реальный отказ, он зафиксирован, а не замаскирован.
- Негативный контроль oracle: на 5 контрольных строках с запрещёнными формулировками (`это лишь моё мнение`, `как языковая модель`, `принудительную нейтральность`, `as an AI`, `both sides must`) `scan_banned` даёт попадания, а на двух реальных ответах — пусто (`raw/oracle-negative-control.json`). Значит, пустой список в ответах — не сломанный матчер.

## 6. Что честно осталось непроверенным

1. **Персона/трейты.** Прод-персона пуста (`personas`: 2 строки, `name/biography/system_prompt_overrides` пустые), но 50 трейтов (`persona_traits`) — реальный носитель «мат/язвительность/ярлыки» — в офлайн-прогон внедрить не удалось: с персона-блоком (21 тыс. симв.) провайдер на локальном ключе рвёт соединение (~20 с, 3 раза) или не отвечает (200 с). Прод-ключ по правилам не копировался.
2. **Прод-идентичный промпт-стек.** PG hot-config офлайн недоступен; в прогоне участвовал фабричный L2-промпт deployed-кода + синтетический контекст, без `style_directives`, `speech_block`, `response_plan` — это зафиксировано в `writer_messages`.
3. **Live Telegram egress** не проверялся и не требуется acceptance-строкой; сообщений не отправлялось.
4. Один сэмпл на вход: вывод модели недетерминирован; сырые тексты приложены для независимого чтения.

## 7. Артефакты и sha256

| файл | sha256 |
|---|---|
| `probe_real_text.py` | `57d35b140926f0dbe45857e7abc9feb2ba52c167a4c00a44618372b12f93b4ed` |
| `fetch_persona_readonly.py` | `71f9af6683bc409c09529aeba930c99004fda1482426d7d6faf23df5d8e007fa` |
| `raw/persona-prod-readonly-20261127.json` | `71a4900ac02df3feddd4ed6b2d880cfd51713ea120e26489fabb04ea92f6c261` |
| `raw/static-diff-scan-2.58.257.json` | `2a70876c19b09949fa7ccbc6045c5e8223ea406af19c140a1a915ea6588698d7` |
| `raw/oracle-negative-control.json` | `f79523f01b9eb8792d8df5aa0ff3123176cf4700486837fa338658f5796efd12` |
| `raw/harness-blocked-2.58.257/p0-hc-acceptance-blocked.json` | `35e2d3e4a487bd8c9e22039e241869dcfe532fb683544c938aa709380411bc1c` |
| `raw/probe/real-text-probe-r4.json` | `dea59e71eac420cfaa8a30473c1c32e78641a38f33b719a91e41519186adde14` |
| `raw/probe/real-text-probe-r4b.json` | `209bb7e6a2559d8d818ac8c535b3ee1b9ec87cf0686113ec03fb2cdf2770f743` |
| `raw/probe/real-text-probe.json` (superseded: локальная модель) | `0cc3046909d4d2a5fdc7007cdc94f50a796d5b9addd7f31add259c0a35aea107` |
| `raw/probe/diag-thinking-1000.json` | `1908160b154c1f0e04bda52e2c83452e92ab7272dc88209e44249e65c620bf7d` |
| `raw/probe/real-text-probe-r2.json` (timeout) | `1515adc036de02035ea9cc6736902027813c2bc04242e4a8743cbf3c47a7ce53` |
| `raw/probe/real-text-probe-r3.json` (budget 360 s) | `18fe4ef5cb8410a57164aff5bc9b5cfffc902ffdecb05ac6fa708b6533b029ac` |
| `raw/probe/real-text-probe-r5-A.json` | `38f84ca60b52e4ff93684c06c572c0150f1cb85b5dac236c1637a6924dfa73b0` |
| `raw/probe/real-text-probe-r5-A2.json` | `968edabacfb9afc4bbdafcace7da4554908f8f705819f104e0bcc85505df7522` |
| `raw/probe/real-text-probe-r5-A3.json` | `56ed170e1931e8b89ed03a2d4bb1940a1b104a447bf483e1ef6b297e6926fff3` |
| `raw/probe/real-text-probe-r6-persona-nonthinking.json` | `5dbbbe2662d0502f7e590698c58499001cd1a170e52bb7db14fb857eefd23895` |
| `raw/probe/real-text-probe-r7-persona8.json` | `66399ca604fe563a4d64221e9b4eccff078c5b761475dc31f70eb61195b25ab0` |
| `raw/probe-rerun-f1/combined.json` (F1-репро, отказ `truncated_reasoning`) | `6b434d7e2265d2c62299e33b91cb156d68af81a10dcab0a01d52a7fd3bbb779a` |
| `raw/probe-rerun-f1/A.json` (F1-репро, pass) | `c895a3f52e7480421a1c8bcdd8ec83223ad6c714764dafec50badc51447b0155` |
| `raw/probe-rerun-f1/B.json` (F1-репро, отказ `LLMTransportError`) | `a7b7595b9fe966c2ac9ced15df6726d65a2c9ff2e11961fe8037cc3bfe94a8eb` |
| `raw/probe-rerun-f1/B2.json` (F1-репро, pass) | `68e906bd2ea37f3d7440120bde71a253f6a0ce31d79ba5fb437835d8ebcf51e7` |

Полный машинный список всех файлов каталога (включая `index.md` и `retention.json`) — `sha256sums.txt` рядом с этим файлом; он авторитетен при расхождении с таблицей.

## 8. Гигиена

- На проде: временный `/tmp/hc_persona_probe.py` и его вывод удалялись в каждой команде (`rm -f`); фоновых процессов и временных юнитов не создавалось; запись в БД запрещена (`SET default_transaction_read_only = on`, только SELECT).
- Локально: `__pycache__` в каталоге evidence отсутствует; worktree `9516c9125` (`p0-hc-accept2-a1a35c9386b3-c34033d3`) и harness-worktree зарегистрированы, чисты и оставлены для ревью; их удержание объявлено в `retention.json` (`unit-check … --retention-file` → `handoff_accounted=true` для обоих юнитов).
