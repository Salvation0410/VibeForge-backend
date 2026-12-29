"""隔离实验：仅接受完整匹配的中文逐文件字面替换请求，不猜测业务语义。"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from ai_service.models.tool_contract import validate_tool_arguments, validate_tool_result
from ai_service.orchestration.vue_target_evaluation import Target

_FILE = r"[A-Za-z0-9_-]+\.(?:vue|js|ts|css)"
_PATH = rf"src/(?:[A-Za-z0-9_-]+/)*{_FILE}"
_NUMBERED = re.compile(r"([A-Za-z0-9_-]*?)([0-9]+)(\.[a-z]+)")
_REQUEST = re.compile(
    rf"(?:先只读 *(?P<reference>{_PATH}) *，保持该文件不变。 *)?"
    rf"(?:请)?(?:把|将) *(?P<scope>{_PATH}(?: *、 *{_PATH})*)"
    rf"(?: *(?:到|至) *(?P<end>{_PATH}|{_FILE}))? *中的 *"
    r"「(?P<before>[^「」\r\n]{1,128})」 *全部(?:替换|改)为 *「(?P<after>[^「」\r\n]{1,128})」"
    r"(?:，其他内容保持不变)?。?(?:无需图片。?)?"
)


@dataclass(frozen=True)
class ExplicitEdit:
    paths: tuple[str, ...]
    before: str
    after: str


def _expand(start: str, end: str) -> tuple[str, ...]:
    """仅展开同目录、同前缀和同扩展名的连续编号，保留显式零填充。"""
    directory, name = start.rsplit("/", 1)
    if "/" in end:
        other, end = end.rsplit("/", 1)
        if other != directory:
            return ()
    left, right = _NUMBERED.fullmatch(name), _NUMBERED.fullmatch(end)
    if not left or not right or left[1] != right[1] or left[3] != right[3]:
        return ()
    if max(len(left[2]), len(right[2])) > 9:
        return ()
    low, high = int(left[2]), int(right[2])
    width = len(left[2]) if left[2].startswith("0") else 1
    if not 0 <= high - low < 48 or str(high).zfill(width) != right[2]:
        return ()
    return tuple(f"{directory}/{left[1]}{str(i).zfill(width)}{left[3]}" for i in range(low, high + 1))


def resolve_explicit_edit(prompt: str, artifact: dict[str, Any]) -> ExplicitEdit | None:
    """原文和 Spring 当前清单均须明确；任何例外、缺号或同名歧义都放弃推断。"""
    if (len(prompt) > 4096 or artifact.get("exists") is not True
            or artifact.get("codeGenType") != "VUE_PROJECT" or artifact.get("truncated") is not False):
        return None
    request = _REQUEST.fullmatch(prompt.strip())
    entries = artifact.get("entries")
    if not request or not isinstance(entries, list) or len(entries) > 200 or not all(
        isinstance(path, str) for path in entries
    ):
        return None
    before, after = request["before"], request["after"]
    if (not before.strip() or not after.strip() or before in after or after in before
            or any(len(value.encode("utf-16-le")) > 256 for value in (before, after))):
        return None
    paths = tuple(part.strip() for part in request["scope"].split("、"))
    if request["end"]:
        paths = _expand(paths[0], request["end"]) if len(paths) == 1 else ()
    reference = request["reference"]
    required = (*paths, reference) if reference else paths
    if not 1 <= len(paths) <= 48 or len(set(required)) != len(required):
        return None
    folded = [entry.casefold() for entry in entries]
    if any(len(path) > 256 or path not in entries or folded.count(path.casefold()) != 1 for path in required):
        return None
    return ExplicitEdit(paths, before, after)


async def capture_explicit_targets(
    edit: ExplicitEdit, invoke: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]],
) -> tuple[Target, ...]:
    """基线与预期摘要必须来自同一回包，禁止用修复后的文件重新定义基线。"""
    name = "vue_target_digests"
    arguments = validate_tool_arguments(name, {
        "codeGenType": "VUE_PROJECT", "paths": list(edit.paths),
        "replacement": {"before": edit.before, "after": edit.after},
    })
    files = validate_tool_result(name, await invoke(name, arguments))["files"]
    if tuple(item["path"] for item in files) != edit.paths or any("expectedSha256" not in item for item in files):
        raise ValueError("替换摘要缺失或与请求不符")
    return tuple(Target(item["path"], bytes.fromhex(item["sha256"]), bytes.fromhex(item["expectedSha256"]))
                 for item in files)
