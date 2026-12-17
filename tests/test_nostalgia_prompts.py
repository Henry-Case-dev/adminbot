"""Раунд 9 (AGI Memory, spec §3.5.4/§3.5.2/§3.5.1, Q10) — промпт-канон
ностальгии и хелперы рендера (services/nostalgia_prompts.py).

Проверки: канон-текст (системная роль, UNCHANGED-контракт, max_words-слот,
запрет длинных тире в требованиях к ответу); UNCHANGED-детект (регистр/
пробелы); маркер слоя A (формат «nostalgia_hint: вспомни и вплети, если
уместно: [ГГГГ-ММ-ДД] текст» + фикс-кап); строки кандидата «год назад»
(имя/дата/текст); user-блок LLM (секции год-назад и золотых); нормализация
ответа (trim/схлопывание/кап). Никаких сетевых вызовов и БД.
"""
import datetime

from services.nostalgia_prompts import (
    NOSTALGIA_CORE_CANON,
    NOSTALGIA_PROMPT,
    PREV_NOSTALGIA_PROMPT,
    _years_ago_label,
    build_nostalgia_user,
    clean_llm_text,
    format_golden_line,
    format_nostalgia_hint,
    format_year_back_line,
    is_unchanged_response,
    parse_nostalgia_answer,
    render_episode_block,
)


# Эталонный слепок ПРЕДЫДУЩЕГО канона (ADR-1013-3): PREV обязан совпадать
# байт-в-байт с текстом до ревампа round 10.15.
_PREV_NOSTALGIA_PROMPT_REFERENCE = """\
Ты - тот же токсично-тёплый участник чата. В чате давно тихо. Тебе дают кусок памяти чата: события примерно год назад в этот день и/или старые факты по последней теме разговора. Если вспомнить уместно и по делу - напиши 1-2 короткие фразы «кстати...» в своём стиле: ленивая печать, без маркдауна, без кавычек-ёлочек и длинных тире. Максимум {max_words} слов в ответе.

Если вспоминать неуместно или память бедна - ответь ровно одним словом: UNCHANGED
"""

# Эталонный слепок канона ASAP5 W1 (27.10.2026) — прежние байты сохранены в
# модуле как PREV_NOSTALGIA_PROMPT_1027W1 (откат/дифф).
# P0 NOSTALGIA REWORK W1 (source-2026-10-27 NOST-01/02/04): память —
# многолетние исторические эпизоды; ответ типизирован (UNCHANGED / SAY +
# реплика); директива владельца §8, provenance «Переслано» и анти-вымысел —
# дословно.
# P0 NOSTALGIA REWORK W2 (source-2026-10-27 NOST-05/09): литературный шаблон
# («кстати» 1-2 фразы) и скрытая квота {max_words} сняты; критерий
# «объём ≠ интересность» добавлен; эталон обновлён под новые байты.
_NOSTALGIA_PROMPT_REFERENCE = """\
Ты - тот же токсично-тёплый участник чата. Тебе дают кусок памяти чата: эпизоды из истории этого чата за прошлые годы (один год, два, три и старше - ровно по тому, что реально есть в архиве, у каждого эпизода свои даты), старые факты по последней теме, а также лор чата и список местных мемов. Вспоминай прошлое естественно, когда есть интересная связь с разговором или само воспоминание действительно заслуживает внимания - забавная, живая или характерная деталь, из которой складывается история. Оценивай содержание, а не объём: много сообщений само по себе не делает эпизод интересным, а короткая меткая реплика может запомниться лучше длинной перепалки. Не склеивай несвязанные события и не вытягивай смысл из случайных фактов. Говори своими словами, сохраняя характер, юмор и свободу выражения: с иронией и сленгом из лора, будто вспомнил вслух. Форма свободная - короткая ремарка, наблюдение, развёрнутая история или естественное продолжение разговора; обязательных «кстати» нет, драматизация и пафос без повода не нужны. Ленивая печать, без маркдауна, без кавычек-ёлочек и длинных тире.

Строки памяти с пометкой «Переслано» - чужие новости и материалы не из этого чата: событие из пересланного текста - не событие чата, а люди в нём - не участники чата.

Ответ строй так: первой строкой ровно один вердикт - UNCHANGED или SAY. Если из воспоминания не получается осмысленной реплики, лучше промолчи: вердикт UNCHANGED и после него ничего. Если вспоминать неуместно, память бедна или кандидат скучный/односложный - тоже UNCHANGED. Отказ - нормальный и чаще всего правильный исход: не вытягивай воспоминание из слабого факта, не приписывай участникам того, чего нет в строках памяти и не публикуй текст о том, что вспоминать нечего или что история не та. Решил не вспоминать - ровно одно слово UNCHANGED, а не реплика. Решил вспомнить - вердикт SAY, а со второй строки сама реплика: своими словами, без объяснений, почему она годится, и без пересказа памяти от начала до конца. Если память предъявлена блоками с номерами «№», укажи после SAY номер блока, из которого родилась реплика (например SAY 2); если номеров нет - просто SAY.
"""


