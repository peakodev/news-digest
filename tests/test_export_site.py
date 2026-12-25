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
    add("digests", digest_id="d2", created_at=T2, highlights_uk="Друге",
        points=[{"rubric": "security", "title": "Вада", "text": "Оновіться.", "item_id": "b"}])
    add("digests", digest_id="d3", created_at=T2 + dt.timedelta(hours=1), highlights_uk="Порожній")
    add("items", item_id="a", version=1, recorded_at=T1, rubric="models", title_uk="Стара назва", summary_uk="s")
    add("items", item_id="a", version=2, recorded_at=T2, rubric="models", title_uk="Нова назва", summary_uk="s",
        tags=["claude-code"], entities=["Rare"])
    add("items", item_id="b", version=1, recorded_at=T2, rubric="security", title_uk="Вада", summary_uk="s")
    add("items", item_id="c", version=1, recorded_at=T2, rubric="tech", title_uk="Поза випуском", summary_uk="s")
    add("digest_items", digest_id="d1", item_id="a", position=0, rubric="headline")
    add("digest_items", digest_id="d2", item_id="b", position=0, rubric="headline")
    add("digest_items", digest_id="d2", item_id="a", position=1, rubric="models")
    for u in ("https://www.x.test/1", "https://x.test/2", "javascript:alert(1)", "https://y.test/"):
        add("item_urls", item_id="a", url=u, recorded_at=T1)
    return con


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.con = log()
        self.index, self.issues, self.news = export_site.build(self.con)

    def test_newest_issue_is_first_and_empty_issue_is_left_out(self):
        self.assertEqual([i["id"] for i in self.index["issues"]], ["d2", "d1"])

    def test_issue_has_its_summary_and_an_old_one_has_none(self):
        self.assertEqual(self.issues["d2"]["points"],
                         [{"title": "Вада", "text": "Оновіться.", "news": "b", "rubric": "security"}])
        self.assertEqual(self.issues["d1"]["points"], [])

    def test_old_issue_keeps_the_text_it_was_sent_with(self):
        self.assertEqual(self.issues["d1"]["items"][0]["title"], "Стара назва")
        newer = self.issues["d2"]["items"][1]
        self.assertEqual((newer["title"], newer["updated"]), ("Нова назва", True))

    def test_items_keep_issue_order_and_headline_mark(self):
        self.assertEqual([(i["id"], i["headline"]) for i in self.issues["d2"]["items"]], [("b", True), ("a", False)])

    def test_one_link_per_site_and_only_web_links(self):
        self.assertEqual([s["name"] for s in self.issues["d1"]["items"][0]["sources"]], ["x.test", "y.test"])

    def written(self, index=None, issues=None):
        """Every exported file: {path: value}."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "data"
            export_site.write(out, index or self.index, issues or self.issues, self.news)
            return {p.relative_to(out).as_posix(): json.loads(p.read_text()) for p in out.rglob("*.json")}

    def test_all_news_hold_each_item_once_from_its_newest_issue(self):
        news = self.written()["news/0.json"]
        self.assertEqual([(i["id"], i["issue"], i["title"]) for i in news],
                         [("a", "d2", "Нова назва"), ("b", "d2", "Вада"), ("c", None, "Поза випуском")])

    def test_ids_lie_in_the_places_of_the_news(self):
        files = self.written()
        self.assertEqual(files["ids.json"], [i["id"] for i in files["news/0.json"]])

    def test_news_outside_issues_are_not_in_issues(self):
        self.assertNotIn("c", [i["id"] for issue in self.issues.values() for i in issue["items"]])

    def test_a_new_issue_does_not_move_known_news(self):
        t = T2 + dt.timedelta(days=1)
        self.con.execute("INSERT INTO items (item_id, version, recorded_at, rubric, title_uk) VALUES "
                         "('0', 1, $1, 'tech', 'Нове'), ('a', 3, $1, 'models', 'Оновлене')", [t])
        self.assertEqual([i["id"] for i in export_site.build(self.con)[2]], ["a", "b", "c", "0"])

    def test_nothing_is_newer_than_when_it_was_told(self):
        self.con.execute("UPDATE items SET published_at = '2027-05-01'")
        at = {i["id"]: i["at"] for i in export_site.build(self.con)[2]}
        self.assertEqual(at["a"], self.issues["d2"]["created_at"])
        self.assertEqual(at["c"], export_site.iso(T2))

    def test_catalog_puts_the_newest_first_and_knows_tags(self):
        catalog = self.written()["catalog.json"]
        self.assertEqual(catalog["newest"], [2, 1, 0])
        names = [[catalog["tags"][t][1] for t in tags] for tags in catalog["tagged"]]
        self.assertEqual(names, [["Claude Code", "Claude"], [], []])

    def test_words_lead_to_the_news(self):
        files = self.written()
        self.assertEqual(files[f"words/{export_site.shard('назва')}.json"]["назва"], [0])
        self.assertEqual(files[f"words/{export_site.shard('claude')}.json"]["claude"], [0])
        self.assertEqual(export_site.words("GPT-6.3 і п’ять"), {"gpt-6.3", "6.3", "п'ять", "ять"})

    def test_old_issues_leave_the_index_and_none_is_lost(self):
        head = {k: v for k, v in self.issues["d1"].items() if k not in ("items", "version", "points")}
        heads = [{**head, "id": f"d{n}"} for n in range(65, 0, -1)]
        files = self.written({**self.index, "issues": heads})
        index = files["index.json"]
        self.assertEqual((index["older"], len(index["issues"])), (2, 25))
        self.assertEqual(index["issues"] + files["archive/1.json"] + files["archive/0.json"], heads)


if __name__ == "__main__":
    unittest.main()
