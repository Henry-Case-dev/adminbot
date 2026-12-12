# Виртуальный семантический стенд

- Источник (worktree): 962a6016c
- Продуктовый код на хосте: c8465e442149cbce4c296f84bbc2d05045f873b5
- Модель: deepseek/deepseek-v4.1-flash-1017-uncensored
- Цена сценария: 75 XTR (0 = бесплатная авторизация)
- Итог: PASS

Стенд: настоящий Dispatcher/сервисы/интент/цены/голосование/эффект/SQLite. Виртуальны только Telegram и расположение БД. LLM — реальный продуктовый клиент из hot-конфига.

## mute: «замуть U11 на час»
- LLM (1935 мс): {"capability":"mute","duration_seconds":3600,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p1","target_username":"u11","target_mention":"U11","reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=mute duration=3600 target=11 price=75 (платно).
- Подтверждение: purchased order=2b15449c2b411aa69214a18d3f0d0a28 free_authorized=False.
- Голосование: state=executed yes=3 no=0 approved=True effect=mute/applied.
- Виртуальный Telegram: status=restricted until=1797045044 permissions={'can_send_messages': False, 'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_polls': False, 'can_send_other_messages': False, 'can_add_web_page_previews': False}.
- Заказ: delivered (stars_paid); ledger entries=1 sum=75 balance=75.
- Свойство: PASS

## media_restrict: «запрети U12 отправлять медиа на неделю»
- LLM (12635 мс): {"capability":"media_restrict","duration_seconds":604800,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p2","target_username":"u12","target_mention":null,"reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=media_restrict duration=604800 target=12 price=75 (платно).
- Подтверждение: purchased order=3e66916e3380974670588356d607cf28 free_authorized=False.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_restrict/applied.
- Виртуальный Telegram: status=restricted until=1797649845 permissions={'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_other_messages': False}.
- Заказ: delivered (stars_paid); ledger entries=1 sum=75 balance=150.
- Свойство: PASS

## media_allow: «сними запрет медиа с U12»
- LLM (3611 мс): {"capability":"media_allow","duration_seconds":null,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p2","target_username":"u12","target_mention":"U12","reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=media_allow duration=None target=12 price=75 (платно).
- Подтверждение: purchased order=d48f517eeb93c3b9963967c1663ad855 free_authorized=False.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_allow/applied.
- Виртуальный Telegram: status=member until=0 permissions=все отправки разрешены.
- Заказ: delivered (stars_paid); ledger entries=1 sum=75 balance=225.
- Свойство: PASS

