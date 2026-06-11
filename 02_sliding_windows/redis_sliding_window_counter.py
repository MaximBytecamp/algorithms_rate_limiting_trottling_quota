"""
Sliding Window Counter на Redis — два счётчика вместо журнала всех меток.

Это Redis-аналог sliding_window_counter.py:
    estimated = current_count + previous_count * prev_weight

Для каждого пользователя храним не ZSET, а обычные Redis-ключи:
    rl:swc:<key>:<window_id> -> count

Lua нужен, чтобы чтение двух счётчиков, проверка лимита и INCR были атомарными.
Ключ текущего окна живёт дольше одного окна, чтобы в следующем окне его можно
было использовать как previous_count.

Запуск:
    docker run -p 6379:6379 redis
    python redis_sliding_window_counter.py
"""
import time
import redis

# KEYS[1]            — ключ текущего окна
# KEYS[2]            — ключ предыдущего окна
# ARGV[1] limit      — лимит
# ARGV[2] prev_weight — вес предыдущего окна [0..1]
# ARGV[3] ttl        — сколько жить ключам, сек
LUA_SLIDING_COUNTER = """
local cur_key = KEYS[1]
local prev_key = KEYS[2]

local limit = tonumber(ARGV[1])
local prev_weight = tonumber(ARGV[2])
local ttl = tonumber(ARGV[3])

local cur = tonumber(redis.call('GET', cur_key) or '0')
local prev = tonumber(redis.call('GET', prev_key) or '0')
local estimated = cur + prev * prev_weight

if estimated >= limit then
    redis.call('EXPIRE', cur_key, ttl)
    redis.call('EXPIRE', prev_key, ttl)
    return {0, tostring(estimated), cur, prev}
end

cur = redis.call('INCR', cur_key)
redis.call('EXPIRE', cur_key, ttl)
redis.call('EXPIRE', prev_key, ttl)

local estimated_after = cur + prev * prev_weight
return {1, tostring(estimated_after), cur, prev}
"""


class RedisSlidingWindowCounter:
    def __init__(self, client: redis.Redis, limit: int, window_seconds: float):
        self.client = client
        self.limit = limit
        self.window = window_seconds
        self._script = client.register_script(LUA_SLIDING_COUNTER)

    def allow(self, key: str) -> tuple[bool, float, int, int]:
        now = time.time()
        cur_window = int(now // self.window)
        prev_window = cur_window - 1

        elapsed_ratio = (now % self.window) / self.window
        prev_weight = 1.0 - elapsed_ratio

        cur_key = f"rl:swc:{key}:{cur_window}"
        prev_key = f"rl:swc:{key}:{prev_window}"
        ttl = int(self.window * 2) + 1

        allowed, estimated, cur, prev = self._script(
            keys=[cur_key, prev_key],
            args=[self.limit, prev_weight, ttl],
        )
        return bool(allowed), float(estimated), int(cur), int(prev)


if __name__ == "__main__":
    client = redis.Redis(host="localhost", port=6379, decode_responses=True)

    key = "bob"
    client.delete(*client.keys(f"rl:swc:{key}:*"))

    limiter = RedisSlidingWindowCounter(client, limit=10, window_seconds=2)

    print("Льём запросы и смотрим взвешенную оценку (10 / 2 сек):")
    allowed = 0
    for i in range(1, 16):
        ok, estimated, cur, prev = limiter.allow(key)
        if ok:
            allowed += 1
            print(f"  запрос {i}: ✅ estimated={estimated:.2f} cur={cur} prev={prev}")
        else:
            print(f"  запрос {i}: ❌ estimated={estimated:.2f} cur={cur} prev={prev}")

    print(f"\nВсего разрешено: {allowed}")
