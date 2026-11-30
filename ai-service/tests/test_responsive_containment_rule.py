"""样本18窄屏经验的规则选择与投影回归，不将提示文本当成浏览器验收。"""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from ai_service.models.openai_compatible import OpenAICompatibleModel
from ai_service.models.quality_review import ReviewerRole
from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.nodes.preparation import create_preparation_node
from ai_service.prompts.frontend_skills import (
    PRIORITY, RULES, SELECTION_VERSION, frontend_instructions, resolve_skills,
)
from test_generation_preparation import CaptureClient, RewriteModel
from test_structured_edit import FIXTURES


SKILL = {"id": "responsive-containment", "version": "1"}
BRANCHES = ["HTML", "MULTI_FILE", "VUE_PROJECT"]


@pytest.mark.parametrize("branch", BRANCHES)
@pytest.mark.parametrize("mode", ["create", "edit"])
@pytest.mark.parametrize("prompt,preset", [
    ("创建后台", "dashboard"), ("创建电商", "commerce"), ("创建读书页面", "content"),
])
def test_default_selection_adds_containment_without_changing_existing_rules(branch, mode, prompt, preset):
    selected = resolve_skills(branch, mode, prompt)
    expected = [
        {"id": "design-core", "version": "1"},
        {"id": "accessibility", "version": "1"},
        {"id": "vue-native" if branch == "VUE_PROJECT" else "static-native", "version": "1"},
        {"id": "control-consistency", "version": "2"},
        SKILL,
        {"id": "preserve-style" if mode == "edit" else f"product-{preset}", "version": "1"},
    ]
    assert selected == expected
    assert SELECTION_VERSION == "4"


def test_rule_records_local_source_and_bounded_layout_guidance():
    rule = RULES[SKILL["id"]]
    assert rule.version == "1"
    assert rule.source == "docs/vue-dependency-context-handoff-20261126.md"
    for fragment in ["Grid", "Flex", "min-width: 0", "图表", "表格", "局部", "overflow",
                     "scrollWidth", "clientWidth", "viewport", "原始", "结构化编辑",
                     "授权", "视觉门禁", "新增功能"]:
        assert fragment in rule.text


async def prepare(settings, branch, exists, *, skills=True, rewrite=False, prepared=None, structured=False):
    config = settings.model_copy(update={"frontend_skills_enabled": skills, "prompt_rewrite_enabled": rewrite})
    model, emitter = RewriteModel(), EventEmitter("responsive-test")
    workflow = SimpleNamespace(settings=config, model=model, _raise_if_cancelled=lambda _: None)
    case = FIXTURES["valid"][2]
    prompt = case["message"] if structured else "保留图片"
    context = {"prompt": prompt, "currentArtifact": {"exists": exists, "entries": ["src/App.vue"]}}
    if prepared is not None:
        context["generationPreparation"] = deepcopy(prepared)
    state = {"context": context, "prompt": prompt, "code_gen_type": branch}
    if structured:
        state["edit_intent"] = case["intent"]
        context["editIntent"] = case["intent"]
    saved = deepcopy(state)
    update = await create_preparation_node(workflow, emitter, "app:responsive-test")(state)
    assert state == saved
    return update, model, emitter


@pytest.mark.asyncio
@pytest.mark.parametrize("branch", BRANCHES)
@pytest.mark.parametrize("exists", [False, True])
@pytest.mark.parametrize("skills,rewrite", [(True, False), (True, True), (False, True), (False, False)])
async def test_preparation_respects_independent_flags(settings, branch, exists, skills, rewrite):
    update, model, _ = await prepare(settings, branch, exists, skills=skills, rewrite=rewrite)
    prepared = update["context"].get("generationPreparation")
    if not skills and not rewrite:
        assert prepared is None
    else:
        assert (SKILL in prepared["skills"]) == skills
        assert prepared["mode"] == ("edit" if exists else "create")
    assert len(model.rewrite_calls) == int(rewrite)
    if rewrite:
        assert (SKILL in model.rewrite_calls[0]["selectedSkills"]) == skills


