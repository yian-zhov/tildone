"""Build a site."""
import pathlib
from dataclasses import dataclass

from sitegen import cache
from sitegen.render import render
from sitegen.site import Site


@dataclass(frozen=True)
class Report:
    rendered: list  # slugs
    kept: list  # slugs of pages whose output was still right
    removed: list  # slugs of output files that no page produces any more


def build(root, full=False):
    """Bring public/ up to date. Nothing is written if a page has a mistake."""
    root = pathlib.Path(root)
    site, public = Site(root), root / "public"
    saved = {} if full else cache.load(root)
    outputs, entries = {}, {}
    for slug in site.pages:
        if slug in saved and cache.is_current(site, saved[slug], read_output(public, slug)):
            entries[slug] = saved[slug]
            continue
        recorder = cache.Recorder(site)
        outputs[slug] = render(recorder, recorder.page(slug))
        entries[slug] = cache.entry(recorder, outputs[slug])
    for slug, text in outputs.items():
        target = public / f"{slug}.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    removed = remove_others(public, entries)
    cache.save(root, entries)
    return Report(sorted(outputs), sorted(entries.keys() - outputs.keys()), removed)


def read_output(public, slug):
    try:
        return (public / f"{slug}.html").read_bytes()
    except OSError:
        return None


def remove_others(public, slugs):
    removed = []
    for path in sorted(public.rglob("*.html")):
        slug = path.relative_to(public).with_suffix("").as_posix()
        if slug not in slugs:
            path.unlink()
            removed.append(slug)
    return sorted(removed)
