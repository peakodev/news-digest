#!/usr/bin/env python3
"""news-digest: collect news, keep an append-only Parquet log, query it with DuckDB.

Commands (run from the repo root):
  collect                 fetch RSS and Telegram sources, log raw fetches, write run/candidates.json
  ingest FILE             record Claude's selection (items, skips, links) and render the digest
  summary FILE            give an issue that is already out a new summary (highlights_uk and points)
  send                    wait for the issue on the website, deliver its summary to Telegram, log the delivery
  preview [--send]        re-render a past digest (latest by default) with the current layout
  embed                   compute embeddings for items that have none (needs fastembed)
  search QUERY            hybrid search: BM25 full-text (+ vectors when embeddings exist)
  sql QUERY               run SQL over the log (tables listed in schema/tables.sql)
  export-db PATH          build a local .duckdb file with every table, for DuckDB CLI/UI
  status                  last runs, source health, counts

Everything under data/ is append-only: one Parquet file per table per run, partitioned by date.
Nothing is ever rewritten; current state is computed by views (see schema/tables.sql).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import html
import json
import os
import re
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

from similar import bm25, choose, exact_ids
from tags import Vocabulary

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RUN = ROOT / "run"
DIGESTS = ROOT / "digests"
SCHEMA = ROOT / "schema" / "tables.sql"
SOURCES = Path(os.environ.get("ND_SOURCES", ROOT / "config" / "sources.toml"))
KYIV = ZoneInfo("Europe/Kyiv")
UTC = dt.timezone.utc
EMBED_MODEL = os.environ.get("ND_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")

TABLES = [
    "runs", "source_status", "raw_fetches", "items", "item_urls", "item_events",
    "item_links", "digests", "digest_items", "deliveries", "item_images", "embeddings",
]

RUBRICS = {
    "headline": "🔥 Головне",
    "models": "🧠 AI-моделі",
    "agents": "🛠 Агенти і харнеси",
    "robotics": "🤖 Робототехніка і дрони",
    "quantum": "⚛️ Квантові обчислення",
    "security": "🛡 Безпека",
    "science": "🔬 Наука",
    "tech": "💻 Технології",
    "ukraine": "🇺🇦 Україна",
}
RUBRIC_ORDER = list(RUBRICS)

# When issues land in Telegram (Kyiv time). The scheduled task starts ~12 min earlier
# (cron 48 7,18 * * * Europe/Kyiv); keep both in sync if the schedule changes.
DELIVERY_TIMES = [t.strip() for t in os.environ.get("ND_DELIVERY_TIMES", "08:00,19:00").split(",") if t.strip()]

UA_MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня",
             "серпня", "вересня", "жовтня", "листопада", "грудня"]

TRACKING_PARAMS = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|source|cmpid|ncid)$", re.I)


# ---------------------------------------------------------------- helpers

def now_utc() -> dt.datetime:
    return dt.datetime.now(UTC).replace(microsecond=0)


def canonical_url(url: str) -> str:
    """Normalise a URL so the same article from different feeds compares equal."""
    try:
        p = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return url.strip()
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in ("m.youtube.com", "youtu.be"):
        host = "youtube.com"
    query = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
             if not TRACKING_PARAMS.match(k)]
    path = re.sub(r"/+$", "", p.path) or "/"
    q = urllib.parse.urlencode(sorted(query))
    return f"https://{host}{path}" + (f"?{q}" if q else "")


def short_hash(s: str, n: int = 8) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:n]


def strip_html(s: str, limit: int = 700) -> str:
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    return s[:limit] + ("…" if len(s) > limit else "")


def parse_ts(v) -> dt.datetime | None:
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v if v.tzinfo else v.replace(tzinfo=UTC)
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=UTC)
    except ValueError:
        return None


def load_sources() -> list[dict]:
    with open(SOURCES, "rb") as f:
        return tomllib.load(f)["source"]


# ---------------------------------------------------------------- storage

def connect() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with every table loaded from the Parquet log."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute(SCHEMA.read_text())
    for t in TABLES:
        files = list((DATA / t).glob("**/*.parquet"))
        if files:
            pattern = str(DATA / t / "**" / "*.parquet")
            source = f"read_parquet('{pattern}', union_by_name = true, hive_partitioning = false)"
            logged = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()}
            # a column that is newer than every file stays NULL
            sel = ", ".join(r[0] for r in con.execute(f"DESCRIBE {t}").fetchall() if r[0] in logged)
            con.execute(f"INSERT INTO {t} BY NAME SELECT {sel} FROM {source}")
    # an issue whose summary was rewritten has several rows: the last one counts
    con.execute("""DELETE FROM digests d WHERE EXISTS (SELECT 1 FROM digests n WHERE n.digest_id = d.digest_id
                   AND n.recorded_at > coalesce(d.recorded_at, d.created_at))""")
    return con


def append(table: str, rows: list[dict], run_id: str) -> int:
    """Write rows as a new immutable Parquet file: data/<table>/date=YYYY-MM-DD/<run_id>-<n>.parquet."""
    if not rows:
        return 0
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute(SCHEMA.read_text())
    cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]
    placeholders = ", ".join("?" for _ in cols)
    con.executemany(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})",
        [[r.get(c) for c in cols] for r in rows],
    )
    day = run_id[:4] + "-" + run_id[4:6] + "-" + run_id[6:8]
    out_dir = DATA / table / f"date={day}"
    out_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    while (out := out_dir / f"{run_id}-{n}.parquet").exists():
        n += 1
    con.execute(f"COPY {table} TO '{out}' (FORMAT parquet, COMPRESSION zstd)")
    con.close()
    return len(rows)


def seen_urls(con) -> set[str]:
    rows = con.execute(
        "SELECT canonical_url FROM item_urls UNION SELECT canonical_url FROM item_events "
        "WHERE canonical_url IS NOT NULL"
    ).fetchall()
    return {r[0] for r in rows}


def last_run_at(con) -> dt.datetime | None:
    r = con.execute("SELECT max(started_at) FROM runs WHERE kind = 'collect'").fetchone()
    return parse_ts(r[0]) if r and r[0] else None


# ---------------------------------------------------------------- collect

def last_ok_at(con) -> dict[str, dt.datetime]:
    """When each source last answered: what it published while it was failing is still new to us."""
    return {r[0]: parse_ts(r[1]) for r in con.execute(
        "SELECT source_id, max(fetched_at) FROM source_status WHERE ok GROUP BY 1").fetchall()}


def fetch(url: str, timeout: int = 25) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; news-digest/1.0; personal RSS reader)",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, gunzip(r.read())


def gunzip(body: bytes) -> bytes:
    """urllib never asks for compression, but some caches (deepmind.google) send gzip anyway."""
    return gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body


def failure(e: Exception) -> str:
    """Why a source failed, for source_status and the run's output."""
    if isinstance(e, urllib.error.HTTPError):
        blocked = e.headers is not None and e.headers.get("cf-mitigated") == "challenge"
        return (f"{e}" + (" (Cloudflare bot check)" if blocked else ""))[:300]
    return f"{type(e).__name__}: {e}"[:300]


