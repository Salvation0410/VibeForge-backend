"""模型工作上下文必须有限，且不能修改持久化历史或伪造完整文件。"""

from copy import deepcopy

import pytest

from ai_service.models.input_review import InputReviewError
from ai_service.models.vue_context import project_vue_context


def record(index, content, path=None, tool="file_read"):
    return {"toolCallId": str(index), "tool": tool,
            "arguments": {"relativeFilePath": path or f"src/{index}.vue"},
            "result": {"content": content} if tool == "file_read" else {"ok": True}}


def test_projection_keeps_recent_whole_files_and_original_history():
    context = {"prompt": "保留全部功能", "toolResults": [record(i, "中" * 3000) for i in range(8)]}
    original = deepcopy(context)
    result = project_vue_context(context, fits=lambda _: True)
    assert context == original
    assert result["prompt"] == context["prompt"]
    assert len(result["toolResults"]) == 8
    assert result["toolResults"][-1] == context["toolResults"][-1]
    assert result["toolResults"][0]["result"]["contextOmitted"] is True
    assert "content" not in result["toolResults"][0]["result"]


def test_old_read_is_invalidated_by_successful_write_but_not_failed_write():
    for success in (True, False):
        write = record(2, "", path="src/App.vue", tool="file_modify")
        write["result"]["ok"] = success
        result = project_vue_context({"toolResults": [record(1, "old", path="src/App.vue"), write]}, fits=lambda _: True)
        first = result["toolResults"][0]["result"]
        assert first.get("contextOmitted", False) is success
        if success:
            assert first["reason"] == "superseded"
        else:
            assert first["content"] == "old"


def test_actual_message_budget_controls_selection():
    result = project_vue_context({"toolResults": [record(i, "x" * 500) for i in range(5)]},
                                 fits=lambda ctx: sum("content" in t["result"] for t in ctx["toolResults"]) <= 1)
    assert result["toolResults"][-1]["result"]["content"] == "x" * 500
    assert all(t["result"].get("contextOmitted") for t in result["toolResults"][:-1])


def test_latest_result_cannot_be_silently_truncated():
    with pytest.raises(InputReviewError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        project_vue_context({"toolResults": [record(1, "中" * 20000)]}, fits=lambda _: True)


def test_summary_overflow_fails_without_claiming_user_prompt_is_long():
    with pytest.raises(InputReviewError) as error:
        project_vue_context({"toolResults": [record(1, "small")]}, fits=lambda _: False)
    assert error.value.code == "VUE_CONTEXT_BUDGET_EXCEEDED"
    assert "工具" in error.value.user_message


@pytest.mark.parametrize("batch", [1, 2])
def test_existing_edit_keeps_related_reads_above_base_limit_only_when_input_fits(batch):
    from ai_service.models.vue_context import HISTORY_MESSAGE_BYTES, _message_bytes, visible_file_fingerprints

    history = [record(1, "甲" * 4800), record(2, "乙" * 4800)]
    context = {"toolResults": history, "_modifyLatestBatchSize": batch}
    original = deepcopy(context)
    full = project_vue_context(context, fits=lambda _: True)
    assert HISTORY_MESSAGE_BYTES < _message_bytes(full["toolResults"]) <= 32 * 1024
    assert full["toolResults"] == history
    assert len(visible_file_fingerprints(full)) == 2
    limited = project_vue_context(context, fits=lambda p: _message_bytes(p["toolResults"]) <= 24000)
    assert limited["toolResults"][0]["result"]["contextOmitted"]
    assert limited["toolResults"][-1] == history[-1]
    assert context == original
    assert project_vue_context({"toolResults": history}, fits=lambda _: True)["toolResults"] == limited["toolResults"]


def test_edit_read_extension_keeps_mandatory_limit_and_skips_incomplete_sources():
    from ai_service.models.vue_context import VueContextBudgetError

    context = {"_modifyLatestBatchSize": 2, "toolResults": [record(1, "甲" * 4800), record(2, "乙" * 4800)]}
    for index in (0, 1):
        partial = deepcopy(context)
        partial["toolResults"][index]["result"]["truncated"] = True
        assert project_vue_context(partial, fits=lambda _: True)["toolResults"][0]["result"]["contextOmitted"]
    context["toolResults"][-1] = record(2, "乙" * 9000)
    with pytest.raises(VueContextBudgetError) as error:
        project_vue_context(context, fits=lambda _: True)
    assert error.value.history_limit == 24 * 1024

def test_edit_related_read_limit_includes_json_escaping_and_rejects_one_extra_byte():
    from ai_service.models.vue_context import EDIT_READ_HISTORY_BYTES, _message_bytes

    history = [record(1, "甲" * 5300), record(2, '"' * 4000)]
    history[0]["result"]["content"] += "x" * (EDIT_READ_HISTORY_BYTES - _message_bytes(history))
    assert _message_bytes(history) == 32 * 1024
    context = {"toolResults": history, "_modifyLatestBatchSize": 2}
    assert project_vue_context(context, fits=lambda _: True)["toolResults"] == history
    history[0]["result"]["content"] += "x"
    projected = project_vue_context(context, fits=lambda _: True)
    assert projected["toolResults"][0]["result"]["contextOmitted"]
    assert projected["toolResults"][1] == history[1]

@pytest.mark.parametrize("window,expected", [(65536, 1), (98304, 2)])
def test_edit_related_reads_respect_final_generation_message_budget(settings, window, expected):
    from ai_service.models.openai_compatible import OpenAICompatibleModel

    model = OpenAICompatibleModel(settings.model_copy(update={
        "model_api_key": "offline", "model_context_window_tokens": window,
        "generation_max_tokens": 40960, "model_context_overhead_tokens": 4096,
    }))
    history = [record(1, "甲" * 4800), record(2, "乙" * 4800)]
    for batch in (1, 2, 0, True, None, 3):
        visible = {}
        context = {"toolResults": history, "_modifyLatestBatchSize": batch}
        messages = model._vue_messages("修改", context, generation=True, visibility=visible)
        assert len(visible) == (expected if type(batch) is int and batch in (1, 2) else 1)
        assert "src/2.vue" in visible
        assert "_modifyLatestBatchSize" not in messages[-1].content
