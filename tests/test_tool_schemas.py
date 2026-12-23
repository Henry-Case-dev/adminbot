"""Эпик 04.09.2026 (3.3, AC-2.7) — схемы инструментов: имена, структура
JSON Schema (type/function/parameters), enum time_range, required.

Раунд 9 (AGI Memory, T-820, spec §3.2.1/Q6): третий инструмент dig_into_lore;
порядок TOOL_CALLING_TOOLS = канону R9 (query_chat_memory → dig_into_lore →
execute_web_search); параметры query/year/person/mode (enum, default both).
"""
import json

from services.tool_schemas import (
    LORE_COMPILER_TOOL_NAME,
    TOOL_CALLING_TOOLS,
    TOOL_COMPILE_LORE_STORY,
    TOOL_DIG_INTO_LORE,
    TOOL_EXECUTE_WEB_SEARCH,
    TOOL_QUERY_CHAT_MEMORY,
    active_tools,
)


NEW_CAPABILITY_TOOLS = [
    "send_message", "send_media", "fetch_media", "resolve_participants",
    "get_parameters", "set_parameter", "get_behavior_modules",
    "set_behavior_module",
    "get_chat_analytics", "summarize_chat", "shop_service_request",
    "browser", "render_chart", "linked_chat",
]


class TestToolSchemas:
    def test_twelve_tools_in_expected_order(self):
        # Раунд 10.15 (F8, T-1611): канон R9 (память → лор → веб) + 4 новых
        # в конце; 10.20 (C/T-1887): +compile_lore_story → 8;
        # 10.23 (F5/ADR-1023-5 D2): +generate_image → 9;
        # 10.24 (F19/ADR-1024-20 §2.1): +transcribe_video → 10 (в конец,
        # первые 9 байт-в-байт); 10.26 (A2/ADR-1026-15 D5): +fetch_article → 11
        # (в конец, первые 10 байт-в-байт); 10.26 (A6/ADR-1026-18 D1):
        # +get_user_context → 12 (в конец, первые 11 байт-в-байт).
        # MCA-19 (10.43): +recognize_image → 13. MCA-20 (10.44,
        # ADR-1028-20 §7.5): +fact_check → 14 (в конец, первые 13
        # байт-в-байт). ASAP5 §20 (edit-route, 27.10.2026): +edit_image → 15
        # (в конец, первые 14 байт-в-байт). Существующие имена/схемы не
        # EVOL-SRC-READER (W6): +read_source_code → 16 (в конец, первые 15
        # байт-в-байт). SELF-DIAG-01 D3: +inspect_runtime → 17 (в конец).
        # SELF-DIAG-01 D5/D6: +prompt_readback → 18 (в конец, защищённый
        # серверный readback; первые 17 имён байт-в-байт).
        assert [t["function"]["name"] for t in TOOL_CALLING_TOOLS] == [
            "query_chat_memory", "dig_into_lore", "execute_web_search",
            "summarize_video", "download_media", "get_bot_health",
            "get_recent_history", "compile_lore_story", "generate_image",
            "transcribe_video", "fetch_article", "get_user_context",
            "recognize_image", "fact_check", "edit_image",
            "read_source_code", "inspect_runtime", "prompt_readback",
            "search_social_sources", "get_current_state"] + NEW_CAPABILITY_TOOLS

    def _assert_function_schema(self, tool, name, required):
        assert tool["type"] == "function"
        fn = tool["function"]
        assert fn["name"] == name
        assert fn["description"].strip()
        params = fn["parameters"]
        assert params["type"] == "object"
        assert params["required"] == required
        assert params["additionalProperties"] is False
        # JSON-сериализуемость (отправляется в payload)
        json.dumps(tool)

    def test_execute_web_search_schema(self):
        self._assert_function_schema(
            TOOL_EXECUTE_WEB_SEARCH, "execute_web_search", ["query"])
        props = TOOL_EXECUTE_WEB_SEARCH["function"]["parameters"]["properties"]
        assert props["query"]["type"] == "string"

    def test_query_chat_memory_schema(self):
        self._assert_function_schema(
            TOOL_QUERY_CHAT_MEMORY, "query_chat_memory", ["query"])
        props = TOOL_QUERY_CHAT_MEMORY["function"]["parameters"]["properties"]
        assert props["query"]["type"] == "string"
        time_range = props["time_range"]
        assert time_range["enum"] == ["last_day", "last_week", "last_month", "all"]
        assert time_range["default"] == "all"

    def test_dig_into_lore_schema(self):
        """Раунд 9 (spec §3.2.1/Q6): query (required), year int, person str,
        mode enum messages|facts|both default both."""
        self._assert_function_schema(
            TOOL_DIG_INTO_LORE, "dig_into_lore", ["query"])
        props = TOOL_DIG_INTO_LORE["function"]["parameters"]["properties"]
        assert props["query"]["type"] == "string"
        assert props["year"]["type"] == "integer"
        assert props["person"]["type"] == "string"
        mode = props["mode"]
        assert mode["enum"] == ["messages", "facts", "both"]
        assert mode["default"] == "both"

    def test_dig_description_covers_fast_factual_routing(self):
        """10.20 (БЛОК 2.5, ADR-1020-2 п.4): роутинг-пара
        dig_into_lore ↔ compile_lore_story — dig EN-формулировка (дословно по
        ТЗ, стр. 55-56): fast/factual lookups, minimal precise facts."""
        desc = TOOL_DIG_INTO_LORE["function"]["description"]
        assert "fast, factual lookups" in desc
        assert "Who owns X?" in desc
        assert "When did Y happen?" in desc
        assert "minimal, precise facts" in desc
        assert TOOL_DIG_INTO_LORE["function"]["name"] == "dig_into_lore"

    def test_compile_lore_story_schema(self):
        """10.20 (C/T-1887, ТЗ стр. 56): 8-й инструмент — topic (required),
        EN-description дословно, additionalProperties=False."""
        self._assert_function_schema(
            TOOL_COMPILE_LORE_STORY, "compile_lore_story", ["topic"])
        props = TOOL_COMPILE_LORE_STORY["function"]["parameters"]["properties"]
        assert props["topic"]["type"] == "string"

    def test_compile_lore_story_description_verbatim(self):
        """EN-description — дословно по ТЗ (роутинг-пара с dig_into_lore)."""
        desc = TOOL_COMPILE_LORE_STORY["function"]["description"]
        assert desc == (
            "Use this ONLY when the user asks to explain a meme, tell a "
            "story, or give a comprehensive historical overview of a topic. "
            "Heavy narrative tool.")

    def test_active_tools_flag_on_off(self):
        """10.20 (О3/T-1887) + 10.23 (F5) + 10.26 (A2): lore OFF →
        compile_lore_story исключён; image ON → generate_image присутствует
        9-м; fetch_article (A2, default ON) — в хвосте."""
        assert [t["function"]["name"]
                for t in active_tools(True, image_generation_enabled=True)] == [
            t["function"]["name"] for t in TOOL_CALLING_TOOLS]
        # F19: transcribe_video (default ON) и A2 fetch_article (default ON)
        # остаются в списке при любых per-chat флагах — гейтятся env-флагами.
        disabled = [t["function"]["name"] for t in active_tools(False)]
        assert disabled == [
            "query_chat_memory", "dig_into_lore", "execute_web_search",
            "summarize_video", "download_media", "get_bot_health",
            "get_recent_history", "transcribe_video", "fetch_article",
            "get_user_context", "recognize_image", "fact_check",
            "read_source_code", "inspect_runtime", "prompt_readback",
            "search_social_sources", "get_current_state"] + NEW_CAPABILITY_TOOLS
        assert LORE_COMPILER_TOOL_NAME not in disabled

    def test_active_tools_image_flag_gate(self):
        """F5 (ADR-1023-5 D2): image OFF (дефолт) → без generate_image;
        image ON → полный канон (F19/A2/MCA-20 — в хвосте).
        ASAP5 §20: edit_image живёт в ТОМ ЖЕ модуле изображений — OFF
        убирает оба инструмента."""
        names_off = [t["function"]["name"] for t in active_tools()]
        assert names_off == [
            "query_chat_memory", "dig_into_lore", "execute_web_search",
            "summarize_video", "download_media", "get_bot_health",
            "get_recent_history", "compile_lore_story", "transcribe_video",
            "fetch_article", "get_user_context", "recognize_image",
            "fact_check", "read_source_code", "inspect_runtime",
            "prompt_readback", "search_social_sources",
            "get_current_state"] + NEW_CAPABILITY_TOOLS
        names_on = [t["function"]["name"]
                    for t in active_tools(image_generation_enabled=True)]
        assert names_on == [
            "query_chat_memory", "dig_into_lore", "execute_web_search",
            "summarize_video", "download_media", "get_bot_health",
            "get_recent_history", "compile_lore_story", "generate_image",
            "transcribe_video", "fetch_article", "get_user_context",
            "recognize_image", "fact_check", "edit_image",
            "read_source_code", "inspect_runtime", "prompt_readback",
            "search_social_sources", "get_current_state"] + NEW_CAPABILITY_TOOLS

    def test_active_tools_default_on(self):
        """О3: код-дефолт «Летописца» — ON; F19 transcribe_video, A2
        fetch_article, A6 get_user_context и MCA-20 fact_check — ON по
        умолчанию (image OFF → 17 имён; +inspect_runtime D3;
        +prompt_readback D5/D6; +search_social_sources LP-12-B ON).
        """
        assert len(active_tools()) == 32

    def test_active_tools_does_not_mutate_snapshot(self):
        """active_tools возвращает новый список — снапшот не мутируется.
        (lore OFF → compile_lore_story исключён; image OFF → generate_image
        и edit_image исключены: 20 − 3 = 17 при социальном источнике ON;
        social gate OFF → 16.)"""
        off = active_tools(False)
        assert len(off) == 31
        assert len(TOOL_CALLING_TOOLS) == 34
        social_off = active_tools(False, social_sources_enabled=False)
        assert len(social_off) == 30
        assert "search_social_sources" not in [
            t["function"]["name"] for t in social_off]

    # Bugfix 04.09.2026 (Часть 2, AC-3.4): расширенные description'ы.
    # 10.20 (БЛОК 7.4, T-1925): все description — EN (ревизия канона 3.3).
    def test_query_chat_memory_description_covers_count_questions(self):
        desc = TOOL_QUERY_CHAT_MEMORY["function"]["description"]
        assert "chat's history" in desc
        assert "Call FIRST" in desc
        assert "statistics" in desc
        assert "date range" in desc

    def test_execute_web_search_description_covers_fresh_data(self):
        desc = TOOL_EXECUTE_WEB_SEARCH["function"]["description"]
        assert "news" in desc
        assert "fresh" in desc
        assert "verification" in desc
        assert "memory" in desc

    def test_all_tools_list_is_mutable_snapshot(self):
        # A6 (ADR-1026-18 D1): канон R9 = 12; MCA-19 (ADR-1028-19 §8.6) = 13;
        # MCA-20 = 14; ASAP5 §20 (edit-route) = 15; EVOL-SRC-READER (W6) = 16;
        # SELF-DIAG-01 D3 = 17 (inspect_runtime); D5/D6 = 18 (prompt_readback);
        # LP-12-B = 19 (search_social_sources в хвосте).
        assert len(TOOL_CALLING_TOOLS) == 34

    def test_canon_unchanged_by_action_runtime_contract(self):
        """AR-C1: типизированные ссылки/envelope живут out-of-band и НЕ
        добавляют инструмент, аргумент или новую схему в канон."""
        names = [t["function"]["name"] for t in TOOL_CALLING_TOOLS]
        assert len(names) == 34
        assert len(set(names)) == 34
        assert names[0] == "query_chat_memory"
        assert names[18] == "search_social_sources"
        assert names[19] == "get_current_state"
        assert names[20:] == NEW_CAPABILITY_TOOLS
        assert names[32:] == ["render_chart", "linked_chat"]
        blob = json.dumps(TOOL_CALLING_TOOLS, ensure_ascii=False)
        for out_of_band in ("typed_outputs", "artifact_refs",
                            "delivery_refs", "provenance"):
            assert out_of_band not in blob

    def test_all_canon_tool_schemas_are_closed_object_schemas(self):
        """Аддитивная проверка формы: каждый канонический инструмент —
        function-схема с object-параметрами и closed additionalProperties."""
        for tool in TOOL_CALLING_TOOLS:
            assert tool["type"] == "function"
            fn = tool["function"]
            assert fn["name"] and fn["description"].strip()
            params = fn["parameters"]
            assert params["type"] == "object"
            assert params["additionalProperties"] is False
            assert isinstance(params.get("required", []), list)
            json.dumps(tool)
