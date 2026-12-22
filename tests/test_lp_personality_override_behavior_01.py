"""P0 living-personality: temporary personality must be authoritative.

Regression for the production observation where a purchased temporary
personality was rendered as ``core`` but the old permanent ``<Persona>``
(behavior rules/traits), ``Expression`` settings, speech base, humor/examples
and style policy stayed active and overpowered it in the same Writer payload,
while L1 still received the old BehaviorFrame profile.

Scope: real composer/resolver/profile/context/style paths; model boundary is
not faked here (deterministic contracts only).
"""
from __future__ import annotations

import time

import pytest

from services import bot_persona, chat_params, mca_gates, hot_config as hot
from services import prompt_composer as pc
from services import style_policy as sp
from services.shop_personality_session import (
    PERSONALITY_OVERRIDE_KEY,
    build_override,
    compose_overlay,
    personality_user_key,
)

CHAT = -100777
TEMP = "Ты посылатель. Очень хочешь посылать всех капсом."
BASE_CORE = "БАЗОВОЕ ЯДРО ВЛАДЕЛЬЦА"
OLD_BIO = "СТАРАЯ БИОГРАФИЯ"
OLD_CHARACTER = "СТАРЫЙ ХАРАКТЕР"
OLD_TRAIT_RULE = "СТАРОЕ ПРАВИЛО ХАРАКТЕРА"
OLD_SELF_MODEL = "СТАРЫЙ SELF MODEL"
TECHNICAL_LESSON = "ТЕХНИЧЕСКИЙ УРОК ОПЫТА"
OLD_EXPRESSION = "СТАРЫЕ НАСТРОЙКИ ВЫРАЖЕНИЯ"
OLD_FINAL = "СТАРЫЙ ФИНАЛЬНЫЙ КОНТРАКТ РЕЧИ"
OLD_HUMOR = "СТАРЫЙ ПРИЁМ ЮМОРА"
OLD_SAMPLE = "СТАРЫЙ ПРИМЕР"
OLD_EXAMPLES = "СТАРЫЕ ПРИМЕРЫ РЕЧИ"
OLD_STYLE = "СТАРЫЕ ПРАВИЛА СТИЛЯ"
CURRENT_STYLE = "ТЕКУЩАЯ ПРОСЬБА О СТИЛЕ"
CURRENT_SPEECH = "ТЕКУЩИЙ РЕЧЕВОЙ СИГНАЛ"
PLAN = "ПЛАН ОТВЕТА"


class FakeHot:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


class FakeChatCache:
    def __init__(self, overrides=None):
        self.overrides = dict(overrides or {})

    async def get_chat_params(self, chat_id):
        return {"overrides": dict(self.overrides.get(int(chat_id), {}))}


class _Block:
    pass


@pytest.fixture(autouse=True)
def _clean():
    hot.set_config_cache(None)
    chat_params.set_chat_params_cache(None)
    pc.reset_state()
    yield
    hot.set_config_cache(None)
    chat_params.set_chat_params_cache(None)
    pc.reset_state()


def _overlay(chat_id=CHAT, *, text=TEMP, expires_at=None):
    return build_override(
        order_id="order-1", directive_id="dir-1", core_text=text,
        expires_at=(time.time() + 3600 if expires_at is None else expires_at),
        revision=3, chat_id=chat_id)


def _install_cache(monkeypatch, *, active=True, expired=False):
    doc = _overlay(expires_at=1 if expired else None)
    overrides = {
        PERSONALITY_OVERRIDE_KEY: doc,
    }
    cache = FakeChatCache({CHAT: overrides})
    chat_params.set_chat_params_cache(cache)
    hot.set_config_cache(FakeHot({
        "character.core": {
            "enabled": True, "detail_level": "full",
            "full_text": BASE_CORE, "compact_text": BASE_CORE,
        },
        "character.expression": {
            "enabled": True, "profanity": "frequent", "wit": "high",
            "sharpness": "sharp", "verbosity": "normal",
        },
        "flags.unified_composer_enabled": True,
        "flags.character_core_enabled": True,
        "flags.speech_style_policy_enabled": True,
    }))
    return cache


