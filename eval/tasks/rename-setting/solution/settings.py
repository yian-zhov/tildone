"""Settings of the fetcher: defaults, then the file, then the environment, then the command line."""
import argparse
import configparser
import os

DEFAULTS = {"url": "http://localhost:8000", "max_attempts": 3}


def load(args=(), environ=os.environ):
    parser = argparse.ArgumentParser(prog="fetch")
    parser.add_argument("--config")
    parser.add_argument("--url")
    parser.add_argument("--max-attempts", type=int, help="how often to try, the first time included")
    options = parser.parse_args(args)
    settings = dict(DEFAULTS)
    if options.config:
        settings.update(read_file(options.config))
    if "FETCH_MAX_ATTEMPTS" in environ:
        settings["max_attempts"] = int(environ["FETCH_MAX_ATTEMPTS"])
    for name in DEFAULTS:
        if getattr(options, name) is not None:
            settings[name] = getattr(options, name)
    return settings


def read_file(path):
    source = configparser.ConfigParser()
    with open(path, encoding="utf-8") as handle:
        source.read_file(handle)
    section = source["fetch"]
    found = {}
    if "url" in section:
        found["url"] = section["url"]
    if "max_attempts" in section:
        found["max_attempts"] = section.getint("max_attempts")
    elif "retries" in section:
        found["max_attempts"] = section.getint("retries") + 1  # the name in older files
    return found
