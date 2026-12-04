"""The local language model, served by Ollama."""

from __future__ import annotations

from . import doctor
from .config import Settings

# Long enough for a 25-minute transcript section plus the instructions.
# Ollama's own default (a few thousand tokens) would silently cut the text.
CONTEXT_TOKENS = 16_384


class LLMUnavailable(Exception):
    """Ollama is not running, or the chat model is not downloaded."""


def check_llm(settings: Settings) -> None:
    """Raise LLMUnavailable with a plain-language fix if the model can't be used."""
    installed = doctor.ollama_models(settings.ollama_url)
    if installed is None:
        raise LLMUnavailable(f"Ollama is not running. {doctor.OLLAMA_HELP}")
    model = settings.models.llm_model
    if not doctor.has_model(installed, model):
        raise LLMUnavailable(f"The model {model} is not downloaded yet. Run: ollama pull {model}")


def build_chat_model(settings: Settings, temperature: float = 0.2):
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=settings.models.llm_model,
        base_url=settings.ollama_url,
        temperature=temperature,
        num_ctx=CONTEXT_TOKENS,
    )
