"""The local language model: Ollama, or another program on this computer.

Two engines are supported:

* "ollama": Ollama's own API (langchain-ollama).
* "local_app": any program with an OpenAI-compatible server, such as
  LM Studio, the llama.cpp server or Jan (langchain-openai pointed at a
  local address; no key or account is involved).

Only local and home-network addresses are used (`config.is_local_url`), so
recordings and documents never leave the user's computers.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import replace

from . import doctor
from .config import Settings, is_local_url

log = logging.getLogger(__name__)

# Long enough for a 25-minute transcript section plus the instructions.
# Ollama's own default (a few thousand tokens) would silently cut the text.
# Other programs set this in their own settings (see the README).
CONTEXT_TOKENS = 16_384

# Words that mark an embedding model in a program's model list.
_EMBED_HINTS = ("embed", "bge", "e5-", "gte-", "minilm", "nomic")


class LLMUnavailable(Exception):
    """The model program is not running, not allowed, or lacks a model."""


def is_embedding_model(name: str) -> bool:
    return any(hint in name.lower() for hint in _EMBED_HINTS)


def list_models(settings: Settings) -> list[str] | None:
    """Models the chosen program offers, or None if it is not reachable."""
    if not is_local_url(settings.llm_url):
        return None
    if settings.llm_engine == "ollama":
        return doctor.ollama_models(settings.llm_url)
    return doctor.app_models(settings.llm_url)


def resolve(settings: Settings, installed: list[str] | None = None) -> Settings:
    """Fill in "automatic" model names for programs other than Ollama.

    Ollama gets the recommended models by name. Other programs name their
    models in their own way, so the first chat model and the first embedding
    model they report are used.
    """
    m = settings.models
    if settings.llm_engine == "ollama" or (m.llm_model and m.embed_model):
        return settings
    if installed is None:
        installed = list_models(settings) or []
    chat = next((n for n in installed if not is_embedding_model(n)), "")
    embed = next((n for n in installed if is_embedding_model(n)), "")
    return replace(settings, models=replace(m, llm_model=m.llm_model or chat,
                                            embed_model=m.embed_model or embed))


def check_llm(settings: Settings, embeddings: bool = False) -> Settings:
    """Raise LLMUnavailable with a plain-language fix if a model can't be used.

    With `embeddings=True` the embedding model, needed for chat, is checked too.
    Returns the settings with automatic model names filled in.
    """
    if not is_local_url(settings.llm_url):
        raise LLMUnavailable(
            f"{settings.llm_url} is not on this computer or your home network. "
            "Najizni only uses local models, so your files stay private. "
            "Change the address in Settings › AI models."
        )
    if settings.llm_engine == "ollama":
        _check_ollama(settings, embeddings)
        return settings
    return _check_app(settings, embeddings)


def _check_ollama(settings: Settings, embeddings: bool) -> None:
    installed = doctor.ollama_models(settings.llm_url)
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


def _check_app(settings: Settings, embeddings: bool) -> Settings:
    name = settings.engine_name
    installed = doctor.app_models(settings.llm_url)
    if installed is None:
        raise LLMUnavailable(
            f"{name} is not running at {settings.llm_url}. "
            "Open it and start its local server, then try again."
        )
    settings = resolve(settings, installed)
    m = settings.models
    if not m.llm_model:
        raise LLMUnavailable(f"No chat model is loaded in {name}. Load one there, then try again.")
    if m.llm_model not in installed:
        raise LLMUnavailable(f"{m.llm_model} is not available in {name}. "
                             "Load it there, or pick another model in Settings.")
    if embeddings:
        if not m.embed_model:
            raise LLMUnavailable(
                f"Chat needs an embedding model, and none is loaded in {name}. "
                "Load one (for example bge-m3 or nomic-embed-text), then try again."
            )
        if m.embed_model not in installed:
            raise LLMUnavailable(f"{m.embed_model} is not available in {name}. "
                                 "Load it there, or pick another model in Settings.")
    return settings


def build_chat_model(settings: Settings, temperature: float = 0.2):
    if settings.llm_engine == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.models.llm_model,
            base_url=settings.llm_url,
            temperature=temperature,
            num_ctx=CONTEXT_TOKENS,
        )
    from langchain_openai import ChatOpenAI

    settings = resolve(settings)
    # The key is required by the client library but ignored by local programs.
    return ChatOpenAI(model=settings.models.llm_model, base_url=settings.llm_url,
                      api_key="local", temperature=temperature, max_retries=1)


def build_embeddings(settings: Settings):
    if settings.llm_engine == "ollama":
        from langchain_ollama import OllamaEmbeddings

        return OllamaEmbeddings(model=settings.models.embed_model, base_url=settings.llm_url)
    from langchain_openai import OpenAIEmbeddings

    settings = resolve(settings)
    # check_embedding_ctx_length=False sends plain text: local programs do
    # their own tokenizing, and it avoids downloading OpenAI's tokenizer.
    return OpenAIEmbeddings(model=settings.models.embed_model, base_url=settings.llm_url,
                            api_key="local", check_embedding_ctx_length=False)


# ----- structured answers -----

_JSON_ONLY = (
    "Answer with one JSON object only, with no other text, that matches this "
    "JSON schema:\n{schema}"
)


def structured(llm, schema):
    """A runnable that returns `schema` objects from a chat model.

    First the program's own structured output is used. Some local programs
    or small models answer with text that does not parse; then the model is
    asked once more for plain JSON, which is read and checked here.
    """
    from langchain_core.runnables import RunnableLambda
    from langchain_core.runnables.base import coerce_to_runnable

    native = coerce_to_runnable(llm.with_structured_output(schema))

    def run(prompt_value):
        try:
            out = native.invoke(prompt_value)
            if isinstance(out, schema):
                return out
            if isinstance(out, dict):
                return schema.model_validate(out)
            log.warning("Structured output gave %s; asking for plain JSON", type(out).__name__)
        except Exception as exc:  # noqa: BLE001 - any failure here gets the plain-JSON retry
            log.warning("Structured output failed (%s); asking for plain JSON", exc)
        return _plain_json(llm, schema, prompt_value)

    return RunnableLambda(run)


def _plain_json(llm, schema, prompt_value):
    from langchain_core.messages import HumanMessage

    rule = _JSON_ONLY.format(schema=json.dumps(schema.model_json_schema(), ensure_ascii=False))
    reply = llm.invoke([*prompt_value.to_messages(), HumanMessage(rule)])
    return schema.model_validate(parse_json(getattr(reply, "content", reply)))


def parse_json(text) -> dict:
    """The JSON object in a model's reply, also inside ```json fences or prose."""
    if isinstance(text, list):  # content blocks
        text = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in text)
    text = str(text).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The model's answer has no JSON object.")
    return json.loads(text[start:end + 1])
