"""
Sliding Window Counter — «скользящее окно со взвешенным счётчиком».

Компромисс между точностью Sliding Window Log и дешевизной Fixed Window.
Вместо журнала всех меток храним только ДВА счётчика: текущего окна и предыдущего.
Оценку текущей нагрузки считаем как взвешенную сумму:

    estimated = current_count + previous_count * (доля предыдущего окна,
                                                   которая ещё попадает в скользящее окно)

Пример: окно 60 с, прошло 15 с текущего окна (75% предыдущего окна ещё «видно»):
    estimated = current + previous * 0.75

Память — O(1) (два числа), а всплеск на границе сглажен почти как у настоящего
скользящего окна. Именно этот вариант описан в инженерном блоге Cloudflare.
"""
import time
import threading
from collections import defaultdict


class SlidingWindowCounter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        # (key, window_id) -> count
        self._counts: dict[tuple[str, int], int] = defaultdict(int)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        cur_window = int(now // self.window)
        prev_window = cur_window - 1
        # сколько времени прошло внутри текущего окна, доля [0..1]
        elapsed_ratio = (now % self.window) / self.window
        prev_weight = 1.0 - elapsed_ratio

        with self._lock:
            cur = self._counts[(key, cur_window)]
            prev = self._counts[(key, prev_window)]
            estimated = cur + prev * prev_weight

            if estimated >= self.limit:
                return False

            self._counts[(key, cur_window)] = cur + 1
            # подчистим всё, что старше предыдущего окна
            for (k, w) in list(self._counts):
                if k == key and w < prev_window:
                    del self._counts[(k, w)]
            return True


if __name__ == "__main__":
    rl = SlidingWindowCounter(limit=10, window_seconds=2)

    print("Льём запросы и смотрим, где сработает взвешенный лимит (10 / 2 сек):")
    allowed = 0
    for i in range(1, 16):
        if rl.allow("user"):
            allowed += 1
            print(f"  запрос {i}: ✅")
        else:
            print(f"  запрос {i}: ❌ (взвешенная оценка достигла лимита)")
    print(f"\nВсего разрешено: {allowed}")
