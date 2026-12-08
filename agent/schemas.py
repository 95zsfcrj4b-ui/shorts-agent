"""Data shapes Claude must return (validated JSON)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class IdeaOut(BaseModel):
    title: str = Field(description="Working title, <= 70 chars")
    subject: str = Field(description="Main company/product/industry, e.g. 'Costco'")
    angle: str = Field(description="The specific point of view or surprising takeaway")
    format: str
    hook_style: str
    why_now: str = Field(description="Why this is interesting now (trend, news, season) or 'evergreen'")


class IdeaList(BaseModel):
    ideas: list[IdeaOut]


class Bar(BaseModel):
    label: str
    value: float


class Visual(BaseModel):
    kind: Literal["stock", "stat", "list", "bars", "title"] = Field(
        description="stock = stock video clip; stat = one big number; list = 2-4 short bullet items; "
                    "bars = simple bar chart; title = short punchy text")
    stock_query: str = Field(description="For 'stock': 2-4 word footage search, e.g. 'warehouse store aisle'. "
                                         "No brand names or logos. Empty otherwise.")
    big_text: str = Field(description="For stat/title: the big text, e.g. '$1.50'. Empty otherwise.")
    sub_text: str = Field(description="For stat/title/bars: short label under it. Empty otherwise.")
    items: list[str] = Field(description="For 'list': 2-4 items, max 5 words each. Empty otherwise.")
    bars: list[Bar] = Field(description="For 'bars': 2-5 bars. Empty otherwise.")
    unit: str = Field(description="For 'bars': unit like '$', '%', or '₹ cr' (rupees crore). Empty otherwise.")


class Scene(BaseModel):
    narration: str = Field(description="Exact words spoken in this scene (1-2 sentences)")
    visual: Visual


class Source(BaseModel):
    claim: str
    url: str


class Script(BaseModel):
    hook: str = Field(description="The first sentence, spoken in the first ~2 seconds. Max 12 words.")
    scenes: list[Scene] = Field(description="4-8 scenes. Scene 1 narration starts with the hook. "
                                            "Last scene contains the payoff and call to action.")
    cta: str = Field(description="Call to action sentence used at the end (also included in last scene)")
    sources: list[Source] = Field(description="Every factual number/claim with a source URL from the research")
    youtube_title: str = Field(description="<= 70 chars, curiosity-driven, no clickbait lies, no hashtags")
    youtube_description: str = Field(description="2-3 sentences + 'Sources:' list of URLs")
    youtube_tags: list[str] = Field(description="8-15 tags")
    instagram_caption: str = Field(description="1-3 lines with a question to drive comments, no hashtags")
    instagram_hashtags: list[str] = Field(description="5-10 hashtags without '#'")
    thumbnail_text: str = Field(description="2-5 word cover text, e.g. 'THE $1.50 TRAP'")
    uses_realistic_ai_imagery: bool = Field(description="Always false unless AI-generated realistic imagery is used")
