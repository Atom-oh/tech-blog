"""Structured data: safe serialization, video selection and the generated pages in the repository."""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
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

    def test_link_rewriting_does_not_touch_json_text(self):
        text = "src='/assets/a.png' href=\"/x/\""
        with TemporaryDirectory() as directory, patch.object(build, "ROOT", Path(directory)):
            build.write("post/index.html", build.json_ld({"headline": text}))
            out = (Path(directory) / "post/index.html").read_text()
        self.assertEqual(json.loads(LD.search(out).group(1))["headline"], text)


class FrontMatterTest(unittest.TestCase):
    def parse(self, front, body="body"):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "post.md"
            path.write_text(f"---\ntitle: T\ndescription: D\n{front}\n---\n{body}\n", encoding="utf-8")
            return build.parse(path)

    def test_updated_becomes_date_modified(self):
        p = self.parse("date: 2026-12-01\nupdated: 2026-12-05")
        data = build.article_data(dict(p, slug="post", url=f"{build.SITE_URL}/post/"), {})
        self.assertEqual((data["datePublished"], data["dateModified"]), ("2026-12-01", "2026-12-05"))
        self.assertNotIn("dateModified", build.article_data(self.parse("date: 2026-12-01"), {}))

    def test_updated_before_date_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.parse("date: 2026-12-05\nupdated: 2026-12-01")

    def test_malformed_updated_is_rejected(self):
        for bad in ("2026-13-01", "2026/12/05", "soon"):
            with self.subTest(bad), self.assertRaises(SystemExit) as error:
                self.parse(f"date: 2026-12-01\nupdated: {bad}")
            self.assertIn("updated must be YYYY-MM-DD", str(error.exception))

    def test_last_modified_is_updated_or_else_date(self):
        for front, day in (("date: 2026-12-01\nupdated: 2026-12-05", 5), ("date: 2026-12-01", 1), ("date: 2026-12-01\nupdated:", 1)):
            with self.subTest(front):
                self.assertEqual(build.last_modified(self.parse(front)), build.datetime(2026, 12, day, tzinfo=build.timezone.utc))

    def test_order_defaults_to_zero_and_must_be_an_integer(self):
        self.assertEqual(self.parse("date: 2026-12-01")["order"], 0)
        self.assertEqual(self.parse("date: 2026-12-01\norder: 5")["order"], 5)
        for bad in ("first", "1.5", ""):
            with self.subTest(bad), self.assertRaises(SystemExit) as error:
                self.parse(f"date: 2026-12-01\norder: {bad}")
            self.assertIn("order must be an integer", str(error.exception))

    def test_posts_sort_by_date_then_order_then_slug(self):
        def post(slug, day, order=0):
            return {"slug": slug, "date": build.datetime(2026, 12, day), "order": order}
        posts = [post("a", 26, 5), post("z", 26, 3), post("m", 26, 4), post("b", 26), post("c", 26),
                 post("old", 25, 9), post("new", 27)]
        self.assertEqual([p["slug"] for p in build.newest_first(posts)],
                         ["new", "a", "m", "z", "c", "b", "old"])

    def test_inline_structured_data_is_rejected(self):
        for body in ('<script type="application/ld+json">{}</script>',
                     '<div itemscope itemtype="https://schema.org/Article"></div>'):
            with self.subTest(body), self.assertRaises(SystemExit):
                self.parse("date: 2026-12-01", body)

    def test_mentioning_ld_json_in_code_is_allowed(self):
        self.parse("date: 2026-12-01", '`<script type="application/ld+json">`')


