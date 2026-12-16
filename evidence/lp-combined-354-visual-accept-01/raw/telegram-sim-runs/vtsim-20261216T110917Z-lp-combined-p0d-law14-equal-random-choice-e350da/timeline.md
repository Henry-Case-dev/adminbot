# Virtual Telegram run vtsim-20261216T110917Z-lp-combined-p0d-law14-equal-random-choice-e350da

- Scenario: lp-combined-p0d-law14-equal-random-choice
- Verdict: PASS
- Seed: 11
- Commit: fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2
- Checks: 16 (16 ok)

- Final virtual time: 1797419357

[0001] t=1797419357 check:check Управляемая случайная граница сохраняет авторский пул: expected=('мои мозги расплавились от твоего бреда', 'внутренняя ошибка базы, иди нахуй', 'я подавился токенами, попробуй позже') actual=('мои мозги расплавились от твоего бреда', 'внутренняя ошибка базы, иди нахуй', 'я подавился токенами, попробуй позже') OK
[0002] t=1797419357 check:check Точная фраза присутствует в авторском пуле: expected=True actual=True OK
[0003] t=1797419357 check:check Точная фраза не входит в нейтральный пул: expected=True actual=True OK
[0004] t=1797419357 virtual_participant:user_message {"message_id":5301,"name":"Оля","text":"Бот, что скажешь про повторную ошибку?","user_id":11}
[0005] t=1797419357 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5301 text='мои мозги расплавились от твоего бреда'
[0006] t=1797419357 check:check Оля (равный выбор): ровно одна реплика: expected=1 actual=1 OK
[0007] t=1797419357 check:check Оля (равный выбор): reply на текущее сообщение: expected=5301 actual=5301 OK
[0008] t=1797419357 check:check Оля (равный выбор): точная авторская фраза: expected='мои мозги расплавились от твоего бреда' actual='мои мозги расплавились от твоего бреда' OK
[0009] t=1797419357 check:check Оля (равный выбор): без клавиатуры: expected=True actual=True OK
[0010] t=1797419357 virtual_participant:user_message {"message_id":5302,"name":"Лиля","text":"Бот, а у меня тот же сбой?","user_id":12}
[0011] t=1797419357 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=5302 text='мои мозги расплавились от твоего бреда'
[0012] t=1797419357 check:check Лиля (равный выбор): ровно одна реплика: expected=1 actual=1 OK
[0013] t=1797419357 check:check Лиля (равный выбор): reply на текущее сообщение: expected=5302 actual=5302 OK
[0014] t=1797419357 check:check Лиля (равный выбор): точная авторская фраза: expected='мои мозги расплавились от твоего бреда' actual='мои мозги расплавились от твоего бреда' OK
[0015] t=1797419357 check:check Лиля (равный выбор): без клавиатуры: expected=True actual=True OK
[0016] t=1797419357 check:check Одинаковые независимые реплики обе доставлены (2 из 2): expected=2 actual=2 OK
[0017] t=1797419357 check:check Нет подавления/ротации: сообщения имеют разные id: expected=True actual=True OK
[0018] t=1797419357 check:check random.choice получил CHAT_ERROR_PHRASES дважды: expected=2 actual=2 OK
[0019] t=1797419357 check:check Нейтральный пул не использован: expected=0 actual=0 OK
[0020] t=1797419357 check:check direct_fallback_delivery: два события успешной доставки: expected=True actual=True OK
[0021] t=1797419357 check:verdict verdict=PASS
