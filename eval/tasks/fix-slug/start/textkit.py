def slugify(text):
    """Turn a title into the last part of a URL."""
    return "".join(char if char.isalnum() else "-" for char in text.lower())