class VideoMetaFileTest(unittest.TestCase):
    def test_incomplete_entry_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "videos.json"
            path.write_text(json.dumps({"/assets/a.mp4": {"uploadDate": "2026-12-19T00:00:00Z"}}))
            with patch.object(build, "VIDEO_META", path), self.assertRaises(SystemExit):
                build.load_video_meta()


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

    def test_chapters_are_listed_once_in_the_description(self):
        body = self.figure.format(poster="/assets/videos/linux-file-read/poster.png").replace(
            "</figure>", '<nav><a href="#" data-second="0"><time>00:00</time>A</a>'
            '<a href="#" data-second="5"><time>00:05</time>B</a><a href="#" data-second="9"><time>00:09</time>A</a>'
            '</nav></figure>')
        [video] = self.videos(body, self.meta)
        self.assertEqual(video["description"], "Caption. 장면: A · B")

    def test_video_without_measured_metadata_is_skipped(self):
        self.assertEqual(self.videos(self.figure.format(poster="/assets/videos/linux-file-read/poster.png"), {}), [])

    def test_external_video_is_skipped(self):
        body = ('<figure class="video"><video src="https://example.com/a.mp4" poster="https://example.com/a.jpg">'
                '</video></figure>')
        self.assertEqual(self.videos(body, self.meta), [])

    youtube = ('<figure class="video"><iframe src="https://www.youtube-nocookie.com/embed/abcdefghijk?playsinline=1&amp;enablejsapi=1" '
               'title="Player title" data-poster="../assets/videos/linux-file-read/poster.png"></iframe>'
               '<figcaption>Caption · <a href="https://youtu.be/abcdefghijk">watch</a> · '
               '<a href="../assets/videos/linux-file-read/read.mp4">MP4</a></figcaption></figure>')
    youtube_meta = {"https://youtu.be/abcdefghijk": {"uploadDate": "2026-12-19T09:09:25+09:00", "duration": "PT21S"}}

    def test_youtube_embed_with_poster_becomes_video_object(self):
        [video] = self.videos(self.youtube, self.youtube_meta)
        self.assertEqual(video["embedUrl"], "https://www.youtube-nocookie.com/embed/abcdefghijk")
        self.assertEqual(video["contentUrl"], f"{build.SITE_URL}/assets/videos/linux-file-read/read.mp4")
        self.assertEqual(video["thumbnailUrl"], [f"{build.SITE_URL}/assets/videos/linux-file-read/poster.png"])
        self.assertEqual((video["name"], video["description"], video["duration"], video["uploadDate"]),
                         ("Player title", "Caption", "PT21S", "2026-12-19T09:09:25+09:00"))

    def test_youtube_content_url_is_never_the_watch_page(self):
        body = self.youtube.replace('<a href="../assets/videos/linux-file-read/read.mp4">MP4</a>', "")
        [video] = self.videos(body, self.youtube_meta)
        self.assertNotIn("contentUrl", video)

    def test_youtube_link_to_another_cut_is_not_the_content_url(self):
        body = self.youtube.replace('read.mp4">', 'read.mp4" data-other-cut>')
        [video] = self.videos(body, self.youtube_meta)
        self.assertNotIn("contentUrl", video)

    def test_youtube_embed_without_poster_or_metadata_is_skipped(self):
        self.assertEqual(self.videos(self.youtube.replace("data-poster", "data-x"), self.youtube_meta), [])
        self.assertEqual(self.videos(self.youtube, {}), [])

    def test_missing_youtube_poster_file_stops_the_build(self):
        with self.assertRaises(SystemExit):
            self.videos(self.youtube.replace("poster.png", "none.png"), self.youtube_meta)

    def test_duration_format(self):
        import video_metadata
        self.assertEqual(video_metadata.iso_duration(20.0), "PT20S")
        self.assertEqual(video_metadata.iso_duration(560.9), "PT9M20.9S")
        self.assertEqual(video_metadata.iso_duration(3600.04), "PT1H0S")
        self.assertEqual(video_metadata.iso_duration(59.96), "PT1M0S")


class StandalonePageTest(unittest.TestCase):
    page = ('<!doctype html><html><head>\n<title>x</title>\n<link rel="canonical" href="{url}">\n'
            '<link rel="icon" href="../assets/favicon.svg">\n</head><body><h1>T &amp; U</h1>'
            '<a href="/x/">x</a></body></html>\n')

    def run_build(self, html):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "post").mkdir()
            (root / "post/index.html").write_text(html, encoding="utf-8")
            post = {"slug": "post", "src": "posts/post.md", "title": "T & U", "description": "D",
                    "date": build.datetime(2026, 11, 27), "updated": None, "tags": [], "body": "",
                    "url": f"{build.SITE_URL}/post/"}
            with patch.object(build, "ROOT", root):
                build.add_standalone_structured_data(post, {})
                first = (root / "post/index.html").read_text(encoding="utf-8")
                build.add_standalone_structured_data(post, {})
                second = (root / "post/index.html").read_text(encoding="utf-8")
            return first, second

    def test_block_is_added_once_and_rebuild_keeps_the_page_identical(self):
        original = self.page.format(url=f"{build.SITE_URL}/post/")
        first, second = self.run_build(original)
        self.assertEqual(first, second)
        self.assertEqual(first.count("application/ld+json"), 1)
        self.assertEqual(blocks(first)[0]["headline"], "T & U")
        # Only the JSON-LD line is new; hand-written links stay as written.
        self.assertEqual(re.sub(r'\n<script type="application/ld\+json">.*?</script>', "", first), original)

    def test_hand_written_structured_data_is_rejected(self):
        html = self.page.format(url=f"{build.SITE_URL}/post/").replace(
            "</head>", '<script type="application/ld+json">{}</script></head>')
        with self.assertRaises(SystemExit):
            self.run_build(html)

    def test_hand_written_block_right_after_canonical_is_rejected_not_replaced(self):
        url = f"{build.SITE_URL}/post/"
        for gap in ("\n", "\n\n"):
            html = self.page.format(url=url).replace(
                f'{url}">\n', f'{url}">{gap}<script type="application/ld+json">{{"@type":"BreadcrumbList"}}</script>\n')
            with self.subTest(repr(gap)), self.assertRaises(SystemExit):
                self.run_build(html)

    def test_outdated_generated_block_is_replaced(self):
        url = f"{build.SITE_URL}/post/"
        old = build.json_ld({"@context": "https://schema.org", "@type": "TechArticle", "@id": f"{url}#article",
                             "headline": "old"}).replace("\n  <script", "\n<script", 1)
        first, _ = self.run_build(self.page.format(url=url).replace(f'{url}">', f'{url}">{old}'))
        self.assertEqual([b["headline"] for b in blocks(first)], ["T & U"])

    def test_canonical_link_is_required_once(self):
        page = self.page.format(url=f"{build.SITE_URL}/post/")
        for html in (page.replace("canonical", "alternate"), page.replace("</head>", page.split("\n")[2] + "</head>")):
            with self.subTest(html), self.assertRaises(SystemExit):
                self.run_build(html)

    def test_headline_must_match_the_visible_title(self):
        with self.assertRaises(SystemExit):
            self.run_build(self.page.format(url=f"{build.SITE_URL}/post/").replace("T &amp; U", "Other"))
        # A commented-out heading does not count, and tag case does not matter.
        html = self.page.format(url=f"{build.SITE_URL}/post/").replace(
            "<body><h1>T &amp; U</h1>", "<body><!-- <h1>Other</h1> --><H1>T &amp; U</H1>")
        self.run_build(html)


