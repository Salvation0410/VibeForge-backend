"""目标证据必须来自明确夹具和本轮产物，不接受模型的完成声明。"""

import asyncio

import pytest

from ai_service.orchestration.vue_target_evaluation import capture_targets, evaluate_targets, pending_edits


async def test_exact_evidence_uses_current_content_and_only_reads_missing_targets():
    paths = [f"src/b{i}.js" for i in range(5)]
    before, after = "旧 旧", "新 新"
    files = dict.fromkeys(paths, before)
    files[paths[1]] = after
    reads = []

    async def read(path):
        reads.append(path)
        return {"content": files[path]}

    targets = await capture_targets(dict.fromkeys(paths, (before, after)), read)
    assert reads == paths
    reads.clear()
    files[paths[0]] = after
    files[paths[3]] = "新 旧"
    snapshot = {"truncated": True, "files": [
        {"path": paths[0], "content": after, "truncated": False},
        {"path": paths[2], "content": after, "truncated": True},
        {"path": "src/App.vue", "content": before, "truncated": False},
    ]}

    async def candidate(path):
        if path == paths[4]:
            return {"content": after, "truncated": True}
        return await read(path)

    assert await evaluate_targets(targets, snapshot, candidate) == dict(zip(
        paths, ["met", "already_met", "unchanged", "diverged", "unknown"], strict=True))
    assert reads == paths[1:4]
    # 下一候选必须重新核对，包括原本已经满足的文件。
    files[paths[1]] = before
    assert (await evaluate_targets(targets, {}, read))[paths[1]] == "diverged"
    assert await evaluate_targets((), snapshot, read) == {}


async def test_invalid_scope_fails_before_first_read():
    async def unexpected(path):
        pytest.fail("范围未确认时不能发起读取")

    for manifest in [
        dict.fromkeys([f"src/b{i}.js" for i in range(49)], ("a", "b")),
        {"src/a.js": ("a", "b"), "src/../b.js": ("a", "b")},
        {"src/a.js": ("a", "b" * 12001)},
    ]:
        with pytest.raises(ValueError):
            await capture_targets(manifest, unexpected)


@pytest.mark.parametrize("result", [{"content": "其他"}, {"content": "旧", "ok": False},
                                    {"content": "旧", "truncated": True}, {}])
async def test_untrusted_baseline_is_not_an_edit(result):
    async def read(path):
        return result

    with pytest.raises(ValueError):
        await capture_targets({"src/a.js": ("旧", "新")}, read)


async def test_cancellation_propagates_and_retry_rechecks_earlier_files():
    files = {"src/a.js": "旧", "src/b.js": "旧"}

    async def read(path):
        return {"content": files[path]}

    targets = await capture_targets(dict.fromkeys(files, ("旧", "新")), read)

    async def interrupted(path):
        if path == "src/b.js":
            raise asyncio.CancelledError
        return await read(path)

    with pytest.raises(asyncio.CancelledError):
        await evaluate_targets(targets, {}, interrupted)
    files["src/a.js"] = "新"
    assert await evaluate_targets(targets, {}, read) == {"src/a.js": "met", "src/b.js": "unchanged"}


async def test_conflicting_snapshot_cannot_mask_an_omission():
    async def read(path):
        return {"content": "旧"}

    targets = await capture_targets({"src/a.js": ("旧", "新")}, read)
    snapshot = {"files": [{"path": "src/a.js", "content": value, "truncated": False}
                          for value in ("旧", "新")]}
    assert pending_edits(await evaluate_targets(targets, snapshot, read)) == ["src/a.js"]


def test_pending_edits_never_promotes_unknown_or_incorrect_writes():
    assert pending_edits({"src/a.js": "met", "src/b.js": "already_met"}) == []
    for verdict in ("unknown", "diverged", "other"):
        with pytest.raises(ValueError):
            pending_edits({"src/a.js": "unchanged", "src/b.js": verdict})
