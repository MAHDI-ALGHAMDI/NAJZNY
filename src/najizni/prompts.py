"""Prompts for the local language model."""

from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate

LANGUAGE_NAMES = {"ar": "Arabic", "en": "English"}


def language_name(code: str) -> str:
    return LANGUAGE_NAMES.get(code, "the same language as the text")


_RULES = (
    "The text may be an automatic transcript with recognition errors: fix obvious "
    "mistakes silently. Use only information from the text. Never invent facts, "
    "names or numbers. Write in {language}."
)

SECTION_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "You summarize part {part} of {parts} of a {kind}. " + _RULES + "\n"
     "Answer with a short paragraph (3-6 sentences), then up to 5 bullet points "
     "with the key ideas. No heading, no introduction."),
    ("human", "{text}"),
])

COLLAPSE_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "These are summaries of consecutive parts of one {kind}. Merge them into one "
     "shorter summary that keeps every important idea, in order. " + _RULES),
    ("human", "{text}"),
])

FINAL_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "Below are summaries of every part of a {kind}, in order. Write the overall "
     "summary of the whole {kind} in the requested structure. " + _RULES),
    ("human", "{text}"),
])