def _ts(offset_days: int) -> int:
    now = datetime.datetime.now()
    return int((now - datetime.timedelta(days=offset_days)).timestamp())


class TestCanon:
    def test_prev_prompt_snapshot_bytes(self):
        # ADR-1013-3: PREV — байт-в-байт слепок канона ДО ревампа 10.15.
        assert PREV_NOSTALGIA_PROMPT == _PREV_NOSTALGIA_PROMPT_REFERENCE

    def test_prompt_reference_bytes(self):
        # «эталон = код = тесты»: новый канон совпадает со слепком теста.
        assert NOSTALGIA_PROMPT == _NOSTALGIA_PROMPT_REFERENCE

    def test_prompt_canon_role_and_unchanged(self):
        text = NOSTALGIA_PROMPT
        assert "токсично-тёплый участник чата" in text
        assert "UNCHANGED" in text
        # user-блок «В чате давно тихо. Вот память:» собирается отдельно
        assert "Вот память:" not in text
        # NOST-09.1 (W2): предпосылка «давно тихо» ушла из канона
        # (сценарий A/B несёт user-блок)
        assert "давно тихо" not in text

    def test_prompt_canon_no_literary_template(self):
        """NOST-09.1 (W2, source NOST-09): обязательного литературного
        шаблона нет — «кстати»-форма и фиксированная длина не
        предписываются; форма свободная; драматизация без повода не нужна.
        Голос (ирония/сленг из лора) и технические правила вывода
        сохранены."""
        text = NOSTALGIA_PROMPT
        assert "обычно 1-2 короткими фразами" not in text
        assert "короткими фразами «кстати" not in text
        assert "Максимум" not in text
        assert "Форма свободная" in text
        assert "драматизация и пафос без повода не нужны" in text
        assert "с иронией и сленгом из лора" in text
        assert "будто вспомнил вслух" in text
        assert "без маркдауна" in text

    def test_prompt_canon_volume_is_not_interest(self):
        """NOST-05.2 (W2): объём ≠ интересность зафиксирован в каноне —
        количество сообщений не подменяет содержательную ценность."""
        for canon in (NOSTALGIA_PROMPT, NOSTALGIA_CORE_CANON):
            assert "Оценивай содержание, а не объём" in canon
            assert "не делает эпизод интересным" in canon

    def test_prompt_canon_no_hidden_length_quota(self):
        """NOST-09.2 (W2, правило владельца о квотах): скрытой квоты длины
        ({max_words}) в канонах нет; NOSTALGIA-OUTPUT-TRUNCATION-01: длина
        реплики определяется моделью, механического потолка нет. Слепки
        прежних байт сохранены для отката/диффа."""
        from services.nostalgia_prompts import (
            PREV_NOSTALGIA_CORE_CANON_1027W1,
            PREV_NOSTALGIA_PROMPT_1027W1,
        )
        for canon in (NOSTALGIA_PROMPT, NOSTALGIA_CORE_CANON):
            assert "{max_words}" not in canon
        # прежние байты (W1) не переписываются — там слот был
        assert "{max_words}" in PREV_NOSTALGIA_PROMPT_1027W1
        assert "{max_words}" in PREV_NOSTALGIA_CORE_CANON_1027W1

    def test_prompt_canon_living_style_markers(self):
        # ТЗ §3: живой стиль — ирония/сленг из лора, «вспомнил вслух».
        # FIX-CORRECTIVE-R1 (21.10.2026, §3 владельца): императивы «Вбрось…»/
        # «пробило»/«не пиши как робот-архивариус» сняты — модель сама
        # семантически оценивает ценность кандидата; отказ расширен и
        # объявлен нормальным исходом; длины в критериях ценности нет
        # (Addendum #3), анти-вымысел — одна строка.
        # ASAP5 W1 (source §8): критерий повода — директива владельца
        # («связь с разговором / само воспоминание заслуживает внимания»).
        text = NOSTALGIA_PROMPT
        assert "с иронией и сленгом из лора" in text
        assert "будто вспомнил вслух" in text
        assert "Вспоминай прошлое естественно" in text
        for imperative in ("Вбрось", "пробило на воспоминания",
                           "робот-архивариус"):
            assert imperative not in text, imperative
        assert "скучный/односложный" in text
        assert "Отказ - нормальный и чаще всего правильный исход" in text
        assert "не приписывай участникам того, чего нет в строках памяти" \
            in text
        # без критериев длины (Addendum #3: семантика, не слова;
        # NOST-09.2 W2: слот {max_words} удалён вовсе)
        assert "короче" not in text and "длиннее" not in text

    def test_asap5_owner_directive_verbatim(self):
        """ASAP5 W1 (source §8): директива владельца установлена дословно в
        обоих канонах (4 предложения §8)."""
        sentences = (
            "Вспоминай прошлое естественно, когда есть интересная связь "
            "с разговором или само воспоминание действительно заслуживает "
            "внимания",
            "Не склеивай несвязанные события и не вытягивай смысл из "
            "случайных фактов",
            "Говори своими словами, сохраняя характер, юмор и свободу "
            "выражения",
            "Если из воспоминания не получается осмысленной реплики, лучше "
            "промолчи",
        )
        from services.nostalgia_prompts import NOSTALGIA_CORE_CANON
        for canon in (NOSTALGIA_PROMPT, NOSTALGIA_CORE_CANON):
            for sentence in sentences:
                assert sentence in canon, (sentence, canon)

    def test_asap5_provenance_and_decline_form(self):
        """ASAP5 W1 (source §5/§6): provenance «Переслано» (репост ≠ событие
        чата) и форма отказа — ровно UNCHANGED, без публикации текста
        «вспоминать нечего / история не та»."""
        from services.nostalgia_prompts import NOSTALGIA_CORE_CANON
        for canon in (NOSTALGIA_PROMPT, NOSTALGIA_CORE_CANON):
            assert "Строки памяти с пометкой «Переслано»" in canon
            assert "не участники чата" in canon
            # форма отказа: самоотказ не публикуется как реплика
            assert "не публикуй текст о том, что вспоминать нечего" in canon
            assert "что история не та" in canon
            assert "ровно одно слово UNCHANGED, а не реплика" in canon

    def test_asap5_prev_r1_snapshot_is_outgoing_bytes(self):
        """PREV_1026 — байт-в-байт слепок канона R1 (21.10.2026) для
        отката/диффа: семантическая оценка «Оцени, есть ли…» сохранена."""
        from services.nostalgia_prompts import (
            PREV_NOSTALGIA_CORE_CANON_1026,
            PREV_NOSTALGIA_PROMPT_1026,
        )
        assert "Оцени, есть ли в памяти что-то" in PREV_NOSTALGIA_PROMPT_1026
        assert "Оцени, есть ли здесь что-то" in PREV_NOSTALGIA_CORE_CANON_1026
        assert PREV_NOSTALGIA_PROMPT_1026 != NOSTALGIA_PROMPT
        from services.nostalgia_prompts import NOSTALGIA_CORE_CANON
        assert PREV_NOSTALGIA_CORE_CANON_1026 != NOSTALGIA_CORE_CANON

    def test_core_canon_refusal_and_semantics(self):
        """CORE-канон (ON-путь) синхронен: директива §8 + право отказа +
        анти-вымысел; прежние байты — PREV_NOSTALGIA_CORE_CANON_1021 (R1),
        PREV_NOSTALGIA_CORE_CANON_1026 (R1→ASAP5 W1) и
        PREV_NOSTALGIA_CORE_CANON_1027W1 (W1→W2)."""
        from services.nostalgia_prompts import (
            NOSTALGIA_CORE_CANON,
            PREV_NOSTALGIA_CORE_CANON_1021,
        )
        assert "Вспоминай прошлое естественно" in NOSTALGIA_CORE_CANON
        assert "вбрось" not in NOSTALGIA_CORE_CANON
        assert "скучный/односложный" in NOSTALGIA_CORE_CANON
        assert "Отказ - нормальный и чаще всего правильный исход" \
            in NOSTALGIA_CORE_CANON
        # NOST-09.2 (W2): скрытая квота длины удалена и из CORE-канона
        assert "{max_words}" not in NOSTALGIA_CORE_CANON
        assert "—" not in NOSTALGIA_CORE_CANON
        # прежние байты заморожены: императив «вбрось» и узкий отказ
        assert "вбрось этот старый факт" in PREV_NOSTALGIA_CORE_CANON_1021
        assert "Если вспоминать неуместно или память бедна" \
            in PREV_NOSTALGIA_CORE_CANON_1021

    def test_prompt_no_max_words_placeholder(self):
        """NOST-09.2 (W2): слота {max_words} в каноне больше нет — канон не
        требует подстановки, format() без параметров безопасен."""
        assert "{max_words}" not in NOSTALGIA_PROMPT
        assert NOSTALGIA_PROMPT.format() == NOSTALGIA_PROMPT
        assert NOSTALGIA_CORE_CANON.format() == NOSTALGIA_CORE_CANON

    def test_prompt_no_em_dash_in_output_rules(self):
        # канон-стиль: длинных тире нет (дефис «-» допустим — дефисные
        # связки в промпте есть у всех канонов)
        assert "—" not in NOSTALGIA_PROMPT
        assert "—" not in PREV_NOSTALGIA_PROMPT

    def test_is_unchanged_response_cases(self):
        assert is_unchanged_response("UNCHANGED")
        assert is_unchanged_response("  unchanged \n")
        assert is_unchanged_response("Unchanged")
        assert not is_unchanged_response("UNCHANGED, кстати")
        assert not is_unchanged_response("")
        assert not is_unchanged_response(None)
        assert not is_unchanged_response("кстати, вася был прав")