class GeneratedPagesTest(unittest.TestCase):
    """Checks the committed output, so run python3 build.py first."""

    def local(self, url):
        parts = urlsplit(url)
        self.assertEqual((parts.scheme, parts.netloc), ("https", "blog.atomai.click"), url)
        return ROOT / parts.path.lstrip("/")

    def test_every_generated_post_has_one_valid_article(self):
        for md in sorted(build.POSTS.glob("*.md")):
            p = build.parse(md)
            with self.subTest(p["slug"]):
                html = (ROOT / p["slug"] / "index.html").read_text(encoding="utf-8")
                found = blocks(html)
                self.assertEqual(len(found), 1)
                self.assertEqual(html.count("application/ld+json"), 1)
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
                    for key in ("name", "description", "thumbnailUrl", "uploadDate", "duration"):
                        self.assertTrue(video.get(key), key)
                    self.assertTrue(video.get("contentUrl") or video.get("embedUrl"))
                    if "contentUrl" in video:
                        self.assertTrue(self.local(video["contentUrl"]).is_file())
                    for thumb in video["thumbnailUrl"]:
                        self.assertTrue(self.local(thumb).is_file(), thumb)
                    self.assertRegex(video["uploadDate"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(Z|[+-]\d\d:\d\d)$")
                    self.assertRegex(video["duration"], r"^PT(\d+H)?(\d+M)?\d+(\.\d)?S$")

    def test_sitemap_has_each_post_with_its_last_modified_date(self):
        found = dict(re.findall(r"<url><loc>(.*?)</loc><lastmod>(.*?)</lastmod></url>", (ROOT / "sitemap.xml").read_text(encoding="utf-8")))
        posts = [build.parse(md) for md in build.POSTS.glob("*.md")]
        self.assertTrue(any(p["updated"] and p["updated"] > p["date"] for p in posts))
        self.assertEqual({u: d for u, d in found.items() if u not in (f"{build.SITE_URL}/", f"{build.SITE_URL}/tags/")},
                         {p["url"]: f'{p["updated"] or p["date"]:%Y-%m-%d}' for p in posts})

    def test_linux_file_read_links_the_narrated_player_not_the_silent_cut(self):
        [data] = blocks((ROOT / "linux-file-read/index.html").read_text(encoding="utf-8"))
        [video] = data["video"]
        self.assertEqual(video["duration"], "PT31.2S")
        self.assertEqual(video["embedUrl"], "https://www.youtube-nocookie.com/embed/6PN53cqGXjQ")
        self.assertNotIn("contentUrl", video)

    def test_standalone_guide_links_its_two_videos(self):
        [data] = blocks((ROOT / "elb-envoy-xds-auth-guide/index.html").read_text(encoding="utf-8"))
        self.assertEqual([v["embedUrl"].rsplit("/", 1)[1] for v in data["video"]], ["xS9ccR3xGKU", "Z8FvQlYctjw"])
        self.assertEqual([v["duration"] for v in data["video"]], ["PT9M20.8S", "PT1M30.1S"])
        self.assertEqual(data["datePublished"], "2026-11-27")

    def test_every_replaced_player_has_a_video_object(self):
        found = []
        for md in build.POSTS.glob("*.md"):
            p = build.parse(md)
            players = re.findall(r'<iframe [^>]*data-poster=', p["body"])
            if not players:
                continue
            [data] = blocks((ROOT / p["slug"] / "index.html").read_text(encoding="utf-8"))
            videos = [v for v in data.get("video", []) if "embedUrl" in v]
            self.assertEqual(len(videos), len(players), p["slug"])
            found += [v["embedUrl"] for v in videos]
        self.assertEqual(len(found), len(set(found)))
        self.assertGreaterEqual(len(found), 19)

    def test_post_without_video_has_no_video_property(self):
        [data] = blocks((ROOT / "eks-root-user-mode/index.html").read_text(encoding="utf-8"))
        self.assertNotIn("video", data)


if __name__ == "__main__":
    unittest.main()
