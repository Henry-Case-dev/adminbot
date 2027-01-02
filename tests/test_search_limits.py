"""WEB-SEARCH-QUALITY-01 S6: adaptive search limits/modes, provenance,
validation, migration preservation, deadline/capacity and handler cooldown."""
import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import auto_budget
from services import hot_config as hot
from services import search_limits as sl
from services.search_aggregator import AllSearchEnginesFailedException
from services.search_hits import Deadline


def _set_hot(monkeypatch, mapping):
    original = hot.get

    def fake_get(key, default=None):
        if key in mapping:
            return mapping[key]
        return default

    monkeypatch.setattr(hot, "get", fake_get)
    return original


def _clear_env(monkeypatch):
    for field in ("SEARCH_RESPONSE_MODE", "SEARCH_COOLDOWN_MODE",
                  "SEARCH_CONTEXT_MODE", "SEARCH_CANDIDATES_MODE",
                  "SEARCH_CAPACITY_MODE", "SEARCH_DEADLINE_MODE"):
        monkeypatch.delenv(field, raising=False)


@pytest.fixture
def no_chat_cache(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(hot, "get_config_cache", lambda: None)


class TestModesAndProvenance:
    @pytest.mark.asyncio
    async def test_factory_defaults(self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {})
        resp = await sl.resolve_response_mode(None)
        cool = await sl.resolve_cooldown_mode(None)
        ctx = await sl.resolve_context_mode(None)
        cand = await sl.resolve_candidates_mode(None)
        cap = await sl.resolve_capacity_mode(None)
        deadline = await sl.resolve_deadline_mode(None)
        assert resp.mode == "auto" and resp.value is None
        assert cool.mode == "none" and cool.value is None
        assert ctx.mode == "auto" and ctx.value is None
        assert cand.mode == "auto" and cand.value is None
        assert cap.mode == "auto" and cap.value is None
        assert deadline.mode == "auto" and deadline.value is None
        assert resp.source in ("factory", "env")

    @pytest.mark.asyncio
    async def test_legacy_persisted_numeric_derived_as_legacy_manual(
            self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_max_symbols": 8000,
            "limits.search_cooldown_seconds": 300.0,
            "limits.search_context_messages": 6,
        })
        resp = await sl.resolve_response_mode(None)
        cool = await sl.resolve_cooldown_mode(None)
        ctx = await sl.resolve_context_mode(None)
        assert resp.mode == "legacy_manual"
        assert resp.value == 8000
        assert resp.legacy_persisted is True and resp.source == "global"
        assert cool.mode == "legacy_manual"
        assert cool.value == 300.0
        assert ctx.mode == "legacy_manual"
        assert ctx.value == 6
        assert "legacy_numeric_saved_without_mode" in resp.notes

    @pytest.mark.asyncio
    async def test_explicit_mode_wins_and_auto_ignores_numeric(
            self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_response_mode": "auto",
            "limits.search_max_symbols": 8000,
            "limits.search_candidates_mode": "auto",
            "limits.search_candidates_limit": 3,
        })
        resp = await sl.resolve_response_mode(None)
        assert resp.mode == "auto" and resp.value is None
        cand = await sl.resolve_candidates_mode(None)
        assert cand.mode == "auto" and cand.value is None
        assert cand.legacy_value == 3  # shown, not applied

    @pytest.mark.asyncio
    async def test_manual_mode_uses_saved_numeric_or_manual_value(
            self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_response_mode": "manual",
            "limits.search_max_symbols": 8000,
            "limits.search_candidates_mode": "manual",
            "limits.search_candidates_limit": 4,
            "limits.search_capacity_mode": "manual",
            "limits.search_capacity_chars": 1200,
            "limits.search_deadline_mode": "manual",
            "limits.search_deadline_seconds": 2.5,
        })
        resp = await sl.resolve_response_mode(None)
        assert resp.mode == "manual" and resp.value == 8000
        cand = await sl.resolve_candidates_mode(None)
        assert cand.mode == "manual" and cand.value == 4
        cap = await sl.resolve_capacity_mode(None)
        assert cap.mode == "manual" and cap.value == 1200
        deadline = await sl.resolve_deadline_mode(None)
        assert deadline.mode == "manual" and deadline.value == 2.5

    @pytest.mark.asyncio
    async def test_manual_missing_value_is_rejected_by_validation_and_falls_back(
            self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_candidates_mode": "manual",
            "limits.search_deadline_mode": "manual",
            "limits.search_deadline_seconds": None,
        })
        with pytest.raises(ValueError):
            sl.validate_search_update({
                "limits.search_candidates_mode": "manual",
                "limits.search_candidates_limit": None,
            })
        assert sl.validate_search_update({
            "limits.search_candidates_mode": "manual",
            "limits.search_candidates_limit": 5,
        })["limits.search_candidates_limit"] == 5
        assert sl.validate_search_update({
            "limits.search_candidates_mode": "auto",
            "limits.search_candidates_limit": None,
        })["limits.search_candidates_limit"] is None
        cand = await sl.resolve_candidates_mode(None)
        assert cand.mode == "auto"  # invalid manual config not silently applied
        assert "manual_value_missing_fallback_auto" in cand.notes
        deadline = await sl.resolve_deadline_mode(None)
        assert deadline.mode == "auto"

    @pytest.mark.asyncio
    async def test_deadline_manual_bound_and_earlier_base_kept(
            self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_deadline_mode": "manual",
            "limits.search_deadline_seconds": 30,
        })
        base = Deadline(deadline_at=time.time() + 5, source="model",
                        hard=True)
        resolved = await sl.resolve_search_deadline(None, base_deadline=base)
        deadline = sl.deadline_from_mode_resolution(resolved, base_deadline=base)
        assert deadline.deadline_at == base.deadline_at
        assert deadline.source == "model"
        resolved_alone = await sl.resolve_search_deadline(None)
        alone = sl.deadline_from_mode_resolution(resolved_alone)
        assert alone is not None and alone.source == "manual"
        assert 25 < alone.deadline_at - time.time() <= 31

    @pytest.mark.asyncio
    async def test_auto_keeps_base_deadline_and_has_no_hidden_total_cutoff(
            self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {})
        base = Deadline(deadline_at=time.time() + 5, source="fc_budget",
                        hard=False)
        res = await sl.resolve_search_deadline(None, base_deadline=base)
        deadline = sl.deadline_from_mode_resolution(res, base_deadline=base)
        assert deadline is base
        assert sl.deadline_from_mode_resolution(res) is None

    def test_provenance_snapshot_and_migration_never_rewrites_numerics(self):
        persisted = {
            "limits.search_max_symbols": 8000,
            "limits.search_cooldown_seconds": 300.0,
            "limits.search_context_messages": 6,
        }
        snap = sl.classify_legacy_provenance(persisted.copy())
        assert snap["limits.search_max_symbols"]["effective_mode"] == \
            "legacy_manual"
        assert snap["limits.search_max_symbols"]["provenance"] == \
            "legacy_persisted_numeric"
        updates = sl.migration_mode_updates(persisted)
        assert updates["limits.search_response_mode"] == "legacy_manual"
        assert "limits.search_max_symbols" not in updates
        assert persisted["limits.search_max_symbols"] == 8000
        assert sl.migration_mode_updates({}) == {}

    @pytest.mark.asyncio
    async def test_strategy_override_validates_against_free_registry(
            self, no_chat_cache, monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_strategy_mode": "manual",
            "limits.search_strategy_provider_ids": "tavily,openalex",
        })
        res, override = await sl.resolve_strategy_mode(None)
        assert res.mode == "manual"
        assert override.mode == "manual"
        assert override.provider_ids == ("tavily",)  # openalex not implemented
        assert override.validated is False


