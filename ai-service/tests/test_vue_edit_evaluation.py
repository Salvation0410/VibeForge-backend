"""复现已有项目在预留额度处交验，隔离模型和 Spring 的不确定性。"""
import json
import logging
from hashlib import sha256

import pytest

from ai_service.api.schemas import GenerationRequest
from ai_service.models.base import ModelTurn, ToolCall
from ai_service.orchestration import vue_tool_loop
from ai_service.orchestration.nodes import verification
from ai_service.orchestration.vue_edit_evaluation import unconfirmed_targets
from ai_service.orchestration.vue_explicit_edit import capture_explicit_targets, resolve_explicit_edit
from ai_service.orchestration.vue_target_evaluation import completion_diagnostic, evaluate_targets, pending_edits
from conftest import FakeModel, FakeToolGateway, MemoryCheckpoint
from test_vue_subgraph import make_workflow


@pytest.mark.parametrize("size, dependency, guard", [
    (26, False, False), (34, False, False), (35, False, False), (36, False, False),
    (36, True, False), (36, True, True), (34, False, True), (45, False, True),
])
async def test_explicit_target_evidence_at_reserve(settings, caplog, monkeypatch, size, dependency, guard):
    await replay(settings, caplog, monkeypatch, size, dependency, guard)


@pytest.mark.parametrize("reserve, extra_reads, checkpoints", [
    (12, 0, [(68, 10), (70, 8), (72, 6), (76, 2)]),
    (4, 0, [(68, 10), (74, 4), (76, 2), (78, 0)]),
    (12, 4, [(68, 10), (72, 8), (76, 6), (78, 4)]),
    (4, 4, [(68, 10), (76, 6), (78, 4), (80, 2)]),
])
async def test_repair_reserve_with_fixed_first_candidate(settings, caplog, monkeypatch,
                                                         reserve, extra_reads, checkpoints):
    # 固定首轮 30 读 38 写。两组分别模拟直接补写和前四家先补读，均不扩大总预算。
    await replay(settings, caplog, monkeypatch, 48, False, True, reserve, extra_reads, checkpoints)


