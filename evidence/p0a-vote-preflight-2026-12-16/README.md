# P0A-VOTE-PREFLIGHT-BACKUP-01 — production preflight и backup gate

Задача: read-only обследование production по P0-директиве 2026-12-16 (§3.1/3.4/9/10) и создание одного проверенного консистентного SQLite backup перед любыми рестартами/деплоем. Production не перезапускалась, схема/миграции/голоса/заказы/платежи не изменялись; создан только разрешённый backup-файл. Секреты/credentials и приватное содержимое сообщений в evidence не включены.

## Главные факты

- **Production:** `2.58.350` @ `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`, branch `release/2.58.350-lp-fixes`; remote ref совпадает; `/healthz` 200; systemd `admin_bot` active, PID 4030434, `NRestarts=0`; health/systemd/schema проверены. Master `817d1927` текущим production не является.
- **Схема:** `PRAGMA user_version=64`, `schema_migrations` 53 строки (max 64), shop schema code revision `55`, 170 таблиц / 306 индексов / 6 триггеров.
- **Активное голосование:** vote `235506abaff844579b648dc51417decb`, order `ad403a76eb6b7b47a2e2425df4504098`, chat `-1002661910336`, requester `5885953495`, target `479167456`, owner ID `468142125` (`initiator_is_owner=false`, `admin_bypass`/`admin_free`), бессрочный `ban`, `state=open`, абсолютный deadline **`2026-12-16T06:07:17Z`**, poll `5262750125029070022`, message/pinned `1283731`, control `1283733`.
- **Голоса на 21:23:48Z:** в БД 23 строки (23 уникальных участника): `За=12`, `Против=10`, пустой/retracted=1; Telegram `getChat` на 21:23:49Z: poll открыт, `total_voter_count=24`, `[За,Против]=[14,10]`. Расхождение 2 «За» коррелирует с двумя ошибками `poll_answer` из-за `database is locked` (`18:14:19Z` update `873352897`, `19:47:01Z` update `873353237`); зафиксировано как риск для P0AB, не исправлялось и голоса не менялись.
- **Backup:** `/var/www/admin_bot/backups/p0a-vote-preflight_2.58.350_20261215T210800Z.db`, `12,863,688,704` B, SHA-256 `e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980`; SQLite Online Backup API из `mode=ro`; `integrity_check=ok`; restore-тест в изолированной копии PASS; старые backup не удалялись; свободно до 34.17 GB / после 21.31 GB.
- **Остальные обязательства:** единственный активный shop-order — это активный vote order; активная временная personality-директива `md1_ad2ae9983f7149b297e58c0546b905aa` до `2026-12-22T05:39:15Z`; 9 paused memory jobs; активных moderation rules/emergency-stop нет; pending vote claim и active/held claims сохранены как есть.
- **Провайдеры (без секретов):** answers primary NanoGPT `deepseek/deepseek-v4.1-flash-1017-uncensored`, reserve APINet `deepseek-v4.1-flash`; service primary OpenRouter `nvidia/nemotron-3-ultra-550b-a55b:free` → NanoGPT → APINet reserve; embeddings — NanoGPT/Gemini `gemini-embedding-001` + Google fallback; APINet chat fallback в effective chain — факт для P0-C, конфигурация не менялась.

## Файлы evidence

- [`production-snapshot.json`](production-snapshot.json) — структурированный санитизированный снимок.
- [`production-snapshot.md`](production-snapshot.md) — развёрнутое описание состояния production.
- [`backup.md`](backup.md) — backup path, checksum, размер, диск до/после, проверки, retention.
- [`backup-checksum.txt`](backup-checksum.txt) — checksum/метаданные backup.
- [`restore-verification.log`](restore-verification.log) — лог restore-теста в изолированной копии.
- [`deployment-gate.md`](deployment-gate.md) — ограничения, риски, rollback/forward-fix совместимость, условия rollout.

## Границы и честные ограничения

- Снимок время-зависим: естественные новые голоса могут поступать после 21:23:49Z; production-процессы и БД продолжали работать.
- Это read-only preflight + backup gate; он не является одобрением деплоя/рестарта и не подтверждает устранение P0AB/P0C/P0D/P0E или live-исход после deadline.
- Backup сохранён намеренно как страховка P0-гейта; его имя не входит в автоматические retention-пулы; удаление — только после согласованной приёмки. Временные файлы restore-теста и служебные sidecar-файлы проверки удалены.
- Workflow-задача этим Builder не изменялась.
