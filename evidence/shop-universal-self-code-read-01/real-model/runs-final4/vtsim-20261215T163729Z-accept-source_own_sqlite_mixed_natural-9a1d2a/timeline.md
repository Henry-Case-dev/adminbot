# Virtual Telegram run vtsim-20261215T163729Z-accept-source_own_sqlite_mixed_natural-9a1d2a

- Scenario: accept-source_own_sqlite_mixed_natural
- Verdict: PASS
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 8 (8 ok)

- Final virtual time: 1797352649

[0001] t=1797352649 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, посмотри в своём коде: как устроена работа с SQLite?","user_id":7001}
[0002] t=1797352649 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Работа с SQLite у меня в adminbot устроена вокруг одного класса Databa'
[0003] t=1797352649 product_observation:assistant_turn {"bot_messages":["Работа с SQLite у меня в adminbot устроена вокруг одного класса DatabaseService в services/database.py, и это не тонкая обёртка, а целый слой с асинхронным aiosqlite, версионированием схемы и защитой от конкурентной записи. Разберу по частям, как оно реально выглядит.\n\nПодключение. Класс держит self.db: aiosqlite.Connection | None и путь self.db_path. В initialize() открывается коннект через aiosqlite.connect, выставляется row_factory = aiosqlite.Row, чтобы строки читались по именам колонок, включается PRAGMA journal_mode=WAL, busy_timeout 5 секунд и synchronous=NORMAL. Есть отдельный путь readonly - тот же коннект, но через URI с mode=ro и без меняющих состояние прагм. Для миграций busy_timeout временно поднимается до 30 секунд, потом возвращается обратно в finally.\n\nЗапись. Доменные записи идут не напрямую, а через write_transaction под single-writer lock: колбэк получает соединение, всё оборачивается в транзакцию, коммит или откат, и на database is locked делается ограниченный retry с бэкоффом. Прямые execute+commit допускаются только в миграциях, потому что раннер работает на initialize() до старта конкурентных писателей.\n\nСхема. Версионируется через PRAGMA user_version плюс книга schema_migrations с чек-суммами шагов. Раннер берёт шаги с version > current, применяет по возрастанию, каждый шаг идемпотентен через self-guard по sqlite_master и PRAGMA table_info. Перед применением любых новых шагов на непустой БД делается бэкап через VACUUM INTO с read-back, и провал бэкапа - это отказ применять, а не частичное применение. Есть guard'ы на пропущенные шаги: например, проверка, что база v53 не пришла без схемы v52 с action_grants, иначе старт падает с RuntimeError.\n\nЗапросы. Чтения идут через self.db.execute с параметрами-плейсхолдерами, cursor.fetchone/fetchall, результат часто разворачивается в dict. Записи - через write_transaction, апсерты через ON CONFLICT DO NOTHING/DO UPDATE, CAS-обновления через условие по revision с проверкой rowcount. Много методов fail-open: при ошибке лог и None или пустой список, чтобы фича не рвала основной поток.\n\nСхема данных. Таблицы аддитивные, старые строки не переписываются, backfill только bounded и resumable. Много чего помечено как SQLite-only, а PG-часть живёт отдельно в pg_db и на SQLite даёт no-op шаг с одной фиксацией версии.\n\nИз нюансов: соответствие локального снапшота задеплоенной ревизии не подтверждено, так что за работающий процесс поручиться не могу - читал исполняемые файлы, но не деплой"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797352649 check:check source_own_sqlite_mixed_natural:source_tool_invoked: expected=True actual=True OK
[0005] t=1797352649 check:check source_own_sqlite_mixed_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797352649 check:check source_own_sqlite_mixed_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797352649 check:check source_own_sqlite_mixed_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797352649 check:check source_own_sqlite_mixed_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797352649 check:check source_own_sqlite_mixed_natural:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797352649 check:check source_own_sqlite_mixed_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797352649 check:check source_own_sqlite_mixed_natural:answer_substantive: expected=True actual=True OK
[0012] t=1797352649 check:verdict verdict=PASS