async def replay(settings, caplog, monkeypatch, size, dependency, guard,
                 reserve=None, extra_reads=0, checkpoints=None):
    paths = [f"src/branches/b{i:02}.js" for i in range(1, size + 1)]
    files = dict.fromkeys(paths, "active: true")

    expected = dict.fromkeys(paths, "active: false")
    observations = []
    pending = []

    prompt = (("先只读 src/App.vue，保持该文件不变。" if dependency else "")
              + f"把 src/branches/b01.js 到 b{size}.js 中的「active: true」全部替换为「active: false」。无需图片。")
    targets = ()
    batches = []

    async def digests(name, arguments):
        assert name == "vue_target_digests"
        batches.append(arguments["paths"])
        evidence = []
        for path in arguments["paths"]:
            content = files[path]
            item = {"path": path, "sha256": sha256(content.encode()).hexdigest()}
            if edit := arguments.get("replacement"):
                projected = content.replace(edit["before"], edit["after"])
                item["expectedSha256"] = sha256(projected.encode()).hexdigest()
            evidence.append(item)
        return {"files": evidence}

    async def batch(names):
        return await digests("vue_target_digests", {"paths": names})

    if guard:
        # 仅在隔离回放内接入核验，原审查 PASS 后再让未完成项沿普通修复路径处理。
        diagnostics = verification._with_diagnostics

        def check_after_review(state, stage, update, passed, *args, **kwargs):
            outcome = diagnostics(state, stage, update, passed, *args, **kwargs)
            if stage == "quality_review" and passed:
                if pending:
                    feedback = pending[:6] if reserve else pending
                    return {**outcome, "quality_passed": False, "repair_feedback": ", ".join(feedback)}
            return outcome

        monkeypatch.setattr(verification, "_with_diagnostics", check_after_review)

    class SequentialModel(FakeModel):
        async def repair(self, artifact, context):
            assert "repairWork" not in context
            remaining = context["qualityReview"]["repairFeedback"].split(", ")
            if reserve:
                # 反馈在本阶段内保持不变，列出的六家完成后主动交验。
                remaining = [p for p in remaining if files[p] != expected[p]]
                if not remaining:
                    return ModelTurn("完成")
            else:
                assert remaining == [p for p in paths if files[p] != expected[p]]
            pending = remaining[:2]
            needs_read = not reserve or pending[0] in paths[38:38 + extra_reads]
            if needs_read and context["toolResults"][-1]["tool"] == "file_modify":
                return ModelTurn("补读", tool_calls=[
                    ToolCall("file_read", {"relativeFilePath": path}) for path in pending
                ])
            return ModelTurn("补改", tool_calls=[
                ToolCall("file_modify", {"relativeFilePath": path, "oldContent": "active: true",
                                         "newContent": "active: false"}) for path in pending
            ])

        async def review(self, artifact, context):
            # 在真实模型投影之前观察可信工具历史，不把历史源码重新塞给审查模型。
            history = context["toolResults"]
            observations.append((len(history), unconfirmed_targets(expected, history, json.loads(artifact))))
            passed = await super().review(artifact, context)
            if guard and passed:
                assert targets
                verdicts = await evaluate_targets(targets, json.loads(artifact), batch=batch)
                pending[:] = pending_edits(verdicts)
                assert completion_diagnostic(passed, targets, verdicts) == (
                    "TARGET_INCOMPLETE" if pending else "TARGET_COMPLETE"
                )
                if reserve and len(observations) == 1:
                    monkeypatch.setattr(vue_tool_loop, "NEXT_REPAIR_TOOL_RESERVE", reserve)
            return passed

        async def generate(self, branch, context):
            count = len(context["toolResults"])
            # 先读一个无须写入的依赖，让最后一批从 67 跨到 69。
            if dependency and not count:
                return ModelTurn("核对依赖", tool_calls=[ToolCall("file_read", {"relativeFilePath": "src/App.vue"})])
            count -= int(dependency)
            if reserve and count >= 60:
                return ModelTurn("批量修改", tool_calls=[
                    ToolCall("file_modify", {"relativeFilePath": p, "oldContent": "active: true",
                                             "newContent": "active: false"}) for p in paths[count - 30:count - 28]
                ])
            if count == 2 * size:
                return ModelTurn("完成")
            path = paths[count // 2]
            return ModelTurn("盘点", tool_calls=[
                ToolCall("file_read", {"relativeFilePath": path}),
                ToolCall("file_modify", {"relativeFilePath": path, "oldContent": "active: true",
                                         "newContent": "active: false"}),
            ])

    class Gateway(FakeToolGateway):
        async def invoke(self, name, arguments, **kwargs):
            nonlocal targets
            result = await super().invoke(name, arguments, **kwargs)
            if guard and name == "artifact_context":
                # 原文与真实上下文返回时确定基线，不使用下方独立验收用的 expected。
                edit = resolve_explicit_edit(prompt, result)
                assert edit is not None and not targets
                targets = await capture_explicit_targets(edit, digests)
            if name == "file_read":
                return {"ok": True, "content": files.get(arguments["relativeFilePath"], "<template/>")}
            if name == "file_modify":
                path = arguments["relativeFilePath"]
                assert files[path] == arguments["oldContent"]
                files[path] = arguments["newContent"]
                return {"ok": True}
            if name == "vue_source_snapshot":
                result.update(truncated=True, eligibleFileCount=size, includedFileCount=24,
                              omittedFileCount=size - 24, files=[
                    {"path": p, "content": files[p], "truncated": False} for p in paths[:24]
                ])
            return result

    caplog.set_level(logging.INFO)
    # 保留历史对照，避免与正式入口的核验叠加。
    cfg = settings.model_copy(update={"vue_max_tool_calls": 80, "max_repair_attempts": 3,
                                      "vue_explicit_edit_enabled": False})
    gateway = Gateway(artifact_context={"exists": True, "codeGenType": "VUE_PROJECT",
                                        "entries": ["src/App.vue", *paths], "truncated": False})
    model = SequentialModel(reviews=[True] * 4)
    events = await make_workflow(cfg, model, MemoryCheckpoint(), gateway).run(GenerationRequest(
        appId="42", requestId="inventory", codeGenType="VUE_PROJECT",
        prompt=prompt,
    ))
    if reserve:
        assert [(count, len(missing)) for count, missing in observations] == checkpoints
        assert sum(c["name"] == "project_build" for c in gateway.calls) == len(checkpoints)
        assert sum(files[p] != expected[p] for p in paths) == checkpoints[-1][1]
        if files == expected:
            assert events[-1].type == "completed"
        else:
            assert not any(event.type == "completed" for event in events)
            assert events[-1].error.code == "QUALITY_REVIEW_FAILED"
        return
    # 只固定首次交验时的证据，不要求未来的工作流继续误报成功。
    assert observations[0] == (min(68, size * 2) + int(dependency), paths[34:])
    assert events[-1].type in {"completed", "failed"}
    assert ("reason=NEXT_REPAIR_RESERVE" in caplog.text) == (size >= 34)
    if guard and size == 45:
        assert [len(missing) for _, missing in observations] == [11, 9, 7, 5]
        assert batches == [paths] + [paths[24:]] * 4
        assert events[-1].type == "failed"
        assert events[-1].error.code == "QUALITY_REVIEW_FAILED"
        assert all(event.type != "completed" for event in events)
        return
    if guard and size > 34:
        assert batches == [paths, paths[24:], paths[24:]]
        assert observations[1] == (73, [])
        assert events[-1].type == "completed"
        assert events[-1].data["repairCount"] == 1
        assert files == expected
        assert sum(c["name"] == "project_build" for c in gateway.calls) == 2
        assert sum(n == "review" for n, _ in model.calls) == 2
        return
    assert [p for p in paths if files[p] != expected[p]] == observations[0][1]
    assert sum(c["name"] == "project_build" for c in gateway.calls) == 1
    assert sum(n == "review" for n, _ in model.calls) == 1


def test_evidence_is_per_target_and_latest_complete_content_wins():
    target = "src/a.js"
    expected = {target: "新 新", "src/b.js": "原值", "src/c.js": "新"}
    snapshot = {"truncated": True, "files": [
        {"path": "src/c.js", "truncated": True, "content": "新"},
        {"path": "src/b.js", "truncated": False, "content": "原值"},
    ]}

    def entry(tool, path=target, **result):
        return {"tool": tool, "arguments": {"relativeFilePath": path}, "result": result}

    # 非目标依赖、无关写入、失败和结果不明都不能抵消未完成目标。
    history = [entry("file_read", "src/App.vue", content="依赖"),
               entry("file_write", "src/d.js", ok=True), entry("file_write", ok=False), entry("file_modify")]
    assert unconfirmed_targets({}, history, snapshot) == []
    assert unconfirmed_targets(expected, history, snapshot) == [target, "src/c.js"]
    # 一次成功替换可覆盖多处，已满足目标不需要再写。
    history += [entry("file_modify", ok=True), entry("file_read", "src/c.js", content="新")]
    assert not unconfirmed_targets(expected, history, snapshot)
    history.append(entry("file_read", content="新 旧"))
    assert unconfirmed_targets(expected, history, snapshot) == [target]
    history += [entry("file_write", ok=True), entry("file_delete", ok=True)]
    assert unconfirmed_targets(expected, history, snapshot) == [target]
    history.append(entry("file_write", ok=True))
    snapshot["files"].append({"path": target, "truncated": False, "content": "旧 旧"})
    assert unconfirmed_targets(expected, history, snapshot) == [target]
