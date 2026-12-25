"""A small key-value store in one append-only file."""
from kv.disk import Disk
from kv.store import CorruptStore, Store

__all__ = ["CorruptStore", "Disk", "Store"]
