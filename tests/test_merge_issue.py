"""The guard that lets a digest branch into main."""
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "merge_issue.sh"


class MergeIssue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.origin, self.work = Path(tmp.name, "origin"), Path(tmp.name, "work")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        subprocess.run(["git", "clone", "-q", self.origin, self.work], check=True, capture_output=True)
        self.git("config", "user.name", "test")
        self.git("config", "user.email", "test@example.com")
        self.git("checkout", "-q", "-B", "main")
        self.base = self.commit({"data/a.parquet": "1", "code.py": "1"})
        self.git("push", "-q", "origin", "main")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.work, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if text is None else path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "change")
        return self.git("rev-parse", "HEAD")

    def branch(self, files):
        self.git("checkout", "-q", "--detach", self.base)
        return self.commit(files)

    def merge(self, commit):
        return subprocess.run([SCRIPT, commit], cwd=self.work, capture_output=True, text=True)

    def main_files(self):
        self.git("fetch", "-q", "origin", "main")
        return set(self.git("ls-tree", "-r", "--name-only", "FETCH_HEAD").split())

    def test_issue_reaches_main(self):
        self.assertEqual(self.merge(self.branch({"data/b.parquet": "2", "digests/b.md": "2"})).returncode, 0)
        self.assertLessEqual({"data/b.parquet", "digests/b.md"}, self.main_files())

    def test_two_issues_from_the_same_base_both_reach_main(self):
        first, second = self.branch({"data/b.parquet": "2"}), self.branch({"data/c.parquet": "3"})
        self.assertEqual(self.merge(first).returncode, 0)
        self.assertEqual(self.merge(second).returncode, 0)
        self.assertLessEqual({"data/b.parquet", "data/c.parquet"}, self.main_files())

    def test_anything_more_than_an_issue_is_refused(self):
        for extra in ({"code.py": "2"}, {"data/a.parquet": "changed"}, {"data/a.parquet": None},
                      {".github/workflows/x.yml": "x"}):
            with self.subTest(extra=extra):
                self.assertEqual(self.merge(self.branch({"data/b.parquet": "2", **extra})).returncode, 1)
                self.assertNotIn("data/b.parquet", self.main_files())

    def test_branch_without_news_is_left_alone(self):
        self.assertEqual(self.merge(self.branch({"code.py": "2"})).returncode, 0)
        self.assertEqual(self.git("rev-parse", "FETCH_HEAD"), self.base)


if __name__ == "__main__":
    unittest.main()
