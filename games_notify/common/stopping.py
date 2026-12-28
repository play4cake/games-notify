"""SIGTERM/SIGINT interrupts read-only network requests and pauses of the polls.

Without this a NEWS/PRICES/DLC poll (dozens of games with pauses, retries after 5 and 20 s) ran to the end and the
container was SIGKILLed. The signal handler raises Interrupted right in the main thread, but only inside
interruptible(), where nothing is written to SQLite. Not threading.Event: calling set() from a signal handler can
deadlock on the lock held by the interrupted wait() of the same thread.
"""

import contextlib
import time

from .base import Interrupted

_state = {"stop": False, "waiting": False}


def requested():
    return _state["stop"]


def reset():
    _state.update(stop=False, waiting=False)


def request():
    """Call as the last action of the signal handler (main thread): may raise Interrupted."""
    _state["stop"] = True
    if _state["waiting"]:
        _state["waiting"] = False
        raise Interrupted("stop signal")


def check():
    if _state["stop"]:
        raise Interrupted("stop signal")


@contextlib.contextmanager
def interruptible():
    check()
    _state["waiting"] = True
    try:
        check()  # the signal may have arrived between check() and the line above
        yield
    finally:
        _state["waiting"] = False


def sleep(seconds):
    with interruptible():
        time.sleep(seconds)
