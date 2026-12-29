"""目标证据必须来自明确夹具和本轮产物，不接受模型的完成声明。"""

import asyncio

import pytest

from ai_service.orchestration.vue_target_evaluation import capture_targets, completion_diagnostic, evaluate_targets, pending_edits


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


async def test_batch_reuses_only_current_snapshot_and_rechecks_after_repair():
    from hashlib import sha256

    paths = [f"src/b{i}.js" for i in range(36)]
    files = dict.fromkeys(paths, "旧")
    requests = []

    async def batch(names):
        requests.append(names)
        return {"files": [{"path": p, "sha256": sha256(files[p].encode()).hexdigest()} for p in names]}

    targets = await capture_targets(dict.fromkeys(paths, ("旧", "新")), batch=batch)
    files.update(dict.fromkeys(paths[:34], "新"))
    snapshot = {"files": [{"path": p, "content": "新", "truncated": False} for p in paths[:20]]}
    assert pending_edits(await evaluate_targets(targets, snapshot, batch=batch)) == paths[34:]
    files.update(dict.fromkeys(paths[34:], "新"))
    assert not pending_edits(await evaluate_targets(targets, snapshot, batch=batch))
    assert requests == [paths, paths[20:], paths[20:]]
    assert await capture_targets({}, batch=batch) == ()
    assert len(requests) == 3


@pytest.mark.parametrize("invalid", ["missing", "reordered", "duplicate", "malformed", "cancelled"])
async def test_batch_does_not_accept_partial_or_ambiguous_evidence(invalid):
    from hashlib import sha256

    async def batch(paths):
        items = [{"path": p, "sha256": sha256(b"a").hexdigest()} for p in paths]
        if invalid == "cancelled":
            raise asyncio.CancelledError
        if invalid == "missing":
            items.pop()
        if invalid == "reordered":
            items.reverse()
        if invalid == "duplicate":
            items[1] = items[0]
        if invalid == "malformed":
            items[0]["sha256"] = "?"
        return {"files": items}

    with pytest.raises(asyncio.CancelledError if invalid == "cancelled" else ValueError):
        await capture_targets(dict.fromkeys(["src/a.js", "src/b.js"], ("a", "b")), batch=batch)


async def test_completion_reason_keeps_reviewer_rejection_and_requires_full_evidence():
    async def read(path):
        return {"content": "旧"}

    path = "src/a.js"
    targets = await capture_targets({path: ("旧", "新")}, read)
    assert completion_diagnostic(False, targets, {path: "unchanged"}) == "REVIEW_REJECTED"
    assert completion_diagnostic(True, (), {}) == "TARGET_UNVERIFIED"
    for verdicts in ({}, {"src/b.js": "met"}, {path: "unknown"}, {path: "unexpected"}):
        assert completion_diagnostic(True, targets, verdicts) == "TARGET_UNVERIFIED"
    assert completion_diagnostic(True, targets, {path: "diverged"}) == "TARGET_DIVERGED"
    assert completion_diagnostic(True, targets, {path: "already_met"}) == "TARGET_COMPLETE"
