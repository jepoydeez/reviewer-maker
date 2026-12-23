"""Lets only one thing use the graphics card at a time: reading scans, or the local AI."""
import threading
from contextlib import contextmanager

LOCK = threading.RLock()
_owner = None
_free = {}                      # name -> function that empties that user's GPU memory


class Busy(Exception):
    """The other user could not be cleared off the graphics card."""


def register(name, free):
    _free[name] = free


@contextmanager
def use(name):
    global _owner
    with LOCK:
        if _owner and _owner != name:
            _free[_owner]()         # raises Busy if the memory could not be freed
        _owner = name
        yield


def owner():
    return _owner


def cleared(name):
    global _owner
    if _owner == name:
        _owner = None
