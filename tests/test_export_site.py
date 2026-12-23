"""Tests for the website export. Run: python -m unittest discover tests"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import export_site  # noqa: E402

T1 = dt.datetime(2026, 12, 1, 6, tzinfo=dt.timezone.utc)
T2 = T1 + dt.timedelta(hours=5)


def log():
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute((ROOT / "schema" / "tables.sql").read_text())

    def add(table, **row):
        con.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))

    add("digests", digest_id="d1", created_at=T1, highlights_uk="Перше")
    add("digests", digest_id="d2", created_at=T2, highlights_uk="Друге")
    add("digests", digest_id="d3", created_at=T2 + dt.timedelta(hours=1), highlights_uk="Порожній")
    add("items", item_id="a", version=1, recorded_at=T1, rubric="models", title_uk="Стара назва", summary_uk="s")
    add("items", item_id="a", version=2, recorded_at=T2, rubric="models", title_uk="Нова назва", summary_uk="s")
    add("items", item_id="b", version=1, recorded_at=T2, rubric="security", title_uk="Вада", summary_uk="s")
    add("digest_items", digest_id="d1", item_id="a", position=0, rubric="headline")
    add("digest_items", digest_id="d2", item_id="b", position=0, rubric="headline")
    add("digest_items", digest_id="d2", item_id="a", position=1, rubric="models")
    for u in ("https://www.x.test/1", "https://x.test/2", "javascript:alert(1)", "https://y.test/"):
        add("item_urls", item_id="a", url=u, recorded_at=T1)
    return con


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.index, self.issues = export_site.build(log())

    def test_newest_issue_is_first_and_empty_issue_is_left_out(self):
        self.assertEqual([i["id"] for i in self.index["issues"]], ["d2", "d1"])

    def test_old_issue_keeps_the_text_it_was_sent_with(self):
        self.assertEqual(self.issues["d1"]["items"][0]["title"], "Стара назва")
        newer = self.issues["d2"]["items"][1]
        self.assertEqual((newer["title"], newer["updated"]), ("Нова назва", True))

    def test_items_keep_issue_order_and_headline_mark(self):
        self.assertEqual([(i["id"], i["headline"]) for i in self.issues["d2"]["items"]], [("b", True), ("a", False)])

    def test_one_link_per_site_and_only_web_links(self):
        self.assertEqual([s["name"] for s in self.issues["d1"]["items"][0]["sources"]], ["x.test", "y.test"])

    def test_search_holds_each_item_once_from_its_newest_issue(self):
        with tempfile.TemporaryDirectory() as d:
            export_site.write(Path(d) / "data", self.index, self.issues)
            found = json.loads((Path(d) / "data" / "search.json").read_text())["items"]
        self.assertEqual({(i["id"], i["issue"]) for i in found}, {("a", "d2"), ("b", "d2")})


if __name__ == "__main__":
    unittest.main()
