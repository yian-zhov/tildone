"""What a build puts into public/."""
import tempfile
import unittest

from example import Folder
from sitegen import BuildError, build


class SiteTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Folder(temp.name)

    def test_output(self):
        report = build(self.site.root)
        self.assertEqual(report.rendered, ["about", "blog/nuts", "blog/saws", "index", "legal"])
        output = self.site.output()
        self.assertEqual(
            output["about.html"],
            '<title>About - Tools &amp; more</title><main><p>We sell tools.</p>\n'
            '<p>See <a href="/blog/saws.html">Saws</a>.</p></main><footer>Ann</footer>',
        )
        self.assertEqual(
            output["index.html"],
            '<title>Home - Tools &amp; more</title><ul><li><a href="/blog/saws.html">Saws</a> 2024-05-02</li>'
            '<li><a href="/blog/nuts.html">Nuts</a> 2024-05-01</li></ul>',
        )
        self.assertEqual(output["legal.html"], "<p>No warranty &lt;at all&gt;.</p>")

    def test_other_files_in_public_stay(self):
        self.site.write("public/CNAME", "example.com")
        self.site.write("public/old/page.html", "old")
        self.assertEqual(build(self.site.root).removed, ["old/page"])
        self.assertIn("CNAME", self.site.output())

    def test_mistakes(self):
        for name, text, message in (
            ("pages/bad.txt", "date: 2024-01-01\n\nx", "page bad has no title"),
            ("pages/bad.txt", "title: Bad\n\n[[nowhere]]", "there is no page nowhere"),
            ("pages/bad.txt", "title: Bad\ntemplate: no.html\n\nx", "there is no template no.html"),
            ("pages/bad.txt", "title: Bad\ntemplate: a.html\n\nx", "template a.html includes itself"),
        ):
            self.site.write("templates/a.html", "{% include a.html %}")
            self.site.write(name, text)
            with self.assertRaises(BuildError) as caught:
                build(self.site.root)
            self.assertEqual(str(caught.exception), message)
            self.assertFalse(self.site.path("public").exists())
