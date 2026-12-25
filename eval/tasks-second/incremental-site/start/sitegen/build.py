"""Build a site."""
import pathlib
from dataclasses import dataclass

from sitegen.render import render
from sitegen.site import Site


@dataclass(frozen=True)
class Report:
    rendered: list  # slugs
    removed: list  # slugs of output files that no page produces any more


def build(root):
    """Render all pages into public/. Nothing is written if a page has a mistake."""
    root = pathlib.Path(root)
    site = Site(root)
    outputs = {slug: render(site, page) for slug, page in site.pages.items()}
    public = root / "public"
    for slug, text in outputs.items():
        target = public / f"{slug}.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return Report(sorted(outputs), remove_others(public, outputs))


def remove_others(public, slugs):
    removed = []
    for path in sorted(public.rglob("*.html")):
        slug = path.relative_to(public).with_suffix("").as_posix()
        if slug not in slugs:
            path.unlink()
            removed.append(slug)
    return sorted(removed)
