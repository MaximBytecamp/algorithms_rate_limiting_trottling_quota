"""
Sliding Window Log — «скользящее окно с журналом меток».

Идея:
  - Для каждого ключа храним временные метки ВСЕХ запросов за последнее окно.
  - При новом запросе: выкидываем метки старше (now - window), считаем оставшиеся.
  - Если их < limit — разрешаем и добавляем метку now.

Это самый ТОЧНЫЙ алгоритм: никаких всплесков на границе, окно реально скользит.
Плата — память: O(limit) меток на ключ (при больших лимитах дорого).
"""
import time
import threading
from collections import deque


class SlidingWindowLog:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._logs: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        boundary = now - self.window
        with self._lock:
            log = self._logs.setdefault(key, deque())
            # выкидываем метки, вышедшие за левую границу окна
            while log and log[0] <= boundary:
                log.popleft()

            if len(log) >= self.limit:
                return False
            log.append(now)
            return True

    def count(self, key: str) -> int:
        now = time.time()
        boundary = now - self.window
        with self._lock:
            log = self._logs.get(key, deque())
            while log and log[0] <= boundary:
                log.popleft()
            return len(log)


if __name__ == "__main__":
    # Лимит: 5 запросов за скользящие 2 секунды.
    rl = SlidingWindowLog(limit=5, window_seconds=2)

    print("5 запросов разом (лимит 5 за 2 сек):")
    for i in range(1, 6):
        print(f"  запрос {i}: {'✅' if rl.allow('user') else '❌'}")

    print(f"  6-й запрос: {'✅' if rl.allow('user') else '❌ окно полное'}")
    print("\nЖдём 2.1 сек — все метки выйдут за окно...")
    time.sleep(2.1)
    print(f"  запрос: {'✅ окно скользнуло' if rl.allow('user') else '❌'}")
