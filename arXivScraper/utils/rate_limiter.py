import asyncio
import time

class RateLimiter:
    def __init__(self, rate, per):
        self.rate = rate
        self.per = per
        self.tokens = float(rate)
        self.updated = time.monotonic()
        self.lock = asyncio.Lock()

    async def acquire(self):
        async with self.lock:
            now = time.monotonic()
            elapsed = now - self.updated
            
            
            self.tokens = min(self.rate, self.tokens + elapsed * (self.rate / self.per))
            
            if self.tokens >= 1:
                self.tokens -= 1
                self.updated = now
                return

        
            wait_time = (1.0 - self.tokens) * (self.per / self.rate)
            self.tokens = 0.0
            self.updated = now + wait_time

        await asyncio.sleep(wait_time)
