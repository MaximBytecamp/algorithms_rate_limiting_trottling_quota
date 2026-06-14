"""
Quota — квота на длинный период (день/месяц) со сбросом по расписанию.

Чем отличается от rate limiting:
  - Rate limiting защищает от мгновенной скорости (N запросов в СЕКУНДУ).
  - Quota — это ОБЩИЙ объём за длинный период (N запросов в ДЕНЬ/МЕСЯЦ),
    обычно завязан на тариф/биллинг. Превысил суточную квоту — жди до сброса.

Реализация: период нарезается на «бакеты» фиксированной длины.
    period_id = floor(now / period_seconds)
Считаем использование в текущем бакете; новый период — счётчик с нуля.
Момент сброса известен заранее: reset_ts = (period_id + 1) * period_seconds.
"""
import time
import threading
from collections import defaultdict


class QuotaManager:
    def __init__(self, limit: int, period_seconds: float):
        self.limit = limit
        self.period = period_seconds
        self._used: dict[tuple[str, int], int] = defaultdict(int)
        self._lock = threading.Lock()

    def _period_id(self, now: float) -> int:
        return int(now // self.period)

    def consume(self, key: str, amount: int = 1) -> dict:
        """Списать `amount` единиц квоты. Возвращает состояние квоты."""
        now = time.time()
        pid = self._period_id(now)
        reset_ts = (pid + 1) * self.period
        with self._lock:
            used = self._used[(key, pid)]
            if used + amount > self.limit:
                allowed = False                      # квота исчерпана
            else:
                self._used[(key, pid)] = used + amount
                used = used + amount
                allowed = True
            # чистим прошлые периоды этого ключа
            for (k, p) in list(self._used):
                if k == key and p != pid:
                    del self._used[(k, p)]
            return {
                "allowed": allowed,
                "limit": self.limit,
                "used": used,
                "remaining": max(0, self.limit - used),
                "reset_ts": reset_ts,
                "reset_in": round(reset_ts - now, 1),
            }


if __name__ == "__main__":
    # Квота 5 единиц на сутки.
    q = QuotaManager(limit=5, period_seconds=86400)

    print("Тратим суточную квоту (лимит 5 за 86400 сек):")
    for i in range(1, 8):
        st = q.consume("project:acme")
        flag = "✅" if st["allowed"] else "❌ квота исчерпана"
        print(f"  запрос {i}: {flag}  остаток {st['remaining']}/{st['limit']}, "
              f"сброс через {st['reset_in']}с")

    print("\nНовый период начнётся после reset_ts; для 86400 сек это следующий суточный бакет.")
