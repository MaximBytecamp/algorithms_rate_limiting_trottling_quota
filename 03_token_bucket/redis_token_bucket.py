"""
Token Bucket на Redis — распределённый вариант для нескольких инстансов сервиса.

Состояние ведра (число токенов + время) хранится в Redis, а вся логика
«долить + проверить + списать» выполняется атомарно в Lua-скрипте на стороне
Redis. Это критично: иначе между чтением и записью два инстанса могут
одновременно списать последний токен (race condition).

Запуск:
    docker run -p 6379:6379 redis
    python redis_token_bucket.py
"""
import time
import redis

# Lua выполняется атомарно внутри Redis — никаких гонок между репликами.
# KEYS[1]            — ключ ведра
# ARGV[1] capacity   — ёмкость
# ARGV[2] refill_rate— токенов в секунду
# ARGV[3] now        — текущее время (сек, float)
# ARGV[4] cost       — сколько токенов стоит запрос
LUA_TOKEN_BUCKET = """
local key        = KEYS[1]
local capacity   = tonumber(ARGV[1])
local refill     = tonumber(ARGV[2])
local now        = tonumber(ARGV[3])
local cost       = tonumber(ARGV[4])

local state = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts     = tonumber(state[2])

if tokens == nil then          -- первое обращение: ведро полное
    tokens = capacity
    ts = now
end

-- доливаем токены за прошедшее время
local elapsed = math.max(0, now - ts)
tokens = math.min(capacity, tokens + elapsed * refill)

local allowed = 0
if tokens >= cost then
    tokens = tokens - cost
    allowed = 1
end

redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
-- TTL: за это время ведро всё равно полностью восстановится, можно забыть ключ
redis.call('EXPIRE', key, math.ceil(capacity / refill) + 1)

return {allowed, math.floor(tokens)}
"""


class RedisTokenBucket:
    def __init__(self, client: redis.Redis, capacity: int, refill_rate: float):
        self.client = client
        self.capacity = capacity
        self.refill_rate = refill_rate
        self._script = client.register_script(LUA_TOKEN_BUCKET)

    def allow(self, key: str, cost: int = 1) -> tuple[bool, int]:
        """Вернуть (разрешён?, остаток токенов) для ключа `key`."""
        allowed, remaining = self._script(
            keys=[f"rl:tb:{key}"],
            args=[self.capacity, self.refill_rate, time.time(), cost],
        )
        return bool(allowed), int(remaining)


if __name__ == "__main__":
    client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    client.delete("rl:tb:user42")  # чистый старт для демо

    limiter = RedisTokenBucket(client, capacity=5, refill_rate=2)

    print("Всплеск из 7 запросов (ёмкость 5):")
    for i in range(1, 8):
        ok, left = limiter.allow("user42")
        print(f"  запрос {i}: {'yes' if ok else 'no'} (осталось {left})")

    print("\nЖдём 2 сек (натечёт ~4 токена)...")
    time.sleep(2)
    for i in range(1, 4):
        ok, left = limiter.allow("user42")
        print(f"  запрос {i}: {'yes' if ok else 'no'} (осталось {left})")
