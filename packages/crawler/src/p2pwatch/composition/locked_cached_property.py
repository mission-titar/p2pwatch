"""``LockedCachedProperty``: ``functools.cached_property`` with the lock Python 3.12 removed."""

import threading
from functools import cached_property
from typing import Any, Self, overload


class LockedCachedProperty[T](cached_property[T]):
    """A composer's piece, built at its first read, once though two threads read it first at once,
    such as the run and the webui's thread reading the process's connector."""

    def __set_name__(self, owner: type[Any], name: str) -> None:  # noqa: PLR0917
        super().__set_name__(owner, name)
        # One per attribute, as 3.11 had it: held only while its own builder runs.
        self._lock = threading.RLock()

    @overload
    def __get__(self, instance: None, owner: type[Any] | None = None) -> Self: ...  # noqa: PLR0917

    @overload
    def __get__(self, instance: object, owner: type[Any] | None = None) -> T: ...  # noqa: PLR0917

    def __get__(self, instance: object | None, owner: type[Any] | None = None) -> T | Self:  # noqa: PLR0917
        # Once stored, the value shadows this descriptor: a later read takes no lock.
        with self._lock:
            return super().__get__(instance, owner)
