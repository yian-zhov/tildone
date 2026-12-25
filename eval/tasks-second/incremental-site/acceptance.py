import contextlib
import io
import json
import os
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.getcwd())

from sitegen import BuildError, build
from sitegen.cli import main

FILES = {
    "site.json": json.dumps({"theme": "plain", "values": {"name": "N & M", "unused": "x"}}),
    "themes/plain/page.html": "{% include head.html %}{{ body }}{{ page.author }}",
    "themes/plain/head.html": "<title>{{ page.title }} - {{ site.name }}</title>",
    "themes/plain/index.html": "{{ page.title }}{% list news %}",
    "themes/plain/item.html": "<li>{{ page.title }} {{ page.date }} {{ page.url }}</li>",
    "themes/dark/page.html": "<body class=dark>{{ body }}</body>",
    "themes/dark/head.html": "<title>{{ page.title }}</title>",
    "themes/dark/index.html": "dark{% list news %}",
    "themes/dark/item.html": "<p>{{ page.title }}</p>",
    "templates/all.html": "{% list * %}",
    "pages/index.txt": "title: Home\ntemplate: index.html\n\n",
    "pages/map.txt": "title: Map\ntemplate: all.html\n\n",
    "pages/a.txt": "title: A\ndate: 2024-01-01\ntags: news\n\nText of a, see [[b]].",
    "pages/b.txt": "title: B\ndate: 2024-01-02\ntags: news\n\nText of b.",
    "pages/c/d.txt": "title: D\nauthor: Dee\n\nText of d.\n\n[[a]] and [[c/e]]",
    "pages/c/e.txt": "title: E\ntags: old\n\nText of e.",
}
PAGES = ["a", "b", "c/d", "c/e", "index", "map"]


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name) / "site"
        for name, text in FILES.items():
            self.write(name, text)
        build(self.root)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def replace(self, name, old, new):
        text = (self.root / name).read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(name, text.replace(old, new))

    def output(self, root):
        public = root / "public"
        return {
            path.relative_to(public).as_posix(): path.read_bytes() for path in public.rglob("*") if path.is_file()
        }

    def from_scratch(self):
        """The output of a build without a history, or the text of its error."""
        with tempfile.TemporaryDirectory() as temp:
            copy = pathlib.Path(temp) / "site"
            shutil.copytree(self.root, copy, ignore=shutil.ignore_patterns("public", ".sitegen-cache.json"))
            try:
                build(copy)
            except BuildError as problem:
                return str(problem)
            return self.output(copy)

    def check(self, *rendered):
        report = build(self.root)
        self.assertEqual(self.output(self.root), self.from_scratch())
        self.assertEqual(report.rendered, sorted(rendered))
        self.assertEqual(build(self.root).rendered, [])
        return report

    def test_only_what_changed(self):
        self.replace("pages/b.txt", "Text", "New text")
        self.assertEqual(self.check("b").kept, ["a", "c/d", "c/e", "index", "map"])
        self.replace("pages/a.txt", "title: A", "title: AA")
        self.check("a", "c/d", "index", "map")
        self.replace("pages/c/d.txt", "Dee", "Dora")
        self.check("c/d")
        self.replace("pages/c/e.txt", "old", "older")
        self.check()
        self.replace("site.json", '"x"', '"y"')
        self.check()
        self.replace("site.json", "N & M", "N")
        self.check("a", "b", "c/d", "c/e")
        self.replace("themes/plain/item.html", "<li>", "<li >")
        self.check("index", "map")
        self.write("pages/new.txt", "title: New\n\n")
        self.check("new", "map")
        (self.root / "pages/new.txt").rename(self.root / "pages/newer.txt")
        self.assertEqual(self.check("newer", "map").removed, ["new"])

    def test_a_new_template_that_goes_before_the_theme(self):
        self.write("templates/head.html", "<title>mine: {{ page.title }}</title>")
        self.check("a", "b", "c/d", "c/e")
        (self.root / "templates/head.html").unlink()
        self.check("a", "b", "c/d", "c/e")

    def test_output_is_repaired(self):
        self.write("public/a.html", "")
        (self.root / "public/b.html").unlink()
        self.write("public/stray.html", "x")
        self.assertEqual(self.check("a", "b").removed, ["stray"])

    def test_random_changes(self):
        """Whatever happens, the result is that of a build from scratch, also after builds that failed."""
        order, failed = random.Random(3), 0
        for step in range(80):
            for _ in range(order.randint(1, 2)):
                self.random_change(order)
            wanted, before = self.from_scratch(), self.output(self.root)
            try:
                build(self.root)
                self.assertEqual(self.output(self.root), wanted, step)
                self.assertEqual(build(self.root).rendered, [], step)
            except BuildError:
                failed += 1
                self.assertIsInstance(wanted, str, step)
                self.assertEqual(self.output(self.root), before, step)
                for name, text in FILES.items():
                    if not (self.root / name).exists() or order.random() < 0.5:
                        self.write(name, text)
        self.assertGreater(failed, 2)

    def random_change(self, order):
        slug = order.choice(PAGES)
        name = f"pages/{slug}.txt"
        kind = order.choice(["page", "page", "page", "delete", "template", "theme", "output"])
        if kind == "page":
            fields = [f"title: T{order.randint(1, 3)}"]
            fields += [f"date: 2024-01-0{order.randint(1, 3)}"] if order.random() < 0.6 else []
            fields += [f"tags: {order.choice(['news', 'old', 'news old'])}"] if order.random() < 0.6 else []
            template = order.choice(["index.html", "all.html", "page.html"])
            fields += [f"template: {template}"] if order.random() < 0.4 else []
            fields += ["draft: yes"] if order.random() < 0.05 else []
            body = f"Text {order.randint(1, 3)}" + (f" [[{order.choice(PAGES)}]]" if order.random() < 0.5 else "")
            self.write(name, "\n".join(fields) + "\n\n" + body)
        elif kind == "delete" and (self.root / name).exists() and order.random() < 0.5:
            (self.root / name).unlink()
        elif kind == "template":
            changed = order.choice(["themes/plain/head.html", "themes/dark/item.html", "templates/all.html"])
            self.write(changed, FILES[changed] + order.choice(["", "!", "{{ page.author }}", "{{ body }}"]))
        elif kind == "theme":
            self.write("site.json", json.dumps({
                "theme": order.choice(["plain", "dark"]), "values": {"name": order.choice(["N", "M"])}}))
        elif kind == "output" and (self.root / f"public/{slug}.html").exists():
            self.write(f"public/{slug}.html", "changed by hand")

    def test_a_cache_that_cannot_be_used(self):
        cache = self.root / ".sitegen-cache.json"
        good = cache.read_text(encoding="utf-8")
        for text in ("", "nonsense", good[:len(good) // 2], "[1]", "null"):
            cache.write_text(text, encoding="utf-8")
            self.check(*PAGES)
        cache.unlink()
        self.check(*PAGES)

    def test_a_cache_from_another_version(self):
        with tempfile.TemporaryDirectory() as temp:
            shutil.copytree("sitegen", pathlib.Path(temp) / "sitegen", ignore=shutil.ignore_patterns("__pycache__"))
            source = pathlib.Path(temp) / "sitegen/__init__.py"
            text = source.read_text(encoding="utf-8")
            self.assertIn('__version__ = "1.4"', text)
            source.write_text(text.replace('__version__ = "1.4"', '__version__ = "1.5"'), encoding="utf-8")
            for expected in ("6 rendered, 0 kept, 0 removed\n", "0 rendered, 6 kept, 0 removed\n"):
                result = subprocess.run([sys.executable, "-B", "-m", "sitegen.cli", str(self.root)], cwd=temp,
                                        capture_output=True, text=True)
                self.assertEqual(result.stdout, expected, result.stderr)

    def test_command_line(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stderr(out):
                return main([*args, str(self.root)], out, out), out.getvalue()
        self.assertEqual(run(), (0, "0 rendered, 6 kept, 0 removed\n"))
        self.assertEqual(run("--full"), (0, "6 rendered, 0 kept, 0 removed\n"))
        (self.root / "pages/a.txt").unlink()
        self.assertEqual(run(), (1, "sitegen: there is no page a\n"))


if __name__ == "__main__":
    unittest.main()
