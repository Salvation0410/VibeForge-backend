"""已有Vue普通修改写入前的有界纠偏与交验资格，不宣告修改成功。"""

from ai_service.orchestration.vue_budget import NEXT_REPAIR_TOOL_RESERVE, is_complete_file_read
from ai_service.orchestration.vue_read_stall import phase_has_successful_write


MODIFY_READ_FEEDBACK = (
    "本阶段反复读取未变化的源码，部分依赖可能因预算未同时显示。请缩小工作集，利用当前完整结果完成最小有效修改，"
    "确实缺少必要依赖时才读取新文件；不要为确认重复读取，也不要制造无效写入。完成后交回构建与审查。"
)


def existing_edit_prewrite_action(state, loop, *, enabled, max_tools, max_repairs):
    """仅在完整成功纯读批次结束后判断，旧状态不推断尚有正式修复机会。"""
    count = state.get("repair_count")
    if (not enabled or state["context"].get("currentArtifact", {}).get("exists") is not True
            or type(count) is not int or not 0 <= count < max_repairs
            or loop.get("successful_write", False)
            or phase_has_successful_write(state["vue_tool_results"], loop["call_id_prefix"])):
        return None
    batch = loop["pending_tools"]
    if (not batch or loop["tool_cursor"] != len(batch)
            or not all(call["name"] == "file_read" for call in batch)
            or not loop["image_used"]
            or any(path not in loop["written_files"] for path in loop["file_plan"])):
        return None
    results = state["vue_tool_results"][-len(batch):]
    if len(results) != len(batch) or not all(is_complete_file_read(item) for item in results):
        return None
    # 省略补读、新文件同样消耗额度；不依赖重复可见性也能为后续修复保留机会。
    if max_tools - state.get("tool_call_count", 0) <= NEXT_REPAIR_TOOL_RESERVE:
        return "reserve"
    if loop.get("modify_omitted_batches", 0) >= 2:
        return "omitted_limit" if loop.get("modify_prewrite_warning", False) else "omitted_warn"
    if loop.get("visible_repeat_count", 0) < 4:
        return None
    if not loop.get("modify_prewrite_warning", False):
        return "warn"
    if loop.get("visible_repeat_total", 0) - loop.get("modify_prewrite_warning_visible_total", 0) >= 4:
        return "repeat"
    return None
