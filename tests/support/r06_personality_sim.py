"""R06 rev2 deterministic personality simulator/harness.

The product LLM is not configured in this container, so this module simulates
only the *external model boundary* and *external storage/clock* while keeping
product resolvers, prompt composer, shop personality session/effect helpers,
style policy, authorial speech, summary L2 writer/review and checkup/factcheck
composition real.  Every provider request is recorded and inspected for the
exact single active role.  Semantic behavioural evaluation (12 IDs x A/B x 3)
is provided as a separate runnable harness and is honestly reported blocked
when no real model is configured.

The full 73-ID scenario table from the R06 spec is represented here with
deterministic mechanism checks (plus role variants O/A/B and C/D extras).
"""
from __future__ import annotations

import copy
import json
import os
import time
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Callable, Mapping

from services import bot_persona, chat_params, hot_config as hot
from services import prompt_composer as pc
from services import shop_personality_session as sps
from services.shop_personality_session import (
    PERSONALITY_OVERRIDE_KEY,
    build_override,
    core_text_of,
    personality_user_key,
    remove_overlay_holder,
)

CHAT_X = -100777001
CHAT_Y = -100777002
BUYERS = {"igor": 7101, "marina": 7102, "pavel": 7103}
BASE_CORE = "O: обычная постоянная личность чата."

ROLES: dict[str, str] = {
    "O": BASE_CORE,
    "A": ("Я общительная девушка, говорю о себе в женском роде, обращаюсь "
          "на ты. Подмечаю забавные бытовые детали и добродушно подтруниваю. "
          "При знакомстве с явно взрослым мужчиной могу легко пофлиртовать"),
    "B": ("Я сдержанный мужчина, обращаюсь на вы. В споре ищу слабую "
          "предпосылку, различаю наблюдение и догадку. Без флирта, шуток и "
          "фамильярности"),
    "C": ("Я увлеченная рассказчица. Обращаюсь на ты. Люблю короткие сценки "
          "из конкретных деталей и неожиданные сравнения. Не приписываю "
          "людям выдуманных слов"),
    "D": ("Я спокойный лаконичный собеседник, говорю о себе в мужском роде. "
          "Начинаю с практического последствия, затем называю следующий "
          "шаг. Не использую метафор"),
}
ACTIVE_ROLE_IDS = ("A", "B", "C", "D")

DEFAULT_CHAT = CHAT_X


class FakeHot:
    def __init__(self, values: Mapping[str, Any] | None = None) -> None:
        self.values = dict(values or {})

    def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)


class CacheSimulator:
    """In-memory chat_params boundary with controllable failures/timeouts."""

    def __init__(self, *, fail_checked: bool = False,
                 fail_fresh: bool = False,
                 fail_read_raises: bool = False,
                 delay_fresh: float = 0.0) -> None:
        self.storage: dict[int, dict[str, Any]] = {}
        self.fail_checked = fail_checked
        self.fail_fresh = fail_fresh
        self.fail_read_raises = fail_read_raises
        self.delay_fresh = delay_fresh
        self.calls: list[tuple[str, int]] = []

    def ensure(self, chat_id: int) -> dict[str, Any]:
        return self.storage.setdefault(int(chat_id), {
            "v": 1, "overrides": {}, "gates": {}, "keys": {},
            "perm_overrides": {}, "meta": {},
        })

    def _root(self, chat_id: int) -> dict[str, Any]:
        return copy.deepcopy(self.ensure(int(chat_id)))

    async def invalidate_chat(self, chat_id: int) -> None:
        return None

    async def get_chat_params(self, chat_id: int) -> dict[str, Any]:
        self.calls.append(("read", int(chat_id)))
        if self.fail_read_raises:
            raise RuntimeError("cache read failed")
        if self.fail_checked:
            return {}
        return self._root(chat_id)

    async def get_chat_params_checked(self, chat_id: int
                                      ) -> tuple[dict[str, Any], bool]:
        self.calls.append(("checked", int(chat_id)))
        if self.fail_read_raises:
            raise RuntimeError("cache read failed")
        if self.fail_checked:
            return {}, False
        return self._root(chat_id), True

    async def get_chat_params_fresh(self, chat_id: int
                                    ) -> tuple[dict[str, Any], str | None, bool]:
        self.calls.append(("fresh", int(chat_id)))
        if self.delay_fresh:
            import asyncio
            await asyncio.sleep(self.delay_fresh)
        if self.fail_fresh:
            return {}, None, False
        return self._root(chat_id), "ts", True


