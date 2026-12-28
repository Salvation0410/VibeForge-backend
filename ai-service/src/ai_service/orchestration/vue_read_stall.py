"""识别 Vue 生成和修复阶段的重复完整读取，不推断源码质量或全工程未变化。"""

from typing import Any
from pathlib import PurePosixPath

from ai_service.orchestration.vue_budget import is_complete_file_read
from ai_service.models.vue_context import file_content_fingerprint


def _read_identity(value):
    return str(PurePosixPath(value.replace("\\", "/"))) if isinstance(value, str) else value


def record_visible_read(loop, item, history):
    """读取前模型已见同份完整源码才判无效重读；补读单独计数，仍照常扣工具预算。"""
    progress = {**loop, "visible_files": dict(loop.get("visible_files", {}))}
    progress.setdefault("visible_repeat_total", 0)
    progress.setdefault("omitted_reread_count", 0)
    progress["visible_repeat_count"] = 0
    path = item.get("arguments", {}).get("relativeFilePath")
    if loop.get("initial_handoff_enabled") is True:
        # 首次生成的最终依赖投影使用保守文件身份；统计也用同一身份，旧修改/修复路径不变。
        from ai_service.models.vue_dependencies import dependency_identity

        normalize = dependency_identity
    else:
        normalize = _read_identity
    if isinstance(path, str):
        path = normalize(path)
    omitted_unchanged = False
    if is_complete_file_read(item):
        content = item["result"]["content"]
        visible = progress["visible_files"].get(path)
        if visible is not None and visible == file_content_fingerprint(content):
            progress["visible_repeat_count"] = loop.get("visible_repeat_count", 0) + 1
            progress["visible_repeat_total"] += 1
        else:
            # 优先查最近的相同全文，先排除写操作和内容不符的版本，避免逐项编码和计算指纹。
            match = next(
                (
                    old
                    for old in reversed(history)
                    if old.get("tool") == "file_read"
                    and old.get("result", {}).get("content") == content
                    and is_complete_file_read(old)
                    and normalize(old["arguments"]["relativeFilePath"]) == path
                ),
                None,
            )
            if match is not None:
                progress["omitted_reread_count"] += 1
                if loop.get("modify_batch_context_enabled") and loop.get("modify_visibility_known"):
                    # 历史命中只证明曾经读过。连续计数还要求该条记录是最近一次同路径操作。
                    latest = next(
                        old
                        for old in reversed(history)
                        if normalize(old.get("arguments", {}).get("relativeFilePath")) == path
                    )
                    omitted_unchanged = latest is match
    elif item.get("tool") in {"file_write", "file_modify", "file_delete"}:
        # 同批后续工具还使用先前模型消息；写入后不能继续把旧指纹视为有效。
        progress["visible_files"].pop(path, None)
    if loop.get("modify_batch_context_enabled"):
        progress["modify_omitted_read_streak"] = (
            loop.get("modify_omitted_read_streak", 0) + 1 if omitted_unchanged else 0
        )
    return progress


def read_repetition_stats(history: list[dict[str, Any]], prefix: str) -> dict[str, int]:
    """从完整审计历史计算阶段计数；仅返回数字，路径和源码不得进入诊断。"""
    repeated = 0
    total = 0
    seen: dict[str, str] = {}
    for item in history:
        if item.get("toolCallId", "").rpartition(":")[0] != prefix:
            continue
        result = item.get("result", {})
        path = item.get("arguments", {}).get("relativeFilePath")
        # 未知字段可能表示截断或失败；不能把部分源码及操作摘要用作相同内容证据。
        if not is_complete_file_read(item):
            seen.clear()
            repeated = 0
            continue
        content = result["content"]
        if path in seen and seen[path] == content:
            repeated += 1
            total += 1
        else:
            repeated = 0
        seen[path] = content
    return {"consecutive": repeated, "total": total}


def phase_has_successful_write(history: list[dict[str, Any]], prefix: str) -> bool:
    return any(
        item.get("toolCallId", "").rpartition(":")[0] == prefix
        and item.get("tool") in {"file_write", "file_modify"}
        and item.get("result", {}).get("ok") is True
        for item in history
    )


def repair_reads_stalled(history: list[dict[str, Any]], prefix: str) -> bool:
    """本阶段成功写入后，连续四次无新增读取信息才允许交回原验证。"""
    return phase_has_successful_write(history, prefix) and read_repetition_stats(history, prefix)["consecutive"] >= 4