class TestCapacityAndAdaptiveResponse:
    @pytest.mark.asyncio
    async def test_manual_capacity_bound_applies_with_source(self,
                                                             monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_capacity_mode": "manual",
            "limits.search_capacity_chars": 1200,
        })
        window = auto_budget.resolve_evidence_tool_window("search")
        assert window.effective_limit == 1200
        assert window.source == "manual"
        assert window.manual_bound_chars == 1200
        assert "search_capacity_mode" in window.manual_bound_source
        fields = window.as_event_fields()
        assert fields["manual_bound_chars"] == 1200

    @pytest.mark.asyncio
    async def test_auto_capacity_ignores_manual_numeric(self, monkeypatch):
        _set_hot(monkeypatch, {
            "limits.search_capacity_mode": "auto",
            "limits.search_capacity_chars": 1200,
        })
        window = auto_budget.resolve_evidence_tool_window("search")
        assert window.source != "manual"
        assert window.effective_limit != 1200 or window.source == "window"

    @pytest.mark.asyncio
    async def test_adaptive_response_is_capacity_derived(self, monkeypatch):
        fixed = sl.adaptive_response_limit_chars(model="some-model")
        assert fixed >= 100
        # manual legacy value is used only in explicit manual mode
        _clear_env(monkeypatch)
        monkeypatch.setattr(hot, "get_config_cache", lambda: None)
        _set_hot(monkeypatch, {"limits.search_response_mode": "manual",
                               "limits.search_max_symbols": 8000})
        res = await sl.resolve_response_mode(None)
        assert res.value == 8000