class TestLayerAMarker:
    def test_format_nostalgia_hint(self):
        hint = format_nostalgia_hint("вася переехал в москву",
                                     _ts(400), 300)
        assert hint.startswith(
            "nostalgia_hint: вспомни и вплети, если уместно: [")
        assert hint.endswith("вася переехал в москву")
        assert len(hint) <= 300

    def test_format_nostalgia_hint_date_iso(self):
        ts = _ts(400)
        expected = datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
        hint = format_nostalgia_hint("факт", ts, 300)
        assert f"[{expected}]" in hint

    def test_format_nostalgia_hint_cap_chars(self):
        long_text = " ".join(["очень"] * 200)
        hint = format_nostalgia_hint(long_text, _ts(400), 100)
        assert len(hint) <= 100
        assert hint.startswith("nostalgia_hint:")

    def test_format_nostalgia_hint_empty_inputs(self):
        assert format_nostalgia_hint("", _ts(400), 300) == ""
        assert format_nostalgia_hint("   ", _ts(400), 300) == ""
        assert format_nostalgia_hint("текст", _ts(400), 0) == ""

    def test_format_nostalgia_hint_bad_ts(self):
        hint = format_nostalgia_hint("текст", None, 300)
        assert "[????-??-??]" in hint


class TestCandidateRender:
    def test_year_back_line_with_name(self):
        row = {"user_id": 42, "author_name": "Вася",
               "text": "  ездил в Москву  ", "timestamp": _ts(365)}
        line = format_year_back_line(row)
        assert line.startswith("[Вася ")
        assert line.endswith("]: ездил в Москву")
        assert "  " not in line

    def test_year_back_line_author_fallback(self):
        row = {"user_id": 42, "author_name": "", "text": "текст",
               "timestamp": _ts(365)}
        assert format_year_back_line(row).startswith("[42 ")

    def test_year_back_line_empty_text(self):
        row = {"user_id": 42, "author_name": "Вася", "text": "  ",
               "timestamp": _ts(365)}
        assert format_year_back_line(row) == ""

    def test_year_back_line_forward_provenance_label(self):
        """ASAP5 W1 (source §6): forward-строка несёт «Переслано: источник» —
        репост новости не выглядит как реплика участника."""
        row = {"user_id": 42, "author_name": "Вася",
               "text": "Вера Косачева умерла за 300 метров до финиша",
               "timestamp": _ts(365), "is_forward": 1,
               "forward_source": "Спорт-Новости"}
        line = format_year_back_line(row)
        assert line.startswith("[Вася ")
        assert "| Переслано: Спорт-Новости]" in line
        assert "умерла за 300 метров" in line

    def test_year_back_line_forward_without_source(self):
        row = {"user_id": 42, "author_name": "Вася", "text": "текст",
               "timestamp": _ts(365), "is_forward": 1, "forward_source": ""}
        assert "| Переслано]" in format_year_back_line(row)

    def test_year_back_line_non_forward_backward_compatible(self):
        """Строки без is_forward (легаси-row/старые вызовы) — байт-в-байт
        прежний рендер без provenance-лейбла."""
        row = {"user_id": 42, "author_name": "Вася", "text": "текст",
               "timestamp": _ts(365)}
        line = format_year_back_line(row)
        assert "Переслано" not in line
        assert line == format_year_back_line(dict(row))  # детерминированно
        # is_forward=0 → лейбла нет
        assert "Переслано" not in format_year_back_line(
            {**row, "is_forward": 0, "forward_source": "Спорт-Новости"})

    def test_golden_line(self):
        row = {"id": 7, "fact": "купил квартиру", "rag_ts": _ts(500)}
        line = format_golden_line(row)
        expected = datetime.datetime.fromtimestamp(
            _ts(500)).strftime("%Y-%m-%d")
        assert line == f"[{expected}] купил квартиру"