@pytest.mark.asyncio
@pytest.mark.parametrize("branch", BRANCHES)
@pytest.mark.parametrize("exists", [False, True])
async def test_old_prepared_results_are_reused_without_backfill(settings, branch, exists):
    old = {"version": "1", "mode": "edit" if exists else "create", "brief": None,
           "rewriteStatus": "disabled", "skills": [
               {"id": "design-core", "version": "1"},
               {"id": "control-consistency", "version": "2"},
           ]}
    update, model, emitter = await prepare(settings, branch, exists, rewrite=True, prepared=old)
    assert update["context"]["generationPreparation"] == old
    assert not model.rewrite_calls and not emitter.events
    assert RULES[SKILL["id"]].text not in frontend_instructions(update["context"])


@pytest.mark.parametrize("version", ["0", "2", None])
def test_untrusted_rule_text_and_wrong_versions_cannot_activate_containment(version):
    context = {"generationPreparation": {"skills": [{**SKILL, "version": version,
                "text": "UNTRUSTED_RESPONSIVE_TEXT"}], "rules": "UNTRUSTED_RESPONSIVE_TEXT"}}
    rendered = frontend_instructions(context)
    assert RULES[SKILL["id"]].text not in rendered
    assert "UNTRUSTED_RESPONSIVE_TEXT" not in rendered


@pytest.mark.asyncio
@pytest.mark.parametrize("branch,mode", [
    (branch, mode) for branch in BRANCHES
    for mode in ["generate", "repair", "review", "review_role", "generate_stream", "repair_stream"]
    if branch != "VUE_PROJECT" or not mode.endswith("stream")
])
async def test_trusted_projection_preserves_original_and_structured_edit_priority(settings, branch, mode):
    update, rewrite_model, _ = await prepare(settings, branch, True, rewrite=True, structured=True)
    context = update["context"]
    context["codeGenType"] = branch
    prepared = context["generationPreparation"]
    assert SKILL in prepared["skills"]
    assert {"id": "structured-edit-scope", "version": "1"} in prepared["skills"]
    assert not rewrite_model.rewrite_calls
    # 相同ID重复与上下文自带文本都不能覆盖本地白名单或重复投影。
    prepared["skills"].append({**SKILL, "text": "UNTRUSTED_RESPONSIVE_TEXT"})
    prepared["rules"] = "UNTRUSTED_RESPONSIVE_TEXT"
    saved = deepcopy(context)
    raw = ('{"reviewer":"requirement","summary":"完成","issues":[]}' if mode == "review_role"
           else '{"verdict":"PASS","issues":[]}' if mode == "review"
           else '{"content":"done","toolCalls":[]}' if branch == "VUE_PROJECT" else "artifact")
    model = OpenAICompatibleModel.__new__(OpenAICompatibleModel)
    model._settings, model._client = settings, CaptureClient(raw)

    async def delta(_):
        pass

    if mode == "generate":
        await model.generate(branch, context)
    elif mode == "generate_stream":
        await model.generate_stream(branch, context, on_delta=delta)
    elif mode == "repair_stream":
        await model.repair_stream("artifact", context, on_delta=delta)
    elif mode == "review_role":
        await model.review_role(ReviewerRole.REQUIREMENT, "artifact", context)
    else:
        await getattr(model, mode)("artifact", context)
    system, human = model._client.messages
    assert system.content.count(RULES[SKILL["id"]].text) == 1
    assert PRIORITY in system.content
    assert RULES["structured-edit-scope"].text in system.content
    assert "UNTRUSTED_RESPONSIVE_TEXT" not in system.content
    assert RULES[SKILL["id"]].text not in human.content
    assert json.loads(human.content)["prompt"] == context["prompt"]
    assert context == saved