def telegram_entries(body: str, pattern: str) -> list[dict]:
    """Posts of a public channel page (https://t.me/s/<channel>) as feed entries. Only posts with a link
    that matches `pattern` count: that link is the article, the bold first line is its headline."""
    rx = re.compile(pattern)
    entries = []
    for post in body.split("tgme_widget_message_wrap")[1:]:
        text = re.search(r'js-message_text"[^>]*>(.*?)</div>', post, re.S)
        if not text:
            continue
        links = [html.unescape(u) for u in re.findall(r'<a\s[^>]*?href="([^"]+)"', text.group(1))]
        link = next((u for u in links if rx.search(u)), None)
        if not link:
            continue
        # The first paragraph is the headline, the last ones are "read more" and "subscribe" links.
        paragraphs = [p for p in re.split(r"(?:<br\s*/?>\s*){2,}", text.group(1)) if "<a " not in p]
        paragraphs = [re.sub(r"^\W+(?=\s)", "", strip_html(p)).strip() for p in paragraphs]
        paragraphs = [p for p in paragraphs if p]
        if not paragraphs:
            continue
        when = re.search(r'<time[^>]*datetime="([^"]+)"', post)
        ts = parse_ts(when.group(1)) if when else None
        entries.append({"link": link, "title": paragraphs[0], "summary": " ".join(paragraphs[1:]),
                        "published_parsed": ts.astimezone(UTC).timetuple() if ts else None})
    return entries


def fetch_feed(s: dict, feedparser, attempts: int = 2) -> tuple[int, list]:
    """Fetch a source and return its entries, retrying once: some feeds (ain.ua) time out
    now and then. 4xx errors other than 429 are not retried."""
    last: Exception | None = None
    for i in range(attempts):
        if i:
            time.sleep(3)
        try:
            code, body = fetch(s["url"])
            if s["type"] == "telegram":
                entries = telegram_entries(body.decode("utf-8", "replace"), s["link_pattern"])
                if not entries:
                    raise ValueError("no posts matched link_pattern (channel moved or layout changed?)")
                return code, entries
            feed = feedparser.parse(body)
            if feed.bozo and not feed.entries:
                raise ValueError(f"unparseable feed: {feed.bozo_exception}")
            return code, feed.entries
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 429 and e.code < 500:
                break
        except Exception as e:  # network, timeout, parse
            last = e
    raise last


A_TAG = re.compile(r"<a\s([^>]*?)href=[\"']([^\"'#]+)[\"']([^>]*)>(.*?)</a>", re.S | re.I)


def page_links(base: str, body: str, pattern: str) -> list[tuple[str, str]]:
    """(url, title) pairs in page order for links whose absolute URL matches `pattern`.
    The same URL often appears several times (image + headline); the longest text wins."""
    rx = re.compile(pattern)
    order: list[str] = []
    titles: dict[str, str] = {}
    for pre, href, post, inner in A_TAG.findall(body):
        url = urllib.parse.urljoin(base, html.unescape(href.strip()))
        if not rx.search(url):
            continue
        text = strip_html(inner, 300)
        if not text:
            m = re.search(r'(?:aria-label|title)=["\']([^"\']+)', pre + post)
            text = html.unescape(m.group(1)).strip() if m else ""
        if url not in titles:
            order.append(url)
            titles[url] = text
        elif len(text) > len(titles[url]):
            titles[url] = text
    def slug_title(u: str) -> str:
        last = [x for x in urllib.parse.urlsplit(u).path.split("/") if x][-1:] or [""]
        return re.sub(r"[-_]+", " ", re.sub(r"\.html?$", "", last[0])).strip()
    return [(u, (titles[u] if len(titles[u]) >= 25 else slug_title(u) or titles[u])[:200]) for u in order]


