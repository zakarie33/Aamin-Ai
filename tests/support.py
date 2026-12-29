"""Shared test helper."""
import sqlite3
from unittest.mock import patch

_connect = sqlite3.connect


def fast_database():
    """Skip disk flushes for throwaway test databases. SQL, transactions and constraints are unchanged."""
    def connect(*args, **kwargs):
        conn = _connect(*args, **kwargs)
        conn.execute("PRAGMA synchronous=OFF")
        return conn
    return patch("backend.store.sqlite3.connect", connect)
