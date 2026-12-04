"""MODEL-ROUTING-UX-01 corrective MR-COMPLETE-01: реестр покрывает ВСЕ
реальные текстовые LLM-вызовы services/.

Контракт:
  * каждый реальный текстовый call site (generate/chat_with_tools/
    generate_worker/_worker_llm) привязан к semantic task id из `TEXT_TASKS`;
  * каждая запись `TEXT_TASKS` имеет хотя бы один runtime consumer;
  * реестр call sites не содержит неизвестных задач и не переживает
    удаление/переименование реального вызова (AST-проверка файла и функции);
  * специализированные подключения (`legacy` prefix) уникальны, а
    наследование задач ациклично.

Транспортные слои (llm_client, tool_loop, summary_llm_supervisor) и
image-клиент исключены явно: они передают уже выбранную роль/цепочку и не
являются самостоятельными семантическими стадиями.
"""
from __future__ import annotations

import ast
import pathlib

from services.model_slots import TEXT_TASKS

ROOT = pathlib.Path(__file__).resolve().parents[1]
_SERVICES = sorted((ROOT / "services").glob("*.py"))

_TEXT_METHODS = {
    "generate", "generate_with_metadata", "generate_chat",
    "chat_with_tools", "generate_worker", "_worker_llm",
}

# file -> function (qualified) -> task ids that this call site consumes.
CALL_SITE_TASKS = {
    ("services/checkup_service.py", "checkup"): {"checkup.research"},
    ("services/direct_chat_service.py", "_handle_turn"):
        {"direct.l1", "direct.writer"},
    ("services/direct_chat_service.py",
     "_execute_turn._record_llm_call._call"): {"direct.l1"},
    ("services/direct_chat_service.py",
     "collect_history_segments._flush"): {"direct.history"},
    ("services/direct_chat_service.py",
     "_l2_write_answer_impl._call_l2"): {"direct.writer"},
    ("services/direct_execution.py", "run_adaptive_chain"): {"direct.react"},
    ("services/factcheck_orchestrator.py", "resolve_check_subject"):
        {"factcheck.analysis"},
    ("services/factcheck_orchestrator.py", "persona_short_reply"):
        {"factcheck.verbalize"},
    ("services/factcheck_service.py", "_check_claim_two_call._generate"):
        {"factcheck.analysis"},
    ("services/factcheck_service.py", "_invoke_llm"):
        {"factcheck.analysis"},
    ("services/factcheck_service.py", "_temporal_verdict_json"):
        {"factcheck.analysis"},
    ("services/factcheck_service.py", "_temporal_verbalize._generate"):
        {"factcheck.verbalize"},
    ("services/initiative_observer.py", "_catchup_digest"):
        {"initiative.observer"},
    ("services/initiative_observer.py", "_evaluate_window"):
        {"initiative.observer"},
    ("services/lore_compiler_service.py", "compile"): {"lore.compile"},
    ("services/mca_episodes.py", "note_compiler_touch"): {"mca.episodes"},
    ("services/mca_episodes.py", "_process_segment"): {"mca.episodes"},
    ("services/mca_episodes.py", "reextract_episode"): {"mca.episodes"},
    ("services/mca_episodes.py", "_process_continuations"): {"mca.episodes"},
    ("services/mca_experience_jobs.py", "_semantic_llm_call"):
        {"mca.experience"},
    ("services/mca_exploration.py", "execute_association_pair_job"):
        {"mca.exploration"},
    ("services/mca_humor_craft.py", "evaluate_candidates"): {"mca.humor"},
    ("services/mca_humor_feedback.py", "classify_rows"): {"mca.humor"},
    ("services/memory_maintenance.py", "_merge_cluster"): {"memory.merge"},
    ("services/meme_initiative.py", "_default_summarize"): {"meme.summary"},
    ("services/meme_initiative.py", "_default_joke"): {"meme.joke"},
    ("services/search_service.py", "research"): {"search.digest"},
    ("services/search_service.py", "_rerank_results"): {"search.rerank"},
    ("services/self_reflection.py", "extract_self_essence"):
        {"intel.reflection"},
    ("services/summary_generator.py", "_supervised_generate"):
        {"summary.legacy"},
    ("services/summary_l1_clusterizer.py", "_make_llm_call._call"):
        {"summary.l1"},
    ("services/summary_l2_writer.py", "_make_llm_call._call"):
        {"summary.l2", "summary.review"},
    ("services/summary_memory.py", "_memorize_youtube"):
        {"memory.compress"},
    ("services/summary_memory.py", "_build_running_summary_impl"):
        {"memory.compress"},
    ("services/summary_memory.py", "_build_level2"): {"memory.compress"},
    ("services/summary_memory.py", "_extract_facts"): {"memory.facts"},
    ("services/summary_memory.py", "_safe_retry"): {"memory.facts"},
    ("services/summary_memory.py", "rerank_rag_facts"): {"memory.rerank"},
    ("services/summary_memory.py", "_compress_batch"): {"memory.compress"},
    ("services/summary_memory.py", "_extract_and_save_graph"):
        {"memory.graph"},
    ("services/web_summarizer_service.py", "summarize"): {"web.summary"},
    ("services/youtube_summarizer_service.py", "summarize"):
        {"youtube.summary"},
    ("services/youtube_summarizer_service.py", "summarize_transcript"):
        {"youtube.summary"},
    ("services/anticliche_worker.py", "_call_llm"): {"intel.background"},
    ("services/dream_worker.py", "_llm_once._worker_llm"):
        {"dream.consolidation"},
    ("services/dream_worker.py", "_deep_llm_once._worker_llm"):
        {"intel.history"},
    ("services/dream_worker.py", "_run_persona_traits_once._worker_llm"):
        {"intel.background"},
    ("services/lore_worker.py", "_run_generation._worker_llm"):
        {"intel.history"},
    ("services/lore_worker.py", "_dossier_llm._worker_llm"):
        {"lore.worker"},
    ("services/nostalgia_worker.py", "_llm_once._worker_llm"):
        {"nostalgia"},
    # LP-VOTING-POLICY-01: the single policy-planner text call.
    ("services/shop_vote_policy.py", "_call_policy_model"):
        {"shop.vote_policy"},
}

