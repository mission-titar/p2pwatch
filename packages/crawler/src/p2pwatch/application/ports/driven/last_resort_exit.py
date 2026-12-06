"""The stop's last resort, injectable: ``LastResortExit`` ends a stop whatever holds it."""

from abc import ABC, abstractmethod
from datetime import timedelta


class LastResortExit(ABC):
    """Exits the process with every thread's stack, exit 1, once its delay has passed, whatever
    holds it then, a close blocking the main thread included."""

    @abstractmethod
    def exit_after(self, delay: timedelta) -> None:
        """Exits ``delay`` after the first call: a later one changes nothing, so the budget runs
        from the moment the stop was decided, and only the process's end cancels it."""
