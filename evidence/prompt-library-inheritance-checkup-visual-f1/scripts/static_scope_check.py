#!/usr/bin/env python3
"""Static scope/byte verification for non-author visual follow-up F1.

No product/test/workflow/production/version/AGENTS files are modified by the
executor: this script only inspects Git objects, the current worktree and real
candidate modules.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
WORKTREE = EVIDENCE.parents[1]
CANDIDATE = "23bfdfccfc0fed478d4ca7fde7fb059ec2981d68"
EVIDENCE_HEAD = "19b3e74cd0b0469b862f1256c08ece72e6cedba6"
BASE = "a763df868eec9debe2c34aefe7c921d3be7d0616"

EXPECTED_PRODUCT_DIFF = {
    "services/checkup_prompts.py",
    "services/prompt_release_policy.py",
    "tests/js/prompt_version_card_test.js",
    "tests/js/pvr_ui_state_test.js",
    "tests/test_prompt_library_inheritance_01.py",
    "tests/test_smart_p0_checkup.py",
    "tests/ui_prompt_inheritance_e2e.py",
    "tests/ui_prompt_version_card_e2e.py",
    "web/api/routes.py",
    "web/app.js",
    "web/index.html",
    "web/static/app.css",
}
PROMPT_CONSTANTS = (
    "CHECKUP_SYSTEM_PROMPT",
    "PREV_CHECKUP_SYSTEM_PROMPT",
    "PREV_CHECKUP_P0_SYSTEM_PROMPT",
    "PREV_CHECKUP_P0_24_10_SYSTEM_PROMPT",
    "PREV_CHECKUP_R1021_SYSTEM_PROMPT",
    "PREV_CHECKUP_CFG07A_SYSTEM_PROMPT",
    "PREV_R1022_CHECKUP_SYSTEM_PROMPT",
    "CHECKUP_FALLBACK_NOTICE",
)
EXPECTED_OWNER_SHA = (
    "3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052"
)


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(WORKTREE), *args], text=True).strip()


def load_prompts_module(source_root: Path, tag: str | None = None):
    # Execute the real module file in an isolated module object, resolving
    # `services.prompt_style_blocks` from the worktree (unchanged by candidate).
    sys.path.insert(0, str(WORKTREE))
    if tag is None:
        src = (source_root / "services" / "checkup_prompts.py").read_text(
            encoding="utf-8")
    else:
        src = git("show", f"{tag}:services/checkup_prompts.py")
    mod = types.ModuleType("stand_checkup_prompts_" + (tag or "work"))
    mod.__file__ = str(source_root / "services" / "checkup_prompts.py")
    exec(compile(src, mod.__file__, "exec"), mod.__dict__)
    return mod


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    checks = []

    def add(name, ok, details=""):
        checks.append({"name": name, "ok": bool(ok), "details": details})

    diff = {x for x in git(
        "diff", "--name-only", f"{BASE}..{CANDIDATE}").splitlines()
        if x and not x.startswith("evidence/")}
    add("candidate product/test diff only expected files",
        diff == EXPECTED_PRODUCT_DIFF,
        {"missing": sorted(EXPECTED_PRODUCT_DIFF - diff),
         "extra": sorted(diff - EXPECTED_PRODUCT_DIFF)})

    prod_dirty = [x for x in git(
        "diff", "--name-only", CANDIDATE, "--", ".", ":!evidence").splitlines()
        if x]
    add("product/test/workflow files in worktree identical to candidate",
        not prod_dirty,
        {"dirty_product_paths": prod_dirty, "head": git("rev-parse", "HEAD"),
         "candidate": CANDIDATE})

    untracked_product = [x for x in git(
        "status", "--porcelain", "--untracked-files=all").splitlines()
        if x and "evidence/prompt-library-inheritance-checkup-visual-f1" not in x]
    add("no untracked/modified paths outside this evidence directory",
        not untracked_product,
        untracked_product[:20])

    ancestor = subprocess.run(
        ["git", "-C", str(WORKTREE), "merge-base", "--is-ancestor",
         CANDIDATE, EVIDENCE_HEAD],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    add("candidate is exact ancestor of tested evidence branch head",
        ancestor.returncode == 0,
        {"candidate": CANDIDATE, "evidence_head": EVIDENCE_HEAD,
         "tested_head": git("rev-parse", "HEAD")})

    work_mod = load_prompts_module(WORKTREE)
    base_mod = load_prompts_module(WORKTREE, BASE)
    unchanged = {}
    for name in PROMPT_CONSTANTS:
        wv = getattr(work_mod, name, None)
        bv = getattr(base_mod, name, None)
        unchanged[name] = (wv == bv)
    add("owner/factory checkup prompt and previous editions unchanged byte-for-byte",
        all(unchanged.values()), unchanged)

    prompt = work_mod.CHECKUP_SYSTEM_PROMPT
    sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    add("candidate owner/factory checkup prompt len/sha256 preserved",
        len(prompt) == 3462 and sha == EXPECTED_OWNER_SHA,
        {"len": len(prompt), "sha256": sha})

    addendum = work_mod.CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM
    add("addendum removes forced report format and table ban",
        "Форма отчёта:" not in addendum
        and "Таблицы и HTML запрещены" not in addendum,
        {"has_old_format": "Форма отчёта:" in addendum,
         "has_old_table_ban": "Таблицы и HTML запрещены" in addendum})
    add("addendum defers final form to active prompt and treats tool data as material",
        "Окончательное сообщение пиши по действующему системному промпту выше"
        in addendum
        and "материал для анализа, а не готовый текст" in addendum,
        "present")

    diff_text = git("diff", "--unified=0", f"{BASE}..{CANDIDATE}", "--",
                    "services", "web")
    suspicious = {k: diff_text.lower().count(k.lower()) for k in (
        "англицизм", "словарь запрещ", "hardcode", "postprocess",
        "post_process", "jargon_dict", "шутк")}
    add("candidate product diff adds no dictionary/postprocessor/joke hardcode",
        all(v == 0 for v in suspicious.values()), suspicious)

    web_index = (WORKTREE / "web" / "index.html").read_text(encoding="utf-8")
    web_app = (WORKTREE / "web" / "app.js").read_text(encoding="utf-8")
    add("exact owner UI copy strings present in prompt version card",
        "Действует собственная версия чата" in web_app
        and "Наследуется глобальная версия" in web_app
        and "Наследовать глобальную версию" in web_index
        and "Действует глобальная версия" in web_app,
        "local/inherited/inherit copy present")
    add("F-1 reload token bump present in prompt save path",
        "self.promptVersionReload = (self.promptVersionReload || 0) + 1"
        in web_app and "promptSaved" in web_app,
        "promptVersionReload bump present")
    add("F-2 inline role=alert exists for card and non-card variants",
        web_index.count('data-pv-inline-result\n') >= 2
        and web_index.count('role="alert" aria-live="assertive"') >= 2
        and "pv-result--inline" in (WORKTREE / "web" / "static" / "app.css"
                                    ).read_text(encoding="utf-8"),
        {"inline_blocks": web_index.count("data-pv-inline-result\n")})

    out = {
        "candidate_source_commit": CANDIDATE,
        "evidence_branch_head": EVIDENCE_HEAD,
        "tested_head": git("rev-parse", "HEAD"),
        "base_commit": BASE,
        "checks": checks,
        "total_checks": len(checks),
        "failed_checks": sum(1 for c in checks if not c["ok"]),
    }
    if args.json:
        Path(args.json).write_text(
            json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("CHECKS=%d FAILED=%d" % (out["total_checks"], out["failed_checks"]))
    for c in checks:
        if not c["ok"]:
            print("FAIL:", c["name"], c["details"])
    print("STATIC-SCOPE-OK" if not out["failed_checks"]
          else "STATIC-SCOPE-FAILED")
    return 0 if not out["failed_checks"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
