"""Vue 工具预算的有界计数与完整读取资格，不推断源码质量。"""

import logging
import re
from typing import Any

from ai_service.models.input_review import InputContextBudgetError
from ai_service.models.vue_context import VueContextBudgetError
from ai_service.models.vue_context import is_complete_file_read as is_complete_file_read


def log_vue_projection_rejection(logger: logging.Logger, exc: VueContextBudgetError | InputContextBudgetError,
                                 *, request_id: str, node: str, tool_count: int) -> None:
    """最终模型调用失败才关联请求，日志字段不取自模型消息或供应商响应。"""
    projected = isinstance(exc, VueContextBudgetError)
    # Spring 的 UUID 原样保留；拒绝换行和游离字段进入单行诊断。
    log_id = request_id if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id) else "UNAVAILABLE"
    logger.warning(
        "Vue context budget rejected request_id=%s node=%s stage=%s reason=%s tool_count=%d "
        "history_bytes=%s history_limit=%s input_bytes=%s input_limit=%s",
        log_id, node, exc.stage if projected else "MODEL_REQUEST", exc.reason if projected else "MODEL_INPUT",
        tool_count, exc.history_bytes if projected else None, exc.history_limit if projected else None,
        exc.input_bytes, exc.input_limit,
    )


REPAIR_READ_BATCH_LIMIT = 3
REPAIR_TOOL_RESERVE = 4
NEXT_REPAIR_TOOL_RESERVE = 12


def budget_counts(history: list[dict[str, Any]], prefix: str) -> dict[str, int]:
    """只返回计数；调用参数、路径和结果正文不得进入诊断日志。"""
    counts = {key: 0 for key in ("read_count", "write_count", "other_count",
                               "phase_tool_count", "phase_read_count", "phase_write_count", "phase_other_count")}
    for item in history:
        tool = item.get("tool")
        kind = "read" if tool == "file_read" else (
            "write" if tool in {"file_write", "file_modify"} else "other"
        )
        counts[f"{kind}_count"] += 1
        if item.get("toolCallId", "").rpartition(":")[0] == prefix:
            counts["phase_tool_count"] += 1
            counts[f"phase_{kind}_count"] += 1
    return counts