def test_temporary_core_replaces_conflicting_character_layers():
    from services import prompt_style_blocks as psb
    from services import mca_self_model as msm
    plan = pc.PromptPlan(
        profile="speech_plain", writer="l2_writer", chat_id=CHAT,
        base_prompt="КАНАЛ: технические правила, факты, доставка.",
        response_plan=pc.PlanRef(
            text=PLAN, revision=pc.sha12(PLAN), extent="normal",
            structure="answer", tone="inherit", source="l1"),
        core=pc.CoreRef(
            text=TEMP, revision="shop:" + pc.sha12(TEMP),
            source="temporary", enabled=True, detail_level="full",
            origin="shop_purchase", detail_reason="shop_temporary",
            chat_id=CHAT, order_id="order-1", directive_id="dir-1",
            expires_at=2 ** 40),
        identity=pc.IdentityRef(
            text=(
                f"<Persona>\nИмя: Бот.\nБиография: {OLD_BIO}\n"
                f"Характер: {OLD_CHARACTER}\n"
                f"Правила характера (применяй по ситуации):\n"
                f"• {OLD_TRAIT_RULE}\n</Persona>\n\n"
                + msm.SELF_MODEL_FALSE_BLOCK + "\n\n"
                "<Character_Rules>\nСвоё мнение — это твоя позиция.\n"
                "</Character_Rules>"),
            revision="id-old", source="chat"),
        self_model=pc.SelfModelRef(text=OLD_SELF_MODEL, revision="sm-old"),
        lessons=(pc.LessonRef(text=TECHNICAL_LESSON, revision="l-old"),),
        scoped_requests=(pc.Block(
            "style_requests", CURRENT_STYLE, owner="l1",
            source="participant"),),
        speech=pc.Block(
            "speech_understanding", CURRENT_SPEECH, owner="l1",
            source="code"),
        expression=pc.ExpressionSettings(
            text=OLD_EXPRESSION, revision="expr-old", mode="frequent",
            enabled=True),
        humor=pc.HumorStrategy(
            text=OLD_HUMOR, revision="hum-old", enabled=True),
        expression_examples=(pc.Block(
            "expression_examples", OLD_EXAMPLES, owner="core",
            source="global", enabled=True),),
        samples=(pc.SampleRef(
            text=OLD_SAMPLE, revision="s-old", enabled=True),),
        style_policy=pc.StylePolicyRef(
            hint=OLD_STYLE, revision="sp-old", enabled=True),
        gates=pc.GateState(
            unified_composer_enabled=True, character_core_enabled=True,
            speech_style_policy_enabled=True, persona_enabled=True,
            character_layers_enabled=True, humor_library_enabled=True,
            humor_feedback_enabled=False, humor_craft_enabled=True,
            expression_examples_enabled=True,
            smart_verbalizer_modes_enabled=True, response_plan_enabled=True),
        user_parts=("вопрос",),
    )
    manifest = pc.compose_prompt(plan)
    system = manifest.system
    assert system.count(TEMP) == 1
    for forbidden in (
            OLD_BIO, OLD_CHARACTER, OLD_TRAIT_RULE, OLD_SELF_MODEL,
            OLD_EXPRESSION, OLD_FINAL, OLD_HUMOR, OLD_SAMPLE,
            OLD_EXAMPLES, OLD_STYLE, psb.speech_base_block()):
        assert forbidden not in system, forbidden
    # Functional/current layers survive.
    assert "<Character_Rules>" in system
    assert msm.SELF_MODEL_FALSE_BLOCK in system
    assert CURRENT_STYLE in system
    assert CURRENT_SPEECH in system
    assert PLAN in system
    assert TECHNICAL_LESSON in system
    assert "КАНАЛ: технические правила" in system
    by_layer = {}
    for trace in manifest.layers:
        by_layer.setdefault(trace.layer, []).append(trace)
    assert by_layer["core"][0].rendered is True
    assert by_layer["core"][0].source == "temporary"
    assert manifest.core_lineage["order_id"] == "order-1"
    for layer in ("self_model_traits", "expression", "humor_craft",
                  "style_policy_hint"):
        assert all(not t.rendered for t in by_layer[layer]), layer
        assert all(t.skip_reason == "replaced_by_temporary_personality"
                   for t in by_layer[layer]), layer
    assert all(not t.rendered for t in by_layer["few_shot"])
    assert all(t.skip_reason == "replaced_by_temporary_personality"
               for t in by_layer["few_shot"])
    assert any(t.block_id == "speech_base" and not t.rendered
               and t.skip_reason == "replaced_by_temporary_personality"
               for t in manifest.layers)
    lesson_traces = [t for t in manifest.layers
                     if t.block_id == "verified_lessons"]
    assert lesson_traces and lesson_traces[0].rendered
    assert lesson_traces[0].skip_reason == ""


