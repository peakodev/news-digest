"""Turn what the editor wrote (`tags`, `entities`) into the clean tags of the site.

The log is never changed: the vocabulary in config/tags.toml is applied on every export,
so one edit there retags all the news, old and new.
"""
from __future__ import annotations

import re
import tomllib
from collections import Counter
from fnmatch import fnmatchcase
from pathlib import Path

VOCABULARY = Path(__file__).resolve().parent.parent / "config" / "tags.toml"


def key_of(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip().casefold()


class Vocabulary:
    def __init__(self, config: dict):
        self.tags: dict[str, dict] = config["tags"]
        self.auto_from: int = config["auto_from"]
        self.exact: dict[str, str] = {}
        self.globs: list[tuple[str, str]] = []
        for key, tag in self.tags.items():
            for wider in tag.get("implies", []):
                if wider not in self.tags:
                    raise ValueError(f"tag {key} implies unknown tag {wider}")
            for name in (key, key_of(tag["name"]), *map(key_of, tag.get("also", []))):
                if "*" in name:
                    self.globs.append((name, key))
                elif self.exact.setdefault(name, key) != key:
                    raise ValueError(f"{name!r} belongs to both {self.exact[name]} and {key}")
        self.hidden = [key_of(h) for h in config["hidden"]]
        self.titles = {key: re.compile(r"(?<!\w)(?:" + "|".join(map(self._start, tag["title"])) + ")")
                       for key, tag in self.tags.items() if tag.get("title")}

    @staticmethod
    def _start(text: str) -> str:
        """`чип` finds `чипи`; a space at the end, as in `реб `, asks for the whole word."""
        return re.escape(text.casefold().rstrip()) + (r"(?!\w)" if text.endswith(" ") else "")

    @classmethod
    def load(cls, path: Path = VOCABULARY) -> Vocabulary:
        return cls(tomllib.loads(path.read_text()))

    def resolve(self, raw: str) -> str | None:
        """The key of a raw tag or name; None if it is hidden."""
        name = key_of(raw)
        # "claude code" and "claude-code" are one thing.
        for form in (name, name.replace(" ", "-")):
            if form in self.exact:
                return self.exact[form]
        # The longest pattern is the most precise one.
        hits = [(len(glob), key) for glob, key in self.globs if fnmatchcase(name, glob)]
        if hits:
            return max(hits)[1]
        return None if not name or any(fnmatchcase(name, h) for h in self.hidden) else name

    def of(self, title: str, tags: list[str], entities: list[str]) -> list[str]:
        """Keys for one news item, the most telling first: written by the editor, found in the title, implied."""
        keys = dict.fromkeys(k for raw in [*tags, *entities] if (k := self.resolve(raw)))
        text = title.casefold()
        keys.update(dict.fromkeys(k for k, pattern in self.titles.items() if pattern.search(text)))
        queue = list(keys)
        for key in queue:
            for wider in self.tags.get(key, {}).get("implies", []):
                if wider not in keys:
                    keys[wider] = None
                    queue.append(wider)
        return list(keys)


def display_name(raw: str) -> str:
    """A name for a tag that the vocabulary does not have: `data-act` -> `Data act`, `SkyFall` stays."""
    name = re.sub(r"\s+", " ", raw).strip()
    if name != name.lower():
        return name
    name = name.replace("-", " ")
    return name.upper() if len(name) <= 3 else name[0].upper() + name[1:]


def tag_news(news: dict[str, tuple[str, list[str], list[str]]], vocabulary: Vocabulary) -> tuple[dict, dict[str, list[str]]]:
    """{item_id: (title, tags, entities)} -> ({key: {name, count}} most used first, {item_id: keys}).

    A tag outside the vocabulary counts only from `auto_from` news on, so one-off words never reach the site.
    """
    found = {i: vocabulary.of(*row) for i, row in news.items()}
    uses = Counter(k for keys in found.values() for k in keys)
    kept = {k: n for k, n in uses.most_common() if k in vocabulary.tags or n >= vocabulary.auto_from}
    spellings: dict[str, Counter] = {}
    for _, tags, entities in news.values():
        for raw in (*tags, *entities):
            spellings.setdefault(key_of(raw), Counter())[raw] += 1

    def name(key: str) -> str:
        if key in vocabulary.tags:
            return vocabulary.tags[key]["name"]
        # Prefer a spelling with capitals: entities have them, tags do not.
        return display_name(max(spellings[key].items(), key=lambda s: (s[0] != s[0].lower(), s[1]))[0])

    return ({k: {"name": name(k), "count": n} for k, n in kept.items()},
            {i: [k for k in keys if k in kept] for i, keys in found.items()})
