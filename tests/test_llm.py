import pytest

from najizni import config, llm


def settings():
    models = config.ModelChoice("medium", "cpu", "int8", "qwen2.5:7b", "bge-m3")
    return config.Settings(None, "http://localhost:11434", models)


def test_ollama_not_running(monkeypatch):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: None)
    with pytest.raises(llm.LLMUnavailable, match="not running"):
        llm.check_llm(settings())


def test_model_missing(monkeypatch):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: ["bge-m3:latest"])
    with pytest.raises(llm.LLMUnavailable, match="ollama pull qwen2.5:7b"):
        llm.check_llm(settings())


def test_model_ready(monkeypatch):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: ["qwen2.5:7b"])
    llm.check_llm(settings())


def test_chat_needs_the_embedding_model_too(monkeypatch):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: ["qwen2.5:7b"])
    with pytest.raises(llm.LLMUnavailable, match="ollama pull bge-m3"):
        llm.check_llm(settings(), embeddings=True)
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: [])
    with pytest.raises(llm.LLMUnavailable, match="are not downloaded"):
        llm.check_llm(settings(), embeddings=True)


def test_embeddings_use_ollama():
    emb = llm.build_embeddings(settings())
    assert emb.model == "bge-m3"


def test_chat_model_has_long_context():
    model = llm.build_chat_model(settings())
    assert model.model == "qwen2.5:7b"
    assert model.num_ctx == llm.CONTEXT_TOKENS
    assert model.base_url == "http://localhost:11434"
