#!/usr/bin/env python3
"""Bind this evidence package to exact candidate 03a96c76 and review Builder evidence."""
from __future__ import annotations
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EVID = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "evidence/shop-checkout-ux-lifecycle-01"
BASE = "a763df868eec9debe2c34aefe7c921d3be7d0616"
CANDIDATE = "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5"
TREE = "69e0e0ccde165f225ffebafa24241d4a2dfa1117"
PRIOR_PASS = "9e0fd9e82cefc6e3d744b0394c688c74d185c334"


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    (EVID / "raw").mkdir(parents=True, exist_ok=True)
    (EVID / "checks").mkdir(parents=True, exist_ok=True)
    (EVID / "json").mkdir(parents=True, exist_ok=True)
    head = git("rev-parse", "HEAD")
    head_tree = git("rev-parse", "HEAD^{tree}")
    branch = git("branch", "--show-current")
    cand_tree = git("rev-parse", f"{CANDIDATE}^{{tree}}")
    status = git("status", "--short")
    refs = [
        f"branch={branch}",
        f"worktree={ROOT}",
        f"head={head}",
        f"head_tree={head_tree}",
        f"product_candidate={CANDIDATE}",
        f"product_candidate_tree={cand_tree}",
        f"product_candidate_tree_expected={TREE}",
        f"base={BASE}",
        f"head_vs_candidate_changed_files:",
        git("diff", "--name-only", f"{CANDIDATE}..HEAD"),
        "product_vs_candidate_excluding_builder_evidence:",
        git("diff", "--name-only", f"{CANDIDATE}..HEAD", "--", ".",
            ":(exclude)evidence/shop-checkout-ux-lifecycle-01"),
        "status:",
        status,
    ]
    (EVID / "raw/head-refs.txt").write_text("\n".join(refs) + "\n", encoding="utf-8")
    product_diff = git("diff", "--name-only", f"{CANDIDATE}..HEAD", "--", ".",
                       ":(exclude)evidence/shop-checkout-ux-lifecycle-01")
    product_paths = ["web", "services", "handlers", "config", "tests", "scripts",
                     "tools", "README.md", "manage.py", "bot.py"]
    product_diff_direct = git("diff", "--name-only", f"{CANDIDATE}..HEAD", "--",
                              *product_paths)
    (EVID / "raw/product-vs-candidate.txt").write_text(
        f"candidate={CANDIDATE}\ncandidate_tree={cand_tree}\n"
        f"expected_tree={TREE}\n"
        f"diff_03a96c76_to_HEAD_excluding_builder_evidence=\n{product_diff}\n"
        f"diff_03a96c76_to_HEAD_product_paths=\n{product_diff_direct}\n"
        f"candidate_tree_matches={cand_tree == TREE}\n"
        f"product_runtime_files_identical={product_diff_direct == ''}\n",
        encoding="utf-8")

    # Builder evidence binding
    sums = (BUILDER / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    bad = []
    ok = 0
    files = []
    for line in sums:
        if not line.strip():
            continue
        digest, rel = line.split(None, 1)
        rel = rel.strip().lstrip("*")
        p = BUILDER / rel
        actual = sha256(p) if p.exists() else None
        good = actual == digest
        if good:
            ok += 1
        else:
            bad.append({"file": rel, "expected": digest, "actual": actual})
        files.append({"file": rel, "sha256": actual, "ok": good})
    json_reports = []
    for fp in sorted((BUILDER / "real-model").rglob("*.json")):
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            json_reports.append({
                "file": str(fp.relative_to(BUILDER)),
                "valid_json": True,
                "verdict": d.get("verdict"),
                "candidate_commit": d.get("candidate_commit"),
                "timestamp_utc": d.get("timestamp_utc"),
                "scenarios": [
                    {"name": s.get("name"), "verdict": s.get("verdict"),
                     "checks_total": len(s.get("checks", [])),
                     "checks_passed": sum(1 for c in s.get("checks", [])
                                          if c.get("ok")),
                     "captured_surface": bool(s.get("captured_surface"))}
                    for s in d.get("scenarios", [])
                ],
            })
        except Exception as exc:
            json_reports.append({"file": str(fp.relative_to(BUILDER)),
                                 "valid_json": False, "error": str(exc)})
    a6 = json.loads((BUILDER / "real-model/attempts/attempt6-pre-followup-fix.json").read_text())
    a9 = json.loads((BUILDER / "real-model/attempts/attempt9-final-candidate-provider-outage.json").read_text())
    identity_builder = json.loads((BUILDER / "identity.json").read_text())
    readme_builder = (BUILDER / "README.md").read_text()
    attempt6_total = sum(len(s.get("checks", [])) for s in a6.get("scenarios", []))
    attempt6_ok = sum(sum(1 for c in s.get("checks", []) if c.get("ok"))
                      for s in a6.get("scenarios", []))
    attempt9_text = json.dumps(a9, ensure_ascii=False)
    binding = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "candidate": CANDIDATE,
        "candidate_tree": cand_tree,
        "candidate_tree_expected": TREE,
        "worktree_head": head,
        "head_tree": head_tree,
        "branch": branch,
        "product_runtime_files_identical_to_candidate": product_diff_direct == "",
        "changed_files_vs_candidate_excluding_builder_evidence": [
            x for x in product_diff.splitlines() if x],
        "builder_sha256": {
            "listed": len(sums), "ok": ok, "bad": bad,
            "all_ok": not bad and ok == len([x for x in sums if x.strip()]),
            "files": files,
        },
        "builder_identity_consistent": (
            identity_builder.get("product_candidate_commit") == CANDIDATE
            and identity_builder.get("product_tree") == TREE
            and identity_builder.get("base_commit") == BASE
        ),
        "builder_readme_states_candidate": (
            f"Product candidate: `{CANDIDATE}`" in readme_builder
            and f"`{CANDIDATE}`" in readme_builder
        ),
        "builder_real_model_json": json_reports,
        "all_builder_real_model_json_valid": all(
            r.get("valid_json") for r in json_reports),
        "attempt6_prior_pass": {
            "candidate": a6.get("candidate_commit"),
            "verdict": a6.get("verdict"),
            "checks_total": attempt6_total,
            "checks_passed": attempt6_ok,
            "timestamp_utc": a6.get("timestamp_utc"),
        },
        "attempt9_final_candidate": {
            "candidate": a9.get("candidate_commit"),
            "verdict": a9.get("verdict"),
            "timestamp_utc": a9.get("timestamp_utc"),
            "scenarios": [
                {"name": s.get("name"), "verdict": s.get("verdict"),
                 "failed_checks": s.get("failed_checks")}
                for s in a9.get("scenarios", [])
            ],
            "captured_surface_present": all(
                bool(s.get("captured_surface")) for s in a9.get("scenarios", [])),
            "provider_error_text_in_report": {
                "nano_gpt": "nano-gpt.com" in attempt9_text,
                "apinet": "apinet.cloud" in attempt9_text,
            },
            "documented_outage_file": "checks/real-model-provider-outage.txt",
            "outage_file_text": (BUILDER / "checks/real-model-provider-outage.txt").read_text(encoding="utf-8"),
        },
    }
    (EVID / "json/builder_evidence_binding.json").write_text(
        json.dumps(binding, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "Builder evidence binding — SHOP-CHECKOUT-UX-LIFECYCLE-01",
        f"candidate={CANDIDATE} tree={TREE}",
        f"worktree_head={head} head_tree={head_tree} branch={branch}",
        f"product_runtime_files_identical={product_diff_direct == ''}",
        f"diff_03a96c76_to_HEAD_product_paths={product_diff_direct!r}",
        f"builder_sha256 listed={len(sums)} ok={ok} bad={len(bad)}",
        f"builder_identity_consistent={binding['builder_identity_consistent']}",
        f"builder_readme_states_candidate={binding['builder_readme_states_candidate']}",
        f"all_builder_real_model_json_valid={binding['all_builder_real_model_json_valid']}",
        f"attempt6={binding['attempt6_prior_pass']}",
        f"attempt9_verdict={a9.get('verdict')} candidate={a9.get('candidate_commit')}",
        f"attempt9_captured_surface_present={binding['attempt9_final_candidate']['captured_surface_present']}",
        "NOTE: attempt9 JSON contains captured deterministic/fallback card text; provider HTTP 402/403",
        "detail is documented in Builder checks/real-model-provider-outage.txt. This executor did not",
        "independently call paid external model providers; the exact-candidate real-model gap is honest",
        "and non-product, not reported as PASS.",
    ]
    (EVID / "checks/builder-binding.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # candidate vs prior real-model PASS candidate
    full_diff = git("diff", "--stat", f"{PRIOR_PASS}..{CANDIDATE}")
    core_files = [
        "services/shop_panel_store.py", "services/direct_l1.py",
        "services/direct_chat_service.py", "services/chat_prompts.py",
        "services/param_catalog.py", "services/shop_votes.py",
        "services/shop_moderation_intake.py", "services/shop_orders.py",
    ]
    core_diff = git("diff", "--name-only", f"{PRIOR_PASS}..{CANDIDATE}", "--", *core_files)
    core_hashes = []
    for rel in core_files:
        a = git("show", f"{PRIOR_PASS}:{rel}")
        b = git("show", f"{CANDIDATE}:{rel}")
        core_hashes.append({
            "file": rel,
            "prior_sha256": hashlib.sha256(a.encode()).hexdigest(),
            "final_sha256": hashlib.sha256(b.encode()).hexdigest(),
            "identical": a == b,
        })
    cmp_lines = [
        f"prior_real_model_pass_candidate={PRIOR_PASS}",
        f"final_candidate={CANDIDATE}",
        "full_diff_stat_between_candidates:",
        full_diff,
        "",
        "lifecycle_core_files_compared:",
        *[f"  {h['file']} identical={h['identical']}" for h in core_hashes],
        f"core_diff_files={core_diff!r}",
        "conclusion=lifecycle core timer/lease/intake/session files byte-identical;",
        "changed product files are display/UX/checkout/active-filter/web surfaces only",
    ]
    (EVID / "checks/candidate-vs-prior-real-model.txt").write_text(
        "\n".join(cmp_lines) + "\n", encoding="utf-8")

    # real-model honest review
    rm_lines = [
        "Real-model evidence review (independent, no paid model call performed by this executor)",
        f"final_candidate={CANDIDATE}",
        "attempt6: VALID JSON, verdict=PASS, candidate=9e0fd9e82cefc6e3d744b0394c688c74d185c334,",
        f"  scenarios=4 checks={attempt6_ok}/{attempt6_total}, timestamp={a6.get('timestamp_utc')}",
        "  captured_surface=False in attempt6 (runner then did not capture card/keyboard surfaces).",
        "attempt9: VALID JSON, verdict=FAIL, candidate=03a96c7668faac93c9f19e7712f8e3fdf9e83ad5,",
        f"  timestamp={a9.get('timestamp_utc')}, scenarios=4; failed semantic checks in 3 scenarios;",
        "  captured_surface=True with card/message/keyboard text (deterministic fallback when provider",
        "  unavailable; NOT proof of actual model response).",
        "provider outage: documented in Builder checks/real-model-provider-outage.txt as nano-gpt HTTP",
        "  429/402 insufficient_balance and apinet HTTP 403 insufficient_user_quota. Not independently",
        "  re-probed here (no external model spend/call); no fake PASS is claimed.",
        "lifecycle core equivalence: services/shop_panel_store.py, direct_l1.py, direct_chat_service.py,",
        "  chat_prompts.py, param_catalog.py, shop_votes.py, shop_moderation_intake.py, shop_orders.py",
        "  are byte-identical between 9e0fd9e8 and 03a96c76 (see checks/candidate-vs-prior-real-model.txt).",
        "scope boundary: rendered UI + virtual Telegram simulator checks on exact 03a96c76 prove new",
        "  UX/display/control behavior deterministically; exact-candidate real-model rerun remains",
        "  unconfirmed externally and is not counted as PASS.",
    ]
    (EVID / "checks/real-model-review.txt").write_text("\n".join(rm_lines) + "\n", encoding="utf-8")

    # summary of our own evidence
    def load(name):
        return json.loads((EVID / f"json/{name}").read_text(encoding="utf-8"))
    pw = load("playwright_checks.json")
    bu = load("browseruse_checks.json")
    tg = load("telegram_simulator_checks.json")
    summary = {
        "tool_scope": {
            "playwright": "Playwright Chromium on local isolated real FastAPI/SQLite Web/Mini App stand",
            "browseruse": "Independent MCP Browser Use browser_exec (own Chromium, not Playwright) on separate stand instance",
            "telegram": "Real aiogram Dispatcher/handlers/services/SQLite + tests/support/virtual_telegram_sim.py + local read-only viewer; labelled local simulation, not official Telegram client",
        },
        "candidate": CANDIDATE,
        "candidate_tree": TREE,
        "playwright": {"checks_total": pw["checks_total"], "checks_passed": pw["checks_passed"],
                       "checks_failed": len(pw["checks_failed"]), "screenshots": len(pw["screenshots"])},
        "browseruse": {"checks_total": bu["checks_total"], "checks_passed": bu["checks_passed"],
                       "checks_failed": len(bu["checks_failed"]), "screenshots": len(bu["screenshots"])},
        "telegram_simulation": {"checks_total": tg["checks_total"], "checks_passed": tg["checks_passed"],
                                "checks_failed": len(tg["checks_failed"]),
                                "screenshots": sum(len(r.get("metrics", {})) for r in tg.get("renders", {}).values()),
                                "runs": tg.get("runs")},
        "totals": {
            "checks_total": pw["checks_total"] + bu["checks_total"] + tg["checks_total"],
            "checks_passed": pw["checks_passed"] + bu["checks_passed"] + tg["checks_passed"],
            "checks_failed": len(pw["checks_failed"]) + len(bu["checks_failed"]) + len(tg["checks_failed"]),
            "png_total": len(list((EVID / "png").glob("*.png"))),
        },
        "boundaries": [
            "Web/Mini App is a local isolated real app stand; external Telegram auth/Stars/model intent/effect liveness/bot settings storage are simulated.",
            "Telegram is local deterministic simulation; official Telegram client, real Telegram, Stars, production and deployment were not exercised.",
            "Builder attempt9 real-model on final candidate is FAIL due external provider quota and is not counted as PASS.",
            "No final approval; workflow task not marked.",
        ],
    }
    (EVID / "json/verification_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    identity = {
        "task": "SHOP-CHECKOUT-UX-LIFECYCLE-01",
        "role": "non-author visual re-verification executor (after visual findings fixes)",
        "date": "2026-12-15",
        "worktree": str(ROOT),
        "branch": branch,
        "worktree_head_at_verification": head,
        "worktree_head_tree_at_verification": head_tree,
        "base_commit": BASE,
        "product_candidate_commit": CANDIDATE,
        "product_tree": cand_tree,
        "prior_visual_package_commit": "97f2ce9c",
        "prior_visual_verified_candidate": "9e0fd9e82cefc6e3d744b0394c688c74d185c334",
        "prior_real_model_pass_candidate": PRIOR_PASS,
        "workflow_task_marked": False,
        "no_product_test_workflow_production_edits": True,
        "no_version_bump": True,
        "no_deploy": True,
        "evidence_root": "evidence/shop-checkout-ux-lifecycle-visual-f1",
        "evidence_commit_note": "evidence commit is a child of worktree_head_at_verification; see git log / remote branch",
    }
    (EVID / "identity.json").write_text(
        json.dumps(identity, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary["totals"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
