#!/usr/bin/env python3
"""Export the news log as the JSON contract that the website (and later the app) reads.

Contract: docs/features/site/contracts/feed.md. Reads the log, never writes to it.

  python scripts/export_site.py [OUT_DIR]     default: site/public/data
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import urllib.parse
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

import nd
import tags

SCHEMA_VERSION = 2
PART = 20  # news or issues in one file, so a page never loads the whole archive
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


def all_tags(con) -> tuple[dict, dict[str, list[str]]]:
    rows = con.execute("SELECT item_id, title_uk, tags, entities FROM current_items ORDER BY item_id").fetchall()
    return tags.tag_news({i: (title or "", t or [], e or []) for i, title, t, e in rows}, tags.Vocabulary.load())


def build(con) -> tuple[dict, dict[str, dict], list[dict]]:
    """Return (index, {issue_id: issue}, all news). Newest issue first, empty issues are left out."""
    urls: dict[str, list[str]] = {}
    for item_id, url in con.execute("SELECT item_id, url FROM item_urls ORDER BY recorded_at, url").fetchall():
        urls.setdefault(item_id, []).append(url)
    images = pictures(con)
    names, tagged = all_tags(con)

    def news(iid, version, rubric, headline, title, summary, published) -> dict:
        return {
            "id": iid,
            "rubric": rubric if rubric in RUBRICS else "tech",
            "headline": bool(headline),
            "updated": version > 1,
            "title": title,
            "summary": summary or "",
            "published_at": iso(published),
            "image": images.get(iid),
            "tags": [{"id": k, "name": names[k]["name"]} for k in tagged.get(iid, [])],
            "sources": sources(urls.get(iid, [])),
        }

    items: dict[str, list[dict]] = {}
    for did, *row in con.execute(ITEMS_SQL).fetchall():
        items.setdefault(did, []).append(news(*row))
    issues, index = {}, []
    for did, created, highlights, points in con.execute(
            "SELECT digest_id, created_at, highlights_uk, points FROM digests ORDER BY created_at DESC").fetchall():
        if not items.get(did):
            continue
        head = {"id": did, "created_at": iso(created), "highlights": highlights or "", "count": len(items[did])}
        index.append(head)
        summary = [{"title": p["title"], "text": p["text"], "news": p["item_id"],
                    "rubric": p["rubric"] if p["rubric"] in RUBRICS else "tech"} for p in points or []]
        issues[did] = {"version": SCHEMA_VERSION, **head, "points": summary, "items": items[did]}
    return {"version": SCHEMA_VERSION, "rubrics": RUBRICS, "issues": index}, issues, all_news(con, issues, news)


def all_news(con, issues: dict[str, dict], news) -> list[dict]:
    """Every item of the log once: as its newest issue shows it, or as it is if no issue took it.

    The place in this list is the item's address on the site. New items only go to the end, so a page
    that was opened before the latest issue still finds what it looks for.
    """
    shown: dict[str, tuple[dict, str, str]] = {}
    for did, issue in reversed(issues.items()):
        for it in issue["items"]:
            shown[it["id"]] = (it, did, issue["created_at"])
    out = []
    for *row, recorded in con.execute("""
            SELECT c.item_id, c.version, c.rubric, false, c.title_uk, c.summary_uk, c.published_at, c.recorded_at
            FROM current_items c JOIN (SELECT item_id, min(recorded_at) AS first FROM items GROUP BY 1) USING (item_id)
            ORDER BY first, item_id""").fetchall():
        it, did, told = shown.get(row[0]) or (news(*row), None, iso(recorded))
        # Journals date articles ahead, so nothing is newer than the moment we told or learned about it.
        out.append({**it, "at": min(it["published_at"] or told, told), "issue": did})
    return out


def words(text: str) -> set[str]:
    """`gpt-6.3` gives itself and `6.3`: the search looks at how words begin, so `gpt` finds it too.

    Must match `words` in site/src/lib/news.ts.
    """
    out = set()
    for word in re.findall(r"\w+(?:[.'-]\w+)*", re.sub("[’ʼ`]", "'", text.lower())):
        out.update((word, *(word[m.end():] for m in re.finditer(r"[.'-]", word))))
    return {w for w in out if len(w) > 1}


def shard(word: str) -> str:
    """The file of a word: its first two letters as numbers, because file names with Cyrillic are fragile."""
    return "-".join(f"{ord(c):x}" for c in word[:2])


def write_parquet(path: Path, news: list[dict]) -> None:
    """The same news as one table, for DuckDB in the browser (site/src/lib/duck.ts)."""
    con = duckdb.connect()
    con.execute("CREATE TABLE news (place INTEGER, id VARCHAR, issue VARCHAR, shown_at TIMESTAMP, rubric VARCHAR, updated BOOLEAN, "
                "title VARCHAR, summary VARCHAR, image VARCHAR, "
                "sources STRUCT(name VARCHAR, url VARCHAR)[], tags VARCHAR[], tag_names VARCHAR)")
    con.executemany(f"INSERT INTO news VALUES ({', '.join('?' * 12)})", [
        (n, it["id"], it["issue"], it["at"].removesuffix("Z"), it["rubric"], it["updated"], it["title"], it["summary"], it["image"],
         it["sources"], [t["id"] for t in it["tags"]],
         " ".join(t["name"] for t in it["tags"])) for n, it in enumerate(news)])
    con.execute(f"COPY (FROM news ORDER BY shown_at DESC, place DESC) TO '{path}' (FORMAT parquet, COMPRESSION zstd)")


def write(out: Path, index: dict, issues: dict[str, dict], news: list[dict]) -> None:
    if out.exists():
        shutil.rmtree(out)

    def dump(path: str, value) -> None:
        file = out / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    for did, issue in issues.items():
        dump(f"issues/{did}.json", issue)
    # The index keeps the newest issues; the older ones lie in full parts, the oldest in part 0.
    heads = index["issues"]
    older = max(0, len(heads) // PART - 1)
    for n in range(older):
        end = len(heads) - n * PART
        dump(f"archive/{n}.json", heads[end - PART:end])
    dump("index.json", {**index, "issues": heads[:len(heads) - older * PART], "older": older})

    for n in range(0, len(news), PART):
        dump(f"news/{n // PART}.json", news[n:n + PART])
    dump("ids.json", [it["id"] for it in news])
    uses = Counter(t["id"] for it in news for t in it["tags"])
    names = {t["id"]: t["name"] for it in news for t in it["tags"]}
    order = [k for k, _ in sorted(uses.items(), key=lambda u: (-u[1], u[0]))]
    place = {k: n for n, k in enumerate(order)}
    rubrics = list(index["rubrics"])
    dump("catalog.json", {
        "version": SCHEMA_VERSION, "build": f"{heads[0]['id']}-{len(news)}", "part": PART, "rubrics": index["rubrics"],
        "tags": [[k, names[k]] for k in order],
        "newest": sorted(range(len(news)), key=lambda n: (news[n]["at"], n), reverse=True),
        "rubric": [rubrics.index(it["rubric"]) for it in news],
        "tagged": [[place[t["id"]] for t in it["tags"]] for it in news],
    })
    write_parquet(out / "news.parquet", news)
    shards: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for n, it in enumerate(news):
        for w in sorted(words(" ".join([it["title"], it["summary"], *(t["name"] for t in it["tags"])]))):
            shards[shard(w)][w].append(n)
    for name, found in shards.items():
        dump(f"words/{name}.json", found)


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else nd.ROOT / "site" / "public" / "data"
    index, issues, news = build(nd.connect())
    if not issues:
        print("no issues in the log", file=sys.stderr)
        return 1
    write(out, index, issues, news)
    print(f"exported {len(issues)} issues and {len(news)} news, latest {index['issues'][0]['id']}, to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
