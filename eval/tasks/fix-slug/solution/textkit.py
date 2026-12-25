import re


def slugify(text):
    """Turn a title into the last part of a URL."""
    return re.sub(r"[\W_]+", "-", text.lower()).strip("-")
