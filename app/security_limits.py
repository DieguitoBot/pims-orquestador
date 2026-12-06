"""Admisión local sin colas: reloj monótono, estado acotado, sin claves de red."""
import math
import threading
import time


class Budget:
    """Token bucket y límite simultáneo; los rechazos no aplazan la recuperación."""

    def __init__(self, burst, rate, concurrent, clock=time.monotonic):
        self.burst, self.rate, self.concurrent = burst, rate, concurrent
        self.clock = clock
        self.tokens = float(burst)
        self.updated = clock()
        self.active = 0
        self.lock = threading.Lock()

    def enter(self):
        """Devuelve segundos de Retry-After, o cero si se admite (requiere leave)."""
        with self.lock:
            now = self.clock()
            self.tokens = min(self.burst, self.tokens + (now - self.updated) * self.rate)
            self.updated = now
            if self.active >= self.concurrent:
                return 1
            if self.tokens < 1:
                return max(1, math.ceil((1 - self.tokens) / self.rate))
            self.tokens -= 1
            self.active += 1
            return 0

    def leave(self):
        with self.lock:
            self.active -= 1


class Limits:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.requests = Budget(200, 40, 32, clock)
        self.auth = Budget(120, 20, 32, clock)
        self.scrypt = Budget(16, 4, 4, clock)
        self.identities = {}
        self.lock = threading.Lock()

    def identity(self, name):
        # Solo nombres ya autenticados. No se guardan credenciales ni sus hashes.
        with self.lock:
            now = self.clock()
            if name not in self.identities:
                self.identities = {key: value for key, value in self.identities.items()
                                   if value.active or now - value.updated < 120}
                if len(self.identities) >= 1024:
                    return None
                self.identities[name] = Budget(120, 10, 8, self.clock)
            return self.identities[name]