def cmd_collect(args) -> int:
    import feedparser

    con = connect()
    started = now_utc()
    run_id = started.strftime("%Y%m%dT%H%MZ")
    since = last_run_at(con) or (started - dt.timedelta(hours=args.hours))
    since = min(since, started - dt.timedelta(hours=2)) - dt.timedelta(hours=2)  # overlap
    floor = started - dt.timedelta(hours=args.max_age_hours)
    seen = seen_urls(con)
    last_ok = last_ok_at(con)

    sources = load_sources()
    status_rows, raw_rows, candidates = [], [], []
    batch_seen: set[str] = set()
    for s in sources:
        if s["type"] not in ("rss", "telegram"):
            continue
        st = {"run_id": run_id, "source_id": s["id"], "fetched_at": now_utc(), "ok": False,
              "http_status": None, "entries": 0, "error": None}
        try:
            code, entries = fetch_feed(s, feedparser)
            st["http_status"] = code
            st["ok"] = True
            st["entries"] = len(entries)
        except urllib.error.HTTPError as e:
            st["http_status"], st["error"] = e.code, failure(e)
            status_rows.append(st)
            continue
        except Exception as e:  # network, proxy, parse
            st["error"] = failure(e)
            status_rows.append(st)
            continue
        status_rows.append(st)
        source_since = min(since, last_ok.get(s["id"], since) - dt.timedelta(hours=2))
        for e in entries:
            link = e.get("link") or ""
            if not link:
                continue
            cu = canonical_url(link)
            pub = None
            for k in ("published_parsed", "updated_parsed"):
                if e.get(k):
                    pub = dt.datetime(*e[k][:6], tzinfo=UTC)
                    break
            if cu in seen or cu in batch_seen:
                continue
            if pub and (pub < source_since or pub < floor):
                continue
            batch_seen.add(cu)
            snippet = strip_html(e.get("summary") or (e.get("content") or [{}])[0].get("value", ""))
            fid = short_hash(run_id + cu, 12)
            raw_rows.append({"fetch_id": fid, "run_id": run_id, "source_id": s["id"],
                             "fetched_at": st["fetched_at"], "url": link, "canonical_url": cu,
                             "title": strip_html(e.get("title", ""), 300),
                             "published_at": pub, "snippet": snippet})
            candidates.append({"fetch_id": fid, "source_id": s["id"], "source": s["name"],
                               "rubric_hint": s["rubric"], "priority": s.get("priority", 2),
                               "title": raw_rows[-1]["title"], "url": link, "canonical_url": cu,
                               "published_at": pub.isoformat() if pub else None,
                               "snippet": snippet})

    # Pages without RSS: the script reads the ones with a link_pattern; the rest (blocked for
    # scripts, e.g. GitHub releases) stay in page_sources for Claude to read with WebFetch.
    known_pages = {r[0]: set() for r in con.execute("SELECT DISTINCT source_id FROM raw_fetches").fetchall()}
    for r in con.execute("SELECT source_id, canonical_url FROM raw_fetches").fetchall():
        known_pages[r[0]].add(r[1])
    pages = []
    for s in sources:
        if s["type"] != "page":
            continue
        if not s.get("link_pattern"):
            pages.append({"source_id": s["id"], "name": s["name"], "url": s["url"],
                          "rubric_hint": s["rubric"], "priority": s.get("priority", 2)})
            continue
        st = {"run_id": run_id, "source_id": s["id"], "fetched_at": now_utc(), "ok": False,
              "http_status": None, "entries": 0, "error": None}
        try:
            code, body = fetch(s["url"])
            st["http_status"] = code
            links = page_links(s["url"], body.decode("utf-8", "replace"), s["link_pattern"])
            if not links:
                raise ValueError("no links matched link_pattern (page layout changed?)")
            st["ok"], st["entries"] = True, len(links)
        except urllib.error.HTTPError as e:
            st["http_status"], st["error"] = e.code, failure(e)
        except Exception as e:
            st["error"] = failure(e)
        status_rows.append(st)
        if not st["ok"]:  # Claude reads it by hand this time
            pages.append({"source_id": s["id"], "name": s["name"], "url": s["url"],
                          "rubric_hint": s["rubric"], "priority": s.get("priority", 2)})
            continue
        first_time = s["id"] not in known_pages
        prev = known_pages.get(s["id"], set())
        # First scrape of a page: record every link as the baseline and offer none of them,
        # since most are old; Claude checks the page by hand this one time.
        cap = 0 if first_time else int(s.get("max_new", 8))
        if first_time:
            pages.append({"source_id": s["id"], "name": s["name"], "url": s["url"],
                          "rubric_hint": s["rubric"], "priority": s.get("priority", 2),
                          "note": "first scripted read: baseline recorded, check by hand once"})
        shown = 0
        for link, title in links:
            cu = canonical_url(link)
            if cu in prev or cu in batch_seen:
                continue
            batch_seen.add(cu)
            fid = short_hash(run_id + cu, 12)
            raw_rows.append({"fetch_id": fid, "run_id": run_id, "source_id": s["id"],
                             "fetched_at": st["fetched_at"], "url": link, "canonical_url": cu,
                             "title": title, "published_at": None, "snippet": None})
            if cu in seen or shown >= cap:
                continue  # recorded so it is not offered again, but not a candidate
            shown += 1
            candidates.append({"fetch_id": fid, "source_id": s["id"], "source": s["name"],
                               "rubric_hint": s["rubric"], "priority": s.get("priority", 2),
                               "title": title, "url": link, "canonical_url": cu,
                               "published_at": None, "snippet": "", "from_page": True})

    # Dedup context. Each candidate gets the few most similar logged items (see similar.py), so
    # Claude does not have to read every recent summary; recent_titles is a compact fallback.
    recent = con.execute(f"""
        SELECT item_id, rubric, title_uk, title_orig, summary_uk, first_seen_at
        FROM current_items WHERE first_seen_at >= now() - INTERVAL {int(args.similar_days)} DAY
        ORDER BY first_seen_at DESC
    """).fetchall()
    known_ids = logged_ids(con, args.id_days)
    similar_ok = attach_similar(con, candidates, recent, known_ids, args)
    cutoff = started - dt.timedelta(hours=args.recent_hours)
    recent_titles = [{"item_id": r[0], "rubric": r[1], "title_uk": r[2]}
                     for r in recent if parse_ts(r[5]) and parse_ts(r[5]) >= cutoff]
    if not similar_ok:  # no vectors, only word matches: give more titles (still no summaries)
        cutoff = started - dt.timedelta(days=4)
        recent_titles = [{"item_id": r[0], "rubric": r[1], "title_uk": r[2]}
                         for r in recent if parse_ts(r[5]) and parse_ts(r[5]) >= cutoff]
    for c in candidates:
        if c.get("snippet") and len(c["snippet"]) > args.snippet_chars:
            c["snippet"] = c["snippet"][:args.snippet_chars] + "…"
        c.pop("canonical_url", None)

    append("source_status", status_rows, run_id)
    append("raw_fetches", raw_rows, run_id)
    append("runs", [{"run_id": run_id, "kind": "collect", "started_at": started,
                     "finished_at": now_utc(), "status": "ok",
                     "notes": f"since={since.isoformat()}"}], run_id)

    RUN.mkdir(exist_ok=True)
    candidates.sort(key=lambda c: (c["priority"], c["published_at"] or ""))
    out = {"run_id": run_id, "since": since.isoformat(), "collected_at": started.isoformat(),
           "candidates": candidates, "page_sources": pages, "recent_titles": recent_titles,
           "known_ids": {x: [i for i, _, _ in v] for x, v in sorted(known_ids.items())},
           "known_tags": [t["name"] for t in Vocabulary.load().tags.values()],
           "similar_by": EMBED_MODEL if similar_ok else None,
           "failed_sources": [s["source_id"] for s in status_rows if not s["ok"]]}
    (RUN / "candidates.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    ok = sum(1 for s in status_rows if s["ok"])
    print(f"run {run_id}: {ok}/{len(status_rows)} feeds ok, {len(candidates)} new candidates, "
          f"{len(pages)} page sources for WebFetch, {len(recent_titles)} recent titles, "
          f"similar items {'attached' if similar_ok else 'by words only (no embeddings)'}")
    if out["failed_sources"]:
        print("failed:", "; ".join(f"{s['source_id']}: {s['error']}" for s in status_rows if not s["ok"]))
    return 0


def logged_ids(con, days: int) -> dict[str, list[tuple]]:
    """arXiv and CVE numbers of recent items: {number: [(item_id, title_uk, first_seen_at)]}."""
    out: dict[str, list[tuple]] = {}
    for item_id, title, seen, text in con.execute(f"""
            SELECT item_id, title_uk, first_seen_at, concat_ws(' ', title_orig, title_uk, summary_uk,
                   (SELECT string_agg(url, ' ') FROM item_urls u WHERE u.item_id = i.item_id))
            FROM current_items i WHERE first_seen_at >= now() - INTERVAL {int(days)} DAY
            ORDER BY first_seen_at DESC""").fetchall():
        for x in exact_ids(text):
            out.setdefault(x, []).append((item_id, title, seen))
    return out


def attach_similar(con, candidates: list[dict], recent: list, known_ids: dict, args) -> bool:
    """Give each candidate up to args.similar_k logged items that may be about the same event.
    Returns False when there are no embeddings; the hints then come from words and numbers only."""
    if not candidates:
        return True
    texts = [f"{c['title']}. {c.get('snippet') or ''}"[:600] for c in candidates]
    sims = _similarities(con, texts, recent)
    words = bm25([item_text((r[0], r[3], r[2], r[4])) for r in recent], texts)
    # A number match can point to an item older than the similarity window.
    docs = [(r[0], r[2], r[5]) for r in recent]
    place = {d[0]: i for i, d in enumerate(docs)}
    for n, c in enumerate(candidates):
        same = {}
        for x in exact_ids(f"{c['title']} {c.get('snippet') or ''} {c['url']}"):
            for d in known_ids.get(x, []):
                if d[0] not in place:
                    place[d[0]] = len(docs)
                    docs.append(d)
                same.setdefault(place[d[0]], x)
        row = None if sims is None else sims[n]
        c["similar"] = []
        for i in choose(row, words[n], set(same), args.similar_k, args.similar_min, args.words_min):
            hint = {"item_id": docs[i][0], "title_uk": docs[i][1], "date": f"{parse_ts(docs[i][2]):%Y-%m-%d}"}
            if row is not None and i < len(row):
                hint["sim"] = round(float(row[i]), 2)
            if i in same:
                hint["same_id"] = same[i]
            c["similar"].append(hint)
    return sims is not None


def _similarities(con, texts: list[str], recent: list):
    """Cosine similarity of every text to every recent item, or None without fastembed.
    Vectors of logged items come from data/embeddings; missing ones are computed on the fly
    (not stored: `embed` does that after ingest)."""
    if not recent:
        return [[] for _ in texts]
    try:
        import numpy as np
        emb = _embedder()
        if emb is None:
            print("embeddings skipped: fastembed is not installed", file=sys.stderr)
            return None
        pre = "passage: " if "e5" in EMBED_MODEL else ""
        stored = {r[0]: r[1] for r in con.execute(
            "SELECT item_id, vec FROM embeddings WHERE model = ?", [EMBED_MODEL]).fetchall()}
        missing = [r for r in recent if r[0] not in stored]
        if missing:
            for r, v in zip(missing, emb.embed([pre + item_text((r[0], r[3], r[2], r[4])) for r in missing])):
                stored[r[0]] = v
        C = np.array(list(emb.embed([pre + t for t in texts])), dtype=np.float32)
    except Exception as e:
        print(f"embeddings skipped: {type(e).__name__}: {e}", file=sys.stderr)
        return None
    R = np.array([stored[r[0]] for r in recent], dtype=np.float32)
    R /= np.linalg.norm(R, axis=1, keepdims=True) + 1e-9
    C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
    return C @ R.T


# ---------------------------------------------------------------- ingest + render

def new_item_id(first_url: str, when: dt.datetime) -> str:
    return f"n{when:%Y%m%d}-{short_hash(canonical_url(first_url), 6)}"


def summary_points(sel: dict) -> tuple[list[dict], list[str]]:
    """The points of the summary that can be shown, and what is wrong with the rest."""
    points, errors = [], []
    for n, p in enumerate(sel.get("points") or [], 1):
        title, text = (p.get("title_uk") or "").strip(), (p.get("text_uk") or "").strip()
        if not title or not text:
            errors.append(f"point #{n} has no title or text, left out")
            continue
        rubric = p.get("rubric")
        if rubric not in RUBRICS or rubric == "headline":
            errors.append(f"point #{n}: unknown rubric {rubric!r}, using 'tech'")
            rubric = "tech"
        points.append({"rubric": rubric, "title": title, "text": text, "url": p.get("url")})
    return points, errors


def cmd_ingest(args) -> int:
    sel = json.loads(Path(args.file).read_text())
    points, errors = summary_points(sel)
    if not points:   # before anything is written: the log cannot be corrected later
        print("ERROR: no summary points in the selection, nothing recorded. Add `points` (see CLAUDE.md) and repeat.")
        return 1
    cand_file = RUN / "candidates.json"
    run_id = sel.get("run_id") or (json.loads(cand_file.read_text())["run_id"] if cand_file.exists()
                                   else now_utc().strftime("%Y%m%dT%H%MZ"))
    con = connect()
    t = now_utc()
    existing = {r[0]: r for r in con.execute(
        "SELECT item_id, version, first_seen_at FROM current_items").fetchall()}
    known_fetch = {r[0]: r[1] for r in con.execute(
        "SELECT canonical_url, fetch_id FROM raw_fetches").fetchall()}

    items, urls, events, links, raw_extra, digest_items = [], [], [], [], [], []
    for pos, it in enumerate(sel.get("items", [])):
        if not it.get("urls"):
            errors.append(f"item #{pos} has no urls")
            continue
        rubric = it.get("rubric", "tech")
        if rubric not in RUBRICS or rubric == "headline":
            errors.append(f"item #{pos}: unknown rubric {rubric!r}, using 'tech'")
            rubric = "tech"
        upd = it.get("update_of")
        if upd and upd in existing:
            item_id, version, first_seen = upd, existing[upd][1] + 1, existing[upd][2]
            ev = "updated"
        else:
            if upd:
                errors.append(f"item #{pos}: update_of {upd} not found; recorded as new")
            item_id, version, first_seen = new_item_id(it["urls"][0], t), 1, t
            ev = "created"
        items.append({
            "item_id": item_id, "version": version, "recorded_at": t, "run_id": run_id,
            "rubric": rubric, "headline": bool(it.get("headline")),
            "importance": int(it.get("importance", 3)),
            "title_uk": it.get("title_uk", ""), "title_orig": it.get("title_orig"),
            "summary_uk": it.get("summary_uk", ""), "tags": it.get("tags", []),
            "entities": it.get("entities", []),
            "published_at": parse_ts(it.get("published_at")), "first_seen_at": first_seen,
            "source_ids": it.get("source_ids", []),
        })
        for u in it["urls"]:
            cu = canonical_url(u)
            urls.append({"item_id": item_id, "url": u, "canonical_url": cu, "run_id": run_id,
                         "recorded_at": t})
            if cu not in known_fetch:  # found by Claude via web search / page source
                raw_extra.append({"fetch_id": short_hash(run_id + cu, 12), "run_id": run_id,
                                  "source_id": "web", "fetched_at": t, "url": u,
                                  "canonical_url": cu, "title": it.get("title_orig") or it.get("title_uk"),
                                  "published_at": parse_ts(it.get("published_at")), "snippet": None})
        events.append({"event_id": uuid.uuid4().hex[:16], "item_id": item_id, "run_id": run_id,
                       "event_at": t, "event": ev, "canonical_url": None, "detail": it.get("note")})
        for rel in it.get("related", []):
            links.append({"item_id": item_id, "related_id": rel, "kind": "related",
                          "run_id": run_id, "recorded_at": t})
        if it.get("include_in_digest", True):
            digest_items.append((item_id, rubric, bool(it.get("headline")), it, ev))

    for sk in sel.get("skipped", []):
        cu = canonical_url(sk["url"]) if sk.get("url") else None
        events.append({"event_id": uuid.uuid4().hex[:16], "item_id": sk.get("duplicate_of"),
                       "run_id": run_id, "event_at": t,
                       "event": "merged" if sk.get("duplicate_of") else "skipped",
                       "canonical_url": cu, "detail": sk.get("reason")})

    append("raw_fetches", raw_extra, run_id)
    append("items", items, run_id)
    append("item_urls", urls, run_id)
    append("item_events", events, run_id)
    append("item_links", links, run_id)

    # ---- digest
    digest_id = f"d{run_id}"
    when_kyiv = t.astimezone(KYIV)
    by_url = {u["canonical_url"]: u["item_id"] for u in urls}
    for n, p in enumerate(points, 1):
        url = p.pop("url")
        p["item_id"] = by_url.get(canonical_url(url)) if url else None
        if not p["item_id"]:
            errors.append(f"point «{p['title']}»: no item with url {url!r}, shown without a link")
    md, tg = render(digest_items, sel.get("highlights_uk", ""), when_kyiv, digest_id, points=points)
    md_path = DIGESTS / f"{when_kyiv:%Y}" / f"{when_kyiv:%m}" / f"{when_kyiv:%d-%H%M}.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md)
    append("digests", [{"digest_id": digest_id, "run_id": run_id, "created_at": t,
                        "highlights_uk": sel.get("highlights_uk", ""),
                        "md_path": str(md_path.relative_to(ROOT)),
                        "item_count": len(digest_items), "points": points}], run_id)
    append("digest_items", [{"digest_id": digest_id, "item_id": d[0], "position": i,
                             "rubric": "headline" if d[2] else d[1]}
                            for i, d in enumerate(digest_items)], run_id)
    RUN.mkdir(exist_ok=True)
    (RUN / "telegram.json").write_text(json.dumps({"digest_id": digest_id, "run_id": run_id,
                                                   "messages": tg}, ensure_ascii=False, indent=1))
    print(f"ingested {len(items)} items ({sum(1 for e in events if e['event']=='updated')} updates), "
          f"{len(sel.get('skipped', []))} skipped; digest {md_path.relative_to(ROOT)} "
          f"with {len(digest_items)} items in {len(tg)} Telegram message(s)")
    for e in errors:
        print("WARN:", e)
    return 0


def cmd_summary(args) -> int:
    """Append a new summary for an issue that is already out. Its news stay as they were; nothing is sent."""
    sel = json.loads(Path(args.file).read_text())
    points, errors = summary_points(sel)
    con = connect()
    digest_id, created, highlights, _, items = load_digest(con, args.digest)
    if not points:
        print("ERROR: no summary points, nothing recorded")
        return 1
    by_url = {canonical_url(u): item_id for item_id, _, _, it, _ in items for u in it["urls"]}
    for p in points:
        url = p.pop("url")
        p["item_id"] = by_url.get(canonical_url(url)) if url else None
        if not p["item_id"]:
            errors.append(f"point «{p['title']}»: no news of {digest_id} with url {url!r}, shown without a link")
    t = now_utc()
    run_id, md_path, count = con.execute(
        "SELECT run_id, md_path, item_count FROM digests WHERE digest_id = ?", [digest_id]).fetchall()[0]
    append("digests", [{"digest_id": digest_id, "run_id": run_id, "created_at": created,
                        "highlights_uk": sel.get("highlights_uk") or highlights, "md_path": md_path,
                        "item_count": count, "points": points, "recorded_at": t}], t.strftime("%Y%m%dT%H%MZ"))
    print(f"new summary for {digest_id}: {len(points)} points")
    for e in errors:
        print("WARN:", e)
    return 0


def _host(u: str) -> str:
    h = urllib.parse.urlsplit(u).hostname or u
    return h[4:] if h.startswith("www.") else h


TG_LIMIT = 3900          # Telegram allows 4096 chars after entity parsing; keep a margin
TG_STYLE = os.environ.get("ND_TG_STYLE", "summary")
TG_STYLES = ["summary", "messages", "cards", "list"]
SITE_URL = os.environ.get("ND_SITE_URL", "https://peakodev.github.io/news-digest/").rstrip("/") + "/"


# "Discuss" buttons under each item (messages style). The prompt carries the news itself
# (title, short summary, article links), so Claude reads the article and talks about it:
# no lookup in our log is needed. Only public text goes into the link: no secrets.
# ND_DISCUSS=0 turns the buttons off; ND_DISCUSS_REPO=owner/name also attaches a repository.
DISCUSS = os.environ.get("ND_DISCUSS", "1") != "0"
DISCUSS_REPO = os.environ.get("ND_DISCUSS_REPO", "")
DISCUSS_URL_LIMIT = 4000   # keep the button URL well below what Telegram and the app accept


def discuss_prompt(it: dict, summary: bool = True) -> str:
    title = it.get("title_uk", "")
    urls = [u for u in it.get("urls", [])][:3]
    parts = [f"Давай обговоримо новину «{title}»."]
    if summary and it.get("summary_uk"):
        parts.append(f"Коротко: {it['summary_uk']}")
    if urls:
        parts.append("Прочитай статтю: " + " ".join(urls))
    parts.append("Поясни простими словами, що сталося і чому це важливо, і чекай моїх запитань.")
    return "\n\n".join(parts)


def discuss_copy_text(it: dict) -> str:
    """copy_text button allows 1-256 characters: title + the primary link."""
    url = (it.get("urls") or [""])[0]
    title = it.get("title_uk", "")
    room = 256 - len(url) - len("Обговоримо новину «»: ")
    if len(title) > room:
        title = title[:max(room - 1, 0)] + "…"
    text = f"Обговоримо новину «{title}»: {url}" if url else f"Обговоримо новину «{title}»"
    return text[:256]


def discuss_url(it: dict) -> str:
    base = "https://claude.ai/code/new?"
    if DISCUSS_REPO:
        base += "repo=" + urllib.parse.quote(DISCUSS_REPO, safe="") + "&"
    url = base + "q=" + urllib.parse.quote(discuss_prompt(it), safe="")
    if len(url) > DISCUSS_URL_LIMIT:   # very long summary: drop it, Claude reads the article anyway
        url = base + "q=" + urllib.parse.quote(discuss_prompt(it, summary=False), safe="")
    return url


def discuss_buttons(it: dict) -> dict | None:
    if not DISCUSS:
        return None
    return {"inline_keyboard": [[
        {"text": "💬 Обговорити з Claude", "url": discuss_url(it)},
        {"text": "📋 Скопіювати запит", "copy_text": {"text": discuss_copy_text(it)}},
    ]]}


def _tg_len(m: str) -> int:
    """Length Telegram counts: visible text after HTML parsing, in UTF-16 code units."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", m)).encode("utf-16-le")) // 2


def _tg_links(urls: list[str], limit: int = 3) -> str:
    """Up to `limit` source links, one per site (the first URL is the primary source)."""
    seen, out = set(), []
    for u in urls:
        h = _host(u)
        if h in seen:
            continue
        seen.add(h)
        out.append(f'<a href="{html.escape(u, quote=True)}">{html.escape(h)}</a>')
        if len(out) == limit:
            break
    return " · ".join(out)


def _tg_item(n: int, it: dict, ev: str, style: str) -> str:
    """One news item. Numbered across the whole issue so Nazar can say "more on #7"."""
    mark = "🔄 " if ev == "updated" else ""
    title = f"<b>{n}. {mark}{html.escape(it.get('title_uk', ''))}</b>"
    summary = html.escape(it.get("summary_uk", ""))
    links = "🔗 " + _tg_links(it["urls"])
    if style == "list":
        return f"{title}\n{summary}\n{links}"
    # cards: every item is its own quote block, so Telegram draws a bar and a gap around it
    return f"<blockquote>{title}\n{summary}\n{links}</blockquote>"


def next_issue(when: dt.datetime) -> dt.datetime:
    """Approximate delivery time of the next issue after one created at `when` (Kyiv).

    A slot counts as "next" only if it is at least an hour away, so an issue sent at 07:52
    points to 19:00, not to its own 08:00 slot.
    """
    when = when.astimezone(KYIV)
    slots = sorted(dt.time.fromisoformat(t) for t in DELIVERY_TIMES)
    for days in range(3):
        day = when.date() + dt.timedelta(days=days)
        for t in slots:
            cand = dt.datetime.combine(day, t, tzinfo=KYIV)
            if cand - when >= dt.timedelta(hours=1):
                return cand
    raise ValueError("DELIVERY_TIMES is empty")


def next_issue_day(when: dt.datetime) -> str:
    nxt = next_issue(when)
    delta = (nxt.date() - when.astimezone(KYIV).date()).days
    day = {0: "сьогодні", 1: "завтра"}.get(delta, f"{nxt.day} {UA_MONTHS[nxt.month-1]}")
    return f"{day} близько {nxt:%H:%M}"


def next_issue_line(when: dt.datetime) -> str:
    return f"⏰ Чекайте з нетерпінням: наступний випуск {next_issue_day(when)} (за Києвом)."


def by_rubric(points: list[dict]) -> dict[str, list[dict]]:
    """Points under their rubrics. The rubric of the first, most important point goes first."""
    groups: dict[str, list[dict]] = {}
    for p in points:
        groups.setdefault(p["rubric"], []).append(p)
    return groups


def news_count(n: int) -> str:
    one, few = n % 10 == 1 and n % 100 != 11, n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
    return f"{n} {'новина' if one else 'новини' if few else 'новин'}"


def summary_messages(points: list[dict], highlights: str, when: dt.datetime, digest_id: str, n_total: int) -> list:
    """The summary of the issue and a link to all its news: one message, more only if it does not fit."""
    part = "ранок" if when.hour < 12 else "день" if when.hour < 17 else "вечір"
    blocks = [f"📻 <b>Брехунець · {when.day} {UA_MONTHS[when.month-1]}, {part}</b>"]
    if highlights:
        blocks.append(html.escape(highlights))
    for rubric, group in by_rubric(points).items():
        for i, p in enumerate(group):
            head = f"<b>{html.escape(RUBRICS[rubric])}</b>\n" if i == 0 else ""
            blocks.append(f"{head}• <b>{html.escape(p['title'].rstrip('.'))}.</b> {html.escape(p['text'])}")
    link = f"{SITE_URL}#/issue/{digest_id}"
    blocks.append(f'🌐 <a href="{html.escape(link)}">Увесь випуск на сайті: {news_count(n_total)}</a>\n'
                  f"<i>Наступний випуск {next_issue_day(when)}</i>")
    messages = [blocks[0]]
    for block in blocks[1:]:
        if _tg_len(messages[-1]) + _tg_len(block) + 2 > TG_LIMIT:
            messages.append(block)
        else:
            messages[-1] += "\n\n" + block
    button = {"inline_keyboard": [[{"text": "Відкрити випуск на сайті", "url": link}]]}
    return [*messages[:-1], {"text": messages[-1], "buttons": button}]


def render(digest_items, highlights: str, when: dt.datetime, digest_id: str, style: str | None = None,
           points: list[dict] | None = None):
    """Return (markdown archive, list of Telegram messages).

    The default Telegram style is `summary`: the points and a link to the website. The other styles
    send every item: `messages` one by one, `cards` and `list` packed into a few messages.
    """
    style = style or TG_STYLE
    head = f"Брехунець · {when.day} {UA_MONTHS[when.month-1]}, {when:%H:%M}"
    groups: dict[str, list] = {k: [] for k in RUBRIC_ORDER}
    for item_id, rubric, headline, it, ev in digest_items:
        groups["headline" if headline else rubric].append((item_id, it, ev))
    for g in groups.values():
        g.sort(key=lambda x: -int(x[1].get("importance", 3)))
    n_total = len(digest_items)

    # ---- markdown archive (unchanged format)
    md = [f"# {head}", ""]
    if highlights:
        md += [highlights, ""]
    if points:
        md += [*(f"- **{p['title'].rstrip('.')}.** {p['text']}" for p in points), ""]
    for key in RUBRIC_ORDER:
        if not groups[key]:
            continue
        md += [f"## {RUBRICS[key]}", ""]
        for item_id, it, ev in groups[key]:
            prefix = "🔄 " if ev == "updated" else ""
            links_md = ", ".join(f"[{_host(u)}]({u})" for u in it["urls"])
            md.append(f"- **{prefix}{it.get('title_uk','')}** — {it.get('summary_uk','')} "
                      f"({links_md}) `{item_id}`")
        md.append("")
    md.append(f"_Новин у випуску: {n_total} · {digest_id}_")

    # ---- Telegram
    if style == "summary":
        return "\n".join(md) + "\n", summary_messages(points or [], highlights, when, digest_id, n_total)
    counts = " · ".join(f"{RUBRICS[k].split(' ', 1)[0]} {len(groups[k])}"
                        for k in RUBRIC_ORDER if groups[k])
    cover = f"📻 <b>{html.escape(head)}</b>\n<i>{n_total} новин</i>  {counts}"
    if highlights:
        cover += f"\n\n<blockquote>{html.escape(highlights)}</blockquote>"
    if style == "messages":
        messages: list = [cover]
    ending = (f"✅ <b>Кінець випуску</b> · {when.day} {UA_MONTHS[when.month-1]}, {when:%H:%M}\n"
              f"<i>Новин: {n_total}. Попросити деталі: «розкажи більше про №N».</i>\n\n"
              f"{html.escape(next_issue_line(when))}")
    if style == "messages":
        # one message per item: easy to copy, forward or reply to; the article's own link preview
        # (with its picture) is shown under the text, large for headlines, small for the rest
        n = 0
        for key in RUBRIC_ORDER:
            for item_id, it, ev in groups[key]:
                n += 1
                mark = "🔄 " if ev == "updated" else ""
                text = (f"{RUBRICS[key]} · <b>№{n}</b>\n\n"
                        f"<b>{mark}{html.escape(it.get('title_uk', ''))}</b>\n\n"
                        f"{html.escape(it.get('summary_uk', ''))}\n\n"
                        f"🔗 {_tg_links(it['urls'])}")
                messages.append({"text": text, "preview_url": it["urls"][0] if it["urls"] else None,
                                 "large": key == "headline",
                                 "buttons": discuss_buttons(it)})
        messages.append(ending)
        return "\n".join(md) + "\n", messages

    # pack: rubric sections follow each other; a message never ends on a bare rubric header
    messages, cur, n = [], cover, 0
    for key in RUBRIC_ORDER:
        if not groups[key]:
            continue
        emoji, name = RUBRICS[key].split(" ", 1)
        header = f"{emoji} <b>{html.escape(name.upper())}</b>"
        first = True
        for item_id, it, ev in groups[key]:
            n += 1
            block = _tg_item(n, it, ev, style)
            piece = f"{header}\n\n{block}" if first else block
            sep = "\n\n\n" if first else "\n\n"
            if _tg_len(cur) + _tg_len(sep + piece) > TG_LIMIT:
                messages.append(cur)
                cur = piece if first else f"{header} <i>(далі)</i>\n\n{block}"
            else:
                cur = f"{cur}{sep}{piece}"
            first = False
    messages.append(cur)
    messages[-1] += "\n\n" + ending
    return "\n".join(md) + "\n", messages


def load_digest(con, digest_id: str | None):
    """Rebuild render() input for a past digest from the log (latest digest by default)."""
    d = con.sql("SELECT digest_id, created_at, highlights_uk, points FROM digests "
                + ("WHERE digest_id = ? " if digest_id else "")
                + "ORDER BY created_at DESC LIMIT 1", params=[digest_id] if digest_id else None).fetchall()
    if not d:
        raise SystemExit(f"digest not found: {digest_id or '(none yet)'}")
    d = d[0]
    rows = con.sql("""
        SELECT di.item_id, c.rubric, di.rubric = 'headline' AS headline, c.title_uk, c.summary_uk,
               c.importance, c.version,
               (SELECT list(u.url ORDER BY u.recorded_at) FROM item_urls u WHERE u.item_id = di.item_id)
        FROM digest_items di JOIN current_items c USING (item_id)
        WHERE di.digest_id = ? ORDER BY di.position""", params=[d[0]]).fetchall()
    items = []
    for item_id, rubric, headline, t, s, imp, ver, urls in rows:
        seen, uniq = set(), []
        for u in urls or []:
            if canonical_url(u) not in seen:
                seen.add(canonical_url(u)); uniq.append(u)
        items.append((item_id, rubric, headline,
                      {"title_uk": t, "summary_uk": s, "importance": imp, "urls": uniq},
                      "updated" if ver > 1 else "created"))
    return d[0], d[1], d[2], d[3] or [], items


def cmd_preview(args) -> int:
    """Render a past digest with the current layout; optionally send it (not logged as a delivery)."""
    con = connect()
    digest_id, created, highlights, points, items = load_digest(con, args.digest)
    _, msgs = render(items, highlights or "", created.astimezone(KYIV), digest_id, style=args.style, points=points)
    if not args.send:
        print("\n\n=====\n\n".join(m if isinstance(m, str) else m["text"] + (f"\n[preview: {m['preview_url']} {'large' if m['large'] else 'small'}]" if m.get("preview_url") else "") + (f"\n[buttons: {', '.join(b['text'] for b in m['buttons']['inline_keyboard'][0])}]" if m.get('buttons') else '') for m in msgs))
        return 0
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set")
        return 3
    if args.note:
        msgs = [f"<i>{html.escape(args.note)}</i>"] + msgs
    ids, err = tg_send_all(token, chat, msgs)
    print(f"preview sent {len(ids)}/{len(msgs)}" + (f"; error: {err}" if err else ""))
    return 0 if err is None else 1


# ---------------------------------------------------------------- send

def tg_send_all(token: str, chat: str, messages: list[str],
                silent: bool = False) -> tuple[list[str], str | None]:
    """Send messages in order; only the first one notifies (none if silent), the rest arrive silently."""
    ids, err = [], None
    for i, m in enumerate(messages):
        # a message is plain HTML text, or {"text", "preview_url", "large"} for an item with a preview
        if isinstance(m, str):
            m = {"text": m}
        preview = {"is_disabled": True}
        if m.get("preview_url"):
            preview = {"url": m["preview_url"],
                       "prefer_large_media" if m.get("large") else "prefer_small_media": True}
        payload = {"chat_id": chat, "text": m["text"], "parse_mode": "HTML",
                   "disable_notification": silent or i > 0, "link_preview_options": preview}
        if m.get("buttons"):
            payload["reply_markup"] = m["buttons"]
        body = json.dumps(payload).encode()
        for attempt in range(3):
            req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    ids.append(str(json.loads(r.read())["result"]["message_id"]))
                err = None
                break
            except urllib.error.HTTPError as e:
                raw = e.read()[:300].decode(errors="replace")
                err = f"HTTP {e.code}: {raw}"
                if e.code == 429:   # flood control: wait as told and retry
                    try:
                        wait = json.loads(raw)["parameters"]["retry_after"]
                    except Exception:
                        wait = 5
                    time.sleep(min(int(wait), 60) + 1)
                    continue
                break
            except Exception as e:
                err = f"{type(e).__name__}: {e}"[:300]
                break
        if err:
            break
        if len(messages) > 5:
            time.sleep(1.1)   # stay under Telegram's ~1 message/second per chat
    return ids, err


def delivered(con, digest_id: str) -> tuple[int, bool]:
    """How many messages of a digest already reached Telegram, and whether it is complete."""
    n, done = con.execute("""
        SELECT coalesce(sum(len(message_ids)), 0), coalesce(bool_or(ok), false)
        FROM deliveries WHERE digest_id = ? AND channel = 'telegram'
    """, [digest_id]).fetchone()
    return int(n), done


def page_image(url: str) -> str | None:
    """The https picture that a page offers for link previews, the same one Telegram shows."""
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; news-digest/1.0; link preview)", "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=12) as r:
        base, head = r.geturl(), r.read(600_000).decode("utf-8", "replace")
    found = {}
    for tag in re.findall(r"<meta\b[^>]*>", head, re.I):
        attrs = {k.lower(): a or b for k, a, b in re.findall(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag)}
        name = (attrs.get("property") or attrs.get("name") or "").lower()
        if attrs.get("content"):
            found.setdefault(name, attrs["content"])
    for name in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src"):
        if found.get(name):
            image = urllib.parse.urljoin(base, html.unescape(found[name]).strip())
            if image.startswith("http://"):   # an https site cannot show it
                image = "https://" + image[len("http://"):]
            if image.startswith("https://") and len(image) < 2000:
                return image
    return None


def cmd_images(args) -> int:
    """Find pictures for the newest news that were not looked at yet."""
    con = connect()
    rows = con.execute("""
        SELECT c.item_id, list(u.url ORDER BY u.recorded_at DESC, u.rowid) FROM current_items c
        JOIN item_urls u USING (item_id)
        WHERE c.item_id NOT IN (SELECT item_id FROM item_images)
        GROUP BY c.item_id, c.first_seen_at ORDER BY c.first_seen_at DESC LIMIT ?
    """, [args.limit]).fetchall()

    def look(row):
        for url in row[1][:3]:
            try:
                if image := page_image(url):
                    return row[0], image, url
            except Exception:   # a page that does not answer only costs its picture
                continue
        return row[0], None, None

    with ThreadPoolExecutor(16) as pool:
        found = list(pool.map(look, rows))
    t = now_utc()
    append("item_images", [{"item_id": i, "image_url": image, "page_url": page, "recorded_at": t}
                           for i, image, page in found], t.strftime("%Y%m%dT%H%MZ"))
    print(f"pictures: {sum(1 for f in found if f[1])} of {len(found)} news")
    return 0


def wait_for_site(digest_id: str, seconds: int) -> bool:
    """Wait until the website shows the issue, because the message leads there."""
    end = time.monotonic() + seconds
    while True:
        try:   # the changing address keeps caches from answering with an old "not found"
            req = urllib.request.Request(f"{SITE_URL}data/issues/{digest_id}.json?t={time.time_ns()}",
                                         headers={"User-Agent": "news-digest/1.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                if r.status == 200:
                    return True
        except OSError:   # not there yet, or no network
            pass
        if time.monotonic() >= end:
            return False
        time.sleep(min(15, max(1, end - time.monotonic())))


def cmd_send(args) -> int:
    """Send the digest. A repeated call goes on from the first message that did not arrive."""
    payload = json.loads((RUN / "telegram.json").read_text())
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    t = now_utc()
    if not token or not chat:
        print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set: delivery skipped")
        append("deliveries", [{"digest_id": payload["digest_id"], "channel": "telegram", "sent_at": t,
                               "ok": False, "message_ids": [], "error": "not configured"}],
               payload["run_id"])
        return 3
    total = len(payload["messages"])
    before, done = delivered(connect(), payload["digest_id"])
    if done or before >= total:
        print(f"already sent: {before}/{total} message(s)")
        return 0
    if not before and not wait_for_site(payload["digest_id"], args.wait):
        print(f"WARN: the website does not show {payload['digest_id']} yet, sending anyway")
    t = now_utc()   # the wait can take minutes
    ids, err = tg_send_all(token, chat, payload["messages"][before:], silent=before > 0)
    append("deliveries", [{"digest_id": payload["digest_id"], "channel": "telegram", "sent_at": t,
                           "ok": err is None, "message_ids": ids, "error": err}], payload["run_id"])
    print(f"sent {before + len(ids)}/{total} message(s)" + (f"; error: {err}" if err else ""))
    return 0 if err is None else 1


# ---------------------------------------------------------------- embeddings + search

def _embedder():
    try:
        from fastembed import TextEmbedding
    except ImportError:
        return None
    return TextEmbedding(EMBED_MODEL)


def item_text(r) -> str:
    return f"{r[1] or ''}. {r[2] or ''}. {r[3] or ''}"


def cmd_embed(args) -> int:
    emb = _embedder()
    if emb is None:
        print("fastembed is not installed: pip install fastembed (embeddings skipped)")
        return 3
    con = connect()
    rows = con.execute("""
        SELECT c.item_id, c.title_orig, c.title_uk, c.summary_uk FROM current_items c
        LEFT JOIN (SELECT DISTINCT item_id FROM embeddings WHERE model = ?) e USING (item_id)
        WHERE e.item_id IS NULL
    """, [EMBED_MODEL]).fetchall()
    if not rows:
        print("no items without embeddings")
        return 0
    texts = [("passage: " if "e5" in EMBED_MODEL else "") + item_text(r) for r in rows]
    vecs = list(emb.embed(texts))
    t = now_utc()
    run_id = t.strftime("%Y%m%dT%H%MZ")
    append("embeddings", [{"item_id": r[0], "model": EMBED_MODEL, "dim": len(v),
                           "vec": [float(x) for x in v], "recorded_at": t}
                          for r, v in zip(rows, vecs)], run_id)
    print(f"embedded {len(rows)} items with {EMBED_MODEL}")
    return 0


def cmd_search(args) -> int:
    con = connect()
    try:
        con.execute("INSTALL fts; LOAD fts;")
    except duckdb.Error as e:
        print(f"fts extension unavailable ({str(e).splitlines()[0][:80]}); using substring match",
              file=sys.stderr)
        like = f"%{args.query}%"
        for r in con.execute("""SELECT item_id, first_seen_at::DATE, rubric, title_uk FROM current_items
                WHERE title_uk ILIKE ? OR summary_uk ILIKE ? OR coalesce(title_orig,'') ILIKE ?
                   OR array_to_string(entities, ' ') ILIKE ?
                ORDER BY first_seen_at DESC LIMIT ?""", [like, like, like, like, args.k]).fetchall():
            print(f"{r[0]}  {r[1]}  [{r[2]}]  {r[3]}")
        return 0
    con.execute("CREATE TABLE s AS SELECT item_id, coalesce(title_orig,'') || ' ' || title_uk || ' ' "
                "|| summary_uk || ' ' || array_to_string(entities, ' ') || ' ' || "
                "array_to_string(tags, ' ') AS body FROM current_items")
    if con.execute("SELECT count(*) FROM s").fetchone()[0] == 0:
        print("log is empty")
        return 0
    con.execute("PRAGMA create_fts_index('s', 'item_id', 'body', stemmer = 'none', "
                "strip_accents = 1, lower = 1)")
    con.execute("CREATE TABLE bm AS SELECT item_id, fts_main_s.match_bm25(item_id, ?) AS score "
                "FROM s", [args.query])
    use_vec = False
    if not args.no_vectors and con.execute(
            "SELECT count(*) FROM embeddings WHERE model = ?", [EMBED_MODEL]).fetchone()[0]:
        emb = _embedder()
        if emb is not None:
            q = list(emb.embed([("query: " if "e5" in EMBED_MODEL else "") + args.query]))[0]
            dim = len(q)
            con.execute(f"""CREATE TABLE vs AS SELECT item_id,
                 1 - array_cosine_distance(vec::FLOAT[{dim}], ?::FLOAT[{dim}]) AS sim
                 FROM embeddings WHERE model = ? AND dim = {dim}""", [list(map(float, q)), EMBED_MODEL])
            use_vec = True
    if use_vec:  # reciprocal-rank fusion of BM25 and vector ranks
        sql = """
          WITH b AS (SELECT item_id, row_number() OVER (ORDER BY score DESC) rb FROM bm WHERE score IS NOT NULL),
               v AS (SELECT item_id, row_number() OVER (ORDER BY sim DESC) rv FROM vs)
          SELECT c.item_id, c.first_seen_at::DATE, c.rubric, c.title_uk,
                 coalesce(1.0/(60+rb),0) + coalesce(1.0/(60+rv),0) AS score
          FROM current_items c LEFT JOIN b USING (item_id) LEFT JOIN v USING (item_id)
          WHERE rb IS NOT NULL OR rv <= 50 ORDER BY score DESC LIMIT ?"""
    else:
        sql = """SELECT c.item_id, c.first_seen_at::DATE, c.rubric, c.title_uk, score
                 FROM bm JOIN current_items c USING (item_id) WHERE score IS NOT NULL
                 ORDER BY score DESC LIMIT ?"""
    for r in con.execute(sql, [args.k]).fetchall():
        print(f"{r[0]}  {r[1]}  [{r[2]}]  {r[3]}  ({r[4]:.3f})")
    if not use_vec:
        print("(full-text only; run `embed` with fastembed installed for semantic search)",
              file=sys.stderr)
    return 0


# ---------------------------------------------------------------- sql / export / status

def cmd_show(args) -> int:
    """Everything the log knows about one item: for discussion sessions started from Telegram."""
    con = connect()
    r = con.sql("""SELECT item_id, version, rubric, headline, importance, title_uk, title_orig, summary_uk,
                          tags, entities, published_at, first_seen_at FROM current_items WHERE item_id = ?""",
                params=[args.item_id]).fetchall()
    if not r:
        print(f"item not found: {args.item_id}")
        return 1
    (iid, ver, rub, head, imp, tuk, torig, summ, tags, ents, pub, first) = r[0]
    print(f"{iid} (v{ver}) · {RUBRICS.get(rub, rub)}{' · headline' if head else ''} · importance {imp}")
    print(f"{tuk}\n{torig or ''}\n\n{summ}\n")
    print(f"tags: {', '.join(tags or [])}\nentities: {', '.join(ents or [])}")
    print(f"published: {pub} · first seen: {first}")
    print("urls:")
    for (u,) in con.sql("SELECT DISTINCT url FROM item_urls WHERE item_id = ?", params=[iid]).fetchall():
        print(f"  {u}")
    rel = con.sql("""SELECT l.related_id, c.title_uk FROM item_links l LEFT JOIN current_items c
                     ON c.item_id = l.related_id WHERE l.item_id = ? OR l.related_id = ?""",
                  params=[iid, iid]).fetchall()
    for rid, t in rel:
        if rid != iid:
            print(f"related: {rid} {t or ''}")
    return 0


def cmd_sql(args) -> int:
    con = connect()
    res = con.sql(args.query)
    if res is not None:
        res.show(max_rows=args.max_rows, max_width=220)
    return 0


def cmd_export_db(args) -> int:
    con = connect()
    path = Path(args.path)
    if path.exists():
        path.unlink()
    con.execute(f"ATTACH '{path}' AS out")
    for t in TABLES:
        con.execute(f"CREATE TABLE out.{t} AS SELECT * FROM {t}")
    for (name, sql) in con.execute(
            "SELECT view_name, sql FROM duckdb_views() WHERE NOT internal AND database_name = 'memory'"
    ).fetchall():
        con.execute("USE out")
        con.execute(sql)
        con.execute("USE memory")
    con.execute("DETACH out")
    print(f"wrote {path}")
    return 0


def cmd_status(args) -> int:
    con = connect()
    con.sql("SELECT run_id, kind, status, started_at FROM runs ORDER BY started_at DESC LIMIT 5").show()
    con.sql("""SELECT source_id, count(*) runs, sum(ok::INT) ok, last(error ORDER BY fetched_at) last_error
               FROM source_status GROUP BY ALL HAVING sum(ok::INT) < count(*) ORDER BY ok""").show()
    con.sql("""SELECT (SELECT count(*) FROM current_items) items,
                      (SELECT count(*) FROM raw_fetches) raw_fetches,
                      (SELECT count(*) FROM digests) digests,
                      (SELECT count(*) FROM embeddings) embeddings""").show()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--hours", type=int, default=24, help="look-back when there is no previous run")
    c.add_argument("--max-age-hours", type=int, default=72, help="ignore entries older than this")
    c.add_argument("--similar-days", type=int, default=14, help="look for similar logged items this far back")
    c.add_argument("--similar-k", type=int, default=3, help="similar logged items per candidate")
    c.add_argument("--similar-min", type=float, default=0.5, help="minimum cosine similarity to list")
    c.add_argument("--words-min", type=float, default=15, help="minimum BM25 score to list")
    c.add_argument("--id-days", type=int, default=60, help="look for the same arXiv/CVE number this far back")
    c.add_argument("--recent-hours", type=int, default=36, help="recent_titles window")
    c.add_argument("--snippet-chars", type=int, default=300, help="snippet length in candidates.json")
    c.set_defaults(fn=cmd_collect)
    i = sub.add_parser("ingest")
    i.add_argument("file")
    i.set_defaults(fn=cmd_ingest)
    su = sub.add_parser("summary")
    su.add_argument("file", help="JSON with highlights_uk and points, as in run/selection.json")
    su.add_argument("--digest", help="digest_id, default: latest")
    su.set_defaults(fn=cmd_summary)
    sn = sub.add_parser("send")
    sn.add_argument("--wait", type=int, default=480, help="seconds to wait until the website shows the issue")
    sn.set_defaults(fn=cmd_send)
    pv = sub.add_parser("preview")
    pv.add_argument("--digest", help="digest_id, default: latest")
    pv.add_argument("--style", choices=TG_STYLES, default=None)
    pv.add_argument("--send", action="store_true", help="send to Telegram (not logged)")
    pv.add_argument("--note", help="italic line sent before the preview")
    pv.set_defaults(fn=cmd_preview)
    sub.add_parser("embed").set_defaults(fn=cmd_embed)
    im = sub.add_parser("images")
    im.add_argument("--limit", type=int, default=300, help="news to look at in one call, newest first")
    im.set_defaults(fn=cmd_images)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=15)
    s.add_argument("--no-vectors", action="store_true")
    s.set_defaults(fn=cmd_search)
    sh = sub.add_parser("show")
    sh.add_argument("item_id")
    sh.set_defaults(fn=cmd_show)
    q = sub.add_parser("sql")
    q.add_argument("query")
    q.add_argument("--max-rows", type=int, default=50)
    q.set_defaults(fn=cmd_sql)
    e = sub.add_parser("export-db")
    e.add_argument("path", nargs="?", default="news.duckdb")
    e.set_defaults(fn=cmd_export_db)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    a = p.parse_args()
    os.chdir(ROOT)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
