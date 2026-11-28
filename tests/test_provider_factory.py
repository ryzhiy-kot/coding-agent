import pytest
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIChatModel

from coding_agent.config.providers import (
    UNSLOTH_TOKEN_ENV,
    UnslothProvider,
    build_model,
    resolve_model_spec,
)
from coding_agent.config.settings import AppConfig


def test_resolve_model_spec_uses_role_defaults():
    spec = resolve_model_spec("analyst")
    assert spec.provider == "gemini"
    assert spec.model == "gemini-2.5-pro"


def test_provider_override_applies_to_any_role():
    spec = resolve_model_spec(
        "root", provider_override="unsloth", model_override="local-model"
    )
    assert spec.provider == "unsloth"
    assert spec.model == "local-model"


def test_build_gemini_model_uses_google_cloud_provider():
    config = AppConfig()
    config.vertex.project = "test-project"
    model = build_model("root", config)
    assert isinstance(model, GoogleModel)
    assert model.model_name == "gemini-2.5-flash"
    assert model.provider.name == "google-cloud"


def test_build_unsloth_requires_token(monkeypatch):
    monkeypatch.delenv(UNSLOTH_TOKEN_ENV, raising=False)
    with pytest.raises(RuntimeError, match=UNSLOTH_TOKEN_ENV):
        build_model("root", provider_override="unsloth", model_override="local-model")


def test_build_unsloth_model_uses_openai_chat(monkeypatch):
    monkeypatch.setenv(UNSLOTH_TOKEN_ENV, "test-token")
    model = build_model(
        "root", provider_override="unsloth", model_override="local-model"
    )
    assert isinstance(model, OpenAIChatModel)
    assert isinstance(model.provider, UnslothProvider)
    assert model.model_name == "local-model"