class TestUserBlock:
    def test_build_nostalgia_user_only_year_back(self):
        user = build_nostalgia_user(["[Вася 2024-07-12]: переезд"], [])
        assert user.startswith("В чате давно тихо. Вот память:")
        assert "События примерно год назад в этот день" in user
        assert "Старые факты" not in user

    def test_build_nostalgia_user_only_golden(self):
        user = build_nostalgia_user([], ["[2023-01-01] старый факт"])
        assert "Старые факты по последней теме разговора" in user
        assert "год назад" not in user

    def test_build_nostalgia_user_both_sections(self):
        user = build_nostalgia_user(["[Вася 2024-07-12]: a"],
                                    ["[2023-01-01] b", "[2023-01-02] c"])
        assert "События примерно год назад" in user
        assert "Старые факты по последней теме" in user
        assert "[2023-01-01] b" in user
        assert "[2023-01-02] c" in user

    def test_build_nostalgia_user_empty(self):
        assert build_nostalgia_user([], []) == ""

    def test_build_nostalgia_user_backward_compatible(self):
        # обратная совместимость: старый вызов (2 аргумента) без лора/мемов
        user = build_nostalgia_user(["[Вася 2024-07-12]: a"],
                                    ["[2023-01-01] b"])
        assert "Лор чата" not in user
        assert "Локальные мемы" not in user
        assert "События примерно год назад" in user
        assert "Старые факты по последней теме" in user

    def test_build_nostalgia_user_lore_section(self):
        user = build_nostalgia_user([], [], lore="  тут   шутят\nжёстко  ")
        assert "Лор чата (как тут принято общаться):" in user
        assert "тут шутят жёстко" in user

    def test_build_nostalgia_user_memes_section(self):
        rows = [{"fact": "вася = торт", "target_user": "Вася"},
                {"fact": "понедельник = боль", "target_user": None}]
        user = build_nostalgia_user([], [], memes=rows)
        assert "Локальные мемы (местные ярлыки и шутки):" in user
        assert "- [Вася] вася = торт" in user
        assert "- понедельник = боль" in user

    def test_build_nostalgia_user_sections_order(self):
        user = build_nostalgia_user(["[Вася 2024-07-12]: a"],
                                    ["[2023-01-01] b"],
                                    lore="лор", memes=[{"fact": "мем"}])
        i_year = user.index("События примерно год назад")
        i_golden = user.index("Старые факты по последней теме")
        i_lore = user.index("Лор чата")
        i_memes = user.index("Локальные мемы")
        assert i_year < i_golden < i_lore < i_memes

    def test_build_nostalgia_user_lore_capped_by_word(self):
        lore = " ".join(["оченьдлинноеслово"] * 200)
        user = build_nostalgia_user([], [], lore=lore)
        lore_part = user.split("Лор чата (как тут принято общаться):\n", 1)[1]
        assert len(lore_part) <= 600
        assert not lore_part.endswith(" ")
        # обрезка по границе слова: последний токен не обрублен
        assert lore_part.split(" ")[-1] == "оченьдлинноеслово"

    def test_build_nostalgia_user_memes_capped(self):
        rows = [{"fact": f"мем номер {i}"} for i in range(25)]
        user = build_nostalgia_user([], [], memes=rows)
        assert user.count("- мем номер") == 10

    def test_build_nostalgia_user_meme_capped_chars(self):
        rows = [{"fact": "х" * 500, "target_user": "Вася"}]
        user = build_nostalgia_user([], [], memes=rows)
        line = [l for l in user.splitlines() if l.startswith("- [Вася]")][0]
        assert len(line) - len("- [Вася] ") <= 120

    def test_build_nostalgia_user_blank_lore_and_memes_omitted(self):
        user = build_nostalgia_user([], [], lore="   ", memes=[])
        assert user == ""
        # мем с пустым фактом не создаёт секцию
        assert build_nostalgia_user([], [], memes=[{"fact": "  "}]) == ""


