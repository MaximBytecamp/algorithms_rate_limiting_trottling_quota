"""
Fixed Window Counter — счётчик в фиксированном окне.

Идея (проще некуда):
  - Делим время на окна фиксированной длины (например, по 60 секунд).
  - На каждое окно держим один счётчик запросов.
  - Запрос пришёл — счётчик += 1. Превысил лимит — отклоняем.
  - Новое окно — счётчик сбрасывается в 0.

Окно вычисляется от времени: window_id = floor(now / window_seconds).

Минус — «всплеск на границе»: можно сделать `limit` запросов в конце одного
окна и ещё `limit` в начале следующего → до 2×limit за короткий промежуток.
Для защиты логина это терпимо и зато максимально дёшево.
"""
import time
import threading
from collections import defaultdict


class FixedWindowCounter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        # (key, window_id) -> count
        self._counts: dict[tuple[str, int], int] = defaultdict(int)
        self._lock = threading.Lock()

    def _window_id(self, now: float) -> int:
        return int(now // self.window)

    def allow(self, key: str) -> bool:
        now = time.time()
        wid = self._window_id(now)
        with self._lock:
            # подчистим старые окна этого ключа, чтобы словарь не рос
            for (k, w) in list(self._counts):
                if k == key and w != wid:
                    del self._counts[(k, w)]

            if self._counts[(key, wid)] >= self.limit:
                return False
            self._counts[(key, wid)] += 1
            return True

    def count(self, key: str) -> int:
        with self._lock:
            return self._counts[(key, self._window_id(time.time()))]


if __name__ == "__main__":
    # Лимит: 5 запросов в окне 2 секунды.
    rl = FixedWindowCounter(limit=5, window_seconds=2)

    print("7 запросов в текущем окне (лимит 5):")
    for i in range(1, 8):
        ok = rl.allow("ip:1.2.3.4")
        print(f"  запрос {i}: {'✅' if ok else '❌ заблокирован'} (счётчик {rl.count('ip:1.2.3.4')})")

    print("\nЖдём смены окна (2 сек)...")
    time.sleep(2)
    ok = rl.allow("ip:1.2.3.4")
    print(f"  новый запрос: {'✅ окно сброшено' if ok else '❌'}")
