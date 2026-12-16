"""The model API key. One added in the web app takes the place of a key from the environment."""

import logging
from typing import Literal

import anthropic
from google import genai
from google.genai import errors as genai_errors
from pydantic import BaseModel, SecretStr
from sqlalchemy import delete

from incident_investigator.config import Settings
from incident_investigator.db import Sessions, Setting

logger = logging.getLogger(__name__)

Provider = Literal["anthropic", "gemini"]
NAME = "model_key"


class SavedKey(BaseModel):
    provider: Provider
    api_key: SecretStr


class ModelChoice(BaseModel):
    """What the investigator will use. Never the key itself, only its last characters."""

    provider: Provider | None = None
    model: str | None = None
    source: Literal["app", "env"] | None = None
    key_ends: str | None = None
    can_change: bool = True
    # In the public demo, visitors send their own key along with their own requests instead.
    own_key: bool = False


async def saved_key(sessions: Sessions) -> SavedKey | None:
    async with sessions() as session:
        row = await session.get(Setting, NAME)
    return SavedKey.model_validate(row.value) if row else None


async def save_key(sessions: Sessions, key: SavedKey) -> None:
    value = {"provider": key.provider, "api_key": key.api_key.get_secret_value()}
    async with sessions.begin() as session:
        await session.merge(Setting(name=NAME, value=value))


async def forget_key(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        await session.execute(delete(Setting).where(Setting.name == NAME))


def pick(
    settings: Settings, saved: SavedKey | None
) -> tuple[Provider, SecretStr, Literal["app", "env"]] | None:
    if saved:
        return saved.provider, saved.api_key, "app"
    if settings.anthropic_api_key:
        return "anthropic", settings.anthropic_api_key, "env"
    if settings.gemini_api_key:
        return "gemini", settings.gemini_api_key, "env"
    return None


def takes_own_keys(settings: Settings) -> bool:
    # Only an investigation in this process can use one: a key must never go through Kafka.
    return not settings.live and not settings.allow_key_changes


def describe(settings: Settings, saved: SavedKey | None) -> ModelChoice:
    choice = pick(settings, saved)
    if choice is None:
        return ModelChoice(can_change=settings.allow_key_changes, own_key=takes_own_keys(settings))
    provider, key, source = choice
    model = settings.anthropic_model if provider == "anthropic" else settings.gemini_model
    return ModelChoice(
        provider=provider,
        model=model,
        source=source,
        # Visitors who cannot change the key have no use for any part of it.
        key_ends=key.get_secret_value()[-4:] if settings.allow_key_changes else None,
        can_change=settings.allow_key_changes,
        own_key=takes_own_keys(settings),
    )


async def check_key(provider: Provider, api_key: str) -> str | None:
    """None if the provider accepts the key, otherwise why not. Listing models costs nothing."""
    try:
        if provider == "anthropic":
            async with anthropic.AsyncAnthropic(
                api_key=api_key, max_retries=0, timeout=15
            ) as client:
                await client.models.list(limit=1)
        else:
            await genai.Client(api_key=api_key).aio.models.list(config={"page_size": 1})
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        return "Anthropic did not accept this key."
    except anthropic.APIConnectionError:
        return "Anthropic could not be reached. Check the internet connection."
    except anthropic.APIStatusError as error:
        return f"Anthropic answered with HTTP {error.status_code}. Try again shortly."
    except genai_errors.ClientError as error:
        if error.code == 429:
            return "Google says this key is over its limit right now. Try again shortly."
        return "Google did not accept this key."
    except genai_errors.APIError as error:
        return f"Google answered with HTTP {error.code}. Try again shortly."
    except Exception:
        logger.exception("Checking a %s key failed", provider)
        return "The key could not be checked. Check the internet connection."
    return None
