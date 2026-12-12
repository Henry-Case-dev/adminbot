# Виртуальный семантический стенд

- Источник (worktree): 962a6016c
- Продуктовый код на хосте: c8465e442149cbce4c296f84bbc2d05045f873b5
- Модель: deepseek/deepseek-v4.1-flash-1017-uncensored
- Цена сценария: 0 XTR (0 = бесплатная авторизация)
- Итог: PASS

Стенд: настоящий Dispatcher/сервисы/интент/цены/голосование/эффект/SQLite. Виртуальны только Telegram и расположение БД. LLM — реальный продуктовый клиент из hot-конфига.

## mute: «замуть U11 на час»
- LLM (8585 мс): {"capability":"mute","duration_seconds":3600,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p1","target_username":"u11","target_mention":"U11","reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=mute duration=3600 target=11 price=0 (бесплатно).
- Подтверждение: purchased order=c985b4fd1b5926f193fd2a4a9c59c7ba free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=mute/applied.
- Виртуальный Telegram: status=restricted until=1797045020 permissions={'can_send_messages': False, 'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_polls': False, 'can_send_other_messages': False, 'can_add_web_page_previews': False}.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

## media_restrict: «запрети U12 отправлять медиа на неделю»
- LLM (2158 мс): {"capability":"media_restrict","duration_seconds":604800,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p2","target_username":"u12","target_mention":"U12","reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=media_restrict duration=604800 target=12 price=0 (бесплатно).
- Подтверждение: purchased order=31e77474a13335066359403171519502 free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_restrict/applied.
- Виртуальный Telegram: status=restricted until=1797649821 permissions={'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_other_messages': False}.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

## media_allow: «сними запрет медиа с U12»
- LLM (1680 мс): {"capability":"media_allow","duration_seconds":null,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p2","target_username":"u12","target_mention":null,"reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=media_allow duration=None target=12 price=0 (бесплатно).
- Подтверждение: purchased order=707ed93692f4194cf0a122a1040deb86 free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_allow/applied.
- Виртуальный Telegram: status=member until=0 permissions=все отправки разрешены.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