@pytest.mark.asyncio
async def test_character_context_and_l1_profile_use_temporary_snapshot(
        monkeypatch):
    _install_cache(monkeypatch)

    async def _persona(chat_id):
        return bot_persona.BotPersona(
            name="Старое имя", biography=OLD_BIO, overrides=OLD_CHARACTER,
            is_aware_ai=False)
    monkeypatch.setattr(bot_persona, "resolve_bot_persona", _persona)

    async def _forbidden_sm(*args, **kwargs):
        raise AssertionError("permanent SelfModel must not be resolved")
    monkeypatch.setattr(bot_persona, "get_traits", _forbidden_sm)
    from services import mca_gates
    async def _self_model_on(chat_id):
        return True
    monkeypatch.setattr(mca_gates, "self_model_enabled_for_chat",
                        _self_model_on)
    monkeypatch.setattr(bot_persona, "reset_turn_frame", lambda: None)

    ctx = await bot_persona.resolve_character_context(
        CHAT, speaker_user_id=7, run_id="run-temp-1")
    assert ctx.temporary_personality == TEMP
    assert ctx.core_ref is not None and ctx.core_ref.source == "temporary"
    assert ctx.traits == ()
    assert ctx.frame_version is None
    assert ctx.persona.biography == "" and ctx.persona.overrides == ""
    block = bot_persona.build_persona_prompt_block(
        ctx.persona, [], enabled=True, chat_id=CHAT,
        temporary_personality=ctx.temporary_personality,
        self_model_prompt_active=ctx.self_model_prompt_active)
    assert TEMP in block
    assert OLD_BIO not in block and OLD_CHARACTER not in block
    from services import mca_self_model as msm
    assert msm.SELF_MODEL_FALSE_BLOCK in block
    assert bot_persona._NO_AI_DISCLOSURE_BLOCK not in block
    profile = bot_persona.build_decision_profile_block(
        ctx, chat_id=CHAT)
    assert TEMP in profile
    assert bot_persona.decision_profile_source(profile) == "temporary"
    assert OLD_BIO not in profile and OLD_CHARACTER not in profile
    assert "инициативность:" not in profile


@pytest.mark.asyncio
async def test_turn_snapshot_is_shared_and_overlay_cancel_restores_next_turn(
        monkeypatch):
    cache = _install_cache(monkeypatch)

    async def _persona(chat_id):
        return bot_persona.BotPersona(
            name="Имя", biography=OLD_BIO, overrides=OLD_CHARACTER,
            is_aware_ai=True)
    monkeypatch.setattr(bot_persona, "resolve_bot_persona", _persona)

    async def _traits(*args, **kwargs):
        return [{"text": OLD_TRAIT_RULE}]
    monkeypatch.setattr(bot_persona, "get_traits", _traits)
    from services import mca_gates
    async def _off(chat_id):
        return False
    monkeypatch.setattr(mca_gates, "self_model_enabled_for_chat", _off)
    monkeypatch.setattr(bot_persona, "reset_turn_frame", lambda: None)

    ctx = await bot_persona.resolve_character_context(
        CHAT, run_id="run-shared")
    profile = bot_persona.build_decision_profile_block(ctx, chat_id=CHAT)
    assert TEMP in profile
    assert bot_persona.decision_profile_source(profile) == "temporary"

    # Reacting to the paid change (cancel/expiry) inside the same turn must
    # not split L1 and Writer: the pinned Core stays one snapshot.
    cache.overrides[CHAT][PERSONALITY_OVERRIDE_KEY]["expires_at"] = 1
    system, manifest = await pc.compose_speech_system(
        chat_id=CHAT, writer="l2_writer", run_id="run-shared",
        base_prompt="BASE CHANNEL",
        identity_text=f"<Persona>Характер: {OLD_CHARACTER}</Persona>",
        gates=pc.GateState(
            unified_composer_enabled=True, character_core_enabled=True,
            speech_style_policy_enabled=True, persona_enabled=True,
            character_layers_enabled=True,
            smart_verbalizer_modes_enabled=True, response_plan_enabled=True))
    assert manifest is not None
    assert system.count(TEMP) == 1
    assert OLD_CHARACTER not in system
    assert manifest.core_lineage["order_id"] == "order-1"

    # The next turn sees the restored base personality; nothing leaked into
    # permanent storage.
    ctx_next = await bot_persona.resolve_character_context(
        CHAT, run_id="run-next")
    assert ctx_next.temporary_personality == ""
    assert ctx_next.core_ref is not None and \
        ctx_next.core_ref.source != "temporary"
    profile_next = bot_persona.build_decision_profile_block(
        ctx_next, chat_id=CHAT)
    assert TEMP not in profile_next
    assert bot_persona.decision_profile_source(profile_next) == "legacy"


