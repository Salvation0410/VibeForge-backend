"""从验证节点核对审查范围投影；固定响应不证明模型的语义判断。"""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from ai_service.models.openai_compatible import OpenAICompatibleModel
from ai_service.models.quality_review import ReviewerRole
from ai_service.models.structured_edit import StructuredEditIntent
from ai_service.orchestration.nodes.verification import create_verification_nodes


class ReviewClient:
    """仅捕获真实适配器组装的消息，不连接供应商或其他服务。"""

    def __init__(self):
        self.payloads = []

    async def ainvoke(self, messages, **options):
        self.payloads.append(json.loads(messages[1].content))
        content = {"verdict": "PASS", "issues": []}
        for role in ReviewerRole:
            if f'reviewer 必须固定为 "{role.value}"' in messages[0].content:
                content = {"reviewer": role.value, "summary": "离线占位响应", "issues": []}
                break
        return SimpleNamespace(content=json.dumps(content, ensure_ascii=False),
                               response_metadata={}, usage_metadata={})


async def run_review_node(context, *, multi):
    """只替换外部依赖，保留验证节点、多审查分发及消息适配路径。"""
    model = OpenAICompatibleModel.__new__(OpenAICompatibleModel)
    model._client = ReviewClient()
    snapshot = {
        "files": [{"path": "src/App.vue", "content": "<template>当前候选</template>",
                   "truncated": False}],
        "eligibleFileCount": 1, "includedFileCount": 1, "omittedFileCount": 0,
        "truncated": False,
    }
    tool_calls = []

    async def invoke_tool(*args, **kwargs):
        assert args[2] == "vue_source_snapshot"
        tool_calls.append(args[2])
        return deepcopy(snapshot)

    workflow = SimpleNamespace(
        model=model,
        settings=SimpleNamespace(multi_agent_review_enabled=multi,
                                 multi_agent_review_timeout_seconds=5),
        _raise_if_cancelled=lambda thread_id: None,
        _invoke_tool=invoke_tool,
    )
    state = {
        "app_id": "scope-app", "request_id": "scope-request", "prompt": context["prompt"],
        "code_gen_type": "VUE_PROJECT", "context": context,
        "artifact": "STALE_ARTIFACT", "validation": {"valid": True},
        "build": {"built": True}, "repair_count": 0, "tool_call_count": 0,
    }
    original = deepcopy(state)
    nodes = create_verification_nodes(workflow, None, "scope-thread", {})
    result = await nodes["quality_review"](state)
    assert result["quality_passed"] is True
    assert tool_calls == ["vue_source_snapshot"]
    assert state == original
    assert len(model._client.payloads) == (3 if multi else 1)
    for payload in model._client.payloads:
        assert json.loads(payload["artifact"]) == snapshot
    return model._client.payloads


@pytest.mark.parametrize("multi", [False, True], ids=["single", "multi"])
@pytest.mark.parametrize("prepared", [False, True], ids=["without-preparation", "prepared"])
@pytest.mark.parametrize("long_history", [False, True], ids=["short-history", "bounded-history"])
async def test_review_node_preserves_scope_and_bounded_sources(multi, prepared, long_history):
    history = ([{"role": "user", "content": f"需求{i}:" + "😀" * 600} for i in range(8)]
               if long_history else [{"role": "user", "content": "保留搜索和订单明细"}])
    intent = StructuredEditIntent(version="1", selector="body > main:nth-of-type(1) > h1:nth-of-type(1)",
                                  property="color", value="#ff0000")
    context = {
        "prompt": intent.canonical_prompt(),
        "currentArtifact": {"exists": True, "entries": ["src/App.vue"],
                            "artifact": "修改前基线"},
        "editIntent": intent.model_dump(),
        "conversation": [*history, {"role": "assistant", "content": "STALE_ASSISTANT"}],
        "metadata": {"initialPrompt": "初" * (2100 if long_history else 2),
                     "ignored": "STALE_METADATA"},
        "imageAssets": [{"url": "https://example.test/keep.png"}],
        "imageUsagePolicy": "optional",
        "toolResults": [{"toolCallId": "old-read", "tool": "file_read",
                         "arguments": {"relativeFilePath": "src/App.vue"},
                         "result": {"content": "STALE_TOOL_SOURCE"}}],
        "planningFeedback": "STALE_PLAN", "vueFormatFeedback": "STALE_FORMAT",
        "qualityReview": {"repairFeedback": "STALE_REVIEW"},
        "artifact": "STALE_ARTIFACT", "futureField": "STALE_EXTENSION",
        "validation": {"valid": False}, "build": {"built": False},
    }
    if prepared:
        context["generationPreparation"] = {"version": "1", "brief": None, "skills": []}
    original = deepcopy(context)
    payloads = await run_review_node(context, multi=multi)
    # 显式给出 UTF-16 预期，不用被测投影生成期望，避免同错同过。
    expected_history = ([{"role": "user", "content": f"需求{i}:" + "😀" * 498}
                         for i in range(2, 8)] if long_history else history)
    for payload in payloads:
        for key in ("prompt", "editIntent", "currentArtifact", "imageAssets", "imageUsagePolicy"):
            assert payload[key] == original[key]
        assert payload["conversation"] == expected_history
        assert payload["initialPrompt"] == "初" * (2000 if long_history else 2)
        assert payload["codeGenType"] == "VUE_PROJECT"
        assert payload["validation"] == {"valid": True}
        assert payload["build"] == {"built": True}
        assert ("generationPreparation" in payload) is prepared
        if prepared:
            assert payload["generationPreparation"] == original["generationPreparation"]
        assert set(payload) == {
            "prompt", "codeGenType", "currentArtifact", "editIntent", "imageAssets",
            "imageUsagePolicy", "conversation", "initialPrompt", "validation", "build", "artifact",
        } | ({"generationPreparation"} if prepared else set())
        assert "STALE_" not in json.dumps(payload)
    assert context == original


@pytest.mark.parametrize("multi", [False, True], ids=["single", "multi"])
async def test_review_node_accepts_sparse_legacy_context(multi):
    payloads = await run_review_node({"prompt": "保留原页面"}, multi=multi)
    for payload in payloads:
        assert payload["prompt"] == "保留原页面"
        assert payload["conversation"] == []
        assert payload["initialPrompt"] == ""
        assert set(payload) == {
            "prompt", "codeGenType", "conversation", "initialPrompt", "validation", "build", "artifact",
        }
