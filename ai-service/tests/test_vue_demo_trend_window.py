"""核对趋势时间口径提示进入实际模型消息；固定响应不证明语义审查。"""

import json

import pytest

from ai_service.prompts import generation, review
from test_vue_quantity_evidence import MODES, capture


@pytest.mark.parametrize("mode", MODES)
async def test_vue_demo_trend_window_reaches_actual_messages(mode):
    files = [
        {"path": "src/App.vue", "content": "<script setup>const today = new Date()</script>"},
        {"path": "src/orders.js", "content": "export const orders = [{ date: '2024-06-12' }]"},
    ]
    artifact = json.dumps({"files": files, "truncated": False})
    context = {
        "codeGenType": "VUE_PROJECT", "prompt": "使用固定历史数据，明确按真实当前日统计近七天",
        "currentArtifact": {"exists": mode != "generate_initial"}, "build": {"built": True},
    }
    paths = [f["path"] for f in files]
    if mode in {"select", "patch"}:
        context["repairPatch"] = {"stage": mode, "readFiles": paths, "allowedFiles": paths}
    if mode == "repair_work":
        context["repairWork"] = {"issueIndex": 0, "files": paths}
    if mode == "patch":
        context["toolResults"] = [
            {"toolCallId": str(i), "tool": "file_read", "arguments": {"relativeFilePath": f["path"]},
             "result": {"content": f["content"]}} for i, f in enumerate(files)
        ]
    system, payload = await capture(mode, context, artifact)
    assert system.count("Vue 模拟趋势时间口径") == 1
    assert system.count(generation.VUE_DEMO_TREND_WINDOW) == 1
    for fragment in ("实际渲染", "演示基准日", "真实当前日", "保留历史数据", "合法零值", "未授权", "证据不足"):
        assert fragment in generation.VUE_DEMO_TREND_WINDOW
    assert payload["prompt"] == context["prompt"]


def test_compact_quality_repair_retains_date_semantics_without_extending_build_repair():
    compact = review.ordinary_vue_repair_system_prompt(build_failed=False, compact_quality=True)
    assert "演示基准日" in compact and "允许零值" in compact and "修复范围" in compact
    assert "演示基准日" not in review.ordinary_vue_repair_system_prompt(build_failed=True)


@pytest.mark.parametrize("kind", ["HTML", "MULTI_FILE"])
@pytest.mark.parametrize("mode", ["generate_initial", "repair", "review"])
async def test_vue_demo_trend_window_does_not_change_static_prompts(kind, mode):
    system, _ = await capture(mode, {"codeGenType": kind, "prompt": "保留历史数据"}, "静态产物")
    assert "演示基准日" not in system and "Vue 模拟趋势时间口径" not in system
