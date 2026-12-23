"""Build the trend map's items (site/map.html) from the digests, the threadcount
post briefs and the hand-added items in data/map.json."""
from __future__ import annotations

import json
import re
from pathlib import Path

FIRST_WEEK = "2026-W51"  # first week in the behavior format
BRANCHES = ["behavior", "design", "interest", "headline", "reflect"]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def _merge(items: dict[str, dict], item: dict) -> None:
    old = items.get(item["key"])
    if not old:
        items[item["key"]] = item
        return
    old["weeks"] = sorted(set(old["weeks"]) | set(item["weeks"]))
    seen = {l["url"] for l in old["links"]}
    old["links"] += [l for l in item["links"] if l["url"] not in seen]
    if item.get("detail"):
        old["detail"] = item["detail"]


def build_items(data: Path) -> list[dict]:
    items: dict[str, dict] = {}
    for p in sorted((data / "digests").glob("*.json")):
        week = p.stem
        if week < FIRST_WEEK:
            continue
        rec = json.loads(p.read_text())
        behaviors = (rec.get("digest") or {}).get("behaviors")
        if not isinstance(behaviors, list):
            continue
        page = {"label": f"Trend Pulse {week}", "url": f"weeks/{week}.html"}
        for b in behaviors:
            links = [page]
            links += [{"label": f"{e['value']} {e['metric']}", "url": e["source_url"]} for e in b.get("evidence", [])]
            links += [{"label": s["label"], "url": s["url"]} for s in b.get("sources", [])]
            detail = "\n\n".join(x for x in [b.get("what_people_do", ""), f"Look ahead: {b['outlook']}" if b.get("outlook") else ""] if x)
            _merge(items, {"key": f"b:{slug(b['name'])}", "branch": "behavior", "title": b["name"], "detail": detail,
                           "weeks": [week], "links": links, "tag": b.get("category", "")})
        tc = data / "threadcount" / f"{week}.json"
        if tc.exists():
            for br in json.loads(tc.read_text()).get("briefs", [])[:3]:
                if not br.get("hook"):
                    continue
                ev = (br.get("evidence") or [{}])[0]
                proof = f" Proof: {ev['value']} {ev['metric']}." if ev.get("value") else ""
                links = ([{"label": "Lead post", "url": br["hero_url"]}] if br.get("hero_url") else []) + [page]
                _merge(items, {"key": f"h:{slug(br['hook'])}", "branch": "headline", "title": br["hook"],
                               "detail": f"From the behavior \"{br['name']}\".{proof}", "weeks": [week], "links": links})
    manual = data / "map.json"
    if manual.exists():
        for it in json.loads(manual.read_text()).get("items", []):
            if it.get("branch") not in BRANCHES or not it.get("title"):
                continue
            _merge(items, {"key": it.get("key") or f"{it['branch'][0]}:{slug(it['title'])}", "branch": it["branch"],
                           "title": it["title"], "detail": it.get("detail", ""), "weeks": list(it.get("weeks", [])),
                           "links": [l for l in it.get("links", []) if l.get("url")]})
    return list(items.values())