class RoleStore:
    """Test external storage boundary implementing the real overlay protocol."""

    def __init__(self, cache: CacheSimulator) -> None:
        self.cache = cache

    def _overrides(self, chat_id: int) -> dict:
        return self.cache.ensure(int(chat_id))["overrides"]

    async def get(self, chat_id: int):
        return copy.deepcopy(self._overrides(chat_id).get(
            PERSONALITY_OVERRIDE_KEY))

    async def get_for_user(self, chat_id: int, user_id: int):
        return copy.deepcopy(self._overrides(chat_id).get(
            personality_user_key(user_id)))

    async def apply(self, chat_id: int, document: Mapping) -> bool:
        self._overrides(chat_id)[PERSONALITY_OVERRIDE_KEY] = copy.deepcopy(
            dict(document))
        return True

    async def apply_for_user(self, chat_id: int, user_id: int,
                             document: Mapping) -> bool:
        self._overrides(chat_id)[personality_user_key(user_id)] = (
            copy.deepcopy(dict(document)))
        return True

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = "") -> bool:
        current = self._overrides(chat_id).get(PERSONALITY_OVERRIDE_KEY)
        doc, hit = remove_overlay_holder(
            current, order_id=order_id, directive_id=directive_id)
        if doc is None:
            self._overrides(chat_id).pop(PERSONALITY_OVERRIDE_KEY, None)
        else:
            self._overrides(chat_id)[PERSONALITY_OVERRIDE_KEY] = copy.deepcopy(
                doc)
        return True

    async def clear_for_user(self, chat_id: int, user_id: int, *,
                             order_id: str = "",
                             directive_id: str = "") -> bool:
        key = personality_user_key(user_id)
        current = self._overrides(chat_id).get(key)
        doc, hit = remove_overlay_holder(
            current, order_id=order_id, directive_id=directive_id)
        if doc is None:
            self._overrides(chat_id).pop(key, None)
        else:
            self._overrides(chat_id)[key] = copy.deepcopy(doc)
        return True

    async def apply_mutated(self, chat_id: int, mutate) -> bool:
        ov = self._overrides(chat_id)
        current = copy.deepcopy(ov.get(PERSONALITY_OVERRIDE_KEY))
        target = mutate(current)
        if target is None:
            ov.pop(PERSONALITY_OVERRIDE_KEY, None)
        else:
            ov[PERSONALITY_OVERRIDE_KEY] = copy.deepcopy(dict(target))
        return True


@dataclass
class Completion:
    text: str
    finish_reason: str = "stop"

    @property
    def is_truncated(self) -> bool:
        return str(self.finish_reason or "").lower() in (
            "length", "max_tokens")


class RecordingLLM:
    """Test boundary: records each provider request and returns scripted text."""

    def __init__(self, responder: Callable[..., Any] | str =
                 "готовый ответ") -> None:
        self.responder = responder
        self.calls: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.calls.clear()

    def _reply(self, messages, kwargs) -> str:
        if callable(self.responder):
            return str(self.responder(messages, kwargs) or "")
        return str(self.responder or "")

    async def generate(self, messages, **kwargs):
        entry = {"messages": [dict(m) for m in (messages or ())],
                 "kwargs": dict(kwargs)}
        self.calls.append(entry)
        return self._reply(messages, kwargs)

    async def generate_with_metadata(self, messages, **kwargs):
        entry = {"messages": [dict(m) for m in (messages or ())],
                 "kwargs": dict(kwargs), "metadata": True}
        self.calls.append(entry)
        text = self._reply(messages, kwargs)
        return Completion(text=text)

    async def generate_background(self, messages, **kwargs):
        entry = {"messages": [dict(m) for m in (messages or ())],
                 "kwargs": dict(kwargs), "background": True}
        self.calls.append(entry)
        return self._reply(messages, kwargs)


@dataclass
class Check:
    name: str
    ok: bool
    expected: Any = None
    actual: Any = None
    note: str = ""


@dataclass
class ScenarioResult:
    scenario_id: str
    variant: str
    passed: bool
    checks: list[Check] = field(default_factory=list)
    delivered_text: str = ""
    route: str = ""
    behavioral_eval_required: bool = False
    evidence: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "id": self.scenario_id, "variant": self.variant,
            "passed": bool(self.passed), "route": self.route,
            "delivered_text": self.delivered_text,
            "behavioral_eval_required": self.behavioral_eval_required,
            "checks": [{"name": c.name, "ok": bool(c.ok),
                        "expected": c.expected, "actual": c.actual,
                        "note": c.note} for c in self.checks],
            "evidence": dict(self.evidence),
        }


