# Виртуальный семантический стенд

- Источник (worktree): 864e7a2bda60e493f7b03e5531f6545375727e6b
- Продуктовый код на хосте: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Модель: deepseek/deepseek-v4.1-flash-1017-uncensored
- Цена сценария: 0 XTR (0 = бесплатная авторизация)
- Итог: PASS

Стенд: настоящий Dispatcher/сервисы/интент/цены/голосование/эффект/SQLite. Виртуальны только Telegram и расположение БД. LLM — реальный продуктовый клиент из hot-конфига.

## mute: «замуть U11 на час»
- LLM (1659 мс): {"capability":"mute","duration_seconds":3600,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p1","target_username":"u11","target_mention":"U11","reason":null,"needs_clarification":false,"clarify_target":false,"question":null}
- Разобрано продуктом: capability=mute duration=3600 target=11 price=0 (бесплатно).
- Подтверждение: purchased order=bb583a2bf95c224a533c066cc000c8a8 free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=mute/applied.
- Виртуальный Telegram: status=restricted until=1797455362 permissions={'can_send_messages': False, 'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_polls': False, 'can_send_other_messages': False, 'can_add_web_page_previews': False}.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

## media_restrict: «запрети U12 отправлять медиа на неделю»
- LLM (3121 мс): {"capability":"media_restrict","duration_seconds":604800,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":null,"target_username":"u12","target_mention":"U12","reason":null,"needs_clarification":false,"clarify_target":false,"question":null}
- Разобрано продуктом: capability=media_restrict duration=604800 target=12 price=0 (бесплатно).
- Подтверждение: purchased order=e31ee8efef3365146b19ed06e30f1c44 free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_restrict/applied.
- Виртуальный Telegram: status=restricted until=1798060163 permissions={'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_other_messages': False}.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

## media_allow: «сними запрет медиа с U12»
- LLM (3582 мс): {"capability":"media_allow","duration_seconds":null,"indefinite":false,"cadence":null,"match_media":null,"effect_duration_seconds":null,"schedule":null,"target_ref":"p2","target_username":"u12","target_mention":"U12","reason":null,"needs_clarification":false,"clarify_target":false,"question":null}
- Разобрано продуктом: capability=media_allow duration=None target=12 price=0 (бесплатно).
- Подтверждение: purchased order=b8480f32ecf59960c562d64f6327ba4b free_authorized=True.
- Голосование: state=executed yes=3 no=0 approved=True effect=media_allow/applied.
- Виртуальный Telegram: status=member until=0 permissions=все отправки разрешены.
- Заказ: delivered (zero_price); ledger entries=0 sum=0 balance=0.
- Свойство: PASS

