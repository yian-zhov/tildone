"""A small site for the tests."""
import json
import pathlib

FILES = {
    "site.json": json.dumps({"theme": "plain", "values": {"name": "Tools & more", "owner": "Ann"}}),
    "themes/plain/page.html": "{% include head.html %}<main>{{ body }}</main>{% include foot.html %}",
    "themes/plain/head.html": "<title>{{ page.title }} - {{ site.name }}</title>",
    "themes/plain/foot.html": "<footer>{{ site.owner }}</footer>",
    "themes/plain/index.html": "{% include head.html %}<ul>{% list post %}</ul>",
    "themes/plain/item.html": '<li><a href="{{ page.url }}">{{ page.title }}</a> {{ page.date }}</li>',
    "themes/dark/page.html": "<body class=dark>{{ body }}</body>",
    "themes/dark/index.html": "<body class=dark>{% list post %}</body>",
    "themes/dark/item.html": "<p>{{ page.title }}</p>",
    "templates/bare.html": "{{ body }}",
    "pages/index.txt": "title: Home\ntemplate: index.html\n\n",
    "pages/about.txt": "title: About\n\nWe sell tools.\n\nSee [[blog/saws]].\n",
    "pages/legal.txt": "title: Legal\ntemplate: bare.html\n\nNo warranty <at all>.\n",
    "pages/blog/saws.txt": "title: Saws\ndate: 2024-05-02\ntags: post metal\n\nA saw is sharp.\n",
    "pages/blog/nuts.txt": "title: Nuts\ndate: 2024-05-01\ntags: post\n\nCompare [[blog/saws]] and [[about]].\n",
}


class Folder:
    def __init__(self, root, files=FILES):
        self.root = pathlib.Path(root)
        for name, text in files.items():
            self.write(name, text)

    def path(self, name):
        return self.root / name

    def write(self, name, text):
        self.path(name).parent.mkdir(parents=True, exist_ok=True)
        self.path(name).write_text(text, encoding="utf-8")

    def replace(self, name, old, new):
        text = self.path(name).read_text(encoding="utf-8")
        assert old in text, (name, old)
        self.write(name, text.replace(old, new))

    def delete(self, name):
        self.path(name).unlink()

    def output(self):
        """The text of all files in public/ by name."""
        public = self.path("public")
        return {
            path.relative_to(public).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(public.rglob("*")) if path.is_file()
        }

    def sources(self):
        """The text of all files that a person writes."""
        return {
            path.relative_to(self.root).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and path.suffix in (".txt", ".html", ".json")
            and not path.relative_to(self.root).as_posix().startswith(("public/", "."))
        }
