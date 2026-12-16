#!/usr/bin/env python3
"""Read-only Law 14 audit for candidate 905eb294.

Audits active personality/fallback code, active test acceptance criteria,
personality file hashes and historical neutral-only mentions. Does not edit
any product, test, version or AGENTS file.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
ROOT = EVIDENCE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.smartmodule_phrases import (  # noqa: E402
    CHAT_ERROR_PHRASES,
    CHAT_LLM_DOWN_PHRASES,
)

EXPECTED_POOL = (
    "мои мозги расплавились от твоего бреда",
    "внутренняя ошибка базы, иди нахуй",
    "я подавился токенами, попробуй позже",
)
PERSONALITY_FILES = (
    "services/smartmodule_phrases.py",
    "services/bot_persona.py",
    "services/mca_expression.py",
    "services/style_policy.py",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, text=True,
                          capture_output=True)


def main() -> int:
    results: dict[str, object] = {}
    lines: list[str] = ["Law 14 audit — LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01",
                        f"candidate_worktree={ROOT}"]

    # 1. Authorial pool and fallback mechanism.
    pool_ok = tuple(CHAT_ERROR_PHRASES) == EXPECTED_POOL
    disjoint_ok = not (set(CHAT_ERROR_PHRASES) & set(CHAT_LLM_DOWN_PHRASES))
    source = (ROOT / "services/direct_chat_service.py").read_text(
        encoding="utf-8")
    start = source.index("async def _deliver_error_fallback")
    next_def = source.find("\n    async def ", start + 10)
    block = source[start:next_def if next_def != -1 else len(source)]
    choice_call_ok = "phrase = random.choice(CHAT_ERROR_PHRASES)" in block
    neutral_absent_in_fallback = (
        "random.choice(CHAT_LLM_DOWN_PHRASES)" not in block)
    anti_repeat_tokens = (
        "used_phrase", "recent_phrase", "last_phrase", "rotation",
        "cooldown", "ban_phrase", "suppress_phrase", "phrase_filter",
        "unique_phrase", "avoid_repeat",
    )
    anti_repeat_found = [token for token in anti_repeat_tokens
                         if token in block.lower()]
    llm_error_branch_ok = ('kind="llm_error"' in source
                           and "await self._deliver_error_fallback(" in source)
    unexpected_branch_ok = 'kind="unexpected_error"' in source
    neutral_cb_ok = ("circuit breaker open" in source
                     and "random.choice(CHAT_LLM_DOWN_PHRASES)" in source)
    neutral_count = source.count("random.choice(CHAT_LLM_DOWN_PHRASES)")
    authorial_count = source.count("random.choice(CHAT_ERROR_PHRASES)")
    results["source_contract"] = {
        "authorial_pool_verbatim": pool_ok,
        "pools_disjoint": disjoint_ok,
        "fallback_uses_random_choice_chat_error_phrases": choice_call_ok,
        "fallback_has_no_neutral_selection": neutral_absent_in_fallback,
        "fallback_no_anti_repeat_or_rotation_filter_tokens":
            not anti_repeat_found,
        "anti_repeat_tokens_found": anti_repeat_found,
        "llm_error_branch_calls_fallback": llm_error_branch_ok,
        "unexpected_branch_calls_fallback": unexpected_branch_ok,
        "neutral_pool_only_cb_open_branch": neutral_cb_ok,
        "neutral_choice_call_count": neutral_count,
        "authorial_choice_call_count": authorial_count,
    }
    lines.append(
        "SOURCE: authorial_pool_verbatim={} disjoint={} "
        "fallback_choice={} neutral_absent={} anti_repeat_tokens={} "
        "cb_open_neutral_calls={} authorial_choice_calls={}".format(
            pool_ok, disjoint_ok, choice_call_ok, neutral_absent_in_fallback,
            anti_repeat_found, neutral_count, authorial_count))

    # 2. Active tests: P0D expectations restored and regressions present.
    test_p0d = (ROOT / "tests/test_p0d_reply_duplication_quality.py").read_text(
        encoding="utf-8")
    test_direct = (ROOT / "tests/test_direct_chat.py").read_text(
        encoding="utf-8")
    test_rlr = (ROOT / "tests/test_rlr_no_second_author.py").read_text(
        encoding="utf-8")
    active_test_checks = {
        "p0d_outage_expects_chat_error_pool":
            'assert replies[0]["text"] in CHAT_ERROR_PHRASES' in test_p0d,
        "p0d_outage_excludes_neutral_pool":
            'assert replies[0]["text"] not in CHAT_LLM_DOWN_PHRASES'
            in test_p0d,
        "equal_independent_replies_regression_present":
            "test_identical_error_phrase_is_not_suppressed" in test_direct,
        "direct_chat_authorial_pool_and_random_test_present":
            "test_error_fallback_preserves_author_pool_and_random_choice"
            in test_direct
            and "assert calls == [CHAT_ERROR_PHRASES]" in test_direct,
        "direct_chat_error_branch_expects_chat_error_pool":
            "assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES"
            in test_direct,
        "rlr_expects_chat_error_pool":
            "any(p in t for p in CHAT_ERROR_PHRASES)" in test_rlr,
    }
    results["active_test_criteria"] = active_test_checks
    lines.append("TESTS: " + " ".join(
        f"{k}={v}" for k, v in active_test_checks.items()))

    # 3. Personality files unchanged against pre-P0D production reference.
    diff = git("diff", "--name-only",
               "960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d..HEAD", "--",
               *PERSONALITY_FILES)
    unchanged = diff.returncode == 0 and diff.stdout.strip() == ""
    results["personality_files_unchanged_vs_pre_p0d"] = unchanged
    results["personality_file_sha256"] = {
        name: sha256(ROOT / name) for name in PERSONALITY_FILES}
    results["pre_p0d_diff_names"] = diff.stdout.strip().splitlines()
    lines.append("PERSONALITY_FILES_UNCHANGED_VS_960994a0={} hashes={}".format(
        unchanged, results["personality_file_sha256"]))

    # 4. AGENTS Law 14 presence/canonical parity.
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    law14_present = "### Law 14 — Personality Sovereignty & Expressive Freedom" \
        in agents
    canonical = Path("/workspace/adminbot/AGENTS.md")
    canonical_match = None
    if canonical.exists():
        canonical_match = sha256(ROOT / "AGENTS.md") == sha256(canonical)
    results["agents"] = {
        "law14_present": law14_present,
        "canonical_present": canonical.exists(),
        "canonical_sha256_match": canonical_match,
        "sha256": sha256(ROOT / "AGENTS.md"),
    }
    lines.append(f"AGENTS: law14_present={law14_present} "
                 f"canonical_match={canonical_match}")

    # 5. Active docs vs historical evidence mentions of neutral fallback.
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    active_changelog_ok = (
        "P0D-корректировка" in changelog
        and "восстановлен авторский пул `CHAT_ERROR_PHRASES`" in changelog)
    historical_changelog_neutral = "одной нейтральной фразой в характере" \
        in changelog
    settings = (ROOT / "config/settings.py").read_text(encoding="utf-8")
    historical_version_comment_neutral = \
        "neutral in-character model-outage fallback" in settings
    results["active_documentation"] = {
        "changelog_2_58_352_correction_present": active_changelog_ok,
        "historical_2_58_351_changelog_line_still_says_neutral":
            historical_changelog_neutral,
        "historical_settings_prior_release_comment_still_says_neutral":
            historical_version_comment_neutral,
    }
    lines.append(
        "DOCS: changelog_correction={} historical_changelog_neutral={} "
        "historical_settings_comment_neutral={}".format(
            active_changelog_ok, historical_changelog_neutral,
            historical_version_comment_neutral))

    # Historical packages referencing the superseded old candidate/pool.
    historical_packages = [
        "evidence/p0d-reply-duplication-quality-01/REPORT.md",
        "evidence/p0d-reply-duplication-quality-visual/README.md",
        "evidence/p0d-reply-duplication-quality-visual/REVIEW.md",
        "evidence/p0d-reply-duplication-quality-visual/findings/result.md",
        "evidence/p0-release-integration-01/README.md",
        "evidence/p0-release-integration-01/REVIEW.md",
    ]
    historical_hits = {}
    for rel in historical_packages:
        path = ROOT / rel
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            historical_hits[rel] = {
                "mentions_old_candidate_1e22471b":
                    "1e22471b" in text,
                "mentions_chat_llm_down_or_neutral":
                    "CHAT_LLM_DOWN_PHRASES" in text
                    or "нейтральн" in text,
                "status": "historical evidence for pre-correction candidate; "
                          "not an active test/doc criterion; superseded by "
                          "new evidence package and 18b39bb3/905eb294",
            }
    results["historical_evidence"] = historical_hits
    lines.append("HISTORICAL_EVIDENCE: " + json.dumps(
        historical_hits, ensure_ascii=False))

    # 6. Active tests/docs: classify neutral-pool assertions. In active
    # direct-chat tests CHAT_LLM_DOWN_PHRASES belongs only to pre-existing
    # CB OPEN/HALF_OPEN paths; generation-error fallback expects the authorial
    # CHAT_ERROR_PHRASES pool. No neutral-only acceptance requirement remains.
    neutral_assertions = []
    lines_dc = test_direct.splitlines()
    test_starts = []
    for idx, line in enumerate(lines_dc, 1):
        stripped = line.strip()
        if stripped.startswith("async def test_") or stripped.startswith("def test_"):
            name = stripped.split("(")[0].split()[-1]
            test_starts.append((idx, name))
    for idx, line in enumerate(lines_dc, 1):
        if "in CHAT_LLM_DOWN_PHRASES" in line and "not in" not in line:
            start_line, name = test_starts[0] if test_starts else (1, "")
            for s_idx, s_name in test_starts:
                if s_idx <= idx:
                    start_line, name = s_idx, s_name
                else:
                    break
            end_line = len(lines_dc)
            for s_idx, _ in test_starts:
                if s_idx > idx:
                    end_line = s_idx - 1
                    break
            block_text = "\n".join(lines_dc[start_line - 1:end_line])
            is_cb = ("LLMCircuitBreaker" in block_text
                     or "circuit_breaker" in block_text
                     or "STATE_HALF_OPEN" in block_text
                     or "STATE_OPEN" in block_text)
            neutral_assertions.append({
                "file": "tests/test_direct_chat.py", "line": idx,
                "test": name, "cb_or_half_open_branch": is_cb,
            })
    neutral_assertions_all_cb = all(
        item["cb_or_half_open_branch"] for item in neutral_assertions)
    forbidden_neutral_checks = subprocess.run(
        ["grep", "-rn", "-E",
         "not in CHAT_ERROR_PHRASES|не агрессивн|exclusively neutral|"
         "neutral-only|исключительно нейтральн",
         "tests", "docs", "README.md"],
        cwd=ROOT, text=True, capture_output=True)
    forbidden_lines = []
    for hit in forbidden_neutral_checks.stdout.splitlines():
        if not hit.strip():
            continue
        rel, _, rest = hit.partition(":")
        lineno_str, _, _ = rest.partition(":")
        recovery_context = False
        try:
            file_lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
            lineno = int(lineno_str)
            window = "\n".join(file_lines[max(0, lineno - 16):lineno + 4])
            recovery_context = (
                "model.fail_l1 = False" in window
                or "Provider recovered" in window
                or "Восстановление" in window
                or "recovered" in window.lower()
            )
        except Exception:
            pass
        if recovery_context:
            continue
        forbidden_lines.append(hit)
    results["active_grep"] = {
        "neutral_pool_assertions_in_direct_chat": neutral_assertions,
        "all_neutral_assertions_are_cb_open_or_half_open":
            neutral_assertions_all_cb,
        "neutral_only_requirement_matches": forbidden_lines,
        "recovery_not_fallback_assertions_excluded": True,
    }
    lines.append(
        "ACTIVE_TEST_CRITERIA: neutral_pool_assertions={} all_cb_branch={} "
        "neutral_only_requirement_matches={}".format(
            len(neutral_assertions), neutral_assertions_all_cb,
            forbidden_lines))
    results["active_grep"] = {
        "neutral_pool_assertions_in_direct_chat": neutral_assertions,
        "all_neutral_assertions_are_cb_open_or_half_open":
            neutral_assertions_all_cb,
        "neutral_only_requirement_matches": forbidden_lines,
    }
    # 7. Current candidate diff scope vs evidence branch root.
    prod_diff = git("diff", "--name-only",
                    "905eb294deb0429d3cd2e006e5295bd330484021", "--",
                    ".", ":!evidence/lp-combined-p0d-law14-visual-recheck-01")
    results["product_diff_vs_905eb294_excluding_new_evidence"] = (
        prod_diff.stdout.strip().splitlines())
    lines.append("PRODUCT_DIFF_VS_905eb294_EXCLUDING_EVIDENCE="
                 f"{results['product_diff_vs_905eb294_excluding_new_evidence']}")

    checks = {
        "source_authorial_pool_ok": pool_ok and disjoint_ok,
        "source_fallback_ok": (choice_call_ok and neutral_absent_in_fallback
                               and not anti_repeat_found
                               and llm_error_branch_ok
                               and unexpected_branch_ok),
        "source_neutral_only_cb": neutral_cb_ok and neutral_count == 1,
        "tests_restored": all(active_test_checks.values()),
        "personality_files_unchanged": unchanged,
        "agents_law14_ok": law14_present and canonical_match is not False,
        "changelog_correction_ok": active_changelog_ok,
        "neutral_pool_assertions_only_cb_branch":
            neutral_assertions_all_cb,
        "no_neutral_only_active_requirements": not forbidden_lines,
    }
    results["verdict"] = "PASS" if all(checks.values()) else "FAIL"
    results["checks"] = checks
    lines.append("VERDICT=" + str(results["verdict"]))
    lines.append("CHECKS=" + json.dumps(checks, ensure_ascii=False))
    print("\n".join(lines))
    (EVIDENCE / "checks" / "law14_audit.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    (EVIDENCE / "json" / "law14_audit.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return 0 if results["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