@pytest.mark.asyncio
async def test_participant_and_overlapping_temporary_personas_respect_scope(
        monkeypatch):
    user_doc = _overlay(CHAT, text="ПЕРСОНА ТОЛЬКО ДЛЯ СЕМЁРКИ")
    user_doc = {**user_doc, "target_user_id": 7}
    chat_cache = FakeChatCache({
        CHAT: {personality_user_key(7): user_doc},
    })
    chat_params.set_chat_params_cache(chat_cache)
    hot.set_config_cache(FakeHot({
        "character.core": {
            "enabled": True, "detail_level": "full",
            "full_text": BASE_CORE, "compact_text": BASE_CORE,
        },
        "flags.unified_composer_enabled": True,
        "flags.character_core_enabled": True,
    }))

    async def _persona(chat_id):
        return bot_persona.BotPersona(
            name="Имя", biography=OLD_BIO, overrides=OLD_CHARACTER,
            is_aware_ai=True)
    monkeypatch.setattr(bot_persona, "resolve_bot_persona", _persona)

    async def _traits(*args, **kwargs):
        return [{"text": OLD_TRAIT_RULE}]
    monkeypatch.setattr(bot_persona, "get_traits", _traits)
    from services import mca_gates
    async def _off(chat_id):
        return False
    monkeypatch.setattr(mca_gates, "self_model_enabled_for_chat", _off)
    monkeypatch.setattr(bot_persona, "reset_turn_frame", lambda: None)

    ctx7 = await bot_persona.resolve_character_context(
        CHAT, speaker_user_id=7, run_id="scope-7")
    ctx8 = await bot_persona.resolve_character_context(
        CHAT, speaker_user_id=8, run_id="scope-8")
    assert ctx7.temporary_personality == "ПЕРСОНА ТОЛЬКО ДЛЯ СЕМЁРКИ"
    assert ctx8.temporary_personality == ""
    assert OLD_BIO in bot_persona.build_persona_prompt_block(
        ctx8.persona, [], enabled=True, chat_id=CHAT,
        temporary_personality=ctx8.temporary_personality)

    # Two overlapping holds are composed by the existing overlay contract and
    # both are removed from the effective layer when they expire.
    doc = compose_overlay([{
        "order_id": "o1", "directive_id": "d1", "core_text": "ПЕРВАЯ",
        "expires_at": time.time() - 1, "revision": 1, "source": "temporary",
    }, {
        "order_id": "o2", "directive_id": "d2", "core_text": "ВТОРАЯ",
        "expires_at": time.time() + 3600, "revision": 1,
        "source": "temporary",
    }], now=time.time(), chat_id=CHAT)
    assert doc is not None and "ВТОРАЯ" in doc["core_text"]
    assert "ПЕРВАЯ" not in doc["core_text"]
    chat_cache.overrides[CHAT] = {PERSONALITY_OVERRIDE_KEY: doc}
    pc.reset_state()
    ctx_chat = await bot_persona.resolve_character_context(
        CHAT, run_id="scope-overlap")
    assert ctx_chat.temporary_personality == "ВТОРАЯ"
    # Expire the remaining holder -> the ordinary persona returns.
    doc["expires_at"] = 1
    for holder in doc.get("holders") or ():
        holder["expires_at"] = 1
    chat_cache.overrides[CHAT] = {PERSONALITY_OVERRIDE_KEY: doc}
    pc.reset_state()
    ctx_restored = await bot_persona.resolve_character_context(
        CHAT, run_id="scope-restored")
    assert ctx_restored.temporary_personality == ""
    assert OLD_BIO in ctx_restored.persona.biography


