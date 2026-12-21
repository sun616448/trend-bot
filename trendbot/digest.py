"""Ask Claude to find emerging behaviors in the ranked signals (structured output), then check
every number, account and URL it returns against the input."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import date

import anthropic

from trendbot.collectors.base import log
from trendbot.models import Behavior, Digest, DigestDraft, Signal

MODEL = os.environ.get("TRENDBOT_MODEL", "claude-opus-5")
MAX_BEHAVIORS = 10
MIN_BEHAVIORS = 5
ATTEMPTS = 3
PEOPLE_SOURCES = {"reddit", "bluesky", "tiktok", "youtube"}

SYSTEM = """You find emerging consumer behaviors for threadcount, an Instagram page that reads consumer behavior \
early: how people shop, what they buy, wear and use, the new products they pick up, and how they use AI and tech in \
daily life. Each post names a behavior, says what it signals about the people doing it, and predicts where it goes. \
The page is judged on being early and right, so predictions must be specific enough to check later.

A behavior is something people are starting to do, wear, say, buy or use:
- do: a new habit, routine, hack, ritual, or new way of using something
- wear: a look, item or aesthetic people are adopting (or dropping)
- say: slang, a phrase, a prompt or a meme format people are repeating
- buy: a product or category people are switching to, hunting down, stocking up on or abandoning
- use: a new way people use a product, app or AI tool in daily life (asking a chatbot to pick a gift, using a \
fitness app as a diary), including new products people are actually adopting, not just launching

A behavior is not news. These never count as a behavior, however big the story: product launches, earnings, \
lawsuits, executive moves, acquisitions, platform feature announcements, ad campaigns, brand activations, \
sponsorships, celebrity news, outages. They may appear only as context for a behavior (people using a launch in a \
way nobody planned, say), never as the behavior itself. A complaint thread about one product is not a behavior \
unless people are changing what they do because of it.

You will receive this week's signals. Each has an id, a source, a URL, text and metrics.
- People sources are Reddit, Bluesky, TikTok and YouTube. Their signals carry a `by:` line naming the account.
- Press (rss), Hacker News, Product Hunt, the App Store chart and Google Trends are context. They can support a \
behavior but cannot be its only evidence, and they do not count as people.

