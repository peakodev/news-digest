"""Reading sources: compressed answers, Telegram channels, and the reason a source failed."""
import argparse
import datetime as dt
import gzip
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nd  # noqa: E402

RSS = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>'
       b'<item><title>One</title><link>https://site.test/1</link></item></channel></rss>')
PATTERN = r"^https://site\.test/(news|articles)/"


def post(text, when="2026-12-26T15:11:51+00:00"):
    return (f'<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message_text '
            f'js-message_text" dir="auto">{text}</div><time datetime="{when}" class="time">15:11</time></div>')


class Fetch(unittest.TestCase):
    def entries(self, body, **source):
        answer = io.BytesIO(body)
        answer.status = 200
        with mock.patch.object(nd.urllib.request, "urlopen", return_value=answer):
            import feedparser
            return nd.fetch_feed({"type": "rss", "url": "https://site.test/feed", **source}, feedparser, attempts=1)[1]

    def test_feed_is_read_plain_and_with_unrequested_gzip(self):
        for body in (RSS, gzip.compress(RSS)):
            self.assertEqual([e["title"] for e in self.entries(body)], ["One"])

    def test_channel_without_matching_posts_is_a_failure(self):
        with self.assertRaises(ValueError):
            self.entries(b"<html></html>", type="telegram", link_pattern=PATTERN)


class Telegram(unittest.TestCase):
    def test_post_becomes_an_entry(self):
        page = post('<i class="emoji"><b>\U0001f5de</b></i> <b>SpaceX &amp; Starlink</b><br/><br/>First.<br/><br/>Second.'
                    '<br/><br/><a href="https://site.test/news/a-1/?x=1&amp;y=2"><b>More</b></a>'
                    '<br/><br/><a href="https://t.me/channel">Subscribe</a>')
        [e] = nd.telegram_entries(page, PATTERN)
        self.assertEqual((e["link"], e["title"], e["summary"]),
                         ("https://site.test/news/a-1/?x=1&y=2", "SpaceX & Starlink", "First. Second."))
        self.assertEqual(tuple(e["published_parsed"][:6]), (2026, 12, 26, 15, 11, 51))

    def test_posts_without_an_article_are_left_out(self):
        page = (post('<b>Ad</b><br/><br/><a href="https://shop.test/">Buy</a>') + post("Just text")
                + post('<b>Clip</b><br/><br/><a href="https://site.test/video/1/">Watch</a>'))
        self.assertEqual(nd.telegram_entries(page, PATTERN), [])


class Failure(unittest.TestCase):
    def test_bot_check_is_named(self):
        headers = Message()
        plain = urllib.error.HTTPError("https://site.test", 403, "Forbidden", headers, None)
        self.assertEqual(nd.failure(plain), "HTTP Error 403: Forbidden")
        headers["cf-mitigated"] = "challenge"
        self.assertIn("Cloudflare bot check", nd.failure(plain))


class AfterAnOutage(unittest.TestCase):
    def test_news_published_while_the_source_was_failing_is_offered(self):
        now = nd.now_utc()
        ago = lambda hours: now - dt.timedelta(hours=hours)  # noqa: E731
        item = "<item><title>{0}</title><link>https://site.test/{0}</link><pubDate>{1:%a, %d %b %Y %H:%M:%S} +0000</pubDate></item>"
        feed = f'<rss version="2.0"><channel>{item.format("missed", ago(20))}{item.format("old", ago(40))}</channel></rss>'
        sources = [{"id": i, "name": i, "type": "rss", "url": f"https://{i}.test/", "rubric": "tech"} for i in ("flaky", "steady")]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.multiple(nd, DATA=Path(tmp) / "data", RUN=Path(tmp) / "run",
                                     load_sources=lambda: sources, attach_similar=lambda *a: True):
                for run_id, hours, flaky_ok in (("r1", 26, True), ("r2", 12, False)):
                    nd.append("runs", [{"run_id": run_id, "kind": "collect", "started_at": ago(hours),
                                        "finished_at": ago(hours), "status": "ok", "notes": ""}], run_id)
                    nd.append("source_status", [
                        {"run_id": run_id, "source_id": s, "fetched_at": ago(hours), "ok": ok,
                         "http_status": 200, "entries": 1, "error": None}
                        for s, ok in (("flaky", flaky_ok), ("steady", True))], run_id)
                # Different links per source, or the second one would be dropped as a duplicate.
                with mock.patch.object(nd, "fetch", lambda url: (200, feed.replace("https://site.test/", url).encode())):
                    nd.cmd_collect(argparse.Namespace(hours=24, max_age_hours=72, similar_days=14, id_days=60,
                                                      recent_hours=36, snippet_chars=300))
                got = json.loads((Path(tmp) / "run" / "candidates.json").read_text())["candidates"]
        self.assertEqual([c["url"] for c in got], ["https://flaky.test/missed"])


if __name__ == "__main__":
    unittest.main()
