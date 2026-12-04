#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check the deployable landing page, including GitHub project-path assets."""

import argparse
from html.parser import HTMLParser
import importlib.util
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools/build_site.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
SITE_OUTPUT = None


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.references = []
        self.identifiers = set()

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if "id" in attributes:
            self.identifiers.add(attributes["id"])
        for key in ("href", "src"):
            if key in attributes:
                self.references.append(attributes[key])


class StaticSiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="dirtyshare-site-tests-")
        cls.output = SITE_OUTPUT or builder.build_site(Path(cls.temporary.name) / "site")

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_packaged_assets_and_jekyll_marker(self):
        for name in ("index.html", "styles.css", "app.js", ".nojekyll"):
            self.assertTrue((self.output / name).is_file(), name)
        for target, source in (
            ("assets/logo.png", "assets/branding/dshare-logo-v1.png"),
            ("assets/console-preview.jpg", "docs/images/console-preview.jpg"),
        ):
            self.assertEqual((self.output / target).read_bytes(), (ROOT / source).read_bytes())
        for badge in (ROOT / "assets/badges").glob("*.svg"):
            self.assertEqual((self.output / "assets/badges" / badge.name).read_bytes(), badge.read_bytes())

    def test_links_work_under_a_github_project_path(self):
        count = 0
        for page in self.output.rglob("*.html"):
            parsed = References()
            parsed.feed(page.read_text())
            for reference in parsed.references:
                count += 1
                url = urlsplit(reference)
                if url.scheme in ("http", "https", "mailto", "data"):
                    continue
                self.assertFalse(url.scheme, reference)
                self.assertFalse(reference.startswith("/"), "project-path unsafe URL: " + reference)
                target = (page.parent / unquote(url.path)).resolve() if url.path else page
                self.assertTrue(target == self.output or self.output in target.parents, reference)
                self.assertTrue(target.exists(), "missing site target: " + reference)
                if url.fragment:
                    if target.is_dir():
                        target = target / "index.html"
                    if target.suffix == ".html":
                        target_parser = parsed if target == page else References()
                        if target != page:
                            target_parser.feed(target.read_text())
                        self.assertIn(unquote(url.fragment), target_parser.identifiers, reference)
        self.assertGreater(count, 0, "no page references were checked")
        for stylesheet in self.output.rglob("*.css"):
            for reference in re.findall(r"url\(\s*['\"]?([^)'\"\s]+)", stylesheet.read_text()):
                url = urlsplit(reference)
                if url.scheme in ("http", "https", "data") or reference.startswith("#"):
                    continue
                self.assertFalse(reference.startswith("/"), reference)
                self.assertTrue((stylesheet.parent / unquote(url.path)).is_file(), reference)

    def test_rebuild_removes_stale_generated_files(self):
        with tempfile.TemporaryDirectory(prefix="dirtyshare-site-rebuild-") as temporary:
            output = builder.build_site(Path(temporary) / "output")
            (output / "stale.html").write_text("old artifact")
            builder.build_site(output)
            self.assertFalse((output / "stale.html").exists())
            self.assertTrue((output / "index.html").is_file())

    def test_unowned_output_is_preserved(self):
        with tempfile.TemporaryDirectory(prefix="dirtyshare-site-preserve-") as temporary:
            output = Path(temporary) / "existing"
            output.mkdir()
            document = output / "keep.txt"
            document.write_text("preserve this")
            with self.assertRaisesRegex(ValueError, "nonempty output"):
                builder.build_site(output)
            self.assertEqual(document.read_text(), "preserve this")

    def test_builder_cli_is_independent_of_working_directory(self):
        with tempfile.TemporaryDirectory(prefix="dirtyshare-site-cli-") as temporary:
            output = Path(temporary) / "published"
            result = subprocess.run([sys.executable, str(ROOT / "tools/build_site.py"), str(output)],
                                    cwd=temporary, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((output / "index.html").is_file())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, help="validate an existing built output")
    options, remaining = parser.parse_known_args()
    if options.site:
        SITE_OUTPUT = options.site.resolve()
    unittest.main(argv=[sys.argv[0]] + remaining, verbosity=2)
