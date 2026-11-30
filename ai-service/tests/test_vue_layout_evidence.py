"""离线检查真实适配器的最终消息；不验证 CSS 几何或模型的布局判断质量。"""

from copy import deepcopy
import json

import pytest

from ai_service.models.quality_review import ReviewerRole
from ai_service.models.structured_edit import StructuredEditIntent
from test_openai_compatible import model_with_response


TABLE = '''<template><section class="panel"><header class="panel-head">订单列表</header>
<div class="table-scroll"><table><caption class="sr-only">订单明细</caption>
<tbody><tr><td>需要横向滚动才能完整读取的长内容</td></tr></tbody></table></div></section></template>
<style scoped>
.table-scroll { overflow-x: auto; max-width: 100%; }
table { min-width: 900px; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0;
  margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
</style>'''
APP = '''<script setup>import OrderTable from './components/OrderTable.vue'</script>
<template><main><h1>订单看板</h1><OrderTable /></main></template>'''
MAIN = "import { createApp } from 'vue'; import App from './App.vue'; import './style.css'; createApp(App).mount('#app')"
PANEL_CSS = ".panel { min-width: 0; border: 1px solid #ddd; } .panel-head { padding: 12px; }"
EDIT_INTENT = StructuredEditIntent(version="1", selector="body > main:nth-of-type(1) > h1:nth-of-type(1)",
                                  property="color", value="#ff0000")
EDIT_PROMPT = EDIT_INTENT.canonical_prompt()


def sources(table=TABLE, app=APP, main=MAIN, css=PANEL_CSS):
    """显式提供入口、父子模板及样式，避免只凭类名构造缺失样式结论。"""
    return [
        {"path": "src/main.js", "content": main},
        {"path": "src/App.vue", "content": app},
        {"path": "src/components/OrderTable.vue", "content": table},
        # 托管补丁要求完整非空读取；用注释表达已读文件确无面板定义。
        {"path": "src/style.css", "content": css or "/* 未定义面板样式。 */"},
    ]


CASES = [
    pytest.param("订单表格局部滚动，保留辅助文字", sources(), False, id="external-containing-block-risk"),
    pytest.param("允许长表格局部横向滚动", sources(TABLE.replace(
        ".table-scroll {", ".table-scroll { position: relative;")), False, id="local-relative"),
    pytest.param("保留现有合法定位方式", sources(TABLE.replace(
        ".table-scroll {", ".table-scroll { transform: translateX(0);")), False, id="local-transform"),
    pytest.param("核对实际定位祖先，不能只看外层已有定位", sources(
        app=APP + '<style scoped>main { position: relative; }</style>'), False, id="outer-positioned-ancestor"),
    pytest.param("两个独立列表分别横向滚动，保留各自操作", sources(
        TABLE.replace(".table-scroll {", ".table-scroll { position: relative;"),
        APP.replace("<OrderTable />", '<OrderTable /><OrderTable class="archive" />')),
        False, id="independent-lists"),
    pytest.param("保留共享面板样式", sources(), False, id="loaded-global-panel"),
    pytest.param("保留目标组件自己的面板样式", sources(TABLE.replace(
        "<style scoped>", "<style scoped>" + PANEL_CSS), css=""), False, id="target-scoped-panel"),
    pytest.param("核对父组件 scoped 是否实际覆盖目标元素", sources(
        app=APP + "<style scoped>" + PANEL_CSS + "</style>", css=""), False, id="parent-scoped-panel"),
    pytest.param("核对样式加载，不凭文件存在判断已生效", sources(
        main=MAIN.replace("import './style.css'; ", "")), False, id="unloaded-panel-css"),
    pytest.param("修复当前明确要求的面板布局，指出具体影响", sources(css=""), False, id="missing-panel-definition"),
    pytest.param("保持现有布局，不因纯美观偏好重做面板", sources(css=""), False, id="aesthetic-only"),
    pytest.param(EDIT_PROMPT, sources(), False, id="single-property-scope"),
    pytest.param("只核对可见源码，不能推断未提供样式", [
        {"path": "src/App.vue", "content": APP}], True, id="missing-truncated-evidence"),
]

