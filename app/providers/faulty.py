"""Makes any provider slow or unreliable, to test that the music never stops."""

import asyncio
import random

from .base import ProviderError


class Faulty:
    def __init__(self, inner, delay_s: float = 0.0, fail_rate: float = 0.0, seed: int | None = None):
        self._inner, self._delay, self._fail_rate = inner, delay_s, fail_rate
        self._random = random.Random(seed)
        self.name = inner.name

    def __getattr__(self, attr):
        method = getattr(self._inner, attr)
        if not asyncio.iscoroutinefunction(method):
            return method

        async def wrapped(*args, **kwargs):
            if self._delay:
                await asyncio.sleep(self._delay)
            if self._random.random() < self._fail_rate:
                raise ProviderError(f"simulated {self.name} failure")
            return await method(*args, **kwargs)

        return wrapped
