"""首次 Vue 生成的完整依赖源码工作集；不作为审计历史、权限或语义证明。"""

from copy import deepcopy
from pathlib import PurePosixPath
from typing import overload
import re
import posixpath

from ai_service.models.vue_context import is_complete_file_read

MAX_FILES = 24
MAX_CHARS = 60000


def dependency_path(path):
    """只接受源目录的有限文本文件，拒绝路径归一化掩盖的穿越。"""
    return (isinstance(path, str) and len(path) <= 180 and path.startswith("src/")
            and bool(re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", path))
            and all(part not in {".", ".."} for part in path.split("/"))
            and PurePosixPath(path).suffix in {".vue", ".js", ".mjs", ".ts"})


@overload
def dependency_identity(path: str) -> str: ...


@overload
def dependency_identity(path: object) -> str | None: ...


def dependency_identity(path: object) -> str | None:
    """仅供保守失效比较，不授予别名读取权限；大小写折叠可能多失效但不保留旧证据。"""
    if not isinstance(path, str):
        return None
    # Windows普通路径段的尾点/空格可指向同一文件；点段先归一化，避免把父目录误作普通尾点。
    normalized = posixpath.normpath(path.replace("\\", "/"))
    return "/".join(part.rstrip(". ") for part in normalized.split("/")).casefold()


def _complete(content):
    return (isinstance(content, str) and len(content) <= 12000
            and len(content.encode("utf-8", errors="surrogatepass")) <= 48000)


def record_dependency_sources(sources, tool, arguments, result, tool_call_id):
    """明确成功的完整源码才替换证据；修改/删除/不明结果保守失效，不猜片段全文。"""
    updated = deepcopy(sources)
    path = arguments.get("relativeFilePath")
    if tool not in {"file_read", "file_write", "file_modify", "file_delete"}:
        return updated
    # Spring会规范化点段，Windows也接受反斜杠；先使等价旧路径失效，再决定是否收录新证据。
    identity = dependency_identity(path)
    for known in list(updated):
        if dependency_identity(known) == identity:
            updated.pop(known)
    if not dependency_path(path):
        return updated
    content = None
    if tool == "file_write" and result.get("ok") is True:
        content = arguments.get("content")
    elif tool == "file_read" and is_complete_file_read({"tool": tool, "arguments": arguments, "result": result}):
        content = result.get("content")
    if _complete(content):
        updated[path] = {"content": content, "origin": tool, "toolCallId": tool_call_id}
    # 完整文件级淘汰；不把部分源码假装成当前契约。更新路径移到末尾，恢复按持久字典顺序接续。
    while len(updated) > MAX_FILES or sum(len(item["content"]) for item in updated.values()) > MAX_CHARS:
        updated.pop(next(iter(updated)))
    return updated


def _role(path):
    if path in {"src/main.js", "src/main.ts"}:
        return 5
    if path == "src/App.vue":
        return 4
    if path.startswith(("src/views/", "src/pages/")) and path.endswith(".vue"):
        return 3
    if path.startswith("src/") and path.endswith(".vue"):
        return 2
    if dependency_path(path):
        return 1
    return 0


def ordered_pending_files(paths):
    """有限角色排序只提供写入建议，不承诺识别完整模块依赖图。"""
    return sorted(paths, key=_role)


def dependency_candidates(sources):
    """数据模块优先、同类近期优先；入口仅作最后候选，避免挤掉消费者依赖。"""
    return sorted(reversed(list(sources)), key=lambda path: (
        0 if dependency_path(path) and not path.endswith(".vue") and _role(path) < 5 else _role(path)))
