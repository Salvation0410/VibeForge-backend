"""首次生成已完成计划后的有界交验；不缓存工具、不推断质量或源码原子性。"""

from ai_service.models.vue_context import file_content_fingerprint, is_complete_file_read
from ai_service.models.vue_dependencies import dependency_identity
from ai_service.orchestration.vue_budget import NEXT_REPAIR_TOOL_RESERVE


def record_initial_result(loop, item):
    """仅在新启用阶段保存私有计数；未知/变化/非读取重置，任何写操作失效旧可见性。"""
    if loop.get("initial_handoff_enabled") is not True:
        return loop
    result = {**loop, "initial_confirmed_files": list(loop.get("initial_confirmed_files", [])),
              "visible_files": dict(loop.get("visible_files", {})), "initial_visible_repeats": 0}
    tool = item.get("tool")
    path = item.get("arguments", {}).get("relativeFilePath")
    identity = dependency_identity(path)
    if tool in {"file_write", "file_modify", "file_delete"}:
        result["initial_confirmed_files"] = [p for p in result["initial_confirmed_files"]
                                             if dependency_identity(p) != identity]
        for visible in list(result["visible_files"]):
            if dependency_identity(visible) == identity:
                result["visible_files"].pop(visible)
        if tool != "file_delete" and item.get("result", {}).get("ok") is True and isinstance(path, str):
            result["initial_confirmed_files"].append(path)
    elif is_complete_file_read(item):
        visible = {dependency_identity(p): fingerprint for p, fingerprint in result["visible_files"].items()}
        if visible.get(identity) == file_content_fingerprint(item["result"]["content"]):
            result["initial_visible_repeats"] = loop.get("initial_visible_repeats", 0) + 1
    return result


def _initial_batch_ready(state, *, max_repairs):
    """共用首次候选资格：计划明确已写、图片就绪、整批结束且还有修复机会。"""
    loop = state["vue_loop"]
    count = state.get("repair_count")
    batch = loop.get("pending_tools", [])
    plan = loop.get("file_plan", [])
    confirmed = {dependency_identity(path) for path in loop.get("initial_confirmed_files", [])}
    return (loop.get("initial_handoff_enabled") is True
            and type(count) is int and 0 <= count < max_repairs
            and loop.get("successful_write") is True and loop.get("image_used") is True
            and bool(plan) and all(dependency_identity(path) in confirmed for path in plan)
            and bool(batch) and loop.get("tool_cursor", 0) == len(batch))


def initial_handoff_ready(state, *, max_repairs):
    """原有可见重读保护只认纯读整批，不把省略补读当重复停滞。"""
    loop = state["vue_loop"]
    return (_initial_batch_ready(state, max_repairs=max_repairs)
            and all(call.get("name") == "file_read" for call in loop["pending_tools"])
            and loop.get("initial_visible_repeats", 0) >= 4)


def initial_history_ready(state, *, max_repairs):
    """可选的首建循环保护。历史全文重复不证明模型仍能看到它，交验后仍要构建和审查。"""
    from ai_service.orchestration.vue_read_stall import read_repetition_stats

    loop = state["vue_loop"]
    if not _initial_batch_ready(state, max_repairs=max_repairs):
        return False
    if not all(call.get("name") == "file_read" for call in loop["pending_tools"]):
        return False
    # 复用当前阶段的完整审计记录，写入、未知结果或新版本都会打断连续计数。
    return read_repetition_stats(state["vue_tool_results"], loop["call_id_prefix"])["consecutive"] >= 12


def initial_reserve_ready(state, *, max_tools, max_repairs):
    """已写完才为下一次正式修复留工具；允许写入批次触发，但没有余额时不走预留。"""
    tool_count = state.get("tool_call_count")
    return (type(tool_count) is int and tool_count >= 0
            and 0 < max_tools - tool_count <= NEXT_REPAIR_TOOL_RESERVE
            and _initial_batch_ready(state, max_repairs=max_repairs))
