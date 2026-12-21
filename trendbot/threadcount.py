"""Hand-offs from the weekly digest to threadcount (the Instagram page, built in ../threadcount):

- data/threadcount/<week>.json: post briefs for behaviors that pass at least 3 of the 4 threadcount tests.
  threadcount's /new-post command reads these.
- data/predictions.json: every behavior's prediction with the date it can be checked, so the page can
  later score itself on being right. Status stays "open" until someone marks it right / wrong / unclear.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from trendbot.models import Digest, WeekRecord

MIN_FIT = 3
HORIZON_DAYS = {"1 month": 30, "3 months": 91, "6 months": 182}


def _week_monday(week: str) -> date:
    y, w = week.split("-W")
    return date.fromisocalendar(int(y), int(w), 1)


def export(rec: WeekRecord, data: Path) -> None:
    d = rec.digest
    if not isinstance(d, Digest):
        return
    briefs = []
    for i, b in enumerate(d.behaviors):
        tc = b.threadcount
        if not tc or b.fit < MIN_FIT:
            continue
        img = rec.media.get(f"b:{i}")
        briefs.append({
            "week": rec.week,
            "rank": i + 1,
            "name": b.name,
            "what_people_do": b.what_people_do,
            "signals": b.signals,
            "prediction": b.outlook,
            "horizon": b.horizon,
            "stage": b.stage,
            "themes": b.themes,
            "who_wins": b.who_wins,
            "area": b.area,
            "category": b.category,
            "fit": b.fit,
            "tests": {k: getattr(tc, k) for k in ("photographable", "has_why", "early", "personal")},
            "format": tc.format,
            "hook": tc.hook,
            "photo_idea": tc.photo_idea,
            "hero_url": b.hero_url,
            "hero_image": f"data/media/{rec.week}/{img}" if img else None,
            "evidence": [e.model_dump() for e in b.evidence],
            "sources": [s.model_dump() for s in b.sources],
        })
    out = data / "threadcount" / f"{rec.week}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"week": rec.week, "min_fit": MIN_FIT, "briefs": briefs}, indent=1, ensure_ascii=False))

    ledger_path = data / "predictions.json"
    ledger = json.loads(ledger_path.read_text()) if ledger_path.exists() else []
    ledger = [p for p in ledger if p.get("week") != rec.week]  # re-runs replace that week's entries
    start = _week_monday(rec.week)
    for b in d.behaviors:
        if not b.horizon:
            continue
        ledger.append({
            "week": rec.week,
            "behavior": b.name,
            "prediction": b.outlook,
            "horizon": b.horizon,
            "check_by": (start + timedelta(days=HORIZON_DAYS[b.horizon])).isoformat(),
            "status": "open",
        })
    ledger.sort(key=lambda p: (p["week"], p["behavior"]))
    ledger_path.write_text(json.dumps(ledger, indent=1, ensure_ascii=False))
