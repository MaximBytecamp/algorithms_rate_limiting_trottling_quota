"""
Leaky Bucket — алгоритм «дырявое ведро».

Идея:
  - Запросы вливаются в ведро (очередь) ёмкостью `capacity`.
  - Из дна ведро «течёт» с ПОСТОЯННОЙ скоростью `leak_rate` (запросов/сек).
  - Ведро переполнилось — лишние запросы отбрасываются.

Отличие от Token Bucket: на ВЫХОДЕ всегда ровный поток. Всплеск на входе не
проходит дальше как всплеск — он сглаживается. Идеально, когда потребитель
на той стороне не выдерживает рывков (внешний API, SMS-шлюз, железо).

Здесь — «as a queue»: храним реальную очередь задач и отдаём их строго по
расписанию. (Есть и вариант «as a meter» — счётчик уровня воды без очереди.)
"""
import time
import threading
from collections import deque


class LeakyBucket:
    def __init__(self, capacity: int, leak_rate: float):
        self.capacity = capacity        # сколько задач помещается в очередь
        self.leak_rate = leak_rate      # задач в секунду на выходе
        self._queue: deque = deque()
        self._lock = threading.Lock()
        self._last_leak = time.monotonic()

    def _leak(self) -> None:
        """Удалить из очереди задачи, которые «вытекли» с прошлого тика."""
        now = time.monotonic()
        leaked = int((now - self._last_leak) * self.leak_rate)
        if leaked > 0:
            for _ in range(min(leaked, len(self._queue))):
                self._queue.popleft()
            self._last_leak = now

    def offer(self, item) -> bool:
        """Положить задачу в ведро. False — ведро переполнено, задача отброшена."""
        with self._lock:
            self._leak()
            if len(self._queue) >= self.capacity:
                return False
            self._queue.append(item)
            return True

    def level(self) -> int:
        with self._lock:
            self._leak()
            return len(self._queue)


if __name__ == "__main__":
    # Ведро на 5 задач, вытекает 2 задачи/сек.
    bucket = LeakyBucket(capacity=5, leak_rate=2)

    print("Вливаем 8 задач разом (ёмкость 5):")
    for i in range(1, 9):
        ok = bucket.offer(f"job-{i}")
        print(f"  job-{i}: {'✅ принята' if ok else '❌ отброшена (overflow)'} "
              f"(в ведре {bucket.level()})")

    print("\nЖдём 2 сек — должно вытечь ~4 задачи...")
    time.sleep(2)
    print(f"В ведре осталось: {bucket.level()}")
