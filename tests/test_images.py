"""Pictures of the news: which one a page offers, and which ones the site shows."""
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import export_site  # noqa: E402
import nd  # noqa: E402
from test_export_site import T1, log  # noqa: E402


class PageImage(unittest.TestCase):
    def image(self, page):
        body = io.BytesIO(page.encode())
        body.geturl = lambda: "https://site.test/news/1"
        with mock.patch.object(nd.urllib.request, "urlopen", return_value=body):
            return nd.page_image("https://site.test/1")

    def test_attribute_order_quotes_and_entities_do_not_matter(self):
        for tag in ('<meta property="og:image" content="https://cdn.test/a.jpg?x=1&amp;y=2">',
                    "<META content='https://cdn.test/a.jpg?x=1&amp;y=2' data-x property='og:image' />"):
            self.assertEqual(self.image(tag), "https://cdn.test/a.jpg?x=1&y=2")

    def test_relative_and_http_addresses_become_https(self):
        self.assertEqual(self.image('<meta name="twitter:image" content="/a.png">'), "https://site.test/a.png")
        self.assertEqual(self.image('<meta property="og:image" content="http://cdn.test/a.png">'), "https://cdn.test/a.png")

    def test_no_usable_picture(self):
        for page in ("<p>text</p>", '<meta property="og:image" content="">',
                     '<meta property="og:image" content="javascript:alert(1)">'):
            self.assertIsNone(self.image(page))


class ShownPictures(unittest.TestCase):
    def test_shared_logo_is_left_out(self):
        con = log()
        for i in range(4):
            con.execute("INSERT INTO item_images VALUES (?, 'https://x.test/logo.png', NULL, ?)", [f"other{i}", T1])
        con.execute("INSERT INTO item_images VALUES ('b', 'https://x.test/logo.png', NULL, ?), "
                    "('a', 'https://x.test/photo.jpg', NULL, ?)", [T1, T1])
        _, issues, _ = export_site.build(con)
        self.assertEqual({i["id"]: i["image"] for i in issues["d2"]["items"]},
                         {"a": "https://x.test/photo.jpg", "b": None})


if __name__ == "__main__":
    unittest.main()
