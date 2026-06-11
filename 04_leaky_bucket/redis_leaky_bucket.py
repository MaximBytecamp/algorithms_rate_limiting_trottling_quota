"""
Leaky Bucket на Redis (вариант «as a meter» — счётчик уровня воды).

Здесь храним не саму очередь, а только «уровень воды» в ведре + время
последней утечки. Это компактно и идеально для распределённого ограничения:
любой инстанс перед отправкой спрашивает у Redis «влезет ли ещё капля?».

Уровень утекает с постоянной скоростью leak_rate. Запрос добавляет +1 к
уровню, если есть место (level < capacity). Вся логика — атомарно в Lua.

Запуск:
    docker run -p 6379:6379 redis
    python redis_leaky_bucket.py
"""
import time
import redis

# KEYS[1]            — ключ ведра
# ARGV[1] capacity   — ёмкость (макс. уровень)
# ARGV[2] leak_rate  — скорость утечки (единиц/сек)
# ARGV[3] now        — текущее время (сек)
LUA_LEAKY_BUCKET = """
local key      = KEYS[1]
local capacity = tonumber(ARGV[1])
local leak     = tonumber(ARGV[2])
local now      = tonumber(ARGV[3])

local state = redis.call('HMGET', key, 'level', 'ts')
local level = tonumber(state[1])
local ts    = tonumber(state[2])

if level == nil then
    level = 0
    ts = now
end

-- утечка за прошедшее время
local elapsed = math.max(0, now - ts)
level = math.max(0, level - elapsed * leak)

local allowed = 0
if level + 1 <= capacity then
    level = level + 1
    allowed = 1
end

redis.call('HMSET', key, 'level', level, 'ts', now)
redis.call('EXPIRE', key, math.ceil(capacity / leak) + 1)

return {allowed, math.floor(level)}
"""


class RedisLeakyBucket:
    def __init__(self, client: redis.Redis, capacity: int, leak_rate: float):
        self.client = client
        self.capacity = capacity
        self.leak_rate = leak_rate
        self._script = client.register_script(LUA_LEAKY_BUCKET)

    def offer(self, key: str) -> tuple[bool, int]:
        """Попытаться добавить «каплю». Вернуть (принято?, текущий уровень)."""
        allowed, level = self._script(
            keys=[f"rl:lb:{key}"],
            args=[self.capacity, self.leak_rate, time.time()],
        )
        return bool(allowed), int(level)


if __name__ == "__main__":
    client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    client.delete("rl:lb:sms")

    limiter = RedisLeakyBucket(client, capacity=5, leak_rate=2)

    print("Вливаем 8 капель разом (ёмкость 5):")
    for i in range(1, 9):
        ok, lvl = limiter.offer("sms")
        print(f"  капля {i}: {'✅ принята' if ok else '❌ overflow'} (уровень {lvl})")

    print("\nЖдём 2 сек (утечёт ~4)...")
    time.sleep(2)
    for i in range(1, 4):
        ok, lvl = limiter.offer("sms")
        print(f"  капля {i}: {'✅' if ok else '❌'} (уровень {lvl})")
