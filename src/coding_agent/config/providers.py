import os
from typing import Literal

import httpx
from pydantic_ai.models import Model
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import ModelProfile, OpenAIChatModel
from pydantic_ai.providers.google_cloud import GoogleCloudProvider
from pydantic_ai.providers.openai import OpenAIProvider

from ..config.settings import AppConfig, RoleModelConfig, get_config

UNSLOTH_TOKEN_ENV = "UNSLOTH_STUDIO_AUTH_TOKEN"

_OVERRIDES: dict[str, str | None] = {"provider": None, "model": None}

LOCAL_PROFILE: ModelProfile = {
    "supports_request_scoped_system_prompts": False,
    "supports_inline_system_prompts": False,
    "supports_tool_return_schema": False,
    "default_structured_output_mode": "tool",
}


class UnslothProvider(OpenAIProvider):
    @property
    def name(self) -> str:
        return "unsloth"


def set_provider_overrides(
    provider: Literal["gemini", "unsloth"] | None = None,
    model: str | None = None,
) -> None:
    _OVERRIDES["provider"] = provider
    _OVERRIDES["model"] = model


def resolve_model_spec(
    role: str,
    config: AppConfig | None = None,
    *,
    provider_override: Literal["gemini", "unsloth"] | None = None,
    model_override: str | None = None,
) -> RoleModelConfig:
    config = config or get_config()
    provider_override = provider_override or _OVERRIDES["provider"]
    model_override = model_override or _OVERRIDES["model"]
    role_spec = config.providers.roles.get(role)
    if role_spec is None:
        role_spec = RoleModelConfig(model=config.vertex.root_model)
    return RoleModelConfig(
        provider=provider_override or role_spec.provider,
        model=model_override or role_spec.model,
    )


def build_model(
    role: str,
    config: AppConfig | None = None,
    *,
    provider_override: Literal["gemini", "unsloth"] | None = None,
    model_override: str | None = None,
) -> Model:
    config = config or get_config()
    spec = resolve_model_spec(
        role,
        config,
        provider_override=provider_override,
        model_override=model_override,
    )
    if spec.provider == "gemini":
        provider = GoogleCloudProvider(
            project=config.vertex.project,
            location=config.vertex.location,
        )
        return GoogleModel(spec.model, provider=provider)
    if spec.provider == "unsloth":
        token = os.environ.get(UNSLOTH_TOKEN_ENV)
        if not token:
            raise RuntimeError(
                f"{UNSLOTH_TOKEN_ENV} is required for the unsloth provider"
            )
        provider = UnslothProvider(
            base_url=config.providers.unsloth.base_url,
            api_key=token,
        )
        return OpenAIChatModel(spec.model, provider=provider, profile=LOCAL_PROFILE)
    raise RuntimeError(f"Unknown provider: {spec.provider}")


def _capability_errors(
    config: AppConfig, model_name: str, run_timeout: float
) -> list[str]:
    import asyncio

    from pydantic_ai import Agent, RunContext, ToolOutput, UsageLimits
    from pydantic_ai.exceptions import AgentRunError

    def echo(_ctx: RunContext, text: str) -> str:
        return text

    async def run() -> str:
        model = build_model(
            "smoke",
            config,
            provider_override="unsloth",
            model_override=model_name,
        )
        agent = Agent(
            model,
            system_prompt="Use the echo tool and return exactly its result.",
            output_type=ToolOutput(str, name="smoke_reply", strict=False),
            tools=[echo],
            name="unsloth_smoke",
        )
        result = await agent.run(
            "Call echo with text OK.",
            usage_limits=UsageLimits(total_tokens_limit=2000),
            timeout=run_timeout,
        )
        return str(result.output).strip()

    try:
        output = asyncio.run(run())
    except (AgentRunError, OSError, ValueError) as exc:
        return [f"unsloth capability smoke failed: {type(exc).__name__}"]
    if output != "OK":
        return [f"unsloth capability smoke returned {output[:80]!r}"]
    return []


def check_unsloth_provider(
    config: AppConfig | None = None,
    *,
    timeout: float = 3.0,
    run_timeout: float = 20.0,
    model: str | None = None,
) -> list[str]:
    config = config or get_config()
    token = os.environ.get(UNSLOTH_TOKEN_ENV)
    if not token:
        return [f"{UNSLOTH_TOKEN_ENV} is not set"]
    url = config.providers.unsloth.base_url.rstrip("/") + "/models"
    try:
        response = httpx.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return [f"unsloth /models request failed: {type(exc).__name__}"]
    items = payload.get("data", [])
    loaded = [item.get("id") for item in items if item.get("loaded") and item.get("id")]
    models = loaded or [item.get("id") for item in items if item.get("id")]
    if not models:
        return ["unsloth /models returned no model ids"]
    return _capability_errors(config, model or models[0], run_timeout)
