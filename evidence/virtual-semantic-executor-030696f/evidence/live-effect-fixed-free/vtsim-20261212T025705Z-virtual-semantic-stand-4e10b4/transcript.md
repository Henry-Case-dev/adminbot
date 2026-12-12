# Виртуальный семантический стенд

- Источник (worktree): 030696fc8eab0a359cfa241ba7996f1ef2b79648
- Продуктовый код на хосте: c8465e442149cbce4c296f84bbc2d05045f873b5
- Модель: deepseek/deepseek-v4.1-flash-1017-uncensored
- Цена сценария: 0 XTR (0 = бесплатная авторизация)
- Итог: PASS

Стенд: настоящий Dispatcher/сервисы/интент/цены/голосование/эффект/SQLite. Виртуальны только Telegram и расположение БД. LLM — реальный продуктовый клиент из hot-конфига.

## mute: «замуть U11 на час»
- LLM (2574 мс): {"capability":"mute","duration_seconds":3600,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p1","target_username":"u11","target_mention":"U11","reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=mute duration=3600 target=11 price=0 (бесплатно).
- Подтверждение: purchased order=2b1bc2f72e032a9a92faa35d9dc6a5cd free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=mute/applied.
- Виртуальный Telegram: status=restricted until=1797048426 permissions={'can_send_messages': False, 'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_polls': False, 'can_send_other_messages': False, 'can_add_web_page_previews': False}.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

## media_restrict: «запрети U12 отправлять медиа на неделю»
- LLM (3592 мс): {"capability":"media_restrict","duration_seconds":604800,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p2","target_username":"u12","target_mention":"U12","reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=media_restrict duration=604800 target=12 price=0 (бесплатно).
- Подтверждение: purchased order=7e82375a3fab39d6296510a91212c435 free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_restrict/applied.
- Виртуальный Telegram: status=restricted until=1797653227 permissions={'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_other_messages': False}.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

## media_allow: «сними запрет медиа с U12»
- LLM (1826 мс): {"capability":"media_allow","duration_seconds":null,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":null,"target_username":"u12","target_mention":null,"reason":null,"needs_clarification":false,"question":null}
- Разобрано продуктом: capability=media_allow duration=None target=12 price=0 (бесплатно).
- Подтверждение: purchased order=2d917e7b4808386c4916541e125d81d4 free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_allow/applied.
- Виртуальный Telegram: status=member until=0 permissions=все отправки разрешены.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

