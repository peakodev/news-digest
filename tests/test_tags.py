"""Tests for the tag vocabulary. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from tags import Vocabulary, tag_news  # noqa: E402

CONFIG = {
    "auto_from": 2,
    "hidden": ["release", "robot*"],
    "tags": {
        "claude": {"name": "Claude", "also": ["opus *"], "title": ["claude", "клод"]},
        "claude-code": {"name": "Claude Code", "title": ["claude code"], "implies": ["claude"]},
        "drones": {"name": "Дрони", "also": ["uav"]},
        "ew": {"name": "РЕБ", "title": ["реб "]},
    },
}


class TagsTest(unittest.TestCase):
    def setUp(self):
        self.v = Vocabulary(CONFIG)

    def test_spellings_meet_in_one_tag(self):
        self.assertEqual(self.v.of("", ["uav", "drones"], ["Opus 5.6", "Claude"]), ["drones", "claude"])

    def test_a_narrow_tag_brings_the_wide_one(self):
        self.assertEqual(self.v.of("", [], ["Claude Code"]), ["claude-code", "claude"])

    def test_the_title_fills_what_the_editor_missed(self):
        self.assertEqual(self.v.of("Новий Клод", [], []), ["claude"])
        self.assertEqual(self.v.of("Посилили РЕБ: деталі", [], []), ["ew"])
        self.assertEqual(self.v.of("Ребрендинг", [], []), [])

    def test_hidden_tags_are_left_out(self):
        self.assertEqual(self.v.of("", ["release", "robot-arm"], []), [])

    def test_an_unknown_tag_appears_once_it_is_frequent(self):
        names, tagged = tag_news({"a": ("", ["skyfall"], []), "b": ("", [], ["SkyFall"]), "c": ("", ["once"], [])}, self.v)
        self.assertEqual(names, {"skyfall": {"name": "SkyFall", "count": 2}})
        self.assertEqual(tagged, {"a": ["skyfall"], "b": ["skyfall"], "c": []})

    def test_a_name_in_two_tags_is_an_error(self):
        with self.assertRaises(ValueError):
            Vocabulary({**CONFIG, "tags": {**CONFIG["tags"], "x": {"name": "X", "also": ["uav"]}}})

    def test_the_real_vocabulary_is_valid(self):
        v = Vocabulary.load()
        self.assertEqual(v.of("", ["mavlink"], []), ["ardupilot", "drones"])
        self.assertEqual(v.of("", [], ["Claude Opus 5.6"]), ["claude"])


if __name__ == "__main__":
    unittest.main()
