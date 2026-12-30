from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, HttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """从 `AI_SERVICE_` 环境变量和可选 `.env` 文件加载服务配置。"""
    model_config = SettingsConfigDict(
        env_prefix="AI_SERVICE_",
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
        hide_input_in_errors=True,
    )

    internal_bearer_token: str = Field(min_length=1)
    spring_gateway_base_url: HttpUrl
    spring_gateway_bearer_token: str = Field(min_length=1)

    model_api_key: str = Field(default="not-configured", min_length=1)
    model_base_url: str = "https://api.deepseek.com/v1"
    model_name: str = "deepseek-chat"
    model_temperature: float = 0.1
    model_max_tokens: int = Field(default=8192, ge=1)
    # 代码生成与修复独立预留输出，不能连带扩大审查、路由及客服回答额度。
    generation_max_tokens: int = Field(default=40_960, ge=1)

    # 两项增强可独立关闭；摘要有独立输出/字节上限，不放宽最终消息预算。
    frontend_skills_enabled: bool = True
    prompt_rewrite_enabled: bool = True
    # 保守门控须显式启用；保持默认行为，待真实产物对照后再决定是否推广。
    prompt_rewrite_policy: Literal["always", "conservative"] = "always"
    # 仅显式且校验通过的表单需求可省辅助重写；关闭后恢复正常重写。
    structured_edit_enabled: bool = True
    preparation_diagnostics_enabled: bool = True
    prompt_rewrite_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    prompt_rewrite_max_tokens: int = Field(default=1500, ge=128, le=4096)
    # 仅兼容该扩展的供应商可显式关闭首建摘要推理，默认不发送额外参数。
    vue_initial_rewrite_thinking: Literal["default", "disabled"] = "default"
    prompt_rewrite_max_bytes: int = Field(default=8192, ge=256, le=16384)

    # 审核默认开启；故障不能静默跳过。字节上界用于保守预算检查，非供应商精确 token 数。
    input_review_enabled: bool = True
    input_review_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    input_review_max_retries: int = Field(default=1, ge=0, le=2)
    input_prompt_max_chars: int = Field(default=20_000, ge=1, le=100_000)
    model_context_window_tokens: int = Field(default=65_536, ge=1024)
    model_context_overhead_tokens: int = Field(default=4096, ge=0)

    checkpoint_enabled: bool = True
    checkpoint_required: bool = False
    checkpoint_postgres_url: str = (
        "postgresql://postgres:replace-with-password@localhost:5432/yu_ai_checkpoint"
    )
    checkpoint_auto_setup: bool = True
    checkpoint_ttl_seconds: int = Field(default=86400, ge=60)
    checkpoint_pool_min_size: int = Field(default=1, ge=1, le=20)
    checkpoint_pool_max_size: int = Field(default=5, ge=1, le=50)
    # Vue 项目可能包含路由页面和组件；为构建修复保留足够的文件工具调用预算。
    vue_explicit_edit_enabled: bool = True
    vue_modify_response_format: Literal["text", "json_object"] = "text"
    vue_initial_response_format: Literal["text", "json_object"] = "text"
    vue_initial_history_guard: bool = False
    vue_max_tool_calls: int = Field(default=80, ge=1, le=120)
    max_repair_attempts: int = Field(default=3, ge=0, le=5)
    multi_agent_review_enabled: bool = False
    multi_agent_review_timeout_seconds: float = Field(default=60.0, gt=0, le=300)

    langsmith_tracing: bool = Field(default=False, validation_alias=AliasChoices("LANGSMITH_TRACING", "langsmith_tracing"))
    langsmith_endpoint: HttpUrl | None = Field(default=None, validation_alias=AliasChoices("LANGSMITH_ENDPOINT", "langsmith_endpoint"))
    langsmith_api_key: str | None = Field(default=None, repr=False, validation_alias=AliasChoices("LANGSMITH_API_KEY", "langsmith_api_key"))
    langsmith_project: str = Field(default="Yuki", validation_alias=AliasChoices("LANGSMITH_PROJECT", "langsmith_project"))

    customer_service_rag_enabled: bool = False
    rag_publication_enabled: bool = False
    # 必须同时开启诊断并匹配非空前缀，普通生产请求不创建 trace。
    rag_diagnostics_enabled: bool = False
    rag_diagnostics_request_prefix: str = Field(default="", max_length=128)
    closeai_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("AI_SERVICE_CLOSEAI_API_KEY", "CLOSEAI_API_KEY"),
        repr=False,
    )
    closeai_base_url: str = Field(
        default="",
        validation_alias=AliasChoices("AI_SERVICE_CLOSEAI_BASE_URL", "CLOSEAI_BASE_URL"),
    )
    rag_embedding_model: str = Field(default="openai:text-embedding-3-large", min_length=1)
    rag_embedding_dimension: int = Field(default=3072, ge=1, le=100_000)
    rag_embedding_batch_size: int = Field(default=32, ge=1, le=256)
    rag_max_embedding_elements: int = Field(default=8_000_000, ge=1, le=100_000_000)
    rag_etl_max_concurrency: int = Field(default=1, ge=1, le=32)
    rag_publication_max_bytes: int = Field(default=64 * 1024 * 1024, ge=1, le=1024 * 1024 * 1024)
    rag_rebuild_max_documents: int = Field(default=1000, ge=1, le=10_000)
    rag_rebuild_max_chunks: int = Field(default=1_000_000, ge=1, le=1_000_000)
    rag_rebuild_max_text_bytes: int = Field(
        default=64 * 1024 * 1024, ge=1, le=1024 * 1024 * 1024
    )

    milvus_uri: str = "http://localhost:19530"
    milvus_token: str = Field(default="", repr=False)
    milvus_database: str = Field(default="default", min_length=1)
    milvus_collection_alias: str = Field(
        default="customer_service_knowledge",
        min_length=1,
        max_length=255,
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
    )
    milvus_rpc_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    rag_chunk_size: int = Field(default=1000, ge=1, le=100000)
    rag_chunk_overlap: int = Field(default=150, ge=0, le=99999)
    rag_retrieval_top_k: int = Field(default=8, ge=1, le=100)
    rag_final_top_k: int = Field(default=3, ge=1, le=100)
    # 默认沿用单文档单块；仅显式配置 2 放宽，重启后可回退到 1。
    rag_document_chunk_limit: int = Field(default=1, ge=1, le=2)
    rag_min_rerank_score: float | None = Field(default=None, allow_inf_nan=False)
    rag_answer_timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    # 未指定时单审查继承普通输出额度，不随生成额度变化。
    vue_review_max_tokens: int | None = Field(default=None, ge=1)
    vue_review_thinking: Literal["default", "disabled"] = "default"
    vue_review_response_format: Literal["text", "json_object"] = "text"
    vue_review_format_retry: bool = True
    # 客服回答独立选择供应商 JSON 对象约束。
    rag_answer_response_format: Literal["text", "json_object"] = "text"
    rag_prompt_max_bytes: int = Field(default=16_384, ge=1024, le=1_000_000)
    rag_collection_retention_generations: int = Field(default=2, ge=2, le=20)
    rag_collection_cleanup_grace_seconds: float = Field(default=120.0, gt=0, le=86_400)
    rag_collection_cleanup_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    rag_collection_cleanup_scan_limit: int = Field(default=100, ge=2, le=10_000)

    rag_reranker_provider: Literal["local_cross_encoder", "remote_api", "disabled"] = "local_cross_encoder"
    rag_reranker_model: str = Field(default="BAAI/bge-reranker-v2-m3", min_length=1)
    rag_reranker_device: str = "cuda"
    rag_reranker_timeout_seconds: float = Field(default=5.0, gt=0, le=300)
    rag_reranker_batch_size: int = Field(default=4, ge=1, le=128)
    rag_reranker_workers: int = Field(default=1, ge=1, le=8)
    rag_reranker_max_concurrency: int = Field(default=1, ge=1, le=8)

    rag_oss_allowed_hosts: str = ""
    rag_download_max_bytes: int = Field(default=20971520, ge=1, le=104857600)
    rag_download_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    rag_download_read_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    @field_validator("rag_document_chunk_limit", mode="before")
    @classmethod
    def validate_document_chunk_limit(cls, value: object) -> int:
        # 环境变量以字符串传入；拒绝布尔、浮点及隐式整数转换，避免误启用配额。
        if isinstance(value, str) and value in {"1", "2"}:
            return int(value)
        if type(value) is not int or value not in {1, 2}:
            raise ValueError("rag_document_chunk_limit must be 1 or 2")
        return value

    @model_validator(mode="after")
    def validate_input_budget(self) -> "Settings":
        largest_output = max(self.model_max_tokens, self.generation_max_tokens, self.vue_review_max_tokens or 0)
        if largest_output + self.model_context_overhead_tokens >= self.model_context_window_tokens:
            raise ValueError("模型上下文窗口必须大于输出额度与协议预留额度之和")
        return self

    @model_validator(mode="after")
    def validate_checkpoint_pool(self) -> "Settings":
        """拒绝无法创建的 PostgreSQL 连接池边界。"""
        if self.checkpoint_pool_max_size < self.checkpoint_pool_min_size:
            raise ValueError(
                "checkpoint_pool_max_size must be greater than or equal to "
                "checkpoint_pool_min_size"
            )
        return self

    @model_validator(mode="after")
    def validate_customer_service_rag(self) -> "Settings":
        if self.rag_chunk_overlap >= self.rag_chunk_size:
            raise ValueError("rag_chunk_overlap must be smaller than rag_chunk_size")
        if self.rag_final_top_k > self.rag_retrieval_top_k:
            raise ValueError("rag_final_top_k must not exceed rag_retrieval_top_k")
        if (
            self.rag_reranker_provider == "local_cross_encoder"
            and self.rag_reranker_device != "cuda"
        ):
            raise ValueError("rag_reranker_device must be cuda for local_cross_encoder")
        if (
            self.rag_reranker_provider == "disabled"
            and self.rag_min_rerank_score is not None
        ):
            raise ValueError(
                "rag_min_rerank_score requires an enabled reranker provider"
            )
        if self.rag_collection_cleanup_grace_seconds <= (
            self.rag_answer_timeout_seconds + self.milvus_rpc_timeout_seconds + 1
        ):
            raise ValueError(
                "rag_collection_cleanup_grace_seconds must exceed the combined "
                "RAG request and Milvus RPC cancellation-drain timeouts plus margin"
            )
        if (
            self.rag_collection_cleanup_timeout_seconds
            >= self.rag_collection_cleanup_grace_seconds
        ):
            raise ValueError(
                "rag_collection_cleanup_timeout_seconds must be less than "
                "rag_collection_cleanup_grace_seconds"
            )
        if (
            self.rag_collection_cleanup_scan_limit
            < self.rag_collection_retention_generations
        ):
            raise ValueError(
                "rag_collection_cleanup_scan_limit must be at least "
                "rag_collection_retention_generations"
            )
        if self.customer_service_rag_enabled:
            for name in ("milvus_uri", "closeai_api_key", "closeai_base_url"):
                if not getattr(self, name).strip():
                    raise ValueError(f"{name} is required when customer_service_rag_enabled")
        return self


@lru_cache
def get_settings() -> Settings:
    """返回进程内缓存的配置对象，避免重复解析环境变量。"""
    return Settings()  # type: ignore[call-arg]

