"""固定第 76 次调用后的末轮选择，使用真实主图和可观察的模拟工程。"""

from hashlib import sha256

import pytest

from ai_service.api.schemas import GenerationRequest
from ai_service.models.base import ModelTurn, ToolCall
from conftest import FakeModel, FakeToolGateway, MemoryCheckpoint
from test_vue_subgraph import make_workflow


@pytest.mark.parametrize("mode,expected,counts", [
    ("finish", "completed", [68, 72, 74, 77]),
    ("stop", "VUE_TARGET_INCOMPLETE", [68, 72, 74, 76]),
    ("diverged", "VUE_TARGET_DIVERGED", [68]),
    ("unverified", "VUE_TARGET_UNVERIFIED", [68]),
    ("bad_baseline", "VUE_TARGET_UNVERIFIED", []),
    ("reject", "QUALITY_REVIEW_FAILED", [68]),
    ("disabled", "completed", [68]),
])
async def test_final_repair_only_spends_reserve_on_outstanding_targets(settings, mode, expected, counts):
    paths = [f"src/branches/b{i:02}.js" for i in range(1, 49)]
    files = dict.fromkeys(paths, "旧")
    reviews = []

    def write(i):
        return ToolCall("file_modify", {"relativeFilePath": paths[i], "oldContent": "旧", "newContent": "新"})

    def read(i):
        return ToolCall("file_read", {"relativeFilePath": paths[i]})

    class Model(FakeModel):
        async def generate(self, branch, context):
            n = len(context["toolResults"])
            if n == 68 and mode == "reject":
                return ModelTurn("交验")
            if n < 52:
                return ModelTurn("核对", tool_calls=[read(n // 2), write(n // 2)])
            return ModelTurn("修改", tool_calls=[write(n - 26), write(n - 25)])

        async def repair(self, artifact, context):
            assert "explicit_targets" not in context and "pending_targets" not in context
            n = len(context["toolResults"])
            actions = {68: [read(42), read(43)], 70: [write(42), write(43)],
                       72: [read(44), write(44)], 74: [write(45), write(46)]}
            if n == 76 and mode == "finish":
                assert context["qualityReview"]["repairFeedback"].endswith(paths[47])
                assert paths[45] not in context["qualityReview"]["repairFeedback"]
                return ModelTurn("补最后一家", tool_calls=[write(47)])
            return ModelTurn("完成") if n >= 76 else ModelTurn("补改", tool_calls=actions[n])

        async def review(self, artifact, context):
            assert "explicit_targets" not in context
            reviews.append(len(context["toolResults"]))
            return mode != "reject"

    class Gateway(FakeToolGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            if name == "vue_target_digests":
                if mode == "bad_baseline" or (mode == "unverified" and "replacement" not in arguments):
                    return {"files": []}
                items = []
                for path in arguments["paths"]:
                    item = {"path": path, "sha256": sha256(files[path].encode()).hexdigest()}
                    if "replacement" in arguments:
                        item["expectedSha256"] = sha256("新".encode()).hexdigest()
                    items.append(item)
                return {"files": items}
            if name == "file_modify":
                files[arguments["relativeFilePath"]] = "异常" if mode == "diverged" else "新"
                return {"ok": True}
            if name == "file_read":
                return {"ok": True, "content": files[arguments["relativeFilePath"]]}
            if name == "vue_source_snapshot":
                result.update(truncated=True, eligibleFileCount=48, includedFileCount=24, omittedFileCount=24,
                              files=[{"path": p, "content": files[p], "truncated": False} for p in paths[:24]])
            return result

    cfg = settings.model_copy(update={"vue_explicit_edit_enabled": mode != "disabled",
                                      "vue_max_tool_calls": 80, "max_repair_attempts": 0 if mode == "reject" else 3})
    gateway = Gateway(artifact_context={"exists": True, "codeGenType": "VUE_PROJECT",
                                        "entries": paths, "truncated": False})
    events = await make_workflow(cfg, Model(), MemoryCheckpoint(), gateway).run(GenerationRequest(
        appId="42", requestId="last", codeGenType="VUE_PROJECT",
        prompt="把 src/branches/b01.js 到 b48.js 中的「旧」全部替换为「新」。无需图片。",
    ))
    assert reviews == counts
    assert sum(c["name"] == "project_build" for c in gateway.calls) == len(counts)
    assert "expectedSha256" not in str(events)
    digests = [c for c in gateway.calls if c["name"] == "vue_target_digests"]
    if mode == "disabled":
        assert not digests
    else:
        assert len(digests) == 1 + (0 if mode == "reject" else len(counts))
        assert all(c["arguments"]["paths"] == paths[24:] for c in digests[1:])
    if expected == "completed":
        assert events[-1].type == "completed"
        assert list(files.values()).count("新") == (42 if mode == "disabled" else 48)
    else:
        assert events[-1].error.code == expected
        assert all(e.type != "completed" for e in events)


async def test_guard_reuses_serialized_baseline_and_propagates_cancellation(settings):
    import json
    from ai_service.orchestration.cancellation import GenerationCancelled
    from ai_service.orchestration.vue_target_guard import prepare_targets, verify_targets

    path = "src/a.js"
    state = {"app_id": "42", "request_id": "resume", "code_gen_type": "VUE_PROJECT",
             "prompt": "把 src/a.js 中的「旧」全部替换为「新」。"}

    class Gateway(FakeToolGateway):
        async def invoke(self, name, arguments, **kwargs):
            if "replacement" not in arguments:
                raise GenerationCancelled()
            return {"files": [{"path": path, "sha256": sha256("旧".encode()).hexdigest(),
                               "expectedSha256": sha256("新".encode()).hexdigest()}]}

    cfg = settings.model_copy(update={"vue_explicit_edit_enabled": True})
    workflow = make_workflow(cfg, FakeModel(), MemoryCheckpoint(), Gateway())
    current = {"exists": True, "codeGenType": "VUE_PROJECT", "entries": [path], "truncated": False}
    assert not await prepare_targets(workflow, state, "t", {**current, "exists": False})
    baseline = await prepare_targets(workflow, state, "t", current)
    restored = json.loads(json.dumps({**state, **baseline}))
    passed = {"quality_passed": True}
    snapshot = {"files": [{"path": path, "content": "旧", "truncated": False}]}
    result = await verify_targets(workflow, restored, "t", snapshot, passed)
    assert not result["quality_passed"] and result["pending_targets"] == [path]
    with pytest.raises(GenerationCancelled):
        await verify_targets(workflow, restored, "t", {}, passed)
