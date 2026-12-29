"""用户明确范围与实际文件清单共同决定目标。"""

import asyncio
from hashlib import sha256

import pytest

from ai_service.models.tool_contract import ToolContractValidationError
from ai_service.orchestration.vue_explicit_edit import (
    ExplicitEdit, capture_explicit_targets, resolve_explicit_edit,
)
from ai_service.orchestration.vue_target_evaluation import evaluate_targets, pending_edits


def artifact(*paths):
    return {"exists": True, "codeGenType": "VUE_PROJECT", "entries": list(paths), "truncated": False}


def prompt(scope):
    return f"请把 {scope} 中的「原价」全部替换为「售价」，其他内容保持不变。"


def test_range_with_reference_and_non_target_source():
    paths = tuple(f"src/store/b{i:02}.js" for i in range(1, 37))
    text = "先只读 src/App.vue，保持该文件不变。" + prompt("src/store/b01.js 到 b36.js") + "无需图片。"
    current = artifact("src/App.vue", "src/store/util.js", *reversed(paths))
    assert resolve_explicit_edit(text, current) == ExplicitEdit(paths, "原价", "售价")
    assert resolve_explicit_edit(text, artifact(*paths)) is None
    assert resolve_explicit_edit(text.replace("src/App.vue", paths[0]), current) is None


@pytest.mark.parametrize("scope,paths", [
    ("src/a.js", ["src/a.js"]),
    ("src/a.js、src/b.vue", ["src/a.js", "src/b.vue"]),
    ("src/a9.ts 至 src/a10.ts", ["src/a9.ts", "src/a10.ts"]),
    ("src/01.css到02.css", ["src/01.css", "src/02.css"]),
    ("src/a1.js到a48.js", [f"src/a{i}.js" for i in range(1, 49)]),
])
def test_explicit_ranges_and_lists(scope, paths):
    assert resolve_explicit_edit(prompt(scope), artifact(*paths)).paths == tuple(paths)


@pytest.mark.parametrize("scope", [
    "src/a01.js 到 a03.js", "src/a01.js 到 a2.js", "src/a02.js 至 a01.js",
    "src/a01.js 到 src/other/a02.js", "src/a01.js到b02.js", "src/a01.js至a02.ts",
    "src/a01.js、src/a01.js", "src/a01.js、src/a02.js至a02.js", "src/a01.js至a49.js",
    "src/../a01.js", "所有商品页面", "src/*.js", "除了 src/a01.js 的其他文件",
])
def test_ambiguous_scope_is_not_a_partial_edit(scope):
    current = artifact("src/a01.js", "src/a02.js", "src/b02.js", "src/other/a02.js", "src/a02.ts")
    assert resolve_explicit_edit(prompt(scope), current) is None


@pytest.mark.parametrize("text", [
    "不要" + prompt("src/a.js"), prompt("src/a.js") + "库存页除外。",
    prompt("src/a.js") + "再把按钮改成蓝色。", "只读 src/a.js 看看。",
    "把 src/a.js 中的「原价」全部替换为「原价标签」。", "把 src/a.js 中的「 」全部改为「新」。",
    "把 src/a.js 中的「原价」全部替换为「" + "价" * 129 + "」。",
])
def test_extra_intent_or_unverifiable_replacement_is_not_guessed(text):
    assert resolve_explicit_edit(text, artifact("src/a.js")) is None


@pytest.mark.parametrize("changes", [
    {"exists": False}, {"codeGenType": "HTML"}, {"truncated": True}, {"truncated": None},
    {"entries": ["src/a.js", "src/A.js"]}, {"entries": ["src/a.js", None]},
])
def test_incomplete_or_ambiguous_listing(changes):
    assert resolve_explicit_edit(prompt("src/a.js"), artifact("src/a.js") | changes) is None


async def test_target_evidence_is_independent_of_generated_text():
    paths = ["src/a.js", "src/b.js"]
    edit = resolve_explicit_edit(prompt("、".join(paths)), artifact(*paths))
    old, new = "原价 原价", "售价 售价"

    async def invoke(name, arguments):
        assert name == "vue_target_digests"
        assert arguments == {"codeGenType": "VUE_PROJECT", "paths": paths,
                             "replacement": {"before": "原价", "after": "售价"}}
        return {"files": [{"path": path, "sha256": sha256(value.encode()).hexdigest(),
                           "expectedSha256": sha256(new.encode()).hexdigest()}
                          for path, value in zip(paths, (old, new), strict=True)]}

    targets = await capture_explicit_targets(edit, invoke)
    snapshot = {"files": [{"path": path, "content": value, "truncated": False}
                          for path, value in zip(paths, (old, new), strict=True)]}
    verdicts = await evaluate_targets(targets, snapshot)
    assert verdicts == {paths[0]: "unchanged", paths[1]: "already_met"}
    assert pending_edits(verdicts) == paths[:1]
    snapshot["files"][0]["content"] = "售价 原价"
    with pytest.raises(ValueError):
        pending_edits(await evaluate_targets(targets, snapshot))
    snapshot["files"][0]["content"] = new
    assert pending_edits(await evaluate_targets(targets, snapshot)) == []


@pytest.mark.parametrize("mode", ["cancel", "missing", "invalid", "path"])
async def test_bad_projection_never_becomes_a_success(mode):
    async def invoke(name, arguments):
        if mode == "cancel":
            raise asyncio.CancelledError
        item = {"path": "src/b.js" if mode == "path" else "src/a.js", "sha256": "a" * 64}
        if mode != "missing":
            item["expectedSha256"] = "b" * 64 if mode != "invalid" else "!"
        return {"files": [item]}

    expected = {"cancel": asyncio.CancelledError, "invalid": ToolContractValidationError}.get(mode, ValueError)
    with pytest.raises(expected):
        await capture_explicit_targets(ExplicitEdit(("src/a.js",), "旧", "新"), invoke)
