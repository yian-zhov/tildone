"""Call a function until it works, as often as the settings allow."""


def fetch(call, settings):
    for left in range(settings["max_attempts"] - 1, -1, -1):
        try:
            return call(settings["url"])
        except OSError:
            if not left:
                raise