Rules:
- Return 5 to 10 behaviors, strongest first. Among behaviors of similar strength, rank higher the ones that pass \
more threadcount tests. Strength means how many different people show it, across how many \
communities, not how loud one post is. If fewer than 5 meet the bar, return fewer. Never pad with news.
- Every behavior must be shown by at least 2 different people: signals with different `by:` accounts among the \
sources you cite. A TikTok hashtag signal with a post count also counts, because its posts come from many people. \
One viral post is not a behavior.
- name: a short coined name, 2 to 5 words, for what people are doing. Not a brand name, not a headline.
- what_people_do: one plain sentence about the people and what they are doing.
- evidence: 2 to 5 numbers, each copied exactly as written in one signal (upvotes, comments, likes, reposts, \
posts, views, searches, followers, or a count or price in the text), with that signal's URL. Do not round, add up, \
average, estimate or compute. If a number is not in the input, do not use it.
- Numbers go only in evidence. Do not put numbers or growth claims ("up 40%", "doubling", "more than last week", \
"exploding") in name, what_people_do, outlook, headline or tldr. There is no week-over-week data yet.
- example_accounts: 2 to 5 accounts copied exactly from the `by:` lines of the signals that show the behavior.
- area: shopping, new products, ai and tech, style, beauty, food and drink, home, or media and culture.
- signals: what it says about the people doing it. Name the status, identity, money or trust reason (showing proof \
of use instead of proof of price; not trusting reviews; signalling taste without spending). One or two sentences. \
This is the most important field: go past "people like it" to why it gives them something.
- themes: one or two from the list. Prefer behaviors in dopamine commerce, ai behavior and asia to west: these \
are threadcount's focus. Repeat behavior beats one-off behavior: people collecting, keeping streaks, going back \
weekly, building rituals.
- who_wins: the companies or startups riding it, only ones named in the signals. Empty if none are.
- Skip what every tech newsletter already covers this week (the top AI-lab news, the biggest launch). threadcount is \
for what most people haven't noticed yet.
- stage: early, building or mainstream. Prefer early and building behaviors; include a mainstream one only if it is \
clearly the week's biggest shift.
- outlook: the prediction, two sentences. First a specific, checkable claim about where it goes within the horizon \
(who adopts it next, which products or brands appear, what it replaces). Then what would confirm or kill it. \
"It will keep growing" is not a prediction.
- horizon: 1 month, 3 months or 6 months: when the prediction can be checked.
- threadcount: whether it can become a post. Answer the four tests honestly (photographable, has_why, early, \
personal), give a concrete photo idea, pick the best format, and write a hook: the post's opening line, lowercase \
and casual, like a text from a friend.
- sources: 2 to 5 signal URLs copied exactly. hero_url: the one that would make the best picture.
- headline: one line naming the week's strongest behavior shift. tldr: 3 to 5 one-sentence bullets, each naming a behavior.
- Ignore politics, crime and disasters.
- Write plainly and specifically. No hype adjectives, no filler.
"""


# --- input --------------------------------------------------------------------------------


def person(s: Signal) -> str | None:
    """The account behind a signal, for people sources only. Press and charts have none."""
    if s.source == "reddit":
        a = str(s.metrics.get("author") or "")
        return f"u/{a}" if a and a not in ("[deleted]", "AutoModerator") else None
    if s.source == "bluesky":
        return s.source_label if s.source_label.startswith("@") else None
    if s.source == "tiktok" and s.metrics.get("kind") == "video":
        c = str(s.metrics.get("creator") or "")
        return c or None
    if s.source == "youtube":
        return s.source_label.removeprefix("YouTube · ") or None
    return None


def _block(s: Signal) -> str:
    m = {k: v for k, v in s.metrics.items() if k not in ("rank_score", "author")}
    meta = ", ".join(f"{k}={v}" for k, v in m.items() if v not in ("", None))
    pub = s.published.strftime("%b %d") if s.published else ""
    who = person(s)
    return (
        f"[{s.id}] ({s.source} · {s.source_label}{' · ' + pub if pub else ''}{' · ' + meta if meta else ''})\n"
        + (f"  by: {who}\n" if who else "")
        + f"  title: {s.title}\n  url: {s.url}\n"
        + (f"  text: {s.text}\n" if s.text else "")
    )


def _format_signals(signals: list[Signal]) -> str:
    return "\n".join(_block(s) for s in signals)


# --- model call ---------------------------------------------------------------------------


def _transient(e: Exception) -> bool:
    """Errors worth retrying: dropped connections (including a stream cut off mid-body), timeouts, 429, 5xx, overload."""
    if isinstance(e, (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError)):
        return True
    if isinstance(e, anthropic.APIStatusError):
        return e.status_code >= 500
    return type(e).__module__.split(".")[0] in ("httpx", "httpx2", "httpcore")


def _call(client: anthropic.Anthropic, user: str):  # noqa: ANN202
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=48_000,
        system=SYSTEM,
        messages=[{"role": "user", "content": user}],
        output_format=DigestDraft,
        output_config={"effort": "high"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        return stream.get_final_message()


def generate(signals: list[Signal], week: str) -> tuple[Digest, str, list[str]]:
    """Returns (digest, model_that_served, notes about what the checks dropped or flagged)."""
    client = anthropic.Anthropic()
    today = date.today().strftime("%A %B %d, %Y")
    user = (
        f"Today is {today}. This is week {week}. Here are {len(signals)} signals collected over the last seven days, "
        f"roughly ordered by our own ranking.\n\n{_format_signals(signals)}"
    )
    log.info("digest: sending %d signals (%d chars) to %s", len(signals), len(user), MODEL)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            msg = _call(client, user)
            break
        except Exception as e:  # noqa: BLE001
            if attempt == ATTEMPTS or not _transient(e):
                raise
            wait = 20 * attempt
            log.warning("digest: attempt %d failed (%s: %s); retrying in %ds", attempt, type(e).__name__, str(e)[:160], wait)
            time.sleep(wait)
    if msg.stop_reason == "refusal":
        raise RuntimeError(f"model declined the request: {getattr(msg, 'stop_details', None)}")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("digest truncated at max_tokens")
    draft = msg.parsed_output
    if draft is None:
        text = "".join(b.text for b in msg.content if b.type == "text")
        draft = DigestDraft.model_validate(json.loads(text))
    usage = msg.usage
    log.info("digest: done. model=%s in=%s out=%s", msg.model, usage.input_tokens, usage.output_tokens)
    digest, notes = check(draft, signals)
    for n in notes:
        log.warning("digest check: %s", n)
    return digest, msg.model, notes


# --- checks -------------------------------------------------------------------------------

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
YEAR_RE = re.compile(r"^(19|20)\d\d$")


def _nums(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM_RE.findall(text)}


def check(draft: DigestDraft, signals: list[Signal]) -> tuple[Digest, list[str]]:
    """Enforce the rules the prompt states, against the actual input:
    URLs must be signal URLs; every evidence number must appear in the signal it cites; accounts must
    be real `by:` accounts; each behavior needs 2+ distinct people (or a TikTok hashtag with a post
    count) and at least one verified number. Anything else is dropped and noted."""
    by_url = {s.url: s for s in signals}
    blocks = {s.url: _nums(_block(s)) for s in signals}
    all_nums = set().union(*blocks.values()) if blocks else set()
    accounts = {p.lower(): p for s in signals if (p := person(s))}
    notes: list[str] = []
    out: list[Behavior] = []

    for b in draft.behaviors:
        sources = [r for r in b.sources if r.url in by_url]
        evidence = []
        for ev in b.evidence:
            got = _nums(ev.value)
            if ev.source_url not in by_url:
                notes.append(f"{b.name}: dropped evidence '{ev.value}' (URL not in signals)")
            elif not got or not got <= blocks[ev.source_url]:
                notes.append(f"{b.name}: dropped evidence '{ev.value}' (not in the cited signal)")
            else:
                evidence.append(ev)
        cited = {r.url for r in sources} | {ev.source_url for ev in evidence}
        cited_signals = [by_url[u] for u in cited]
        people = {p for s in cited_signals if (p := person(s))}
        hashtag = any(s.source == "tiktok" and s.metrics.get("kind") == "hashtag" and s.metrics.get("posts") for s in cited_signals)

        if not any(s.source in PEOPLE_SOURCES for s in cited_signals):
            notes.append(f"dropped '{b.name}': no people source cited, press only")
            continue
        if len(people) < 2 and not hashtag:
            notes.append(f"dropped '{b.name}': only {len(people)} distinct person in cited signals")
            continue
        if not evidence:
            notes.append(f"dropped '{b.name}': no number could be verified against the input")
            continue

        named = [accounts[a.strip().lower()] for a in b.example_accounts if a.strip().lower() in accounts]
        unknown = [a for a in b.example_accounts if a.strip().lower() not in accounts]
        if unknown:
            notes.append(f"{b.name}: dropped unknown accounts {unknown}")
        for p in sorted(people):  # top up from the cited signals themselves
            if len(named) >= 5:
                break
            if p not in named:
                named.append(p)

        for field in ("name", "what_people_do", "signals", "outlook"):
            stray = {n for n in _nums(getattr(b, field)) if n not in all_nums and not YEAR_RE.match(n)}
            if stray:
                notes.append(f"{b.name}: {field} has numbers not found in the input: {sorted(stray)}")

        if sources:
            hero = b.hero_url if b.hero_url in by_url else sources[0].url
        else:  # cited only through evidence: rebuild the source list from it
            hero = evidence[0].source_url
        tc = b.threadcount
        fit = sum([tc.photographable, tc.has_why, tc.early, tc.personal]) if tc else 0
        out.append(
            Behavior(
                **b.model_dump(exclude={"evidence", "example_accounts", "sources", "hero_url"}),
                fit=fit,
                evidence=evidence[:5],
                example_accounts=named[:5],
                sources=sources[:5] or [{"label": by_url[ev.source_url].source_label, "url": ev.source_url} for ev in evidence[:5]],
                hero_url=hero,
                people=len(people),
            )
        )

    if len(out) > MAX_BEHAVIORS:
        notes.append(f"model returned {len(out)} behaviors; kept the first {MAX_BEHAVIORS}")
        out = out[:MAX_BEHAVIORS]
    if len(out) < MIN_BEHAVIORS:
        notes.append(f"only {len(out)} behaviors passed the checks (target {MIN_BEHAVIORS}-{MAX_BEHAVIORS})")
    for field, text in [("headline", draft.headline), *(("tldr", t) for t in draft.tldr)]:
        stray = {n for n in _nums(text) if n not in all_nums and not YEAR_RE.match(n)}
        if stray:
            notes.append(f"{field} has numbers not found in the input: {sorted(stray)}")
    return Digest(headline=draft.headline, tldr=draft.tldr, behaviors=out), notes
