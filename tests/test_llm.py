import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.prompts import ChatPromptTemplate

from najizni import config, llm
from najizni.schemas import QuestionSet


def settings():
    models = config.ModelChoice("medium", "cpu", "int8", "qwen2.5:7b", "bge-m3")
    return config.Settings(None, "http://localhost:11434", models)


def app_settings(chat="", embed="", url="http://localhost:1234/v1"):
    models = config.ModelChoice("medium", "cpu", "int8", chat, embed)
    return config.Settings(None, url, models, llm_engine="local_app")


LM_STUDIO = ["qwen2.5-7b-instruct", "text-embedding-bge-m3", "llama-3.1-8b-instruct"]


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


# ----- other local programs (LM Studio, llama.cpp, Jan) -----

def test_local_app_picks_its_loaded_models(monkeypatch):
    monkeypatch.setattr(llm.doctor, "app_models", lambda url: LM_STUDIO)
    s = llm.check_llm(app_settings(), embeddings=True)
    assert (s.models.llm_model, s.models.embed_model) == ("qwen2.5-7b-instruct",
                                                          "text-embedding-bge-m3")
    s = llm.check_llm(app_settings(chat="llama-3.1-8b-instruct"))
    assert s.models.llm_model == "llama-3.1-8b-instruct"


def test_local_app_problems_are_explained(monkeypatch):
    monkeypatch.setattr(llm.doctor, "app_models", lambda url: None)
    with pytest.raises(llm.LLMUnavailable, match="LM Studio is not running"):
        llm.check_llm(app_settings())
    monkeypatch.setattr(llm.doctor, "app_models", lambda url: [])
    with pytest.raises(llm.LLMUnavailable, match="No chat model is loaded"):
        llm.check_llm(app_settings())
    monkeypatch.setattr(llm.doctor, "app_models", lambda url: ["qwen2.5-7b-instruct"])
    with pytest.raises(llm.LLMUnavailable, match="needs an embedding model"):
        llm.check_llm(app_settings(), embeddings=True)
    with pytest.raises(llm.LLMUnavailable, match="gemma is not available"):
        llm.check_llm(app_settings(chat="gemma"))


def test_online_addresses_are_refused(monkeypatch):
    called = []
    monkeypatch.setattr(llm.doctor, "app_models", lambda url: called.append(url) or LM_STUDIO)
    with pytest.raises(llm.LLMUnavailable, match="only uses local models"):
        llm.check_llm(app_settings(url="https://api.openai.com/v1"))
    assert llm.list_models(app_settings(url="https://api.openai.com/v1")) is None
    assert called == []  # nothing was sent there


def test_list_models_per_engine(monkeypatch):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: ["qwen2.5:7b"])
    monkeypatch.setattr(llm.doctor, "app_models", lambda url: LM_STUDIO)
    assert llm.list_models(settings()) == ["qwen2.5:7b"]
    assert llm.list_models(app_settings()) == LM_STUDIO


def test_local_app_models_use_the_openai_compatible_client():
    s = app_settings(chat="qwen2.5-7b-instruct", embed="text-embedding-bge-m3")
    chat = llm.build_chat_model(s, temperature=0.7)
    assert type(chat).__name__ == "ChatOpenAI"
    assert chat.model_name == "qwen2.5-7b-instruct" and chat.temperature == 0.7
    assert chat.openai_api_base == "http://localhost:1234/v1"
    emb = llm.build_embeddings(s)
    assert type(emb).__name__ == "OpenAIEmbeddings"
    assert emb.model == "text-embedding-bge-m3" and emb.check_embedding_ctx_length is False


def test_embedding_names():
    assert llm.is_embedding_model("text-embedding-nomic-embed-text-v1.5")
    assert llm.is_embedding_model("bge-m3:latest")
    assert not llm.is_embedding_model("qwen2.5:7b")


# ----- structured answers -----

PROMPT = ChatPromptTemplate.from_messages([("human", "Questions about {text}")])
GOOD = {"questions": [{"type": "short", "question": "What is entropy?", "answer": "Disorder.",
                       "explanation": "From the text."}]}


class BrokenStructuredLLM:
    """Its structured output fails, as with some local programs; plain text works."""

    def __init__(self, reply):
        self.reply = reply
        self.seen = []

    def with_structured_output(self, schema):
        def fail(prompt_value):
            raise ValueError("could not parse")
        return fail

    def invoke(self, messages):
        self.seen.append(messages)
        return AIMessage(self.reply)


def test_structured_retries_with_plain_json():
    fake = BrokenStructuredLLM("Sure!\n```json\n" + json.dumps(GOOD) + "\n```")
    result = (PROMPT | llm.structured(fake, QuestionSet)).invoke({"text": "physics"})
    assert isinstance(result, QuestionSet) and result.questions[0].answer == "Disorder."
    asked = fake.seen[0][-1].content
    assert "JSON" in asked and '"questions"' in asked


def test_structured_gives_up_on_text_without_json():
    fake = BrokenStructuredLLM("I cannot do that.")
    with pytest.raises(ValueError, match="no JSON"):
        (PROMPT | llm.structured(fake, QuestionSet)).invoke({"text": "physics"})


def test_structured_accepts_a_dict():
    class DictLLM:
        def with_structured_output(self, schema):
            return lambda prompt_value: GOOD

    result = (PROMPT | llm.structured(DictLLM(), QuestionSet)).invoke({"text": "x"})
    assert result.questions[0].question == "What is entropy?"


def test_resolve_leaves_ollama_alone():
    s = settings()
    assert llm.resolve(s, []) is s
