#!/usr/bin/env python3
"""Export the news log as the JSON contract that the website (and later the app) reads.

Contract: docs/features/site/contracts/feed.md. Reads the log, never writes to it.

  python scripts/export_site.py [OUT_DIR]     default: site/public/data
"""
from __future__ import annotations

import json
import shutil
import sys
import urllib.parse
from collections import Counter
from pathlib import Path

import nd

SCHEMA_VERSION = 1
RUBRICS = {
    "models": "AI-моделі",
    "agents": "Агенти",
    "security": "Безпека",
    "robotics": "Роботи й дрони",
    "quantum": "Квантові",
    "science": "Наука",
    "tech": "Технології",
    "ukraine": "Україна",
}

# An issue shows each item as it was when the issue was sent, not as later updated.
ITEMS_SQL = """
WITH shown AS (
    SELECT di.digest_id, di.position, di.rubric = 'headline' AS headline, i.*,
           row_number() OVER (PARTITION BY di.digest_id, di.item_id ORDER BY i.version DESC) AS rn
    FROM digest_items di
    JOIN digests d USING (digest_id)
    JOIN items i ON i.item_id = di.item_id AND i.recorded_at <= d.created_at
)
SELECT digest_id, item_id, version, rubric, headline, title_uk, summary_uk, published_at
FROM shown WHERE rn = 1 ORDER BY digest_id, position
"""


def iso(t) -> str | None:
    return t.astimezone(nd.UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def sources(urls: list[str], limit: int = 3) -> list[dict]:
    """At most one link per site; anything but http(s) is dropped."""
    out: dict[str, str] = {}
    for u in urls:
        p = urllib.parse.urlsplit(u)
        if p.scheme in ("http", "https") and p.hostname:
            out.setdefault(p.hostname.removeprefix("www."), u)
    return [{"name": n, "url": u} for n, u in list(out.items())[:limit]]


def pictures(con, shared: int = 2) -> dict[str, str]:
    """{item_id: picture}. One that more than `shared` news have is a site's logo, not a picture of the news."""
    rows = con.execute("SELECT item_id, arg_max(image_url, recorded_at) FROM item_images "
                       "WHERE image_url IS NOT NULL GROUP BY 1").fetchall()
    uses = Counter(url for _, url in rows)
    return {i: url for i, url in rows if uses[url] <= shared and url.startswith("https://")}


def build(con) -> tuple[dict, dict[str, dict]]:
    """Return (index, {issue_id: issue}), newest issue first. Empty issues are left out."""
    urls: dict[str, list[str]] = {}
    for item_id, url in con.execute("SELECT item_id, url FROM item_urls ORDER BY recorded_at, url").fetchall():
        urls.setdefault(item_id, []).append(url)
    images = pictures(con)
    items: dict[str, list[dict]] = {}
    for did, iid, version, rubric, headline, title, summary, published in con.execute(ITEMS_SQL).fetchall():
        items.setdefault(did, []).append({
            "id": iid,
            "rubric": rubric if rubric in RUBRICS else "tech",
            "headline": bool(headline),
            "updated": version > 1,
            "title": title,
            "summary": summary or "",
            "published_at": iso(published),
            "image": images.get(iid),
            "sources": sources(urls.get(iid, [])),
        })
    issues, index = {}, []
    for did, created, highlights in con.execute(
            "SELECT digest_id, created_at, highlights_uk FROM digests ORDER BY created_at DESC").fetchall():
        if not items.get(did):
            continue
        head = {"id": did, "created_at": iso(created), "highlights": highlights or "", "count": len(items[did])}
        index.append(head)
        issues[did] = {"version": SCHEMA_VERSION, **head, "items": items[did]}
    return {"version": SCHEMA_VERSION, "rubrics": RUBRICS, "issues": index}, issues


def write(out: Path, index: dict, issues: dict[str, dict]) -> None:
    if out.exists():
        shutil.rmtree(out)
    (out / "issues").mkdir(parents=True)

    def dump(path: Path, value) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    dump(out / "index.json", index)
    for did, issue in issues.items():
        dump(out / "issues" / f"{did}.json", issue)
    # One entry per item for search: the newest issue that shows it wins.
    seen: dict[str, dict] = {}
    for did, issue in issues.items():
        for it in issue["items"]:
            seen.setdefault(it["id"], {**it, "issue": did})
    dump(out / "search.json", {"version": SCHEMA_VERSION, "items": list(seen.values())})


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else nd.ROOT / "site" / "public" / "data"
    index, issues = build(nd.connect())
    if not issues:
        print("no issues in the log", file=sys.stderr)
        return 1
    write(out, index, issues)
    print(f"exported {len(issues)} issues, latest {index['issues'][0]['id']}, to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
