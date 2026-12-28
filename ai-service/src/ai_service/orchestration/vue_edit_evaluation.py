"""离线评估明确给定的目标文件，不从模型文字或读取列表推断用户意图。"""

from typing import Any

from ai_service.models.vue_context import is_complete_file_read


def unconfirmed_targets(
    expected: dict[str, str],
    history: list[dict[str, Any]],
    snapshot: dict[str, Any],
) -> list[str]:
    """返回缺少写入或内容证据的路径。成功写入只证明操作发生，仍须独立核验产物。"""
    covered: set[str] = set()
    for item in history:
        path = item.get("arguments", {}).get("relativeFilePath")
        if not isinstance(path, str) or path not in expected:
            continue
        result = item.get("result", {})
        if is_complete_file_read(item):
            if result["content"] == expected[path]:
                covered.add(path)
            else:
                covered.discard(path)
        elif result.get("ok") is True:
            if item["tool"] in {"file_modify", "file_write"}:
                covered.add(path)
            elif item["tool"] == "file_delete":
                covered.discard(path)

    # 快照缺席的目标仍要核对历史，不能因总快照截断就把其余路径判为已完成。
    for entry in snapshot.get("files", []):
        path = entry.get("path")
        content = entry.get("content")
        if path not in expected or entry.get("truncated") is not False or not isinstance(content, str):
            continue
        if content == expected[path]:
            covered.add(path)
        else:
            covered.discard(path)
    return [path for path in expected if path not in covered]
