"""Remember what each page used, to find out whether its output can have changed.

While a page is rendered, it reads the site through a `Recorder`, which writes down every question to the site and
the answer. A page is up to date if every question still has the same answer and its output is still there. For
a template, the question is about the file that was found.
"""
import hashlib
import json

import sitegen
from sitegen.errors import BuildError

NAME = ".sitegen-cache.json"


def digest(value):
    return hashlib.sha256(json.dumps(value).encode("utf-8")).hexdigest()


def digest_of_output(data):
    return hashlib.sha256(data).hexdigest()


def answer(site, kind, name, more=None):
    """Ask the site. All answers can be written as JSON."""
    if kind == "template":
        path = site.folders()[more] / name
        return path.read_text(encoding="utf-8") if path.is_file() else None
    if kind == "value":
        return site.value(name)
    if kind == "tagged":
        return [page.slug for page in site.tagged(name)]
    if kind == "field":
        return site.page(name).field(more)
    if kind == "template of":
        return site.page(name).fields.get("template", "page.html")
    if kind == "body":
        return site.page(name).body
    raise ValueError(kind)


class Recorder:
    """Offers what rendering needs from a site."""

    def __init__(self, site):
        self.site = site
        self.used = {}  # question -> digest of the answer

    def ask(self, *question):
        found = answer(self.site, *question)
        self.used[question] = digest(found)
        return found

    def template(self, name):
        return self.ask("template", name, self.site.find_template(name))

    def value(self, name):
        return self.ask("value", name)

    def tagged(self, tag):
        return [self.page(slug) for slug in self.ask("tagged", tag)]

    def page(self, slug):
        self.site.page(slug)
        return RecordedPage(self, slug)


class RecordedPage:
    def __init__(self, recorder, slug):
        self.recorder, self.slug = recorder, slug

    def field(self, name):
        return self.recorder.ask("field", self.slug, name)

    @property
    def template(self):
        """The name of its template."""
        return self.recorder.ask("template of", self.slug)

    @property
    def body(self):
        return self.recorder.ask("body", self.slug)


def entry(recorder, output):
    used = [[*question, found] for question, found in recorder.used.items()]
    return {"output": digest_of_output(output.encode("utf-8")), "used": used}


def is_current(site, saved, output):
    """Whether a page would be rendered into the output that is there now."""
    if output is None or digest_of_output(output) != saved["output"]:
        return False
    try:
        return all(digest(answer(site, *question)) == found for *question, found in saved["used"])
    except BuildError:
        return False  # rendering the page reports it


def load(root):
    """The saved entries by slug, or nothing if they cannot be used."""
    try:
        saved = json.loads((root / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(saved, dict) or saved.get("version") != sitegen.__version__:
        return {}
    pages = saved.get("pages")
    return pages if saved.get("digest") == digest(pages) else {}


def save(root, entries):
    text = json.dumps({"version": sitegen.__version__, "digest": digest(entries), "pages": entries})
    (root / NAME).write_text(text, encoding="utf-8")
