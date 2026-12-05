"""Shapes of the structured answers the language model must return.

Ollama enforces these JSON schemas while it generates, so even small local
models return valid, complete results.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Term(BaseModel):
    term: str = Field(description="A term the lecture defines or explains")
    meaning: str = Field(description="Its meaning, in one sentence")


class ActionItem(BaseModel):
    task: str = Field(description="What has to be done")
    owner: str | None = Field(default=None, description="Who will do it, if said")
    due: str | None = Field(default=None, description="Deadline, if said")


class LectureSummary(BaseModel):
    summary: str = Field(description="One paragraph, 5-8 sentences, covering the whole lecture")
    key_points: list[str] = Field(description="5-10 main ideas, one sentence each")
    terms: list[Term] = Field(
        default_factory=list,
        description="Terms defined or explained in the lecture; empty if none",
    )


class MeetingSummary(BaseModel):
    summary: str = Field(description="One paragraph, 4-6 sentences, covering the whole meeting")
    key_points: list[str] = Field(description="Main topics discussed, one sentence each")
    decisions: list[str] = Field(default_factory=list, description="Decisions that were made")
    action_items: list[ActionItem] = Field(default_factory=list, description="Tasks agreed on")


class ExamQuestion(BaseModel):
    type: Literal["mcq", "short"] = Field(description="mcq = multiple choice, short = short answer")
    question: str = Field(description="The question, complete and clear on its own")
    options: list[str] = Field(
        default_factory=list,
        description="For mcq: exactly 4 different options, one of them correct. For short: empty",
    )
    answer: str = Field(
        description="For mcq: the correct option, copied exactly. "
                    "For short: a model answer in 1-3 sentences",
    )
    explanation: str = Field(description="One sentence: why this is the answer, from the text")


class QuestionSet(BaseModel):
    questions: list[ExamQuestion]
