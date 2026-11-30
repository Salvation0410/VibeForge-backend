"""离线核对数量指导及源码证据送达；固定响应不验证模型语义或浏览器行为。"""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from ai_service.models.openai_compatible import OpenAICompatibleModel
from ai_service.config import Settings
from ai_service.models.input_review import InputReviewError
from ai_service.models.quality_review import ReviewerRole
from ai_service.models.structured_edit import StructuredEditIntent
from ai_service.prompts import generation, review


EDIT = StructuredEditIntent(
    version="1", selector="body > main:nth-of-type(1) > h1:nth-of-type(1)",
    property="color", value="#ff0000",
)
PRODUCTS = [
    {"sku": "A", "variant": "红", "qty": 1, "price": 100},
    {"sku": "B", "variant": "蓝", "qty": 1, "price": 200},
]
APP = """<script setup>import { order } from './orders.js'</script>
<template><main><h1>订单看板</h1><section :data-order-id="order.id">
<p>订单 {{ order.id }}：{{ order.items }} 件，实付 {{ order.paid }}</p>
<div v-for="(p, i) in order.products" :key="i">{{ p.sku }} {{ p.variant }} × {{ p.qty }}，单价 {{ p.price }}</div>
</section></main></template>"""

# 完整边界片段逐条检查，防止仅送达标题或部分乐观指导。
GUIDANCE = (
    "Vue 数量与明细一致性核对", "同一订单", "相同过滤、分页和时间口径", "完整明细",
    "件数按业务数量求和（sum qty）", "种类数按明确的业务定义",
    "不能机械等于明细行数", "不能固定按 SKU 去重", "items 可为数组",
    "折扣、运费、退款", "合法金额口径差异", "缺失、截断、分页未全或口径不明时不猜测",
    "不得为凑数修改明细、金额或文案", "原始需求及结构化单属性修改范围优先",
    "保留当前基线", "构建成功或 Reviewer PASS 不证明浏览器交互通过",
    "优先派生不是强制重构", "既有同口径合法静态常量或上游汇总金额",
    "不因未在消费模板重复计算或假设未来数据变化而阻断",
    "分页全量汇总与当前页明细不可直接比较",
)


def evidence(*, products=PRODUCTS, items=4, app=APP, **fields):
    """把订单数据和实际消费模板一起提供，避免由字段名猜测数量。"""
    order = {"id": "SO006", "items": items, "products": products, "paid": 300, **fields}
    return [
        {"path": "src/orders.js", "content": "export const order = " + json.dumps(order, ensure_ascii=False)},
        {"path": "src/App.vue", "content": app},
    ]


CASES = [
    pytest.param(evidence(), False, None, id="qty-mismatch-4-vs-1-plus-1"),
    pytest.param(evidence(products=[{**PRODUCTS[0], "qty": 3}, PRODUCTS[1]], paid=500),
                 False, None, id="qty-greater-than-one"),
    pytest.param(evidence(products=[PRODUCTS[0], PRODUCTS[0]], items=2,
                          kindDefinition="相同SKU合并为一种", kinds=1,
                          app=APP.replace("<p>订单", "<p>{{ order.kindDefinition }}：{{ order.kinds }} 种</p><p>订单")),
                 False, None, id="repeated-lines"),
    pytest.param(evidence(products=[PRODUCTS[0], {**PRODUCTS[0], "variant": "蓝"}], items=2,
                          kindDefinition="同SKU不同规格分别为一种", kinds=2,
                          app=APP.replace("<p>订单", "<p>{{ order.kindDefinition }}：{{ order.kinds }} 种</p><p>订单")),
                 False, None, id="variant-kinds"),
    pytest.param(evidence(items=PRODUCTS, app=APP.replace("order.items }}", "order.items.reduce((n, p) => n + p.qty, 0) }}")
                          .replace("order.products", "order.items")), False, None, id="items-array"),
    pytest.param(evidence(items=2, discount=30, paid=270), False, None, id="discount"),
    pytest.param(evidence(items=2, shipping=20, paid=320), False, None, id="shipping"),
    pytest.param(evidence(items=2, refund=100, paid=200), False, None, id="refund"),
    pytest.param(evidence(items=2, products=[{**PRODUCTS[0], "price": 50}, PRODUCTS[1]],
                          shipping=10, discount=20, amount=240,
                          app=APP.replace("order.paid", "order.amount")),
                 False, None, id="upstream-amount-240-equals-250-plus-10-minus-20"),
    pytest.param(evidence(items=7, products=[{**PRODUCTS[0], "qty": 2}, PRODUCTS[1]],
                          page=1, totalPages=2, quantityScope="全部页面总件数，本页仅3件"),
                 False, None, id="full-total-7-vs-current-page-3"),
    pytest.param(evidence(products=PRODUCTS[:1], page=1, totalPages=2), True, None, id="partial-paginated"),
    pytest.param([{"path": "src/App.vue", "content": APP}], False, None, id="missing-data-module"),
    pytest.param(evidence(), False, EDIT, id="color-only-preserve-mismatched-baseline"),
]
MODES = (
    "generate_initial", "generate_modify", "repair", "repair_work", "select", "patch",
    "review", "requirement", "function", "technical",
)
ROLES = {role.value for role in ReviewerRole}