class R06World:
    """Isolated chats X/Y, controlled clock, role cache and recording LLM."""

    def __init__(self) -> None:
        self.clock = {"now": 1_800_000_000.0}
        self.cache = CacheSimulator()
        self.store = RoleStore(self.cache)
        self.llm = RecordingLLM()
        self._saved: dict[str, Any] = {}
        self._old_now = None
        self._old_default_llm = None

    def __enter__(self) -> "R06World":
        self._saved["hot"] = hot.get_config_cache()
        self._saved["chat"] = chat_params.get_chat_params_cache()
        self._saved["composer_env"] = os.environ.get("UNIFIED_COMPOSER_ENABLED")
        os.environ["UNIFIED_COMPOSER_ENABLED"] = "1"
        self._old_now = sps._now
        try:
            from services.llm_client import (
                get_default_chat_llm, set_default_chat_llm,
            )
            self._old_default_llm = get_default_chat_llm()
            set_default_chat_llm(self.llm)
        except Exception:
            self._old_default_llm = None
        hot.set_config_cache(FakeHot({
            "character.core": {
                "enabled": True, "detail_level": "full",
                "full_text": BASE_CORE, "compact_text": BASE_CORE,
            },
            "character.expression": {
                "enabled": True, "profanity": "off", "wit": "none",
                "sharpness": "soft", "verbosity": "normal",
            },
            "flags.unified_composer_enabled": True,
            "flags.character_core_enabled": True,
            "flags.speech_style_policy_enabled": True,
            "flags.persona_enabled": True,
            "flags.character_layers_enabled": True,
            "flags.humor_library_enabled": False,
            "flags.humor_craft_enabled": False,
            "flags.expression_examples_enabled": False,
            "flags.smart_verbalizer_modes_enabled": False,
            "flags.response_plan_enabled": True,
            "prompts.checkup_system_prompt": "CHECKUP BASE {max_symbols}",
        }))
        chat_params.set_chat_params_cache(self.cache)
        sps._now = lambda: float(self.clock["now"])
        pc.reset_state()
        self.cache.ensure(CHAT_X)
        self.cache.ensure(CHAT_Y)
        return self

    def __exit__(self, *exc) -> None:
        hot.set_config_cache(self._saved.get("hot"))
        chat_params.set_chat_params_cache(self._saved.get("chat"))
        if self._saved.get("composer_env") is None:
            os.environ.pop("UNIFIED_COMPOSER_ENABLED", None)
        else:
            os.environ["UNIFIED_COMPOSER_ENABLED"] = str(
                self._saved.get("composer_env"))
        if self._old_now is not None:
            sps._now = self._old_now
        try:
            from services.llm_client import set_default_chat_llm
            set_default_chat_llm(self._old_default_llm)
        except Exception:
            pass
        pc.reset_state()

    # ── role/scenario primitives ───────────────────────���──────────────────
    def reset_state(self) -> None:
        pc.reset_state()
        self.llm.reset()
        self.cache.fail_checked = False
        self.cache.fail_fresh = False
        self.cache.fail_read_raises = False
        self.cache.delay_fresh = 0.0

    def activate(self, role_id: str, *, chat_id: int = CHAT_X,
                 buyer: int = BUYERS["igor"], duration: float = 3600.0,
                 now: float | None = None,
                 order_id: str | None = None,
                 directive_id: str | None = None) -> dict:
        moment = float(self.clock["now"] if now is None else now)
        role_id = str(role_id)
        text = ROLES["O"] if role_id == "O" else ROLES[role_id]
        if role_id == "O":
            # No paid overlay: O is the base configuration.
            self.cache.ensure(chat_id)["overrides"].pop(
                PERSONALITY_OVERRIDE_KEY, None)
            return {}
        order_id = order_id or f"order-{role_id}-{int(moment)}"
        directive_id = directive_id or f"dir-{role_id}-{int(moment)}"
        doc = build_override(
            order_id=order_id, directive_id=directive_id, core_text=text,
            expires_at=moment + float(duration), revision=1, chat_id=chat_id)
        if buyer is not None:
            doc["target_user_id"] = int(buyer)
        # synchronous write into the external cache boundary
        self.cache.ensure(chat_id)["overrides"][PERSONALITY_OVERRIDE_KEY] = (
            copy.deepcopy(doc))
        pc.reset_state()
        return doc

    def clear_role(self, chat_id: int = CHAT_X, *, order_id: str = "",
                   directive_id: str = "") -> None:
        ov = self.cache.ensure(chat_id)["overrides"]
        doc, hit = remove_overlay_holder(
            ov.get(PERSONALITY_OVERRIDE_KEY),
            order_id=order_id, directive_id=directive_id)
        if doc is None:
            ov.pop(PERSONALITY_OVERRIDE_KEY, None)
        else:
            ov[PERSONALITY_OVERRIDE_KEY] = copy.deepcopy(doc)

    def participant_overlay(self, chat_id: int, user_id: int,
                            text: str) -> dict:
        doc = build_override(
            order_id=f"user-{user_id}", directive_id=f"userdir-{user_id}",
            core_text=text, expires_at=self.clock["now"] + 3600,
            revision=1, chat_id=chat_id)
        doc["target_user_id"] = int(user_id)
        self.cache.ensure(chat_id)["overrides"][
            personality_user_key(user_id)] = copy.deepcopy(doc)
        return doc

    def current_text(self, chat_id: int = CHAT_X) -> str:
        raw = self.cache.ensure(chat_id)["overrides"].get(
            PERSONALITY_OVERRIDE_KEY)
        doc = sps.active_personality(raw, now=self.clock["now"])
        return core_text_of(doc) if doc is not None else ROLES["O"]

    def role_id_of(self, chat_id: int = CHAT_X) -> str:
        text = self.current_text(chat_id)
        for rid, role_text in ROLES.items():
            if text == role_text:
                return rid
        return "MIXED"

    async def resolve(self, chat_id: int = CHAT_X, **kwargs):
        return await pc.resolve_core_ref(chat_id, **kwargs)

    async def system_for(
            self, chat_id: int = CHAT_X, *, writer: str = "l2_writer",
            run_id: str | None = "r06-run", speaker_user_id: int | None = None,
            base_prompt: str = "БАЗОВЫЙ КАНАЛ. Жанровые правила.",
            identity_text: str = "", include_speech_base: bool = True,
            pre_rendered_layers: Mapping | None = None,
            include_mode_block: bool = False) -> tuple[str, Any]:
        system, manifest = await pc.compose_speech_system(
            chat_id=chat_id, writer=writer, run_id=run_id,
            speaker_user_id=speaker_user_id,
            base_prompt=base_prompt, base_source="code",
            profile=pc.PROFILE_SPEECH_PLAIN, channel="plain",
            html_safe=False, include_mode_block=include_mode_block,
            identity_text=identity_text, identity_skipped="identity_absent",
            plan_skip="no_l1_plan_in_genre",
            humor_skip="genre_argued_analysis",
            include_speech_base=include_speech_base,
            pre_rendered_layers=pre_rendered_layers)
        return system, manifest

    def check_single_role(self, system: str, active_role: str,
                          checks: list[Check], *, label: str = "system") -> None:
        active_text = ROLES[active_role]
        if active_role == "O":
            ok = BASE_CORE in system and all(
                ROLES[r] not in system for r in ACTIVE_ROLE_IDS)
        else:
            ok = (system.count(active_text) == 1
                  and all(ROLES[r] not in system
                          for r in ACTIVE_ROLE_IDS if r != active_role))
        checks.append(Check(f"{label}:single_role", bool(ok),
                            expected=f"one:{active_role}",
                            actual={"count": system.count(active_text),
                                    "chars": len(system)}))

    # ── scenario helpers ───────────────────────────────────────────────────
    def run_scenarios(self, *, variants: tuple[str, ...] = ("O", "A", "B"),
                      include_cd: bool = True,
                      only: set[str] | None = None) -> list[ScenarioResult]:
        from .r06_personality_scenarios import run_all_scenarios
        return run_all_scenarios(self, variants=variants,
                                 include_cd=include_cd, only=only)


__all__ = [
    "BASE_CORE", "BUYERS", "CHAT_X", "CHAT_Y", "ROLES", "ACTIVE_ROLE_IDS",
    "CacheSimulator", "Check", "Completion", "FakeHot", "R06World",
    "RecordingLLM", "RoleStore", "ScenarioResult",
]
