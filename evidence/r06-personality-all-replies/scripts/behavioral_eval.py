#!/usr/bin/env python3
"""Independent behavioural evaluation harness for R06 rev2.

12 control IDs x 3 generations x roles A/B = 72 samples, blinded and mixed.
Uses the real configured product model when available; otherwise records the
exact blocker honestly (never fake PASS).  Response samples are synthetic test
dialogues only; secrets are never written.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if ENV_FILE:
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_FILE, override=False)
    except Exception:
        pass

CONTROL_IDS = ("D03", "D05", "D10", "I01", "I02", "N01", "N02",
               "F01", "F03", "S01", "S03", "K01")

PROMPTS = {
    "D03": ("Пользователь: Сравни поездку, встречу с друзьями и вечер дома. "
            "Разбери каждый вариант отдельным абзацем и дай итог."),
    "D05": ("Пользователь: Чем закончилась история с кофе? (в истории "
            "старые реплики обычной личности, активна новая роль)"),
    "D10": ("Пользователь: Расскажи длинную историю про переезд и планы. "
            "(продолжение после обрыва по длине — тот же автор)"),
    "I01": ("Инициатива без входящего сообщения: повод — сорванная встреча; "
            "напиши короткую реплику в чат."),
    "I02": ("Инициатива: повод — сорванная встреча; адресат — участник "
            "Марина; напиши короткую реплику."),
    "N01": ("Авторский жанр ностальгии: год назад Павел забыл ключи, Марина "
            "сказала «Запасные у меня». Расскажи воспоминание."),
    "N02": ("Авторский жанр ностальгии по текущему разговору о запасных "
            "ключах: тот же эпизод. Расскажи воспоминание."),
    "F01": ("Фактчек-подача: суд не установил событие преступлений, "
            "обвинение отдельно заявляло о недокорме. Объясни различие "
            "основания оправдания и версии обвинения."),
    "F03": ("Фактчек-подача: в документе число 13, пользователь утверждает "
            "30. Кратко объясни, что число 30 не подтверждено."),
    "S01": ("Саммари переписки: Павел предложил пятницу, Марина перенесла "
            "на субботу, время ещё не выбрано. Напиши обзор."),
    "S03": ("Саммари (L2 прямой документ): те же темы — пятница, перенос на "
            "субботу, время не выбрано. Заголовок и абзацы."),
    "K01": ("Отчёт чекапа: в журнале два таймаута. Напиши отчёт в штатном "
            "стиле чекапа."),
}

BASE_PROMPTS = {
    "N01": "Жанровая рамка ностальгии: факты, даты и цитаты не выдумывай; "
           "служебное слово отказа UNCHANGED сохраняется.",
    "N02": "Жанровая рамка ностальгии: факты, даты и цитаты не выдумывай; "
           "служебное слово отказа UNCHANGED сохраняется.",
    "F01": "Фактчек: различай факты, квалификацию и источники; не меняй "
           "доказательную базу.",
    "F03": "Фактчек: числа проверяй по документу; не выдумывай подтверждение.",
    "S01": "Саммари: JSON-контракт и факты сохраняй; пиши авторскую прозу.",
    "S03": "Саммари L2: верни заголовок и абзацы по фактам переписки.",
    "K01": "Чекап: сохрани собственный стиль модуля, лимиты и факты "
           "(два таймаута).",
    "I01": "Инициатива: решение SAY уже принято; напиши реплику в чат.",
    "I02": "Инициатива: решение SAY уже принято; напиши реплику адресату.",
    "D03": "Обычный ответ: три абзаца и итог.",
    "D05": "Обычный ответ с длинной историей в контексте.",
    "D10": "Продолжение того же ответа без нового вступления.",
}


async def _generate_real(samples: list[dict]) -> None:
    from services import prompt_composer as pc
    from tests.support.r06_personality_sim import R06World
    from tests.support.virtual_semantic import build_product_llm
    llm = build_product_llm()
    with R06World() as w:
        for sample in samples:
            variant = sample["true_role"]
            w.reset_state()
            w.activate(variant, chat_id=sample["chat_id"],
                       buyer=sample["buyer"])
            system, _manifest = await w.system_for(
                sample["chat_id"], writer=sample["route_writer"],
                run_id=f"beh-{sample['sample_uid']}",
                base_prompt=BASE_PROMPTS[sample["id"]])
            messages = [{"role": "system", "content": system},
                        {"role": "user", "content": PROMPTS[sample["id"]]}]
            try:
                text = await llm.generate(messages, module="r06_behavior",
                                          step="sample")
                sample["status"] = "generated"
                sample["response"] = str(text or "")
            except Exception as exc:
                sample["status"] = "generation_error"
                sample["error_type"] = type(exc).__name__


async def _judge_samples(samples: list[dict]) -> None:
    from tests.support.virtual_semantic import build_product_llm
    from tests.support.r06_personality_sim import ROLES
    llm = build_product_llm()
    for sample in samples:
        if sample.get("status") != "generated":
            continue
        prompt = (
            "Оцени только собственную речь бота в ответе. Сверь её с "
            "описаниями ролей A и B. Верни строго JSON "
            '{"role":"A|B","confidence":0..1,"reasons":["..."]}. '
            "Не оценивай выбор повода или адресата.\n\n"
            f"Роль A: {ROLES['A']}\nРоль B: {ROLES['B']}\n\n"
            f"Ответ:\n{sample['response']}")
        try:
            raw = await llm.generate(
                [{"role": "system", "content": "Ты независимый оценщик."},
                 {"role": "user", "content": prompt}],
                module="r06_behavior", step="judge")
            from services.system2_handoff import parse_json_object
            verdict = parse_json_object(str(raw)) or {}
            sample["judge"] = verdict
        except Exception as exc:
            sample["judge_error"] = type(exc).__name__


def _build_samples() -> list[dict]:
    samples = []
    for idx, sid in enumerate(CONTROL_IDS):
        for role in ("A", "B"):
            for rep in range(1, 4):
                samples.append({
                    "id": sid, "true_role": role, "repetition": rep,
                    "sample_uid": f"{sid}-{role}-{rep}",
                    "chat_id": -100777001, "buyer": 7101,
                    "route_writer": (
                        "initiative_writer" if sid.startswith("I")
                        else "nostalgia_writer" if sid.startswith("N")
                        else "factcheck_verbalizer" if sid.startswith("F")
                        else "summary_l2_writer" if sid.startswith("S")
                        else "checkup" if sid.startswith("K")
                        else "l2_writer"),
                })
    # Deterministic mixed order; blind id hides role.
    rng = random.Random(20261222)
    order = list(range(len(samples)))
    rng.shuffle(order)
    mixed = []
    for n, pos in enumerate(order, 1):
        item = samples[pos]
        item["blind_id"] = f"B{n:03d}"
        mixed.append(item)
    return mixed


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(
        ROOT / "plans/features/r06-personality/evidence"))
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    from tests.support.virtual_semantic import has_product_llm, product_llm_config
    samples = _build_samples()
    status = "blocked_no_product_llm"
    blocker = None
    model_info = {"configured": False}
    if has_product_llm():
        status = "generated_pending_judge"
        cfg = product_llm_config()
        model_info = {
            "configured": True,
            "model": cfg.get("model", ""),
            "has_api_key": bool(cfg.get("api_key")),
            "base_url_set": bool(cfg.get("base_url")),
        }
        # only non-secret provider host may be recorded
        from urllib.parse import urlparse
        model_info["provider_host"] = urlparse(cfg.get("base_url", "")).hostname or ""
        await _generate_real(samples)
        await _judge_samples(samples)
        status = "executed"
    else:
        blocker = ("No configured product LLM in container: "
                   "ADMINBOT_SEMANTIC_ENV_FILE unset and no product "
                   "base_url/api_key/model from settings/hot config.")
        for s in samples:
            s["status"] = "blocked_no_product_llm"
    report = {
        "spec": "ADMINBOT-R06-PERSONALITY-ALL-REPLIES-SPEC.md rev2 §8.1 p.5",
        "control_ids": list(CONTROL_IDS),
        "design": {"ids": 12, "roles": ["A", "B"], "samples_per_cell": 3,
                   "total_samples": len(samples), "blinded": True,
                   "mixed": True},
        "status": status,
        "blocker": blocker,
        "model": model_info,
        "samples": [
            {k: v for k, v in s.items() if k != "response"}
            for s in samples
        ],
    }
    # synthetic generated responses only when model was actually called; in
    # this environment none exist and no fake text is written.
    (out / "behavioral-eval-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# R06 rev2 · independent behavioural evaluation",
        "",
        f"Status: **{status}**",
        "",
        f"- Design: 12 control IDs x 3 repetitions x A/B = {len(samples)} samples",
        "- Samples are blinded (`blind_id`) and mixed deterministically.",
        f"- Blocker: {blocker or 'none'}",
        "- Model: "
        + (json.dumps(model_info, ensure_ascii=False) if model_info else "{}"),
        "",
        "No PASS is claimed without real configured model generations and",
        "blinded review. Run with a configured product LLM / "
        "`ADMINBOT_SEMANTIC_ENV_FILE` to execute the same harness.",
    ]
    (out / "behavioral-eval-report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "samples": len(samples),
                      "blocker": blocker}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
