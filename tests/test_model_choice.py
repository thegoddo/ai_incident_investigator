import pytest
from langchain_anthropic import ChatAnthropic
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import SecretStr

from incident_investigator.config import Settings
from incident_investigator.investigator import build_model

KEY = SecretStr("not-a-real-key")


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        ({"anthropic_api_key": KEY}, ChatAnthropic),
        ({"gemini_api_key": KEY}, ChatGoogleGenerativeAI),
        ({"anthropic_api_key": KEY, "gemini_api_key": KEY}, ChatAnthropic),
        ({}, type(None)),
        # Docker Compose passes unset keys as empty strings.
        ({"anthropic_api_key": SecretStr(""), "gemini_api_key": KEY}, ChatGoogleGenerativeAI),
    ],
)
def test_the_model_follows_from_the_keys(keys, expected):
    unset = {"anthropic_api_key": None, "gemini_api_key": None}
    settings = Settings(_env_file=None).model_copy(update=unset | keys)
    assert isinstance(build_model(settings), expected)
