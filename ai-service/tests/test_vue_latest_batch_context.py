"""首次生成最新完整批次的消息投影回归；只使用注入客户端，不调用真实模型。"""

from copy import deepcopy
import json

import pytest

from ai_service.config import Settings
from ai_service.models.input_review import InputReviewError
from ai_service.models.vue_context import (
    HISTORY_MESSAGE_BYTES,
    _message_bytes,
    file_content_fingerprint,
    project_vue_context,
)
from ai_service.models.vue_dependencies import dependency_identity, record_dependency_sources
from test_openai_compatible import model_with_response
from test_vue_context import record
from test_vue_dependency_context import context_with, sources_for


def shared_bytes(payload):
    return _message_bytes({
        "toolResults": payload.get("toolResults", []),
        "vueDependencyContext": payload.get("vueDependencyContext", {}),
    })


def batch_context():
    # 双读取共约16KiB可同时容纳；旧策略先放11KiB数据模块，会挤掉批次首项App。
    app = "<template>" + "a" * 8000 + "</template>"
    child = "<template>" + "b" * 8000 + "</template>"
    data = 'export const data="' + "d" * 11000 + '";'
    history = [record(1, app, "src/App.vue"), record(2, child, "src/Card.vue")]
    ctx = context_with(sources_for([
        ("src/data.js", data), ("src/App.vue", app), ("src/Card.vue", child),
    ]), history)
    ctx["vueDependencyContext"]["latestBatchSize"] = 2
    return ctx


def test_two_latest_reads_precede_large_data_dependency_without_mutating_context():
    ctx = batch_context()
    before = deepcopy(ctx)
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["toolResults"] == ctx["toolResults"]
    assert result["vueDependencyContext"]["files"] == []
    assert result["vueDependencyContext"]["omittedFiles"] == ["src/data.js"]
    assert "latestBatchSize" not in result["vueDependencyContext"]
    assert shared_bytes(result) <= HISTORY_MESSAGE_BYTES
    assert ctx == before


@pytest.mark.parametrize("size", [None, 1, 0, 3, True, False, "2", 2.0],
                         ids=["missing", "one", "zero", "three", "true", "false", "string", "float"])
def test_missing_or_invalid_batch_size_falls_back_to_latest_one(size):
    ctx = batch_context()
    if size is None:
        ctx["vueDependencyContext"].pop("latestBatchSize")
    else:
        ctx["vueDependencyContext"]["latestBatchSize"] = size
    before = deepcopy(ctx)
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["toolResults"][-1] == ctx["toolResults"][-1]
    assert result["toolResults"][0]["result"]["contextOmitted"] is True
    assert [item["path"] for item in result["vueDependencyContext"]["files"]] == ["src/data.js"]
    assert "src/App.vue" in result["vueDependencyContext"]["omittedFiles"]
    assert "latestBatchSize" not in result["vueDependencyContext"]
    assert ctx == before


@pytest.mark.parametrize("limit", ["shared", "actual-input"])
def test_earlier_read_that_cannot_fit_is_omitted_whole(limit):
    # 分别触碰共享24KiB上限和独立fits上限，最新结果始终原样保留。
    earlier = "EARLIER_FULL_SOURCE_" + "x" * (11900 if limit == "shared" else 2000)
    latest = "LATEST_FULL_SOURCE_" + "y" * (11900 if limit == "shared" else 200)
    if limit == "shared":
        # 额外转义使两份合法有界源码合计超过24KiB。
        earlier = earlier.replace("x", '"')
    ctx = context_with(sources_for([("src/App.vue", earlier), ("src/Card.vue", latest)]), [
        record(1, earlier, "src/App.vue"), record(2, latest, "src/Card.vue"),
    ])
    ctx["vueDependencyContext"]["latestBatchSize"] = 2
    before = deepcopy(ctx)
    fits = (lambda _: True) if limit == "shared" else (lambda payload: shared_bytes(payload) <= 1200)
    result = project_vue_context(ctx, fits=fits)
    assert result["toolResults"][-1] == ctx["toolResults"][-1]
    assert result["toolResults"][0]["result"]["contextOmitted"] is True
    assert "content" not in result["toolResults"][0]["result"]
    assert "src/App.vue" in result["vueDependencyContext"]["omittedFiles"]
    assert all(item["path"] != "src/App.vue" for item in result["vueDependencyContext"]["files"])
    assert shared_bytes(result) <= HISTORY_MESSAGE_BYTES and fits(result)
    assert ctx == before


