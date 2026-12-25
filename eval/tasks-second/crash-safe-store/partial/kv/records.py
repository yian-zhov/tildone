"""The text form of log records: a checksum, a space and JSON, one record per line."""
import json
import zlib


class BadRecord(Exception):
    pass


def encode(record):
    text = json.dumps(record, sort_keys=True).encode("utf-8")
    return b"%08x %s\n" % (zlib.crc32(text), text)


def decode(line):
    """Read one line, without its newline."""
    checksum, _, text = line.partition(b" ")
    if checksum != b"%08x" % zlib.crc32(text):
        raise BadRecord("the checksum does not match")
    try:
        return json.loads(text)
    except ValueError:
        raise BadRecord("the text is not JSON")


def put(key, value):
    return {"put": key, "value": value}


def delete(key):
    return {"delete": key}


def batch(changes):
    """Several records that count as one change."""
    return {"batch": changes}


def apply(record, values):
    """Return the values after a record."""
    if not isinstance(record, dict):
        raise BadRecord("the record is not an object")
    if "batch" in record:
        for change in record["batch"]:
            values = apply(change, values)
        return values
    if "put" in record:
        return {**values, record["put"]: record["value"]}
    if "delete" in record:
        return {key: value for key, value in values.items() if key != record["delete"]}
    raise BadRecord("the kind of record is unknown")