GUIDANCE = (
    "Vue 有限布局证据核对",
    "局部 scroll 容器",
    "绝对定位或屏幕阅读器标签",
    "实际定位祖先和包含块",
    "外部包含块",
    "position: relative 或其他合法包含块约束",
    "不能一律要求 relative",
    "不能用根 overflow: hidden 掩盖溢出",
    "不能仅因出现 position: absolute 就拒绝",
    "允许独立列表各自局部滚动",
    "panel/panel-head",
    "实际定义、入口导入与加载、目标组件 scoped 作用域",
    "不能把其他组件 scoped 样式当作全局共享",
    "缺少样式只有在可见证据表明实质影响当前明确需求时才可阻断",
    "纯美观偏好不拒绝",
    "也可能仅作语义钩子；等效的元素或属性选择器样式同样有效",
    "不得仅因没有卡片背景、内边距或特定 class 定义而拒绝",
    "原始需求及单属性修改范围优先",
    "快照缺失、截断或样式加载链不可见时不臆断",
    "构建成功或 Reviewer PASS 不代表像素布局或浏览器交互已经验证",
)


@pytest.mark.parametrize("prompt,files,truncated", CASES)
@pytest.mark.parametrize("mode", [
    "generate_initial", "generate_modify", "repair", "repair_work", "select", "patch",
    "review", "requirement", "function", "technical",
])
async def test_layout_evidence_reaches_final_adapter_messages(mode, prompt, files, truncated):
    artifact = json.dumps({"files": files, "truncated": truncated}, ensure_ascii=False)
    context = {
        "codeGenType": "VUE_PROJECT", "prompt": prompt,
        "currentArtifact": {"exists": mode != "generate_initial", "entries": [f["path"] for f in files]},
        "generationPreparation": {"brief": None, "skills": []},
        "toolResults": [{"toolCallId": f"read:{i}", "tool": "file_read",
                         "arguments": {"relativeFilePath": f["path"]},
                         "result": {"content": f["content"]}} for i, f in enumerate(files)],
        "build": {"built": True},
    }
    if prompt == EDIT_PROMPT and mode != "generate_initial":
        context["editIntent"] = EDIT_INTENT.model_dump()
    response = '{"content":"交回验证","toolCalls":[]}'
    if mode == "review":
        response = '{"verdict":"PASS","issues":[]}'
    elif mode in {"requirement", "function", "technical"}:
        response = json.dumps({"reviewer": mode, "summary": "离线占位响应", "issues": []})
    elif mode in {"select", "patch"}:
        context["repairPatch"] = {"stage": mode, "readFiles": [f["path"] for f in files],
                                  "allowedFiles": [f["path"] for f in files]}
        response = json.dumps({"readFiles": ["src/App.vue"]} if mode == "select" else
                              {"patches": [{"path": "src/App.vue", "old": "订单看板", "new": "订单总览"}]})
    elif mode == "repair_work":
        context["repairWork"] = {"issueIndex": 0, "files": ["src/App.vue"]}
    original = deepcopy(context)
    model = model_with_response(response)
    if mode.startswith("generate"):
        await model.generate("VUE_PROJECT", context)
    elif mode in {"requirement", "function", "technical"}:
        await model.review_role(ReviewerRole(mode), artifact, context)
    elif mode in {"select", "patch"}:
        await model.repair_patch(context)
    elif mode == "review":
        await model.review(artifact, context)
    else:
        await model.repair(artifact, context)

    system, human = model._client.messages
    # 只核对指导送达及反例边界，不把固定 PASS 当成模型接受合法布局的证据。
    for rule in GUIDANCE:
        assert rule in system.content
    payload = json.loads(human.content)
    for key in ("prompt", "currentArtifact", "generationPreparation", "build"):
        assert payload[key] == original[key]
    assert payload.get("editIntent") == original.get("editIntent")
    if mode in {"review", "requirement", "function", "technical"}:
        assert payload["artifact"] == artifact
    else:
        assert [r["result"]["content"] for r in payload["toolResults"]] == [f["content"] for f in files]
    assert context == original


@pytest.mark.parametrize("branch", ["HTML", "MULTI_FILE"])
@pytest.mark.parametrize("mode", ["generate", "review", "repair"])
async def test_layout_guidance_does_not_expand_static_messages(branch, mode):
    model = model_with_response('{"verdict":"PASS","issues":[]}' if mode == "review" else "静态产物")
    context = {"codeGenType": branch, "prompt": "只改标题颜色，保留其他内容"}
    original = deepcopy(context)
    if mode == "generate":
        await model.generate(branch, context)
    else:
        await getattr(model, mode)("当前静态产物", context)
    for rule in (GUIDANCE[0], "panel/panel-head", "实际定位祖先和包含块"):
        assert rule not in model._client.messages[0].content
    assert json.loads(model._client.messages[1].content)["prompt"] == original["prompt"]
    assert context == original
