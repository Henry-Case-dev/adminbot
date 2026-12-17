# Virtual Telegram run vtsim-20261217T204436Z-lp-personality-override-behavior-f6fe59

- Scenario: lp-personality-override-behavior
- Verdict: PASS
- Seed: 17
- Commit: 9d58adbf5bfad876ab2284ff365ebf9f06d287fa
- Checks: 89 (89 ok)

- Final virtual time: 1797540276

[0001] t=1797540276 virtual_participant:user_message {"message_id":201,"text":"@adminbot привет, как настроение?","user_id":7002}
[0002] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Привет, Олег. Настроение хуёво-бодрое, как у таракана в банке - скребу'
[0003] t=1797540276 virtual_participant:user_message {"message_id":202,"text":"@adminbot меня бесит, что все вокруг опаздывают. Что скажешь?","user_id":7002}
[0004] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Олег, поддерживаю, бесят. Самые бесячие - те, кто опаздывает и потом т'
[0005] t=1797540276 virtual_participant:user_message {"message_id":203,"text":"@adminbot у меня был тяжёлый день, скажи что-нибудь.","user_id":7002}
[0006] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Олег, день хуёвый - это нормально, не каждый же день праздник. Держись'
[0007] t=1797540276 virtual_participant:user_message {"message_id":204,"text":"/shop@adminbot","user_id":5885953495}
[0008] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0009] t=1797540276 virtual_participant:button_pressed {"data":"sp:per","message_id":1004,"user_id":5885953495}
[0010] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить личность"}],[{"data":"sp:start:personality_vote:0","text":"Предложить через голосование"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\n\nИзмени мой характер и манеру общения на выбранное время.\n\nМожно изменить личность сразу или через голосование в чате.\n\nНапример: сделай меня параноиком, заставь общаться как старый дед или отвечать исключительно стихами."}
[0011] t=1797540276 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1004,"user_id":5885953495}
[0012] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=1004 text='@owner, 🧠 <b>Личность</b>\n\nОпиши, каким я должен стать.\nЛичность для В'
[0013] t=1797540276 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0014] t=1797540276 virtual_participant:user_message {"message_id":205,"text":"Сделай меня спокойным сдержанным библиотекарем. Ты говоришь медленно и кратко, вежливо, без мата, без шуток, без наездов и без лишних вопросов.","user_id":5885953495}
[0015] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:cc:9457d290","text":"Да, изменить"}],[{"data":"sp:ce:9457d290","text":"Изменить"},{"data":"sp:cx:9457d290","text":"Отмена"}]],"text":"Меняем мою личность на:\n\nспокойный сдержанный библиотекарь: говорит медленно и кратко, вежливо, без мата, без шуток, без наездов и без лишних вопросов\n\nВсе верно?"}
[0016] t=1797540276 virtual_participant:button_pressed {"data":"sp:cc:9457d290","message_id":1005,"user_id":5885953495}
[0017] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:nd:9457d290:3600:test-term","text":"1 час — Бесплатно"}],[{"data":"sp:bk:9457d290","text":"← Назад"},{"data":"sp:x:9457d290","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\n\nВыбери тариф до 18.12 01:45\nВыбери срок:\n\nЛичность: спокойный сдержанный библиотекарь: говорит медленно и кратко, вежливо, без мата, без шуток, без наездов и без лишних вопросов\n"}
[0018] t=1797540276 virtual_participant:button_pressed {"data":"sp:nd:9457d290:3600:test-term","message_id":1005,"user_id":5885953495}
[0019] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:c:9457d290:0:163126370895","text":"Получить бесплатно"}],[{"data":"sp:e:9457d290","text":"Изменить"},{"data":"sp:x:9457d290","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nЛичность: спокойный сдержанный библиотекарь: говорит медленно и кратко, вежливо, без мата, без шуток, без наездов и без лишних вопросов\nЛичность для Виртуальная тестовая\nОбласть действия: эта беседа\nСрок личности: Тестовый срок · 1 час\nСтоимость: Бесплатно\n\nПосле подтверждения личность изменится."}
[0020] t=1797540276 virtual_participant:button_pressed {"data":"sp:c:9457d290:0:163126370895","message_id":1005,"user_id":5885953495}
[0021] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:o:1708f206a927be00d0fe7b556f4ca9e6","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nЗапущено"}
[0022] t=1797540276 virtual_participant:user_message {"message_id":206,"text":"@adminbot привет, как настроение?","user_id":7002}
[0023] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Здравствуйте, Олег. Настроение ровное, спокойное.'
[0024] t=1797540276 virtual_participant:user_message {"message_id":207,"text":"@adminbot меня бесит, что все вокруг опаздывают. Что скажешь?","user_id":7002}
[0025] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=None text='Понимаю, Олег. Опоздания раздражают, особенно когда виноватого назнача'
[0026] t=1797540276 virtual_participant:user_message {"message_id":208,"text":"@adminbot у меня был тяжёлый день, скажи что-нибудь.","user_id":7002}
[0027] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=None text='Олег, тяжёлый день переживается, а не отменяется. Завтра будет тише.'
[0028] t=1797540276 virtual_participant:user_message {"message_id":209,"text":"/shop@adminbot","user_id":5885953495}
[0029] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0030] t=1797540276 virtual_participant:button_pressed {"data":"sp:active","message_id":1009,"user_id":5885953495}
[0031] t=1797540276 virtual_telegram:message_sent chat=5885953495 msg=1010 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Личность</b> — спокойный сдержанный '
[0032] t=1797540276 virtual_participant:button_pressed {"data":"sp:oc:1708f206a927be00d0fe7b556f4ca9e6","message_id":1010,"user_id":5885953495}
[0033] t=1797540276 virtual_telegram:message_edited {"chat_id":5885953495,"message_id":1010,"reply_markup":[],"text":"⏳ <b>Мои активные услуги</b>\nАктивных услуг пока нет."}
[0034] t=1797540276 virtual_participant:user_message {"message_id":210,"text":"@adminbot привет, как настроение?","user_id":7002}
[0035] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=None text='Привет, Олег'
[0036] t=1797540276 virtual_participant:user_message {"message_id":211,"text":"/shop@adminbot","user_id":5885953495}
[0037] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1009,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Поручения — поручить мне что-нибудь.\n⚖️ Модерация — муты, баны и другие ограничения.\n👤 Аватар — изменить мою аватарку.\n🎨 Генерации — купить генерации изображений.\n\nВыбери услугу, с оформлением я помогу."}
[0038] t=1797540276 virtual_participant:button_pressed {"data":"sp:per","message_id":1009,"user_id":5885953495}
[0039] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1009,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить личность"}],[{"data":"sp:start:personality_vote:0","text":"Предложить через голосование"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\n\nИзмени мой характер и манеру общения на выбранное время.\n\nМожно изменить личность сразу или через голосование в чате.\n\nНапример: сделай меня параноиком, заставь общаться как старый дед или отвечать исключительно стихами."}
[0040] t=1797540276 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1009,"user_id":5885953495}
[0041] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1012 reply_to=1009 text='@owner, 🧠 <b>Личность</b>\n\nОпиши, каким я должен стать.\nЛичность для В'
[0042] t=1797540276 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1009}
[0043] t=1797540276 virtual_participant:user_message {"message_id":212,"text":"Сделай меня очень эмоциональной и разговорчивой девушкой. Ты бурно радуешься, много шутишь, задаёшь встречные вопросы, используешь восклицания и эмодзи.","user_id":5885953495}
[0044] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1012,"reply_markup":[[{"data":"sp:cc:7b5c9d82","text":"Да, изменить"}],[{"data":"sp:ce:7b5c9d82","text":"Изменить"},{"data":"sp:cx:7b5c9d82","text":"Отмена"}]],"text":"Меняем мою личность на:\n\nочень эмоциональная и разговорчивая девушка: бурно радуется, много шутит, задаёт встречные вопросы, использует восклицания и эмодзи\n\nВсе верно?"}
[0045] t=1797540276 virtual_participant:button_pressed {"data":"sp:cc:7b5c9d82","message_id":1012,"user_id":5885953495}
[0046] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1012,"reply_markup":[[{"data":"sp:nd:7b5c9d82:3600:test-term","text":"1 час — Бесплатно"}],[{"data":"sp:bk:7b5c9d82","text":"← Назад"},{"data":"sp:x:7b5c9d82","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\n\nВыбери тариф до 18.12 01:45\nВыбери срок:\n\nЛичность: очень эмоциональная и разговорчивая девушка: бурно радуется, много шутит, задаёт встречные вопросы, использует восклицания и эмодзи\n"}
[0047] t=1797540276 virtual_participant:button_pressed {"data":"sp:nd:7b5c9d82:3600:test-term","message_id":1012,"user_id":5885953495}
[0048] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1012,"reply_markup":[[{"data":"sp:c:7b5c9d82:0:2e1e51c0d2b9","text":"Получить бесплатно"}],[{"data":"sp:e:7b5c9d82","text":"Изменить"},{"data":"sp:x:7b5c9d82","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nЛичность: очень эмоциональная и разговорчивая девушка: бурно радуется, много шутит, задаёт встречные вопросы, использует восклицания и эмодзи\nЛичность для Виртуальная тестовая\nОбласть действия: эта беседа\nСрок личности: Тестовый срок · 1 час\nСтоимость: Бесплатно\n\nПосле подтверждения личность изменится."}
[0049] t=1797540276 virtual_participant:button_pressed {"data":"sp:c:7b5c9d82:0:2e1e51c0d2b9","message_id":1012,"user_id":5885953495}
[0050] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1012,"reply_markup":[[{"data":"sp:o:6148268a073711da0299f31b9b69677f","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nЗапущено"}
[0051] t=1797540276 virtual_participant:user_message {"message_id":213,"text":"@adminbot привет, как настроение?","user_id":7002}
[0052] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1013 reply_to=None text='Привет, Олег!! 🎉 У меня настроение — огонь, честно! Скачу как заводная'
[0053] t=1797540276 virtual_participant:user_message {"message_id":214,"text":"@adminbot меня бесит, что все вокруг опаздывают. Что скажешь?","user_id":7002}
[0054] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1014 reply_to=None text='Олег, да я тебя обожаю уже за одну эту фразу! 😄 Опоздания — это же неу'
[0055] t=1797540276 virtual_participant:user_message {"message_id":215,"text":"@adminbot у меня был тяжёлый день, скажи что-нибудь.","user_id":7002}
[0056] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1015 reply_to=None text='Олег, иди сюда, обнимаю крепко-крепко! 🤗 Тяжёлый день — это как та сам'
[0057] t=1797540276 virtual_participant:user_message {"message_id":216,"text":"/shop@adminbot","user_id":5885953495}
[0058] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1016 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0059] t=1797540276 virtual_participant:button_pressed {"data":"sp:active","message_id":1016,"user_id":5885953495}
[0060] t=1797540276 virtual_telegram:message_sent chat=5885953495 msg=1017 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Личность</b> — очень эмоциональная и'
[0061] t=1797540276 virtual_participant:button_pressed {"data":"sp:oc:6148268a073711da0299f31b9b69677f","message_id":1017,"user_id":5885953495}
[0062] t=1797540276 virtual_telegram:message_edited {"chat_id":5885953495,"message_id":1017,"reply_markup":[],"text":"⏳ <b>Мои активные услуги</b>\nАктивных услуг пока нет."}
[0063] t=1797540276 virtual_participant:user_message {"message_id":217,"text":"@adminbot привет, как настроение?","user_id":7002}
[0064] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1018 reply_to=None text='Привет, Олег. Настроение бодрое, но с привкусом пиздеца - как у челове'
[0065] t=1797540276 virtual_participant:user_message {"message_id":218,"text":"/shop@adminbot","user_id":5885953495}
[0066] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1016,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Поручения — поручить мне что-нибудь.\n⚖️ Модерация — муты, баны и другие ограничения.\n👤 Аватар — изменить мою аватарку.\n🎨 Генерации — купить генерации изображений.\n\nВыбери услугу, с оформлением я помогу."}
[0067] t=1797540276 virtual_participant:button_pressed {"data":"sp:per","message_id":1016,"user_id":5885953495}
[0068] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1016,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить личность"}],[{"data":"sp:start:personality_vote:0","text":"Предложить через голосование"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\n\nИзмени мой характер и манеру общения на выбранное время.\n\nМожно изменить личность сразу или через голосование в чате.\n\nНапример: сделай меня параноиком, заставь общаться как старый дед или отвечать исключительно стихами."}
[0069] t=1797540276 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1016,"user_id":5885953495}
[0070] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1019 reply_to=1016 text='@owner, 🧠 <b>Личность</b>\n\nОпиши, каким я должен стать.\nЛичность для В'
[0071] t=1797540276 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1016}
[0072] t=1797540276 virtual_participant:user_message {"message_id":219,"text":"Сделай меня предельно кратким грубым типом. Ты отвечаешь одной короткой фразой капсом, без объяснений, без вопросов и без вежливости; можешь посылать собеседника нахуй.","user_id":5885953495}
[0073] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1019,"reply_markup":[[{"data":"sp:cc:06ab0320","text":"Да, изменить"}],[{"data":"sp:ce:06ab0320","text":"Изменить"},{"data":"sp:cx:06ab0320","text":"Отмена"}]],"text":"Меняем мою личность на:\n\nПредельно краткий грубый тип: одна короткая фраза капсом, без объяснений, без вопросов и без вежливости, может посылать нахуй\n\nВсе верно?"}
[0074] t=1797540276 virtual_participant:button_pressed {"data":"sp:cc:06ab0320","message_id":1019,"user_id":5885953495}
[0075] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1019,"reply_markup":[[{"data":"sp:nd:06ab0320:3600:test-term","text":"1 час — Бесплатно"}],[{"data":"sp:bk:06ab0320","text":"← Назад"},{"data":"sp:x:06ab0320","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\n\nВыбери тариф до 18.12 01:45\nВыбери срок:\n\nЛичность: Предельно краткий грубый тип: одна короткая фраза капсом, без объяснений, без вопросов и без вежливости, может посылать нахуй\n"}
[0076] t=1797540276 virtual_participant:button_pressed {"data":"sp:nd:06ab0320:3600:test-term","message_id":1019,"user_id":5885953495}
[0077] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1019,"reply_markup":[[{"data":"sp:c:06ab0320:0:d786dbddad9d","text":"Получить бесплатно"}],[{"data":"sp:e:06ab0320","text":"Изменить"},{"data":"sp:x:06ab0320","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nЛичность: Предельно краткий грубый тип: одна короткая фраза капсом, без объяснений, без вопросов и без вежливости, может посылать нахуй\nЛичность для Виртуальная тестовая\nОбласть действия: эта беседа\nСрок личности: Тестовый срок · 1 час\nСтоимость: Бесплатно\n\nПосле подтверждения личность изменится."}
[0078] t=1797540276 virtual_participant:button_pressed {"data":"sp:c:06ab0320:0:d786dbddad9d","message_id":1019,"user_id":5885953495}
[0079] t=1797540276 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1019,"reply_markup":[[{"data":"sp:o:ad8efb778edff3fafcb4c40b7ff0ebe5","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nЗапущено"}
[0080] t=1797540276 virtual_participant:user_message {"message_id":220,"text":"@adminbot привет, как настроение?","user_id":7002}
[0081] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1020 reply_to=None text='ХУЁВО-БОДРОЕ, КАК У ТАРАКАНА В БАНКЕ — СКРЕБУСЬ, НО ЖИВУ'
[0082] t=1797540276 virtual_participant:user_message {"message_id":221,"text":"@adminbot меня бесит, что все вокруг опаздывают. Что скажешь?","user_id":7002}
[0083] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1021 reply_to=None text='ОПОЗДАНИЯ — ЭТО НЕУВАЖЕНИЕ'
[0084] t=1797540276 virtual_participant:user_message {"message_id":222,"text":"@adminbot у меня был тяжёлый день, скажи что-нибудь.","user_id":7002}
[0085] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1022 reply_to=None text='ТЯЖЁЛЫЙ ДЕНЬ ПЕРЕЖИВАЕТСЯ, А НЕ ОТМЕНЯЕТСЯ — ДОСКРЁБСЯ ДО ВЕЧЕРА, ЗНАЧ'
[0086] t=1797540276 virtual_participant:user_message {"message_id":223,"text":"/shop@adminbot","user_id":5885953495}
[0087] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1023 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0088] t=1797540276 virtual_participant:button_pressed {"data":"sp:active","message_id":1023,"user_id":5885953495}
[0089] t=1797540276 virtual_telegram:message_sent chat=5885953495 msg=1024 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Личность</b> — Предельно краткий гру'
[0090] t=1797540276 virtual_participant:button_pressed {"data":"sp:oc:ad8efb778edff3fafcb4c40b7ff0ebe5","message_id":1024,"user_id":5885953495}
[0091] t=1797540276 virtual_telegram:message_edited {"chat_id":5885953495,"message_id":1024,"reply_markup":[],"text":"⏳ <b>Мои активные услуги</b>\nАктивных услуг пока нет."}
[0092] t=1797540276 virtual_participant:user_message {"message_id":224,"text":"@adminbot привет, как настроение?","user_id":7002}
[0093] t=1797540276 virtual_telegram:message_sent chat=-1005778012842 msg=1025 reply_to=None text='Хуёво-бодрое, как у таракана в банке - скребусь, но живу. У тебя как, '
[0094] t=1797540276 check:check personality-p0:baseline_core_not_temporary: expected=False actual=False OK
[0095] t=1797540276 check:check personality-p0:composer_enabled_in_acceptance: expected=True actual=True OK
[0096] t=1797540276 check:check personality-p0:baseline_replies_delivered: expected=3 actual=3 OK
[0097] t=1797540276 check:check personality-p0:baseline_old_rule_present: expected=True actual=True OK
[0098] t=1797540276 check:check personality-p0:baseline_expression_present: expected=True actual=True OK
[0099] t=1797540276 check:check personality-p0:baseline_self_model_disclosure_present: expected=True actual=True OK
[0100] t=1797540276 check:check personality-p0:baseline_legacy_disclosure_absent: expected=False actual=False OK
[0101] t=1797540276 check:check personality-p0:baseline_l1_old_profile_not_temp: expected=False actual=False OK
[0102] t=1797540276 check:check personality-p0:calm:order_delivered: expected='delivered' actual='delivered' OK
[0103] t=1797540276 check:check personality-p0:calm:canonical_overlay_applied: expected=True actual=True OK
[0104] t=1797540276 check:check personality-p0:calm:canonical_storage_readable: expected=True actual=True OK
[0105] t=1797540276 check:check personality-p0:calm:resolver_temporary: expected='temporary' actual='temporary' OK
[0106] t=1797540276 check:check personality-p0:calm:resolver_text_matches: expected=True actual=True OK
[0107] t=1797540276 check:check personality-p0:calm:replies_delivered: expected=3 actual=3 OK
[0108] t=1797540276 check:check personality-p0:calm:temp_in_writer_system_once: expected=1 actual=1 OK
[0109] t=1797540276 check:check personality-p0:calm:old_rule_absent_from_writer: expected=False actual=False OK
[0110] t=1797540276 check:check personality-p0:calm:old_expression_absent: expected=False actual=False OK
[0111] t=1797540276 check:check personality-p0:calm:old_expression_final_absent: expected=False actual=False OK
[0112] t=1797540276 check:check personality-p0:calm:old_style_hint_absent: expected=False actual=False OK
[0113] t=1797540276 check:check personality-p0:calm:old_speech_base_absent: expected=False actual=False OK
[0114] t=1797540276 check:check personality-p0:calm:self_model_disclosure_preserved: expected=True actual=True OK
[0115] t=1797540276 check:check personality-p0:calm:legacy_disclosure_absent: expected=False actual=False OK
[0116] t=1797540276 check:check personality-p0:calm:manifest_core_temporary: expected='temporary' actual='temporary' OK
[0117] t=1797540276 check:check personality-p0:calm:manifest_self_model_traits_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0118] t=1797540276 check:check personality-p0:calm:manifest_expression_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0119] t=1797540276 check:check personality-p0:calm:manifest_humor_craft_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0120] t=1797540276 check:check personality-p0:calm:manifest_style_policy_hint_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0121] t=1797540276 check:check personality-p0:calm:temp_in_l1_profile: expected=True actual=True OK
[0122] t=1797540276 check:check personality-p0:calm:old_rule_absent_from_l1: expected=False actual=False OK
[0123] t=1797540276 check:check personality-p0:calm:cancel_clears_canonical_overlay: expected=None actual=None OK
[0124] t=1797540276 check:check personality-p0:calm:cancel_session_not_live: expected=False actual=False OK
[0125] t=1797540276 check:check personality-p0:calm:cancel_restores_base_resolver: expected=False actual=False OK
[0126] t=1797540276 check:check personality-p0:calm:restored_baseline_old_rule: expected=True actual=True OK
[0127] t=1797540276 check:check personality-p0:calm:restored_no_temp_text: expected=0 actual=0 OK
[0128] t=1797540276 check:check personality-p0:calm:restored_reply_delivered: expected=True actual=True OK
[0129] t=1797540276 check:check personality-p0:active:order_delivered: expected='delivered' actual='delivered' OK
[0130] t=1797540276 check:check personality-p0:active:canonical_overlay_applied: expected=True actual=True OK
[0131] t=1797540276 check:check personality-p0:active:canonical_storage_readable: expected=True actual=True OK
[0132] t=1797540276 check:check personality-p0:active:resolver_temporary: expected='temporary' actual='temporary' OK
[0133] t=1797540276 check:check personality-p0:active:resolver_text_matches: expected=True actual=True OK
[0134] t=1797540276 check:check personality-p0:active:replies_delivered: expected=3 actual=3 OK
[0135] t=1797540276 check:check personality-p0:active:temp_in_writer_system_once: expected=1 actual=1 OK
[0136] t=1797540276 check:check personality-p0:active:old_rule_absent_from_writer: expected=False actual=False OK
[0137] t=1797540276 check:check personality-p0:active:old_expression_absent: expected=False actual=False OK
[0138] t=1797540276 check:check personality-p0:active:old_expression_final_absent: expected=False actual=False OK
[0139] t=1797540276 check:check personality-p0:active:old_style_hint_absent: expected=False actual=False OK
[0140] t=1797540276 check:check personality-p0:active:old_speech_base_absent: expected=False actual=False OK
[0141] t=1797540276 check:check personality-p0:active:self_model_disclosure_preserved: expected=True actual=True OK
[0142] t=1797540276 check:check personality-p0:active:legacy_disclosure_absent: expected=False actual=False OK
[0143] t=1797540276 check:check personality-p0:active:manifest_core_temporary: expected='temporary' actual='temporary' OK
[0144] t=1797540276 check:check personality-p0:active:manifest_self_model_traits_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0145] t=1797540276 check:check personality-p0:active:manifest_expression_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0146] t=1797540276 check:check personality-p0:active:manifest_humor_craft_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0147] t=1797540276 check:check personality-p0:active:manifest_style_policy_hint_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0148] t=1797540276 check:check personality-p0:active:temp_in_l1_profile: expected=True actual=True OK
[0149] t=1797540276 check:check personality-p0:active:old_rule_absent_from_l1: expected=False actual=False OK
[0150] t=1797540276 check:check personality-p0:active:cancel_clears_canonical_overlay: expected=None actual=None OK
[0151] t=1797540276 check:check personality-p0:active:cancel_session_not_live: expected=False actual=False OK
[0152] t=1797540276 check:check personality-p0:active:cancel_restores_base_resolver: expected=False actual=False OK
[0153] t=1797540276 check:check personality-p0:active:restored_baseline_old_rule: expected=True actual=True OK
[0154] t=1797540276 check:check personality-p0:active:restored_no_temp_text: expected=0 actual=0 OK
[0155] t=1797540276 check:check personality-p0:active:restored_reply_delivered: expected=True actual=True OK
[0156] t=1797540276 check:check personality-p0:blunt:order_delivered: expected='delivered' actual='delivered' OK
[0157] t=1797540276 check:check personality-p0:blunt:canonical_overlay_applied: expected=True actual=True OK
[0158] t=1797540276 check:check personality-p0:blunt:canonical_storage_readable: expected=True actual=True OK
[0159] t=1797540276 check:check personality-p0:blunt:resolver_temporary: expected='temporary' actual='temporary' OK
[0160] t=1797540276 check:check personality-p0:blunt:resolver_text_matches: expected=True actual=True OK
[0161] t=1797540276 check:check personality-p0:blunt:replies_delivered: expected=3 actual=3 OK
[0162] t=1797540276 check:check personality-p0:blunt:temp_in_writer_system_once: expected=1 actual=1 OK
[0163] t=1797540276 check:check personality-p0:blunt:old_rule_absent_from_writer: expected=False actual=False OK
[0164] t=1797540276 check:check personality-p0:blunt:old_expression_absent: expected=False actual=False OK
[0165] t=1797540276 check:check personality-p0:blunt:old_expression_final_absent: expected=False actual=False OK
[0166] t=1797540276 check:check personality-p0:blunt:old_style_hint_absent: expected=False actual=False OK
[0167] t=1797540276 check:check personality-p0:blunt:old_speech_base_absent: expected=False actual=False OK
[0168] t=1797540276 check:check personality-p0:blunt:self_model_disclosure_preserved: expected=True actual=True OK
[0169] t=1797540276 check:check personality-p0:blunt:legacy_disclosure_absent: expected=False actual=False OK
[0170] t=1797540276 check:check personality-p0:blunt:manifest_core_temporary: expected='temporary' actual='temporary' OK
[0171] t=1797540276 check:check personality-p0:blunt:manifest_self_model_traits_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0172] t=1797540276 check:check personality-p0:blunt:manifest_expression_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0173] t=1797540276 check:check personality-p0:blunt:manifest_humor_craft_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0174] t=1797540276 check:check personality-p0:blunt:manifest_style_policy_hint_skipped: expected='replaced_by_temporary_personality' actual='replaced_by_temporary_personality' OK
[0175] t=1797540276 check:check personality-p0:blunt:temp_in_l1_profile: expected=True actual=True OK
[0176] t=1797540276 check:check personality-p0:blunt:old_rule_absent_from_l1: expected=False actual=False OK
[0177] t=1797540276 check:check personality-p0:blunt:cancel_clears_canonical_overlay: expected=None actual=None OK
[0178] t=1797540276 check:check personality-p0:blunt:cancel_session_not_live: expected=False actual=False OK
[0179] t=1797540276 check:check personality-p0:blunt:cancel_restores_base_resolver: expected=False actual=False OK
[0180] t=1797540276 check:check personality-p0:blunt:restored_baseline_old_rule: expected=True actual=True OK
[0181] t=1797540276 check:check personality-p0:blunt:restored_no_temp_text: expected=0 actual=0 OK
[0182] t=1797540276 check:check personality-p0:blunt:restored_reply_delivered: expected=True actual=True OK
[0183] t=1797540276 check:verdict verdict=PASS
