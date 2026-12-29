from __future__ import annotations

import logging
from typing import Any, TYPE_CHECKING

from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.state import WorkflowState
from ai_service.orchestration.vue_target_guard import prepare_targets
from ai_service.orchestration.image_intent import declines_image_assets, requests_image_assets
from ai_service.models.structured_edit import validated_edit_intent, require_edit_artifact

if TYPE_CHECKING:
    from ai_service.orchestration.workflow import GenerationWorkflow

logger = logging.getLogger(__name__)


def create_input_nodes(
    workflow: GenerationWorkflow,
    emitter: EventEmitter,
    thread_id: str,
    terminal: dict[str, Any],
) -> dict[str, Any]:
    """绑定单次请求依赖，节点闭包不进入图状态或检查点。"""
    async def input_guard(state: WorkflowState) -> dict[str, Any]:
        if state.get("edit_intent") is not None:
            validated_edit_intent(state["edit_intent"], state["prompt"])
        result = await workflow.input_reviewer.review(
            state["prompt"], request_id=state["request_id"], code_gen_type=state["code_gen_type"],
            conversation=state.get("conversation", []), metadata=state.get("metadata", {}),
        )
        workflow._raise_if_cancelled(thread_id)
        if result.decision == "ALLOW_WITH_WARNING":
            await emitter.emit("node_status", "input_guard", data={
                "status": "input_warning", "message": result.message,
            })
        return {"input_review": result.model_dump()}

    async def context_prepare(state: WorkflowState) -> dict[str, Any]:
        current_artifact = await workflow._invoke_tool(
            emitter,
            "context_prepare",
            "artifact_context",
            {"codeGenType": state["code_gen_type"]},
            state["app_id"],
            state["request_id"],
            f"{state['request_id']}:artifact_context",
        )
        # 首次生成默认配图，但尊重明确不配图要求；后续明确新增指令仍可覆盖前句否定。
        if state.get("edit_intent") is not None:
            require_edit_artifact(current_artifact, state["code_gen_type"])
        image_assets = []
        explicit_images = requests_image_assets(state["prompt"])
        needs_images = state["code_gen_type"] == "VUE_PROJECT" and (
            (not current_artifact.get("exists", False) and not declines_image_assets(state["prompt"]))
            or explicit_images
        )
        if needs_images:
            query = state["prompt"].strip()[:160]
            # 常见中文主题转换成 Pexels 更容易匹配的短查询，其他需求保留原始关键词。
            for words, english in (("恋爱 情侣 日记 纪念", "couple love"), ("旅游 旅行 风景", "travel landscape"),
                                   ("美食 餐厅 咖啡", "food cafe"), ("商城 商品 购物", "product lifestyle")):
                if any(word in query for word in words.split()):
                    query = english
                    break
            try:
                images = await workflow._invoke_tool(
                    emitter, "context_prepare", "image_search",
                    {"codeGenType": state["code_gen_type"], "query": query},
                    state["app_id"], state["request_id"], f"{state['request_id']}:image_search",
                )
                image_assets = images.get("images", []) if images.get("ok") else []
            except Exception:
                logger.warning("图片检索降级 request_id=%s", state["request_id"])
            if not image_assets:
                await emitter.emit("node_status", "context_prepare", data={
                    "status": "progress", "message": "图片搜索暂未返回可用结果，请检查 Pexels 密钥或网络；继续生成页面。",
                })
        return {
            **await prepare_targets(workflow, state, thread_id, current_artifact),
            "context": {
                "appId": state["app_id"],
                "requestId": state["request_id"],
                "prompt": state["prompt"],
                "conversation": state.get("conversation", []),
                "metadata": state.get("metadata", {}),
                "currentArtifact": current_artifact,
                "imageAssets": image_assets,
                # 只有原始需求明确要求配图才强制使用；自动检索素材不能扩展用户需求。
                **({"imageUsagePolicy": "required" if explicit_images else "optional"}
                   if state["code_gen_type"] == "VUE_PROJECT" else {}),
                **({"editIntent": state["edit_intent"]} if state.get("edit_intent") is not None else {}),
            }
        }

    return {
        "input_guard": input_guard,
        "context_prepare": context_prepare,
    }
