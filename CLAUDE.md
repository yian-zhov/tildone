# TilDone

A public harness that carries coding-agent tasks to a verified finish. `docs/design.md` is the source of
truth for scope; read it before adding anything.

- English only, in every file and commit message. `tools/check_english.py` enforces it.
- Never add a private project, company, person, machine name or absolute home path.
- Private configurations depend on this repository, never the reverse.
- Rewrite ideas from private work for this repository; do not paste private code or incident details.
- The README may describe only what works, or say clearly that it is planned.
- Start a bug fix with a failing test.
- Commits follow Conventional Commits.

Test: `python3 -m unittest discover -s tests`
