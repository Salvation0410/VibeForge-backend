"""隔离实验使用的精确文件目标，不能从工具历史或模型答复生成清单。"""

import re
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from ai_service.models.vue_context import is_complete_file_read
from ai_service.models.vue_repair import safe_repair_path

ReadFile = Callable[[str], Awaitable[dict[str, Any]]]
ReadDigests = Callable[[list[str]], Awaitable[dict[str, Any]]]


def _digest(content: str) -> bytes:
    return sha256(content.encode("utf-8")).digest()


async def _read(path: str, read: ReadFile) -> str | None:
    result = await read(path)
    if not isinstance(result, dict) or not is_complete_file_read({
        "tool": "file_read", "arguments": {"relativeFilePath": path}, "result": result,
    }):
        return None
    return result["content"]


@dataclass(frozen=True)
class Target:
    path: str
    baseline: bytes
    expected: bytes


async def _digests(
    paths: list[str], read: ReadFile | None, batch: ReadDigests | None,
) -> dict[str, bytes | None]:
    """只接受本轮请求的完整有序回包。批量失败不降级到可能过期的历史记录。"""
    if not paths:
        return {}
    if batch is None:
        if read is None:
            raise ValueError("缺少读取方式")
        result = {}
        for path in paths:
            content = await _read(path, read)
            result[path] = None if content is None else _digest(content)
        return result
    response = await batch(paths.copy())
    files = response.get("files") if isinstance(response, dict) else None
    if not isinstance(files, list) or len(files) != len(paths):
        raise ValueError("目标摘要不完整")
    result = {}
    for path, item in zip(paths, files, strict=True):
        if (not isinstance(item, dict) or item.get("path") != path
                or not isinstance(item.get("sha256"), str) or not re.fullmatch("[a-f0-9]{64}", item["sha256"])):
            raise ValueError("目标摘要与请求不匹配")
        result[path] = bytes.fromhex(item["sha256"])
    return result


async def capture_targets(
    manifest: Mapping[str, tuple[str, str]], read: ReadFile | None = None, *, batch: ReadDigests | None = None,
) -> tuple[Target, ...]:
    """夹具显式指定允许的原文和目标全文。先校验整个范围，再经网关确认真实起点。"""
    if len(manifest) > 48:
        raise ValueError("目标过多")
    entries = tuple(manifest.items())
    for path, (before, after) in entries:
        if not safe_repair_path(path) or not re.fullmatch(r"src/(?:[\w-]+/)*[\w-]+\.(?:js|ts|vue|css)", path, re.ASCII):
            raise ValueError("超出实验目录范围")
        if not all(isinstance(text, str) and len(text) <= 12000 for text in (before, after)):
            raise ValueError("目标过长")
    actuals = await _digests([path for path, _ in entries], read, batch)
    targets = []
    for path, (before, after) in entries:
        actual = actuals[path]
        if actual is None or actual not in (_digest(before), _digest(after)):
            raise ValueError("基线不完整或与夹具不符")
        targets.append(Target(path, actual, _digest(after)))
    return tuple(targets)


async def evaluate_targets(
    targets: tuple[Target, ...], snapshot: dict[str, Any], read: ReadFile | None = None,
    *, batch: ReadDigests | None = None,
) -> dict[str, str]:
    """仅复用当前候选的完整单文件。每个其余目标最多补读一次，不跨候选缓存。"""
    entries = snapshot.get("files", [])
    if not isinstance(entries, list) or len(entries) > 24:
        entries = []
    # 重复路径无法判断哪份内容有效，退回网关核对。
    valid = [item for item in entries if isinstance(item, dict) and isinstance(item.get("path"), str)]
    counts = Counter(item["path"] for item in valid)
    files = {
        item["path"]: item["content"] for item in valid
        if counts[item["path"]] == 1 and item.get("truncated") is False
        and isinstance(item.get("content"), str) and len(item["content"]) <= 12000
    }
    missing = [target.path for target in targets if target.path not in files]
    extra = await _digests(missing, read, batch)
    verdicts = {}
    for target in targets:
        path = target.path
        actual = _digest(files[path]) if path in files else extra[path]
        if actual is None:
            verdicts[path] = "unknown"
            continue
        if actual == target.expected:
            verdicts[path] = "already_met" if actual == target.baseline else "met"
        else:
            verdicts[path] = "unchanged" if actual == target.baseline else "diverged"
    return verdicts


def pending_edits(verdicts: Mapping[str, str]) -> list[str]:
    """只允许确实保持旧值的目标进入实验补改，不为缺证或意外变化猜测修复。"""
    if set(verdicts.values()) - {"met", "already_met", "unchanged"}:
        raise ValueError("目标未能核验或存在非预期变化")
    return [path for path, verdict in verdicts.items() if verdict == "unchanged"]


def completion_diagnostic(
    reviewer_passed: bool, targets: tuple[Target, ...], verdicts: Mapping[str, str],
) -> str:
    """实验旁路只输出固定原因。审查拒绝时不复用上一候选的核验结果。"""
    if not reviewer_passed:
        return "REVIEW_REJECTED"
    if not targets or len(targets) != len(verdicts) or {t.path for t in targets} != verdicts.keys():
        return "TARGET_UNVERIFIED"
    statuses = set(verdicts.values())
    if statuses - {"met", "already_met", "unchanged", "diverged"}:
        return "TARGET_UNVERIFIED"
    if "diverged" in statuses:
        return "TARGET_DIVERGED"
    return "TARGET_INCOMPLETE" if "unchanged" in statuses else "TARGET_COMPLETE"