class TestHandlerCooldownAndContext:
    def _message(self, text="Бот, найди пруфы", message_id=11, user_id=1):
        msg = MagicMock()
        msg.text = text
        msg.caption = None
        msg.message_id = message_id
        msg.chat = MagicMock()
        msg.chat.id = -1001234567890
        msg.from_user = MagicMock()
        msg.from_user.id = user_id
        return msg

    @pytest.mark.asyncio
    async def test_default_none_cooldown_does_not_throttle_and_empty_does_not_charge(
            self, no_chat_cache, monkeypatch):
        from handlers import search as search_mod
        _set_hot(monkeypatch, {})
        service = MagicMock()
        service.research = AsyncMock(return_value="ответ")
        search_mod.setup_search(service, None)
        search_mod._cooldown._last.clear()
        bot = AsyncMock()
        try:
            await search_mod._run_search_fast_path(
                self._message("Бот, найди раз", 1), bot, "раз")
            await search_mod._run_search_fast_path(
                self._message("Бот, найди два", 2), bot, "два")
            assert service.research.await_count == 2
            # empty query never charges cooldown even in manual mode
            _set_hot(monkeypatch, {
                "limits.search_cooldown_mode": "manual",
                "limits.search_cooldown_seconds": 300.0,
            })
            search_mod._cooldown._last.clear()
            await search_mod._run_search_fast_path(
                self._message("Бот, найди", 3), bot, "")
            assert service.research.await_count == 2
            assert not search_mod._cooldown._last
        finally:
            search_mod._service = None
            search_mod._cooldown._last.clear()

    @pytest.mark.asyncio
    async def test_manual_cooldown_throttles_only_after_success_and_failure_not_charged(
            self, no_chat_cache, monkeypatch):
        from handlers import search as search_mod
        _set_hot(monkeypatch, {
            "limits.search_cooldown_mode": "manual",
            "limits.search_cooldown_seconds": 300.0,
        })
        service = MagicMock()
        service.research = AsyncMock(
            side_effect=AllSearchEnginesFailedException("fail"))
        search_mod.setup_search(service, None)
        search_mod._cooldown._last.clear()
        bot = AsyncMock()
        try:
            await search_mod._run_search_fast_path(
                self._message("Бот, найди раз", 1), bot, "раз")
            assert service.research.await_count == 1
            assert not search_mod._cooldown._last  # failed search not charged
            service.research = AsyncMock(return_value="ок")
            await search_mod._run_search_fast_path(
                self._message("Бот, найди два", 2), bot, "два")
            assert service.research.await_count == 1
            assert search_mod._cooldown._last  # accepted success charged
            await search_mod._run_search_fast_path(
                self._message("Бот, найди три", 3), bot, "три")
            assert service.research.await_count == 1  # throttled
        finally:
            search_mod._service = None
            search_mod._cooldown._last.clear()

    @pytest.mark.asyncio
    async def test_context_auto_does_not_use_fixed_six_and_manual_uses_saved(
            self, no_chat_cache, monkeypatch):
        from handlers import search as search_mod
        _set_hot(monkeypatch, {})
        calls = []

        class FakeDb:
            async def get_recent_messages(self, chat_id, limit):
                calls.append(limit)
                return []

        search_mod._db = FakeDb()
        try:
            res_auto = await sl.resolve_context_mode(None)
            await search_mod._fetch_chat_context(
                -100, None, query="q", mode=res_auto)
            assert calls and calls[-1] != 6

            _set_hot(monkeypatch, {
                "limits.search_context_mode": "manual",
                "limits.search_context_messages": 6,
            })
            res_manual = await sl.resolve_context_mode(None)
            assert res_manual.mode == "manual" and res_manual.value == 6
            await search_mod._fetch_chat_context(
                -100, 6, query="q", mode=res_manual)
            assert calls[-1] == 6
        finally:
            search_mod._db = None
