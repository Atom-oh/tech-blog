"""Structured data: safe serialization, video selection and the generated pages in the repository."""
import json
from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit

import build

ROOT = Path(build.__file__).resolve().parent
LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def blocks(html):
    return [json.loads(b) for b in LD.findall(html)]


class SerializationTest(unittest.TestCase):
    def test_script_cannot_be_closed_by_text(self):
        out = build.json_ld({"headline": "</script><b>&amp;\u2028"})
        body = LD.search(out).group(1)
        for raw in ("<", ">", "&", "\u2028"):
            self.assertNotIn(raw, body)
        self.assertEqual(json.loads(body)["headline"], "</script><b>&amp;\u2028")


class VideoSelectionTest(unittest.TestCase):
    post = {"slug": "linux-file-read", "src": "posts/linux-file-read.md", "title": "t",
            "url": f"{build.SITE_URL}/linux-file-read/"}
    figure = ('<figure class="video"><video aria-label="Name" poster="{poster}">'
              '<source src="/assets/videos/linux-file-read/read.mp4" type="video/mp4"></video>'
              '<figcaption>Caption <a href="/x">link</a></figcaption></figure>')
    meta = {"/assets/videos/linux-file-read/read.mp4": {"uploadDate": "2026-12-19T09:09:25+09:00",
                                                         "duration": "PT20S"}}

    def videos(self, body, meta):
        return build.post_videos(dict(self.post, body=body), meta)

    def test_measured_local_video_becomes_video_object(self):
        [video] = self.videos(self.figure.format(poster="/assets/videos/linux-file-read/poster.png"), self.meta)
        self.assertEqual(video["contentUrl"], f"{build.SITE_URL}/assets/videos/linux-file-read/read.mp4")
        self.assertEqual(video["thumbnailUrl"], [f"{build.SITE_URL}/assets/videos/linux-file-read/poster.png"])
        self.assertEqual((video["name"], video["description"], video["duration"]), ("Name", "Caption", "PT20S"))

    def test_relative_paths_resolve_from_the_post_directory(self):
        body = self.figure.format(poster="../assets/videos/linux-file-read/poster.png").replace(
            'src="/assets', 'src="../assets')
        [video] = self.videos(body, self.meta)
        self.assertTrue(video["thumbnailUrl"][0].startswith(f"{build.SITE_URL}/assets/"))

    def test_video_without_measured_metadata_is_skipped(self):
        self.assertEqual(self.videos(self.figure.format(poster="/assets/videos/linux-file-read/poster.png"), {}), [])

    def test_external_video_is_skipped(self):
        body = ('<figure class="video"><video src="https://example.com/a.mp4" poster="https://example.com/a.jpg">'
                '</video></figure>')
        self.assertEqual(self.videos(body, self.meta), [])

    def test_duration_format(self):
        import video_metadata
        self.assertEqual(video_metadata.iso_duration(20.0), "PT20S")
        self.assertEqual(video_metadata.iso_duration(560.9), "PT9M20.9S")
        self.assertEqual(video_metadata.iso_duration(3600.04), "PT1H0S")


class GeneratedPagesTest(unittest.TestCase):
    """Checks the committed output, so run python3 build.py first."""

    def local(self, url):
        parts = urlsplit(url)
        self.assertEqual((parts.scheme, parts.netloc), ("https", "blog.atomai.click"), url)
        return ROOT / parts.path.lstrip("/")

    def test_every_generated_post_has_one_valid_article(self):
        for md in sorted(build.POSTS.glob("*.md")):
            p = build.parse(md)
            if p["standalone"]:
                continue
            with self.subTest(p["slug"]):
                html = (ROOT / p["slug"] / "index.html").read_text(encoding="utf-8")
                found = blocks(html)
                self.assertEqual(len(found), 1)
                data = found[0]
                self.assertEqual(data["@type"], "TechArticle")
                self.assertEqual(data["headline"], p["title"])
                self.assertEqual(data["url"], p["url"])
                self.assertIn(f'<link rel="canonical" href="{p["url"]}">', html)
                self.assertEqual(data["datePublished"], f'{p["date"]:%Y-%m-%d}')
                self.assertEqual(data["author"][0]["name"], "Atom")
                for image in data.get("image", []):
                    self.assertTrue(self.local(image).is_file(), image)
                for video in data.get("video", []):
                    for key in ("name", "description", "thumbnailUrl", "uploadDate", "duration", "contentUrl"):
                        self.assertTrue(video.get(key), key)
                    self.assertTrue(self.local(video["contentUrl"]).is_file())
                    for thumb in video["thumbnailUrl"]:
                        self.assertTrue(self.local(thumb).is_file(), thumb)
                    self.assertRegex(video["uploadDate"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(Z|[+-]\d\d:\d\d)$")
                    self.assertRegex(video["duration"], r"^PT(\d+H)?(\d+M)?\d+(\.\d)?S$")

    def test_linux_file_read_links_the_20_second_video(self):
        [data] = blocks((ROOT / "linux-file-read/index.html").read_text(encoding="utf-8"))
        [video] = data["video"]
        self.assertEqual(video["duration"], "PT20S")
        self.assertEqual(video["contentUrl"], f"{build.SITE_URL}/assets/videos/linux-file-read/read.mp4")

    def test_post_without_video_has_no_video_property(self):
        [data] = blocks((ROOT / "eks-root-user-mode/index.html").read_text(encoding="utf-8"))
        self.assertNotIn("video", data)


if __name__ == "__main__":
    unittest.main()