class CapturingClient:
    """仅替换供应商调用，保留真实适配器的提示组合和最终上下文投影。"""

    def __init__(self, response):
        self.response = response
        self.messages = None

    async def ainvoke(self, messages, **options):
        self.messages = messages
        return SimpleNamespace(content=json.dumps(self.response, ensure_ascii=False),
                               response_metadata={}, usage_metadata={})


async def capture(mode, context, artifact, *, settings=None, client=None):
    response = {"content": "交回验证", "toolCalls": []}
    if mode == "review":
        response = {"verdict": "PASS", "issues": []}
    elif mode in ROLES:
        response = {"reviewer": mode, "summary": "固定占位响应，不评价语义", "issues": []}
    elif mode == "select":
        response = {"readFiles": ["src/App.vue"]}
    elif mode == "patch":
        response = {"patches": [{"path": "src/App.vue", "old": "订单看板", "new": "订单总览"}]}
    model = OpenAICompatibleModel.__new__(OpenAICompatibleModel)
    # 使用公开默认值执行真实输入预算检查，不依赖个人 .env 或跳过预算。
    model._settings = settings or Settings(_env_file=None)
    model._client = client or CapturingClient(response)
    if mode.startswith("generate"):
        await model.generate(context["codeGenType"], context)
    elif mode in ROLES:
        await model.review_role(ReviewerRole(mode), artifact, context)
    elif mode in {"select", "patch"}:
        turn = await model.repair_patch(context)
        assert not turn.vue_output_invalid
    else:
        await getattr(model, "review" if mode == "review" else "repair")(artifact, context)
    system, human = model._client.messages
    return system.content, json.loads(human.content)


@pytest.mark.parametrize("files,truncated,edit", CASES)
@pytest.mark.parametrize("mode", MODES)
async def test_quantity_guidance_and_evidence_reach_final_messages(mode, files, truncated, edit):
    artifact = json.dumps({"files": files, "truncated": truncated}, ensure_ascii=False)
    context = {
        "codeGenType": "VUE_PROJECT", "prompt": edit.canonical_prompt() if edit else "核对订单数量，保留合法业务口径",
        "currentArtifact": {"exists": mode != "generate_initial", "entries": [f["path"] for f in files],
                            "artifact": artifact},
        "generationPreparation": {"brief": None, "skills": []}, "build": {"built": True},
        "toolResults": [{"toolCallId": str(i), "tool": "file_read",
                         "arguments": {"relativeFilePath": f["path"]}, "result": {"content": f["content"]}}
                        for i, f in enumerate(files)],
    }
    if edit and mode != "generate_initial":
        context["editIntent"] = edit.model_dump()
    if mode in {"select", "patch"}:
        context["repairPatch"] = {"stage": mode, "readFiles": [f["path"] for f in files],
                                  "allowedFiles": [f["path"] for f in files]}
    elif mode == "repair_work":
        context["repairWork"] = {"issueIndex": 0, "files": ["src/App.vue"]}
    original = deepcopy(context)
    system, payload = await capture(mode, context, artifact)
    # 固定 PASS 和补丁只驱动消息路径，不作为边界夹具被正确接受/拒绝的证据。
    for fragment in GUIDANCE:
        assert fragment in system
    assert generation.VUE_QUANTITY_CONSISTENCY in system
    for key in ("prompt", "currentArtifact", "generationPreparation", "build"):
        assert payload[key] == original[key]
    assert payload.get("editIntent") == original.get("editIntent")
    if mode in ROLES or mode == "review":
        assert payload["artifact"] == artifact
    else:
        assert [r["result"]["content"] for r in payload["toolResults"]] == [f["content"] for f in files]
    assert context == original


@pytest.mark.parametrize("mode", MODES)
async def test_quantity_guidance_keeps_actual_small_input_budget(mode):
    client = CapturingClient({"verdict": "PASS", "issues": []})
    context = {"codeGenType": "VUE_PROJECT", "prompt": "需求" * 10000}
    if mode in {"select", "patch"}:
        context["repairPatch"] = {"stage": mode, "readFiles": [], "allowedFiles": []}
    settings = Settings(_env_file=None, model_context_window_tokens=8000,
                        generation_max_tokens=1000, model_max_tokens=1000,
                        model_context_overhead_tokens=1000)
    with pytest.raises(InputReviewError):
        await capture(mode, context, "当前源码", settings=settings, client=client)
    assert client.messages is None


def test_shared_quantity_guidance_is_complete_and_composed_once():
    guidance = getattr(generation, "VUE_QUANTITY_CONSISTENCY", "")
    for fragment in GUIDANCE:
        assert fragment in guidance
    assert generation.VUE_RENDERED_CONSISTENCY.count(guidance) == 1
    assert review.VUE_REVIEW_EVIDENCE_INSTRUCTIONS.count(guidance) == 1


@pytest.mark.parametrize("branch", ["HTML", "MULTI_FILE"])
@pytest.mark.parametrize("mode", ["generate", "review", "repair"])
async def test_quantity_guidance_stays_out_of_static_messages(branch, mode):
    context = {"codeGenType": branch, "prompt": "只改标题颜色，保留订单数据"}
    original = deepcopy(context)
    system, payload = await capture(mode, context, "当前静态产物")
    for fragment in (GUIDANCE[0], "件数按业务数量求和（sum qty）", "不能固定按 SKU 去重"):
        assert fragment not in system
    assert payload["prompt"] == original["prompt"]
    assert context == original