# Real call sites that are transports instead of semantic stages.
TRANSPORT_CALL_SITES = {
    ("services/llm_client.py", "generate"),
    ("services/llm_client.py", "generate_with_metadata"),
    ("services/tool_loop.py", "_finalize_from_evidence"),
    ("services/tool_loop.py", "chat_with_tools"),
    ("services/summary_llm_supervisor.py", "_primary_attempt"),
    # Image provider client, not a text LLM.
    ("services/image_generation.py", "_generate_image_verbose_inner"),
    ("services/image_generation.py", "generate_and_send"),
    ("services/meme_initiative.py", "_default_image"),
    # Generic old-client fallback inside worker wrappers: the task id is
    # resolved by the caller's generate_worker(task_id=...) path.
    ("services/dream_worker.py", "_worker_llm"),
    ("services/lore_worker.py", "_worker_llm"),
    ("services/nostalgia_worker.py", "_worker_llm"),
}


def _text_calls():
    """Yield (file_rel, qualified_function, method, lineno) for text calls."""
    for path in _SERVICES:
        rel = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        stack: list[str] = []

        def walk(node):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    stack.append(child.name)
                    walk(child)
                    stack.pop()
                else:
                    if isinstance(child, ast.Call):
                        func = child.func
                        name = (func.attr if isinstance(func, ast.Attribute)
                                else func.id if isinstance(func, ast.Name)
                                else "")
                        if name in _TEXT_METHODS:
                            yield rel, ".".join(stack) or "<module>", \
                                name, child.lineno
                    walk(child)

        yield from walk(tree)


def test_every_text_call_site_is_mapped_or_explicitly_transport():
    unmapped = []
    for file_rel, function, method, line in _text_calls():
        key = (file_rel, function)
        if key in CALL_SITE_TASKS or key in TRANSPORT_CALL_SITES:
            continue
        unmapped.append(f"{file_rel}:{line} {function} {method}")
    assert not unmapped, "неизвестные текстовые стадии: " + ", ".join(unmapped)


def test_every_task_has_a_runtime_consumer_and_vice_versa():
    task_ids = {task[0] for task in TEXT_TASKS}
    consumed = set()
    for tasks in CALL_SITE_TASKS.values():
        consumed.update(tasks)
    assert not (consumed - task_ids), \
        f"call site ссылается на неизвестные задачи: {consumed - task_ids}"
    assert not (task_ids - consumed), \
        f"у задач нет runtime consumer: {task_ids - consumed}"


def test_call_site_registry_points_at_real_functions_and_task_literals():
    trees = {}
    for path in _SERVICES:
        rel = path.relative_to(ROOT).as_posix()
        trees[rel] = (path.read_text(encoding="utf-8"), ast.parse(
            path.read_text(encoding="utf-8")))
    for (file_rel, qualified), tasks in CALL_SITE_TASKS.items():
        assert file_rel in trees, f"нет файла {file_rel}"
        source, tree = trees[file_rel]
        top = qualified.split(".")[0]
        names = {node.name for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        assert top in names, f"нет функции {qualified} в {file_rel}"
        for task_id in tasks:
            role_hint = {
                "intel.background": ('generate_worker("background"',
                                     '_worker_llm("background"'),
                "intel.history": ('generate_worker("history"',
                                  '_worker_llm("history"'),
                "intel.reflection": ('generate_worker("reflection"',),
            }.get(task_id, ())
            assert f'task_call_kwargs("{task_id}")' in source or \
                   f'task_id="{task_id}"' in source or \
                   f'"{task_id}"' in source or \
                   any(hint in source for hint in role_hint), \
                (file_rel, task_id)


def test_legacy_prefixes_are_unique_and_inheritance_is_acyclic():
    prefixes = [task[5] for task in TEXT_TASKS if task[5]]
    assert len(prefixes) == len(set(prefixes))
    by_id = {task[0]: task for task in TEXT_TASKS}
    for task in TEXT_TASKS:
        parent = task[6]
        seen = {task[0]}
        while parent:
            assert parent in by_id, f"{task[0]} → неизвестная {parent}"
            assert parent not in seen, f"цикл наследования: {task[0]}"
            seen.add(parent)
            parent = by_id[parent][6]
