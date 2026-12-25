Render only the pages that changed

`sitegen` renders every page in every build. Make `build(root)` keep a page whose output cannot have changed.
`docs/site.md` describes the sites.

- After every build, `public/` must hold exactly what a build from scratch would have put there, whatever was
  changed, added, renamed or deleted since the last one. An output file that somebody changed or deleted is made
  again.
- Render a page again only if something that it uses has other contents than before: its own text, a field, a site
  value or a template that it shows, the title of a page that it links to, or what one of its lists shows. For
  example, a new body for one page does not render the pages that link to it or list it. File times do not matter.
- Keep what you need for this in `.sitegen-cache.json` in the root of the site. If it is missing, damaged or from
  another `sitegen.__version__`, render everything.
- The `Report` gets a list `kept`, sorted like `rendered`, and the command line prints
  `2 rendered, 5 kept, 1 removed`. The new option `--full` renders everything.
- A build that fails raises `BuildError` as now, changes nothing in `public/`, and does not confuse the next build.
  A build fails exactly when a build from scratch would.