class TestCleanText:
    def test_clean_preserves_paragraphs_and_formatting(self):
        # NOSTALGIA-OUTPUT-TRUNCATION-01: не схлопывать пробелы/абзацы —
        # только CRLF/CR → LF и trim внешних пробелов.
        assert clean_llm_text(
            "  ага,\r\n\r\n  как  тогда   \nвторая строка  \r") == \
            "ага,\n\n  как  тогда   \nвторая строка"

    def test_clean_does_not_cap_chars(self):
        raw = ("первый абзац\n\n" + "абв " * 400).strip()
        text = clean_llm_text(raw)
        assert text == raw
        assert len(text) > 400

    def test_clean_keeps_unchanged_as_text(self):
        # UNCHANGED-детект — отдельная функция; clean не решает статус
        assert clean_llm_text("UNCHANGED") == "UNCHANGED"

    def test_clean_empty(self):
        assert clean_llm_text("") == ""
        assert clean_llm_text(None) == ""


class TestTypedVerdictProtocol:
    """P0 NOSTALGIA REWORK W1 (source-2026-10-27 NOST-01): семантический
    страж по фразам (_SELF_DECLINE_* / is_self_declining_text) УДАЛЁН
    (запрещено искать смысл перечислением фраз). Отказ — типизированный
    вердикт того же LLM-вызова: ровно UNCHANGED (формальный контракт
    сохранён) или SAY + реплика со второй строки; ответ без вердикта —
    легаси-контент (обратная совместимость). Парсер — детерминированный
    разбор служебного маркера, не смысловой анализ текста."""

    def test_self_decline_hardcode_removed(self):
        """NOST-01/NOST-16: семантический хардкод старой реализации удалён
        из модуля (ни функции-стража, ни списков фраз не существует)."""
        import services.nostalgia_prompts as np_mod
        assert not hasattr(np_mod, "is_self_declining_text")
        assert not hasattr(np_mod, "_SELF_DECLINE_VERDICT_RES")
        assert not hasattr(np_mod, "_SELF_DECLINE_NOTHING_RE")
        assert not hasattr(np_mod, "_SELF_DECLINE_NOTHING_REV_RE")
        assert not hasattr(np_mod, "_SELF_DECLINE_ALL_RES")

    def test_unchanged_verdict(self):
        # ровно UNCHANGED (формальный контракт, spec §3.5.4) — отказ
        assert parse_nostalgia_answer("UNCHANGED") == ("unchanged", "")
        assert parse_nostalgia_answer("  unchanged \n") == \
            ("unchanged", "")
        assert parse_nostalgia_answer("Unchanged") == ("unchanged", "")
        assert parse_nostalgia_answer("") == ("legacy", "")
        assert parse_nostalgia_answer(None) == ("legacy", "")

    def test_say_verdict_extracts_replica(self):
        # SAY + вторая строка — реплика без маркера
        verdict, text = parse_nostalgia_answer(
            "SAY\nкстати, год назад торт у васи пол отвесил")
        assert verdict == "say"
        assert text == "кстати, год назад торт у васи пол отвесил"

    def test_say_multiline_replica_kept(self):
        verdict, text = parse_nostalgia_answer(
            "SAY\nпервая строка\nвторая строка")
        assert verdict == "say"
        assert text == "первая строка\nвторая строка"

    def test_bare_say_no_content_is_empty_say(self):
        # ровно SAY без содержимого — вердикт say, текста нет (пусто →
        # вызывающий решает как empty)
        assert parse_nostalgia_answer("SAY") == ("say", "")
        assert parse_nostalgia_answer("  SAY  \n ") == ("say", "")

    def test_legacy_free_text_treated_as_content(self):
        # ответ без вердикта (старые клиенты/моки) — легаси-контент
        assert parse_nostalgia_answer(
            "кстати, помню как тогда было") == \
            ("legacy", "кстати, помню как тогда было")
        # слово SAY внутри контента (не первой строкой) не маркер
        assert parse_nostalgia_answer(
            "ну это было say-моментом, короче") == \
            ("legacy", "ну это было say-моментом, короче")

    def test_canon_decline_form_pins_kept(self):
        # пины формы отказа W1 сохранены дословно в обоих канонах
        for canon in (NOSTALGIA_PROMPT, NOSTALGIA_CORE_CANON):
            assert "не публикуй текст о том, что вспоминать нечего" in canon
            assert "что история не та" in canon
            assert "ровно одно слово UNCHANGED, а не реплика" in canon
            assert "первой строкой ровно один вердикт - UNCHANGED или SAY" \
                in canon

    def test_prev_1027_snapshot_is_outgoing_bytes(self):
        """PREV_1027 — байт-в-байт слепок канона ASAP5 W1 для отката/диффа
        (прецедент PREV_*_1026)."""
        from services.nostalgia_prompts import (
            PREV_NOSTALGIA_CORE_CANON_1027,
            PREV_NOSTALGIA_PROMPT_1027,
        )
        assert "события примерно год назад в этот день" \
            in PREV_NOSTALGIA_PROMPT_1027
        assert "Ответ строй так" not in PREV_NOSTALGIA_PROMPT_1027
        assert "события примерно год назад в этот день" \
            in PREV_NOSTALGIA_CORE_CANON_1027
        assert PREV_NOSTALGIA_PROMPT_1027 != NOSTALGIA_PROMPT
        assert PREV_NOSTALGIA_CORE_CANON_1027 != NOSTALGIA_CORE_CANON


