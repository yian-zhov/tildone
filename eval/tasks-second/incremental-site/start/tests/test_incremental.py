"""Builds after a change."""
import io
import json
import os
import tempfile
import unittest

from example import Folder
from sitegen import BuildError, build
from sitegen.cli import main

ALL = ["about", "blog/nuts", "blog/saws", "index", "legal"]


class IncrementalTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Folder(temp.name)
        build(self.site.root)

    def check(self, rendered, removed=()):
        """Build, and compare the pages that were rendered, and the output with that of a build from scratch."""
        report = build(self.site.root)
        self.assertEqual((report.rendered, report.removed), (rendered, list(removed)))
        output = self.site.output()
        self.assertEqual(sorted([*report.rendered, *report.kept]), [
            name[:-len(".html")] for name in output if name.endswith(".html")])
        with tempfile.TemporaryDirectory() as scratch:
            fresh = Folder(scratch, self.site.sources())
            build(scratch)
            self.assertEqual(output, fresh.output())
        again = build(self.site.root)
        self.assertEqual((again.rendered, again.kept, again.removed), ([], sorted(again.kept), []))

    def test_nothing_changed(self):
        self.check([])
        for path in self.site.root.rglob("*.*"):
            os.utime(path, (1, 1))
        self.check([])

    def test_a_body(self):
        self.site.replace("pages/blog/saws.txt", "sharp", "very sharp")
        self.check(["blog/saws"])

    def test_a_title_is_shown_in_links_and_lists(self):
        self.site.replace("pages/blog/saws.txt", "Saws", "Hand saws")
        self.check(["about", "blog/nuts", "blog/saws", "index"])

    def test_a_field_that_only_a_list_shows(self):
        self.site.replace("pages/blog/nuts.txt", "2024-05-01", "2024-05-03")
        self.check(["index"])

    def test_tags(self):
        self.site.replace("pages/blog/saws.txt", "post metal", "metal")
        self.check(["index"])
        self.site.replace("pages/about.txt", "title: About", "title: About\ntags: post")
        self.check(["index"])

    def test_new_and_deleted_pages(self):
        self.site.write("pages/blog/axes.txt", "title: Axes\ndate: 2024-05-04\ntags: post\n\nHeavy.")
        self.check(["blog/axes", "index"])
        self.site.write("pages/lonely.txt", "title: Lonely\n\nx")
        self.check(["lonely"])
        self.site.delete("pages/blog/axes.txt")
        self.check(["index"], removed=["blog/axes"])

    def test_a_draft(self):
        self.site.replace("pages/blog/nuts.txt", "title: Nuts", "title: Nuts\ndraft: yes")
        self.check(["index"], removed=["blog/nuts"])

    def test_templates(self):
        self.site.replace("themes/plain/foot.html", "<footer>", "<footer id=foot>")
        self.check(["about", "blog/nuts", "blog/saws"])
        self.site.replace("themes/plain/item.html", "<li>", "<li class=item>")
        self.check(["index"])
        self.site.replace("templates/bare.html", "{{ body }}", "<div>{{ body }}</div>")
        self.check(["legal"])
        self.site.write("templates/unused.html", "x")
        self.check([])

    def test_a_template_of_the_site_is_deleted(self):
        self.site.write("themes/plain/bare.html", "<pre>{{ body }}</pre>")
        self.check([])
        self.site.delete("templates/bare.html")
        self.check(["legal"])

    def test_settings(self):
        self.site.replace("site.json", "Ann", "Bob")
        self.check(["about", "blog/nuts", "blog/saws"])
        self.site.replace("site.json", "plain", "dark")
        self.check(["about", "blog/nuts", "blog/saws", "index"])

    def test_output_that_was_changed_or_deleted(self):
        self.site.write("public/about.html", "oops")
        self.site.delete("public/index.html")
        self.check(["about", "index"])

    def test_a_cache_that_cannot_be_used(self):
        cache = self.site.path(".sitegen-cache.json")
        for text in ("", "{", "[]", "{}", "null", json.dumps({"version": "0"})):
            cache.write_text(text, encoding="utf-8")
            self.check(ALL)
        cache.unlink()
        self.check(ALL)

    def test_a_build_that_fails(self):
        before = self.site.output()
        self.site.replace("pages/blog/saws.txt", "sharp", "blunt")
        self.site.write("pages/bad.txt", "title: Bad\n\n[[nowhere]]")
        for _ in range(2):
            with self.assertRaisesRegex(BuildError, "there is no page nowhere"):
                build(self.site.root)
            self.assertEqual(self.site.output(), before)
        self.site.delete("pages/bad.txt")
        self.check(["blog/saws"])

    def test_a_kept_page_can_become_wrong(self):
        self.site.delete("pages/about.txt")
        with self.assertRaisesRegex(BuildError, "there is no page about"):
            build(self.site.root)

    def test_command_line(self):
        def run(*args):
            out = io.StringIO()
            return main([str(self.site.root), *args], out, out), out.getvalue()
        self.site.delete("pages/legal.txt")
        self.assertEqual(run(), (0, "0 rendered, 4 kept, 1 removed\n"))
        self.assertEqual(run("--full"), (0, "4 rendered, 0 kept, 0 removed\n"))
