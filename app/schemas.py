"""Data contracts shared by every part of the app.

Agree on these first. If you need to change one, tell the team.
"""
from pydantic import BaseModel, Field


class Chunk(BaseModel):
    """One piece of the user's experience: usually one bullet or one project."""
    id: str
    text: str
    source_doc: str
    section: str = ""   # e.g. "experience", "projects", "education"
    role: str = ""      # e.g. "Data Scientist, Acme Corp"
    date: str = ""      # e.g. "2021 - 2024"


class Requirements(BaseModel):
    """What the job posting asks for. Produced by extract.py."""
    title: str = ""
    company: str = ""
    seniority: str = ""
    must_have: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)

    def items(self) -> list[tuple[str, str]]:
        """All requirements as (text, kind) pairs."""
        out = [(r, "must_have") for r in self.must_have]
        out += [(r, "tool") for r in self.tools]
        out += [(r, "nice_to_have") for r in self.nice_to_have]
        return out


class Match(BaseModel):
    """Best evidence found for one requirement. Produced by match.py."""
    requirement: str
    kind: str
    chunks: list[Chunk] = Field(default_factory=list)
    scores: list[float] = Field(default_factory=list)
    score: float = 0.0     # best similarity score
    covered: bool = False
    # Set when the posting lists this tool as an option next to one the person has
    # ("AWS, GCP, or Azure": gcp -> "aws"). Not a gap, but not covered either.
    alternative_to: str = ""


class Bullet(BaseModel):
    text: str
    source_id: str   # id of the Chunk this bullet comes from


class Experience(BaseModel):
    role: str
    org: str = ""
    dates: str = ""
    bullets: list[Bullet] = Field(default_factory=list)


class ResumeJSON(BaseModel):
    name: str = ""
    contact: str = ""
    summary: str = ""
    experience: list[Experience] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)


class CoverLetterJSON(BaseModel):
    name: str = ""
    contact: str = ""
    recipient: str = "Hiring Manager"
    company: str = ""
    paragraphs: list[str] = Field(default_factory=list)
    closing: str = "Sincerely,"
