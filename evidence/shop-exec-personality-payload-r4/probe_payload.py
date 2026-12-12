#!/usr/bin/env python3
"""Focused payload/lifecycle probe for the paid temporary personality.

Proves on the exact candidate worktree that:

* the real shop effect writes the durable ``chat_params.overrides`` overlay;
* the real prompt composer (UNIFIED_COMPOSER_ENABLED=1 writer path) injects the
  purchased text exactly once and never the conflicting base Core;
* the real ``DirectChatService._l2_write_answer`` call passes that system
  message to the configured Writer client;
* the payload manifest carries chat/order/directive/expiry/revision/source
  lineage and the machine stage does not receive the temporary persona;
* an expired overlay restores the base Core at read time.

No production access, no network, no paid model call.  The Writer boundary is
the same ``generate(messages)`` seam used by the product client.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
# Must be set before product modules resolve runtime gates.
os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
os.environ.setdefault("UNIFIED_COMPOSER_ENABLED", "1")
os.environ.setdefault("MCA_DISABLE_BACKGROUND", "1")

from services import direct_chat_service as dcs  # noqa: E402
from services import prompt_composer  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_personality_effect import PersonalityEffect  # noqa: E402
from tests.test_direct_chat import FakeLLM, _make_service  # noqa: E402
from tests.test_shop_personality_task_effects import (  # noqa: E402
    BUYER,
    CHAT,
    NOW,
    Stack,
)

TEXT = "Говори как чопорный библиотекарь и спорь о каталогах."
BASE_CORE = "БАЗОВЫЙ CORE ДОЛЖЕН БЫТЬ ЗАМЕНЁН ОПЛАЧЕННЫМ"
USER_BLOCK = "<Global_Context>\nфон\n</Global_Context>"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True,
        check=True).stdout.strip()


def _contains_once(text: str, needle: str) -> bool:
    return bool(needle) and text.count(needle) == 1


def _gates() -> prompt_composer.GateState:
    return prompt_composer.GateState(
        unified_composer_enabled=True,
        character_core_enabled=True,
        speech_style_policy_enabled=False,
        persona_enabled=True,
        character_layers_enabled=True,
        humor_library_enabled=False,
        humor_feedback_enabled=False,
        humor_craft_enabled=False,
        expression_examples_enabled=False,
        smart_verbalizer_modes_enabled=True,
        response_plan_enabled=True,
    )


async def _probe() -> dict:
    with tempfile.TemporaryDirectory(prefix="personality-payload-") as tmp:
        stack = await Stack(Path(tmp)).init()
        order, grant = await stack.order(
            ProductKey.PERSONALITY, target={"text": TEXT}, duration=3600)
        effect = PersonalityEffect(
            db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
        ref = await effect.handler(
            order, grant_id=grant, job_id="payload-job",
            action_key="payload-action")
        directive_id = ref.split(":", 1)[1]
        overlay = await stack.overrides.get(CHAT)
        assert overlay is not None
        expires_at = float(overlay["expires_at"])

        original_override = prompt_composer._chat_override

        async def _override(chat_id, key):
            if key == "shop.personality":
                return overlay if int(chat_id) == CHAT else None
            if key == "character.core":
                return {"enabled": True, "detail_level": "full",
                        "full_text": BASE_CORE, "compact_text": BASE_CORE}
            return None

        prompt_composer._chat_override = _override
        original_gates = dcs._composer_resolve_gates
        gates = _gates()

        async def _gate_state(_chat_id):
            return gates

        dcs._composer_resolve_gates = _gate_state
        try:
            system, manifest = await prompt_composer.compose_speech_system(
                chat_id=CHAT, writer="direct_answer",
                run_id="payload-lineage", base_prompt="CHANNEL CONTRACT",
                gates=gates, identity_text="<Persona>identity</Persona>",
                user_parts=("привет",))
            assert manifest is not None

            llm = FakeLLM(text="ok")
            writer = _make_service(llm=llm)
            result = await writer._l2_write_answer(
                CHAT, "привет", temperature=0.5,
                user_blocks=[USER_BLOCK])
            assert result is not None and llm.messages
            writer_system = next(
                str(m.get("content") or "") for m in llm.messages
                if isinstance(m, dict) and m.get("role") == "system")
            writer_manifest = prompt_composer.get_manifest(
                CHAT, writer="l2_writer")

            machine = prompt_composer.compose_machine_system(
                "MACHINE STAGE", writer="l1_plan", chat_id=CHAT,
                run_id="machine-lineage")

            core_layers = [t for t in manifest.layers if t.layer == "core"]
            core_layer = core_layers[0] if core_layers else None
            payload = {
                "composer": {
                    "system_sha256": _sha(system),
                    "system_chars": len(system),
                    "purchase_once": _contains_once(system, TEXT),
                    "base_core_present": BASE_CORE in system,
                    "core_layer": {
                        "rendered": bool(core_layer and core_layer.rendered),
                        "source": (core_layer.source if core_layer else ""),
                        "revision": (core_layer.revision if core_layer else ""),
                        "detail": (core_layer.detail if core_layer else ""),
                    },
                    "core_lineage": dict(manifest.core_lineage),
                },
                "writer_messages": {
                    "message_count": len(llm.messages),
                    "roles": [m.get("role") for m in llm.messages],
                    "system_sha256": _sha(writer_system),
                    "system_chars": len(writer_system),
                    "purchase_once": _contains_once(writer_system, TEXT),
                    "base_core_present": BASE_CORE in writer_system,
                    "manifest_core_lineage": (
                        dict(writer_manifest.core_lineage)
                        if writer_manifest is not None else {}),
                },
                "machine": {
                    "system_sha256": _sha(machine.system),
                    "purchase_present": TEXT in machine.system,
                    "base_core_present": BASE_CORE in machine.system,
                    "core_lineage": dict(machine.core_lineage),
                },
            }

            stack.overrides.docs[CHAT]["expires_at"] = 1
            base_ref = await prompt_composer.resolve_core_ref(CHAT)
            expired_system, expired_manifest = \
                await prompt_composer.compose_speech_system(
                    chat_id=CHAT, writer="direct_answer",
                    run_id="payload-expired", base_prompt="CHANNEL CONTRACT",
                    gates=gates, identity_text="<Persona>identity</Persona>",
                    user_parts=("привет",))
            payload["expired"] = {
                "purchase_present": TEXT in expired_system,
                "base_core_present": BASE_CORE in expired_system,
                "core_source": base_ref.source,
                "core_lineage": (dict(expired_manifest.core_lineage)
                                 if expired_manifest is not None else {}),
            }
        finally:
            prompt_composer._chat_override = original_override
            dcs._composer_resolve_gates = original_gates
            await stack.db.close()
            stack.store.close()

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate": _git("rev-parse", "HEAD"),
        "candidate_tree": _git("rev-parse", "HEAD^{tree}"),
        "product": "personality",
        "composer_enabled": True,
        "chat_id": CHAT,
        "buyer_user_id": BUYER,
        "order_id": order.order_id,
        "directive_id": directive_id,
        "expires_at": expires_at,
        "overlay_revision": overlay["revision"],
        "purchased_text": TEXT,
        "purchased_text_sha256": _sha(TEXT),
        "payload": payload,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    data = asyncio.run(_probe())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    ok = (
        data["payload"]["composer"]["purchase_once"]
        and not data["payload"]["composer"]["base_core_present"]
        and data["payload"]["composer"]["core_lineage"].get("source")
        == "temporary"
        and data["payload"]["composer"]["core_lineage"].get("order_id")
        == data["order_id"]
        and data["payload"]["composer"]["core_lineage"].get("directive_id")
        == data["directive_id"]
        and data["payload"]["writer_messages"]["purchase_once"]
        and not data["payload"]["writer_messages"]["base_core_present"]
        and not data["payload"]["machine"]["purchase_present"]
        and not data["payload"]["machine"]["base_core_present"]
        and data["payload"]["expired"]["core_source"] != "temporary"
        and data["payload"]["expired"]["base_core_present"]
    )
    print(json.dumps({"ok": ok, "out": str(out)}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
