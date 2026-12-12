"""``WebuiThread``: the thread the webui is served on, which its watch relaunches once ended."""

from abc import ABC, abstractmethod


class WebuiThread(ABC):
    """The webui's latest thread, such as uvicorn serving it on a thread of its own."""

    @abstractmethod
    def is_alive(self) -> bool:
        """Whether its latest thread still runs."""

    @abstractmethod
    async def relaunch(self) -> None:
        """Stops its latest thread, then serves the webui on one built anew."""