@pytest.mark.asyncio
async def test_direct_legacy_and_authorial_paths_see_temporary_personality(
        monkeypatch):
    from services import mca_authorial_speech as authorial
    _install_cache(monkeypatch)
    monkeypatch.setenv("UNIFIED_COMPOSER_ENABLED", "1")
    # Authorial path through composer: temp Core only; old expression/style/
    # speech base are suppressed.
    system, manifest = await authorial.authorial_system(
        chat_id=CHAT, writer="nostalgia_writer", genre="nostalgia",
        legacy_canon="LEGACY CANON", core_canon="FUNCTIONAL CORE CANON")
    assert manifest is not None
    assert TEMP in system
    assert "FUNCTIONAL CORE CANON" in system
    assert "<Expression_Settings>" not in system
    assert "<Style_Policy_Hint>" not in system
    assert "Разговаривай естественно" not in system
    assert OLD_EXPRESSION not in system


@pytest.mark.asyncio
async def test_speech_owner_block_and_style_hint_restore_after_expiry(
        monkeypatch):
    cache = _install_cache(monkeypatch)
    from services import prompt_style_blocks as psb
    monkeypatch.setenv("UNIFIED_COMPOSER_ENABLED", "1")
    # Add a valid owner style policy so style hint is non-empty when restored.
    hot.get_config_cache().values["style.policy"] = {
        "v": 1,
        "rules": [{
            "id": "emoji.hard.off", "kind": "emoji",
            "strictness": "hard", "scope": "global", "params": {},
            "enabled": True, "revision": 1,
            "reason": "без эмодзи", "conflict_strategy": "exempt_protected",
            "content_type_exemptions": ["verbatim_quote"],
            "origin": "owner",
        }],
    }
    owner = await pc.speech_owner_block(CHAT)
    assert TEMP in owner
    assert "<Expression_Settings>" not in owner
    assert psb.speech_base_block() not in owner
    assert await pc.speech_style_hint(CHAT) == ""

    # Expiry is a read-time fact: base Core, speech base, Expression and
    # Style Policy all return on the next read.
    cache.overrides[CHAT][PERSONALITY_OVERRIDE_KEY]["expires_at"] = 1
    pc.reset_state()
    owner_after = await pc.speech_owner_block(CHAT)
    assert TEMP not in owner_after
    assert BASE_CORE in owner_after
    assert "<Expression_Settings>" in owner_after
    assert psb.speech_base_block() in owner_after
    assert await pc.speech_style_hint(CHAT) != ""


@pytest.mark.asyncio
async def test_style_policy_pass_waits_while_temporary_active(monkeypatch):
    cache = _install_cache(monkeypatch)
    rule = sp.ResolvedRule(
        rule=sp.StyleRule(
            id="emoji.hard.off", kind="emoji", strictness="hard",
            enabled=True, origin="owner"),
        source="global")
    policy = sp.EffectiveStylePolicy(
        rules=(rule,), context="regular", source="global",
        revision="r1")

    paid = await sp.apply_style_policy(
        "Привет 😀", chat_id=CHAT, policy=policy, record=False)
    assert paid.text == "Привет 😀"
    assert paid.policy.skip_reason == "replaced_by_temporary_personality"

    cache.overrides[CHAT][PERSONALITY_OVERRIDE_KEY]["expires_at"] = 1
    pc.reset_state()
    restored = await sp.apply_style_policy(
        "Привет 😀", chat_id=CHAT, policy=policy, record=False)
    assert "😀" not in restored.text


@pytest.mark.asyncio
async def test_composer_failure_fallback_still_carries_temporary_personality(
        monkeypatch):
    _install_cache(monkeypatch)
    from services import chat_prompts

    def _boom(*args, **kwargs):
        raise RuntimeError("compose failure")
    monkeypatch.setattr(pc, "compose_prompt", _boom)
    system, manifest = await pc.compose_speech_system(
        chat_id=CHAT, writer="l2_writer", base_prompt="BASE CHANNEL",
        gates=pc.GateState(unified_composer_enabled=True))
    assert manifest is None
    assert "BASE CHANNEL" in system
    assert TEMP in system