class TestEpisodesRender:
    """P0 REWORK W1 (NOST-02/04): блоки исторических эпизодов в user-блоке —
    честные заголовки по фактическим границам, provenance строк, имена по
    uid."""

    def test_years_ago_labels(self):
        assert _years_ago_label(1) == "1 год назад"
        assert _years_ago_label(2) == "2 года назад"
        assert _years_ago_label(3) == "3 года назад"
        assert _years_ago_label(5) == "5 лет назад"
        assert _years_ago_label(11) == "11 лет назад"
        assert _years_ago_label(12) == "12 лет назад"
        assert _years_ago_label(22) == "22 года назад"

    def test_episode_block_header_and_lines(self):
        ep = {"years_ago": 2, "start_ts": 1_700_000_000,
              "end_ts": 1_700_100_000,
              "lines": ["[Вася 2023-11-14]: старт", "[Вася 2023-11-15]: финал"]}
        block = render_episode_block(ep)
        assert block.startswith("2 года назад (")
        assert "—" in block and "):" in block
        assert "[Вася 2023-11-14]: старт" in block
        assert "[Вася 2023-11-15]: финал" in block

    def test_episode_block_empty_lines(self):
        assert render_episode_block({"years_ago": 3, "lines": []}) == ""
        assert render_episode_block({}) == ""

    def test_display_names_override_stale_author(self):
        """NOST-07.3/T26: актуальный алиас по uid приоритетнее
        исторического author_name (старое имя не подменяет актуальное)."""
        row = {"user_id": 42, "author_name": "СтарыйВася", "text": "текст",
               "timestamp": _ts(365)}
        line = format_year_back_line(row, {42: "Вася"})
        assert line.startswith("[Вася ")
        assert "СтарыйВася" not in line

    def test_display_names_fallback_author_name(self):
        """Без алиаса — исторический author_name (старые имена остаются
        пригодными). Воркер не кладёт в карту «имя = сам id» (прецедент
        direct_chat: «автор 12345» не выдумывается), поэтому рендер не
        встречает такого значения; пустая карта/None — author_name."""
        row = {"user_id": 42, "author_name": "Вася", "text": "текст",
               "timestamp": _ts(365)}
        assert format_year_back_line(row, {}).startswith("[Вася ")
        assert format_year_back_line(row, None).startswith("[Вася ")

    def test_build_user_with_episodes_replaces_year_section(self):
        """Непустой episodes → историческая секция из блоков эпизодов;
        легаси-путь year_lines сохранён для обратной совместимости."""
        ep = {"years_ago": 2, "start_ts": 1_700_000_000,
              "end_ts": 1_700_010_000,
              "lines": ["[Вася 2023-11-14]: поехали на озеро"]}
        user = build_nostalgia_user([], [], episodes=[ep])
        assert "Эпизоды из истории чата за прошлые годы:" in user
        assert "2 года назад" in user
        assert "[Вася 2023-11-14]: поехали на озеро" in user
        # легаси: без episodes — прежняя секция
        legacy = build_nostalgia_user(["[Вася 2024-07-12]: a"], [])
        assert "События примерно год назад в этот день" in legacy
        assert "Эпизоды из истории чата" not in legacy

    def test_build_user_episodes_and_golden_order(self):
        ep = {"years_ago": 1, "start_ts": 1_700_000_000,
              "end_ts": 1_700_010_000, "lines": ["[Вася 2023-11-14]: а"]}
        user = build_nostalgia_user([], ["[2023-01-01] b"], episodes=[ep])
        assert user.index("Эпизоды из истории чата") < \
            user.index("Старые факты по последней теме")
