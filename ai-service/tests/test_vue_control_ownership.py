"""离线核对真实适配器最终消息；Fake 响应不证明模型语义判定或页面交互。"""

from copy import deepcopy
import json

import pytest

from ai_service.models.quality_review import ReviewerRole
from test_openai_compatible import model_with_response


# 复现交接样本20的父子双重筛选形态，不读取或修改真实生成工程。
APP = '''<script setup>
import { ref, computed } from 'vue'
import OrderTable from './components/OrderTable.vue'
const orders = []
const keyword = ref(''), activeStatus = ref('all')
const filteredOrders = computed(() => orders.filter(o =>
  o.name.includes(keyword.value) && (activeStatus.value === 'all' || o.status === activeStatus.value)))
</script><template><h2 id="orders-title">订单列表</h2>
<label for="order-search">搜索订单</label><input id="order-search" v-model="keyword">
<select v-model="activeStatus"><option>all</option></select>
<span>{{ filteredOrders.length }}</span><OrderTable :orders="filteredOrders" /></template>'''
TABLE = '''<script setup>
import { ref, computed } from 'vue'
const props = defineProps({ orders: { type: Array, required: true } })
const keyword = ref(''), activeStatus = ref('all')
const filteredOrders = computed(() => props.orders.filter(o =>
  o.name.includes(keyword.value) && (activeStatus.value === 'all' || o.status === activeStatus.value)))
</script><template><section aria-labelledby="orders-title"><h2 id="orders-title">订单列表</h2>
<label for="order-search">搜索订单</label><input id="order-search" v-model="keyword">
<select v-model="activeStatus"><option>all</option></select>
<span>{{ filteredOrders.length }}</span><div v-for="o in filteredOrders" :key="o.id">{{ o.name }}</div>
</section></template>'''

CASES = [
    pytest.param("生成订单列表，搜索、状态筛选与计数保持一致", APP, TABLE, False, id="sample20"),
    pytest.param("两个独立列表各自搜索，保留同名标题", APP.replace('const orders = []', 'const orders = [], archivedOrders = []')
                 .replace(':orders="filteredOrders"', ':orders="archivedOrders"'),
                 TABLE.replace('orders-title', 'archive-title').replace('order-search', 'archive-search'),
                 False, id="independent-lists"),
    pytest.param("保留上下两个入口，用受控状态同步筛选", APP.replace(':orders="filteredOrders"',
                 ':orders="orders" v-model:keyword="keyword" v-model:activeStatus="activeStatus"'),
                 TABLE.replace("const keyword = ref(''), activeStatus = ref('all')",
                               "const keyword = defineModel('keyword'), activeStatus = defineModel('activeStatus')")
                 .replace('orders-title', 'table-title').replace('order-search', 'table-search'),
                 False, id="controlled-sync"),
    pytest.param("用户明确要求多个搜索入口，请保留并核对同一列表状态", APP, TABLE, False, id="requested-multiple-entries"),
    pytest.param("只核对当前可见源码，缺少子组件全文", APP, None, True, id="missing-evidence"),
    pytest.param("只把标题颜色改成红色，保留其他功能及操作方式", APP, TABLE, False, id="single-property-scope"),
]

GUIDANCE = (
    "同一列表的搜索、过滤和计数应由一处持有状态，或通过 props、事件、v-model 显式受控同步",
    "沿可见父子源码核对状态归属、传入列表和最终计数",
    "keyword/activeStatus",
    "串联隐藏过滤",
    "允许独立列表各自持有状态，也允许用户明确要求的多个入口",
    "不能仅因同名变量、标题或多个控件判错",
    "沿当前可见调用及初始化值核对实际受控状态",
    "不假设用户未要求的独立挂载或缺参场景来拒绝已受控同步实现",
    "父级已明确传入初值时，不能按子组件单独挂载时可能为 undefined 推断当前调用失败",
    "只报告有源码证据影响当前目标的双重独立状态、串联隐藏过滤或 label/ARIA 引用歧义",
    "证据不足、快照截断或相关源码缺失时不臆断",
    "原始需求及单属性修改范围优先，不自动删除用户要求的多入口功能",
    "修复只处理本轮报告的问题",
    "不代表浏览器交互已经验证",
)


@pytest.mark.parametrize("prompt,app,table,truncated", CASES)
@pytest.mark.parametrize("mode", [
    "generate_initial", "generate_modify", "review", "requirement", "function", "technical",
    "repair", "repair_work", "select", "patch",
])
async def test_ownership_guidance_reaches_final_adapter_messages(mode, prompt, app, table, truncated):
    files = [{"path": "src/App.vue", "content": app}]
    if table is not None:
        files.append({"path": "src/components/OrderTable.vue", "content": table})
    artifact = json.dumps({"files": files, "truncated": truncated}, ensure_ascii=False)
    context = {
        "codeGenType": "VUE_PROJECT", "prompt": prompt,
        "currentArtifact": {"exists": mode != "generate_initial", "entries": [f["path"] for f in files]},
        "toolResults": [{"toolCallId": f"read:{i}", "tool": "file_read",
                         "arguments": {"relativeFilePath": f["path"]},
                         "result": {"content": f["content"]}}
                        for i, f in enumerate(files)],
        "build": {"built": True},
    }
    response = '{"content":"交回验证","toolCalls":[]}'
    if mode == "review":
        response = '{"verdict":"PASS","issues":[]}'
    elif mode in {"requirement", "function", "technical"}:
        response = json.dumps({"reviewer": mode, "summary": "离线占位响应", "issues": []})
    elif mode in {"select", "patch"}:
        context["repairPatch"] = {"stage": mode, "readFiles": [f["path"] for f in files],
                                  "allowedFiles": [f["path"] for f in files]}
        response = json.dumps({"readFiles": ["src/App.vue"]} if mode == "select" else
                              {"patches": [{"path": "src/App.vue", "old": "orders-title", "new": "parent-orders-title"}]})
    elif mode == "repair_work":
        context["repairWork"] = {"issueIndex": 0, "files": [f["path"] for f in files]}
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
    for rule in GUIDANCE:
        assert rule in system.content
    payload = json.loads(human.content)
    assert payload["prompt"] == prompt
    assert payload["currentArtifact"] == original["currentArtifact"]
    if mode in {"review", "requirement", "function", "technical"}:
        assert payload["artifact"] == artifact
    else:
        assert [r["result"]["content"] for r in payload["toolResults"]] == [f["content"] for f in files]
    assert context == original


@pytest.mark.parametrize("branch", ["HTML", "MULTI_FILE"])
@pytest.mark.parametrize("mode", ["generate", "review", "repair"])
async def test_vue_ownership_guidance_does_not_expand_static_protocols(branch, mode):
    response = '{"verdict":"PASS","issues":[]}' if mode == "review" else "静态产物"
    model = model_with_response(response)
    context = {"codeGenType": branch, "prompt": "只改标题颜色"}
    if mode == "generate":
        await model.generate(branch, context)
    else:
        await getattr(model, mode)("当前静态产物", context)
    assert "同一列表的搜索、过滤和计数" not in model._client.messages[0].content
    assert json.loads(model._client.messages[1].content)["prompt"] == context["prompt"]