@pytest.mark.asyncio
async def test_temporary_ai_disclosure_follows_active_character_path(monkeypatch):
    from services import mca_self_model as msm
    _install_cache(monkeypatch)

    async def _persona(chat_id):
        return bot_persona.BotPersona(
            name="Имя", biography=OLD_BIO, overrides=OLD_CHARACTER,
            is_aware_ai=False)

    async def _no_traits(*args, **kwargs):
        return []

    monkeypatch.setattr(bot_persona, "resolve_bot_persona", _persona)
    monkeypatch.setattr(bot_persona, "get_traits", _no_traits)
    monkeypatch.setattr(bot_persona, "reset_turn_frame", lambda: None)

    async def _on(chat_id):
        return True

    async def _off(chat_id):
        return False

    monkeypatch.setattr(mca_gates, "self_model_enabled_for_chat", _on)
    ctx_on = await bot_persona.resolve_character_context(
        CHAT, run_id="disclosure-on")
    assert ctx_on.self_model_prompt_active is True
    block_on = bot_persona.build_persona_prompt_block(
        ctx_on.persona, [], enabled=True, chat_id=CHAT,
        temporary_personality=ctx_on.temporary_personality,
        self_model_prompt_active=ctx_on.self_model_prompt_active)
    assert TEMP in block_on
    assert msm.SELF_MODEL_FALSE_BLOCK in block_on
    assert bot_persona._NO_AI_DISCLOSURE_BLOCK not in block_on

    monkeypatch.setattr(mca_gates, "self_model_enabled_for_chat", _off)
    ctx_off = await bot_persona.resolve_character_context(
        CHAT, run_id="disclosure-off")
    assert ctx_off.self_model_prompt_active is False
    block_off = bot_persona.build_persona_prompt_block(
        ctx_off.persona, [], enabled=True, chat_id=CHAT,
        temporary_personality=ctx_off.temporary_personality,
        self_model_prompt_active=ctx_off.self_model_prompt_active)
    assert TEMP in block_off
    assert bot_persona._NO_AI_DISCLOSURE_BLOCK in block_off
    assert msm.SELF_MODEL_FALSE_BLOCK not in block_off


@pytest.mark.asyncio
async def test_chat_temporary_personality_not_shadowed_by_participant_behavior(
        monkeypatch):
    chat_doc = _overlay(CHAT, text="ОБЩАЯ ВРЕМЕННАЯ ЛИЧНОСТЬ")
    user_doc = _overlay(CHAT, text="ПАРТНЁРСКОЕ ПОВЕДЕНИЕ")
    user_doc["source"] = "managed_directive_behavior"
    user_doc["target_user_id"] = 7
    cache = FakeChatCache({
        CHAT: {
            PERSONALITY_OVERRIDE_KEY: chat_doc,
            personality_user_key(7): user_doc,
        },
    })
    chat_params.set_chat_params_cache(cache)
    hot.set_config_cache(FakeHot({
        "character.core": {
            "enabled": True, "detail_level": "full",
            "full_text": BASE_CORE, "compact_text": BASE_CORE,
        },
        "character.expression": {
            "enabled": True, "profanity": "frequent", "wit": "high",
            "sharpness": "sharp", "verbosity": "normal",
        },
        "flags.unified_composer_enabled": True,
        "flags.character_core_enabled": True,
        "flags.speech_style_policy_enabled": True,
    }))

    async def _persona(chat_id):
        return bot_persona.BotPersona(
            name="Имя", biography=OLD_BIO, overrides=OLD_CHARACTER,
            is_aware_ai=True)

    async def _traits(*args, **kwargs):
        return [{"text": OLD_TRAIT_RULE}]

    async def _off(chat_id):
        return False

    monkeypatch.setattr(bot_persona, "resolve_bot_persona", _persona)
    monkeypatch.setattr(bot_persona, "get_traits", _traits)
    monkeypatch.setattr(bot_persona, "reset_turn_frame", lambda: None)
    monkeypatch.setattr(mca_gates, "self_model_enabled_for_chat", _off)

    # R06 rev2 P04: an active shared paid chat personality is authoritative
    # for the whole chat; a participant overlay cannot replace it or append a
    # second personality for the addressed participant.
    ref7 = await pc.resolve_core_ref(CHAT, speaker_user_id=7)
    assert pc.core_is_temporary(ref7)
    assert "ОБЩАЯ ВРЕМЕННАЯ ЛИЧНОСТЬ" in ref7.text
    assert "ПАРТНЁРСКОЕ ПОВЕДЕНИЕ" not in ref7.text

    ref8 = await pc.resolve_core_ref(CHAT, speaker_user_id=8)
    assert pc.core_is_temporary(ref8)
    assert "ОБЩАЯ ВРЕМЕННАЯ ЛИЧНОСТЬ" in ref8.text
    assert "ПАРТНЁРСКОЕ ПОВЕДЕНИЕ" not in ref8.text

    ctx7 = await bot_persona.resolve_character_context(
        CHAT, speaker_user_id=7, run_id="compose-temp-user")
    assert ctx7.temporary_personality == ref7.text
    assert ctx7.traits == ()
    system, manifest = await pc.compose_speech_system(
        chat_id=CHAT, writer="l2_writer", run_id="compose-temp-user",
        speaker_user_id=7, base_prompt="BASE CHANNEL",
        identity_text=f"<Persona>Характер: {OLD_CHARACTER}</Persona>",
        gates=pc.GateState(
            unified_composer_enabled=True, character_core_enabled=True,
            speech_style_policy_enabled=True, persona_enabled=True,
            character_layers_enabled=True,
            smart_verbalizer_modes_enabled=True, response_plan_enabled=True))
    assert manifest is not None
    assert system.count("ОБЩАЯ ВРЕМЕННАЯ ЛИЧНОСТЬ") == 1
    assert "ПАРТНЁРСКОЕ ПОВЕДЕНИЕ" not in system
    assert OLD_CHARACTER not in system

    # Participant partial expiry leaves the chat-wide temp effective.
    user_doc["expires_at"] = 1
    pc.reset_state()
    ref7_after_user = await pc.resolve_core_ref(CHAT, speaker_user_id=7)
    assert pc.core_is_temporary(ref7_after_user)
    assert "ОБЩАЯ ВРЕМЕННАЯ ЛИЧНОСТЬ" in ref7_after_user.text
    assert "ПАРТНЁРСКОЕ ПОВЕДЕНИЕ" not in ref7_after_user.text

    # Chat temp expiry restores the permanent personality and old layers.
    chat_doc["expires_at"] = 1
    pc.reset_state()
    ref7_expired = await pc.resolve_core_ref(CHAT, speaker_user_id=7)
    assert not pc.core_is_temporary(ref7_expired)
    ctx_restored = await bot_persona.resolve_character_context(
        CHAT, speaker_user_id=7, run_id="compose-restore")
    assert ctx_restored.temporary_personality == ""
    assert ctx_restored.persona.biography == OLD_BIO
    assert ctx_restored.traits == (OLD_TRAIT_RULE,)


