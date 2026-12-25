"""Settings of the fetcher: defaults, then the file, then the environment, then the command line."""
import argparse
import configparser
import os

DEFAULTS = {"url": "http://localhost:8000", "retries": 2}


def load(args=(), environ=os.environ):
    parser = argparse.ArgumentParser(prog="fetch")
    parser.add_argument("--config")
    parser.add_argument("--url")
    parser.add_argument("--retries", type=int, help="how often to try again after a failure")
    options = parser.parse_args(args)
    settings = dict(DEFAULTS)
    if options.config:
        settings.update(read_file(options.config))
    if "FETCH_RETRIES" in environ:
        settings["retries"] = int(environ["FETCH_RETRIES"])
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
    if "retries" in section:
        found["retries"] = section.getint("retries")
    return found
