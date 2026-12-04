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

EXAM_LEVELS = {
    "easy": "Easy: check that the student remembers the main facts and definitions.",
    "medium": "Medium: check that the student understands the ideas, not only the words.",
    "hard": "Hard: ask the student to apply, compare or explain the ideas in a new case.",
}

EXAM_TYPES = {
    "mcq": "all multiple choice (type mcq)",
    "short": "all short answer (type short)",
    "mixed": "about two thirds multiple choice (type mcq), the rest short answer (type short)",
}

EXAM_PROMPT = ChatPromptTemplate.from_messages([
    ("system", (
     "You write exam questions for a student, about part {part} of {parts} of a {kind}. "
     "Write exactly {count} questions: {types}. {level}\n"
     "Each question tests one important idea of the text (a definition, a cause, a "
     "comparison, a result), never trivia such as who spoke or the exact wording. "
     "Multiple choice: exactly 4 options of similar length, one clearly correct and "
     "three plausible wrong ones; never 'all of the above' or 'none of the above'. "
     "The answer field copies the correct option exactly. Short answer: the answer "
     "field is a model answer in 1-3 sentences. "
     "Do not refer to 'the text' or 'the lecture' in the question itself. " + _RULES)),
    ("human", "{text}"),
])
