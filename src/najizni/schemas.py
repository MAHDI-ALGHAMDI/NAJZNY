"""Shapes of the structured answers the language model must return.

Ollama enforces these JSON schemas while it generates, so even small local
models return valid, complete results.
"""

from __future__ import annotations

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
