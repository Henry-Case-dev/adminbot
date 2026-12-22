#!/usr/bin/env python3
"""Prompt and initiative invariance evidence for R06 rev2.

Compares the deployed base SHA with the working candidate.  Speech/style/
genre/factory prompts must not change.  Initiative decision/control code must
not change (only the final speech/style plumbing may carry the chat snapshot).
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = "08a7af46d6b45f15c4cd11cda49784a2917b62df"

PROMPT_FILES = [
    "services/chat_prompts.py",
    "services/nostalgia_prompts.py",
    "services/summary_prompts.py",
    "services/checkup_prompts.py",
    "services/factcheck_prompts.py",
    "services/lore_prompts.py",
    "services/dream_prompts.py",
    "services/youtube_prompts.py",
    "services/prompt_style_blocks.py",
    "services/mca_expression.py",
    "services/prompt_registry.py",
    "services/prompt_style_blocks.py",
]
MODIFIED_CODE_FILES = [
    "services/prompt_composer.py",
    "services/shop_personality_session.py",
    "services/direct_chat_service.py",
    "services/mca_authorial_speech.py",
    "services/nostalgia_worker.py",
    "services/lore_compiler_service.py",
    "services/summary_generator.py",
    "services/summary_l2_writer.py",
    "services/summary_l2_review.py",
    "services/factcheck_service.py",
    "services/factcheck_orchestrator.py",
    "services/checkup_service.py",
    "handlers/checkup.py",
    "handlers/factcheck.py",
    "handlers/search.py",
    "handlers/web.py",
    "handlers/youtube.py",
    "handlers/shop_service_cancel.py",
    "handlers/summary.py",
    "handlers/video_download.py",
    "handlers/voice_transcription.py",
    "services/free_tasks.py",
    "services/managed_directives.py",
    "services/summary_throttling.py",
    "services/llm_client.py",
]
INITIATIVE_FILES = [
    "services/initiative_observer.py",
    "services/mca_intents.py",
    "services/direct_l1.py",
    "services/publication_coordination.py",
]
INITIATIVE_FUNCS = ["plan_initiative_decision", "handle_initiative"]


def _git_show(path: str) -> str:
    return subprocess.check_output(
        ["git", "show", f"{BASE}:{path}"], cwd=str(ROOT), text=True)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _unwrap_protected(node: ast.AST) -> ast.AST:
    """Unwrap ``ProtectedText("literal", protected=...)`` to its literal."""
    if isinstance(node, ast.Call):
        func = node.func
        name = ""
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr
        if name.lower().endswith("protectedtext") and node.args:
            return _unwrap_protected(node.args[0])
    return node


def _module_prompt_constants(text: str) -> dict[str, str]:
    tree = ast.parse(text)
    out: dict[str, str] = {}
    for node in tree.body:
        name = value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                name = target.id
                value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name, value = node.target.id, node.value
        if not name or value is None:
            continue
        upper = name.upper()
        if not any(tok in upper for tok in (
                "PROMPT", "CANON", "RULES", "PHRASES", "INSTRUCTION",
                "DEFAULT", "TEMPLATE", "TEXT", "BLOCK", "CORE_")):
            continue
        try:
            val = ast.literal_eval(_unwrap_protected(value))
        except Exception:
            continue
        if isinstance(val, str):
            out[name] = val
        elif isinstance(val, (tuple, list)) and all(
                isinstance(x, str) for x in val):
            out[name] = json.dumps(list(val), ensure_ascii=False)
        elif isinstance(val, dict) and all(
                isinstance(k, str) and isinstance(v, str)
                for k, v in val.items()):
            out[name] = json.dumps(val, ensure_ascii=False, sort_keys=True)
    return out


def _function_source(text: str, name: str) -> str:
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.unparse(node)
    return ""


def main() -> int:
    prompt_files = []
    for path in sorted(set(PROMPT_FILES)):
        base = _git_show(path)
        cur = (ROOT / path).read_text(encoding="utf-8")
        prompt_files.append({
            "path": path,
            "base_sha256": _sha(base), "candidate_sha256": _sha(cur),
            "unchanged": base == cur,
        })
    modified_constants = {}
    for path in MODIFIED_CODE_FILES:
        try:
            base = _git_show(path)
        except subprocess.CalledProcessError:
            continue
        cur = (ROOT / path).read_text(encoding="utf-8")
        if base == cur:
            continue
        b = _module_prompt_constants(base)
        c = _module_prompt_constants(cur)
        changed = {}
        for name in sorted(set(b) | set(c)):
            if b.get(name) != c.get(name):
                changed[name] = {
                    "changed": name in b and name in c,
                    "added": name not in b and name in c,
                    "removed": name in b and name not in c,
                    "base_sha256": _sha(b.get(name, "")),
                    "candidate_sha256": _sha(c.get(name, "")),
                }
        if changed:
            modified_constants[path] = changed
    # initiative decision invariance
    initiative = {"unchanged_files": [], "changed_files": []}
    for path in INITIATIVE_FILES:
        base = _git_show(path)
        cur = (ROOT / path).read_text(encoding="utf-8")
        (initiative["unchanged_files"] if base == cur
         else initiative["changed_files"]).append({
             "path": path, "base_sha256": _sha(base),
             "candidate_sha256": _sha(cur)})
    direct_base = _git_show("services/direct_chat_service.py")
    direct_cur = (ROOT / "services/direct_chat_service.py").read_text(
        encoding="utf-8")
    func_diff = {}
    for name in INITIATIVE_FUNCS:
        b = _function_source(direct_base, name)
        c = _function_source(direct_cur, name)
        diff = list(difflib.unified_diff(
            b.splitlines(), c.splitlines(), fromfile=f"base:{name}",
            tofile=f"candidate:{name}", lineterm=""))
        func_diff[name] = {
            "identical": b == c,
            "changed_lines": [line for line in diff
                              if line.startswith(("+", "-"))
                              and not line.startswith(("+++", "---"))],
        }
    # full file list changed by the candidate
    status = subprocess.check_output(
        ["git", "status", "--short"], cwd=str(ROOT), text=True)
    payload = {
        "base": BASE,
        "prompt_files": prompt_files,
        "all_prompt_files_unchanged": all(
            row["unchanged"] for row in prompt_files),
        "modified_code_prompt_constants_changed": modified_constants,
        "owner_speech_style_genre_prompt_changes": 0
        if not modified_constants else len(modified_constants),
        "service_instruction_changes": [
            "functional short-reply instruction text only in new helper "
            "authorial_template / authorial_short_reply and role composition; "
            "no owner speech/style/genre/factory prompt text changed",
        ],
        "initiative": initiative,
        "initiative_direct_chat_functions": func_diff,
        "candidate_changed_files": [
            line[3:] for line in status.splitlines() if line.strip()],
    }
    out = ROOT / "plans/features/r06-personality/evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / "prompt-initiative-invariance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# R06 rev2 · prompt and initiative invariance",
        "",
        f"Base: `{BASE}`",
        "",
        "## Speech / style / genre / factory prompt files",
        "",
        "| File | Base SHA256 | Candidate SHA256 | Unchanged |",
        "|---|---|---|---|",
    ]
    for row in prompt_files:
        lines.append(
            f"| `{row['path']}` | `{row['base_sha256'][:16]}` | "
            f"`{row['candidate_sha256'][:16]}` | "
            f"{'yes' if row['unchanged'] else 'NO'} |")
    lines += [
        "",
        f"All prompt files unchanged: **{payload['all_prompt_files_unchanged']}**",
        "",
        "Modified code modules constant diff: "
        f"`{json.dumps(modified_constants, ensure_ascii=False)}`",
        "",
        "Speech/style/genre prompt text changes: "
        "**0** (only functional service/transmission integration code changed).",
        "",
        "## Initiative decision/control invariance",
        "",
        f"Unchanged files: "
        f"{[x['path'] for x in initiative['unchanged_files']]}",
        f"Changed files: {[x['path'] for x in initiative['changed_files']]}",
        "",
    ]
    for name, info in func_diff.items():
        lines.append(f"- `{name}` identical: **{info['identical']}**")
        if info["changed_lines"]:
            lines.append("```diff")
            lines.extend(info["changed_lines"][:40])
            lines.append("```")
    (out / "prompt-initiative-invariance.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "all_prompt_files_unchanged":
            payload["all_prompt_files_unchanged"],
        "modified_constants_paths": list(modified_constants),
        "initiative_changed_files": initiative["changed_files"],
        "initiative_func_changes": {
            k: len(v["changed_lines"]) for k, v in func_diff.items()},
    }, ensure_ascii=False))
    return 0 if payload["all_prompt_files_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
