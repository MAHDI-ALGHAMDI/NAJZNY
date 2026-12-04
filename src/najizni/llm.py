"""The local language model, served by Ollama."""

from __future__ import annotations

from . import doctor
from .config import Settings

# Long enough for a 25-minute transcript section plus the instructions.
# Ollama's own default (a few thousand tokens) would silently cut the text.
CONTEXT_TOKENS = 16_384


class LLMUnavailable(Exception):
    """Ollama is not running, or the chat model is not downloaded."""


def check_llm(settings: Settings, embeddings: bool = False) -> None:
    """Raise LLMUnavailable with a plain-language fix if a model can't be used.

    With `embeddings=True` the embedding model, needed for chat, is checked too.
    """
    installed = doctor.ollama_models(settings.ollama_url)
    if installed is None:
        raise LLMUnavailable(f"Ollama is not running. {doctor.OLLAMA_HELP}")
    needed = [settings.models.llm_model]
    if embeddings:
        needed.append(settings.models.embed_model)
    missing = [m for m in needed if not doctor.has_model(installed, m)]
    if missing:
        names = " and ".join(missing)
        verb = "is" if len(missing) == 1 else "are"
        pulls = " and ".join(f"ollama pull {m}" for m in missing)
        raise LLMUnavailable(f"{names} {verb} not downloaded yet. Run: {pulls}")


def build_chat_model(settings: Settings, temperature: float = 0.2):
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=settings.models.llm_model,
        base_url=settings.ollama_url,
        temperature=temperature,
        num_ctx=CONTEXT_TOKENS,
    )


def build_embeddings(settings: Settings):
    from langchain_ollama import OllamaEmbeddings

    return OllamaEmbeddings(model=settings.models.embed_model, base_url=settings.ollama_url)
