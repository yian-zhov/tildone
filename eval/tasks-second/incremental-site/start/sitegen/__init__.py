"""A small generator for static sites. docs/site.md describes the format."""
from sitegen.build import Report, build
from sitegen.errors import BuildError

__all__ = ["BuildError", "Report", "build"]
__version__ = "1.4"
