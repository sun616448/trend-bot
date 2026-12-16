from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

Source = Literal[
    "reddit", "bluesky", "google_trends", "hackernews", "producthunt",
    "appstore", "rss", "tiktok", "youtube",
]


class Signal(BaseModel):
    """One thing people are talking about, from one source."""

    id: str
    source: Source
    source_label: str          # e.g. "r/SkincareAddiction", "Adweek", "TikTok Creative Center"
    title: str
    url: str
    text: str = ""             # body / snippet / description, trimmed
    published: datetime | None = None
    score: float = 0.0         # raw engagement number from the source (upvotes, points, views...)
    rank: int | None = None    # position in the source's own ranking, 1 = top
    metrics: dict[str, float | int | str] = Field(default_factory=dict)
    image_url: str | None = None
    tags: list[str] = Field(default_factory=list)

    @staticmethod
    def make_id(source: str, url: str) -> str:
        return hashlib.sha1(f"{source}|{url}".encode()).hexdigest()[:12]


class SourceRef(BaseModel):
    label: str = Field(description="Where this came from, e.g. 'r/SkincareAddiction' or 'Adweek'")
    url: str = Field(description="Exact URL copied from the signals provided")


class DigestItem(BaseModel):  # legacy (SectionDigest)
    title: str = Field(description="Short, specific headline. Name the product, brand, campaign or format.")
    summary: str = Field(description="Two to four sentences: what it is and why people are talking about it this week.")
    why_it_matters: str = Field(description="One or two sentences: the takeaway for someone in marketing or product.")
    what_people_say: list[str] = Field(
        default_factory=list,
        description="Up to three short paraphrases or quotes of real reactions from the signals. Empty if none.",
    )
    momentum: Literal["breaking", "rising", "peaking", "steady"] = Field(
        description="breaking = first appeared this week; rising = growing; peaking = everywhere right now; steady = ongoing"
    )
    tags: list[str] = Field(default_factory=list, description="Two to five lowercase tags, e.g. 'beauty', 'collab', 'ai'")
    hero_url: str | None = Field(
        default=None,
        description="Best single URL to screenshot as the visual for this item: a product page, campaign page, or post. Must be one of the signal URLs.",
    )
    sources: list[SourceRef] = Field(description="One to five signals that back this item. URLs must be copied exactly from the input.")


SectionKey = Literal["products", "digital", "campaigns", "culture"]


class DigestSection(BaseModel):
    key: SectionKey
    title: str = Field(description="Section title. Use 'Consumer products', 'Digital', 'Campaigns', 'Culture'.")
    items: list[DigestItem]


class UpcomingEvent(BaseModel):
    name: str
    when: str = Field(description="Approximate date or date range, e.g. 'Oct 31' or 'late September'")
    angle: str = Field(description="One sentence on how brands typically show up, or what to watch for")


class SectionDigest(BaseModel):
    """Weeks up to 2026-W50: four news-style sections. Kept so archived weeks still load and render."""

    headline: str = Field(description="One line that captures the week. No colon-style titles.")
    tldr: list[str] = Field(description="Three to five one-sentence bullets summarising the week")
    sections: list[DigestSection] = Field(description="Exactly four sections in order: products (consumer products, physical or digital), digital (platforms and AI), campaigns, culture")
    radar: list[UpcomingEvent] = Field(description="Three to six events, launches or cultural moments coming in the next three weeks that brands will activate around")


# --- behavior digest (2026-W51 on) -----------------------------------------------------------
# The model writes BehaviorDraft / DigestDraft. Code checks every number, account and URL against
# the input and fills the computed fields on Behavior (people, growth, status).

Category = Literal["do", "wear", "say", "buy"]


class Evidence(BaseModel):
    metric: str = Field(description="What the number measures, e.g. 'upvotes on the r/MakeupAddiction post' or 'TikTok posts for #cleangirl in 7 days'")
    value: str = Field(description="The number exactly as it is written in the signal, e.g. '2,035' or '37.7K'. Never rounded, summed or estimated.")
    source_url: str = Field(description="URL of the signal the number comes from, copied exactly")


class BehaviorDraft(BaseModel):
    name: str = Field(description="Short coined name for the behavior, 2-5 words. Names what people do, not a brand or a news story.")
    what_people_do: str = Field(description="One sentence: what people are starting to do, wear, say or buy. No numbers.")
    category: Category = Field(description="do | wear | say | buy")
    evidence: list[Evidence] = Field(description="Two to five numbers copied from the signals, each with its signal URL")
    example_accounts: list[str] = Field(description="Two to five accounts copied from the 'by:' line of signals that show the behavior")
    outlook: str = Field(description="Two sentences: where this goes next, and what would confirm or kill it. No numbers.")
    hero_url: str | None = Field(default=None, description="Best single signal URL to picture this behavior. Must be one of the signal URLs.")
    sources: list[SourceRef] = Field(description="Two to five signals that show the behavior. URLs copied exactly from the input.")


class Behavior(BehaviorDraft):
    people: int = 0                                   # distinct people across cited signals (computed)
    growth: dict[str, float | int | str] | None = None  # week over week, from stored history: not built yet, always None
    status: Literal["new", "growing", "steady", "fading"] | None = None  # computed from growth once it exists


class DigestDraft(BaseModel):
    headline: str = Field(description="One line naming the week's strongest behavior shift. No colon-style titles, no numbers.")
    tldr: list[str] = Field(description="Three to five one-sentence bullets, each naming one of the behaviors. No numbers.")
    behaviors: list[BehaviorDraft] = Field(description="Five to ten behaviors, strongest first. Fewer only if the signals are thin; never pad with news.")


class Digest(BaseModel):
    headline: str
    tldr: list[str]
    behaviors: list[Behavior]


class WeekRecord(BaseModel):
    """Everything persisted for one week, in data/digests/<week>.json."""

    week: str                  # ISO week, e.g. 2026-W38
    generated_at: datetime
    model: str | None = None
    digest: Digest | SectionDigest | None = None   # SectionDigest for archived weeks up to 2026-W50
    signal_count: int = 0
    source_counts: dict[str, int] = Field(default_factory=dict)
    media: dict[str, str] = Field(default_factory=dict)   # item key ("b:0", or "products:0" for old weeks) -> image file
    notes: list[str] = Field(default_factory=list)        # collector warnings etc.
    digest_notes: list[str] = Field(default_factory=list) # what the checks in digest.py dropped or flagged


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