def test_social_preference_lessons_dropped_under_temporary_personality():
    from types import SimpleNamespace
    from services.mca_experience import (
        filter_lessons_for_temporary_personality,
    )
    social = SimpleNamespace(type="social_preference", recommendation="x")
    tool = SimpleNamespace(type="tool_usage", recommendation="y")
    retrieval = SimpleNamespace(type="retrieval", recommendation="z")
    refs = (social, tool, retrieval)
    assert filter_lessons_for_temporary_personality(
        refs, temporary=True) == (tool, retrieval)
    assert filter_lessons_for_temporary_personality(
        refs, temporary=False) == refs


@pytest.mark.asyncio
async def test_authorial_composer_off_fallback_keeps_temporary_personality(
        monkeypatch):
    from services import mca_authorial_speech as authorial
    _install_cache(monkeypatch)
    monkeypatch.setattr(pc, "composer_enabled_now", lambda gates: False)
    system, manifest = await authorial.authorial_system(
        chat_id=CHAT, writer="nostalgia_writer", genre="nostalgia",
        legacy_canon="LEGACY CANON",
        core_canon="FUNCTIONAL CORE CANON")
    assert manifest is None
    assert TEMP in system
    assert "FUNCTIONAL CORE CANON" in system
    assert "LEGACY CANON" not in system


@pytest.mark.asyncio
async def test_composer_internal_failure_fallback_keeps_temporary_core(
        monkeypatch):
    _install_cache(monkeypatch)

    def _boom(plan):
        raise RuntimeError("compose failed")

    monkeypatch.setattr(pc, "_compose", _boom)
    system, manifest = await pc.compose_speech_system(
        chat_id=CHAT, writer="l2_writer", base_prompt="BASE CHANNEL",
        gates=pc.GateState(unified_composer_enabled=True))
    assert manifest is not None
    assert "BASE CHANNEL" in manifest.system
    assert TEMP in manifest.system
    assert any(t.layer == "core" and t.rendered for t in manifest.layers)
