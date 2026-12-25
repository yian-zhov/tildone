# Sites

    site.json              {"theme": NAME, "values": {NAME: TEXT, ...}}
    pages/**/*.txt         the pages
    templates/*.html       templates of this site
    themes/NAME/*.html     templates of the theme
    public/                the output; its .html files belong to sitegen, other files are left alone

## Pages

A page starts with fields, one `name: value` per line, up to the first empty line. The rest is the body.

| Field | Meaning |
|---|---|
| `title` | required |
| `date` | such as `2024-05-31`; pages without one are the oldest |
| `tags` | words, separated by blanks |
| `template` | the template to use; default: `page.html` |
| `draft` | with the value `yes`, the page is treated as if it did not exist |

More fields can be added freely. The slug of a page is its path in `pages/` without `.txt`, for example
`blog/first`. Its output is `public/blog/first.html`.

In the body, paragraphs are separated by empty lines, and `[[blog/first]]` is a link to a page with that slug. Its
text is the title of that page.

## Templates

A template is looked up in `templates/` first and then in the folder of the theme. In a template:

| Tag | Result |
|---|---|
| `{{ body }}` | the body of the page as HTML |
| `{{ page.NAME }}` | a field of the page; empty if it does not have it |
| `{{ page.url }}` | the address of the page |
| `{{ site.NAME }}` | a value from `site.json` |
| `{% include NAME.html %}` | another template, for the same page |
| `{% list TAG %}` | the template `item.html` for each page with that tag, newest first, then by slug; `*` means all pages |

## Mistakes

A missing title, an unknown site value, a link to a missing page, a template that does not exist or that includes
itself, and an unknown tag are errors. The build then raises `BuildError` and writes nothing.
