"""
Throttling — «придерживание» нагрузки. Ключевое отличие от rate limiting:

    Rate limiting / quota:  превысил лимит  ->  ОТКАЗ (429).
    Throttling:             превысил лимит  ->  ЗАМЕДЛЯЕМ / СТАВИМ В ОЧЕРЕДЬ,
                                                по возможности всё же обслужим.

Самый прикладной вид — ограничение ЧИСЛА ОДНОВРЕМЕННЫХ операций (concurrency
throttle). Защищает хрупкий ресурс (пул соединений к БД, внешний API, GPU):
пускаем максимум N запросов параллельно, остальные ЖДУТ освобождения слота
(до max_wait), и только если не дождались — мягко отказываем (503).

Реализуется семафором. Здесь же — простой адаптивный вариант с задержкой.
"""
import time
import threading


class ThrottleTimeout(Exception):
    """Слот не освободился за отведённое время ожидания."""


class ConcurrencyThrottle:
    def __init__(self, max_concurrent: int, max_wait: float):
        self.max_concurrent = max_concurrent
        self.max_wait = max_wait
        self._sem = threading.BoundedSemaphore(max_concurrent)
        self._active = 0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        """Занять слот семафора. Если не дождались — кинуть ThrottleTimeout."""
        acquired = self._sem.acquire(timeout=self.max_wait)
        if not acquired:
            raise ThrottleTimeout(
                f"Все {self.max_concurrent} слотов заняты дольше {self.max_wait}с"
            )
        with self._lock:
            self._active += 1

    def release(self) -> None:
        """Освободить слот семафора."""
        with self._lock:
            self._active -= 1
        self._sem.release()

    def run(self, func, *args, **kwargs):
        """Выполнить функцию внутри throttling-слота."""
        self.acquire()
        try:
            return func(*args, **kwargs)
        finally:
            self.release()

    @property
    def active(self) -> int:
        return self._active


if __name__ == "__main__":
    # Максимум 2 одновременных «тяжёлых» операции по 0.5с. Запустим 6 потоков.
    throttle = ConcurrencyThrottle(max_concurrent=2, max_wait=5)
    results: list[str] = []
    lock = threading.Lock()
    start = time.monotonic()

    def worker(n: int):
        t0 = time.monotonic() - start
        try:
            throttle.acquire()
            try:
                waited = time.monotonic() - start - t0
                with lock:
                    results.append(
                        f"  задача {n}: старт на {time.monotonic()-start:4.1f}с "
                        f"(ждала слот {waited:.1f}с, активно {throttle.active})"
                    )
                time.sleep(0.5)  # имитация тяжёлой работы
            finally:
                throttle.release()
        except ThrottleTimeout as e:
            with lock:
                results.append(f"  задача {n}: ❌ {e}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(1, 7)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("6 задач, максимум 2 одновременно (каждая 0.5с):")
    for line in sorted(results):
        print(line)
    print(f"\nОбщее время ≈ {time.monotonic()-start:.1f}с "
          f"(6 задач × 0.5с / 2 параллельно ≈ 1.5с)")