@pytest.mark.parametrize("headroom", [0, 24], ids=["exact-fit", "restored-history"])
@pytest.mark.parametrize("read_path,read_result,expected_omissions", [
    ("src/App.vue", {"content": "x" * 1000}, []),
    ("SRC/./App.vue", {"content": "x" * 1000}, []),
    ("src/App.vue", {"content": "z" * 1000}, ["src/App.vue"]),
    ("src/App.vue", {"content": "x" * 1000, "truncated": True}, ["src/App.vue"]),
])
def test_restored_history_drives_omission_list_within_budget(headroom, read_path, read_result, expected_omissions):
    earlier = record(1, "", read_path)
    earlier["result"] = read_result
    ctx = context_with(sources_for([("src/App.vue", "x" * 1000)]), [
        earlier, record(2, "最新", "src/Card.vue"),
    ])
    ctx["vueDependencyContext"]["latestBatchSize"] = 1
    before = deepcopy(ctx)
    expected = {"toolResults": ctx["toolResults"], "vueDependencyContext": {
        "version": 1, "files": [], "omittedFiles": expected_omissions,
    }}
    # 容量只够还原工具读取，放不下带额外元数据的依赖区全文。
    limit = shared_bytes(expected) + headroom
    result = project_vue_context(ctx, fits=lambda payload: shared_bytes(payload) <= limit)
    assert result["toolResults"] == expected["toolResults"]
    assert result["vueDependencyContext"] == expected["vueDependencyContext"]
    assert shared_bytes(result) <= limit
    assert ctx == before


