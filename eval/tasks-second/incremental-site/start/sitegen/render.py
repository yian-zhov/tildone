"""Turn one page into HTML."""
import html
import re

from sitegen.errors import BuildError

TAG = re.compile(r"\{\{\s*(.*?)\s*\}\}|\{%\s*(.*?)\s*%\}")
LINK = re.compile(r"\[\[(.*?)\]\]")


def render(site, page):
    return fill(site, page, page.fields.get("template", "page.html"), ())


def fill(site, page, name, outer):
    """Fill in a template. `outer` has the names of the templates around it."""
    if name in outer:
        raise BuildError(f"template {name} includes itself")
    inside = (*outer, name)

    def replace(match):
        value, command = match.groups()
        if value is not None:
            return fill_value(site, page, value, name)
        word, _, argument = command.partition(" ")
        argument = argument.strip()
        if word == "include" and argument:
            return fill(site, page, argument, inside)
        if word == "list" and argument:
            return "".join(fill(site, item, "item.html", inside) for item in site.tagged(argument))
        raise BuildError(f"template {name}: unknown tag {command!r}")

    return TAG.sub(replace, site.template(name))


def fill_value(site, page, value, name):
    if value == "body":
        return body(site, page)
    kind, _, field = value.partition(".")
    if kind == "page" and field:
        return html.escape(page.field(field))
    if kind == "site" and field:
        return html.escape(site.value(field))
    raise BuildError(f"template {name}: unknown tag {value!r}")


def body(site, page):
    def link(match):
        target = site.page(html.unescape(match[1]))
        return f'<a href="{html.escape(target.url)}">{html.escape(target.fields["title"])}</a>'

    paragraphs = [part.strip("\n") for part in re.split(r"\n{2,}", page.body) if part.strip()]
    return "\n".join(f"<p>{LINK.sub(link, html.escape(part))}</p>" for part in paragraphs)
