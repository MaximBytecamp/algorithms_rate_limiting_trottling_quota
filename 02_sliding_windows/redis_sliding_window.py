"""
Sliding Window Log на Redis — через Sorted Set (ZSET). Боевой паттерн.

Для каждого ключа держим ZSET, где member = уникальный id запроса, а score =
временная метка. Алгоритм атомарно в Lua:
    1) ZREMRANGEBYSCORE — выкинуть метки старше окна;
    2) ZCARD            — посчитать оставшиеся;
    3) если < limit     — ZADD новую метку, разрешить;
    4) EXPIRE           — чтобы пустые ключи убирались сами.

Точно, распределённо, и переживает рестарт инстансов приложения.

Запуск:
    docker run -p 6379:6379 redis
    python redis_sliding_window.py
"""
import time
import uuid
import redis

# KEYS[1]            — ключ ZSET
# ARGV[1] now        — текущее время (сек, float)
# ARGV[2] window     — длина окна (сек)
# ARGV[3] limit      — лимит
# ARGV[4] member     — уникальный идентификатор этого запроса
LUA_SLIDING_LOG = """
local key    = KEYS[1]
local now    = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit  = tonumber(ARGV[3])
local member = ARGV[4]

-- 1) выкидываем метки старше окна
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
-- 2) сколько запросов в окне сейчас
local count = redis.call('ZCARD', key)

if count < limit then
    redis.call('ZADD', key, now, member)
    redis.call('EXPIRE', key, math.ceil(window) + 1)
    return {1, count + 1}
end

redis.call('EXPIRE', key, math.ceil(window) + 1)
return {0, count}
"""


class RedisSlidingWindow:
    def __init__(self, client: redis.Redis, limit: int, window_seconds: float):
        self.client = client
        self.limit = limit
        self.window = window_seconds
        self._script = client.register_script(LUA_SLIDING_LOG)

    def allow(self, key: str) -> tuple[bool, int]:
        allowed, count = self._script(
            keys=[f"rl:sw:{key}"],
            args=[time.time(), self.window, self.limit, str(uuid.uuid4())],
        )
        return bool(allowed), int(count)


if __name__ == "__main__":
    client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    client.delete("rl:sw:bob")

    limiter = RedisSlidingWindow(client, limit=5, window_seconds=2)

    print("7 запросов разом (лимит 5 за скользящие 2 сек):")
    for i in range(1, 8):
        ok, cnt = limiter.allow("bob")
        print(f"  запрос {i}: {'✅' if ok else '❌'} (в окне {cnt})")

    print("\nЖдём 2.1 сек — окно скользнёт...")
    time.sleep(2.1)
    ok, cnt = limiter.allow("bob")
    print(f"  новый запрос: {'✅ окно скользнуло' if ok else '❌'} (в окне {cnt})")
