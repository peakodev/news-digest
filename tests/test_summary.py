"""The summary of an issue: what Telegram gets and what the log keeps."""
import argparse
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nd  # noqa: E402

WHEN = dt.datetime(2026, 12, 25, 7, 53, tzinfo=nd.KYIV)


def point(rubric, title, text="Текст."):
    return {"rubric": rubric, "title": title, "text": text, "item_id": None}


class Message(unittest.TestCase):
    def test_one_message_with_grouped_points_and_a_link_to_the_issue(self):
        points = [point("security", "A <b> & C."), point("models", "Модель"), point("security", "Друга вада")]
        (msg,) = nd.summary_messages(points, "Вступ", WHEN, "d1", 21)
        text = msg["text"]
        self.assertIn("25 грудня, ранок", text)
        self.assertIn("• <b>A &lt;b&gt; &amp; C.</b> Текст.", text)
        self.assertEqual(text.count("🛡 Безпека"), 1)
        self.assertLess(text.index("Друга вада"), text.index("Модель"))
        self.assertIn("21 новина<", text)
        self.assertEqual(msg["buttons"]["inline_keyboard"][0][0]["url"], nd.SITE_URL + "#/issue/d1")

    def test_a_long_summary_is_split_between_points_and_nothing_is_lost(self):
        points = [point("tech", f"Пункт {n}", "а" * 700) for n in range(10)]
        msgs = nd.summary_messages(points, "Вступ", WHEN, "d1", 5)
        texts = [m if isinstance(m, str) else m["text"] for m in msgs]
        self.assertGreater(len(texts), 1)
        self.assertTrue(all(nd._tg_len(t) <= nd.TG_LIMIT for t in texts))
        self.assertEqual(sum(t.count("• ") for t in texts), 10)

    def test_news_are_counted_in_ukrainian(self):
        self.assertEqual([nd.news_count(n) for n in (1, 3, 11, 13, 18, 22)],
                         ["1 новина", "3 новини", "11 новин", "13 новин", "18 новин", "22 новини"])


class Ingest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        p = mock.patch.multiple(nd, ROOT=self.root, DATA=self.root / "data", RUN=self.root / "run",
                                DIGESTS=self.root / "digests")
        p.start()
        self.addCleanup(p.stop)

    def ingest(self, points):
        file = self.root / "selection.json"
        file.write_text(json.dumps({
            "run_id": "20261225T0548Z", "highlights_uk": "Вступ", "points": points, "skipped": [],
            "items": [{"rubric": "security", "title_uk": "Вада", "summary_uk": "s", "urls": ["https://www.x.test/1/"]}]}))
        return nd.cmd_ingest(argparse.Namespace(file=str(file)))

    def test_points_are_logged_and_lead_to_their_news(self):
        self.assertEqual(self.ingest([
            {"rubric": "security", "title_uk": "Вада", "text_uk": "Оновіться.", "url": "https://x.test/1"},
            {"rubric": "nope", "title_uk": "Інше", "text_uk": "Текст.", "url": "https://y.test/"}]), 0)
        con = nd.connect()
        item = con.execute("SELECT item_id FROM items").fetchall()[0][0]
        points = nd.load_digest(con, None)[3]
        self.assertEqual([(p["rubric"], p["item_id"]) for p in points], [("security", item), ("tech", None)])
        self.assertIn("- **Вада.** Оновіться.", next(self.root.glob("digests/**/*.md")).read_text())

    def test_an_issue_that_is_out_gets_a_new_summary(self):
        point = {"rubric": "security", "title_uk": "Вада", "text_uk": "Оновіться.", "url": "https://x.test/1"}
        self.ingest([point])
        before = nd.load_digest(nd.connect(), None)
        file = self.root / "summary.json"
        file.write_text(json.dumps({"highlights_uk": "Новий вступ", "points": [{**point, "title_uk": "Нове"}]}))
        with mock.patch.object(nd, "now_utc", lambda: before[1] + dt.timedelta(hours=1)):
            self.assertEqual(nd.cmd_summary(argparse.Namespace(file=str(file), digest=None)), 0)
        con = nd.connect()
        self.assertEqual(len(con.execute("SELECT 1 FROM digests").fetchall()), 1)
        after = nd.load_digest(con, None)
        self.assertEqual((after[1], after[2], after[4]), (before[1], "Новий вступ", before[4]))
        self.assertEqual([(p["title"], p["item_id"]) for p in after[3]], [("Нове", after[4][0][0])])

    def test_without_points_nothing_is_recorded(self):
        self.assertEqual(self.ingest([]), 1)
        self.assertFalse((self.root / "data").exists())

    def test_a_log_written_before_points_still_opens(self):
        out = self.root / "data" / "digests" / "date=2026-12-01"
        out.mkdir(parents=True)
        con = nd.duckdb.connect()
        con.execute(f"COPY (SELECT 'd0' AS digest_id, 'Старе' AS highlights_uk) TO '{out}/a.parquet' (FORMAT parquet)")
        self.assertEqual(nd.connect().execute("SELECT digest_id, points FROM digests").fetchall(), [("d0", None)])


if __name__ == "__main__":
    unittest.main()