def test_latest_result_still_fails_instead_of_being_truncated():
    ctx = context_with({}, [record(1, '"' * 12000, "src/App.vue")])
    ctx["vueDependencyContext"]["latestBatchSize"] = 2
    with pytest.raises(InputReviewError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        project_vue_context(ctx, fits=lambda _: True)


@pytest.mark.parametrize("later_tool,later_result", [
    ("file_modify", {"ok": True}),
    ("file_modify", {"ok": False}),
    ("file_write", {}),
    ("file_delete", {"ok": False}),
    ("file_read", {"content": "PARTIAL_ONLY", "truncated": True}),
    ("file_read", {"content": "UNKNOWN_ONLY", "ok": None}),
])
def test_latest_batch_never_revives_superseded_or_unknown_full_source(later_tool, later_result):
    old = "OLD_FULL_SOURCE_MUST_NOT_REVIVE"
    sources = sources_for([("src/App.vue", old)])
    sources = record_dependency_sources(sources, later_tool,
        {"relativeFilePath": "src/./App.vue"}, later_result, "later")
    history = [record(1, old, "src/App.vue"), {
        "toolCallId": "later", "tool": later_tool,
        "arguments": {"relativeFilePath": "src/./App.vue"}, "result": later_result,
    }, record(3, "LATEST", "src/Card.vue")]
    ctx = context_with(sources, history)
    ctx["vueDependencyContext"]["latestBatchSize"] = 2
    before = deepcopy(ctx)
    result = project_vue_context(ctx, fits=lambda _: True)
    assert old not in json.dumps(result)
    assert result["toolResults"][0]["result"]["contextOmitted"] is True
    assert result["vueDependencyContext"]["files"] == []
    assert result["toolResults"][-1] == history[-1]
    assert ctx == before


@pytest.mark.parametrize("alias", ["src/data.js", "src/./data.js", "SRC/Data.JS", "src\\data.js"])
def test_old_read_already_in_dependency_is_not_restored_even_through_alias(alias):
    content = "export const value=12;"
    ctx = context_with(sources_for([("src/data.js", content)]), [
        record(1, content, alias), record(2, "latest", "src/App.vue"),
    ])
    before = deepcopy(ctx)
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["vueDependencyContext"]["files"][0]["content"] == content
    assert result["toolResults"][0]["result"].get("contextOmitted") is True
    assert "content" not in result["toolResults"][0]["result"]
    assert result["toolResults"][-1] == ctx["toolResults"][-1]
    assert ctx == before


@pytest.mark.parametrize("history_path,history_content", [
    ("src/other.js", "export const value=12;"),
    ("SRC/Data.JS", "export const value=13;"),
])
def test_different_identity_or_different_content_is_not_deduplicated(history_path, history_content):
    # 第二项刻意构造不同版本的边界输入，验证去重同时比较身份和全文，不声称正常网关会产生它。
    ctx = context_with(sources_for([("src/data.js", "export const value=12;")]), [
        record(1, history_content, history_path), record(2, "latest", "src/App.vue"),
    ])
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["toolResults"][0] == ctx["toolResults"][0]
    assert result["vueDependencyContext"]["files"][0]["content"] == "export const value=12;"


@pytest.mark.parametrize("alias", ["src/data.js", "SRC/Data.JS", "src/./data.js"])
def test_latest_read_remains_original_and_alias_dependency_is_not_duplicated(alias):
    content = "export const value=12;"
    ctx = context_with(sources_for([("src/data.js", content)]), [record(1, content, alias)])
    ctx["vueDependencyContext"]["latestBatchSize"] = 2
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["toolResults"][-1] == ctx["toolResults"][-1]
    assert result["vueDependencyContext"]["files"] == []
    assert result["vueDependencyContext"]["omittedFiles"] == []


async def test_real_adapter_final_messages_obey_budget_and_expose_only_visible_full_sources():
    ctx = batch_context()
    before = deepcopy(ctx)
    model = model_with_response('{"content":"核对","toolCalls":[]}')
    model._settings = Settings(_env_file=None, internal_bearer_token="test",
        model_context_window_tokens=65536, generation_max_tokens=8000,
        model_context_overhead_tokens=4096, langsmith_tracing=False)
    turn = await model.generate("VUE_PROJECT", ctx)
    payload = json.loads(model._client.messages[1].content)
    assert payload["toolResults"] == ctx["toolResults"]
    assert "latestBatchSize" not in payload["vueDependencyContext"]
    assert "sources" not in payload["vueDependencyContext"]
    assert shared_bytes(payload) <= HISTORY_MESSAGE_BYTES
    model._check_budget(model._client.messages, generation=True)
    expected = {dependency_identity(item["arguments"]["relativeFilePath"]):
                file_content_fingerprint(item["result"]["content"]) for item in ctx["toolResults"]}
    assert turn.vue_visible_files == expected
    assert dependency_identity("src/data.js") not in turn.vue_visible_files
    assert ctx == before


async def test_real_adapter_restores_history_at_exact_input_budget_without_conflicting_marker():
    earlier = "<template>" + "a" * 1200 + "</template>"
    ctx = context_with(sources_for([("src/App.vue", earlier)]), [
        record(1, earlier, "src/App.vue"), record(2, "最新", "src/Card.vue"),
    ])
    ctx["vueDependencyContext"]["latestBatchSize"] = 1
    model = model_with_response('{"content":"核对","toolCalls":[]}')
    model._settings = Settings(_env_file=None, internal_bearer_token="test",
        model_context_window_tokens=65536, generation_max_tokens=8000,
        model_context_overhead_tokens=4096, langsmith_tracing=False)
    await model.generate("VUE_PROJECT", ctx)
    dependency_messages = deepcopy(model._client.messages)
    expected = json.loads(dependency_messages[1].content)
    assert expected["vueDependencyContext"]["files"][0]["content"] == earlier
    expected["vueDependencyContext"] = {"version": 1, "files": [], "omittedFiles": []}
    expected["toolResults"] = ctx["toolResults"]
    # 窗口只够发送无矛盾标记的真实消息；依赖区形式本身仍超过该预算。
    expected_bytes = len(json.dumps([
        {"role": dependency_messages[0].type, "content": dependency_messages[0].content},
        {"role": dependency_messages[1].type, "content": json.dumps(expected, ensure_ascii=False)},
    ], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    model._settings = model._settings.model_copy(update={
        "model_context_window_tokens": expected_bytes + model._settings.generation_max_tokens
            + model._settings.model_context_overhead_tokens,
    })
    with pytest.raises(InputReviewError, match="INPUT_CONTEXT_BUDGET_EXCEEDED"):
        model._check_budget(dependency_messages, generation=True)
    turn = await model.generate("VUE_PROJECT", ctx)
    assert json.loads(model._client.messages[1].content) == expected
    assert turn.vue_visible_files["src/app.vue"] == file_content_fingerprint(earlier)
    assert shared_bytes(expected) <= HISTORY_MESSAGE_BYTES
    model._check_budget(model._client.messages, generation=True)


async def test_real_adapter_input_budget_omits_whole_earlier_read_and_visibility():
    earlier = "<template>EARLIER_SOURCE_" + "a" * 8000 + "</template>"
    latest = "<template>LATEST_SOURCE_" + "b" * 400 + "</template>"
    ctx = context_with(sources_for([("src/App.vue", earlier), ("src/Card.vue", latest)]), [
        record(1, earlier, "src/App.vue"), record(2, latest, "src/Card.vue"),
    ])
    ctx["vueDependencyContext"]["latestBatchSize"] = 2
    before = deepcopy(ctx)
    model = model_with_response('{"content":"核对","toolCalls":[]}')
    model._settings = Settings(_env_file=None, internal_bearer_token="test",
        model_context_window_tokens=65536, generation_max_tokens=8000,
        model_context_overhead_tokens=4096, langsmith_tracing=False)

    # 先用注入客户端取得真实完整消息大小，再收紧实际输入上限，避免绑定可变系统提示的固定字节数。
    await model.generate("VUE_PROJECT", ctx)
    full_messages = deepcopy(model._client.messages)
    full_payload = json.loads(full_messages[1].content)
    assert full_payload["toolResults"] == ctx["toolResults"]
    assert shared_bytes(full_payload) < HISTORY_MESSAGE_BYTES
    input_bytes = len(json.dumps([
        {"role": message.type, "content": message.content} for message in full_messages
    ], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    model._settings = model._settings.model_copy(update={
        "model_context_window_tokens": input_bytes - len(earlier.encode("utf-8")) // 2
            + model._settings.generation_max_tokens + model._settings.model_context_overhead_tokens,
    })
    with pytest.raises(InputReviewError, match="INPUT_CONTEXT_BUDGET_EXCEEDED"):
        model._check_budget(full_messages, generation=True)

    turn = await model.generate("VUE_PROJECT", ctx)
    payload = json.loads(model._client.messages[1].content)
    assert payload["toolResults"][0]["result"]["contextOmitted"] is True
    assert "content" not in payload["toolResults"][0]["result"]
    assert payload["toolResults"][-1] == ctx["toolResults"][-1]
    assert payload["vueDependencyContext"]["files"] == []
    assert payload["vueDependencyContext"]["omittedFiles"] == ["src/App.vue"]
    assert "latestBatchSize" not in payload["vueDependencyContext"]
    assert "EARLIER_SOURCE_" not in model._client.messages[1].content
    assert shared_bytes(payload) < HISTORY_MESSAGE_BYTES
    model._check_budget(model._client.messages, generation=True)
    assert turn.vue_visible_files == {
        dependency_identity("src/Card.vue"): file_content_fingerprint(latest),
    }
    assert ctx == before


@pytest.mark.parametrize("exists", [True, False])
def test_no_sources_context_keeps_original_history_projection(exists):
    # 首次专用sources缺席时不引入批次策略；是否首次由调用方决定。
    ctx = {"currentArtifact": {"exists": exists}, "toolResults": [
        record(1, "old", "src/App.vue"), record(2, "latest", "src/Card.vue"),
    ]}
    before = deepcopy(ctx)
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["toolResults"] == ctx["toolResults"]
    assert "vueDependencyContext" not in result and "vueDependencyPolicy" not in result
    assert ctx == before


@pytest.mark.parametrize("pending,batch,expected", [([], 2, True), (["src/Next.vue"], 2, False), ([], None, False)])
def test_first_build_retains_two_recent_complete_reads_only_after_plan_is_written(pending, batch, expected):
    data = "d" * 12000
    latest = "a" * 8000
    recent = [("src/First.vue", "b" * 7200), ("src/Second.vue", "c" * 7200)]
    # 最近批次含一次工具摘要和最新大文件；早一批的两项可一起放入，角色优先的大数据文件会挤掉两项。
    meta = {"toolCallId": "3", "tool": "file_list", "arguments": {}, "result": {"files": []}}
    history = [record(1, recent[0][1], recent[0][0]), record(2, recent[1][1], recent[1][0]),
               meta, record(4, latest, "src/App.vue")]
    sources = sources_for([("src/data.js", data), *recent, ("src/App.vue", latest)])
    ctx = context_with(sources, history)
    ctx["vueGeneration"] = {"filePlan": ["src/App.vue", "src/Next.vue"], "pendingFiles": pending}
    if batch is not None:
        ctx["vueDependencyContext"]["latestBatchSize"] = batch
    before = deepcopy(ctx)
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["toolResults"][-1] == history[-1]
    assert all((result["toolResults"][i] == history[i]) is expected for i in (0, 1))
    assert all((path not in result["vueDependencyContext"]["omittedFiles"]) is expected for path, _ in recent)
    assert shared_bytes(result) <= HISTORY_MESSAGE_BYTES
    assert ctx == before


def test_recent_priority_ignores_invalidated_and_out_of_window_reads():
    old = "OLD-" * 1750
    stale = "STALE-" * 1200
    latest = "a" * 8000
    meta = {"toolCallId": "list", "tool": "file_list", "arguments": {}, "result": {"files": []}}
    history = [record(1, old, "src/Old.vue"), record(2, stale, "src/Stale.vue"), *[deepcopy(meta) for _ in range(4)],
               {"toolCallId": "delete", "tool": "file_delete", "arguments": {"relativeFilePath": "SRC/./Stale.vue"}, "result": {"ok": False}},
               record(8, latest, "src/App.vue")]
    ctx = context_with(sources_for([("src/data.js", "d" * 12000)]), history)
    ctx["vueGeneration"] = {"filePlan": ["src/App.vue"], "pendingFiles": []}
    ctx["vueDependencyContext"]["latestBatchSize"] = 1
    result = project_vue_context(ctx, fits=lambda _: True)
    assert result["toolResults"][0]["result"]["contextOmitted"] is True
    assert stale not in json.dumps(result)
    assert result["toolResults"][-1] == history[-1]
