"""Read the parts of a site from its folder."""
import json
import pathlib
from dataclasses import dataclass

from sitegen.errors import BuildError


@dataclass(frozen=True)
class Page:
    slug: str
    fields: dict
    body: str

    @property
    def url(self):
        return f"/{self.slug}.html"

    @property
    def tags(self):
        return self.fields.get("tags", "").split()

    def field(self, name):
        return self.url if name == "url" else self.fields.get(name, "")


class Site:
    def __init__(self, root):
        self.root = pathlib.Path(root)
        try:
            settings = json.loads((self.root / "site.json").read_text(encoding="utf-8"))
            self.theme, self.values = settings.get("theme", "plain"), dict(settings.get("values", {}))
        except (OSError, ValueError, AttributeError, TypeError) as problem:
            raise BuildError(f"site.json: {problem}")
        self.pages = {page.slug: page for page in self._read_pages()}

    def _read_pages(self):
        folder = self.root / "pages"
        for path in sorted(folder.rglob("*.txt")):
            slug = path.relative_to(folder).with_suffix("").as_posix()
            page = parse_page(slug, path.read_text(encoding="utf-8"))
            if page.fields.get("draft") != "yes":
                yield page

    def value(self, name):
        if name not in self.values:
            raise BuildError(f"site.json has no value {name!r}")
        return str(self.values[name])

    def template(self, name):
        """The text of a template."""
        return (self.folders()[self.find_template(name)] / name).read_text(encoding="utf-8")

    def folders(self):
        return {"site": self.root / "templates", "theme": self.root / "themes" / self.theme}

    def find_template(self, name):
        """In which folder a template is."""
        for place, folder in self.folders().items():
            if (folder / name).is_file():
                return place
        raise BuildError(f"there is no template {name}")

    def page(self, slug):
        if slug not in self.pages:
            raise BuildError(f"there is no page {slug}")
        return self.pages[slug]

    def tagged(self, tag):
        """The pages with a tag, newest first. Pages of the same day are sorted by slug."""
        chosen = [self.pages[slug] for slug in sorted(self.pages) if tag == "*" or tag in self.pages[slug].tags]
        return sorted(chosen, key=lambda page: page.fields.get("date", ""), reverse=True)


def parse_page(slug, text):
    head, _, body = text.partition("\n\n")
    fields = {}
    for line in head.splitlines():
        name, colon, value = line.partition(":")
        if not colon:
            raise BuildError(f"page {slug}: expected a field, not {line!r}")
        fields[name.strip()] = value.strip()
    if not fields.get("title"):
        raise BuildError(f"page {slug} has no title")
    return Page(slug, fields, body.strip("\n"))
