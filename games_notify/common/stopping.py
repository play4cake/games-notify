"""EN: SIGTERM/SIGINT interrupts read-only network requests and pauses of the polls.

  Without this a NEWS/PRICES/DLC poll (dozens of games with pauses, retries after 5 and 20 s) ran to the end and the
  container was SIGKILLed. The signal handler raises Interrupted right in the main thread, but only inside
  interruptible(), where nothing is written to SQLite. Not threading.Event: calling set() from a signal handler can
  deadlock on the lock held by the interrupted wait() of the same thread.
RU: SIGTERM/SIGINT прерывает сетевые запросы на чтение и паузы опросов.

  Без этого опрос NEWS/PRICES/DLC (десятки игр с паузами, повторы через 5 и 20 с) шёл до конца, и
  контейнер получал SIGKILL. Обработчик сигнала бросает Interrupted прямо в основном потоке, но только внутри
  interruptible(), где нет записи в SQLite. Не threading.Event: вызов set() из обработчика сигнала может
  зависнуть на блокировке, которую держит прерванный wait() того же потока.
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
    """EN: Call as the last action of the signal handler (main thread): may raise Interrupted.
    RU: Вызывать последним действием обработчика сигнала (основной поток): может бросить Interrupted.
    """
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
        # EN: the signal may have arrived between check() and the line above
        # RU: сигнал мог прийти между check() и строкой выше
        check()
        yield
    finally:
        _state["waiting"] = False


def sleep(seconds):
    with interruptible():
        time.sleep(seconds)
